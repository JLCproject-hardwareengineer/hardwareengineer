"""Prepare GitHub Release assets for on-demand hardware catalog download.

Creates ``hardware-agent-console/release-assets/`` (ignored by git) containing:
- part-000.lcs .. part-013.lcs  (hard links on NTFS, 0 extra disk space)
- manifest.json                 (shard manifest)
- jlc-library-slim.sqlite3      (optional Studio library ~82.6 MB)
- lcsc-parts-7m.zip             (optional 146 small xz-TSV files, ZIP_STORED)
- catalog-release-index.json    (file list, byte sizes, SHA-256 hashes)

Also writes a copy of the index into backend/app/workbench/catalog_release_index.json
so the console knows the shard list offline before fetching remote index.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONSOLE = HERE.parent
ROOT = CONSOLE.parent
CATALOG_DIR = CONSOLE / "backend" / "data" / "workbench" / "catalog"
OUT = CONSOLE / "release-assets"


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def link_or_copy(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((CATALOG_DIR / "manifest.json").read_text(encoding="utf-8"))
    files_meta = []

    for sh in manifest["shards"]:
        src = CATALOG_DIR / sh["file"]
        link_or_copy(src, OUT / src.name)
        files_meta.append({
            "name": src.name,
            "url_name": src.name,
            "target": f"catalog/{src.name}",
            "bytes": src.stat().st_size,
            "sha256": sha256_of(src),
            "group": "core",
        })

    m_src = CATALOG_DIR / "manifest.json"
    link_or_copy(m_src, OUT / m_src.name)
    files_meta.append({
        "name": "manifest.json",
        "url_name": "manifest.json",
        "target": "catalog/manifest.json",
        "bytes": m_src.stat().st_size,
        "sha256": sha256_of(m_src),
        "group": "core",
        "install_last": True,
    })

    # Optional slim Studio library
    slim_db = CONSOLE / "backend" / "data" / "studio" / "jlc_library.sqlite3"
    if slim_db.is_file() and slim_db.stat().st_size < 95 * 1024 * 1024:
        link_or_copy(slim_db, OUT / "jlc-library-slim.sqlite3")
        files_meta.append({
            "name": "jlc-library-slim.sqlite3",
            "url_name": "jlc-library-slim.sqlite3",
            "target": "studio/jlc_library.sqlite3",
            "bytes": slim_db.stat().st_size,
            "sha256": sha256_of(slim_db),
            "group": "studio",
        })

    # Optional 146 small files bundle
    small_dir = ROOT / "lcsc-parts-7m"
    zip_path = OUT / "lcsc-parts-7m.zip"
    if small_dir.is_dir():
        if not zip_path.is_file():
            print("Zipping 146 small files (store mode, xz already compressed)...", flush=True)
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
                for p in sorted(small_dir.iterdir()):
                    if p.is_file():
                        zf.write(p, arcname=f"lcsc-parts-7m/{p.name}")
        files_meta.append({
            "name": "lcsc-parts-7m.zip",
            "url_name": "lcsc-parts-7m.zip",
            "target": "downloads/lcsc-parts-7m.zip",
            "bytes": zip_path.stat().st_size,
            "sha256": sha256_of(zip_path),
            "group": "manual",
        })

    index = {
        "format": "hardwareengineer-catalog-release/1",
        "release_tag": "catalog-v1",
        "total_parts": manifest.get("total", 0),
        "notes": "按需下载硬件库索引。core = 729万分片库（必装核心）；studio = Studio官方封装精简库（可选）；manual = 146小文件压缩包（手动可选）。",
        "files": files_meta,
    }
    text = json.dumps(index, ensure_ascii=False, indent=2)
    (OUT / "catalog-release-index.json").write_text(text, encoding="utf-8")
    (CONSOLE / "backend" / "app" / "workbench" / "catalog_release_index.json").write_text(text, encoding="utf-8")
    print(f"Release assets prepared in {OUT}:")
    for p in sorted(OUT.iterdir()):
        print(f"  {p.name:32s} {p.stat().st_size / 1024 / 1024:8.2f} MB")


if __name__ == "__main__":
    main()
