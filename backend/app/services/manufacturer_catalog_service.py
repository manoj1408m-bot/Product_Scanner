import csv
import io
import json
from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.services.product_knowledge_base import save_to_knowledge_base


def import_manufacturer_catalog(db: Session, content: bytes, filename: str) -> Dict[str, Any]:
    """
    Import authorized manufacturer product records from CSV or JSON into the Knowledge Base.
    """
    fname = (filename or "").lower()
    records: List[Dict[str, Any]] = []
    if fname.endswith(".json"):
        parsed = json.loads(content.decode("utf-8"))
        records = parsed if isinstance(parsed, list) else parsed.get("products", [])
    elif fname.endswith(".csv"):
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        records = [dict(row) for row in reader]
    else:
        raise ValueError("Unsupported catalog format. Upload a .csv or .json file.")

    imported = 0
    errors: List[Dict[str, Any]] = []
    for idx, rec in enumerate(records):
        try:
            mrp_val = rec.get("reference_mrp") or rec.get("mrp")
            mrp_num = float(mrp_val) if mrp_val not in (None, "") else None
            save_to_knowledge_base(
                db=db,
                payload={
                    "barcode": rec.get("barcode") or rec.get("gtin"),
                    "product_name": rec.get("product_name") or rec.get("name"),
                    "brand": rec.get("brand"),
                    "category": rec.get("category") or "Packaged foods",
                    "subcategory": rec.get("subcategory"),
                    "variant": rec.get("variant"),
                    "net_quantity": rec.get("net_quantity") or rec.get("quantity"),
                    "reference_mrp": mrp_num,
                    "pricing_source": "Authorized Manufacturer Catalog",
                    "manufacturer_name": rec.get("manufacturer_name") or rec.get("manufacturer"),
                    "manufacturer_address": rec.get("manufacturer_address"),
                    "country_of_origin": rec.get("country_of_origin"),
                    "consumer_care_number": rec.get("consumer_care_number"),
                    "consumer_care_email": rec.get("consumer_care_email"),
                    "ingredients_text": rec.get("ingredients") or rec.get("ingredients_text"),
                    "fssai_license": rec.get("fssai_license") or rec.get("license_number"),
                    "sources": ["Authorized Manufacturer Catalog"],
                },
                is_manufacturer_catalog=True,
                verification_status="manufacturer_provided",
            )
            imported += 1
        except Exception as exc:
            errors.append({"row": idx + 1, "error": str(exc)})

    return {
        "total_rows": len(records),
        "imported_count": imported,
        "error_count": len(errors),
        "errors": errors[:10],
    }
