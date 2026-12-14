from typing import Any, Dict, List, Optional, Tuple
from app.config import get_settings
from app.services.gtin_validation_service import are_gtins_equivalent
from app.services.open_food_facts_service import _get_with_retry, _parse_open_facts_payload


async def fetch_open_beauty_facts(barcode: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not get_settings().OPEN_BEAUTY_FACTS_ENABLED:
        return None, "disabled"
    url = f"https://world.openbeautyfacts.org/api/v2/product/{barcode}.json"
    data, err = await _get_with_retry(url)
    if not data or data.get("status") != 1 or not data.get("product"):
        return None, err or "not_in_provider"
    prod = data["product"]
    if prod.get("code") and not are_gtins_equivalent(str(prod.get("code")), barcode):
        return None, "not_in_provider"
    return _parse_open_facts_payload(prod, barcode, "Open Beauty Facts", "Cosmetics"), None


async def fetch_open_products_facts(barcode: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not get_settings().OPEN_PRODUCTS_FACTS_ENABLED:
        return None, "disabled"
    url = f"https://world.openproductsfacts.org/api/v2/product/{barcode}.json"
    data, err = await _get_with_retry(url)
    if not data or data.get("status") != 1 or not data.get("product"):
        return None, err or "not_in_provider"
    prod = data["product"]
    if prod.get("code") and not are_gtins_equivalent(str(prod.get("code")), barcode):
        return None, "not_in_provider"
    return _parse_open_facts_payload(prod, barcode, "Open Products Facts", "Household products"), None


async def search_open_beauty_and_products(query: str, category: str = "", page_size: int = 5) -> List[Dict[str, Any]]:
    settings = get_settings()
    if not query.strip():
        return []
    endpoints = []
    if settings.OPEN_BEAUTY_FACTS_ENABLED:
        endpoints.append(("https://world.openbeautyfacts.org/cgi/search.pl", "Open Beauty Facts", "Cosmetics"))
    if settings.OPEN_PRODUCTS_FACTS_ENABLED:
        endpoints.append(("https://world.openproductsfacts.org/cgi/search.pl", "Open Products Facts", "Household products"))

    out: List[Dict[str, Any]] = []
    for url, sname, def_cat in endpoints:
        data, _ = await _get_with_retry(
            url,
            params={"search_terms": query, "search_simple": 1, "action": "process", "json": 1, "page_size": page_size},
            retries=1,
        )
        if data and isinstance(data.get("products"), list):
            for p in data["products"]:
                parsed = _parse_open_facts_payload(p, str(p.get("code") or ""), sname, def_cat)
                if parsed.get("product_name"):
                    out.append(parsed)
    return out[:page_size]
