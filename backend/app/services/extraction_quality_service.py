import re
import unicodedata
from typing import Any, Dict, Optional, Tuple


_PLACEHOLDER_EXACT = {
    "loading",
    "loading page",
    "loading product",
    "still loading",
    "please wait",
    "wait a moment",
    "just a moment",
    "one moment",
    "chargement",
    "chargement en cours",
    "veuillez patienter",
    "patientez",
    "un instant",
    "cargando",
    "carregando",
    "caricamento",
    "laden",
    "wird geladen",
    "bitte warten",
    "bezig met laden",
    "laddar",
    "ladowanie",
    "yukleniyor",
    "product not found",
    "not found",
    "page not found",
    "item not found",
    "produit introuvable",
    "page introuvable",
    "producto no encontrado",
    "produkt nicht gefunden",
    "access denied",
    "acces refuse",
    "zugriff verweigert",
    "forbidden",
    "unauthorized",
    "permission denied",
    "checking your browser",
    "attention required",
    "client challenge",
    "human verification",
    "verify you are human",
    "security check",
    "bot detection",
    "bot verification",
    "enable javascript",
    "javascript required",
    "javascript is required",
    "please enable cookies",
    "cookie consent",
    "accept cookies",
    "undefined",
    "null",
    "none",
    "nil",
    "nan",
    "unknown",
    "unknown product",
    "n a",
    "na",
    "not available",
    "unavailable",
    "unavailable product",
    "product not yet identified",
    "product identity requires verification",
    "error",
    "erreur",
    "fehler",
    "oops",
    "something went wrong",
    "blocked",
    "redirecting",
    "untitled",
    "untitled document",
    "no title",
    "welcome",
    "bienvenue",
    "willkommen",
    "bienvenido",
    "home",
    "homepage",
    "accueil",
    "startseite",
    "inicio",
    "index",
    "default",
    "captcha",
    "recaptcha",
    "hcaptcha",
    "cloudflare",
    "ddos protection",
    "0",
    "-",
    "--",
}

_PLACEHOLDER_PREFIX_RE = re.compile(
    r"^(?:"
    r"loading|chargement|cargando|caricamento|carregando|wird\s+geladen|laddar|ladowanie|"
    r"please\s+wait|veuillez\s+patienter|bitte\s+warten|just\s+a\s+moment|"
    r"checking\s+your\s+browser|attention\s+required|"
    r"enable\s+javascript|verify\s+you\s+are\s+human|"
    r"access\s+denied|acces\s+refuse|zugriff\s+verweigert|"
    r"product\s+not\s+found|page\s+not\s+found|produit\s+introuvable"
    r")\b",
    flags=re.IGNORECASE,
)

_PLACEHOLDER_CONTAINS_RE = re.compile(
    r"(?:"
    r"checking\s+your\s+browser|just\s+a\s+moment|enable\s+javascript|"
    r"javascript\s+(?:is\s+required|must\s+be\s+enabled|to\s+run)|"
    r"verify\s+you\s+are\s+human|cf\-turnstile|client\s+challenge|"
    r"access\s+denied|acces\s+refuse|product\s+not\s+found|page\s+not\s+found|"
    r"404\s+(?:error|not\s+found)|403\s+forbidden|503\s+service\s+unavailable|"
    r"cookie\s+consent|please\s+enable\s+cookies|bot\s+detection"
    r")",
    flags=re.IGNORECASE,
)

_INVALID_BRAND_EXACT = {
    "n/a",
    "na",
    "none",
    "null",
    "undefined",
    "unknown",
    "other",
    "generic",
    "loading",
    "chargement",
    "cargando",
    "wird geladen",
    "marke",
    "brand",
    "marque",
    "marca",
    "0",
}

_HTML_SHELL_PATTERNS = (
    "enable javascript",
    "javascript to run this app",
    "you need to enable javascript",
    "checking your browser",
    "just a moment",
    "verify you are human",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "client challenge",
    "access denied",
    "bot detection",
    "veuillez activer javascript",
    "activez javascript",
)


def _fold_ascii(text: str) -> str:
    s = (text or "").replace("\u2026", "...")
    norm = unicodedata.normalize("NFKD", s)
    ascii_only = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return ascii_only


def validate_extracted_product_name(name: Optional[str]) -> Tuple[bool, Optional[str]]:
    """
    Validate whether an extracted product name represents a real product identity
    rather than a loading indicator, challenge page, error text, bare URL, or placeholder.
    Returns (is_valid, rejection_reason).
    """
    if name is None:
        return False, "empty_product_name"

    raw = str(name).strip()
    if not raw:
        return False, "empty_product_name"

    if raw.endswith(":") and len(raw.split()) <= 2:
        return False, f"field_label_leak:{raw}"

    if "{{" in raw or "}}" in raw or "${" in raw:
        return False, "template_placeholder"

    folded = _fold_ascii(raw)
    # Strip surrounding ellipsis/punctuation/colons/hyphens for exact placeholder lookup
    cleaned = re.sub(r"[\s\.\!\?\:\;\,\-_/\\\|]+", " ", folded).strip().lower()
    if not cleaned:
        return False, "punctuation_only"

    if len(cleaned) < 2:
        return False, f"too_short:{raw}"

    # Purely numeric values (serial numbers, '0', partial/full raw barcode treated as name)
    digits_only = re.sub(r"[\s\-_/]+", "", folded)
    if digits_only.isdigit():
        return False, f"numeric_only:{raw}"

    if cleaned in _PLACEHOLDER_EXACT:
        return False, f"placeholder_exact:{cleaned}"

    if _PLACEHOLDER_PREFIX_RE.search(cleaned):
        return False, f"placeholder_prefix:{cleaned[:40]}"

    if _PLACEHOLDER_CONTAINS_RE.search(cleaned):
        return False, f"placeholder_phrase:{cleaned[:50]}"

    if re.match(r"^(?:https?://|www\.)\S+$", folded, flags=re.IGNORECASE):
        return False, "bare_url"

    if re.match(r"^[a-z0-9\-]+\.[a-z]{2,}(?:/.*)?$", folded, flags=re.IGNORECASE) and " " not in folded:
        return False, "bare_domain"

    if not re.search(r"[a-zA-Z\u00C0-\u024F\u0900-\u097F]", raw):
        return False, "no_alphabetic_characters"

    return True, None


def is_valid_extracted_product_name(name: Optional[str]) -> bool:
    ok, _ = validate_extracted_product_name(name)
    return ok


def clean_extracted_brand(brand: Optional[str]) -> Optional[str]:
    if brand is None:
        return None
    raw = str(brand).strip()
    if not raw or raw.startswith("/") or raw.endswith(":"):
        return None
    ok, _ = validate_extracted_product_name(raw)
    if not ok:
        return None
    folded = re.sub(r"[\s\.\:\-]+", " ", _fold_ascii(raw)).strip().lower()
    if folded in _INVALID_BRAND_EXACT:
        return None
    # Multi-brand strings like "Ferrero, Unknown" -> drop junk tokens
    parts = [p.strip() for p in re.split(r"[,;/|]", raw) if p.strip()]
    kept = []
    for p in parts:
        pf = re.sub(r"[\s\.\:\-]+", " ", _fold_ascii(p)).strip().lower()
        if pf and pf not in _INVALID_BRAND_EXACT and is_valid_extracted_product_name(p):
            kept.append(p)
    if not kept:
        return None
    return ", ".join(dict.fromkeys(kept))


def detect_invalid_html_shell(
    html: Optional[str],
    page_title: Optional[str] = None,
    body_text: Optional[str] = None,
    has_structured_product: bool = False,
) -> Optional[str]:
    """
    Detect loading screens, JS-only empty shells, cookie walls, or anti-bot HTML pages.
    Returns a descriptive reason string if invalid, or None if HTML looks legitimate.
    """
    if has_structured_product:
        return None

    if page_title:
        ok, reason = validate_extracted_product_name(page_title)
        # Only reject on title if it explicitly matches placeholder/loading/error/challenge
        if not ok and reason and (
            reason.startswith("placeholder_")
            or reason.startswith("bare_domain")
        ):
            return f"invalid_page_title:{reason}"

    if html:
        low_head = _fold_ascii(html[:8000]).lower()
        visible = _fold_ascii(body_text or "").strip()
        vis_low = visible.lower()

        if any(sig in low_head for sig in ("cf-turnstile", "g-recaptcha", "hcaptcha", "client challenge", "verify you are human")):
            if len(visible) < 1200:
                return "anti_bot_challenge_page"

        for pat in _HTML_SHELL_PATTERNS:
            if pat in vis_low and len(visible) < 800:
                return f"js_loading_or_blocked_shell:{pat}"

        if len(visible) > 0 and len(visible) < 140:
            if _PLACEHOLDER_PREFIX_RE.search(vis_low) or _PLACEHOLDER_CONTAINS_RE.search(vis_low):
                return f"incomplete_loading_body:{vis_low[:60]}"

    return None


_UNIT_MAP = {
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "mg": "mg",
    "milligram": "mg",
    "milligrams": "mg",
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
    "cl": "cl",
    "pcs": "pcs",
    "pc": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "unit": "units",
    "units": "units",
    "pack": "pack",
    "packs": "pack",
    "sachet": "sachets",
    "sachets": "sachets",
    "tablet": "tablets",
    "tablets": "tablets",
    "capsule": "capsules",
    "capsules": "capsules",
}


def normalize_quantity_value(qty_raw: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    Normalize package quantity strings (e.g. '400 g', '400g', '400 g e', '0.4 kg') into
    a comparable canonical unit/value structure while preserving formatting cleanliness.
    """
    if not qty_raw:
        return None
    s = str(qty_raw).strip()
    # Strip trailing European e-mark ('400 g e' -> '400 g')
    s_clean = re.sub(r"\s+e\b\.?$", "", s, flags=re.IGNORECASE).strip()
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(grams?|gms?|gm|g|kilograms?|kgs?|kg|milligrams?|mg|millilitres?|milliliters?|ml|litres?|liters?|ltr|lt|cl|l|pcs?|pieces?|units?|packs?|sachets?|tablets?|capsules?)\b",
        s_clean,
        flags=re.IGNORECASE,
    )
    if not m:
        low = re.sub(r"\s+", " ", s_clean).lower()
        return {"display": s_clean, "formatted": s_clean, "comparable_key": low}

    val = float(m.group(1))
    unit = _UNIT_MAP.get(m.group(2).lower(), m.group(2).lower())

    val_str = f"{int(val)}" if val.is_integer() else f"{val:g}"
    formatted = f"{val_str} {unit}"

    if unit == "kg":
        base_dim, base_val = "mass_g", val * 1000.0
    elif unit == "g":
        base_dim, base_val = "mass_g", val
    elif unit == "mg":
        base_dim, base_val = "mass_g", val / 1000.0
    elif unit == "L":
        base_dim, base_val = "vol_ml", val * 1000.0
    elif unit == "cl":
        base_dim, base_val = "vol_ml", val * 10.0
    elif unit == "ml":
        base_dim, base_val = "vol_ml", val
    else:
        base_dim, base_val = f"count_{unit}", val

    # Round canonical key cleanly so 0.4 kg -> mass_g:400 and 400 g -> mass_g:400
    rounded = round(base_val, 2)
    key_num = f"{int(rounded)}" if float(rounded).is_integer() else f"{rounded:g}"
    return {
        "display": s_clean,
        "formatted": formatted,
        "base_dimension": base_dim,
        "base_value": base_val,
        "comparable_key": f"{base_dim}:{key_num}",
    }


def are_quantities_equivalent(qty_a: Optional[str], qty_b: Optional[str]) -> bool:
    """Return True if two quantity strings represent the same physical quantity (e.g. '400 g', '0.4 kg', '400g e')."""
    if not qty_a or not qty_b:
        return True
    na = normalize_quantity_value(qty_a)
    nb = normalize_quantity_value(qty_b)
    if not na or not nb:
        return True
    if na.get("base_dimension") and na.get("base_dimension") == nb.get("base_dimension"):
        va = float(na.get("base_value") or 0.0)
        vb = float(nb.get("base_value") or 0.0)
        tol = max(0.5, max(abs(va), abs(vb)) * 0.005)
        return abs(va - vb) <= tol
    return na.get("comparable_key") == nb.get("comparable_key")


def format_canonical_quantity(qty_raw: Optional[str]) -> Optional[str]:
    norm = normalize_quantity_value(qty_raw)
    if not norm:
        return None
    # Prefer readable kg/l if input used kg/l, else canonical formatted ('400 g')
    return norm["formatted"]
