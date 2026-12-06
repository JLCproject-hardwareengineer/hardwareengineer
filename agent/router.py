"""Agent router: turns a chat message into read-only tool steps.

Works offline with bilingual keyword intent detection. When an LLM is configured it is only used to *plan* the next
step from a fixed tool list; write actions are always returned as pending approvals, never executed here.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..i18n import localize, normalize_lang, tr
from ..tools import ToolContext, run_tool

_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(k|K|m|M|u|µ|n|p)?\s*(Ω|ohm|V|A|F|H|Hz|W|mm|mil)?", re.IGNORECASE)


def _numbers(text: str) -> list[float]:
    cash: list[float] = []
    for match in _NUMBER.finditer(text):
        value = float(match.group(1))
        prefix = (match.group(2) or "").lower()
        scale = {"k": 1e3, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "n": 1e-9, "p": 1e-12}.get(prefix, 1.0)
        unit = (match.group(3) or "").lower()
        if unit == "mm":
            value *= 1e-3
        elif unit == "mil":
            value *= 25.4e-6
        cash.append(value * scale)
    return cash


def _reply(zh: str, en: str) -> dict[str, str]:
    return {"zh": zh, "en": en}


def _step(tool: str, args: dict[str, Any], result: dict[str, Any], summary_key: str) -> dict[str, Any]:
    return {"tool": tool, "args": args, "status": "done" if result.get("ok") else "error",
            "summary": result.get("message") or tr(summary_key)}


def chat(message: str, ctx: ToolContext, *, history: list[dict[str, str]] | None = None, lang: str = "en",
         report: dict[str, Any] | None = None) -> dict[str, Any]:
    text = message.strip()
    lower = text.lower()
    code = normalize_lang(lang)
    steps: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    reply: dict[str, str]

    if re.search(r"bridge|桥接|网关|gateway|连接|connect", lower):
        result = run_tool("bridge.status", {}, ctx)
        steps.append(_step("bridge.status", {}, result, "agent.step.bridge"))
        hint = result.get("message") or {}
        reply = _reply(
            f"桥接状态：{localize(hint, 'zh')}",
            f"Bridge status: {localize(hint, 'en')}")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if re.search(r"catalog|元件|选型|库存|part search|lcsc|型号", lower):
        args = {"keyword": text}
        result = run_tool("catalog.search", args, ctx)
        steps.append(_step("catalog.search", args, result, "agent.step.catalog"))
        items = (result.get("result") or {}).get("items") or []
        listing = "; ".join(str(item.get("mpn")) for item in items[:5]) or "-"
        reply = _reply(f"找到 {len(items)} 个候选：{listing}。结果可能来自内置参考库或实时元件库，请注意来源标注。",
                       f"Found {len(items)} candidate(s): {listing}. Results may come from the built-in reference set "
                       f"or the live library; check the source label.")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if re.search(r"i2c|上拉|pull.?up", lower):
        nums = _numbers(text)
        vdd = next((n for n in nums if 1.0 <= n <= 5.5), 3.3)
        cap = next((n for n in nums if 1e-12 <= n <= 1e-9), 200e-12)
        args = {"name": "i2c_pullup", "args": {"vdd_v": vdd, "bus_capacitance_f": cap,
                                               "speed": "fast" if "fast" in lower or "快速" in text else "standard"}}
        result = run_tool("calc.run", args, ctx)
        steps.append(_step("calc.run", args, result, "agent.step.calc"))
        reply = _reply(f"I2C 上拉计算：{_digest(result)}", f"I2C pull-up calculation: {_digest(result)}")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if re.search(r"线宽|走线|trace|current|载流|ipc", lower):
        nums = [n for n in _numbers(text) if n >= 0.01]
        current = next((n for n in nums if 0.01 <= n <= 50), 1.0)
        args = {"name": "trace_width_ipc2152", "args": {"current_a": current}}
        result = run_tool("calc.run", args, ctx)
        steps.append(_step("calc.run", args, result, "agent.step.calc"))
        reply = _reply(f"按 IPC-2221/2152 近似计算 {current} A 的走线宽度：{_digest(result)}",
                       f"IPC-2221/2152 approximation for {current} A: {_digest(result)}")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if re.search(r"分压|voltage divider|divider", lower):
        nums = _numbers(text)
        if len(nums) >= 3:
            args = {"name": "voltage_divider", "args": {"vin_v": nums[0], "r_top_ohm": nums[1],
                                                        "r_bottom_ohm": nums[2]}}
            result = run_tool("calc.run", args, ctx)
            steps.append(_step("calc.run", args, result, "agent.step.calc"))
            reply = _reply(f"分压计算：{_digest(result)}", f"Voltage divider: {_digest(result)}")
            return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                    "provider": None, "offline": True}

    if re.search(r"解释|explain|为什么|why|修复|repair", lower):
        findings = (report or {}).get("findings") or []
        if findings:
            first = findings[0]
            result = run_tool("audit.explain", {"finding": first, "lang": code}, ctx)
            steps.append(_step("audit.explain", {"finding": first.get("id")}, result, "agent.step.explain"))
            reply = _reply(
                f"最严重的问题：{localize(first.get('title'), 'zh')}。"
                f"{localize((result.get('result') or {}).get('data', {}).get('summary'), 'zh') or ''}",
                f"Top finding: {localize(first.get('title'), 'en')}. "
                f"{localize((result.get('result') or {}).get('data', {}).get('summary'), 'en') or ''}")
            return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                    "provider": None, "offline": True}
        reply = _reply("先运行一次 crosscheck，我才能基于证据解释问题。",
                       "Run a crosscheck first so I can explain findings from evidence.")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if re.search(r"排查|故障|不工作|troubleshoot|debug|bring.?up|为什么.*(?:不|失败)", lower):
        args = {"project": ctx.project, "bom": ctx.bom, "source": ctx.source, "limit": 12}
        result = run_tool("troubleshoot.run", args, ctx)
        steps.append(_step("troubleshoot.run", args, result, "agent.step.troubleshoot"))
        data = result.get("result") or {}
        summary = data.get("summary") or {}
        findings = data.get("findings") or []
        titles = "; ".join(localize((item.get("finding") or {}).get("title"), "zh") for item in findings[:3]) or "-"
        reply = _reply(
            f"排查完成：{summary.get('errors', 0)} 个错误，{summary.get('warnings', 0)} 个警告。"
            f"优先项：{titles}。引用 {data.get('knowledge', {}).get('citations', 0)} 条知识。",
            f"Troubleshooting complete: {summary.get('errors', 0)} error(s), {summary.get('warnings', 0)} "
            f"warning(s). Top items: {titles}. Cited {data.get('knowledge', {}).get('citations', 0)} source(s).")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True, "citations": _citations_from(data)}

    if re.search(r"生成.*(?:led|灯)|(?:led|灯).*(?:电路|原理图|工程)|make .*led|build .*led", lower):
        result = run_tool("design.led", {"text": text, "out": "projects"}, ctx)
        steps.append(_step("design.led", {"text": text}, result, "agent.step.design"))
        plan = result.get("result") or {}
        project = (plan.get("project") or {}) if isinstance(plan, dict) else {}
        if result.get("ok"):
            reply = _reply(f"已生成 LED 工程：{project.get('project') or '-'}。打开 .eprj3 即可在嘉立创 EDA 中查看。",
                           f"Generated the LED project: {project.get('project') or '-'}. Open the .eprj3 folder "
                           f"in EasyEDA Pro.")
        else:
            reply = _reply("LED 工程需要确认后才会写入（写入工具默认待审批）。",
                           "LED generation is a write tool and is pending confirmation.")
        return {"reply": reply, "steps": steps, "pending": ([] if result.get("ok")
                                                             else [{"tool": "design.led", "args": {"text": text}}]),
                "llm": _llm_mode(ctx), "provider": None, "offline": True}

    if re.search(r"设计|design|做一个|生成.*(?:板|硬件|原理图|方案)|one.?sentence", lower):
        result = run_tool("design.plan", {"text": text}, ctx)
        steps.append(_step("design.plan", {"text": text}, result, "agent.step.design"))
        plan = result.get("result") or {}
        summary = plan.get("summary") or {}
        top = plan.get("bomCandidates") or []
        listing = ", ".join(f"{item.get('designator')}={item.get('mpn') or item.get('lcsc') or '-'}"
                            for item in top[:4]) or "-"
        reply = _reply(
            f"已生成块级方案：{summary.get('blocks', 0)} 个块，{summary.get('bomCandidates', 0)} 个候选，"
            f"{summary.get('unresolved', 0)} 项待补。前几个候选：{listing}。"
            f"这是设计意图，不是完成原理图，请核对数据手册后运行 draw/ERC/DRC。",
            f"Generated a block-level plan: {summary.get('blocks', 0)} block(s), "
            f"{summary.get('bomCandidates', 0)} candidate(s), {summary.get('unresolved', 0)} unresolved. "
            f"Top candidates: {listing}. This is design intent, not a finished schematic; verify datasheets "
            f"before draw/ERC/DRC.")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True, "citations": _citations_from(plan)}

    if re.search(r"知识|资料|手册|原理|knowledge|datasheet|去耦|decoupling|电容选型|布线", lower):
        args = {"query": text, "kind": "all", "limit": 6}
        result = run_tool("knowledge.search", args, ctx)
        steps.append(_step("knowledge.search", args, result, "agent.step.knowledge"))
        data = result.get("result") or {}
        knowledge = data.get("knowledge") or []
        components = data.get("components") or []
        snippets = " | ".join(f"{item.get('title')}/{item.get('heading')}" for item in knowledge[:3]) or "-"
        parts = ", ".join(f"{item.get('lcsc') or '-'} {item.get('mpn') or '-'}" for item in components[:3]) or "-"
        reply = _reply(
            f"找到 {len(knowledge)} 条知识、{len(components)} 个元件候选。知识：{snippets}。元件：{parts}。",
            f"Found {len(knowledge)} knowledge chunk(s) and {len(components)} component candidate(s). "
            f"Knowledge: {snippets}. Components: {parts}.")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True, "citations": knowledge[:4]}

    if re.search(r"审计|检查|audit|scan|crosscheck|一致性|drc", lower):
        args = {"project": ctx.project, "bom": ctx.bom}
        result = run_tool("audit.crosscheck", args, ctx)
        steps.append(_step("audit.crosscheck", args, result, "agent.step.audit"))
        summary = (result.get("result") or {}).get("summary") or {}
        reply = _reply(
            f"审计完成：{summary.get('errors', 0)} 个错误，{summary.get('warnings', 0)} 个警告，"
            f"{summary.get('infos', 0)} 个提示。",
            f"Audit complete: {summary.get('errors', 0)} error(s), {summary.get('warnings', 0)} warning(s), "
            f"{summary.get('infos', 0)} info.")
        return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
                "provider": None, "offline": True}

    if ctx.llm is not None:
        planned = _llm_plan(text, ctx, code)
        if planned is not None:
            return planned

    reply = _reply(
        "我可以做这些事：\n"
        "• 审计：说“检查这个工程”或“crosscheck”\n"
        "• 元件：说“找 10k 0402 电阻”\n"
        "• 计算：说“I2C 上拉 3.3V 200pF”“1A 走线多宽”“5V 10k/10k 分压”\n"
        "• 桥接：说“桥接状态”\n"
        "• 解释：说“解释第一个问题”\n"
        "写操作（修复、拷贝元件、执行 EDA 代码）会先显示确认卡片，不会自动执行。",
        "I can do these things:\n"
        "• Audit: say \"check this project\" or \"crosscheck\"\n"
        "• Parts: say \"find a 10k 0402 resistor\"\n"
        "• Calculations: say \"I2C pull-up 3.3V 200pF\", \"how wide for 1A\", \"5V 10k/10k divider\"\n"
        "• Bridge: say \"bridge status\"\n"
        "• Explain: say \"explain the first finding\"\n"
        "Write actions (repair, copy a device, run EDA code) always appear as approval cards first.")
    return {"reply": reply, "steps": steps, "pending": pending, "llm": _llm_mode(ctx),
            "provider": None, "offline": True}


def _citations_from(data: dict[str, Any]) -> list[dict[str, Any]]:
    if isinstance(data.get("citations"), list):
        return list(data["citations"])[:4]
    items: list[dict[str, Any]] = []
    for finding in data.get("findings") or []:
        if isinstance(finding, dict):
            items.extend(finding.get("citations") or [])
    return items[:4]


def _digest(result: dict[str, Any]) -> str:
    data = result.get("result")
    if isinstance(data, dict) and "result" in data and not any(
            key in data for key in ("resistance_ohm", "vout_v", "width_mm", "r_min_ohm", "r_max_ohm",
                                    "feasible", "hours", "z0_ohm")):
        data = data["result"]
    if not isinstance(data, dict) or not data:
        return str(result.get("message"))
    keys = ("resistance_ohm", "vout_v", "width_mm", "r_min_ohm", "r_max_ohm", "feasible", "hours", "z0_ohm")
    parts = [f"{key}={data[key]}" for key in keys if key in data]
    return ", ".join(parts) or json.dumps(data, ensure_ascii=False)[:300]


def _llm_mode(ctx: ToolContext) -> str:
    if ctx.llm is None:
        return "offline"
    return "ok" if ctx.llm.configured_providers() else "unavailable"


def _llm_plan(text: str, ctx: ToolContext, lang: str) -> dict[str, Any] | None:
    """Use the LLM only to choose among existing read-only tools. Returns None when unusable."""
    from ..llm.prompts import PLAN_BASE, build_system_prompt
    from ..llm.schemas import PLAN_SCHEMA

    catalog = [{"name": tool.name, "risk": tool.risk, "description": localize(tool.description, "en")}
               for tool in __import__("hw_audit.tools", fromlist=["registry"]).registry()]
    result = ctx.llm.complete_json(
        "agent_step", system=build_system_prompt(PLAN_BASE, PLAN_SCHEMA, lang),
        user=json.dumps({"request": text, "tools": catalog}, ensure_ascii=False), schema=PLAN_SCHEMA)
    if result.status != "ok" or not result.data:
        return None
    operations = result.data.get("operations") or []
    steps: list[dict[str, Any]] = []
    for op in operations[:4]:
        if op.get("op") != "note":
            continue
        steps.append({"tool": "note", "args": {}, "status": "done", "summary": str(op.get("args", {}) or "")[:300]})
    notes = result.data.get("notes") or []
    reply = _reply("（LLM 规划）" + "；".join(notes[:4] or ["没有生成可执行步骤。"]),
                   "(LLM plan) " + "; ".join(notes[:4] or ["No executable step was produced."]))
    return {"reply": reply, "steps": steps, "pending": [], "llm": "ok", "provider": result.provider, "offline": False}
