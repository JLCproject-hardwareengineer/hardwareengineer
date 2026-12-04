"""Parse EasyEDA Pro schematic sheets (.esch2) into a SchematicDoc.

Layout learned from the official eprj3 example (see docs/eprj3-format.md):
- SYMBOL documents hold PIN records (x, y in symbol space) with Pin Number / Pin Name ATTR children.
- SCH_PAGE documents hold COMPONENT records (x, y, rotation, isMirror, partId) with ATTR children such as
  Designator, Symbol, Device, Footprint. Global net flags carry a "Global Net Name" attribute.
- Wires are WIRE records; their geometry is LINE records whose lineGroup equals the WIRE id; the net name is a
  NET attribute on the WIRE (often empty; geometry plus flags then decide the net).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ..models import ParseIssue, SchComponent, SchematicDoc, SchPin
from .connectivity import FlagGeom, PinGeom, SegmentGeom, resolve
from .project import ProjectInfo
from .records import Document, attributes_by_parent, parse_text

ROTATION_CONVENTION = "screen_ccw"
NET_FLAG_KEY = "Global Net Name"
<<<<<<< HEAD
NET_PORT_TAGS = ("网络端口", "网络标签", "net port", "netport", "net label", "netlabel")
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
FOOTPRINT_KEYS = ("Footprint",)
VALUE_KEYS = ("Value",)
MPN_KEYS = ("Manufacturer Part", "Manufacturer Part Number", "Part Number", "MPN")
LCSC_KEYS = ("Supplier Part", "LCSC Part", "LCSC Part #", "Supplier Part Number", "LCSC")
PIN_NUMBER_KEYS = ("Pin Number", "NUMBER")
PIN_NAME_KEYS = ("Pin Name", "NAME")
NC_TYPE_VALUES = {"nc", "no connect", "noconnect", "not connected", "unconnected"}


@dataclass
class _Symbol:
    uuid: str
    title: str
    pins: list[dict[str, Any]] = field(default_factory=list)


def transform_point(px: float, py: float, cx: float, cy: float, rot_deg: float, mirror: bool) -> tuple[float, float]:
    """Symbol-space pin -> sheet coordinates: rotate (visual CCW on a Y-down canvas), mirror X, translate."""
    th = math.radians(rot_deg)
    c, s = math.cos(th), math.sin(th)
    x = px * c + py * s
    y = -px * s + py * c
    if mirror:
        x = -x
    return round(x + cx, 6), round(y + cy, 6)


def _first(attrs: dict[str, str], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = attrs.get(key)
        if value not in (None, ""):
            return value
    return None


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _attr_footprint(data: dict[str, Any]) -> str | None:
    attrs = data.get("attrs")
    if isinstance(attrs, dict) and attrs.get("FootprintName"):
        return str(attrs["FootprintName"])
    return None


<<<<<<< HEAD
def _symbols(docs_by_file: dict[str, list[Document]]) -> tuple[dict[str, _Symbol], dict[str, str],
                                                                  dict[str, dict[str, Any]]]:
    symbols: dict[str, _Symbol] = {}
    devices: dict[str, str] = {}
    device_info: dict[str, dict[str, Any]] = {}
=======
def _symbols(docs_by_file: dict[str, list[Document]]) -> tuple[dict[str, _Symbol], dict[str, str]]:
    symbols: dict[str, _Symbol] = {}
    devices: dict[str, str] = {}
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    for docs in docs_by_file.values():
        for doc in docs:
            if doc.doc_type == "DEVICE" and doc.uuid:
                devices[doc.uuid] = doc.title
<<<<<<< HEAD
                tags = doc.meta.get("tags") if isinstance(doc.meta.get("tags"), list) else []
                device_info[doc.uuid] = {
                    "title": doc.title,
                    "tags": [str(tag).lower() for tag in tags],
                    "attributes": doc.meta.get("attributes") if isinstance(doc.meta.get("attributes"), dict) else {},
                }
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
            if doc.doc_type != "SYMBOL" or not doc.uuid:
                continue
            attrs = attributes_by_parent(doc.records)
            sym = _Symbol(uuid=doc.uuid, title=doc.title)
            for rec in doc.of_type("PIN"):
                pa = attrs.get(rec.id, {})
                number = _first(pa, PIN_NUMBER_KEYS) or str(rec.data.get("number") or "")
                name = _first(pa, PIN_NAME_KEYS)
                pin_type = (pa.get("Pin Type") or "").strip().lower()
                nc = bool(rec.data.get("noConnected")) or pin_type in NC_TYPE_VALUES
                sym.pins.append({
                    "id": rec.id, "x": _num(rec.data.get("x")), "y": _num(rec.data.get("y")),
                    "number": number, "name": name, "part": str(rec.data.get("partId") or ""), "nc": nc,
                })
            symbols[doc.uuid] = sym
<<<<<<< HEAD
    return symbols, devices, device_info


def _is_net_port(info: dict[str, Any] | None) -> bool:
    if not info:
        return False
    title = str(info.get("title") or "").lower()
    tags = info.get("tags") or []
    return (any(marker in title for marker in NET_PORT_TAGS)
            or any(any(marker in str(tag) for marker in NET_PORT_TAGS) for tag in tags))
=======
    return symbols, devices
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f


def _segments(doc: Document) -> dict[str, list[SegmentGeom]]:
    wires = {rec.id: rec for rec in doc.of_type("WIRE")}
    out: dict[str, list[SegmentGeom]] = {wid: [] for wid in wires}
    for rec in doc.of_type("LINE"):
        group = str(rec.data.get("lineGroup") or "")
        if group in out:
            out[group].append(SegmentGeom(
                _num(rec.data.get("startX")), _num(rec.data.get("startY")),
                _num(rec.data.get("endX")), _num(rec.data.get("endY")), None, group))
    return out


def parse_schematic(project: ProjectInfo) -> SchematicDoc:
    doc_out = SchematicDoc(name=project.name)
    docs_by_file: dict[str, list[Document]] = {}
    for rel in project.schematic_files:
        docs, issues = parse_text(project.source.read_text(rel), rel)
        docs_by_file[rel] = docs
        doc_out.issues.extend(issues)
<<<<<<< HEAD
    symbols, devices, device_info = _symbols(docs_by_file)
=======
    symbols, devices = _symbols(docs_by_file)
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f

    skipped = 0
    unresolved: list[str] = []
    global_nets: dict[str, list[tuple[str, str]]] = {}
    pin_count = 0
    segment_count = 0
<<<<<<< HEAD
    net_port_count = 0
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    component_seen: dict[str, int] = {}

    for rel, docs in docs_by_file.items():
        for doc in docs:
            if doc.doc_type != "SCH_PAGE":
                continue
            sheet = doc.title or rel
            attrs = attributes_by_parent(doc.records)
            wire_attr = {wid: attrs.get(wid, {}).get("NET", "") for wid in (r.id for r in doc.of_type("WIRE"))}
            segments_by_wire = _segments(doc)
            segments: list[SegmentGeom] = []
            for wid, segs in segments_by_wire.items():
                net = wire_attr.get(wid) or None
                segments.extend(SegmentGeom(s.x1, s.y1, s.x2, s.y2, net, wid) for s in segs)
            segment_count += len(segments)

            pins: list[PinGeom] = []
            flags: list[FlagGeom] = []
            by_comp: dict[str, SchComponent] = {}
            for rec in doc.of_type("COMPONENT"):
                a = attrs.get(rec.id, {})
                designator = a.get("Designator") or None
                flag_name = a.get(NET_FLAG_KEY) or None
<<<<<<< HEAD
                if not flag_name and not designator:
                    device_uuid = a.get("Device") or None
                    if _is_net_port(device_info.get(device_uuid or "")):
                        flag_name = a.get("Name") or None
                        if flag_name:
                            net_port_count += 1
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
                if not designator and not flag_name:
                    skipped += 1
                    continue
                sym_uuid = a.get("Symbol") or None
                sym = symbols.get(sym_uuid or "")
                cx, cy = _num(rec.data.get("x")), _num(rec.data.get("y"))
                rot = _num(rec.data.get("rotation"))
                mirror = bool(rec.data.get("isMirror"))
                part = str(rec.data.get("partId") or "")
                if flag_name:
                    anchors = [transform_point(p["x"], p["y"], cx, cy, rot, mirror) for p in (sym.pins if sym else [])
                               if not p["part"] or not part or p["part"] == part]
                    if not anchors:
                        anchors = [(cx, cy)]
                    for ax, ay in anchors:
                        flags.append(FlagGeom(str(flag_name), ax, ay, rec.id))
                    continue
                if designator:
                    component_seen[designator] = component_seen.get(designator, 0) + 1
                if sym_uuid and sym is None:
                    unresolved.append(str(designator))
                for pin in (sym.pins if sym else []):
                    if pin["part"] and part and pin["part"] != part:
                        continue
                    ax, ay = transform_point(pin["x"], pin["y"], cx, cy, rot, mirror)
                    pins.append(PinGeom(rec.id, designator, pin["number"] or "?", ax, ay, pin["nc"]))
                    pin_count += 1
                cdev = a.get("Device")
                comp_obj = SchComponent(
                    component_id=rec.id, designator=designator,
                    value=_first(a, VALUE_KEYS), footprint=_first(a, FOOTPRINT_KEYS) or _attr_footprint(rec.data),
                    mpn=_first(a, MPN_KEYS), lcsc=_first(a, LCSC_KEYS), sheet=sheet,
                    device_uuid=cdev, symbol_uuid=sym_uuid,
                    attrs={**a, "_device_title": devices.get(cdev or "", "")},
                )
                by_comp.setdefault(rec.id, comp_obj)
                doc_out.components.setdefault(designator, comp_obj)

            conn = resolve(pins, segments, flags)
            for name, members in conn.nets.items():
                global_nets.setdefault(name, []).extend(members)
            for f in flags:
                doc_out.net_flags.append({"name": f.name, "sheet": sheet, "x": f.x, "y": f.y})
            for conflict in conn.conflicts:
                doc_out.conflicts.append({**conflict, "sheet": sheet})
            for pin in pins:
                owner = by_comp.get(pin.component_id)
                if owner is None:
                    continue
                net = conn.pin_nets.get((pin.component_id, pin.number))
                owner.pins.append(SchPin(pin.designator or "", pin.number, None, net, pin.nc,
                                         pin.x, pin.y, pin.component_id, f"{pin.component_id}:{pin.number}"))

    for name in global_nets:
        global_nets[name] = sorted(set(global_nets[name]))
    doc_out.nets = global_nets
    doc_out.duplicate_designators = sorted(k for k, v in component_seen.items() if v > 1)
    for comp in doc_out.components.values():
        for pin in comp.pins:
            if pin.name is None:
                sym = symbols.get(comp.symbol_uuid or "")
                if sym:
                    match = next((p for p in sym.pins if p["number"] == pin.number), None)
                    if match:
                        pin.name = match.get("name")
    doc_out.provenance = {
        "source": "file",
        "transform": ROTATION_CONVENTION,
        "files": list(docs_by_file),
        "symbols": len(symbols),
        "pins": pin_count,
        "segments": segment_count,
        "flags": len(doc_out.net_flags),
<<<<<<< HEAD
        "net_ports": net_port_count,
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
        "non_electrical_skipped": skipped,
        "unresolved_symbols": sorted(set(unresolved)),
    }
    return doc_out
