import re
from typing import Any, Dict, List, Optional, Tuple


def is_valid_product_name_candidate(line: str) -> bool:
    """
    Reject unsuitable OCR product name candidates such as numeric strings,
    hyphenated/slashed serial codes (e.g., '622202-85254'), batch/lot codes,
    dates, MRP lines, phone numbers, and license strings.
    """
    ln = (line or "").strip()
    if len(ln) < 3:
        return False
    # Reject lines starting with regulatory/pricing/date/contact keywords
    if re.match(
        r"^(?:M\.?\s*R\.?\s*P|Rs\.?|INR|₹|Net\s*(?:Qty|Wt|Vol)|Mfd|Mfg|Pkd|Exp|Best\s*Before|Use\s*By|Batch|Lot|B\.?\s*No|FSSAI|Lic|Tel|Ph|Call|Toll|Customer\s*Care|Consumer\s*Care|Country\s*of\s*Origin|Ingredients|Manufactured|Packed|Imported|Marketed|Barcode|GTIN|EAN|SKU)\b",
        ln,
        re.IGNORECASE,
    ):
        return False
    # Reject numeric, hyphenated numeric, or date-like strings (e.g. '622202-85254', '12/2026', '8901058851236')
    if re.match(r"^[\d\s\-/.,:+#()]+$", ln):
        return False
    alpha_count = sum(1 for ch in ln if ch.isalpha())
    digit_count = sum(1 for ch in ln if ch.isdigit())
    if alpha_count < 3:
        return False
    if digit_count > alpha_count:
        return False
    # Reject email addresses or URLs as product names
    if "@" in ln or ln.lower().startswith("http"):
        return False
    return True


def validate_field_format(field_key: str, value: str) -> Tuple[bool, Optional[str]]:
    """Check expected regulatory/syntactic format without inventing characters."""
    v = (value or "").strip()
    if not v:
        return False, "Empty value"

    if field_key == "mrp":
        m = re.search(r"(\d+(?:\.\d{1,2})?)", v.replace(",", ""))
        if not m or float(m.group(1)) <= 0:
            return False, "Unparsed or non-positive MRP"
        return True, None

    if field_key == "net_quantity":
        m = re.search(r"\d+(?:\.\d+)?\s*(?:kg|g|ml|l|mg|pcs|units|n)\b", v, re.IGNORECASE)
        return (True, None) if m else (False, "Unit not standard metric")

    if field_key == "unit_of_measurement":
        return (v.lower() in {"kg", "g", "ml", "l", "mg", "pcs", "units", "n", "m", "cm"}, None)

    if field_key in ("manufacturing_date", "packing_date", "import_date", "expiry_date"):
        has_date = bool(re.search(r"(?:\d{1,2}[/\-\.]\d{2,4}|[A-Za-z]{3,9}[\s\-/]*\d{2,4}|\d+\s*months)", v, re.IGNORECASE))
        return (has_date, None if has_date else "Ambiguous date format")

    if field_key == "consumer_care_email":
        ok = bool(re.match(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$", v))
        return ok, None if ok else "Partial email format"

    if field_key == "consumer_care_number":
        digits = re.sub(r"\D", "", v)
        return (len(digits) >= 8), None if len(digits) >= 8 else "Incomplete phone number"

    if field_key == "license_number":
        digits = re.sub(r"\D", "", v)
        if "fssai" in v.lower() or len(digits) == 14:
            return len(digits) == 14, None if len(digits) == 14 else "FSSAI should be 14 digits"
        return len(v) >= 6, None

    return len(v) >= 2, None


def extract_structured_fields(raw_text: str, regions: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Dict[str, Any]]:
    """
    Extract Legal Metrology and sector-specific structured declarations from OCR text
    while preserving original extracted text prior to normalization.
    """
    regions = regions or []
    text = raw_text or ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    joined = " | ".join(lines)

    fields: Dict[str, Dict[str, Any]] = {}

    def _region_conf_for(snippet: str) -> Tuple[float, Optional[List[float]]]:
        if not snippet or not regions:
            return 0.72, None
        sn_low = snippet.lower()[:18]
        best_conf = 0.0
        best_bbox = None
        for r in regions:
            rt = r["text"].lower()
            if sn_low in rt or rt in snippet.lower() or any(tok in rt for tok in sn_low.split() if len(tok) >= 4):
                if r["confidence"] > best_conf:
                    best_conf = r["confidence"]
                    best_bbox = r.get("bbox")
        return (round(best_conf, 3) if best_conf > 0 else 0.72), best_bbox

    def _set_field(key: str, label: str, normalized_val: Optional[str], raw_val: Optional[str] = None):
        if normalized_val and normalized_val.strip():
            clean = normalized_val.strip(" :-|")
            raw_clean = (raw_val or clean).strip()
            conf, bbox = _region_conf_for(raw_clean)
            fmt_ok, fmt_note = validate_field_format(key, clean)
            fields[key] = {
                "field_key": key,
                "field_label": label,
                "value": clean,
                "original_raw_value": raw_clean,
                "confidence": conf,
                "bbox": bbox,
                "is_format_valid": fmt_ok,
                "uncertainty_note": fmt_note,
            }

    # 1. MRP
    mrp_match = re.search(
        r"(?:M\.?\s*R\.?\s*P\.?|Max\.?\s*Retail\s*Price|अधिकतम\s*खुदरा\s*मूल्य)\s*[:\-]?\s*(?:Rs\.?|INR|₹|रु\.?)?\s*(\d+(?:[.,]\d{1,2})?)",
        text,
        re.IGNORECASE,
    )
    if not mrp_match:
        mrp_match = re.search(r"(?:₹|Rs\.?|INR)\s*(\d+(?:[.,]\d{1,2})?)\s*(?:\(?\s*incl\.?\s*of\s*all\s*taxes\)?)?", text, re.IGNORECASE)
    if mrp_match:
        raw_mrp = mrp_match.group(0)
        amt = mrp_match.group(1).replace(",", ".")
        _set_field("mrp", "Maximum Retail Price (MRP)", f"₹{amt}", raw_mrp)

    # 2. Unit Sale Price
    usp_match = re.search(
        r"(?:U\.?\s*S\.?\s*P\.?|Unit\s*Sale\s*Price)\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*(\d+(?:\.\d{1,4})?\s*(?:/|per)\s*[a-zA-Z]+)",
        text,
        re.IGNORECASE,
    )
    if usp_match:
        _set_field("unit_sale_price", "Unit Sale Price (USP)", f"₹{usp_match.group(1)}", usp_match.group(0))

    # 3. Net Quantity & Unit
    qty_match = re.search(
        r"(?:Net\s*(?:Qty\.?|Quantity|Wt\.?|Weight|Vol\.?|Volume|Content)|शुद्ध\s*(?:मात्रा|भार))\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|grams|ml|l|ltr|litres|mg|pcs|units|n)\b",
        text,
        re.IGNORECASE,
    )
    if not qty_match:
        qty_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|ml|l|ltr)\b", text, re.IGNORECASE)
    if qty_match:
        qty_val = qty_match.group(1)
        unit_raw = qty_match.group(2).lower()
        unit_norm = {"gm": "g", "gms": "g", "grams": "g", "ltr": "l", "litres": "l"}.get(unit_raw, unit_raw)
        _set_field("net_quantity", "Net Quantity", f"{qty_val} {unit_norm}", qty_match.group(0))
        _set_field("unit_of_measurement", "Unit of Measurement", unit_norm, unit_raw)

    # 4. Manufacturing / Packing / Import Date
    mfd_match = re.search(
        r"(?:Mfd\.?|Mfg\.?|Manufactured|Date\s*of\s*Mfg|निर्माण\s*तिथि)\s*[:\-]?\s*([A-Za-z]{3,9}[\s\-/]*\d{2,4}|\d{1,2}[/\-\.]\d{2,4}|\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if mfd_match:
        _set_field("manufacturing_date", "Manufacturing Date", mfd_match.group(1), mfd_match.group(0))

    pkd_match = re.search(
        r"(?:Pkd\.?|Packed|Packing\s*Date)\s*[:\-]?\s*([A-Za-z]{3,9}[\s\-/]*\d{2,4}|\d{1,2}[/\-\.]\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if pkd_match:
        _set_field("packing_date", "Packing Date", pkd_match.group(1), pkd_match.group(0))

    imp_date_match = re.search(
        r"(?:Import\s*Date|Month\s*&?\s*Year\s*of\s*Import)\s*[:\-]?\s*([A-Za-z]{3,9}[\s\-/]*\d{2,4}|\d{1,2}[/\-\.]\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if imp_date_match:
        _set_field("import_date", "Import Date", imp_date_match.group(1), imp_date_match.group(0))

    # 5. Expiry / Best Before
    exp_match = re.search(
        r"(?:Exp\.?|Expiry|Use\s*By|Best\s*Before|समाप्ति)\s*[:\-]?\s*([A-Za-z0-9\s/\-\.]{3,28})",
        joined,
        re.IGNORECASE,
    )
    if exp_match:
        val = exp_match.group(1).split("|")[0].strip()
        _set_field("expiry_date", "Expiry / Best-Before Date", val[:40], exp_match.group(0))

    # 6. Batch / Lot Number
    batch_match = re.search(
        r"(?:Batch\s*No\.?|Lot\s*No\.?|B\.?\s*No\.?|बैच)\s*[:\-]?\s*([A-Z0-9\-/]{3,24})",
        text,
        re.IGNORECASE,
    )
    if batch_match:
        _set_field("batch_number", "Batch Number", batch_match.group(1), batch_match.group(0))

    # 7. Manufacturer / Packer / Importer
    mfg_match = re.search(
        r"(?:Manufactured\s*by|Mfd\.?\s*by|Manufacturer|Marketed\s*by|निर्माता)\s*[:\-]?\s*([^\n|]{4,140})",
        text,
        re.IGNORECASE,
    )
    if mfg_match:
        raw_mfg = mfg_match.group(1).strip()
        parts = [p.strip() for p in raw_mfg.split(",", 1)]
        _set_field("manufacturer_name", "Manufacturer Name", parts[0], mfg_match.group(0))
        if len(parts) > 1 and len(parts[1]) > 5:
            _set_field("manufacturer_address", "Manufacturer Address", parts[1], raw_mfg)

    if "manufacturer_address" not in fields:
        addr_match = re.search(r"([A-Za-z0-9\s,.\-/]{10,120}\b\d{6}\b)", text)
        if addr_match:
            _set_field("manufacturer_address", "Manufacturer Address", addr_match.group(1))

    imp_match = re.search(r"(?:Imported\s*by|Importer)\s*[:\-]?\s*([^\n|]{4,120})", text, re.IGNORECASE)
    if imp_match:
        _set_field("importer_details", "Importer Details", imp_match.group(1), imp_match.group(0))

    pkr_match = re.search(r"(?:Packed\s*by|Packer)\s*[:\-]?\s*([^\n|]{4,120})", text, re.IGNORECASE)
    if pkr_match:
        _set_field("packer_details", "Packer Details", pkr_match.group(1), pkr_match.group(0))

    # 8. Country of Origin
    coo_match = re.search(r"(?:Country\s*of\s*Origin|Origin|Made\s*in)\s*[:\-]?\s*([A-Za-z\s]{3,40})", text, re.IGNORECASE)
    if coo_match:
        _set_field("country_of_origin", "Country of Origin", coo_match.group(1).splitlines()[0], coo_match.group(0))

    # 9. Consumer Care
    email_match = re.search(r"([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})", text)
    if email_match:
        _set_field("consumer_care_email", "Consumer Care Email", email_match.group(1))

    phone_match = re.search(
        r"(?:Toll\s*Free|Customer\s*Care|Consumer\s*Care|Helpline|Tel|Ph|Call)\s*[:\-]?\s*(\+?91[\-\s]?\d{10}|1800[\-\s]?\d{3}[\-\s]?\d{3,4}|\d{10,12})",
        text,
        re.IGNORECASE,
    )
    if not phone_match:
        phone_match = re.search(r"(1800[\-\s]?\d{3}[\-\s]?\d{3,4})", text)
    if phone_match:
        _set_field("consumer_care_number", "Consumer Care Number", phone_match.group(1), phone_match.group(0))

    # 10. Ingredients / Allergens / Nutritional Info
    ing_match = re.search(r"(?:Ingredients|सामग्री)\s*[:\-]?\s*([^\n]{8,250})", text, re.IGNORECASE)
    if ing_match:
        _set_field("ingredients", "Ingredients", ing_match.group(1), ing_match.group(0))

    alg_match = re.search(r"(?:Allergen\s*(?:Info|Information|Advice)?|Contains)\s*[:\-]?\s*([^\n]{4,120})", text, re.IGNORECASE)
    if alg_match:
        _set_field("allergens", "Allergens", alg_match.group(1), alg_match.group(0))

    nut_match = re.search(r"(?:Nutritional\s*(?:Info|Information|Facts)|Energy\s*\d+\s*kcal)[^\n]{0,120}", text, re.IGNORECASE)
    if nut_match:
        _set_field("nutritional_info", "Nutritional Information", nut_match.group(0))

    # 11. FSSAI / License
    fssai_match = re.search(r"(?:FSSAI\s*(?:Lic\.?\s*No\.?)?|Lic\.?\s*No\.?)\s*[:\-]?\s*(\d{14}|[A-Z0-9\-/]{6,20})", text, re.IGNORECASE)
    if fssai_match:
        _set_field("license_number", "FSSAI / Regulatory License", fssai_match.group(1), fssai_match.group(0))

    # 12. Product Name & Brand (never blindly accept numeric/serial lines like '622202-85254')
    pname_match = re.search(r"(?:Product\s*Name|Commodity|Generic\s*Name)\s*[:\-]?\s*([^\n]{3,80})", text, re.IGNORECASE)
    if pname_match and is_valid_product_name_candidate(pname_match.group(1)):
        _set_field("product_name", "Product Name", pname_match.group(1), pname_match.group(0))
    elif lines:
        for ln in lines[:6]:
            if is_valid_product_name_candidate(ln):
                _set_field("product_name", "Product Name", ln[:80])
                break

    brand_match = re.search(r"(?:Brand)\s*[:\-]?\s*([^\n]{2,60})", text, re.IGNORECASE)
    if brand_match:
        _set_field("brand_name", "Brand Name", brand_match.group(1), brand_match.group(0))

    return fields
