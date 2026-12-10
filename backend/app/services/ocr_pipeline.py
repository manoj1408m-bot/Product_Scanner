from typing import Any, Dict, List, Optional
from app.security import redact_receipt_pii
from app.services.adaptive_ocr_service import run_adaptive_multipass_ocr
from app.services.product_field_extraction_service import extract_structured_fields  # noqa: F401
import re


def run_ocr(image_path: str, language: str = "en", mode: str = "smart") -> Dict[str, Any]:
    """
    Backward-compatible entry point upgraded to use the Adaptive Multi-Pass OCR Recovery Engine.
    """
    res = run_adaptive_multipass_ocr(image_path=image_path, mode=mode, language=language)
    return {
        "engine": res["engine"],
        "language": language,
        "raw_text": res["raw_text"],
        "regions": res["regions"],
        "average_confidence": res["average_confidence"],
        "processing_time_ms": res["processing_time_ms"],
        "extracted_fields": res["extracted_fields"],
        "field_details": res["field_details"],
        "applied_enhancements": res["applied_enhancements"],
        "original_quality": res["original_quality"],
        "enhanced_quality": res["enhanced_quality"],
    }


def parse_receipt_text(raw_text: str) -> Dict[str, Any]:
    """Parse receipt OCR text into structured fields and redact sensitive PII."""
    redacted_text, redacted_fields = redact_receipt_pii(raw_text or "")
    lines = [ln.strip() for ln in redacted_text.splitlines() if ln.strip()]

    retailer = lines[0][:120] if lines else "Unknown Retailer"
    date_match = re.search(r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})", redacted_text)
    purchase_date = date_match.group(1) if date_match else None

    total_match = re.search(
        r"(?:Total|Grand\s*Total|Net\s*Amt|Amount\s*Paid)\s*[:\-]?\s*(?:Rs\.?|₹)?\s*(\d+(?:\.\d{1,2})?)",
        redacted_text,
        re.IGNORECASE,
    )
    total_amount = float(total_match.group(1)) if total_match else None

    tax_match = re.search(r"(?:GST|Tax|CGST|SGST)\s*[:\-]?\s*(?:Rs\.?|₹)?\s*(\d+(?:\.\d{1,2})?)", redacted_text, re.IGNORECASE)
    tax_amount = float(tax_match.group(1)) if tax_match else 0.0

    disc_match = re.search(r"(?:Discount|Disc|Savings)\s*[:\-]?\s*(?:Rs\.?|₹)?\s*(\d+(?:\.\d{1,2})?)", redacted_text, re.IGNORECASE)
    discount = float(disc_match.group(1)) if disc_match else 0.0

    return {
        "retailer_name": retailer,
        "purchase_date": purchase_date,
        "total_amount": total_amount,
        "tax_amount": tax_amount,
        "discount": discount,
        "redacted_text": redacted_text,
        "redacted_fields": redacted_fields,
    }
