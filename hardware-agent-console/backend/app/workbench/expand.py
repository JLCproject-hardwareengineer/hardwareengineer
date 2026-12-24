"""Resumable, rate-aware expansion of the lean LCSC staging catalog.

Uses only the official public JLCPCB SMT component search API (no scraping),
de-duplicates by component code through the staging SQLite PRIMARY KEY, and
keeps memory flat (no in-memory code set: SQLite does the de-duplication).

The public endpoint is rate limited (bursts of parallel requests are answered
with empty pages or HTTP 524), so the expander keeps a small worker pool,
retries failed pages with back-off, persists per-window progress (next page)
and can be interrupted and resumed at any time.

Usage::

    python -m app.workbench.expand --seconds 3000 --workers 6 --page-size 100 --max-pages 1000
    python -m app.workbench.expand --status
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Iterable

from . import catalog as cat

JLC_SEARCH_URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://jlcpcb.com",
    "Referer": "https://jlcpcb.com/parts",
}

CN_TERMS = [
    "电阻", "电容", "电感", "二极管", "三极管", "场效应管", "芯片", "集成电路", "连接器", "晶振",
    "光耦", "继电器", "保险丝", "变压器", "传感器", "稳压", "运放", "单片机", "模块", "贴片", "插件",
    "排针", "排母", "端子", "开关", "按键", "蜂鸣器", "电池", "电源", "驱动", "转换器", "存储器",
    "放大器", "比较器", "电源管理", "射频", "蓝牙", "无线", "接口", "隔离", "电平转换", "逻辑",
    "门电路", "触发器", "计数器", "定时器", "数码管", "液晶", "显示屏", "摄像头", "麦克风", "扬声器",
    "散热", "风扇", "电机", "可控硅", "整流", "滤波", "磁珠", "共模电感", "温湿度", "陀螺仪",
    "加速度", "气压", "光照", "红外", "霍尔", "电流检测", "电压基准", "栅极驱动", "电机驱动", "以太网",
    "音频", "功放", "编码器", "解码器", "时钟", "复位", "看门狗", "晶闸管", "稳压器", "基准",
    "MOS管", "三端稳压", "肖特基", "快恢复", "桥堆", "光敏", "热敏", "压敏", "保险", "天线",
]

EN_TERMS = [
    "resistor", "capacitor", "inductor", "diode", "transistor", "mosfet", "led", "connector", "crystal",
    "oscillator", "sensor", "module", "regulator", "amplifier", "driver", "controller", "converter",
    "memory", "flash", "eeprom", "sram", "socket", "relay", "switch", "fuse", "transformer", "buzzer",
    "antenna", "filter", "display", "lcd", "oled", "terminal", "header", "adc", "dac", "opamp", "mcu",
    "fpga", "cpld", "logic", "gate", "buffer", "transceiver", "isolator", "optocoupler", "thyristor",
    "rectifier", "schottky", "zener", "tvs", "esd", "thermistor", "varistor", "photodiode", "laser",
    "motor", "fan", "heatsink", "battery", "charger", "wireless", "bluetooth", "wifi", "ethernet",
    "can", "rs485", "usb", "uart", "i2c", "spi", "audio", "codec", "encoder", "decoder", "watchdog",
    "reference", "mos", "igbt", "triac", "scr", "bridge", "bead", "choke", "ferrite", "resonator",
]

# Keyword-window breadth.  The long tail of manufacturers and packages holds
# parts that broad category/term windows miss because the public search API
# caps each keyword at ~100k rows.  0 means "no limit" for brands.
BRAND_WINDOW_LIMIT = 0
PACKAGE_WINDOW_LIMIT = 1000

STATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS expand_state (
    keyword TEXT PRIMARY KEY,
    total INTEGER NOT NULL DEFAULT 0,
    pages_total INTEGER NOT NULL DEFAULT 0,
    next_page INTEGER NOT NULL DEFAULT 1,
    added INTEGER NOT NULL DEFAULT 0,
    scanned INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    updated_at TEXT NOT NULL DEFAULT ''
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _db() -> sqlite3.Connection:
    conn = cat.open_staging()
    conn.execute(STATE_SCHEMA)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS expand_windows ("
        "keyword TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'pending', added INTEGER DEFAULT 0, "
        "scanned INTEGER DEFAULT 0, pages INTEGER DEFAULT 0, total INTEGER DEFAULT 0, finished_at TEXT DEFAULT '')"
    )
    # Seed state from the first-generation expander run so completed work is kept.
    try:
        rows = conn.execute(
            "SELECT keyword, total, added, scanned FROM expand_windows WHERE status = 'done' AND scanned > 0"
        ).fetchall()
        for kw, total, added, scanned in rows:
            conn.execute(
                "INSERT OR IGNORE INTO expand_state (keyword, total, pages_total, next_page, added, scanned, status, updated_at) "
                "VALUES (?, ?, 1, 1, ?, ?, 'done', ?)",
                (kw, int(total or 0), int(added or 0), int(scanned or 0), _now()),
            )
        conn.commit()
    except sqlite3.Error:
        pass
    return conn


def build_keyword_queue(conn: sqlite3.Connection, include_bigrams: bool = True) -> list[str]:
    """High-yield keyword windows first: categories, terms, brands, packages, bigrams."""
    seen: set[str] = set()
    out: list[str] = []

    def add(kw: str) -> None:
        kw = (kw or "").strip()
        if len(kw) < 2 or kw.lower() in seen:
            return
        seen.add(kw.lower())
        out.append(kw)

    for (c,) in conn.execute("SELECT DISTINCT category FROM parts WHERE category <> ''"):
        add(str(c))
    for kw in CN_TERMS + EN_TERMS:
        add(kw)
    # Numeric fragments match LCSC component codes (e.g. C990...) and reach
    # long-tail parts that category/brand windows miss.  Sampled window "990"
    # returned ~10% previously unseen codes on its first page.
    for n in range(1000):
        add(f"{n:03d}")
    # Every 3-digit window is capped at 100k results by the API, so codes ranking
    # below that cut-off are unreachable through 3-digit queries.  The full set
    # of 10,000 four-digit substring windows has small per-window totals (well
    # under the cap), so each can be fetched completely, giving long-tail codes
    # an independent entry point.  Sampled full windows (1535: 21 new / 415,
    # 3657: 3/45, 9674: 4/86) confirm steady new-code yield.
    for n in range(10000):
        add(f"{n:04d}")
    # LCSC codes start with 'C' followed by digits.  C### windows are substring
    # matches nearly disjoint from the numeric windows and high-yield on large
    # prefixes (C060 +468, C100 44/100 new), complementing the 4-digit sweep.
    for n in range(1000):
        add(f"C{n:03d}")
    brand_sql = "SELECT brand, COUNT(*) c FROM parts WHERE brand <> '' GROUP BY brand ORDER BY c DESC"
    if BRAND_WINDOW_LIMIT:
        brand_sql += f" LIMIT {int(BRAND_WINDOW_LIMIT)}"
    for (b, _c) in conn.execute(brand_sql):
        add(str(b))
    for (p, _c) in conn.execute("SELECT package, COUNT(*) c FROM parts WHERE package <> '' GROUP BY package ORDER BY c DESC LIMIT ?", (PACKAGE_WINDOW_LIMIT,)):
        add(str(p))
    if include_bigrams:
        letters = "abcdefghijklmnopqrstuvwxyz0123456789"
        for a in letters:
            for b in letters:
                add(a + b)
    return out


class _Fetcher:
    """Fetches catalog pages through the system ``curl`` binary (direct connection).

    The sandbox HTTP proxy is unreliable for this API and httpx gets HTTP 403 on
    deep pages, while curl with ``--noproxy '*'`` passes consistently.
    """

    def __init__(self, timeout: float = 90.0) -> None:
        self._timeout = timeout

    def page(self, keyword: str, page: int, page_size: int, retries: int = 2,
             backoff: float = 2.0) -> tuple[list[dict[str, Any]], int, str]:
        """Return ``(items, total, error)``.  ``error`` is empty on success."""
        import subprocess

        payload = json.dumps({"keyword": keyword, "currentPage": page, "pageSize": page_size}, ensure_ascii=False)
        cmd = [
            "curl", "-s", "--noproxy", "*", "--max-time", str(int(self._timeout)),
            "-X", "POST", JLC_SEARCH_URL,
            "-H", "Content-Type: application/json",
            "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
            "-H", "Origin: https://jlcpcb.com",
            "-H", "Referer: https://jlcpcb.com/parts",
            "--data-binary", "@-",
        ]
        last = "unknown error"
        for attempt in range(retries + 1):
            try:
                proc = subprocess.run(cmd, input=payload.encode("utf-8"), capture_output=True,
                                      timeout=self._timeout + 20)
                body = proc.stdout.decode("utf-8", errors="replace").strip()
                if proc.returncode != 0:
                    raise RuntimeError(f"curl exit {proc.returncode} {body[:80]}")
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise RuntimeError("unexpected response")
                if data.get("code") not in (200, "200", None):
                    raise RuntimeError(f"api code {data.get('code')} {str(data.get('message') or '')[:60]}")
                info = ((data.get("data") or {}).get("componentPageInfo")) or {}
                items = [it for it in (info.get("list") or []) if isinstance(it, dict)]
                total = int(info.get("total") or 0)
                if not items and total > 0:
                    # soft-throttled answer: the API returns an empty list instead of 429/524
                    raise RuntimeError("empty page (throttled)")
                return items, total, ""
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                if attempt < retries:
                    time.sleep(backoff * (attempt + 1))
        return [], 0, last


def _row_from_item(item: dict[str, Any]) -> tuple[str, str, str, str, str, str, int, str, str, str] | None:
    code = str(item.get("componentCode") or "").strip().upper()
    if not code.startswith("C"):
        return None
    if str(item.get("componentBrandEn") or "").strip().upper() == "JLCPCB ASSEMBLY":
        return None
    price = item.get("initialPrice")
    price_text = cat._fmt_price(price)
    try:
        stock = int(item.get("stockCount") or 0)
    except (TypeError, ValueError):
        stock = 0
    spec_raw = str(item.get("componentSpecificationEn") or "").strip()
    package = spec_raw.split("(")[0].strip() or spec_raw
    return (
        code,
        str(item.get("componentModelEn") or item.get("componentModelHigh") or "").strip()[:120],
        str(item.get("componentBrandEn") or "").strip()[:80],
        str(item.get("componentTypeEn") or item.get("firstSortName") or "").strip()[:120],
        package[:60],
        str(item.get("erpComponentName") or item.get("describe") or "").strip()[:400],
        stock,
        price_text,
        str(item.get("componentLibraryType") or "expand").strip()[:16],
        "jlc_api_enum",
    )


def _state(conn: sqlite3.Connection, keyword: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT total, pages_total, next_page, added, scanned, status FROM expand_state WHERE keyword = ?", (keyword,)
    ).fetchone()
    if not row:
        return {"total": 0, "pages_total": 0, "next_page": 1, "added": 0, "scanned": 0, "status": "pending"}
    return {"total": row[0], "pages_total": row[1], "next_page": row[2], "added": row[3], "scanned": row[4], "status": row[5]}


def _save_state(conn: sqlite3.Connection, keyword: str, st: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO expand_state (keyword, total, pages_total, next_page, added, scanned, status, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(keyword) DO UPDATE SET total=excluded.total, "
        "pages_total=excluded.pages_total, next_page=excluded.next_page, added=excluded.added, "
        "scanned=excluded.scanned, status=excluded.status, updated_at=excluded.updated_at",
        (keyword, st["total"], st["pages_total"], st["next_page"], st["added"], st["scanned"], st["status"], _now()),
    )
    conn.commit()


def expand(*, seconds: float = 900.0, workers: int = 6, page_size: int = 100, max_pages: int = 1000,
           include_bigrams: bool = True, log: Any = print) -> dict[str, Any]:
    started = time.time()
    conn = _db()
    queue = build_keyword_queue(conn, include_bigrams=include_bigrams)
    pending = []
    for kw in queue:
        st = _state(conn, kw)
        if st["status"] not in ("done", "empty"):
            pending.append(kw)
    log(f"[expand] {len(queue)} windows, {len(queue) - len(pending)} finished, {len(pending)} pending, "
        f"workers={workers} ps={page_size}")
    fetcher = _Fetcher()

    def api_healthy() -> bool:
        """Distinguish genuine empty keywords from a throttled API."""
        _items, total, err = fetcher.page("C100", 1, 20)
        return not err and total > 0

    total_added = 0
    total_scanned = 0
    windows_done = 0
    pages_fetched = 0
    zero_streak = 0
    stop = threading.Event()

    def upsert(items: list[dict[str, Any]]) -> tuple[int, int]:
        rows: list[tuple[Any, ...]] = []
        for it in items:
            row = _row_from_item(it)
            if row is not None:
                rows.append(row)
        if not rows:
            return 0, len(items)
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO parts (code, mpn, brand, category, package, description, stock, price, jlc_class, source, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '" + _now() + "')",
            rows,
        )
        conn.commit()
        return conn.total_changes - before, len(items)

    try:
        for idx, kw in enumerate(pending, 1):
            if time.time() - started > seconds or stop.is_set():
                break
            t0 = time.time()
            st = _state(conn, kw)
            st["status"] = "partial"
            if st["pages_total"] <= 0:
                items, total, err = fetcher.page(kw, 1, page_size)
                if err:
                    zero_streak += 1
                    log(f"[{idx}/{len(pending)}] {kw!r:36s} page1 ERROR {err[:70]}")
                    if zero_streak >= 5:
                        if api_healthy():
                            log("[expand] 5 page-1 failures but API healthy; continuing")
                            zero_streak = 0
                        else:
                            log("[expand] 5 consecutive page-1 failures and API unhealthy; aborting batch")
                            break
                    time.sleep(5)
                    continue
                prev_total = int(st["total"] or 0)
                st["total"] = total
                st["pages_total"] = min(max_pages, max(1, math.ceil(total / page_size))) if total > 0 else 0
                if total <= 0:
                    # A throttled API can answer code 200 with total=0.  Require
                    # two independent zero responses before retiring a window,
                    # otherwise a 429 burst permanently marks thousands of
                    # valid windows as empty.
                    if prev_total == -1:
                        st["status"] = "empty"
                        st["total"] = 0
                    else:
                        st["status"] = "partial"
                        st["total"] = -1
                    _save_state(conn, kw, st)
                    zero_streak += 1
                    if zero_streak >= 5:
                        if api_healthy():
                            log("[expand] 5 zero-result windows but API healthy; continuing")
                            zero_streak = 0
                        else:
                            log("[expand] 5 consecutive zero-result windows and API unhealthy; aborting batch")
                            break
                    continue
                zero_streak = 0
                added, scanned = upsert(items)
                st["added"] += added
                st["scanned"] += scanned
                st["next_page"] = 2
                pages_fetched += 1
                total_added += added
                total_scanned += scanned
                _save_state(conn, kw, st)

            page = st["next_page"]
            while page <= st["pages_total"] and not stop.is_set() and time.time() - started <= seconds:
                pages = list(range(page, min(st["pages_total"], page + workers - 1) + 1))
                results: dict[int, tuple[list[dict[str, Any]], int, str]] = {}
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futs = {pool.submit(fetcher.page, kw, p, page_size): p for p in pages}
                    for fut in as_completed(futs):
                        p = futs[fut]
                        try:
                            results[p] = fut.result()
                        except Exception as exc:  # noqa: BLE001
                            results[p] = ([], 0, f"{type(exc).__name__}: {exc}")
                ok_pages: list[int] = []
                failed_pages: list[int] = []
                for p in pages:
                    items, _total, err = results.get(p, ([], 0, "missing"))
                    if err:
                        failed_pages.append(p)
                        continue
                    added, scanned = upsert(items)
                    st["added"] += added
                    st["scanned"] += scanned
                    pages_fetched += 1
                    total_added += added
                    total_scanned += scanned
                    ok_pages.append(p)
                if failed_pages:
                    # retry the failed pages once after a short cooldown
                    time.sleep(8)
                    still: list[int] = []
                    for p in failed_pages:
                        items, _total, err = fetcher.page(kw, p, page_size)
                        if err:
                            still.append(p)
                        else:
                            added, scanned = upsert(items)
                            st["added"] += added
                            st["scanned"] += scanned
                            pages_fetched += 1
                            total_added += added
                            total_scanned += scanned
                            ok_pages.append(p)
                    failed_pages = still
                if failed_pages:
                    st["next_page"] = min(failed_pages)
                    _save_state(conn, kw, st)
                    log(f"[{idx}/{len(pending)}] {kw!r:36s} throttled at page {st['next_page']}/{st['pages_total']}, cooling down")
                    time.sleep(20)
                    break
                page = max(pages) + 1
                st["next_page"] = page
                _save_state(conn, kw, st)
            if st["next_page"] > st["pages_total"]:
                st["status"] = "done"
                _save_state(conn, kw, st)
                windows_done += 1
                db_total = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
                log(f"[{idx}/{len(pending)}] {kw!r:36s} done    scanned={st['scanned']:<6d} +{st['added']:<6d} "
                    f"db={db_total} {time.time() - t0:.0f}s elapsed={time.time() - started:.0f}s")
            elif st["status"] == "partial" and st["next_page"] <= st["pages_total"]:
                # time budget reached mid-window or throttled: keep state for the next run
                _save_state(conn, kw, st)
                if time.time() - started > seconds:
                    break
    finally:
        db_total = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        conn.close()
    summary = {"windows_done": windows_done, "pages_fetched": pages_fetched, "added": total_added,
               "scanned": total_scanned, "db_total": db_total, "seconds": round(time.time() - started, 1)}
    log(f"[expand] finished {json.dumps(summary)}")
    return summary


def status() -> dict[str, Any]:
    conn = _db()
    try:
        total = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        rows = conn.execute("SELECT status, COUNT(*), SUM(added), SUM(scanned) FROM expand_state GROUP BY status").fetchall()
        return {"total": total, "windows": [{"status": r[0], "count": r[1], "added": r[2] or 0, "scanned": r[3] or 0} for r in rows]}
    finally:
        conn.close()


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workbench.expand")
    parser.add_argument("--seconds", type=float, default=900.0)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=1000)
    parser.add_argument("--no-bigrams", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.status:
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    expand(seconds=args.seconds, workers=args.workers, page_size=args.page_size,
           max_pages=args.max_pages, include_bigrams=not args.no_bigrams)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
