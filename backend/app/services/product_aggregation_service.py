from difflib import SequenceMatcher
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from app.services.extraction_quality_service import (
    are_quantities_equivalent,
    clean_extracted_brand,
    format_canonical_quantity,
    is_valid_extracted_product_name,
    normalize_quantity_value,
)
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

_STOP_TOKENS = {
    "the", "and", "with", "for", "pack", "pcs", "piece", "pieces", "single",
    "buy", "online", "india", "new", "by", "in", "of", "at", "status", "audit",
    "fmcg", "halal", "scano", "product", "originality", "gm", "gms", "gram",
    "grams", "kg", "kgs", "mg", "ml", "ltr", "litre", "litres", "pot", "jar",
    "tub", "bottle", "can", "tin", "box", "pouch", "sachet", "bar", "e",
}

_VARIANT_MODIFIERS = {
    "vanilla", "chocolate", "strawberry", "blueberry", "mango", "orange", "lemon",
    "mint", "coffee", "caramel", "butterscotch", "honey", "classic", "original",
    "masala", "curry", "atta", "oats", "spicy", "hot", "mild", "sweet", "salted",
    "unsalted", "diet", "zero", "sugarfree", "light", "dark", "white", "gold",
    "special", "reserve", "tuna", "chicken", "seasoning", "biscuits", "noodles",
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


def _canonical_source_key(rec: Dict[str, Any]) -> str:
    """Collapse regional subdomains and API/HTML pairs of the same website into one canonical key."""
    prov = str(rec.get("provider") or "").strip()
    if prov in ("Authorized Manufacturer Catalog", "Manufacturer Catalog"):
        return "manufacturer_catalog"
    if prov == "GS1 Verified Registry":
        return "gs1_registry"
    if prov == "Simulated Demonstration Catalog":
        return "simulated_demo"
    if prov == "NIYAM 360 Knowledge Base":
        return "niyam360_kb"
    if prov == "NIYAM 360 Local Product Registry":
        return "niyam360_local"

    host = str(rec.get("website_name") or "").strip().lower()
    if not host and rec.get("url"):
        try:
            host = (urlparse(str(rec["url"])).hostname or "").lower()
        except Exception:
            host = ""
    if not host:
        host = prov.lower()

    for prefix in ("www.", "world.", "in-hi.", "in.", "au.", "uk.", "us.", "en.", "fr.", "de."):
        if host.startswith(prefix):
            host = host[len(prefix):]

    if "openfoodfacts" in host or prov == "Open Food Facts":
        return "openfoodfacts.org"
    if "openbeautyfacts" in host or prov == "Open Beauty Facts":
        return "openbeautyfacts.org"
    if "openproductsfacts" in host or prov == "Open Products Facts":
        return "openproductsfacts.org"
    return host or "unknown"


def _normalize_identity_name(name: Optional[str], brand: Optional[str] = None, strip_brand: bool = True) -> str:
    """Normalize a product title by removing site suffixes, brand names, quantities, and noise."""
    s = str(name or "").strip().lower()
    if not s:
        return ""
    s = re.split(r"\s*[\|\u2013\u2014]\s*|\s+-\s+", s)[0]
    s = re.sub(r"\b\d+(?:\.\d+)?\s*(?:grams?|gms?|gm|g|kgs?|kg|mg|ml|ltr|l|pcs|pack)\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    tokens = [t for t in s.split() if len(t) >= 2 and t not in _STOP_TOKENS]
    if strip_brand and brand:
        b_clean = re.sub(r"[^a-z0-9\s]", " ", str(brand).lower())
        if "/facets/" not in str(brand).lower():
            b_toks = set(b_clean.split())
            filtered = [t for t in tokens if t not in b_toks]
            if filtered:
                tokens = filtered
    return " ".join(tokens)


def _identity_tokens(name: Optional[str], brand: Optional[str] = None) -> Set[str]:
    norm = _normalize_identity_name(name, brand=brand)
    return {t for t in norm.split() if len(t) >= 2}


def are_product_identities_compatible(
    name_a: Optional[str],
    brand_a: Optional[str],
    name_b: Optional[str],
    brand_b: Optional[str],
) -> bool:
    """
    Determine whether two product names refer to the same underlying product (accounting for
    retailer wording, language/brand prefixing, or container differences) versus materially
    different products/variants (e.g. 'Chunk Light Tuna' vs 'Cajun Seasoning', 'Oreo Strawberry' vs 'Oreo Original').
    """
    na_stripped = _normalize_identity_name(name_a, brand=brand_a, strip_brand=True)
    nb_stripped = _normalize_identity_name(name_b, brand=brand_b, strip_brand=True)
    na_full = _normalize_identity_name(name_a, brand=None, strip_brand=False)
    nb_full = _normalize_identity_name(name_b, brand=None, strip_brand=False)

    if not na_full or not nb_full:
        return True
    if na_stripped == nb_stripped or na_full == nb_full:
        return True

    ta_full = set(na_full.split())
    tb_full = set(nb_full.split())
    ta_s = set(na_stripped.split())
    tb_s = set(nb_stripped.split())

    # Reject explicit variant-modifier conflicts (e.g. Strawberry vs Chocolate / Original, Tuna vs Seasoning)
    va = ta_s & _VARIANT_MODIFIERS
    vb = tb_s & _VARIANT_MODIFIERS
    if va and vb and va.isdisjoint(vb):
        return False

    # Check overlap on both full name (preserves sub-brand like 'Nutella' when brand='Ferrero, Nutella')
    # and brand-stripped name
    for ta, tb, s_a, s_b in ((ta_s, tb_s, na_stripped, nb_stripped), (ta_full, tb_full, na_full, nb_full)):
        if not ta or not tb:
            continue
        inter = ta & tb
        shorter_len = min(len(ta), len(tb))
        union_len = len(ta | tb)
        if shorter_len > 0 and (len(inter) / shorter_len) >= 0.5:
            # Make sure brand-only match doesn't falsely equate distinct products of same brand
            combined_brands = f"{brand_a or ''} {brand_b or ''}".lower()
            brand_toks = set(re.sub(r"[^a-z0-9\s]", " ", combined_brands).split())
            non_brand_inter = inter - brand_toks
            # Accept if intersection contains non-brand tokens OR one side is solely the sub-brand product name itself
            if non_brand_inter or ta == inter or tb == inter:
                return True
        if union_len > 0 and (len(inter) / union_len) >= 0.4:
            combined_brands = f"{brand_a or ''} {brand_b or ''}".lower()
            brand_toks = set(re.sub(r"[^a-z0-9\s]", " ", combined_brands).split())
            if (inter - brand_toks) or ta == inter or tb == inter:
                return True
        if SequenceMatcher(None, s_a, s_b).ratio() >= 0.72:
            return True

    return False


def _clean_brand(raw_brand: Any) -> Optional[str]:
    return clean_extracted_brand(str(raw_brand) if raw_brand is not None else None)


def _parse_price_num(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"(\d+(?:\.\d{1,2})?)", str(v).replace(",", ""))
    return float(m.group(1)) if m else None


def _deduplicate_canonical_records(records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Deduplicate verified records by canonical host/registry, keeping only independent corroborating
    external sources. Isolates local cache ('NIYAM 360 Knowledge Base') when live external
    records already exist so cached records never double-count themselves.
    Returns (deduped_live_or_cache_records, cache_records_excluded_from_count).
    """
    sorted_input = sorted(records, key=_provider_rank)
    by_canon: Dict[str, Dict[str, Any]] = {}

    for rec in sorted_input:
        cleaned = dict(rec)
        cleaned["brand"] = _clean_brand(cleaned.get("brand"))
        cleaned["canonical_source"] = _canonical_source_key(cleaned)
        canon = cleaned["canonical_source"]

        if canon not in by_canon:
            by_canon[canon] = cleaned
        else:
            existing = by_canon[canon]
            # Enrich missing attribute from same canonical domain only if compatible
            if are_product_identities_compatible(
                existing.get("product_name"),
                existing.get("brand"),
                cleaned.get("product_name"),
                cleaned.get("brand"),
            ):
                for fill_k in ("net_quantity", "quantity", "reference_mrp", "reference_mrp_numeric", "online_selling_price", "ingredients_text", "country_of_origin"):
                    if not existing.get(fill_k) and cleaned.get(fill_k):
                        existing[fill_k] = cleaned[fill_k]

    live_external = [r for k, r in by_canon.items() if k not in ("niyam360_kb", "niyam360_local")]
    cache_only = [r for k, r in by_canon.items() if k in ("niyam360_kb", "niyam360_local")]

    if live_external:
        # Never inflate source count by counting local KB cache alongside matching live sources,
        # UNLESS the cache carries a conflicting product identity or different quantity/brand!
        conflicting_or_divergent_cache: List[Dict[str, Any]] = []
        primary_live = live_external[0]
        for cr in cache_only:
            same_id = are_product_identities_compatible(
                primary_live.get("product_name"),
                primary_live.get("brand"),
                cr.get("product_name"),
                cr.get("brand"),
            )
            qty_differs = bool(
                cr.get("net_quantity")
                and primary_live.get("net_quantity")
                and not are_quantities_equivalent(cr.get("net_quantity"), primary_live.get("net_quantity"))
            )
            if (not same_id) or qty_differs:
                conflicting_or_divergent_cache.append(cr)
        return live_external + conflicting_or_divergent_cache, [c for c in cache_only if c not in conflicting_or_divergent_cache]

    return cache_only, []


def aggregate_product_sources(
    barcode: str,
    gtin_info: Dict[str, Any],
    provider_records: List[Dict[str, Any]],
    ocr_declarations: Optional[Dict[str, Any]] = None,
    online_price: Optional[float] = None,
    receipt_price: Optional[float] = None,
    rejected_sources: Optional[List[Dict[str, Any]]] = None,
    unavailable_sources: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Combine verified product records strictly matching the exact GTIN/variant.
    - Rejects loading placeholders, bot walls, and invalid extractions before identity clustering.
    - Deduplicates canonical domains & local caches to avoid inflated source counts.
    - Detects fundamentally conflicting product identities (e.g. 'Chunk Light Tuna' vs 'Cajun Seasoning')
      and blocks premature identity/dietary/compliance determination until resolved via physical evidence.
    - Isolates unverified candidates and unavailable sources separately from conflicts.
    """
    ocr_declarations = ocr_declarations or {}
    raw_rejected = list(rejected_sources or [])
    raw_unavailable = list(unavailable_sources or [])

    valid_provider_records: List[Dict[str, Any]] = []
    for r in provider_records:
        pname_cand = r.get("product_name")
        if pname_cand is not None and not is_valid_extracted_product_name(str(pname_cand)):
            raw_rejected.append({
                "url": r.get("url"),
                "domain": r.get("website_name") or r.get("provider") or "External Source",
                "product_name": pname_cand,
                "rejection_type": "invalid_extraction",
                "reason": f"Invalid extraction — rejected non-product placeholder ('{pname_cand}').",
            })
            continue
        valid_provider_records.append(r)

    verified_raw = [
        r for r in valid_provider_records
        if r.get("verification_status") != "unverified_candidate" and r.get("exact_barcode_match", True)
    ]
    unverified_candidates = [
        {
            "provider": r.get("provider"),
            "website_name": r.get("website_name") or r.get("provider"),
            "url": r.get("url"),
            "product_name": r.get("product_name"),
            "brand": _clean_brand(r.get("brand")),
            "net_quantity": r.get("net_quantity"),
            "reference_mrp": r.get("reference_mrp"),
            "online_selling_price": r.get("online_selling_price"),
            "match_reason": r.get("match_reason"),
            "retrieved_at": r.get("retrieved_at"),
        }
        for r in valid_provider_records
        if r.get("verification_status") == "unverified_candidate" or not r.get("exact_barcode_match", True)
    ]

    deduped_recs, skipped_cache_recs = _deduplicate_canonical_records(verified_raw)

    # Group deduplicated verified records into compatible product-identity clusters
    identity_clusters: List[List[Dict[str, Any]]] = []
    for r in deduped_recs:
        r_name = r.get("product_name")
        r_brand = r.get("brand")
        placed = False
        for cluster in identity_clusters:
            anchor = cluster[0]
            if are_product_identities_compatible(anchor.get("product_name"), anchor.get("brand"), r_name, r_brand):
                cluster.append(r)
                placed = True
                break
        if not placed:
            identity_clusters.append([r])

    # Check if physical OCR provides a product_name to resolve multiple conflicting clusters
    ocr_pname = str(ocr_declarations.get("product_name") or "").strip()
    ocr_brand = _clean_brand(ocr_declarations.get("brand_name"))
    identity_conflict = False
    identity_candidates: List[Dict[str, Any]] = []
    conflicting_sources: List[Dict[str, Any]] = []
    sorted_recs: List[Dict[str, Any]] = list(deduped_recs)

    if len(identity_clusters) > 1:
        for idx, cl in enumerate(identity_clusters):
            rep = cl[0]
            identity_candidates.append({
                "candidate_index": idx + 1,
                "product_name": rep.get("product_name"),
                "brand": rep.get("brand"),
                "barcode": barcode,
                "net_quantity": rep.get("net_quantity") or rep.get("quantity"),
                "category": rep.get("category"),
                "veg_non_veg": rep.get("veg_non_veg"),
                "image_front_url": rep.get("image_front_url"),
                "sources": [
                    {
                        "provider": x.get("provider"),
                        "website_name": x.get("website_name") or x.get("provider"),
                        "url": x.get("url"),
                        "verification_status": x.get("verification_status"),
                        "match_reason": x.get("match_reason"),
                        "retrieved_at": x.get("retrieved_at"),
                    }
                    for x in cl
                ],
                "supporting_evidence": ", ".join(
                    filter(None, [
                        f"Category: {rep.get('category')}" if rep.get("category") else None,
                        f"Qty: {rep.get('net_quantity')}" if rep.get("net_quantity") else None,
                        f"Veg/Non-Veg: {rep.get('veg_non_veg')}" if rep.get("veg_non_veg") else None,
                    ])
                ) or "Exact GTIN record match",
            })
            for x in cl:
                conflicting_sources.append({
                    "provider": x.get("provider"),
                    "website_name": x.get("website_name") or x.get("provider"),
                    "url": x.get("url"),
                    "product_identifier": gtin_info.get("gtin_14") or barcode,
                    "product_name": x.get("product_name"),
                    "brand": x.get("brand"),
                    "net_quantity": x.get("net_quantity") or x.get("quantity"),
                    "verification_status": "conflicting_information",
                    "exact_barcode_match": True,
                    "match_reason": x.get("match_reason"),
                    "retrieved_at": x.get("retrieved_at"),
                })

        matching_clusters = (
            [cl for cl in identity_clusters if are_product_identities_compatible(ocr_pname, ocr_brand, cl[0].get("product_name"), cl[0].get("brand"))]
            if ocr_pname
            else []
        )
        if len(matching_clusters) == 1:
            # Physical front-label OCR uniquely corroborated one identity
            sorted_recs = matching_clusters[0]
            identity_conflict = False
        else:
            identity_conflict = True
            sorted_recs = []

    conflicts: List[Dict[str, Any]] = []
    field_provenance: Dict[str, Dict[str, Any]] = {}
    sources_used: List[Dict[str, Any]] = []

    for r in sorted_recs:
        sources_used.append({
            "provider": r.get("provider"),
            "website_name": r.get("website_name") or r.get("canonical_source") or r.get("provider"),
            "url": r.get("url"),
            "product_identifier": gtin_info.get("gtin_14") or barcode,
            "verification_status": r.get("verification_status", "database_verified"),
            "is_simulated": bool(r.get("is_simulated")),
            "exact_barcode_match": r.get("exact_barcode_match", True),
            "match_reason": r.get("match_reason"),
            "retrieved_fields": r.get("retrieved_fields") or [],
            "retrieved_at": r.get("retrieved_at"),
            "attribution": r.get("attribution"),
            "last_updated": r.get("last_updated") or r.get("last_modified") or r.get("retrieved_at"),
        })

    if identity_conflict:
        conflicts.append({
            "field": "product_identity",
            "values": [
                {
                    "value": f"{c['product_name']} ({c['brand'] or 'Brand N/A'})",
                    "source": c["sources"][0]["website_name"] if c["sources"] else "External Source",
                    "status": "conflicting_information",
                }
                for c in identity_candidates
            ],
        })

    def _resolve_field(field_key: str, rec_keys: List[str], ocr_key: Optional[str] = None) -> Optional[Any]:
        vals_by_source: List[Dict[str, Any]] = []
        # Never pull dependent identity/food fields from unmerged conflicting sources
        if not identity_conflict:
            for r in sorted_recs:
                for rk in rec_keys:
                    val = r.get(rk)
                    if val is not None and str(val).strip():
                        vals_by_source.append({
                            "value": val,
                            "source": r.get("website_name") or r.get("provider"),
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
                "status": "conflicting_information" if identity_conflict else "information_unavailable",
            }
            return None

        # Group compatible records cleanly into unique normalized values
        known_brands = " ".join(
            b for b in [r.get("brand") for r in sorted_recs] if b and not str(b).startswith("/")
        )
        unique_norm: Dict[str, Dict[str, Any]] = {}
        brand_token_sets: List[Set[str]] = []

        for item in vals_by_source:
            if field_key == "product_name":
                ns = _normalize_identity_name(str(item["value"]), brand=known_brands) or _normalize_identity_name(str(item["value"]), brand=None, strip_brand=False)
                # Also merge if two names are already identity-compatible
                matched_key = None
                for k_ex, it_ex in unique_norm.items():
                    if are_product_identities_compatible(str(it_ex["value"]), known_brands, str(item["value"]), known_brands):
                        matched_key = k_ex
                        break
                if matched_key:
                    continue
            elif field_key == "brand":
                cb = _clean_brand(item["value"])
                if not cb:
                    continue
                btoks = {t for t in re.split(r"[,;/|\s]+", cb.lower()) if len(t) >= 2}
                # Subset/superset brands ('Ferrero' vs 'Ferrero, Nutella') do not conflict
                merged_brand = False
                for ex_set in brand_token_sets:
                    if btoks <= ex_set or ex_set <= btoks:
                        ex_set.update(btoks)
                        merged_brand = True
                        break
                if merged_brand:
                    continue
                brand_token_sets.append(btoks)
                ns = _norm_str(cb)
            elif field_key == "net_quantity":
                nq = normalize_quantity_value(str(item["value"]))
                ns = nq["comparable_key"] if nq else _norm_str(item["value"])
            else:
                ns = _norm_str(item["value"])
            if ns and ns not in unique_norm:
                unique_norm[ns] = item

        # Also check numeric equivalence across net_quantity keys (e.g. 0.4 kg == 400 g)
        if field_key == "net_quantity" and len(unique_norm) > 1:
            items_q = list(unique_norm.values())
            distinct_q = [items_q[0]]
            for cand_q in items_q[1:]:
                if not any(are_quantities_equivalent(str(d["value"]), str(cand_q["value"])) for d in distinct_q):
                    distinct_q.append(cand_q)
            has_conflict = len(distinct_q) > 1
        elif field_key == "brand":
            has_conflict = len(brand_token_sets) > 1
        else:
            has_conflict = len(unique_norm) > 1 and field_key in ("product_name", "country_of_origin")

        chosen = vals_by_source[0]
        if field_key == "net_quantity" and chosen.get("value"):
            chosen = {**chosen, "value": format_canonical_quantity(str(chosen["value"])) or chosen["value"]}
        elif field_key == "brand" and not has_conflict:
            # Prefer shortest clean parent brand over comma-joined aliases when consistent (e.g. 'Ferrero' vs 'Ferrero, Nutella')
            clean_b_opts = [(_clean_brand(x["value"]), x) for x in vals_by_source if _clean_brand(x["value"])]
            if clean_b_opts:
                best_b, best_item = min(clean_b_opts, key=lambda pair: (len(pair[0].split(",")), len(pair[0])))
                chosen = {**best_item, "value": best_b}
        elif field_key == "product_name" and not has_conflict and len(vals_by_source) > 1:
            # Keep Physical OCR or high-priority multi-word mixed-case titles (e.g. Open Food Facts),
            # only upgrading if primary candidate is a bare single word or ALL-CAPS and another source is cleaner.
            first_val = str(vals_by_source[0].get("value") or "").strip()
            first_words = _normalize_identity_name(first_val, brand=None, strip_brand=False).split()
            if vals_by_source[0].get("status") != "physical_label_detected" and (first_val.isupper() or len(first_words) <= 1):
                def _name_quality(it: Dict[str, Any]) -> Tuple[int, int, int]:
                    s_val = str(it["value"] or "").strip()
                    not_all_caps = 1 if (not s_val.isupper()) else 0
                    no_store_sep = 1 if (" - " not in s_val and "|" not in s_val) else 0
                    desc_words = len(_normalize_identity_name(s_val, brand=None, strip_brand=False).split())
                    return (not_all_caps, no_store_sep, min(desc_words, 5))
                chosen = max(vals_by_source, key=_name_quality)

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

    product_name = _resolve_field("product_name", ["product_name"], "product_name")
    brand = _resolve_field("brand", ["brand"], "brand_name")
    category = (
        "Unverified — Conflicting Identities"
        if identity_conflict
        else (_resolve_field("category", ["category"]) or "Unclassified")
    )
    subcategory = None if identity_conflict else _resolve_field("subcategory", ["subcategory"])
    variant = None if identity_conflict else _resolve_field("variant", ["variant"])
    package_type = None if identity_conflict else _resolve_field("package_type", ["package_type"])
    net_quantity = _resolve_field("net_quantity", ["net_quantity", "quantity"], "net_quantity")
    manufacturer_name = _resolve_field("manufacturer_name", ["manufacturer_name"], "manufacturer_name")
    manufacturer_address = _resolve_field("manufacturer_address", ["manufacturer_address"], "manufacturer_address")
    packer_details = _resolve_field("packer_details", ["packer_details"], "packer_details")
    importer_details = _resolve_field("importer_details", ["importer_details"], "importer_details")
    country_of_origin = _resolve_field("country_of_origin", ["country_of_origin"], "country_of_origin")
    consumer_care_number = _resolve_field("consumer_care_number", ["consumer_care_number"], "consumer_care_number")
    consumer_care_email = _resolve_field("consumer_care_email", ["consumer_care_email"], "consumer_care_email")
    official_website = None if identity_conflict else _resolve_field("official_website", ["official_website"])
    ingredients_text = _resolve_field("ingredients_text", ["ingredients_text"], "ingredients")
    allergens = _resolve_field("allergens", ["allergens"], "allergens")
    veg_non_veg = _resolve_field("veg_non_veg", ["veg_non_veg"], "veg_non_veg")
    fssai_license = _resolve_field("fssai_license", ["fssai_license"], "license_number")
    image_front_url = None if identity_conflict else _resolve_field("image_front_url", ["image_front_url"])
    image_ingredients_url = None if identity_conflict else _resolve_field("image_ingredients_url", ["image_ingredients_url"])
    image_nutrition_url = None if identity_conflict else _resolve_field("image_nutrition_url", ["image_nutrition_url"])

    # Combine nutriments strictly from resolved compatible sources and flag material nutrition conflicts
    nutriments: Dict[str, Any] = {}
    nutr_summary = None
    nutr_by_key: Dict[str, List[Dict[str, Any]]] = {}
    if not identity_conflict:
        for r in sorted_recs:
            prov_lbl = r.get("website_name") or r.get("provider") or "External Source"
            if r.get("nutriments"):
                if not nutriments:
                    nutriments.update(r["nutriments"])
                for nk, nv in r["nutriments"].items():
                    nutr_by_key.setdefault(nk, []).append({"value": str(nv), "source": prov_lbl})
            if not nutr_summary and r.get("nutritional_summary"):
                nutr_summary = r["nutritional_summary"]
        for nk, vals_list in nutr_by_key.items():
            if len(vals_list) > 1:
                nums = []
                for it in vals_list:
                    m_num = re.search(r"(\d+(?:\.\d+)?)", str(it["value"]))
                    if m_num:
                        nums.append(float(m_num.group(1)))
                if len(nums) > 1 and max(nums) > 0:
                    if (max(nums) - min(nums)) / max(nums) > 0.2:
                        conflicts.append({"field": f"nutrition_{nk}", "values": vals_list})
    if not nutr_summary and ocr_declarations.get("nutritional_info"):
        nutr_summary = ocr_declarations.get("nutritional_info")

    # Pricing intelligence (only across resolved compatible sources)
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
        mrp_parsed = _parse_price_num(r.get("reference_mrp_numeric") if r.get("reference_mrp_numeric") is not None else r.get("reference_mrp"))
        if mrp_parsed is not None and mrp_parsed > 0:
            mrp_val = mrp_parsed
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
        on_parsed = _parse_price_num(r.get("online_selling_price"))
        if on_parsed is not None and on_parsed > 0:
            on_val = on_parsed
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

    identified = (not identity_conflict) and bool(product_name and product_name not in ("Product not yet identified", "Product identity requires verification"))
    physical_verified = bool(ocr_declarations)

    if identity_conflict:
        id_status = "Conflicting product identities"
    elif not gtin_info.get("valid") and not ocr_declarations:
        fmt_u = str(gtin_info.get("format") or "").upper()
        id_status = "Barcode unreadable" if fmt_u in ("NONE", "UNKNOWN", "") else "Invalid barcode"
    elif any(c["field"] in ("product_name", "net_quantity", "brand", "reference_mrp") for c in conflicts) and sorted_recs:
        id_status = "Multiple conflicting records"
    elif sorted_recs and identified:
        id_status = "Exact identifier match"
    elif unverified_candidates:
        id_status = "Unverified candidate"
    elif identified:
        id_status = "identified_via_ocr"
    else:
        id_status = "Product not found"

    physical_declarations = {
        "product_name": ocr_declarations.get("product_name"),
        "brand_name": ocr_declarations.get("brand_name"),
        "flavour": ocr_declarations.get("flavour"),
        "net_quantity": ocr_declarations.get("net_quantity"),
        "unit_of_measurement": ocr_declarations.get("unit_of_measurement"),
        "mrp": ocr_declarations.get("mrp"),
        "inclusive_of_tax": ocr_declarations.get("inclusive_of_tax"),
        "unit_sale_price": ocr_declarations.get("unit_sale_price"),
        "manufacturing_date": ocr_declarations.get("manufacturing_date"),
        "packing_date": ocr_declarations.get("packing_date"),
        "import_date": ocr_declarations.get("import_date"),
        "expiry_date": ocr_declarations.get("expiry_date"),
        "use_by_date": ocr_declarations.get("use_by_date"),
        "batch_number": ocr_declarations.get("batch_number"),
        "manufacturer_name": ocr_declarations.get("manufacturer_name"),
        "manufacturer_address": ocr_declarations.get("manufacturer_address"),
        "packer_details": ocr_declarations.get("packer_details"),
        "importer_details": ocr_declarations.get("importer_details"),
        "country_of_origin": ocr_declarations.get("country_of_origin"),
        "consumer_care_number": ocr_declarations.get("consumer_care_number"),
        "consumer_care_email": ocr_declarations.get("consumer_care_email"),
        "ingredients": ocr_declarations.get("ingredients"),
        "allergens": ocr_declarations.get("allergens"),
        "veg_non_veg": ocr_declarations.get("veg_non_veg"),
        "nutritional_info": ocr_declarations.get("nutritional_info"),
        "nutritional_facts": ocr_declarations.get("nutritional_facts"),
        "storage_instructions": ocr_declarations.get("storage_instructions"),
        "usage_instructions": ocr_declarations.get("usage_instructions"),
        "applicable_warnings": ocr_declarations.get("applicable_warnings"),
        "license_number": ocr_declarations.get("license_number"),
    }

    def _first_online(keys: List[str]) -> Optional[Any]:
        if identity_conflict:
            return None
        for r in sorted_recs:
            for k in keys:
                if r.get(k) is not None and str(r.get(k)).strip():
                    return r.get(k)
        return None

    online_reference = {
        "product_name": _first_online(["product_name"]),
        "brand": _first_online(["brand"]),
        "category": _first_online(["category"]),
        "net_quantity": _first_online(["net_quantity", "quantity"]),
        "reference_mrp": f"₹{ref_mrp:.2f}" if (ref_mrp is not None and not identity_conflict) else None,
        "online_selling_price": f"₹{resolved_online_price:.2f}" if (resolved_online_price is not None and not identity_conflict) else None,
        "manufacturer_name": _first_online(["manufacturer_name"]),
        "country_of_origin": _first_online(["country_of_origin"]),
        "ingredients_text": _first_online(["ingredients_text"]),
        "nutriments": nutriments,
        "sources": sources_used,
    }

    primary_online_src = sources_used[0]["website_name"] if sources_used else ("Conflicting external sources" if identity_conflict else "No external source")
    comparison_specs = [
        ("product_name", "Product Name", physical_declarations["product_name"], online_reference["product_name"]),
        ("brand", "Brand", physical_declarations["brand_name"], online_reference["brand"]),
        ("net_quantity", "Net Quantity", physical_declarations["net_quantity"], online_reference["net_quantity"]),
        ("mrp", "MRP (Printed vs Reference)", physical_declarations["mrp"], online_reference["reference_mrp"] or online_reference["online_selling_price"]),
        ("manufacturer_name", "Manufacturer", physical_declarations["manufacturer_name"], online_reference["manufacturer_name"]),
        ("country_of_origin", "Country of Origin", physical_declarations["country_of_origin"], online_reference["country_of_origin"]),
        ("ingredients", "Ingredients", physical_declarations["ingredients"], online_reference["ingredients_text"]),
    ]
    verification_comparison: List[Dict[str, Any]] = []
    for fk, flabel, phys_v, onl_v in comparison_specs:
        p_str = str(phys_v).strip() if phys_v is not None else None
        o_str = str(onl_v).strip() if onl_v is not None else None
        if p_str and o_str:
            norm_match = _norm_str(p_str) == _norm_str(o_str) or _norm_str(o_str) in _norm_str(p_str) or _norm_str(p_str) in _norm_str(o_str)
            m_status = "matched" if norm_match else "mismatch"
            if fk == "mrp" and not norm_match:
                expl = f"Printed MRP ({p_str}) differs from online reference ({o_str}). Different batches, dates, or seller pricing may explain the difference; not treated automatically as a violation."
            elif not norm_match:
                expl = f"Physical label ({p_str}) differs from online reference ({o_str}). Physical packaging remains primary evidence."
            else:
                expl = f"Physical label aligns with {primary_online_src}."
            conf_score = 0.9 if norm_match else 0.65
        elif p_str:
            m_status = "physical_only"
            expl = "Extracted directly from physical packaging; unavailable in external reference sources."
            conf_score = 0.8
        elif o_str:
            m_status = "reference_only"
            expl = f"Found in {primary_online_src}; physical packaging evidence not yet verified."
            conf_score = 0.65
        else:
            m_status = "unavailable"
            expl = (
                "Online identity conflicted; upload front packaging image to verify."
                if identity_conflict
                else "Not available from physical packaging or online sources."
            )
            conf_score = 0.0

        verification_comparison.append({
            "field_key": fk,
            "field_label": flabel,
            "physical_value": p_str or "Not available",
            "online_value": o_str or "Not available",
            "match_status": m_status,
            "evidence_source": f"Physical OCR vs {primary_online_src}" if (p_str or o_str) else "None",
            "confidence": conf_score,
            "explanation": expl,
        })

    if identity_conflict:
        banner = "Conflicting product identities detected. Additional evidence is required."
    elif identified and not physical_verified:
        banner = "Product identified. Physical label compliance has not yet been verified."
    else:
        banner = None

    rejected_sources_out = list(raw_rejected) + [
        {
            "url": uc.get("url"),
            "domain": uc.get("website_name") or uc.get("provider"),
            "reason": uc.get("match_reason") or "Unverified text/snippet mention without structured GTIN proof",
            "product_name": uc.get("product_name"),
            "rejection_type": "unverified_candidate",
            "tier": "unverified_candidate",
        }
        for uc in unverified_candidates
    ]

    unavailable_sources_out: List[Dict[str, Any]] = []
    seen_unavail_urls: Set[str] = set()
    for u in raw_unavailable:
        ukey = str(u.get("url") or u.get("domain") or "")
        if ukey and ukey not in seen_unavail_urls:
            seen_unavail_urls.add(ukey)
            unavailable_sources_out.append(u)

    return {
        "identified": identified,
        "identity_resolved": not identity_conflict and identified,
        "identity_conflict": identity_conflict,
        "identification_status": id_status,
        "has_conflicts": len(conflicts) > 0,
        "save_to_kb_allowed": bool(identified and not identity_conflict),
        "compliance_banner": banner,
        "requires_front_packaging_image": bool(identity_conflict),
        "basic": {
            "product_name": (
                "Product identity requires verification"
                if identity_conflict
                else (product_name or "Product not yet identified")
            ),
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
            "nutritional_facts": ocr_declarations.get("nutritional_facts"),
            "allergens": allergens,
            "veg_non_veg": veg_non_veg,
            "fssai_license": fssai_license,
            "storage_instructions": ocr_declarations.get("storage_instructions"),
            "usage_instructions": ocr_declarations.get("usage_instructions"),
            "applicable_warnings": ocr_declarations.get("applicable_warnings"),
        },
        "batch": batch_info,
        "physical_declarations": physical_declarations,
        "online_reference": online_reference,
        "verification_comparison": verification_comparison,
        "identity_candidates": identity_candidates,
        "confirmed_sources": sources_used,
        "confirmed_sources_count": len(sources_used),
        "supporting_sources_count": len(sources_used),
        "conflicting_sources": conflicting_sources,
        "conflicting_sources_count": len(conflicting_sources),
        "rejected_sources": rejected_sources_out,
        "rejected_sources_count": len(rejected_sources_out),
        "unavailable_sources": unavailable_sources_out,
        "unavailable_sources_count": len(unavailable_sources_out),
        "cache_sources_skipped": [r.get("provider") for r in skipped_cache_recs],
        "unverified_candidates": unverified_candidates,
        "sources": sources_used,
        "conflicts": conflicts,
        "field_provenance": field_provenance,
    }
