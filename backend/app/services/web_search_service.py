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


def generate_barcode_search_queries(barcode: str) -> List[str]:
    """Generate focused multi-angle search queries for a validated GTIN barcode."""
    bc = barcode.strip()
    return [
        f'"{bc}"',
        f'"{bc}" product',
        f'"{bc}" MRP India',
        f'"{bc}" brand quantity',
        f'"{bc}" ingredients nutrition',
    ]


def _extract_domain(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


async def _search_serper(query: str, api_key: str, timeout: float) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "gl": "in", "hl": "en", "num": 8},
        )
        if resp.status_code != 200:
            return [], f"Serper HTTP {resp.status_code}"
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
            return [], f"Tavily HTTP {resp.status_code}"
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
            return [], f"Brave HTTP {resp.status_code}"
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
            return [], f"SerpAPI HTTP {resp.status_code}"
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
) -> Dict[str, Any]:
    """
    Execute real-time live internet search queries for a validated barcode via the configured
    Search API provider. Never simulates or fabricates results when unconfigured.
    """
    status = get_search_configuration_status()
    if not status["configured"]:
        return {
            **status,
            "queries_executed": [],
            "results": [],
            "errors": [status["configuration_error"]],
            "latency_ms": 0,
        }

    bc = barcode.strip()
    now = time.time()
    if not force_refresh and bc in _SEARCH_CACHE:
        ts, cached_res = _SEARCH_CACHE[bc]
        if (now - ts) < _SEARCH_CACHE_TTL_SEC:
            return {**cached_res, "cached": True}

    settings = get_settings()
    provider = status["provider"]
    timeout = settings.WEB_SEARCH_TIMEOUT_SECONDS
    key_map = {
        "serper": settings.SERPER_API_KEY.strip(),
        "tavily": settings.TAVILY_API_KEY.strip(),
        "brave": settings.BRAVE_SEARCH_API_KEY.strip(),
        "serpapi": settings.SERPAPI_API_KEY.strip(),
    }
    api_key = key_map[provider]
    dispatch = {
        "serper": _search_serper,
        "tavily": _search_tavily,
        "brave": _search_brave,
        "serpapi": _search_serpapi,
    }[provider]

    queries = generate_barcode_search_queries(bc)
    t0 = time.perf_counter()

    async def _run_one(q: str) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
        try:
            hits, err = await dispatch(q, api_key, timeout)
            return q, hits, err
        except httpx.TimeoutException:
            return q, [], f"{provider} timeout"
        except Exception as exc:
            return q, [], f"{provider} {type(exc).__name__}"

    responses = await asyncio.gather(*(_run_one(q) for q in queries))
    latency_ms = int((time.perf_counter() - t0) * 1000)

    queries_executed: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen_urls: Dict[str, Dict[str, Any]] = {}

    for q, hits, err in responses:
        queries_executed.append({
            "query": q,
            "results_count": len(hits),
            "error": err,
        })
        if err:
            errors.append(f"{q}: {err}")
        for h in hits:
            url = h["url"]
            if url not in seen_urls:
                seen_urls[url] = {**h, "matched_queries": [q]}
            else:
                seen_urls[url]["matched_queries"].append(q)
                if not seen_urls[url].get("raw_content") and h.get("raw_content"):
                    seen_urls[url]["raw_content"] = h["raw_content"]

    results = list(seen_urls.values())
    payload = {
        **status,
        "queries_executed": queries_executed,
        "results": results,
        "errors": errors,
        "latency_ms": latency_ms,
        "cached": False,
    }
    if results:
        _SEARCH_CACHE[bc] = (now, payload)
    return payload
