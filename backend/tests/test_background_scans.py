import io
import os
from pathlib import Path
import time
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_bg_scans.db"
os.environ["UPLOAD_DIR"] = "./test_storage_bg/uploads"
os.environ["REPORT_DIR"] = "./test_storage_bg/reports"

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Notification, ScanJob  # noqa: E402
from app.services.scan_job_service import mark_interrupted_scan_jobs_on_startup  # noqa: E402


@pytest.fixture(scope="module")
def client():
    db_file = Path("test_bg_scans.db")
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


def _make_label_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (800, 480), (248, 250, 252))
    d = ImageDraw.Draw(img)
    y = 40
    for ln in lines:
        d.text((35, y), ln, fill=(15, 23, 42))
        y += 45
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_background_scan_lifecycle_dedup_multi_and_history(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    png_bytes = _make_label_png([
        "NutriGrain Digestive Biscuits",
        "Net Qty: 200 g",
        "MRP: Rs. 50.00",
        "Mfd: 09/2026",
        "Customer Care: 18001234567",
    ])

    # 1. Dispatch scan with client_request_key & verify non-duplicate protection
    req_key = "e2e-dedup-key-001"
    r1 = client.post(
        "/api/scans/jobs",
        data={"mode": "quick", "side": "front", "barcode_hint": "8901058851236", "client_request_key": req_key},
        files={"file": ("label1.png", io.BytesIO(png_bytes), "image/png")},
        headers=hdrs,
    )
    assert r1.status_code == 202
    assert r1.json()["duplicate_prevented"] is False
    scan_id_1 = r1.json()["job"]["scan_id"]

    # Re-sending identical client_request_key must NOT create a duplicate job
    r_dup = client.post(
        "/api/scans/jobs",
        data={"mode": "quick", "side": "front", "barcode_hint": "8901058851236", "client_request_key": req_key},
        files={"file": ("label1.png", io.BytesIO(png_bytes), "image/png")},
        headers=hdrs,
    )
    assert r_dup.status_code == 202
    assert r_dup.json()["duplicate_prevented"] is True
    assert r_dup.json()["job"]["scan_id"] == scan_id_1

    # 2. Launch a second concurrent scan job with distinct client_request_key
    r2 = client.post(
        "/api/scans/jobs",
        data={"mode": "quick", "side": "back", "barcode_hint": "8901491101837", "client_request_key": "e2e-second-002"},
        files={"file": ("label2.png", io.BytesIO(png_bytes), "image/png")},
        headers=hdrs,
    )
    assert r2.status_code == 202
    scan_id_2 = r2.json()["job"]["scan_id"]
    assert scan_id_2 != scan_id_1

    # 3. Cancel scan_id_2 explicitly and confirm cancelled state
    r_cancel = client.post(f"/api/scans/jobs/{scan_id_2}/cancel", headers=hdrs)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "cancelled"

    # 4. Poll scan_id_1 until completed independently on backend
    deadline = time.time() + 45
    detail = None
    while time.time() < deadline:
        g = client.get(f"/api/scans/jobs/{scan_id_1}", headers=hdrs)
        assert g.status_code == 200
        detail = g.json()
        if detail["status"] in ("completed", "failed"):
            break
        time.sleep(0.4)

    assert detail is not None
    assert detail["status"] == "completed", f"Unexpected job status: {detail}"
    assert detail["progress_pct"] == 100
    assert detail["current_stage"] == "completed"
    assert detail["investigation_id"] is not None
    assert detail["result_payload"]["product_profile"]["identified"] is True
    assert detail["result_payload"]["compliance_preview"]["declaration_coverage"] >= 0

    # Verify history & notification persisted cleanly in DB
    hist = client.get("/api/investigations", headers=hdrs)
    assert hist.status_code == 200
    inv_list = hist.json() if isinstance(hist.json(), list) else hist.json().get("investigations", [])
    assert any(i["id"] == detail["investigation_id"] for i in inv_list)

    db = SessionLocal()
    try:
        notifs = db.query(Notification).filter(Notification.title.like("Scan Completed:%")).all()
        assert len(notifs) >= 1
    finally:
        db.close()


def test_failed_scan_and_interrupted_startup_recovery(client):
    tok = _token(client)
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Upload PNG magic-byte header followed by corrupt garbage so cv2.imread fails gracefully
    corrupt_png = b"\x89PNG\r\n\x1a\nCORRUPT_BODY_DATA"
    r_bad = client.post(
        "/api/scans/jobs",
        data={"mode": "quick", "side": "front", "client_request_key": "corrupt-003"},
        files={"file": ("broken.png", io.BytesIO(corrupt_png), "image/png")},
        headers=hdrs,
    )
    assert r_bad.status_code == 202
    bad_id = r_bad.json()["job"]["scan_id"]

    deadline = time.time() + 15
    bad_detail = None
    while time.time() < deadline:
        g = client.get(f"/api/scans/jobs/{bad_id}", headers=hdrs)
        bad_detail = g.json()
        if bad_detail["status"] in ("failed", "completed"):
            break
        time.sleep(0.25)

    assert bad_detail is not None
    assert bad_detail["status"] == "failed"
    assert bad_detail["error_message"]

    # 2. Simulate orphaned interrupted scan job on server restart recovery
    db = SessionLocal()
    try:
        j = ScanJob(
            scan_id="SCAN-ORPHAN99",
            user_id=bad_detail["user_id"],
            status="processing",
            current_stage="ocr_extraction",
            current_stage_label="OCR text extraction",
            progress_pct=56,
            original_image_path="./test_storage_bg/uploads/none.png",
            original_image_url="/api/files/uploads/none.png",
        )
        db.add(j)
        db.commit()
        cleaned = mark_interrupted_scan_jobs_on_startup(db)
        assert cleaned >= 1
        db.refresh(j)
        assert j.status == "failed"
        assert "restarted" in (j.error_message or "").lower()
    finally:
        db.close()
