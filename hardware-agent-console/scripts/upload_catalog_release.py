"""Upload prepared catalog assets to a GitHub Release using GitHub CLI (gh).

Prerequisites:
    1. Install GitHub CLI (already installed on this machine) and log in once:
         gh auth login
    2. Push your code repo to GitHub so `git remote get-url origin` exists
       (or pass --repo owner/repo explicitly).

Usage (from anywhere):
    .venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py
    .venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py --repo yourname/hardwareengineer --include-small-files
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONSOLE = HERE.parent
ROOT = CONSOLE.parent
ASSETS = CONSOLE / "release-assets"


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=check)


def main() -> int:
    ap = argparse.ArgumentParser(description="把 729 万硬件库分片上传到 GitHub Release 供按需下载")
    ap.add_argument("--tag", default="catalog-v1")
    ap.add_argument("--repo", default="", help="owner/repo（不填则从 git remote origin 自动读取）")
    ap.add_argument("--include-small-files", action="store_true", help="额外上传 146 小文件的压缩包（约 89MB）")
    args = ap.parse_args()

    if not shutil.which("gh"):
        print("未找到 GitHub CLI (gh)。也可以手动打开 GitHub 仓库网页 -> Releases -> Draft a new release，把 release-assets 里的文件拖进去上传。")
        return 2

    auth = run(["gh", "auth", "status"], check=False)
    if auth.returncode != 0:
        print("GitHub CLI 尚未登录。请先运行：\n\n    gh auth login\n\n登录完成后再重跑本脚本。")
        return 1

    repo = args.repo.strip()
    if not repo:
        r = run(["git", "config", "--get", "remote.origin.url"], check=False)
        url = (r.stdout or "").strip()
        if not url:
            print("未找到 git remote.origin.url。请先 git init / git remote add origin <GitHub仓库URL>，或加参数 --repo owner/repo。")
            return 2
        repo = url.split("github.com/")[-1].split("github.com:")[-1]
        if repo.endswith(".git"):
            repo = repo[:-4]
        repo = repo.strip("/")

    idx_file = ASSETS / "catalog-release-index.json"
    if not idx_file.is_file():
        print("未找到 release-assets，请先运行 scripts/prepare_catalog_release.py")
        return 1

    upload_names = [
        "catalog-release-index.json",
        "manifest.json",
        "jlc-library-slim.sqlite3",
    ] + [f"part-{i:03d}.lcs" for i in range(14)]
    if args.include_small_files and (ASSETS / "lcsc-parts-7m.zip").is_file():
        upload_names.append("lcsc-parts-7m.zip")

    paths = []
    for name in upload_names:
        p = ASSETS / name
        if not p.is_file():
            print(f"缺少资产文件：{p}，请先运行 prepare_catalog_release.py")
            return 1
        paths.append(str(p))

    view = run(["gh", "release", "view", args.tag, "--repo", repo], check=False)
    if view.returncode != 0:
        print(f"创建 Release：{repo} @ {args.tag}")
        cr = run(["gh", "release", "create", args.tag, "--repo", repo, "--title",
                  "硬件库按需下载数据包（729万立创元件分片）", "--notes",
                  "供 HardwareEngineer 控制台按需下载的硬件库数据包。\n- part-*.lcs + manifest.json：729.5 万料号分片主库\n- jlc-library-slim.sqlite3：Studio 官方封装精简库（可选）\n- lcsc-parts-7m.zip：146 个小文件压缩包（可选）\n\n代码克隆后点击「芯片库」里的下载按钮即可自动从这里拉取，无需下载进代码仓库。"],
                 check=False)
        if cr.returncode != 0:
            print("创建 Release 失败：", cr.stderr or cr.stdout)
            return 1

    print(f"上传 {len(paths)} 个资产文件到 {repo} 的 Release {args.tag} ...")
    up = run(["gh", "release", "upload", args.tag, "--repo", repo, "--clobber", *paths], check=False)
    if up.returncode != 0:
        print("上传失败：", up.stderr or up.stdout)
        return 1

    print(f"\n完成！硬件库下载地址已就绪：\n  https://github.com/{repo}/releases/download/{args.tag}\n新电脑克隆代码后点控制台「芯片库」里的下载按钮即可自动拉取。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
