from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models import Product, ProductKnowledgeEntry
from app.services.gtin_validation_service import validate_and_normalize_gtin
from app.services.open_beauty_facts_service import search_open_beauty_and_products
from app.services.open_food_facts_service import search_open_food_facts
from app.services.product_lookup_service import DEMO_CATALOG, lookup_product_barcode_first

DEMO_BARCODE_CATALOG = DEMO_CATALOG


def validate_barcode_format(barcode: str) -> Dict[str, Any]:
    res = validate_and_normalize_gtin(barcode)
    return {
        "valid": res["valid"],
        "format": res["format"],
        "reason": res.get("reason"),
        "barcode": res.get("barcode"),
        "gtin_14": res.get("gtin_14"),
        "gs1": res.get("gs1"),
    }


async def lookup_barcode(barcode: str, barcode_format: Optional[str] = None, db: Optional[Session] = None) -> Dict[str, Any]:
    return await lookup_product_barcode_first(barcode, barcode_format=barcode_format, db=db)


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


async def search_products_by_name_brand(
    product_name: str = "",
    brand: str = "",
    category: str = "",
    net_quantity: str = "",
    db: Optional[Session] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    """
    Search Local Knowledge Base + Open Food Facts (India-first) + Open Beauty/Products Facts
    using OCR-extracted or user-entered product name and brand.
    """
    query_terms = " ".join(p for p in [brand.strip(), product_name.strip()] if p).strip()
    if not query_terms or len(query_terms) < 2:
        return {
            "query": query_terms,
            "matches": [],
            "status_message": "Enter a product name or brand to search configured databases.",
        }

    candidates: List[Dict[str, Any]] = []
    seen_keys = set()

    def _add_cand(item: Dict[str, Any]):
        dedup_key = f"{(item.get('barcode') or '').strip()}|{(item.get('product_name') or '').lower().strip()}"
        if dedup_key in seen_keys:
            return
        seen_keys.add(dedup_key)

        name_sim = _similarity(product_name, item.get("product_name") or "") if product_name else 0.45
        brand_sim = _similarity(brand, item.get("brand") or "") if brand else 0.45
        cat_match = 0.15 if (category and item.get("category") and category.lower() == item["category"].lower()) else 0.0
        qty_match = 0.15 if (net_quantity and item.get("net_quantity") and net_quantity.lower().replace(" ", "") in item["net_quantity"].lower().replace(" ", "")) else 0.0
        india_boost = 0.08 if item.get("is_india_variant") else 0.0

        score = round(min(0.99, name_sim * 0.48 + brand_sim * 0.24 + cat_match + qty_match + india_boost), 3)
        item["match_score"] = score
        item["match_tier"] = "unverified_candidate"
        item["exact_gtin_match"] = False
        candidates.append(item)

    q_tokens = [tok for tok in query_terms.lower().split() if len(tok) >= 3]

    if db is not None:
        for kb in db.query(ProductKnowledgeEntry).all():
            blob = f"{kb.brand or ''} {kb.product_name or ''}".lower()
            if any(tok in blob for tok in q_tokens):
                _add_cand({
                    "barcode": kb.barcode,
                    "product_name": kb.product_name,
                    "brand": kb.brand,
                    "category": kb.category,
                    "net_quantity": kb.net_quantity,
                    "quantity": kb.net_quantity,
                    "ingredients_text": kb.ingredients_text,
                    "country_of_origin": kb.country_of_origin,
                    "image_url": kb.image_front_url,
                    "source_name": "NIYAM 360 Knowledge Base",
                    "is_simulated": False,
                    "is_india_variant": True,
                })

        for p in db.query(Product).all():
            blob = f"{p.brand or ''} {p.name or ''}".lower()
            if any(tok in blob for tok in q_tokens):
                _add_cand({
                    "barcode": p.barcode,
                    "product_name": p.name,
                    "brand": p.brand,
                    "category": p.category,
                    "net_quantity": None,
                    "quantity": None,
                    "ingredients_text": None,
                    "country_of_origin": p.country_of_origin,
                    "image_url": None,
                    "source_name": "Local Product Registry",
                    "is_simulated": p.barcode in DEMO_CATALOG,
                    "is_india_variant": True,
                })

    off_hits = await search_open_food_facts(query_terms, page_size=6)
    for h in off_hits:
        _add_cand({
            "barcode": h.get("barcode"),
            "product_name": h.get("product_name"),
            "brand": h.get("brand"),
            "category": h.get("category"),
            "net_quantity": h.get("net_quantity"),
            "quantity": h.get("net_quantity"),
            "ingredients_text": h.get("ingredients_text"),
            "nutriments": h.get("nutriments"),
            "country_of_origin": h.get("country_of_origin"),
            "image_url": h.get("image_front_url"),
            "source_name": h.get("provider", "Open Food Facts"),
            "is_simulated": False,
            "is_india_variant": bool(h.get("is_india_variant")),
        })

    obf_hits = await search_open_beauty_and_products(query_terms, category=category, page_size=4)
    for h in obf_hits:
        _add_cand({
            "barcode": h.get("barcode"),
            "product_name": h.get("product_name"),
            "brand": h.get("brand"),
            "category": h.get("category"),
            "net_quantity": h.get("net_quantity"),
            "quantity": h.get("net_quantity"),
            "ingredients_text": h.get("ingredients_text"),
            "country_of_origin": h.get("country_of_origin"),
            "image_url": h.get("image_front_url"),
            "source_name": h.get("provider", "Open Beauty Facts"),
            "is_simulated": False,
            "is_india_variant": bool(h.get("is_india_variant")),
        })

    candidates.sort(key=lambda c: c["match_score"], reverse=True)
    top = candidates[:limit]
    return {
        "query": query_terms,
        "matches": top,
        "status_message": (
            f"Found {len(top)} candidate product match(es). Select the exact product variant."
            if top
            else "No database match found for product name; continue using physical packaging OCR."
        ),
    }
