from typing import Any, Dict, List, Optional
import cv2
import numpy as np

CATEGORIES = [
    "Packaged foods",
    "Beverages",
    "Cosmetics",
    "Personal care",
    "Household products",
    "Electronic accessories",
    "Stationery",
    "Medicines",
    "Industrial packages",
    "Imported commodities",
    "Other packaged goods",
]

CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "Packaged foods": [
        "biscuit", "biscuits", "chips", "snack", "snacks", "namkeen", "bhujia", "noodles", "pasta", "flour", "atta",
        "rice", "spice", "masala", "chocolate", "cookie", "cereal", "nutritional", "dairy", "milk", "paneer", "curd",
        "energy kcal", "fssai", "best before", "edible", "sugar", "salt", "wheat",
        "milk solids", "protein", "carbohydrate", "oil", "ghee", "butter", "jam", "britannia", "parle", "amul", "haldiram", "maggi",
    ],
    "Beverages": [
        "juice", "water", "soda", "cola", "tea", "coffee", "drink", "beverage",
        "milkshake", "squash", "syrup", "ml", "litres", "carbonated", "sparkling",
        "energy drink", "fssai", "caffeine",
    ],
    "Cosmetics": [
        "serum", "cream", "lotion", "lipstick", "foundation", "sunscreen", "moisturizer",
        "face wash", "cleanser", "toner", "niacinamide", "cosmetic", "skin", "spf",
        "aqua", "glycerin", "paraben", "use before", "external use",
    ],
    "Personal care": [
        "shampoo", "soap", "toothpaste", "toothbrush", "deodorant", "conditioner",
        "body wash", "sanitizer", "razor", "talc", "hair oil", "hygiene", "antiseptic",
    ],
    "Household products": [
        "detergent", "cleaner", "disinfectant", "bleach", "dishwash", "floor cleaner",
        "insecticide", "repellent", "phenyl", "fabric", "stain", "keep away from children",
    ],
    "Electronic accessories": [
        "usb", "cable", "charger", "adapter", "earphone", "headphone", "power bank",
        "bluetooth", "watt", "volt", "ampere", "mah", "hdmi", "type-c", "warranty", "bis",
    ],
    "Stationery": [
        "pen", "pencil", "notebook", "marker", "eraser", "stapler", "paper", "a4",
        "glue", "tape", "highlighter", "gsm", "sheets",
    ],
    "Medicines": [
        "tablet", "capsule", "syrup", "ointment", "mg", "ip", "bp", "usp", "dosage",
        "physician", "rx", "schedule", "mfg lic", "composition", "pharma", "paracetamol",
    ],
    "Industrial packages": [
        "industrial", "institutional", "not for retail", "bulk", "lubricant", "grease",
        "adhesive", "cement", "solvents", "25 kg", "50 kg",
    ],
    "Imported commodities": [
        "imported by", "importer", "country of origin", "made in china", "made in vietnam",
        "made in usa", "made in germany", "customs", "foreign",
    ],
    "Other packaged goods": [],
}


def _extract_visual_hints(image_path: Optional[str]) -> Dict[str, float]:
    """Lightweight OpenCV visual statistics as supplementary signal (never decisive alone)."""
    if not image_path:
        return {}
    try:
        img = cv2.imread(image_path)
        if img is None:
            return {}
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        mean_sat = float(np.mean(hsv[:, :, 1])) / 255.0
        mean_val = float(np.mean(hsv[:, :, 2])) / 255.0
        return {"saturation": round(mean_sat, 3), "brightness": round(mean_val, 3)}
    except Exception:
        return {}


def classify_product(
    ocr_text: str = "",
    declarations: Optional[Dict[str, Any]] = None,
    barcode_data: Optional[Dict[str, Any]] = None,
    image_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Hybrid product classifier combining OCR text, structured declarations,
    external barcode metadata, and lightweight CV cues.
    """
    declarations = declarations or {}
    barcode_data = barcode_data or {}

    corpus_parts = [
        ocr_text or "",
        str(declarations.get("product_name") or ""),
        str(declarations.get("brand_name") or ""),
        str(declarations.get("ingredients") or ""),
        str(declarations.get("importer_details") or ""),
        str(declarations.get("license_number") or ""),
        str(barcode_data.get("product_name") or ""),
        str(barcode_data.get("category") or ""),
        str(barcode_data.get("ingredients_text") or ""),
    ]
    corpus = " ".join(corpus_parts).lower()

    scores: Dict[str, float] = {cat: 0.05 for cat in CATEGORIES}
    evidence: List[str] = []

    for cat, kws in CATEGORY_KEYWORDS.items():
        matched = [kw for kw in kws if kw in corpus]
        if matched:
            scores[cat] += min(0.75, 0.14 * len(matched))
            evidence.append(f"Matched {cat} keywords: {', '.join(matched[:5])}")

    # Barcode metadata boost
    bc_cat = str(barcode_data.get("category") or "").strip()
    if bc_cat in scores:
        scores[bc_cat] += 0.35
        evidence.append(f"Barcode database ({barcode_data.get('source_name', 'External')}) suggests '{bc_cat}'")

    # Country / Importer rule cue
    origin = str(declarations.get("country_of_origin") or barcode_data.get("country_of_origin") or "").strip().lower()
    if declarations.get("importer_details") or (origin and origin not in ("india", "")):
        scores["Imported commodities"] += 0.25
        evidence.append(f"Import indicators detected (origin: {origin or 'importer declared'})")

    # License cues
    if declarations.get("license_number") and "fssai" in corpus:
        scores["Packaged foods"] += 0.25
        evidence.append("FSSAI license cue reinforces food/beverage classification")

    visual = _extract_visual_hints(image_path)
    if visual:
        evidence.append(f"Visual texture cue: saturation={visual['saturation']}, brightness={visual['brightness']}")

    # Normalize scores into calibrated probabilities
    sorted_cats = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top_cat, top_raw = sorted_cats[0]
    total_raw = sum(v for _, v in sorted_cats)

    if top_raw <= 0.1:
        top_cat = "Unclassified (Insufficient Evidence)"
        confidence = 0.25
    else:
        confidence = min(0.96, max(0.32, round(top_raw / max(top_raw + 0.45, total_raw * 0.35), 3)))

    alternatives = [
        {"category": c, "score": round(min(0.95, s / max(top_raw + 0.5, 1.0)), 3)}
        for c, s in sorted_cats[1:4]
        if s > 0.06
    ]

    return {
        "predicted_category": top_cat,
        "confidence": confidence,
        "alternative_categories": alternatives,
        "supporting_evidence": evidence if evidence else ["Insufficient text/metadata signals; manual category confirmation recommended."],
        "method": "hybrid-text-metadata-cv-fallback",
        "needs_manual_confirmation": confidence < 0.65,
    }
