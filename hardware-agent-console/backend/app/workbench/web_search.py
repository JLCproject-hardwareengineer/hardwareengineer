"""Multi-backend web search for the reasoning pipeline.

Backends (all optional, each failure is isolated):
* Bing (cn.bing.com) HTML results
* Stack Exchange API (electronics / stackoverflow)
* GitHub repository search API

Results are cached in-process and on disk for a short TTL so repeated
reasoning steps over the same topic are instant.
"""

from __future__ import annotations

import hashlib
import html as html_mod
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from . import catalog as cat

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)
CACHE_TTL_S = 6 * 3600
_MEM_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_LOCK = threading.Lock()
_CLIENT = None


def _client():
    global _CLIENT
    if _CLIENT is None:
        import httpx

        _CLIENT = httpx.Client(trust_env=False, timeout=12.0, follow_redirects=True,
                               headers={"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    return _CLIENT


def _cache_dir() -> Path:
    d = cat.data_dir() / "cache" / "web"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _strip_tags(text: str) -> str:
    return html_mod.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _bing(query: str, limit: int) -> list[dict[str, Any]]:
    resp = _client().get("https://cn.bing.com/search", params={"q": query, "count": max(10, limit)})
    resp.raise_for_status()
    blocks = re.findall(r'<li class="b_algo".*?</li>', resp.text, flags=re.S)
    out: list[dict[str, Any]] = []
    for block in blocks:
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, flags=re.S)
        if not m:
            continue
        url = html_mod.unescape(m.group(1))
        if not url.startswith("http"):
            continue
        snippet = re.search(r"<p[^>]*>(.*?)</p>", block, flags=re.S)
        out.append({
            "title": _strip_tags(m.group(2))[:160],
            "url": url[:300],
            "snippet": _strip_tags(snippet.group(1))[:400] if snippet else "",
            "source": "bing",
        })
        if len(out) >= limit:
            break
    return out


def _stackexchange(query: str, limit: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for site in ("electronics", "stackoverflow"):
        resp = _client().get(
            "https://api.stackexchange.com/2.3/search/advanced",
            params={"order": "desc", "sort": "relevance", "q": query, "site": site,
                    "pagesize": max(1, min(limit, 6)), "filter": "default"},
        )
        if resp.status_code != 200:
            continue
        data = resp.json()
        for item in data.get("items") or []:
            out.append({
                "title": _strip_tags(str(item.get("title") or ""))[:160],
                "url": str(item.get("link") or "")[:300],
                "snippet": _strip_tags(str(item.get("title") or ""))[:300],
                "source": f"stackexchange:{site}",
                "score": int(item.get("score") or 0),
                "answered": bool(item.get("is_answered")),
            })
    return out[:limit]


def _github(query: str, limit: int) -> list[dict[str, Any]]:
    resp = _client().get(
        "https://api.github.com/search/repositories",
        params={"q": query, "per_page": max(1, min(limit, 6)), "sort": "stars"},
        headers={"Accept": "application/vnd.github+json"},
    )
    if resp.status_code != 200:
        return []
    data = resp.json()
    out = []
    for item in data.get("items") or []:
        out.append({
            "title": str(item.get("full_name") or "")[:120],
            "url": str(item.get("html_url") or "")[:300],
            "snippet": (str(item.get("description") or "") + f" · ★{item.get('stargazers_count', 0)}")[:300],
            "source": "github",
            "score": int(item.get("stargazers_count") or 0),
        })
    return out[:limit]


BACKENDS = {"bing": _bing, "stackexchange": _stackexchange, "github": _github}


def search(query: str, *, limit: int = 8, backends: list[str] | None = None,
           use_cache: bool = True) -> dict[str, Any]:
    """Search the web across all enabled backends in parallel; never raises."""
    started = time.perf_counter()
    query = (query or "").strip()
    if not query:
        return {"ok": False, "error": "empty query", "query": "", "results": [], "errors": [], "took_ms": 0}
    names = [b for b in (backends or list(BACKENDS)) if b in BACKENDS]
    key = hashlib.sha1(f"{query.lower()}|{limit}|{','.join(names)}".encode("utf-8")).hexdigest()
    now = time.time()
    with _LOCK:
        hit = _MEM_CACHE.get(key)
        if use_cache and hit and now - hit[0] < CACHE_TTL_S:
            res = dict(hit[1])
            res["cached"] = True
            return res
    if use_cache:
        disk = _cache_dir() / f"{key}.json"
        if disk.exists():
            try:
                payload = json.loads(disk.read_text(encoding="utf-8"))
                if now - float(payload.get("stored_at") or 0) < CACHE_TTL_S:
                    with _LOCK:
                        _MEM_CACHE[key] = (now, payload["result"])
                    res = dict(payload["result"])
                    res["cached"] = True
                    return res
            except Exception:  # noqa: BLE001
                pass

    results: list[dict[str, Any]] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=len(names) or 1) as pool:
        futs = {pool.submit(BACKENDS[name], query, limit): name for name in names}
        for fut, name in futs.items():
            try:
                items = fut.result(timeout=14)
                results.extend(items or [])
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {type(exc).__name__}")

    # rank: bing order first, then stackexchange/github by score; de-duplicate by URL
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for item in sorted(results, key=lambda r: (0 if r["source"] == "bing" else 1, -int(r.get("score") or 0))):
        url = item.get("url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        merged.append(item)
    payload = {
        "ok": bool(merged),
        "query": query,
        "results": merged[: max(limit, 1) * 2],
        "errors": errors,
        "cached": False,
        "took_ms": round((time.perf_counter() - started) * 1000, 1),
    }
    with _LOCK:
        _MEM_CACHE[key] = (now, payload)
    try:
        (_cache_dir() / f"{key}.json").write_text(
            json.dumps({"stored_at": now, "result": payload}, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:  # noqa: BLE001
        pass
    return payload


def search_url(query: str) -> str:
    """A browser search URL for the query (used as a citation fallback)."""
    return "https://cn.bing.com/search?q=" + quote_plus(query)
