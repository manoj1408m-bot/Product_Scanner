from typing import Any, Dict, List
import cv2
import numpy as np


def compute_perceptual_hash(image_path: str) -> str:
    """Compute a 64-bit difference hash (dHash) using OpenCV/NumPy."""
    try:
        img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return ""
        resized = cv2.resize(img, (9, 8), interpolation=cv2.INTER_AREA)
        diff = resized[:, 1:] > resized[:, :-1]
        bits = "".join("1" if b else "0" for b in diff.flatten())
        return f"{int(bits, 2):016x}"
    except Exception:
        return ""


def analyze_image_array(img: np.ndarray) -> Dict[str, Any]:
    """
    Analyze blur (Laplacian + Tenengrad focus + motion vs out-of-focus heuristics),
    brightness, contrast, uneven illumination, glare regions, resolution, and skew.
    Never hides warnings or artificially inflates quality scores.
    """
    if img is None or img.size == 0:
        return {
            "width": 0,
            "height": 0,
            "blur_score": 0.0,
            "tenengrad_score": 0.0,
            "blur_type": "unreadable",
            "brightness": 0.0,
            "contrast": 0.0,
            "illumination_variance": 0.0,
            "glare_ratio": 0.0,
            "glare_regions": [],
            "estimated_skew_deg": 0.0,
            "quality_score": 0.0,
            "is_readable": False,
            "needs_enhancement": True,
            "recommended_operations": [],
            "warnings": ["Unable to decode image. Capture or upload a valid JPEG, PNG, or WebP image."],
        }

    height, width = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img

    # 1. Laplacian variance & Tenengrad (Sobel gradient energy)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    tenengrad = float(np.mean(gx * gx + gy * gy))

    # Motion blur vs out-of-focus blur heuristic via directional gradient anisotropy
    gx_abs = float(np.mean(np.abs(gx))) + 1e-6
    gy_abs = float(np.mean(np.abs(gy))) + 1e-6
    anisotropy = max(gx_abs, gy_abs) / min(gx_abs, gy_abs)
    blur_type = "none"
    if lap_var < 95.0 or tenengrad < 500.0:
        blur_type = "motion_blur" if anisotropy >= 1.55 else "out_of_focus"

    # 2. Brightness, contrast & uneven illumination
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    # Illumination unevenness across 3x3 blocks
    bh, bw = max(1, height // 3), max(1, width // 3)
    block_means = [
        float(np.mean(gray[r * bh : min(height, (r + 1) * bh), c * bw : min(width, (c + 1) * bw)]))
        for r in range(3)
        for c in range(3)
    ]
    illum_var = float(np.std(block_means))

    # 3. Glare detection & localized glare bounding boxes
    glare_mask = (gray >= 246).astype(np.uint8)
    glare_ratio = float(np.mean(glare_mask))
    glare_regions: List[List[float]] = []
    if glare_ratio > 0.04:
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(glare_mask)
        min_area = max(32, int(width * height * 0.005))
        for i in range(1, num_labels):
            x, y, cw, ch, area = stats[i]
            if area >= min_area:
                glare_regions.append([
                    round(x / width, 4),
                    round(y / height, 4),
                    round(cw / width, 4),
                    round(ch / height, 4),
                ])

    # 4. Dominant skew angle estimation via Hough lines / minAreaRect
    estimated_skew = 0.0
    try:
        edges = cv2.Canny(gray, 50, 150)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=60, minLineLength=max(30, width // 10), maxLineGap=15)
        angles: List[float] = []
        if lines is not None:
            for ln in lines[:80]:
                x1, y1, x2, y2 = ln[0]
                if abs(x2 - x1) > 10:
                    ang = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
                    if abs(ang) <= 35:
                        angles.append(ang)
        if angles:
            estimated_skew = round(float(np.median(angles)), 2)
        else:
            coords = np.column_stack(np.where(edges > 0))
            if len(coords) > 120:
                rect = cv2.minAreaRect(coords)
                ang = rect[-1]
                ang = -(90 + ang) if ang < -45 else -ang
                if abs(ang) <= 35:
                    estimated_skew = round(float(ang), 2)
    except Exception:
        estimated_skew = 0.0

    warnings: List[str] = []
    recommended_ops: List[str] = []
    score = 100.0

    if width < 640 or height < 480:
        warnings.append("Resolution is low; applying adaptive super-sampling recovery.")
        recommended_ops.append("upscale")
        score -= 28.0 if (width < 480 or height < 360) else 12.0

    if lap_var < 60.0 or tenengrad < 320.0:
        if blur_type == "motion_blur":
            warnings.append("Motion blur detected; applying directional deconvolution & adaptive sharpening.")
            recommended_ops.extend(["motion_deblur", "unsharp_mask"])
        else:
            warnings.append("Out-of-focus blur detected; applying conservative deconvolution & unsharp masking.")
            recommended_ops.extend(["defocus_deblur", "unsharp_mask"])
        score -= 32.0
    elif lap_var < 120.0:
        warnings.append("Mild softness detected; applying adaptive sharpening.")
        recommended_ops.append("adaptive_sharpen")
        score -= 10.0

    if brightness < 65.0:
        warnings.append("Low-light / dark label detected; applying gamma brightening and CLAHE.")
        recommended_ops.extend(["gamma_brighten", "clahe"])
        score -= 22.0
    elif brightness > 220.0:
        warnings.append("Overexposed brightness detected; applying exposure normalization.")
        recommended_ops.append("gamma_darken")
        score -= 18.0

    if illum_var > 26.0:
        warnings.append("Uneven lighting / shadows detected; applying background illumination normalization.")
        recommended_ops.append("illumination_correction")
        score -= 10.0

    if contrast < 32.0:
        warnings.append("Low text contrast detected; applying CLAHE & local contrast enhancement.")
        recommended_ops.append("clahe")
        score -= 18.0

    if glare_ratio > 0.12:
        warnings.append("Reflective glare detected; applying conservative local recovery. Unrecoverable spots may need angled recapture.")
        recommended_ops.append("glare_recovery")
        score -= 25.0

    if abs(estimated_skew) >= 2.0:
        warnings.append(f"Tilted/skewed label ({estimated_skew}°) detected; applying geometric deskew.")
        recommended_ops.append("deskew")
        score -= 8.0

    # Noise check using median filter residual
    med = cv2.medianBlur(gray, 3)
    noise_level = float(np.mean(np.abs(gray.astype(np.float32) - med.astype(np.float32))))
    if noise_level > 6.5:
        recommended_ops.append("edge_preserving_denoise")

    # Deduplicate while preserving order
    recommended_ops = list(dict.fromkeys(recommended_ops))
    score = max(0.0, min(100.0, round(score, 1)))
    is_readable = score >= 45.0 and width >= 240 and height >= 180 and lap_var >= 25.0

    return {
        "width": int(width),
        "height": int(height),
        "blur_score": round(lap_var, 2),
        "tenengrad_score": round(tenengrad, 2),
        "blur_type": blur_type,
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "illumination_variance": round(illum_var, 2),
        "noise_level": round(noise_level, 2),
        "glare_ratio": round(glare_ratio, 4),
        "glare_regions": glare_regions,
        "estimated_skew_deg": estimated_skew,
        "quality_score": score,
        "is_readable": is_readable,
        "needs_enhancement": len(recommended_ops) > 0 or score < 85.0,
        "recommended_operations": recommended_ops,
        "warnings": warnings,
    }


def evaluate_image_quality(image_path: str) -> Dict[str, Any]:
    img = cv2.imread(image_path)
    return analyze_image_array(img)
