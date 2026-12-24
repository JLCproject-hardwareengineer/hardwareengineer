"""Local persistence for workbench projects, flows, agent sessions and examples.

Everything lives under ``data/workbench/``.  Public payloads never contain
absolute filesystem paths: locations are exposed as workspace-relative names.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from . import catalog as cat

_LOCK = threading.RLock()


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


def new_id(prefix: str = "id") -> str:
    return f"{prefix}_{secrets.token_hex(5)}"


def _sub(name: str) -> Path:
    d = cat.data_dir() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(payload, encoding="utf-8")
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            # Windows: a concurrent reader/indexer may briefly hold the target file.
            time.sleep(0.04 * (attempt + 1))
    try:
        path.write_text(payload, encoding="utf-8")
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Path hygiene
# ---------------------------------------------------------------------------

_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|/home/|/Users/|/root/|/tmp/)[^\s\"'<>|]+")


def redact_paths(text: str) -> str:
    """Replace absolute filesystem paths in free text with a placeholder."""
    if not text:
        return text
    return _ABS_PATH_RE.sub("<workspace>", str(text))


def _scrub(obj: Any) -> Any:
    """Recursively strip absolute paths from strings inside a payload."""
    if isinstance(obj, str):
        return redact_paths(obj) if len(obj) < 8000 and _looks_local_path(obj) else obj
    if isinstance(obj, list):
        return [_scrub(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    return obj


def _looks_local_path(value: str) -> bool:
    if "://" in value and not re.match(r"^[A-Za-z]:[\\/]", value):
        return False
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|root|tmp)/)", value))


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


def save_project(proj: dict[str, Any]) -> dict[str, Any]:
    pid = proj.get("id") or new_id("prj")
    proj["id"] = pid
    proj["updated_at"] = _now()
    proj.setdefault("created_at", proj["updated_at"])
    proj.setdefault("location", f"projects/{pid}")
    with _LOCK:
        _write(_sub("projects") / f"{pid}.json", proj)
    return proj


def get_project(pid: str) -> dict[str, Any] | None:
    return _read(_sub("projects") / f"{pid}.json")


def list_projects() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in _sub("projects").glob("*.json"):
        data = _read(path)
        if not data:
            continue
        summary = data.get("summary") or {}
        items.append({
            "id": data.get("id"),
            "prompt": data.get("prompt", ""),
            "created_at": data.get("created_at", ""),
            "updated_at": data.get("updated_at", ""),
            "revision": data.get("revision", 1),
            "location": data.get("location", ""),
            "title": summary.get("title") or (data.get("prompt", "")[:48]),
            "components": summary.get("components"),
            "nets": summary.get("nets"),
            "routed": summary.get("routed"),
            "drc_clean": summary.get("drc_clean"),
            "layers": summary.get("layers"),
            "size": summary.get("size"),
            "total_cost": summary.get("total_cost"),
            "source": data.get("source", "studio"),
            "tags": data.get("tags") or [],
        })
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items


def delete_project(pid: str) -> bool:
    path = _sub("projects") / f"{pid}.json"
    if path.exists():
        path.unlink()
        return True
    return False


# ---------------------------------------------------------------------------
# Examples (generated projects that live OUTSIDE the agent)
# ---------------------------------------------------------------------------


def save_example(example: dict[str, Any]) -> dict[str, Any]:
    eid = example.get("id") or new_id("ex")
    example["id"] = eid
    example["location"] = f"examples/{eid}"
    with _LOCK:
        _write(_sub("examples") / f"{eid}.json", example)
    return example


def get_example(eid: str) -> dict[str, Any] | None:
    return _read(_sub("examples") / f"{eid}.json")


def list_examples() -> list[dict[str, Any]]:
    items = []
    for path in sorted(_sub("examples").glob("*.json")):
        data = _read(path)
        if not data:
            continue
        items.append({
            "id": data.get("id"),
            "title": data.get("title", ""),
            "prompt": data.get("prompt", ""),
            "created_at": data.get("created_at", ""),
            "created_via": data.get("created_via", "cli"),
            "location": data.get("location", ""),
            "summary": data.get("summary") or {},
            "artifacts": [a.get("name") for a in (data.get("artifacts") or [])],
            "steps": len(data.get("steps") or []),
        })
    return items


# ---------------------------------------------------------------------------
# Flows (step-by-step screens) and agent sessions
# ---------------------------------------------------------------------------


def save_flow(flow: dict[str, Any]) -> dict[str, Any]:
    fid = flow.get("id") or new_id("flow")
    flow["id"] = fid
    flow["updated_at"] = _now()
    with _LOCK:
        _write(_sub("flows") / f"{fid}.json", flow)
    return flow


def get_flow(fid: str) -> dict[str, Any] | None:
    return _read(_sub("flows") / f"{fid}.json")


def list_flows(limit: int = 20) -> list[dict[str, Any]]:
    items = []
    for path in _sub("flows").glob("*.json"):
        data = _read(path)
        if not data:
            continue
        items.append({k: data.get(k) for k in ("id", "prompt", "status", "current_step", "total_steps", "created_at", "updated_at", "title")})
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items[:limit]


def save_session(session: dict[str, Any]) -> dict[str, Any]:
    sid = session.get("id") or new_id("ses")
    session["id"] = sid
    session["updated_at"] = _now()
    with _LOCK:
        _write(_sub("sessions") / f"{sid}.json", session)
    return session


def get_session(sid: str) -> dict[str, Any] | None:
    return _read(_sub("sessions") / f"{sid}.json")


def list_sessions(limit: int = 30) -> list[dict[str, Any]]:
    items = []
    for path in _sub("sessions").glob("*.json"):
        data = _read(path)
        if not data:
            continue
        items.append({
            "id": data.get("id"),
            "title": data.get("title") or "新会话",
            "created_at": data.get("created_at", ""),
            "updated_at": data.get("updated_at", ""),
            "turns": len(data.get("messages") or []),
            "provider": data.get("provider", ""),
            "model": data.get("model", ""),
        })
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items[:limit]


def delete_session(sid: str) -> bool:
    path = _sub("sessions") / f"{sid}.json"
    if path.exists():
        path.unlink()
        return True
    return False


def public(obj: Any) -> Any:
    """Scrub local paths from an API payload."""
    return _scrub(obj)
