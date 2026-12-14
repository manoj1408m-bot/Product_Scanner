import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models import Investigation, LicenseVerificationRecord


def validate_fssai_format(license_no: Optional[str]) -> Dict[str, Any]:
    digits = re.sub(r"\D", "", str(license_no or ""))
    if len(digits) != 14:
        return {"valid_format": False, "reason": "FSSAI licence/registration numbers must contain exactly 14 digits."}
    if digits[0] not in ("1", "2"):
        return {"valid_format": False, "reason": "FSSAI 14-digit numbers begin with 1 (Central/State License) or 2 (Basic Registration)."}
    state_code = int(digits[1:3])
    if digits[0] == "1" and state_code == 0:
        kind = "Central FSSAI License"
    elif 1 <= state_code <= 38:
        kind = "Basic Registration" if digits[0] == "2" else "State License"
    else:
        return {"valid_format": False, "reason": f"Unrecognized FSSAI authority/state code '{digits[1:3]}' (expected 00 for Central or 01-38 for State)."}
    return {
        "valid_format": True,
        "normalized_number": digits,
        "license_kind": kind,
        "portal_name": "FSSAI FoSCoS Official Verification Portal",
        "portal_url": "https://foscos.fssai.gov.in",
    }


def validate_bis_crs_format(reg_no: Optional[str]) -> Dict[str, Any]:
    s = str(reg_no or "").strip().upper()
    m = re.search(r"\bR[\-\s]?(\d{7,8})\b", s)
    if not m:
        return {"valid_format": False, "reason": "BIS Compulsory Registration numbers follow format R-XXXXXXXX (7 or 8 digits)."}
    norm = f"R-{m.group(1)}"
    return {
        "valid_format": True,
        "normalized_number": norm,
        "license_kind": "BIS CRS R-Number",
        "portal_name": "BIS Compulsory Registration Scheme (CRS) Portal",
        "portal_url": "https://www.crsbis.in/BIS/",
    }


def validate_cdsco_rc_format(rc_no: Optional[str]) -> Dict[str, Any]:
    s = str(rc_no or "").strip().upper()
    if len(s) < 6 or not re.search(r"(RC|COS|IMP|REG).*\d{2,}", s):
        return {"valid_format": False, "reason": "Cosmetic Import Registration Certificate number could not be matched to standard CDSCO RC/COS format."}
    return {
        "valid_format": True,
        "normalized_number": s,
        "license_kind": "CDSCO Cosmetics Import Registration Certificate (Form COS-2)",
        "portal_name": "CDSCO SUGAM Portal",
        "portal_url": "https://cdscosugam.gov.in/",
    }


def inspect_official_licenses_for_investigation(inv: Investigation, db: Session) -> Dict[str, Any]:
    """
    Distinguish OCR/database-detected license numbers from independently verified official records.
    Never invents government API endpoints; provides official government verification portal URLs
    and persists manual verification evidence recorded by authorized reviewers.
    """
    decls_map = {d.field_key: d.extracted_value for d in inv.declarations}
    latest_cls = inv.classifications[-1] if inv.classifications else None
    category = (latest_cls.confirmed_category or latest_cls.predicted_category) if latest_cls else "Other packaged goods"
    detected_num = str(decls_map.get("license_number") or "").strip() or None

    saved_records: List[LicenseVerificationRecord] = (
        db.query(LicenseVerificationRecord)
        .filter(LicenseVerificationRecord.investigation_id == inv.id)
        .order_by(LicenseVerificationRecord.created_at.desc())
        .all()
    )
    saved_by_auth = {r.authority: r for r in saved_records}

    checks: List[Dict[str, Any]] = []

    if category in ("Packaged foods", "Beverages") or (detected_num and re.fullmatch(r"\d{14}", re.sub(r"\D", "", detected_num))):
        fmt = validate_fssai_format(detected_num)
        saved = saved_by_auth.get("FSSAI")
        checks.append({
            "authority": "FSSAI",
            "license_type": "14-digit FSSAI License / Registration",
            "detected_number": detected_num,
            "format_valid": fmt["valid_format"],
            "format_note": fmt.get("reason") or f"Valid format ({fmt.get('license_kind')})",
            "portal_name": "FSSAI FoSCoS Official Verification Portal",
            "portal_url": "https://foscos.fssai.gov.in",
            "instructions": "Open FoSCoS -> FBO Search, enter the 14-digit license number to verify active status, FBO name, and registered address. Automated direct API access requires official FSSAI authorization.",
            "verification_status": saved.verification_status if saved else ("detected_unverified" if detected_num else "not_detected"),
            "evidence_notes": saved.evidence_notes if saved else None,
            "verified_at": saved.verified_at.isoformat() if saved and saved.verified_at else None,
            "official_api_integrated": False,
        })

    if category == "Electronic accessories" or (detected_num and re.search(r"\bR[\-\s]?\d{7,8}\b", detected_num, re.IGNORECASE)):
        fmt = validate_bis_crs_format(detected_num)
        saved = saved_by_auth.get("BIS")
        checks.append({
            "authority": "BIS",
            "license_type": "BIS CRS R-Number (IS 13252 / IS 616)",
            "detected_number": detected_num,
            "format_valid": fmt["valid_format"],
            "format_note": fmt.get("reason") or "Valid BIS CRS format",
            "portal_name": "BIS Compulsory Registration Scheme Portal",
            "portal_url": "https://www.crsbis.in/BIS/",
            "instructions": "Open crsbis.in -> Registration / Grant of License search with the R-number to confirm active BIS CRS registration and brand/model mapping.",
            "verification_status": saved.verification_status if saved else ("detected_unverified" if detected_num else "not_detected"),
            "evidence_notes": saved.evidence_notes if saved else None,
            "verified_at": saved.verified_at.isoformat() if saved and saved.verified_at else None,
            "official_api_integrated": False,
        })

    if category in ("Cosmetics", "Personal care"):
        fmt = validate_cdsco_rc_format(detected_num)
        saved = saved_by_auth.get("CDSCO")
        checks.append({
            "authority": "CDSCO",
            "license_type": "Cosmetics Mfg. License / Imported Form COS-2 RC",
            "detected_number": detected_num,
            "format_valid": fmt["valid_format"],
            "format_note": fmt.get("reason") or "Valid CDSCO RC format",
            "portal_name": "CDSCO SUGAM Portal",
            "portal_url": "https://cdscosugam.gov.in/",
            "instructions": "Verify Cosmetic Import Registration Certificate (Form COS-2) or State Drug Licensing Authority approval via CDSCO SUGAM records.",
            "verification_status": saved.verification_status if saved else ("detected_unverified" if detected_num else "not_detected"),
            "evidence_notes": saved.evidence_notes if saved else None,
            "verified_at": saved.verified_at.isoformat() if saved and saved.verified_at else None,
            "official_api_integrated": False,
        })

    return {
        "investigation_id": inv.id,
        "category": category,
        "checks": checks,
        "distinction_notice": "Detected license numbers from packaging OCR are UNVERIFIED until confirmed against an official Government portal or authorized API.",
    }
