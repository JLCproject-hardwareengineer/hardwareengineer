"""Routing, fallback and schema-checked JSON completion over OpenAI-compatible providers.

Provider failures never escape as exceptions: each one becomes an Attempt record, and when nothing succeeds
the result is an LLMResult with status "unavailable". ValueError is reserved for programmer errors.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx
import openai
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match

from .prompts import build_system_prompt
from .providers import PROVIDERS, ProviderConfig, provider_config, provider_status
from .schemas import NAMED_SCHEMAS

DEFAULT_ROUTES: dict[str, tuple[str, ...]] = {
    "explain": ("kimi", "qwen", "deepseek", "glm", "doubao", "minimax", "mimo"),
    "plan_generation": ("deepseek", "qwen", "kimi", "glm", "doubao", "minimax", "mimo"),
    "repair_ranking": ("glm", "doubao", "deepseek", "qwen", "kimi", "minimax", "mimo"),
    "agent_step": ("deepseek", "qwen", "kimi", "glm", "doubao", "minimax", "mimo"),
}

_ROUTE_ENV_PREFIX = "HW_AUDIT_LLM_ROUTE_"
_RETRYABLE_CODES = frozenset({"timeout", "rate_limited", "server_error", "connection_error"})
_RETRY_DELAY_SECONDS = 0.5
_MIN_ATTEMPT_SECONDS = 1.0
_TEMPERATURE = 0.2
_MAX_MESSAGE_CHARS = 200
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_KEY_LIKE_RE = re.compile(r"sk-[A-Za-z0-9_\-]{12,}")
_NEWLINE_RE = re.compile(r"\s*[\r\n]+\s*")


@dataclass
class Attempt:
    provider: str
    ok: bool
    error_code: str | None
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "ok": self.ok,
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass
class LLMResult:
    status: str
    provider: str | None
    data: dict[str, Any] | None
    attempts: list[Attempt]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "provider": self.provider,
            "data": self.data,
            "attempts": [attempt.to_dict() for attempt in self.attempts],
        }


def unavailable_payload(attempts: Iterable[Attempt] | None = None) -> dict[str, Any]:
    return LLMResult(status="unavailable", provider=None, data=None, attempts=list(attempts or [])).to_dict()


class LLMClient:
    def __init__(
        self,
        env: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._env: Mapping[str, str] = os.environ if env is None else env
        self._http_client = http_client
        self._sleep = time.sleep if sleep is None else sleep
        self._clock = time.monotonic if clock is None else clock

    def providers_status(self) -> list[dict[str, Any]]:
        return provider_status(self._env)

    def configured_providers(self) -> list[str]:
        return [pid for pid in PROVIDERS if provider_config(pid, self._env).configured]

    def status_summary(self) -> dict[str, Any]:
        return {"configured": bool(self.configured_providers()), "providers": self.providers_status()}

    def route(self, task_type: str, preferred_provider: str | None = None) -> list[str]:
        chain = self._chain(task_type)
        preferred = _normalize_id(preferred_provider)
        candidates = chain
        if preferred is not None and preferred in PROVIDERS:
            candidates = [preferred, *chain]
        ordered: list[str] = []
        for pid in candidates:
            if pid not in ordered and provider_config(pid, self._env).configured:
                ordered.append(pid)
        return ordered

    def complete_json(
        self,
        task_type: str,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        preferred_provider: str | None = None,
        total_budget_seconds: float = 45.0,
        lang: str = "",
    ) -> LLMResult:
        self._chain(task_type)
        validator = _schema_validator(schema)
        budget = _positive_budget(total_budget_seconds)
        order = self.route(task_type, preferred_provider)
        kind = _schema_kind(schema, task_type)
        messages = [
            {"role": "system", "content": build_system_prompt(system, schema, lang)},
            {"role": "user", "content": user},
        ]
        secrets = self._api_keys()
        started = self._clock()
        attempts: list[Attempt] = []

        for index, provider_id in enumerate(order):
            if budget - (self._clock() - started) < _MIN_ATTEMPT_SECONDS:
                message = f"total budget of {budget:g}s exhausted before this provider was tried"
                attempts.extend(Attempt(pid, False, "budget_exhausted", message) for pid in order[index:])
                break

            cfg = provider_config(provider_id, self._env)
            response_format = _response_format(cfg, kind, schema)
            retried = False
            while True:
                remaining = budget - (self._clock() - started)
                attempt, data = self._send(
                    cfg,
                    messages,
                    response_format,
                    min(cfg.timeout_seconds, remaining),
                    validator,
                    secrets,
                )
                attempts.append(attempt)
                if attempt.ok:
                    return LLMResult(status="ok", provider=provider_id, data=data, attempts=attempts)
                if retried or attempt.error_code not in _RETRYABLE_CODES:
                    break
                retried = True
                if budget - (self._clock() - started) - _RETRY_DELAY_SECONDS < _MIN_ATTEMPT_SECONDS:
                    break
                self._sleep(_RETRY_DELAY_SECONDS)

        return LLMResult(status="unavailable", provider=None, data=None, attempts=attempts)

    def _chain(self, task_type: str) -> list[str]:
        if not isinstance(task_type, str) or task_type not in DEFAULT_ROUTES:
            raise ValueError(f"unknown task_type: {task_type!r}")
        override = self._env.get(f"{_ROUTE_ENV_PREFIX}{task_type.upper()}") or ""
        chain: list[str] = []
        for part in override.split(","):
            pid = part.strip().lower()
            if pid in PROVIDERS and pid not in chain:
                chain.append(pid)
        return chain or list(DEFAULT_ROUTES[task_type])

    def _api_keys(self) -> list[str]:
        keys = [provider_config(pid, self._env).api_key for pid in PROVIDERS]
        return [key for key in keys if key]

    def _send(
        self,
        cfg: ProviderConfig,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
        timeout: float,
        validator: Draft202012Validator,
        secrets: Sequence[str],
    ) -> tuple[Attempt, dict[str, Any] | None]:
        sdk: openai.OpenAI | None = None
        try:
            options: dict[str, Any] = {
                "api_key": cfg.api_key,
                "base_url": cfg.base_url,
                "timeout": timeout,
                "max_retries": 0,
            }
            if self._http_client is not None:
                options["http_client"] = self._http_client
            sdk = openai.OpenAI(**options)
            response = sdk.chat.completions.create(
                model=cfg.model or "",
                messages=messages,
                temperature=_TEMPERATURE,
                response_format=response_format,
            )
        except Exception as exc:
            return _failure(cfg.id, _classify(exc), _error_text(exc), secrets), None
        finally:
            if sdk is not None and self._http_client is None:
                sdk.close()
        return _evaluate(cfg.id, response, validator, secrets)


def _normalize_id(value: str | None) -> str | None:
    return None if value is None else str(value).strip().lower()


def _positive_budget(value: float) -> float:
    budget = float(value)
    if not math.isfinite(budget) or budget <= 0:
        raise ValueError("total_budget_seconds must be a positive finite number")
    return budget


def _schema_validator(schema: Mapping[str, Any]) -> Draft202012Validator:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"invalid JSON schema: {exc.message}") from exc
    return Draft202012Validator(schema)


def _schema_kind(schema: Mapping[str, Any], task_type: str) -> str:
    for kind, named in NAMED_SCHEMAS.items():
        if named == schema:
            return kind
    return task_type


def _response_format(cfg: ProviderConfig, kind: str, schema: Mapping[str, Any]) -> dict[str, Any]:
    if cfg.structured_mode == "json_schema" and PROVIDERS[cfg.id].strict_schema:
        return {
            "type": "json_schema",
            "json_schema": {"name": f"hw_audit_{kind}", "schema": dict(schema), "strict": True},
        }
    return {"type": "json_object"}


def _evaluate(
    provider_id: str,
    response: Any,
    validator: Draft202012Validator,
    secrets: Sequence[str],
) -> tuple[Attempt, dict[str, Any] | None]:
    def fail(code: str, detail: str) -> tuple[Attempt, None]:
        return _failure(provider_id, code, detail, secrets), None

    if isinstance(response, str):
        if not response.strip():
            return fail("empty_response", "response body is empty")
        return fail("invalid_json", "response body is not a chat completion")
    choices = getattr(response, "choices", None)
    if not isinstance(choices, (list, tuple)):
        return fail("invalid_json", "response is not a chat completion")
    if not choices:
        return fail("empty_response", "response has no choices")
    content = getattr(getattr(choices[0], "message", None), "content", None)
    if content is None or (isinstance(content, str) and not content.strip()):
        return fail("empty_response", "message content is empty")
    if not isinstance(content, str):
        return fail("invalid_json", "message content is not text")
    try:
        data = json.loads(content)
    except (ValueError, RecursionError) as exc:
        return fail("invalid_json", f"content is not valid JSON: {exc}")
    if not isinstance(data, dict):
        return fail("not_object", f"top-level JSON value is {type(data).__name__}, expected an object")
    error = best_match(validator.iter_errors(data))
    if error is not None:
        path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        return fail("schema_mismatch", f"{path}: {error.message}")
    return Attempt(provider_id, True, None, "ok"), data


def _classify(exc: BaseException) -> str:
    if isinstance(exc, (openai.APITimeoutError, httpx.TimeoutException, TimeoutError)):
        return "timeout"
    if isinstance(exc, openai.APIStatusError):
        return _classify_status(getattr(exc, "status_code", None))
    if isinstance(exc, (openai.APIConnectionError, httpx.TransportError, ConnectionError)):
        return "connection_error"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_json"
    return "unexpected_error"


def _classify_status(status: object) -> str:
    if status in (401, 403):
        return "auth_failed"
    if status == 429:
        return "rate_limited"
    if status == 400:
        return "bad_request"
    if isinstance(status, int) and 500 <= status <= 599:
        return "server_error"
    return "unexpected_error"


def _error_text(exc: BaseException) -> str:
    try:
        detail = str(exc)
    except Exception:
        detail = ""
    name = type(exc).__name__
    return f"{name}: {detail}" if detail else name


def _failure(provider_id: str, code: str, detail: str, secrets: Iterable[str]) -> Attempt:
    return Attempt(provider_id, False, code, _redact(detail, secrets))


def _redact(text: str, secrets: Iterable[str]) -> str:
    out = text
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        out = out.replace(secret, "***")
    out = _BEARER_RE.sub("Bearer ***", out)
    out = _KEY_LIKE_RE.sub("***", out)
    out = _NEWLINE_RE.sub(" ", out).strip()
    if len(out) > _MAX_MESSAGE_CHARS:
        out = out[: _MAX_MESSAGE_CHARS - 3] + "..."
    return out
