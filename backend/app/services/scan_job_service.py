import asyncio
from datetime import datetime, timezone
import hashlib
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
import uuid
import cv2
from sqlalchemy.orm import Session

logger = logging.getLogger("niyam360.pipeline")

from app.config import get_settings
from app.database import SessionLocal
from app.models import (
    BarcodeLookupResult,
    ComplianceFinding,
    ExtractedDeclaration,
    InspectionImage,
    Investigation,
    Notification,
    OCRResult,
    ProductClassification,
    ScanJob,
    User,
)
from app.security import log_audit
from app.services.adaptive_ocr_service import run_adaptive_multipass_ocr
from app.services.barcode_recovery_service import recover_barcode_from_image
from app.services.barcode_service import search_products_by_name_brand
from app.services.classifier import classify_product
from app.services.gtin_validation_service import are_gtins_equivalent, validate_and_normalize_gtin
from app.services.image_enhancement_service import enhance_image_adaptive
from app.services.image_quality_service import evaluate_image_quality
from app.services.product_aggregation_service import aggregate_product_sources
from app.services.product_lookup_service import lookup_product_barcode_first
from app.services.rule_engine import evaluate_compliance

# Track active asyncio tasks in-process (keyed by scan_id) independent of HTTP request lifecycles
_RUNNING_TASKS: Dict[str, asyncio.Task[Any]] = {}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def serialize_scan_job(job: ScanJob, include_result: bool = True) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "scan_id": job.scan_id,
        "user_id": job.user_id,
        "status": job.status,
        "current_stage": job.current_stage,
        "current_stage_label": job.current_stage_label,
        "progress_pct": job.progress_pct,
        "stage_history": job.stage_history or [],
        "mode": job.mode,
        "language": job.language,
        "side": job.side,
        "barcode_hint": job.barcode_hint,
        "category_hint": job.category_hint,
        "original_filename": job.original_filename,
        "original_image_url": job.original_image_url,
        "enhanced_image_url": job.enhanced_image_url,
        "detected_barcode": job.detected_barcode,
        "product_name": job.product_name,
        "investigation_id": job.investigation_id,
        "error_message": job.error_message,
        "cancel_requested": bool(job.cancel_requested),
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }
    if include_result:
        data["result_payload"] = job.result_payload
    return data


def _append_stage(
    db: Session,
    job: ScanJob,
    stage: str,
    label: str,
    progress_pct: int,
    status: str = "processing",
) -> None:
    history = list(job.stage_history or [])
    history.append({
        "stage": stage,
        "label": label,
        "status": "completed" if status == "completed" else "active",
        "progress_pct": progress_pct,
        "timestamp": _utcnow_iso(),
    })
    # Mark prior active stages completed cleanly
    for idx in range(len(history) - 1):
        if history[idx].get("status") == "active":
            history[idx]["status"] = "completed"
    job.status = status
    job.current_stage = stage
    job.current_stage_label = label
    job.progress_pct = progress_pct
    job.stage_history = history
    db.commit()
    db.refresh(job)


def _is_cancel_requested(db: Session, scan_id: str) -> bool:
    row = db.query(ScanJob.cancel_requested, ScanJob.status).filter(ScanJob.scan_id == scan_id).first()
    if not row:
        return True
    return bool(row[0]) or row[1] == "cancelled"


def _finalize_cancelled(db: Session, job: ScanJob) -> None:
    history = list(job.stage_history or [])
    history.append({
        "stage": "cancelled",
        "label": "Scan cancelled by user",
        "status": "cancelled",
        "progress_pct": job.progress_pct,
        "timestamp": _utcnow_iso(),
    })
    job.status = "cancelled"
    job.current_stage = "cancelled"
    job.current_stage_label = "Scan cancelled"
    job.stage_history = history
    job.completed_at = datetime.now(timezone.utc)
    db.commit()


async def execute_scan_job_background(scan_id: str) -> None:
    """
    Independent background scanner worker executed in its own DB session and threadpool-offloaded
    CV/OCR steps. Survives component unmounts, route navigation, and browser refreshes.
    """
    db = SessionLocal()
    settings = get_settings()
    t0 = time.perf_counter()

    try:
        job = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
        if not job or job.cancel_requested or job.status == "cancelled":
            if job and job.status != "cancelled":
                _finalize_cancelled(db, job)
            return

        # Verify image decodes cleanly
        orig_img = await asyncio.to_thread(cv2.imread, job.original_image_path)
        if orig_img is None:
            raise ValueError("Unable to decode uploaded image file.")

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 2: Image enhancement (quality assessment + enhanced preview artifact)
        _append_stage(db, job, "enhancing", "Image enhancement", 26, status="processing")
        norm_mode = job.mode if job.mode in ("quick", "smart", "deep") else "smart"

        def _run_enhance() -> Dict[str, Any]:
            qual = evaluate_image_quality(job.original_image_path)
            enh = enhance_image_adaptive(orig_img, qual, mode=norm_mode)
            enh_name = f"enh_{scan_id.lower()}_{uuid.uuid4().hex[:6]}.png"
            enh_path = settings.upload_path / enh_name
            cv2.imwrite(str(enh_path), enh["enhanced_image"])
            enh_qual = evaluate_image_quality(str(enh_path))
            return {
                "enh_url": f"/api/files/uploads/{enh_name}",
                "orig_qual": qual,
                "enh_qual": enh_qual,
                "applied": enh.get("applied_operations", []),
            }

        enh_meta = await asyncio.to_thread(_run_enhance)
        job.enhanced_image_url = enh_meta["enh_url"]
        db.commit()

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 3: Barcode detection (uploaded image ALWAYS takes strict priority over client hint)
        _append_stage(db, job, "barcode_detection", "Barcode detection", 40, status="processing")
        img_sha256_prefix = await asyncio.to_thread(
            lambda: hashlib.sha256(Path(job.original_image_path).read_bytes()).hexdigest()[:16]
        )
        bc_recovery = await asyncio.to_thread(recover_barcode_from_image, orig_img)
        decoded_bc = (bc_recovery.get("barcode") or "").strip() if bc_recovery.get("detected") else ""
        raw_decoded_bc = (bc_recovery.get("original_decoded") or decoded_bc or "").strip()
        hint_bc = (job.barcode_hint or "").strip()
        hint_ignored = False

        if decoded_bc:
            effective_barcode = decoded_bc
            if hint_bc and not are_gtins_equivalent(decoded_bc, hint_bc):
                hint_ignored = True
                logger.warning(
                    "[%s] Ignoring stale client barcode_hint=%s in favor of image-decoded GTIN=%s (file=%s sha=%s)",
                    scan_id,
                    hint_bc,
                    decoded_bc,
                    job.original_filename,
                    img_sha256_prefix,
                )
        elif hint_bc:
            chk_hint = validate_and_normalize_gtin(hint_bc)
            effective_barcode = chk_hint["barcode"] if chk_hint["valid"] else ""
        else:
            effective_barcode = ""

        logger.info(
            "[%s] Scan upload file=%r sha=%s raw_decoded=%r normalized_gtin=%r effective_barcode=%r",
            scan_id,
            job.original_filename,
            img_sha256_prefix,
            raw_decoded_bc,
            bc_recovery.get("gtin_14"),
            effective_barcode,
        )
        if effective_barcode:
            job.detected_barcode = effective_barcode
            db.commit()

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 4: OCR text extraction (CPU-bound multi-pass OCR in threadpool)
        _append_stage(db, job, "ocr_extraction", "OCR text extraction", 56, status="processing")
        ocr_res = await asyncio.to_thread(
            run_adaptive_multipass_ocr,
            image_path=job.original_image_path,
            mode=norm_mode,
            language=job.language or "en",
            barcode_data=None,
            category_hint=job.category_hint or None,
        )
        # Keep the clean enhanced image URL consistent
        enh_name_final = f"enh_ocr_{scan_id.lower()}_{uuid.uuid4().hex[:6]}.png"
        enh_path_final = settings.upload_path / enh_name_final
        await asyncio.to_thread(cv2.imwrite, str(enh_path_final), ocr_res["enhanced_image"])
        job.enhanced_image_url = f"/api/files/uploads/{enh_name_final}"
        db.commit()

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 5: Internet product discovery (Serper / DBs / Knowledge Base + OCR fallback search)
        _append_stage(db, job, "internet_discovery", "Internet product discovery", 74, status="processing")
        flat_decls = {k: v["value"] for k, v in ocr_res["extracted_fields"].items()}
        confs_flat = {k: float(v.get("confidence", 0.0)) for k, v in ocr_res["extracted_fields"].items()}

        status_messages: List[str] = []
        bc_lookup = None
        if effective_barcode:
            bc_lookup = await lookup_product_barcode_first(
                effective_barcode,
                bc_recovery.get("barcode_format"),
                db=db,
                ocr_declarations=flat_decls,
            )
            # Enforce backend identity validation: returned GTIN MUST match scanned barcode
            returned_bc = bc_lookup.get("barcode") or (bc_lookup.get("profile") or {}).get("basic", {}).get("barcode")
            if returned_bc and not are_gtins_equivalent(effective_barcode, returned_bc):
                logger.error(
                    "[%s] Rejecting mismatched lookup GTIN=%s for scanned barcode=%s",
                    scan_id,
                    returned_bc,
                    effective_barcode,
                )
                bc_lookup = None
                status_messages.append("Product not found — additional evidence required.")
            elif not bc_lookup.get("is_available"):
                status_messages.append(
                    bc_lookup.get("status_message")
                    or "Product not found — additional evidence required."
                )
        else:
            bc_msg = bc_recovery.get("status_message") or "Unable to read the barcode accurately. Please upload a clearer image or enter the barcode manually."
            status_messages.append(f"{bc_msg} Activating OCR-based product identification.")

        if enh_meta["orig_qual"].get("width", 0) < 640:
            status_messages.append("Low-resolution image detected. Enhancing image automatically.")
        if ocr_res["applied_enhancements"]:
            status_messages.append("Analyzing enhanced label regions and extracting packaging declarations.")

        cls_res = await asyncio.to_thread(
            classify_product,
            ocr_text=ocr_res["raw_text"],
            declarations=flat_decls,
            barcode_data=bc_lookup or {},
            image_path=job.original_image_path,
        )
        resolved_category = (job.category_hint or "").strip() or cls_res["predicted_category"]

        alternative_matches: Dict[str, Any] = {"query": "", "matches": [], "status_message": ""}
        if not bc_lookup or not bc_lookup.get("is_available"):
            ocr_name = flat_decls.get("product_name", "")
            ocr_brand = flat_decls.get("brand_name", "")
            if ocr_name or ocr_brand:
                alternative_matches = await search_products_by_name_brand(
                    product_name=ocr_name,
                    brand=ocr_brand,
                    category=resolved_category,
                    net_quantity=flat_decls.get("net_quantity", ""),
                    db=db,
                )

        if bc_lookup and bc_lookup.get("profile"):
            product_profile = bc_lookup["profile"]
        else:
            product_profile = aggregate_product_sources(
                barcode=effective_barcode or "",
                gtin_info={
                    "valid": False,
                    "barcode": effective_barcode or "",
                    "format": bc_recovery.get("barcode_format") or "NONE",
                    "gs1": bc_recovery.get("gs1"),
                },
                provider_records=[],
                ocr_declarations=flat_decls,
            )

        if product_profile.get("identity_conflict") and not flat_decls.get("product_name"):
            status_messages.append(
                "Conflicting product identities detected across sources. Upload the front packaging image to resolve before definitive compliance checks."
            )
            resolved_prod_name = f"Identity Verification Required ({effective_barcode or scan_id})"
            resolved_category = "Other packaged goods"
        else:
            resolved_prod_name = (
                (product_profile.get("basic") or {}).get("product_name")
                if (product_profile.get("basic") or {}).get("product_name") not in (None, "Product not yet identified", "Product identity requires verification")
                else (flat_decls.get("product_name") or job.original_filename or f"Scan {scan_id}")
            )
        job.product_name = str(resolved_prod_name)[:280]
        db.commit()

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 6: Compliance analysis (Legal Metrology rule engine)
        _append_stage(db, job, "compliance_analysis", "Compliance analysis", 86, status="processing")
        unreadable_fields = [
            f["field_key"]
            for f in ocr_res["field_details"]
            if f.get("verification_status") in ("Unreadable",)
        ]
        if not ocr_res["original_quality"].get("is_readable") and not flat_decls:
            unreadable_fields = ["mrp", "net_quantity", "manufacturer_name"]

        origin = (flat_decls.get("country_of_origin") or "").strip().lower()
        is_imported = bool(flat_decls.get("importer_details")) or (origin not in ("", "india")) or resolved_category == "Imported commodities"

        compliance_preview = evaluate_compliance(
            db=db,
            category=resolved_category,
            declarations=flat_decls,
            ocr_confidences=confs_flat,
            is_imported=is_imported,
            captured_sides=[(job.side or "front").lower()],
            unreadable_fields=unreadable_fields,
        )

        if _is_cancel_requested(db, scan_id):
            db.refresh(job)
            _finalize_cancelled(db, job)
            return

        # Stage 7: Report generation & scan history persistence
        _append_stage(db, job, "report_generation", "Report generation", 95, status="processing")
        owner = db.query(User).filter(User.id == job.user_id).first()
        inv_code = f"INV-{scan_id.replace('SCAN-', '')[:10]}"
        inv = Investigation(
            investigation_code=inv_code,
            user_id=job.user_id,
            title=job.product_name or f"Background Scan ({scan_id})",
            barcode=effective_barcode or None,
            package_shape="box",
            status="completed",
            agent_stage="COMPLETE",
            overall_status=compliance_preview.get("overall_status", "missing_evidence"),
            declaration_coverage=float(compliance_preview.get("declaration_coverage", 0.0)),
            average_ocr_confidence=float(ocr_res["average_confidence"]),
            processing_time_ms=float((time.perf_counter() - t0) * 1000.0),
            is_demo=bool(owner.is_demo) if owner else False,
            notes=f"Created automatically from persistent background scan {scan_id}",
        )
        db.add(inv)
        db.flush()

        from pathlib import Path as _P
        img_bytes_sz = _P(job.original_image_path).stat().st_size if _P(job.original_image_path).exists() else 0
        img_rec = InspectionImage(
            investigation_id=inv.id,
            side=(job.side or "front").lower(),
            file_path=job.original_image_path,
            original_filename=job.original_filename or f"{scan_id}.png",
            mime_type="image/png",
            file_size_bytes=img_bytes_sz,
            width=ocr_res["original_quality"].get("width"),
            height=ocr_res["original_quality"].get("height"),
            quality_score=float(ocr_res["original_quality"].get("quality_score", 0.0)),
            quality_metrics=ocr_res["original_quality"],
            is_readable=bool(ocr_res["original_quality"].get("is_readable", True)),
        )
        db.add(img_rec)
        db.flush()

        db.add(
            OCRResult(
                investigation_id=inv.id,
                image_id=img_rec.id,
                engine=ocr_res["engine"],
                language=job.language or "en",
                raw_text=ocr_res["raw_text"],
                regions=ocr_res["regions"],
                average_confidence=float(ocr_res["average_confidence"]),
                processing_time_ms=float(ocr_res["processing_time_ms"]),
            )
        )
        for fk, fval in ocr_res["extracted_fields"].items():
            db.add(
                ExtractedDeclaration(
                    investigation_id=inv.id,
                    field_key=fk,
                    field_label=fval.get("label", fk),
                    extracted_value=str(fval.get("value", "")),
                    original_ocr_value=fval.get("raw_match"),
                    confidence=float(fval.get("confidence", 0.0)),
                    source_side=(job.side or "front").lower(),
                )
            )
        db.add(
            ProductClassification(
                investigation_id=inv.id,
                predicted_category=resolved_category,
                confidence=float(cls_res.get("confidence", 0.0)),
                method=cls_res.get("method", "hybrid-text-metadata-cv"),
                supporting_evidence=cls_res.get("evidence") or [],
                manually_confirmed=False,
            )
        )
        if bc_lookup:
            db.add(
                BarcodeLookupResult(
                    investigation_id=inv.id,
                    barcode=bc_lookup.get("barcode") or effective_barcode,
                    barcode_format=bc_lookup.get("barcode_format") or "UNKNOWN",
                    source_name=bc_lookup.get("source_name") or "Lookup",
                    is_available=bool(bc_lookup.get("is_available")),
                    is_simulated=bool(bc_lookup.get("is_simulated")),
                    product_name=bc_lookup.get("product_name"),
                    brand=bc_lookup.get("brand"),
                    category=bc_lookup.get("category"),
                    quantity=bc_lookup.get("quantity"),
                    ingredients_text=bc_lookup.get("ingredients_text"),
                    country_of_origin=bc_lookup.get("country_of_origin"),
                    raw_payload=bc_lookup.get("raw_payload") or {},
                )
            )
        for finding in compliance_preview.get("findings") or []:
            db.add(
                ComplianceFinding(
                    investigation_id=inv.id,
                    rule_id=finding.get("rule_id"),
                    rule_code=finding["rule_code"],
                    rule_version=finding.get("rule_version", "2024.1"),
                    what_was_checked=finding["what_was_checked"],
                    expected_requirement=finding["expected_requirement"],
                    extracted_value=finding.get("extracted_value"),
                    status=finding["status"],
                    ocr_confidence=float(finding.get("confidence", 0.0)),
                    severity=finding.get("severity", "medium"),
                    legal_reference=finding["legal_reference"],
                    explanation=finding["explanation"],
                    evidence_image_side=finding.get("evidence_side"),
                    suggested_correction=finding.get("suggested_correction") or "Ensure physical label declaration meets Legal Metrology Rules, 2011.",
                )
            )

        elapsed_total_ms = int((time.perf_counter() - t0) * 1000)
        warnings = list(ocr_res["original_quality"].get("warnings", []))
        result_payload = {
            "scan_id": scan_id,
            "side": job.side or "front",
            "investigation_id": inv.id,
            "investigation_code": inv.investigation_code,
            "pipeline_trace": {
                "scan_id": scan_id,
                "investigation_id": inv.id,
                "image_filename": job.original_filename,
                "image_sha256_prefix": img_sha256_prefix,
                "raw_decoded_barcode": raw_decoded_bc or None,
                "validated_barcode": effective_barcode or None,
                "gtin_14": (bc_lookup or {}).get("gtin_14") or bc_recovery.get("gtin_14"),
                "hint_ignored": hint_ignored,
                "selected_product": resolved_prod_name,
            },
            "mode": norm_mode,
            "original_image_url": job.original_image_url,
            "enhanced_image_url": job.enhanced_image_url,
            "original_quality": ocr_res["original_quality"],
            "enhanced_quality": ocr_res["enhanced_quality"],
            "applied_enhancements": ocr_res["applied_enhancements"],
            "warnings": warnings,
            "status_messages": status_messages,
            "pass_summaries": ocr_res["pass_summaries"],
            "engine": ocr_res["engine"],
            "raw_text": ocr_res["raw_text"],
            "regions": ocr_res["regions"],
            "average_confidence": ocr_res["average_confidence"],
            "processing_time_ms": elapsed_total_ms,
            "structured_fields": ocr_res["extracted_fields"],
            "field_details": ocr_res["field_details"],
            "external_reference": ocr_res["external_reference"],
            "classification": cls_res,
            "barcode_recovery": bc_recovery,
            "barcode_lookup": bc_lookup,
            "alternative_matches": alternative_matches,
            "product_profile": product_profile,
            "compliance_preview": compliance_preview,
        }

        if _is_cancel_requested(db, scan_id):
            db.rollback()
            db.refresh(job)
            if job.status != "cancelled":
                _finalize_cancelled(db, job)
            return

        job.investigation_id = inv.id
        job.result_payload = result_payload
        job.completed_at = datetime.now(timezone.utc)
        _append_stage(db, job, "completed", "Completed", 100, status="completed")

        db.add(
            Notification(
                user_id=job.user_id,
                title=f"Scan Completed: {job.product_name}",
                message=(
                    f"Background scan {scan_id} finished ({compliance_preview.get('declaration_coverage', 0)}% "
                    f"declaration coverage)."
                ),
                severity="info",
            )
        )
        db.commit()

    except asyncio.CancelledError:
        db.rollback()
        j = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
        if j and j.status not in ("completed", "failed", "cancelled"):
            _finalize_cancelled(db, j)
    except Exception as exc:
        db.rollback()
        j = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
        if j and j.status not in ("completed", "failed", "cancelled"):
            history = list(j.stage_history or [])
            history.append({
                "stage": "failed",
                "label": f"Scan failed ({type(exc).__name__})",
                "status": "failed",
                "progress_pct": j.progress_pct,
                "timestamp": _utcnow_iso(),
            })
            j.status = "failed"
            j.current_stage = "failed"
            j.current_stage_label = "Scan failed"
            j.error_message = str(exc)[:500]
            j.stage_history = history
            j.completed_at = datetime.now(timezone.utc)
            db.add(
                Notification(
                    user_id=j.user_id,
                    title=f"Scan Failed: {j.original_filename or scan_id}",
                    message=str(exc)[:300],
                    severity="warning",
                )
            )
            db.commit()
    finally:
        _RUNNING_TASKS.pop(scan_id, None)
        db.close()


def create_and_dispatch_scan_job(
    db: Session,
    user: User,
    file_path: str,
    file_url: str,
    original_filename: str,
    mode: str = "smart",
    language: str = "en",
    side: str = "front",
    barcode_hint: str = "",
    category_hint: str = "",
    client_request_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a persistent ScanJob row in SQLite/PostgreSQL and start an independent background task.
    Prevents accidental duplicate jobs when client_request_key matches an active/recent scan.
    """
    clean_key = (client_request_key or "").strip()[:120] or None
    if clean_key:
        existing = (
            db.query(ScanJob)
            .filter(
                ScanJob.user_id == user.id,
                ScanJob.client_request_key == clean_key,
                ScanJob.status.in_(("queued", "processing", "completed")),
            )
            .order_by(ScanJob.id.desc())
            .first()
        )
        if existing:
            return {"job": serialize_scan_job(existing, include_result=(existing.status == "completed")), "duplicate_prevented": True}

    scan_id = f"SCAN-{uuid.uuid4().hex[:10].upper()}"
    now_iso = _utcnow_iso()
    job = ScanJob(
        scan_id=scan_id,
        user_id=user.id,
        status="queued",
        current_stage="uploaded",
        current_stage_label="Image uploaded",
        progress_pct=12,
        stage_history=[{
            "stage": "uploaded",
            "label": "Image uploaded",
            "status": "completed",
            "progress_pct": 12,
            "timestamp": now_iso,
        }],
        mode=mode.lower() if mode.lower() in ("quick", "smart", "deep") else "smart",
        language=language or "en",
        side=(side or "front").lower(),
        barcode_hint=barcode_hint.strip() or None,
        category_hint=category_hint.strip() or None,
        original_filename=original_filename,
        original_image_path=file_path,
        original_image_url=file_url,
        client_request_key=clean_key,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    task = asyncio.create_task(execute_scan_job_background(scan_id))
    _RUNNING_TASKS[scan_id] = task
    log_audit(db, "start_background_scan", "scan_job", scan_id, user.id, {"mode": job.mode, "filename": original_filename})
    return {"job": serialize_scan_job(job, include_result=False), "duplicate_prevented": False}


def cancel_scan_job_for_user(db: Session, scan_id: str, user: User) -> Optional[Dict[str, Any]]:
    job = db.query(ScanJob).filter(ScanJob.scan_id == scan_id).first()
    if not job:
        return None
    role_name = user.role.name if user.role else "consumer"
    if job.user_id != user.id and role_name != "admin":
        return {"forbidden": True}

    if job.status in ("completed", "failed", "cancelled"):
        return serialize_scan_job(job, include_result=(job.status == "completed"))

    job.cancel_requested = True
    _finalize_cancelled(db, job)
    running = _RUNNING_TASKS.get(scan_id)
    if running and not running.done():
        running.cancel()
    db.refresh(job)
    return serialize_scan_job(job, include_result=False)


def mark_interrupted_scan_jobs_on_startup(db: Session) -> int:
    """Clean up any orphaned queued/processing jobs left after an unexpected server restart."""
    orphans = db.query(ScanJob).filter(ScanJob.status.in_(("queued", "processing"))).all()
    for job in orphans:
        history = list(job.stage_history or [])
        history.append({
            "stage": "failed",
            "label": "Interrupted by server restart",
            "status": "failed",
            "progress_pct": job.progress_pct,
            "timestamp": _utcnow_iso(),
        })
        job.status = "failed"
        job.current_stage = "failed"
        job.current_stage_label = "Interrupted by server restart"
        job.error_message = "Server restarted while scan was running. Please retry."
        job.stage_history = history
        job.completed_at = datetime.now(timezone.utc)
    if orphans:
        db.commit()
    return len(orphans)
