from typing import Any, Dict, List
import cv2
import numpy as np
from app.services.image_enhancement_service import apply_clahe, unsharp_mask, upscale_image


def detect_and_crop_label_regions(img: np.ndarray, max_regions: int = 8) -> List[Dict[str, Any]]:
    """
    Detect distinct printed text blocks and barcode candidate regions on the package label,
    crop each with padding, and apply targeted upscaling + sharpening for small printed text
    while preserving normalized original coordinates.
    """
    if img is None or img.size == 0:
        return []

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img

    # Use morphological gradient + horizontal dilation to group lines/paragraphs
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    _, bw = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    kx = max(15, w // 28)
    ky = max(5, h // 90)
    connected = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky)))
    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    img_area = float(w * h)
    candidates: List[Dict[str, Any]] = []

    for cnt in contours:
        x, y, rw, rh = cv2.boundingRect(cnt)
        area = float(rw * rh)
        if area < img_area * 0.008 or area > img_area * 0.85:
            continue
        if rw < 30 or rh < 14:
            continue

        # Add 10% padding
        pad_x = max(8, int(rw * 0.08))
        pad_y = max(8, int(rh * 0.14))
        x0 = max(0, x - pad_x)
        y0 = max(0, y - pad_y)
        x1 = min(w, x + rw + pad_x)
        y1 = min(h, y + rh + pad_y)

        crop = img[y0:y1, x0:x1]
        if crop.size == 0:
            continue

        # Heuristic semantic region label based on position and shape
        cy = (y0 + y1) / (2.0 * h)
        aspect = rw / max(1, rh)
        if cy < 0.25 and rh > h * 0.05:
            region_hint = "product_name_brand"
        elif aspect > 2.2 and cy > 0.65:
            region_hint = "manufacturer_consumer_care"
        elif rh < h * 0.14:
            region_hint = "mrp_quantity_dates"
        else:
            region_hint = "ingredients_nutrition_details"

        # Targeted enhancement for small printed text crops
        crop_enh = upscale_image(crop, factor=2.2 if max(crop.shape[:2]) < 500 else 1.5, method="lanczos")
        crop_enh = apply_clahe(crop_enh, clip_limit=2.3)
        crop_enh = unsharp_mask(crop_enh, sigma=1.0, strength=1.15)

        candidates.append({
            "region_hint": region_hint,
            "bbox": [
                round(x0 / w, 4),
                round(y0 / h, 4),
                round((x1 - x0) / w, 4),
                round((y1 - y0) / h, 4),
            ],
            "bbox_px": [int(x0), int(y0), int(x1 - x0), int(y1 - y0)],
            "area": area,
            "crop_original": crop,
            "crop_enhanced": crop_enh,
        })

    # Prioritize diverse vertical bands and largest informative text blocks
    candidates.sort(key=lambda c: c["area"], reverse=True)
    return candidates[:max_regions]


def detect_barcode_candidate_crops(img: np.ndarray) -> List[Dict[str, Any]]:
    """
    Locate horizontal and vertical 1D barcode regions using gradient energy + morphological closing.
    """
    if img is None or img.size == 0:
        return []

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=-1)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=-1)

    crops: List[Dict[str, Any]] = []
    seen_boxes: List[tuple[int, int, int, int]] = []

    orientations = [
        (cv2.convertScaleAbs(cv2.subtract(np.abs(gx), np.abs(gy))), max(17, w // 35), max(5, h // 90)),
        (cv2.convertScaleAbs(cv2.subtract(np.abs(gy), np.abs(gx))), max(5, w // 90), max(17, h // 35)),
    ]

    for grad, kx, ky in orientations:
        blurred = cv2.GaussianBlur(grad, (7, 7), 0)
        _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky)))
        closed = cv2.erode(closed, None, iterations=2)
        closed = cv2.dilate(closed, None, iterations=3)

        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:4]:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if (bw < 36 or bh < 16) and (bh < 36 or bw < 16):
                continue
            pad_x = max(12, int(bw * 0.16))
            pad_y = max(12, int(bh * 0.20))
            x0 = max(0, x - pad_x)
            y0 = max(0, y - pad_y)
            x1 = min(w, x + bw + pad_x)
            y1 = min(h, y + bh + pad_y)
            if any(abs(x0 - sx) < 15 and abs(y0 - sy) < 15 for sx, sy, _, _ in seen_boxes):
                continue
            seen_boxes.append((x0, y0, x1, y1))
            crops.append({
                "bbox": [round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4)],
                "crop": img[y0:y1, x0:x1],
            })
    return crops[:8]
