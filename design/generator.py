"""One-sentence design generation: requirement → block plan → catalogue candidates → draw plan."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..knowledge.db import connect
from .planner import plan_design
from .requirements import parse_requirements, summarize


def generate(text: str, *, db_path: str | Path | None = None, workspace: str | Path | None = None) -> dict[str, Any]:
    conn = connect(db_path, workspace=workspace)
    try:
        requirement = parse_requirements(text)
        return plan_design(conn, requirement)
    finally:
        conn.close()


def render_design(plan: dict[str, Any], lang: str = "en") -> str:
    code = "zh" if str(lang).lower().startswith("zh") else "en"
    lines = [f"Design plan / 设计计划: {plan['requirement']['raw']}",
             f"Requirement / 需求: {plan['requirementSummary'][code]}", ""]
    summary = plan.get("summary") or {}
    lines.append(f"Blocks: {summary.get('blocks', 0)}  BOM candidates: {summary.get('bomCandidates', 0)}  "
                 f"Unresolved: {summary.get('unresolved', 0)}")
    lines.append("")
    for block in plan.get("blocks") or []:
        title = block["title"][code]
        lines.append(f"- {title} [{block['id']}]")
        if block.get("candidates"):
            for candidate in block["candidates"][:3]:
                lines.append(f"    {candidate.get('lcsc') or '-':<10} {candidate.get('mpn') or '-':<28} "
                             f"{candidate.get('package') or '-':<14} score={candidate.get('score')} "
                             f"source={candidate.get('source')}")
        else:
            lines.append("    (no local catalogue candidate; import or sync the library)")
    if plan.get("bomCandidates"):
        lines.append("")
        lines.append("Selected BOM candidates:")
        for item in plan["bomCandidates"]:
            lines.append(f"  {item['designator']:<5} {item.get('lcsc') or '-':<10} "
                         f"{item.get('mpn') or '-':<28} qty={item.get('quantity')} {item.get('category') or ''}")
    if plan.get("unresolved"):
        lines.append("")
        lines.append("Unresolved:")
        for item in plan["unresolved"]:
            reason = item.get("reason") or {}
            lines.append(f"  - {item.get('block')}: {reason.get(code) or reason.get('en') or '-'} "
                         f"(query: {item.get('suggestedQuery') or '-'})")
    if plan.get("risks"):
        lines.append("")
        lines.append("Risks:")
        for risk in plan["risks"]:
            lines.append(f"  ! {risk.get(code) or risk.get('en')}")
    if plan.get("citations"):
        lines.append("")
        lines.append("Knowledge citations:")
        for citation in plan["citations"][:5]:
            lines.append(f"  - {citation.get('title')} / {citation.get('heading')} "
                         f"({citation.get('source')}, {citation.get('license') or 'license unknown'})")
    lines.append("")
    lines.append("This is a block-level plan. Review datasheets, connectivity, values and protection before fabrication.")
    return "\n".join(lines)
