from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import EcommerceEvidence, Investigation, LicenseVerificationRecord, PurchaseReceipt, User
from app.schemas import CrossVerifyRequest, EcommerceListingRequest, ReceiptManualRequest
from app.security import (
    get_current_user,
    log_audit,
    redact_receipt_pii,
    validate_image_bytes,
    validate_safe_external_url,
)
from app.services.ocr_pipeline import parse_receipt_text, run_ocr
from app.services.official_verification_service import (
    inspect_official_licenses_for_investigation,
    validate_bis_crs_format,
    validate_cdsco_rc_format,
    validate_fssai_format,
)
from app.services.quad_verifier import run_quad_layer_comparison

settings = get_settings()
router = APIRouter(tags=["Quad-Layer Verification"])


@router.post("/api/verification/receipt")
def submit_receipt_manual(
    payload: ReceiptManualRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    redacted_text, redacted_fields = redact_receipt_pii(payload.raw_text or "")
    rec = PurchaseReceipt(
        investigation_id=inv.id,
        retailer_name=payload.retailer_name,
        purchase_date=payload.purchase_date,
        product_description=payload.product_description,
        quantity=payload.quantity,
        unit_price=payload.unit_price,
        discount=payload.discount,
        tax_amount=payload.tax_amount,
        total_amount=payload.total_amount,
        raw_ocr_text=redacted_text,
        redacted_fields=redacted_fields,
        confidence=0.95,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    log_audit(db, "add_receipt", "investigation", inv.id, current_user.id, {"redacted_fields": redacted_fields}, request)
    return {"receipt_id": rec.id, "redacted_fields": redacted_fields, "message": "Purchase receipt recorded with PII redaction."}


@router.post("/api/verification/receipt/upload")
async def upload_receipt_image(
    request: Request,
    investigation_id: int = Form(...),
    product_description: str = Form(""),
    quantity: float = Form(1.0),
    unit_price: float | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    content = await file.read()
    ext = validate_image_bytes(content, file.filename or "receipt.jpg", file.content_type or "")
    fname = f"rec_{inv.id}_{uuid.uuid4().hex[:8]}{ext}"
    save_path = settings.upload_path / fname
    save_path.write_bytes(content)

    ocr_res = run_ocr(str(save_path))
    parsed = parse_receipt_text(ocr_res["raw_text"])

    calc_unit_price = unit_price
    if calc_unit_price is None and parsed["total_amount"] is not None and quantity > 0:
        calc_unit_price = round(parsed["total_amount"] / quantity, 2)

    rec = PurchaseReceipt(
        investigation_id=inv.id,
        retailer_name=parsed["retailer_name"],
        purchase_date=parsed["purchase_date"],
        product_description=product_description or "Receipt Line Item",
        quantity=quantity,
        unit_price=calc_unit_price,
        discount=parsed["discount"],
        tax_amount=parsed["tax_amount"],
        total_amount=parsed["total_amount"],
        raw_ocr_text=parsed["redacted_text"],
        redacted_fields=parsed["redacted_fields"],
        confidence=ocr_res["average_confidence"],
        image_path=str(save_path),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    log_audit(db, "upload_receipt_ocr", "investigation", inv.id, current_user.id, {"redacted_fields": parsed["redacted_fields"]}, request)
    return {
        "receipt_id": rec.id,
        "parsed": parsed,
        "unit_price": calc_unit_price,
    }


@router.delete("/api/verification/receipt/{receipt_id}")
def delete_receipt(
    receipt_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.query(PurchaseReceipt).filter(PurchaseReceipt.id == receipt_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    inv = db.query(Investigation).filter(Investigation.id == rec.investigation_id).first()
    role_name = current_user.role.name if current_user.role else "consumer"
    if inv and inv.user_id != current_user.id and role_name not in ("admin", "inspector"):
        raise HTTPException(status_code=403, detail="Not permitted to delete this receipt.")
    db.delete(rec)
    db.commit()
    log_audit(db, "delete_receipt", "purchase_receipt", receipt_id, current_user.id, {}, request)
    return {"deleted": True}


@router.post("/api/verification/listing")
def submit_ecommerce_listing(
    payload: EcommerceListingRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    safe_url = None
    if payload.listing_url and payload.listing_url.strip():
        safe_url = validate_safe_external_url(payload.listing_url)

    ecom = EcommerceEvidence(
        investigation_id=inv.id,
        platform_name=payload.platform_name or "User-Provided Listing",
        listing_url=safe_url,
        product_title=payload.product_title,
        listed_mrp=payload.listed_mrp,
        listed_selling_price=payload.listed_selling_price,
        listed_net_quantity=payload.listed_net_quantity,
        listed_manufacturer=payload.listed_manufacturer,
        listed_country_of_origin=payload.listed_country_of_origin,
        source_type="manual_entry",
        raw_text=payload.raw_text,
        confidence=0.9,
    )
    db.add(ecom)
    db.commit()
    db.refresh(ecom)
    log_audit(db, "add_ecommerce_listing", "investigation", inv.id, current_user.id, {"platform": ecom.platform_name}, request)
    return {"listing_id": ecom.id, "listing_url": safe_url, "message": "E-commerce listing evidence recorded."}


@router.post("/api/verification/compare")
def compare_quad_layers(
    payload: CrossVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    decls = {d.field_key: d.extracted_value for d in inv.declarations}
    bc = inv.barcode_lookups[-1] if inv.barcode_lookups else None
    ecom = inv.ecommerce_evidences[-1] if inv.ecommerce_evidences else None
    rec = inv.receipts[-1] if inv.receipts else None

    bc_dict = (
        {
            "is_available": bc.is_available,
            "is_simulated": bc.is_simulated,
            "source_name": bc.source_name,
            "product_name": bc.product_name,
            "brand": bc.brand,
            "quantity": bc.quantity,
            "country_of_origin": bc.country_of_origin,
            "raw_payload": bc.raw_payload,
        }
        if bc
        else None
    )
    ecom_dict = (
        {
            "platform_name": ecom.platform_name,
            "product_title": ecom.product_title,
            "listed_mrp": ecom.listed_mrp,
            "listed_selling_price": ecom.listed_selling_price,
            "listed_net_quantity": ecom.listed_net_quantity,
            "listed_manufacturer": ecom.listed_manufacturer,
            "listed_country_of_origin": ecom.listed_country_of_origin,
            "source_type": ecom.source_type,
        }
        if ecom
        else None
    )
    rec_dict = (
        {
            "retailer_name": rec.retailer_name,
            "product_description": rec.product_description,
            "quantity": rec.quantity,
            "unit_price": rec.unit_price,
            "total_amount": rec.total_amount,
        }
        if rec
        else None
    )

    return run_quad_layer_comparison(decls, bc_dict, ecom_dict, rec_dict)


class OfficialLicenseVerifyBody(BaseModel):
    investigation_id: int
    authority: str  # FSSAI, BIS, CDSCO
    detected_number: str
    verification_status: str  # manually_verified_portal, verification_failed
    evidence_notes: str = ""


@router.get("/api/verification/official-license/{investigation_id}")
def get_official_license_status(
    investigation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    return inspect_official_licenses_for_investigation(inv, db)


@router.post("/api/verification/official-license")
def record_official_license_verification(
    payload: OfficialLicenseVerifyBody,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Investigation).filter(Investigation.id == payload.investigation_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    auth = payload.authority.strip().upper()
    if auth not in ("FSSAI", "BIS", "CDSCO"):
        raise HTTPException(status_code=400, detail="Authority must be FSSAI, BIS, or CDSCO.")
    if payload.verification_status not in ("manually_verified_portal", "verification_failed"):
        raise HTTPException(status_code=400, detail="Invalid verification_status.")

    if auth == "FSSAI":
        fmt = validate_fssai_format(payload.detected_number)
        pname, purl, ltype = "FSSAI FoSCoS Official Verification Portal", "https://foscos.fssai.gov.in", "14-digit FSSAI License"
    elif auth == "BIS":
        fmt = validate_bis_crs_format(payload.detected_number)
        pname, purl, ltype = "BIS Compulsory Registration Scheme Portal", "https://www.crsbis.in/BIS/", "BIS CRS R-Number"
    else:
        fmt = validate_cdsco_rc_format(payload.detected_number)
        pname, purl, ltype = "CDSCO SUGAM Portal", "https://cdscosugam.gov.in/", "CDSCO Cosmetic RC"

    rec = LicenseVerificationRecord(
        investigation_id=inv.id,
        authority=auth,
        license_type=ltype,
        detected_number=payload.detected_number.strip(),
        format_valid=bool(fmt["valid_format"]),
        portal_name=pname,
        portal_url=purl,
        verification_status=payload.verification_status,
        evidence_notes=payload.evidence_notes.strip() or f"Verified via {pname}",
        verified_by_user_id=current_user.id,
        verified_at=datetime.now(timezone.utc),
    )
    db.add(rec)
    db.commit()
    log_audit(db, "official_license_verify", "investigation", inv.id, current_user.id, {"authority": auth, "status": payload.verification_status}, request)
    return inspect_official_licenses_for_investigation(inv, db)
