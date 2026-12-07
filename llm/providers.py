"""Static provider table and per-provider configuration.

Pure Python: no SDK import and no network access, so provider status can be computed without the OpenAI SDK.
"""

from __future__ import annotations

import math
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TIMEOUT_SECONDS = 30.0
MIN_TIMEOUT_SECONDS = 3.0
MAX_TIMEOUT_SECONDS = 120.0
STRUCTURED_MODES = ("json_object", "json_schema")


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name_zh: str
    name_en: str
    env_prefix: str
    default_base_url: str
    default_structured: str
    strict_schema: bool


PROVIDERS: dict[str, ProviderSpec] = {
    "deepseek": ProviderSpec(
        id="deepseek",
        name_zh="DeepSeek",
        name_en="DeepSeek",
        env_prefix="HW_AUDIT_DEEPSEEK",
        default_base_url="https://api.deepseek.com",
        default_structured="json_object",
        strict_schema=False,
    ),
    "kimi": ProviderSpec(
        id="kimi",
        name_zh="Kimi（月之暗面）",
        name_en="Kimi (Moonshot)",
        env_prefix="HW_AUDIT_KIMI",
        default_base_url="https://api.moonshot.cn/v1",
        default_structured="json_schema",
        strict_schema=True,
    ),
    "glm": ProviderSpec(
        id="glm",
        name_zh="智谱 GLM",
        name_en="Zhipu GLM",
        env_prefix="HW_AUDIT_GLM",
        default_base_url="https://open.bigmodel.cn/api/paas/v4",
        default_structured="json_object",
        strict_schema=False,
    ),
    "minimax": ProviderSpec(
        id="minimax",
        name_zh="MiniMax",
        name_en="MiniMax",
        env_prefix="HW_AUDIT_MINIMAX",
        default_base_url="https://api.minimaxi.com/v1",
        default_structured="json_object",
        strict_schema=False,
    ),
    "mimo": ProviderSpec(
        id="mimo",
        name_zh="小米 MiMo",
        name_en="Xiaomi MiMo",
        env_prefix="HW_AUDIT_MIMO",
        default_base_url="https://api.xiaomimimo.com/v1",
        default_structured="json_object",
        strict_schema=False,
    ),
    "doubao": ProviderSpec(
        id="doubao",
        name_zh="豆包（火山方舟）",
        name_en="Doubao (Volcano Ark)",
        env_prefix="HW_AUDIT_DOUBAO",
        default_base_url="https://ark.cn-beijing.volces.com/api/v3",
        default_structured="json_object",
        strict_schema=False,
    ),
    "qwen": ProviderSpec(
        id="qwen",
        name_zh="通义千问（百炼）",
        name_en="Qwen (DashScope)",
        env_prefix="HW_AUDIT_QWEN",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_structured="json_schema",
        strict_schema=True,
    ),
    "mistral": ProviderSpec(
        id="mistral", name_zh="Mistral", name_en="Mistral",
        env_prefix="HW_AUDIT_MISTRAL", default_base_url="https://api.mistral.ai/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "xai": ProviderSpec(
        id="xai", name_zh="xAI Grok", name_en="xAI Grok",
        env_prefix="HW_AUDIT_XAI", default_base_url="https://api.x.ai/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "openai": ProviderSpec(
        id="openai", name_zh="OpenAI", name_en="OpenAI",
        env_prefix="HW_AUDIT_OPENAI", default_base_url="https://api.openai.com/v1",
        default_structured="json_schema", strict_schema=True,
    ),
    "gemini": ProviderSpec(
        id="gemini", name_zh="Google Gemini（OpenAI 兼容）", name_en="Google Gemini (OpenAI compatible)",
        env_prefix="HW_AUDIT_GEMINI",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        default_structured="json_object", strict_schema=False,
    ),
    "cohere": ProviderSpec(
        id="cohere", name_zh="Cohere（兼容接口）", name_en="Cohere (compatibility API)",
        env_prefix="HW_AUDIT_COHERE", default_base_url="https://api.cohere.ai/compatibility/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "stepfun": ProviderSpec(
        id="stepfun", name_zh="阶跃星辰 StepFun", name_en="StepFun",
        env_prefix="HW_AUDIT_STEPFUN", default_base_url="https://api.stepfun.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "baichuan": ProviderSpec(
        id="baichuan", name_zh="百川智能 Baichuan", name_en="Baichuan AI",
        env_prefix="HW_AUDIT_BAICHUAN", default_base_url="https://api.baichuan-ai.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "hunyuan": ProviderSpec(
        id="hunyuan", name_zh="腾讯混元", name_en="Tencent Hunyuan",
        env_prefix="HW_AUDIT_HUNYUAN", default_base_url="https://api.hunyuan.cloud.tencent.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "ernie": ProviderSpec(
        id="ernie", name_zh="百度文心一言", name_en="Baidu ERNIE",
        env_prefix="HW_AUDIT_ERNIE", default_base_url="https://qianfan.baidubce.com/v2",
        default_structured="json_object", strict_schema=False,
    ),
    "spark": ProviderSpec(
        id="spark", name_zh="讯飞星火", name_en="iFlytek Spark",
        env_prefix="HW_AUDIT_SPARK", default_base_url="https://spark-api-open.xf-yun.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "yi": ProviderSpec(
        id="yi", name_zh="零一万物 Yi", name_en="01.AI Yi",
        env_prefix="HW_AUDIT_YI", default_base_url="https://api.lingyiwanwu.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "ollama": ProviderSpec(
        id="ollama", name_zh="Ollama 本地模型", name_en="Ollama (local)",
        env_prefix="HW_AUDIT_OLLAMA", default_base_url="http://127.0.0.1:11434/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "together": ProviderSpec(
        id="together", name_zh="Together AI", name_en="Together AI (compatibility API)",
        env_prefix="HW_AUDIT_TOGETHER", default_base_url="https://api.together.xyz/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "fireworks": ProviderSpec(
        id="fireworks", name_zh="Fireworks AI", name_en="Fireworks AI",
        env_prefix="HW_AUDIT_FIREWORKS", default_base_url="https://api.fireworks.ai/inference/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "groq": ProviderSpec(
        id="groq", name_zh="Groq", name_en="Groq",
        env_prefix="HW_AUDIT_GROQ", default_base_url="https://api.groq.com/openai/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "cerebras": ProviderSpec(
        id="cerebras", name_zh="Cerebras", name_en="Cerebras",
        env_prefix="HW_AUDIT_CEREBRAS", default_base_url="https://api.cerebras.ai/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "sambanova": ProviderSpec(
        id="sambanova", name_zh="SambaNova", name_en="SambaNova",
        env_prefix="HW_AUDIT_SAMBANOVA", default_base_url="https://api.sambanova.ai/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "nebius": ProviderSpec(
        id="nebius", name_zh="Nebius", name_en="Nebius",
        env_prefix="HW_AUDIT_NEBIUS", default_base_url="https://api.studio.nebius.com/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "novita": ProviderSpec(
        id="novita", name_zh="Novita AI", name_en="Novita AI",
        env_prefix="HW_AUDIT_NOVITA", default_base_url="https://api.novita.ai/v3/openai",
        default_structured="json_object", strict_schema=False,
    ),
    "hyperbolic": ProviderSpec(
        id="hyperbolic", name_zh="Hyperbolic", name_en="Hyperbolic",
        env_prefix="HW_AUDIT_HYPERBOLIC", default_base_url="https://api.hyperbolic.xyz/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "siliconflow": ProviderSpec(
        id="siliconflow", name_zh="SiliconFlow", name_en="SiliconFlow",
        env_prefix="HW_AUDIT_SILICONFLOW", default_base_url="https://api.siliconflow.cn/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "huggingface": ProviderSpec(
        id="huggingface", name_zh="Hugging Face", name_en="Hugging Face (router)",
        env_prefix="HW_AUDIT_HUGGINGFACE", default_base_url="https://router.huggingface.co/v1",
        default_structured="json_object", strict_schema=False,
    ),
    "github-models": ProviderSpec(
        id="github-models", name_zh="GitHub Models", name_en="GitHub Models",
        env_prefix="HW_AUDIT_GITHUB_MODELS", default_base_url="https://models.inference.ai.azure.com",
        default_structured="json_object", strict_schema=False,
    ),
    "custom": ProviderSpec(
        id="custom", name_zh="自定义 OpenAI 兼容模型", name_en="Custom OpenAI-compatible",
        env_prefix="HW_AUDIT_CUSTOM", default_base_url="http://127.0.0.1:8000/v1",
        default_structured="json_object", strict_schema=False,
    ),
}


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    configured: bool
    reason: str
    base_url: str
    model: str | None
    structured_mode: str
    timeout_seconds: float
    api_key: str = field(default="", repr=False)


def provider_config(spec_id: str, env: Mapping[str, str] | None = None) -> ProviderConfig:
    spec = _spec(spec_id)
    source = os.environ if env is None else env

    api_key = _read(source, spec.env_prefix, "API_KEY")
    model = _read(source, spec.env_prefix, "MODEL")
    base_url = _read(source, spec.env_prefix, "BASE_URL") or spec.default_base_url

    mode = _read(source, spec.env_prefix, "STRUCTURED_MODE").lower()
    if mode not in STRUCTURED_MODES:
        mode = spec.default_structured
    if mode == "json_schema" and not spec.strict_schema:
        mode = "json_object"

    if not api_key:
        reason = "key_missing"
    elif not model:
        reason = "model_missing"
    else:
        reason = "ok"

    return ProviderConfig(
        id=spec.id,
        configured=reason == "ok",
        reason=reason,
        base_url=base_url,
        model=model or None,
        structured_mode=mode,
        timeout_seconds=_parse_timeout(_read(source, spec.env_prefix, "TIMEOUT_SECONDS")),
        api_key=api_key,
    )


def provider_status(env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    source = os.environ if env is None else env
    configs = [provider_config(spec_id, source) for spec_id in PROVIDERS]
    secrets = [cfg.api_key for cfg in configs if cfg.api_key]
    rows: list[dict[str, Any]] = []
    for cfg in configs:
        spec = PROVIDERS[cfg.id]
        rows.append(
            {
                "id": cfg.id,
                "name": {"zh": spec.name_zh, "en": spec.name_en},
                "configured": cfg.configured,
                "reason": cfg.reason,
                "model": _scrub(cfg.model, secrets),
                "structured": cfg.structured_mode,
                "baseUrl": _scrub(cfg.base_url, secrets),
            }
        )
    return rows


def _spec(spec_id: str) -> ProviderSpec:
    key = str(spec_id).strip().lower()
    try:
        return PROVIDERS[key]
    except KeyError:
        raise ValueError(f"unknown provider id: {spec_id!r}") from None


def _read(source: Mapping[str, str], prefix: str, suffix: str) -> str:
    value = source.get(f"{prefix}_{suffix}")
    return value.strip() if isinstance(value, str) else ""


def _parse_timeout(raw: str) -> float:
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    if not math.isfinite(value):
        return DEFAULT_TIMEOUT_SECONDS
    return min(max(value, MIN_TIMEOUT_SECONDS), MAX_TIMEOUT_SECONDS)


def _scrub(text: str | None, secrets: Iterable[str]) -> str | None:
    if text is None:
        return None
    for secret in secrets:
        text = text.replace(secret, "***")
    return text
