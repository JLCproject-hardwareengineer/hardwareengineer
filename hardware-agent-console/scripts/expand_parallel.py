"""Parallel expansion of the local JLCPCB component mirror.

Fetches official SMT catalog pages concurrently via curl subprocesses (the
sandbox proxy handles curl reliably), then feeds every item through the exact
same normalisation + de-dup + SQLite upsert logic used by the studio server.

Phases:
  1) Empty-keyword catalog window: pages 1..1000 (official ~100k cap).
  2) Letter + Chinese category keyword windows, each its own ~100k cap.

Compliance: official public SMT search API only, de-duplicated by component
code, no scraping, attribution preserved. Concurrency is bounded (default 8).
"""

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.studio import jlc_library as lib  # noqa: E402

JLC_URL = lib.JLC_SEARCH_URL


def fetch_page(keyword: str, page: int, page_size: int = 100, retries: int = 5) -> list[dict]:
    """Fetch one catalog page via curl with retries. Returns raw item list."""
    payload = json.dumps({"keyword": keyword, "currentPage": page, "pageSize": page_size},
                         ensure_ascii=False)
    cmd = ["curl", "-s", "--max-time", "25", "-X", "POST", JLC_URL,
           "-H", "Content-Type: application/json", "-d", payload]
    last = ""
    for attempt in range(retries):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=35).stdout
            data = json.loads(out)
            info = ((data or {}).get("data") or {}).get("componentPageInfo") or {}
            items = [x for x in (info.get("list") or []) if isinstance(x, dict)]
            return items  # empty list = past window or genuinely empty
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(0.3 * (attempt + 1))
    raise RuntimeError(f"page {page} failed after {retries} tries: {last[:80]}")


def known_codes() -> set[str]:
    conn = lib._connect()
    try:
        return {str(r[0]).upper() for r in conn.execute("SELECT code FROM parts")}
    finally:
        conn.close()


def normalize_items(items: list[dict], existing: set[str]) -> tuple[list[dict], set[str]]:
    """Build records for brand-new codes only; return (records, new_codes)."""
    records: list[dict] = []
    new_codes: set[str] = set()
    for it in items:
        code = str(it.get("componentCode") or "").strip().upper()
        if not code.startswith("C"):
            continue
        if str(it.get("componentBrandEn") or "").strip().upper() == "JLCPCB ASSEMBLY":
            continue
        if code in existing or code in new_codes:
            continue
        try:
            rec = lib.build_part_record(it, None, source="jlc_enumeration")
        except Exception:  # noqa: BLE001
            continue
        records.append(rec)
        new_codes.add(code)
    return records, new_codes


def run_window(keyword: str, *, max_pages: int, workers: int, existing: set[str],
               label: str, empty_stop: int = 3) -> dict:
    """Fetch a keyword window in parallel batches; upsert incrementally."""
    t0 = time.time()
    added = 0
    failed_pages = 0
    scanned = 0
    consecutive_empty = 0
    page = 1
    batch = workers * 3
    while page <= max_pages and consecutive_empty < empty_stop:
        pages = list(range(page, min(max_pages, page + batch - 1) + 1))
        results: dict[int, list[dict]] = {}
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(fetch_page, keyword, p): p for p in pages}
            for fut in as_completed(futs):
                p = futs[fut]
                try:
                    results[p] = fut.result()
                except Exception:  # noqa: BLE001
                    results[p] = []
                    failed_pages += 1
        batch_records: list[dict] = []
        batch_new: set[str] = set()
        batch_empty = 0
        for p in pages:  # preserve order so empty-stop is deterministic
            items = results.get(p, [])
            scanned += len(items)
            if not items:
                batch_empty += 1
                consecutive_empty += 1
            else:
                consecutive_empty = 0
            recs, codes = normalize_items(items, existing)
            batch_records.extend(recs)
            batch_new |= codes
        if batch_records:
            up = lib.upsert_parts(batch_records, kind="catalog_enum", query=keyword or "<all>")
            added += up["added"]
            existing |= batch_new
        total_db = None
        print(f"  [{label}] pages {pages[0]}-{pages[-1]} scanned={scanned} "
              f"+{added} fail={failed_pages} db~{len(existing)} elapsed={time.time()-t0:.0f}s",
              flush=True)
        page += batch
    return {"added": added, "failed": failed_pages, "scanned": scanned,
            "elapsed": time.time() - t0, "last_page": page - 1}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--catalog-pages", type=int, default=1000)
    ap.add_argument("--kw-pages", type=int, default=330)
    ap.add_argument("--skip-catalog", action="store_true")
    args = ap.parse_args()

    lib.init_db(load_seed=False)
    st = lib.library_stats()
    print(f"[START] db={st.get('total')} workers={args.workers}", flush=True)
    existing = known_codes()
    print(f"[START] known codes in memory: {len(existing)}", flush=True)

    grand = 0
    if not args.skip_catalog:
        print("[PHASE 1] empty-keyword catalog window", flush=True)
        r = run_window("", max_pages=args.catalog_pages, workers=args.workers,
                       existing=existing, label="catalog")
        grand += r["added"]
        print(f"[PHASE 1 DONE] +{r['added']} scanned={r['scanned']} "
              f"fail={r['failed']} elapsed={r['elapsed']:.0f}s", flush=True)

    letters = list("abcdefghijklmnopqrstuvwxyz")
    cn = ["电阻", "电容", "电感", "二极管", "三极管", "场效应管", "芯片", "集成电路",
          "连接器", "晶振", "LED", "光耦", "继电器", "保险丝", "变压器", "传感器",
          "稳压", "运放", "单片机", "MOS管", "模块", "电路板", "贴片", "封装"]
    keywords = list(dict.fromkeys(letters + cn))
    print(f"[PHASE 2] {len(keywords)} keyword windows", flush=True)
    for i, kw in enumerate(keywords, 1):
        try:
            r = run_window(kw, max_pages=args.kw_pages, workers=args.workers,
                           existing=existing, label=f"{i}/{len(keywords)}:{kw}")
            grand += r["added"]
            print(f"  == [{i}/{len(keywords)}] {kw!r} +{r['added']} "
                  f"elapsed={r['elapsed']:.0f}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  == [{i}/{len(keywords)}] {kw!r} ERROR {type(exc).__name__}: {exc}", flush=True)

    st = lib.library_stats()
    print(f"[FINAL] db={st.get('total')} official_fp={st.get('official_footprints')} "
          f"base={st.get('base_library')} extended={st.get('extended_library')} "
          f"grand_added=+{grand}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
