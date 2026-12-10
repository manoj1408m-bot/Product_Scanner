from typing import Any, Dict, Optional

QUANTITY_DISCLAIMER = (
    "Formal legal quantity verification under the Legal Metrology (Packaged Commodities) Rules, 2011 "
    "requires calibrated verification instruments and prescribed statistical sampling procedures (Second Schedule). "
    "Single-unit manual entries are preliminary checks only."
)


def _to_base_grams_or_ml(value: float, unit: str) -> tuple[float, str]:
    u = unit.strip().lower()
    if u == "kg":
        return value * 1000.0, "g"
    if u == "l":
        return value * 1000.0, "ml"
    return value, u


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
    measurement_uncertainty: Optional[float] = 0.5,
) -> Dict[str, Any]:
    if measured_net_weight is None:
        if measured_gross_weight is not None and packaging_tare_weight is not None:
            measured_net_weight = round(measured_gross_weight - packaging_tare_weight, 4)
        else:
            raise ValueError("Provide either measured_net_weight or both measured_gross_weight and packaging_tare_weight.")

    declared_base, base_unit = _to_base_grams_or_ml(declared_net_quantity, measurement_unit)
    measured_base, _ = _to_base_grams_or_ml(measured_net_weight, measurement_unit)

    abs_diff = round(measured_base - declared_base, 3)
    pct_diff = round((abs_diff / declared_base) * 100.0, 2) if declared_base > 0 else 0.0
    tolerance = compute_mpe_tolerance_grams_ml(declared_base)

    # Deficiency (negative diff exceeding MPE) indicates short-weight risk
    shortfall = max(0.0, -abs_diff)
    within_tolerance = shortfall <= tolerance

    return {
        "declared_net_quantity": declared_net_quantity,
        "measurement_unit": measurement_unit,
        "base_unit": base_unit,
        "declared_base_value": round(declared_base, 3),
        "measured_net_weight": measured_net_weight,
        "measured_base_value": round(measured_base, 3),
        "absolute_difference": abs_diff,
        "percentage_difference": pct_diff,
        "applicable_tolerance": tolerance,
        "is_within_tolerance": within_tolerance,
        "status_label": "within_permissible_tolerance" if within_tolerance else "potential_short_quantity_discrepancy",
        "instrument_details": instrument_details or "Manual entry",
        "measurement_uncertainty": measurement_uncertainty,
        "hardware_integration_status": "Manual entry active; Bluetooth / ESP32 / HX711 scale bridge ready for hardware pairing.",
        "disclaimer": QUANTITY_DISCLAIMER,
    }
