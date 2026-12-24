"""Standalone on-demand catalog downloader for a fresh clone (no server needed).

Examples:
    # Auto-detect download URL from git remote origin (or CATALOG_RELEASE_BASE_URL)
    .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py

    # Explicit GitHub Release page URL, repo URL, or custom static server directory URL
    .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py --url https://github.com/<owner>/<repo>/releases/download/catalog-v1

    # Also download the optional slim Studio library DB
    .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py --include-studio
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.workbench import catalog_download  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="按需下载 729 万立创硬件库分片")
    ap.add_argument("--url", default="", help="Release 目录地址（也支持 GitHub 仓库地址或 Release 网页地址）")
    ap.add_argument("--mode", choices=["core", "studio", "all"], default="core")
    ap.add_argument("--include-studio", action="store_true", help="同时下载精简版 Studio 官方封装库")
    args = ap.parse_args()

    base, kind = catalog_download.resolve_base_url(args.url)
    print(f"下载源 ({kind}): {base or '未配置'}")
    if not base:
        print("请先通过 --url 指定下载地址，或设置环境变量 CATALOG_RELEASE_BASE_URL，或把代码推到 GitHub 并配置 origin。")
        return 2

    res = catalog_download.download_sync(mode=args.mode, base_url=args.url, include_studio=args.include_studio)
    print(res.get("message") or res.get("error") or res.get("status"))
    return 0 if res.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
