from collections import Counter
from typing import Any, Dict, List, Tuple
import cv2
import numpy as np

from app.services.gtin_validation_service import validate_and_normalize_gtin
from app.services.image_enhancement_service import (
    apply_clahe,
    make_adaptive_threshold_bgr,
    make_otsu_threshold_bgr,
    unsharp_mask,
    upscale_image,
)
from app.services.label_region_detection_service import detect_barcode_candidate_crops

try:
    import zxingcpp
    HAS_ZXING = True
except Exception:
    HAS_ZXING = False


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
    Detect, crop, enhance, rotate, decode, and validate EAN-13, EAN-8, UPC-A, UPC-E,
    GTIN-14, GS1 DataMatrix, and GS1 QR codes while preserving leading zeros.
    Never fabricates missing digits.
    """
    if img is None or img.size == 0:
        return {"detected": False, "barcode": None, "attempts": 0, "candidates": []}

    decoded_hits: List[Dict[str, Any]] = []
    attempts = 0

    for v_name, v_img in _build_barcode_variants(img):
        attempts += 1
        for txt, fmt in _decode_with_zxing(v_img) + _decode_with_opencv(v_img):
            chk = validate_and_normalize_gtin(txt, format_hint=fmt)
            decoded_hits.append({
                "raw_decoded": txt,
                "barcode": chk["barcode"],
                "gtin_14": chk.get("gtin_14"),
                "format": chk["format"],
                "format_valid": chk["valid"],
                "gs1": chk.get("gs1"),
                "variant": f"full:{v_name}",
            })
        valid_codes = [h["barcode"] for h in decoded_hits if h["format_valid"]]
        if len(valid_codes) >= 2 and Counter(valid_codes).most_common(1)[0][1] >= 2:
            break

    if not any(h["format_valid"] for h in decoded_hits):
        crops = detect_barcode_candidate_crops(img)
        for idx, c in enumerate(crops):
            for v_name, v_img in _build_barcode_variants(c["crop"]):
                attempts += 1
                for txt, fmt in _decode_with_zxing(v_img) + _decode_with_opencv(v_img):
                    chk = validate_and_normalize_gtin(txt, format_hint=fmt)
                    decoded_hits.append({
                        "raw_decoded": txt,
                        "barcode": chk["barcode"],
                        "gtin_14": chk.get("gtin_14"),
                        "format": chk["format"],
                        "format_valid": chk["valid"],
                        "gs1": chk.get("gs1"),
                        "variant": f"crop_{idx}:{v_name}",
                        "bbox": c["bbox"],
                    })

    if not decoded_hits:
        return {
            "detected": False,
            "barcode": None,
            "gtin_14": None,
            "barcode_format": None,
            "format_valid": False,
            "gs1": None,
            "recovery_method": None,
            "attempts": attempts,
            "agreement_count": 0,
            "candidates": [],
        }

    valid_hits = [h for h in decoded_hits if h["format_valid"]]
    pool = valid_hits if valid_hits else decoded_hits
    counts = Counter(h["barcode"] for h in pool)
    best_code, agree_count = counts.most_common(1)[0]
    best_hit = next(h for h in pool if h["barcode"] == best_code)

    return {
        "detected": True,
        "barcode": best_code,
        "gtin_14": best_hit.get("gtin_14"),
        "barcode_format": best_hit["format"],
        "format_valid": best_hit["format_valid"],
        "gs1": best_hit.get("gs1"),
        "recovery_method": best_hit["variant"],
        "bbox": best_hit.get("bbox"),
        "attempts": attempts,
        "agreement_count": agree_count,
        "candidates": [{"barcode": code, "count": cnt} for code, cnt in counts.most_common(3)],
    }
