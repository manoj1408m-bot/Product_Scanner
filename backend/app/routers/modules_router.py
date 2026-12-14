import uuid
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    DigitalFingerprint,
    GeneratedReport,
    Investigation,
    Product,
    ProductBatch,
    QuantityMeasurement,
    StressTestResult,
    User,
)
from app.schemas import QuantityVerifyRequest, ReportGenerateRequest, StressTestRunRequest
from app.security import get_current_user, log_audit, require_roles
from app.services.analytics_service import compute_dashboard_analytics, compute_predictive_intelligence
from app.services.official_verification_service import inspect_official_licenses_for_investigation
from app.services.quad_verifier import run_quad_layer_comparison
from app.services.quantity_service import (
    _serialize_measurement_row,
    resolve_investigation_quantity_context,
    verify_physical_quantity,
)
from app.services.report_service import generate_investigation_pdf
from app.services.stress_test_service import run_stress_test_pipeline

settings = get_settings()
router = APIRouter(tags=["Advanced Modules & Reports"])


@router.get("/api/batches")
def list_product_batches(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    products = db.query(Product).all()
    out = []
    for p in products:
        batches = (
            db.query(ProductBatch)
            .filter(ProductBatch.product_id == p.id)
            .order_by(ProductBatch.first_seen_at.asc())
            .all()
        )
        fps = (
            db.query(DigitalFingerprint)
            .filter(DigitalFingerprint.product_id == p.id)
            .order_by(DigitalFingerprint.created_at.desc())
            .all()
        )
        out.append({
            "product_id": p.id,
            "barcode": p.barcode,
            "name": p.name,
            "brand": p.brand,
            "category": p.category,
            "manufacturer_name": p.manufacturer_name,
            "batches": [
                {
                    "id": b.id,
                    "batch_number": b.batch_number,
                    "manufacturing_date": b.manufacturing_date,
                    "expiry_date": b.expiry_date,
                    "declared_mrp": b.declared_mrp,
                    "declared_net_quantity": b.declared_net_quantity,
                    "manufacturer_address": b.manufacturer_address,
                    "observations_count": b.observations_count,
                    "anomaly_flags": b.anomaly_flags,
                    "first_seen_at": b.first_seen_at.isoformat() if b.first_seen_at else None,
                }
                for b in batches
            ],
            "fingerprints": [
                {
                    "fingerprint_hash": fp.fingerprint_hash,
                    "batch_number": fp.batch_number,
                    "perceptual_hash": fp.perceptual_hash,
                    "created_at": fp.created_at.isoformat() if fp.created_at else None,
                }
                for fp in fps
            ],
            "fingerprint_disclaimer": "Digital fingerprints serve as an observation-matching mechanism across scans, not proof of product authenticity.",
        })
    return out


def _assert_investigation_access(inv: Investigation, current_user: User) -> None:
    role_name = current_user.role.name if current_user.role else "consumer"
    if current_user.is_demo and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Demo accounts cannot access live non-demo records.")
    if role_name == "consumer" and inv.user_id != current_user.id and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Access denied to another user's private investigation.")


@router.get("/api/quantity/investigation/{investigation_id}")
def get_investigation_quantity_context(
    investigation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    _assert_investigation_access(inv, current_user)
    return resolve_investigation_quantity_context(inv, db)


@router.get("/api/quantity/standalone/history")
def list_standalone_quantity_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(QuantityMeasurement)
        .filter(QuantityMeasurement.investigation_id.is_(None))
        .order_by(QuantityMeasurement.created_at.desc(), QuantityMeasurement.id.desc())
        .limit(20)
        .all()
    )
    return [_serialize_measurement_row(r) for r in rows]


@router.post("/api/quantity/verify")
def verify_quantity_endpoint(
    payload: QuantityVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv: Optional[Investigation] = None
    resolved_prod_id = payload.product_identifier
    resolved_decl_source = payload.declaration_source or "Manual entry"

    if payload.investigation_id is not None:
        inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Selected investigation not found.")
        _assert_investigation_access(inv, current_user)
        ctx = resolve_investigation_quantity_context(inv, db)
        if not resolved_prod_id:
            resolved_prod_id = ctx["product"].get("barcode") or inv.investigation_code
        if not payload.declaration_source:
            resolved_decl_source = ctx["product"].get("declaration_source") or "Manual entry"

    try:
        res = verify_physical_quantity(
            declared_net_quantity=payload.declared_net_quantity,
            measurement_unit=payload.measurement_unit,
            measured_gross_weight=payload.measured_gross_weight,
            packaging_tare_weight=payload.packaging_tare_weight,
            measured_net_weight=payload.measured_net_weight,
            instrument_details=payload.instrument_details,
            measurement_uncertainty=payload.measurement_uncertainty,
            measurement_basis=payload.measurement_basis,
            volume_density_g_per_ml=payload.volume_density_g_per_ml,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    stored_net = res["measured_net_weight"] if res["measured_net_weight"] is not None else 0.0
    qm = QuantityMeasurement(
        investigation_id=payload.investigation_id,
        product_identifier=resolved_prod_id,
        declared_net_quantity=res["declared_net_quantity"],
        declaration_source=resolved_decl_source,
        measurement_unit=res["measurement_unit"],
        measured_gross_weight=payload.measured_gross_weight,
        packaging_tare_weight=payload.packaging_tare_weight,
        measured_net_weight=stored_net,
        volume_density_g_per_ml=payload.volume_density_g_per_ml,
        absolute_difference=res["absolute_difference"],
        quantity_shortage=res["quantity_shortage"],
        percentage_difference=res["percentage_difference"],
        applicable_tolerance=res["applicable_tolerance"],
        is_within_tolerance=res["is_within_tolerance"],
        evaluation_status=res["evaluation_status"],
        applicable_rule=res["applicable_rule"],
        measurement_evidence=res["measurement_evidence"],
        evaluation_payload={
            "base_unit": res["base_unit"],
            "declared_base_value": res["declared_base_value"],
            "measured_base_value": res["measured_base_value"],
            "shortage_percentage": res["shortage_percentage"],
            "measurement_evidence": res["measurement_evidence"],
            "measurement_basis": res["measurement_basis"],
            "density_conversion_applied": res["density_conversion_applied"],
        },
        instrument_details=res["instrument_details"],
        measurement_uncertainty=res["measurement_uncertainty"],
        disclaimer=res["disclaimer"],
    )
    db.add(qm)
    db.commit()
    db.refresh(qm)
    log_audit(
        db,
        "quantity_verify",
        "quantity_measurement",
        qm.id,
        current_user.id,
        {
            "investigation_id": payload.investigation_id,
            "evaluation_status": res["evaluation_status"],
            "within_tolerance": res["is_within_tolerance"],
        },
        request,
    )
    return {
        **res,
        "measurement_id": qm.id,
        "investigation_id": qm.investigation_id,
        "product_identifier": qm.product_identifier,
        "declaration_source": qm.declaration_source,
        "measured_gross_weight": qm.measured_gross_weight,
        "packaging_tare_weight": qm.packaging_tare_weight,
        "created_at": qm.created_at.isoformat() if qm.created_at else None,
    }


@router.get("/api/analytics/dashboard")
def dashboard_analytics(
    include_demo: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role_name = current_user.role.name if current_user.role else "consumer"
    return compute_dashboard_analytics(db, include_demo=include_demo, user_id=current_user.id, role_name=role_name)


@router.get("/api/analytics/predictive")
def predictive_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_predictive_intelligence(db)


@router.post("/api/stress-tests/run")
def run_stress_test_endpoint(
    payload: StressTestRunRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = run_stress_test_pipeline(
        db=db,
        mutations=payload.mutations,
        base_product_name=payload.base_product_name,
        base_category=payload.base_category,
    )
    row = StressTestResult(
        run_code=res["run_code"],
        selected_mutations=res["selected_mutations"],
        synthetic_image_path=res["synthetic_image_path"],
        ocr_cer=res["ocr_cer"],
        field_precision=res["field_precision"],
        field_recall=res["field_recall"],
        classification_correct=res["classification_correct"],
        violation_precision=res["violation_precision"],
        violation_recall=res["violation_recall"],
        false_positive_rate=res["false_positive_rate"],
        false_negative_rate=res["false_negative_rate"],
        processing_time_ms=res["processing_time_ms"],
        ground_truth=res["ground_truth"],
        detected_output=res["detected_output"],
    )
    db.add(row)
    db.commit()
    log_audit(db, "run_stress_test", "stress_test", res["run_code"], current_user.id, {"mutations": payload.mutations}, request)
    return res


@router.get("/api/stress-tests/history")
def stress_test_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(StressTestResult).order_by(StressTestResult.created_at.desc()).limit(20).all()
    return [
        {
            "id": r.id,
            "run_code": r.run_code,
            "selected_mutations": r.selected_mutations,
            "ocr_cer": r.ocr_cer,
            "field_precision": r.field_precision,
            "field_recall": r.field_recall,
            "classification_correct": r.classification_correct,
            "violation_precision": r.violation_precision,
            "violation_recall": r.violation_recall,
            "false_positive_rate": r.false_positive_rate,
            "false_negative_rate": r.false_negative_rate,
            "processing_time_ms": r.processing_time_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/api/reports/generate")
def generate_report_endpoint(
    payload: ReportGenerateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    role_name = current_user.role.name if current_user.role else "consumer"
    rtype = payload.report_type
    if rtype == "inspector_reviewed" and role_name not in ("inspector", "admin"):
        raise HTTPException(status_code=403, detail="Only authorized inspectors or admins can issue inspector-reviewed reports.")

    report_code = f"REP-{uuid.uuid4().hex[:8].upper()}"
    verification_token = uuid.uuid4().hex[:16].upper()
    out_path = settings.report_path / f"{report_code}.pdf"

    latest_cls = inv.classifications[-1] if inv.classifications else None
    cat = (latest_cls.confirmed_category or latest_cls.predicted_category) if latest_cls else "Unclassified"

    decls_list = [
        {
            "field_key": d.field_key,
            "field_label": d.field_label,
            "extracted_value": d.extracted_value,
            "confidence": d.confidence,
            "source_side": d.source_side,
            "is_manually_corrected": d.is_manually_corrected,
        }
        for d in inv.declarations
    ]
    decls_map = {d.field_key: d.extracted_value for d in inv.declarations}
    bc = inv.barcode_lookups[-1] if inv.barcode_lookups else None
    ecom = inv.ecommerce_evidences[-1] if inv.ecommerce_evidences else None
    rec = inv.receipts[-1] if inv.receipts else None

    quad = run_quad_layer_comparison(
        decls_map,
        {"is_available": bc.is_available, "is_simulated": bc.is_simulated, "source_name": bc.source_name, "product_name": bc.product_name, "brand": bc.brand, "quantity": bc.quantity, "country_of_origin": bc.country_of_origin, "raw_payload": bc.raw_payload} if bc else None,
        {"platform_name": ecom.platform_name, "product_title": ecom.product_title, "listed_mrp": ecom.listed_mrp, "listed_selling_price": ecom.listed_selling_price, "listed_net_quantity": ecom.listed_net_quantity, "listed_manufacturer": ecom.listed_manufacturer, "listed_country_of_origin": ecom.listed_country_of_origin} if ecom else None,
        {"retailer_name": rec.retailer_name, "product_description": rec.product_description, "quantity": rec.quantity, "unit_price": rec.unit_price, "total_amount": rec.total_amount} if rec else None,
    )

    findings_list = [
        {
            "rule_code": f.rule_code,
            "rule_version": f.rule_version,
            "government_authority": getattr(f, "government_authority", None),
            "regulation_name": getattr(f, "regulation_name", None),
            "official_source_url": getattr(f, "official_source_url", None),
            "official_document_ref": getattr(f, "official_document_ref", None),
            "supporting_evidence": getattr(f, "supporting_evidence", None),
            "what_was_checked": f.what_was_checked,
            "extracted_value": f.extracted_value,
            "legal_reference": f.legal_reference,
            "status": f.status,
            "status_display": f.status_display,
            "compliance_status": f.compliance_status,
            "explanation": f.explanation,
        }
        for f in inv.findings
    ]
    qty_list = [_serialize_measurement_row(qm) for qm in inv.quantity_measurements]
    lic_checks = inspect_official_licenses_for_investigation(inv, db).get("checks", [])
    forensics_list = [
        {"indicator_type": fr.indicator_type, "confidence": fr.confidence, "description": fr.description}
        for fr in inv.forensics
    ]
    reviews_list = [
        {"decision": rv.decision, "rationale": rv.rationale}
        for rv in inv.reviews
    ]

    images_list = [
        {"side": im.side, "file_path": im.file_path, "quality_score": im.quality_score}
        for im in inv.images
    ]

    sha256_sum = generate_investigation_pdf(
        output_path=out_path,
        investigation={
            "investigation_code": inv.investigation_code,
            "title": inv.title,
            "barcode": inv.barcode,
            "category": cat,
            "overall_status": inv.overall_status,
            "declaration_coverage": inv.declaration_coverage,
            "is_demo": inv.is_demo,
        },
        declarations=decls_list,
        findings=findings_list,
        quad_comparison=quad,
        forensics=forensics_list,
        reviews=reviews_list,
        report_code=report_code,
        report_type=rtype,
        verification_token=verification_token,
        images=images_list,
        quantity_measurements=qty_list,
        official_licenses=lic_checks,
    )

    rep = GeneratedReport(
        report_code=report_code,
        investigation_id=inv.id,
        generated_by_user_id=current_user.id,
        report_type=rtype,
        file_path=str(out_path),
        sha256_checksum=sha256_sum,
        rule_versions_used=sorted({f.rule_version for f in inv.findings}),
        verification_token=verification_token,
    )
    db.add(rep)
    db.commit()
    db.refresh(rep)
    log_audit(db, "generate_report", "report", rep.id, current_user.id, {"report_code": report_code, "sha256": sha256_sum}, request)

    return {
        "id": rep.id,
        "report_code": rep.report_code,
        "report_type": rep.report_type,
        "sha256_checksum": rep.sha256_checksum,
        "verification_token": rep.verification_token,
        "download_url": f"/api/reports/{rep.id}/download",
        "created_at": rep.created_at.isoformat() if rep.created_at else None,
    }


@router.get("/api/reports")
def list_reports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reps = db.query(GeneratedReport).order_by(GeneratedReport.created_at.desc()).all()
    out = []
    for r in reps:
        inv = db.query(Investigation).filter(Investigation.id == r.investigation_id).first()
        role_name = current_user.role.name if current_user.role else "consumer"
        if role_name == "consumer" and inv and inv.user_id != current_user.id and not inv.is_demo:
            continue
        out.append({
            "id": r.id,
            "report_code": r.report_code,
            "investigation_id": r.investigation_id,
            "investigation_code": inv.investigation_code if inv else None,
            "investigation_title": inv.title if inv else None,
            "report_type": r.report_type,
            "sha256_checksum": r.sha256_checksum,
            "verification_token": r.verification_token,
            "download_url": f"/api/reports/{r.id}/download",
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return out


@router.get("/api/reports/{report_id}")
def get_report_metadata(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rep = db.query(GeneratedReport).filter(GeneratedReport.id == report_id).first()
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    return {
        "id": rep.id,
        "report_code": rep.report_code,
        "investigation_id": rep.investigation_id,
        "report_type": rep.report_type,
        "sha256_checksum": rep.sha256_checksum,
        "verification_token": rep.verification_token,
        "rule_versions_used": rep.rule_versions_used,
        "download_url": f"/api/reports/{rep.id}/download",
        "created_at": rep.created_at.isoformat() if rep.created_at else None,
    }


@router.get("/api/reports/{report_id}/download")
def download_report_pdf(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rep = db.query(GeneratedReport).filter(GeneratedReport.id == report_id).first()
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    inv = db.query(Investigation).filter(Investigation.id == rep.investigation_id).first()
    role_name = current_user.role.name if current_user.role else "consumer"
    if role_name == "consumer" and inv and inv.user_id != current_user.id and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Access denied to this report.")
    fpath = Path(rep.file_path)
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Report file missing from storage.")
    return FileResponse(path=str(fpath), media_type="application/pdf", filename=f"{rep.report_code}.pdf")


@router.get("/api/reports/verify/{token}")
def verify_report_token(token: str, db: Session = Depends(get_db)):
    """Authorized verification endpoint exposing ONLY non-PII authenticity/checksum status."""
    rep = db.query(GeneratedReport).filter(GeneratedReport.verification_token == token).first()
    if not rep:
        raise HTTPException(status_code=404, detail="Verification token not found.")
    return {
        "verified": True,
        "report_code": rep.report_code,
        "report_type": rep.report_type,
        "sha256_checksum": rep.sha256_checksum,
        "generated_at": rep.created_at.isoformat() if rep.created_at else None,
        "privacy_notice": "No private consumer or inspection details are exposed via public verification.",
    }


@router.get("/api/demo/scenarios")
def list_demo_scenarios(db: Session = Depends(get_db)):
    demos = (
        db.query(Investigation)
        .filter(Investigation.is_demo == True, Investigation.demo_scenario.isnot(None))  # noqa: E712
        .order_by(Investigation.id.asc())
        .all()
    )
    return {
        "notice": "Simulated Hackathon Demonstration Scenarios using synthetic product labels and clearly labeled demo catalog data.",
        "scenarios": [
            {
                "id": d.id,
                "investigation_code": d.investigation_code,
                "title": d.title,
                "barcode": d.barcode,
                "demo_scenario": d.demo_scenario,
                "overall_status": d.overall_status,
                "declaration_coverage": d.declaration_coverage,
            }
            for d in demos
        ],
    }


@router.get("/api/files/uploads/{filename}")
def serve_uploaded_image(filename: str):
    # Prevent path traversal
    safe_name = Path(filename).name
    target = (settings.upload_path / safe_name).resolve()
    upload_root = settings.upload_path.resolve()
    if not str(target).startswith(str(upload_root)) or not target.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path=str(target))
