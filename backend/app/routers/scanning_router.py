import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
import cv2
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import BarcodeLookupResult, Investigation, User
from app.schemas import BarcodeLookupRequest
from app.security import get_current_user, log_audit, validate_image_bytes
from app.services.adaptive_ocr_service import run_adaptive_multipass_ocr
from app.services.barcode_recovery_service import recover_barcode_from_image
from app.services.barcode_service import lookup_barcode, search_products_by_name_brand
from app.services.classifier import classify_product
from app.services.forensics_service import analyze_label_forensics
from app.services.image_enhancement_service import enhance_image_adaptive
from app.services.image_quality_service import evaluate_image_quality
from app.services.ocr_pipeline import run_ocr
from app.services.product_aggregation_service import aggregate_product_sources
from app.services.product_field_extraction_service import extract_structured_fields
from app.services.product_lookup_service import lookup_product_barcode_first
from app.services.rule_engine import evaluate_compliance

settings = get_settings()
router = APIRouter(tags=["Scanning & AI"])


def _save_temp_upload(content: bytes, filename: str, content_type: str, prefix: str) -> tuple[str, Path]:
    ext = validate_image_bytes(content, filename or "scan.jpg", content_type or "")
    tmp_name = f"{prefix}_{uuid.uuid4().hex[:10]}{ext}"
    save_path = settings.upload_path / tmp_name
    save_path.write_bytes(content)
    return tmp_name, save_path


@router.post("/api/barcode/lookup")
async def barcode_lookup_endpoint(
    payload: BarcodeLookupRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = await lookup_barcode(payload.barcode, payload.barcode_format, db=db)
    if payload.investigation_id:
        inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
        if inv:
            inv.barcode = res["barcode"]
            existing = (
                db.query(BarcodeLookupResult)
                .filter(BarcodeLookupResult.investigation_id == inv.id, BarcodeLookupResult.barcode == res["barcode"])
                .first()
            )
            if not existing:
                db.add(BarcodeLookupResult(
                    investigation_id=inv.id,
                    barcode=res["barcode"],
                    barcode_format=res["barcode_format"],
                    source_name=res["source_name"],
                    is_available=res["is_available"],
                    is_simulated=res["is_simulated"],
                    product_name=res.get("product_name"),
                    brand=res.get("brand"),
                    category=res.get("category"),
                    quantity=res.get("quantity"),
                    ingredients_text=res.get("ingredients_text"),
                    country_of_origin=res.get("country_of_origin"),
                    raw_payload=res.get("raw_payload") or {},
                ))
            db.commit()
    return res


@router.post("/api/products/search")
async def search_products_endpoint(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await search_products_by_name_brand(
        product_name=str(payload.get("product_name") or ""),
        brand=str(payload.get("brand") or ""),
        category=str(payload.get("category") or ""),
        net_quantity=str(payload.get("net_quantity") or ""),
        db=db,
    )


@router.post("/api/image/analyze")
async def analyze_image_endpoint(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    tmp_name, save_path = _save_temp_upload(content, file.filename or "analyze.jpg", file.content_type or "", "ana")
    quality = evaluate_image_quality(str(save_path))
    return {
        "original_image_url": f"/api/files/uploads/{tmp_name}",
        "quality": quality,
    }


@router.post("/api/image/enhance")
async def enhance_image_endpoint(
    request: Request,
    mode: str = Form("smart"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    orig_name, orig_path = _save_temp_upload(content, file.filename or "enhance.jpg", file.content_type or "", "orig")
    orig_img = cv2.imread(str(orig_path))
    if orig_img is None:
        raise HTTPException(status_code=400, detail="Unable to decode image.")

    res = enhance_image_adaptive(orig_img, mode=mode)
    enh_name = f"enh_{uuid.uuid4().hex[:10]}.png"
    enh_path = settings.upload_path / enh_name
    cv2.imwrite(str(enh_path), res["enhanced_image"])

    log_audit(db, "enhance_image", "image", orig_name, current_user.id, {"mode": mode, "ops": res["applied_operations"]}, request)

    return {
        "original_image_url": f"/api/files/uploads/{orig_name}",
        "enhanced_image_url": f"/api/files/uploads/{enh_name}",
        "original_quality": res["original_quality"],
        "enhanced_quality": res["enhanced_quality"],
        "applied_enhancements": res["applied_operations"],
    }


@router.post("/api/barcode/recover")
async def recover_barcode_endpoint(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    orig_name, orig_path = _save_temp_upload(content, file.filename or "barcode.jpg", file.content_type or "", "bc")
    img = cv2.imread(str(orig_path))
    if img is None:
        raise HTTPException(status_code=400, detail="Unable to decode image.")

    bc_rec = recover_barcode_from_image(img)
    bc_lookup = None
    if bc_rec.get("detected") and bc_rec.get("barcode"):
        bc_lookup = await lookup_barcode(bc_rec["barcode"], bc_rec.get("barcode_format"), db=db)

    return {
        "image_url": f"/api/files/uploads/{orig_name}",
        "recovery": bc_rec,
        "lookup": bc_lookup,
        "status_message": (
            f"Barcode {bc_rec['barcode']} decoded ({bc_rec['recovery_method']})."
            if bc_rec.get("detected")
            else "Barcode unreadable or absent. Activating OCR-based product identification."
        ),
    }


@router.post("/api/ocr/deep-scan")
async def deep_scan_endpoint(
    request: Request,
    mode: str = Form("smart"),
    language: str = Form("en"),
    barcode_hint: str = Form(""),
    category_hint: str = Form(""),
    side: str = Form("front"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Automatic Recovery Workflow:
    Product Capture -> Quality Analysis -> Adaptive Enhancement -> Barcode Detection ->
    Multi-DB Product Lookup -> Multi-Pass OCR -> Classification ->
    Alternative Product Identification -> Compliance Evaluation Preview.
    """
    norm_mode = mode.lower() if mode.lower() in ("quick", "smart", "deep") else "smart"
    content = await file.read()
    orig_name, orig_path = _save_temp_upload(content, file.filename or "deepscan.jpg", file.content_type or "", "orig")

    orig_img = cv2.imread(str(orig_path))
    if orig_img is None:
        raise HTTPException(status_code=400, detail="Unable to decode uploaded image.")

    status_messages: List[str] = []

    # 1. Barcode recovery (or lookup barcode hint)
    bc_recovery = recover_barcode_from_image(orig_img)
    effective_barcode = (barcode_hint or "").strip() or (bc_recovery.get("barcode") if bc_recovery.get("detected") else "")
    bc_lookup = None

    if effective_barcode:
        bc_lookup = await lookup_barcode(effective_barcode, bc_recovery.get("barcode_format"), db=db)
        if not bc_lookup.get("is_available"):
            status_messages.append(bc_lookup.get("status_message") or "Product unavailable in the barcode database. Activating OCR identification.")
    else:
        status_messages.append("Barcode not detected or unreadable. Activating OCR-based product identification.")

    # 2. Adaptive Multi-Pass OCR & Field Reconciliation
    ocr_res = run_adaptive_multipass_ocr(
        image_path=str(orig_path),
        mode=norm_mode,
        language=language,
        barcode_data=bc_lookup,
        category_hint=category_hint or (bc_lookup.get("category") if bc_lookup else None),
    )

    if ocr_res["original_quality"].get("width", 0) < 640:
        status_messages.append("Low-resolution image detected. Enhancing image automatically.")
    if ocr_res["applied_enhancements"]:
        status_messages.append("Analyzing enhanced label regions and extracting packaging declarations.")

    # Save enhanced image separately from original evidence
    enh_name = f"enh_{uuid.uuid4().hex[:10]}.png"
    enh_path = settings.upload_path / enh_name
    cv2.imwrite(str(enh_path), ocr_res["enhanced_image"])

    # 3. Hybrid Product Classification
    flat_decls = {k: v["value"] for k, v in ocr_res["extracted_fields"].items()}
    confs_flat = {k: float(v.get("confidence", 0.0)) for k, v in ocr_res["extracted_fields"].items()}
    cls_res = classify_product(
        ocr_text=ocr_res["raw_text"],
        declarations=flat_decls,
        barcode_data=bc_lookup or {},
        image_path=str(orig_path),
    )
    resolved_category = category_hint.strip() or cls_res["predicted_category"]

    # 4. Alternative Product Identification without barcode (when barcode missing or DB lookup missed)
    alternative_matches: Dict[str, Any] = {"query": "", "matches": [], "status_message": ""}
    if not bc_lookup or not bc_lookup.get("is_available"):
        ocr_name = flat_decls.get("product_name", "")
        ocr_brand = flat_decls.get("brand_name", "")
        if ocr_name or ocr_brand:
            alternative_matches = await search_products_by_name_brand(
                product_name=ocr_name,
                brand=ocr_brand,
                category=resolved_category,
                net_quantity=flat_decls.get("net_quantity", ""),
                db=db,
            )

    # 5. Build unified Barcode-First + OCR Aggregated Product Profile (preserving all sources, URLs, conflicts & pricing)
    if effective_barcode and bc_lookup and bc_lookup.get("profile"):
        merged_lookup = await lookup_product_barcode_first(
            effective_barcode,
            bc_recovery.get("barcode_format"),
            db=db,
            ocr_declarations=flat_decls,
        )
        bc_lookup = merged_lookup
        product_profile = merged_lookup["profile"]
    else:
        product_profile = aggregate_product_sources(
            barcode=effective_barcode or "",
            gtin_info={"valid": False, "barcode": effective_barcode or "", "format": bc_recovery.get("barcode_format") or "NONE", "gs1": bc_recovery.get("gs1")},
            provider_records=[],
            ocr_declarations=flat_decls,
        )

    # 6. Preliminary Legal Metrology Compliance Evaluation (strictly using physical OCR declarations only!)
    unreadable_fields = [
        f["field_key"]
        for f in ocr_res["field_details"]
        if f.get("verification_status") in ("Unreadable",)
    ]
    if not ocr_res["original_quality"].get("is_readable") and not flat_decls:
        unreadable_fields = ["mrp", "net_quantity", "manufacturer_name"]

    origin = (flat_decls.get("country_of_origin") or "").strip().lower()
    is_imported = bool(flat_decls.get("importer_details")) or (origin not in ("", "india")) or resolved_category == "Imported commodities"

    compliance_preview = evaluate_compliance(
        db=db,
        category=resolved_category,
        declarations=flat_decls,
        ocr_confidences=confs_flat,
        is_imported=is_imported,
        captured_sides=[side.lower()],
        unreadable_fields=unreadable_fields,
    )

    warnings = list(ocr_res["original_quality"].get("warnings", []))
    if not ocr_res["extracted_fields"] and not ocr_res["original_quality"].get("is_readable"):
        status_messages.append("Product could not be read reliably after enhancement. Capture a closer, glare-free photo or enter details manually.")
    elif len(ocr_res["extracted_fields"]) < 4:
        status_messages.append("Product partially identified. Capture rear/side label views for full compliance verification.")

    log_audit(
        db,
        "adaptive_deep_scan",
        "scan",
        orig_name,
        current_user.id,
        {
            "mode": norm_mode,
            "applied_enhancements": ocr_res["applied_enhancements"],
            "fields_count": len(ocr_res["extracted_fields"]),
            "barcode_recovered": bc_recovery.get("detected"),
        },
        request,
    )

    return {
        "mode": norm_mode,
        "original_image_url": f"/api/files/uploads/{orig_name}",
        "enhanced_image_url": f"/api/files/uploads/{enh_name}",
        "original_quality": ocr_res["original_quality"],
        "enhanced_quality": ocr_res["enhanced_quality"],
        "applied_enhancements": ocr_res["applied_enhancements"],
        "pass_summaries": ocr_res["pass_summaries"],
        "detected_label_regions": ocr_res["detected_label_regions"],
        "engine": ocr_res["engine"],
        "extracted_text": ocr_res["raw_text"],
        "regions": ocr_res["regions"],
        "average_confidence": ocr_res["average_confidence"],
        "structured_fields": ocr_res["extracted_fields"],
        "field_details": ocr_res["field_details"],
        "external_reference": ocr_res["external_reference"],
        "barcode_recovery": bc_recovery,
        "barcode_lookup": bc_lookup,
        "product_profile": product_profile,
        "alternative_matches": alternative_matches,
        "classification": cls_res,
        "compliance_preview": compliance_preview,
        "status_messages": list(dict.fromkeys(status_messages)),
        "warnings": warnings,
        "processing_time_ms": ocr_res["processing_time_ms"],
    }


@router.post("/api/ocr/extract")
async def ocr_extract_endpoint(
    language: str = Form("en"),
    mode: str = Form("smart"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    tmp_name, save_path = _save_temp_upload(content, file.filename or "scan.jpg", file.content_type or "", "ocr")
    ocr_res = run_adaptive_multipass_ocr(image_path=str(save_path), mode=mode, language=language)

    enh_name = f"enh_{uuid.uuid4().hex[:10]}.png"
    enh_path = settings.upload_path / enh_name
    cv2.imwrite(str(enh_path), ocr_res["enhanced_image"])

    return {
        "image_url": f"/api/files/uploads/{tmp_name}",
        "enhanced_image_url": f"/api/files/uploads/{enh_name}",
        "quality": ocr_res["original_quality"],
        "enhanced_quality": ocr_res["enhanced_quality"],
        "applied_enhancements": ocr_res["applied_enhancements"],
        "ocr": {
            "engine": ocr_res["engine"],
            "language": language,
            "raw_text": ocr_res["raw_text"],
            "regions": ocr_res["regions"],
            "average_confidence": ocr_res["average_confidence"],
            "processing_time_ms": ocr_res["processing_time_ms"],
            "extracted_fields": ocr_res["extracted_fields"],
            "field_details": ocr_res["field_details"],
        },
    }


@router.post("/api/products/extract")
async def extract_product_endpoint(
    mode: str = Form("smart"),
    raw_text: str = Form(""),
    barcode_hint: str = Form(""),
    file: Optional[UploadFile] = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bc_lookup = await lookup_barcode(barcode_hint, db=db) if barcode_hint.strip() else None
    if file is not None:
        content = await file.read()
        _, save_path = _save_temp_upload(content, file.filename or "prod.jpg", file.content_type or "", "ext")
        res = run_adaptive_multipass_ocr(str(save_path), mode=mode, barcode_data=bc_lookup)
        flat = {k: v["value"] for k, v in res["extracted_fields"].items()}
        cls_res = classify_product(res["raw_text"], flat, bc_lookup or {}, str(save_path))
        return {
            "structured_fields": res["extracted_fields"],
            "field_details": res["field_details"],
            "external_reference": res["external_reference"],
            "classification": cls_res,
            "barcode_lookup": bc_lookup,
        }
    fields = extract_structured_fields(raw_text)
    flat = {k: v["value"] for k, v in fields.items()}
    cls_res = classify_product(raw_text, flat, bc_lookup or {})
    return {
        "structured_fields": fields,
        "external_reference": [],
        "classification": cls_res,
        "barcode_lookup": bc_lookup,
    }


@router.post("/api/classification/predict")
def predict_classification_endpoint(
    payload: dict,
    current_user: User = Depends(get_current_user),
):
    return classify_product(
        ocr_text=str(payload.get("ocr_text", "")),
        declarations=payload.get("declarations") or {},
        barcode_data=payload.get("barcode_data") or {},
    )


@router.post("/api/forensics/analyze")
async def forensics_analyze_endpoint(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    content = await file.read()
    tmp_name, save_path = _save_temp_upload(content, file.filename or "forensic.jpg", file.content_type or "", "for")
    ocr_res = run_ocr(str(save_path))
    findings = analyze_label_forensics(str(save_path), ocr_res["regions"])
    return {
        "image_url": f"/api/files/uploads/{tmp_name}",
        "findings": findings,
        "disclaimer": "Forensic outputs are computer-vision heuristics and remain potential findings until manually verified.",
    }
