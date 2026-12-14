from collections import Counter
import re
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np

from app.services.gtin_validation_service import validate_and_normalize_gtin, verify_gtin_checksum
from app.services.image_enhancement_service import (
    apply_clahe,
    edge_preserving_denoise,
    make_adaptive_threshold_bgr,
    make_otsu_threshold_bgr,
    unsharp_mask,
    upscale_image,
)
from app.services.label_region_detection_service import detect_barcode_candidate_crops

_UNREADABLE_BARCODE_MSG = "Unable to read the barcode accurately. Please upload a clearer image or enter the barcode manually."

try:
    import zxingcpp
    HAS_ZXING = True
except Exception:
    HAS_ZXING = False

_barcode_ocr_engine = None


def _get_ocr_for_digits():
    global _barcode_ocr_engine
    if _barcode_ocr_engine is not None:
        return _barcode_ocr_engine
    try:
        from rapidocr_onnxruntime import RapidOCR
        _barcode_ocr_engine = RapidOCR()
    except Exception:
        _barcode_ocr_engine = False
    return _barcode_ocr_engine


def _extract_ocr_barcode_digits(crops: List[Dict[str, Any]], full_img: np.ndarray) -> List[str]:
    """
    Secondary evidence: extract human-readable digits printed below/near barcode lines via OCR.
    Only retains digit sequences passing GTIN checksum; never invents or edits digits.
    """
    eng = _get_ocr_for_digits()
    if not eng:
        return []
    targets: List[np.ndarray] = []
    for c in crops[:3]:
        crop_img = c.get("crop")
        if crop_img is not None and crop_img.size > 0:
            ch = crop_img.shape[0]
            # Focus on the lower half (human-readable numerals) plus full crop
            targets.append(upscale_image(crop_img[int(ch * 0.45):, :], factor=2.2, method="lanczos"))
            targets.append(crop_img)
    if not targets:
        targets.append(full_img)

    found: List[str] = []
    seen = set()
    for t_img in targets[:3]:
        try:
            res, _ = eng(t_img)
            for item in (res or []):
                raw_txt = str(item[1] or "")
                compact = re.sub(r"[^0-9]", "", raw_txt)
                if len(compact) in (8, 12, 13, 14) and verify_gtin_checksum(compact):
                    if compact not in seen:
                        seen.add(compact)
                        found.append(compact)
        except Exception:
            continue
    return found


def _decode_with_zxing(img: np.ndarray) -> List[Tuple[str, str]]:
    if not HAS_ZXING or img is None or img.size == 0:
        return []
    found: List[Tuple[str, str]] = []
    try:
        results = zxingcpp.read_barcodes(img, try_rotate=True, try_downscale=True, try_invert=True, try_denoise=True)
        if not results:
            results = zxingcpp.read_barcodes(
                img,
                try_rotate=True,
                try_downscale=True,
                try_invert=True,
                try_denoise=True,
                binarizer=zxingcpp.Binarizer.GlobalHistogram,
            )
        for r in results:
            txt = (r.text or "").strip()
            fmt = str(r.format).split(".")[-1] if r.format else "UNKNOWN"
            if txt:
                found.append((txt, fmt))
    except Exception:
        pass
    return found


def _decode_with_opencv(img: np.ndarray) -> List[Tuple[str, str]]:
    if img is None or img.size == 0:
        return []
    found: List[Tuple[str, str]] = []
    try:
        detector = cv2.barcode.BarcodeDetector()
        ok, decoded_info, decoded_type, _ = detector.detectAndDecodeWithType(img)
        if ok and decoded_info:
            for txt, btype in zip(decoded_info, decoded_type):
                clean = (txt or "").strip()
                if clean:
                    found.append((clean, str(btype)))
    except Exception:
        pass
    try:
        qr = cv2.QRCodeDetector()
        txt, _, _ = qr.detectAndDecode(img)
        if txt and txt.strip():
            found.append((txt.strip(), "QRCode"))
    except Exception:
        pass
    return found


def _rotate_bound(img: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(img, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _build_barcode_variants(img: np.ndarray) -> List[Tuple[str, np.ndarray]]:
    variants: List[Tuple[str, np.ndarray]] = [("original", img)]
    up2 = upscale_image(img, factor=2.2, method="lanczos")
    clahe = apply_clahe(up2, clip_limit=3.0)
    sharp = unsharp_mask(clahe, sigma=1.1, strength=1.4)
    otsu = make_otsu_threshold_bgr(sharp)
    adap = make_adaptive_threshold_bgr(sharp)

    variants.extend([
        ("upscaled_clahe", clahe),
        ("upscaled_sharpened", sharp),
        ("otsu_threshold", otsu),
        ("adaptive_threshold", adap),
        ("rotated_90", cv2.rotate(sharp, cv2.ROTATE_90_CLOCKWISE)),
        ("rotated_180", cv2.rotate(sharp, cv2.ROTATE_180)),
        ("rotated_270", cv2.rotate(sharp, cv2.ROTATE_90_COUNTERCLOCKWISE)),
        ("tilt_minus12", _rotate_bound(sharp, -12.0)),
        ("tilt_plus12", _rotate_bound(sharp, 12.0)),
    ])
    return variants


def decode_barcode_from_image(img: np.ndarray) -> Dict[str, Any]:
    """
    12-Stage Barcode Identification Pipeline:
    Detect region -> crop with quiet zones -> deskew/rotate -> enhance contrast/threshold ->
    decode multi-pass via ZXing-C++ & OpenCV -> cross-check human-readable digits via OCR ->
    validate checksum & normalize GTIN-14 while preserving leading zeros -> detect conflicts.
    """
    if img is None or img.size == 0:
        return {
            "detected": False,
            "barcode": None,
            "gtin_14": None,
            "conflict_detected": False,
            "status_message": _UNREADABLE_BARCODE_MSG,
            "attempts": 0,
            "candidates": [],
        }

    decoded_hits: List[Dict[str, Any]] = []
    attempts = 0
    crops = detect_barcode_candidate_crops(img)

    # First check full image variants + candidate crops
    for v_name, v_img in _build_barcode_variants(img):
        attempts += 1
        for txt, fmt in _decode_with_zxing(v_img) + _decode_with_opencv(v_img):
            chk = validate_and_normalize_gtin(str(txt), format_hint=fmt)
            decoded_hits.append({
                "raw_decoded": str(txt),
                "barcode": str(chk["barcode"]),
                "gtin_14": chk.get("gtin_14"),
                "format": chk["format"],
                "format_valid": chk["valid"],
                "gs1": chk.get("gs1"),
                "variant": f"full:{v_name}",
            })
        valid_gtins = [h["gtin_14"] or h["barcode"] for h in decoded_hits if h["format_valid"]]
        if len(valid_gtins) >= 2 and Counter(valid_gtins).most_common(1)[0][1] >= 2 and len(set(valid_gtins)) == 1:
            break

    if not any(h["format_valid"] for h in decoded_hits):
        for idx, c in enumerate(crops):
            denoised_crop = edge_preserving_denoise(c["crop"], method="bilateral")
            for v_name, v_img in _build_barcode_variants(denoised_crop):
                attempts += 1
                for txt, fmt in _decode_with_zxing(v_img) + _decode_with_opencv(v_img):
                    chk = validate_and_normalize_gtin(str(txt), format_hint=fmt)
                    decoded_hits.append({
                        "raw_decoded": str(txt),
                        "barcode": str(chk["barcode"]),
                        "gtin_14": chk.get("gtin_14"),
                        "format": chk["format"],
                        "format_valid": chk["valid"],
                        "gs1": chk.get("gs1"),
                        "variant": f"crop_{idx}:{v_name}",
                        "bbox": c["bbox"],
                    })

    # Secondary OCR check on human-readable digits printed below bars
    ocr_digits = _extract_ocr_barcode_digits(crops, img) if decoded_hits else []
    valid_hits = [h for h in decoded_hits if h["format_valid"]]

    if not valid_hits:
        return {
            "detected": False,
            "barcode": None,
            "gtin_14": None,
            "barcode_format": None,
            "format_valid": False,
            "conflict_detected": False,
            "ocr_barcode_digits": ocr_digits,
            "ocr_agreement": False,
            "gs1": None,
            "recovery_method": None,
            "attempts": attempts,
            "agreement_count": 0,
            "status_message": _UNREADABLE_BARCODE_MSG,
            "candidates": [],
        }

    # Check if multiple conflicting valid GTIN-14 values were decoded across regions
    gtin14_counts = Counter(h["gtin_14"] or h["barcode"] for h in valid_hits)
    distinct_gtins = list(gtin14_counts.keys())
    if len(distinct_gtins) > 1:
        top_gtin = distinct_gtins[0]
        top_hit = next(h for h in valid_hits if (h["gtin_14"] or h["barcode"]) == top_gtin)
        return {
            "detected": False,
            "barcode": None,
            "gtin_14": None,
            "barcode_format": top_hit["format"],
            "format_valid": False,
            "conflict_detected": True,
            "ocr_barcode_digits": ocr_digits,
            "ocr_agreement": False,
            "gs1": None,
            "recovery_method": top_hit["variant"],
            "bbox": top_hit.get("bbox"),
            "attempts": attempts,
            "agreement_count": gtin14_counts[top_gtin],
            "status_message": "Multiple conflicting barcode values detected. Please upload a clearer single-barcode image or enter the GTIN manually.",
            "candidates": [
                {"barcode": next(h["barcode"] for h in valid_hits if (h["gtin_14"] or h["barcode"]) == g), "gtin_14": g, "count": cnt}
                for g, cnt in gtin14_counts.most_common(4)
            ],
        }

    best_gtin14, agree_count = gtin14_counts.most_common(1)[0]
    best_hit = next(h for h in valid_hits if (h["gtin_14"] or h["barcode"]) == best_gtin14)
    best_code = str(best_hit["barcode"])
    ocr_agrees = any(d.zfill(14) == str(best_gtin14).zfill(14) for d in ocr_digits)

    return {
        "detected": True,
        "barcode": best_code,
        "original_decoded": str(best_hit["raw_decoded"]),
        "gtin_14": best_gtin14,
        "barcode_format": best_hit["format"],
        "format_valid": True,
        "conflict_detected": False,
        "ocr_barcode_digits": ocr_digits,
        "ocr_agreement": ocr_agrees,
        "gs1": best_hit.get("gs1"),
        "recovery_method": best_hit["variant"],
        "bbox": best_hit.get("bbox"),
        "attempts": attempts,
        "agreement_count": agree_count,
        "status_message": f"Barcode {best_code} decoded and validated ({best_hit['format']}).",
        "candidates": [{"barcode": best_code, "gtin_14": best_gtin14, "count": agree_count}],
    }
