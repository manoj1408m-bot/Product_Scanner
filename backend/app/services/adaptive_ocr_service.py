import shutil
import time
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np

from app.services.confidence_validation_service import reconcile_multipass_fields
from app.services.image_enhancement_service import enhance_image_adaptive
from app.services.image_quality_service import analyze_image_array
from app.services.label_region_detection_service import detect_and_crop_label_regions
from app.services.product_field_extraction_service import extract_structured_fields

_ocr_engine = None
_ocr_init_attempted = False


def _get_primary_ocr_engine():
    global _ocr_engine, _ocr_init_attempted
    if _ocr_init_attempted:
        return _ocr_engine
    _ocr_init_attempted = True
    try:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
    except Exception:
        _ocr_engine = None
    return _ocr_engine


def _run_tesseract_fallback(img: np.ndarray) -> List[Dict[str, Any]]:
    """Optional Tesseract CLI fallback if installed on host."""
    if not shutil.which("tesseract"):
        return []
    try:
        import subprocess, tempfile, os
        h, w = img.shape[:2]
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_path = tf.name
        cv2.imwrite(tmp_path, img)
        res = subprocess.run(
            ["tesseract", tmp_path, "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        os.unlink(tmp_path)
        if res.returncode != 0 or not res.stdout.strip():
            return []
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        return [
            {"text": ln, "confidence": 0.62, "bbox": [0.05, round(i / max(1, len(lines)), 3), 0.9, 0.08], "bbox_px": [0, 0, w, 20]}
            for i, ln in enumerate(lines)
        ]
    except Exception:
        return []


def _run_single_ocr(img: np.ndarray) -> Tuple[str, List[Dict[str, Any]], float, str]:
    if img is None or img.size == 0:
        return "", [], 0.0, "none"
    h, w = img.shape[:2]
    engine = _get_primary_ocr_engine()
    regions: List[Dict[str, Any]] = []
    engine_name = "rapidocr-ppocr"

    if engine is not None:
        try:
            result, _ = engine(img)
            if result:
                for item in result:
                    box, text, conf = item[0], str(item[1]).strip(), float(item[2])
                    if not text:
                        continue
                    xs = [float(p[0]) for p in box]
                    ys = [float(p[1]) for p in box]
                    x_min, y_min = min(xs), min(ys)
                    x_max, y_max = max(xs), max(ys)
                    regions.append({
                        "text": text,
                        "confidence": round(conf, 4),
                        "bbox": [
                            round(x_min / w, 4),
                            round(y_min / h, 4),
                            round((x_max - x_min) / w, 4),
                            round((y_max - y_min) / h, 4),
                        ],
                        "bbox_px": [int(x_min), int(y_min), int(x_max - x_min), int(y_max - y_min)],
                    })
        except Exception:
            engine_name = "tesseract-fallback"
    else:
        engine_name = "tesseract-fallback"

    if not regions:
        tess_regions = _run_tesseract_fallback(img)
        if tess_regions:
            regions = tess_regions
            engine_name = "tesseract-fallback"

    raw_text = "\n".join(r["text"] for r in regions)
    avg_conf = round(sum(r["confidence"] for r in regions) / len(regions), 4) if regions else 0.0
    return raw_text, regions, avg_conf, engine_name


def run_adaptive_multipass_ocr(
    image_path: str,
    mode: str = "smart",
    language: str = "en",
    barcode_data: Optional[Dict[str, Any]] = None,
    category_hint: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Full adaptive recovery workflow:
    Quality analysis -> Adaptive enhancement -> Multi-pass OCR -> Region-level OCR ->
    Structured field extraction -> Multi-pass confidence validation.
    """
    t0 = time.perf_counter()
    orig_img = cv2.imread(image_path)
    if orig_img is None:
        raise ValueError(f"Could not decode image at {image_path}")

    orig_quality = analyze_image_array(orig_img)
    enh_bundle = enhance_image_adaptive(orig_img, quality=orig_quality, mode=mode)
    enhanced_img = enh_bundle["enhanced_image"]
    enhanced_quality = enh_bundle["enhanced_quality"]

    pass_results: List[Dict[str, Any]] = []
    pass_summaries: List[Dict[str, Any]] = []
    engine_used = "rapidocr-ppocr"

    # Run OCR across candidates (stopping early in 'quick' or if original+enhanced yield strong complete coverage)
    candidates = enh_bundle["candidates"]
    if mode == "quick":
        candidates = candidates[:2]

    best_regions: List[Dict[str, Any]] = []
    best_raw_text = ""
    best_avg_conf = 0.0

    for idx, (cand_name, cand_img) in enumerate(candidates):
        txt, regs, avg_c, eng = _run_single_ocr(cand_img)
        engine_used = eng
        flds = extract_structured_fields(txt, regs)
        pass_results.append({
            "pass_name": cand_name,
            "raw_text": txt,
            "regions": regs,
            "average_confidence": avg_c,
            "fields": flds,
        })
        pass_summaries.append({
            "pass_name": cand_name,
            "lines_detected": len(regs),
            "fields_extracted": len(flds),
            "average_confidence": avg_c,
        })

        # Track best visual pass for region overlay
        if len(flds) > len(extract_structured_fields(best_raw_text, best_regions)) or (
            len(flds) == len(extract_structured_fields(best_raw_text, best_regions)) and avg_c > best_avg_conf
        ):
            best_regions = regs
            best_raw_text = txt
            best_avg_conf = avg_c

        # Adaptive early exit after primary enhanced pass if strong coverage is already reached
        if idx >= 1:
            combined_keys = {k for pr in pass_results for k in pr["fields"].keys()}
            target_fields = 6 if mode == "smart" else 7
            target_conf = 0.82 if mode == "smart" else 0.86
            if len(combined_keys) >= target_fields and avg_c >= target_conf:
                break

    # Region-level targeted OCR only when needed (fewer than 5 fields or low confidence in deep mode)
    all_keys_so_far = {k for pr in pass_results for k in pr["fields"].keys()}
    detected_label_regions: List[Dict[str, Any]] = []

    if (mode == "deep" and (len(all_keys_so_far) < 5 or best_avg_conf < 0.82)) or len(all_keys_so_far) < 4:
        region_crops = detect_and_crop_label_regions(enhanced_img if enhanced_img is not None else orig_img, max_regions=3)
        region_texts: List[str] = []
        for r_idx, rc in enumerate(region_crops):
            detected_label_regions.append({
                "region_hint": rc["region_hint"],
                "bbox": rc["bbox"],
            })
            r_txt, r_regs, r_conf, _ = _run_single_ocr(rc["crop_enhanced"])
            if r_txt:
                region_texts.append(r_txt)
                # Map crop-local bounding boxes back to full enhanced image coordinates
                rx0, ry0, rw_n, rh_n = rc["bbox"]
                mapped_regs = []
                for rr in r_regs:
                    bx, by, bw, bh = rr["bbox"]
                    mapped_regs.append({
                        **rr,
                        "bbox": [
                            round(rx0 + bx * rw_n, 4),
                            round(ry0 + by * rh_n, 4),
                            round(bw * rw_n, 4),
                            round(bh * rh_n, 4),
                        ],
                    })
                r_flds = extract_structured_fields(r_txt, mapped_regs)
                pass_results.append({
                    "pass_name": f"region:{rc['region_hint']}_{r_idx}",
                    "raw_text": r_txt,
                    "regions": mapped_regs,
                    "average_confidence": r_conf,
                    "fields": r_flds,
                })
                pass_summaries.append({
                    "pass_name": f"region:{rc['region_hint']}_{r_idx}",
                    "lines_detected": len(mapped_regs),
                    "fields_extracted": len(r_flds),
                    "average_confidence": r_conf,
                })

        # Also extract across concatenated region texts (handles cross-line manufacturer/address splits)
        if region_texts:
            joined_region_txt = "\n".join(region_texts)
            joined_flds = extract_structured_fields(joined_region_txt, best_regions)
            pass_results.append({
                "pass_name": "region_combined",
                "raw_text": joined_region_txt,
                "regions": best_regions,
                "average_confidence": best_avg_conf,
                "fields": joined_flds,
            })

    reconciled = reconcile_multipass_fields(
        pass_results=pass_results,
        barcode_data=barcode_data,
        category_hint=category_hint,
        unreadable_region_flag=not orig_quality["is_readable"] and not best_regions,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "engine": engine_used,
        "mode": mode,
        "language": language,
        "enhanced_image": enhanced_img,
        "original_quality": orig_quality,
        "enhanced_quality": enhanced_quality,
        "applied_enhancements": enh_bundle["applied_operations"],
        "pass_summaries": pass_summaries,
        "detected_label_regions": detected_label_regions,
        "raw_text": best_raw_text,
        "regions": best_regions,
        "average_confidence": best_avg_conf,
        "extracted_fields": reconciled["reconciled_fields"],
        "field_details": reconciled["field_details"],
        "external_reference": reconciled["external_reference"],
        "processing_time_ms": elapsed_ms,
    }
