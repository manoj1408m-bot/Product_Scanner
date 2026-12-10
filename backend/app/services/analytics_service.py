from collections import Counter
from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.models import (
    ComplianceFinding,
    Investigation,
    LegalRule,
    Product,
    ProductBatch,
    ProductClassification,
)


def compute_dashboard_analytics(db: Session, include_demo: bool = True, user_id: int | None = None, role_name: str = "consumer") -> Dict[str, Any]:
    q = db.query(Investigation)
    if not include_demo:
        q = q.filter(Investigation.is_demo == False)  # noqa: E712
    elif role_name == "consumer" and user_id is not None:
        # Consumers see their own investigations plus clearly labeled demo investigations
        q = q.filter((Investigation.user_id == user_id) | (Investigation.is_demo == True))  # noqa: E712

    investigations = q.order_by(Investigation.created_at.desc()).all()

    total = len(investigations)
    completed = sum(1 for i in investigations if i.status == "completed")
    passed = sum(1 for i in investigations if i.overall_status == "passed_evaluated_checks")
    potential_violations = sum(1 for i in investigations if i.overall_status in ("potential_violation", "inspector_confirmed_violation"))
    pending_review = sum(1 for i in investigations if i.overall_status in ("manual_review_required", "missing_evidence") or i.status == "review_pending")

    proc_times = [i.processing_time_ms for i in investigations if i.processing_time_ms and i.processing_time_ms > 0]
    avg_proc_ms = round(sum(proc_times) / len(proc_times), 1) if proc_times else 0.0

    # Category distribution
    inv_ids = [i.id for i in investigations]
    cat_counter: Counter = Counter()
    if inv_ids:
        classes = db.query(ProductClassification).filter(ProductClassification.investigation_id.in_(inv_ids)).all()
        for c in classes:
            cat_counter[c.confirmed_category or c.predicted_category] += 1
    category_distribution = [{"category": k, "count": v} for k, v in cat_counter.most_common()]

    # Frequently detected issues & rule activity
    issue_counter: Counter = Counter()
    rule_counter: Counter = Counter()
    if inv_ids:
        findings = db.query(ComplianceFinding).filter(ComplianceFinding.investigation_id.in_(inv_ids)).all()
        for f in findings:
            rule_counter[f.rule_code] += 1
            if f.status in ("potential_violation", "missing_evidence", "inspector_confirmed_violation"):
                issue_counter[f.what_was_checked] += 1

    frequent_issues = [{"issue": k, "count": v} for k, v in issue_counter.most_common(6)]
    rule_activity = [{"rule_code": k, "evaluations": v} for k, v in rule_counter.most_common(8)]

    # Batch alerts
    batches = db.query(ProductBatch).all()
    batch_alerts = []
    for b in batches:
        if b.anomaly_flags:
            prod = db.query(Product).filter(Product.id == b.product_id).first()
            batch_alerts.append({
                "batch_number": b.batch_number,
                "product_name": prod.name if prod else "Unknown",
                "flags": b.anomaly_flags,
                "observations_count": b.observations_count,
            })

    # Activity timeline grouped by date
    date_counter: Counter = Counter()
    for i in investigations:
        if i.created_at:
            date_counter[i.created_at.strftime("%Y-%m-%d")] += 1
    activity_series = [{"date": k, "inspections": v} for k, v in sorted(date_counter.items())]

    recent = [
        {
            "id": i.id,
            "investigation_code": i.investigation_code,
            "title": i.title,
            "barcode": i.barcode,
            "status": i.status,
            "overall_status": i.overall_status,
            "declaration_coverage": i.declaration_coverage,
            "is_demo": i.is_demo,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in investigations[:8]
    ]

    verified_rules_count = db.query(LegalRule).filter(LegalRule.verification_status == "verified").count()

    return {
        "metrics": {
            "total_inspections": total,
            "completed_investigations": completed,
            "passed_evaluated_checks": passed,
            "potential_violations": potential_violations,
            "pending_manual_reviews": pending_review,
            "avg_processing_time_ms": avg_proc_ms,
            "verified_rules_count": verified_rules_count,
        },
        "activity_series": activity_series,
        "frequent_issues": frequent_issues,
        "category_distribution": category_distribution,
        "rule_activity": rule_activity,
        "batch_alerts": batch_alerts,
        "recent_investigations": recent,
        "data_transparency_note": "Dashboard counts reflect real stored database records; clearly tagged [DEMO] records represent synthetic hackathon scenarios.",
    }


def compute_predictive_intelligence(db: Session) -> Dict[str, Any]:
    """
    Explainable rule-based prioritization model analyzing historical verified records,
    repeated issues, batch anomalies, and evidence quality.
    Predicted risk is a prioritization signal, never evidence of wrongdoing.
    """
    investigations = db.query(Investigation).all()
    inv_map = {i.id: i for i in investigations}
    classes = db.query(ProductClassification).all()
    findings = db.query(ComplianceFinding).all()
    batches = db.query(ProductBatch).all()

    cat_stats: Dict[str, Dict[str, Any]] = {}
    inv_to_cat: Dict[int, str] = {}
    for c in classes:
        cat = c.confirmed_category or c.predicted_category
        inv_to_cat[c.investigation_id] = cat
        if cat not in cat_stats:
            cat_stats[cat] = {"category": cat, "inspections": 0, "issues": 0, "low_quality_count": 0}
        cat_stats[cat]["inspections"] += 1

    for f in findings:
        cat = inv_to_cat.get(f.investigation_id, "Other packaged goods")
        if cat not in cat_stats:
            cat_stats[cat] = {"category": cat, "inspections": 1, "issues": 0, "low_quality_count": 0}
        if f.status in ("potential_violation", "inspector_confirmed_violation", "missing_evidence"):
            cat_stats[cat]["issues"] += 1

    for i in investigations:
        if i.average_ocr_confidence and i.average_ocr_confidence < 0.65:
            cat = inv_to_cat.get(i.id, "Other packaged goods")
            if cat in cat_stats:
                cat_stats[cat]["low_quality_count"] += 1

    priority_ranking: List[Dict[str, Any]] = []
    for cat, st in cat_stats.items():
        insp = max(1, st["inspections"])
        issue_rate = st["issues"] / insp
        risk_score = min(95, round(25 + issue_rate * 22 + st["low_quality_count"] * 10, 1))
        reasons = []
        if st["issues"] > 0:
            reasons.append(f"This product category has {st['issues']} previously flagged declaration issue(s) across {st['inspections']} investigation(s).")
        if st["low_quality_count"] > 0:
            reasons.append(f"{st['low_quality_count']} inspection(s) exhibited low OCR legibility.")
        if not reasons:
            reasons.append("No recurring compliance gaps recorded yet; routine periodic sampling recommended.")

        priority_ranking.append({
            "category": cat,
            "priority_score": risk_score,
            "priority_tier": "High" if risk_score >= 65 else ("Elevated" if risk_score >= 45 else "Routine"),
            "inspections_analyzed": st["inspections"],
            "issues_detected": st["issues"],
            "explanation": " ".join(reasons),
        })

    priority_ranking.sort(key=lambda x: x["priority_score"], reverse=True)

    # Batch-level issue patterns
    batch_patterns = []
    for b in batches:
        if b.anomaly_flags:
            prod = db.query(Product).filter(Product.id == b.product_id).first()
            batch_patterns.append({
                "product": prod.name if prod else "Unknown",
                "batch_number": b.batch_number,
                "observations": b.observations_count,
                "pattern": "; ".join(b.anomaly_flags),
                "recommendation": "Schedule targeted batch verification and compare against historical packaging.",
            })

    # Recurring violation breakdown
    viol_counter: Counter = Counter()
    for f in findings:
        if f.status in ("potential_violation", "inspector_confirmed_violation"):
            viol_counter[f.what_was_checked] += 1

    return {
        "model_type": "Explainable Rule-Based Prioritization Model (v1)",
        "upgrade_note": "Will transition to supervised ML ranking once sufficient multi-jurisdiction verified ground-truth inspection records accumulate.",
        "disclaimer": "Predicted inspection priority is an analytical triage aid and must NOT be treated as evidence of regulatory wrongdoing.",
        "priority_ranking": priority_ranking,
        "batch_patterns": batch_patterns,
        "recurring_violations": [{"declaration": k, "count": v} for k, v in viol_counter.most_common(6)],
    }
