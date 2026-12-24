"""On-demand hardware catalog downloader (按需下载硬件库).

Keeps the Git repository small: code + UI live in git, while the heavy ``.lcs``
catalog shards live in a GitHub Release (or any static HTTP server). On a new
computer the user clicks one button in the console (or runs one CLI command) to
stream them down with progress + resume, and the running catalog store hot-reloads
without restarting the server.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from . import catalog

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[4]
BUNDLED_INDEX = Path(__file__).with_name("catalog_release_index.json")
RELEASE_TAG_DEFAULT = "catalog-v1"

_LOCK = threading.Lock()
_CANCEL = threading.Event()
_JOB: dict[str, Any] = {
    "status": "idle",   # idle | running | done | error | cancelled
    "mode": "",
    "current_file": "",
    "done_bytes": 0,
    "total_bytes": 0,
    "files_done": 0,
    "files_total": 0,
    "speed_bps": 0.0,
    "percent": 0.0,
    "error": "",
    "message": "",
    "started_at": 0.0,
    "finished_at": 0.0,
}


# ---------------------------------------------------------------------------
# Paths & source URL resolution
# ---------------------------------------------------------------------------


def _target_path(rel_target: str) -> Path:
    """Resolve index target to the exact directory the runtime reads from.

    Using catalog.catalog_dir() directly (not data_dir().parent) ensures custom
    WB_DATA_DIR / WB_CATALOG_DIR overrides always match the running store.
    """
    name = Path(rel_target).name
    if rel_target.startswith("catalog/"):
        return catalog.catalog_dir() / name
    if rel_target.startswith("studio/"):
        return BACKEND_DIR / "data" / "studio" / name
    return catalog.data_dir() / "downloads" / name


def _source_cfg_file() -> Path:
    return catalog.data_dir() / "download_source.json"


def _read_saved_source() -> str:
    try:
        p = _source_cfg_file()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return str(data.get("base_url") or "")
    except Exception:  # noqa: BLE001
        pass
    return ""


def _save_source(url: str) -> None:
    try:
        p = _source_cfg_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"base_url": url}, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def normalize_base_url(raw: str, tag: str = "") -> str:
    """Accept a plain directory URL, a GitHub repo URL, or a GitHub release page URL."""
    url = (raw or "").strip().rstrip("/")
    if not url:
        return ""
    tag = tag or os.environ.get("CATALOG_RELEASE_TAG") or RELEASE_TAG_DEFAULT
    # git@github.com:owner/repo.git
    if url.startswith("git@") and ":" in url:
        host, rest = url.split(":", 1)
        if "github.com" in host:
            repo = rest[:-4] if rest.endswith(".git") else rest
            return f"https://github.com/{repo.strip('/')}/releases/download/{tag}"
    if "/releases/tag/" in url:
        return url.replace("/releases/tag/", "/releases/download/")
    low = url.lower()
    if "github.com/" in low and "/releases/download/" not in low:
        p = urlparse(url)
        parts = [x for x in p.path.split("/") if x]
        if len(parts) >= 2:
            owner, repo = parts[0], parts[1]
            if repo.endswith(".git"):
                repo = repo[:-4]
            if owner not in ("", "releases"):
                return f"https://github.com/{owner}/{repo}/releases/download/{tag}"
    return url


def git_remote_base() -> str:
    try:
        out = subprocess.run(
            ["git", "config", "--get", "remote.origin.url"],
            cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            return normalize_base_url(out.stdout.strip())
    except Exception:  # noqa: BLE001
        pass
    return ""


def resolve_base_url(override: str = "") -> tuple[str, str]:
    """Return (normalized_base_url, source_kind)."""
    if override.strip():
        u = normalize_base_url(override)
        _save_source(u)
        return u, "custom"
    saved = _read_saved_source()
    if saved:
        return normalize_base_url(saved), "saved"
    env_u = os.environ.get("CATALOG_RELEASE_BASE_URL") or os.environ.get("CATALOG_RELEASE_URL") or ""
    if env_u.strip():
        return normalize_base_url(env_u), "env"
    git_u = git_remote_base()
    if git_u:
        return git_u, "git-remote"
    return "", "unset"


# ---------------------------------------------------------------------------
# Remote index & local status
# ---------------------------------------------------------------------------


def bundled_index() -> dict[str, Any]:
    if BUNDLED_INDEX.is_file():
        return json.loads(BUNDLED_INDEX.read_text(encoding="utf-8"))
    return {"files": [], "release_tag": RELEASE_TAG_DEFAULT}


def fetch_remote_index(base_url: str, timeout: float = 15.0) -> dict[str, Any]:
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        r = client.get(f"{base_url.rstrip('/')}/catalog-release-index.json")
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict) or not data.get("files"):
            raise RuntimeError("远端索引 catalog-release-index.json 格式不正确")
        return data


def local_status(override_url: str = "") -> dict[str, Any]:
    base_url, kind = resolve_base_url(override_url)
    idx = bundled_index()
    idx_source = "bundled"
    index_error = ""
    if base_url:
        try:
            idx = fetch_remote_index(base_url)
            idx_source = "remote"
        except Exception as exc:  # noqa: BLE001
            index_error = str(exc)

    files_out = []
    for f in idx.get("files") or []:
        p = _target_path(f["target"])
        expected = int(f.get("bytes") or 0)
        local_size = p.stat().st_size if p.is_file() else 0
        part_file = p.with_name(p.name + ".part")
        part_size = part_file.stat().st_size if part_file.is_file() else 0
        files_out.append({
            **f,
            "local_exists": local_size > 0 and (not expected or local_size == expected),
            "local_bytes": local_size,
            "part_bytes": part_size,
        })

    store = catalog.get_store()
    st = store.stats()
    with _LOCK:
        job = dict(_JOB)
    return {
        "ok": True,
        "available": st.get("available", False) and st.get("total", 0) > 0,
        "catalog": st,
        "base_url": base_url,
        "source_kind": kind,
        "configured": bool(base_url),
        "index_source": idx_source,
        "index_error": index_error,
        "release_tag": idx.get("release_tag", RELEASE_TAG_DEFAULT),
        "files": files_out,
        "job": job,
    }


# ---------------------------------------------------------------------------
# Download worker
# ---------------------------------------------------------------------------


def _set_job(**kw: Any) -> None:
    with _LOCK:
        _JOB.update(kw)


def _select_files(idx: dict[str, Any], mode: str, include_studio: bool) -> list[dict[str, Any]]:
    files = list(idx.get("files") or [])
    core = [f for f in files if f.get("group", "core") == "core"]
    studio = [f for f in files if f.get("group") == "studio"]
    if mode == "studio":
        chosen = studio
    elif mode == "all":
        chosen = core + studio
    else:  # core
        chosen = list(core) + (studio if include_studio else [])
    # Always install manifest.json LAST so the live server never sees partial shard sets
    chosen.sort(key=lambda f: 1 if f.get("install_last") or f["name"] == "manifest.json" else 0)
    return chosen


def _download_one(client: httpx.Client, f: dict[str, Any], base_url: str, on_bytes) -> None:
    dest = _target_path(f["target"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    expected = int(f.get("bytes") or 0)
    url = f"{base_url.rstrip('/')}/{f.get('url_name') or f['name']}"
    part = dest.with_name(dest.name + ".part")

    start_pos = part.stat().st_size if part.is_file() else 0
    if expected and start_pos >= expected:
        # Partial file somehow already at full size -> verify by rename or redownload
        start_pos = 0

    headers = {"Range": f"bytes={start_pos}-"} if start_pos > 0 else {}
    with client.stream("GET", url, headers=headers) as resp:
        if resp.status_code == 416 and start_pos > 0:
            # Range not satisfiable (corrupt partial) -> restart clean
            part.unlink(missing_ok=True)
            _download_one(client, f, base_url, on_bytes)
            return
        resp.raise_for_status()
        resume = start_pos > 0 and resp.status_code == 206
        mode = "ab" if resume else "wb"
        if not resume:
            start_pos = 0
        on_bytes(start_pos, initial=True)
        with open(part, mode) as out:
            for chunk in resp.iter_bytes(chunk_size=512 * 1024):
                if _CANCEL.is_set():
                    raise InterruptedError("cancelled by user")
                out.write(chunk)
                on_bytes(len(chunk), initial=False)
        out.close()

    if expected and part.stat().st_size != expected:
        raise RuntimeError(f"下载大小不符：{f['name']} 得到 {part.stat().st_size} 期望 {expected}")
    os.replace(part, dest)


def _run_job(files: list[dict[str, Any]], base_url: str) -> None:
    t_start = time.time()
    state = {"done": 0, "last_t": time.time(), "last_bytes": 0}

    try:
        total_bytes = sum(int(f.get("bytes") or 0) for f in files)
        # Account for already-complete local files (skipped files are handled before calling)
        _set_job(status="running", total_bytes=total_bytes, done_bytes=0, files_total=len(files),
                 files_done=0, error="", message="", percent=0.0)
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=20.0), follow_redirects=True) as client:
            for f in files:
                if _CANCEL.is_set():
                    raise InterruptedError("cancelled by user")
                fname = f["name"]
                _set_job(current_file=fname)
                size = int(f.get("bytes") or 0)
                # initial existing partial bytes should count toward done_bytes at finish
                done_at_start = state["done"]

                def on_bytes(n: int, initial: bool = False, _size: int = size, _d0: int = done_at_start):
                    if initial:
                        state["done"] = _d0 + n
                    else:
                        state["done"] += n
                    now = time.time()
                    if now - state["last_t"] >= 0.4 or state["done"] >= total_bytes:
                        inst_spd = (state["done"] - state["last_bytes"]) / max(1e-3, now - state["last_t"])
                        state["last_t"] = now
                        state["last_bytes"] = state["done"]
                        _set_job(done_bytes=min(state["done"], total_bytes),
                                 speed_bps=round(inst_spd, 1),
                                 percent=round(100.0 * min(state["done"], total_bytes) / max(1, total_bytes), 2))

                _download_one(client, f, base_url, on_bytes)
                # Ensure exact accounting after file finishes
                state["done"] = done_at_start + size
                _set_job(done_bytes=min(state["done"], total_bytes),
                         files_done=_JOB["files_done"] + 1,
                         percent=round(100.0 * min(state["done"], total_bytes) / max(1, total_bytes), 2))

        # Refresh live in-memory catalog store so newly installed shards are usable immediately
        store = catalog.get_store()
        store.refresh_if_changed()
        _set_job(status="done", current_file="", percent=100.0, done_bytes=total_bytes,
                 finished_at=time.time(), message=f"下载完成！当前主库共 {store.stats().get('total', 0):,} 颗元件，可直接查询。")
    except InterruptedError:
        _set_job(status="cancelled", current_file="", finished_at=time.time(), message="已取消下载（已下载的部分保留，可断点续传）")
    except Exception as exc:  # noqa: BLE001
        _set_job(status="error", current_file="", error=f"{type(exc).__name__}: {exc}",
                 finished_at=time.time(), message="下载出错；可以稍后重试，已下载的临时文件支持断点续传。")


def start_download(*, mode: str = "core", base_url: str = "", include_studio: bool = False,
                   only_missing: bool = True) -> dict[str, Any]:
    base, kind = resolve_base_url(base_url)
    if not base:
        raise RuntimeError("尚未配置硬件库下载地址：请在输入框填入 Release 地址（或 git 远端 URL），或先发布 GitHub Release 并设置 CATALOG_RELEASE_BASE_URL。")

    with _LOCK:
        if _JOB.get("status") == "running":
            raise ValueError("已有下载任务正在运行中")

    idx: dict[str, Any] = bundled_index()
    try:
        idx = fetch_remote_index(base)
    except Exception:
        # Fall back to bundled index; shard URLs follow the exact same naming on the release
        idx = bundled_index()

    files = _select_files(idx, mode, include_studio)
    if not files:
        raise RuntimeError("所选下载模式下没有文件可下载")

    skipped_bytes = 0
    todo: list[dict[str, Any]] = []
    for f in files:
        dest = _target_path(f["target"])
        expected = int(f.get("bytes") or 0)
        if only_missing and dest.is_file() and expected and dest.stat().st_size == expected:
            skipped_bytes += expected
            continue
        todo.append(f)

    _CANCEL.clear()
    if not todo:
        catalog.get_store().refresh_if_changed()
        st = catalog.get_store().stats()
        _set_job(status="done", mode=mode, current_file="", done_bytes=skipped_bytes, total_bytes=skipped_bytes,
                 files_done=0, files_total=0, percent=100.0, error="",
                 finished_at=time.time(), message=f"本地已存在全部所需文件，无需重复下载。当前主库共 {st.get('total', 0):,} 颗元件。")
        return dict(_JOB)

    _set_job(status="running", mode=mode, current_file="", done_bytes=0, total_bytes=sum(int(f.get("bytes") or 0) for f in todo),
             files_done=0, files_total=len(todo), speed_bps=0.0, percent=0.0, error="", message="",
             started_at=time.time(), finished_at=0.0)
    th = threading.Thread(target=_run_job, args=(todo, base), name="catalog-downloader", daemon=True)
    th.start()
    with _LOCK:
        return dict(_JOB)


def cancel_download() -> dict[str, Any]:
    _CANCEL.set()
    with _LOCK:
        return dict(_JOB)


def download_sync(*, mode: str = "core", base_url: str = "", include_studio: bool = False, progress=print) -> dict[str, Any]:
    """Synchronous download for CLI / scripts (runs in current thread)."""
    job = start_download(mode=mode, base_url=base_url, include_studio=include_studio)
    if job.get("status") != "running":
        return job
    last_print = 0.0
    while True:
        with _LOCK:
            cur = dict(_JOB)
        now = time.time()
        if now - last_print >= 1.0 or cur["status"] not in ("running",):
            last_print = now
            mb_done = cur["done_bytes"] / 1024 / 1024
            mb_tot = cur["total_bytes"] / 1024 / 1024
            mb_s = cur["speed_bps"] / 1024 / 1024
            progress(f"[{cur['percent']:5.1f}%] {mb_done:6.1f}/{mb_tot:6.1f} MB  {mb_s:5.2f} MB/s  当前: {cur['current_file'] or '收尾'}")
        if cur["status"] != "running":
            return cur
        time.sleep(0.3)
