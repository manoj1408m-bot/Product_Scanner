from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ComplianceFinding,
    Investigation,
    LegalRule,
    LegalRuleVersion,
    PackagingCorrection,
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
from app.services.rule_engine import evaluate_compliance

router = APIRouter(tags=["Legal Rules & Compliance"])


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
            blob = f"{r.rule_code} {r.title} {r.clause_reference} {r.description} {r.regulation_name}".lower()
            if kw not in blob:
                continue
        results.append({
            "id": r.id,
            "rule_code": r.rule_code,
            "regulation_name": r.regulation_name,
            "clause_reference": r.clause_reference,
            "official_source_url": r.official_source_url,
            "title": r.title,
            "description": r.description,
            "plain_explanation": r.plain_explanation,
            "applicable_categories": r.applicable_categories,
            "required_declarations": r.required_declarations,
            "exemptions": r.exemptions,
            "severity": r.severity,
            "verification_status": r.verification_status,
            "versions": [
                {
                    "id": v.id,
                    "version": v.version,
                    "effective_date": v.effective_date,
                    "amendment_date": v.amendment_date,
                    "previous_requirement": v.previous_requirement,
                    "updated_requirement": v.updated_requirement,
                    "correction_guidance": v.correction_guidance,
                    "status_label": v.status_label,
                }
                for v in sorted(r.versions, key=lambda x: x.effective_date)
            ],
        })
    return results


@router.get("/api/rules/{rule_id}")
def get_rule_detail(rule_id: int, db: Session = Depends(get_db)):
    r = db.query(LegalRule).filter(LegalRule.id == rule_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Legal rule not found.")
    return {
        "id": r.id,
        "rule_code": r.rule_code,
        "regulation_name": r.regulation_name,
        "clause_reference": r.clause_reference,
        "official_source_url": r.official_source_url,
        "title": r.title,
        "description": r.description,
        "plain_explanation": r.plain_explanation,
        "applicable_categories": r.applicable_categories,
        "package_characteristics": r.package_characteristics,
        "required_declarations": r.required_declarations,
        "exemptions": r.exemptions,
        "severity": r.severity,
        "verification_status": r.verification_status,
        "versions": [
            {
                "id": v.id,
                "version": v.version,
                "effective_date": v.effective_date,
                "amendment_date": v.amendment_date,
                "previous_requirement": v.previous_requirement,
                "updated_requirement": v.updated_requirement,
                "correction_guidance": v.correction_guidance,
                "status_label": v.status_label,
            }
            for v in sorted(r.versions, key=lambda x: x.effective_date)
        ],
    }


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
