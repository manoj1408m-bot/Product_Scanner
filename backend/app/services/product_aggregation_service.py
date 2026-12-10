from typing import Any, Dict, List, Optional
from app.services.pricing_intelligence_service import build_pricing_intelligence


PROVIDER_PRIORITY = {
    "Authorized Manufacturer Catalog": 1,
    "Manufacturer Catalog": 1,
    "GS1 Verified Registry": 2,
    "Open Food Facts": 3,
    "Open Beauty Facts": 4,
    "Open Products Facts": 5,
    "NIYAM 360 Knowledge Base": 7,
    "NIYAM 360 Local Product Registry": 8,
    "Simulated Demonstration Catalog": 9,
}


def _provider_rank(rec: Dict[str, Any]) -> int:
    prov = rec.get("provider", "")
    if prov in PROVIDER_PRIORITY:
        return PROVIDER_PRIORITY[prov]
    if rec.get("verification_status") == "external_web_verified":
        return 6
    return 99


def _norm_str(v: Any) -> str:
    return " ".join(str(v or "").strip().lower().split())


def aggregate_product_sources(
    barcode: str,
    gtin_info: Dict[str, Any],
    provider_records: List[Dict[str, Any]],
    ocr_declarations: Optional[Dict[str, Any]] = None,
    online_price: Optional[float] = None,
    receipt_price: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Combine product information across multiple verified sources matching the exact GTIN/variant.
    Detects conflicts instead of silently overwriting, and preserves source provenance for every field.
    """
    ocr_declarations = ocr_declarations or {}
    sorted_recs = sorted(provider_records, key=_provider_rank)

    conflicts: List[Dict[str, Any]] = []
    field_provenance: Dict[str, Dict[str, Any]] = {}
    sources_used: List[Dict[str, Any]] = []

    for r in sorted_recs:
        sources_used.append({
            "provider": r.get("provider"),
            "website_name": r.get("website_name") or r.get("provider"),
            "url": r.get("url"),
            "verification_status": r.get("verification_status", "database_verified"),
            "is_simulated": bool(r.get("is_simulated")),
            "exact_barcode_match": r.get("exact_barcode_match", True),
            "match_reason": r.get("match_reason"),
            "retrieved_fields": r.get("retrieved_fields") or [],
            "retrieved_at": r.get("retrieved_at"),
            "attribution": r.get("attribution"),
            "last_updated": r.get("last_updated") or r.get("last_modified") or r.get("retrieved_at"),
        })

    def _resolve_field(field_key: str, rec_keys: List[str], ocr_key: Optional[str] = None) -> Optional[Any]:
        vals_by_source: List[Dict[str, Any]] = []
        for r in sorted_recs:
            for rk in rec_keys:
                val = r.get(rk)
                if val is not None and str(val).strip():
                    vals_by_source.append({
                        "value": val,
                        "source": r.get("provider"),
                        "status": r.get("verification_status", "database_verified"),
                    })
                    break

        ocr_val = ocr_declarations.get(ocr_key) if ocr_key else None
        if ocr_val is not None and str(ocr_val).strip():
            vals_by_source.append({
                "value": ocr_val,
                "source": "Physical Package OCR",
                "status": "physical_label_detected",
            })

        if not vals_by_source:
            field_provenance[field_key] = {
                "value": None,
                "source": None,
                "status": "information_unavailable",
            }
            return None

        # Detect meaningful disagreement across distinct sources
        unique_norm = {}
        for item in vals_by_source:
            ns = _norm_str(item["value"])
            if ns not in unique_norm:
                unique_norm[ns] = item

        has_conflict = len(unique_norm) > 1 and field_key in ("product_name", "brand", "net_quantity", "country_of_origin")
        chosen = vals_by_source[0]

        if has_conflict:
            conflicts.append({
                "field": field_key,
                "values": vals_by_source,
            })

        field_provenance[field_key] = {
            "value": chosen["value"],
            "source": chosen["source"],
            "status": "conflicting_information" if has_conflict else chosen["status"],
            "alternatives": vals_by_source if has_conflict else [],
        }
        return chosen["value"]

    # Priority: Verified Database / Manufacturer > OCR for identity fields
    product_name = _resolve_field("product_name", ["product_name"], "product_name")
    brand = _resolve_field("brand", ["brand"], "brand_name")
    category = _resolve_field("category", ["category"]) or "Unclassified"
    subcategory = _resolve_field("subcategory", ["subcategory"])
    variant = _resolve_field("variant", ["variant"])
    package_type = _resolve_field("package_type", ["package_type"])
    net_quantity = _resolve_field("net_quantity", ["net_quantity", "quantity"], "net_quantity")
    manufacturer_name = _resolve_field("manufacturer_name", ["manufacturer_name"], "manufacturer_name")
    manufacturer_address = _resolve_field("manufacturer_address", ["manufacturer_address"], "manufacturer_address")
    packer_details = _resolve_field("packer_details", ["packer_details"], "packer_details")
    importer_details = _resolve_field("importer_details", ["importer_details"], "importer_details")
    country_of_origin = _resolve_field("country_of_origin", ["country_of_origin"], "country_of_origin")
    consumer_care_number = _resolve_field("consumer_care_number", ["consumer_care_number"], "consumer_care_number")
    consumer_care_email = _resolve_field("consumer_care_email", ["consumer_care_email"], "consumer_care_email")
    official_website = _resolve_field("official_website", ["official_website"])
    ingredients_text = _resolve_field("ingredients_text", ["ingredients_text"], "ingredients")
    allergens = _resolve_field("allergens", ["allergens"], "allergens")
    veg_non_veg = _resolve_field("veg_non_veg", ["veg_non_veg"])
    fssai_license = _resolve_field("fssai_license", ["fssai_license"], "license_number")
    image_front_url = _resolve_field("image_front_url", ["image_front_url"])
    image_ingredients_url = _resolve_field("image_ingredients_url", ["image_ingredients_url"])
    image_nutrition_url = _resolve_field("image_nutrition_url", ["image_nutrition_url"])

    # Combine nutriments dict & nutritional summary
    nutriments: Dict[str, Any] = {}
    nutr_summary = None
    for r in sorted_recs:
        if r.get("nutriments"):
            nutriments.update(r["nutriments"])
        if not nutr_summary and r.get("nutritional_summary"):
            nutr_summary = r["nutritional_summary"]
    if not nutr_summary and ocr_declarations.get("nutritional_info"):
        nutr_summary = ocr_declarations.get("nutritional_info")

    # Pricing intelligence (collect across databases & live retail websites + detect conflicts)
    ref_mrp = None
    ref_source = None
    ref_date = None
    mfg_mrp = None
    resolved_online_price = online_price
    online_source = None
    mrp_values_by_source: List[Dict[str, Any]] = []
    online_values_by_source: List[Dict[str, Any]] = []
    extra_price_records: List[Dict[str, Any]] = []

    for r in sorted_recs:
        prov_name = r.get("website_name") or r.get("provider") or "Source"
        rec_date = r.get("price_record_date") or "Retrieved online"
        if r.get("reference_mrp") is not None:
            mrp_val = float(r["reference_mrp"])
            mrp_values_by_source.append({"value": f"₹{mrp_val:.2f}", "source": prov_name, "url": r.get("url")})
            if "Manufacturer" in (r.get("provider") or ""):
                mfg_mrp = mrp_val
            elif ref_mrp is None:
                ref_mrp = mrp_val
                ref_source = prov_name
                ref_date = rec_date
            else:
                extra_price_records.append({
                    "type": "Reference Database MRP (Alt Source)",
                    "amount_inr": f"₹{mrp_val:.2f}",
                    "source": prov_name,
                    "url": r.get("url"),
                    "date": rec_date,
                    "verified_on_package": False,
                })
        if r.get("online_selling_price") is not None:
            on_val = float(r["online_selling_price"])
            online_values_by_source.append({"value": f"₹{on_val:.2f}", "source": prov_name, "url": r.get("url")})
            if resolved_online_price is None:
                resolved_online_price = on_val
                online_source = prov_name
            else:
                extra_price_records.append({
                    "type": "Online Selling Price (Alt Retailer)",
                    "amount_inr": f"₹{on_val:.2f}",
                    "source": prov_name,
                    "url": r.get("url"),
                    "date": rec_date,
                    "verified_on_package": False,
                })

    if len({x["value"] for x in mrp_values_by_source}) > 1:
        conflicts.append({"field": "reference_mrp", "values": mrp_values_by_source})
    if len({x["value"] for x in online_values_by_source}) > 1:
        conflicts.append({"field": "online_selling_price", "values": online_values_by_source})

    pricing = build_pricing_intelligence(
        reference_db_mrp=ref_mrp,
        reference_db_source=ref_source,
        reference_db_date=ref_date,
        manufacturer_mrp=mfg_mrp,
        online_selling_price=resolved_online_price,
        online_source=online_source,
        printed_package_mrp=ocr_declarations.get("mrp"),
        receipt_selling_price=receipt_price,
        net_quantity=net_quantity,
        extra_price_records=extra_price_records,
    )

    # Batch info strictly from GS1 payload or physical label (never invented from retail GTIN)
    gs1 = gtin_info.get("gs1") or {}
    batch_info = {
        "batch_number": gs1.get("batch_number") or ocr_declarations.get("batch_number"),
        "lot_number": gs1.get("batch_number") or ocr_declarations.get("batch_number"),
        "manufacturing_date": gs1.get("manufacturing_date") or ocr_declarations.get("manufacturing_date"),
        "packing_date": ocr_declarations.get("packing_date"),
        "expiry_date": gs1.get("expiry_date") or ocr_declarations.get("expiry_date"),
        "best_before_date": ocr_declarations.get("expiry_date"),
        "source": "GS1 Encoded Barcode" if gs1.get("is_gs1") else ("Physical Label OCR" if any(ocr_declarations.get(k) for k in ("batch_number", "manufacturing_date", "expiry_date")) else "Unavailable (Batch details not encoded in standard retail GTIN)"),
    }

    identified = bool(product_name and product_name != "Product not yet identified")
    physical_verified = bool(ocr_declarations)

    return {
        "identified": identified,
        "identification_status": (
            "identified_via_database"
            if sorted_recs and identified
            else ("identified_via_ocr" if identified else "Product not yet identified")
        ),
        "compliance_banner": (
            "Product identified. Physical label compliance has not yet been verified."
            if (identified and not physical_verified)
            else None
        ),
        "basic": {
            "product_name": product_name or "Product not yet identified",
            "brand": brand,
            "category": category,
            "subcategory": subcategory,
            "variant": variant,
            "package_type": package_type,
            "net_quantity": net_quantity,
            "barcode": barcode,
            "gtin_14": gtin_info.get("gtin_14"),
            "barcode_format": gtin_info.get("format"),
            "image_front_url": image_front_url,
            "image_ingredients_url": image_ingredients_url,
            "image_nutrition_url": image_nutrition_url,
        },
        "pricing": pricing,
        "manufacturer": {
            "manufacturer_name": manufacturer_name,
            "manufacturer_address": manufacturer_address,
            "packer_details": packer_details,
            "importer_details": importer_details,
            "country_of_origin": country_of_origin,
            "consumer_care_number": consumer_care_number,
            "consumer_care_email": consumer_care_email,
            "official_website": official_website,
        },
        "food": {
            "ingredients_text": ingredients_text,
            "nutriments": nutriments,
            "nutritional_summary": nutr_summary,
            "allergens": allergens,
            "veg_non_veg": veg_non_veg,
            "fssai_license": fssai_license,
        },
        "batch": batch_info,
        "sources": sources_used,
        "conflicts": conflicts,
        "field_provenance": field_provenance,
    }
