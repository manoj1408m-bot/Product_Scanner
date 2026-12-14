import asyncio
import os
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_gov_compliance.db"
os.environ["UPLOAD_DIR"] = "./test_storage_gc/uploads"
os.environ["REPORT_DIR"] = "./test_storage_gc/reports"

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    ExtractedDeclaration,
    Investigation,
    LegalRule,
    ProductClassification,
    RegulatorySourceDocument,
    User,
)
from app.services.official_verification_service import (  # noqa: E402
    validate_bis_crs_format,
    validate_fssai_format,
)
from app.services.quantity_service import (  # noqa: E402
    compute_mpe_tolerance_grams_ml,
    verify_physical_quantity,
)
from app.services.reg_monitor_service import (  # noqa: E402
    check_official_regulation_sources,
    review_regulation_alert,
    rollback_rule_to_version,
)
from app.services.rule_engine import evaluate_compliance  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_gov_compliance.db")
    if db_file.exists():
        db_file.unlink()
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if db_file.exists():
        db_file.unlink()


def _login(client: TestClient, email: str = "inspector.demo@niyam360.in") -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": "Demo@1234"})
    assert r.status_code == 200
    return r.json()["access_token"]


def test_source_documents_sha256_and_rule_audit_metadata(client):
    res = client.get("/api/regulations/sources")
    assert res.status_code == 200
    docs = {d["doc_code"]: d for d in res.json()}
    assert "DOC-LM-PC-2011" in docs
    assert "DOC-LM-PC-2021-2023-USP" in docs
    assert "DOC-FSSAI-LBL-2020" in docs
    assert "DOC-CDSCO-COSM-2020" in docs
    assert "DOC-BIS-CRS-IT" in docs
    assert len(docs["DOC-LM-PC-2011"]["sha256_hash"]) == 64

    rules_res = client.get("/api/rules")
    assert rules_res.status_code == 200
    by_code = {r["rule_code"]: r for r in rules_res.json()}

    usp = by_code["LM-PC-2011-R6-1EA"]
    assert "Rule 6(11)" in usp["clause_reference"]
    assert usp["government_authority"] == "Department of Consumer Affairs"
    assert usp["human_review_status"] == "approved"
    assert len(usp["versions"]) >= 2
    assert usp["versions"][-1]["effective_date"] == "2024-01-01"

    draft = by_code["DRAFT-QR-TRACE-UNVERIFIED"]
    assert draft["human_review_status"] == "quarantined"
    assert draft["verification_status"] == "unverified"


def test_category_isolation_positive_negative_and_uncertain_classification(client):
    db = SessionLocal()
    try:
        # 1. Correctly labelled packaged food with complete declarations (including allergens & FSSAI lic)
        good_food = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={
                "product_name": "Multigrain Biscuits",
                "manufacturer_name": "Acme Bakery Pvt Ltd",
                "manufacturer_address": "Plot 12, MIDC, Pune 411019",
                "net_quantity": "200 g",
                "unit_of_measurement": "g",
                "manufacturing_date": "09/2026",
                "mrp": "₹50.00 Incl. of all taxes",
                "unit_sale_price": "₹0.25 per g",
                "consumer_care_number": "1800112233",
                "ingredients": "Whole Wheat Flour, Milk Solids, Sugar",
                "allergens": "Contains Wheat, Milk",
                "nutritional_info": "Energy 450 kcal per 100g, Protein 8g, Carbs 65g, Fat 16g",
                "veg_non_veg": "Vegetarian",
                "expiry_date": "09/2027",
                "batch_number": "B2609",
                "license_number": "10012011000123",
            },
            captured_sides=["front", "back"],
        )
        f_map = {f["rule_code"]: f for f in good_food["findings"]}
        assert f_map["LM-PC-2011-R6-1E"]["status_display"] == "Pass"
        assert f_map["FSSAI-2020-FOOD-LBL"]["status_display"] == "Pass"
        assert f_map["FSSAI-2020-NUTR"]["status_display"] == "Pass"
        assert f_map["FSSAI-2020-ALLERGEN"]["status_display"] == "Pass"
        # Font height still requires calibrated physical measurement
        assert f_map["LM-PC-2011-R7-FONT"]["status_display"] == "Measurement Required"
        assert f_map["COSM-2020-R34"]["status_display"] == "Not Applicable"
        assert f_map["BIS-CRS-IS13252"]["status_display"] == "Not Applicable"

        # 2. Negative checks: invalid MRP ('0'), invalid unit ('ounces'), missing mandatory address
        bad_food = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={
                "product_name": "Snack Mix",
                "manufacturer_name": "Sample Foods",
                "net_quantity": "10",
                "unit_of_measurement": "ounces",
                "mrp": "₹0",
            },
            captured_sides=["front", "back"],
        )
        bf_map = {f["rule_code"]: f for f in bad_food["findings"]}
        assert bf_map["LM-PC-2011-R6-1A"]["status"] == "potential_violation"
        assert bf_map["LM-PC-2011-R6-1C"]["status"] == "potential_violation"
        assert bf_map["LM-PC-2011-R6-1E"]["status"] == "manual_review_required"

        # 3. Cosmetics MUST NOT trigger FSSAI food/nutrition rules or BIS electronics
        cosm = evaluate_compliance(
            db=db,
            category="Cosmetics",
            declarations={"product_name": "Botanical Moisturizer", "net_quantity": "50 ml", "unit_of_measurement": "ml"},
            captured_sides=["front", "back"],
        )
        c_map = {f["rule_code"]: f for f in cosm["findings"]}
        assert c_map["FSSAI-2020-FOOD-LBL"]["status"] == "not_applicable"
        assert c_map["FSSAI-2020-NUTR"]["status"] == "not_applicable"
        assert c_map["COSM-2020-R34"]["status"] == "potential_violation"

        # 4. BIS CRS applies ONLY to notified electronics (USB Adapter vs passive plastic stand)
        passive_elec = evaluate_compliance(
            db=db,
            category="Electronic accessories",
            declarations={"product_name": "Aluminum Desk Phone Stand"},
            captured_sides=["front", "back"],
        )
        pe_map = {f["rule_code"]: f for f in passive_elec["findings"]}
        assert pe_map["BIS-CRS-IS13252"]["status"] == "not_applicable"

        adapter_elec = evaluate_compliance(
            db=db,
            category="Electronic accessories",
            declarations={"product_name": "20W USB-C Power Adapter"},
            captured_sides=["front", "back"],
        )
        ae_map = {f["rule_code"]: f for f in adapter_elec["findings"]}
        assert ae_map["BIS-CRS-IS13252"]["status"] == "potential_violation"

        # 5. Uncertain / Unclassified category never enforces food/cosmetics/BIS and never unconditionally passes
        unc = evaluate_compliance(
            db=db,
            category="Unclassified",
            declarations={"product_name": "Mystery Box"},
            classification_confidence=0.35,
            captured_sides=["front", "back"],
        )
        assert unc["classification_uncertain"] is True
        assert unc["overall_status"] != "passed_evaluated_checks"
        u_map = {f["rule_code"]: f for f in unc["findings"]}
        assert u_map["FSSAI-2020-FOOD-LBL"]["status"] == "not_applicable"

        # 6. Forensic MRP over-stickering check under Rule 18
        tamper = evaluate_compliance(
            db=db,
            category="Packaged foods",
            declarations={"product_name": "Tea Pack", "mrp": "₹120"},
            forensic_indicators=[{"indicator_type": "overlapping_sticker", "description": "Edge rectangle over MRP", "confidence": 0.85}],
            captured_sides=["front", "back"],
        )
        t_map = {f["rule_code"]: f for f in tamper["findings"]}
        assert t_map["LM-PC-2011-R18"]["status_display"] == "Human Review Required"
    finally:
        db.close()


def test_regulatory_time_machine_historical_transition_and_future_dates(client):
    db = SessionLocal()
    try:
        base_decls = {
            "product_name": "Imported Chocolate",
            "net_quantity": "150 g",
            "unit_of_measurement": "g",
            "mrp": "₹250",
            "manufacturing_date": "01/2017",
            "manufacturer_name": "ChocoCo",
            "manufacturer_address": "Zurich / Mumbai Importer",
            "consumer_care_number": "18001234567",
            "ingredients": "Cocoa, Sugar",
            "nutritional_info": "Energy 530 kcal",
            "veg_non_veg": "Vegetarian",
            "expiry_date": "01/2018",
            "batch_number": "CH17",
            "license_number": "10012011000123",
        }
        # Pre-2018: Country of Origin Rule 6(10) & USP Rule 6(11) both Not Applicable
        r_2017 = evaluate_compliance(db, "Packaged foods", base_decls, is_imported=True, rule_version_date="2017-06-01", captured_sides=["front", "back"])
        m_2017 = {f["rule_code"]: f for f in r_2017["findings"]}
        assert m_2017["LM-PC-2011-R6-10"]["status"] == "not_applicable"
        assert m_2017["LM-PC-2011-R6-1EA"]["status"] == "not_applicable"
        assert m_2017["FSSAI-2020-NUTR"]["rule_version"] == "2011.1"

        # 2023 Transition window: Rule 6(11) evaluates v2022.1; FSSAI is v2020.1; Rule 6(10) enforces Country of Origin
        r_2023 = evaluate_compliance(db, "Packaged foods", base_decls, is_imported=True, rule_version_date="2023-06-01", captured_sides=["front", "back"])
        m_2023 = {f["rule_code"]: f for f in r_2023["findings"]}
        assert m_2023["LM-PC-2011-R6-10"]["status"] == "potential_violation"
        assert m_2023["LM-PC-2011-R6-1EA"]["rule_version"] == "2022.1"
        assert m_2023["FSSAI-2020-NUTR"]["rule_version"] == "2020.1"

        # 2025: G.S.R. 722(E) USP v2024.1 enforced; Future 2099 rule remains Not Applicable
        r_2025 = evaluate_compliance(db, "Packaged foods", base_decls, is_imported=True, rule_version_date="2025-06-01", captured_sides=["front", "back"])
        m_2025 = {f["rule_code"]: f for f in r_2025["findings"]}
        assert m_2025["LM-PC-2011-R6-1EA"]["rule_version"] == "2024.1"
        assert m_2025["LM-PC-FUTURE-2099"]["status"] == "not_applicable"
    finally:
        db.close()


def test_first_schedule_mpe_boundary_tiers():
    # Legal Metrology (Packaged Commodities) Rules, 2011 First Schedule exact tier boundaries
    expected_boundaries = [
        (50.0, 4.5),
        (50.1, 4.5),
        (100.0, 4.5),
        (100.1, round(100.1 * 0.045, 3)),
        (200.0, 9.0),
        (200.1, 9.0),
        (300.0, 9.0),
        (300.1, 9.003),
        (500.0, 15.0),
        (500.1, 15.0),
        (1000.0, 15.0),
        (1000.1, 15.002),
        (10000.0, 150.0),
        (10000.1, 150.0),
        (15000.0, 150.0),
        (20000.0, 200.0),
    ]
    for qty, exp_mpe in expected_boundaries:
        assert compute_mpe_tolerance_grams_ml(qty) == exp_mpe

    # At exact MPE limit: 500 g declared, 485 g actual -> shortage 15.0 g <= 15.0 -> Within Tolerance
    res_exact = verify_physical_quantity(500, "g", measured_net_weight=485, measurement_uncertainty=0.0)
    assert res_exact["evaluation_status"] == "Within Tolerance"
    # Just past MPE limit: 500 g declared, 484.9 g actual -> shortage 15.1 g > 15.0 -> Outside Tolerance
    res_over = verify_physical_quantity(500, "g", measured_net_weight=484.9, measurement_uncertainty=0.0)
    assert res_over["evaluation_status"] == "Outside Tolerance"


def test_official_portal_verification_monitor_and_pdf_report(client):
    assert validate_fssai_format("10012011000123")["valid_format"] is True
    assert validate_fssai_format("9991201")["valid_format"] is False
    assert validate_bis_crs_format("R-41012345")["valid_format"] is True

    tok = _login(client, "inspector.demo@niyam360.in")
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Official licence status distinguishes detected_unverified from verified
    lic_res = client.get("/api/verification/official-license/1", headers=hdrs)
    assert lic_res.status_code == 200
    checks = lic_res.json()["checks"]
    assert any(c["authority"] == "FSSAI" and c["verification_status"] == "detected_unverified" for c in checks)

    # Record portal verification manually
    post_lic = client.post(
        "/api/verification/official-license",
        json={
            "investigation_id": 1,
            "authority": "FSSAI",
            "detected_number": "10012011000123",
            "verification_status": "manually_verified_portal",
            "evidence_notes": "Confirmed Active FBO on foscos.fssai.gov.in",
        },
        headers=hdrs,
    )
    assert post_lic.status_code == 200
    assert post_lic.json()["checks"][0]["verification_status"] == "manually_verified_portal"

    # Generate PDF report after portal check
    rep = client.post(
        "/api/reports/generate",
        json={"investigation_id": 1, "report_type": "preliminary_automated"},
        headers=hdrs,
    )
    assert rep.status_code == 200
    assert len(rep.json()["sha256_checksum"]) == 64

    # Regulation update monitor dry run + human review + rule rollback
    db = SessionLocal()
    try:
        mon = asyncio.run(
            check_official_regulation_sources(
                db,
                dry_run_override_html={
                    "DOC-LM-PC-2011": "<html><title>DoCA Gazette Update 2026</title><body>Updated Legal Metrology notice</body></html>",
                    "DOC-LM-PC-2017": "",
                    "DOC-LM-PC-2021-2023-USP": "",
                    "DOC-FSSAI-LBL-2020": "",
                    "DOC-CDSCO-COSM-2020": "",
                    "DOC-BIS-CRS-IT": "",
                    "DOC-DRUGS-1945": "",
                },
            )
        )
        assert mon["new_alerts_count"] >= 1
        alert_id = mon["new_alerts"][0]["alert_id"]
        adm = db.query(User).filter(User.email == "admin.demo@niyam360.in").first()
        rev = review_regulation_alert(db, alert_id, adm.id, "approved", "Verified official gazette notice")
        assert rev.review_status == "approved"

        # Rollback USP rule to historical v2022.1 and restore to v2024.1
        usp_rule = db.query(LegalRule).filter(LegalRule.rule_code == "LM-PC-2011-R6-1EA").first()
        rb = rollback_rule_to_version(db, usp_rule.id, "2022.1", adm.id)
        v_map = {v.version: v.status_label for v in rb.versions}
        assert v_map["2022.1"] == "effective"
        assert v_map["2024.1"] == "superseded"
        rollback_rule_to_version(db, usp_rule.id, "2024.1", adm.id)
    finally:
        db.close()
