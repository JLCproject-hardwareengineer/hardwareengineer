"""Rebuild ``catalog_staging.sqlite3`` offline from the 146 small xz-TSV files in ``lcsc-parts-7m/``.

Use this if you want to rebuild the ``.lcs`` catalog shards or re-export files, without
keeping the 1.25 GB intermediate SQLite database in the repository.

Usage (from repository root or anywhere):
    .venv/Scripts/python.exe hardware-agent-console/scripts/rebuild_staging_from_small_files.py

After rebuilding staging, rebuild shards with:
    python -c "from app.workbench import catalog; catalog.build_from_staging()"  # run inside backend/
"""
from __future__ import annotations

import csv
import lzma
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.workbench import catalog  # noqa: E402


def main() -> None:
    src_dir = ROOT / "lcsc-parts-7m"
    files = sorted(src_dir.glob("part-*.tsv.xz"))
    if not files:
        raise SystemExit(f"No part-*.tsv.xz files found in {src_dir}")

    out_db = catalog.staging_db_path() if hasattr(catalog, "staging_db_path") else catalog.data_dir() / "catalog_staging.sqlite3"
    out_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = out_db.with_suffix(".sqlite3.building")
    if tmp_db.exists():
        tmp_db.unlink()

    conn = catalog.open_staging(tmp_db)
    t0 = time.time()
    total = 0
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        insert_cols = ["code", "mpn", "brand", "category", "package", "description", "stock", "price", "source", "jlc_class", "updated_at"]
        sql = f"INSERT OR REPLACE INTO parts ({', '.join(insert_cols)}) VALUES ({', '.join(['?'] * len(insert_cols))})"

        batch = []
        for f in files:
            with lzma.open(f, "rt", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh, delimiter="\t")
                for row in reader:
                    rec = [
                        row["code"], row["mpn"], row["brand"], row["category"], row["package"],
                        row["description"], int(row["stock"] or 0), str(row["price"] or "0"),
                        row["source"], "expand", now,
                    ]
                    batch.append(rec)
                    if len(batch) >= 20000:
                        conn.executemany(sql, batch)
                        conn.commit()
                        total += len(batch)
                        batch.clear()
                        if total % 1000000 == 0:
                            print(f"Inserted {total:,} rows ({time.time() - t0:.0f}s)", flush=True)
        if batch:
            conn.executemany(sql, batch)
            conn.commit()
            total += len(batch)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_parts_code ON parts(code)")
        conn.commit()
        conn.execute("VACUUM")
        conn.commit()
    finally:
        conn.close()

    tmp_db.replace(out_db)
    print(f"Done: {total:,} parts -> {out_db} ({out_db.stat().st_size / 1024 / 1024:.1f} MB) in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
