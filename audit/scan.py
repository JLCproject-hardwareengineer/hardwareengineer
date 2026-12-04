"""Fast structural health scan: isolated nets, unconnected pins, BOM completeness, rule and variant reference integrity."""

from __future__ import annotations

from typing import Any

from ..eprj.rules import track_width_bounds
from ..i18n import tr
from ..models import Finding, Snapshot
from .crosscheck import layer_result
from .findings import make_finding
from .normalize import natural_key

BOM_REQUIRED_FIELDS = ("value", "footprint", "mpn", "lcsc")
LAYER_ID_RANGE = (1, 64)


def _issue_findings(snap: Snapshot) -> list[Finding]:
    by_file: dict[str, int] = {}
    for issue in snap.issues:
        by_file[issue.path] = by_file.get(issue.path, 0) + 1
    return [make_finding("PARSE_ISSUES", {"file": path, "count": count, "source": {"file": path}},
                         file=path, count=count) for path, count in sorted(by_file.items())]


def _rule_findings(snap: Snapshot) -> list[Finding]:
    findings: list[Finding] = []
    for rule in snap.rules:
        if rule.rule_type != "TRACK":
            continue
        for bounds in track_width_bounds(rule):
            layer = int(bounds["layer_id"]) if float(bounds["layer_id"]).is_integer() else None
            if layer is None or not (LAYER_ID_RANGE[0] <= layer <= LAYER_ID_RANGE[1]):
                findings.append(make_finding("RULE_LAYER_ID_INVALID", {
                    "rule_id": rule.rule_id, "layer_id": bounds["layer_id"], "rule_name": rule.name,
                    "source": {"rules": "file"}}, layer_id=bounds["layer_id"]))
            if not (0 < bounds["min"] <= bounds["default"] <= bounds["max"]):
                findings.append(make_finding("RULE_STROKE_RANGE_INVALID", {
                    "rule_id": rule.rule_id, "layer_id": bounds["layer_id"], "rule_name": rule.name,
                    "min": bounds["min"], "default": bounds["default"], "max": bounds["max"],
                    "source": {"rules": "file"}}, layer_id=bounds["layer_id"], rule_name=rule.name))
    return findings


def scan(snap: Snapshot) -> tuple[list[Finding], list[dict[str, Any]], list[dict[str, Any]]]:
    findings: list[Finding] = []
    layers: list[dict[str, Any]] = []
    sch, pcb, bom = snap.schematic, snap.pcb, snap.bom
    artifacts = {"schematic": snap.project.get("schematic_files", []), "pcb": snap.project.get("pcb_files", []),
                 "bom": bom.source if bom else None, "variants": snap.project.get("variant_files", [])}

    if sch is not None:
        for designator in sch.duplicate_designators:
            findings.append(make_finding("DUPLICATE_DESIGNATOR", {
                "designator": designator, "artifacts": artifacts, "source": {"schematic": "file"}},
                designator=designator))
        for conflict in sch.conflicts:
            findings.append(make_finding("NET_NAME_CONFLICT", {
                "net": conflict.get("net"), "names": conflict.get("names"), "sheet": conflict.get("sheet"),
                "artifacts": artifacts, "source": {"schematic": "file"}}, net=conflict.get("net"),
                names=", ".join(conflict.get("names", []))))
        for net, members in sorted(sch.nets.items(), key=lambda kv: natural_key(kv[0])):
            if len(members) == 1:
                designator, number = members[0]
                findings.append(make_finding("ISOLATED_NET", {
                    "net": net, "designator": designator, "pin": number, "artifacts": artifacts,
                    "source": {"schematic": "file"}}, net=net, designator=designator, pin=number))
        for comp in sorted(sch.components.values(), key=lambda c: natural_key(c.designator)):
            for pin in comp.pins:
                if pin.net is None and not pin.nc:
                    findings.append(make_finding("UNCONNECTED_PIN", {
                        "designator": comp.designator, "pin": pin.number, "component_id_schematic": comp.component_id,
                        "sheet": comp.sheet, "artifacts": artifacts, "source": {"schematic": "file"}},
                        designator=comp.designator, pin=pin.number))
<<<<<<< HEAD
        layers.append(layer_result("structure", "verified", len(sch.components), "layer.structure.result"))
=======
        layers.append(layer_result("structure", "verified", len(sch.components), "layer.structure.result",
                                   checked=len(sch.components)))
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    else:
        layers.append(layer_result("structure", "not_verified", 0, "layer.structure.missing"))

    if snap.variants and sch is not None:
        by_component = {c.component_id for c in sch.components.values()}
        for variant in snap.variants:
            for comp_id in sorted(variant.overrides):
                if comp_id not in by_component:
                    findings.append(make_finding("VARIANT_REF_MISSING", {
                        "variant": variant.name, "component_id": comp_id, "artifacts": artifacts,
                        "source": {"variants": "file"}}, variant=variant.name, component_id=comp_id))

    if bom is not None:
        for row in bom.rows:
            missing = [f for f in BOM_REQUIRED_FIELDS if not row.fields.get(f)]
            for field in missing:
                if not row.designators:
                    break
                findings.append(make_finding("BOM_FIELD_INCOMPLETE", {
                    "designator": row.designators[0], "field": field, "schematic_value": None, "bom_value": None,
                    "bom_row": row.line, "artifacts": artifacts, "source": {"bom": bom.source}},
                    designator=row.designators[0], field=field))
<<<<<<< HEAD
        layers.append(layer_result("bom_structure", "verified", len(bom.rows), "layer.bom_structure.result"))
=======
        layers.append(layer_result("bom_structure", "verified", len(bom.rows), "layer.bom_structure.result",
                                   checked=len(bom.rows)))
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f

    if not snap.rules and snap.project.get("rules_files"):
        findings.append(make_finding("RULES_EMPTY", {"file": ", ".join(snap.project["rules_files"]),
                                                     "source": {"rules": "file"}},
                                     file=", ".join(snap.project["rules_files"])))
    findings.extend(_rule_findings(snap))
    layers.append(layer_result("rules", "verified" if snap.rules else "not_verified", len(snap.rules),
<<<<<<< HEAD
                               "layer.rules.result"))
=======
                               "layer.rules.result", checked=len(snap.rules)))
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    findings.extend(_issue_findings(snap))
    warnings: list[dict[str, Any]] = []
    if pcb is None:
        warnings.append({"code": "PCB_MISSING", "message": tr("warning.pcb_missing")})
    return findings, layers, warnings
