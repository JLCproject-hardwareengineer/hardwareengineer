"""Repair plans: turn a finding and a user-chosen direction into explicit, reversible actions.

The planner never picks a direction on the user's behalf. Actions that the current channel cannot execute safely
are returned with executable=False and a reason, so the CLI/IDE can show them without applying them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..errors import RepairError
from ..i18n import tr


@dataclass
class RepairAction:
    id: str
    kind: str
    target: dict[str, Any]
    before: Any
    after: Any
    evidence: dict[str, Any]
    description: dict[str, str]
    executable: bool
    reversible: bool = True
    channel: str = "file"
    reason: dict[str, str] | None = None
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "target": self.target,
            "before": self.before,
            "after": self.after,
            "evidence": self.evidence,
            "reversible": self.reversible,
            "executable": self.executable,
            "channel": self.channel,
            "reason": self.reason,
            "description": self.description,
        }


def _action(option_id: str, kind: str, target: dict[str, Any], before: Any, after: Any, evidence: dict[str, Any],
            *, executable: bool, channel: str, reason_key: str | None = None, reversible: bool = True) -> RepairAction:
    desc = tr(f"repair.desc.{kind}", designator=target.get("designator", "-"), pin=target.get("pin", "-"),
              field=target.get("field", "-"), before=before if before is not None else "-",
              after=after if after is not None else "-")
    return RepairAction(
        id=f"{option_id}:{kind}:{target.get('designator', '-')}:{target.get('pin') or target.get('field') or '-'}",
        kind=kind,
        target=target,
        before=before,
        after=after,
        evidence=evidence,
        description=desc,
        executable=executable,
        reversible=reversible,
        channel=channel,
        reason=tr(reason_key) if reason_key and not executable else None,
    )


def _pin_net_mismatch(option: str, ev: dict[str, Any], channel: str) -> list[RepairAction]:
    target = {"designator": ev.get("designator"), "pin": ev.get("pin"),
              "component_id_pcb": ev.get("component_id_pcb"), "primitive_id": ev.get("pad_primitive_id")}
    if option == "pcb_to_schematic":
        after = ev.get("schematic_net")
        kind = "set_pad_net" if after else "clear_pad_net"
        return [_action(option, kind, target, ev.get("pcb_net"), after, ev,
                        executable=channel in ("file", "live"), channel=channel)]
    if option == "schematic_to_pcb":
        target = {"designator": ev.get("designator"), "pin": ev.get("pin"),
                  "component_id_schematic": ev.get("component_id_schematic")}
        return [_action(option, "set_schematic_net", target, ev.get("schematic_net"), ev.get("pcb_net"), ev,
                        executable=False, channel=channel, reason_key="repair.reason.schematic_net_manual")]
    return []


def _nc_connected(option: str, ev: dict[str, Any], channel: str) -> list[RepairAction]:
    target = {"designator": ev.get("designator"), "pin": ev.get("pin"),
              "component_id_pcb": ev.get("component_id_pcb"), "primitive_id": ev.get("pad_primitive_id")}
    if option == "clear_pcb_pad":
        return [_action(option, "clear_pad_net", target, ev.get("pcb_net"), None, ev,
                        executable=channel in ("file", "live"), channel=channel)]
    if option == "review_nc_intent":
        return [_action(option, "manual_review", target, ev.get("pcb_net"), None, ev,
                        executable=False, channel=channel, reason_key="repair.reason.nc_intent")]
    return []


def _bom_mismatch(option: str, ev: dict[str, Any], channel: str) -> list[RepairAction]:
    target = {"designator": ev.get("designator"), "field": ev.get("field"), "bom_row": ev.get("bom_row")}
    if option == "schematic_to_bom":
        file_bom = channel == "file" and bool((ev.get("artifacts") or {}).get("bom"))
        return [_action(option, "set_bom_field", target, ev.get("bom_value"), ev.get("schematic_value"), ev,
                        executable=file_bom, channel=channel,
                        reason_key=None if file_bom else "repair.reason.bom_needs_file")]
    if option == "bom_to_schematic":
        target = {"designator": ev.get("designator"), "field": ev.get("field"),
                  "component_id_schematic": ev.get("component_id_schematic")}
        return [_action(option, "set_schematic_field", target, ev.get("schematic_value"), ev.get("bom_value"), ev,
                        executable=False, channel=channel, reason_key="repair.reason.schematic_field_manual")]
    return []


PLANNERS = {
    "PIN_NET_MISMATCH": _pin_net_mismatch,
    "NC_BUT_CONNECTED": _nc_connected,
    "BOM_FIELD_MISMATCH": _bom_mismatch,
}


def plans_for_finding(finding: dict[str, Any], option: str | None = None, channel: str = "file") -> list[RepairAction]:
    rule = str(finding.get("rule"))
    planner = PLANNERS.get(rule)
    if planner is None:
        raise RepairError("repair_rule_unsupported", rule=rule)
    options = finding.get("repair_options") or []
    selected = [o for o in options if option is None or o.get("id") == option]
    if option is not None and not selected:
        raise RepairError("repair_option_unknown", option=option, rule=rule)
    actions: list[RepairAction] = []
    for opt in selected:
        actions.extend(planner(str(opt["id"]), finding.get("evidence") or {}, channel))
    if not actions:
        raise RepairError("repair_no_plan", rule=rule)
    return actions
