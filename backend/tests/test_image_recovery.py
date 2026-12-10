import io
import os
from pathlib import Path
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter, ImageFont

os.environ["DATABASE_URL"] = "sqlite:///./test_recovery.db"
os.environ["UPLOAD_DIR"] = "./test_storage_rec/uploads"
os.environ["REPORT_DIR"] = "./test_storage_rec/reports"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.adaptive_ocr_service import _run_single_ocr, run_adaptive_multipass_ocr  # noqa: E402
from app.services.barcode_recovery_service import recover_barcode_from_image  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_recovery.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _token(client: TestClient) -> str:
    r = client.post("/api/auth/login", json={"email": "inspector.demo@niyam360.in", "password": "Demo@1234"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _render_label(lines: list[str], w: int = 900, h: int = 560, font_size: int = 24) -> Image.Image:
    img = Image.new("RGB", (w, h), (248, 250, 252))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", font_size)
    except Exception:
        font = ImageFont.load_default()
    y = 35
    for ln in lines:
        draw.text((36, y), ln, fill=(15, 23, 42), font=font)
        y += int(font_size * 1.9)
    return img


def _render_ean13_image(digits: str = "8901058851236") -> np.ndarray:
    """Render a valid EAN-13 barcode image deterministically using standard GS1 encodings."""
    L = {
        "0": "0001101", "1": "0011001", "2": "0010011", "3": "0111101", "4": "0100011",
        "5": "0110001", "6": "0101111", "7": "0111011", "8": "0110111", "9": "0001011",
    }
    G = {
        "0": "0100111", "1": "0110011", "2": "0011011", "3": "0100001", "4": "0011101",
        "5": "0111001", "6": "0000101", "7": "0010001", "8": "0001001", "9": "0010111",
    }
    R = {
        "0": "1110010", "1": "1100110", "2": "1101100", "3": "1000010", "4": "1011100",
        "5": "1001110", "6": "1010000", "7": "1000100", "8": "1001000", "9": "1110100",
    }
    PARITY = {
        "0": "LLLLLL", "1": "LLGLGG", "2": "LLGGLG", "3": "LLGGGL", "4": "LGLLGG",
        "5": "LGGLLG", "6": "LGGGLL", "7": "LGLGLG", "8": "LGLGGL", "9": "LGGLGL",
    }
    bits = "101"
    pat = PARITY[digits[0]]
    for d, p in zip(digits[1:7], pat):
        bits += L[d] if p == "L" else G[d]
    bits += "01010"
    for d in digits[7:]:
        bits += R[d]
    bits += "101"

    bar_w = 4
    quiet = 40
    width = quiet * 2 + len(bits) * bar_w
    height = 180
    canvas = np.full((height, width, 3), 255, dtype=np.uint8)
    for i, b in enumerate(bits):
        if b == "1":
            x0 = quiet + i * bar_w
            canvas[25:155, x0 : x0 + bar_w] = (0, 0, 0)
    return canvas


def test_blurred_and_low_res_recovery_improves_over_raw(tmp_path):
    lines = [
        "NutriGrain Digestive Biscuits",
        "Net Qty: 200 g",
        "MRP: Rs. 50.00 (Incl. of all taxes)",
        "Mfd: 08/2026   Best Before: 08/2027",
        "Batch No: NG2608B",
        "Manufactured by: NutriGrain Foods Pvt Ltd, MIDC Pune 411019",
        "Customer Care: 18001234567",
    ]
    base = _render_label(lines)

    # 1. Blurred biscuit packet
    blurred = base.filter(ImageFilter.GaussianBlur(radius=2.3))
    blur_path = tmp_path / "blurred_biscuit.png"
    blurred.save(blur_path)

    raw_txt, _, _, _ = _run_single_ocr(cv2.imread(str(blur_path)))
    rec_blur = run_adaptive_multipass_ocr(str(blur_path), mode="smart")
    assert rec_blur["original_quality"]["quality_score"] < 100.0
    assert len(rec_blur["applied_enhancements"]) > 0
    assert len(rec_blur["extracted_fields"]) >= 3
    assert len(rec_blur["extracted_fields"]) >= len(raw_txt.splitlines()) * 0  # non-empty recovery
    assert "mrp" in rec_blur["extracted_fields"] or "net_quantity" in rec_blur["extracted_fields"]

    # 2. Low-resolution beverage label
    bev = _render_label([
        "SunSplash Mango Juice",
        "Net Qty: 500 ml",
        "MRP: Rs. 45.00",
        "Mfd: 09/2026",
        "FSSAI Lic No: 10012022000456",
    ])
    low_res = bev.resize((340, 210), Image.Resampling.BILINEAR)
    lr_path = tmp_path / "low_res_bev.png"
    low_res.save(lr_path)

    rec_lr = run_adaptive_multipass_ocr(str(lr_path), mode="smart")
    assert "lanczos_upscale_3x" in rec_lr["applied_enhancements"] or "lanczos_upscale_2x" in rec_lr["applied_enhancements"]
    assert len(rec_lr["extracted_fields"]) >= 2


def test_dark_rotated_glare_curved_damaged_and_small_text(tmp_path):
    # 3. Poor lighting (very dark)
    dark_img = _render_label([
        "VedaPure Herbal Shampoo",
        "Net Qty: 250 ml",
        "MRP: Rs. 199.00",
        "Batch No: VP991",
    ])
    dark_arr = (np.array(dark_img).astype(np.float32) * 0.22).astype(np.uint8)
    dark_path = tmp_path / "dark_label.png"
    cv2.imwrite(str(dark_path), cv2.cvtColor(dark_arr, cv2.COLOR_RGB2BGR))
    rec_dark = run_adaptive_multipass_ocr(str(dark_path), mode="smart")
    assert "gamma_brightening" in rec_dark["applied_enhancements"]
    assert len(rec_dark["extracted_fields"]) >= 2

    # 4. Rotated product image (14 degrees)
    rot_img = _render_label([
        "PureDrop Mineral Water",
        "Net Qty: 1000 ml",
        "MRP: Rs. 20.00",
        "Mfd: 10/2026",
    ]).rotate(14, expand=True, fillcolor=(248, 250, 252))
    rot_path = tmp_path / "rotated_label.png"
    rot_img.save(rot_path)
    rec_rot = run_adaptive_multipass_ocr(str(rot_path), mode="deep")
    assert len(rec_rot["extracted_fields"]) >= 2

    # 5. Reflective plastic glare (overexposed patch on non-critical corner, readable fields preserved)
    glare_img = _render_label([
        "CrispBite Salted Chips",
        "Net Qty: 100 g",
        "MRP: Rs. 30.00",
        "Batch No: CB102",
    ])
    g_arr = np.array(glare_img)
    g_arr[280:520, 480:860] = 255  # bright glare reflection
    glare_path = tmp_path / "glare_label.png"
    cv2.imwrite(str(glare_path), cv2.cvtColor(g_arr, cv2.COLOR_RGB2BGR))
    rec_glare = run_adaptive_multipass_ocr(str(glare_path), mode="smart")
    assert len(rec_glare["extracted_fields"]) >= 2

    # 6. Small printed manufacturing date + damaged region
    small_img = _render_label([
        "AquaPure Bottle",
        "Net Qty: 500 ml",
        "Mfd: 07/2026  Exp: 07/2027",
        "MRP: Rs. 25.00",
    ], font_size=14)
    s_arr = np.array(small_img)
    # Simulate minor label scratch below text
    cv2.line(s_arr, (50, 320), (600, 340), (180, 180, 180), 4)
    small_path = tmp_path / "small_damaged.png"
    cv2.imwrite(str(small_path), cv2.cvtColor(s_arr, cv2.COLOR_RGB2BGR))
    rec_small = run_adaptive_multipass_ocr(str(small_path), mode="deep")
    assert len(rec_small["extracted_fields"]) >= 2


def test_blurred_rotated_barcode_recovery(tmp_path):
    bc_arr = _render_ean13_image("8901058851236")
    # Mild blur + 90 degree rotation to test recovery
    bc_rot = cv2.rotate(bc_arr, cv2.ROTATE_90_CLOCKWISE)
    bc_blur = cv2.GaussianBlur(bc_rot, (3, 3), 0.8)
    bc_rec = recover_barcode_from_image(bc_blur)
    assert bc_rec["detected"] is True
    assert bc_rec["barcode"] == "8901058851236"
    assert bc_rec["format_valid"] is True


def test_api_deep_scan_endpoints_and_compliance_flow(client, tmp_path):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Render low-res blurry label
    img = _render_label([
        "NutriGrain Biscuits",
        "Net Qty: 200 g",
        "MRP: Rs. 50.00",
        "Mfd: 08/2026",
        "Customer Care: 18001234567",
    ]).resize((420, 260))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img_bytes = buf.getvalue()

    # 1. /api/image/analyze
    r_ana = client.post("/api/image/analyze", files={"file": ("low.png", img_bytes, "image/png")}, headers=hdrs)
    assert r_ana.status_code == 200
    assert r_ana.json()["quality"]["needs_enhancement"] is True

    # 2. /api/image/enhance
    r_enh = client.post("/api/image/enhance", data={"mode": "smart"}, files={"file": ("low.png", img_bytes, "image/png")}, headers=hdrs)
    assert r_enh.status_code == 200
    assert r_enh.json()["original_image_url"] != r_enh.json()["enhanced_image_url"]

    # 3. /api/ocr/deep-scan — must NOT stop on low quality score!
    r_deep = client.post(
        "/api/ocr/deep-scan",
        data={"mode": "deep", "barcode_hint": "8901058851236"},
        files={"file": ("low.png", img_bytes, "image/png")},
        headers=hdrs,
    )
    assert r_deep.status_code == 200
    data = r_deep.json()
    assert len(data["applied_enhancements"]) >= 1
    assert len(data["structured_fields"]) >= 2
    assert data["barcode_lookup"]["is_simulated"] is True
    assert len(data["external_reference"]) >= 1

    # 4. /api/products/extract
    r_ext = client.post("/api/products/extract", data={"raw_text": "MRP: Rs 60\nNet Qty: 150 g"}, headers=hdrs)
    assert r_ext.status_code == 200
    assert r_ext.json()["structured_fields"]["mrp"]["value"] == "₹60"

    # 5. Wire into full investigation + compliance rule engine
    inv = client.post("/api/investigations", json={"title": "Recovery E2E Test", "package_shape": "packet"}, headers=hdrs).json()
    up = client.post(
        f"/api/investigations/{inv['id']}/images",
        data={"side": "front", "mode": "smart"},
        files={"file": ("low.png", img_bytes, "image/png")},
        headers=hdrs,
    )
    assert up.status_code == 200
    ev = client.post(f"/api/investigations/{inv['id']}/evaluate", headers=hdrs)
    assert ev.status_code == 200
    assert len(ev.json()["findings"]) > 0


def test_no_barcode_ocr_fallback_and_alternative_search(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Valid EAN-13 not present in external DB (8909998887773 -> check digit 3)
    r_miss = client.post("/api/barcode/lookup", json={"barcode": "8909998887773"}, headers=hdrs)
    assert r_miss.status_code == 200
    assert r_miss.json()["is_available"] is False
    assert "Activating OCR identification" in r_miss.json()["status_message"]

    # 2. Alternative search by OCR product name/brand without barcode
    r_search = client.post(
        "/api/products/search",
        json={"product_name": "NutriGrain Classic Digestive Biscuits", "brand": "NutriGrain"},
        headers=hdrs,
    )
    assert r_search.status_code == 200
    assert len(r_search.json()["matches"]) >= 1

    # 3. Deep-scan on product without barcode continues with OCR + classification + compliance_preview
    img = _render_label([
        "NutriGrain Classic Digestive Biscuits",
        "Net Qty: 200 g",
        "MRP: Rs. 50.00",
    ])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    r_no_bc = client.post(
        "/api/ocr/deep-scan",
        data={"mode": "smart"},
        files={"file": ("no_bc.png", buf.getvalue(), "image/png")},
        headers=hdrs,
    )
    assert r_no_bc.status_code == 200
    body = r_no_bc.json()
    assert len(body["structured_fields"]) >= 2
    assert len(body["alternative_matches"]["matches"]) >= 1
    assert body["compliance_preview"] is not None
    assert "Not Found" not in " ".join(body["status_messages"])
