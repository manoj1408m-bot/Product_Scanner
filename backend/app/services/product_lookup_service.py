import asyncio
import inspect
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

logger = logging.getLogger("niyam360.pipeline")

from app.services.gs1_provider_service import fetch_gs1_product
from app.services.gtin_validation_service import are_gtins_equivalent, validate_and_normalize_gtin
from app.services.open_beauty_facts_service import fetch_open_beauty_facts, fetch_open_products_facts
from app.services.open_food_facts_service import fetch_open_food_facts
from app.services.product_aggregation_service import aggregate_product_sources
from app.services.product_knowledge_base import (
    is_kb_entry_stale,
    lookup_knowledge_base,
    save_to_knowledge_base,
)
from app.services.web_page_extractor_service import extract_verified_records_from_search_results
from app.services.web_search_service import execute_barcode_web_search, get_search_configuration_status

_TTL_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL_SEC = 900.0
_CACHE_VERSION = "v3"

DEMO_CATALOG: Dict[str, Dict[str, Any]] = {
    "8901058851236": {
        "provider": "Simulated Demonstration Catalog",
        "verification_status": "database_verified",
        "is_available": True,
        "is_simulated": True,
        "barcode": "8901058851236",
        "product_name": "NutriGrain Classic Digestive Biscuits",
        "brand": "NutriGrain India",
        "category": "Packaged foods",
        "subcategory": "Biscuits",
        "variant": "Whole Wheat 200 g",
        "net_quantity": "200 g",
        "reference_mrp": 50.0,
        "price_record_date": "2026-12-01",
        "ingredients_text": "Whole Wheat Flour (62%), Edible Vegetable Oil, Sugar, Malt Extract, Raising Agents (E500), Iodized Salt.",
        "nutriments": {"energy_kcal": "465 kcal", "protein_g": "7.5 g", "carbohydrates_g": "68 g", "fat_g": "18 g"},
        "nutritional_summary": "Energy 465 kcal, Protein 7.5 g, Carbs 68 g, Fat 18 g per 100g",
        "veg_non_veg": "Vegetarian",
        "country_of_origin": "India",
        "manufacturer_name": "NutriGrain Foods Pvt. Ltd.",
        "manufacturer_address": "Plot 42, MIDC Pune, Maharashtra - 411019",
    },
    "8901491101837": {
        "provider": "Simulated Demonstration Catalog",
        "verification_status": "database_verified",
        "is_available": True,
        "is_simulated": True,
        "barcode": "8901491101837",
        "product_name": "Himalayan Glow Botanical Face Serum",
        "brand": "VedaPure",
        "category": "Cosmetics",
        "subcategory": "Face Serum",
        "net_quantity": "30 ml",
        "reference_mrp": 399.0,
        "price_record_date": "2026-12-01",
        "ingredients_text": "Aqua, Niacinamide, Aloe Barbadensis Leaf Extract, Glycerin, Tocopherol.",
        "country_of_origin": "India",
        "manufacturer_name": "VedaPure Botanics",
        "manufacturer_address": "Industrial Area Phase II, Haridwar, Uttarakhand - 249403",
    },
    "8906010501235": {
        "provider": "Simulated Demonstration Catalog",
        "verification_status": "database_verified",
        "is_available": True,
        "is_simulated": True,
        "barcode": "8906010501235",
        "product_name": "VoltSync Fast Charge USB-C Braided Cable",
        "brand": "VoltSync",
        "category": "Imported commodities",
        "subcategory": "Electronic accessories",
        "net_quantity": "1 unit",
        "reference_mrp": 499.0,
        "price_record_date": "2026-12-01",
        "ingredients_text": "Nylon braided TPE sheath, Copper conductors, Aluminum alloy shell.",
        "country_of_origin": "Vietnam",
        "manufacturer_name": "VoltSync Imports Pvt. Ltd.",
        "manufacturer_address": "Gurugram, Haryana - 122001",
    },
}


async def _emit_stage(
    stages: List[Dict[str, Any]],
    cb: Optional[Callable[[Dict[str, Any]], Any]],
    step_key: str,
    message: str,
    status: str = "completed",
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    evt = {
        "step": step_key,
        "message": message,
        "status": status,
        "detail": detail or {},
    }
    stages.append(evt)
    if cb:
        res = cb(evt)
        if inspect.isawaitable(res):
            await res


async def lookup_product_barcode_first(
    raw_barcode: str,
    barcode_format: Optional[str] = None,
    db: Optional[Session] = None,
    ocr_declarations: Optional[Dict[str, Any]] = None,
    force_refresh: bool = False,
    progress_callback: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Real-Time Internet-Powered Barcode-First Product Discovery:
    1. Detect & validate GTIN (preserving leading zeros, expanding UPC-E, parsing GS1).
    2. Check Simulated Demo Catalog (explicit demo barcodes only).
    3. Search Knowledge Base & product databases (OFF, OBF, OPF, GS1).
    4. Execute real-time Web Search queries via configured Search API (Serper/Tavily/Brave/SerpAPI).
    5. Extract Schema.org/JSON-LD/HTML records strictly matching the exact barcode.
    6. Cross-verify & aggregate all sources, flagging conflicts.
    7. Persist genuinely verified product details (with URLs & timestamps) into Knowledge Base.
    """
    t_start = time.perf_counter()
    stages: List[Dict[str, Any]] = []

    await _emit_stage(stages, progress_callback, "detected", "Barcode detected.", detail={"raw_barcode": raw_barcode})

    gtin_info = validate_and_normalize_gtin(raw_barcode, format_hint=barcode_format)
    clean_bc = gtin_info["barcode"]

    if not gtin_info["valid"]:
        await _emit_stage(stages, progress_callback, "validated", "Barcode validation failed.", status="error", detail={"reason": gtin_info["reason"]})
        profile = aggregate_product_sources(clean_bc, gtin_info, [], ocr_declarations)
        return {
            "barcode": clean_bc,
            "gtin_14": gtin_info.get("gtin_14"),
            "barcode_format": gtin_info["format"],
            "format_valid": False,
            "format_note": gtin_info["reason"],
            "source_name": "Barcode Validation Rejected",
            "is_available": False,
            "is_simulated": False,
            "product_name": None,
            "brand": None,
            "category": None,
            "quantity": None,
            "ingredients_text": None,
            "nutritional_info": None,
            "country_of_origin": None,
            "status_message": f"{gtin_info['reason']} Activating OCR identification.",
            "sources_checked": ["GTIN Checksum Validator"],
            "processing_stages": stages,
            "processing_time_ms": int((time.perf_counter() - t_start) * 1000),
            "search_telemetry": get_search_configuration_status(),
            "profile": profile,
            "raw_payload": {"error": gtin_info["reason"]},
        }

    await _emit_stage(
        stages,
        progress_callback,
        "validated",
        "Barcode validated.",
        detail={"barcode": clean_bc, "gtin_14": gtin_info.get("gtin_14"), "format": gtin_info["format"]},
    )

    if clean_bc in DEMO_CATALOG:
        demo = DEMO_CATALOG[clean_bc]
        profile = aggregate_product_sources(clean_bc, gtin_info, [demo], ocr_declarations)
        await _emit_stage(stages, progress_callback, "completed", "Product identification completed.")
        return {
            "barcode": clean_bc,
            "gtin_14": gtin_info.get("gtin_14"),
            "barcode_format": gtin_info["format"],
            "format_valid": True,
            "format_note": None,
            "source_name": demo["provider"],
            "is_available": True,
            "is_simulated": True,
            "product_name": demo["product_name"],
            "brand": demo["brand"],
            "category": demo["category"],
            "quantity": demo["net_quantity"],
            "ingredients_text": demo["ingredients_text"],
            "nutritional_info": demo.get("nutritional_summary"),
            "country_of_origin": demo["country_of_origin"],
            "status_message": "Loaded from Simulated Demonstration Catalog.",
            "sources_checked": [demo["provider"]],
            "processing_stages": stages,
            "processing_time_ms": int((time.perf_counter() - t_start) * 1000),
            "search_telemetry": get_search_configuration_status(),
            "profile": profile,
            "raw_payload": {"demo_mrp": demo["reference_mrp"], "demo_manufacturer": demo["manufacturer_name"]},
        }

    provider_records: List[Dict[str, Any]] = []
    sources_checked: List[str] = []
    network_errors: List[str] = []

    await _emit_stage(stages, progress_callback, "db_search", "Searching product databases.")

    # 1. Local Knowledge Base / Manufacturer Catalog (verify exact GTIN equivalence)
    kb_hit = lookup_knowledge_base(db, clean_bc)
    if db is not None:
        sources_checked.append("NIYAM 360 Knowledge Base")
    if kb_hit:
        kb_bc = kb_hit.get("barcode") or kb_hit.get("gtin_14")
        if not kb_bc or are_gtins_equivalent(clean_bc, kb_bc):
            provider_records.append(kb_hit)
        else:
            logger.warning("Ignoring KB entry with mismatched barcode=%r for clean_bc=%r", kb_bc, clean_bc)
            kb_hit = None

    kb_is_fresh_complete = bool(
        kb_hit
        and not force_refresh
        and not is_kb_entry_stale(kb_hit)
        and kb_hit.get("product_name")
        and (kb_hit.get("reference_mrp") is not None or kb_hit.get("online_selling_price") is not None)
    )

    cache_key = f"{_CACHE_VERSION}:{clean_bc}"
    now = time.time()
    cached = None if force_refresh else _TTL_CACHE.get(cache_key)
    live_search_status = get_search_configuration_status()
    if cached and cached[1].get("search_telemetry", {}).get("configured") is False and live_search_status.get("configured"):
        # Invalidate prior unconfigured cache entry once Search API key becomes active
        _TTL_CACHE.pop(cache_key, None)
        cached = None
    search_telemetry: Dict[str, Any] = {
        **live_search_status,
        "queries_executed": [],
        "matched_urls_count": 0,
        "extracted_pages_count": 0,
        "rejected_candidates": [],
        "unavailable_sources": [],
        "latency_ms": 0,
    }

    if cached and (now - cached[0]) < _CACHE_TTL_SEC:
        ext_recs = cached[1]["records"]
        ext_checked = cached[1]["checked"]
        search_telemetry = cached[1].get("search_telemetry") or search_telemetry
        provider_records.extend(ext_recs)
        sources_checked.extend(ext_checked)
        await _emit_stage(
            stages,
            progress_callback,
            "web_search",
            "Searching the internet.",
            detail={"cached": True, "matched_urls_count": search_telemetry.get("matched_urls_count", 0)},
        )
    elif not kb_is_fresh_complete:
        ext_recs: List[Dict[str, Any]] = []
        ext_checked: List[str] = []

        # Query open databases + configured GS1 in parallel
        ext_checked.extend(["Open Food Facts", "Open Beauty Facts", "Open Products Facts"])
        off_task = fetch_open_food_facts(clean_bc)
        obf_task = fetch_open_beauty_facts(clean_bc)
        opf_task = fetch_open_products_facts(clean_bc)
        gs1_task = fetch_gs1_product(clean_bc)

        (off_rec, off_err), (obf_rec, obf_err), (opf_rec, opf_err), (gs1_rec, gs1_meta) = await asyncio.gather(
            off_task, obf_task, opf_task, gs1_task
        )

        for label, rec, err in (
            ("Open Food Facts", off_rec, off_err),
            ("Open Beauty Facts", obf_rec, obf_err),
            ("Open Products Facts", opf_rec, opf_err),
        ):
            if rec:
                ext_recs.append(rec)
            elif err and err not in ("not_in_provider", "disabled"):
                network_errors.append(f"{label}: {err}")

        if gs1_meta.get("configured"):
            ext_checked.append("GS1 Verified Registry")
        if gs1_rec:
            ext_recs.append(gs1_rec)

        # Invoke real-time Web Search API discovery (exact, GTIN-14, and brand-enriched queries)
        await _emit_stage(stages, progress_callback, "web_search", "Searching the internet.")
        brand_hint = None
        for r in ext_recs:
            if r.get("brand"):
                brand_hint = str(r.get("brand"))
                break
        web_res = await execute_barcode_web_search(
            clean_bc,
            force_refresh=force_refresh,
            gtin_14=gtin_info.get("gtin_14"),
            brand_hint=brand_hint,
        )
        search_telemetry.update({
            "configured": web_res.get("configured"),
            "provider": web_res.get("provider"),
            "provider_display": web_res.get("provider_display"),
            "search_status": web_res.get("search_status"),
            "configuration_error": web_res.get("configuration_error"),
            "setup_guide": web_res.get("setup_guide"),
            "queries_executed": web_res.get("queries_executed", []),
            "matched_urls_count": len(web_res.get("results") or []),
            "latency_ms": web_res.get("latency_ms", 0),
        })

        if web_res.get("configured"):
            ext_checked.append(web_res.get("provider_display") or "Live Web Search")
            if web_res.get("errors"):
                network_errors.extend(web_res["errors"])

            if web_res.get("results"):
                await _emit_stage(
                    stages,
                    progress_callback,
                    "matching",
                    "Matching product records.",
                    detail={"candidate_urls": len(web_res["results"])},
                )
                await _emit_stage(stages, progress_callback, "extracting", "Extracting product details.")
                extracted = await extract_verified_records_from_search_results(clean_bc, web_res["results"])
                accepted_web = extracted.get("accepted_records") or []
                verified_only = [w for w in accepted_web if w.get("exact_barcode_match")]
                unverified_web = [w for w in accepted_web if not w.get("exact_barcode_match")]
                search_telemetry["extracted_pages_count"] = len(verified_only)
                search_telemetry["unverified_candidates_count"] = len(unverified_web)
                search_telemetry["rejected_candidates"] = extracted.get("rejected_candidates") or []
                search_telemetry["unavailable_sources"] = extracted.get("unavailable_sources") or []
                ext_recs.extend(accepted_web)
            else:
                await _emit_stage(stages, progress_callback, "matching", "Matching product records.", detail={"candidate_urls": 0})
        else:
            await _emit_stage(
                stages,
                progress_callback,
                "web_search",
                "Live search API not configured.",
                status="warning",
                detail={"configuration_error": web_res.get("configuration_error")},
            )

        if any(r.get("exact_barcode_match", True) for r in ext_recs):
            _TTL_CACHE[cache_key] = (now, {
                "records": ext_recs,
                "checked": ext_checked,
                "search_telemetry": search_telemetry,
            })
        provider_records.extend(ext_recs)
        sources_checked.extend(ext_checked)

    await _emit_stage(
        stages,
        progress_callback,
        "cross_verifying",
        "Cross-verifying information.",
        detail={"matched_sources_count": len(provider_records)},
    )

    # Enforce strict GTIN equivalence across all provider records before aggregation
    filtered_records: List[Dict[str, Any]] = []
    for rec in provider_records:
        rec_bc = rec.get("barcode") or rec.get("gtin_14")
        if rec_bc and not are_gtins_equivalent(clean_bc, rec_bc):
            logger.warning(
                "Rejected mismatched provider=%r barcode=%r != requested clean_bc=%r",
                rec.get("provider"),
                rec_bc,
                clean_bc,
            )
            continue
        filtered_records.append(rec)
    provider_records = filtered_records

    logger.info(
        "lookup_product barcode=%s gtin_14=%s cache_key=%s records=%d sources=%s",
        clean_bc,
        gtin_info.get("gtin_14"),
        cache_key,
        len(provider_records),
        [(r.get("website_name") or r.get("provider"), r.get("barcode"), r.get("product_name")) for r in provider_records],
    )

    profile = aggregate_product_sources(
        clean_bc,
        gtin_info,
        provider_records,
        ocr_declarations,
        rejected_sources=search_telemetry.get("rejected_candidates") or [],
        unavailable_sources=search_telemetry.get("unavailable_sources") or [],
    )
    basic = profile["basic"]

    # Auto-persist reliably matched, single-identity non-simulated products in Knowledge Base
    if db is not None and profile.get("identified") and not profile.get("identity_conflict"):
        verified_ext = [
            r for r in provider_records
            if (
                not r.get("is_simulated")
                and r.get("exact_barcode_match") is True
                and r.get("verification_level") != "unverified_candidate"
                and r.get("verification_status") != "unverified_candidate"
            )
        ]
        if verified_ext and not kb_is_fresh_complete:
            try:
                save_to_knowledge_base(
                    db=db,
                    payload={
                        "barcode": clean_bc,
                        "product_name": basic["product_name"],
                        "brand": basic["brand"],
                        "category": basic["category"],
                        "subcategory": basic["subcategory"],
                        "variant": basic["variant"],
                        "package_type": basic["package_type"],
                        "net_quantity": basic["net_quantity"],
                        "reference_mrp": profile["pricing"].get("reference_mrp_numeric"),
                        "pricing_source": profile["pricing"].get("pricing_source"),
                        "price_record_date": profile["pricing"].get("price_record_date"),
                        "manufacturer_name": profile["manufacturer"].get("manufacturer_name"),
                        "manufacturer_address": profile["manufacturer"].get("manufacturer_address"),
                        "packer_details": profile["manufacturer"].get("packer_details"),
                        "importer_details": profile["manufacturer"].get("importer_details"),
                        "country_of_origin": profile["manufacturer"].get("country_of_origin"),
                        "consumer_care_number": profile["manufacturer"].get("consumer_care_number"),
                        "consumer_care_email": profile["manufacturer"].get("consumer_care_email"),
                        "official_website": profile["manufacturer"].get("official_website"),
                        "ingredients_text": profile["food"].get("ingredients_text"),
                        "nutriments": profile["food"].get("nutriments"),
                        "allergens": profile["food"].get("allergens"),
                        "veg_non_veg": profile["food"].get("veg_non_veg"),
                        "fssai_license": profile["food"].get("fssai_license"),
                        "image_front_url": basic.get("image_front_url"),
                        "image_ingredients_url": basic.get("image_ingredients_url"),
                        "image_nutrition_url": basic.get("image_nutrition_url"),
                        "sources": profile.get("sources") or [],
                    },
                    is_manufacturer_catalog=False,
                    verification_status="database_verified",
                )
            except Exception:
                # Knowledge Base caching failure must never break live identification response
                pass

    elapsed_ms = int((time.perf_counter() - t_start) * 1000)

    verified_provider_records = [
        r for r in provider_records
        if r.get("verification_status") != "unverified_candidate" and r.get("exact_barcode_match", True)
    ]

    if verified_provider_records:
        is_conflict = bool(profile.get("identity_conflict"))
        msg_done = (
            "Conflicting product identities detected. Additional evidence is required."
            if is_conflict
            else f"Exact identifier match across {len(profile.get('sources') or [])} verified source(s)."
        )
        await _emit_stage(
            stages,
            progress_callback,
            "completed",
            "Conflicting identities require verification." if is_conflict else "Product identification completed.",
            status="warning" if is_conflict else "completed",
            detail={"matched_sources_count": len(profile.get("sources") or []), "processing_time_ms": elapsed_ms},
        )
        primary_src = (
            "Conflicting Sources"
            if is_conflict
            else (verified_provider_records[0].get("website_name") or verified_provider_records[0]["provider"])
        )
        return {
            "barcode": clean_bc,
            "gtin_14": gtin_info.get("gtin_14"),
            "barcode_format": gtin_info["format"],
            "format_valid": True,
            "format_note": None,
            "source_name": primary_src,
            "is_available": True,
            "is_simulated": False,
            "identity_conflict": is_conflict,
            "identification_status": profile.get("identification_status", "Exact identifier match"),
            "product_name": None if is_conflict else basic["product_name"],
            "brand": basic["brand"],
            "category": None if is_conflict else basic["category"],
            "quantity": basic.get("net_quantity"),
            "ingredients_text": None if is_conflict else profile["food"]["ingredients_text"],
            "nutritional_info": None if is_conflict else profile["food"]["nutritional_summary"],
            "country_of_origin": profile["manufacturer"]["country_of_origin"],
            "status_message": msg_done,
            "sources_checked": list(dict.fromkeys(sources_checked)),
            "processing_stages": stages,
            "processing_time_ms": elapsed_ms,
            "search_telemetry": search_telemetry,
            "profile": profile,
            "raw_payload": {"image_url": basic["image_front_url"], "sources_count": len(profile.get("sources") or [])},
        }

    cfg_err = search_telemetry.get("configuration_error") if not search_telemetry.get("configured") else None
    if cfg_err:
        status_msg = f"Product not found — additional evidence required. ({cfg_err}) Activating OCR identification."
    elif network_errors:
        status_msg = "Product not found — additional evidence required. External databases unreachable; Activating OCR identification."
    else:
        status_msg = "Product not found — additional evidence required. Activating OCR identification."

    await _emit_stage(
        stages,
        progress_callback,
        "completed",
        "Identification finished with no external match.",
        status="warning",
        detail={"processing_time_ms": elapsed_ms},
    )

    return {
        "barcode": clean_bc,
        "gtin_14": gtin_info.get("gtin_14"),
        "barcode_format": gtin_info["format"],
        "format_valid": True,
        "format_note": None,
        "source_name": "Search API Not Configured" if cfg_err else ("External Databases Unavailable" if network_errors else "Unavailable in External Sources"),
        "is_available": False,
        "is_simulated": False,
        "product_name": None,
        "brand": None,
        "category": None,
        "quantity": None,
        "ingredients_text": None,
        "nutritional_info": None,
        "country_of_origin": None,
        "status_message": status_msg,
        "sources_checked": list(dict.fromkeys(sources_checked)),
        "processing_stages": stages,
        "processing_time_ms": elapsed_ms,
        "search_telemetry": search_telemetry,
        "profile": profile,
        "raw_payload": {"message": status_msg, "network_errors": network_errors, "configuration_error": cfg_err},
    }
