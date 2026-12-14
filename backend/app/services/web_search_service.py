import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import httpx

from app.config import get_settings

_SEARCH_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_SEARCH_CACHE_TTL_SEC = 900.0

PROVIDER_META = {
    "serper": {
        "display": "Serper API (Google Search)",
        "env_var": "SERPER_API_KEY",
        "docs_url": "https://serper.dev",
    },
    "tavily": {
        "display": "Tavily Search API",
        "env_var": "TAVILY_API_KEY",
        "docs_url": "https://tavily.com",
    },
    "brave": {
        "display": "Brave Search API",
        "env_var": "BRAVE_SEARCH_API_KEY",
        "docs_url": "https://brave.com/search/api/",
    },
    "serpapi": {
        "display": "SerpAPI (Google Search)",
        "env_var": "SERPAPI_API_KEY",
        "docs_url": "https://serpapi.com",
    },
}


def get_search_configuration_status() -> Dict[str, Any]:
    """
    Determine the active backend-configured web search provider without exposing credentials.
    Returns explicit configuration instructions when no API key is present.
    """
    settings = get_settings()
    key_map = {
        "serper": (settings.SERPER_API_KEY or "").strip(),
        "tavily": (settings.TAVILY_API_KEY or "").strip(),
        "brave": (settings.BRAVE_SEARCH_API_KEY or "").strip(),
        "serpapi": (settings.SERPAPI_API_KEY or "").strip(),
    }

    preferred = (settings.SEARCH_PROVIDER or "auto").strip().lower()
    active: Optional[str] = None
    if preferred != "auto" and preferred in key_map and key_map[preferred]:
        active = preferred
    else:
        for cand in ("serper", "tavily", "brave", "serpapi"):
            if key_map[cand]:
                active = cand
                break

    if not active:
        return {
            "configured": False,
            "provider": None,
            "provider_display": None,
            "configuration_error": (
                "Live internet search API is not configured. Set SERPER_API_KEY, TAVILY_API_KEY, "
                "BRAVE_SEARCH_API_KEY, or SERPAPI_API_KEY in backend/.env to enable real-time web discovery."
            ),
            "setup_guide": (
                "Recommended: Create a free account at https://serper.dev (2,500 free queries) or "
                "https://tavily.com (1,000 free searches/month), add SERPER_API_KEY=<your_key> or "
                "TAVILY_API_KEY=<your_key> to backend/.env, and restart the backend."
            ),
        }

    meta = PROVIDER_META[active]
    return {
        "configured": True,
        "provider": active,
        "provider_display": meta["display"],
        "configuration_error": None,
        "setup_guide": None,
    }


def generate_barcode_search_queries(
    barcode: str,
    gtin_14: Optional[str] = None,
    brand_hint: Optional[str] = None,
) -> List[str]:
    """Generate focused multi-angle search queries for validated retail & GTIN-14 identifiers."""
    bc = barcode.strip()
    queries = [
        f'"{bc}"',
        f'"{bc}" product',
        f'"{bc}" MRP India',
        f'"{bc}" brand quantity',
        f'"{bc}" ingredients nutrition',
    ]
    if not bc.startswith("890"):
        queries.append(f'"{bc}" upc OR ean OR product')
    if gtin_14 and gtin_14.strip() and gtin_14.strip() != bc:
        queries.append(f'"{gtin_14.strip()}"')
    if brand_hint and brand_hint.strip():
        queries.append(f'{bc} {brand_hint.strip()}')
    return list(dict.fromkeys(queries))


def _extract_domain(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _classify_http_error(provider: str, status_code: int) -> str:
    if status_code in (401, 403):
        return f"auth_failed:{provider} authentication failed (HTTP {status_code}). Check API key in backend/.env."
    if status_code in (402, 429):
        return f"quota_exceeded:{provider} quota or rate limit exceeded (HTTP {status_code})."
    return f"provider_error:{provider} HTTP {status_code}"


async def _search_serper(query: str, api_key: str, timeout: float, gl: Optional[str] = None) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    payload: Dict[str, Any] = {"q": query, "hl": "en", "num": 8}
    if gl:
        payload["gl"] = gl
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json=payload,
        )
        if resp.status_code != 200:
            return [], _classify_http_error("Serper", resp.status_code)
        data = resp.json()
        items = []
        for row in data.get("organic") or []:
            url = (row.get("link") or "").strip()
            if not url:
                continue
            items.append({
                "query": query,
                "title": (row.get("title") or "").strip(),
                "url": url,
                "snippet": (row.get("snippet") or "").strip(),
                "raw_content": None,
                "domain": _extract_domain(url),
                "provider": "Serper API (Google Search)",
            })
        return items, None


async def _search_tavily(query: str, api_key: str, timeout: float) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "search_depth": "advanced",
                "include_raw_content": True,
                "max_results": 6,
            },
        )
        if resp.status_code != 200:
            return [], _classify_http_error("Tavily", resp.status_code)
        data = resp.json()
        items = []
        for row in data.get("results") or []:
            url = (row.get("url") or "").strip()
            if not url:
                continue
            items.append({
                "query": query,
                "title": (row.get("title") or "").strip(),
                "url": url,
                "snippet": (row.get("content") or "").strip(),
                "raw_content": row.get("raw_content"),
                "domain": _extract_domain(url),
                "provider": "Tavily Search API",
            })
        return items, None


async def _search_brave(query: str, api_key: str, timeout: float) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"Accept": "application/json", "X-Subscription-Token": api_key},
            params={"q": query, "country": "IN", "count": 8},
        )
        if resp.status_code != 200:
            return [], _classify_http_error("Brave", resp.status_code)
        data = resp.json()
        items = []
        for row in (data.get("web") or {}).get("results") or []:
            url = (row.get("url") or "").strip()
            if not url:
                continue
            items.append({
                "query": query,
                "title": (row.get("title") or "").strip(),
                "url": url,
                "snippet": (row.get("description") or "").strip(),
                "raw_content": None,
                "domain": _extract_domain(url),
                "provider": "Brave Search API",
            })
        return items, None


async def _search_serpapi(query: str, api_key: str, timeout: float) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(
            "https://serpapi.com/search.json",
            params={"q": query, "api_key": api_key, "gl": "in", "hl": "en", "num": 8},
        )
        if resp.status_code != 200:
            return [], _classify_http_error("SerpAPI", resp.status_code)
        data = resp.json()
        items = []
        for row in data.get("organic_results") or []:
            url = (row.get("link") or "").strip()
            if not url:
                continue
            items.append({
                "query": query,
                "title": (row.get("title") or "").strip(),
                "url": url,
                "snippet": (row.get("snippet") or "").strip(),
                "raw_content": None,
                "domain": _extract_domain(url),
                "provider": "SerpAPI (Google Search)",
            })
        return items, None


async def execute_barcode_web_search(
    barcode: str,
    force_refresh: bool = False,
    gtin_14: Optional[str] = None,
    brand_hint: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute real-time live internet search queries for a validated barcode via the configured
    Search API provider with controlled retries, secondary fallback, and explicit error
    classification (not_configured, auth_failed, quota_exceeded, network_failure, no_match, ok).
    Never simulates or fabricates results.
    """
    status = get_search_configuration_status()
    if not status["configured"]:
        return {
            **status,
            "search_status": "not_configured",
            "queries_executed": [],
            "results": [],
            "errors": [status["configuration_error"]],
            "latency_ms": 0,
        }

    bc = barcode.strip()
    cache_key = f"v3:{bc}:{gtin_14 or ''}:{(brand_hint or '').strip().lower()}"
    now = time.time()
    if not force_refresh and cache_key in _SEARCH_CACHE:
        ts, cached_res = _SEARCH_CACHE[cache_key]
        if (now - ts) < _SEARCH_CACHE_TTL_SEC:
            return {**cached_res, "cached": True}

    settings = get_settings()
    primary = status["provider"]
    timeout = settings.WEB_SEARCH_TIMEOUT_SECONDS
    key_map = {
        "serper": settings.SERPER_API_KEY.strip(),
        "tavily": settings.TAVILY_API_KEY.strip(),
        "brave": settings.BRAVE_SEARCH_API_KEY.strip(),
        "serpapi": settings.SERPAPI_API_KEY.strip(),
    }
    dispatch_map = {
        "serper": _search_serper,
        "tavily": _search_tavily,
        "brave": _search_brave,
        "serpapi": _search_serpapi,
    }
    queries = generate_barcode_search_queries(bc, gtin_14=gtin_14, brand_hint=brand_hint)
    t0 = time.perf_counter()

    # Build ordered provider chain (primary + any configured fallback providers)
    provider_chain = [primary] + [p for p in ("serper", "tavily", "brave", "serpapi") if p != primary and key_map.get(p)]

    async def _run_one(prov: str, q: str) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        dispatch = dispatch_map[prov]
        api_key = key_map[prov]
        last_err: Optional[str] = None
        for attempt in range(2):
            try:
                if prov == "serper":
                    gl_param = "in" if (bc.startswith("890") or "India" in q) else None
                    hits, err = await dispatch(q, api_key, timeout, gl=gl_param)
                else:
                    hits, err = await dispatch(q, api_key, timeout)
                if not err:
                    return q, hits, None
                last_err = err
                # Do not retry auth or quota errors
                if err.startswith("auth_failed:") or err.startswith("quota_exceeded:"):
                    break
            except httpx.TimeoutException:
                last_err = f"network_failure:{prov} timeout"
            except Exception as exc:
                last_err = f"network_failure:{prov} {type(exc).__name__}"
            if attempt == 0:
                await asyncio.sleep(0.35)
        return q, [], last_err

    active_provider = primary
    responses: List[Tuple[str, List[Dict[str, Any]], Optional[str]]] = []
    for cand_prov in provider_chain:
        active_provider = cand_prov
        responses = await asyncio.gather(*(_run_one(cand_prov, q) for q in queries))
        all_auth_or_quota_fail = responses and all(
            err and (err.startswith("auth_failed:") or err.startswith("quota_exceeded:") or err.startswith("network_failure:"))
            for _, _, err in responses
        )
        if not all_auth_or_quota_fail:
            break

    latency_ms = int((time.perf_counter() - t0) * 1000)
    queries_executed: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen_urls: Dict[str, Dict[str, Any]] = {}

    for q, hits, err in responses:
        clean_err = err.split(":", 1)[1] if (err and ":" in err) else err
        queries_executed.append({
            "query": q,
            "results_count": len(hits),
            "error": clean_err,
            "error_code": err.split(":", 1)[0] if (err and ":" in err) else None,
        })
        if clean_err:
            errors.append(f"{q}: {clean_err}")
        for h in hits:
            url = h["url"]
            if url not in seen_urls:
                seen_urls[url] = {**h, "matched_queries": [q]}
            else:
                seen_urls[url]["matched_queries"].append(q)
                if not seen_urls[url].get("raw_content") and h.get("raw_content"):
                    seen_urls[url]["raw_content"] = h["raw_content"]

    results = list(seen_urls.values())
    if results:
        search_status = "ok"
    elif any("auth_failed:" in (e or "") for _, _, e in responses):
        search_status = "auth_failed"
    elif any("quota_exceeded:" in (e or "") for _, _, e in responses):
        search_status = "quota_exceeded"
    elif errors:
        search_status = "network_failure"
    else:
        search_status = "no_match"

    payload = {
        **status,
        "provider": active_provider,
        "provider_display": PROVIDER_META[active_provider]["display"],
        "search_status": search_status,
        "queries_executed": queries_executed,
        "results": results,
        "errors": errors,
        "latency_ms": latency_ms,
        "cached": False,
    }
    if results:
        _SEARCH_CACHE[cache_key] = (now, payload)
    return payload
