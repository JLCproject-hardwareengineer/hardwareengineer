"""Import the public ``jlcparts`` cache.sqlite3 into the workbench staging catalog.

The community-maintained jlcparts project publishes a full JLC/LCSC component cache
(https://yaqwsx.github.io/jlcparts/data/cache.zip, split into cache.z01..zNN).
It contains hundreds of thousands of long-tail LCSC codes that the JLC
``selectSmtComponentList`` search API does not surface under any short keyword,
because the search index caps each keyword at 100k ranked results.

This module merges only *new* codes (INSERT OR IGNORE) so existing API-enumerated
rows are never overwritten, and optionally backfills empty metadata fields.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SOURCE = "jlcparts_cache"
_PRICE_RE = re.compile(r"^\s*\d+\s*-\s*(?:\d+|-)\s*:\s*([0-9.]+)")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _first_price(price_text: str) -> str:
    """Take the first unit price from a tier string like '1-199:0.0116,200-599:0.0092'."""
    if not price_text:
        return ""
    first = price_text.split(",")[0]
    m = _PRICE_RE.match(first)
    if m:
        return m.group(1)
    # fallback: plain numeric price
    try:
        return str(float(first.strip()))
    except ValueError:
        return ""


def _rows(cache: sqlite3.Connection, include_lcsc: bool = True) -> Iterable[tuple[Any, ...]]:
    ts = _now()
    sql = (
        "SELECT lcsc, mfr, manufacturer, category, subcategory, package, description, stock, price, library_type "
        "FROM jlc_components WHERE present = 1"
    )
    for lcsc, mfr, mfg, cat, subcat, pkg, desc, stock, price, lib in cache.execute(sql):
        code = f"C{lcsc}"
        full_cat = f"{cat} / {subcat}" if cat and subcat else (cat or subcat or "")
        yield (
            code,
            (mfr or "")[:120],
            (mfg or "")[:80],
            full_cat[:120],
            (pkg or "")[:60],
            (desc or "")[:400],
            int(stock or 0),
            _first_price(price or "")[:24],
            (lib or "expand")[:16],
            SOURCE,
            ts,
        )
    if include_lcsc:
        for (lcsc,) in cache.execute("SELECT lcsc FROM lcsc_components"):
            yield (f"C{lcsc}", "", "", "", "", "", 0, "", "expand", SOURCE, ts)


def import_cache(cache_path: str | Path, staging_path: str | Path, *, chunk_size: int = 20000) -> dict[str, Any]:
    started = time.time()
    cache = sqlite3.connect(f"file:{Path(cache_path).resolve()}?mode=ro", uri=True)
    staging = sqlite3.connect(str(staging_path))
    try:
        existing = {r[0] for r in staging.execute("SELECT code FROM parts")}
        before = len(existing)
        added = 0
        batch: list[tuple[Any, ...]] = []
        for row in _rows(cache):
            if row[0] in existing:
                continue
            existing.add(row[0])
            batch.append(row)
            if len(batch) >= chunk_size:
                staging.executemany(
                    "INSERT OR IGNORE INTO parts "
                    "(code, mpn, brand, category, package, description, stock, price, jlc_class, source, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    batch,
                )
                staging.commit()
                added += len(batch)
                batch.clear()
        if batch:
            staging.executemany(
                "INSERT OR IGNORE INTO parts "
                "(code, mpn, brand, category, package, description, stock, price, jlc_class, source, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                batch,
            )
            staging.commit()
            added += len(batch)
        total = int(staging.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        return {
            "before": before,
            "added": added,
            "total": total,
            "seconds": round(time.time() - started, 1),
        }
    finally:
        cache.close()
        staging.close()


def enrich_from_cache(cache_path: str | Path, staging_path: str | Path, *, chunk_size: int = 20000) -> dict[str, Any]:
    """Backfill only empty brand/category/description/price fields on existing rows.

    Never overwrites non-empty metadata produced by the JLC search API.
    """
    started = time.time()
    cache = sqlite3.connect(f"file:{Path(cache_path).resolve()}?mode=ro", uri=True)
    staging = sqlite3.connect(str(staging_path))
    try:
        # Load existing rows that have at least one enrichable empty field.
        targets = {
            r[0]: r[1:]
            for r in staging.execute(
                "SELECT code, brand, category, description, price FROM parts "
                "WHERE brand='' OR category='' OR description='' OR price=''"
            )
        }
        updated = 0
        batch: list[tuple[Any, ...]] = []
        sql = (
            "SELECT lcsc, manufacturer, category, subcategory, description, price "
            "FROM jlc_components WHERE present = 1"
        )
        for lcsc, mfg, cat, subcat, desc, price in cache.execute(sql):
            code = f"C{lcsc}"
            cur = targets.get(code)
            if cur is None:
                continue
            brand, category, description, _old_price = cur
            new_brand = brand or (mfg or "")[:80]
            new_cat = category or (subcat or cat or "")[:120]
            new_desc = description or (desc or "")[:400]
            new_price = _old_price or _first_price(price or "")[:24]
            if (new_brand, new_cat, new_desc, new_price) == cur:
                continue
            batch.append((new_brand, new_cat, new_desc, new_price, code))
            del targets[code]
            if len(batch) >= chunk_size:
                staging.executemany(
                    "UPDATE parts SET brand=?, category=?, description=?, price=? WHERE code=?",
                    batch,
                )
                staging.commit()
                updated += len(batch)
                batch.clear()
        if batch:
            staging.executemany(
                "UPDATE parts SET brand=?, category=?, description=?, price=? WHERE code=?",
                batch,
            )
            staging.commit()
            updated += len(batch)
        return {"updated": updated, "seconds": round(time.time() - started, 1)}
    finally:
        cache.close()
        staging.close()


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.workbench.import_jlcparts")
    ap.add_argument("--cache", default="data/workbench/imports/cache.sqlite3")
    ap.add_argument("--staging", default="data/workbench/catalog_staging.sqlite3")
    ap.add_argument("--enrich", action="store_true", help="backfill empty metadata fields only")
    args = ap.parse_args(list(argv) if argv is not None else None)
    if args.enrich:
        print(json.dumps(enrich_from_cache(args.cache, args.staging), ensure_ascii=False))
    else:
        print(json.dumps(import_cache(args.cache, args.staging), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
