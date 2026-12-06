"""Parallel HardwareEngineer team preflight.

This is the local, deterministic multi-agent fan-out used at task start: research, docs/library, ecosystem, supply,
engines and JLC readiness run concurrently.  If an AI model is configured the specialist OpenCode agents can also be
invoked through ``hardwareengineer opencode --mode ...``; this module never invents their output.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .ecosystem import status as ecosystem_status
from .jlc import find_binary, search_docs


def _research(request: str, workspace: Path) -> dict[str, Any]:
    return {"agent": "research", "ok": True, "docs": search_docs(request, workspace, limit=8),
            "library": search_docs("library", workspace, limit=5, library_only=True)}


def _ecosystem(_: str) -> dict[str, Any]:
    return {"agent": "supply", "ok": True, "ecosystem": ecosystem_status()}


def _jlc(_: str) -> dict[str, Any]:
    binary = find_binary()
    return {"agent": "pcb", "ok": binary is not None, "binary": str(binary) if binary else None}


def _engines(request: str) -> dict[str, Any]:
    from .circuits.engines import list_engines, select_engine

    try:
        engine, selection = select_engine(request)
    except Exception as exc:  # noqa: BLE001
        return {"agent": "code", "ok": False, "error": str(exc)[:300], "engines": list_engines()}
    return {"agent": "code", "ok": True, "engine": engine, "selection": selection, "engines": list_engines()}


def _modes(_: str) -> dict[str, Any]:
    from .modes import list_modes

    return {"agent": "orchestrator", "ok": True, "modes": list_modes()}


def _ecosystem_for(agent: str) -> Callable[..., dict[str, Any]]:
    def run(_: str) -> dict[str, Any]:
        return {"agent": agent, "ok": True, "ecosystem": ecosystem_status()}
    return run


TASKS: dict[str, Callable[..., dict[str, Any]]] = {
    "orchestrator": _modes, "research": _research, "code": _engines, "pcb": _jlc,
    "supply": _ecosystem,
    "verify": _ecosystem_for("verify"), "mechanical": _ecosystem_for("mechanical"),
    "manufacture": _ecosystem_for("manufacture"), "simulation": _engines,
    "emc": _ecosystem_for("emc"), "thermal": _ecosystem_for("thermal"),
    "open": _ecosystem_for("open"),
}


def run_team(request: str, workspace: str | Path = ".", *, modes: list[str] | None = None,
             flow: bool = False, visible: bool = False, max_workers: int = 12) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    selected = modes or list(TASKS)
    selected = [mode for mode in selected if mode in TASKS]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(selected) or 1))) as pool:
        futures = {}
        for mode in selected:
            func = TASKS[mode]
            if mode == "research":
                future = pool.submit(func, request, root)
            else:
                future = pool.submit(func, request)
            futures[future] = mode
        for future in futures:
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001
                results.append({"agent": futures[future], "ok": False, "error": str(exc)[:300]})
    result: dict[str, Any] = {"ok": all(item.get("ok", True) for item in results), "schema": "hardwareengineer.team/v1",
                              "request": request, "workspace": str(root), "agents": results}
    if flow:
        from .jlc_library import create_library_led_project

        result["flow"] = create_library_led_project(headless=not visible, route=True)
        result["ok"] = bool(result["flow"].get("ok"))
    return result


__all__ = ["TASKS", "run_team"]
