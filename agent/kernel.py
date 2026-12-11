"""A small, guarded agent kernel.

The kernel does not execute arbitrary model output. It validates a strict JSON plan, allows only registered tools,
runs read-only tools automatically, and turns every write tool into a pending approval. When no LLM is configured (or
the plan is invalid), it falls back to the deterministic bilingual router, so the assistant keeps working offline.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator

from ..i18n import localize, normalize_lang, tr
from ..llm.prompts import AGENT_BASE, build_system_prompt
from ..llm.schemas import AGENT_SCHEMA
from ..tools import READ, ToolContext, find_tool, registry, run_tool
from .router import chat as router_chat


@dataclass
class KernelResult:
    reply: dict[str, str]
    steps: list[dict[str, Any]] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    llm: str = "offline"
    provider: str | None = None
    offline: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"reply": self.reply, "steps": self.steps, "pending": self.pending,
                "citations": self.citations, "llm": self.llm, "provider": self.provider,
                "offline": self.offline}


class AgentKernel:
    def __init__(self, ctx: ToolContext, *, max_steps: int = 6) -> None:
        self.ctx = ctx
        self.max_steps = max(0, max_steps)  # 0 = unlimited

    def run(self, message: str, *, history: list[dict[str, str]] | None = None, lang: str = "en",
            report: dict[str, Any] | None = None) -> dict[str, Any]:
        code = normalize_lang(lang)
        if self.ctx.llm is None:
            return router_chat(message, self.ctx, history=history, lang=code, report=report)
        try:
            configured = list(self.ctx.llm.configured_providers())
        except Exception:  # noqa: BLE001 - status only
            configured = []
        if not configured:
            return router_chat(message, self.ctx, history=history, lang=code, report=report)
        plan = self._plan(message, history or [], code)
        if plan is None:
            fallback = router_chat(message, self.ctx, history=history, lang=code, report=report)
            fallback["llm"] = "unavailable"
            return fallback
        steps: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        for step in plan.get("steps") or []:
            name = str(step.get("tool") or "")
            args = step.get("args") if isinstance(step.get("args"), dict) else {}
            tool = find_tool(name)
            if tool is None:
                steps.append({"tool": name, "args": args, "status": "unknown_tool",
                              "summary": tr("agent.unknown_tool", tool=name)})
                continue
            errors = sorted(Draft202012Validator(tool.parameters).iter_errors(args),
                            key=lambda error: list(error.absolute_path))
            if errors:
                steps.append({"tool": name, "args": args, "status": "invalid_args",
                              "summary": errors[0].message[:240]})
                continue
            if tool.risk != READ:
                pending.append({"tool": name, "args": args, "reason": step.get("why") or "",
                                "status": "pending_confirmation",
                                "message": tr("tools.confirmation_required")})
                continue
            result = run_tool(name, args, self.ctx)
            summary = result.get("message") or result.get("status")
            steps.append({"tool": name, "args": args, "status": result.get("status"),
                          "summary": summary, "result": result.get("result")})
            citations.extend(_citations(name, result))
            if self.max_steps and len(steps) >= self.max_steps:
                break
        reply = plan.get("reply") if isinstance(plan.get("reply"), dict) else None
        if not reply or not reply.get("zh") or not reply.get("en"):
            reply = self._reply(steps, code)
        return {
            "reply": {"zh": str(reply.get("zh") or ""), "en": str(reply.get("en") or "")},
            "steps": steps,
            "pending": pending,
            "citations": citations,
            "llm": "ok",
            "provider": self._provider(),
            "offline": False,
        }

    def _provider(self) -> str | None:
        try:
            providers = list(self.ctx.llm.configured_providers())
        except Exception:  # noqa: BLE001
            return None
        return providers[0] if providers else None

    def _plan(self, message: str, history: list[dict[str, str]], lang: str) -> dict[str, Any] | None:
        catalog = []
        for tool in registry():
            if tool.name == "eda.run_code":
                continue  # never advertise raw code execution to the planner
            catalog.append({"name": tool.name, "risk": tool.risk,
                            "description": localize(tool.description, lang),
                            "parameters": tool.parameters})
        user = {
            "request": message,
            "history": history[-200:],
            "tools": catalog,
            "context": {"workspace": str(self.ctx.workspace), "project": self.ctx.project,
                        "bom": self.ctx.bom, "source": self.ctx.source},
        }
        result = self.ctx.llm.complete_json(
            "agent_step", system=build_system_prompt(AGENT_BASE, AGENT_SCHEMA, lang),
            user=json.dumps(user, ensure_ascii=False)[:2000000], schema=AGENT_SCHEMA, lang=lang,
            total_budget_seconds=3600.0)
        if result.status != "ok" or not isinstance(result.data, dict):
            return None
        return result.data

    def _reply(self, steps: list[dict[str, Any]], lang: str) -> dict[str, str]:
        if not steps:
            return {"zh": "没有可执行步骤。请补充目标工程或问题。",
                    "en": "No executable step was produced. Add a project context or a specific question."}
        parts_zh, parts_en = [], []
        for step in steps:
            summary = step.get("summary") or step.get("status")
            if isinstance(summary, dict):
                parts_zh.append(localize(summary, "zh"))
                parts_en.append(localize(summary, "en"))
            else:
                parts_zh.append(str(summary))
                parts_en.append(str(summary))
        return {"zh": "；".join(parts_zh), "en": "; ".join(parts_en)}


def _citations(tool: str, result: dict[str, Any]) -> list[dict[str, Any]]:
    data = result.get("result")
    if not isinstance(data, dict):
        return []
    if tool == "knowledge.search":
        return list(data.get("knowledge") or [])[:4]
    if tool in ("design.plan", "troubleshoot.run"):
        if isinstance(data.get("citations"), list):
            return list(data["citations"])[:4]
        items = []
        for finding in data.get("findings") or []:
            items.extend(finding.get("citations") or [])
        return items[:4]
    return []
