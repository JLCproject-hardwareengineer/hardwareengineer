"""Persisted model configuration for the agent framework.

The provider table lives in :mod:`hw_audit.llm.providers`; this module adds the *user-facing* configuration layer:

* project or user profile: ``.hw-audit/models.json``;
* optional secrets file: ``.hw-audit/secrets.json`` (best-effort mode 0600, never printed by default);
* environment variables always keep precedence over stored secrets;
* a single ``active`` provider is prepended to every routing chain unless an explicit route override exists.

Keeping this separate means the audit works without configuration and the LLM client never needs to know where a key
came from.  Nothing here logs or returns a raw key.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .llm.providers import PROVIDERS, ProviderConfig, provider_config

CONFIG_SCHEMA = "hw-audit.models/v1"
CONFIG_DIR = ".hw-audit"
CONFIG_NAME = "models.json"
SECRETS_NAME = "secrets.json"
ROUTES = ("explain", "plan_generation", "repair_ranking", "agent_step")
ROUTE_ENV = {task: f"HW_AUDIT_LLM_ROUTE_{task.upper()}" for task in ROUTES}

# Curated API-key presets. HardwareEngineer v4 deliberately has no free-model presets: every model must be the user's
# own API-key account. The catalog is a convenience list, not a bundled credential.
MODEL_CATALOG: list[dict[str, Any]] = [
    {"provider": "deepseek", "model": "deepseek-chat", "free": False, "note": "low-cost JSON/tool model"},
    {"provider": "kimi", "model": "kimi-k2.5", "free": False, "note": "long context"},
    {"provider": "glm", "model": "glm-4.6", "free": False, "note": "bilingual"},
    {"provider": "minimax", "model": "MiniMax-M2", "free": False, "note": "long context"},
    {"provider": "mimo", "model": "mimo-v2-flash", "free": False, "note": "Xiaomi MiMo"},
    {"provider": "doubao", "model": "doubao-seed-1.6", "free": False, "note": "Volcano Ark endpoint id may differ"},
    {"provider": "qwen", "model": "qwen3-coder-plus", "free": False, "note": "coding/tool calls"},
    {"provider": "mistral", "model": "mistral-small-latest", "free": False, "note": "Mistral direct"},
    {"provider": "xai", "model": "grok-4", "free": False, "note": "xAI direct"},
    {"provider": "openai", "model": "gpt-5.1", "free": False, "note": "OpenAI direct"},
    {"provider": "gemini", "model": "gemini-2.5-pro", "free": False,
     "note": "Google Gemini OpenAI-compatible endpoint"},
    {"provider": "cohere", "model": "command-a-03-2025", "free": False,
     "note": "Cohere direct compatibility endpoint"},
    {"provider": "stepfun", "model": "step-2-16k", "free": False, "note": "StepFun direct"},
    {"provider": "baichuan", "model": "Baichuan4", "free": False, "note": "Baichuan direct"},
    {"provider": "hunyuan", "model": "hunyuan-turbos-latest", "free": False, "note": "Tencent Hunyuan direct"},
    {"provider": "ernie", "model": "ernie-4.5-8k-preview", "free": False, "note": "Baidu Qianfan OpenAI-compatible"},
    {"provider": "spark", "model": "4.0Ultra", "free": False, "note": "iFlytek Spark direct"},
    {"provider": "yi", "model": "yi-large", "free": False, "note": "01.AI direct"},
    {"provider": "ollama", "model": "qwen2.5-coder:7b", "free": True, "note": "local Ollama.app"},
    {"provider": "gemini", "model": "gemini-2.5-flash", "free": True, "note": "Google free tier"},
    {"provider": "gemini", "model": "gemini-2.0-flash", "free": True, "note": "Google free tier"},
    {"provider": "groq", "model": "llama-3.3-70b-versatile", "free": True, "note": "Groq free tier"},
    {"provider": "groq", "model": "qwen/qwen3-32b", "free": True, "note": "Groq free tier"},
    {"provider": "mistral", "model": "open-mistral-nemo", "free": True, "note": "Mistral free tier"},
    {"provider": "mistral", "model": "mistral-small-latest", "free": True, "note": "Mistral free tier"},
    {"provider": "cohere", "model": "command-r7b-12-2024", "free": True, "note": "Cohere trial"},
    {"provider": "cerebras", "model": "llama3.1-8b", "free": True, "note": "Cerebras free tier"},
    {"provider": "siliconflow", "model": "Qwen/Qwen2.5-7B-Instruct", "free": True, "note": "SiliconFlow free tier"},
    {"provider": "ollama", "model": "llama3.2:3b", "free": True, "note": "local Ollama, no API cost"},

    {"provider": "together", "model": "meta-llama/Llama-3.3-70B-Instruct-Turbo", "free": False, "note": "together direct"},
    {"provider": "fireworks", "model": "accounts/fireworks/models/llama-v3p3-70b-instruct", "free": False, "note": "fireworks direct"},
    {"provider": "groq", "model": "llama-3.3-70b-versatile", "free": False, "note": "groq direct"},
    {"provider": "cerebras", "model": "llama-3.3-70b", "free": False, "note": "cerebras direct"},
    {"provider": "sambanova", "model": "Meta-Llama-3.3-70B-Instruct", "free": False, "note": "sambanova direct"},
    {"provider": "nebius", "model": "meta-llama/Llama-3.3-70B-Instruct", "free": False, "note": "nebius direct"},
    {"provider": "novita", "model": "meta-llama/llama-3.3-70b-instruct", "free": False, "note": "novita direct"},
    {"provider": "hyperbolic", "model": "meta-llama/Llama-3.3-70B-Instruct", "free": False, "note": "hyperbolic direct"},
    {"provider": "siliconflow", "model": "deepseek-ai/DeepSeek-V3", "free": False, "note": "siliconflow direct"},
    {"provider": "custom", "model": "custom-model", "free": False, "note": "user OpenAI-compatible endpoint"},
]


def model_catalog(*, free_only: bool = False) -> list[dict[str, Any]]:
    return [dict(item) for item in MODEL_CATALOG if not free_only or item.get("free")]


# ---------------------------------------------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------------------------------------------
def user_config_path() -> Path:
    home = Path.home()
    return home / CONFIG_DIR / CONFIG_NAME


def project_config_path(workspace: str | Path | None = None) -> Path:
    return Path(workspace or Path.cwd()).expanduser().resolve() / CONFIG_DIR / CONFIG_NAME


def config_path(workspace: str | Path | None = None, *, user: bool = False) -> Path:
    return user_config_path() if user else project_config_path(workspace)


def secrets_path(workspace: str | Path | None = None, *, user: bool = False) -> Path:
    return config_path(workspace, user=user).with_name(SECRETS_NAME)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, payload: dict[str, Any], *, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-hwaudit")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    if private:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------------------------------------------
@dataclass
class ModelProfile:
    provider: str
    model: str
    base_url: str
    structured_mode: str
    timeout_seconds: float = 30.0
    key_env: str = ""
    api_key: str = field(default="", repr=False)
    source: str = "config"

    def to_public(self) -> dict[str, Any]:
        spec = PROVIDERS[self.provider]
        return {
            "provider": self.provider, "name": {"zh": spec.name_zh, "en": spec.name_en},
            "model": self.model, "baseUrl": self.base_url, "structuredMode": self.structured_mode,
            "timeoutSeconds": self.timeout_seconds, "keyEnv": self.key_env,
            "keyConfigured": bool(self.api_key), "keyHint": _mask(self.api_key), "source": self.source,
        }


@dataclass
class ModelState:
    active: str | None
    profiles: dict[str, ModelProfile]
    routes: dict[str, list[str]]
    config_path: str
    secrets_path: str
    workspace: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": CONFIG_SCHEMA,
            "active": self.active,
            "profiles": {key: profile.to_public() for key, profile in self.profiles.items()},
            "routes": self.routes,
            "configPath": self.config_path,
            "secretsPath": self.secrets_path,
            "workspace": self.workspace,
        }


# ---------------------------------------------------------------------------------------------------------------
# load / merge
# ---------------------------------------------------------------------------------------------------------------
def _mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:3]}…{key[-4:]}"


def _normalize_provider(value: str | None) -> str | None:
    if not value:
        return None
    key = str(value).strip().lower()
    return key if key in PROVIDERS else None


def load_state(workspace: str | Path | None = None, *, env: Mapping[str, str] | None = None) -> ModelState:
    root = Path(workspace or Path.cwd()).expanduser().resolve()
    data = _read_json(project_config_path(root))
    if not data:
        data = _read_json(user_config_path())
    secrets = _read_json(secrets_path(root)) or _read_json(secrets_path(None, user=True))
    source = os.environ if env is None else env
    stored = data.get("providers") if isinstance(data.get("providers"), dict) else {}
    profiles: dict[str, ModelProfile] = {}
    for provider in PROVIDERS:
        spec = PROVIDERS[provider]
        entry = stored.get(provider) if isinstance(stored.get(provider), dict) else {}
        env_key = str(source.get(f"{spec.env_prefix}_API_KEY") or "").strip()
        stored_key = str(secrets.get(provider) or entry.get("apiKey") or "").strip()
        api_key = env_key or stored_key
        key_source = "env" if env_key else ("config" if stored_key else "none")
        model = str(entry.get("model") or source.get(f"{spec.env_prefix}_MODEL") or "")
        base_url = str(entry.get("base_url") or entry.get("baseUrl") or source.get(f"{spec.env_prefix}_BASE_URL")
                       or spec.default_base_url)
        mode = str(entry.get("structured_mode") or entry.get("structuredMode")
                   or source.get(f"{spec.env_prefix}_STRUCTURED_MODE") or spec.default_structured).lower()
        if mode not in ("json_object", "json_schema"):
            mode = spec.default_structured
        if not spec.strict_schema:
            mode = "json_object"
        try:
            timeout = float(entry.get("timeout_seconds") or entry.get("timeoutSeconds")
                            or source.get(f"{spec.env_prefix}_TIMEOUT_SECONDS") or 30.0)
        except (TypeError, ValueError):
            timeout = 30.0
        timeout = min(max(timeout, 3.0), 120.0)
        profiles[provider] = ModelProfile(
            provider=provider, model=model, base_url=base_url, structured_mode=mode,
            timeout_seconds=timeout, key_env=f"{spec.env_prefix}_API_KEY", api_key=api_key,
            source=key_source if api_key else ("env" if model else "none"),
        )
    active = _normalize_provider(data.get("active"))
    routes: dict[str, list[str]] = {}
    raw_routes = data.get("routes") if isinstance(data.get("routes"), dict) else {}
    for task in ROUTES:
        values = raw_routes.get(task)
        cleaned: list[str] = []
        if isinstance(values, list):
            for value in values:
                provider = _normalize_provider(str(value))
                if provider and provider not in cleaned:
                    cleaned.append(provider)
        routes[task] = cleaned
    return ModelState(active=active, profiles=profiles, routes=routes,
                      config_path=str(project_config_path(root)),
                      secrets_path=str(secrets_path(root)), workspace=str(root))


def merged_environment(workspace: str | Path | None = None, *, env: Mapping[str, str] | None = None,
                       state: ModelState | None = None) -> dict[str, str]:
    """Return a copy of the environment with stored profiles applied.

    Real environment variables win for secrets.  Config values fill in missing model/base URL settings, and the
    active provider is prepended to routes that have no explicit override.
    """
    base = dict(os.environ if env is None else env)
    state = state or load_state(workspace, env=base)
    for provider, profile in state.profiles.items():
        spec = PROVIDERS[provider]
        if profile.api_key and not base.get(f"{spec.env_prefix}_API_KEY"):
            base[f"{spec.env_prefix}_API_KEY"] = profile.api_key
        if profile.model and not base.get(f"{spec.env_prefix}_MODEL"):
            base[f"{spec.env_prefix}_MODEL"] = profile.model
        if profile.base_url and not base.get(f"{spec.env_prefix}_BASE_URL"):
            base[f"{spec.env_prefix}_BASE_URL"] = profile.base_url
        if profile.structured_mode and not base.get(f"{spec.env_prefix}_STRUCTURED_MODE"):
            base[f"{spec.env_prefix}_STRUCTURED_MODE"] = profile.structured_mode
        base[f"{spec.env_prefix}_TIMEOUT_SECONDS"] = str(profile.timeout_seconds)
    for task in ROUTES:
        env_name = ROUTE_ENV[task]
        if base.get(env_name):
            continue
        chain = list(state.routes.get(task) or [])
        if state.active and state.active not in chain:
            chain.insert(0, state.active)
        if chain:
            base[env_name] = ",".join(chain)
    return base


# ---------------------------------------------------------------------------------------------------------------
# status / validation
# ---------------------------------------------------------------------------------------------------------------
def status_rows(workspace: str | Path | None = None, *, env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    state = load_state(workspace, env=env)
    rows: list[dict[str, Any]] = []
    for provider in PROVIDERS:
        profile = state.profiles[provider]
        cfg = provider_config(provider, merged_environment(workspace, env=env, state=state))
        rows.append({
            "id": provider,
            "name": {"zh": PROVIDERS[provider].name_zh, "en": PROVIDERS[provider].name_en},
            "configured": cfg.configured,
            "reason": cfg.reason,
            "model": profile.model or None,
            "baseUrl": profile.base_url,
            "keyConfigured": bool(profile.api_key),
            "keyHint": _mask(profile.api_key),
            "source": profile.source,
            "active": state.active == provider,
            "structuredMode": profile.structured_mode,
        })
    return rows


def resolve(provider: str, workspace: str | Path | None = None) -> ModelProfile:
    provider = _normalize_provider(provider) or provider
    state = load_state(workspace)
    if provider not in state.profiles:
        raise ValueError(f"unknown provider {provider!r}; supported: {', '.join(PROVIDERS)}")
    return state.profiles[provider]


def describe_active(workspace: str | Path | None = None) -> dict[str, Any]:
    state = load_state(workspace)
    env = merged_environment(workspace, state=state)
    configured = [provider for provider in PROVIDERS
                  if provider_config(provider, env).configured]
    active = state.active if state.active in configured else (configured[0] if configured else state.active)
    profile = state.profiles.get(active or "")
    env_cfg = provider_config(active, env) if active else None
    return {
        "active": active,
        "activeName": (PROVIDERS[active].name_en if active else None),
        "model": (env_cfg.model if env_cfg else (profile.model if profile else None)),
        "configured": bool(env_cfg and env_cfg.configured),
        "configPath": state.config_path,
        "configuredProviders": configured,
    }


# ---------------------------------------------------------------------------------------------------------------
# mutations
# ---------------------------------------------------------------------------------------------------------------
def save_provider(provider: str, *, model: str, api_key: str = "", base_url: str = "",
                  structured_mode: str = "", timeout_seconds: float = 30.0,
                  workspace: str | Path | None = None, active: bool = True,
                  persist_key: bool = True) -> ModelState:
    provider = _normalize_provider(provider) or ""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    if not str(model).strip():
        raise ValueError("model is required")
    path = project_config_path(workspace)
    data = _read_json(path) or _read_json(user_config_path())
    data["schema"] = CONFIG_SCHEMA
    data.setdefault("providers", {})
    entry = data["providers"].get(provider) if isinstance(data["providers"].get(provider), dict) else {}
    entry.update({
        "model": str(model).strip(),
        "base_url": str(base_url or PROVIDERS[provider].default_base_url).strip(),
        "structured_mode": str(structured_mode or PROVIDERS[provider].default_structured),
        "timeout_seconds": min(max(float(timeout_seconds or 30.0), 3.0), 120.0),
    })
    data["providers"][provider] = entry
    if active or not data.get("active"):
        data["active"] = provider
    _write_json(path, data)
    if persist_key and api_key:
        secrets = _read_json(secrets_path(workspace)) or _read_json(secrets_path(None, user=True))
        secrets[provider] = api_key
        _write_json(secrets_path(workspace), secrets, private=True)
    return load_state(workspace)


def set_active(provider: str, workspace: str | Path | None = None) -> ModelState:
    provider = _normalize_provider(provider) or ""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    path = project_config_path(workspace)
    data = _read_json(path) or _read_json(user_config_path())
    data["schema"] = CONFIG_SCHEMA
    data["active"] = provider
    data.setdefault("providers", {})
    _write_json(path, data)
    return load_state(workspace)


def save_routes(routes: Mapping[str, list[str]], workspace: str | Path | None = None) -> ModelState:
    path = project_config_path(workspace)
    data = _read_json(path) or _read_json(user_config_path())
    data["schema"] = CONFIG_SCHEMA
    clean: dict[str, list[str]] = {}
    for task, values in routes.items():
        if task not in ROUTES:
            raise ValueError(f"unknown task {task!r}; supported: {', '.join(ROUTES)}")
        chain: list[str] = []
        for value in values:
            provider = _normalize_provider(value)
            if provider and provider not in chain:
                chain.append(provider)
        clean[task] = chain
    data["routes"] = {**(data.get("routes") or {}), **clean}
    _write_json(path, data)
    return load_state(workspace)


def remove_provider(provider: str, workspace: str | Path | None = None) -> ModelState:
    path = project_config_path(workspace)
    data = _read_json(path)
    if isinstance(data.get("providers"), dict):
        data["providers"].pop(provider, None)
    if data.get("active") == provider:
        data.pop("active", None)
    _write_json(path, data)
    secret_path = secrets_path(workspace)
    secrets = _read_json(secret_path)
    if provider in secrets:
        secrets.pop(provider, None)
        _write_json(secret_path, secrets, private=True)
    return load_state(workspace)


# ---------------------------------------------------------------------------------------------------------------
# connectivity test
# ---------------------------------------------------------------------------------------------------------------
TEST_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "provider": {"type": "string"},
        "reply": {"type": "string"},
    },
    "required": ["ok", "reply"],
    "additionalProperties": False,
}


def test_provider(provider: str | None = None, workspace: str | Path | None = None,
                  timeout: float = 25.0) -> dict[str, Any]:
    """Send one tiny JSON completion through the configured route.

    The result is deliberately structural: provider, status and latency are useful; the model text is truncated and
    never includes surrounding prompts.  Network failures become status ``unavailable`` instead of exceptions.
    """
    from .llm.client import LLMClient

    env = merged_environment(workspace)
    client = LLMClient(env=env)
    if provider:
        provider = _normalize_provider(provider) or provider
        if provider not in client.configured_providers():
            return {"ok": False, "status": "unconfigured", "provider": provider,
                    "reason": "missing API key or model", "elapsedSeconds": 0.0}
    started = time.monotonic()
    result = client.complete_json(
        "agent_step",
        system=("You are a connectivity probe for the hw-audit hardware agent. "
                "Return only a JSON object matching the schema."),
        user='Reply with {"ok": true, "provider": "your model name", "reply": "pong"}. '
             'If you are unsure, still return valid JSON.',
        schema=TEST_SCHEMA,
        preferred_provider=provider,
        total_budget_seconds=max(8.0, min(float(timeout), 45.0)),
    )
    elapsed = round(time.monotonic() - started, 2)
    if result.status != "ok" or not result.data:
        reason = ""
        if result.attempts:
            reason = f"{result.attempts[-1].provider}: {result.attempts[-1].error_code} " \
                     f"{result.attempts[-1].message}"
        return {"ok": False, "status": "unavailable", "provider": result.provider,
                "reason": reason.strip()[:240], "elapsedSeconds": elapsed,
                "attempts": [attempt.to_dict() for attempt in result.attempts]}
    return {"ok": True, "status": "ok", "provider": result.provider, "elapsedSeconds": elapsed,
            "reply": str(result.data.get("reply") or "")[:120],
            "attempts": [attempt.to_dict() for attempt in result.attempts]}


# ---------------------------------------------------------------------------------------------------------------
# environment export
# ---------------------------------------------------------------------------------------------------------------
def environment_lines(workspace: str | Path | None = None, *, shell: str = "powershell",
                      include_secrets: bool = False) -> list[str]:
    env = merged_environment(workspace)
    lines: list[str] = []
    for provider in PROVIDERS:
        spec = PROVIDERS[provider]
        for suffix in ("API_KEY", "MODEL", "BASE_URL", "STRUCTURED_MODE"):
            name = f"{spec.env_prefix}_{suffix}"
            value = env.get(name)
            if value:
                if suffix == "API_KEY" and not include_secrets:
                    value = "***"
                if shell.lower() in ("powershell", "pwsh"):
                    lines.append(f"$env:{name} = '{value}'")
                else:
                    lines.append(f"export {name}='{value}'")
    for task in ROUTES:
        name = ROUTE_ENV[task]
        if env.get(name):
            lines.append(f"$env:{name} = '{env[name]}'" if shell.lower() in ("powershell", "pwsh")
                         else f"export {name}='{env[name]}'")
    return lines


__all__ = [
    "CONFIG_SCHEMA", "ROUTES", "ModelProfile", "ModelState", "config_path", "describe_active", "environment_lines",
    "load_state", "merged_environment", "project_config_path", "remove_provider", "resolve", "save_provider",
    "save_routes", "secrets_path", "set_active", "status_rows", "test_provider", "user_config_path",
]
