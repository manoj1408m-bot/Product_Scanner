from typing import Any, Dict, List


AGENT_STAGES = [
    "OBSERVE",
    "ANALYZE",
    "REQUEST_EVIDENCE",
    "CROSS_VERIFY",
    "EVALUATE",
    "REVIEW",
    "COMPLETE",
]


def determine_next_action(
    investigation: Dict[str, Any],
    images: List[Dict[str, Any]],
    declarations: Dict[str, Any],
    classification: Dict[str, Any],
    barcode_lookups: List[Dict[str, Any]],
    ecommerce_evidences: List[Dict[str, Any]],
    receipts: List[Dict[str, Any]],
    findings: List[Dict[str, Any]],
    forensics: List[Dict[str, Any]],
    reviews: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Evidence-driven Autonomous AI Inspection Agent state machine.
    Actively determines what evidence is needed next rather than stopping after one scan.
    """
    captured_sides = [img.get("side", "front").lower() for img in images]
    unreadable_imgs = [img for img in images if not img.get("is_readable", True)]
    requests: List[Dict[str, Any]] = []
    timeline_status: Dict[str, str] = {}

    has_images = len(images) > 0
    has_ocr = len(declarations) > 0
    has_class = bool(classification.get("predicted_category"))
    has_cross = len(barcode_lookups) > 0 or len(ecommerce_evidences) > 0 or len(receipts) > 0
    has_eval = len(findings) > 0
    has_review = len(reviews) > 0

    # Check unreadable images first
    for img in unreadable_imgs:
        warnings = (img.get("quality_metrics") or {}).get("warnings", [])
        msg = warnings[0] if warnings else "Image quality is insufficient for reliable OCR."
        requests.append({
            "priority": "high",
            "action_type": "recapture_image",
            "target_side": img.get("side", "front"),
            "message": f"{img.get('side', 'package').title()} image quality issue: {msg}",
        })

    # Check missing sides & targeted packaging sections
    cat = classification.get("predicted_category", "packaged commodity")
    missing_critical = []
    if not declarations.get("mrp"):
        missing_critical.append("MRP")
    if not declarations.get("net_quantity"):
        missing_critical.append("Net Quantity")
    if not declarations.get("manufacturer_name") and not declarations.get("importer_details"):
        missing_critical.append("Manufacturer / Importer Details")
    if not declarations.get("manufacturer_address") and not declarations.get("packer_details") and not declarations.get("importer_details"):
        missing_critical.append("Manufacturer Address")
    if not declarations.get("consumer_care_number") and not declarations.get("consumer_care_email"):
        missing_critical.append("Consumer Care Contact")
    if not declarations.get("manufacturing_date") and not declarations.get("packing_date"):
        missing_critical.append("Manufacturing / Packing Date")
    if not declarations.get("expiry_date") and not declarations.get("best_before_date") and not declarations.get("use_by_date"):
        missing_critical.append("Expiry / Best-Before Date")
    if cat in ("Packaged foods", "Beverages"):
        if not declarations.get("ingredients"):
            missing_critical.append("Ingredients")
        if not declarations.get("nutritional_info"):
            missing_critical.append("Nutritional Information")

    captured_sections = []
    if declarations.get("mrp"):
        captured_sections.append("mrp_section")
    if declarations.get("net_quantity"):
        captured_sections.append("net_quantity_section")
    if declarations.get("ingredients"):
        captured_sections.append("ingredients_section")
    if declarations.get("nutritional_info"):
        captured_sections.append("nutrition_table")
    if declarations.get("manufacturing_date") or declarations.get("expiry_date") or declarations.get("best_before_date"):
        captured_sections.append("date_batch_section")
    if declarations.get("manufacturer_name") or declarations.get("manufacturer_address"):
        captured_sections.append("manufacturer_section")
    if barcode_lookups:
        captured_sections.append("barcode_section")
    if receipts:
        captured_sections.append("purchase_receipt")

    if not has_images:
        stage = "OBSERVE"
        requests.append({
            "priority": "high",
            "action_type": "capture_front",
            "target_side": "front",
            "message": "Capture the front (principal display panel) of the package to begin evidence collection.",
        })
    elif "back" not in captured_sides and missing_critical:
        stage = "REQUEST_EVIDENCE"
        requests.append({
            "priority": "high",
            "action_type": "capture_side",
            "target_side": "back",
            "message": f"Product category identified as {cat}. {', '.join(missing_critical)} have not yet been verified. Please capture the rear label.",
        })
        if "MRP" in missing_critical:
            requests.append({
                "priority": "medium",
                "action_type": "capture_mrp",
                "target_side": "mrp",
                "message": "The MRP is not visible. Please upload the price declaration section.",
            })
        if "Nutritional Information" in missing_critical:
            requests.append({
                "priority": "medium",
                "action_type": "capture_nutrition",
                "target_side": "nutrition",
                "message": "The product has been identified. Upload the nutritional information panel to verify the nutritional declarations.",
            })
        if "Manufacturer Address" in missing_critical:
            requests.append({
                "priority": "medium",
                "action_type": "capture_manufacturer",
                "target_side": "manufacturer",
                "message": "The manufacturer address is unclear. Please upload a closer image.",
            })
    elif missing_critical and len(set(captured_sides)) < 3:
        stage = "REQUEST_EVIDENCE"
        requests.append({
            "priority": "medium",
            "action_type": "capture_side",
            "target_side": "left" if "left" not in captured_sides else "right",
            "message": f"{', '.join(missing_critical)} remain unverified or unreadable. Capture a closer image of the side panel or manufacturer block.",
        })
    elif classification.get("needs_manual_confirmation") and not classification.get("manually_confirmed"):
        stage = "ANALYZE"
        requests.append({
            "priority": "medium",
            "action_type": "confirm_category",
            "target_side": None,
            "message": f"Category prediction '{classification.get('predicted_category')}' has moderate confidence ({classification.get('confidence', 0):.0%}). Please confirm the product category so exact sector rules apply.",
        })
    elif not receipts and not ecommerce_evidences:
        stage = "CROSS_VERIFY"
        requests.append({
            "priority": "low",
            "action_type": "add_cross_source",
            "target_side": "receipt",
            "message": "Physical label data extracted. Optionally upload a purchase receipt or e-commerce listing to run Quad-Layer overcharging & mismatch checks.",
        })
    elif not has_eval:
        stage = "EVALUATE"
        requests.append({
            "priority": "high",
            "action_type": "run_evaluation",
            "target_side": None,
            "message": "Evidence collected. Run the deterministic Legal Metrology Rule Engine to generate compliance findings.",
        })
    elif any(f.get("status") in ("potential_violation", "manual_review_required") for f in findings) and not has_review:
        stage = "REVIEW"
        requests.append({
            "priority": "medium",
            "action_type": "human_review",
            "target_side": None,
            "message": "Potential violations or low-confidence items require human/inspector verification before finalizing the report.",
        })
    else:
        stage = "COMPLETE"
        requests.append({
            "priority": "info",
            "action_type": "generate_report",
            "target_side": None,
            "message": "Investigation evidence evaluated. You can now generate the SHA-256 verified PDF investigation report.",
        })

    # Check if receipt price differs from MRP
    if receipts and declarations.get("mrp"):
        import re
        m = re.search(r"(\d+(?:\.\d+)?)", str(declarations.get("mrp")))
        if m:
            mrp_val = float(m.group(1))
            for r in receipts:
                unit_p = r.get("unit_price") or r.get("total_amount")
                if unit_p and float(unit_p) > mrp_val:
                    requests.insert(0, {
                        "priority": "high",
                        "action_type": "verify_receipt_variant",
                        "target_side": "receipt",
                        "message": f"Receipt amount (₹{unit_p:.2f}) exceeds printed MRP (₹{mrp_val:.2f}). Verify purchased quantity and product variant before confirming an overcharging issue.",
                    })

    # Check forensic warnings
    if forensics:
        requests.append({
            "priority": "medium",
            "action_type": "inspect_forensics",
            "target_side": "front",
            "message": f"{len(forensics)} visual label forensic indicator(s) flagged for closer inspection (e.g., overlapping region or alignment anomaly).",
        })

    stage_idx = AGENT_STAGES.index(stage)
    for idx, st in enumerate(AGENT_STAGES):
        if idx < stage_idx:
            timeline_status[st] = "completed"
        elif idx == stage_idx:
            timeline_status[st] = "current"
        else:
            timeline_status[st] = "pending"

    return {
        "current_stage": stage,
        "timeline": [{"stage": st, "status": timeline_status[st]} for st in AGENT_STAGES],
        "next_actions": requests,
        "missing_fields": missing_critical,
        "captured_sides": list(dict.fromkeys(captured_sides)),
        "captured_sections": captured_sections,
    }
