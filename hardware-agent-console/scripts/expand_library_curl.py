"""Expand the local JLCPCB component mirror using a curl-based fetcher.

The sandbox HTTP proxy handles curl's CONNECT tunnel reliably but not httpx's,
so we inject a subprocess-curl fetcher into the real jlc_library.enumerate_catalog
function. All dedup / normalisation / cursor / SQLite logic is reused unchanged.

Phase 1: continue the empty-keyword catalog from the current cursor up to the
         official ~100k single-query window (the highest-yield path).
Phase 2: run letter + Chinese category keywords, each opening its own ~100k
         window, to reach parts beyond the catalog window.

Compliance: official public SMT search API only, rate limited, resumable, no
scraping, de-duplicated by component code.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.studio import jlc_library as lib  # noqa: E402

JLC_URL = lib.JLC_SEARCH_URL


def curl_fetcher(keyword: str, *, page: int = 1, page_size: int = 20, library_type: str | None = None,
                 retries: int = 6) -> dict:
    payload: dict = {"keyword": keyword, "currentPage": page, "pageSize": page_size}
    if library_type in ("base", "expand"):
        payload["componentLibraryType"] = library_type
    body = json.dumps(payload, ensure_ascii=False)
    cmd = [
        "curl", "-s", "--max-time", "25", "-X", "POST", JLC_URL,
        "-H", "Content-Type: application/json", "-d", body,
    ]
    last = "unknown"
    for attempt in range(retries):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=35).stdout
            data = json.loads(out)
            info = ((data or {}).get("data") or {}).get("componentPageInfo") or {}
            items = [it for it in (info.get("list") or []) if isinstance(it, dict)]
            if items or int(info.get("total") or 0) > 0:
                return {"total": int(info.get("total") or 0), "items": items, "raw": data}
            # valid JSON with total=0 => genuinely past the window, not an error
            return {"total": 0, "items": [], "raw": data}
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {str(exc)[:80]}"
        time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"curl fetch failed after {retries} tries: {last}")


LETTERS = list("abcdefghijklmnopqrstuvwxyz")
CN_TERMS = [
    "电阻", "电容", "电感", "二极管", "三极管", "场效应管", "芯片", "集成电路",
    "连接器", "晶振", "LED", "光耦", "继电器", "保险丝", "变压器", "传感器",
    "稳压", "运放", "单片机", "MOS管", "模块", "电路板", "贴片", "封装",
]
KW_PAGES = 320          # pages per keyword window (~32k rows each)
DELAY = 0.05


def run_window(label: str, *, keywords: list[str], pages: int, reset_cursor: bool) -> dict:
    printed = -1

    def progress(d: dict) -> None:
        nonlocal printed
        step = d.get("done_steps", 0)
        if step // 25 > printed // 25 or d.get("message"):
            printed = step
            print(f"    [{label}] {step}/{d.get('total_steps')} +{d.get('added')} "
                  f"skip={d.get('skipped')} fail={d.get('failed')} db={d.get('total_in_db')} "
                  f"{str(d.get('message', ''))[:50]}", flush=True)

    t0 = time.time()
    res = lib.enumerate_catalog(
        pages=pages, page_size=100, keywords=keywords,
        fetch_detail=False, delay_s=DELAY,
        reset_cursor=reset_cursor, fetcher_search=curl_fetcher,
        on_progress=progress,
    )
    print(f"  [{label}] DONE +{res['added']} skip={res['skipped']} fail={res['failed']} "
          f"db={res['total_in_db']} scan={res['scanned']} elapsed={time.time()-t0:.1f}s", flush=True)
    return res


def main() -> int:
    lib.init_db(load_seed=False)
    st = lib.library_stats()
    print(f"[START] db={st.get('total')} official_fp={st.get('official_footprints')}", flush=True)

    # Phase 1: continue catalog from current cursor toward the 100k window.
    print("[PHASE 1] continue empty-keyword catalog window (no cursor reset)", flush=True)
    r1 = run_window("catalog", keywords=[""], pages=1000, reset_cursor=False)

    # Phase 2: keyword windows for parts beyond the catalog cap.
    print(f"[PHASE 2] {len(LETTERS) + len(CN_TERMS)} keyword windows", flush=True)
    grand = 0
    all_kw = list(dict.fromkeys(LETTERS + CN_TERMS))
    for i, kw in enumerate(all_kw, 1):
        try:
            r = run_window(f"{i}/{len(all_kw)}:{kw}", keywords=[kw], pages=KW_PAGES, reset_cursor=True)
            grand += r["added"]
        except Exception as exc:  # noqa: BLE001
            print(f"  [{i}/{len(all_kw)}:{kw}] ERROR {type(exc).__name__}: {exc}", flush=True)

    st = lib.library_stats()
    print(f"[FINAL] db={st.get('total')} official_fp={st.get('official_footprints')} "
          f"base={st.get('base_library')} extended={st.get('extended_library')} "
          f"phase2_added=+{grand}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
