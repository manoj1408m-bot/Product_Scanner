import asyncio
import os
from pathlib import Path
import pytest

os.environ["DATABASE_URL"] = "sqlite:///./test_extraction_fusion.db"
os.environ["UPLOAD_DIR"] = "./test_storage_ef/uploads"
os.environ["REPORT_DIR"] = "./test_storage_ef/reports"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import ProductKnowledgeEntry  # noqa: E402
from app.services.extraction_quality_service import (  # noqa: E402
    are_quantities_equivalent,
    clean_extracted_brand,
    is_valid_extracted_product_name,
    normalize_quantity_value,
    validate_extracted_product_name,
)
from app.services.gtin_validation_service import validate_and_normalize_gtin  # noqa: E402
from app.services.open_food_facts_service import _parse_open_facts_payload  # noqa: E402
from app.services.product_aggregation_service import (  # noqa: E402
    aggregate_product_sources,
    are_product_identities_compatible,
)
from app.services.product_knowledge_base import lookup_knowledge_base, save_to_knowledge_base  # noqa: E402
import app.services.web_page_extractor_service as wpe  # noqa: E402
from app.services.web_page_extractor_service import (  # noqa: E402
    extract_verified_records_from_search_results,
    parse_product_from_html_or_snippet,
)
from app.services import product_lookup_service  # noqa: E402


@pytest.fixture(scope="module")
def db_session():
    db_file = Path("test_extraction_fusion.db")
    if db_file.exists():
        db_file.unlink()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()
        if db_file.exists():
            db_file.unlink()


def test_multilingual_loading_and_error_placeholders_rejected():
    bad_names = [
        "Loading...",
        "Loading…",
        "Chargement...",
        "Chargement…",
        "Cargando...",
        "Carregando...",
        "Caricamento...",
        "Laden...",
        "Wird geladen...",
        "Please wait",
        "Veuillez patienter",
        "Product not found",
        "Access denied",
        "Accès refusé",
        "Just a moment",
        "Checking your browser",
        "Enable JavaScript",
        "CAPTCHA",
        "Client Challenge",
        "Undefined",
        "Null",
        "Unknown",
        "N/A",
        "Error",
        "Page not found",
        "Welcome",
        "Home",
        "0",
        "Marke:",
        "7622202852541",
    ]
    for bad in bad_names:
        ok, reason = validate_extracted_product_name(bad)
        assert ok is False, f"Placeholder {bad!r} should have been rejected (got reason={reason})"

    good_names = [
        "Nutella Hazelnut Spread",
        "Ferrero Nutella Pot 400g",
        "Maggi 2-Minute Special Masala Noodles",
        "Cadbury Oreo Original Vanilla Creme Biscuits",
        "Nivea Creme Universal Pflegecreme",
    ]
    for good in good_names:
        assert is_valid_extracted_product_name(good) is True, f"Valid name {good!r} was wrongly rejected"

    assert clean_extracted_brand("Marke:") is None
    assert clean_extracted_brand("N/A") is None
    assert clean_extracted_brand("/facets/brands/test") is None
    assert clean_extracted_brand("Ferrero, Unknown") == "Ferrero"


def test_chargement_html_page_rejected_and_does_not_block_verified_product(monkeypatch):
    bc = "3017620422003"
    chargement_html = (
        "<!doctype html><html><head>"
        "<title>Chargement…</title>"
        '<meta property="og:title" content="Chargement..." />'
        "</head><body><div id='app'>Chargement…</div></body></html>"
    )
    js_challenge_html = (
        "<html><head><title>Just a moment...</title></head>"
        "<body>Checking your browser before accessing. Enable JavaScript and cookies.</body></html>"
    )

    # Even though the URL explicitly contains the product name and GTIN, the HTML page is a loading shell
    rec_loading = parse_product_from_html_or_snippet(
        url="https://www.friandiz.com/shop/en/p/8879-nutella-400g-3017620422003.html",
        barcode=bc,
        html=chargement_html,
        title_hint="Nutella 400g",
        snippet_hint="3017620422003 Nutella 400 g",
        domain="friandiz.com",
        search_provider="Serper API",
    )
    assert rec_loading["accepted"] is False
    assert rec_loading["rejection_type"] == "invalid_extraction"
    assert "Chargement" in (rec_loading.get("product_name") or "")

    rec_challenge = parse_product_from_html_or_snippet(
        url="https://example-shop.fr/p/3017620422003",
        barcode=bc,
        html=js_challenge_html,
        title_hint="Sample Product",
        domain="example-shop.fr",
    )
    assert rec_challenge["accepted"] is False
    assert rec_challenge["rejection_type"] == "invalid_extraction"

    # Aggregation with OFF verified record + rejected loading page produces clean resolved identity
    off_rec = _parse_open_facts_payload(
        {
            "code": bc,
            "product_name": "Nutella",
            "brands": "Ferrero, Nutella",
            "quantity": "400 g e",
            "categories": "Spreads, Hazelnut spreads",
            "nutriments": {"energy-kcal_100g": 539, "proteins_100g": 6.3, "fat_100g": 30.9},
        },
        barcode=bc,
        source_name="Open Food Facts",
        default_cat="Packaged foods",
    )
    gtin_info = validate_and_normalize_gtin(bc)
    profile = aggregate_product_sources(
        bc,
        gtin_info,
        [off_rec],
        rejected_sources=[
            {
                "url": rec_loading["url"],
                "domain": rec_loading["domain"],
                "product_name": rec_loading["product_name"],
                "rejection_type": rec_loading["rejection_type"],
                "reason": rec_loading["match_reason"],
            }
        ],
    )
    assert profile["identified"] is True
    assert profile["identity_conflict"] is False
    assert profile["identification_status"] == "Exact identifier match"
    assert profile["basic"]["product_name"] == "Nutella"
    assert "Ferrero" in (profile["basic"]["brand"] or "")
    assert profile["basic"]["net_quantity"] == "400 g"
    assert profile["supporting_sources_count"] == 1
    assert profile["conflicting_sources_count"] == 0
    assert profile["rejected_sources_count"] == 1
    assert profile["rejected_sources"][0]["product_name"] == "Chargement…"


def test_incomplete_http_failures_classified_as_unavailable_sources(monkeypatch):
    bc = "3017620422003"

    async def fake_fetch(url: str, timeout: float):
        if "extenc.com" in url:
            return {"url": url, "html": None, "status": "http_403"}
        if "barcode-list.com" in url:
            return {"url": url, "html": None, "status": "timeout"}
        if "friandiz.com" in url:
            return {"url": url, "html": "<html><title>Chargement…</title><body>Chargement…</body></html>", "status": "ok"}
        return {
            "url": url,
            "html": (
                '<html><head><script type="application/ld+json">'
                '{"@type":"Product","name":"Nutella Hazelnut Spread 400g","gtin13":"3017620422003","brand":{"@type":"Brand","name":"Ferrero"}}'
                "</script></head><body>Nutella Hazelnut Spread 400g</body></html>"
            ),
            "status": "ok",
        }

    monkeypatch.setattr(wpe, "_fetch_single_url", fake_fetch)

    res = asyncio.run(
        extract_verified_records_from_search_results(
            bc,
            [
                {"url": "https://www.unwraptruth.org/product/3017620422003", "domain": "unwraptruth.org", "title": "Nutella 400g", "snippet": "3017620422003", "provider": "Serper API"},
                {"url": "https://www.friandiz.com/shop/en/p/8879-nutella-400g-3017620422003.html", "domain": "friandiz.com", "title": "Nutella 400g", "snippet": "3017620422003", "provider": "Serper API"},
                {"url": "https://www.extenc.com/en/p/3017620422003", "domain": "extenc.com", "title": "FERRERO NUTELLA POT 400G", "snippet": "3017620422003", "provider": "Serper API"},
                {"url": "https://barcode-list.com/barcode/EN/barcode-3017620422003", "domain": "barcode-list.com", "title": "NUTELLA 400G", "snippet": "3017620422003", "provider": "Serper API"},
            ],
        )
    )
    assert len(res["accepted_records"]) == 1
    assert res["accepted_records"][0]["website_name"] == "unwraptruth.org"
    assert len(res["rejected_candidates"]) == 1
    assert res["rejected_candidates"][0]["domain"] == "friandiz.com"
    assert res["rejected_candidates"][0]["rejection_type"] == "invalid_extraction"
    assert len(res["unavailable_sources"]) == 2
    assert {u["domain"] for u in res["unavailable_sources"]} == {"extenc.com", "barcode-list.com"}


def test_equivalent_names_quantities_and_missing_brand_no_false_conflicts():
    bc = "3017620422003"
    gtin_info = validate_and_normalize_gtin(bc)

    # Check quantity equivalence helper
    assert are_quantities_equivalent("400 g", "400g") is True
    assert are_quantities_equivalent("400 g e", "0.4 kg") is True
    assert are_quantities_equivalent("400 g", "750 g") is False
    assert normalize_quantity_value("0.4 kg")["comparable_key"] == normalize_quantity_value("400 g e")["comparable_key"]

    # Equivalent name formatting + missing brand + equivalent units -> no conflicts
    assert are_product_identities_compatible("Nutella", "Ferrero, Nutella", "Ferrero Nutella Pot 400g", None) is True
    assert are_product_identities_compatible("Nutella", "Ferrero, Nutella", "Nutella Chocolate Hazelnut Spread", "Ferrero") is True

    recs = [
        {"provider": "Open Food Facts", "website_name": "world.openfoodfacts.org", "product_name": "Nutella", "brand": "Ferrero, Nutella", "net_quantity": "400 g e", "exact_barcode_match": True},
        {"provider": "Retailer A", "website_name": "store-a.example", "product_name": "Ferrero Nutella Pot 400g", "brand": None, "net_quantity": "400g", "exact_barcode_match": True},
        {"provider": "Retailer B", "website_name": "store-b.example", "product_name": "Nutella Chocolate Hazelnut Spread", "brand": "Ferrero", "net_quantity": "0.4 kg", "exact_barcode_match": True},
    ]
    profile = aggregate_product_sources(bc, gtin_info, recs)
    assert profile["identified"] is True
    assert profile["identity_conflict"] is False
    assert profile["identification_status"] == "Exact identifier match"
    assert "Ferrero" in (profile["basic"]["brand"] or "")
    assert profile["basic"]["net_quantity"] == "400 g"
    assert len(profile["conflicts"]) == 0


def test_genuine_conflicts_variant_weights_and_nutrition_conflicts():
    bc = "9300633929169"
    gtin_info = validate_and_normalize_gtin(bc)

    # 1. Genuine identity conflict (Chunk Light Tuna vs Cajun Seasoning)
    conflict_profile = aggregate_product_sources(
        bc,
        gtin_info,
        [
            {"provider": "Open Food Facts", "website_name": "world.openfoodfacts.org", "product_name": "Chunk Light Tuna", "brand": "Woolworths", "net_quantity": "100 g", "exact_barcode_match": True},
            {"provider": "Buycott", "website_name": "buycott.com", "product_name": "Woolworths Cajun Seasoning", "brand": "Woolworths", "net_quantity": "40 g", "exact_barcode_match": True},
        ],
    )
    assert conflict_profile["identity_conflict"] is True
    assert conflict_profile["identification_status"] == "Conflicting product identities"
    assert conflict_profile["save_to_kb_allowed"] is False

    # 2. Flavor variants on same brand should conflict (Strawberry Creme vs Original Chocolate)
    assert are_product_identities_compatible("Oreo Strawberry Creme", "Oreo", "Oreo Original Chocolate", "Oreo") is False

    # 3. Genuine weight difference (400 g vs 750 g) & conflicting nutrition numbers should flag field conflicts
    bc2 = "3017620422003"
    gtin2 = validate_and_normalize_gtin(bc2)
    nutr_profile = aggregate_product_sources(
        bc2,
        gtin2,
        [
            {
                "provider": "Source A",
                "website_name": "a.example",
                "product_name": "Nutella Hazelnut Spread",
                "brand": "Ferrero",
                "net_quantity": "400 g",
                "nutriments": {"energy_kcal": "539 kcal"},
                "exact_barcode_match": True,
            },
            {
                "provider": "Source B",
                "website_name": "b.example",
                "product_name": "Nutella Chocolate Hazelnut Spread",
                "brand": "Ferrero",
                "net_quantity": "750 g",
                "nutriments": {"energy_kcal": "210 kcal"},
                "exact_barcode_match": True,
            },
        ],
    )
    c_fields = {c["field"] for c in nutr_profile["conflicts"]}
    assert "net_quantity" in c_fields
    assert "nutrition_energy_kcal" in c_fields


def test_invalid_cached_kb_records_and_external_api_failures(db_session, monkeypatch):
    # Open Food Facts payload with placeholder name '0' should yield product_name=None
    off_zero = _parse_open_facts_payload(
        {"code": "4005900137562", "product_name": "0", "brands": "Marke:"},
        barcode="4005900137562",
        source_name="Open Beauty Facts",
        default_cat="Cosmetics",
    )
    assert off_zero["product_name"] is None
    assert off_zero["brand"] is None

    # Saving placeholder name into KB must fail
    with pytest.raises(ValueError):
        save_to_knowledge_base(db_session, {"barcode": "3017620422003", "product_name": "Chargement…"})
    with pytest.raises(ValueError):
        save_to_knowledge_base(db_session, {"barcode": "3017620422003", "product_name": "0"})

    # Directly inserted corrupt KB entry must be ignored by lookup_knowledge_base
    bad_entry = ProductKnowledgeEntry(
        barcode="4005900137562",
        gtin_14="04005900137562",
        barcode_format="EAN-13",
        product_name="Chargement...",
        verification_status="database_verified",
    )
    db_session.add(bad_entry)
    db_session.commit()
    assert lookup_knowledge_base(db_session, "4005900137562") is None

    # External API timeout/failure handles gracefully without crash or fabricated data
    async def fail_provider(barcode: str):
        return None, "timeout"

    async def fail_gs1(barcode: str):
        return None, {"configured": False}

    async def empty_search(barcode: str, **kwargs):
        return {"configured": True, "provider_display": "Serper API", "results": [], "errors": ["network_timeout"], "queries_executed": []}

    monkeypatch.setattr(product_lookup_service, "fetch_open_food_facts", fail_provider)
    monkeypatch.setattr(product_lookup_service, "fetch_open_beauty_facts", fail_provider)
    monkeypatch.setattr(product_lookup_service, "fetch_open_products_facts", fail_provider)
    monkeypatch.setattr(product_lookup_service, "fetch_gs1_product", fail_gs1)
    monkeypatch.setattr(product_lookup_service, "execute_barcode_web_search", empty_search)

    res = asyncio.run(product_lookup_service.lookup_product_barcode_first("4005900137562", db=db_session, force_refresh=True))
    assert res["is_available"] is False
    assert res["product_name"] is None
