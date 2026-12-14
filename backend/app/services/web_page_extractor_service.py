import asyncio
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote_plus, urlparse
import httpx

from app.config import get_settings
from app.security import validate_safe_external_url
from app.services.extraction_quality_service import (
    clean_extracted_brand,
    detect_invalid_html_shell,
    format_canonical_quantity,
    is_valid_extracted_product_name,
    validate_extracted_product_name,
)
from app.services.open_food_facts_service import normalize_indian_category

SKIP_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "pinterest.com",
    "linkedin.com",
)

RETAILER_PRIORITY_DOMAINS = (
    "bigbasket.com",
    "blinkit.com",
    "zepto",
    "swiggy.com",
    "jiomart.com",
    "amazon.in",
    "flipkart.com",
    "dmart.in",
    "nykaa.com",
    "1mg.com",
    "pharmeasy.in",
    "mondelezinternational.com",
    "cadbury",
    "britannia.co.in",
    "amul.com",
    "parleproducts.com",
    "haldirams.com",
    "dabur.com",
    "itcstore.in",
    "supermarket",
    "mart.in",
)

BLOCKED_SIGNATURES = (
    "verify you are human",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "access denied",
    "bot detection",
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 NIYAM360/1.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
}


class _ProductPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.skip_depth = 0
        self.current_ld_json = False
        self.title_parts: List[str] = []
        self.meta_tags: Dict[str, str] = {}
        self.ld_json_blocks: List[str] = []
        self._ld_buf: List[str] = []
        self.microdata: Dict[str, List[str]] = {}
        self.text_parts: List[str] = []
        self._current_itemprop: Optional[str] = None

    def handle_starttag(self, tag: str, attrs: List[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self.in_title = True
        elif t == "script":
            stype = attr_map.get("type", "").lower()
            if "ld+json" in stype:
                self.current_ld_json = True
                self._ld_buf = []
            else:
                self.skip_depth += 1
        elif t in ("style", "noscript", "svg"):
            self.skip_depth += 1
        elif t == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or attr_map.get("itemprop") or "").lower().strip()
            val = (attr_map.get("content") or "").strip()
            if key and val and key not in self.meta_tags:
                self.meta_tags[key] = val

        iprop = (attr_map.get("itemprop") or "").strip()
        if iprop:
            # Never treat facet/anchor href paths (e.g. '/facets/brands/Woolworths') as text properties like brand/name
            if iprop in ("image", "url"):
                val = (attr_map.get("content") or attr_map.get("src") or attr_map.get("href") or "").strip()
            else:
                val = (attr_map.get("content") or "").strip()
            if val and not val.startswith("/facets/"):
                self.microdata.setdefault(iprop, []).append(val)
            else:
                self._current_itemprop = iprop

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "script":
            if self.current_ld_json:
                self.current_ld_json = False
                raw = "".join(self._ld_buf).strip()
                if raw:
                    self.ld_json_blocks.append(raw)
                self._ld_buf = []
            elif self.skip_depth > 0:
                self.skip_depth -= 1
        elif t in ("style", "noscript", "svg") and self.skip_depth > 0:
            self.skip_depth -= 1
        self._current_itemprop = None

    def handle_data(self, data: str) -> None:
        if self.current_ld_json:
            self._ld_buf.append(data)
            return
        if self.in_title:
            self.title_parts.append(data)
        if self.skip_depth == 0:
            s = " ".join(data.split())
            if s:
                if self._current_itemprop:
                    self.microdata.setdefault(self._current_itemprop, []).append(s)
                if sum(len(x) for x in self.text_parts) < 30000:
                    self.text_parts.append(s)


def _barcode_variants(barcode: str) -> List[str]:
    clean = re.sub(r"\D", "", barcode or "")
    variants = []
    if clean:
        variants.append(clean)
        stripped = clean.lstrip("0")
        if stripped and len(stripped) >= 8 and stripped != clean:
            variants.append(stripped)
        if len(clean) < 14:
            variants.append(clean.zfill(14))
    return list(dict.fromkeys(variants))


def _flatten_json_ld(obj: Any) -> List[Dict[str, Any]]:
    products: List[Dict[str, Any]] = []
    if isinstance(obj, list):
        for item in obj:
            products.extend(_flatten_json_ld(item))
    elif isinstance(obj, dict):
        t = obj.get("@type")
        types = [t] if isinstance(t, str) else (t if isinstance(t, list) else [])
        if any(str(x).lower() == "product" for x in types):
            products.append(obj)
        if "@graph" in obj:
            products.extend(_flatten_json_ld(obj["@graph"]))
    return products


def _clean_title_to_name(raw_title: str) -> str:
    # Strip boilerplate retailer suffixes and leading GTIN / trailing rate snippets
    t = re.sub(r"^\s*buy\s+", "", raw_title or "", flags=re.IGNORECASE)
    t = re.sub(r"^\s*\d{8,14}\s*[-:|]\s*", "", t)
    t = re.split(r"\s*[\|\-–—:]\s*(?:Buy|Price|Online|Amazon|Flipkart|BigBasket|JioMart|Blinkit|Shop|TMDBasket|TMDSuite|SangliMart|Alfa Super Mart).*$", t, maxsplit=1, flags=re.IGNORECASE)[0]
    t = re.sub(r"\s+Online at Best Price.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+Rate:\s*\d+(?:\.\d{1,2})?(?:\s*MRP)?.*$", "", t, flags=re.IGNORECASE)
    return " ".join(t.split()).strip(" -|")


def _url_conflicts_with_barcode(url: str, variants: List[str]) -> bool:
    """Return True if explicit barcode/SKU query params in URL name a DIFFERENT 8-14 digit GTIN."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    for k in ("mid", "gtin", "ean", "upc", "barcode"):
        for val in qs.get(k, []):
            digits = re.sub(r"\D", "", val or "")
            if 8 <= len(digits) <= 14 and digits not in variants:
                return True
    return False


def _extract_qty(text: str) -> Optional[str]:
    m = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(grams?|gms?|gm|g|kilograms?|kgs?|kg|millilitres?|milliliters?|ml|litres?|liters?|l|pcs|pieces|units|pack)\b",
        text or "",
        flags=re.IGNORECASE,
    )
    if not m:
        return None
    val = m.group(1)
    unit = m.group(2).lower()
    norm_map = {
        "gm": "g", "gms": "g", "gram": "g", "grams": "g",
        "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
        "millilitre": "ml", "millilitres": "ml", "milliliter": "ml", "milliliters": "ml",
        "litre": "l", "litres": "l", "liter": "l", "liters": "l",
        "pieces": "pcs", "piece": "pcs",
    }
    return f"{val} {norm_map.get(unit, unit)}"


def _extract_prices_from_text(text: str) -> Dict[str, Optional[float]]:
    ref_mrp: Optional[float] = None
    selling_price: Optional[float] = None
    # Use strict currency token boundaries so words like 'Sugars 2.28' never match 'Rs 2.28'
    mrp_match = re.search(
        r"(?:M\.?R\.?P\.?|Maximum Retail Price)\s*[:\-]?\s*(?:₹|\bRs\.?(?!\w)|\bINR\b)\s*(\d+(?:\.\d{1,2})?)",
        text,
        flags=re.IGNORECASE,
    )
    if mrp_match:
        ref_mrp = float(mrp_match.group(1))

    sell_match = re.search(
        r"(?:Selling Price|Offer Price|Our Price|Special Price|\bPrice|\bRate)\s*[:\-]?\s*(?:₹|\bRs\.?(?!\w)|\bINR\b)\s*(\d+(?:\.\d{1,2})?)",
        text,
        flags=re.IGNORECASE,
    )
    if sell_match:
        selling_price = float(sell_match.group(1))

    if ref_mrp is None and selling_price is None:
        generic = re.search(r"(?:₹|\bRs\.?(?!\w)|\bINR\b)\s*(\d+(?:\.\d{1,2})?)", text, flags=re.IGNORECASE)
        if generic:
            selling_price = float(generic.group(1))

    return {"reference_mrp": ref_mrp, "online_selling_price": selling_price}


def _extract_nutrition_from_text(text: str) -> Dict[str, str]:
    nutr: Dict[str, str] = {}
    patterns = [
        ("energy_kcal", r"(?:Energy|Calories)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(kcal|kj)"),
        ("protein_g", r"Proteins?\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g|mg)"),
        ("carbohydrates_g", r"Carbohydrates?\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g|mg)"),
        ("sugars_g", r"(?:Total\s+)?Sugars?\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g|mg)"),
        ("fat_g", r"(?:Total\s+)?Fat\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g|mg)"),
        ("saturated_fat_g", r"Saturated\s+Fat\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g|mg)"),
        ("sodium_mg", r"Sodium\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(mg|g)"),
    ]
    for k, pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            nutr[k] = f"{m.group(1)} {m.group(2).lower()}"
    return nutr


def parse_product_from_html_or_snippet(
    url: str,
    barcode: str,
    html: Optional[str] = None,
    title_hint: str = "",
    snippet_hint: str = "",
    domain: str = "",
    search_provider: str = "Web Search",
) -> Dict[str, Any]:
    """
    Extract Schema.org JSON-LD, OpenGraph meta, Microdata, and retailer page details
    and strictly verify exact barcode match before returning an accepted record.
    """
    variants = _barcode_variants(barcode)
    parser = _ProductPageParser()
    if html:
        try:
            parser.feed(html)
        except Exception:
            pass

    raw_html_title = " ".join(parser.title_parts).strip()
    page_title = raw_html_title or title_hint
    body_text = " ".join(parser.text_parts)
    parsed_url = urlparse(url)
    qs = parse_qs(parsed_url.query)
    host_only = domain or parsed_url.hostname or ""

    if _url_conflicts_with_barcode(url, variants):
        return {
            "accepted": False,
            "exact_barcode_match": False,
            "rejection_type": "mismatched_barcode",
            "match_reason": "URL barcode/product parameter points to a different GTIN.",
            "url": url,
            "domain": host_only,
        }

    # Check exact barcode presence across structured JSON-LD, URL, snippet, microdata, body text
    exact_match_reasons: List[str] = []
    for v in variants:
        if v in url:
            exact_match_reasons.append("exact_url_match")
        if v in (snippet_hint or "") or v in (title_hint or ""):
            exact_match_reasons.append("exact_snippet_match")
        if v in body_text or v in page_title:
            exact_match_reasons.append("exact_page_text_match")

    ld_product: Optional[Dict[str, Any]] = None
    ld_had_conflicting_gtin = False
    for blk in parser.ld_json_blocks:
        try:
            parsed = json.loads(blk)
            prods = _flatten_json_ld(parsed)
            for p in prods:
                gtin_vals = [
                    str(p.get(k) or "")
                    for k in ("gtin", "gtin13", "gtin12", "gtin8", "gtin14", "sku", "mpn", "productID")
                ]
                if any(v in gv for gv in gtin_vals for v in variants):
                    ld_product = p
                    exact_match_reasons.append("exact_gtin_structured")
                    break
                # Detect explicit conflicting 8-14 digit GTIN in Schema.org Product
                explicit_gtins = [
                    re.sub(r"\D", "", str(p.get(k) or ""))
                    for k in ("gtin", "gtin13", "gtin12", "gtin8", "gtin14")
                    if p.get(k)
                ]
                if any(8 <= len(g) <= 14 and g not in variants for g in explicit_gtins):
                    ld_had_conflicting_gtin = True
            if ld_product is None and prods and not ld_had_conflicting_gtin:
                ld_product = prods[0]
        except Exception:
            continue

    if ld_had_conflicting_gtin and "exact_gtin_structured" not in exact_match_reasons:
        return {
            "accepted": False,
            "exact_barcode_match": False,
            "match_reason": "Schema.org JSON-LD product GTIN belongs to a different product/variant.",
            "url": url,
            "domain": domain or parsed_url.hostname or "",
        }

    for k in ("gtin", "gtin13", "gtin12", "gtin8", "gtin14", "sku"):
        for mv in parser.microdata.get(k, []):
            if any(v in mv for v in variants):
                exact_match_reasons.append("exact_microdata_gtin")

    exact_match_reasons = list(dict.fromkeys(exact_match_reasons))
    exact_barcode_match = len(exact_match_reasons) > 0

    if not exact_barcode_match:
        return {
            "accepted": False,
            "exact_barcode_match": False,
            "rejection_type": "unverified_gtin",
            "match_reason": "Barcode not verified in URL, structured GTIN, snippet, or page text.",
            "url": url,
            "domain": host_only,
        }

    # Check if fetched HTML returned a loading shell, bot gate, cookie wall, or error placeholder
    has_valid_ld_name = bool(ld_product and is_valid_extracted_product_name(ld_product.get("name")))
    if html:
        shell_reason = detect_invalid_html_shell(
            html=html,
            page_title=raw_html_title or parser.meta_tags.get("og:title"),
            body_text=body_text,
            has_structured_product=has_valid_ld_name,
        )
        if shell_reason:
            rejected_preview = raw_html_title or parser.meta_tags.get("og:title") or page_title
            return {
                "accepted": False,
                "exact_barcode_match": False,
                "rejection_type": "invalid_extraction",
                "product_name": rejected_preview,
                "match_reason": (
                    f"Invalid extraction — webpage returned a loading screen, challenge, or placeholder "
                    f"({rejected_preview or shell_reason})."
                ),
                "url": url,
                "domain": host_only,
            }

    combined_text = " | ".join(filter(None, [title_hint, snippet_hint, page_title, body_text[:12000]]))

    # Structured fields precedence: JSON-LD > OpenGraph/Microdata > Query params > Regex page text
    prod_name: Optional[str] = None
    brand: Optional[str] = None
    raw_cat = ""
    img_url: Optional[str] = None
    ref_mrp: Optional[float] = None
    online_price: Optional[float] = None
    country_origin: Optional[str] = None
    mfg_name: Optional[str] = None
    ingredients_text: Optional[str] = None
    nutriments: Dict[str, str] = {}

    if ld_product:
        cand_ld_name = str(ld_product.get("name") or "").strip() or None
        if cand_ld_name and is_valid_extracted_product_name(cand_ld_name):
            prod_name = cand_ld_name
        b_obj = ld_product.get("brand")
        if isinstance(b_obj, dict):
            brand = clean_extracted_brand(str(b_obj.get("name") or "").strip() or None)
        elif isinstance(b_obj, str):
            brand = clean_extracted_brand(b_obj)
        raw_cat = str(ld_product.get("category") or "")
        im = ld_product.get("image")
        if isinstance(im, list) and im:
            img_url = str(im[0])
        elif isinstance(im, dict):
            img_url = str(im.get("url") or "") or None
        elif isinstance(im, str):
            img_url = im

        offers = ld_product.get("offers")
        if isinstance(offers, list) and offers:
            offers = offers[0]
        if isinstance(offers, dict):
            currency = str(offers.get("priceCurrency") or "").upper()
            p_val = offers.get("price")
            if p_val is not None and (currency in ("", "INR")):
                try:
                    online_price = float(str(p_val).replace(",", ""))
                except Exception:
                    pass
            hp = offers.get("highPrice")
            if hp is not None:
                try:
                    ref_mrp = float(str(hp).replace(",", ""))
                except Exception:
                    pass

        nutr_ld = ld_product.get("nutrition")
        if isinstance(nutr_ld, dict):
            for ldk, outk in (
                ("calories", "energy_kcal"),
                ("proteinContent", "protein_g"),
                ("carbohydrateContent", "carbohydrates_g"),
                ("sugarContent", "sugars_g"),
                ("fatContent", "fat_g"),
                ("saturatedFatContent", "saturated_fat_g"),
                ("sodiumContent", "sodium_mg"),
            ):
                if nutr_ld.get(ldk):
                    nutriments[outk] = str(nutr_ld[ldk])

        co = ld_product.get("countryOfOrigin")
        if isinstance(co, dict):
            country_origin = str(co.get("name") or "").strip() or None
        elif isinstance(co, str):
            country_origin = co.strip() or None

        mfg_obj = ld_product.get("manufacturer")
        if isinstance(mfg_obj, dict):
            mfg_name = str(mfg_obj.get("name") or "").strip() or None
        elif isinstance(mfg_obj, str):
            mfg_name = mfg_obj.strip() or None

    # OpenGraph / Meta / Query Params fallbacks (URL/title hints treated as lower priority; all must pass placeholder check)
    if not prod_name:
        iname_qs = qs.get("iname", [None])[0]
        if iname_qs:
            cand_qs = _clean_title_to_name(unquote_plus(iname_qs))
            if is_valid_extracted_product_name(cand_qs):
                prod_name = cand_qs
    if not prod_name:
        candidates_t = [
            parser.meta_tags.get("og:title"),
            raw_html_title if html else None,
            parser.microdata.get("name", [None])[0],
            title_hint if not html else None,
        ]
        # Filter out generic store/site-name headers and multilingual loading/challenge placeholders
        good_titles = [
            _clean_title_to_name(re.sub(re.escape(barcode), "", t or ""))
            for t in candidates_t
            if t and not re.search(r"www\.[a-z0-9\-]+\.[a-z]{2,}", t, re.IGNORECASE)
        ]
        for gt in good_titles:
            if gt and is_valid_extracted_product_name(gt):
                prod_name = gt
                break
        if not prod_name and not html:
            og_t = parser.meta_tags.get("og:title") or page_title or title_hint
            cleaned = _clean_title_to_name(og_t)
            if cleaned and barcode in cleaned:
                cleaned = _clean_title_to_name(re.sub(re.escape(barcode), "", cleaned))
            if cleaned and is_valid_extracted_product_name(cleaned):
                prod_name = cleaned

    name_valid, name_err = validate_extracted_product_name(prod_name)
    if not name_valid:
        rejected_preview = prod_name or raw_html_title or parser.meta_tags.get("og:title") or title_hint
        return {
            "accepted": False,
            "exact_barcode_match": False,
            "rejection_type": "invalid_extraction",
            "product_name": rejected_preview,
            "match_reason": f"Invalid extraction — rejected non-product title/placeholder ({name_err}).",
            "url": url,
            "domain": host_only,
        }

    if not brand:
        raw_brand = parser.meta_tags.get("product:brand") or (parser.microdata.get("brand", [None])[0])
        brand = clean_extracted_brand(raw_brand)
        if not brand and (prod_name or title_hint or page_title):
            title_scope = " ".join(filter(None, [prod_name, title_hint, page_title]))
            for known in (
                "Cadbury", "Oreo", "Ferrero", "Britannia", "Parle", "Amul", "Nestle", "Maggi",
                "Haldiram", "Dabur", "Colgate", "ITC", "Sunfeast", "Woolworths", "Unilever", "PepsiCo",
            ):
                if re.search(rf"\b{known}\b", title_scope, re.IGNORECASE):
                    brand = known
                    break

    if not img_url:
        img_url = parser.meta_tags.get("og:image") or (parser.microdata.get("image", [None])[0])

    # Prices from query params (`rate=29.40`), meta tags, or text
    txt_prices = _extract_prices_from_text(combined_text)
    if ref_mrp is None:
        ref_mrp = txt_prices["reference_mrp"]
    if online_price is None:
        rate_qs = qs.get("rate", [None])[0]
        if rate_qs:
            try:
                online_price = float(rate_qs)
            except Exception:
                pass
    if online_price is None:
        mp = parser.meta_tags.get("product:price:amount") or parser.meta_tags.get("og:price:amount")
        if mp:
            try:
                online_price = float(mp.replace(",", ""))
            except Exception:
                pass
    if online_price is None:
        online_price = txt_prices["online_selling_price"]
    if ref_mrp is not None and online_price == ref_mrp and txt_prices["online_selling_price"] is None:
        online_price = None

    # Extract Net Quantity strictly from product title / explicitly labeled quantity blocks (never random nutrition values like 'Sugars 2.29 g')
    labeled_qty_m = re.search(
        r"(?:Net\s*(?:Weight|Wt\.?|Quantity|Qty\.?|Content)|Quantity|Pack\s*Size|Weight/Size)\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?\s*(?:grams?|gms?|gm|g|kilograms?|kgs?|kg|millilitres?|milliliters?|ml|litres?|liters?|l|pcs|pieces|units|pack)\b)",
        " | ".join(filter(None, [title_hint, snippet_hint, body_text[:6000]])),
        flags=re.IGNORECASE,
    )
    qty = format_canonical_quantity(
        _extract_qty(prod_name or "")
        or _extract_qty(title_hint or "")
        or (_extract_qty(labeled_qty_m.group(1)) if labeled_qty_m else None)
    )

    ing_m = re.search(
        r"Ingredients\s*[:\-]\s*([^\n\|]{12,500})",
        body_text or snippet_hint or "",
        flags=re.IGNORECASE,
    )
    if ing_m:
        ingredients_text = re.split(
            r"(?:Nutritional|Allergen|Storage|Manufacturer|Disclaimer|Country string|Search Popular|Wishlist|Add to Cart|Related Products|\d+\s+in\s+stock)",
            ing_m.group(1),
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip(" .;,")

    if not nutriments:
        nutriments = _extract_nutrition_from_text(body_text or snippet_hint or "")

    fssai_m = re.search(r"FSSAI(?:\s+Lic\.?(?:\s+No\.?)?)?\s*[:\-]?\s*(\d{14})", combined_text, flags=re.IGNORECASE)
    email_m = re.search(r"[\w.\-]+@[\w\-]+\.[\w.]{2,}", combined_text)
    phone_m = re.search(r"(?:1800[\-\s]?\d{3}[\-\s]?\d{4}|\+91[\-\s]?\d{10})", combined_text)
    origin_m = re.search(r"Country of Origin\s*[:\-]?\s*([A-Za-z\s]{3,30})", combined_text, flags=re.IGNORECASE)
    if not country_origin and origin_m:
        country_origin = origin_m.group(1).strip()

    cat, subcat = normalize_indian_category(f"{raw_cat} {prod_name or ''} {combined_text[:300]}", "Packaged foods")
    retrieved_fields = [
        f
        for f, val in (
            ("product_name", prod_name),
            ("brand", brand),
            ("net_quantity", qty),
            ("reference_mrp", ref_mrp),
            ("online_selling_price", online_price),
            ("ingredients_text", ingredients_text),
            ("nutriments", nutriments),
            ("manufacturer_name", mfg_name),
            ("country_of_origin", country_origin),
            ("image_front_url", img_url),
        )
        if val
    ]

    host_clean = domain or (parsed_url.hostname or "Web Source")
    website_label = f"{host_clean} ({search_provider})"

    has_strong_id = any(r in exact_match_reasons for r in ("exact_gtin_structured", "exact_microdata_gtin", "exact_url_match"))
    verification_status = "external_web_verified" if has_strong_id else "unverified_candidate"

    return {
        "accepted": True,
        "provider": website_label,
        "website_name": host_clean,
        "url": url,
        "verification_status": verification_status,
        "is_available": has_strong_id,
        "is_unverified_candidate": not has_strong_id,
        "is_simulated": False,
        "barcode": barcode,
        "product_name": prod_name,
        "brand": brand,
        "category": cat,
        "subcategory": subcat,
        "net_quantity": qty,
        "reference_mrp": ref_mrp,
        "online_selling_price": online_price,
        "price_record_date": datetime.now(timezone.utc).strftime("%Y-%m-%d") if (ref_mrp or online_price) else None,
        "ingredients_text": ingredients_text,
        "nutriments": nutriments,
        "nutritional_summary": ", ".join(f"{k.replace('_', ' ').title()}: {v}" for k, v in nutriments.items()) if nutriments else None,
        "country_of_origin": country_origin,
        "manufacturer_name": mfg_name,
        "fssai_license": fssai_m.group(1) if fssai_m else None,
        "consumer_care_number": phone_m.group(0) if phone_m else None,
        "consumer_care_email": email_m.group(0) if email_m else None,
        "image_front_url": img_url,
        "exact_barcode_match": has_strong_id,
        "match_tier": "exact_identifier_match" if has_strong_id else "unverified_candidate",
        "match_reason": ", ".join(exact_match_reasons),
        "retrieved_fields": retrieved_fields,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "attribution": f"Retrieved via live web search ({host_clean})",
    }


def _score_candidate_url(item: Dict[str, Any], barcode: str) -> int:
    variants = _barcode_variants(barcode)
    url = item.get("url", "")
    url_low = url.lower()
    if _url_conflicts_with_barcode(url, variants):
        return -1000
    score = len(item.get("matched_queries") or []) * 10
    if any(v in url for v in variants):
        score += 60
    if any(v in (item.get("title") or "") or v in (item.get("snippet") or "") for v in variants):
        score += 35
    if any(dom in url_low for dom in RETAILER_PRIORITY_DOMAINS):
        score += 20
    if re.search(r"\d{8,14}", url_low):
        score += 10
    return score


async def _fetch_single_url(url: str, timeout: float) -> Dict[str, Any]:
    try:
        validate_safe_external_url(url)
    except Exception:
        return {"url": url, "html": None, "status": "blocked_ssrf"}

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers=BROWSER_HEADERS)
            if resp.status_code in (403, 429):
                return {"url": str(resp.url), "html": None, "status": f"http_{resp.status_code}"}
            if resp.status_code >= 400:
                return {"url": str(resp.url), "html": None, "status": f"http_{resp.status_code}"}
            ctype = (resp.headers.get("content-type") or "").lower()
            if "html" not in ctype and "xml" not in ctype and "text" not in ctype:
                return {"url": str(resp.url), "html": None, "status": "non_html"}
            text = resp.text[:750_000]
            low = text[:4000].lower()
            if any(sig in low for sig in BLOCKED_SIGNATURES):
                return {"url": str(resp.url), "html": None, "status": "blocked_or_gated"}
            return {"url": str(resp.url), "html": text, "status": "ok"}
    except httpx.TimeoutException:
        return {"url": url, "html": None, "status": "timeout"}
    except Exception as exc:
        return {"url": url, "html": None, "status": type(exc).__name__}


async def extract_verified_records_from_search_results(
    barcode: str,
    search_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Fetch top relevant web pages safely across distinct domains, parse Schema.org/JSON-LD/HTML
    product data, and accept only records matching the exact barcode variant.
    """
    settings = get_settings()
    candidates = [
        r for r in search_results
        if not any(sd in (r.get("domain") or "").lower() for sd in SKIP_DOMAINS)
    ]
    candidates.sort(key=lambda item: _score_candidate_url(item, barcode), reverse=True)
    limit = max(1, settings.WEB_SEARCH_MAX_FETCH_URLS)

    # First pick top candidate from each distinct domain for multi-website cross-verification
    top_candidates: List[Dict[str, Any]] = []
    seen_domains = set()
    used_urls = set()
    for c in candidates:
        if _score_candidate_url(c, barcode) < 0:
            continue
        dom = (c.get("domain") or "").lower()
        if dom and dom not in seen_domains:
            seen_domains.add(dom)
            top_candidates.append(c)
            used_urls.add(c["url"])
        if len(top_candidates) >= limit:
            break
    for c in candidates:
        if len(top_candidates) >= limit:
            break
        if _score_candidate_url(c, barcode) < 0:
            continue
        if c["url"] not in used_urls:
            top_candidates.append(c)
            used_urls.add(c["url"])

    fetched_list = await asyncio.gather(
        *(_fetch_single_url(c["url"], settings.WEB_FETCH_TIMEOUT_SECONDS) for c in top_candidates)
    )

    accepted_records: List[Dict[str, Any]] = []
    rejected_candidates: List[Dict[str, Any]] = []
    unavailable_sources: List[Dict[str, Any]] = []

    for cand, fetched in zip(top_candidates, fetched_list):
        fetch_status = fetched.get("status") or "unknown"
        html_src = fetched.get("html") or cand.get("raw_content")

        # Mark unreachable / HTTP-blocked / timed-out websites with no fetched HTML as unavailable
        if html_src is None and fetch_status != "ok":
            unavailable_sources.append({
                "url": cand["url"],
                "domain": cand.get("domain"),
                "provider": cand.get("provider", "Web Search"),
                "fetch_status": fetch_status,
                "candidate_title": cand.get("title"),
                "reason": f"Source unavailable ({fetch_status}) — live webpage content could not be retrieved.",
            })
            continue

        rec = parse_product_from_html_or_snippet(
            url=cand["url"],
            barcode=barcode,
            html=html_src,
            title_hint=cand.get("title", ""),
            snippet_hint=cand.get("snippet", ""),
            domain=cand.get("domain", ""),
            search_provider=cand.get("provider", "Web Search"),
        )
        if rec.get("accepted"):
            rec["fetch_status"] = fetch_status
            accepted_records.append(rec)
        else:
            rejected_candidates.append({
                "url": cand["url"],
                "domain": cand.get("domain"),
                "product_name": rec.get("product_name"),
                "rejection_type": rec.get("rejection_type") or "rejected",
                "reason": rec.get("match_reason"),
                "fetch_status": fetch_status,
            })

    # Rank exact GTIN/URL matches ahead of body-text-only matches
    accepted_records.sort(
        key=lambda r: (
            2 if ("exact_gtin_structured" in (r.get("match_reason") or "") or "exact_url_match" in (r.get("match_reason") or "")) else 1,
            len(r.get("retrieved_fields") or []),
        ),
        reverse=True,
    )

    return {
        "accepted_records": accepted_records,
        "rejected_candidates": rejected_candidates,
        "unavailable_sources": unavailable_sources,
        "fetched_count": len(top_candidates),
    }
