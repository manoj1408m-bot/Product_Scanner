from collections import defaultdict
from typing import Any, Dict, List, Optional


FIELD_DISPLAY_ORDER = [
    ("product_name", "Product Name"),
    ("brand_name", "Brand Name"),
    ("mrp", "Maximum Retail Price (MRP)"),
    ("unit_sale_price", "Unit Sale Price (USP)"),
    ("net_quantity", "Net Quantity"),
    ("unit_of_measurement", "Unit of Measurement"),
    ("manufacturing_date", "Manufacturing Date"),
    ("packing_date", "Packing Date"),
    ("import_date", "Import Date"),
    ("expiry_date", "Expiry / Best-Before Date"),
    ("batch_number", "Batch Number"),
    ("manufacturer_name", "Manufacturer Name"),
    ("manufacturer_address", "Manufacturer Address"),
    ("packer_details", "Packer Details"),
    ("importer_details", "Importer Details"),
    ("country_of_origin", "Country of Origin"),
    ("consumer_care_number", "Consumer Care Number"),
    ("consumer_care_email", "Consumer Care Email"),
    ("ingredients", "Ingredients"),
    ("allergens", "Allergens"),
    ("nutritional_info", "Nutritional Information"),
    ("license_number", "FSSAI / Regulatory License"),
]


def reconcile_multipass_fields(
    pass_results: List[Dict[str, Any]],
    barcode_data: Optional[Dict[str, Any]] = None,
    category_hint: Optional[str] = None,
    unreadable_region_flag: bool = False,
) -> Dict[str, Any]:
    """
    Compare extractions across independent OCR passes using:
    - OCR confidence
    - Cross-pass agreement
    - Format validity
    - Category context
    - Original vs enhanced provenance
    Never copies external DB data into physical label fields as detected package evidence.
    """
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for p in pass_results:
        pass_name = p["pass_name"]
        is_original = pass_name == "original"
        for fk, fdata in (p.get("fields") or {}).items():
            grouped[fk].append({
                "pass_name": pass_name,
                "is_original": is_original,
                "value": fdata["value"],
                "original_raw_value": fdata.get("original_raw_value", fdata["value"]),
                "confidence": float(fdata.get("confidence", 0.0)),
                "bbox": fdata.get("bbox"),
                "is_format_valid": bool(fdata.get("is_format_valid", True)),
                "uncertainty_note": fdata.get("uncertainty_note"),
                "field_label": fdata.get("field_label", fk),
            })

    reconciled_fields: Dict[str, Dict[str, Any]] = {}
    field_details: List[Dict[str, Any]] = []

    for fk, flabel in FIELD_DISPLAY_ORDER:
        cands = grouped.get(fk, [])
        if not cands:
            status = "Unreadable" if unreadable_region_flag else "Not detected"
            field_details.append({
                "field_key": fk,
                "field_label": flabel,
                "value": None,
                "original_raw_value": None,
                "source": "None",
                "confidence": 0.0,
                "original_bbox": None,
                "enhanced_bbox": None,
                "verification_status": status,
                "alternatives": [],
                "conflict_detected": False,
            })
            continue

        # Aggregate score per unique normalized value
        by_val: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for c in cands:
            by_val[c["value"].strip()].append(c)

        scored_vals = []
        for val_str, items in by_val.items():
            avg_conf = sum(i["confidence"] for i in items) / len(items)
            max_conf = max(i["confidence"] for i in items)
            agreement = len(items)
            fmt_bonus = 0.25 if any(i["is_format_valid"] for i in items) else -0.2
            orig_bonus = 0.06 if any(i["is_original"] for i in items) else 0.0
            cat_bonus = 0.05 if (category_hint in ("Packaged foods", "Beverages") and fk == "license_number") else 0.0

            score = max_conf * 0.55 + avg_conf * 0.25 + min(0.35, agreement * 0.1) + fmt_bonus + orig_bonus + cat_bonus
            scored_vals.append((score, val_str, items, max_conf, agreement))

        scored_vals.sort(key=lambda x: x[0], reverse=True)
        _, best_val, best_items, best_conf, agree_cnt = scored_vals[0]

        orig_match = next((i for i in best_items if i["is_original"]), None)
        enh_match = next((i for i in best_items if not i["is_original"]), None)
        recovered_via_enhancement = orig_match is None or (enh_match and enh_match["confidence"] > (orig_match["confidence"] + 0.08))

        has_conflict = len(scored_vals) > 1
        alternatives = [
            {
                "value": v,
                "confidence": round(mc, 3),
                "passes": [i["pass_name"] for i in its],
            }
            for _, v, its, mc, _ in scored_vals[1:4]
        ]

        if best_conf < 0.55 or (has_conflict and best_conf < 0.72) or any(i.get("uncertainty_note") for i in best_items):
            ver_status = "Low confidence"
        elif recovered_via_enhancement and orig_match is None:
            ver_status = "Recovered through enhancement"
        else:
            ver_status = "Detected reliably"

        source_label = (
            "Original + Enhanced OCR"
            if (orig_match and enh_match)
            else ("Original Image OCR" if orig_match else f"Enhanced OCR ({best_items[0]['pass_name']})")
        )

        reconciled_fields[fk] = {
            "field_key": fk,
            "field_label": flabel,
            "value": best_val,
            "original_raw_value": best_items[0]["original_raw_value"],
            "confidence": round(best_conf, 3),
            "bbox": (orig_match or best_items[0]).get("bbox"),
            "source": source_label,
            "verification_status": ver_status,
            "agreement_count": agree_cnt,
            "alternatives": alternatives,
            "conflict_detected": has_conflict,
        }

        field_details.append({
            "field_key": fk,
            "field_label": flabel,
            "value": best_val,
            "original_raw_value": best_items[0]["original_raw_value"],
            "source": source_label,
            "confidence": round(best_conf, 3),
            "original_bbox": orig_match.get("bbox") if orig_match else None,
            "enhanced_bbox": enh_match.get("bbox") if enh_match else None,
            "verification_status": ver_status,
            "alternatives": alternatives,
            "conflict_detected": has_conflict,
        })

    # External barcode DB fields shown ONLY as clearly tagged external reference (never overwriting physical detections)
    external_reference: List[Dict[str, Any]] = []
    if barcode_data and barcode_data.get("is_available"):
        ext_map = [
            ("product_name", "Product Name", barcode_data.get("product_name")),
            ("brand_name", "Brand Name", barcode_data.get("brand")),
            ("net_quantity", "Net Quantity", barcode_data.get("quantity")),
            ("ingredients", "Ingredients", barcode_data.get("ingredients_text")),
            ("country_of_origin", "Country of Origin", barcode_data.get("country_of_origin")),
        ]
        for ek, elbl, eval_str in ext_map:
            if eval_str:
                external_reference.append({
                    "field_key": ek,
                    "field_label": elbl,
                    "value": eval_str,
                    "source": barcode_data.get("source_name", "External Database"),
                    "verification_status": "External database information",
                    "is_simulated": bool(barcode_data.get("is_simulated")),
                })

    return {
        "reconciled_fields": reconciled_fields,
        "field_details": field_details,
        "external_reference": external_reference,
    }
