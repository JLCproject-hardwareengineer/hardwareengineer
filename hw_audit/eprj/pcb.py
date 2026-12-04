"""Parse EasyEDA Pro PCB documents (.epcb2) into a PcbDoc.

Pad-to-net truth lives in PAD_NET records whose id is a JSON array ["PAD_NET", componentId, padNumber, padId]
and whose data carries padNet. Track and via nets are read from netName attributes where present.
"""

from __future__ import annotations

from collections import defaultdict

from ..models import ParseIssue, PcbComponent, PcbDoc, PcbPad
from .project import ProjectInfo
from .records import attributes_by_parent, parse_id_tuple, parse_text


def parse_pcb(project: ProjectInfo) -> PcbDoc:
    out = PcbDoc(name=project.name)
    by_id: dict[str, PcbComponent] = {}
    pads_by_comp: dict[str, list[PcbPad]] = defaultdict(list)
    for rel in project.pcb_files:
        docs, issues = parse_text(project.source.read_text(rel), rel)
        out.issues.extend(issues)
        for doc in docs:
            if doc.doc_type != "PCB":
                continue
            attrs = attributes_by_parent(doc.records)
            for rec in doc.of_type("COMPONENT"):
                a = attrs.get(rec.id, {})
                designator = a.get("Designator")
                if not designator:
                    continue
                comp = PcbComponent(component_id=rec.id, designator=designator,
                                    footprint=a.get("Footprint") or None, attrs=a)
                by_id[rec.id] = comp
                out.components.setdefault(designator, comp)
            for rec in doc.of_type("PAD_NET"):
                ids = parse_id_tuple(rec.id)
                comp_id = ids[1] if len(ids) > 1 else rec.id
                number = ids[2] if len(ids) > 2 else str(rec.data.get("padNum") or "")
                net = str(rec.data.get("padNet") or "") or None
                pads_by_comp[comp_id].append(PcbPad("", number, net, comp_id))
                if net:
                    out.nets.add(net)
            for rec in doc.records:
                net_name = rec.data.get("netName")
                if rec.type in ("VIA", "LINE", "TRACK", "POUR", "ARC") and isinstance(net_name, str) and net_name:
                    out.nets.add(net_name)
    for comp_id, pads in pads_by_comp.items():
        comp = by_id.get(comp_id)
        if comp is None:
            out.issues.append(ParseIssue(project.name, 0, "PAD_NET_ORPHAN",
                                         f"PAD_NET references unknown component {comp_id}"))
            continue
        for pad in pads:
            comp.pads.append(PcbPad(comp.designator, pad.number, pad.net, comp_id))
        comp.pads.sort(key=lambda p: p.number)
    out.provenance = {
        "source": "file",
        "files": list(project.pcb_files),
        "components": len(out.components),
        "pads": len(out.pads()),
        "pads_with_net": sum(1 for p in out.pads() if p.net),
    }
    return out
