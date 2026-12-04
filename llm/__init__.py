"""Multi-provider LLM layer: provider table, routing, structured output and fallback.

Provider configuration, prompts and schemas import without the OpenAI SDK. The client classes are loaded on
first attribute access, so `import hw_audit.llm.providers` does not load the SDK.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

from .prompts import EXPLAIN_BASE, PLAN_BASE, RANKING_BASE, build_system_prompt
from .providers import PROVIDERS, ProviderConfig, ProviderSpec, provider_config, provider_status
from .schemas import EXPLAIN_SCHEMA, NAMED_SCHEMAS, PLAN_SCHEMA, RANKING_SCHEMA

if TYPE_CHECKING:
    from .client import Attempt, LLMClient, LLMResult, unavailable_payload

_LAZY_NAMES = frozenset({"Attempt", "LLMClient", "LLMResult", "unavailable_payload"})

__all__ = [
    "EXPLAIN_BASE",
    "EXPLAIN_SCHEMA",
    "NAMED_SCHEMAS",
    "PLAN_BASE",
    "PLAN_SCHEMA",
    "PROVIDERS",
    "RANKING_BASE",
    "RANKING_SCHEMA",
    "Attempt",
    "LLMClient",
    "LLMResult",
    "ProviderConfig",
    "ProviderSpec",
    "build_system_prompt",
    "provider_config",
    "provider_status",
    "unavailable_payload",
]


def __getattr__(name: str) -> Any:
    if name in _LAZY_NAMES:
        return getattr(import_module(f"{__name__}.client"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
