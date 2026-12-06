"""Design-rule documents (.ecfg, plus RULE records inside .epcb2). Parsed as data, never executed."""

from __future__ import annotations

from ..models import ParseIssue, RuleDoc
from .project import ProjectInfo
from .records import parse_id_tuple, parse_text

STATE_NAMES = {0: "NORMAL", 1: "DEFAULT", 2: "DISABLED"}


def _state(value: object) -> str:
    if isinstance(value, int):
        return STATE_NAMES.get(value, str(value))
    return str(value or "NORMAL").upper()


def parse_rules(project: ProjectInfo) -> tuple[list[RuleDoc], list[ParseIssue]]:
    rules: list[RuleDoc] = []
    issues: list[ParseIssue] = []
    for rel in project.rules_files + project.pcb_files:
        docs, file_issues = parse_text(project.source.read_text(rel), rel)
        issues.extend(file_issues)
        for doc in docs:
            for rec in doc.of_type("RULE"):
                ids = parse_id_tuple(rec.id)
                rule_type = ids[1] if len(ids) > 1 else str(rec.data.get("ruleType") or "")
                name = ids[2] if len(ids) > 2 else str(rec.data.get("ruleName") or "")
                context = rec.data.get("ruleContext")
                rules.append(RuleDoc(
                    rule_id=rec.id,
                    rule_type=rule_type,
                    name=name,
                    state=_state(rec.data.get("ruleState")),
                    context=context if isinstance(context, dict) else {},
                ))
    return rules, issues


def track_width_bounds(rule: RuleDoc) -> list[dict[str, float]]:
    """Per-layer min/default/max track widths from a TRACK rule (units as stored in the file, usually mm)."""
    track = rule.context.get("track") if isinstance(rule.context, dict) else None
    if not isinstance(track, dict):
        return []
    out = []
    for item in track.get("content") or []:
        if not isinstance(item, dict):
            continue
        try:
            out.append({
                "layer_id": float(item.get("layerId", 0)),
                "min": float(item.get("stroMin")),
                "default": float(item.get("stroDef")),
                "max": float(item.get("stroMax")),
            })
        except (TypeError, ValueError):
            continue
    return out
