import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


def _parse_price_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if float(val) > 0 else None
    m = re.search(r"(\d+(?:[.,]\d{1,2})?)", str(val).replace(",", ""))
    if not m:
        return None
    v = float(m.group(1))
    return v if v > 0 else None


def _parse_base_qty(qty_str: Optional[str]) -> Optional[Tuple[float, str]]:
    if not qty_str:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|ml|l|ltr|unit|units|pcs)\b", str(qty_str), re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    u = m.group(2).lower()
    if u == "kg":
        return val * 1000.0, "g"
    if u in ("g", "gm", "gms"):
        return val, "g"
    if u in ("l", "ltr"):
        return val * 1000.0, "ml"
    if u == "ml":
        return val, "ml"
    return val, "unit"


def build_pricing_intelligence(
    reference_db_mrp: Optional[float] = None,
    reference_db_source: Optional[str] = None,
    reference_db_date: Optional[str] = None,
    manufacturer_mrp: Optional[float] = None,
    manufacturer_date: Optional[str] = None,
    online_selling_price: Optional[float] = None,
    online_source: Optional[str] = None,
    printed_package_mrp: Optional[Any] = None,
    receipt_selling_price: Optional[float] = None,
    net_quantity: Optional[str] = None,
    extra_price_records: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Distinguish reference database MRP, manufacturer MRP, online selling price,
    actual printed package MRP, and receipt selling price.
    Never treats database price as current printed package MRP without physical label evidence.
    """
    printed_num = _parse_price_num(printed_package_mrp)
    best_ref = manufacturer_mrp or reference_db_mrp
    ref_source = (
        "Manufacturer Catalog"
        if manufacturer_mrp is not None
        else (reference_db_source or None)
    )
    ref_date = manufacturer_date or reference_db_date or (datetime.now(timezone.utc).strftime("%Y-%m-%d") if best_ref else None)

    active_price_for_usp = printed_num or best_ref
    usp = None
    parsed_q = _parse_base_qty(net_quantity)
    if active_price_for_usp and parsed_q and parsed_q[0] > 0:
        q_val, base_u = parsed_q
        usp = f"₹{active_price_for_usp / q_val:.2f}/{base_u}"

    price_records: List[Dict[str, Any]] = []
    if printed_num is not None:
        price_records.append({
            "type": "Actual Printed Package MRP",
            "amount_inr": f"₹{printed_num:.2f}",
            "source": "Physical Package OCR",
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "verified_on_package": True,
        })
    if manufacturer_mrp is not None:
        price_records.append({
            "type": "Manufacturer-Listed MRP",
            "amount_inr": f"₹{manufacturer_mrp:.2f}",
            "source": "Authorized Manufacturer Catalog",
            "date": manufacturer_date or "Catalog record",
            "verified_on_package": False,
        })
    if reference_db_mrp is not None:
        price_records.append({
            "type": "Reference Database MRP",
            "amount_inr": f"₹{reference_db_mrp:.2f}",
            "source": reference_db_source or "Product Knowledge Base",
            "date": reference_db_date or "Stored record",
            "verified_on_package": False,
        })
    if online_selling_price is not None:
        price_records.append({
            "type": "Online Selling Price (Not MRP)",
            "amount_inr": f"₹{online_selling_price:.2f}",
            "source": online_source or "E-Commerce Listing",
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "verified_on_package": False,
        })
    if receipt_selling_price is not None:
        price_records.append({
            "type": "Receipt Selling Price",
            "amount_inr": f"₹{receipt_selling_price:.2f}",
            "source": "Purchase Receipt",
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "verified_on_package": False,
        })
    for extra in extra_price_records or []:
        if extra not in price_records:
            price_records.append(extra)

    if printed_num is not None:
        status_note = f"Printed MRP ₹{printed_num:.2f} detected on physical label."
    elif best_ref is not None:
        status_note = f"Reference MRP ₹{best_ref:.2f} ({ref_source}). Scan the printed MRP on the physical package for exact compliance verification."
    else:
        status_note = "Reference MRP unavailable. Scan the printed MRP for exact verification."

    return {
        "currency": "INR",
        "symbol": "₹",
        "reference_mrp": f"₹{best_ref:.2f}" if best_ref is not None else None,
        "reference_mrp_numeric": best_ref,
        "printed_package_mrp": f"₹{printed_num:.2f}" if printed_num is not None else None,
        "online_selling_price": f"₹{online_selling_price:.2f}" if online_selling_price is not None else None,
        "receipt_selling_price": f"₹{receipt_selling_price:.2f}" if receipt_selling_price is not None else None,
        "unit_sale_price": usp,
        "pricing_source": ref_source,
        "price_record_date": ref_date,
        "price_records": price_records,
        "status_message": status_note,
    }
