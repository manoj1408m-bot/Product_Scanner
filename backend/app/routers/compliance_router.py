from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ComplianceFinding,
    Investigation,
    LegalRule,
    LegalRuleVersion,
    PackagingCorrection,
    RegulatorySourceDocument,
    RegulatoryUpdateAlert,
    ReviewDecision,
    User,
)
from app.schemas import (
    ComplianceEvaluateRequest,
    ComplianceSimulateRequest,
    ReviewDecisionRequest,
    RuleCreateRequest,
)
from app.security import get_current_user, log_audit, require_roles
from app.services.reg_monitor_service import (
    check_official_regulation_sources,
    review_regulation_alert,
    rollback_rule_to_version,
)
from app.services.rule_engine import evaluate_compliance

router = APIRouter(tags=["Legal Rules & Compliance"])


class AlertReviewBody(BaseModel):
    decision: str
    notes: str = ""


class RuleRollbackBody(BaseModel):
    target_version: str


def _serialize_rule(r: LegalRule, include_extra: bool = False) -> dict:
    versions = [
        {
            "id": v.id,
            "version": v.version,
            "official_document_ref": getattr(v, "official_document_ref", None),
            "publication_date": getattr(v, "publication_date", None),
            "effective_date": v.effective_date,
            "amendment_date": v.amendment_date,
            "superseded_date": getattr(v, "superseded_date", None),
            "source_document_hash": getattr(v, "source_document_hash", None),
            "human_review_status": getattr(v, "human_review_status", "approved"),
            "previous_requirement": v.previous_requirement,
            "updated_requirement": v.updated_requirement,
            "correction_guidance": v.correction_guidance,
            "status_label": v.status_label,
        }
        for v in sorted(r.versions, key=lambda x: x.effective_date or "")
    ]
    out = {
        "id": r.id,
        "rule_code": r.rule_code,
        "government_authority": getattr(r, "government_authority", None) or "Department of Consumer Affairs",
        "regulation_name": r.regulation_name,
        "clause_reference": r.clause_reference,
        "official_document_ref": getattr(r, "official_document_ref", None),
        "official_source_url": r.official_source_url,
        "source_document_hash": getattr(r, "source_document_hash", None),
        "title": r.title,
        "description": r.description,
        "plain_explanation": r.plain_explanation,
        "applicable_categories": r.applicable_categories,
        "required_declarations": r.required_declarations,
        "required_evidence": getattr(r, "required_evidence", None) or [],
        "exemptions": r.exemptions,
        "amendment_history": getattr(r, "amendment_history", None) or [],
        "publication_date": getattr(r, "publication_date", None),
        "effective_date": getattr(r, "effective_date", None),
        "superseded_date": getattr(r, "superseded_date", None),
        "last_verification_date": getattr(r, "last_verification_date", None),
        "human_review_status": getattr(r, "human_review_status", "approved"),
        "severity": r.severity,
        "verification_status": r.verification_status,
        "versions": versions,
    }
    if include_extra:
        out["package_characteristics"] = r.package_characteristics
    return out


@router.get("/api/rules")
def list_rules(
    keyword: Optional[str] = None,
    category: Optional[str] = None,
    verification_status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    rules = db.query(LegalRule).order_by(LegalRule.id.asc()).all()
    results = []
    for r in rules:
        if verification_status and r.verification_status != verification_status:
            continue
        if category and category != "ALL":
            cats = r.applicable_categories or []
            if "ALL" not in cats and category not in cats:
                continue
        if keyword:
            kw = keyword.lower()
            blob = f"{r.rule_code} {r.title} {r.clause_reference} {r.description} {r.regulation_name} {getattr(r, 'government_authority', '')} {getattr(r, 'official_document_ref', '')}".lower()
            if kw not in blob:
                continue
        results.append(_serialize_rule(r))
    return results


@router.get("/api/rules/{rule_id}")
def get_rule_detail(rule_id: int, db: Session = Depends(get_db)):
    r = db.query(LegalRule).filter(LegalRule.id == rule_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Legal rule not found.")
    return _serialize_rule(r, include_extra=True)


@router.post("/api/rules", status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RuleCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo admin accounts cannot alter official production rules.")
    existing = db.query(LegalRule).filter(LegalRule.rule_code == payload.rule_code).first()
    if existing:
        raise HTTPException(status_code=400, detail="Rule code already exists.")

    r = LegalRule(
        rule_code=payload.rule_code,
        regulation_name=payload.regulation_name,
        clause_reference=payload.clause_reference,
        official_source_url=payload.official_source_url,
        title=payload.title,
        description=payload.description,
        plain_explanation=payload.plain_explanation,
        applicable_categories=payload.applicable_categories,
        required_declarations=payload.required_declarations,
        exemptions=payload.exemptions,
        severity=payload.severity,
        verification_status=payload.verification_status,
    )
    db.add(r)
    db.flush()
    db.add(LegalRuleVersion(
        rule_id=r.id,
        version="1.0",
        effective_date=payload.effective_date,
        updated_requirement=payload.description,
        correction_guidance=payload.correction_guidance or "Follow clause requirements.",
        status_label="effective",
    ))
    db.commit()
    log_audit(db, "create_rule", "legal_rule", r.id, current_user.id, {"rule_code": r.rule_code}, request)
    return {"id": r.id, "rule_code": r.rule_code, "verification_status": r.verification_status}


@router.post("/api/compliance/evaluate")
def evaluate_compliance_endpoint(
    payload: ComplianceEvaluateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return evaluate_compliance(
        db=db,
        category=payload.category,
        declarations=payload.declarations,
        is_imported=payload.is_imported,
        net_quantity_grams_or_ml=payload.net_quantity_grams_or_ml,
        is_industrial_or_institutional=payload.is_industrial_or_institutional,
        rule_version_date=payload.rule_version_date,
        captured_sides=payload.captured_sides or ["front", "back"],
        unreadable_fields=payload.unreadable_fields,
    )


@router.post("/api/compliance/simulate")
def simulate_compliance_correction(
    payload: ComplianceSimulateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    before_res = evaluate_compliance(
        db=db,
        category=payload.category,
        declarations=payload.original_declarations,
        is_imported=payload.is_imported,
        rule_version_date=payload.rule_version_date,
        captured_sides=["front", "back"],
    )
    after_res = evaluate_compliance(
        db=db,
        category=payload.category,
        declarations=payload.corrected_declarations,
        is_imported=payload.is_imported,
        rule_version_date=payload.rule_version_date,
        captured_sides=["front", "back"],
    )

    if payload.save_correction and payload.investigation_id:
        inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
        if inv:
            db.add(PackagingCorrection(
                investigation_id=inv.id,
                user_id=current_user.id,
                original_declarations=payload.original_declarations,
                corrected_declarations=payload.corrected_declarations,
                layout_components=payload.layout_components,
                coverage_before=before_res["declaration_coverage"],
                coverage_after=after_res["declaration_coverage"],
                remaining_issues_count=after_res["summary"]["potential_violations"],
                notes=payload.notes,
            ))
            db.commit()
            log_audit(db, "save_packaging_correction", "investigation", inv.id, current_user.id, {"coverage_after": after_res["declaration_coverage"]}, request)

    return {
        "before": before_res,
        "after": after_res,
        "coverage_delta": round(after_res["declaration_coverage"] - before_res["declaration_coverage"], 1),
        "disclaimer": "Simulated digital label mockups are advisory only and do not constitute official government label approval.",
    }


@router.post("/api/compliance/review")
def submit_inspector_review(
    payload: ReviewDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("inspector", "admin")),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    allowed_decisions = {"confirmed_violation", "rejected_finding", "needs_more_evidence", "cleared"}
    if payload.decision not in allowed_decisions:
        raise HTTPException(status_code=400, detail=f"Invalid decision. Must be one of: {', '.join(sorted(allowed_decisions))}")

    rev = ReviewDecision(
        investigation_id=inv.id,
        finding_id=payload.finding_id,
        reviewer_user_id=current_user.id,
        decision=payload.decision,
        rationale=payload.rationale,
    )
    db.add(rev)

    if payload.finding_id:
        f = db.query(ComplianceFinding).filter(ComplianceFinding.id == payload.finding_id, ComplianceFinding.investigation_id == inv.id).first()
        if f:
            if payload.decision == "confirmed_violation":
                f.status = "inspector_confirmed_violation"
            elif payload.decision == "rejected_finding":
                f.status = "passed"
            elif payload.decision == "needs_more_evidence":
                f.status = "missing_evidence"

    if payload.decision == "confirmed_violation":
        inv.overall_status = "inspector_confirmed_violation"
        inv.status = "completed"
    elif payload.decision == "cleared":
        inv.overall_status = "passed_evaluated_checks"
        inv.status = "completed"
    elif payload.decision == "needs_more_evidence":
        inv.status = "collecting_evidence"

    db.commit()
    log_audit(db, "inspector_review", "investigation", inv.id, current_user.id, payload.model_dump(), request)
    return {"status": "recorded", "decision": payload.decision, "investigation_status": inv.status, "overall_status": inv.overall_status}


@router.get("/api/regulations/sources")
def list_regulatory_source_documents(db: Session = Depends(get_db)):
    docs = db.query(RegulatorySourceDocument).order_by(RegulatorySourceDocument.id.asc()).all()
    return [
        {
            "doc_code": d.doc_code,
            "government_authority": d.government_authority,
            "title": d.title,
            "official_document_ref": d.official_document_ref,
            "source_url": d.source_url,
            "publication_date": d.publication_date,
            "effective_date": d.effective_date,
            "sha256_hash": d.sha256_hash,
            "check_status": d.check_status,
            "last_checked_at": d.last_checked_at.isoformat() if d.last_checked_at else None,
        }
        for d in docs
    ]


@router.post("/api/admin/regulations/check-updates")
async def trigger_regulatory_update_check(
    current_user: User = Depends(require_roles("admin", "inspector")),
    db: Session = Depends(get_db),
):
    return await check_official_regulation_sources(db, triggered_by_user_id=current_user.id)


@router.get("/api/admin/regulations/alerts")
def list_regulatory_update_alerts(
    current_user: User = Depends(require_roles("admin", "inspector")),
    db: Session = Depends(get_db),
):
    rows = db.query(RegulatoryUpdateAlert).order_by(RegulatoryUpdateAlert.detected_at.desc()).all()
    return [
        {
            "id": a.id,
            "source_doc_code": a.source_doc_code,
            "government_authority": a.government_authority,
            "source_url": a.source_url,
            "detected_title": a.detected_title,
            "detected_summary": a.detected_summary,
            "previous_hash": a.previous_hash,
            "detected_hash": a.detected_hash,
            "review_status": a.review_status,
            "review_notes": a.review_notes,
            "detected_at": a.detected_at.isoformat() if a.detected_at else None,
            "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
        }
        for a in rows
    ]


@router.post("/api/admin/regulations/alerts/{alert_id}/review")
def review_regulatory_alert_endpoint(
    alert_id: int,
    payload: AlertReviewBody,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo admin accounts cannot approve production regulation updates.")
    try:
        a = review_regulation_alert(db, alert_id, current_user.id, payload.decision, payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": a.id, "review_status": a.review_status, "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None}


@router.post("/api/rules/{rule_id}/rollback")
def rollback_rule_endpoint(
    rule_id: int,
    payload: RuleRollbackBody,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo admin accounts cannot rollback live production rules.")
    try:
        r = rollback_rule_to_version(db, rule_id, payload.target_version, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _serialize_rule(r, include_extra=True)
