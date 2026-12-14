import hashlib
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    BarcodeLookupResult,
    ComplianceFinding,
    DigitalFingerprint,
    ExtractedDeclaration,
    ForensicFinding,
    InspectionImage,
    Investigation,
    OCRResult,
    Product,
    ProductBatch,
    ProductClassification,
    User,
)
from app.schemas import (
    ClassificationConfirmRequest,
    DeclarationCorrectionRequest,
    InvestigationCreateRequest,
)
from app.security import get_current_user, log_audit, validate_image_bytes
from app.services.autonomous_agent import determine_next_action
from app.services.barcode_recovery_service import recover_barcode_from_image
from app.services.barcode_service import lookup_barcode
from app.services.classifier import classify_product
from app.services.forensics_service import analyze_label_forensics
from app.services.image_quality import compute_perceptual_hash
from app.services.adaptive_ocr_service import run_adaptive_multipass_ocr
from app.services.official_verification_service import inspect_official_licenses_for_investigation
from app.services.quad_verifier import run_quad_layer_comparison
from app.services.rule_engine import FIELD_LABELS, evaluate_compliance
import cv2

settings = get_settings()
router = APIRouter(tags=["Investigations"])


def _serialize_investigation_detail(inv: Investigation, db: Session) -> Dict[str, Any]:
    decls_map = {d.field_key: d.extracted_value for d in inv.declarations}
    latest_cls = inv.classifications[-1] if inv.classifications else None
    latest_bc = inv.barcode_lookups[-1] if inv.barcode_lookups else None
    latest_ecom = inv.ecommerce_evidences[-1] if inv.ecommerce_evidences else None
    latest_rec = inv.receipts[-1] if inv.receipts else None

    cls_dict = (
        {
            "predicted_category": latest_cls.predicted_category,
            "confidence": latest_cls.confidence,
            "alternative_categories": latest_cls.alternative_categories,
            "supporting_evidence": latest_cls.supporting_evidence,
            "manually_confirmed": latest_cls.manually_confirmed,
            "confirmed_category": latest_cls.confirmed_category,
            "needs_manual_confirmation": latest_cls.confidence < 0.65 and not latest_cls.manually_confirmed,
        }
        if latest_cls
        else {}
    )

    imgs_list = [
        {
            "id": im.id,
            "side": im.side,
            "url": f"/api/files/uploads/{Path(im.file_path).name}",
            "original_filename": im.original_filename,
            "width": im.width,
            "height": im.height,
            "quality_score": im.quality_score,
            "quality_metrics": im.quality_metrics,
            "is_readable": im.is_readable,
            "perceptual_hash": im.perceptual_hash,
            "created_at": im.created_at.isoformat() if im.created_at else None,
        }
        for im in inv.images
    ]
    findings_list = [
        {
            "id": f.id,
            "rule_code": f.rule_code,
            "rule_version": f.rule_version,
            "government_authority": getattr(f, "government_authority", None),
            "regulation_name": getattr(f, "regulation_name", None),
            "official_source_url": getattr(f, "official_source_url", None),
            "official_document_ref": getattr(f, "official_document_ref", None),
            "supporting_evidence": getattr(f, "supporting_evidence", None),
            "what_was_checked": f.what_was_checked,
            "extracted_value": f.extracted_value,
            "expected_requirement": f.expected_requirement,
            "legal_reference": f.legal_reference,
            "status": f.status,
            "compliance_status": f.compliance_status,
            "status_display": f.status_display,
            "severity": f.severity,
            "ocr_confidence": f.ocr_confidence,
            "evidence_image_side": f.evidence_image_side,
            "explanation": f.explanation,
            "suggested_correction": f.suggested_correction,
        }
        for f in inv.findings
    ]
    forensics_list = [
        {
            "id": fr.id,
            "image_id": fr.image_id,
            "indicator_type": fr.indicator_type,
            "description": fr.description,
            "bbox": fr.bbox,
            "confidence": fr.confidence,
            "metrics": fr.metrics,
            "recommended_next_step": fr.recommended_next_step,
            "verification_status": fr.verification_status,
        }
        for fr in inv.forensics
    ]
    reviews_list = [
        {
            "id": rv.id,
            "finding_id": rv.finding_id,
            "decision": rv.decision,
            "rationale": rv.rationale,
            "created_at": rv.created_at.isoformat() if rv.created_at else None,
        }
        for rv in inv.reviews
    ]

    bc_dict = (
        {
            "barcode": latest_bc.barcode,
            "barcode_format": latest_bc.barcode_format,
            "source_name": latest_bc.source_name,
            "is_available": latest_bc.is_available,
            "is_simulated": latest_bc.is_simulated,
            "product_name": latest_bc.product_name,
            "brand": latest_bc.brand,
            "category": latest_bc.category,
            "quantity": latest_bc.quantity,
            "ingredients_text": latest_bc.ingredients_text,
            "country_of_origin": latest_bc.country_of_origin,
            "raw_payload": latest_bc.raw_payload,
            "fetched_at": latest_bc.fetched_at.isoformat() if latest_bc.fetched_at else None,
        }
        if latest_bc
        else None
    )
    ecom_dict = (
        {
            "id": latest_ecom.id,
            "platform_name": latest_ecom.platform_name,
            "listing_url": latest_ecom.listing_url,
            "product_title": latest_ecom.product_title,
            "listed_mrp": latest_ecom.listed_mrp,
            "listed_selling_price": latest_ecom.listed_selling_price,
            "listed_net_quantity": latest_ecom.listed_net_quantity,
            "listed_manufacturer": latest_ecom.listed_manufacturer,
            "listed_country_of_origin": latest_ecom.listed_country_of_origin,
            "source_type": latest_ecom.source_type,
        }
        if latest_ecom
        else None
    )
    rec_dict = (
        {
            "id": latest_rec.id,
            "retailer_name": latest_rec.retailer_name,
            "purchase_date": latest_rec.purchase_date,
            "product_description": latest_rec.product_description,
            "quantity": latest_rec.quantity,
            "unit_price": latest_rec.unit_price,
            "discount": latest_rec.discount,
            "tax_amount": latest_rec.tax_amount,
            "total_amount": latest_rec.total_amount,
            "redacted_fields": latest_rec.redacted_fields,
        }
        if latest_rec
        else None
    )

    agent_state = determine_next_action(
        investigation={"id": inv.id, "status": inv.status},
        images=imgs_list,
        declarations=decls_map,
        classification=cls_dict,
        barcode_lookups=[bc_dict] if bc_dict else [],
        ecommerce_evidences=[ecom_dict] if ecom_dict else [],
        receipts=[rec_dict] if rec_dict else [],
        findings=findings_list,
        forensics=forensics_list,
        reviews=reviews_list,
    )

    quad = run_quad_layer_comparison(decls_map, bc_dict, ecom_dict, rec_dict)

    return {
        "id": inv.id,
        "investigation_code": inv.investigation_code,
        "title": inv.title,
        "barcode": inv.barcode,
        "package_shape": inv.package_shape,
        "status": inv.status,
        "agent_stage": agent_state["current_stage"],
        "overall_status": inv.overall_status,
        "declaration_coverage": inv.declaration_coverage,
        "average_ocr_confidence": inv.average_ocr_confidence,
        "processing_time_ms": inv.processing_time_ms,
        "is_demo": inv.is_demo,
        "demo_scenario": inv.demo_scenario,
        "product_id": inv.product_id,
        "notes": inv.notes,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
        "images": imgs_list,
        "ocr_results": [
            {
                "id": o.id,
                "image_id": o.image_id,
                "engine": o.engine,
                "language": o.language,
                "raw_text": o.raw_text,
                "regions": o.regions,
                "average_confidence": o.average_confidence,
                "processing_time_ms": o.processing_time_ms,
            }
            for o in inv.ocr_results
        ],
        "declarations": [
            {
                "id": d.id,
                "field_key": d.field_key,
                "field_label": d.field_label,
                "extracted_value": d.extracted_value,
                "original_ocr_value": d.original_ocr_value,
                "confidence": d.confidence,
                "source_side": d.source_side,
                "bbox": d.bbox,
                "is_manually_corrected": d.is_manually_corrected,
                "audit_history": d.audit_history,
            }
            for d in inv.declarations
        ],
        "classification": cls_dict,
        "barcode_lookup": bc_dict,
        "ecommerce_evidence": ecom_dict,
        "receipt": rec_dict,
        "quad_comparison": quad,
        "findings": findings_list,
        "official_licenses": inspect_official_licenses_for_investigation(inv, db),
        "forensics": forensics_list,
        "reviews": reviews_list,
        "agent": agent_state,
        "quantity_measurements": [
            {
                "id": qm.id,
                "product_identifier": qm.product_identifier,
                "declared_net_quantity": qm.declared_net_quantity,
                "declaration_source": qm.declaration_source,
                "measurement_unit": qm.measurement_unit,
                "measured_gross_weight": qm.measured_gross_weight,
                "packaging_tare_weight": qm.packaging_tare_weight,
                "measured_net_weight": qm.measured_net_weight,
                "volume_density_g_per_ml": qm.volume_density_g_per_ml,
                "absolute_difference": qm.absolute_difference,
                "quantity_shortage": qm.quantity_shortage,
                "percentage_difference": qm.percentage_difference,
                "applicable_tolerance": qm.applicable_tolerance,
                "is_within_tolerance": qm.is_within_tolerance,
                "evaluation_status": qm.evaluation_status,
                "applicable_rule": qm.applicable_rule,
                "measurement_evidence": qm.measurement_evidence,
                "instrument_details": qm.instrument_details,
                "measurement_uncertainty": qm.measurement_uncertainty,
                "disclaimer": qm.disclaimer,
                "created_at": qm.created_at.isoformat() if qm.created_at else None,
            }
            for qm in inv.quantity_measurements
        ],
        "reports": [
            {
                "id": rp.id,
                "report_code": rp.report_code,
                "report_type": rp.report_type,
                "sha256_checksum": rp.sha256_checksum,
                "verification_token": rp.verification_token,
                "created_at": rp.created_at.isoformat() if rp.created_at else None,
            }
            for rp in inv.reports
        ],
    }


@router.post("/api/investigations", status_code=status.HTTP_201_CREATED)
async def create_investigation(
    payload: InvestigationCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    code = f"INV-{uuid.uuid4().hex[:8].upper()}"
    product_id = None
    bc_res = None

    if payload.barcode:
        bc_res = await lookup_barcode(payload.barcode, db=db)
        existing_prod = db.query(Product).filter(Product.barcode == bc_res["barcode"]).first()
        if existing_prod:
            product_id = existing_prod.id
        elif bc_res.get("product_name"):
            new_prod = Product(
                barcode=bc_res["barcode"],
                name=bc_res["product_name"],
                brand=bc_res.get("brand"),
                category=bc_res.get("category") or payload.category_hint or "Other packaged goods",
                country_of_origin=bc_res.get("country_of_origin"),
                package_shape=payload.package_shape,
            )
            db.add(new_prod)
            db.flush()
            product_id = new_prod.id

    inv = Investigation(
        investigation_code=code,
        user_id=current_user.id,
        product_id=product_id,
        title=payload.title.strip(),
        barcode=payload.barcode.strip() if payload.barcode else None,
        package_shape=payload.package_shape,
        status="collecting_evidence",
        agent_stage="OBSERVE",
        is_demo=current_user.is_demo,
        notes=payload.notes,
    )
    db.add(inv)
    db.flush()

    if bc_res:
        db.add(BarcodeLookupResult(
            investigation_id=inv.id,
            barcode=bc_res["barcode"],
            barcode_format=bc_res["barcode_format"],
            source_name=bc_res["source_name"],
            is_available=bc_res["is_available"],
            is_simulated=bc_res["is_simulated"],
            product_name=bc_res.get("product_name"),
            brand=bc_res.get("brand"),
            category=bc_res.get("category"),
            quantity=bc_res.get("quantity"),
            ingredients_text=bc_res.get("ingredients_text"),
            country_of_origin=bc_res.get("country_of_origin"),
            raw_payload=bc_res.get("raw_payload") or {},
        ))

    if payload.category_hint:
        db.add(ProductClassification(
            investigation_id=inv.id,
            predicted_category=payload.category_hint,
            confidence=0.6,
            supporting_evidence=["User-selected initial category hint"],
            method="user-hint",
        ))

    db.commit()
    db.refresh(inv)
    log_audit(db, "create_investigation", "investigation", inv.id, current_user.id, {"code": code}, request)
    return _serialize_investigation_detail(inv, db)


@router.get("/api/investigations")
def list_investigations(
    include_demo: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role_name = current_user.role.name if current_user.role else "consumer"
    q = db.query(Investigation)
    if current_user.is_demo:
        # Demo users only see demo records (never live non-demo records)
        q = q.filter(Investigation.is_demo == True)  # noqa: E712
    elif role_name == "consumer":
        if include_demo:
            q = q.filter((Investigation.user_id == current_user.id) | (Investigation.is_demo == True))  # noqa: E712
        else:
            q = q.filter(Investigation.user_id == current_user.id, Investigation.is_demo == False)  # noqa: E712
    elif not include_demo:
        q = q.filter(Investigation.is_demo == False)  # noqa: E712

    items = q.order_by(Investigation.created_at.desc()).all()
    return [
        {
            "id": i.id,
            "investigation_code": i.investigation_code,
            "title": i.title,
            "barcode": i.barcode,
            "package_shape": i.package_shape,
            "status": i.status,
            "agent_stage": i.agent_stage,
            "overall_status": i.overall_status,
            "declaration_coverage": i.declaration_coverage,
            "average_ocr_confidence": i.average_ocr_confidence,
            "is_demo": i.is_demo,
            "demo_scenario": i.demo_scenario,
            "images_count": len(i.images),
            "findings_count": len(i.findings),
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in items
    ]


@router.get("/api/investigations/{investigation_id}")
def get_investigation(
    investigation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    role_name = current_user.role.name if current_user.role else "consumer"
    if current_user.is_demo and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Demo accounts cannot access live non-demo records.")
    if role_name == "consumer" and inv.user_id != current_user.id and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Access denied to another user's private investigation.")
    return _serialize_investigation_detail(inv, db)


@router.post("/api/investigations/{investigation_id}/images")
async def upload_investigation_image(
    investigation_id: int,
    request: Request,
    side: str = Form("front"),
    language: str = Form("en"),
    mode: str = Form("smart"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    t0 = time.perf_counter()
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    role_name = current_user.role.name if current_user.role else "consumer"
    if role_name == "consumer" and inv.user_id != current_user.id and not inv.is_demo:
        raise HTTPException(status_code=403, detail="Not permitted to modify this investigation.")

    content = await file.read()
    ext = validate_image_bytes(content, file.filename or "label.jpg", file.content_type or "")

    filename = f"inv_{inv.id}_{side}_{uuid.uuid4().hex[:8]}{ext}"
    save_path = settings.upload_path / filename
    save_path.write_bytes(content)

    # 1. Barcode recovery + different-product guard for multi-image uploads
    orig_img = cv2.imread(str(save_path))
    if orig_img is not None:
        bc_rec = recover_barcode_from_image(orig_img)
        if bc_rec.get("detected") and bc_rec.get("barcode"):
            if inv.barcode:
                from app.services.gtin_validation_service import are_gtins_equivalent
                if not are_gtins_equivalent(inv.barcode, bc_rec["barcode"]):
                    try:
                        save_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Uploaded image barcode ({bc_rec['barcode']}) does not match the product "
                            f"already under investigation ({inv.barcode}). Please verify you are inspecting the same product."
                        ),
                    )
            else:
                bc_res = await lookup_barcode(bc_rec["barcode"], bc_rec.get("barcode_format"), db=db)
                inv.barcode = bc_res["barcode"]
                db.add(BarcodeLookupResult(
                    investigation_id=inv.id,
                    barcode=bc_res["barcode"],
                    barcode_format=bc_res["barcode_format"],
                    source_name=bc_res["source_name"],
                    is_available=bc_res["is_available"],
                    is_simulated=bc_res["is_simulated"],
                    product_name=bc_res.get("product_name"),
                    brand=bc_res.get("brand"),
                    category=bc_res.get("category"),
                    quantity=bc_res.get("quantity"),
                    ingredients_text=bc_res.get("ingredients_text"),
                    country_of_origin=bc_res.get("country_of_origin"),
                    raw_payload=bc_res.get("raw_payload") or {},
                ))
                db.flush()

    bc_latest = inv.barcode_lookups[-1] if inv.barcode_lookups else None
    bc_dict = (
        {
            "is_available": bc_latest.is_available,
            "is_simulated": bc_latest.is_simulated,
            "source_name": bc_latest.source_name,
            "product_name": bc_latest.product_name,
            "brand": bc_latest.brand,
            "category": bc_latest.category,
            "quantity": bc_latest.quantity,
            "ingredients_text": bc_latest.ingredients_text,
            "country_of_origin": bc_latest.country_of_origin,
        }
        if bc_latest
        else None
    )

    # 2. Adaptive enhancement + Multi-Pass OCR (never stops on low quality score)
    ocr_res = run_adaptive_multipass_ocr(
        image_path=str(save_path),
        mode=mode,
        language=language,
        barcode_data=bc_dict,
    )
    enh_filename = f"inv_{inv.id}_{side}_enh_{uuid.uuid4().hex[:8]}.png"
    enh_path = settings.upload_path / enh_filename
    if ocr_res.get("enhanced_image") is not None:
        cv2.imwrite(str(enh_path), ocr_res["enhanced_image"])

    qm = dict(ocr_res["original_quality"])
    qm["enhanced_image_url"] = f"/api/files/uploads/{enh_filename}"
    qm["enhanced_quality_score"] = ocr_res["enhanced_quality"].get("quality_score")
    qm["applied_enhancements"] = ocr_res["applied_enhancements"]
    phash = compute_perceptual_hash(str(save_path))

    img_row = InspectionImage(
        investigation_id=inv.id,
        side=side.lower(),
        file_path=str(save_path),
        original_filename=file.filename or filename,
        mime_type=file.content_type or "image/jpeg",
        file_size_bytes=len(content),
        width=qm["width"],
        height=qm["height"],
        quality_score=qm["quality_score"],
        quality_metrics=qm,
        is_readable=qm["is_readable"] or len(ocr_res["extracted_fields"]) > 0,
        perceptual_hash=phash,
    )
    db.add(img_row)
    db.flush()

    ocr_row = OCRResult(
        investigation_id=inv.id,
        image_id=img_row.id,
        engine=ocr_res["engine"],
        language=language,
        raw_text=ocr_res["raw_text"],
        regions=ocr_res["regions"],
        average_confidence=ocr_res["average_confidence"],
        processing_time_ms=ocr_res["processing_time_ms"],
    )
    db.add(ocr_row)

    # 3. Merge structured declarations (preserving manual corrections & original OCR value)
    existing_decls = {d.field_key: d for d in inv.declarations}
    for fk, fdata in ocr_res["extracted_fields"].items():
        if fk in existing_decls:
            ed = existing_decls[fk]
            if not ed.is_manually_corrected and fdata["confidence"] >= (ed.confidence or 0.0):
                ed.extracted_value = fdata["value"]
                ed.original_ocr_value = fdata.get("original_raw_value", fdata["value"])
                ed.confidence = fdata["confidence"]
                ed.source_side = side.lower()
                ed.bbox = fdata.get("bbox")
        else:
            db.add(ExtractedDeclaration(
                investigation_id=inv.id,
                field_key=fk,
                field_label=fdata["field_label"],
                extracted_value=fdata["value"],
                original_ocr_value=fdata.get("original_raw_value", fdata["value"]),
                confidence=fdata["confidence"],
                source_side=side.lower(),
                bbox=fdata.get("bbox"),
            ))
    db.flush()

    # 4. Run product classification across combined OCR text
    db.refresh(inv)
    all_ocr_text = "\n".join(o.raw_text for o in inv.ocr_results)
    decls_flat = {d.field_key: d.extracted_value for d in inv.declarations}
    cls_pred = classify_product(all_ocr_text, decls_flat, bc_dict or {}, str(save_path))
    db.add(ProductClassification(
        investigation_id=inv.id,
        predicted_category=cls_pred["predicted_category"],
        confidence=cls_pred["confidence"],
        alternative_categories=cls_pred["alternative_categories"],
        supporting_evidence=cls_pred["supporting_evidence"],
        method=cls_pred["method"],
    ))

    # 5. Run Label Forensics
    forensic_items = analyze_label_forensics(str(save_path), ocr_res["regions"])
    for fr in forensic_items:
        db.add(ForensicFinding(
            investigation_id=inv.id,
            image_id=img_row.id,
            indicator_type=fr["indicator_type"],
            description=fr["description"],
            bbox=fr["bbox"],
            confidence=fr["confidence"],
            metrics=fr["metrics"],
            recommended_next_step=fr["recommended_next_step"],
            verification_status=fr["verification_status"],
        ))

    confs = [o.average_confidence for o in inv.ocr_results if o.average_confidence > 0]
    inv.average_ocr_confidence = round(sum(confs) / len(confs), 3) if confs else 0.0
    inv.processing_time_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    inv.status = "analyzing"

    db.commit()
    db.refresh(inv)
    log_audit(
        db,
        "upload_image",
        "investigation",
        inv.id,
        current_user.id,
        {"side": side, "quality_score": qm["quality_score"], "enhancements": qm["applied_enhancements"]},
        request,
    )
    return _serialize_investigation_detail(inv, db)


@router.patch("/api/investigations/{investigation_id}/declarations")
def update_declaration(
    investigation_id: int,
    payload: DeclarationCorrectionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    decl = (
        db.query(ExtractedDeclaration)
        .filter(ExtractedDeclaration.investigation_id == inv.id, ExtractedDeclaration.field_key == payload.field_key)
        .first()
    )
    if decl:
        history = list(decl.audit_history or [])
        history.append({
            "previous_value": decl.extracted_value,
            "new_value": payload.new_value,
            "reason": payload.reason,
            "user_id": current_user.id,
        })
        decl.extracted_value = payload.new_value
        decl.is_manually_corrected = True
        decl.corrected_by_user_id = current_user.id
        decl.audit_history = history
    else:
        db.add(ExtractedDeclaration(
            investigation_id=inv.id,
            field_key=payload.field_key,
            field_label=FIELD_LABELS.get(payload.field_key, payload.field_key.replace("_", " ").title()),
            extracted_value=payload.new_value,
            original_ocr_value=None,
            confidence=1.0,
            source_side="manual",
            is_manually_corrected=True,
            corrected_by_user_id=current_user.id,
            audit_history=[{"previous_value": None, "new_value": payload.new_value, "reason": payload.reason, "user_id": current_user.id}],
        ))
    db.commit()
    db.refresh(inv)
    log_audit(db, "correct_declaration", "investigation", inv.id, current_user.id, payload.model_dump(), request)
    return _serialize_investigation_detail(inv, db)


@router.post("/api/investigations/{investigation_id}/classification/confirm")
def confirm_classification(
    investigation_id: int,
    payload: ClassificationConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    latest = inv.classifications[-1] if inv.classifications else None
    if latest:
        latest.manually_confirmed = True
        latest.confirmed_category = payload.confirmed_category
    else:
        db.add(ProductClassification(
            investigation_id=inv.id,
            predicted_category=payload.confirmed_category,
            confidence=1.0,
            supporting_evidence=["Manually confirmed by user"],
            method="manual-confirmation",
            manually_confirmed=True,
            confirmed_category=payload.confirmed_category,
        ))
    db.commit()
    db.refresh(inv)
    return _serialize_investigation_detail(inv, db)


@router.post("/api/investigations/{investigation_id}/evaluate")
def evaluate_investigation(
    investigation_id: int,
    request: Request,
    rule_version_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    t0 = time.perf_counter()
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    latest_cls = inv.classifications[-1] if inv.classifications else None
    category = (latest_cls.confirmed_category or latest_cls.predicted_category) if latest_cls else "Other packaged goods"

    decls_flat = {d.field_key: d.extracted_value for d in inv.declarations}
    confs_flat = {d.field_key: (d.confidence or 0.0) for d in inv.declarations}
    captured_sides = [im.side for im in inv.images]
    unreadable_fields = []
    if any(not im.is_readable for im in inv.images) and not decls_flat:
        unreadable_fields = ["mrp", "net_quantity", "manufacturer_name"]

    origin = (decls_flat.get("country_of_origin") or "").strip().lower()
    is_imported = bool(decls_flat.get("importer_details")) or (origin not in ("", "india")) or category == "Imported commodities"

    forensic_list = [
        {"indicator_type": fr.indicator_type, "description": fr.description, "confidence": fr.confidence}
        for fr in inv.forensics
    ]
    cls_conf = (latest_cls.confidence if latest_cls and not latest_cls.manually_confirmed else 1.0)

    res = evaluate_compliance(
        db=db,
        category=category,
        declarations=decls_flat,
        ocr_confidences=confs_flat,
        is_imported=is_imported,
        rule_version_date=rule_version_date,
        captured_sides=captured_sides,
        unreadable_fields=unreadable_fields,
        forensic_indicators=forensic_list,
        classification_confidence=cls_conf,
    )

    # Replace previous automated findings
    db.query(ComplianceFinding).filter(ComplianceFinding.investigation_id == inv.id).delete()
    for f in res["findings"]:
        db.add(ComplianceFinding(investigation_id=inv.id, **f))

    inv.overall_status = res["overall_status"]
    inv.declaration_coverage = res["declaration_coverage"]
    inv.status = "completed" if res["overall_status"] == "passed_evaluated_checks" else "review_pending"
    inv.processing_time_ms = round((inv.processing_time_ms or 0.0) + (time.perf_counter() - t0) * 1000.0, 1)

    # Record batch & digital fingerprint if product linked
    if inv.product_id:
        batch_no = decls_flat.get("batch_number") or "UNSPECIFIED"
        batch = db.query(ProductBatch).filter(ProductBatch.product_id == inv.product_id, ProductBatch.batch_number == batch_no).first()
        if batch:
            batch.observations_count += 1
        else:
            db.add(ProductBatch(
                product_id=inv.product_id,
                batch_number=batch_no,
                manufacturing_date=decls_flat.get("manufacturing_date"),
                expiry_date=decls_flat.get("expiry_date"),
                declared_net_quantity=decls_flat.get("net_quantity"),
                manufacturer_address=decls_flat.get("manufacturer_address"),
                observations_count=1,
                anomaly_flags=[f["what_was_checked"] for f in res["findings"] if f["status"] == "potential_violation"],
            ))
        fp_src = f"{inv.barcode or ''}|{decls_flat.get('product_name', '')}|{batch_no}"
        db.add(DigitalFingerprint(
            product_id=inv.product_id,
            investigation_id=inv.id,
            fingerprint_hash=hashlib.sha256(fp_src.encode()).hexdigest()[:32],
            barcode=inv.barcode,
            batch_number=batch_no,
            perceptual_hash=inv.images[-1].perceptual_hash if inv.images else None,
            snapshot_fields=decls_flat,
        ))

    db.commit()
    db.refresh(inv)
    log_audit(db, "evaluate_investigation", "investigation", inv.id, current_user.id, {"overall_status": inv.overall_status}, request)
    return _serialize_investigation_detail(inv, db)


@router.get("/api/investigations/{investigation_id}/next-action")
def get_next_action(
    investigation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    detail = _serialize_investigation_detail(inv, db)
    return detail["agent"]
