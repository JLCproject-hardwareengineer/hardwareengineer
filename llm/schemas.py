"""JSON Schemas (draft 2020-12) for structured LLM outputs.

Validated locally with jsonschema.Draft202012Validator. The "$schema" keyword is omitted so the same dicts
can be sent unchanged in json_schema mode to vendors that accept only the core keyword subset.
"""

from __future__ import annotations

from typing import Any

PLAN_OPERATIONS = ("place_component", "place_wire", "set_net_label", "set_pad_net", "note")

EXPLAIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "likely_causes": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        "checks": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
    },
    "required": ["summary", "likely_causes", "checks", "confidence"],
    "additionalProperties": False,
}

PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "operations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "op": {"type": "string", "enum": list(PLAN_OPERATIONS)},
                    "args": {"type": "object"},
                },
                "required": ["op", "args"],
                "additionalProperties": False,
            },
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["operations"],
    "additionalProperties": False,
}

RANKING_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ranking": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "option_id": {"type": "string"},
                    "score": {"type": "number", "minimum": 0, "maximum": 100},
                    "rationale": {"type": "string"},
                },
                "required": ["option_id", "score", "rationale"],
                "additionalProperties": False,
            },
        },
        "recommended": {"type": "string"},
    },
    "required": ["ranking"],
    "additionalProperties": False,
}

AGENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {
            "type": "object",
            "properties": {"zh": {"type": "string"}, "en": {"type": "string"}},
            "required": ["zh", "en"],
            "additionalProperties": False,
        },
        "steps": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {"tool": {"type": "string"}, "args": {"type": "object"},
                               "why": {"type": "string"}},
                "required": ["tool", "args"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["steps"],
    "additionalProperties": False,
}

NAMED_SCHEMAS: dict[str, dict[str, Any]] = {
    "explain": EXPLAIN_SCHEMA,
    "plan": PLAN_SCHEMA,
    "ranking": RANKING_SCHEMA,
    "agent": AGENT_SCHEMA,
}
