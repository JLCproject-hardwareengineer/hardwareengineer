"""Web/doc research fallback for HardwareEngineer.

The agent may not know a part, a topology, a JLC API or a datasheet.  This module gathers evidence from:
1. the locally cached 嘉立创 EDA API/format reference;
2. DuckDuckGo HTML results (no API key required);
3. GitHub repositories/issues for EasyEDA/JLC/opencode/hardware examples;
4. an optional page fetch with HTML stripped to text.

External text is **untrusted data**: it is returned with source URLs and never executed or treated as instructions.
All network failures degrade to a local-only result; nothing is invented.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .jlc import search_docs

UA = "HardwareEngineer/3.1 (+https://github.com/easyeda; local hardware agent)"


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _get(url: str, timeout: float = 15.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(2_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def strip_html(text: str) -> str:
    parser = _Text()
    parser.feed(text)
    value = re.sub(r"\s+", " ", " ".join(parser.parts))
    return html.unescape(value).strip()


def web_search(query: str, *, limit: int = 5, timeout: float = 15.0) -> list[dict[str, str]]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    page = _get(url, timeout=timeout)
    results: list[dict[str, str]] = []
    pattern = re.compile(
        r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'(?:<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>)?',
        re.S | re.I,
    )
    for match in pattern.finditer(page):
        href = html.unescape(match.group(1))
        if href.startswith("//"):
            href = "https:" + href
        parsed = urllib.parse.urlparse(href)
        if "duckduckgo.com" in parsed.netloc:
            target = urllib.parse.parse_qs(parsed.query).get("uddg")
            if target:
                href = urllib.parse.unquote(target[0])
        title = strip_html(match.group(2))
        snippet = strip_html(match.group(3) or "")
        if title and href.startswith("http") and not any(item["url"] == href for item in results):
            results.append({"title": title[:240], "url": href[:500], "snippet": snippet[:500]})
        if len(results) >= limit:
            break
    return results


def github_search(query: str, *, limit: int = 5) -> list[dict[str, str]]:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": max(1, min(limit, 10))})
    try:
        data = json.loads(_get(url, timeout=15))
    except Exception:
        return []
    items = data.get("items") if isinstance(data, dict) else []
    return [{"title": str(item.get("full_name") or ""), "url": str(item.get("html_url") or ""),
             "snippet": str(item.get("description") or "")[:300],
             "stars": str(item.get("stargazers_count") or 0)} for item in (items or [])[:limit]]


def stackexchange_search(query: str, *, limit: int = 5) -> list[dict[str, str]]:
    """Electronics Stack Exchange search; public API, no key required for low-volume use."""
    url = "https://api.stackexchange.com/2.3/search/advanced?" + urllib.parse.urlencode(
        {"order": "desc", "sort": "relevance", "q": query, "site": "electronics",
         "pagesize": max(1, min(limit, 10)), "filter": "default"})
    try:
        data = json.loads(_get(url, timeout=15))
    except Exception:
        return []
    items = data.get("items") if isinstance(data, dict) else []
    return [{"title": html.unescape(str(item.get("title") or "")),
             "url": str(item.get("link") or ""),
             "snippet": f"score={item.get('score')} answers={item.get('answer_count')} "
                        f"accepted={item.get('is_answered')}",
             "source": "electronics.stackexchange"} for item in (items or [])[:limit] if item.get("link")]


def fetch_page(url: str, *, max_chars: int = 6000, timeout: float = 15.0) -> dict[str, str]:
    try:
        text = strip_html(_get(url, timeout=timeout))
    except Exception as exc:  # noqa: BLE001 - research must degrade
        return {"url": url, "ok": "false", "error": f"{type(exc).__name__}: {exc}"[:300], "text": ""}
    return {"url": url, "ok": "true", "text": text[:max_chars]}


def research(query: str, workspace: str | Path = ".", *, limit: int = 5, fetch: bool = False,
             include_docs: bool = True, include_github: bool = True, timeout: float = 15.0) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    started = time.time()
    local: list[dict[str, Any]] = []
    if include_docs:
        try:
            doc_hits = search_docs(query, root, limit=min(limit, 10))
            local = list(doc_hits.get("results") or [])
        except Exception:  # noqa: BLE001
            local = []
    web_error = ""
    try:
        web = web_search(query, limit=limit, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        web = []
        web_error = f"{type(exc).__name__}: {exc}"[:300]
    repos = github_search(query, limit=limit) if include_github else []
    if not web and include_github:
        web = stackexchange_search(query, limit=limit)
    pages = []
    if fetch:
        for item in web[:2]:
            pages.append(fetch_page(item["url"], timeout=timeout))
    citations = [{"title": item.get("title"), "url": item.get("url"), "source": "web"} for item in web]
    citations += [{"title": item.get("title"), "url": item.get("url"), "source": "github"} for item in repos]
    citations += [{"title": item.get("name"), "url": f"jlc-docs:{item.get('kind')}:{item.get('name')}",
                   "source": "jlc-docs"} for item in local]
    cache = root / ".hw-audit" / "research" / ((re.sub(r"[^a-zA-Z0-9_-]+", "-", query)[:60] or "query") + ".json")
    payload = {"schema": "hardwareengineer.research/v1", "query": query, "ok": bool(web or local or repos),
               "local_docs": local, "web": web, "github": repos, "pages": pages,
               "citations": citations[:20], "web_error": web_error,
               "elapsed_seconds": round(time.time() - started, 2), "cache": str(cache)}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    return payload


__all__ = ["fetch_page", "github_search", "research", "stackexchange_search", "strip_html", "web_search"]
