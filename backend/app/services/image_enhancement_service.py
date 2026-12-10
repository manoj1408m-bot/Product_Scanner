from typing import Any, Dict, List, Tuple
import cv2
import numpy as np
from app.services.image_quality_service import analyze_image_array


def unsharp_mask(img: np.ndarray, sigma: float = 1.2, strength: float = 1.25) -> np.ndarray:
    """Conservative unsharp masking to recover crisp edges without ringing artifacts."""
    blurred = cv2.GaussianBlur(img, (0, 0), sigmaX=sigma)
    sharpened = cv2.addWeighted(img, 1.0 + strength, blurred, -strength, 0)
    return np.clip(sharpened, 0, 255).astype(np.uint8)


def wiener_deblur_channel(channel: np.ndarray, kernel_size: int = 5, angle_deg: float = 0.0, nsr: float = 0.04) -> np.ndarray:
    """Conservative Wiener deconvolution in frequency domain for motion/defocus recovery."""
    f_ch = channel.astype(np.float32) / 255.0
    h, w = f_ch.shape

    psf = np.zeros((kernel_size, kernel_size), dtype=np.float32)
    if angle_deg != 0.0:
        center = kernel_size // 2
        rad = np.deg2rad(angle_deg)
        dx = np.cos(rad)
        dy = np.sin(rad)
        for i in range(-center, center + 1):
            x = int(round(center + i * dx))
            y = int(round(center + i * dy))
            if 0 <= x < kernel_size and 0 <= y < kernel_size:
                psf[y, x] = 1.0
    if psf.sum() == 0:
        # Mild isotropic Gaussian PSF for defocus recovery
        k1d = cv2.getGaussianKernel(kernel_size, max(0.8, kernel_size / 3.5))
        psf = k1d @ k1d.T
    psf /= psf.sum()

    # Pad PSF to image size
    psf_pad = np.zeros((h, w), dtype=np.float32)
    psf_pad[:kernel_size, :kernel_size] = psf
    psf_pad = np.roll(psf_pad, -(kernel_size // 2), axis=0)
    psf_pad = np.roll(psf_pad, -(kernel_size // 2), axis=1)

    img_fft = np.fft.fft2(f_ch)
    psf_fft = np.fft.fft2(psf_pad)
    psf_abs2 = np.abs(psf_fft) ** 2
    wiener = np.conj(psf_fft) / (psf_abs2 + nsr)
    restored = np.real(np.fft.ifft2(img_fft * wiener))
    restored = np.clip(restored * 255.0, 0, 255).astype(np.uint8)
    return restored


def apply_wiener_deblur(img: np.ndarray, motion: bool = False, angle_deg: float = 0.0) -> np.ndarray:
    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    y, cr, cb = cv2.split(ycrcb)
    y_rec = wiener_deblur_channel(y, kernel_size=7 if motion else 5, angle_deg=angle_deg if motion else 0.0, nsr=0.05)
    # Blend conservatively (70% restored, 30% original) to avoid hallucinated edge ringing
    y_blend = cv2.addWeighted(y_rec, 0.7, y, 0.3, 0)
    return cv2.cvtColor(cv2.merge((y_blend, cr, cb)), cv2.COLOR_YCrCb2BGR)


def apply_gamma(img: np.ndarray, gamma: float) -> np.ndarray:
    inv_g = 1.0 / max(0.1, gamma)
    table = np.array([((i / 255.0) ** inv_g) * 255 for i in range(256)], dtype=np.uint8)
    return cv2.LUT(img, table)


def normalize_illumination(img: np.ndarray) -> np.ndarray:
    """Correct shadows and uneven illumination by dividing luminance by smooth background estimate."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    k = max(21, (min(img.shape[:2]) // 10) | 1)
    bg = cv2.GaussianBlur(l_ch, (k, k), 0).astype(np.float32) + 1.0
    norm_l = (l_ch.astype(np.float32) / bg) * 185.0
    norm_l = np.clip(norm_l, 0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.merge((norm_l, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def apply_clahe(img: np.ndarray, clip_limit: float = 2.6) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    cl = clahe.apply(l_ch)
    return cv2.cvtColor(cv2.merge((cl, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def edge_preserving_denoise(img: np.ndarray, method: str = "bilateral") -> np.ndarray:
    if method == "median":
        return cv2.medianBlur(img, 3)
    if method == "nlm":
        h, w = img.shape[:2]
        if h * w <= 900_000:
            return cv2.fastNlMeansDenoisingColored(img, None, 4, 4, 5, 13)
        return cv2.bilateralFilter(img, d=7, sigmaColor=40, sigmaSpace=40)
    return cv2.bilateralFilter(img, d=5, sigmaColor=35, sigmaSpace=35)


def upscale_image(img: np.ndarray, factor: float = 2.0, method: str = "lanczos") -> np.ndarray:
    interp = cv2.INTER_LANCZOS4 if method == "lanczos" else cv2.INTER_CUBIC
    h, w = img.shape[:2]
    # Cap upscaled dimension at 1280px so OCR detector remains fast and sharp
    max_scale = 1280.0 / max(1, max(h, w))
    eff_factor = min(factor, max_scale)
    if eff_factor <= 1.05:
        return img
    return cv2.resize(img, None, fx=eff_factor, fy=eff_factor, interpolation=interp)


def deskew_and_perspective_correct(img: np.ndarray, skew_deg: float = 0.0) -> Tuple[np.ndarray, bool]:
    """
    Attempt 4-point label boundary perspective warp if a strong rectangular label contour exists,
    otherwise deskew by detected dominant text angle.
    """
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    img_area = float(w * h)

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        area = cv2.contourArea(cnt)
        if area < img_area * 0.25 or area > img_area * 0.96:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) == 4:
            pts = approx.reshape(4, 2).astype(np.float32)
            # Order points: tl, tr, br, bl
            s = pts.sum(axis=1)
            diff = np.diff(pts, axis=1)
            rect = np.array([
                pts[np.argmin(s)],
                pts[np.argmin(diff)],
                pts[np.argmax(s)],
                pts[np.argmax(diff)],
            ], dtype=np.float32)
            w_a = np.linalg.norm(rect[2] - rect[3])
            w_b = np.linalg.norm(rect[1] - rect[0])
            h_a = np.linalg.norm(rect[1] - rect[2])
            h_b = np.linalg.norm(rect[0] - rect[3])
            max_w = int(max(w_a, w_b))
            max_h = int(max(h_a, h_b))
            if max_w > 200 and max_h > 150:
                dst = np.array([[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]], dtype=np.float32)
                mat = cv2.getPerspectiveTransform(rect, dst)
                warped = cv2.warpPerspective(img, mat, (max_w, max_h), flags=cv2.INTER_CUBIC)
                return warped, True

    if abs(skew_deg) >= 1.5 and abs(skew_deg) <= 35.0:
        center = (w / 2.0, h / 2.0)
        rot = cv2.getRotationMatrix2D(center, skew_deg, 1.0)
        cos = np.abs(rot[0, 0])
        sin = np.abs(rot[0, 1])
        new_w = int((h * sin) + (w * cos))
        new_h = int((h * cos) + (w * sin))
        rot[0, 2] += (new_w / 2.0) - center[0]
        rot[1, 2] += (new_h / 2.0) - center[1]
        rotated = cv2.warpAffine(img, rot, (new_w, new_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return rotated, True

    return img, False


def suppress_glare_conservatively(img: np.ndarray) -> np.ndarray:
    """Apply conservative local highlight compression & CLAHE without inventing destroyed characters."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    # Softly compress near-saturated highlights above 230
    l_f = l_ch.astype(np.float32)
    mask = l_f > 225.0
    l_f[mask] = 225.0 + (l_f[mask] - 225.0) * 0.35
    l_comp = np.clip(l_f, 0, 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_out = clahe.apply(l_comp)
    return cv2.cvtColor(cv2.merge((l_out, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def make_adaptive_threshold_bgr(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 5, 30, 30)
    th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 10)
    return cv2.cvtColor(th, cv2.COLOR_GRAY2BGR)


def make_otsu_threshold_bgr(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return cv2.cvtColor(th, cv2.COLOR_GRAY2BGR)


def enhance_image_adaptive(
    img: np.ndarray,
    quality: Dict[str, Any] | None = None,
    mode: str = "smart",
) -> Dict[str, Any]:
    """
    Adaptively choose and apply enhancement operations based on measured image conditions,
    returning the primary enhanced image, applied operation log, and multi-pass candidate images.
    """
    if quality is None:
        quality = analyze_image_array(img)

    applied: List[str] = []
    work = img.copy()
    ops = set(quality.get("recommended_operations", []))

    # 1. Geometric orientation / perspective correction
    if "deskew" in ops or mode == "deep":
        work_geo, did_geo = deskew_and_perspective_correct(work, quality.get("estimated_skew_deg", 0.0))
        if did_geo:
            work = work_geo
            applied.append("geometric_deskew_perspective")

    # 2. Resolution recovery (2x / up to 3x Lanczos for low-res images)
    h, w = work.shape[:2]
    if max(h, w) < 500:
        work = upscale_image(work, factor=3.0 if max(h, w) < 380 else 2.2, method="lanczos")
        applied.append("lanczos_upscale_3x" if max(h, w) < 380 else "lanczos_upscale_2x")
    elif max(h, w) < 800 or "upscale" in ops:
        work = upscale_image(work, factor=1.8, method="lanczos")
        applied.append("lanczos_upscale_2x")

    # 3. Noise reduction (edge-preserving before sharpening so noise isn't amplified)
    if "edge_preserving_denoise" in ops or mode in ("smart", "deep"):
        work = edge_preserving_denoise(work, method="bilateral")
        applied.append("bilateral_edge_preserving_denoise")

    # 4. Lighting, shadow & glare correction
    if "gamma_brighten" in ops:
        work = apply_gamma(work, 1.55)
        applied.append("gamma_brightening")
    elif "gamma_darken" in ops:
        work = apply_gamma(work, 0.78)
        applied.append("gamma_exposure_normalization")

    if "illumination_correction" in ops:
        work = normalize_illumination(work)
        applied.append("shadow_illumination_normalization")

    if "glare_recovery" in ops:
        work = suppress_glare_conservatively(work)
        applied.append("conservative_glare_recovery")

    if "clahe" in ops or mode in ("smart", "deep"):
        work = apply_clahe(work, clip_limit=2.6 if "clahe" in ops else 2.0)
        applied.append("clahe_contrast_enhancement")

    # 5. Blur recovery (conservative Wiener deconvolution + unsharp masking)
    if "motion_deblur" in ops:
        work = apply_wiener_deblur(work, motion=True, angle_deg=quality.get("estimated_skew_deg", 0.0))
        work = unsharp_mask(work, sigma=1.1, strength=1.2)
        applied.extend(["wiener_motion_deblur", "unsharp_mask"])
    elif "defocus_deblur" in ops:
        work = apply_wiener_deblur(work, motion=False)
        work = unsharp_mask(work, sigma=1.2, strength=1.25)
        applied.extend(["wiener_defocus_deblur", "unsharp_mask"])
    elif "adaptive_sharpen" in ops or mode in ("smart", "deep"):
        work = unsharp_mask(work, sigma=1.0, strength=0.95)
        applied.append("adaptive_unsharp_mask")

    enhanced_quality = analyze_image_array(work)

    # Build candidate dictionary for Intelligent Multi-Pass OCR
    candidates: List[Tuple[str, np.ndarray]] = [("original", img), ("enhanced_primary", work)]
    if mode == "smart":
        candidates.append(("contrast_clahe", apply_clahe(upscale_image(img, 1.5), clip_limit=3.0)))
    elif mode == "deep":
        candidates.append(("sharpened", unsharp_mask(work, sigma=1.1, strength=1.3)))
        candidates.append(("contrast_clahe", apply_clahe(work, clip_limit=3.0)))
        candidates.append(("adaptive_threshold", make_adaptive_threshold_bgr(work)))

    return {
        "enhanced_image": work,
        "original_quality": quality,
        "enhanced_quality": enhanced_quality,
        "applied_operations": list(dict.fromkeys(applied)),
        "candidates": candidates,
    }
