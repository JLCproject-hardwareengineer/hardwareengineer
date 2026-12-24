"""Bridge between the Workbench and the legacy ``hw_audit`` / hardwareengineer CLI.

The legacy package directory is named ``hw_audit-cli`` while its import name is
``hw_audit``.  Rather than touching that directory we register a package alias
in ``sys.modules`` inside a short-lived subprocess, so the old CLI keeps working
exactly as before while the Workbench can list and invoke its commands.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import catalog as cat
from . import store

_BOOT = r"""
import importlib.util, sys
from pathlib import Path
pkg = Path(sys.argv[1])
args = sys.argv[2:]
spec = importlib.util.spec_from_file_location("hw_audit", pkg / "__init__.py", submodule_search_locations=[str(pkg)])
mod = importlib.util.module_from_spec(spec)
sys.modules["hw_audit"] = mod
spec.loader.exec_module(mod)
from hw_audit.cli import main
raise SystemExit(main(args))
"""

_LOCK = threading.Lock()
_COMMANDS: list[dict[str, str]] | None = None


def legacy_dir() -> Path | None:
    override = os.environ.get("WB_LEGACY_CLI_DIR")
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    here = Path(__file__).resolve()
    # .../hardware-agent-console/backend/app/workbench/legacy_cli.py -> workspace root is parents[4]
    if len(here.parents) > 4:
        candidates.append(here.parents[4] / "hw_audit-cli")
    candidates.append(here.parents[3] / "hw_audit-cli")
    for cand in candidates:
        if (cand / "cli.py").exists() and (cand / "__init__.py").exists():
            return cand
    return None


def available() -> bool:
    return legacy_dir() is not None


def _run_python(code: str, args: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        cwd=str(cat.data_dir()), env=env,
    )


def list_commands(force: bool = False) -> dict[str, Any]:
    """Enumerate legacy CLI sub-commands via its argparse parser."""
    global _COMMANDS
    with _LOCK:
        if _COMMANDS is not None and not force:
            return {"available": available(), "commands": _COMMANDS, "count": len(_COMMANDS)}
    pkg = legacy_dir()
    if pkg is None:
        return {"available": False, "commands": [], "count": 0, "note": "legacy hw_audit-cli directory not found"}
    code = r"""
import importlib.util, json, sys
from pathlib import Path
pkg = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("hw_audit", pkg / "__init__.py", submodule_search_locations=[str(pkg)])
mod = importlib.util.module_from_spec(spec); sys.modules["hw_audit"] = mod; spec.loader.exec_module(mod)
from hw_audit.cli import build_parser
parser = build_parser()
rows = []
for action in parser._actions:
    if hasattr(action, "choices") and action.choices and action.dest == "command":
        for name, child in action.choices.items():
            sp = getattr(child, "_subparsers", None)
            choices = getattr(sp, "choices", None)
            subs = sorted(str(c) for c in choices.keys()) if choices else []
            rows.append({"name": name, "description": (child.description or "").strip()[:160], "subcommands": subs})
print(json.dumps(rows, ensure_ascii=False))
"""
    try:
        proc = _run_python(code, [str(pkg)], timeout=40)
        rows = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else []
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "commands": [], "count": 0, "note": f"cannot load legacy CLI: {type(exc).__name__}"}
    rows.sort(key=lambda r: r["name"])
    with _LOCK:
        _COMMANDS = rows
    return {"available": True, "commands": rows, "count": len(rows)}


def run(args: str, timeout: float = 30.0) -> dict[str, Any]:
    """Run a legacy CLI command, capturing stdout/stderr with absolute paths redacted."""
    pkg = legacy_dir()
    text = (args or "").strip()
    if pkg is None:
        return {"ok": False, "args": text, "exit_code": -1, "stdout": "", "stderr": "legacy CLI not available", "ms": 0}
    if not text:
        return {"ok": False, "args": text, "exit_code": -2, "stdout": "", "stderr": "empty command", "ms": 0}
    try:
        argv = shlex.split(text, posix=False)
    except ValueError as exc:
        return {"ok": False, "args": text, "exit_code": -2, "stdout": "", "stderr": f"bad arguments: {exc}", "ms": 0}
    argv = [a[1:-1] if len(a) >= 2 and a[0] == a[-1] and a[0] in "\"'" else a for a in argv]
    started = time.perf_counter()
    try:
        proc = _run_python(_BOOT, [str(pkg), *argv], timeout=max(1.0, float(timeout)))
        stdout = store.redact_paths(proc.stdout or "")
        stderr = store.redact_paths(proc.stderr or "")
        return {
            "ok": proc.returncode == 0,
            "args": text,
            "exit_code": proc.returncode,
            "stdout": stdout[-12000:],
            "stderr": stderr[-4000:],
            "ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "args": text, "exit_code": -3, "stdout": "", "stderr": f"timeout after {timeout}s", "ms": round(timeout * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "args": text, "exit_code": -1, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}",
                "ms": round((time.perf_counter() - started) * 1000, 1)}


def status() -> dict[str, Any]:
    info = list_commands()
    return {
        "available": info["available"],
        "commands": info["count"],
        "command_names": [c["name"] for c in info["commands"]],
        "note": info.get("note", ""),
    }
