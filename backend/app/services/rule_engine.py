from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models import LegalRule, LegalRuleVersion

STANDARD_STATUS_MAP = {
    "passed": "PASS",
    "potential_violation": "FAIL",
    "missing_evidence": "NEEDS VERIFICATION",
    "unreadable_information": "NEEDS VERIFICATION",
    "manual_review_required": "NEEDS VERIFICATION",
    "not_applicable": "NOT APPLICABLE",
    "not_evaluated": "NOT EVALUATED",
    "measurement_required": "NOT EVALUATED",
}

DISPLAY_STATUS_MAP = {
    "passed": "Pass",
    "potential_violation": "Potential Non-Compliance",
    "missing_evidence": "Needs Verification",
    "unreadable_information": "Needs Verification",
    "manual_review_required": "Human Review Required",
    "not_applicable": "Not Applicable",
    "not_evaluated": "Measurement Required",
    "measurement_required": "Measurement Required",
}

_NON_ENFORCEABLE_LABELS = {"draft", "unverified_draft", "quarantined", "rejected"}
_FUTURE_LABELS = {"future", "published_not_yet_effective"}

_BIS_NOTIFIED_KEYWORDS = (
    "adapter", "adaptor", "charger", "power bank", "battery", "power supply",
    "smps", "router", "modem", "set top", "laptop", "tablet", "led lamp",
    "ups", "microwave", "induction",
)

_ALLERGEN_KEYWORDS = (
    "milk", "whey", "casein", "lactose", "butter", "cream", "cheese", "ghee",
    "wheat", "gluten", "barley", "rye", "oats",
    "soy", "soya", "soybean",
    "peanut", "groundnut", "almond", "cashew", "walnut", "hazelnut", "pistachio", "pecan", "tree nut",
    "egg", "fish", "shrimp", "prawn", "crab", "lobster", "sesame", "mustard", "sulphite",
)


def _to_standard_status(status: str) -> str:
    return STANDARD_STATUS_MAP.get(status, "NEEDS VERIFICATION")


def _to_display_status(status: str) -> str:
    return DISPLAY_STATUS_MAP.get(status, "Needs Verification")


EVALUATION_DISCLAIMER = (
    "Automated findings constitute a preliminary regulatory assessment and do not certify full legal compliance. "
    "OCR confidence is evaluated separately from legal validity, missing or unreadable photos are never treated as confirmed violations, "
    "and official portal verification or human inspector review is required where noted."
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
    "veg_non_veg": "Veg / Non-Veg Symbol or Declaration",
    "license_number": "FSSAI / BIS / CDSCO Registration No.",
}


def select_rule_version(rule: LegalRule, target_date: Optional[str] = None) -> Optional[LegalRuleVersion]:
    """
    Select the applicable rule version for a given target_date (YYYY-MM-DD) or today.
    Strictly excludes draft/quarantined versions and never activates future-effective amendments early.
    """
    versions = sorted(rule.versions, key=lambda v: v.effective_date or "9999-12-31")
    if not versions:
        return None

    approved_versions = [
        v for v in versions
        if (v.status_label not in _NON_ENFORCEABLE_LABELS)
        and (getattr(v, "human_review_status", "approved") not in ("quarantined", "rejected"))
    ]
    if not approved_versions:
        return None

    ref_date = target_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Eligible versions whose effective_date <= ref_date (and if omitted target_date, also not tagged future)
    if not target_date:
        eligible = [
            v for v in approved_versions
            if (v.status_label not in _FUTURE_LABELS) and (not v.effective_date or v.effective_date <= ref_date)
        ]
    else:
        eligible = [
            v for v in approved_versions
            if (not v.effective_date or v.effective_date <= ref_date)
        ]

    if not eligible:
        return None

    # Prefer latest active effective/historical/superseded version whose effective_date <= ref_date
    effective_exact = [v for v in eligible if v.status_label == "effective"]
    if not target_date and effective_exact:
        return effective_exact[-1]
    return eligible[-1]


def _is_non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip()) and val.strip().lower() not in {"none", "null", "n/a", "na", "-"}
    return True


def _build_finding(
    *,
    rule: LegalRule,
    version: Optional[LegalRuleVersion],
    status: str,
    extracted_value: Optional[str],
    expected_requirement: str,
    ocr_confidence: float,
    evidence_image_side: Optional[str],
    explanation: str,
    suggested_correction: str,
    supporting_evidence: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "rule_id": rule.id,
        "rule_code": rule.rule_code,
        "rule_version": version.version if version else "N/A",
        "government_authority": getattr(rule, "government_authority", None) or "Department of Consumer Affairs",
        "regulation_name": rule.regulation_name,
        "official_source_url": rule.official_source_url,
        "official_document_ref": (
            (getattr(version, "official_document_ref", None) if version else None)
            or getattr(rule, "official_document_ref", None)
        ),
        "what_was_checked": rule.title,
        "extracted_value": extracted_value,
        "expected_requirement": expected_requirement,
        "legal_reference": f"{rule.regulation_name} — {rule.clause_reference}",
        "supporting_evidence": supporting_evidence or (f"Physical {evidence_image_side} label capture" if evidence_image_side else "Declaration record"),
        "status": status,
        "compliance_status": _to_standard_status(status),
        "status_display": _to_display_status(status),
        "severity": rule.severity,
        "ocr_confidence": round(float(ocr_confidence or 0.0), 3),
        "evidence_image_side": evidence_image_side,
        "explanation": explanation,
        "suggested_correction": suggested_correction,
    }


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
    forensic_indicators: Optional[List[Dict[str, Any]]] = None,
    classification_confidence: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Deterministic, version-controlled regulatory evaluation engine grounded in official
    Government of India rules (Legal Metrology 2011 + Amendments, FSSAI 2020, Cosmetics 2020, BIS CRS).
    """
    ocr_confidences = ocr_confidences or {}
    captured_sides = [s.lower() for s in (captured_sides or [])]
    unreadable_fields = set(unreadable_fields or [])
    forensic_indicators = forensic_indicators or []

    cat_clean = (category or "").strip()
    cat_uncertain = (
        cat_clean in ("", "Unclassified", "Other packaged goods", "Unverified — Conflicting Identities")
        or (classification_confidence is not None and classification_confidence < 0.5)
    )

    rules = db.query(LegalRule).filter(LegalRule.is_active == True).order_by(LegalRule.id.asc()).all()  # noqa: E712

    findings: List[Dict[str, Any]] = []
    applicable_rules_count = 0
    passed_count = 0
    potential_violations_count = 0
    missing_evidence_count = 0
    unreadable_count = 0
    manual_review_count = 0
    not_applicable_count = 0
    not_evaluated_count = 0

    applicable_required_fields = set()
    covered_required_fields = set()

    has_rear_or_multi_view = any(s in captured_sides for s in ("back", "rear", "left", "right", "top", "bottom")) or len(captured_sides) >= 2
    ev_side = captured_sides[-1] if captured_sides else None

    for rule in rules:
        # Strictly exclude unverified, draft, or quarantined rules from legal compliance decisions
        if rule.verification_status != "verified" or getattr(rule, "human_review_status", "approved") in ("quarantined", "rejected", "pending_review"):
            continue

        version = select_rule_version(rule, rule_version_date)
        if not version:
            # Rule / amendment not effective on selected date
            latest_v = sorted(rule.versions, key=lambda v: v.effective_date or "9999-12-31")[-1] if rule.versions else None
            eff_date_note = f" (effective {latest_v.effective_date})" if latest_v and latest_v.effective_date else ""
            eff_msg = (
                f"Rule was not in force on {rule_version_date}{eff_date_note}."
                if rule_version_date
                else f"Published regulation/amendment is not yet in force{eff_date_note}."
            )
            findings.append(_build_finding(
                rule=rule,
                version=None,
                status="not_applicable",
                extracted_value=None,
                expected_requirement=rule.description,
                ocr_confidence=0.0,
                evidence_image_side=None,
                explanation=eff_msg,
                suggested_correction="No action required until official enforcement date.",
                supporting_evidence="Version timeline applicability check",
            ))
            not_applicable_count += 1
            continue

        # Category applicability
        cats = rule.applicable_categories or []
        cat_applies = (
            "ALL" in cats
            or (not cat_uncertain and cat_clean in cats)
            or (is_imported and "Imported commodities" in cats)
        )
        if not cat_applies:
            reason_cat = (
                f"Product category is not yet reliably confirmed ('{cat_clean or 'Unclassified'}'); sector-specific rules for {', '.join(cats)} cannot be applied blindly."
                if cat_uncertain
                else f"Regulation applies to {', '.join(cats)}, not '{cat_clean}'."
            )
            findings.append(_build_finding(
                rule=rule,
                version=version,
                status="not_applicable",
                extracted_value=None,
                expected_requirement=version.updated_requirement,
                ocr_confidence=0.0,
                evidence_image_side=None,
                explanation=reason_cat,
                suggested_correction="Not applicable to this product category.",
                supporting_evidence=f"Category filter ({cat_clean or 'Unclassified'})",
            ))
            not_applicable_count += 1
            continue

        pkg_chars = rule.package_characteristics or {}

        # Rule 3(a) Industrial / Institutional Exemption
        if is_industrial_or_institutional and pkg_chars.get("exempt_industrial_institutional"):
            findings.append(_build_finding(
                rule=rule,
                version=version,
                status="not_applicable",
                extracted_value=None,
                expected_requirement=version.updated_requirement,
                ocr_confidence=0.0,
                evidence_image_side=None,
                explanation="Exempt under Rule 3(a) for packages exclusively meant for industrial or institutional consumers.",
                suggested_correction="Ensure 'Not for Retail Sale / For Industrial Use Only' is printed when claiming exemption.",
                supporting_evidence="Rule 3(a) institutional package exemption",
            ))
            not_applicable_count += 1
            continue

        # Rule 26(a) <= 10g / 10ml Exemption
        if (
            net_quantity_grams_or_ml is not None
            and net_quantity_grams_or_ml <= 10.0
            and pkg_chars.get("exempt_under_10g_ml")
        ):
            findings.append(_build_finding(
                rule=rule,
                version=version,
                status="not_applicable",
                extracted_value=f"{net_quantity_grams_or_ml} g/ml",
                expected_requirement=version.updated_requirement,
                ocr_confidence=1.0,
                evidence_image_side=None,
                explanation="Exempt under Rule 26(a) / small-pack thresholds because net quantity is 10g/10ml or less.",
                suggested_correction="Small-pack exemption applies.",
                supporting_evidence=f"Declared net quantity {net_quantity_grams_or_ml} g/ml <= 10",
            ))
            not_applicable_count += 1
            continue

        # Rule 6(10) Country of Origin applies when imported
        if pkg_chars.get("requires_imported") and not is_imported and not _is_non_empty(declarations.get("importer_details")):
            findings.append(_build_finding(
                rule=rule,
                version=version,
                status="not_applicable",
                extracted_value=declarations.get("country_of_origin"),
                expected_requirement=version.updated_requirement,
                ocr_confidence=float(ocr_confidences.get("country_of_origin", 0.0)),
                evidence_image_side=None,
                explanation="Domestic commodity; Rule 6(10) Country of Origin applies specifically to imported packages.",
                suggested_correction="Recommended for e-commerce transparency.",
                supporting_evidence="Domestic manufacture check",
            ))
            not_applicable_count += 1
            continue

        # BIS CRS applicability: ONLY when product falls within notified electronics/IT QCO goods
        if pkg_chars.get("requires_bis_notified_electronics"):
            p_scope = f"{declarations.get('product_name') or ''} {declarations.get('category') or ''}".lower()
            is_notified_bis = any(kw in p_scope for kw in _BIS_NOTIFIED_KEYWORDS)
            if not is_notified_bis and not _is_non_empty(declarations.get("license_number")):
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="not_applicable" if p_scope.strip() else "missing_evidence",
                    extracted_value=None,
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=0.0,
                    evidence_image_side=ev_side,
                    explanation=(
                        "BIS Compulsory Registration Scheme (CRS) applies only to notified electronic/IT goods (e.g., chargers, power adapters, power banks). "
                        "No mandatory CRS trigger identified for this accessory."
                        if p_scope.strip()
                        else "Product name/type needed to confirm whether BIS CRS Compulsory Registration applies."
                    ),
                    suggested_correction="Verify whether the SKU falls under MeitY/BIS CRS Orders on crsbis.in.",
                    supporting_evidence="BIS CRS product scope check",
                ))
                if p_scope.strip():
                    not_applicable_count += 1
                else:
                    applicable_rules_count += 1
                    missing_evidence_count += 1
                continue

        # Allergen conditional rule (FSSAI Reg 5(14))
        conditions = version.validation_conditions or {}
        if conditions.get("conditional_on_allergen_ingredients"):
            ing_str = str(declarations.get("ingredients") or "").lower()
            if not ing_str.strip():
                applicable_rules_count += 1
                missing_evidence_count += 1
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="missing_evidence",
                    extracted_value=None,
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=0.0,
                    evidence_image_side=ev_side,
                    explanation="Ingredients list not yet captured; allergen obligation cannot be confirmed without readable ingredient evidence.",
                    suggested_correction="Capture rear ingredients panel to verify Regulation 5(14) allergen statement.",
                    supporting_evidence="Awaiting rear ingredients capture",
                ))
                continue
            detected_allergens = [kw for kw in _ALLERGEN_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", ing_str)]
            if not detected_allergens and not _is_non_empty(declarations.get("allergens")):
                not_applicable_count += 1
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="not_applicable",
                    extracted_value=None,
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=float(ocr_confidences.get("ingredients", 0.7)),
                    evidence_image_side=ev_side,
                    explanation="No major listed allergen keywords detected in captured ingredients text.",
                    suggested_correction="No separate allergen statement required unless trace cross-contamination exists.",
                    supporting_evidence="Ingredients text screened cleanly",
                ))
                continue

        # Rule IS applicable from this point onward
        applicable_rules_count += 1

        # Rule 7 Font Height / Physical PDP measurement
        if conditions.get("requires_physical_measurement"):
            not_evaluated_count += 1
            findings.append(_build_finding(
                rule=rule,
                version=version,
                status="not_evaluated",
                extracted_value=None,
                expected_requirement=version.updated_requirement,
                ocr_confidence=0.0,
                evidence_image_side=ev_side,
                explanation="Physical numeral height and Principal Display Panel (PDP) dimensions require calibrated physical measurement and cannot be determined solely from uncalibrated images.",
                suggested_correction=version.correction_guidance,
                supporting_evidence="Physical measurement required (uncalibrated image)",
            ))
            continue

        # Rule 18 MRP tampering / anti-over-stickering check
        if conditions.get("check_forensic_mrp_tamper"):
            mrp_val_raw = declarations.get("mrp")
            mrp_tampers = [
                fr for fr in forensic_indicators
                if str(fr.get("indicator_type") or "") in ("overlapping_sticker", "altered_text_ela")
                and float(fr.get("confidence", 0)) >= 0.55
            ]
            if mrp_tampers:
                manual_review_count += 1
                desc = mrp_tampers[0].get("description") or "Potential sticker overlay or altered text indicator detected near label pricing."
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="manual_review_required",
                    extracted_value=str(mrp_val_raw) if mrp_val_raw else None,
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=float(ocr_confidences.get("mrp", 0.5)),
                    evidence_image_side=ev_side,
                    explanation=f"Label forensics flagged potential tampering ({desc}). Physical inspector examination required under Rule 18.",
                    suggested_correction=version.correction_guidance,
                    supporting_evidence="ELA / Overlay forensic finding",
                ))
            elif _is_non_empty(mrp_val_raw):
                passed_count += 1
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="passed",
                    extracted_value=str(mrp_val_raw),
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=float(ocr_confidences.get("mrp", 0.85)),
                    evidence_image_side=ev_side,
                    explanation=f"Printed MRP ({mrp_val_raw}) appears intact with no automated over-stickering anomaly.",
                    suggested_correction="MRP conforms to Rule 18 visibility criteria.",
                    supporting_evidence=f"Physical label MRP ({mrp_val_raw}) + forensic screening",
                ))
            else:
                missing_evidence_count += 1
                findings.append(_build_finding(
                    rule=rule,
                    version=version,
                    status="missing_evidence",
                    extracted_value=None,
                    expected_requirement=version.updated_requirement,
                    ocr_confidence=0.0,
                    evidence_image_side=ev_side,
                    explanation="MRP block photo required to inspect for over-stickering or alteration under Rule 18.",
                    suggested_correction="Capture a glare-free close-up of the printed MRP area.",
                    supporting_evidence="Awaiting MRP close-up image",
                ))
            continue

        req_fields = conditions.get("required_fields", [])
        any_of_fields = conditions.get("require_any_of", [])
        fields_to_track = req_fields if req_fields else any_of_fields
        for fk in fields_to_track:
            applicable_required_fields.add(fk)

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
                elif conditions.get("require_address_if_not_exempt") and not _is_non_empty(declarations.get("manufacturer_address")) and not _is_non_empty(declarations.get("packer_details")) and not _is_non_empty(declarations.get("importer_details")):
                    if not has_rear_or_multi_view and captured_sides:
                        status = "missing_evidence"
                        missing_evidence_count += 1
                        explanation = "Manufacturer name found, but complete postal address is missing on captured view. Capture rear/side label to verify."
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
                explanation = f"None of the required declarations ({', '.join(FIELD_LABELS.get(f, f) for f in any_of_fields)}) were detected on the inspected labels."

            findings.append(_build_finding(
                rule=rule,
                version=version,
                status=status,
                extracted_value=extracted_summary,
                expected_requirement=version.updated_requirement,
                ocr_confidence=avg_conf,
                evidence_image_side=ev_side,
                explanation=explanation,
                suggested_correction=version.correction_guidance if status != "passed" else "Declaration satisfies evaluated requirement.",
            ))

        else:
            missing_fks = [fk for fk in req_fields if not _is_non_empty(declarations.get(fk))]
            present_fks = [fk for fk in req_fields if _is_non_empty(declarations.get(fk))]
            for fk in present_fks:
                covered_required_fields.add(fk)

            unreadable_fks = [fk for fk in missing_fks if fk in unreadable_fields]
            confs = [float(ocr_confidences.get(fk, 0.8 if fk in present_fks else 0.0)) for fk in req_fields]
            avg_conf = sum(confs) / len(confs) if confs else 0.0
            extracted_summary = "; ".join(f"{FIELD_LABELS.get(fk, fk)}: {declarations.get(fk)}" for fk in present_fks) if present_fks else None

            if not missing_fks:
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
                        explanation = f"Unit '{unit}' is non-standard under Legal Metrology. Expected SI units: {', '.join(sorted(allowed_units))}."
                    else:
                        status = "passed"
                        passed_count += 1
                        explanation = f"Net quantity declared in standard SI units: {declarations.get('net_quantity')} {unit}".strip()
                elif avg_conf < 0.45 and any(fk in ocr_confidences for fk in present_fks):
                    status = "manual_review_required"
                    manual_review_count += 1
                    explanation = f"Extracted value ({extracted_summary}) has low OCR confidence ({avg_conf:.0%}); human review recommended."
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
                explanation = f"Missing {', '.join(FIELD_LABELS.get(f, f) for f in missing_fks)} on captured {', '.join(captured_sides)} view(s). Capture rear/side labels to verify."
            elif not captured_sides and not declarations:
                status = "missing_evidence"
                missing_evidence_count += 1
                explanation = "No label images or declarations provided yet."
            else:
                status = "potential_violation"
                potential_violations_count += 1
                explanation = f"Missing mandatory declaration(s): {', '.join(FIELD_LABELS.get(f, f) for f in missing_fks)}."

            findings.append(_build_finding(
                rule=rule,
                version=version,
                status=status,
                extracted_value=extracted_summary,
                expected_requirement=version.updated_requirement,
                ocr_confidence=avg_conf,
                evidence_image_side=ev_side,
                explanation=explanation,
                suggested_correction=version.correction_guidance if status != "passed" else "Declaration satisfies evaluated requirement.",
            ))

    declaration_coverage = (
        round((len(covered_required_fields) / len(applicable_required_fields)) * 100.0, 1)
        if applicable_required_fields
        else 100.0
    )

    if potential_violations_count > 0:
        overall_status = "potential_violation"
    elif missing_evidence_count > 0 or unreadable_count > 0 or not_evaluated_count > 0:
        # Never report overall compliance pass if mandatory/measurement checks remain unresolved!
        if missing_evidence_count > 0 or unreadable_count > 0:
            overall_status = "missing_evidence"
        elif manual_review_count > 0:
            overall_status = "manual_review_required"
        else:
            overall_status = "passed_evaluated_checks"
    elif manual_review_count > 0:
        overall_status = "manual_review_required"
    else:
        overall_status = "passed_evaluated_checks"

    # Wait: if NOT ALL applicable rules passed (e.g., cat_uncertain), never declare unconditional pass
    if cat_uncertain and overall_status == "passed_evaluated_checks":
        overall_status = "manual_review_required"

    needs_ver_count = missing_evidence_count + unreadable_count + manual_review_count
    score_explanation = (
        f"Evaluated {applicable_rules_count} applicable rules: "
        f"{passed_count} Pass, {potential_violations_count} Potential Non-Compliance, "
        f"{needs_ver_count} Needs Verification / Human Review, {not_evaluated_count} Measurement Required. "
        f"{declaration_coverage}% of tracked required declarations have physical/evidence support. "
        f"{EVALUATION_DISCLAIMER}"
    )

    return {
        "overall_status": overall_status,
        "category_evaluated": cat_clean or "Unclassified",
        "classification_uncertain": cat_uncertain,
        "declaration_coverage": declaration_coverage,
        "evidence_supported_pct": declaration_coverage,
        "score_explanation": score_explanation,
        "summary": {
            "applicable_rules": applicable_rules_count,
            "passed": passed_count,
            "potential_violations": potential_violations_count,
            "missing_evidence": missing_evidence_count,
            "unreadable_information": unreadable_count,
            "manual_review_required": manual_review_count,
            "not_applicable": not_applicable_count,
            "not_evaluated": not_evaluated_count,
            "PASS": passed_count,
            "FAIL": potential_violations_count,
            "NEEDS VERIFICATION": needs_ver_count,
            "NOT APPLICABLE": not_applicable_count,
            "NOT EVALUATED": not_evaluated_count,
        },
        "findings": findings,
        "disclaimer": EVALUATION_DISCLAIMER,
    }


def _parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"(\d+(?:\.\d+)?)", str(value).replace(",", ""))
    return float(m.group(1)) if m else None
