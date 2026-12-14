import asyncio
import hashlib
import io
import os
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_consecutive_isolation.db"
os.environ["UPLOAD_DIR"] = "./test_storage_consec/uploads"
os.environ["REPORT_DIR"] = "./test_storage_consec/reports"

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ProductKnowledgeEntry  # noqa: E402
from app.services.gtin_validation_service import compute_gtin_check_digit  # noqa: E402
from app.services.product_lookup_service import _TTL_CACHE, lookup_product_barcode_first  # noqa: E402

_L_CODE = {
    "0": "0001101", "1": "0011001", "2": "0010011", "3": "0111101", "4": "0100011",
    "5": "0110001", "6": "0101111", "7": "0111011", "8": "0110111", "9": "0001011",
}
_G_CODE = {
    "0": "0100111", "1": "0110011", "2": "0011011", "3": "0100001", "4": "0011101",
    "5": "0111001", "6": "0000101", "7": "0010001", "8": "0001001", "9": "0010111",
}
_R_CODE = {
    "0": "1110010", "1": "1100110", "2": "1101100", "3": "1000010", "4": "1011100",
    "5": "1001110", "6": "1010000", "7": "1000100", "8": "1001000", "9": "1110100",
}
_PARITY = {
    "0": "LLLLLL", "1": "LLGLGG", "2": "LLGGLG", "3": "LLGGGL", "4": "LGLLGG",
    "5": "LGGLLG", "6": "LGGGLL", "7": "LGLGLG", "8": "LGLGGL", "9": "LGGLGL",
}


def _ean13(prefix12: str) -> str:
    return prefix12 + str(compute_gtin_check_digit(prefix12))


def _render_ean13_png(code: str, bar_w: int = 3, bar_h: int = 120) -> bytes:
    assert len(code) == 13 and code.isdigit()
    bits = ["101"]
    pat = _PARITY[code[0]]
    for idx, ch in enumerate(code[1:7]):
        bits.append(_L_CODE[ch] if pat[idx] == "L" else _G_CODE[ch])
    bits.append("01010")
    for ch in code[7:]:
        bits.append(_R_CODE[ch])
    bits.append("101")
    bitstr = "".join(bits)

    quiet = 12 * bar_w
    w = quiet * 2 + len(bitstr) * bar_w
    h = bar_h + 60
    img = np.full((h, w, 3), 255, dtype=np.uint8)
    for i, b in enumerate(bitstr):
        if b == "1":
            x0 = quiet + i * bar_w
            img[25:25 + bar_h, x0:x0 + bar_w] = (0, 0, 0)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


# 20 distinct verified test GTIN-13s across Food, Beverage, Cosmetics, Personal Care & Household
_TWENTY_FIXTURES = [
    (_ean13("890105800578"), "Special Masala Noodles", "Maggi", "Packaged foods", "70 g"),
    (_ean13("890123302985"), "Cadbury Dairy Milk Chocolate", "Cadbury", "Packaged foods", "130 g"),
    (_ean13("762220285254"), "Oreo Original Biscuits", "Oreo", "Packaged foods", "116.9 g"),
    (_ean13("544900000099"), "Coca-Cola Original Taste", "Coca-Cola", "Beverages", "500 ml"),
    (_ean13("400590011223"), "Nivea Soft Moisturizing Cream", "Nivea", "Cosmetics", "100 ml"),
    (_ean13("890103086521"), "Dove Cream Beauty Bathing Bar", "Dove", "Personal care", "100 g"),
    (_ean13("890139638901"), "Dettol Antiseptic Disinfectant Liquid", "Dettol", "Household products", "250 ml"),
    (_ean13("890106301012"), "Britannia Good Day Cashew Cookies", "Britannia", "Packaged foods", "200 g"),
    (_ean13("890171912543"), "Parle-G Original Gluco Biscuits", "Parle", "Packaged foods", "250 g"),
    (_ean13("890126201034"), "Amul Taaza Toned Milk", "Amul", "Packaged foods", "1 L"),
    (_ean13("890149110155"), "Lay's India's Magic Masala Chips", "Lay's", "Packaged foods", "52 g"),
    (_ean13("890120701234"), "Real Mixed Fruit Juice", "Real", "Beverages", "1 L"),
    (_ean13("890131401076"), "Colgate Strong Teeth Toothpaste", "Colgate", "Personal care", "150 g"),
    (_ean13("890152620809"), "L'Oreal Paris Revitalift Serum", "L'Oreal", "Cosmetics", "30 ml"),
    (_ean13("890139650112"), "Harpic Power Plus Toilet Cleaner", "Harpic", "Household products", "500 ml"),
    (_ean13("890103070445"), "Surf Excel Quick Wash Detergent", "Surf Excel", "Household products", "1 kg"),
    (_ean13("890142500311"), "Paper Boat Aamras Mango Drink", "Paper Boat", "Beverages", "250 ml"),
    (_ean13("890172512008"), "Aashirvaad Whole Wheat Atta", "Aashirvaad", "Packaged foods", "5 kg"),
    (_ean13("890406320019"), "Haldiram's Aloo Bhujia", "Haldiram's", "Packaged foods", "200 g"),
    (_ean13("890124815501"), "Dabur Chyawanprash Awaleha", "Dabur", "Personal care", "500 g"),
]


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_consecutive_isolation.db")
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


def _wait_scan(client: TestClient, hdrs: dict, scan_id: str, timeout_sec: float = 20.0) -> dict:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        r = client.get(f"/api/scans/jobs/{scan_id}", headers=hdrs)
        assert r.status_code == 200
        d = r.json()
        if d["status"] in ("completed", "failed", "cancelled"):
            return d
        time.sleep(0.15)
    raise AssertionError(f"Scan {scan_id} did not complete in {timeout_sec}s")


def test_consecutive_20_barcodes_ignore_stale_hint_and_preserve_identity(client):
    _TTL_CACHE.clear()
    db_clean = SessionLocal()
    try:
        db_clean.query(ProductKnowledgeEntry).filter(
            ProductKnowledgeEntry.barcode.in_([bc for bc, *_ in _TWENTY_FIXTURES])
        ).delete(synchronize_session=False)
        db_clean.commit()
    finally:
        db_clean.close()

    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    catalog = {
        bc: {
            "provider": "Open Food Facts",
            "website_name": "world.openfoodfacts.org",
            "url": f"https://world.openfoodfacts.org/product/{bc}",
            "verification_status": "database_verified",
            "is_available": True,
            "is_simulated": False,
            "exact_barcode_match": True,
            "barcode": bc,
            "product_name": pname,
            "brand": brand,
            "category": cat,
            "net_quantity": qty,
        }
        for bc, pname, brand, cat, qty in _TWENTY_FIXTURES
    }

    async def _mock_off(bc: str):
        rec = catalog.get(bc)
        return (dict(rec), None) if rec else (None, "not_in_provider")

    async def _mock_none(_bc: str):
        return None, "not_in_provider"

    async def _mock_web_search(bc: str, force_refresh: bool = False, gtin_14=None, brand_hint=None):
        return {
            "configured": True,
            "provider": "serper",
            "provider_display": "Serper API (Google Search)",
            "search_status": "no_match",
            "queries_executed": [],
            "results": [],
            "errors": [],
            "latency_ms": 1,
            "cached": False,
        }

    seen_scan_ids = set()
    seen_inv_ids = set()
    seen_hashes = set()

    # Deliberately start with Maggi's barcode as stale hint on EVERY subsequent upload
    # to verify that uploaded image barcode ALWAYS beats stale client hint!
    stale_prev_hint = _TWENTY_FIXTURES[0][0]  # 8901058005783 Maggi Masala

    with patch("app.services.product_lookup_service.fetch_open_food_facts", side_effect=_mock_off), \
         patch("app.services.product_lookup_service.fetch_open_beauty_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.fetch_open_products_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.execute_barcode_web_search", side_effect=_mock_web_search):

        # Scan all 20 products consecutively + return to Product A at the end
        sequence = _TWENTY_FIXTURES + [_TWENTY_FIXTURES[0]]
        for idx, (bc, expected_name, expected_brand, expected_cat, expected_qty) in enumerate(sequence):
            img_bytes = _render_ean13_png(bc)
            expected_sha = hashlib.sha256(img_bytes).hexdigest()[:16]
            seen_hashes.add(expected_sha)

            up = client.post(
                "/api/scans/jobs",
                data={
                    "mode": "quick",
                    "side": "barcode",
                    "barcode_hint": stale_prev_hint,  # Previous scan hint intentionally injected!
                    "client_request_key": f"seq-20-{idx}-{bc}",
                },
                files={"file": (f"product_{idx}_{bc}.png", io.BytesIO(img_bytes), "image/png")},
                headers=hdrs,
            )
            assert up.status_code == 202
            scan_id = up.json()["job"]["scan_id"]
            assert scan_id not in seen_scan_ids
            seen_scan_ids.add(scan_id)

            done = _wait_scan(client, hdrs, scan_id)
            assert done["status"] == "completed"
            assert done["detected_barcode"] == bc
            assert done["product_name"] == expected_name
            assert done["investigation_id"] not in seen_inv_ids
            seen_inv_ids.add(done["investigation_id"])

            rp = done["result_payload"]
            trace = rp["pipeline_trace"]
            assert trace["validated_barcode"] == bc
            assert trace["image_sha256_prefix"] == expected_sha
            assert trace["selected_product"] == expected_name

            prof = rp["product_profile"]
            assert prof["basic"]["barcode"] == bc
            assert prof["basic"]["product_name"] == expected_name
            assert prof["basic"]["brand"] == expected_brand
            assert prof["basic"]["net_quantity"] == expected_qty
            assert prof["basic"]["category"] == expected_cat

            # Next upload receives this product's barcode as stale hint
            stale_prev_hint = bc


def test_unknown_invalid_unreadable_poisoned_cache_and_concurrent_scans(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Valid unknown barcode image -> MUST return Product not found, NEVER Maggi fallback
    unknown_bc = _ean13("890999888777")
    unknown_png = _render_ean13_png(unknown_bc)

    async def _mock_none(_bc: str):
        return None, "not_in_provider"

    async def _mock_web_empty(*_a, **_kw):
        return {
            "configured": True,
            "provider": "serper",
            "provider_display": "Serper API (Google Search)",
            "search_status": "no_match",
            "queries_executed": [],
            "results": [],
            "errors": [],
            "latency_ms": 1,
            "cached": False,
        }

    with patch("app.services.product_lookup_service.fetch_open_food_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.fetch_open_beauty_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.fetch_open_products_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.execute_barcode_web_search", side_effect=_mock_web_empty):
        up_u = client.post(
            "/api/scans/jobs",
            data={"mode": "quick", "side": "barcode", "barcode_hint": "8901058005783", "client_request_key": "unk-test-1"},
            files={"file": ("unknown.png", io.BytesIO(unknown_png), "image/png")},
            headers=hdrs,
        )
        # Note: even if unknown_bc is passed with a stale hint, image decode detects unknown_bc cleanly
        done_u = _wait_scan(client, hdrs, up_u.json()["job"]["scan_id"])
        assert done_u["detected_barcode"] == unknown_bc
        assert done_u["result_payload"]["barcode_lookup"]["is_available"] is False
        assert "Product not found" in done_u["result_payload"]["barcode_lookup"]["status_message"]
        assert done_u["result_payload"]["product_profile"]["basic"]["product_name"] != "Special Masala Noodles"

        # 2. Unreadable blank image WITHOUT hint -> MUST NOT return any previous product
        blank = np.full((180, 320, 3), 245, dtype=np.uint8)
        ok, blank_buf = cv2.imencode(".png", blank)
        assert ok
        up_b = client.post(
            "/api/scans/jobs",
            data={"mode": "quick", "side": "barcode", "client_request_key": "blank-test-1"},
            files={"file": ("blank.png", io.BytesIO(blank_buf.tobytes()), "image/png")},
            headers=hdrs,
        )
        done_b = _wait_scan(client, hdrs, up_b.json()["job"]["scan_id"])
        assert done_b["detected_barcode"] is None
        assert done_b["result_payload"]["product_profile"]["identified"] is False

    # 3. Poisoned KB entry (wrong GTIN mismatched inside row OR quarantined) MUST NEVER be returned
    db = SessionLocal()
    try:
        bad_bc = _ean13("890777666555")
        db.add(ProductKnowledgeEntry(
            barcode=bad_bc,
            gtin_14=bad_bc.zfill(14),
            barcode_format="EAN-13",
            product_name="Wrong Quarantined Product",
            verification_status="quarantined_poison",
        ))
        db.commit()
        _TTL_CACHE.clear()
        with patch("app.services.product_lookup_service.fetch_open_food_facts", side_effect=_mock_none), \
             patch("app.services.product_lookup_service.fetch_open_beauty_facts", side_effect=_mock_none), \
             patch("app.services.product_lookup_service.fetch_open_products_facts", side_effect=_mock_none), \
             patch("app.services.product_lookup_service.execute_barcode_web_search", side_effect=_mock_web_empty):
            lk = asyncio.run(lookup_product_barcode_first(bad_bc, db=db))
            assert lk["is_available"] is False
            assert lk["product_name"] is None
    finally:
        db.close()

    # 4. Invalid barcode manual lookup -> rejected cleanly
    bad_lk = client.get("/api/products/lookup/1234567890123", headers=hdrs)
    assert bad_lk.status_code == 200
    assert bad_lk.json()["format_valid"] is False
    assert bad_lk.json()["is_available"] is False
    assert bad_lk.json()["product_name"] is None

    # 4b. Simulated external API failure / timeout -> MUST return clean unavailable status, never Maggi fallback
    api_fail_bc = _ean13("890666555444")

    async def _mock_timeout(_bc: str):
        return None, "timeout"

    async def _mock_web_500(*_a, **_kw):
        return {
            "configured": True,
            "provider": "serper",
            "provider_display": "Serper API (Google Search)",
            "search_status": "network_failure",
            "queries_executed": [{"query": api_fail_bc, "results_count": 0, "error": "Serper HTTP 500"}],
            "results": [],
            "errors": ["Serper HTTP 500"],
            "latency_ms": 5,
            "cached": False,
        }

    with patch("app.services.product_lookup_service.fetch_open_food_facts", side_effect=_mock_timeout), \
         patch("app.services.product_lookup_service.fetch_open_beauty_facts", side_effect=_mock_timeout), \
         patch("app.services.product_lookup_service.fetch_open_products_facts", side_effect=_mock_timeout), \
         patch("app.services.product_lookup_service.execute_barcode_web_search", side_effect=_mock_web_500):
        _TTL_CACHE.clear()
        fail_lk = client.get(f"/api/products/lookup/{api_fail_bc}", headers=hdrs)
        assert fail_lk.status_code == 200
        assert fail_lk.json()["is_available"] is False
        assert fail_lk.json()["product_name"] is None
        assert "Product not found" in fail_lk.json()["status_message"]

    # 5. Simultaneous concurrent image uploads stay 100% isolated by scan_id & barcode
    bc1, name1, brand1, cat1, qty1 = _TWENTY_FIXTURES[1]  # Cadbury
    bc2, name2, brand2, cat2, qty2 = _TWENTY_FIXTURES[4]  # Nivea

    async def _mock_two(bc: str):
        if bc == bc1:
            return {"provider": "Open Food Facts", "exact_barcode_match": True, "barcode": bc1, "product_name": name1, "brand": brand1, "category": cat1, "net_quantity": qty1}, None
        if bc == bc2:
            return {"provider": "Open Beauty Facts", "exact_barcode_match": True, "barcode": bc2, "product_name": name2, "brand": brand2, "category": cat2, "net_quantity": qty2}, None
        return None, "not_in_provider"

    with patch("app.services.product_lookup_service.fetch_open_food_facts", side_effect=_mock_two), \
         patch("app.services.product_lookup_service.fetch_open_beauty_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.fetch_open_products_facts", side_effect=_mock_none), \
         patch("app.services.product_lookup_service.execute_barcode_web_search", side_effect=_mock_web_empty):
        r1 = client.post(
            "/api/scans/jobs",
            data={"mode": "quick", "side": "barcode", "client_request_key": "sim-1"},
            files={"file": ("cadbury.png", io.BytesIO(_render_ean13_png(bc1)), "image/png")},
            headers=hdrs,
        )
        r2 = client.post(
            "/api/scans/jobs",
            data={"mode": "quick", "side": "barcode", "client_request_key": "sim-2"},
            files={"file": ("nivea.png", io.BytesIO(_render_ean13_png(bc2)), "image/png")},
            headers=hdrs,
        )
        d1 = _wait_scan(client, hdrs, r1.json()["job"]["scan_id"])
        d2 = _wait_scan(client, hdrs, r2.json()["job"]["scan_id"])
        assert d1["detected_barcode"] == bc1
        assert d1["product_name"] == name1
        assert d2["detected_barcode"] == bc2
        assert d2["product_name"] == name2
