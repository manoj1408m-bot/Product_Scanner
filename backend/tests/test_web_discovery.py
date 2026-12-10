import io
import json
import os
from pathlib import Path
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_web_discovery.db"
os.environ["UPLOAD_DIR"] = "./test_storage_wd/uploads"
os.environ["REPORT_DIR"] = "./test_storage_wd/reports"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.gtin_validation_service import validate_and_normalize_gtin  # noqa: E402
from app.services.product_aggregation_service import aggregate_product_sources  # noqa: E402
from app.services.web_page_extractor_service import parse_product_from_html_or_snippet  # noqa: E402
from app.services.web_search_service import generate_barcode_search_queries, get_search_configuration_status  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_web_discovery.db")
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


def _render_ean13(digits: str) -> np.ndarray:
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
    for d, p in zip(digits[1:7], PARITY[digits[0]]):
        bits += L[d] if p == "L" else G[d]
    bits += "01010"
    for d in digits[7:]:
        bits += R[d]
    bits += "101"

    bar_w, quiet, height = 4, 42, 190
    width = quiet * 2 + len(bits) * bar_w
    canvas = np.full((height, width, 3), 255, dtype=np.uint8)
    for i, b in enumerate(bits):
        if b == "1":
            x0 = quiet + i * bar_w
            canvas[25:160, x0 : x0 + bar_w] = (0, 0, 0)
    return canvas


def test_oreo_barcode_image_decode_and_reject_truncated(client):
    assert validate_and_normalize_gtin("7622202852541")["valid"] is True
    assert validate_and_normalize_gtin("622202-85254")["valid"] is False

    # Render rotated & blurred Oreo EAN-13 barcode (7622202852541)
    img = _render_ean13("7622202852541")
    h, w = img.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2, h / 2), 11.0, 1.0)
    tilted = cv2.warpAffine(img, mat, (w, h), borderValue=(255, 255, 255))
    blurred = cv2.GaussianBlur(tilted, (3, 3), 0.7)
    ok, enc = cv2.imencode(".png", blurred)
    assert ok

    tok = _token(client)
    res = client.post(
        "/api/barcode/decode",
        files={"file": ("oreo_bc.png", io.BytesIO(enc.tobytes()), "image/png")},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decoded"]["detected"] is True
    assert body["decoded"]["barcode"] == "7622202852541"
    assert body["decoded"]["gtin_14"] == "07622202852541"
    assert body["decoded"]["format_valid"] is True


def test_search_unconfigured_error_reported_truthfully(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    cfg = get_search_configuration_status()
    r = client.get("/api/products/lookup/7622202852541?refresh=true", headers=hdrs)
    assert r.status_code == 200
    data = r.json()
    assert data["barcode"] == "7622202852541"
    assert data["format_valid"] is True
    stages = [s["step"] for s in data["processing_stages"]]
    assert "detected" in stages and "validated" in stages and "db_search" in stages and "web_search" in stages
    if not cfg["configured"]:
        assert data["search_telemetry"]["configured"] is False
        assert data["search_telemetry"]["configuration_error"]
        assert data["is_available"] is False
        assert data["profile"]["identified"] is False


def test_web_page_extractor_oreo_jsonld_and_retailer_conflicts():
    bc = "7622202852541"
    # Page 1: Schema.org JSON-LD matching exact barcode + MRP + 108.55 g
    html1 = """
    <html><head>
      <title>Cadbury Oreo Original Vanilla Creme Biscuits 108.55g</title>
      <script type="application/ld+json">{
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Cadbury Oreo Original Vanilla Creme Biscuits",
        "brand": {"@type": "Brand", "name": "Cadbury Oreo"},
        "category": "Cream Biscuits",
        "gtin13": "7622202852541",
        "image": "https://example-mart.in/img/oreo.jpg",
        "offers": {"@type": "Offer", "priceCurrency": "INR", "price": "30.00", "highPrice": "30.00"}
      }</script>
    </head><body>
      <p>MRP: Rs. 30.00 | Net Qty: 108.55 g | Ingredients: Refined Wheat Flour (Maida), Sugar, Palmolein Oil, Invert Syrup, Cocoa Solids.</p>
      <p>Nutrition per 100g: Energy: 484 kcal, Protein: 5.2 g, Carbohydrates: 71.2 g, Sugars: 38.0 g, Total Fat: 19.6 g, Sodium: 410 mg</p>
    </body></html>
    """
    rec1 = parse_product_from_html_or_snippet(
        url="https://www.vajbakersmart.in/products/cadbury-oreo-orginal",
        barcode=bc,
        html=html1,
        search_provider="Serper API",
    )
    assert rec1["accepted"] is True
    assert rec1["exact_barcode_match"] is True
    assert rec1["net_quantity"] == "108.55 g"
    assert rec1["reference_mrp"] == 30.0
    assert rec1["nutriments"]["sodium_mg"] == "410 mg"

    # Page 2: Exact barcode in query param mid=7622202852541 + rate=29.40 + 116.9GM
    rec2 = parse_product_from_html_or_snippet(
        url="https://saisupermarket.in/product-detail.php?cat=3.1&iname=OREO+ORIGINAL+BISCUITS+116.9GM&mid=7622202852541&rate=29.40",
        barcode=bc,
        html="<html><title>OREO ORIGINAL BISCUITS 116.9GM</title><body>Price: Rs 29.40</body></html>",
        search_provider="Serper API",
    )
    assert rec2["accepted"] is True
    assert rec2["online_selling_price"] == 29.40
    assert rec2["net_quantity"] == "116.9 g"

    # Page 3: Keyword-similar unrelated biscuit WITHOUT exact barcode must be REJECTED
    rec3 = parse_product_from_html_or_snippet(
        url="https://other-store.in/products/dark-chocolate-biscuit-pack",
        barcode=bc,
        html="<html><title>Oreo Chocolate Biscuit 100g</title><body>Price Rs 25</body></html>",
        search_provider="Serper API",
    )
    assert rec3["accepted"] is False

    # Aggregate verified matches & verify conflict detection (108.55 g vs 116.9 g)
    gtin_info = validate_and_normalize_gtin(bc)
    profile = aggregate_product_sources(bc, gtin_info, [rec1, rec2])
    assert profile["identified"] is True
    assert profile["pricing"]["reference_mrp"] == "₹30.00"
    assert profile["pricing"]["online_selling_price"] == "₹29.40"
    assert any(c["field"] == "net_quantity" for c in profile["conflicts"])
    assert len(profile["sources"]) == 2
    assert all(s["url"] for s in profile["sources"])


def test_search_queries_and_stream_endpoint(client):
    queries = generate_barcode_search_queries("7622202852541")
    assert '"7622202852541"' in queries
    assert '"7622202852541" MRP India' in queries
    assert '"7622202852541" ingredients nutrition' in queries

    tok = _token(client)
    res = client.get(
        "/api/products/lookup/8901058851236/stream",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    txt = res.text
    assert "event: stage" in txt
    assert "event: result" in txt
    # Extract final result event JSON cleanly
    result_line = [ln for ln in txt.splitlines() if ln.startswith("data:")][-1]
    payload = json.loads(result_line[5:].strip())
    assert payload["barcode"] == "8901058851236"
    assert payload["profile"]["identified"] is True
