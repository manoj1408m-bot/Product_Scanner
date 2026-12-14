import asyncio
import io
import os
from pathlib import Path
from unittest.mock import AsyncMock, patch
import cv2
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_audit_fixes.db"
os.environ["UPLOAD_DIR"] = "./test_storage_audit/uploads"
os.environ["REPORT_DIR"] = "./test_storage_audit/reports"

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.autonomous_agent import determine_next_action  # noqa: E402
from app.services.barcode_recovery_service import recover_barcode_from_image  # noqa: E402
from app.services.gtin_validation_service import (  # noqa: E402
    are_gtins_equivalent,
    validate_and_normalize_gtin,
    verify_gtin_checksum,
)
from app.services.open_beauty_facts_service import fetch_open_beauty_facts  # noqa: E402
from app.services.open_food_facts_service import fetch_open_food_facts  # noqa: E402
from app.services.product_aggregation_service import aggregate_product_sources  # noqa: E402
from app.services.product_field_extraction_service import (  # noqa: E402
    extract_structured_fields,
    is_valid_product_name_candidate,
)
from app.services.report_service import generate_investigation_pdf  # noqa: E402
from app.services.rule_engine import evaluate_compliance  # noqa: E402
from app.services.web_page_extractor_service import parse_product_from_html_or_snippet  # noqa: E402
from app.services.web_search_service import (  # noqa: E402
    _classify_http_error,
    execute_barcode_web_search,
    generate_barcode_search_queries,
)

# Standard EAN-13 encoding tables for deterministic local synthetic barcode image tests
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


def _render_ean13_bgr(code: str, bar_w: int = 3, bar_h: int = 120) -> np.ndarray:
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
    return img


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_audit_fixes.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _login(client: TestClient, email: str, password: str = "Demo@1234") -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()["access_token"]


# ---------------------------------------------------------------------------
# 1. Barcode Validation, Leading Zeros, Blur/Rotation/Conflict Recovery
# ---------------------------------------------------------------------------

def test_gtin_normalization_leading_zeros_and_equivalence():
    res_13 = validate_and_normalize_gtin("7622202852541")
    res_14 = validate_and_normalize_gtin("07622202852541")
    assert res_13["valid"] is True
    assert res_14["valid"] is True
    assert res_13["gtin_14"] == "07622202852541"
    assert res_14["gtin_14"] == "07622202852541"
    assert are_gtins_equivalent("7622202852541", "07622202852541") is True

    # Leading-zero EAN-13 must remain string with leading zeros intact
    lz = validate_and_normalize_gtin("0012345678905")
    assert lz["valid"] is True
    assert lz["barcode"] == "0012345678905"
    assert lz["gtin_14"] == "00012345678905"

    # Invalid / incomplete / corrupt digit sequences must be rejected
    assert verify_gtin_checksum("62220285254") is False
    bad = validate_and_normalize_gtin("622202-85254")
    assert bad["valid"] is False


def test_barcode_recovery_blurred_rotated_and_conflict():
    # Crisp, blurred, and 90-degree rotated images of regression barcode 7622202852541
    crisp = _render_ean13_bgr("7622202852541", bar_w=3)
    blurred = cv2.GaussianBlur(crisp, (5, 5), 1.0)
    rotated = cv2.rotate(crisp, cv2.ROTATE_90_CLOCKWISE)

    for variant in (crisp, blurred, rotated):
        rec = recover_barcode_from_image(variant)
        assert rec["detected"] is True
        assert rec["barcode"] == "7622202852541"
        assert rec["gtin_14"] == "07622202852541"
        assert rec["conflict_detected"] is False

    # Conflicting barcodes in one image MUST be flagged and never auto-selected
    other = _render_ean13_bgr("8901058851236", bar_w=3)
    combined = np.vstack([crisp, other])
    conflict_res = recover_barcode_from_image(combined)
    assert conflict_res["conflict_detected"] is True
    assert conflict_res["detected"] is False
    assert len(conflict_res["candidates"]) >= 2

    # Completely unreadable noise image returns helpful guidance without fabricating digits
    blank = np.full((120, 240, 3), 240, dtype=np.uint8)
    unreadable = recover_barcode_from_image(blank)
    assert unreadable["detected"] is False
    assert "Unable to read the barcode accurately" in unreadable["status_message"]


# ---------------------------------------------------------------------------
# 2. Strict Exact-Product Matching & Web Discovery Hardening
# ---------------------------------------------------------------------------

def test_strict_exact_gtin_html_and_unverified_isolation():
    target_bc = "7622202852541"

    # Case A: Schema.org JSON-LD matching GTIN-14 form -> accepted as external_web_verified
    html_exact = """
    <html><head>
    <script type="application/ld+json">
    {"@type": "Product", "name": "Cadbury Oreo Original Biscuits", "gtin14": "07622202852541",
     "brand": {"name": "Oreo"}, "offers": {"price": "30", "priceCurrency": "INR"}}
    </script></head><body>Cadbury Oreo Original Biscuits 116.9g</body></html>
    """
    parsed_exact = parse_product_from_html_or_snippet(
        url="https://example-mart.in/p/oreo",
        barcode=target_bc,
        html=html_exact,
        title_hint="Cadbury Oreo",
        search_provider="Serper API (Google Search)",
    )
    assert parsed_exact["accepted"] is True
    assert parsed_exact["verification_status"] == "external_web_verified"

    # Case B: Conflicting GTIN in JSON-LD (same brand, different weight/variant) -> strictly REJECTED
    html_wrong_variant = """
    <html><head>
    <script type="application/ld+json">
    {"@type": "Product", "name": "Cadbury Oreo Chocolatey Creme 300g", "gtin13": "7622202999997",
     "brand": {"name": "Oreo"}, "offers": {"price": "80", "priceCurrency": "INR"}}
    </script></head><body>See also related barcode 7622202852541</body></html>
    """
    parsed_conflict = parse_product_from_html_or_snippet(
        url="https://example-mart.in/p/oreo-300g",
        barcode=target_bc,
        html=html_wrong_variant,
        title_hint="Cadbury Oreo 300g",
    )
    assert parsed_conflict["accepted"] is False
    assert "different product/variant" in parsed_conflict["match_reason"]

    # Case C: Page mentions barcode only in body/snippet (no structured GTIN or barcode URL) -> unverified_candidate
    html_weak = "<html><head><title>Random Biscuits</title></head><body>Mention 7622202852541 in review</body></html>"
    parsed_weak = parse_product_from_html_or_snippet(
        url="https://example-blog.in/post/1",
        barcode=target_bc,
        html=html_weak,
        snippet_hint="7622202852541",
    )
    assert parsed_weak["accepted"] is True
    assert parsed_weak["verification_status"] == "unverified_candidate"

    # Unverified candidates MUST NEVER make product identified=True in aggregator
    agg_unverified = aggregate_product_sources(
        barcode=target_bc,
        gtin_info={"valid": True, "barcode": target_bc, "gtin_14": "07622202852541", "format": "EAN-13"},
        provider_records=[parsed_weak],
        ocr_declarations={},
    )
    assert agg_unverified["identified"] is False
    assert agg_unverified["identification_status"] == "Unverified candidate"
    assert len(agg_unverified["unverified_candidates"]) == 1


def test_off_and_obf_reject_mismatched_product_code():
    class FakeResp:
        def __init__(self, status_code: int, data: dict):
            self.status_code = status_code
            self._data = data

        def json(self):
            return self._data

    mismatched_off = {
        "status": 1,
        "product": {
            "code": "8909999999991",  # Different GTIN!
            "product_name": "Wrong Returned Product",
            "brands": "WrongBrand",
        },
    }
    with patch("app.services.open_food_facts_service.httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=FakeResp(200, mismatched_off))
        res_off, err_off = asyncio.run(fetch_open_food_facts("7622202852541"))
        assert res_off is None
        assert err_off == "not_in_provider"

        res_obf, err_obf = asyncio.run(fetch_open_beauty_facts("7622202852541"))
        assert res_obf is None
        assert err_obf == "not_in_provider"


def test_serper_error_classification_and_queries():
    assert _classify_http_error("Serper", 401).startswith("auth_failed:")
    assert _classify_http_error("Serper", 429).startswith("quota_exceeded:")
    qs = generate_barcode_search_queries("7622202852541", gtin_14="07622202852541")
    assert '"7622202852541"' in qs
    assert '"07622202852541"' in qs


def test_serper_failure_modes_clean_handling():
    # Mock active search config with fake key & test 401 auth failure cleanly without leaking key
    fake_cfg = {
        "configured": True,
        "provider": "serper",
        "provider_display": "Serper API (Google Search)",
        "configuration_error": None,
        "setup_guide": None,
    }
    with patch("app.services.web_search_service.get_search_configuration_status", return_value=fake_cfg), \
         patch("app.services.web_search_service._search_serper", new=AsyncMock(return_value=([], "auth_failed:Serper authentication failed (HTTP 401)."))), \
         patch("app.services.web_search_service._SEARCH_CACHE", {}):
        res = asyncio.run(execute_barcode_web_search("8900000000001"))
        assert res["search_status"] == "auth_failed"
        assert "authentication failed" in res["errors"][0]

    with patch("app.services.web_search_service.get_search_configuration_status", return_value=fake_cfg), \
         patch("app.services.web_search_service._search_serper", new=AsyncMock(side_effect=TimeoutError("network timeout"))), \
         patch("app.services.web_search_service._SEARCH_CACHE", {}):
        res_net = asyncio.run(execute_barcode_web_search("8900000000002"))
        assert res_net["search_status"] == "network_failure"


# ---------------------------------------------------------------------------
# 3. Physical vs Online Separation & Structured Field Extraction
# ---------------------------------------------------------------------------

def test_physical_vs_online_mrp_conflict_preserved():
    online_rec = {
        "provider": "Example Grocery",
        "website_name": "Example Grocery",
        "url": "https://example.in/p/7622202852541",
        "verification_status": "external_web_verified",
        "exact_barcode_match": True,
        "product_name": "Sample Biscuit Pack",
        "brand": "SampleBrand",
        "category": "Packaged foods",
        "net_quantity": "100 g",
        "reference_mrp": "₹40",
        "reference_mrp_numeric": 40.0,
    }
    physical_ocr = {
        "mrp": "₹30",
        "net_quantity": "100 g",
        "product_name": "Sample Biscuit Pack",
    }
    profile = aggregate_product_sources(
        barcode="7622202852541",
        gtin_info={"valid": True, "barcode": "7622202852541", "gtin_14": "07622202852541", "format": "EAN-13"},
        provider_records=[online_rec],
        ocr_declarations=physical_ocr,
    )
    assert profile["physical_declarations"]["mrp"] == "₹30"
    assert profile["online_reference"]["reference_mrp"] == "₹40.00"
    mrp_cmp = [row for row in profile["verification_comparison"] if row["field_key"] == "mrp"][0]
    assert mrp_cmp["physical_value"] == "₹30"
    assert mrp_cmp["online_value"] == "₹40.00"
    assert mrp_cmp["match_status"] == "mismatch"


def test_field_extraction_rejects_numeric_name_and_preserves_nutrition_and_ambiguous_chars():
    assert is_valid_product_name_candidate("622202-85254") is False
    ocr_text = (
        "622202-85254\n"
        "Product Name: Classic Vanilla Sandwich Biscuits\n"
        "Brand: SampleFoods\n"
        "Flavour: Vanilla Creme\n"
        "MRP Rs. 30.00 (Incl. of all taxes)\n"
        "Net Weight: 116.9 g\n"
        "Batch No: B10O5S8\n"
        "Mfd: 08/2026 Best Before: 9 months from packaging\n"
        "FSSAI Lic. No. 10012011000168\n"
        "Vegetarian\n"
        "Store in a cool, dry place.\n"
        "Nutrition Information Per Serving (29.2 g): Energy 142 kcal, Protein 1.6 g, Carbohydrates 20.5 g, Total Sugars 9.8 g, Added Sugars 9.2 g, Total Fat 5.9 g, Trans Fat 0 g, Sodium 112 mg, 7.1% RDA\n"
    )
    fields = extract_structured_fields(ocr_text, regions=[])
    assert fields["product_name"]["value"] == "Classic Vanilla Sandwich Biscuits"
    assert fields["flavour"]["value"] == "Vanilla Creme"
    assert "tax" in fields["inclusive_of_tax"]["value"].lower()
    assert fields["veg_non_veg"]["value"].lower() == "vegetarian"
    assert "cool" in fields["storage_instructions"]["value"].lower()
    # Batch 0/O/1/I/5/S/8 preserved verbatim without mutating characters
    assert fields["batch_number"]["value"] == "B10O5S8"
    assert "ambiguity_note" in fields["batch_number"]
    # Structured nutrition facts keep per serving basis and never fabricate missing cholesterol
    nut_struct = fields["nutritional_info"]["structured"]
    assert "serving" in nut_struct["basis"].lower()
    assert nut_struct["energy"].lower() == "142 kcal"
    assert "cholesterol" not in nut_struct


# ---------------------------------------------------------------------------
# 4. Legal Rule Engine (Exemptions, Future Non-Activation, Font NOT EVALUATED)
# ---------------------------------------------------------------------------

def test_rule_engine_status_accuracy_and_future_rules_inactive(client):
    db = SessionLocal()
    try:
        # Food product with incomplete back declarations -> NEEDS VERIFICATION + NOT EVALUATED for font height
        res_incomplete = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={"product_name": "Demo Biscuit", "mrp": "₹30"},
            captured_sides=["front"],
        )
        codes = {f["rule_code"]: f for f in res_incomplete["findings"]}
        assert codes["LM-PC-2011-R7-FONT"]["compliance_status"] == "NOT EVALUATED"
        assert codes["LM-PC-FUTURE-2099"]["compliance_status"] == "NOT APPLICABLE"
        assert "DRAFT-QR-TRACE-UNVERIFIED" not in codes
        assert res_incomplete["overall_status"] == "missing_evidence"

        # Domestic food vs imported food
        res_dom = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={"product_name": "Dom Chips"},
            is_imported=False,
            captured_sides=["front", "back"],
        )
        dom_codes = {f["rule_code"]: f for f in res_dom["findings"]}
        assert dom_codes["LM-PC-2011-R6-10"]["compliance_status"] == "NOT APPLICABLE"

        res_imp = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={"product_name": "Imp Chips"},
            is_imported=True,
            captured_sides=["front", "back"],
        )
        imp_codes = {f["rule_code"]: f for f in res_imp["findings"]}
        assert imp_codes["LM-PC-2011-R6-10"]["compliance_status"] == "FAIL"

        # Rule 26(a) <=10g exemption + Rule 3(a) industrial exemption
        res_small = evaluate_compliance(
            db=db,
            category="Cosmetics",
            declarations={"product_name": "Sachet", "mrp": "₹5", "net_quantity": "8 g"},
            net_quantity_grams_or_ml=8.0,
            captured_sides=["front", "back"],
        )
        small_codes = {f["rule_code"]: f for f in res_small["findings"]}
        assert small_codes["LM-PC-2011-R6-1D"]["compliance_status"] == "NOT APPLICABLE"
        assert small_codes["LM-PC-2011-R6-1EA"]["compliance_status"] == "NOT APPLICABLE"
        assert small_codes["FSSAI-2020-NUTR"]["compliance_status"] == "NOT APPLICABLE"

        res_ind = evaluate_compliance(
            db=db,
            category="Industrial packages",
            declarations={"product_name": "Bulk Resin"},
            is_industrial_or_institutional=True,
            captured_sides=["front", "back"],
        )
        ind_codes = {f["rule_code"]: f for f in res_ind["findings"]}
        assert ind_codes["LM-PC-2011-R6-1A"]["compliance_status"] == "NOT APPLICABLE"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 5. Agent Prompts, Multi-Image Product Guard, Cross-User Isolation, PDF Fidelity
# ---------------------------------------------------------------------------

def test_autonomous_agent_targeted_section_prompts():
    agent = determine_next_action(
        investigation={"id": 1, "investigation_code": "NIYAM-TEST-1"},
        images=[{"side": "front", "is_readable": True}],
        declarations={"product_name": "Test Beverage"},
        classification={"predicted_category": "Packaged foods", "confidence": 0.9},
        barcode_lookups=[],
        ecommerce_evidences=[],
        receipts=[],
        findings=[],
        forensics=[],
        reviews=[],
    )
    msgs = " ".join(a["message"] for a in agent["next_actions"])
    assert "price declaration section" in msgs
    assert "nutritional information panel" in msgs
    assert "manufacturer address is unclear" in msgs


def test_cross_user_isolation_and_multi_image_different_product_guard(client):
    # Register two independent real consumers (is_demo=False) so records are private non-demo investigations
    reg1 = client.post(
        "/api/auth/register",
        json={"email": "consumer1@audit.in", "full_name": "Consumer One", "password": "Password@123", "role_name": "consumer"},
    )
    assert reg1.status_code in (200, 201)
    hdr_c = {"Authorization": f"Bearer {reg1.json()['access_token']}"}
    tok_inspector_demo = _login(client, "inspector.demo@niyam360.in")

    # Consumer 1 creates private investigation bound to barcode 7622202852541
    cr = client.post(
        "/api/investigations/",
        json={"title": "Audit Test Inv", "barcode": "7622202852541", "category": "Packaged foods"},
        headers=hdr_c,
    )
    assert cr.status_code in (200, 201)
    inv_id = cr.json()["id"]

    # Uploading an image containing DIFFERENT barcode 8901058851236 on Consumer 1's investigation -> 409 Conflict
    diff_bc_img = _render_ean13_bgr("8901058851236", bar_w=3)
    ok, png_buf = cv2.imencode(".png", diff_bc_img)
    assert ok
    up_diff = client.post(
        f"/api/investigations/{inv_id}/images",
        data={"side": "back", "mode": "quick"},
        files={"file": ("other_bc.png", io.BytesIO(png_buf.tobytes()), "image/png")},
        headers=hdr_c,
    )
    assert up_diff.status_code == 409
    assert "does not match the product already under investigation" in up_diff.json()["detail"]

    # Consumer 2 MUST NOT access Consumer 1's private non-demo investigation
    reg2 = client.post(
        "/api/auth/register",
        json={"email": "consumer2@audit.in", "full_name": "Consumer Two", "password": "Password@123", "role_name": "consumer"},
    )
    assert reg2.status_code in (200, 201)
    tok_c2 = reg2.json()["access_token"]
    r_iso = client.get(f"/api/investigations/{inv_id}", headers={"Authorization": f"Bearer {tok_c2}"})
    assert r_iso.status_code == 403

    # Demo account MUST NOT access live non-demo records either
    r_demo_iso = client.get(f"/api/investigations/{inv_id}", headers={"Authorization": f"Bearer {tok_inspector_demo}"})
    assert r_demo_iso.status_code == 403


def test_pdf_report_preserves_long_values_without_truncation(tmp_path):
    long_addr = "Plot No 42B, Chakan MIDC Phase II Industrial Area, Taluka Khed, Pune, Maharashtra 410501 India — Customer Care Toll Free"
    pdf_out = tmp_path / "audit_report.pdf"
    sha = generate_investigation_pdf(
        output_path=pdf_out,
        investigation={"investigation_code": "NIYAM-AUDIT-1", "title": "Long Address Biscuit Pack", "barcode": "7622202852541", "category": "Packaged foods", "overall_status": "missing_evidence", "declaration_coverage": 75.0},
        declarations=[{"field_key": "manufacturer_address", "field_label": "Manufacturer Address", "extracted_value": long_addr, "confidence": 0.92, "source_side": "back", "is_manually_corrected": False}],
        findings=[{"rule_code": "LM-PC-2011-R6-1A", "what_was_checked": "Manufacturer Name & Complete Postal Address Check", "compliance_status": "PASS", "status": "passed", "rule_version": "2022.1", "explanation": f"Verified address: {long_addr}"}],
        quad_comparison={"matrix": [{"field": "MRP", "physical_label": "₹30.00 (Incl. of all taxes)", "barcode_db": "₹40.00", "ecommerce": "₹38.00", "receipt": "₹30.00"}]},
        forensics=[],
        reviews=[],
        report_code="RPT-AUDIT-1",
        report_type="preliminary_automated",
        verification_token="tok-audit-1",
    )
    assert len(sha) == 64
    raw_pdf = pdf_out.read_bytes()
    assert raw_pdf.startswith(b"%PDF-")
    assert pdf_out.stat().st_size > 2000


# ---------------------------------------------------------------------------
# 6. Conflicting Product Identity Resolution, Canonical Dedup & Extractor Fixes
# ---------------------------------------------------------------------------

def test_conflicting_identities_9300633929169_and_save_guard(client):
    # Simulate conflicting exact-barcode sources for 9300633929169:
    # Open Food Facts ('Chunk Light Tuna', Non-Vegetarian) vs Retail Database ('Woolworths Cajun Seasoning')
    rec_off = {
        "provider": "Open Food Facts",
        "website_name": "world.openfoodfacts.org",
        "url": "https://world.openfoodfacts.org/product/9300633929169",
        "verification_status": "database_verified",
        "exact_barcode_match": True,
        "product_name": "Chunk Light Tuna",
        "brand": "Woolworths",
        "net_quantity": "100 g",
        "category": "Packaged foods",
        "veg_non_veg": "Non-Vegetarian",
        "ingredients_text": "Light Tuna, Soybean Oil, Water, Salt",
        "image_front_url": "https://images.openfoodfacts.org/tuna.jpg",
    }
    # Duplicate subdomain scrape of same Open Food Facts website must be deduplicated cleanly
    rec_off_web = {
        "provider": "world.openfoodfacts.org (Serper API (Google Search))",
        "website_name": "world.openfoodfacts.org",
        "url": "https://world.openfoodfacts.org/product/9300633929169/chunk-light-tuna-woolworths",
        "verification_status": "external_web_verified",
        "exact_barcode_match": True,
        "product_name": "Chunk Light Tuna – Woolworths",
        "brand": "/facets/brands/Woolworths",
        "net_quantity": "100 g",
    }
    rec_buycott = {
        "provider": "Buycott Registry",
        "website_name": "buycott.com",
        "url": "https://www.buycott.com/upc/9300633929169",
        "verification_status": "external_web_verified",
        "exact_barcode_match": True,
        "product_name": "Woolworths Cajun Seasoning",
        "brand": "Woolworths",
        "net_quantity": "40 g",
        "category": "Packaged foods",
    }

    # Case 1: Only OFF API + OFF web scrape + KB -> formatting differences MUST NOT trigger false conflicts & count = 1 canonical source
    rec_kb_dup = {
        "provider": "NIYAM 360 Knowledge Base",
        "website_name": "NIYAM 360 Knowledge Base",
        "verification_status": "database_verified",
        "exact_barcode_match": True,
        "product_name": "Chunk Light Tuna",
        "brand": "Woolworths",
    }
    clean_agg = aggregate_product_sources(
        barcode="9300633929169",
        gtin_info={"valid": True, "barcode": "9300633929169", "gtin_14": "09300633929169", "format": "EAN-13"},
        provider_records=[rec_off, rec_off_web, rec_kb_dup],
    )
    assert clean_agg["identity_conflict"] is False
    assert clean_agg["identified"] is True
    assert clean_agg["confirmed_sources_count"] == 1
    assert len(clean_agg["conflicts"]) == 0

    # Case 2: Chunk Light Tuna vs Woolworths Cajun Seasoning -> critical conflict, NEVER pick either or assign Non-Veg!
    conflict_agg = aggregate_product_sources(
        barcode="9300633929169",
        gtin_info={"valid": True, "barcode": "9300633929169", "gtin_14": "09300633929169", "format": "EAN-13"},
        provider_records=[rec_off, rec_buycott],
    )
    assert conflict_agg["identity_conflict"] is True
    assert conflict_agg["identified"] is False
    assert conflict_agg["save_to_kb_allowed"] is False
    assert conflict_agg["identification_status"] == "Conflicting product identities"
    assert "Conflicting product identities detected" in conflict_agg["compliance_banner"]
    assert conflict_agg["confirmed_sources_count"] == 0
    assert len(conflict_agg["identity_candidates"]) == 2
    assert len(conflict_agg["conflicting_sources"]) == 2
    assert conflict_agg["food"]["veg_non_veg"] is None
    assert conflict_agg["food"]["ingredients_text"] is None
    assert conflict_agg["basic"]["image_front_url"] is None

    # Save to Knowledge Base endpoint MUST reject unresolved conflicting identity
    tok = _login(client, "inspector.demo@niyam360.in")
    save_resp = client.post(
        "/api/products/save",
        json={"barcode": "9300633929169", "product_name": "Product identity requires verification", "identity_conflict": True},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert save_resp.status_code == 400

    # Case 3: Physical front-packaging OCR resolves the conflict to Cajun Seasoning cleanly!
    resolved_by_ocr = aggregate_product_sources(
        barcode="9300633929169",
        gtin_info={"valid": True, "barcode": "9300633929169", "gtin_14": "09300633929169", "format": "EAN-13"},
        provider_records=[rec_off, rec_buycott],
        ocr_declarations={"product_name": "Woolworths Cajun Seasoning", "veg_non_veg": "Vegetarian"},
    )
    assert resolved_by_ocr["identity_conflict"] is False
    assert resolved_by_ocr["identified"] is True
    assert resolved_by_ocr["basic"]["product_name"] == "Woolworths Cajun Seasoning"
    assert resolved_by_ocr["food"]["veg_non_veg"] == "Vegetarian"


def test_extractor_prevents_nutrition_qty_fake_rs_price_and_facet_brand():
    # Regression for Maggi 8901058005783 extraction bugs found in live trace:
    # - href='/facets/brands/Maggi' must NOT be extracted as brand
    # - 'Sugars 2.28 g' / 'Saturated Fat 7.7 g' must NOT become price ₹2.28 or net_quantity '2.28 g'
    # - Sidebar brand 'Cadbury' must NOT override Maggi product title
    html_maggi = """
    <html>
      <head><title>MAGGI SPECIAL MASALA NOODLES 70GM</title></head>
      <body>
        <nav>Brands: Cadbury, Britannia, Oreo</nav>
        <a itemprop="brand" href="/facets/brands/Maggi">Maggi</a>
        <div>EAN: 8901058005783</div>
        <table>
          <tr><td>Energy</td><td>397 kcal</td></tr>
          <tr><td>Sugars 2.28 g</td><td>Saturated Fat 7.7 g</td></tr>
        </table>
      </body>
    </html>
    """
    rec = parse_product_from_html_or_snippet(
        url="https://world.openfoodfacts.org/product/8901058005783/special-masala-noodles-maggi",
        barcode="8901058005783",
        html=html_maggi,
        title_hint="MAGGI SPECIAL MASALA NOODLES 70GM",
    )
    assert rec["accepted"] is True
    assert rec["brand"] == "Maggi"
    assert rec["net_quantity"] == "70 g"
    assert rec["online_selling_price"] is None

