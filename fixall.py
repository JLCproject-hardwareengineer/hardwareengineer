"""Batch repair planner and guarded executor.

The planner only trusts one side of the design on purpose: the schematic is the source of intent, so it can repair PCB
pad nets and BOM fields *from* the schematic.  The opposite direction and the ambiguous NC-intent choice are left for
manual review.  Every write still goes through :func:`apply_repairs` with read-back, rollback and revalidation.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .audit.service import run_loaded_audit
from .bridge.gateway import BridgeClient
from .errors import HwAuditError
from .repair.backends import FileRepairBackend, LiveRepairBackend
from .repair.executor import apply_repairs
from .repair.plans import plans_for_finding

PREFERRED = {
    "PIN_NET_MISMATCH": ("pcb_to_schematic", "schematic"),
    "NC_BUT_CONNECTED": ("clear_pcb_pad", "schematic"),
    "BOM_FIELD_MISMATCH": ("schematic_to_bom", "schematic"),
}
MANUAL_RULES = {
    "PIN_NOT_IN_PCB", "PAD_NOT_IN_SCHEMATIC", "DESIGNATOR_ONLY_IN_SCHEMATIC",
    "DESIGNATOR_ONLY_IN_PCB", "BOM_DESIGNATOR_MISSING", "BOM_DESIGNATOR_EXTRA",
    "BOM_DUPLICATE_DESIGNATOR", "VARIANT_DNP_NOT_PROPAGATED", "VARIANT_REF_MISSING",
    "RULE_STROKE_RANGE_INVALID", "RULE_LAYER_ID_INVALID", "NET_NAME_CONFLICT",
}


def plan(report: dict[str, Any], *, channel: str = "file", max_findings: int = 100,
         include_manual: bool = False) -> dict[str, Any]:
    findings = report.get("findings") or []
    actions: list[Any] = []
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for finding in findings[: max(1, max_findings)]:
        rule = str(finding.get("rule"))
        preferred = PREFERRED.get(rule, (None, None))[0]
        if rule in MANUAL_RULES or preferred is None:
            skipped.append({"finding": finding.get("id"), "rule": rule,
                            "reason": "manual review: no deterministic safe writer for this rule"})
            continue
        try:
            candidates = plans_for_finding(finding, preferred, channel)
        except HwAuditError as exc:
            skipped.append({"finding": finding.get("id"), "rule": rule,
                            "reason": (exc.message.get("en") if isinstance(exc.message, dict) else str(exc))[:200]})
            continue
        usable = [action for action in candidates if action.executable]
        if not usable:
            reason = candidates[0].reason.get("en") if candidates and candidates[0].reason else "not executable"
            skipped.append({"finding": finding.get("id"), "rule": rule, "reason": reason})
            continue
        for action in usable:
            actions.append(action)
            planned.append({"finding": finding.get("id"), "rule": rule, "action": action.id,
                            "designator": action.target.get("designator"),
                            "field": action.target.get("field"),
                            "before": action.before, "after": action.after,
                            "description": action.description.get("en")})
    if include_manual:
        for finding in findings:
            if finding.get("id") not in {item.get("finding") for item in planned}:
                skipped.append({"finding": finding.get("id"), "rule": finding.get("rule"),
                                "reason": "manual review"})
    by_rule: dict[str, int] = {}
    for item in planned:
        by_rule[item["rule"]] = by_rule.get(item["rule"], 0) + 1
    return {
        "ok": bool(actions),
        "mode": "plan",
        "channel": channel,
        "planned": planned,
        "skipped": skipped,
        "summary": {"findings": len(findings), "planned": len(planned), "skipped": len(skipped),
                    "byRule": by_rule},
        "actions": actions,
    }


def run(project: str | Path, bom: str | Path | None = None, *, source: str = "file",
        confirm: bool = False, channel: str | None = None, bridge: BridgeClient | None = None,
        journal: str | Path | None = None, max_findings: int = 100) -> dict[str, Any]:
    """Audit, plan every safely fixable finding and optionally execute the batch."""
    client = bridge or BridgeClient()
    report, loaded = run_loaded_audit(mode="crosscheck", project=str(project), bom=str(bom) if bom else None,
                                      source=source, bridge=client, lang="en")
    effective_bom = bom or loaded.bom_path
    use_channel = channel or ("live" if loaded.used == "live" else "file")
    planned = plan(report, channel=use_channel, max_findings=max_findings)
    payload: dict[str, Any] = {
        "schema": "hw-audit.fixall/v1",
        "project": str(project), "bom": str(effective_bom) if effective_bom else None,
        "source": report["source"], "audit": report["summary"],
        "plan": {key: value for key, value in planned.items() if key != "actions"},
        "applied": None,
    }
    if not planned["actions"]:
        payload["ok"] = True
        payload["message"] = {"zh": "没有可安全自动修复的问题；请查看 skipped 或使用单条 repair。",
                              "en": "No safely auto-fixable findings; see skipped or use one-shot repair."}
        return payload
    if not confirm:
        payload["ok"] = True
        payload["mode"] = "dry_run"
        payload["message"] = {"zh": "修复计划已生成；加 --confirm 执行。",
                              "en": "Repair plan generated; add --confirm to execute."}
        return payload
    backend = LiveRepairBackend(client, None) if use_channel == "live" else FileRepairBackend(
        project, effective_bom, backup_dir=Path(project) / ".hw-audit" / "backups")
    target_ids = {item["finding"] for item in planned["planned"]}

    def revalidate() -> tuple[bool, dict[str, Any]]:
        fresh, _ = run_loaded_audit(mode="crosscheck", project=None if use_channel == "live" else str(project),
                                    bom=None if use_channel == "live" else (str(effective_bom) if effective_bom else None),
                                    source="live" if use_channel == "live" else "file",
                                    bridge=client, lang="en")
        remaining = [finding.get("id") for finding in (fresh.get("findings") or [])
                     if finding.get("id") in target_ids]
        return not remaining, {"targets": len(target_ids), "remaining": remaining,
                               "summary": fresh.get("summary"), "source": fresh["source"]["used"]}

    result = apply_repairs(planned["actions"], backend, confirm=True,
                           journal_path=Path(journal) if journal else Path(project) / ".hw-audit" / "journal.jsonl",
                           revalidate=revalidate)
    payload["ok"] = result.ok
    payload["mode"] = "applied" if result.ok else "failed"
    payload["applied"] = result.to_dict()
    payload["message"] = result.message
    return payload


def render_plan(payload: dict[str, Any], lang: str = "en") -> str:
    code = "zh" if str(lang).lower().startswith("zh") else "en"
    summary = payload["plan"]["summary"]
    lines = [f"fix-all plan: {summary['planned']} action(s) from {summary['findings']} finding(s), "
             f"{summary['skipped']} skipped"]
    for item in payload["plan"]["planned"]:
        lines.append(f"  {item['rule']:<24} {item['designator'] or '-':<6} "
                     f"{item.get('field') or '':<10} {item.get('before')} -> {item.get('after')}")
    for item in payload["plan"]["skipped"][:20]:
        lines.append(f"  ! {item.get('rule')} {item.get('finding')}: {item.get('reason')}")
    if payload.get("applied"):
        applied = payload["applied"]
        lines.append(f"  result: {applied.get('mode')} applied={len(applied.get('applied') or [])} "
                     f"rolledBack={len(applied.get('rolledBack') or [])}")
        if applied.get("failed"):
            lines.append(f"  failed: {applied['failed']}")
    return "\n".join(lines)


__all__ = ["plan", "render_plan", "run"]
