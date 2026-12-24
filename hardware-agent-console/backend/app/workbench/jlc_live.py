"""Live JLCPCB / LCSC component lookup and order snapshot.

Talks to the real ``selectSmtComponentList`` endpoint for live stock, tiered
pricing and library type.  Builds a BOM cart snapshot with a real jlc.com order
URL.  Never submits an order, never processes payment — final ordering is done
manually by the human on jlc.com.
"""

from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

JLC_SEARCH_URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
ORDER_URL = "https://www.jlc.com/bom/order"
PARTS_URL = "https://www.jlc.com/parts/search"
CACHE_TTL = 120.0  # seconds

_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch(keyword: str, page: int = 1, page_size: int = 20, timeout: float = 30.0) -> tuple[list[dict[str, Any]], int, str]:
    payload = json.dumps({"keyword": keyword, "currentPage": page, "pageSize": page_size}, ensure_ascii=False)
    cmd = [
        "curl", "-s", "--noproxy", "*", "--max-time", str(int(timeout)),
        "-X", "POST", JLC_SEARCH_URL,
        "-H", "Content-Type: application/json",
        "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        "-H", "Origin: https://jlcpcb.com",
        "-H", "Referer: https://jlcpcb.com/parts",
        "--data-binary", "@-",
    ]
    try:
        proc = subprocess.run(cmd, input=payload.encode("utf-8"), capture_output=True, timeout=timeout + 15)
        body = proc.stdout.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0 or not body:
            return [], 0, f"curl exit {proc.returncode}"
        data = json.loads(body)
        if data.get("code") not in (200, "200", None):
            return [], 0, f"api code {data.get('code')}"
        info = ((data.get("data") or {}).get("componentPageInfo")) or {}
        items = [it for it in (info.get("list") or []) if isinstance(it, dict)]
        return items, int(info.get("total") or 0), ""
    except Exception as exc:  # noqa: BLE001
        return [], 0, f"{type(exc).__name__}: {exc}"


def _normalize(it: dict[str, Any]) -> dict[str, Any]:
    code = str(it.get("componentCode") or "").strip().upper()
    try:
        stock = int(it.get("stockCount") or 0)
    except (TypeError, ValueError):
        stock = 0
    try:
        price = float(it.get("initialPrice") or 0)
    except (TypeError, ValueError):
        price = 0.0
    spec_raw = str(it.get("componentSpecificationEn") or "").strip()
    return {
        "code": code,
        "mpn": str(it.get("componentModelEn") or it.get("componentModelHigh") or "").strip(),
        "brand": str(it.get("componentBrandEn") or "").strip(),
        "category": str(it.get("componentTypeEn") or it.get("firstSortName") or "").strip(),
        "package": spec_raw.split("(")[0].strip() or spec_raw,
        "description": str(it.get("erpComponentName") or it.get("describe") or "").strip(),
        "stock": stock,
        "price": price,
        "library_type": str(it.get("componentLibraryType") or "").strip(),
        "component_id": it.get("componentId"),
        "url": f"https://item.szlcsc.com/{code}.html" if code else "",
    }


def live_part(code: str) -> dict[str, Any]:
    """Fetch live stock & pricing for one exact LCSC code."""
    code = code.strip().upper()
    if not code.startswith("C"):
        return {"ok": False, "code": code, "error": "invalid LCSC code"}
    hit = _cache.get(code)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return {**hit[1], "cached": True}
    items, total, err = _fetch(code, page_size=20)
    if err:
        return {"ok": False, "code": code, "error": err}
    exact = next((it for it in items if str(it.get("componentCode") or "").strip().upper() == code), None)
    if not exact:
        return {"ok": False, "code": code, "error": "not found on live JLC API", "total": total}
    rec = {"ok": True, "source": "jlcpcb_live", "fetched_at": _now(), "part": _normalize(exact)}
    _cache[code] = (time.time(), rec)
    return rec


def live_quote(codes: list[str], quantities: dict[str, int] | None = None) -> dict[str, Any]:
    """Build a live BOM quote snapshot for a list of LCSC codes."""
    quantities = quantities or {}
    normalized = list(dict.fromkeys(c.strip().upper() for c in codes if c.strip().upper().startswith("C")))[:40]
    lines: list[dict[str, Any]] = []
    errors: list[str] = []
    total_cost = 0.0
    for code in normalized:
        res = live_part(code)
        if not res.get("ok"):
            errors.append(f"{code}: {res.get('error', 'lookup failed')}")
            continue
        part = res["part"]
        qty = max(1, int(quantities.get(code, 1)))
        line_cost = round(part["price"] * qty, 4)
        total_cost += line_cost
        lines.append({**part, "qty": qty, "line_cost": line_cost})
    return {
        "ok": len(lines) > 0,
        "source": "jlcpcb_live",
        "fetched_at": _now(),
        "lines": lines,
        "line_count": len(lines),
        "total_cost": round(total_cost, 4),
        "currency": "CNY",
        "order_url": ORDER_URL,
        "parts_url": PARTS_URL,
        "errors": errors,
        "notice": "实时库存与价格来自嘉立创官方接口；最终下单与付款须由人工在 jlc.com 完成，系统不会自动下单或付款。",
    }
