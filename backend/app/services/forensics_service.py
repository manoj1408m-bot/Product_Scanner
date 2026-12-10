import io
from typing import Any, Dict, List, Optional
import cv2
import numpy as np
from PIL import Image


def analyze_label_forensics(
    image_path: str,
    ocr_regions: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    OpenCV-based label forensic analysis.
    Detects potential visual anomalies (ELA anomalies, sticker-like rectangular overlays,
    irregular text alignment, glare/damage).
    Never claims fraud based solely on heuristics; all outputs are potential findings.
    """
    img = cv2.imread(image_path)
    if img is None:
        return []

    h, w = img.shape[:2]
    findings: List[Dict[str, Any]] = []

    # 1. Error Level Analysis (ELA) — re-encode at JPEG Q=90 and measure localized residuals
    try:
        pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=90)
        buf.seek(0)
        recomp = np.array(Image.open(buf).convert("RGB"))
        orig_rgb = np.array(pil_img)
        diff = np.abs(orig_rgb.astype(np.int16) - recomp.astype(np.int16)).mean(axis=2)

        # Sliding grid (4x4) to locate anomalous high-residual patches compared to image median
        grid_h, grid_w = max(1, h // 4), max(1, w // 4)
        median_diff = float(np.median(diff)) + 1e-5
        max_ratio = 0.0
        max_box = None
        for gy in range(4):
            for gx in range(4):
                y0, y1 = gy * grid_h, min(h, (gy + 1) * grid_h)
                x0, x1 = gx * grid_w, min(w, (gx + 1) * grid_w)
                patch_mean = float(np.mean(diff[y0:y1, x0:x1]))
                ratio = patch_mean / median_diff
                if ratio > max_ratio:
                    max_ratio = ratio
                    max_box = [round(x0 / w, 3), round(y0 / h, 3), round((x1 - x0) / w, 3), round((y1 - y0) / h, 3)]

        if max_ratio >= 2.8 and max_box:
            conf = min(0.84, round(0.42 + (max_ratio - 2.8) * 0.12, 3))
            findings.append({
                "indicator_type": "altered_text_ela",
                "description": f"Localized compression/edge residual spike detected (ELA ratio {max_ratio:.2f}x median), which can occur with digitally altered text, high-contrast stamps, or pasted overlays.",
                "bbox": max_box,
                "confidence": conf,
                "metrics": {"ela_ratio": round(max_ratio, 2), "median_residual": round(median_diff, 2)},
                "recommended_next_step": "Inspect the highlighted region physically under angled light for over-printing or digital editing artifacts.",
                "verification_status": "potential_finding",
            })
    except Exception:
        pass

    # 2. Overlapping Sticker / Rectangular Patch Edge Detection
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 140)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        img_area = float(w * h)
        sticker_candidates = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < img_area * 0.015 or area > img_area * 0.45:
                continue
            peri = cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, 0.03 * peri, True)
            if len(approx) == 4:
                x, y, bw, bh = cv2.boundingRect(approx)
                rect_area = float(bw * bh)
                solidity = area / max(rect_area, 1.0)
                if solidity > 0.82 and 0.25 <= (bw / max(bh, 1)) <= 6.0:
                    sticker_candidates.append((area, [round(x / w, 3), round(y / h, 3), round(bw / w, 3), round(bh / h, 3)], solidity))

        if sticker_candidates:
            sticker_candidates.sort(key=lambda c: c[0], reverse=True)
            _, best_bbox, sol = sticker_candidates[0]
            findings.append({
                "indicator_type": "overlapping_sticker",
                "description": "Sharp rectangular boundary detected inside label frame. Could indicate an affixed price/importer sticker or printed declaration box.",
                "bbox": best_bbox,
                "confidence": round(min(0.79, 0.45 + (sol - 0.8) * 1.2), 3),
                "metrics": {"rectangular_solidity": round(sol, 3), "candidate_count": len(sticker_candidates)},
                "recommended_next_step": "Verify physically whether an unauthorized MRP over-sticker covers an original printed price (prohibited under Legal Metrology Rules).",
                "verification_status": "potential_finding",
            })
    except Exception:
        pass

    # 3. Glare / Reflection Obstruction Check
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bright_mask = (gray >= 248).astype(np.uint8)
        glare_ratio = float(np.mean(bright_mask))
        if glare_ratio > 0.12:
            ys, xs = np.where(bright_mask > 0)
            if len(xs) > 0 and len(ys) > 0:
                x0, x1 = int(xs.min()), int(xs.max())
                y0, y1 = int(ys.min()), int(ys.max())
                findings.append({
                    "indicator_type": "glare_obstruction",
                    "description": f"Specular glare covers {glare_ratio*100:.1f}% of the label surface, potentially obscuring printed numbers or dates.",
                    "bbox": [round(x0 / w, 3), round(y0 / h, 3), round(max(1, x1 - x0) / w, 3), round(max(1, y1 - y0) / h, 3)],
                    "confidence": round(min(0.92, 0.55 + glare_ratio), 3),
                    "metrics": {"glare_ratio": round(glare_ratio, 4)},
                    "recommended_next_step": "Retake image at a 15-30 degree angle without direct flash to clear glare.",
                    "verification_status": "potential_finding",
                })
    except Exception:
        pass

    # 4. Irregular OCR Text Alignment / Mixed Orientation Check
    if ocr_regions and len(ocr_regions) >= 4:
        heights = [r["bbox"][3] for r in ocr_regions if r.get("bbox") and len(r["bbox"]) == 4]
        confs = [r["confidence"] for r in ocr_regions]
        if heights:
            h_std = float(np.std(heights))
            low_conf_regions = [r for r in ocr_regions if r["confidence"] < 0.62]
            if len(low_conf_regions) >= 2 and h_std > 0.03:
                sample = low_conf_regions[0]
                findings.append({
                    "indicator_type": "irregular_printing",
                    "description": f"{len(low_conf_regions)} text regions exhibit lower legibility/irregular glyph scale compared to surrounding label text.",
                    "bbox": sample.get("bbox"),
                    "confidence": 0.58,
                    "metrics": {"low_conf_regions": len(low_conf_regions), "height_std": round(h_std, 4), "min_conf": min(confs)},
                    "recommended_next_step": "Capture a macro close-up of the low-legibility region (often stamped batch/MRP/expiry ink).",
                    "verification_status": "potential_finding",
                })

    return findings
