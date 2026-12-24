"""Expand the local JLCPCB component mirror via the official SMT search API.

Strategy (compliance-safe, rate limited, no scraping):
  1. Wait for the already-running full-catalog enumeration job to finish.
  2. Submit a series of keyword-scoped enumeration jobs, each opening its own
     official ~100k query window, to reach parts beyond the single catalog
     window. Jobs are serialized so the shared resumable cursor never races.

Every job uses reset_cursor=True so each keyword starts at page 1; the local
mirror de-duplicates by component code, so repeated codes are simply skipped.
"""

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8010/api/studio/library"
CATALOG_JOB = sys.argv[1] if len(sys.argv) > 1 else ""

# High-yield, mutually distinct query windows. Single letters slice the catalog
# by MPN content; Chinese category terms hit JLC's中文分类 metadata.
LETTERS = list("abcdefghijklmnopqrstuvwxyz")
CN_TERMS = [
    "电阻", "电容", "电感", "二极管", "三极管", "场效应管", "芯片", "集成电路",
    "连接器", "晶振", "LED", "光耦", "继电器", "保险丝", "变压器", "传感器",
    "稳压", "运放", "MCU", "MOS管", "MCU", "单片机", "模块", "集成电路",
]
KEYWORDS = list(dict.fromkeys(LETTERS + CN_TERMS))
PAGES_PER_JOB = 250
DELAY_S = 0.15


def api_get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=60) as resp:
        return json.load(resp)


def api_post(path: str, body: dict) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def wait_job(job_id: str, timeout_s: float = 5400.0) -> dict:
    started = time.time()
    last_logged = -1
    while time.time() - started < timeout_s:
        job = api_get(f"/jobs/{job_id}")
        status = job.get("status")
        done = int(job.get("done_steps") or 0)
        if done // 50 > last_logged // 50:
            last_logged = done
            print(
                f"    progress {done}/{job.get('total_steps')} "
                f"added={job.get('added')} db={job.get('total_in_db')}",
                flush=True,
            )
        if status in ("done", "failed", "cancelled"):
            return job
        time.sleep(4)
    return api_get(f"/jobs/{job_id}")


def summary(label: str) -> None:
    stats = api_get("/stats")
    print(
        f"[TOTAL] {label}: db={stats.get('total')} "
        f"official_fp={stats.get('official_footprints')} "
        f"base={stats.get('base_library')} extended={stats.get('extended_library')}",
        flush=True,
    )


def main() -> int:
    print("[START] expand_library", flush=True)
    summary("before")

    if CATALOG_JOB:
        print(f"[WAIT] catalog job {CATALOG_JOB}", flush=True)
        cat = wait_job(CATALOG_JOB, timeout_s=1800.0)
        print(
            f"[CATALOG] status={cat.get('status')} added={cat.get('added')} "
            f"failed={cat.get('failed')} db={cat.get('total_in_db')} "
            f"msg={str(cat.get('message', ''))[:80]}",
            flush=True,
        )
        summary("after-catalog")

    grand_added = 0
    for idx, kw in enumerate(KEYWORDS, 1):
        try:
            res = api_post(
                "/enumerate",
                {
                    "scope": "custom",
                    "keywords": [kw],
                    "pages": PAGES_PER_JOB,
                    "page_size": 100,
                    "delay_s": DELAY_S,
                    "fetch_detail": False,
                    "reset_cursor": True,
                },
            )
            job_id = res["job"]["id"]
            job = wait_job(job_id)
            added = int(job.get("added") or 0)
            grand_added += added
            print(
                f"[{idx:02d}/{len(KEYWORDS)}] kw={kw!r:12s} status={job.get('status'):9s} "
                f"added=+{added:<6d} failed={job.get('failed')} db={job.get('total_in_db')}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - one bad keyword must not abort the batch
            print(f"[{idx:02d}/{len(KEYWORDS)}] kw={kw!r} ERROR {type(exc).__name__}: {exc}", flush=True)

    summary("final")
    print(f"[DONE] keyword windows added +{grand_added}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
