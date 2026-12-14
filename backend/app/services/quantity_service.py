import re
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.models import (
    Investigation,
    ProductKnowledgeEntry,
    QuantityMeasurement,
)
from app.services.gtin_validation_service import validate_and_normalize_gtin

QUANTITY_DISCLAIMER = (
    "Formal legal quantity verification under the Legal Metrology (Packaged Commodities) Rules, 2011 "
    "requires calibrated verification instruments and prescribed statistical sampling procedures (Second Schedule). "
    "Single-package measurements are preliminary checks and do not by themselves establish entire batch compliance."
)

SUPPORTED_UNITS = {"g", "kg", "ml", "L", "units", "pcs"}

_UNIT_CANON_MAP = {
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "ml": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "l": "L",
    "lt": "L",
    "ltr": "L",
    "litre": "L",
    "litres": "L",
    "liter": "L",
    "liters": "L",
    "unit": "units",
    "units": "units",
    "pc": "pcs",
    "pcs": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
}


def canonicalize_quantity_unit(unit: Optional[str]) -> Optional[str]:
    if not unit:
        return None
    u = str(unit).strip().lower()
    return _UNIT_CANON_MAP.get(u)


def parse_declared_quantity(raw_qty: Any, raw_unit: Optional[str] = None) -> Dict[str, Any]:
    """
    Parse quantity declarations such as '400 g', '400g', '400 g e', '1.5 kg', '30 ml', '1 L', '1 unit', '12 pcs'.
    """
    if raw_qty is None:
        return {"value": None, "unit": canonicalize_quantity_unit(raw_unit), "supported": False, "raw": None}

    if isinstance(raw_qty, (int, float)):
        u = canonicalize_quantity_unit(raw_unit) or "g"
        val = float(raw_qty)
        return {"value": val if val > 0 else None, "unit": u, "supported": val > 0 and u in SUPPORTED_UNITS, "raw": f"{raw_qty} {u}".strip()}

    s = re.sub(r"\s+e\b\.?$", "", str(raw_qty).strip(), flags=re.IGNORECASE).strip()
    if not s:
        return {"value": None, "unit": canonicalize_quantity_unit(raw_unit), "supported": False, "raw": None}

    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(grams?|gms?|gm|g|kilograms?|kgs?|kg|millilitres?|milliliters?|ml|litres?|liters?|ltr|lt|l|pcs?|pieces?|units?)\b",
        s,
        flags=re.IGNORECASE,
    )
    if m:
        val = float(m.group(1))
        unit = canonicalize_quantity_unit(m.group(2))
        return {
            "value": val if val > 0 else None,
            "unit": unit,
            "supported": bool(val > 0 and unit in SUPPORTED_UNITS),
            "raw": s,
        }

    # Numeric only + optional raw_unit fallback
    m_num = re.fullmatch(r"(\d+(?:\.\d+)?)", s)
    if m_num:
        val = float(m_num.group(1))
        unit = canonicalize_quantity_unit(raw_unit)
        return {
            "value": val if val > 0 else None,
            "unit": unit,
            "supported": bool(val > 0 and unit in SUPPORTED_UNITS),
            "raw": s,
        }

    return {"value": None, "unit": None, "supported": False, "raw": s}


def _to_base_unit_value(value: float, unit: str) -> Tuple[float, str]:
    cu = canonicalize_quantity_unit(unit)
    if cu == "kg":
        return value * 1000.0, "g"
    if cu == "g":
        return value, "g"
    if cu == "L":
        return value * 1000.0, "ml"
    if cu == "ml":
        return value, "ml"
    if cu in ("units", "pcs"):
        return value, cu
    raise ValueError(f"Unsupported measurement unit: {unit!r}")


def compute_mpe_tolerance_grams_ml(declared_base: float) -> float:
    """
    Maximum Permissible Error (MPE) under Legal Metrology (Packaged Commodities) Rules, 2011
    First Schedule (for weight/volume classes in g/ml).
    """
    if declared_base <= 50:
        return round(declared_base * 0.09, 3)
    if declared_base <= 100:
        return 4.5
    if declared_base <= 200:
        return round(declared_base * 0.045, 3)
    if declared_base <= 300:
        return 9.0
    if declared_base <= 500:
        return round(declared_base * 0.03, 3)
    if declared_base <= 1000:
        return 15.0
    if declared_base <= 10000:
        return round(declared_base * 0.015, 3)
    if declared_base <= 15000:
        return 150.0
    return round(declared_base * 0.01, 3)


def verify_physical_quantity(
    declared_net_quantity: float,
    measurement_unit: str,
    measured_gross_weight: Optional[float] = None,
    packaging_tare_weight: Optional[float] = None,
    measured_net_weight: Optional[float] = None,
    instrument_details: Optional[str] = None,
    measurement_uncertainty: Optional[float] = None,
    measurement_basis: Optional[str] = None,
    volume_density_g_per_ml: Optional[float] = None,
) -> Dict[str, Any]:
    if declared_net_quantity is None or float(declared_net_quantity) <= 0:
        raise ValueError("Declared net quantity must be greater than zero.")
    declared_net_quantity = float(declared_net_quantity)

    unit_canon = canonicalize_quantity_unit(measurement_unit)
    if not unit_canon or unit_canon not in SUPPORTED_UNITS:
        raise ValueError("Invalid measurement unit. Supported units: g, kg, ml, L, units, pcs.")

    if measurement_uncertainty is not None:
        if float(measurement_uncertainty) < 0:
            raise ValueError("Measurement uncertainty cannot be negative.")
        unc_val: Optional[float] = float(measurement_uncertainty)
    else:
        unc_val = None

    if measured_gross_weight is not None and float(measured_gross_weight) < 0:
        raise ValueError("Gross weight cannot be negative.")
    if packaging_tare_weight is not None and float(packaging_tare_weight) < 0:
        raise ValueError("Tare weight cannot be negative.")
    if measured_net_weight is not None and float(measured_net_weight) < 0:
        raise ValueError("Direct net measurement cannot be negative.")
    if volume_density_g_per_ml is not None and float(volume_density_g_per_ml) <= 0:
        raise ValueError("Documented density conversion must be greater than zero (g/ml).")

    has_gross = measured_gross_weight is not None
    has_tare = packaging_tare_weight is not None
    if has_gross != has_tare and measured_net_weight is None:
        raise ValueError("Provide both Gross Weight and Tare Weight, or provide Direct Net Measurement.")

    if has_gross and has_tare:
        g_val = float(measured_gross_weight)
        t_val = float(packaging_tare_weight)
        if t_val > g_val:
            raise ValueError("Tare weight cannot exceed gross weight.")
        gross_minus_tare = round(g_val - t_val, 4)
        if measured_net_weight is not None:
            dn_val = float(measured_net_weight)
            tol_check = max(0.05, float(unc_val or 0.0))
            if abs(dn_val - gross_minus_tare) > tol_check:
                raise ValueError(
                    f"Contradictory inputs: Direct Net ({dn_val} {unit_canon}) differs from "
                    f"Gross - Tare ({gross_minus_tare} {unit_canon})."
                )
            raw_measured = dn_val
        else:
            raw_measured = gross_minus_tare
    elif measured_net_weight is not None:
        raw_measured = float(measured_net_weight)
    else:
        raise ValueError("Physical measurement required: provide Gross and Tare weights or Direct Net measurement.")

    declared_base, base_unit = _to_base_unit_value(declared_net_quantity, unit_canon)
    basis_norm = (measurement_basis or "").strip().lower()
    if not basis_norm:
        if unit_canon in ("units", "pcs"):
            basis_norm = "gravimetric" if (has_gross and has_tare and measured_net_weight is None) else "count"
        elif unit_canon in ("ml", "L"):
            basis_norm = "volumetric"
        else:
            basis_norm = "gravimetric"

    density_applied = False
    uncertainty_base = 0.0
    if unc_val is not None:
        uncertainty_base, _ = _to_base_unit_value(unc_val, unit_canon) if unit_canon in ("kg", "L") else (unc_val, base_unit)

    # Discrete count products ('units', 'pcs')
    if unit_canon in ("units", "pcs"):
        if basis_norm == "gravimetric":
            return {
                "declared_net_quantity": declared_net_quantity,
                "measurement_unit": unit_canon,
                "base_unit": base_unit,
                "declared_base_value": round(declared_base, 3),
                "measured_net_weight": raw_measured,
                "actual_net_quantity": None,
                "measured_base_value": None,
                "absolute_difference": 0.0,
                "quantity_shortage": 0.0,
                "shortage_percentage": 0.0,
                "percentage_difference": 0.0,
                "applicable_tolerance": None,
                "is_within_tolerance": None,
                "evaluation_status": "Not Applicable",
                "status_label": "not_applicable",
                "applicable_rule": "Legal Metrology (Packaged Commodities) Rules, 2011 — Net Quantity by Number (Rule 6 / Rule 12)",
                "measurement_evidence": "Gravimetric Gross/Tare scale weight cannot establish discrete unit count without direct count verification.",
                "measurement_basis": basis_norm,
                "density_conversion_applied": False,
                "volume_density_g_per_ml": None,
                "instrument_details": (instrument_details or "").strip() or "Not specified",
                "measurement_uncertainty": unc_val,
                "hardware_integration_status": "Manual entry active; Bluetooth / ESP32 / HX711 scale bridge ready for hardware pairing.",
                "disclaimer": QUANTITY_DISCLAIMER,
            }

        actual_base = round(raw_measured, 3)
        shortage = round(declared_base - actual_base, 3)
        abs_diff = round(actual_base - declared_base, 3)
        pct_shortage = round((shortage / declared_base) * 100.0, 2) if declared_base > 0 else 0.0
        pct_diff = round((abs_diff / declared_base) * 100.0, 2) if declared_base > 0 else 0.0
        is_fractional = abs(actual_base - round(actual_base)) > 1e-6
        if is_fractional:
            ev_status = "Needs Verification"
            within = None
        elif shortage > 0:
            ev_status = "Outside Tolerance"
            within = False
        else:
            ev_status = "Within Tolerance"
            within = True
        return {
            "declared_net_quantity": declared_net_quantity,
            "measurement_unit": unit_canon,
            "base_unit": base_unit,
            "declared_base_value": round(declared_base, 3),
            "measured_net_weight": raw_measured,
            "actual_net_quantity": actual_base,
            "measured_base_value": actual_base,
            "absolute_difference": abs_diff,
            "quantity_shortage": shortage,
            "shortage_percentage": pct_shortage,
            "percentage_difference": pct_diff,
            "applicable_tolerance": 0.0,
            "is_within_tolerance": within,
            "evaluation_status": ev_status,
            "status_label": ev_status.lower().replace(" ", "_"),
            "applicable_rule": "Legal Metrology (Packaged Commodities) Rules, 2011 — Net Quantity by Number (Zero Shortfall Tolerance)",
            "measurement_evidence": f"Direct count measurement ({actual_base:g} {base_unit}) compared to declared {declared_base:g} {base_unit}. First Schedule mass MPE table N/A for discrete counts.",
            "measurement_basis": "count",
            "density_conversion_applied": False,
            "volume_density_g_per_ml": None,
            "instrument_details": (instrument_details or "").strip() or "Visual / Physical Count",
            "measurement_uncertainty": unc_val,
            "hardware_integration_status": "Manual entry active; Bluetooth / ESP32 / HX711 scale bridge ready for hardware pairing.",
            "disclaimer": QUANTITY_DISCLAIMER,
        }

    # Volume products ('ml', 'L'): prevent naive mass-to-volume comparison unless volumetric or documented density provided
    if unit_canon in ("ml", "L"):
        if basis_norm == "gravimetric":
            if volume_density_g_per_ml is not None:
                dens = float(volume_density_g_per_ml)
                # When gravimetrically weighing a liquid product, user input in grams converts cleanly via density (g/ml)
                mass_g = raw_measured * 1000.0 if unit_canon == "L" and raw_measured < 20 else raw_measured
                measured_base = round(mass_g / dens, 3)
                measured_in_unit = round(measured_base / 1000.0, 4) if unit_canon == "L" else measured_base
                density_applied = True
                evidence_note = (
                    f"Gravimetric mass ({mass_g:g} g) converted to volume ({measured_base:g} ml) using "
                    f"documented liquid density {dens:g} g/ml."
                )
            else:
                return {
                    "declared_net_quantity": declared_net_quantity,
                    "measurement_unit": unit_canon,
                    "base_unit": base_unit,
                    "declared_base_value": round(declared_base, 3),
                    "measured_net_weight": raw_measured,
                    "actual_net_quantity": None,
                    "measured_base_value": None,
                    "absolute_difference": 0.0,
                    "quantity_shortage": 0.0,
                    "shortage_percentage": 0.0,
                    "percentage_difference": 0.0,
                    "applicable_tolerance": compute_mpe_tolerance_grams_ml(declared_base),
                    "is_within_tolerance": None,
                    "evaluation_status": "Needs Verification",
                    "status_label": "needs_verification",
                    "applicable_rule": "Legal Metrology (Packaged Commodities) Rules, 2011 — First Schedule Liquid Volume Verification",
                    "measurement_evidence": (
                        "Scale mass was entered for a volume-declared commodity (ml/L) without a documented density (g/ml). "
                        "Mass and volume cannot be compared directly; enter calibrated volumetric reading or documented density."
                    ),
                    "measurement_basis": "gravimetric",
                    "density_conversion_applied": False,
                    "volume_density_g_per_ml": None,
                    "instrument_details": (instrument_details or "").strip() or "Not specified",
                    "measurement_uncertainty": unc_val,
                    "hardware_integration_status": "Manual entry active; Bluetooth / ESP32 / HX711 scale bridge ready for hardware pairing.",
                    "disclaimer": QUANTITY_DISCLAIMER,
                }
        else:
            measured_base, _ = _to_base_unit_value(raw_measured, unit_canon)
            measured_in_unit = raw_measured
            evidence_note = f"Volumetric measurement ({measured_base:g} ml) compared against declared {declared_base:g} ml."
    else:
        # Mass products ('g', 'kg')
        measured_base, _ = _to_base_unit_value(raw_measured, unit_canon)
        measured_in_unit = raw_measured
        if has_gross and has_tare:
            evidence_note = (
                f"Gravimetric net weight = Gross ({float(measured_gross_weight):g} {unit_canon}) - "
                f"Tare ({float(packaging_tare_weight):g} {unit_canon}) = {measured_in_unit:g} {unit_canon} ({measured_base:g} g)."
            )
        else:
            evidence_note = f"Direct net weight measurement ({measured_in_unit:g} {unit_canon} / {measured_base:g} g)."

    shortage = round(declared_base - measured_base, 3)
    abs_diff = round(measured_base - declared_base, 3)
    pct_shortage = round((shortage / declared_base) * 100.0, 2) if declared_base > 0 else 0.0
    pct_diff = round((abs_diff / declared_base) * 100.0, 2) if declared_base > 0 else 0.0
    tolerance = compute_mpe_tolerance_grams_ml(declared_base)

    shortfall = max(0.0, shortage)
    if shortfall > tolerance + uncertainty_base:
        eval_status = "Outside Tolerance"
        within: Optional[bool] = False
    elif uncertainty_base > 0 and shortfall > max(0.0, tolerance - uncertainty_base) and shortfall <= tolerance + uncertainty_base and shortfall > tolerance:
        eval_status = "Needs Verification"
        within = None
    elif shortfall > tolerance:
        eval_status = "Outside Tolerance"
        within = False
    else:
        eval_status = "Within Tolerance"
        within = True

    return {
        "declared_net_quantity": declared_net_quantity,
        "measurement_unit": unit_canon,
        "base_unit": base_unit,
        "declared_base_value": round(declared_base, 3),
        "measured_net_weight": round(measured_in_unit, 4),
        "actual_net_quantity": round(measured_base, 3),
        "measured_base_value": round(measured_base, 3),
        "absolute_difference": abs_diff,
        "quantity_shortage": shortage,
        "shortage_percentage": pct_shortage,
        "percentage_difference": pct_diff,
        "applicable_tolerance": tolerance,
        "is_within_tolerance": within,
        "evaluation_status": eval_status,
        "status_label": eval_status.lower().replace(" ", "_"),
        "applicable_rule": "Legal Metrology (Packaged Commodities) Rules, 2011 — First Schedule (Maximum Permissible Error)",
        "measurement_evidence": evidence_note,
        "measurement_basis": basis_norm,
        "density_conversion_applied": density_applied,
        "volume_density_g_per_ml": volume_density_g_per_ml,
        "instrument_details": (instrument_details or "").strip() or "Not specified",
        "measurement_uncertainty": unc_val,
        "hardware_integration_status": "Manual entry active; Bluetooth / ESP32 / HX711 scale bridge ready for hardware pairing.",
        "disclaimer": QUANTITY_DISCLAIMER,
    }


def _serialize_measurement_row(qm: QuantityMeasurement) -> Dict[str, Any]:
    payload = qm.evaluation_payload if isinstance(qm.evaluation_payload, dict) else {}
    eval_status = qm.evaluation_status or (
        "Within Tolerance" if qm.is_within_tolerance is True else ("Outside Tolerance" if qm.is_within_tolerance is False else "Needs Verification")
    )
    base_unit = payload.get("base_unit") or ("g" if canonicalize_quantity_unit(qm.measurement_unit) == "kg" else ("ml" if canonicalize_quantity_unit(qm.measurement_unit) == "L" else canonicalize_quantity_unit(qm.measurement_unit) or qm.measurement_unit))
    declared_base, _ = _to_base_unit_value(qm.declared_net_quantity, canonicalize_quantity_unit(qm.measurement_unit) or "g")
    measured_base = payload.get("measured_base_value")
    if measured_base is None and qm.measured_net_weight is not None:
        try:
            measured_base, _ = _to_base_unit_value(qm.measured_net_weight, canonicalize_quantity_unit(qm.measurement_unit) or "g")
        except Exception:
            measured_base = qm.measured_net_weight

    shortage = qm.quantity_shortage
    if shortage is None and declared_base is not None and measured_base is not None:
        shortage = round(float(declared_base) - float(measured_base), 3)
    pct_shortage = payload.get("shortage_percentage")
    if pct_shortage is None and shortage is not None and declared_base:
        pct_shortage = round((float(shortage) / float(declared_base)) * 100.0, 2)

    return {
        "measurement_id": qm.id,
        "investigation_id": qm.investigation_id,
        "product_identifier": qm.product_identifier,
        "declared_net_quantity": qm.declared_net_quantity,
        "declaration_source": qm.declaration_source or "Saved measurement",
        "measurement_unit": canonicalize_quantity_unit(qm.measurement_unit) or qm.measurement_unit,
        "base_unit": base_unit,
        "declared_base_value": round(float(declared_base), 3) if declared_base is not None else None,
        "measured_gross_weight": qm.measured_gross_weight,
        "packaging_tare_weight": qm.packaging_tare_weight,
        "measured_net_weight": qm.measured_net_weight,
        "actual_net_quantity": round(float(measured_base), 3) if measured_base is not None else None,
        "measured_base_value": round(float(measured_base), 3) if measured_base is not None else None,
        "volume_density_g_per_ml": qm.volume_density_g_per_ml,
        "absolute_difference": qm.absolute_difference,
        "quantity_shortage": shortage,
        "shortage_percentage": pct_shortage,
        "percentage_difference": qm.percentage_difference,
        "applicable_tolerance": qm.applicable_tolerance,
        "is_within_tolerance": qm.is_within_tolerance,
        "evaluation_status": eval_status,
        "applicable_rule": qm.applicable_rule or "Legal Metrology (Packaged Commodities) Rules, 2011 — First Schedule (Maximum Permissible Error)",
        "measurement_evidence": qm.measurement_evidence or payload.get("measurement_evidence"),
        "measurement_basis": payload.get("measurement_basis"),
        "density_conversion_applied": bool(payload.get("density_conversion_applied")),
        "instrument_details": qm.instrument_details,
        "measurement_uncertainty": qm.measurement_uncertainty,
        "disclaimer": qm.disclaimer,
        "created_at": qm.created_at.isoformat() if qm.created_at else None,
    }


def resolve_investigation_quantity_context(inv: Investigation, db: Session) -> Dict[str, Any]:
    """
    Build authoritative product identity, declared net quantity, declaration provenance,
    and saved physical measurement state strictly for a single investigation ID.
    Never supplies fabricated default weights or measurements from another investigation.
    """
    decls_map = {d.field_key: d.extracted_value for d in inv.declarations}
    latest_bc = inv.barcode_lookups[-1] if inv.barcode_lookups else None
    latest_ecom = inv.ecommerce_evidences[-1] if inv.ecommerce_evidences else None
    latest_rec = inv.receipts[-1] if inv.receipts else None

    bc_raw_payload = (latest_bc.raw_payload if latest_bc and isinstance(latest_bc.raw_payload, dict) else {}) or {}
    bc_profile = (bc_raw_payload.get("profile") if isinstance(bc_raw_payload.get("profile"), dict) else {}) or {}
    bc_basic = (bc_profile.get("basic") if isinstance(bc_profile.get("basic"), dict) else {}) or {}
    bc_conflict = bool(bc_profile.get("identity_conflict"))

    barcode = inv.barcode or (inv.product.barcode if inv.product else None) or (latest_bc.barcode if latest_bc else None)

    kb_entry: Optional[ProductKnowledgeEntry] = None
    if barcode:
        norm = validate_and_normalize_gtin(barcode)
        gtin14 = norm.get("gtin_14")
        kb_q = db.query(ProductKnowledgeEntry).filter(
            (ProductKnowledgeEntry.barcode == barcode)
            | ((ProductKnowledgeEntry.gtin_14 == gtin14) if gtin14 else False)
        ).first()
        if kb_q and not str(kb_q.verification_status or "").startswith("quarantined"):
            kb_entry = kb_q

    product_name = (
        decls_map.get("product_name")
        or (inv.product.name if inv.product else None)
        or (None if bc_conflict else (bc_basic.get("product_name") or (latest_bc.product_name if latest_bc else None)))
        or (kb_entry.product_name if kb_entry else None)
        or inv.title
    )
    if product_name in ("Product not yet identified", "Product identity requires verification"):
        product_name = inv.title

    brand = (
        decls_map.get("brand_name")
        or (inv.product.brand if inv.product else None)
        or (None if bc_conflict else (bc_basic.get("brand") or (latest_bc.brand if latest_bc else None)))
        or (kb_entry.brand if kb_entry else None)
    )

    front_imgs = [im for im in inv.images if im.side == "front"]
    image_url = None
    if front_imgs:
        from pathlib import Path
        image_url = f"/api/files/uploads/{Path(front_imgs[-1].file_path).name}"
    elif not bc_conflict and bc_basic.get("image_front_url"):
        image_url = bc_basic.get("image_front_url")
    elif not bc_conflict and bc_raw_payload.get("image_url"):
        image_url = bc_raw_payload.get("image_url")
    elif kb_entry and kb_entry.image_front_url:
        image_url = kb_entry.image_front_url

    # Determine declared quantity with strict source priority (Physical declaration > online/reference)
    declared_raw = None
    declared_unit_hint = decls_map.get("unit_of_measurement")
    declaration_source = "Unavailable — enter declared quantity"
    is_verified_declaration = False

    if decls_map.get("net_quantity"):
        declared_raw = decls_map["net_quantity"]
        declaration_source = "Physical packaging declaration (OCR / verified label)"
        is_verified_declaration = True
    elif latest_bc and not bc_conflict and (bc_basic.get("net_quantity") or latest_bc.quantity):
        declared_raw = bc_basic.get("net_quantity") or latest_bc.quantity
        src_lbl = latest_bc.source_name or "Barcode Database"
        declaration_source = f"Unverified online reference ({src_lbl})"
        is_verified_declaration = False
    elif kb_entry and kb_entry.net_quantity:
        declared_raw = kb_entry.net_quantity
        if kb_entry.is_manufacturer_catalog or kb_entry.verification_status == "manufacturer_provided":
            declaration_source = "Manufacturer Catalog reference"
            is_verified_declaration = True
        else:
            declaration_source = "Unverified online reference (Knowledge Base)"
            is_verified_declaration = False
    elif latest_ecom and latest_ecom.listed_net_quantity:
        declared_raw = latest_ecom.listed_net_quantity
        declaration_source = f"Unverified online reference ({latest_ecom.platform_name})"
        is_verified_declaration = False
    elif latest_rec and latest_rec.quantity:
        declared_raw = latest_rec.quantity
        declaration_source = f"Unverified reference (Receipt: {latest_rec.retailer_name})"
        is_verified_declaration = False
    elif inv.product and inv.product.variants:
        v0 = inv.product.variants[0]
        if v0.net_quantity_value:
            declared_raw = f"{v0.net_quantity_value:g} {v0.net_quantity_unit or 'g'}"
            declaration_source = "Product registry record (unverified on current package)"
            is_verified_declaration = False

    parsed_decl = parse_declared_quantity(declared_raw, declared_unit_hint)

    # Saved QuantityMeasurement records strictly for THIS investigation_id (newest first)
    saved_rows: List[QuantityMeasurement] = (
        db.query(QuantityMeasurement)
        .filter(QuantityMeasurement.investigation_id == inv.id)
        .order_by(QuantityMeasurement.created_at.desc(), QuantityMeasurement.id.desc())
        .all()
    )
    history = [_serialize_measurement_row(r) for r in saved_rows]
    latest_measurement = history[0] if history else None

    if latest_measurement:
        measurement_status = latest_measurement["evaluation_status"]
    else:
        measurement_status = "Measurement Required"

    return {
        "investigation_id": inv.id,
        "investigation_code": inv.investigation_code,
        "title": inv.title,
        "is_demo": bool(inv.is_demo),
        "demo_scenario": inv.demo_scenario,
        "product": {
            "product_name": product_name,
            "brand": brand,
            "barcode": barcode,
            "image_url": image_url,
            "declared_quantity_raw": parsed_decl.get("raw"),
            "declared_net_quantity": parsed_decl.get("value"),
            "declared_unit": parsed_decl.get("unit"),
            "declaration_source": declaration_source,
            "is_verified_declaration": is_verified_declaration,
        },
        "has_measurement": latest_measurement is not None,
        "measurement_status": measurement_status,
        "latest_measurement": latest_measurement,
        "measurements_history": history,
    }
