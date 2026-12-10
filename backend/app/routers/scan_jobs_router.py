from typing import Optional
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ScanJob, User
from app.security import get_current_user, validate_image_bytes
from app.services.scan_job_service import (
    cancel_scan_job_for_user,
    create_and_dispatch_scan_job,
    serialize_scan_job,
)

router = APIRouter(tags=["Background Scan Jobs"])


@router.post("/api/scans/jobs", status_code=202)
async def create_scan_job_endpoint(
    mode: str = Form("smart"),
    language: str = Form("en"),
    barcode_hint: str = Form(""),
    category_hint: str = Form(""),
    side: str = Form("front"),
    client_request_key: str = Form(""),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    content = await file.read()
    ext = validate_image_bytes(content, file.filename or "scan.jpg", file.content_type or "")
    fname = f"bg_{uuid.uuid4().hex[:10]}{ext}"
    save_path = settings.upload_path / fname
    save_path.write_bytes(content)

    return create_and_dispatch_scan_job(
        db=db,
        user=current_user,
        file_path=str(save_path),
        file_url=f"/api/files/uploads/{fname}",
        original_filename=file.filename or fname,
        mode=mode,
        language=language,
        side=side,
        barcode_hint=barcode_hint,
        category_hint=category_hint,
        client_request_key=client_request_key or None,
    )


@router.get("/api/scans/jobs")
def list_scan_jobs_endpoint(
    active_only: bool = False,
    limit: int = 25,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ScanJob).filter(ScanJob.user_id == current_user.id)
    if active_only:
        q = q.filter(ScanJob.status.in_(("queued", "processing")))
    jobs = q.order_by(ScanJob.id.desc()).limit(min(max(1, limit), 100)).all()
    active_count = sum(1 for j in jobs if j.status in ("queued", "processing"))
    return {
        "active_count": active_count,
        "jobs": [serialize_scan_job(j, include_result=False) for j in jobs],
    }


@router.get("/api/scans/jobs/{scan_id}")
def get_scan_job_endpoint(
    scan_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Scan job not found.")
    role_name = current_user.role.name if current_user.role else "consumer"
    if job.user_id != current_user.id and role_name != "admin":
        raise HTTPException(status_code=403, detail="Access denied to scan job.")
    return serialize_scan_job(job, include_result=True)


@router.post("/api/scans/jobs/{scan_id}/cancel")
def cancel_scan_job_endpoint(
    scan_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = cancel_scan_job_for_user(db, scan_id, current_user)
    if res is None:
        raise HTTPException(status_code=404, detail="Scan job not found.")
    if isinstance(res, dict) and res.get("forbidden"):
        raise HTTPException(status_code=403, detail="Access denied.")
    return res


@router.delete("/api/scans/jobs/{scan_id}")
def delete_scan_job_endpoint(
    scan_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Scan job not found.")
    role_name = current_user.role.name if current_user.role else "consumer"
    if job.user_id != current_user.id and role_name != "admin":
        raise HTTPException(status_code=403, detail="Access denied.")
    if job.status in ("queued", "processing"):
        raise HTTPException(status_code=400, detail="Cancel active scan job before deleting.")
    db.delete(job)
    db.commit()
    return {"deleted": True, "scan_id": scan_id}
