import time
import uuid
from pathlib import Path
from typing import Any, Dict, List
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.classifier import classify_product
from app.services.image_quality import evaluate_image_quality
from app.services.ocr_pipeline import run_ocr
from app.services.rule_engine import evaluate_compliance

settings = get_settings()


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        return _levenshtein(b, a)
    if len(b) == 0:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, c1 in enumerate(a):
        curr = [i + 1]
        for j, c2 in enumerate(b):
            ins = prev[j + 1] + 1
            dele = curr[j] + 1
            sub = prev[j] + (c1 != c2)
            curr.append(min(ins, dele, sub))
        prev = curr
    return prev[-1]


def generate_synthetic_label(
    out_path: Path,
    mutations: List[str],
    base_product_name: str = "NutriGrain Classic Biscuits",
) -> Dict[str, Any]:
    """
    Generate a synthetic packaged product label PNG with controlled mutations and exact ground truth.
    """
    ground_truth: Dict[str, Any] = {
        "product_name": base_product_name,
        "net_quantity": "200 g",
        "unit_of_measurement": "g",
        "mrp": "₹50",
        "unit_sale_price": "₹0.25/g",
        "manufacturing_date": "08/2026",
        "expiry_date": "08/2027",
        "batch_number": "NG2608B",
        "manufacturer_name": "NutriGrain Foods Pvt Ltd",
        "manufacturer_address": "MIDC Pune 411019",
        "consumer_care_number": "18001234567",
        "consumer_care_email": "care@nutrigrain.example",
        "ingredients": "Whole Wheat Flour, Sugar, Vegetable Oil",
        "license_number": "10012022000123",
    }
    expected_violations: List[str] = []

    if "missing_mrp" in mutations:
        ground_truth.pop("mrp", None)
        expected_violations.append("LM-PC-2011-R6-1E")
    if "missing_quantity" in mutations:
        ground_truth.pop("net_quantity", None)
        ground_truth.pop("unit_of_measurement", None)
        expected_violations.append("LM-PC-2011-R6-1C")
    if "incorrect_unit_formatting" in mutations:
        ground_truth["net_quantity"] = "200 ounces"
        ground_truth["unit_of_measurement"] = "ounces"
        expected_violations.append("LM-PC-2011-R6-1C")
    if "missing_manufacturer" in mutations:
        ground_truth.pop("manufacturer_name", None)
        ground_truth.pop("manufacturer_address", None)
        expected_violations.append("LM-PC-2011-R6-1A")
    if "missing_consumer_care" in mutations:
        ground_truth.pop("consumer_care_number", None)
        ground_truth.pop("consumer_care_email", None)
        expected_violations.append("LM-PC-2011-R6-2")

    # Render crisp synthetic label
    w, h = 920, 620
    img = Image.new("RGB", (w, h), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)

    try:
        font_lg = ImageFont.truetype("arial.ttf", 28)
        font_md = ImageFont.truetype("arial.ttf", 20)
    except Exception:
        font_lg = ImageFont.load_default()
        font_md = ImageFont.load_default()

    draw.rectangle([20, 20, w - 20, h - 20], outline=(15, 23, 42), width=3)
    draw.rectangle([20, 20, w - 20, 74], fill=(15, 23, 42))
    draw.text((40, 34), f"SYNTHETIC TEST LABEL: {ground_truth.get('product_name', base_product_name)}", fill=(255, 255, 255), font=font_lg)

    lines = []
    if "net_quantity" in ground_truth:
        lines.append(f"Net Qty: {ground_truth['net_quantity']}")
    if "mrp" in ground_truth:
        lines.append(f"MRP: {ground_truth['mrp']} (Incl. of all taxes)")
    if "unit_sale_price" in ground_truth:
        lines.append(f"USP: {ground_truth['unit_sale_price']}")
    if "manufacturing_date" in ground_truth:
        lines.append(f"Mfd: {ground_truth['manufacturing_date']}   Best Before: {ground_truth.get('expiry_date', '')}")
    if "batch_number" in ground_truth:
        lines.append(f"Batch No: {ground_truth['batch_number']}")
    if "manufacturer_name" in ground_truth:
        lines.append(f"Manufactured by: {ground_truth['manufacturer_name']}, {ground_truth.get('manufacturer_address', '')}")
    if "consumer_care_number" in ground_truth:
        lines.append(f"Customer Care: {ground_truth['consumer_care_number']} | {ground_truth.get('consumer_care_email', '')}")
    if "ingredients" in ground_truth:
        lines.append(f"Ingredients: {ground_truth['ingredients']}")
    if "license_number" in ground_truth:
        lines.append(f"FSSAI Lic. No: {ground_truth['license_number']}")

    y = 105
    for ln in lines:
        draw.text((45, y), ln, fill=(15, 23, 42), font=font_md)
        y += 46

    if "altered_text" in mutations:
        draw.rectangle([42, 145, 390, 185], fill=(226, 232, 240), outline=(239, 68, 68), width=2)
        draw.text((50, 152), "MRP: Rs. 95 OVERSTICKERED", fill=(185, 28, 28), font=font_md)

    if "glare_simulation" in mutations:
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse([260, 120, 680, 420], fill=(255, 255, 255, 210))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    if "artificial_blur" in mutations:
        img = img.filter(ImageFilter.GaussianBlur(radius=4.5))

    if "rotation" in mutations:
        img = img.rotate(12, expand=True, fillcolor=(240, 244, 248))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")

    return {
        "ground_truth_fields": ground_truth,
        "expected_violation_codes": expected_violations,
        "expected_text": "\n".join(lines),
        "expected_category": "Packaged foods",
    }


def run_stress_test_pipeline(
    db: Session,
    mutations: List[str],
    base_product_name: str = "NutriGrain Classic Biscuits",
    base_category: str = "Packaged foods",
) -> Dict[str, Any]:
    """
    Execute real OCR, quality check, classification, and compliance validation against
    the generated synthetic label and compute truthful precision/recall/CER metrics.
    """
    t0 = time.perf_counter()
    run_code = f"STRESS-{uuid.uuid4().hex[:8].upper()}"
    img_path = settings.upload_path / f"{run_code}.png"

    gt = generate_synthetic_label(img_path, mutations, base_product_name)
    quality = evaluate_image_quality(str(img_path))
    ocr_res = run_ocr(str(img_path))

    detected_fields = {k: v["value"] for k, v in ocr_res["extracted_fields"].items()}
    ocr_confs = {k: v["confidence"] for k, v in ocr_res["extracted_fields"].items()}

    cls_res = classify_product(ocr_text=ocr_res["raw_text"], declarations=detected_fields, image_path=str(img_path))

    # Pass front + back context since synthetic single-panel test represents full label view
    comp_res = evaluate_compliance(
        db=db,
        category=base_category,
        declarations=detected_fields,
        ocr_confidences=ocr_confs,
        captured_sides=["front", "back"],
        unreadable_fields=[] if quality["is_readable"] else ["mrp", "net_quantity"],
    )

    # Metrics calculation from real outputs vs known ground truth
    expected_text = gt["expected_text"]
    actual_text = ocr_res["raw_text"]
    cer = round(
        min(1.0, _levenshtein(expected_text.lower(), actual_text.lower()) / max(1, len(expected_text))),
        3,
    )

    gt_keys = set(gt["ground_truth_fields"].keys())
    det_keys = set(detected_fields.keys())
    tp_fields = len(gt_keys & det_keys)
    field_precision = round(tp_fields / max(1, len(det_keys)), 3)
    field_recall = round(tp_fields / max(1, len(gt_keys)), 3)

    expected_viol = set(gt["expected_violation_codes"])
    detected_viol = {
        f["rule_code"]
        for f in comp_res["findings"]
        if f["status"] == "potential_violation"
    }
    tp_viol = len(expected_viol & detected_viol)
    fp_viol = len(detected_viol - expected_viol)
    fn_viol = len(expected_viol - detected_viol)
    tn_viol = max(0, len(comp_res["findings"]) - tp_viol - fp_viol - fn_viol)

    viol_precision = round(tp_viol / max(1, tp_viol + fp_viol), 3) if (tp_viol + fp_viol) > 0 else (1.0 if not expected_viol else 0.0)
    viol_recall = round(tp_viol / max(1, tp_viol + fn_viol), 3) if (tp_viol + fn_viol) > 0 else 1.0
    fpr = round(fp_viol / max(1, fp_viol + tn_viol), 3)
    fnr = round(fn_viol / max(1, fn_viol + tp_viol), 3) if (fn_viol + tp_viol) > 0 else 0.0

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "run_code": run_code,
        "selected_mutations": mutations,
        "synthetic_image_url": f"/api/files/uploads/{run_code}.png",
        "synthetic_image_path": str(img_path),
        "quality": quality,
        "ocr_cer": cer,
        "field_precision": field_precision,
        "field_recall": field_recall,
        "classification_correct": cls_res["predicted_category"] == base_category,
        "predicted_category": cls_res["predicted_category"],
        "violation_precision": viol_precision,
        "violation_recall": viol_recall,
        "false_positive_rate": fpr,
        "false_negative_rate": fnr,
        "processing_time_ms": elapsed_ms,
        "ground_truth": {
            "fields": gt["ground_truth_fields"],
            "expected_violations": sorted(expected_viol),
        },
        "detected_output": {
            "raw_text": actual_text,
            "fields": detected_fields,
            "detected_violations": sorted(detected_viol),
            "findings_summary": comp_res["summary"],
        },
        "label_note": "SYNTHETIC STRESS TEST RESULT — separated from real-world compliance metrics.",
    }
