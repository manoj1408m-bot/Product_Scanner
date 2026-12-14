import re
from typing import Any, Dict, Optional


def compute_gtin_check_digit(body_digits: str) -> int:
    """Standard GS1 Modulo-10 check digit calculation from right to left (3, 1, 3, 1...)."""
    total = 0
    for idx, ch in enumerate(reversed(body_digits)):
        total += int(ch) * (3 if idx % 2 == 0 else 1)
    return (10 - (total % 10)) % 10


def verify_gtin_checksum(digits: str) -> bool:
    if not digits.isdigit() or len(digits) not in (8, 12, 13, 14):
        return False
    return int(digits[-1]) == compute_gtin_check_digit(digits[:-1])


def are_gtins_equivalent(code_a: Optional[str], code_b: Optional[str]) -> bool:
    """Compare two barcode strings using validated canonical GTIN-14 equivalence."""
    a = re.sub(r"\D", "", str(code_a or ""))
    b = re.sub(r"\D", "", str(code_b or ""))
    if not a or not b:
        return False
    return a.zfill(14) == b.zfill(14)


def expand_upce_to_upca(upce: str) -> Optional[str]:
    """
    Expand a 6-, 7-, or 8-digit UPC-E barcode into its equivalent 12-digit UPC-A representation
    while preserving leading zeros.
    """
    clean = re.sub(r"\s+", "", upce)
    if not clean.isdigit():
        return None
    if len(clean) == 8:
        # Format: number_system(1) + 6 digits + check(1)
        ns = clean[0]
        body = clean[1:7]
        chk = clean[7]
    elif len(clean) == 7:
        ns = clean[0]
        body = clean[1:7]
        chk = None
    elif len(clean) == 6:
        ns = "0"
        body = clean
        chk = None
    else:
        return None

    if ns not in ("0", "1"):
        return None

    d1, d2, d3, d4, d5, d6 = body
    if d6 in ("0", "1", "2"):
        upca_body = f"{ns}{d1}{d2}{d6}0000{d3}{d4}{d5}"
    elif d6 == "3":
        upca_body = f"{ns}{d1}{d2}{d3}00000{d4}{d5}"
    elif d6 == "4":
        upca_body = f"{ns}{d1}{d2}{d3}{d4}00000{d5}"
    else:
        upca_body = f"{ns}{d1}{d2}{d3}{d4}{d5}0000{d6}"

    calc_chk = str(compute_gtin_check_digit(upca_body))
    if chk is not None and chk != calc_chk:
        return None
    return upca_body + calc_chk


def parse_gs1_element_string(raw_code: str) -> Dict[str, Any]:
    """
    Parse GS1 Application Identifiers (e.g., (01) GTIN, (10) Batch, (11) Mfg Date, (17) Exp Date, (21) Serial)
    from GS1 DataMatrix / GS1 QR / GS1-128 payloads.
    Never invents batch data from standard retail GTINs.
    """
    s = (raw_code or "").strip()
    if not s:
        return {"is_gs1": False}

    # Strip Symbology Identifiers like ]d2, ]Q3, ]C1 and FNC1 group separator (\x1d)
    cleaned = re.sub(r"^\][A-Za-z][0-9]", "", s).replace("\x1d", "|")
    ais: Dict[str, str] = {}

    # Parenthesized format: (01)08901058851236(10)B123(17)270831
    if "(" in cleaned:
        matches = re.findall(r"\((\d{2,4})\)([^(\|]+)", cleaned)
        for ai, val in matches:
            ais[ai] = val.strip()
    elif cleaned.startswith("01") and len(cleaned) >= 16 and cleaned[2:16].isdigit():
        # Unparenthesized FNC1-delimited string starting with AI 01 (fixed 14-digit GTIN)
        ais["01"] = cleaned[2:16]
        rest = cleaned[16:].lstrip("|")
        while rest:
            if rest.startswith("17") and len(rest) >= 8 and rest[2:8].isdigit():
                ais["17"] = rest[2:8]
                rest = rest[8:].lstrip("|")
            elif rest.startswith("11") and len(rest) >= 8 and rest[2:8].isdigit():
                ais["11"] = rest[2:8]
                rest = rest[8:].lstrip("|")
            elif rest.startswith("10"):
                part = rest[2:].split("|", 1)
                ais["10"] = part[0]
                rest = part[1] if len(part) > 1 else ""
            elif rest.startswith("21"):
                part = rest[2:].split("|", 1)
                ais["21"] = part[0]
                rest = part[1] if len(part) > 1 else ""
            else:
                break

    if not ais:
        return {"is_gs1": False}

    def _fmt_yy_mm_dd(val: str) -> str:
        if len(val) == 6 and val.isdigit():
            return f"20{val[0:2]}-{val[2:4]}-{val[4:6]}"
        return val

    return {
        "is_gs1": True,
        "gtin": ais.get("01"),
        "batch_number": ais.get("10"),
        "manufacturing_date": _fmt_yy_mm_dd(ais["11"]) if "11" in ais else None,
        "expiry_date": _fmt_yy_mm_dd(ais["17"]) if "17" in ais else None,
        "serial_number": ais.get("21"),
        "ais": ais,
    }


def validate_and_normalize_gtin(raw_input: str, format_hint: Optional[str] = None) -> Dict[str, Any]:
    """
    Validate barcode format & checksum, expand UPC-E, parse GS1 AIs, preserve leading zeros,
    and normalize to canonical GTIN-14 representation.
    Rejects OCR serial/batch numbers like '622202-85254'.
    """
    raw = (raw_input or "").strip()
    if not raw:
        return {"valid": False, "barcode": "", "format": "UNKNOWN", "reason": "Barcode cannot be empty."}

    # Check GS1 Application Identifiers first
    gs1 = parse_gs1_element_string(raw)
    if gs1.get("is_gs1") and gs1.get("gtin"):
        gtin_14 = gs1["gtin"]
        ok = verify_gtin_checksum(gtin_14)
        # Preserve leading-zero EAN-13 if GTIN-14 starts with '0'
        retail_code = gtin_14[1:] if gtin_14.startswith("0") else gtin_14
        return {
            "valid": ok,
            "barcode": retail_code,
            "gtin_14": gtin_14,
            "format": format_hint or "GS1",
            "reason": None if ok else "Invalid GTIN checksum inside GS1 payload.",
            "gs1": gs1,
        }

    # Reject hyphenated or arbitrary OCR codes like '622202-85254' unless explicitly URL/QR
    if "-" in raw and not raw.startswith("http"):
        return {
            "valid": False,
            "barcode": raw,
            "format": "INVALID_NUMERIC_OCR",
            "reason": f"'{raw}' appears to be a hyphenated serial/batch/phone code, not a valid GTIN barcode.",
        }

    clean = re.sub(r"\s+", "", raw)
    if clean.isdigit():
        length = len(clean)
        if length == 13:
            ok = verify_gtin_checksum(clean)
            return {
                "valid": ok,
                "barcode": clean,  # preserves leading zeros
                "gtin_14": "0" + clean,
                "format": "EAN-13",
                "reason": None if ok else "Invalid EAN-13 check digit.",
                "gs1": None,
            }
        if length == 12:
            gtin13 = "0" + clean
            ok = verify_gtin_checksum(gtin13)
            return {
                "valid": ok,
                "barcode": clean,
                "gtin_14": "00" + clean,
                "format": "UPC-A",
                "reason": None if ok else "Invalid UPC-A check digit.",
                "gs1": None,
            }
        if length == 8:
            # Distinguish EAN-8 vs UPC-E via format_hint or UPC-E expansion
            if (format_hint or "").upper() in ("UPC-E", "UPCE"):
                upca = expand_upce_to_upca(clean)
                ok = upca is not None and verify_gtin_checksum(upca)
                return {
                    "valid": ok,
                    "barcode": upca if upca else clean,
                    "original_upce": clean,
                    "gtin_14": ("00" + upca) if upca else None,
                    "format": "UPC-E",
                    "reason": None if ok else "Invalid UPC-E check digit or structure.",
                    "gs1": None,
                }
            ok = verify_gtin_checksum(clean)
            if not ok and clean[0] in ("0", "1"):
                upca = expand_upce_to_upca(clean)
                if upca and verify_gtin_checksum(upca):
                    return {
                        "valid": True,
                        "barcode": upca,
                        "original_upce": clean,
                        "gtin_14": "00" + upca,
                        "format": "UPC-E",
                        "reason": None,
                        "gs1": None,
                    }
            return {
                "valid": ok,
                "barcode": clean,
                "gtin_14": "000000" + clean,
                "format": "EAN-8",
                "reason": None if ok else "Invalid EAN-8 check digit.",
                "gs1": None,
            }
        if length in (6, 7):
            upca = expand_upce_to_upca(clean)
            ok = upca is not None
            return {
                "valid": ok,
                "barcode": upca if upca else clean,
                "original_upce": clean,
                "gtin_14": ("00" + upca) if upca else None,
                "format": "UPC-E",
                "reason": None if ok else "Unable to expand UPC-E to valid UPC-A.",
                "gs1": None,
            }
        if length == 14:
            ok = verify_gtin_checksum(clean)
            retail = clean[1:] if clean.startswith("0") else clean
            return {
                "valid": ok,
                "barcode": retail,
                "gtin_14": clean,
                "format": "GTIN-14",
                "reason": None if ok else "Invalid GTIN-14 check digit.",
                "gs1": None,
            }
        return {
            "valid": False,
            "barcode": clean,
            "format": f"NUMERIC-{length}",
            "reason": f"Unsupported numeric barcode length ({length} digits). Standard retail GTINs are 8, 12, 13, or 14 digits.",
            "gs1": None,
        }

    # Allow GS1/QR URLs (e.g. GS1 Digital Link https://id.gs1.org/01/08901058851236)
    gs1_dl = re.search(r"/01/(\d{13,14})", clean)
    if gs1_dl:
        gtin_raw = gs1_dl.group(1).zfill(14)
        ok = verify_gtin_checksum(gtin_raw)
        retail = gtin_raw[1:] if gtin_raw.startswith("0") else gtin_raw
        return {
            "valid": ok,
            "barcode": retail,
            "gtin_14": gtin_raw,
            "format": "GS1 Digital Link",
            "reason": None if ok else "Invalid GTIN in GS1 Digital Link.",
            "gs1": {"is_gs1": True, "gtin": gtin_raw},
        }

    return {
        "valid": False,
        "barcode": clean,
        "format": "NON_GTIN",
        "reason": "Decoded payload is not a valid retail GTIN or GS1 identifier.",
        "gs1": None,
    }
