from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models import Product, ProductBatch, ProductKnowledgeEntry
from app.services.extraction_quality_service import is_valid_extracted_product_name
from app.services.gtin_validation_service import validate_and_normalize_gtin


def is_kb_entry_stale(kb_record: Optional[Dict[str, Any]], max_age_days: int = 7) -> bool:
    if not kb_record or not kb_record.get("last_updated"):
        return True
    try:
        dt = datetime.fromisoformat(str(kb_record["last_updated"]).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt) > timedelta(days=max_age_days)
    except Exception:
        return True


def lookup_knowledge_base(db: Optional[Session], barcode: str) -> Optional[Dict[str, Any]]:
    if db is None or not barcode:
        return None
    norm = validate_and_normalize_gtin(barcode)
    gtin14 = norm.get("gtin_14")
    q = db.query(ProductKnowledgeEntry).filter(
        (ProductKnowledgeEntry.barcode == barcode)
        | (ProductKnowledgeEntry.barcode == norm.get("barcode"))
        | ((ProductKnowledgeEntry.gtin_14 == gtin14) if gtin14 else False)
    )
    entry = q.first()
    if entry:
        vstat = str(entry.verification_status or "")
        pname_low = str(entry.product_name or "").strip().lower()
        if (
            vstat.startswith("quarantined")
            or pname_low in ("product not yet identified", "product identity requires verification")
            or not is_valid_extracted_product_name(entry.product_name)
        ):
            return None
        return {
            "provider": "Manufacturer Catalog" if entry.is_manufacturer_catalog else "NIYAM 360 Knowledge Base",
            "verification_status": (
                "manufacturer_provided"
                if entry.is_manufacturer_catalog
                else ("previously_verified" if entry.verification_status != "database_verified" else "database_verified")
            ),
            "is_available": True,
            "is_simulated": False,
            "barcode": entry.barcode,
            "gtin_14": entry.gtin_14,
            "barcode_format": entry.barcode_format,
            "product_name": entry.product_name,
            "brand": entry.brand,
            "category": entry.category,
            "subcategory": entry.subcategory,
            "variant": entry.variant,
            "package_type": entry.package_type,
            "net_quantity": entry.net_quantity,
            "unit_of_measurement": entry.unit_of_measurement,
            "reference_mrp": entry.reference_mrp,
            "pricing_source": entry.pricing_source,
            "price_record_date": entry.price_record_date,
            "manufacturer_name": entry.manufacturer_name,
            "manufacturer_address": entry.manufacturer_address,
            "packer_details": entry.packer_details,
            "importer_details": entry.importer_details,
            "country_of_origin": entry.country_of_origin,
            "consumer_care_number": entry.consumer_care_number,
            "consumer_care_email": entry.consumer_care_email,
            "official_website": entry.official_website,
            "ingredients_text": entry.ingredients_text,
            "nutriments": entry.nutriments or {},
            "allergens": entry.allergens,
            "veg_non_veg": entry.veg_non_veg,
            "fssai_license": entry.fssai_license,
            "image_front_url": entry.image_front_url,
            "image_ingredients_url": entry.image_ingredients_url,
            "image_nutrition_url": entry.image_nutrition_url,
            "sources": entry.sources or [],
            "last_updated": entry.updated_at.isoformat() if entry.updated_at else None,
        }

    # Legacy Product fallback skipped if KB explicitly quarantined this GTIN
    prod = db.query(Product).filter(Product.barcode == barcode).first()
    if prod:
        return {
            "provider": "NIYAM 360 Local Product Registry",
            "verification_status": "previously_verified",
            "is_available": True,
            "is_simulated": False,
            "barcode": prod.barcode,
            "gtin_14": gtin14,
            "product_name": prod.name,
            "brand": prod.brand,
            "category": prod.category,
            "manufacturer_name": prod.manufacturer_name,
            "country_of_origin": prod.country_of_origin,
            "package_type": prod.package_shape,
            "last_updated": prod.updated_at.isoformat() if prod.updated_at else None,
        }
    return None


def save_to_knowledge_base(
    db: Session,
    payload: Dict[str, Any],
    is_manufacturer_catalog: bool = False,
    verification_status: str = "user_verified",
) -> ProductKnowledgeEntry:
    """
    Save or update a verified product profile in the self-expanding Knowledge Base.
    Stores batch-specific MRP/dates separately in ProductBatch if provided.
    """
    raw_bc = str(payload.get("barcode") or "").strip()
    norm = validate_and_normalize_gtin(raw_bc)
    if not norm.get("valid"):
        raise ValueError(norm.get("reason") or "Valid GTIN barcode is required to save to Knowledge Base.")

    bc = norm["barcode"]
    gtin14 = norm.get("gtin_14")
    if payload.get("identity_conflict") or payload.get("save_to_kb_allowed") is False:
        raise ValueError("Cannot save product to Knowledge Base while conflicting product identities remain unresolved.")

    pname = str(payload.get("product_name") or "").strip()
    if (
        not pname
        or pname.lower() in ("product not yet identified", "product identity requires verification")
        or not is_valid_extracted_product_name(pname)
    ):
        raise ValueError("A valid resolved product name is required before saving to the Knowledge Base.")

    existing = db.query(ProductKnowledgeEntry).filter(
        (ProductKnowledgeEntry.barcode == bc) | (ProductKnowledgeEntry.gtin_14 == gtin14)
    ).first()

    now_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw_sources = list(payload.get("sources") or [])
    if is_manufacturer_catalog:
        raw_sources.append({
            "provider": "Manufacturer Catalog",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "exact_barcode_match": True,
        })
    dedup_sources: List[Any] = []
    seen_src_keys = set()
    for s in raw_sources:
        key = s.get("url") or s.get("provider") if isinstance(s, dict) else str(s)
        if key and key not in seen_src_keys:
            seen_src_keys.add(key)
            dedup_sources.append(s)

    fields = {
        "barcode": bc,
        "gtin_14": gtin14,
        "barcode_format": norm.get("format") or "EAN-13",
        "product_name": pname,
        "brand": payload.get("brand"),
        "category": payload.get("category") or "Unclassified",
        "subcategory": payload.get("subcategory"),
        "variant": payload.get("variant"),
        "package_type": payload.get("package_type"),
        "net_quantity": payload.get("net_quantity"),
        "unit_of_measurement": payload.get("unit_of_measurement"),
        "reference_mrp": payload.get("reference_mrp"),
        "pricing_source": payload.get("pricing_source") or ("Manufacturer Catalog" if is_manufacturer_catalog else "User Verified"),
        "price_record_date": payload.get("price_record_date") or (now_date if payload.get("reference_mrp") else None),
        "manufacturer_name": payload.get("manufacturer_name"),
        "manufacturer_address": payload.get("manufacturer_address"),
        "packer_details": payload.get("packer_details"),
        "importer_details": payload.get("importer_details"),
        "country_of_origin": payload.get("country_of_origin"),
        "consumer_care_number": payload.get("consumer_care_number"),
        "consumer_care_email": payload.get("consumer_care_email"),
        "official_website": payload.get("official_website"),
        "ingredients_text": payload.get("ingredients_text"),
        "nutriments": payload.get("nutriments") or {},
        "allergens": payload.get("allergens"),
        "veg_non_veg": payload.get("veg_non_veg"),
        "fssai_license": payload.get("fssai_license"),
        "image_front_url": payload.get("image_front_url"),
        "image_ingredients_url": payload.get("image_ingredients_url"),
        "image_nutrition_url": payload.get("image_nutrition_url"),
        "sources": dedup_sources,
        "verification_status": verification_status,
        "is_manufacturer_catalog": is_manufacturer_catalog,
    }

    if existing:
        for k, v in fields.items():
            if v is not None and v != "" and v != {} and v != []:
                setattr(existing, k, v)
        entry = existing
    else:
        entry = ProductKnowledgeEntry(**fields)
        db.add(entry)

    # Ensure Product record exists for batch/investigation linking
    prod = db.query(Product).filter(Product.barcode == bc).first()
    if not prod:
        prod = Product(
            barcode=bc,
            name=pname,
            brand=payload.get("brand"),
            category=payload.get("category") or "Unclassified",
            manufacturer_name=payload.get("manufacturer_name"),
            country_of_origin=payload.get("country_of_origin"),
            package_shape=payload.get("package_type") or "box",
        )
        db.add(prod)
        db.flush()

    # Store batch-specific MRP/Mfd/Exp separately if batch_number provided
    batch_no = str(payload.get("batch_number") or "").strip()
    if batch_no:
        batch = db.query(ProductBatch).filter(ProductBatch.product_id == prod.id, ProductBatch.batch_number == batch_no).first()
        if not batch:
            db.add(ProductBatch(
                product_id=prod.id,
                batch_number=batch_no,
                manufacturing_date=payload.get("manufacturing_date"),
                expiry_date=payload.get("expiry_date") or payload.get("best_before_date"),
                declared_mrp=payload.get("batch_mrp") or payload.get("reference_mrp"),
                declared_net_quantity=payload.get("net_quantity"),
                manufacturer_address=payload.get("manufacturer_address"),
            ))
        else:
            batch.observations_count += 1

    db.commit()
    db.refresh(entry)
    return entry


def get_product_history_by_barcode(db: Session, barcode: str) -> Dict[str, Any]:
    norm = validate_and_normalize_gtin(barcode)
    bc = norm.get("barcode") or barcode
    prod = db.query(Product).filter(Product.barcode == bc).first()
    entry = db.query(ProductKnowledgeEntry).filter(ProductKnowledgeEntry.barcode == bc).first()
    batches: List[Dict[str, Any]] = []
    if prod:
        rows = db.query(ProductBatch).filter(ProductBatch.product_id == prod.id).order_by(ProductBatch.first_seen_at.desc()).all()
        batches = [
            {
                "batch_number": b.batch_number,
                "manufacturing_date": b.manufacturing_date,
                "expiry_date": b.expiry_date,
                "declared_mrp": b.declared_mrp,
                "declared_net_quantity": b.declared_net_quantity,
                "observations_count": b.observations_count,
                "anomaly_flags": b.anomaly_flags,
            }
            for b in rows
        ]
    return {
        "barcode": bc,
        "knowledge_entry_present": entry is not None,
        "verification_status": entry.verification_status if entry else None,
        "last_updated": entry.updated_at.isoformat() if entry and entry.updated_at else None,
        "batches": batches,
    }
