import io
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter

# Ensure isolated test DB
os.environ["DATABASE_URL"] = "sqlite:///./test_niyam360.db"
os.environ["UPLOAD_DIR"] = "./test_storage/uploads"
os.environ["REPORT_DIR"] = "./test_storage/reports"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.barcode_service import validate_barcode_format  # noqa: E402
from app.services.image_quality import evaluate_image_quality  # noqa: E402
from app.services.ocr_pipeline import extract_structured_fields  # noqa: E402
from app.services.quantity_service import verify_physical_quantity  # noqa: E402
from app.security import redact_receipt_pii  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_niyam360.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _get_token(client: TestClient, email: str, password: str = "Demo@1234") -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def _make_label_png_bytes(lines: list[str], blur: bool = False) -> bytes:
    img = Image.new("RGB", (800, 500), (255, 255, 255))
    d = ImageDraw.Draw(img)
    y = 40
    for ln in lines:
        d.text((30, y), ln, fill=(10, 10, 10))
        y += 40
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(radius=6.0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_health_and_demo_scenarios(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"

    demos = client.get("/api/demo/scenarios")
    assert demos.status_code == 200
    assert len(demos.json()["scenarios"]) == 3


def test_barcode_validation_and_unknown_product(client):
    assert validate_barcode_format("8901058851236")["valid"] is True
    assert validate_barcode_format("8901058851230")["valid"] is False
    assert validate_barcode_format("123")["valid"] is False

    tok = _get_token(client, "consumer.demo@niyam360.in")
    res = client.post(
        "/api/barcode/lookup",
        json={"barcode": "8901058851236"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    assert res.json()["is_simulated"] is True
    assert res.json()["is_available"] is True

    invalid_res = client.post(
        "/api/barcode/lookup",
        json={"barcode": "12345"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert invalid_res.status_code == 200
    assert invalid_res.json()["format_valid"] is False


def test_role_based_authorization_enforced(client):
    consumer_tok = _get_token(client, "consumer.demo@niyam360.in")
    inspector_tok = _get_token(client, "inspector.demo@niyam360.in")

    # Consumer cannot submit inspector review decision
    res = client.post(
        "/api/compliance/review",
        json={"investigation_id": 2, "decision": "confirmed_violation", "rationale": "Test"},
        headers={"Authorization": f"Bearer {consumer_tok}"},
    )
    assert res.status_code == 403

    # Consumer cannot access admin user list
    res_adm = client.get("/api/admin/users", headers={"Authorization": f"Bearer {consumer_tok}"})
    assert res_adm.status_code == 403

    # Inspector can review
    res_ok = client.post(
        "/api/compliance/review",
        json={"investigation_id": 2, "decision": "needs_more_evidence", "rationale": "Request clearer rear label"},
        headers={"Authorization": f"Bearer {inspector_tok}"},
    )
    assert res_ok.status_code == 200


def test_invalid_file_upload_and_ssrf_protection(client):
    tok = _get_token(client, "consumer.demo@niyam360.in")
    inv_res = client.post(
        "/api/investigations",
        json={"title": "Security Test Product", "package_shape": "box"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    inv_id = inv_res.json()["id"]

    # Reject non-image disguised as jpg
    bad_upload = client.post(
        f"/api/investigations/{inv_id}/images",
        data={"side": "front"},
        files={"file": ("evil.jpg", b"not-a-real-jpeg-file", "image/jpeg")},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert bad_upload.status_code == 400

    # SSRF block on localhost / private IPs
    ssrf_res = client.post(
        "/api/verification/listing",
        json={"investigation_id": inv_id, "listing_url": "http://127.0.0.1:8000/api/health"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert ssrf_res.status_code == 400


def test_receipt_pii_redaction():
    raw = "Retailer Mart\nCard: 4532 1234 5678 9010\nUPI: user123@okaxis\nPhone: 9876543210\nTotal: Rs. 60.00"
    redacted, fields = redact_receipt_pii(raw)
    assert "4532" not in redacted
    assert "user123@okaxis" not in redacted
    assert "9876543210" not in redacted
    assert "card_number" in fields


def test_blurred_image_and_unreadable_never_confirmed_violation(client, tmp_path):
    tok = _get_token(client, "inspector.demo@niyam360.in")
    blur_bytes = _make_label_png_bytes(["Blurry MRP 50"], blur=True)
    p = tmp_path / "blur.png"
    p.write_bytes(blur_bytes)
    qm = evaluate_image_quality(str(p))
    assert qm["is_readable"] is False

    # Rule engine with unreadable fields must classify as unreadable_information, never confirmed violation
    eval_res = client.post(
        "/api/compliance/evaluate",
        json={
            "category": "Packaged foods",
            "declarations": {},
            "captured_sides": ["front", "back"],
            "unreadable_fields": ["mrp", "net_quantity"],
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert eval_res.status_code == 200
    statuses = {f["rule_code"]: f["status"] for f in eval_res.json()["findings"]}
    assert statuses["LM-PC-2011-R6-1E"] == "unreadable_information"
    assert statuses["LM-PC-2011-R6-1C"] == "unreadable_information"


def test_exemptions_and_rule_version_time_machine(client):
    tok = _get_token(client, "manufacturer.demo@niyam360.in")

    # Small pack <=10g exempt from USP (LM-PC-2011-R6-1EA) and Mfd Date (LM-PC-2011-R6-1D)
    res_small = client.post(
        "/api/compliance/evaluate",
        json={
            "category": "Packaged foods",
            "declarations": {"product_name": "Mini Candy", "mrp": "₹5", "net_quantity": "8 g", "unit_of_measurement": "g", "manufacturer_name": "SweetCo", "manufacturer_address": "Delhi 110001", "consumer_care_number": "1800111222", "ingredients": "Sugar", "expiry_date": "12/2026", "batch_number": "B1"},
            "net_quantity_grams_or_ml": 8.0,
            "captured_sides": ["front", "back"],
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res_small.status_code == 200
    st = {f["rule_code"]: f["status"] for f in res_small.json()["findings"]}
    assert st["LM-PC-2011-R6-1EA"] == "not_applicable"
    assert st["LM-PC-2011-R6-1D"] == "not_applicable"

    # Historical date 2019-01-01 before Unit Sale Price amendment (effective 2022-10-01)
    res_hist = client.post(
        "/api/compliance/evaluate",
        json={
            "category": "Packaged foods",
            "declarations": {"product_name": "Biscuits", "mrp": "₹40", "net_quantity": "200 g", "unit_of_measurement": "g"},
            "rule_version_date": "2019-01-01",
            "captured_sides": ["front", "back"],
        },
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res_hist.status_code == 200
    st_hist = {f["rule_code"]: f["status"] for f in res_hist.json()["findings"]}
    assert st_hist["LM-PC-2011-R6-1EA"] == "not_applicable"


def test_multilingual_field_extraction_hindi_english():
    sample = "अधिकतम खुदरा मूल्य: ₹75.00\nशुद्ध मात्रा: 250 g\nMfd: 09/2026\nCustomer Care: 18001234567"
    fields = extract_structured_fields(sample)
    assert fields["mrp"]["value"] == "₹75.00"
    assert fields["net_quantity"]["value"] == "250 g"
    assert fields["manufacturing_date"]["value"] == "09/2026"
    assert "18001234567" in fields["consumer_care_number"]["value"]


def test_quantity_verification_and_pdf_report_e2e(client):
    q_ok = verify_physical_quantity(declared_net_quantity=200, measurement_unit="g", measured_net_weight=196)
    assert q_ok["is_within_tolerance"] is True

    q_fail = verify_physical_quantity(declared_net_quantity=200, measurement_unit="g", measured_net_weight=180)
    assert q_fail["is_within_tolerance"] is False

    tok = _get_token(client, "inspector.demo@niyam360.in")
    # End-to-end investigation + PDF generation + verification
    rep_res = client.post(
        "/api/reports/generate",
        json={"investigation_id": 1, "report_type": "inspector_reviewed"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert rep_res.status_code == 200
    rep_data = rep_res.json()
    assert len(rep_data["sha256_checksum"]) == 64

    dl = client.get(rep_data["download_url"], headers={"Authorization": f"Bearer {tok}"})
    assert dl.status_code == 200
    assert dl.content[:4] == b"%PDF"

    ver = client.get(f"/api/reports/verify/{rep_data['verification_token']}")
    assert ver.status_code == 200
    assert ver.json()["verified"] is True


def test_stress_test_pipeline_endpoint(client):
    tok = _get_token(client, "inspector.demo@niyam360.in")
    res = client.post(
        "/api/stress-tests/run",
        json={"mutations": ["missing_mrp", "incorrect_unit_formatting"]},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "LM-PC-2011-R6-1E" in data["ground_truth"]["expected_violations"]
    assert "LM-PC-2011-R6-1C" in data["ground_truth"]["expected_violations"]
