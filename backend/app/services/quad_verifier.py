import re
from typing import Any, Dict, List, Optional, Tuple


def _parse_money(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r"(\d+(?:\.\d+)?)", str(val).replace(",", ""))
    return float(m.group(1)) if m else None


def _normalize_quantity(val: Any) -> Tuple[Optional[float], Optional[str], str]:
    """Normalize weights/volumes into base grams or ml for accurate cross-source comparison."""
    if not val:
        return None, None, "—"
    s = str(val).strip()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|ml|l|ltr|pcs|units|unit|n)\b", s, re.IGNORECASE)
    if not m:
        return None, None, s
    num = float(m.group(1))
    unit = m.group(2).lower()
    if unit == "kg":
        return num * 1000.0, "g", f"{num} kg ({num*1000:.0f} g)"
    if unit in ("g", "gm", "gms"):
        return num, "g", f"{num:g} g"
    if unit in ("l", "ltr"):
        return num * 1000.0, "ml", f"{num} l ({num*1000:.0f} ml)"
    if unit == "ml":
        return num, "ml", f"{num:g} ml"
    return num, "unit", f"{num:g} {unit}"


def run_quad_layer_comparison(
    declarations: Dict[str, Any],
    barcode_data: Optional[Dict[str, Any]] = None,
    ecommerce_data: Optional[Dict[str, Any]] = None,
    receipt_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Compare four independent evidence layers:
    1. Physical Product Packaging (OCR)
    2. Barcode Database
    3. E-Commerce Listing
    4. Purchase Receipt
    External database discrepancies alone are NOT treated as confirmed legal violations.
    """
    barcode_data = barcode_data or {}
    ecommerce_data = ecommerce_data or {}
    receipt_data = receipt_data or {}

    sources_status = {
        "physical_label": {"available": bool(declarations), "label": "Physical Label (OCR)", "simulated": False},
        "barcode_db": {
            "available": bool(barcode_data.get("is_available")),
            "label": barcode_data.get("source_name") or "Barcode Database",
            "simulated": bool(barcode_data.get("is_simulated")),
        },
        "ecommerce": {
            "available": bool(ecommerce_data),
            "label": ecommerce_data.get("platform_name") or "E-Commerce Listing",
            "simulated": ecommerce_data.get("source_type") == "simulated_demo",
        },
        "receipt": {
            "available": bool(receipt_data),
            "label": receipt_data.get("retailer_name") or "Purchase Receipt",
            "simulated": False,
        },
    }

    phys_mrp = _parse_money(declarations.get("mrp"))
    ecom_mrp = _parse_money(ecommerce_data.get("listed_mrp"))
    ecom_sell = _parse_money(ecommerce_data.get("listed_selling_price"))
    rec_unit = _parse_money(receipt_data.get("unit_price"))
    if rec_unit is None and receipt_data.get("total_amount") and receipt_data.get("quantity"):
        q = float(receipt_data.get("quantity") or 1.0)
        if q > 0:
            rec_unit = round(float(receipt_data["total_amount"]) / q, 2)

    phys_qty_val, phys_qty_unit, phys_qty_disp = _normalize_quantity(declarations.get("net_quantity"))
    bc_qty_val, bc_qty_unit, bc_qty_disp = _normalize_quantity(barcode_data.get("quantity"))
    ecom_qty_val, ecom_qty_unit, ecom_qty_disp = _normalize_quantity(ecommerce_data.get("listed_net_quantity"))

    discrepancies: List[Dict[str, Any]] = []

    # 1. Overcharging check (Receipt unit price vs Physical MRP)
    if phys_mrp is not None and rec_unit is not None:
        if rec_unit > phys_mrp + 0.01:
            discrepancies.append({
                "field": "selling_price_vs_mrp",
                "severity": "critical",
                "title": "Potential Overcharging Above Printed MRP",
                "detail": f"Receipt unit price (₹{rec_unit:.2f}) exceeds printed MRP (₹{phys_mrp:.2f}) by ₹{rec_unit - phys_mrp:.2f}. Verify purchased quantity & variant.",
                "requires_manual_verification": True,
            })

    # 2. E-commerce MRP vs Physical MRP
    if phys_mrp is not None and ecom_mrp is not None and abs(phys_mrp - ecom_mrp) > 0.5:
        discrepancies.append({
            "field": "mrp",
            "severity": "medium",
            "title": "MRP Mismatch Between Physical Label & Online Listing",
            "detail": f"Physical label MRP is ₹{phys_mrp:.2f} whereas online listing declares MRP ₹{ecom_mrp:.2f}. Verify if listing reflects a different pack batch.",
            "requires_manual_verification": True,
        })

    # 3. Net Quantity mismatch
    qty_pairs = [
        ("Physical Label", phys_qty_val, phys_qty_unit, phys_qty_disp),
        ("Barcode Database", bc_qty_val, bc_qty_unit, bc_qty_disp),
        ("Online Listing", ecom_qty_val, ecom_qty_unit, ecom_qty_disp),
    ]
    available_qtys = [(name, val, unit, disp) for name, val, unit, disp in qty_pairs if val is not None]
    if len(available_qtys) >= 2:
        base_name, base_val, base_unit, base_disp = available_qtys[0]
        for other_name, o_val, o_unit, o_disp in available_qtys[1:]:
            if base_unit == o_unit and abs(base_val - o_val) > 0.5:
                discrepancies.append({
                    "field": "net_quantity",
                    "severity": "high",
                    "title": f"Net Quantity Discrepancy ({base_name} vs {other_name})",
                    "detail": f"{base_name} declares {base_disp}, while {other_name} lists {o_disp}. Confirm same product variant before citing a violation.",
                    "requires_manual_verification": True,
                })

    # 4. Country of Origin mismatch
    phys_coo = (declarations.get("country_of_origin") or "").strip()
    ecom_coo = (ecommerce_data.get("listed_country_of_origin") or "").strip()
    if phys_coo and ecom_coo and phys_coo.lower() != ecom_coo.lower():
        discrepancies.append({
            "field": "country_of_origin",
            "severity": "high",
            "title": "Country of Origin Mismatch",
            "detail": f"Physical label states '{phys_coo}' while online listing states '{ecom_coo}'.",
            "requires_manual_verification": True,
        })

    matrix = [
        {
            "field": "Product Name",
            "physical_label": declarations.get("product_name") or "—",
            "barcode_db": barcode_data.get("product_name") or "—",
            "ecommerce": ecommerce_data.get("product_title") or "—",
            "receipt": receipt_data.get("product_description") or "—",
            "status": "aligned" if not any(d["field"] == "product_name" for d in discrepancies) else "mismatch",
        },
        {
            "field": "MRP",
            "physical_label": f"₹{phys_mrp:g}" if phys_mrp is not None else "—",
            "barcode_db": f"₹{barcode_data.get('raw_payload', {}).get('demo_mrp')}" if barcode_data.get("raw_payload", {}).get("demo_mrp") else "—",
            "ecommerce": f"₹{ecom_mrp:g}" if ecom_mrp is not None else "—",
            "receipt": "—",
            "status": "mismatch" if any(d["field"] == "mrp" for d in discrepancies) else "aligned",
        },
        {
            "field": "Net Quantity",
            "physical_label": declarations.get("net_quantity") or "—",
            "barcode_db": barcode_data.get("quantity") or "—",
            "ecommerce": ecommerce_data.get("listed_net_quantity") or "—",
            "receipt": f"{receipt_data.get('quantity')} unit(s)" if receipt_data.get("quantity") else "—",
            "status": "mismatch" if any(d["field"] == "net_quantity" for d in discrepancies) else "aligned",
        },
        {
            "field": "Unit Selling Price",
            "physical_label": declarations.get("unit_sale_price") or "—",
            "barcode_db": "—",
            "ecommerce": f"₹{ecom_sell:g}" if ecom_sell is not None else "—",
            "receipt": f"₹{rec_unit:g}" if rec_unit is not None else "—",
            "status": "mismatch" if any(d["field"] == "selling_price_vs_mrp" for d in discrepancies) else "aligned",
        },
        {
            "field": "Manufacturer / Brand",
            "physical_label": declarations.get("manufacturer_name") or declarations.get("brand_name") or "—",
            "barcode_db": barcode_data.get("brand") or "—",
            "ecommerce": ecommerce_data.get("listed_manufacturer") or "—",
            "receipt": receipt_data.get("retailer_name") or "—",
            "status": "aligned",
        },
        {
            "field": "Country of Origin",
            "physical_label": phys_coo or "—",
            "barcode_db": barcode_data.get("country_of_origin") or "—",
            "ecommerce": ecom_coo or "—",
            "receipt": "—",
            "status": "mismatch" if any(d["field"] == "country_of_origin" for d in discrepancies) else "aligned",
        },
    ]

    return {
        "sources": sources_status,
        "matrix": matrix,
        "discrepancies": discrepancies,
        "note": "External database and online listing discrepancies alone do not constitute confirmed legal violations without physical evidence verification.",
    }
