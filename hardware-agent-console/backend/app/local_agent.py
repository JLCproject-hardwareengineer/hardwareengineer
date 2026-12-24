"""Local deterministic Agent used when no AI API key is configured and as the
structured-output backbone for every step.

The local engine answers the current user request with a step-scoped reply,
highlights and risks, and suggests the next request so the user explicitly
drives each additional step.
"""

from __future__ import annotations

from typing import Any

from .samples import (
    SCENARIO_META,
    SCENARIO_STEPS,
    build_generation,
)


def _snippet(text: str, limit: int = 46) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def _step_risks(scenario: str, step_index: int) -> list[str]:
    risks: list[str] = []
    total = len(SCENARIO_STEPS[scenario])
    if scenario == "pcb_prototype":
        if step_index == 2:
            risks.append("BOM 中 2 行需人工确认（ESP32-S3 部分匹配、TS-1187A 无匹配）；系统不会自动替换缺料型号。")
        if step_index == 7:
            risks.append("Gerber 解析出 2 项差异（层数、铜厚）；在人工逐行选择前，提交订单保持禁用。")
        if step_index == total - 1:
            risks.append("流程已到达费用确认审批门：审批通过前不会解锁嘉立创外链，也不会自动提交订单。")
    elif scenario == "smt_assembly":
        if step_index == 2:
            risks.append("PCB 层数与数量存在 2 项差异，提交订单保持禁用，直到在 Gerber 面板逐行选择使用解析值或中止流程。")
        if step_index == 3:
            risks.append("BOM 匹配 4 行中有 2 行需人工处理（部分匹配 / 无匹配）；不会自动替换，也不会进入下单。")
        if step_index == total - 1:
            risks.append("流程已到达费用确认审批门：需人工审阅费用快照后才能继续，最终提交在嘉立创页面完成。")
    elif scenario == "print_modeling":
        if step_index == 4:
            risks.append("模型解析壁厚 1.8 mm、填充率 15%，与期望 2.4 mm / 25% 存在 2 项差异；提交订单保持禁用直到人工确认。")
            risks.append("耗材与配件匹配中有 2 行需人工处理（M3 螺丝部分匹配、干燥剂无匹配）。")
        if step_index == total - 1:
            risks.append("流程已到达 3D 打印费用确认审批门：壁厚 / 填充率差异仍需逐行确认，最终提交仅限人工。")
    else:
        if step_index == total - 1:
            risks.append("流程已到达审批门：需人工确认费用快照后才会解锁嘉立创页面外链。")
    return risks


def local_step_result(scenario: str, step_index: int, user_message: str) -> dict[str, Any]:
    """Deterministic reply/highlights/risks for the step just completed."""
    steps = SCENARIO_STEPS[scenario]
    step_id, title = steps[step_index]
    total = len(steps)
    order = step_index + 1
    generation = build_generation(scenario, order)
    section = generation.sections[-1] if generation.sections else None
    highlights: list[str] = []
    if section is not None:
        highlights = [f"{item.label}：{item.value}" for item in section.items[:4]]
        summary = section.summary
    else:
        summary = f"完成步骤「{title}」。"

    reply = (
        f"已按你的请求「{_snippet(user_message)}」完成第 {order}/{total} 步「{title}」。"
        f"{summary}"
        f" 下一步请发送请求继续，Agent 不会自动推进。"
    )
    return {
        "reply": reply,
        "summary": summary,
        "highlights": highlights,
        "risks": _step_risks(scenario, step_index),
        "step_id": step_id,
        "step_order": order,
        "step_title": title,
    }


def build_ai_context(
    scenario: str,
    step_index: int,
    user_message: str,
    files: list[Any],
    prior_turns: list[dict[str, Any]],
    artifacts: Any,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Compact, structured context sent to the live AI Agent API."""
    meta = SCENARIO_META[scenario]
    steps = SCENARIO_STEPS[scenario]
    step_id, title = steps[step_index]
    total = len(steps)
    order = step_index + 1
    generation = artifacts.generation
    section = generation.sections[-1] if generation and generation.sections else None
    section_payload: dict[str, Any] = {}
    if section is not None:
        section_payload = {
            "key": section.key,
            "title": section.title,
            "summary": section.summary,
            "items": [
                {"label": item.label, "value": item.value, **({"detail": item.detail} if item.detail else {})}
                for item in section.items
            ],
            "table": (
                {"title": section.table.title, "columns": section.table.columns, "rows": section.table.rows[:6]}
                if section.table
                else None
            ),
        }
    return {
        "scenario": scenario,
        "workflow_name": meta["workflow_name"],
        "workflow_goal": meta["generation_subtitle"],
        "step": {
            "order": order,
            "total": total,
            "id": step_id,
            "title": title,
            "engine": policy.get("engine", "api_or_cli"),
        },
        "user_request": user_message,
        "files": files,
        "previous_turns": [
            {"step_order": turn.get("step_order"), "title": turn.get("step_title"), "reply": turn.get("reply")}
            for turn in prior_turns[-3:]
        ],
        "step_output": section_payload,
        "artifacts_summary": {
            "gerber_checked_fields": len(artifacts.gerber_check.fields),
            "gerber_mismatches": [f.label for f in artifacts.gerber_check.fields if f.mismatch],
            "bom_rows": len(artifacts.bom_matches),
            "bom_pending": [r.user_mpn for r in artifacts.bom_matches if r.match_status != "exact"],
            "order_ready": bool(artifacts.order_snapshot.cart),
        },
        "safety_rules": [
            "never render or propose payment / recharge actions",
            "never auto-submit an order; final submission is manual on jlc.com",
            "never auto-replace components; partial or missing matches require explicit human choice",
            "never claim the order was submitted or paid",
        ],
    }


def next_step_suggestions(scenario: str, completed: int) -> list[str]:
    steps = SCENARIO_STEPS[scenario]
    if completed >= len(steps):
        return []
    title = steps[completed][1]
    order = completed + 1
    if completed == 0:
        return [f"开始第 1 步：{title}", f"按推荐参数执行「{title}」"]
    return [f"继续第 {order} 步：{title}", f"执行「{title}」并输出风险清单"]
