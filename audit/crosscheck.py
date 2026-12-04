"""Three-layer cross-artifact audit: pin connectivity, BOM electrical attributes, variant propagation.

Every finding carries evidence that can be read back to a designator, pin, net, pad, BOM row or variant.
Layers that cannot be evaluated are reported as "not_verified" instead of silently passing.
"""

from __future__ import annotations

from typing import Any

from ..i18n import tr
from ..models import BomDoc, Finding, SchComponent, Snapshot
from .findings import make_finding
from .normalize import natural_key, norm_code, norm_footprint, norm_text, same_electrical

DNP_VALUES = {"dnp", "yes", "y", "true", "1", "x", "不贴装"}
BOM_COMPARE_FIELDS = ("value", "footprint", "mpn", "lcsc")


def layer_result(layer_id: str, status: str, checked: int, key: str, **params: Any) -> dict[str, Any]:
    params.setdefault("checked", checked)
    return {"id": layer_id, "status": status, "checked": checked, "message": tr(key, **params)}


def _artifacts(snap: Snapshot) -> dict[str, Any]:
    return {
        "schematic": snap.project.get("schematic_files", []),
        "pcb": snap.project.get("pcb_files", []),
        "bom": snap.bom.source if snap.bom else None,
        "variants": snap.project.get("variant_files", []),
    }


def _source_of(snap: Snapshot, side: str) -> str:
    return str(snap.provenance.get(side) or "unknown")


def _pcb_members(pcb: Any) -> dict[str, frozenset[tuple[str, str]]]:
    members: dict[str, set[tuple[str, str]]] = {}
    for comp in pcb.components.values():
        for pad in comp.pads:
            if pad.net:
                members.setdefault(pad.net, set()).add((comp.designator, pad.number))
    return {name: frozenset(group) for name, group in members.items()}


def _sch_members(sch: Any) -> dict[str, frozenset[tuple[str, str]]]:
    return {name: frozenset(group) for name, group in sch.nets.items()}


def pin_connectivity(snap: Snapshot) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    sch, pcb = snap.schematic, snap.pcb
    if sch is None or pcb is None:
        return findings, layer_result("pin_connectivity", "not_verified", 0, "layer.pin_connectivity.missing")
    checked = 0
    missing_pins = 0
    touched: set[tuple[str, str]] = set()
    sch_nets = _sch_members(sch)
    pcb_nets = _pcb_members(pcb)
    artifacts = _artifacts(snap)
    for designator in sorted(set(sch.components) | set(pcb.components), key=natural_key):
        s_comp: SchComponent | None = sch.components.get(designator)
        p_comp = pcb.components.get(designator)
        if s_comp is None:
            findings.append(make_finding("DESIGNATOR_ONLY_IN_PCB", {
                "designator": designator, "component_id_pcb": p_comp.component_id if p_comp else None,
                "artifacts": artifacts, "source": {"pcb": _source_of(snap, "pcb")}}, designator=designator))
            continue
        if p_comp is None:
            findings.append(make_finding("DESIGNATOR_ONLY_IN_SCHEMATIC", {
                "designator": designator, "component_id_schematic": s_comp.component_id,
                "sheet": s_comp.sheet, "artifacts": artifacts,
                "source": {"schematic": _source_of(snap, "schematic")}}, designator=designator))
            continue
        pins = {p.number: p for p in s_comp.pins}
        pads = {p.number: p for p in p_comp.pads}
        for number in sorted(set(pins) | set(pads), key=natural_key):
            sp, pp = pins.get(number), pads.get(number)
            base = {
                "designator": designator, "pin": number, "pad": number, "sheet": s_comp.sheet,
                "component_id_schematic": s_comp.component_id, "component_id_pcb": p_comp.component_id,
                "pad_primitive_id": pp.primitive_id if pp else None,
                "artifacts": artifacts,
                "source": {"schematic": _source_of(snap, "schematic"), "pcb": _source_of(snap, "pcb")},
            }
            if sp is None:
                missing_pins += 1
                findings.append(make_finding("PAD_NOT_IN_SCHEMATIC", {**base, "pcb_net": pp.net, "schematic_net": None},
                                             designator=designator, pin=number))
                continue
            if pp is None:
                missing_pins += 1
                findings.append(make_finding("PIN_NOT_IN_PCB", {**base, "schematic_net": sp.net, "pcb_net": None},
                                             designator=designator, pin=number))
                continue
            checked += 1
            if sp.nc and pp.net:
                findings.append(make_finding("NC_BUT_CONNECTED", {**base, "schematic_net": None, "pcb_net": pp.net,
                                                                   "nc": True}, designator=designator, pin=number,
                                             net=pp.net))
                continue
            if sp.net != pp.net:
                # A different net *name* is harmless when it joins exactly the same pins (auto names, net labels).
                if sp.net and pp.net and sch_nets.get(sp.net) == pcb_nets.get(pp.net):
                    continue
                findings.append(make_finding("PIN_NET_MISMATCH", {
                    **base, "schematic_net": sp.net, "pcb_net": pp.net, "field": "net", "nc": sp.nc,
                }, designator=designator, pin=number, sch=sp.net or "-", pcb=pp.net or "-"))
    for net in sorted(sch_nets, key=natural_key):
        members = sch_nets[net]
        if members and not any(members & other for other in pcb_nets.values()):
            findings.append(make_finding("NET_ONLY_IN_SCHEMATIC", {
                "net": net, "pins": [f"{d}.{p}" for d, p in sorted(members)], "artifacts": artifacts,
                "source": {"schematic": _source_of(snap, "schematic")}}, net=net))
    for net in sorted(pcb_nets, key=natural_key):
        members = pcb_nets[net]
        if members and not any(members & other for other in sch_nets.values()):
            findings.append(make_finding("NET_ONLY_IN_PCB", {"net": net, "artifacts": artifacts,
                                                             "source": {"pcb": _source_of(snap, "pcb")}}, net=net))
    status = "verified" if checked and not missing_pins else ("partial" if checked else "not_verified")
    return findings, layer_result("pin_connectivity", status, checked, "layer.pin_connectivity.result",
                                  missing=missing_pins)


def _bom_value_mismatch(sch_value: str | None, bom_value: str | None) -> bool:
    if not sch_value or not bom_value:
        return False
    electrical = same_electrical(sch_value, bom_value)
    if electrical is not None:
        return not electrical
    return norm_text(sch_value) != norm_text(bom_value)


def bom_attributes(snap: Snapshot) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    sch, bom = snap.schematic, snap.bom
    if sch is None or bom is None:
        return findings, layer_result("bom_attributes", "not_verified", 0, "layer.bom_attributes.missing")
    artifacts = _artifacts(snap)
    index = bom.designator_index()
    present_fields = {field for row in bom.rows for field in row.fields}
    refs_seen: dict[str, int] = {}
    for row in bom.rows:
        for ref in row.designators:
            refs_seen[ref] = refs_seen.get(ref, 0) + 1
    checked = 0
    for designator, count in sorted(refs_seen.items(), key=lambda kv: natural_key(kv[0])):
        if count > 1:
            findings.append(make_finding("BOM_DUPLICATE_DESIGNATOR", {
                "designator": designator, "count": count, "artifacts": artifacts,
                "source": {"bom": bom.source}}, designator=designator))
    for designator in sorted(sch.components, key=natural_key):
        if designator not in index:
            findings.append(make_finding("BOM_DESIGNATOR_MISSING", {
                "designator": designator, "component_id_schematic": sch.components[designator].component_id,
                "artifacts": artifacts, "source": {"schematic": _source_of(snap, "schematic"),
                                                    "bom": bom.source}}, designator=designator))
    for designator in sorted(index, key=natural_key):
        if designator not in sch.components:
            row = index[designator]
            findings.append(make_finding("BOM_DESIGNATOR_EXTRA", {
                "designator": designator, "bom_row": row.line, "artifacts": artifacts,
                "source": {"bom": bom.source}}, designator=designator))
    for designator in sorted(sch.components, key=natural_key):
        if designator not in index:
            continue
        comp = sch.components[designator]
        row = index[designator]
        checked += 1
        schematic_values = {"value": comp.value, "footprint": comp.footprint, "mpn": comp.mpn, "lcsc": comp.lcsc}
        for field in BOM_COMPARE_FIELDS:
            # Only compare a field the BOM actually provides. A missing optional column is not a per-part defect.
            if field not in present_fields:
                continue
            sch_value = schematic_values[field]
            bom_value = row.fields.get(field, "") or None
            if sch_value is None:
                continue
            if bom_value is None:
                findings.append(make_finding("BOM_FIELD_INCOMPLETE", {
                    "designator": designator, "field": field, "schematic_value": sch_value, "bom_value": None,
                    "bom_row": row.line, "artifacts": artifacts, "source": {"bom": bom.source}},
                    designator=designator, field=field))
                continue
            if field == "value":
                mismatch = _bom_value_mismatch(sch_value, bom_value)
            elif field == "footprint":
                mismatch = norm_footprint(sch_value) != norm_footprint(bom_value)
            else:
                mismatch = norm_code(sch_value) != norm_code(bom_value)
            if mismatch:
                findings.append(make_finding("BOM_FIELD_MISMATCH", {
                    "designator": designator, "field": field, "schematic_value": sch_value,
                    "bom_value": bom_value, "bom_row": row.line,
                    "component_id_schematic": comp.component_id, "artifacts": artifacts,
                    "source": {"schematic": _source_of(snap, "schematic"), "bom": bom.source}},
                    designator=designator, field=field))
        # Many EasyEDA exports put the MPN in "Comment" and have no explicit Value/MPN column. Accept a comment
        # that matches either the schematic value or MPN; only flag it when it matches neither.
        if "comment" in present_fields and "value" not in present_fields:
            comment = row.fields.get("comment") or None
            if comment and comp.value:
                mpn_match = bool(comp.mpn) and norm_code(comp.mpn) == norm_code(comment)
                if not mpn_match and _bom_value_mismatch(comp.value, comment):
                    findings.append(make_finding("BOM_FIELD_MISMATCH", {
                        "designator": designator, "field": "comment", "schematic_value": comp.value,
                        "bom_value": comment, "schematic_mpn": comp.mpn, "bom_row": row.line,
                        "component_id_schematic": comp.component_id, "artifacts": artifacts,
                        "source": {"schematic": _source_of(snap, "schematic"), "bom": bom.source}},
                        designator=designator, field="comment"))
    status = "verified" if checked else "not_verified"
    return findings, layer_result("bom_attributes", status, checked, "layer.bom_attributes.result")


def variant_propagation(snap: Snapshot) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    sch, bom = snap.schematic, snap.bom
    if sch is None or not snap.variants:
        return findings, layer_result("variant_propagation", "not_verified", 0, "layer.variant_propagation.missing")
    by_component = {c.component_id: d for d, c in sch.components.items()}
    index = bom.designator_index() if bom is not None else {}
    artifacts = _artifacts(snap)
    checked = 0
    unverified = 0
    for variant in snap.variants:
        dnp_designators = {by_component[cid]: True for cid in variant.dnp if cid in by_component}
        for designator in sorted(dnp_designators, key=natural_key):
            comp = sch.components[designator]
            checked += 1
            if bom is None:
                unverified += 1
                continue
            row = index.get(designator)
            if row is None:
                continue
            flag = None
            for column, value in row.variant_flags.items():
                if column == variant.name:
                    flag = value
            if flag is None:
                unverified += 1
                continue
            bom_dnp = flag.strip().lower() in DNP_VALUES
            if not bom_dnp:
                findings.append(make_finding("VARIANT_DNP_NOT_PROPAGATED", {
                    "variant": variant.name, "designator": designator, "variant_dnp": True, "bom_dnp": False,
                    "bom_row": row.line, "component_id_schematic": comp.component_id, "artifacts": artifacts,
                    "source": {"schematic": _source_of(snap, "schematic"), "bom": bom.source,
                               "variants": _source_of(snap, "variants")}},
                    variant=variant.name, designator=designator))
    if bom is None or not snap.variants:
        status = "not_verified"
    elif unverified:
        status = "partial"
    else:
        status = "verified" if checked else "not_verified"
    return findings, layer_result("variant_propagation", status, checked, "layer.variant_propagation.result",
                                  unverified=unverified)


def crosscheck(snap: Snapshot) -> tuple[list[Finding], list[dict[str, Any]], list[dict[str, Any]]]:
    findings: list[Finding] = []
    layers: list[dict[str, Any]] = []
    for fn in (pin_connectivity, bom_attributes, variant_propagation):
        found, layer = fn(snap)
        findings.extend(found)
        layers.append(layer)
    warnings: list[dict[str, Any]] = []
    if snap.schematic is None:
        warnings.append({"code": "SCHEMATIC_MISSING", "message": tr("warning.schematic_missing")})
    if snap.pcb is None:
        warnings.append({"code": "PCB_MISSING", "message": tr("warning.pcb_missing")})
    if snap.bom is None:
        warnings.append({"code": "BOM_MISSING", "message": tr("warning.bom_missing")})
    return findings, layers, warnings
