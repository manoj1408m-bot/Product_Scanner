import os
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_quantity_dynamic.db"
os.environ["UPLOAD_DIR"] = "./test_storage_qd/uploads"
os.environ["REPORT_DIR"] = "./test_storage_qd/reports"

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    BarcodeLookupResult,
    ExtractedDeclaration,
    Investigation,
    Product,
    QuantityMeasurement,
    User,
)


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_quantity_dynamic.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _token(client: TestClient, email: str = "inspector.demo@niyam360.in") -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": "Demo@1234"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _seed_three_investigations(db, user_id: int, is_demo: bool = True):
    p_a = Product(barcode="3017620422003", name="Nutella Hazelnut Spread", brand="Ferrero", category="Packaged foods")
    p_b = Product(barcode="8901491105002", name="Cold Pressed Juice", brand="NaturalCo", category="Beverages")
    p_c = Product(barcode="8901725120083", name="Whole Wheat Atta Pack", brand="GrainCo", category="Packaged foods")
    db.add_all([p_a, p_b, p_c])
    db.flush()

    inv_a = Investigation(
        investigation_code="INV-QTY-A",
        user_id=user_id,
        product_id=p_a.id,
        title="Nutella 400 g Inspection",
        barcode="3017620422003",
        is_demo=is_demo,
    )
    inv_b = Investigation(
        investigation_code="INV-QTY-B",
        user_id=user_id,
        product_id=p_b.id,
        title="Juice 500 ml Inspection",
        barcode="8901491105002",
        is_demo=is_demo,
    )
    inv_c = Investigation(
        investigation_code="INV-QTY-C",
        user_id=user_id,
        product_id=p_c.id,
        title="Atta 1.5 kg Inspection",
        barcode="8901725120083",
        is_demo=is_demo,
    )
    db.add_all([inv_a, inv_b, inv_c])
    db.flush()

    # Inv A: verified physical packaging declaration (400 g)
    db.add(
        ExtractedDeclaration(
            investigation_id=inv_a.id,
            field_key="net_quantity",
            field_label="Net Quantity",
            extracted_value="400 g",
            confidence=0.96,
            source_side="front",
        )
    )
    # Inv B: online barcode reference ONLY (500 ml) + NO physical measurements yet
    db.add(
        BarcodeLookupResult(
            investigation_id=inv_b.id,
            barcode="8901491105002",
            barcode_format="EAN-13",
            source_name="Open Food Facts",
            is_available=True,
            product_name="Cold Pressed Juice",
            brand="NaturalCo",
            quantity="500 ml",
            raw_payload={"profile": {"identity_conflict": False, "basic": {"net_quantity": "500 ml"}}},
        )
    )
    # Inv C: verified physical declaration (1.5 kg) + prior saved outside-tolerance measurement
    db.add(
        ExtractedDeclaration(
            investigation_id=inv_c.id,
            field_key="net_quantity",
            field_label="Net Quantity",
            extracted_value="1.5 kg",
            confidence=0.94,
            source_side="front",
        )
    )
    db.add(
        QuantityMeasurement(
            investigation_id=inv_c.id,
            product_identifier="8901725120083",
            declared_net_quantity=1.5,
            declaration_source="Physical packaging declaration (OCR / verified label)",
            measurement_unit="kg",
            measured_gross_weight=1.55,
            packaging_tare_weight=0.10,
            measured_net_weight=1.45,
            absolute_difference=-50.0,
            quantity_shortage=50.0,
            percentage_difference=-3.33,
            applicable_tolerance=22.5,
            is_within_tolerance=False,
            evaluation_status="Outside Tolerance",
            applicable_rule="Legal Metrology (Packaged Commodities) Rules, 2011 — First Schedule (Maximum Permissible Error)",
            measurement_evidence="Gross 1.55 kg - Tare 0.10 kg = 1.45 kg",
            evaluation_payload={"base_unit": "g", "declared_base_value": 1500.0, "measured_base_value": 1450.0, "shortage_percentage": 3.33},
            instrument_details="Heavy Platform Scale #HP-09",
            measurement_uncertainty=0.5,
            disclaimer="Preliminary check",
        )
    )
    db.commit()
    return inv_a.id, inv_b.id, inv_c.id


def test_dynamic_investigation_switching_and_persistence(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "inspector.demo@niyam360.in").first()
        inv_a_id, inv_b_id, inv_c_id = _seed_three_investigations(db, user.id, is_demo=True)
    finally:
        db.close()

    # Step 1: Product A (400 g, no saved measurements yet)
    ra = client.get(f"/api/quantity/investigation/{inv_a_id}", headers=hdrs)
    assert ra.status_code == 200
    da = ra.json()
    assert da["product"]["declared_net_quantity"] == 400.0
    assert da["product"]["declared_unit"] == "g"
    assert da["product"]["is_verified_declaration"] is True
    assert da["has_measurement"] is False
    assert da["measurement_status"] == "Measurement Required"
    assert da["latest_measurement"] is None

    # Save physical measurement on Product A (Gross 425 g - Tare 27 g = 398 g -> Shortage 2 g <= 12 g MPE)
    save_a = client.post(
        "/api/quantity/verify",
        json={
            "investigation_id": inv_a_id,
            "declared_net_quantity": 400,
            "measurement_unit": "g",
            "measured_gross_weight": 425,
            "packaging_tare_weight": 27,
            "instrument_details": "Mettler Lab Balance #ML-02",
            "measurement_uncertainty": 0.2,
        },
        headers=hdrs,
    )
    assert save_a.status_code == 200
    sa = save_a.json()
    assert sa["actual_net_quantity"] == 398.0
    assert sa["quantity_shortage"] == 2.0
    assert sa["shortage_percentage"] == 0.5
    assert sa["applicable_tolerance"] == 12.0
    assert sa["evaluation_status"] == "Within Tolerance"
    assert sa["is_within_tolerance"] is True

    # Step 2: Switch to Product B (500 ml unverified online reference, NO measurements yet -> stays empty!)
    rb = client.get(f"/api/quantity/investigation/{inv_b_id}", headers=hdrs)
    assert rb.status_code == 200
    db_json = rb.json()
    assert db_json["product"]["declared_net_quantity"] == 500.0
    assert db_json["product"]["declared_unit"] == "ml"
    assert db_json["product"]["is_verified_declaration"] is False
    assert "Unverified online reference" in db_json["product"]["declaration_source"]
    assert db_json["has_measurement"] is False
    assert db_json["latest_measurement"] is None

    # Step 3: Switch to Product C (1.5 kg, loads its own independent saved measurement & instrument)
    rc = client.get(f"/api/quantity/investigation/{inv_c_id}", headers=hdrs)
    assert rc.status_code == 200
    dc = rc.json()
    assert dc["product"]["declared_net_quantity"] == 1.5
    assert dc["product"]["declared_unit"] == "kg"
    assert dc["has_measurement"] is True
    assert dc["measurement_status"] == "Outside Tolerance"
    assert dc["latest_measurement"]["instrument_details"] == "Heavy Platform Scale #HP-09"
    assert dc["latest_measurement"]["measured_gross_weight"] == 1.55
    assert dc["latest_measurement"]["packaging_tare_weight"] == 0.10

    # Step 4: Return to Product A -> restores Product A's own saved values (never B or C)
    ra2 = client.get(f"/api/quantity/investigation/{inv_a_id}", headers=hdrs)
    assert ra2.status_code == 200
    da2 = ra2.json()
    assert da2["has_measurement"] is True
    assert da2["measurement_status"] == "Within Tolerance"
    assert da2["latest_measurement"]["instrument_details"] == "Mettler Lab Balance #ML-02"
    assert da2["latest_measurement"]["measured_gross_weight"] == 425.0
    assert da2["latest_measurement"]["packaging_tare_weight"] == 27.0


def test_liquid_volume_density_isolation_and_standalone_independence(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Gravimetric mass entered for a liquid (500 ml) WITHOUT density must NOT compare g vs ml directly
    no_dens = client.post(
        "/api/quantity/verify",
        json={
            "investigation_id": None,
            "declared_net_quantity": 500,
            "measurement_unit": "ml",
            "measurement_basis": "gravimetric",
            "measured_gross_weight": 540,
            "packaging_tare_weight": 35,
            "instrument_details": "Kitchen Scale",
        },
        headers=hdrs,
    )
    assert no_dens.status_code == 200
    assert no_dens.json()["evaluation_status"] == "Needs Verification"
    assert no_dens.json()["is_within_tolerance"] is None
    assert no_dens.json()["actual_net_quantity"] is None

    # 2. Gravimetric mass WITH documented density (1.03 g/ml) -> 515 g / 1.03 = 500 ml -> Within Tolerance
    with_dens = client.post(
        "/api/quantity/verify",
        json={
            "investigation_id": None,
            "declared_net_quantity": 500,
            "measurement_unit": "ml",
            "measurement_basis": "gravimetric",
            "volume_density_g_per_ml": 1.03,
            "measured_gross_weight": 550,
            "packaging_tare_weight": 35,
            "instrument_details": "Calibrated Scale + Hydrometer",
            "measurement_uncertainty": 0.5,
        },
        headers=hdrs,
    )
    assert with_dens.status_code == 200
    wd = with_dens.json()
    assert wd["density_conversion_applied"] is True
    assert wd["actual_net_quantity"] == 500.0
    assert wd["evaluation_status"] == "Within Tolerance"

    # Standalone history must remain independent (investigation_id is None)
    hist = client.get("/api/quantity/standalone/history", headers=hdrs)
    assert hist.status_code == 200
    assert len(hist.json()) >= 2
    assert all(row["investigation_id"] is None for row in hist.json())


def test_quantity_input_validation_rejects_invalid_and_contradictory_inputs(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    bad_payloads = [
        # Zero declared quantity
        {"declared_net_quantity": 0, "measurement_unit": "g", "measured_net_weight": 10},
        # Negative weight
        {"declared_net_quantity": 100, "measurement_unit": "g", "measured_net_weight": -5},
        # Tare exceeds gross
        {"declared_net_quantity": 100, "measurement_unit": "g", "measured_gross_weight": 90, "packaging_tare_weight": 95},
        # Invalid unit
        {"declared_net_quantity": 100, "measurement_unit": "bushels", "measured_net_weight": 100},
        # Negative uncertainty
        {"declared_net_quantity": 100, "measurement_unit": "g", "measured_net_weight": 100, "measurement_uncertainty": -0.2},
        # Contradictory direct net and gross-tare
        {
            "declared_net_quantity": 100,
            "measurement_unit": "g",
            "measured_gross_weight": 110,
            "packaging_tare_weight": 10,
            "measured_net_weight": 90,
            "measurement_uncertainty": 0.5,
        },
        # Insufficient measurements (gross only without tare)
        {"declared_net_quantity": 100, "measurement_unit": "g", "measured_gross_weight": 110},
    ]

    for p in bad_payloads:
        r = client.post("/api/quantity/verify", json=p, headers=hdrs)
        assert r.status_code == 400, f"Expected 400 for payload {p}, got {r.status_code}: {r.text}"

    # Non-existent investigation returns 404
    r404 = client.post(
        "/api/quantity/verify",
        json={"investigation_id": 999999, "declared_net_quantity": 100, "measurement_unit": "g", "measured_net_weight": 100},
        headers=hdrs,
    )
    assert r404.status_code == 404
