"""Persistent HardwareEngineer settings and operating modes.

Settings live in ``.hw-audit/settings.json`` so the wish workflow, CLI and agent share one policy.  A mode is a named
preset (wish / fast / balanced / deep / manufacture / offline / debug); explicit keys override the preset.  No secrets
belong here — model API keys stay in the model profile/secrets file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

SCHEMA = "hardwareengineer.settings/v1"
DIR = ".hw-audit"
NAME = "settings.json"

DEFAULTS: dict[str, Any] = {
    "mode": "balanced",
    "language": "en",
    "default_engine": None,
    "auto_research": True,
    "auto_build": False,
    "auto_purchase": False,
    "auto_3d": True,
    "route": True,
    "layers": "1,2",
    "research_limit": 5,
    "max_steps": 10,
    "temperature": 0.2,
    "out": "projects",
    "overwrite": True,
    "open_when_done": False,
    "keep_session": False,
    "verbose": False,
    "confirm_writes": True,
    "fallback_to_keywords": True,
    "allow_network": True,
    "theme": "green-chip",
    "startup": "tui",
    "mode_colors": True,
    "mcp_autostart": True,
    "auto_dispatch": True,
    "loop_rounds": 2,
    "chat_history": ".hw-audit/agent-sessions",
    "external_agents": [],
}

MODES: dict[str, dict[str, Any]] = {
    "wish": {"auto_research": True, "auto_build": True, "auto_purchase": False, "auto_3d": True,
             "max_steps": 12, "research_limit": 6},
    "fast": {"auto_research": False, "auto_build": False, "auto_3d": False, "max_steps": 5, "research_limit": 2},
    "balanced": {"auto_research": True, "auto_build": False, "auto_3d": True, "max_steps": 10},
    "deep": {"auto_research": True, "auto_build": True, "auto_3d": True, "max_steps": 20, "research_limit": 10},
    "manufacture": {"auto_research": True, "auto_build": True, "auto_3d": True, "auto_purchase": True,
                    "max_steps": 16, "research_limit": 6},
    "offline": {"auto_research": False, "auto_build": False, "auto_3d": False, "allow_network": False,
                "max_steps": 6},
    "debug": {"auto_research": True, "auto_build": False, "auto_3d": True, "verbose": True, "max_steps": 16},
}


def path_for(workspace: str | Path = ".") -> Path:
    return Path(workspace).expanduser().resolve() / DIR / NAME


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def load(workspace: str | Path = ".", *, mode: str | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    stored = _read(path_for(root))
    merged = {**DEFAULTS, **{key: value for key, value in stored.items() if key in DEFAULTS}}
    chosen = (mode or merged.get("mode") or "balanced").strip().lower()
    if chosen not in MODES:
        chosen = "balanced"
    mode_values = MODES[chosen]
    effective = {**merged, **mode_values, "mode": chosen}
    # Explicit stored keys win over the mode preset, except the mode itself.
    for key in DEFAULTS:
        if key in stored and key != "mode":
            effective[key] = stored[key]
    effective["mode"] = chosen
    effective["workspace"] = str(root)
    return effective


def save(workspace: str | Path, values: dict[str, Any]) -> Path:
    root = Path(workspace).expanduser().resolve()
    path = path_for(root)
    current = {**DEFAULTS, **_read(path)}
    for key, value in values.items():
        if key in DEFAULTS:
            current[key] = value
    if current.get("mode") not in MODES:
        current["mode"] = "balanced"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def set_value(workspace: str | Path, key: str, value: str) -> dict[str, Any]:
    if key not in DEFAULTS:
        raise ValueError(f"unknown setting {key!r}; choose from {', '.join(DEFAULTS)}")
    current = load(workspace)
    parsed: Any = value
    if isinstance(current.get(key), bool):
        parsed = str(value).strip().lower() in ("1", "true", "yes", "on")
    elif isinstance(current.get(key), int):
        parsed = int(value)
    elif isinstance(current.get(key), float):
        parsed = float(value)
    if key == "mode":
        if str(parsed).lower() not in MODES:
            raise ValueError(f"unknown mode {parsed!r}; choose from {', '.join(MODES)}")
        parsed = str(parsed).lower()
    if key in ("language",):
        parsed = str(parsed).lower()
        if parsed not in ("en", "zh", "ja", "ko", "auto"):
            raise ValueError("language must be en, zh, ja, ko or auto")
    save(workspace, {key: parsed})
    return {"ok": True, "key": key, "value": parsed, "settings": load(workspace)}


def modes() -> list[dict[str, Any]]:
    return [{"id": name, "values": values} for name, values in MODES.items()]


def apply_cli_overrides(settings: dict[str, Any], *, build: bool | None = None, purchase: bool | None = None,
                        research: bool | None = None, mode: str | None = None) -> dict[str, Any]:
    out = dict(settings)
    if mode:
        out = load(out.get("workspace", "."), mode=mode)
    if build is not None:
        out["auto_build"] = bool(build)
    if purchase is not None:
        out["auto_purchase"] = bool(purchase)
    if research is not None:
        out["auto_research"] = bool(research)
    return out


__all__ = ["DEFAULTS", "MODES", "apply_cli_overrides", "load", "modes", "path_for", "save", "set_value"]


