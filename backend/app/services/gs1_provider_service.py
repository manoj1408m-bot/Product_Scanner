from typing import Any, Dict, Optional, Tuple
import httpx
from app.config import get_settings

async def fetch_gs1_product(barcode: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    Configurable adapter for authorized GS1 India / Verified by GS1 APIs.
    Requires GS1_API_BASE_URL and GS1_API_KEY in environment variables.
    Never invents GS1 data or assumes an '890' barcode prefix proves Indian manufacture.
    """
    settings = get_settings()
    if not settings.GS1_API_BASE_URL or not settings.GS1_API_KEY:
        return None, {
            "provider": "GS1 / Verified by GS1",
            "configured": False,
            "note": "GS1 API credentials (GS1_API_BASE_URL, GS1_API_KEY) not configured in environment.",
        }

    url = f"{settings.GS1_API_BASE_URL.rstrip('/')}/products/{barcode}"
    try:
        async with httpx.AsyncClient(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.get(
                url,
                headers={"Authorization": f"Bearer {settings.GS1_API_KEY}", "Accept": "application/json"},
            )
            if resp.status_code != 200:
                return None, {"provider": "GS1 / Verified by GS1", "configured": True, "status_code": resp.status_code}
            data = resp.json()
            return {
                "provider": "GS1 Verified Registry",
                "verification_status": "database_verified",
                "is_available": True,
                "is_simulated": False,
                "barcode": barcode,
                "product_name": data.get("productName") or data.get("description"),
                "brand": data.get("brandName"),
                "category": data.get("gpcCategoryName") or "Other packaged goods",
                "net_quantity": data.get("netContent"),
                "country_of_origin": data.get("countryOfOrigin"),
                "manufacturer_name": data.get("companyName"),
                "manufacturer_address": data.get("companyAddress"),
                "reference_mrp": data.get("mrp"),
                "image_front_url": data.get("productImageUrl"),
            }, {"provider": "GS1 / Verified by GS1", "configured": True, "status": "matched"}
    except Exception as exc:
        return None, {"provider": "GS1 / Verified by GS1", "configured": True, "error": type(exc).__name__}
