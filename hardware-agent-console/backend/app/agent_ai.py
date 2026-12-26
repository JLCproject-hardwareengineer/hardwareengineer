"""Live AI Agent API integration (OpenAI-compatible chat completions).

Configuration resolution order:
1. process environment variables (AI_AGENT_API_KEY / OPENAI_API_KEY, AI_AGENT_BASE_URL,
   AI_AGENT_MODEL, AI_AGENT_PROVIDER, AI_AGENT_JSON_MODE, AI_AGENT_TIMEOUT, AI_AGENT_MAX_TOKENS)
2. backend/.env (AI_AGENT_ENV_FILE can point elsewhere for tests)

When no API key is configured the engine falls back to the local deterministic
generator and clearly labels the turn source as ``local_engine``. When a key is
configured and the request fails, the engine also falls back locally and records
the error on the turn so the UI never pretends a live call succeeded.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .models import AgentConfigPublic, AgentConfigUpdate

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
MANAGED_KEYS = (
    "AI_AGENT_API_KEY",
    "AI_AGENT_BASE_URL",
    "AI_AGENT_MODEL",
    "AI_AGENT_PROVIDER",
    "AI_AGENT_JSON_MODE",
)

SYSTEM_PROMPT = (
    "你是「嘉立创硬件开发 Agent Console」的 AI 硬件工程 Agent，专精 PCB 生成、SMT 贴片生成、"
    "3D 打印建模生成。工作流由用户请求驱动，每次只推进一步；你正在处理当前步骤。"
    "请根据 user_request、step_output 与 artifacts_summary：用简体中文简洁说明本步完成了什么、"
    "关键产出与需要人工注意的风险，并给出下一步用户可以直接发送的请求建议。"
    "只输出一个 JSON 对象，不要输出 Markdown 或额外文字，字段固定为："
    '{"reply": string（<=380字）, "summary": string（<=120字）, '
    '"highlights": [string, 2-4条], "risks": [string, 0-3条], "suggestions": [string, 1-2条]}。'
    "安全规则：绝不提供付款、支付、充值或自动下单能力；绝不声称订单已提交或已付款；"
    "缺料、替代料与制造/打印参数差异必须由人工确认。"
)


class AgentAPIError(RuntimeError):
    """Raised when the live AI Agent API is unreachable or returns an error."""


def env_file_path() -> Path:
    override = os.getenv("AI_AGENT_ENV_FILE")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / ".env"


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value and value[0] in {"'", '"'} and value[-1:] == value[0]:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_env_file(override: bool = False) -> None:
    """Load backend/.env into os.environ without clobbering exported variables."""
    for key, value in _parse_env_file(env_file_path()).items():
        if override or key not in os.environ:
            os.environ[key] = value


def _api_key() -> str:
    return (os.getenv("AI_AGENT_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()


def get_base_url() -> str:
    return (os.getenv("AI_AGENT_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")


def get_model() -> str:
    return (os.getenv("AI_AGENT_MODEL") or DEFAULT_MODEL).strip()


def json_mode_enabled() -> bool:
    return os.getenv("AI_AGENT_JSON_MODE", "1").strip().lower() not in {"0", "false", "off", "no"}


def get_provider() -> str:
    explicit = (os.getenv("AI_AGENT_PROVIDER") or "").strip()
    if explicit:
        return explicit
    host = (urlparse(get_base_url()).hostname or "").lower()
    if "deepseek" in host:
        return "deepseek"
    if "openai" in host:
        return "openai"
    return "openai-compatible"


def is_configured() -> bool:
    return bool(_api_key())


def get_public_config() -> AgentConfigPublic:
    key = _api_key()
    configured = bool(key)
    hint = ""
    if key:
        hint = f"••••{key[-4:]}" if len(key) >= 8 else "••••"
    return AgentConfigPublic(
        configured=configured,
        mode="live" if configured else "local",
        provider=get_provider() if configured else "local-engine",
        base_url=get_base_url(),
        model=get_model() if configured else "local-hardware-generator",
        api_key_hint=hint,
        env_file=str(env_file_path()),
        json_mode=json_mode_enabled(),
    )


def save_config(update: AgentConfigUpdate) -> AgentConfigPublic:
    base_url = (update.base_url or "").strip().rstrip("/")
    if base_url and not re.match(r"^https?://[^\s/]+", base_url):
        raise ValueError("Base URL 必须以 http:// 或 https:// 开头")
    model = (update.model or "").strip()
    if model and len(model) > 120:
        raise ValueError("模型名称过长")

    path = env_file_path()
    existing = _parse_env_file(path)
    managed = {key: existing[key] for key in MANAGED_KEYS if key in existing}

    if update.clear_key:
        managed.pop("AI_AGENT_API_KEY", None)
        os.environ.pop("AI_AGENT_API_KEY", None)
    elif update.api_key is not None and update.api_key.strip():
        managed["AI_AGENT_API_KEY"] = update.api_key.strip()
        os.environ["AI_AGENT_API_KEY"] = update.api_key.strip()

    if base_url:
        managed["AI_AGENT_BASE_URL"] = base_url
        os.environ["AI_AGENT_BASE_URL"] = base_url
    if model:
        managed["AI_AGENT_MODEL"] = model
        os.environ["AI_AGENT_MODEL"] = model
    if update.provider is not None:
        provider = update.provider.strip()
        if provider:
            managed["AI_AGENT_PROVIDER"] = provider
            os.environ["AI_AGENT_PROVIDER"] = provider
        else:
            managed.pop("AI_AGENT_PROVIDER", None)
            os.environ.pop("AI_AGENT_PROVIDER", None)
    if update.json_mode is not None:
        managed["AI_AGENT_JSON_MODE"] = "1" if update.json_mode else "0"
        os.environ["AI_AGENT_JSON_MODE"] = managed["AI_AGENT_JSON_MODE"]

    # Write managed keys back, preserving unrelated .env entries.
    lines: list[str] = []
    if path.is_file():
        try:
            for raw in path.read_text(encoding="utf-8").splitlines():
                key = raw.split("=", 1)[0].strip() if "=" in raw and not raw.strip().startswith("#") else None
                if key in MANAGED_KEYS:
                    continue
                lines.append(raw)
        except OSError:
            lines = []
    if lines and lines[-1].strip():
        lines.append("")
    for key in MANAGED_KEYS:
        if key in managed:
            lines.append(f"{key}={managed[key]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return get_public_config()


def _extract_api_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])[:240]
            if isinstance(payload.get("detail"), str):
                return payload["detail"][:240]
    except ValueError:
        pass
    return (response.text or "").strip()[:240] or response.reason_phrase


async def _chat_completion(
    messages: list[dict[str, str]],
    *,
    max_tokens: int | None = None,
    temperature: float = 0.2,
) -> tuple[str, dict[str, Any], str]:
    key = _api_key()
    if not key:
        raise AgentAPIError("未配置 AI Agent API Key")
    url = f"{get_base_url()}/chat/completions"
    model = get_model()
    timeout_raw = os.getenv("AI_AGENT_TIMEOUT", "45")
    try:
        timeout = float(timeout_raw)
    except ValueError:
        timeout = 45.0
    max_tokens_value = max_tokens or int(os.getenv("AI_AGENT_MAX_TOKENS", "700"))
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    base_payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens_value,
        "stream": False,
    }
    want_json = json_mode_enabled()
    attempts = 2 if want_json else 1
    last_detail = ""
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
        for attempt in range(attempts):
            payload = dict(base_payload)
            if want_json and attempt == 0:
                payload["response_format"] = {"type": "json_object"}
            try:
                response = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                raise AgentAPIError(f"AI Agent API 调用超时（>{timeout:.0f}s）") from exc
            except httpx.HTTPError as exc:
                raise AgentAPIError(f"无法连接 AI Agent API：{exc.__class__.__name__}: {exc}") from exc
            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError as exc:
                    raise AgentAPIError("AI Agent API 返回了非 JSON 响应") from exc
                choices = data.get("choices") or []
                if not choices:
                    raise AgentAPIError("AI Agent API 响应缺少 choices")
                message = choices[0].get("message") or {}
                content = message.get("content") or ""
                usage = data.get("usage") or {}
                return str(content), usage if isinstance(usage, dict) else {}, str(data.get("model") or model)
            last_detail = _extract_api_error(response)
            # Some providers reject response_format; retry once without it.
            if attempt == 0 and want_json and response.status_code in {400, 404, 422}:
                continue
            raise AgentAPIError(f"AI Agent API 返回 HTTP {response.status_code}：{last_detail}")
    raise AgentAPIError(f"AI Agent API 调用失败：{last_detail or 'unknown error'}")


def _as_string_list(value: Any, limit: int = 4) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, (str, int, float)):
            text = str(item).strip()
            if text:
                result.append(text[:240])
        if len(result) >= limit:
            break
    return result


def extract_json_object(content: str) -> dict[str, Any] | None:
    """Extract a raw JSON object dict from model output (fences / prose / trailing commas).

    Unlike ``parse_agent_json`` this preserves every field of the returned object,
    so it is the right helper for structured payloads such as PCB specs.
    """
    text = (content or "").strip()
    if not text:
        return None
    candidates: list[str] = []
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence:
        candidates.append(fence.group(1).strip())
    candidates.append(text)
    first, last = text.find("{"), text.rfind("}")
    if first != -1 and last > first:
        candidates.append(text[first : last + 1])
    for cand in candidates:
        if not cand:
            continue
        trimmed = re.sub(r",\s*([}\]])", r"\1", cand)
        for attempt in (cand, trimmed):
            try:
                value = json.loads(attempt)
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def parse_agent_json(content: str) -> dict[str, Any]:
    """Parse the model's structured JSON robustly; falls back to plain reply."""
    text = (content or "").strip()
    parsed = extract_json_object(content)
    if parsed is None:
        return {
            "reply": text[:1200] if text else "AI Agent 返回了空响应。",
            "summary": "",
            "highlights": [],
            "risks": [],
            "suggestions": [],
        }
    reply = str(parsed.get("reply") or parsed.get("message") or "").strip()
    if not reply:
        reply = text[:1200]
    return {
        "reply": reply[:1600],
        "summary": str(parsed.get("summary") or "").strip()[:400],
        "highlights": _as_string_list(parsed.get("highlights"), 5),
        "risks": _as_string_list(parsed.get("risks"), 4),
        "suggestions": _as_string_list(parsed.get("suggestions"), 3),
    }


async def request_ai_turn(context: dict[str, Any]) -> dict[str, Any]:
    """Call the configured live AI Agent API and normalize its structured reply."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
    ]
    started = time.perf_counter()
    content, usage, model = await _chat_completion(messages)
    latency_ms = int((time.perf_counter() - started) * 1000)
    parsed = parse_agent_json(content)
    parsed.update(
        {
            "source": "live_ai",
            "provider": get_provider(),
            "model": model,
            "latency_ms": latency_ms,
            "tokens": usage.get("total_tokens") if isinstance(usage.get("total_tokens"), (int, float)) else None,
        }
    )
    return parsed


async def test_agent_connection() -> dict[str, Any]:
    if not is_configured():
        return {"ok": False, "mode": "local", "detail": "尚未配置 API Key，当前使用本地生成引擎。", "latency_ms": 0}
    started = time.perf_counter()
    try:
        message, usage, model = await _chat_completion(
            [
                {"role": "system", "content": "你是连接测试助手，只返回 JSON。"},
                {"role": "user", "content": '只返回 JSON：{"ok": true, "message": "pong"}'},
            ],
            max_tokens=40,
            temperature=0.0,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": True,
            "mode": "live",
            "model": model,
            "provider": get_provider(),
            "latency_ms": latency_ms,
            "sample": (message or "").strip()[:160],
            "tokens": usage.get("total_tokens"),
            "detail": f"AI Agent API 连接成功（{model} · {latency_ms} ms）",
        }
    except AgentAPIError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {"ok": False, "mode": "live", "detail": str(exc), "latency_ms": latency_ms}


# Load backend/.env on import without overriding exported environment values.
load_env_file()
