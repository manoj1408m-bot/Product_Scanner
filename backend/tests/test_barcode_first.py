import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_barcode_first.db"
os.environ["UPLOAD_DIR"] = "./test_storage_bf/uploads"
os.environ["REPORT_DIR"] = "./test_storage_bf/reports"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.gtin_validation_service import validate_and_normalize_gtin  # noqa: E402
from app.services.product_aggregation_service import aggregate_product_sources  # noqa: E402
from app.services.product_field_extraction_service import extract_structured_fields  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_barcode_first.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _token(client: TestClient, email: str = "manufacturer.demo@niyam360.in") -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": "Demo@1234"})
    assert r.status_code == 200
    return r.json()["access_token"]


def test_reject_numeric_ocr_noise_622202_85254():
    # Must NOT be treated as a valid GTIN
    v = validate_and_normalize_gtin("622202-85254")
    assert v["valid"] is False
    assert v["format"] == "INVALID_NUMERIC_OCR"

    # Must NOT be extracted as product_name from OCR text
    ocr_txt = "622202-85254\n1800-123-4567\n08/2026\nMRP: Rs. 20.00"
    fields = extract_structured_fields(ocr_txt)
    assert "product_name" not in fields


def test_upce_expansion_leading_zeros_and_gs1_parsing():
    # UPC-A 042100005264 <-> UPC-E 04252614 (check digit 4)
    upce_res = validate_and_normalize_gtin("04252614", format_hint="UPC-E")
    assert upce_res["valid"] is True
    assert upce_res["barcode"] == "042100005264"
    assert upce_res["gtin_14"] == "00042100005264"

    # Leading zero preservation on EAN-13
    # 001234567890 -> 0*3+9+8*3+7+6*3+5+4*3+3+2*3+1+0*3+0 = 0+9+24+7+18+5+12+3+6+1+0+0 = 85 -> check 5
    lz = validate_and_normalize_gtin("0012345678905")
    assert lz["valid"] is True
    assert lz["barcode"] == "0012345678905"
    assert lz["gtin_14"] == "00012345678905"

    # GS1 DataMatrix element string
    gs1 = validate_and_normalize_gtin("(01)08901058851236(10)LOT99A(17)270930")
    assert gs1["valid"] is True
    assert gs1["barcode"] == "8901058851236"
    assert gs1["gs1"]["batch_number"] == "LOT99A"
    assert gs1["gs1"]["expiry_date"] == "2027-09-30"


def test_real_indian_brands_live_search_and_lookup(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Query Open Food Facts dynamically for popular Indian brands (Britannia, Parle, Amul, Maggi/Nestle, Haldiram)
    matched_barcodes = []
    for brand_q in ["Britannia", "Parle", "Amul", "Maggi", "Haldiram"]:
        sr = client.get(f"/api/products/search?q={brand_q}", headers=hdrs)
        assert sr.status_code == 200
        matches = sr.json().get("matches", [])
        for m in matches:
            bc = m.get("barcode")
            if bc and str(bc).isdigit() and len(str(bc)) in (8, 12, 13):
                matched_barcodes.append((brand_q, str(bc)))
                break

    # Verify real barcode-first lookup on retrieved real Indian product barcodes (if network is available)
    if matched_barcodes:
        _, real_bc = matched_barcodes[0]
        lk = client.get(f"/api/products/lookup/{real_bc}", headers=hdrs)
        assert lk.status_code == 200
        data = lk.json()
        assert data["is_available"] is True
        assert data["is_simulated"] is False
        assert data["profile"]["identified"] is True
        assert data["profile"]["compliance_banner"] == "Product identified. Physical label compliance has not yet been verified."


def test_aggregation_conflict_detection():
    gtin_info = validate_and_normalize_gtin("8909998887773")
    rec1 = {"provider": "Open Food Facts", "product_name": "Classic Biscuit", "brand": "BrandA", "net_quantity": "200 g"}
    rec2 = {"provider": "NIYAM 360 Knowledge Base", "product_name": "Classic Biscuit", "brand": "BrandA", "net_quantity": "250 g"}
    agg = aggregate_product_sources("8909998887773", gtin_info, [rec1, rec2])
    assert any(c["field"] == "net_quantity" for c in agg["conflicts"])
    assert agg["field_provenance"]["net_quantity"]["status"] == "conflicting_information"


def test_knowledge_base_save_retrieve_and_csv_import(client):
    tok = _token(client, "manufacturer.demo@niyam360.in")
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Save a verified Indian commodity against a distinct unregistered valid EAN-13 (8908887776662)
    save_res = client.post(
        "/api/products/save",
        json={
            "barcode": "8908887776662",
            "product_name": "Arogya Herbal Toothpaste",
            "brand": "Arogya",
            "category": "Personal care",
            "net_quantity": "150 g",
            "reference_mrp": 95.0,
            "manufacturer_name": "Arogya Consumer Care Ltd.",
            "country_of_origin": "India",
            "batch_number": "AR2612",
            "manufacturing_date": "11/2026",
        },
        headers=hdrs,
    )
    assert save_res.status_code == 200
    assert save_res.json()["saved"] is True

    # Re-scanning the same barcode immediately retrieves it from Knowledge Base
    lk = client.get("/api/products/lookup/8908887776662", headers=hdrs)
    assert lk.status_code == 200
    assert lk.json()["is_available"] is True
    assert lk.json()["product_name"] == "Arogya Herbal Toothpaste"
    assert lk.json()["profile"]["pricing"]["reference_mrp"] == "₹95.00"

    # Sources & history endpoints
    src_res = client.get("/api/products/8908887776662/sources", headers=hdrs)
    assert src_res.status_code == 200
    assert src_res.json()["in_knowledge_base"] is True

    hist_res = client.get("/api/products/8908887776662/history", headers=hdrs)
    assert hist_res.status_code == 200
    assert len(hist_res.json()["batches"]) >= 1

    # CSV Manufacturer Catalog Import
    # 890111222333: 3*3+3+2*3+2+2*3+1+1*3+1+0*3+9+8 -> 9+3+6+2+6+1+3+1+0+9+0+8=48 -> check 2 -> 8901112223332? Let's compute exact:
    # digits: 8,9,0,1,1,1,2,2,2,3,3,3 (12 digits). From right: 3*3+3*1+3*3+2*1+2*3+2*1+1*3+1*1+1*3+0*1+9*3+8*1
    # = 9+3+9+2+6+2+3+1+3+0+27+8 = 73 -> check = 7 -> 8901112223337
    csv_bytes = b"barcode,product_name,brand,category,net_quantity,mrp,country_of_origin\n8901112223337,Swadeshi Masala Oats,Swadeshi,Packaged foods,400 g,140,India\n"
    imp_res = client.post(
        "/api/products/catalog/import",
        files={"file": ("catalog.csv", csv_bytes, "text/csv")},
        headers=hdrs,
    )
    assert imp_res.status_code == 200
    assert imp_res.json()["imported_count"] == 1
