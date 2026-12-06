"""Finding factory: rule catalogue, stable identifiers and deterministic ordering."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..i18n import tr
from ..models import Finding
from .normalize import natural_key

SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}

RULES: dict[str, str] = {
    "PIN_NET_MISMATCH": "error",
    "NC_BUT_CONNECTED": "error",
    "PIN_NOT_IN_PCB": "warning",
    "PAD_NOT_IN_SCHEMATIC": "warning",
    "DESIGNATOR_ONLY_IN_SCHEMATIC": "error",
    "DESIGNATOR_ONLY_IN_PCB": "error",
    "NET_ONLY_IN_SCHEMATIC": "warning",
    "NET_ONLY_IN_PCB": "warning",
    "BOM_DESIGNATOR_MISSING": "error",
    "BOM_DESIGNATOR_EXTRA": "error",
    "BOM_DUPLICATE_DESIGNATOR": "error",
    "BOM_FIELD_MISMATCH": "error",
    "BOM_FIELD_INCOMPLETE": "warning",
    "VARIANT_DNP_NOT_PROPAGATED": "error",
    "VARIANT_REF_MISSING": "error",
    "ISOLATED_NET": "warning",
    "UNCONNECTED_PIN": "warning",
    "DUPLICATE_DESIGNATOR": "error",
    "NET_NAME_CONFLICT": "error",
    "RULES_EMPTY": "warning",
    "RULE_STROKE_RANGE_INVALID": "error",
    "RULE_LAYER_ID_INVALID": "warning",
    "PARSE_ISSUES": "info",
}

IDENTITY_FIELDS: dict[str, tuple[str, ...]] = {
    "PIN_NET_MISMATCH": ("designator", "pin", "schematic_net", "pcb_net"),
    "NC_BUT_CONNECTED": ("designator", "pin", "pcb_net"),
    "PIN_NOT_IN_PCB": ("designator", "pin"),
    "PAD_NOT_IN_SCHEMATIC": ("designator", "pin"),
    "DESIGNATOR_ONLY_IN_SCHEMATIC": ("designator",),
    "DESIGNATOR_ONLY_IN_PCB": ("designator",),
    "NET_ONLY_IN_SCHEMATIC": ("net",),
    "NET_ONLY_IN_PCB": ("net",),
    "BOM_DESIGNATOR_MISSING": ("designator",),
    "BOM_DESIGNATOR_EXTRA": ("designator",),
    "BOM_DUPLICATE_DESIGNATOR": ("designator",),
    "BOM_FIELD_MISMATCH": ("designator", "field", "schematic_value", "bom_value"),
    "BOM_FIELD_INCOMPLETE": ("designator", "field"),
    "VARIANT_DNP_NOT_PROPAGATED": ("variant", "designator", "variant_dnp", "bom_dnp"),
    "VARIANT_REF_MISSING": ("variant", "component_id"),
    "ISOLATED_NET": ("net",),
    "UNCONNECTED_PIN": ("designator", "pin"),
    "DUPLICATE_DESIGNATOR": ("designator",),
    "NET_NAME_CONFLICT": ("net", "names"),
    "RULES_EMPTY": ("file",),
    "RULE_STROKE_RANGE_INVALID": ("rule_id", "layer_id"),
    "RULE_LAYER_ID_INVALID": ("rule_id", "layer_id"),
    "PARSE_ISSUES": ("file",),
}

REPAIR_OPTIONS: dict[str, list[dict[str, Any]]] = {
    "PIN_NET_MISMATCH": [
        {"id": "pcb_to_schematic", "direction": "pcb_to_schematic"},
        {"id": "schematic_to_pcb", "direction": "schematic_to_pcb"},
    ],
    "NC_BUT_CONNECTED": [
        {"id": "clear_pcb_pad", "direction": "pcb_to_schematic"},
        {"id": "review_nc_intent", "direction": "manual"},
    ],
    "BOM_FIELD_MISMATCH": [
        {"id": "schematic_to_bom", "direction": "schematic_to_bom"},
        {"id": "bom_to_schematic", "direction": "bom_to_schematic"},
    ],
}


def _identity_digest(rule: str, evidence: dict[str, Any]) -> str:
    fields = IDENTITY_FIELDS.get(rule, ())
    payload = {name: evidence.get(name) for name in fields}
    blob = json.dumps({"rule": rule, **payload}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def make_finding(rule: str, evidence: dict[str, Any], **params: Any) -> Finding:
    if rule not in RULES:
        raise KeyError(f"unknown rule {rule}")
    finding = Finding(
        rule=rule,
        severity=RULES[rule],
        title=tr(f"finding.{rule}", **params),
        evidence=evidence,
        repair_options=[{**opt, "label": tr(f"repair.option.{opt['id']}", **params)}
                        for opt in REPAIR_OPTIONS.get(rule, [])],
    )
    finding.id = f"{rule}-{_identity_digest(rule, evidence)}"
    return finding


def sort_key(finding: Finding) -> tuple[Any, ...]:
    ev = finding.evidence
    return (
        SEVERITY_RANK.get(finding.severity, 9),
        finding.rule,
        natural_key(str(ev.get("designator") or ev.get("net") or ev.get("file") or "")),
        natural_key(str(ev.get("pin") or ev.get("field") or "")),
        finding.id,
    )


def sorted_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=sort_key)
