"""OpenCode integration: use the open-source terminal agent as the main input box.

OpenCode (``anomalyco/opencode``) is a TypeScript/Bun terminal agent with a first-class MCP client.  This module
writes a project-scoped ``.opencode/opencode.json`` that wires two local MCP servers into it:

* ``jlc``      – the official 嘉立创 EDA CLI MCP server (all editor APIs/commands);
* ``hw-audit`` – this project's guarded tool server (circuit engines, audit, repair, JLC build).

It also writes an ``AGENTS.md`` with hardware-engineering instructions and provider configuration derived from the
``hw-audit model`` profile.  The actual TUI is OpenCode's; hw-audit remains the deterministic execution layer.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .jlc import find_binary
from .modelconfig import load_state, merged_environment

OPENCODE_PACKAGE = "opencode-ai"
OPENCODE_VERSION = "1.19.6"
CONFIG_DIR = ".opencode"
CONFIG_NAME = "opencode.json"


def find_opencode() -> Path | None:
    found = shutil.which("opencode")
    if found:
        return Path(found)
    if os.name == "nt":
        for base in (Path(os.environ.get("APPDATA", "")) / "npm",
                     Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "opencode"):
            for name in ("opencode.cmd", "opencode.exe", "opencode"):
                candidate = base / name
                if candidate.is_file():
                    return candidate
    return None


def find_npx() -> Path | None:
    found = shutil.which("npx")
    if found:
        return Path(found)
    if os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "npx.cmd"
        if candidate.is_file():
            return candidate
    return None


def config_path(workspace: str | Path = ".") -> Path:
    return Path(workspace).expanduser().resolve() / CONFIG_DIR / CONFIG_NAME


def _hw_audit_command(workspace: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "mcp", "--workspace", str(workspace)]
    return [sys.executable, "-m", "hw_audit", "mcp", "--workspace", str(workspace)]


def _provider_block(state: Any) -> tuple[dict[str, Any], str | None]:
    providers: dict[str, Any] = {}
    active: str | None = None
    if state.active and state.profiles.get(state.active) and state.profiles[state.active].model:
        active = state.active
    for provider, profile in state.profiles.items():
        if not profile.model or not profile.api_key:
            continue
        env_name = f"HW_AUDIT_{provider.upper()}_API_KEY"
        providers[provider] = {
            "npm": "@ai-sdk/openai-compatible",
            "name": f"{provider} (hw-audit)",
            "env": [env_name],
            "options": {
                "baseURL": profile.base_url,
                "apiKey": "{env:" + env_name + "}",
            },
            "models": {
                profile.model: {
                    "name": profile.model,
                    "tool_call": True,
                }
            },
        }
        if active is None:
            active = provider
    model = None
    if active and state.profiles.get(active):
        model = f"{active}/{state.profiles[active].model}"
    return providers, model


def build_config(workspace: str | Path = ".", *, lang: str = "auto") -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    state = load_state(root)
    providers, model = _provider_block(state)
    jlc = find_binary()
    mcp: dict[str, Any] = {
        "hw-audit": {
            "type": "local",
            "command": _hw_audit_command(root),
            "enabled": True,
            "timeout": 120000,
        }
    }
    if jlc:
        mcp["jlc"] = {
            "type": "local",
            "command": [str(jlc), "--mcp", "stdio"],
            "enabled": True,
            "timeout": 180000,
            "codemode": False,
        }
    config: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": mcp,
    }
    if providers:
        config["provider"] = providers
    if model:
        config["model"] = model
    return config


def write_config(workspace: str | Path = ".", *, lang: str = "auto") -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    path = config_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(value, dict):
                existing = value
        except ValueError:
            existing = {}
    generated = build_config(root, lang=lang)
    merged = {**existing, **generated}
    if isinstance(existing.get("mcp"), dict):
        merged["mcp"] = {**existing["mcp"], **generated["mcp"]}
    if isinstance(existing.get("provider"), dict) and isinstance(generated.get("provider"), dict):
        merged["provider"] = {**existing["provider"], **generated["provider"]}
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    agents = write_agents(root)
    return {"config": str(path), "agents": str(agents), "mcp": list(merged.get("mcp") or {}),
            "model": merged.get("model"), "binary": str(find_opencode() or find_npx() or "")}


AGENTS_BLOCK = """
## HW-Audit hardware workflow

You are a senior hardware engineer operating 嘉立创 EDA 专业版 / EasyEDA Pro through hw-audit.

- Reply in the user's language (中文、English、日本語、한국어, and any other language).
- For a circuit request, first call `circuit_taxonomy` and `circuit_engines`; then call `circuit_generate` with the
  best engine (analog / digital / mixed-signal). The engines are deterministic; never invent components or pin numbers.
- Open/verify/build a real project with `jlc_build` or `jlc_open`. Use `jlc_status` before claiming the client is
  connected. `jlc_build` imports schematic changes, auto-routes, runs DRC, and exports BOM/Gerber/PnP/STEP/OBJ/3D and
  the component order URL. Only report results that the tool returned.
- Use `hw_audit_check`, `hw_audit_fix`, `hw_audit_led`, `hw_audit_graph`, `hw_audit_knowledge_search` and the other
  hw-audit tools for audit, repair, component search and documentation.
- Writes require `confirm=true`. Never bypass this. Explain the plan before a write.
- BOM MPN/LCSC fields are TBD unless a real library lookup supplied them; do not invent stock or prices.
- Offline mode: if no model/JLC client is available, say so and continue with deterministic file checks.
"""


def write_agents(workspace: str | Path = ".") -> Path:
    root = Path(workspace).expanduser().resolve()
    path = root / "AGENTS.md"
    if path.is_file():
        text = path.read_text(encoding="utf-8-sig")
        if "HW-Audit hardware workflow" in text:
            return path
        path.write_text(text.rstrip() + "\n\n" + AGENTS_BLOCK.strip() + "\n", encoding="utf-8")
    else:
        path.write_text("# Hardware engineering agent\n\n" + AGENTS_BLOCK.strip() + "\n", encoding="utf-8")
    return path


def _opencode_prefix() -> list[str] | None:
    binary = find_opencode()
    if binary is not None:
        return [str(binary)]
    npx = find_npx()
    if npx is not None:
        return [str(npx), "-y", f"{OPENCODE_PACKAGE}@{OPENCODE_VERSION}"]
    return None


def launch(workspace: str | Path = ".", *, message: str | None = None, model: str | None = None,
           auto: bool = False, pure: bool = False, install: bool = False) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    info = write_config(root)
    env = dict(os.environ)
    # Let OpenCode's provider config resolve {env:...} without copying secrets into the JSON.
    state = load_state(root)
    env.update({key: value for key, value in merged_environment(root, state=state).items()
                if key.startswith("HW_AUDIT_") and key.endswith("_API_KEY")})
    command = _opencode_prefix()
    if command is None:
        return {"ok": False, "error": "opencode and npx were not found; install Node.js or opencode-ai.",
                "config": info}
    if message:
        command += ["run", message, "--dir", str(root)]
        if model:
            command += ["--model", model]
        if auto:
            command += ["--auto"]
        if pure:
            command += ["--pure"]
    else:
        command += [str(root)]
        if model:
            command += ["--model", model]
        if pure:
            command += ["--pure"]
    try:
        completed = subprocess.run(command, cwd=root, env=env)
    except OSError as exc:
        return {"ok": False, "error": str(exc), "command": command, "config": info}
    return {"ok": completed.returncode == 0, "exitCode": completed.returncode, "command": command, "config": info}


def mcp_list(workspace: str | Path = ".") -> dict[str, Any]:
    """Ask the real opencode binary to list configured MCP servers (no model required)."""
    root = Path(workspace).expanduser().resolve()
    command = _opencode_prefix()
    if command is None:
        return {"ok": False, "error": "opencode and npx were not found"}
    env = dict(os.environ)
    env.setdefault("OPENCODE_DB", str(root / ".hw-audit" / "opencode-status.db"))
    try:
        proc = subprocess.run([*command, "mcp", "list"], cwd=root, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": proc.returncode == 0, "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-2000:],
            "exitCode": proc.returncode}


__all__ = ["build_config", "config_path", "find_npx", "find_opencode", "launch", "mcp_list", "write_agents",
           "write_config"]
