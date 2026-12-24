"""Multi-provider LLM registry for the HardwareEngineer Workbench.

All providers use the user's own API key (stored locally, never returned in
full by the API).  Most speak the OpenAI chat-completions protocol; Claude is
reached through Anthropic's OpenAI-compatible endpoint.  Keys can also come
from environment variables so nothing has to be written to disk.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import catalog as cat

CONFIG_VERSION = 1

# id, display name, base URL, suggested models, env keys, notes
PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "deepseek", "name": "DeepSeek", "name_zh": "DeepSeek", "featured": True,
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "env": ["WB_DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY"],
        "key_hint": "sk-…", "docs": "https://platform.deepseek.com",
        "notes": "OpenAI 兼容；deepseek-chat 快，deepseek-reasoner 擅长推理。",
    },
    {
        "id": "mimo", "name": "Xiaomi MiMo", "name_zh": "小米 MiMo", "featured": True,
        "base_url": "https://api.xiaomimimo.com/v1",
        "models": ["mimo-v2-flash"],
        "env": ["WB_MIMO_API_KEY", "MIMO_API_KEY"],
        "key_hint": "sk-…", "docs": "https://platform.xiaomimimo.com",
        "notes": "OpenAI 兼容；模型 ID 可在设置中自行修改。",
    },
    {
        "id": "doubao", "name": "Doubao (Volcano Ark)", "name_zh": "豆包（火山方舟）", "featured": True,
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-seed-1-6-250615", "doubao-1-5-pro-32k-250115", "doubao-1-5-lite-32k-250115"],
        "env": ["WB_DOUBAO_API_KEY", "ARK_API_KEY", "DOUBAO_API_KEY"],
        "key_hint": "ARK API Key", "docs": "https://console.volcengine.com/ark",
        "notes": "火山方舟推理接入点 / 模型 ID 均可填写。",
    },
    {
        "id": "glm", "name": "Zhipu GLM", "name_zh": "智谱 GLM", "featured": True,
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4.6", "glm-4.5-air", "glm-4.5-flash"],
        "env": ["WB_GLM_API_KEY", "ZHIPUAI_API_KEY", "ZHIPU_API_KEY"],
        "key_hint": "id.secret", "docs": "https://open.bigmodel.cn",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "kimi", "name": "Kimi (Moonshot)", "name_zh": "Kimi（月之暗面）", "featured": True,
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k2-0905-preview", "kimi-k2-turbo-preview", "moonshot-v1-32k"],
        "env": ["WB_KIMI_API_KEY", "MOONSHOT_API_KEY", "KIMI_API_KEY"],
        "key_hint": "sk-…", "docs": "https://platform.moonshot.cn",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "opencode", "name": "OpenCode Zen", "name_zh": "OpenCode（Zen）", "featured": True,
        "base_url": "https://opencode.ai/zen/v1",
        "models": ["grok-code", "qwen3-coder", "kimi-k2", "glm-4.6", "big-pickle"],
        "env": ["WB_OPENCODE_API_KEY", "OPENCODE_API_KEY"],
        "key_hint": "opencode key", "docs": "https://opencode.ai/docs/zen",
        "notes": "OpenCode 官方模型网关（OpenAI 兼容），模型 ID 可在设置中修改。",
    },
    {
        "id": "gemini", "name": "Google Gemini", "name_zh": "Google Gemini", "featured": True,
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-flash-lite"],
        "env": ["WB_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "key_hint": "AIza…", "docs": "https://ai.google.dev",
        "notes": "使用 Gemini 的 OpenAI 兼容端点。",
    },
    {
        "id": "openai", "name": "ChatGPT (OpenAI)", "name_zh": "ChatGPT（OpenAI）", "featured": True,
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-5", "gpt-4.1", "gpt-4o", "o4-mini"],
        "env": ["WB_OPENAI_API_KEY", "OPENAI_API_KEY", "CHATGPT_API_KEY"],
        "key_hint": "sk-…", "docs": "https://platform.openai.com",
        "notes": "也支持自定义 base_url 指向兼容网关。",
    },
    {
        "id": "claude", "name": "Claude (Anthropic)", "name_zh": "Claude（Anthropic）", "featured": True,
        "base_url": "https://api.anthropic.com/v1",
        "models": ["claude-sonnet-4-5", "claude-opus-4-1", "claude-haiku-4-5"],
        "env": ["WB_CLAUDE_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY"],
        "key_hint": "sk-ant-…", "docs": "https://console.anthropic.com",
        "notes": "Anthropic 提供 OpenAI SDK 兼容端点 /v1。",
    },
    {
        "id": "grok", "name": "Grok (xAI)", "name_zh": "Grok（xAI）", "featured": True,
        "base_url": "https://api.x.ai/v1",
        "models": ["grok-4", "grok-4-fast-reasoning", "grok-code-fast-1", "grok-3-mini"],
        "env": ["WB_GROK_API_KEY", "XAI_API_KEY", "GROK_API_KEY"],
        "key_hint": "xai-…", "docs": "https://console.x.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "qwen", "name": "Qwen (DashScope)", "name_zh": "通义千问（百炼）", "featured": True,
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen3-coder-plus", "qwen-max", "qwen-plus", "qwen3-235b-a22b"],
        "env": ["WB_QWEN_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY"],
        "key_hint": "sk-…", "docs": "https://bailian.console.aliyun.com",
        "notes": "阿里云百炼 OpenAI 兼容模式。",
    },
    {
        "id": "mistral", "name": "Mistral", "name_zh": "Mistral", "featured": True,
        "base_url": "https://api.mistral.ai/v1",
        "models": ["mistral-large-latest", "magistral-medium-latest", "codestral-latest", "mistral-small-latest"],
        "env": ["WB_MISTRAL_API_KEY", "MISTRAL_API_KEY"],
        "key_hint": "…", "docs": "https://console.mistral.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "huggingface", "name": "Hugging Face", "name_zh": "Hugging Face（Router）", "featured": True,
        "base_url": "https://router.huggingface.co/v1",
        "models": ["Qwen/Qwen3-Coder-480B-A35B-Instruct", "deepseek-ai/DeepSeek-V3.1", "meta-llama/Llama-3.3-70B-Instruct"],
        "env": ["WB_HUGGINGFACE_API_KEY", "HF_TOKEN", "HUGGINGFACE_API_KEY"],
        "key_hint": "hf_…", "docs": "https://huggingface.co/docs/inference-providers",
        "notes": "Hugging Face Inference Providers 的 OpenAI 兼容路由。",
    },
    {
        "id": "minimax", "name": "MiniMax", "name_zh": "MiniMax", "featured": True,
        "base_url": "https://api.minimaxi.com/v1",
        "models": ["MiniMax-M2", "MiniMax-Text-01", "abab6.5s-chat"],
        "env": ["WB_MINIMAX_API_KEY", "MINIMAX_API_KEY"],
        "key_hint": "…", "docs": "https://platform.minimaxi.com",
        "notes": "OpenAI 兼容。",
    },
    # ---- additional compatible providers ---------------------------------
    {
        "id": "cohere", "name": "Cohere", "name_zh": "Cohere", "base_url": "https://api.cohere.ai/compatibility/v1",
        "models": ["command-a-03-2025", "command-r-plus"], "env": ["WB_COHERE_API_KEY", "COHERE_API_KEY"],
        "key_hint": "…", "docs": "https://dashboard.cohere.com", "notes": "Compatibility API。",
    },
    {
        "id": "stepfun", "name": "StepFun", "name_zh": "阶跃星辰 StepFun", "base_url": "https://api.stepfun.com/v1",
        "models": ["step-2-16k", "step-1v-8k"], "env": ["WB_STEPFUN_API_KEY", "STEPFUN_API_KEY"],
        "key_hint": "…", "docs": "https://platform.stepfun.com", "notes": "OpenAI 兼容。",
    },
    {
        "id": "baichuan", "name": "Baichuan", "name_zh": "百川智能", "base_url": "https://api.baichuan-ai.com/v1",
        "models": ["Baichuan4", "Baichuan3-Turbo"], "env": ["WB_BAICHUAN_API_KEY", "BAICHUAN_API_KEY"],
        "key_hint": "…", "docs": "https://platform.baichuan-ai.com", "notes": "OpenAI 兼容。",
    },
    {
        "id": "hunyuan", "name": "Tencent Hunyuan", "name_zh": "腾讯混元", "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "models": ["hunyuan-turbos-latest", "hunyuan-t1-latest"], "env": ["WB_HUNYUAN_API_KEY", "HUNYUAN_API_KEY"],
        "key_hint": "…", "docs": "https://cloud.tencent.com/product/hunyuan", "notes": "OpenAI 兼容。",
    },
    {
        "id": "ernie", "name": "Baidu ERNIE", "name_zh": "百度文心", "base_url": "https://qianfan.baidubce.com/v2",
        "models": ["ernie-4.5-turbo-128k", "ernie-x1-turbo-32k"], "env": ["WB_ERNIE_API_KEY", "QIANFAN_API_KEY"],
        "key_hint": "…", "docs": "https://cloud.baidu.com/product/wenxinworkshop", "notes": "千帆 v2 OpenAI 兼容。",
    },
    {
        "id": "spark", "name": "iFlytek Spark", "name_zh": "讯飞星火", "base_url": "https://spark-api-open.xf-yun.com/v1",
        "models": ["4.0Ultra", "generalv3.5"], "env": ["WB_SPARK_API_KEY", "SPARK_API_KEY"],
        "key_hint": "…", "docs": "https://xinghuo.xfyun.cn", "notes": "OpenAI 兼容。",
    },
    {
        "id": "yi", "name": "01.AI Yi", "name_zh": "零一万物 Yi", "base_url": "https://api.lingyiwanwu.com/v1",
        "models": ["yi-lightning", "yi-large"], "env": ["WB_YI_API_KEY", "YI_API_KEY"],
        "key_hint": "…", "docs": "https://platform.lingyiwanwu.com", "notes": "OpenAI 兼容。",
    },
    {
        "id": "siliconflow", "name": "SiliconFlow", "name_zh": "硅基流动", "base_url": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder-480B-A35B-Instruct"], "env": ["WB_SILICONFLOW_API_KEY", "SILICONFLOW_API_KEY"],
        "key_hint": "sk-…", "docs": "https://cloud.siliconflow.cn", "notes": "OpenAI 兼容聚合平台。",
    },
    {
        "id": "groq", "name": "Groq", "name_zh": "Groq", "base_url": "https://api.groq.com/openai/v1",
        "models": ["llama-3.3-70b-versatile", "kimi-k2-instruct"], "env": ["WB_GROQ_API_KEY", "GROQ_API_KEY"],
        "key_hint": "gsk_…", "docs": "https://console.groq.com", "notes": "OpenAI 兼容。",
    },
    {
        "id": "together", "name": "Together AI", "name_zh": "Together AI", "base_url": "https://api.together.xyz/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder"], "env": ["WB_TOGETHER_API_KEY", "TOGETHER_API_KEY"],
        "key_hint": "…", "docs": "https://api.together.ai", "notes": "OpenAI 兼容。",
    },
    {
        "id": "fireworks", "name": "Fireworks AI", "name_zh": "Fireworks AI", "base_url": "https://api.fireworks.ai/inference/v1",
        "models": ["accounts/fireworks/models/deepseek-v3", "accounts/fireworks/models/qwen3-coder"], "env": ["WB_FIREWORKS_API_KEY", "FIREWORKS_API_KEY"],
        "key_hint": "…", "docs": "https://fireworks.ai", "notes": "OpenAI 兼容。",
    },
    {
        "id": "cerebras", "name": "Cerebras", "name_zh": "Cerebras", "base_url": "https://api.cerebras.ai/v1",
        "models": ["llama-3.3-70b", "qwen-3-coder-480b"], "env": ["WB_CEREBRAS_API_KEY", "CEREBRAS_API_KEY"],
        "key_hint": "csk-…", "docs": "https://cloud.cerebras.ai", "notes": "OpenAI 兼容。",
    },
    {
        "id": "sambanova", "name": "SambaNova", "name_zh": "SambaNova", "base_url": "https://api.sambanova.ai/v1",
        "models": ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"], "env": ["WB_SAMBANOVA_API_KEY", "SAMBANOVA_API_KEY"],
        "key_hint": "…", "docs": "https://cloud.sambanova.ai", "notes": "OpenAI 兼容。",
    },
    {
        "id": "nebius", "name": "Nebius", "name_zh": "Nebius", "base_url": "https://api.studio.nebius.com/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder-480B"], "env": ["WB_NEBIUS_API_KEY", "NEBIUS_API_KEY"],
        "key_hint": "…", "docs": "https://studio.nebius.com", "notes": "OpenAI 兼容。",
    },
    {
        "id": "novita", "name": "Novita AI", "name_zh": "Novita AI", "base_url": "https://api.novita.ai/v3/openai",
        "models": ["deepseek/deepseek-v3.1", "qwen/qwen3-coder"], "env": ["WB_NOVITA_API_KEY", "NOVITA_API_KEY"],
        "key_hint": "…", "docs": "https://novita.ai", "notes": "OpenAI 兼容。",
    },
    {
        "id": "ollama", "name": "Ollama (local)", "name_zh": "Ollama 本地模型", "base_url": "http://127.0.0.1:11434/v1",
        "models": ["qwen3:8b", "llama3.2:3b", "deepseek-r1:8b"], "env": ["WB_OLLAMA_API_KEY", "OLLAMA_API_KEY"],
        "key_hint": "(无需密钥，填 ollama 即可)", "docs": "https://ollama.com", "notes": "本地推理，无需云端密钥。",
    },
    {
        "id": "github-models", "name": "GitHub Models", "name_zh": "GitHub Models", "base_url": "https://models.inference.ai.azure.com",
        "models": ["gpt-4o", "DeepSeek-V3"], "env": ["WB_GITHUB_MODELS_API_KEY", "GITHUB_MODELS_API_KEY"],
        "key_hint": "ghp_… / github_pat_…", "docs": "https://github.com/marketplace/models", "notes": "GitHub PAT 作为密钥。",
    },
    {
        "id": "custom", "name": "Custom OpenAI-compatible", "name_zh": "自定义（OpenAI 兼容）", "base_url": "http://127.0.0.1:8000/v1",
        "models": ["custom-model"], "env": ["WB_CUSTOM_API_KEY", "CUSTOM_LLM_API_KEY"],
        "key_hint": "任意", "docs": "", "notes": "填写任意 OpenAI 兼容网关的 base_url 与模型 ID。",
    },
]

PROVIDER_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in PROVIDERS}
FEATURED_IDS: list[str] = [p["id"] for p in PROVIDERS if p.get("featured")]

_LOCK = threading.RLock()


def config_path() -> Path:
    override = os.environ.get("WB_PROVIDERS_FILE")
    return Path(override) if override else cat.data_dir() / "providers.json"


def _load() -> dict[str, Any]:
    path = config_path()
    if not path.exists():
        return {"version": CONFIG_VERSION, "default": "deepseek", "providers": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("bad providers file")
    except Exception:  # noqa: BLE001
        data = {"version": CONFIG_VERSION, "default": "deepseek", "providers": {}}
    data.setdefault("default", "deepseek")
    data.setdefault("providers", {})
    return data


def _save(data: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except Exception:  # noqa: BLE001
        pass


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return key[:2] + "…" + key[-2:]
    return key[:4] + "…" + key[-4:]


def _env_key(spec: dict[str, Any]) -> str:
    for name in spec.get("env") or []:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _entry(pid: str, stored: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = PROVIDER_BY_ID[pid]
    stored = stored or {}
    key = str(stored.get("api_key") or "").strip()
    env_key = "" if key else _env_key(spec)
    effective = key or env_key
    models = list(spec.get("models") or [])
    for extra in stored.get("extra_models") or []:
        if extra and extra not in models:
            models.append(extra)
    model = str(stored.get("model") or (models[0] if models else "")).strip()
    if model and model not in models:
        models.insert(0, model)
    return {
        "id": pid,
        "name": spec["name"],
        "name_zh": spec.get("name_zh", spec["name"]),
        "featured": bool(spec.get("featured")),
        "base_url": str(stored.get("base_url") or spec["base_url"]),
        "default_base_url": spec["base_url"],
        "models": models,
        "model": model,
        "env": list(spec.get("env") or []),
        "key_hint": spec.get("key_hint", ""),
        "docs": spec.get("docs", ""),
        "notes": spec.get("notes", ""),
        "has_key": bool(effective),
        "key_source": "stored" if key else ("env" if env_key else ""),
        "key_masked": mask_key(effective),
        "updated_at": stored.get("updated_at", ""),
    }


def list_providers() -> dict[str, Any]:
    with _LOCK:
        data = _load()
    entries = [_entry(p["id"], (data.get("providers") or {}).get(p["id"])) for p in PROVIDERS]
    return {
        "default": data.get("default") or "deepseek",
        "fallback": data.get("fallback") or [],
        "providers": entries,
        "configured": [e["id"] for e in entries if e["has_key"]],
        "featured": FEATURED_IDS,
        "count": len(entries),
    }


def get_provider(pid: str) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
    entry = _entry(pid, (data.get("providers") or {}).get(pid))
    entry["is_default"] = (data.get("default") or "") == pid
    return entry


def set_provider(pid: str, *, api_key: str | None = None, model: str | None = None,
                 base_url: str | None = None, make_default: bool = False) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
        stored = dict((data.get("providers") or {}).get(pid) or {})
        if api_key is not None:
            key = api_key.strip()
            if key:
                stored["api_key"] = key
            else:
                stored.pop("api_key", None)
        if model is not None and model.strip():
            stored["model"] = model.strip()
            extras = list(stored.get("extra_models") or [])
            if stored["model"] not in (PROVIDER_BY_ID[pid].get("models") or []) and stored["model"] not in extras:
                extras.append(stored["model"])
            stored["extra_models"] = extras
        if base_url is not None and base_url.strip():
            stored["base_url"] = base_url.strip()
        stored["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        data.setdefault("providers", {})[pid] = stored
        if make_default:
            data["default"] = pid
        _save(data)
    return get_provider(pid)


def remove_provider_key(pid: str) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    with _LOCK:
        data = _load()
        stored = dict((data.get("providers") or {}).get(pid) or {})
        stored.pop("api_key", None)
        data.setdefault("providers", {})[pid] = stored
        _save(data)
    return get_provider(pid)


def set_default(pid: str, model: str | None = None) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
        data["default"] = pid
        if model:
            stored = dict((data.get("providers") or {}).get(pid) or {})
            stored["model"] = model.strip()
            data.setdefault("providers", {})[pid] = stored
        _save(data)
    return get_provider(pid)


def resolve(pid: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Resolve the effective connection config (includes the raw key; internal use only)."""
    with _LOCK:
        data = _load()
    pid = (pid or data.get("default") or "deepseek").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    stored = (data.get("providers") or {}).get(pid) or {}
    spec = PROVIDER_BY_ID[pid]
    key = str(stored.get("api_key") or "").strip() or _env_key(spec)
    models = list(spec.get("models") or [])
    return {
        "id": pid,
        "base_url": str(stored.get("base_url") or spec["base_url"]).rstrip("/"),
        "api_key": key,
        "model": (model or stored.get("model") or (models[0] if models else "")).strip(),
    }


def _client(cfg: dict[str, Any], timeout: float = 60.0):
    import httpx
    from openai import OpenAI

    http_client = httpx.Client(trust_env=False, timeout=httpx.Timeout(timeout, connect=15.0))
    return OpenAI(base_url=cfg["base_url"], api_key=cfg["api_key"] or "not-needed", timeout=timeout,
                  max_retries=0, http_client=http_client)


def chat(messages: list[dict[str, Any]], *, provider: str | None = None, model: str | None = None,
         temperature: float = 0.2, max_tokens: int = 1600, json_mode: bool = False,
         timeout: float = 60.0, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """One chat completion.  Never raises: returns {ok, content, error, latency_ms, ...}."""
    started = time.perf_counter()
    try:
        cfg = resolve(provider, model)
    except KeyError as exc:
        return {"ok": False, "content": "", "error": str(exc), "latency_ms": 0, "provider": provider or "", "model": model or ""}
    if not cfg["api_key"] and cfg["id"] != "ollama":
        return {"ok": False, "content": "", "error": "missing_api_key", "latency_ms": 0,
                "provider": cfg["id"], "model": cfg["model"], "missing_key": True}
    if not cfg["model"]:
        return {"ok": False, "content": "", "error": "missing_model", "latency_ms": 0,
                "provider": cfg["id"], "model": ""}
    kwargs: dict[str, Any] = {
        "model": cfg["model"], "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if extra:
        kwargs.update(extra)
    try:
        client = _client(cfg, timeout=timeout)
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            # Some providers reject response_format / temperature: retry once without them.
            msg = str(exc).lower()
            if json_mode and ("response_format" in msg or "json" in msg or "400" in msg):
                kwargs.pop("response_format", None)
                resp = client.chat.completions.create(**kwargs)
            else:
                raise
        choice = resp.choices[0] if resp.choices else None
        message = getattr(choice, "message", None)
        content = str(getattr(message, "content", "") or "")
        reasoning = str(getattr(message, "reasoning_content", "") or "")
        usage = getattr(resp, "usage", None)
        return {
            "ok": True,
            "content": content,
            "reasoning": reasoning,
            "error": "",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["id"],
            "model": str(getattr(resp, "model", "") or cfg["model"]),
            "usage": {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
            } if usage else {},
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False, "content": "", "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["id"], "model": cfg["model"],
        }


def test_provider(pid: str, model: str | None = None) -> dict[str, Any]:
    """Minimal live connectivity test for a provider (1 short completion)."""
    res = chat(
        [{"role": "user", "content": "Reply with the single word: ok"}],
        provider=pid, model=model, temperature=0, max_tokens=8, timeout=25.0,
    )
    res["tested"] = True
    if res.get("ok"):
        res["content"] = (res.get("content") or "").strip()[:40]
    return res


def active_status() -> dict[str, Any]:
    with _LOCK:
        data = _load()
    default = data.get("default") or "deepseek"
    entry = _entry(default, (data.get("providers") or {}).get(default))
    return {
        "default": default,
        "model": entry["model"],
        "has_key": entry["has_key"],
        "key_source": entry["key_source"],
        "base_url": entry["base_url"],
        "configured": sum(1 for p in PROVIDERS if _entry(p["id"], (data.get("providers") or {}).get(p["id"]))["has_key"]),
        "total": len(PROVIDERS),
    }
