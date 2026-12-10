from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models import LegalRule, LegalRuleVersion

EVALUATION_DISCLAIMER = (
    "Passing evaluated checks does not certify full legal compliance. "
    "OCR confidence is evaluated separately from legal validity, and automated findings "
    "require human/inspector verification where applicable."
)

FIELD_LABELS = {
    "product_name": "Common / Generic Product Name",
    "brand_name": "Brand Name",
    "mrp": "Maximum Retail Price (MRP)",
    "net_quantity": "Net Quantity",
    "unit_of_measurement": "Standard Unit of Measurement",
    "unit_sale_price": "Unit Sale Price (USP)",
    "manufacturing_date": "Month & Year of Manufacture",
    "packing_date": "Packing Date",
    "import_date": "Import Date",
    "expiry_date": "Expiry / Best-Before Date",
    "batch_number": "Batch / Lot Number",
    "manufacturer_name": "Manufacturer Name",
    "manufacturer_address": "Manufacturer Address",
    "packer_details": "Packer Details",
    "importer_details": "Importer Details",
    "country_of_origin": "Country of Origin",
    "consumer_care_number": "Consumer Care Phone",
    "consumer_care_email": "Consumer Care Email",
    "ingredients": "Ingredients List",
    "allergens": "Allergens",
    "nutritional_info": "Nutritional Information",
    "license_number": "FSSAI / Regulatory License No.",
}


def select_rule_version(rule: LegalRule, target_date: Optional[str] = None) -> Optional[LegalRuleVersion]:
    """Select the applicable rule version for a given target_date (YYYY-MM-DD) or latest effective version."""
    versions = sorted(rule.versions, key=lambda v: v.effective_date)
    if not versions:
        return None
    if not target_date:
        effective = [v for v in versions if v.status_label == "effective"]
        return effective[-1] if effective else versions[-1]

    eligible = [v for v in versions if v.effective_date <= target_date]
    if eligible:
        return eligible[-1]
    return None


def _is_non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip()) and val.strip().lower() not in {"none", "null", "n/a", "na", "-"}
    return True


def evaluate_compliance(
    db: Session,
    category: str,
    declarations: Dict[str, Any],
    ocr_confidences: Optional[Dict[str, float]] = None,
    is_imported: bool = False,
    net_quantity_grams_or_ml: Optional[float] = None,
    is_industrial_or_institutional: bool = False,
    rule_version_date: Optional[str] = None,
    captured_sides: Optional[List[str]] = None,
    unreadable_fields: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Deterministic, version-controlled legal rule evaluation engine.
    Never uses LLMs for final legal determinations.
    Separates OCR confidence from compliance status and never treats unreadable info as a confirmed violation.
    """
    ocr_confidences = ocr_confidences or {}
    captured_sides = [s.lower() for s in (captured_sides or [])]
    unreadable_fields = set(unreadable_fields or [])

    rules = db.query(LegalRule).filter(LegalRule.is_active == True).all()  # noqa: E712

    findings: List[Dict[str, Any]] = []
    applicable_rules_count = 0
    passed_count = 0
    potential_violations_count = 0
    missing_evidence_count = 0
    unreadable_count = 0
    manual_review_count = 0
    not_applicable_count = 0

    applicable_required_fields = set()
    covered_required_fields = set()

    has_rear_or_multi_view = any(s in captured_sides for s in ("back", "rear", "left", "right", "top", "bottom")) or len(captured_sides) >= 2

    for rule in rules:
        # Unverified rules MUST be excluded from compliance determinations
        if rule.verification_status != "verified":
            continue

        version = select_rule_version(rule, rule_version_date)
        if not version:
            # Rule was not yet effective on the selected historical date
            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": "N/A",
                "what_was_checked": rule.title,
                "extracted_value": None,
                "expected_requirement": rule.description,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": "not_applicable",
                "severity": rule.severity,
                "ocr_confidence": 0.0,
                "evidence_image_side": None,
                "explanation": f"Rule was not in effect on {rule_version_date}.",
                "suggested_correction": "No action required for this historical date.",
            })
            not_applicable_count += 1
            continue

        # Check category applicability
        cats = rule.applicable_categories or []
        cat_applies = "ALL" in cats or category in cats or (is_imported and "Imported commodities" in cats)
        if not cat_applies:
            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": None,
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": "not_applicable",
                "severity": rule.severity,
                "ocr_confidence": 0.0,
                "evidence_image_side": None,
                "explanation": f"Rule applies to {', '.join(cats)}, not '{category}'.",
                "suggested_correction": "Not applicable to this product category.",
            })
            not_applicable_count += 1
            continue

        # Check package characteristics & exemptions
        pkg_chars = rule.package_characteristics or {}
        if is_industrial_or_institutional and pkg_chars.get("exempt_industrial_institutional"):
            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": None,
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": "not_applicable",
                "severity": rule.severity,
                "ocr_confidence": 0.0,
                "evidence_image_side": None,
                "explanation": "Exempt under Rule 3(a) for packages exclusively meant for industrial or institutional consumers.",
                "suggested_correction": "Ensure 'Not for Retail Sale / For Industrial Use Only' is marked if claiming exemption.",
            })
            not_applicable_count += 1
            continue

        if (
            net_quantity_grams_or_ml is not None
            and net_quantity_grams_or_ml <= 10.0
            and pkg_chars.get("exempt_under_10g_ml")
        ):
            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": f"{net_quantity_grams_or_ml} g/ml",
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": "not_applicable",
                "severity": rule.severity,
                "ocr_confidence": 1.0,
                "evidence_image_side": None,
                "explanation": "Exempt under Rule 26(a) because net quantity is 10g/10ml or less.",
                "suggested_correction": "Exemption applies; optional declaration.",
            })
            not_applicable_count += 1
            continue

        if pkg_chars.get("requires_imported") and not is_imported and not _is_non_empty(declarations.get("importer_details")):
            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": declarations.get("country_of_origin"),
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": "not_applicable",
                "severity": rule.severity,
                "ocr_confidence": float(ocr_confidences.get("country_of_origin", 0.0)),
                "evidence_image_side": None,
                "explanation": "Domestic product; Rule 6(10) Country of Origin applies specifically to imported commodities.",
                "suggested_correction": "Recommended to display Country of Origin for e-commerce transparency.",
            })
            not_applicable_count += 1
            continue

        # Rule is applicable!
        applicable_rules_count += 1
        conditions = version.validation_conditions or {}
        req_fields = conditions.get("required_fields", [])
        any_of_fields = conditions.get("require_any_of", [])

        fields_to_track = req_fields if req_fields else any_of_fields
        for fk in fields_to_track:
            applicable_required_fields.add(fk)

        # Evaluate presence & readability
        if any_of_fields:
            present_fields = [fk for fk in any_of_fields if _is_non_empty(declarations.get(fk))]
            is_unreadable = any(fk in unreadable_fields for fk in any_of_fields) and not present_fields
            avg_conf = max([float(ocr_confidences.get(fk, 0.75 if _is_non_empty(declarations.get(fk)) else 0.0)) for fk in any_of_fields], default=0.0)
            extracted_summary = "; ".join(f"{FIELD_LABELS.get(fk, fk)}: {declarations.get(fk)}" for fk in present_fields) if present_fields else None

            if present_fields:
                for fk in present_fields:
                    covered_required_fields.add(fk)
                if avg_conf < 0.45 and any(fk in ocr_confidences for fk in present_fields):
                    status = "manual_review_required"
                    manual_review_count += 1
                    explanation = f"Declaration detected ({extracted_summary}) but OCR confidence ({avg_conf:.0%}) is low. Human review required."
                else:
                    # Special check for Rule 6(1)(a) address requirement
                    if conditions.get("require_address_if_not_exempt") and not _is_non_empty(declarations.get("manufacturer_address")) and not _is_non_empty(declarations.get("packer_details")) and not _is_non_empty(declarations.get("importer_details")):
                        if not has_rear_or_multi_view and captured_sides:
                            status = "missing_evidence"
                            missing_evidence_count += 1
                            explanation = "Manufacturer name found, but complete postal address is missing. Capture the rear or side label to verify."
                        else:
                            status = "potential_violation"
                            potential_violations_count += 1
                            explanation = "Manufacturer/Packer name found, but mandatory postal address was not detected on captured labels."
                    else:
                        status = "passed"
                        passed_count += 1
                        explanation = f"Verified required declaration(s): {extracted_summary}."
            elif is_unreadable:
                status = "unreadable_information"
                unreadable_count += 1
                explanation = "Target label region was unreadable due to blur, glare, or low resolution. Unreadable information is never classified as a confirmed violation."
            elif not has_rear_or_multi_view and captured_sides:
                status = "missing_evidence"
                missing_evidence_count += 1
                explanation = f"Not found on captured {', '.join(captured_sides)} view(s). Additional package views (back/sides) are required before concluding."
            elif not captured_sides and not declarations:
                status = "missing_evidence"
                missing_evidence_count += 1
                explanation = "No label evidence captured yet for this declaration."
            else:
                status = "potential_violation"
                potential_violations_count += 1
                explanation = f"None of the required declarations ({', '.join(FIELD_LABELS.get(f, f) for f in any_of_fields)}) were detected on the inspected package labels."

            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": extracted_summary,
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": status,
                "severity": rule.severity,
                "ocr_confidence": round(avg_conf, 3),
                "evidence_image_side": captured_sides[-1] if captured_sides else None,
                "explanation": explanation,
                "suggested_correction": version.correction_guidance if status != "passed" else "Declaration satisfies evaluated requirement.",
            })

        else:
            # All req_fields must be present
            missing_fks = [fk for fk in req_fields if not _is_non_empty(declarations.get(fk))]
            present_fks = [fk for fk in req_fields if _is_non_empty(declarations.get(fk))]
            for fk in present_fks:
                covered_required_fields.add(fk)

            unreadable_fks = [fk for fk in missing_fks if fk in unreadable_fields]
            confs = [float(ocr_confidences.get(fk, 0.8 if fk in present_fks else 0.0)) for fk in req_fields]
            avg_conf = sum(confs) / len(confs) if confs else 0.0
            extracted_summary = "; ".join(f"{FIELD_LABELS.get(fk, fk)}: {declarations.get(fk)}" for fk in present_fks) if present_fks else None

            if not missing_fks:
                # Additional numeric/unit validation
                if rule.rule_code == "LM-PC-2011-R6-1E":
                    mrp_val = _parse_float(declarations.get("mrp"))
                    if mrp_val is None or mrp_val <= 0:
                        status = "manual_review_required"
                        manual_review_count += 1
                        explanation = f"MRP text '{declarations.get('mrp')}' could not be reliably parsed as a positive currency amount."
                    elif avg_conf < 0.45 and "mrp" in ocr_confidences:
                        status = "manual_review_required"
                        manual_review_count += 1
                        explanation = f"MRP '{declarations.get('mrp')}' detected with low OCR confidence ({avg_conf:.0%}). Please verify visually."
                    else:
                        status = "passed"
                        passed_count += 1
                        explanation = f"Valid MRP declaration detected: {declarations.get('mrp')}."
                elif rule.rule_code == "LM-PC-2011-R6-1C":
                    unit = str(declarations.get("unit_of_measurement") or "").strip().lower()
                    allowed_units = set(conditions.get("allowed_units", []))
                    if unit and allowed_units and unit not in allowed_units:
                        status = "potential_violation"
                        potential_violations_count += 1
                        explanation = f"Unit '{unit}' is non-standard under Legal Metrology. Standard SI units expected: {', '.join(sorted(allowed_units))}."
                    else:
                        status = "passed"
                        passed_count += 1
                        explanation = f"Net quantity declared in standard units: {declarations.get('net_quantity')} {unit}".strip()
                else:
                    if avg_conf < 0.45 and any(fk in ocr_confidences for fk in present_fks):
                        status = "manual_review_required"
                        manual_review_count += 1
                        explanation = f"Extracted value ({extracted_summary}) has low OCR confidence ({avg_conf:.0%}); manual review recommended."
                    else:
                        status = "passed"
                        passed_count += 1
                        explanation = f"Verified required declarations: {extracted_summary}."
            elif unreadable_fks:
                status = "unreadable_information"
                unreadable_count += 1
                explanation = f"Field(s) ({', '.join(FIELD_LABELS.get(f, f) for f in unreadable_fks)}) could not be read clearly due to image quality. Capture a clearer image."
            elif not has_rear_or_multi_view and captured_sides:
                status = "missing_evidence"
                missing_evidence_count += 1
                explanation = f"Missing {', '.join(FIELD_LABELS.get(f, f) for f in missing_fks)} on captured {', '.join(captured_sides)} view(s). Capture rear/side labels to complete check."
            elif not captured_sides and not declarations:
                status = "missing_evidence"
                missing_evidence_count += 1
                explanation = "No label images or declarations provided yet."
            else:
                status = "potential_violation"
                potential_violations_count += 1
                explanation = f"Missing mandatory declaration(s): {', '.join(FIELD_LABELS.get(f, f) for f in missing_fks)}."

            findings.append({
                "rule_id": rule.id,
                "rule_code": rule.rule_code,
                "rule_version": version.version,
                "what_was_checked": rule.title,
                "extracted_value": extracted_summary,
                "expected_requirement": version.updated_requirement,
                "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
                "status": status,
                "severity": rule.severity,
                "ocr_confidence": round(avg_conf, 3),
                "evidence_image_side": captured_sides[-1] if captured_sides else None,
                "explanation": explanation,
                "suggested_correction": version.correction_guidance if status != "passed" else "Declaration satisfies evaluated requirement.",
            })

    declaration_coverage = (
        round((len(covered_required_fields) / len(applicable_required_fields)) * 100.0, 1)
        if applicable_required_fields
        else 100.0
    )

    if potential_violations_count > 0:
        overall_status = "potential_violation"
    elif missing_evidence_count > 0 or unreadable_count > 0:
        overall_status = "missing_evidence"
    elif manual_review_count > 0:
        overall_status = "manual_review_required"
    else:
        overall_status = "passed_evaluated_checks"

    return {
        "overall_status": overall_status,
        "declaration_coverage": declaration_coverage,
        "summary": {
            "applicable_rules": applicable_rules_count,
            "passed": passed_count,
            "potential_violations": potential_violations_count,
            "missing_evidence": missing_evidence_count,
            "unreadable_information": unreadable_count,
            "manual_review_required": manual_review_count,
            "not_applicable": not_applicable_count,
        },
        "findings": findings,
        "disclaimer": EVALUATION_DISCLAIMER,
    }


def _parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    import re
    m = re.search(r"(\d+(?:\.\d+)?)", str(value).replace(",", ""))
    return float(m.group(1)) if m else None
