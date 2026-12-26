"""Per-agent API key / model / base_url configuration and the global Agent API-key gate.

Supports two collaboration modes requested by the user:
1. One shared API key reused by many agents (``use_shared=True``, default).
2. Independent ``api_key`` / ``model`` / ``base_url`` / ``provider`` per agent role.

Never returns raw API keys from public serializers.  Also provides the strict
"no API key -> Agent cannot be used" gate required by the product contract.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from . import catalog as cat
from . import providers

# Roles known to the multi-agent system (custom roles are also accepted).
AGENT_ROLES: dict[str, str] = {
    "architect": "高层架构与预算规划 Agent",
    "placement_explorer": "布局探索 Agent（进化+强化学习）",
    "routing_optimizer": "布线优化 Agent",
    "pcb_sim_engineer": "整板电路实验仿真 Agent",
    "rtl_generator": "HDL/RTL 代码生成 Agent（MAGE 工作流）",
    "rtl_verifier": "RTL 测试与验证 Agent",
    "timing_expert": "时序约束专家技能 Agent",
    "periph_expert": "外设初始化专家技能 Agent",
    "hil_engineer": "硬件在环（HIL）验证 Agent",
    "jlc_bridge_agent": "嘉立创 CLI 工程与 3D 出图 Agent",
    "debugger": "修复与重构 Agent",
}

_LOCK = threading.RLock()


class AgentAPIKeyRequired(Exception):
    """Raised when an Agent feature is invoked without any configured API key."""

    def __init__(self, detail: dict[str, Any] | None = None) -> None:
        self.detail = detail or gate_info()
        super().__init__(self.detail.get("message", "api_key_required"))


def _path() -> Path:
    return cat.data_dir() / "agent_api_config.json"


def _load() -> dict[str, Any]:
    p = _path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("shared", {})
                data.setdefault("agents", {})
                return data
        except Exception:  # noqa: BLE001
            pass
    return {"shared": {"use_shared": True}, "agents": {}}


def _save(data: dict[str, Any]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _clean(entry: dict[str, Any]) -> dict[str, Any]:
    allowed = ("provider", "api_key", "model", "base_url", "use_shared")
    out = {k: entry[k] for k in allowed if k in entry and entry[k] is not None}
    for k in ("provider", "api_key", "model", "base_url"):
        if k in out:
            out[k] = str(out[k]).strip()
    if "use_shared" in out:
        out["use_shared"] = bool(out["use_shared"])
    if out.get("api_key") == "__KEEP__":
        out.pop("api_key", None)
    return out


def update_config(patch: dict[str, Any]) -> dict[str, Any]:
    """Merge a partial config update (preserving stored keys when api_key='__KEEP__' or omitted)."""
    with _LOCK:
        data = _load()
        if isinstance(patch.get("shared"), dict):
            cur = dict(data.get("shared") or {})
            cur.update(_clean(patch["shared"]))
            data["shared"] = cur
        if isinstance(patch.get("agents"), dict):
            agents = dict(data.get("agents") or {})
            for role, cfg in patch["agents"].items():
                if not isinstance(cfg, dict):
                    continue
                cur = dict(agents.get(role) or {})
                clean = _clean(cfg)
                # Allow explicitly clearing key with empty string
                cur.update(clean)
                agents[str(role).strip()] = cur
            data["agents"] = agents
        _save(data)
    return public_config()


def _raw_public(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    key = str(out.get("api_key") or "")
    out.pop("api_key", None)
    out["has_key"] = bool(key)
    out["key_masked"] = providers.mask_key(key) if key else ""
    return out


def public_config() -> dict[str, Any]:
    with _LOCK:
        data = _load()
    agents = {role: _raw_public(cfg) for role, cfg in (data.get("agents") or {}).items() if isinstance(cfg, dict)}
    for role in AGENT_ROLES:
        agents.setdefault(role, {"use_shared": True, "has_key": False, "key_masked": ""})
    return {
        "shared": _raw_public(data.get("shared") or {}),
        "agents": agents,
        "roles": [{"id": k, "label": v} for k, v in AGENT_ROLES.items()],
        "api_gate": global_api_key_status(),
    }


def resolve_agent_llm(role: str) -> dict[str, Any]:
    """Resolve effective {provider, base_url, api_key, model, key_source, use_shared} for one agent.

    Priority:
      - provider: agent.provider (independent mode) > shared.provider > providers default.
      - api_key: in shared mode shared.api_key > provider stored/env key; in independent mode
        agent.api_key > shared.api_key > provider stored/env key.
      - model / base_url: agent override > shared override > provider default.
    """
    role = (role or "architect").strip()
    with _LOCK:
        data = _load()
    shared = data.get("shared") or {}
    acfg = (data.get("agents") or {}).get(role) or {}
    use_shared = bool(acfg.get("use_shared", True))

    if use_shared:
        pid = str(shared.get("provider") or "").strip().lower()
    else:
        pid = str(acfg.get("provider") or shared.get("provider") or "").strip().lower()

    prov_list = providers.list_providers()
    pid = pid or str(prov_list.get("default") or "deepseek")
    try:
        base = providers.resolve(pid)
    except KeyError:
        pid = "deepseek"
        base = providers.resolve(pid)

    # Base (provider default) values
    base_key = str(base.get("api_key") or "")
    api_key = base_key
    key_source = f"provider:{pid}" if base_key else "none"

    if use_shared and shared.get("api_key"):
        api_key = str(shared["api_key"]).strip()
        key_source = "shared_custom"
    elif not use_shared:
        if shared.get("api_key"):
            api_key = str(shared["api_key"]).strip()
            key_source = "shared_custom_fallback"
        if acfg.get("api_key"):
            api_key = str(acfg["api_key"]).strip()
            key_source = "agent_custom"

    model = str(shared.get("model") or model_from_base(base)) if shared.get("model") else model_from_base(base)
    if acfg.get("model"):
        model = str(acfg["model"]).strip()

    base_url = str(base.get("base_url") or "")
    if shared.get("base_url"):
        base_url = str(shared["base_url"]).rstrip("/")
    if not use_shared and acfg.get("base_url"):
        base_url = str(acfg["base_url"]).rstrip("/")
    elif use_shared and acfg.get("base_url"):
        base_url = str(acfg["base_url"]).rstrip("/")

    return {
        "provider": pid,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "key_source": key_source,
        "use_shared": use_shared,
    }


def model_from_base(base: dict[str, Any]) -> str:
    return str(base.get("model") or "")


def resolve_for_role(role: str) -> dict[str, Any]:
    return resolve_agent_llm(role)


def global_api_key_status() -> dict[str, Any]:
    """Check whether any usable API key exists in the system (provider store, env, shared or per-agent custom)."""
    with _LOCK:
        data = _load()
    sources: list[str] = []
    try:
        prov = providers.list_providers()
        configured_pids = list(prov.get("configured") or [])
        for pid in configured_pids:
            sources.append(f"provider:{pid}")
        default_pid = prov.get("default") or (configured_pids[0] if configured_pids else "deepseek")
        default_cfg = resolve_agent_llm("architect")
    except Exception:  # noqa: BLE001
        default_pid = "deepseek"
        default_cfg = {"model": "", "base_url": "", "api_key": "", "provider": "deepseek"}

    if (data.get("shared") or {}).get("api_key"):
        sources.append("shared_custom")
    for role, cfg in (data.get("agents") or {}).items():
        if isinstance(cfg, dict) and cfg.get("api_key"):
            sources.append(f"agent_custom:{role}")

    has_any = bool(sources)
    eff_key = str(default_cfg.get("api_key") or "")
    return {
        "configured": has_any,
        "sources": sources,
        "default_provider": default_cfg.get("provider") or default_pid,
        "default_model": default_cfg.get("model") or "",
        "key_masked": providers.mask_key(eff_key) if eff_key else "",
        "providers_configured": [s.split(":", 1)[1] for s in sources if s.startswith("provider:")],
        "message": "已配置模型 API Key，全部功能已解锁" if has_any else "未检测到任何模型 API Key：所有生成与工具调用都会被强制拒绝（403 api_key_required），请先配置 API Key。",
    }


def require_agent_api_key() -> dict[str, Any]:
    st = global_api_key_status()
    if not st["configured"]:
        raise AgentAPIKeyRequired(gate_info())
    return st


def gate_info() -> dict[str, Any]:
    st = global_api_key_status()
    return {
        "code": "api_key_required",
        "message": "未配置模型 API Key：本系统所有功能（建板 / 解析需求 / 自动布线 / DRC / 电路仿真 / 计算工具 / BOM / 导出 / AI 推理 / 多智能体 / RTL 生成与验证 / HIL / 技能 / 联网研究 / 嘉立创出图）在配置 API Key 之前都会被强制拒绝（403 api_key_required）。请先在「API 配置」或「模型厂商」里填入你的 API Key（可全 Agent 共用一个 Key，也可给每个 Agent 单独设置）。",
        "hint": "打开「AI 实验室 → API Key 配置」配置 Key，或调用 PUT /api/lab/agents/config / POST /api/wb/providers/{pid} 后再使用；仅健康检查、配置读写、Key 测试、元件库/百科/项目列表等只读浏览接口保持开放。",
        "gate": st,
    }


def chat_for_agent(role: str, messages: list[dict[str, Any]], *, temperature: float = 0.2,
                   max_tokens: int = 1800, json_mode: bool = False, timeout: float = 60.0) -> dict[str, Any]:
    """Run one LLM completion using this agent's resolved API key / base_url / model.

    Returns {ok, content, error, latency_ms, provider, model, usage, key_source}. Never raises.
    """
    started = time.perf_counter()
    cfg = resolve_agent_llm(role)
    if not cfg["api_key"] and cfg["provider"] not in providers.LOCAL_PROVIDER_IDS:
        return {
            "ok": False, "content": "", "error": f"Agent '{role}' 未配置 API Key（key_source={cfg['key_source']}）",
            "missing_key": True, "latency_ms": 0, "provider": cfg["provider"], "model": cfg["model"],
            "key_source": cfg["key_source"], "usage": {},
        }
    kwargs: dict[str, Any] = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        client = providers._client({"base_url": cfg["base_url"], "api_key": cfg["api_key"] or "not-needed", "id": cfg["provider"]}, timeout=timeout)
        resp = providers._create_chat_completion(client, kwargs)
        choice = resp.choices[0] if resp.choices else None
        msg_obj = getattr(choice, "message", None)
        content = str(getattr(msg_obj, "content", "") or "")
        usage = getattr(resp, "usage", None)
        return {
            "ok": True,
            "content": content,
            "error": "",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["provider"],
            "model": str(getattr(resp, "model", "") or cfg["model"]),
            "key_source": cfg["key_source"],
            "usage": {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
            } if usage else {},
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "content": "",
            "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["provider"],
            "model": cfg["model"],
            "key_source": cfg["key_source"],
            "usage": {},
        }
