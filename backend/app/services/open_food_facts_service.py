import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import httpx
from app.config import get_settings
from app.services.extraction_quality_service import (
    clean_extracted_brand,
    format_canonical_quantity,
    is_valid_extracted_product_name,
)
from app.services.gtin_validation_service import are_gtins_equivalent

OFF_USER_AGENT = "NIYAM360-ComplianceInvestigator/1.0 (https://niyam360.local)"


async def _get_with_retry(url: str, params: Optional[Dict[str, Any]] = None, retries: int = 2) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    settings = get_settings()
    last_err: Optional[str] = None
    for attempt in range(retries):
        try:
            async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                resp = await client.get(url, params=params, headers={"User-Agent": OFF_USER_AGENT})
                if resp.status_code == 200:
                    return resp.json(), None
                if resp.status_code == 404:
                    return None, "not_in_provider"
                last_err = f"HTTP {resp.status_code}"
        except httpx.TimeoutException:
            last_err = "timeout"
        except Exception as exc:
            last_err = type(exc).__name__
        if attempt < retries - 1:
            await asyncio.sleep(0.25 * (attempt + 1))
    return None, last_err


def normalize_indian_category(raw_categories: str, source_default: str = "Packaged foods") -> Tuple[str, Optional[str]]:
    """Map Open*Facts categories to NIYAM 360 Indian commodity categories & subcategories."""
    cat_low = (raw_categories or "").lower()
    if any(k in cat_low for k in ("biscuit", "cookie", "cracker")):
        return "Packaged foods", "Biscuits"
    if any(k in cat_low for k in ("snack", "chips", "namkeen", "crisps")):
        return "Packaged foods", "Snacks"
    if any(k in cat_low for k in ("chocolate", "candy", "confection", "sweet")):
        return "Packaged foods", "Chocolates & Confectionery"
    if any(k in cat_low for k in ("dairy", "milk", "cheese", "butter", "paneer", "curd", "yogurt", "ghee")):
        return "Packaged foods", "Dairy products"
    if any(k in cat_low for k in ("noodle", "pasta", "cereal", "flour", "rice", "spice", "sauce", "spread", "jam")):
        return "Packaged foods", "Packaged foods"
    if any(k in cat_low for k in ("beverage", "drink", "juice", "tea", "coffee", "soda", "water", "cola")):
        return "Beverages", "Beverages"
    if any(k in cat_low for k in ("cosmetic", "makeup", "lipstick", "serum", "moisturizer", "lotion", "sunscreen")):
        return "Cosmetics", "Cosmetics"
    if any(k in cat_low for k in ("shampoo", "soap", "toothpaste", "personal care", "hygiene", "deodorant", "hair oil")):
        return "Personal care", "Personal care"
    if any(k in cat_low for k in ("detergent", "cleaner", "household", "dishwash")):
        return "Household products", "Household products"
    if any(k in cat_low for k in ("electronic", "usb", "cable", "charger")):
        return "Electronic accessories", "Electronic accessories"
    if any(k in cat_low for k in ("stationery", "pen", "notebook", "paper")):
        return "Stationery", "Stationery"
    return source_default, None


def _extract_veg_nonveg(prod: Dict[str, Any]) -> Optional[str]:
    labels = str(prod.get("labels") or "").lower()
    analysis = " ".join(str(x) for x in (prod.get("ingredients_analysis_tags") or [])).lower()
    if "non-vegetarian" in labels or "non-vegetarian" in analysis:
        return "Non-Vegetarian"
    if "vegetarian" in labels or "en:vegetarian" in analysis or "vegan" in labels:
        return "Vegetarian"
    return None


def _parse_open_facts_payload(prod: Dict[str, Any], barcode: str, source_name: str, default_cat: str) -> Dict[str, Any]:
    categories = str(prod.get("categories") or "")
    cat, subcat = normalize_indian_category(categories, default_cat)

    nutr_raw = prod.get("nutriments") or {}
    nutriments: Dict[str, Any] = {}
    nutr_map = [
        ("energy_kcal", "energy-kcal_100g", "kcal"),
        ("protein_g", "proteins_100g", "g"),
        ("carbohydrates_g", "carbohydrates_100g", "g"),
        ("sugars_g", "sugars_100g", "g"),
        ("fat_g", "fat_100g", "g"),
        ("saturated_fat_g", "saturated-fat_100g", "g"),
        ("sodium_mg", "sodium_100g", "g"),
    ]
    summary_parts: List[str] = []
    for out_k, off_k, unit in nutr_map:
        val = nutr_raw.get(off_k)
        if val is not None:
            if out_k == "sodium_mg":
                mg_val = round(float(val) * 1000.0, 2)
                nutriments[out_k] = f"{mg_val} mg"
            else:
                nutriments[out_k] = f"{val} {unit}"
            summary_parts.append(f"{out_k.replace('_', ' ').title()}: {nutriments[out_k]}")

    qty_str = prod.get("quantity")
    if not qty_str and prod.get("product_quantity"):
        qty_str = f"{prod.get('product_quantity')} {prod.get('product_quantity_unit') or ''}".strip()
    qty_str = format_canonical_quantity(qty_str) or qty_str

    raw_name_candidates = (
        prod.get("product_name_en"),
        prod.get("product_name"),
        prod.get("product_name_fr"),
        prod.get("product_name_de"),
        prod.get("product_name_es"),
        prod.get("generic_name_en"),
        prod.get("generic_name"),
    )
    resolved_prod_name: Optional[str] = None
    for cand_n in raw_name_candidates:
        if cand_n and is_valid_extracted_product_name(str(cand_n)):
            resolved_prod_name = str(cand_n).strip()
            break

    resolved_brand = clean_extracted_brand(prod.get("brands"))

    countries_tags = " ".join(str(c) for c in (prod.get("countries_tags") or [])).lower()
    is_india_market = "india" in countries_tags or "india" in str(prod.get("countries") or "").lower()
    host_map = {
        "Open Food Facts": "world.openfoodfacts.org",
        "Open Beauty Facts": "world.openbeautyfacts.org",
        "Open Products Facts": "world.openproductsfacts.org",
    }
    bc_val = str(prod.get("code") or barcode)
    page_url = f"https://{host_map.get(source_name, 'world.openfoodfacts.org')}/product/{bc_val}"

    return {
        "provider": source_name,
        "website_name": host_map.get(source_name, source_name),
        "url": page_url,
        "verification_status": "database_verified",
        "is_available": True,
        "is_simulated": False,
        "is_india_variant": is_india_market,
        "exact_barcode_match": True,
        "match_reason": "exact_gtin_database",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "barcode": bc_val,
        "product_name": resolved_prod_name,
        "brand": resolved_brand,
        "category": cat,
        "subcategory": subcat,
        "variant": prod.get("generic_name") or subcat,
        "package_type": prod.get("packaging"),
        "net_quantity": qty_str,
        "ingredients_text": prod.get("ingredients_text_en") or prod.get("ingredients_text"),
        "nutriments": nutriments,
        "nutritional_summary": ", ".join(summary_parts) if summary_parts else None,
        "allergens": prod.get("allergens") or (", ".join(prod.get("allergens_tags") or []) if prod.get("allergens_tags") else None),
        "veg_non_veg": _extract_veg_nonveg(prod),
        "country_of_origin": prod.get("origins") or prod.get("manufacturing_places") or prod.get("countries"),
        "manufacturer_name": prod.get("manufacturing_places") or prod.get("brands"),
        "image_front_url": prod.get("image_front_url") or prod.get("image_url"),
        "image_ingredients_url": prod.get("image_ingredients_url"),
        "image_nutrition_url": prod.get("image_nutrition_url"),
        "labels": prod.get("labels"),
        "last_modified": prod.get("last_modified_t"),
        "attribution": f"Data retrieved from {source_name} (ODbL)",
    }


async def fetch_open_food_facts(barcode: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not get_settings().OPEN_FOOD_FACTS_ENABLED:
        return None, "disabled"
    url = f"https://world.openfoodfacts.org/api/v2/product/{barcode}.json"
    data, err = await _get_with_retry(url)
    if not data or data.get("status") != 1 or not data.get("product"):
        return None, err or "not_in_provider"
    prod = data["product"]
    if prod.get("code") and not are_gtins_equivalent(str(prod.get("code")), barcode):
        return None, "not_in_provider"
    return _parse_open_facts_payload(prod, barcode, "Open Food Facts", "Packaged foods"), None


async def search_open_food_facts(query: str, page_size: int = 8) -> List[Dict[str, Any]]:
    if not get_settings().OPEN_FOOD_FACTS_ENABLED or not query.strip():
        return []
    # Prefer India-sold variants via countries_tags_en=india first, then global fallback
    results: List[Dict[str, Any]] = []
    for params in [
        {"search_terms": query, "search_simple": 1, "action": "process", "json": 1, "page_size": page_size, "countries_tags_en": "india"},
        {"search_terms": query, "search_simple": 1, "action": "process", "json": 1, "page_size": page_size},
    ]:
        data, _ = await _get_with_retry("https://world.openfoodfacts.org/cgi/search.pl", params=params, retries=1)
        if data and isinstance(data.get("products"), list):
            for p in data["products"]:
                parsed = _parse_open_facts_payload(p, str(p.get("code") or ""), "Open Food Facts", "Packaged foods")
                if parsed.get("product_name"):
                    results.append(parsed)
        if len(results) >= 3:
            break
    return results[:page_size]
