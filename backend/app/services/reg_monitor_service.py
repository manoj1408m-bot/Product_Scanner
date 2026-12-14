from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Optional
import httpx
from sqlalchemy.orm import Session

from app.models import (
    LegalRule,
    LegalRuleVersion,
    Notification,
    RegulatorySourceDocument,
    RegulatoryUpdateAlert,
    User,
)
from app.security import log_audit, validate_safe_external_url

_HEADERS = {
    "User-Agent": "NIYAM360-RegMonitor/1.0 (+https://niyam360.local)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _extract_page_digest(html_text: str) -> Dict[str, str]:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html_text, flags=re.IGNORECASE | re.DOTALL)
    title = " ".join((title_m.group(1) if title_m else "").split())[:220]
    cleaned = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", html_text, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    norm_txt = " ".join(cleaned.split())[:8000]
    digest = hashlib.sha256(norm_txt.encode("utf-8", errors="ignore")).hexdigest()
    return {"title": title or "Official Government Page", "excerpt": norm_txt[:400], "hash": digest}


async def check_official_regulation_sources(
    db: Session,
    triggered_by_user_id: Optional[int] = None,
    dry_run_override_html: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Check configured official Government source URLs (DoCA, FSSAI, CDSCO, BIS) for newly published updates.
    Never converts live website content directly into enforceable rules; creates pending_review alerts
    requiring authorized admin review and audit trail approval.
    """
    docs: List[RegulatorySourceDocument] = db.query(RegulatorySourceDocument).all()
    checked_count = 0
    alerts_created: List[Dict[str, Any]] = []
    unreachable: List[Dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for doc in docs:
        checked_count += 1
        html_body: Optional[str] = None
        if dry_run_override_html and doc.doc_code in dry_run_override_html:
            html_body = dry_run_override_html[doc.doc_code]
        else:
            try:
                validate_safe_external_url(doc.source_url)
                async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                    resp = await client.get(doc.source_url, headers=_HEADERS)
                    if resp.status_code == 200 and resp.text:
                        html_body = resp.text[:350_000]
                    else:
                        doc.check_status = f"http_{resp.status_code}"
                        doc.last_checked_at = now
                        unreachable.append({"doc_code": doc.doc_code, "url": doc.source_url, "status": doc.check_status})
                        continue
            except Exception as exc:
                doc.check_status = f"unreachable:{type(exc).__name__}"
                doc.last_checked_at = now
                unreachable.append({"doc_code": doc.doc_code, "url": doc.source_url, "status": doc.check_status})
                continue

        digest_info = _extract_page_digest(html_body)
        doc.last_checked_at = now

        # Compare live normalized content hash against prior live check if previously baselined
        prior_pending = (
            db.query(RegulatoryUpdateAlert)
            .filter(
                RegulatoryUpdateAlert.source_doc_code == doc.doc_code,
                RegulatoryUpdateAlert.detected_hash == digest_info["hash"],
            )
            .first()
        )
        # Flag alert when hash differs from current baseline/live check and no identical alert already queued
        if digest_info["hash"] != doc.sha256_hash and not prior_pending:
            doc.check_status = "updated_pending_review"
            alert = RegulatoryUpdateAlert(
                source_doc_code=doc.doc_code,
                government_authority=doc.government_authority,
                source_url=doc.source_url,
                detected_title=digest_info["title"],
                detected_summary=f"Source document digest changed. Review before any rule update: {digest_info['excerpt']}",
                previous_hash=doc.sha256_hash,
                detected_hash=digest_info["hash"],
                review_status="pending_review",
                proposed_rule_payload={
                    "official_document_ref": doc.official_document_ref,
                    "source_url": doc.source_url,
                    "requires_human_approval": True,
                },
            )
            db.add(alert)
            db.flush()
            alerts_created.append({
                "alert_id": alert.id,
                "doc_code": doc.doc_code,
                "authority": doc.government_authority,
                "detected_title": alert.detected_title,
                "review_status": alert.review_status,
            })

            # Notify administrators cleanly
            admins = db.query(User).join(User.role).filter(User.role.has(name="admin"), User.is_active == True).all()  # noqa: E712
            for adm in admins:
                db.add(Notification(
                    user_id=adm.id,
                    title=f"Regulatory Source Update Detected: {doc.doc_code}",
                    message=f"{doc.government_authority} URL digest updated ({digest_info['title']}). Human verification required before activating any rule change.",
                    severity="warning",
                ))
        else:
            doc.check_status = "unchanged"

    db.commit()
    if triggered_by_user_id:
        log_audit(db, "check_regulatory_updates", "regulatory_source_document", "batch", triggered_by_user_id, {
            "checked": checked_count,
            "new_alerts": len(alerts_created),
            "unreachable": len(unreachable),
        })

    return {
        "checked_count": checked_count,
        "new_alerts_count": len(alerts_created),
        "new_alerts": alerts_created,
        "unreachable_count": len(unreachable),
        "unreachable": unreachable,
        "policy_notice": "Detected changes remain in 'pending_review' until validated and approved by an authorized administrator.",
    }


def review_regulation_alert(
    db: Session,
    alert_id: int,
    reviewer_user_id: int,
    decision: str,
    notes: str = "",
) -> RegulatoryUpdateAlert:
    alert = db.query(RegulatoryUpdateAlert).filter(RegulatoryUpdateAlert.id == alert_id).first()
    if not alert:
        raise ValueError("Regulatory update alert not found.")
    if decision not in ("approved", "rejected"):
        raise ValueError("Decision must be 'approved' or 'rejected'.")

    alert.review_status = decision
    alert.reviewed_by_user_id = reviewer_user_id
    alert.review_notes = notes or f"Reviewed as {decision}"
    alert.reviewed_at = datetime.now(timezone.utc)

    # Note: Approval acknowledges the verified source digest cleanly; legal rules themselves still require explicit structured editing or rollback
    if decision == "approved" and alert.detected_hash:
        doc = db.query(RegulatorySourceDocument).filter(RegulatorySourceDocument.doc_code == alert.source_doc_code).first()
        if doc:
            doc.sha256_hash = alert.detected_hash
            doc.check_status = "verified_reviewed"

    db.commit()
    db.refresh(alert)
    return alert


def rollback_rule_to_version(db: Session, rule_id: int, target_version: str, user_id: int) -> LegalRule:
    rule = db.query(LegalRule).filter(LegalRule.id == rule_id).first()
    if not rule:
        raise ValueError("Legal rule not found.")
    versions = sorted(rule.versions, key=lambda v: v.effective_date or "")
    target_obj = next((v for v in versions if v.version == target_version), None)
    if not target_obj:
        raise ValueError(f"Version '{target_version}' not found for rule {rule.rule_code}.")

    for v in versions:
        if v.version == target_version:
            v.status_label = "effective"
            v.human_review_status = "approved"
        elif v.status_label == "effective":
            v.status_label = "superseded"

    rule.last_verification_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    db.commit()
    db.refresh(rule)
    log_audit(db, "rollback_rule_version", "legal_rule", rule.id, user_id, {"target_version": target_version})
    return rule
