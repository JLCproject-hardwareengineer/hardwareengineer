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
import time
from pathlib import Path
from typing import Any

from . import __version__
from . import modes
from .jlc import find_binary
from .modelconfig import load_state, merged_environment

CONFIG_DIR = ".opencode"
CONFIG_NAME = "opencode.json"
AGENT_NAME = "hardwareengineer"
AGENT_DIR = Path(__file__).resolve().parent / "data" / "opencode" / "agents"
AGENT_TEMPLATE = AGENT_DIR / f"{AGENT_NAME}.md"


def find_opencode(workspace: str | Path | None = None) -> Path | None:
    """Find a standalone OpenCode runtime without installing an npm package.

    A runtime adjacent to the EXE is preferred (stable config/cwd behaviour); a PyInstaller-embedded copy is
    materialized once under ``%LOCALAPPDATA%\\HardwareEngineer`` instead of being run from the onefile temp directory.
    """
    found = shutil.which("agent-runtime")
    if found:
        return Path(found)
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
        roots.append(Path(sys.executable).resolve().parent / "_internal")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    roots.append(Path(__file__).resolve().parent.parent / "packaging" / "vendor")
    if workspace:
        roots.append(Path(workspace).expanduser().resolve() / ".hw-audit" / "opencode")
    if os.name == "nt":
        roots.extend([Path(os.environ.get("APPDATA", "")) / "npm",
                      Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "opencode",
                      Path(os.environ.get("LOCALAPPDATA", "")) / "hw-audit" / "opencode"])
    for base in roots:
        for name in ("agent-runtime.exe", "hardwareengineer-runtime.exe", "opencode.exe", "opencode.cmd", "opencode"):
            candidates = [base / name, base / "bin" / name, base / "node_modules" / ".bin" / name]
            for candidate in candidates:
                if candidate.is_file():
                    if meipass and str(candidate).startswith(str(Path(meipass).resolve())):
                        return _materialize(candidate)
                    return candidate
    return None


def _materialize(source: Path) -> Path:
    target_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HardwareEngineer" / "runtime"
    target = target_dir / "agent-runtime.exe"
    try:
        if not target.is_file() or target.stat().st_size != source.stat().st_size:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        return target
    except OSError:
        return source


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    # Never let the embedded runtime/MCP child inherit a onefile extraction directory from the parent EXE.
    for key in ("_PYI_APPLICATION_HOME_DIR", "_PYI_PARENT_PROCESS_LEVEL", "_MEIPASS2"):
        env.pop(key, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    # The user explicitly wants no update prompt/check, no share/subscription and no package download.
    env["OPENCODE_DISABLE_AUTOUPDATE"] = "1"
    env["OPENCODE_DISABLE_UPDATE"] = "1"
    env["OPENCODE_DISABLE_TELEMETRY"] = "1"
    env["OPENCODE_DISABLE_SERVER"] = "1"
    env["OPENCODE_DISABLE_EMBEDDED_SERVER"] = "1"
    env["OPENCODE_DISABLE_SHARE"] = "1"
    return env


def config_path(workspace: str | Path = ".") -> Path:
    return Path(workspace).expanduser().resolve() / CONFIG_DIR / CONFIG_NAME


def agent_path(workspace: str | Path = ".", mode: str | None = None) -> Path:
    return (Path(workspace).expanduser().resolve() / CONFIG_DIR / "agent" /
            f"{modes.agent_name(mode)}.md")


def catalog_path(workspace: str | Path = ".") -> Path:
    return Path(workspace).expanduser().resolve() / CONFIG_DIR / "models-catalog.json"


def write_catalog(workspace: str | Path = ".") -> Path:
    from .model_lock import is_locked

    if is_locked(workspace):
        return catalog_path(workspace)
    """Write a local catalog with only the 12 direct API-key providers (no free/aggregator models)."""
    from .llm.providers import PROVIDERS
    from .modelconfig import MODEL_CATALOG

    selected: dict[str, dict[str, Any]] = {}
    for item in MODEL_CATALOG:
        provider = item["provider"]
        spec = PROVIDERS[provider]
        selected.setdefault(provider, {"id": provider, "name": spec.name_en,
                                       "env": [f"{spec.env_prefix}_API_KEY"],
                                       "npm": "@ai-sdk/openai-compatible",
                                       "api": spec.default_base_url, "models": {}})
        selected[provider]["models"][item["model"]] = {
            "id": item["model"], "name": item["model"], "release_date": "2026-01-01",
            "tool_call": True, "reasoning": False, "temperature": True,
            "modalities": {"input": ["text"], "output": ["text"]},
            "provider": {"npm": "@ai-sdk/openai-compatible", "api": spec.default_base_url},
        }
    from .model_discovery import load_cache

    for provider, models in load_cache(workspace).items():
        if provider not in selected:
            continue
        for model in models:
            selected[provider]["models"].setdefault(model, {
                "id": model, "name": model, "release_date": "2026-01-01", "tool_call": True,
                "reasoning": False, "temperature": True,
                "modalities": {"input": ["text"], "output": ["text"]},
                "provider": {"npm": "@ai-sdk/openai-compatible",
                             "api": selected[provider].get("api", "")},
            })
    from .model_snapshot import providers as snapshot_providers

    for provider in ():
        data = snapshot_providers().get(provider)
        if isinstance(data, dict):
            selected[provider] = {**data, "npm": "@ai-sdk/openai-compatible",
                                  "api": "https://opencode.ai/inference/openai/v1"}
    path = catalog_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(selected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_agent(workspace: str | Path = ".", mode: str | None = None) -> Path:
    """Install one native HardwareEngineer primary agent for the requested mode."""
    path = agent_path(workspace, mode)
    path.parent.mkdir(parents=True, exist_ok=True)
    template = AGENT_DIR / f"{modes.agent_name(mode)}.md"
    try:
        text = template.read_text(encoding="utf-8")
    except OSError:
        text = ("---\ndescription: HardwareEngineer\nmode: primary\n---\n\n"
                "You are HardwareEngineer, an AI hardware engineer. Use the hw-audit and jlc MCP tools. "
                "Always answer in the user's language; never claim results a tool did not return.\n")
    path.write_text(text, encoding="utf-8")
    return path


def write_all_agents(workspace: str | Path = ".") -> list[Path]:
    return [write_agent(workspace, key) for key in modes.MODE_SPECS]


def _hw_audit_command(workspace: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "mcp", "--workspace", str(workspace)]
    return [sys.executable, "-m", "hw_audit", "mcp", "--workspace", str(workspace)]


def _provider_block(state: Any, workspace: str | Path = ".") -> tuple[dict[str, Any], str | None]:
    from .llm.providers import PROVIDERS
    from .modelconfig import MODEL_CATALOG

    providers: dict[str, Any] = {}
    active: str | None = None
    if state.active and state.profiles.get(state.active) and state.profiles[state.active].api_key:
        active = state.active
    # Expose every curated provider/model so the TUI model list is not reduced to the one logged-in model.
    for item in MODEL_CATALOG:
        provider = item["provider"]
        spec = PROVIDERS.get(provider)
        if spec is None:
            continue
        env_name = f"{spec.env_prefix}_API_KEY"
        entry = providers.setdefault(provider, {
            "name": f"{provider} (HardwareEngineer)",
            "package": "@ai-sdk/openai-compatible",
            "env": [env_name],
            "settings": {"baseURL": spec.default_base_url, "apiKey": "{env:" + env_name + "}"},
            "models": {},
        })
        entry["models"][item["model"]] = {"name": item["model"], "capabilities": {"tools": True}}
    for provider, profile in state.profiles.items():
        if provider in providers and profile.base_url:
            providers[provider]["settings"]["baseURL"] = profile.base_url
        if provider in providers and profile.model:
            providers[provider]["models"][profile.model] = {"name": profile.model,
                                                            "capabilities": {"tools": True}}
    from .model_discovery import load_cache

    for provider, models in load_cache(workspace).items():
        if provider not in providers:
            continue
        for model in models:
            providers[provider]["models"].setdefault(model, {"name": model, "capabilities": {"tools": True}})
    try:
        from .agentapi import load as load_agent_apis

        for agent_name, profile in load_agent_apis(workspace)["agents"].items():
            provider = "agent-" + agent_name
            env_name = "HW_AUDIT_AGENT_" + "".join(ch if ch.isalnum() else "_" for ch in agent_name).upper() + "_API_KEY"
            providers[provider] = {
                "name": f"{agent_name} (API profile)",
                "package": "@ai-sdk/openai-compatible",
                "env": [env_name],
                "settings": {"baseURL": profile["baseUrl"], "apiKey": "{env:" + env_name + "}"},
                "models": {profile["model"]: {"name": profile["model"], "capabilities": {"tools": True}}},
            }
    except Exception:  # noqa: BLE001 - profile discovery never blocks launch
        pass
    try:
        from .model_snapshot import providers as snapshot_providers

        for provider in ():
            data = snapshot_providers().get(provider)
            if not isinstance(data, dict):
                continue
            providers[provider] = {
                "name": str(data.get("name") or provider),
                "package": "@ai-sdk/openai-compatible",
                "settings": {"baseURL": "https://opencode.ai/inference/openai/v1"},
                "models": {str(model_id): {"name": str(model.get("name") or model_id),
                                            "capabilities": {"tools": True}}
                           for model_id, model in (data.get("models") or {}).items()},
            }
    except Exception:  # noqa: BLE001
        pass
    try:
        from .custom_providers import load as load_custom

        for provider, data in load_custom(workspace).items():
            if provider in providers:
                continue
            providers[provider] = {
                "name": data.get("name") or provider,
                "package": "@ai-sdk/openai-compatible",
                "env": [data.get("env") or ("HW_AUDIT_" + provider.upper().replace("-", "_") + "_API_KEY")],
                "settings": {"baseURL": data.get("base_url")},
                "models": {model: {"name": model, "capabilities": {"tools": True}}
                           for model in (data.get("models") or [])},
            }
    except Exception:  # noqa: BLE001
        pass
    model = None
    if active and state.profiles.get(active):
        model = f"{active}/{state.profiles[active].model}"
    return providers, model


def build_config(workspace: str | Path = ".", *, lang: str = "auto",
                 mode: str | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    state = load_state(root)
    providers, model = _provider_block(state, root)
    agent = modes.agent_name(mode)
    jlc = find_binary()
    servers: dict[str, Any] = {
        "hw-audit": {
            "type": "local",
            "command": _hw_audit_command(root),
            "disabled": False,
            "protocol": "legacy",
            "environment": {"PYINSTALLER_RESET_ENVIRONMENT": "1"},
            "timeout": {"startup": 120000, "catalog": 120000, "execution": 600000},
        }
    }
    if jlc:
        servers["jlc"] = {
            "type": "local",
            "command": [str(jlc), "--mcp", "stdio"],
            "disabled": False,
            "protocol": "legacy",
            "codemode": False,
            "timeout": {"startup": 180000, "catalog": 180000, "execution": 600000},
        }
    config: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {"servers": servers},
        "default_agent": agent,
        "share": "disabled",
        "update": "disable",
        "autoupdate": False,
        "username": "HardwareEngineer",
    }
    if providers:
        config["provider"] = providers
    if model:
        config["model"] = model
    return config


def write_config(workspace: str | Path = ".", *, lang: str = "auto",
                 mode: str | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    path = config_path(root)
    from .model_lock import is_locked

    if is_locked(root):
        return {"ok": True, "path": str(path), "locked": True}
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(value, dict):
                existing = value
        except ValueError:
            existing = {}
    generated = build_config(root, lang=lang, mode=mode)
    merged = {**existing, **generated}
    # v2 owns MCP under mcp.servers; drop a legacy top-level server record so the old shape cannot shadow it.
    if isinstance(existing.get("mcp"), dict) and "servers" not in existing["mcp"]:
        merged["mcp"] = generated["mcp"]
    elif isinstance(existing.get("mcp"), dict):
        merged["mcp"] = {"servers": {**existing["mcp"].get("servers", {}),
                                        **generated["mcp"]["servers"]}}
    if isinstance(existing.get("provider"), dict) and isinstance(generated.get("provider"), dict):
        merged["provider"] = {**existing["provider"], **generated["provider"]}
    if not generated.get("model"):
        merged.pop("model", None)
    if not generated.get("provider"):
        merged.pop("provider", None)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    agents = write_agents(root)
    installed = write_all_agents(root)
    catalog = write_catalog(root)
    agent = write_agent(root, mode)
    return {"config": str(path), "agents": str(agents), "agent": str(agent),
            "installed_agents": [str(item) for item in installed], "catalog": str(catalog),
            "mcp": list((merged.get("mcp") or {}).get("servers") or {}), "model": merged.get("model"),
            "binary": str(find_opencode(root) or "")}


AGENTS_BLOCK = """
## HardwareEngineer workflow

You are HardwareEngineer, a multi-agent autonomous hardware engineer.

- Reply in the user's language; default English, settings support en/zh/ja/ko.
- Use deterministic circuit engines and MCP tools; never invent components, stock, prices or DRC.
- Writes require confirm=true; read back every EDA/CAD write.
- dispatch decomposes tasks and runs specialist agents in parallel; loop retries another strategy on failure.
- No cloud service, no free models, no update command, no npm download.
"""


def write_agents(workspace: str | Path = ".") -> Path:
    root = Path(workspace).expanduser().resolve()
    path = root / "AGENTS.md"
    if path.is_file():
        text = path.read_text(encoding="utf-8-sig")
        if "HardwareEngineer workflow" in text:
            return path
        path.write_text(text.rstrip() + "\n\n" + AGENTS_BLOCK.strip() + "\n", encoding="utf-8")
    else:
        path.write_text("# Hardware engineering agent\n\n" + AGENTS_BLOCK.strip() + "\n", encoding="utf-8")
    return path


def _opencode_prefix(workspace: str | Path = ".", *, allow_npx: bool = False) -> list[str] | None:
    binary = find_opencode(workspace)
    return [str(binary)] if binary is not None else None


def launch(workspace: str | Path = ".", *, message: str | None = None, model: str | None = None,
           auto: bool = False, pure: bool = False, install: bool = False,
           allow_npx: bool = False, agent: str | None = None,
           mode: str | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    if mode is None:
        mode = os.environ.get("HW_AUDIT_AGENT_MODE")
    selected_agent = agent or modes.agent_name(mode)
    info = write_config(root, mode=mode)
    env = _clean_env()
    env["OPENCODE_MODELS_PATH"] = str(catalog_path(root))
    # Let OpenCode's provider config resolve {env:...} without copying secrets into the JSON.
    state = load_state(root)
    env.update({key: value for key, value in merged_environment(root, state=state).items()
                if key.startswith("HW_AUDIT_") and key.endswith("_API_KEY")})
    try:
        from .agentapi import load as load_agent_apis

        for agent_name, profile in load_agent_apis(root)["agents"].items():
            safe = "".join(ch if ch.isalnum() else "_" for ch in agent_name).upper()
            env[f"HW_AUDIT_AGENT_{safe}_API_KEY"] = profile.get("apiKey") or ""
    except Exception:  # noqa: BLE001
        pass
    command = _opencode_prefix(root, allow_npx=allow_npx)
    if command is None:
        return {"ok": False,
                "error": "bundled/local HardwareEngineer runtime not found; no npm/npx download is allowed.",
                "config": info}
    try:
        from .harness import SERVICE

        SERVICE.start(str(root))
    except Exception:  # noqa: BLE001 - service is an enhancement, never block launch
        pass
    if message:
        command += ["run", message]
        if model:
            command += ["--model", model]
        if selected_agent:
            command += ["--agent", selected_agent]
        if auto:
            command += ["--auto"]
    else:
        # OpenCode v2 has no --agent/--model/--pure global flags for the TUI. The project config's
        # default_agent = hardware-engineer selects the HardwareEngineer prompt, tools and identity.
        command += [str(root)]
    if message is None and not os.environ.get("HW_AUDIT_MONITOR"):
        try:
            import sys

            monitor = ([sys.executable, "monitor", "--workspace", str(root)]
                       if getattr(sys, "frozen", False)
                       else [sys.executable, "-m", "hw_audit", "monitor", "--workspace", str(root)])
            child_env = dict(env)
            child_env["HW_AUDIT_MONITOR"] = "1"
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(monitor, cwd=root, env=child_env, creationflags=flags)
        except OSError:
            pass
    try:
        completed = subprocess.run(command, cwd=root, env=env)
    except OSError as exc:
        return {"ok": False, "error": str(exc), "command": command, "config": info}
    return {"ok": completed.returncode == 0, "exitCode": completed.returncode, "command": command, "config": info}


def mcp_list(workspace: str | Path = ".", *, allow_npx: bool = False) -> dict[str, Any]:
    """Ask the real OpenCode binary to list configured MCP servers (no npm install by default)."""
    root = Path(workspace).expanduser().resolve()
    command = _opencode_prefix(root, allow_npx=allow_npx)
    if command is None:
        return {"ok": False, "error": "bundled/local HardwareEngineer runtime not found; no npm/npx download is allowed."}
    env = _clean_env()
    import tempfile

    env["OPENCODE_DB"] = str(Path(tempfile.gettempdir()) / f"hw-audit-mcp-check-{os.getpid()}-{int(time.time())}.db")
    env["OPENCODE_MODELS_PATH"] = str(catalog_path(root))
    try:
        proc = subprocess.run([*command, "mcp", "list"], cwd=root, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": proc.returncode == 0, "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-2000:],
            "exitCode": proc.returncode}


__all__ = ["AGENT_NAME", "build_config", "config_path", "find_opencode", "launch", "mcp_list",
           "write_agent", "write_agents", "write_config"]





