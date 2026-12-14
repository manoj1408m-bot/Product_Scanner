import asyncio
import json
from typing import Any, Dict, Optional
import cv2
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User
from app.security import get_current_user, log_audit, require_roles, validate_image_bytes
from app.services.barcode_decoder_service import decode_barcode_from_image
from app.services.barcode_service import search_products_by_name_brand
from app.services.gtin_validation_service import validate_and_normalize_gtin
from app.services.manufacturer_catalog_service import import_manufacturer_catalog
from app.services.product_aggregation_service import aggregate_product_sources
from app.services.product_knowledge_base import (
    get_product_history_by_barcode,
    lookup_knowledge_base,
    save_to_knowledge_base,
)
from app.services.product_lookup_service import lookup_product_barcode_first
from app.services.web_search_service import get_search_configuration_status

settings = get_settings()
router = APIRouter(tags=["Product Intelligence & Knowledge Base"])


@router.post("/api/barcode/validate")
def validate_barcode_endpoint(payload: Dict[str, Any]):
    raw = str(payload.get("barcode") or "")
    fmt = payload.get("format_hint")
    return validate_and_normalize_gtin(raw, format_hint=fmt)


@router.post("/api/barcode/decode")
async def decode_barcode_endpoint(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    ext = validate_image_bytes(content, file.filename or "barcode.jpg", file.content_type or "")
    import uuid
    tmp_name = f"dec_{uuid.uuid4().hex[:10]}{ext}"
    save_path = settings.upload_path / tmp_name
    save_path.write_bytes(content)

    img = cv2.imread(str(save_path))
    if img is None:
        raise HTTPException(status_code=400, detail="Unable to decode uploaded image.")

    decoded = decode_barcode_from_image(img)
    lookup = None
    if decoded.get("detected") and decoded.get("barcode") and decoded.get("format_valid"):
        lookup = await lookup_product_barcode_first(decoded["barcode"], barcode_format=decoded.get("barcode_format"), db=db)
        if lookup:
            from app.services.gtin_validation_service import are_gtins_equivalent
            ret_bc = lookup.get("barcode")
            if ret_bc and not are_gtins_equivalent(decoded["barcode"], ret_bc):
                lookup = None

    return {
        "image_url": f"/api/files/uploads/{tmp_name}",
        "decoded": decoded,
        "lookup": lookup,
    }


@router.get("/api/products/search/status")
def get_web_search_status_endpoint(current_user: User = Depends(get_current_user)):
    return get_search_configuration_status()


@router.get("/api/products/lookup/{barcode}")
async def lookup_product_get(
    barcode: str,
    format_hint: Optional[str] = None,
    refresh: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await lookup_product_barcode_first(
        barcode,
        barcode_format=format_hint,
        db=db,
        force_refresh=refresh,
    )


@router.get("/api/products/lookup/{barcode}/stream")
async def lookup_product_stream_endpoint(
    barcode: str,
    format_hint: Optional[str] = None,
    refresh: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    queue: asyncio.Queue[Optional[str]] = asyncio.Queue()

    async def _on_stage(evt: Dict[str, Any]) -> None:
        await queue.put(f"event: stage\ndata: {json.dumps(evt)}\n\n")

    async def _runner() -> None:
        try:
            res = await lookup_product_barcode_first(
                barcode,
                barcode_format=format_hint,
                db=db,
                force_refresh=refresh,
                progress_callback=_on_stage,
            )
            await queue.put(f"event: result\ndata: {json.dumps(res, default=str)}\n\n")
        except Exception as exc:
            await queue.put(f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n")
        finally:
            await queue.put(None)

    async def _event_gen():
        task = asyncio.create_task(_runner())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@router.get("/api/products/search")
async def search_products_get(
    q: str = "",
    product_name: str = "",
    brand: str = "",
    category: str = "",
    net_quantity: str = "",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await search_products_by_name_brand(
        product_name=(product_name or q),
        brand=brand,
        category=category,
        net_quantity=net_quantity,
        db=db,
    )


@router.post("/api/products/aggregate")
async def aggregate_products_endpoint(
    payload: Dict[str, Any],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    barcode = str(payload.get("barcode") or "").strip()
    ocr_declarations = payload.get("ocr_declarations") or {}
    online_price = payload.get("online_price")
    receipt_price = payload.get("receipt_price")

    if barcode:
        res = await lookup_product_barcode_first(barcode, db=db, ocr_declarations=ocr_declarations)
        profile = res["profile"]
        if online_price is not None or receipt_price is not None:
            from app.services.pricing_intelligence_service import build_pricing_intelligence
            profile["pricing"] = build_pricing_intelligence(
                reference_db_mrp=profile["pricing"].get("reference_mrp_numeric"),
                reference_db_source=profile["pricing"].get("pricing_source"),
                reference_db_date=profile["pricing"].get("price_record_date"),
                online_selling_price=float(online_price) if online_price else None,
                printed_package_mrp=ocr_declarations.get("mrp"),
                receipt_selling_price=float(receipt_price) if receipt_price else None,
                net_quantity=profile["basic"].get("net_quantity"),
            )
        return profile

    gtin_info = {"valid": False, "barcode": "", "format": "NONE", "gtin_14": None, "gs1": None}
    return aggregate_product_sources("", gtin_info, [], ocr_declarations, online_price, receipt_price)


@router.post("/api/products/verify")
@router.post("/api/products/save")
def save_verified_product_endpoint(
    payload: Dict[str, Any],
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        if payload.get("identity_conflict") or payload.get("save_to_kb_allowed") is False:
            raise HTTPException(
                status_code=400,
                detail="Cannot save to Knowledge Base while product identity has unresolved conflicts.",
            )
        role_name = current_user.role.name if current_user.role else "consumer"
        ver_status = (
            "manufacturer_provided"
            if role_name == "manufacturer"
            else ("database_verified" if role_name in ("inspector", "admin") else "user_verified")
        )
        entry = save_to_knowledge_base(
            db=db,
            payload=payload,
            is_manufacturer_catalog=(role_name == "manufacturer"),
            verification_status=ver_status,
        )
        log_audit(db, "save_product_kb", "product_knowledge", entry.barcode, current_user.id, {"name": entry.product_name}, request)
        return {
            "saved": True,
            "id": entry.id,
            "barcode": entry.barcode,
            "gtin_14": entry.gtin_14,
            "product_name": entry.product_name,
            "verification_status": entry.verification_status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/products/catalog/import")
async def import_catalog_endpoint(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("manufacturer", "admin", "inspector")),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        res = import_manufacturer_catalog(db, content, file.filename or "catalog.csv")
        log_audit(db, "import_manufacturer_catalog", "catalog", file.filename, current_user.id, res, request)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/products/{barcode}/sources")
async def get_product_sources_endpoint(
    barcode: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = await lookup_product_barcode_first(barcode, db=db)
    kb = lookup_knowledge_base(db, barcode)
    return {
        "barcode": res["barcode"],
        "sources_checked": res["sources_checked"],
        "sources_matched": res["profile"]["sources"],
        "conflicts": res["profile"]["conflicts"],
        "in_knowledge_base": kb is not None,
    }


@router.get("/api/products/{identifier}/history")
def get_product_history_unified(
    identifier: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Support both numeric DB product_id and GTIN barcode cleanly
    if identifier.isdigit() and len(identifier) < 8:
        from app.models import DigitalFingerprint, Product, ProductBatch
        p = db.query(Product).filter(Product.id == int(identifier)).first()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found.")
        batches = db.query(ProductBatch).filter(ProductBatch.product_id == p.id).order_by(ProductBatch.first_seen_at.asc()).all()
        fps = db.query(DigitalFingerprint).filter(DigitalFingerprint.product_id == p.id).order_by(DigitalFingerprint.created_at.desc()).all()
        return {
            "product": {"id": p.id, "barcode": p.barcode, "name": p.name, "brand": p.brand, "category": p.category},
            "batches": [
                {
                    "batch_number": b.batch_number,
                    "manufacturing_date": b.manufacturing_date,
                    "expiry_date": b.expiry_date,
                    "declared_mrp": b.declared_mrp,
                    "declared_net_quantity": b.declared_net_quantity,
                    "anomaly_flags": b.anomaly_flags,
                    "observations_count": b.observations_count,
                }
                for b in batches
            ],
            "fingerprints": [
                {"fingerprint_hash": f.fingerprint_hash, "batch_number": f.batch_number, "perceptual_hash": f.perceptual_hash}
                for f in fps
            ],
        }
    return get_product_history_by_barcode(db, identifier)
