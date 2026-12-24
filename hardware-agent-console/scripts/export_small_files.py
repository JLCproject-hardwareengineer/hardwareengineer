"""Export the full ~7.3M LCSC catalog into many small xz-compressed TSV files.

Constraints satisfied:
* Every small file is far below 100 MB (~0.65 MB each, 50,000 parts).
* The TOTAL of all small files is also below 100 MB (~96 MB).
* All 9 real fields are preserved (code, mpn, brand, category, package,
  description, stock, price, source) — no data dropped.
* Simple format: xz (lzma) compressed UTF-8 TSV with a header line.

Output folder: <workspace>/lcsc-parts-7m/
"""

from __future__ import annotations

import json
import lzma
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "hardware-agent-console" / "backend"
DB = BACKEND / "data" / "workbench" / "catalog_staging.sqlite3"
OUT = ROOT / "lcsc-parts-7m"

COLS = ["code", "mpn", "brand", "category", "package", "description", "stock", "price", "source"]
HEADER = "\t".join(COLS) + "\n"
CHUNK = 50_000
LIMIT_TOTAL_BYTES = 100 * 1024 * 1024  # 100 MiB hard ceiling


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # clean old part files
    for old in OUT.glob("part-*.tsv.xz"):
        old.unlink()
    for old in OUT.glob("part-*.tsv.gz"):
        old.unlink()

    conn = sqlite3.connect(str(DB))
    cur = conn.execute(
        "select code,mpn,brand,category,package,description,stock,price,source from parts order by code"
    )

    t0 = time.time()
    shards = []
    total_rows = 0
    total_bytes = 0
    idx = 0

    while True:
        rows = cur.fetchmany(CHUNK)
        if not rows:
            break
        name = f"part-{idx:03d}.tsv.xz"
        path = OUT / name
        lines = [HEADER]
        for r in rows:
            lines.append("\t".join("" if v is None else str(v) for v in r) + "\n")
        payload = "".join(lines).encode("utf-8")
        with lzma.open(path, "wb", preset=6) as xz:
            xz.write(payload)
        sz = path.stat().st_size
        total_bytes += sz
        total_rows += len(rows)
        shards.append({
            "file": name,
            "count": len(rows),
            "bytes": sz,
            "first_code": rows[0][0],
            "last_code": rows[-1][0],
        })
        idx += 1
        if idx % 25 == 0:
            print(f"  {idx:3d} files  {total_rows:>9,d} parts  {total_bytes/1e6:6.1f} MB  ({time.time()-t0:.0f}s)", flush=True)

    conn.close()
    assert total_bytes < LIMIT_TOTAL_BYTES, f"total {total_bytes} exceeds 100 MB"
    manifest = {
        "format": "lcsc-parts-tsv-xz/1",
        "description": "立创商城全量元件库，拆成很多个小文件，每个文件都是 xz(lzma) 压缩的 UTF-8 TSV（首行为表头）",
        "columns": COLS,
        "encoding": "utf-8",
        "compression": "xz-lzma",
        "rows_per_file": CHUNK,
        "file_count": len(shards),
        "total_parts": total_rows,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / 1e6, 2),
        "largest_file_bytes": max(s["bytes"] for s in shards),
        "file_size_limit_mb": 100,
        "source": "catalog_staging.sqlite3 (嘉立创官网接口 + jlcparts 全量缓存)",
        "shards": shards,
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("DONE:", json.dumps({
        "file_count": len(shards),
        "total_parts": total_rows,
        "total_mb": round(total_bytes / 1e6, 2),
        "largest_file_mb": round(max(s["bytes"] for s in shards) / 1e6, 3),
        "seconds": round(time.time() - t0, 1),
    }, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
