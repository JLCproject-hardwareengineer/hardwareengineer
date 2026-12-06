"""Live snapshots: read the state of the open EasyEDA Pro window through the bridge.

Read-only by construction: every snippet below only calls getters (getAll, getState_*, checkDetailed, getBomFile).
The same connectivity resolver and audit rules are used as for files, so live and file results differ only by
their data source. Every API is feature-probed (typeof checks) and missing capabilities become warnings.
"""

from __future__ import annotations

import time
from typing import Any

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..eprj.bom import parse_bom_text
from ..eprj.connectivity import FlagGeom, PinGeom, SegmentGeom, resolve
from ..i18n import tr
from ..models import PcbComponent, PcbDoc, PcbPad, SchComponent, SchematicDoc, SchPin, Snapshot
from .normalize import natural_key

SCHEMATIC_JS = """
const comps = await eda.sch_PrimitiveComponent.getAll();
const out = [];
for (const c of comps) {
  const id = c.getState_PrimitiveId();
  const designator = typeof c.getState_Designator === 'function' ? c.getState_Designator() : null;
  const net = typeof c.getState_Net === 'function' ? c.getState_Net() : null;
  const other = typeof c.getState_OtherProperty === 'function' ? (c.getState_OtherProperty() || {}) : {};
  const fp = typeof c.getState_Footprint === 'function' ? c.getState_Footprint() : null;
  const pinsRaw = (await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id)) || [];
  const pins = pinsRaw.map(p => ({
    number: p.getState_PinNumber ? p.getState_PinNumber() : null,
    name: p.getState_PinName ? p.getState_PinName() : null,
    x: p.getState_X(), y: p.getState_Y(),
    nc: p.getState_NoConnected ? !!p.getState_NoConnected() : false,
    primitiveId: p.getState_PrimitiveId ? p.getState_PrimitiveId() : null,
  }));
  out.push({
    id, designator, net, pins,
    name: typeof c.getState_Name === 'function' ? c.getState_Name() : null,
    manufacturer: typeof c.getState_Manufacturer === 'function' ? c.getState_Manufacturer() : null,
    manufacturerId: typeof c.getState_ManufacturerId === 'function' ? c.getState_ManufacturerId() : null,
    supplierId: other['Supplier Part'] || other['LCSC Part'] || null,
    value: other['Value'] || null,
    footprint: fp ? fp.name || null : null,
    addIntoBom: typeof c.getState_AddIntoBom === 'function' ? c.getState_AddIntoBom() : null,
  });
}
const wires = await eda.sch_PrimitiveWire.getAll();
const segments = wires.map(w => ({
  id: w.getState_PrimitiveId(), net: typeof w.getState_Net === 'function' ? (w.getState_Net() || null) : null,
  line: w.getState_Line(),
}));
return { components: out, wires: segments };
"""

PCB_JS = """
const comps = await eda.pcb_PrimitiveComponent.getAll();
const out = [];
for (const c of comps) {
  const id = c.getState_PrimitiveId();
  const fp = typeof c.getState_Footprint === 'function' ? c.getState_Footprint() : null;
  const pads = (await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id)) || [];
  out.push({
    id,
    designator: typeof c.getState_Designator === 'function' ? c.getState_Designator() : null,
    footprint: fp ? fp.name || null : null,
    pads: pads.map(p => ({
      number: p.getState_PadNumber ? p.getState_PadNumber() : null,
      net: p.getState_Net ? (p.getState_Net() || null) : null,
      primitiveId: p.getState_PrimitiveId ? p.getState_PrimitiveId() : null,
    })),
  });
}
const nets = await eda.pcb_Net.getAllNetsName();
return { components: out, nets };
"""

DRC_JS = """
let result;
try {
  const drc = await eda.pcb_Drc.checkDetailed();
  result = {
    state: drc.state ?? null, failedItems: drc.failedItems ?? null, totalCount: drc.totalCount ?? null,
    violations: (drc.violations || []).slice(0, 500).map(v => ({
      globalIndex: v.globalIndex ?? null, explanation: v.explanation ?? null,
      clearance: v.clearance ?? null, minDistance: v.minDistance ?? null,
    })),
  };
} catch (err) {
  result = { error: String(err && err.message ? err.message : err) };
}
return result;
"""

BOM_JS = """
let csv = null;
try {
  const file = await eda.sch_ManufactureData.getBomFile('hw-audit-bom', 'csv');
  csv = file ? await file.text() : null;
} catch (err) {
  csv = null;
}
return { bomCsv: csv };
"""

PROBE_JS = """
const has = (ns, fn) => !!(eda[ns] && typeof eda[ns][fn] === 'function');
const checks = {
  'dmt_Project.getCurrentProjectInfo': has('dmt_Project', 'getCurrentProjectInfo'),
  'sch_PrimitiveComponent.getAll': has('sch_PrimitiveComponent', 'getAll'),
  'sch_PrimitiveComponent.getAllPinsByPrimitiveId': has('sch_PrimitiveComponent', 'getAllPinsByPrimitiveId'),
  'sch_PrimitiveWire.getAll': has('sch_PrimitiveWire', 'getAll'),
  'pcb_PrimitiveComponent.getAll': has('pcb_PrimitiveComponent', 'getAll'),
  'pcb_PrimitiveComponent.getAllPinsByPrimitiveId': has('pcb_PrimitiveComponent', 'getAllPinsByPrimitiveId'),
  'pcb_Net.getAllNetsName': has('pcb_Net', 'getAllNetsName'),
  'pcb_Drc.checkDetailed': has('pcb_Drc', 'checkDetailed'),
  'pcb_Drc.getCurrentRuleConfiguration': has('pcb_Drc', 'getCurrentRuleConfiguration'),
  'pcb_Drc.getCurrentRuleConfigurationName': has('pcb_Drc', 'getCurrentRuleConfigurationName'),
  'pcb_PrimitiveLine.get': has('pcb_PrimitiveLine', 'get'),
  'pcb_PrimitiveLine.modify': has('pcb_PrimitiveLine', 'modify'),
  'sch_ManufactureData.getBomFile': has('sch_ManufactureData', 'getBomFile'),
  'sch_PrimitivePin.modify': has('sch_PrimitivePin', 'modify'),
  'pcb_PrimitivePad.get': has('pcb_PrimitivePad', 'get'),
  'lib_Device.search': has('lib_Device', 'search'),
  'lib_Device.getByLcscIds': has('lib_Device', 'getByLcscIds'),
  'lib_Device.get': has('lib_Device', 'get'),
  'lib_Device.copy': has('lib_Device', 'copy'),
  'sch_PrimitiveComponent.create': has('sch_PrimitiveComponent', 'create'),
  'sch_PrimitiveComponent.modify': has('sch_PrimitiveComponent', 'modify'),
  'sch_PrimitiveComponent.get': has('sch_PrimitiveComponent', 'get'),
  'sch_PrimitiveComponent.delete': has('sch_PrimitiveComponent', 'delete'),
  'sch_PrimitiveComponent.createNetFlag': has('sch_PrimitiveComponent', 'createNetFlag'),
  'sch_PrimitiveComponent.createNetPort': has('sch_PrimitiveComponent', 'createNetPort'),
  'sch_PrimitiveWire.create': has('sch_PrimitiveWire', 'create'),
  'sch_PrimitiveWire.delete': has('sch_PrimitiveWire', 'delete'),
  'pcb_Document.autoRouting': has('pcb_Document', 'autoRouting'),
  'sys_Environment.getApiVersion': has('sys_Environment', 'getApiVersion'),
  'sys_Environment.getEditorCurrentVersion': has('sys_Environment', 'getEditorCurrentVersion'),
  'sys_IFrame.openIFrame': has('sys_IFrame', 'openIFrame'),
  'sys_IFrame.isIFrameAlreadyExist': has('sys_IFrame', 'isIFrameAlreadyExist'),
  'sys_IFrame.closeIFrame': has('sys_IFrame', 'closeIFrame'),
};
return { checks, namespaces: Object.keys(eda).filter(k => /^(sch|pcb|lib|dmt|sys)_/.test(k)).sort() };
"""


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _segments(wire: dict[str, Any]) -> list[SegmentGeom]:
    line = wire.get("line") or []
    net = wire.get("net") or None
    wid = str(wire.get("id") or "")
    points: list[tuple[float, float]] = []
    if line and isinstance(line[0], (list, tuple)):
        points = [(_float(p[0]), _float(p[1])) for p in line if len(p) >= 2]
    else:
        points = [(_float(line[i]), _float(line[i + 1])) for i in range(0, len(line) - 1, 2)]
    return [SegmentGeom(a[0], a[1], b[0], b[1], net, wid) for a, b in zip(points, points[1:])]


def _schematic(raw: dict[str, Any], endpoint: BridgeEndpoint, read_at: float, warnings: list[dict[str, Any]]) -> SchematicDoc:
    comps = raw.get("components") or []
    pins: list[PinGeom] = []
    flags: list[FlagGeom] = []
    comp_by_id: dict[str, dict[str, Any]] = {}
    for comp in comps:
        cid = str(comp.get("id"))
        comp_by_id[cid] = comp
        designator = comp.get("designator") or None
        if not designator and comp.get("net"):
            for pin in comp.get("pins") or []:
                flags.append(FlagGeom(str(comp["net"]), _float(pin.get("x")), _float(pin.get("y")), cid))
            continue
        if not designator:
            continue
        for pin in comp.get("pins") or []:
            number = str(pin.get("number") or "?")
            pins.append(PinGeom(cid, designator, number, _float(pin.get("x")), _float(pin.get("y")),
                                bool(pin.get("nc"))))
    segments: list[SegmentGeom] = []
    for wire in raw.get("wires") or []:
        segments.extend(_segments(wire))
    conn = resolve(pins, segments, flags)
    doc = SchematicDoc(name=str(endpoint.project_name or "live"))
    for comp in comps:
        designator = comp.get("designator") or None
        if not designator:
            continue
        cid = str(comp.get("id"))
        owner = doc.components.get(designator)
        if owner is None:
            owner = SchComponent(
                component_id=cid, designator=designator, value=comp.get("value") or comp.get("name") or None,
                footprint=comp.get("footprint") or None, mpn=comp.get("manufacturerId") or None,
                lcsc=comp.get("supplierId") or None, sheet="live", device_uuid=None, symbol_uuid=None,
                attrs={"name": str(comp.get("name") or ""), "manufacturer": str(comp.get("manufacturer") or "")})
            doc.components[designator] = owner
        elif owner.component_id != cid and designator not in doc.duplicate_designators:
            doc.duplicate_designators.append(designator)
        for pin in comp.get("pins") or []:
            number = str(pin.get("number") or "?")
            net = conn.pin_nets.get((cid, number))
            owner.pins.append(SchPin(designator, number, pin.get("name"), net, bool(pin.get("nc")),
                                     _float(pin.get("x")), _float(pin.get("y")), cid, f"{cid}:{number}"))
    for name, members in conn.nets.items():
        doc.nets.setdefault(name, []).extend(members)
    for name in doc.nets:
        doc.nets[name] = sorted(set(doc.nets[name]))
    for flag in flags:
        doc.net_flags.append({"name": flag.name, "sheet": "live", "x": flag.x, "y": flag.y})
    for conflict in conn.conflicts:
        doc.conflicts.append({**conflict, "sheet": "live"})
    doc.provenance = {"source": "live", "endpoint": endpoint.to_dict(), "read_at": read_at,
                      "components": len(doc.components), "pins": len(pins), "segments": len(segments),
                      "transform": "eda_native_coordinates"}
    if not comps:
        warnings.append(tr("live.warning.no_schematic_components"))
    return doc


def _pcb(raw: dict[str, Any], endpoint: BridgeEndpoint, read_at: float) -> PcbDoc:
    doc = PcbDoc(name=str(endpoint.project_name or "live"))
    for comp in raw.get("components") or []:
        designator = comp.get("designator") or None
        if not designator:
            continue
        pcb_comp = PcbComponent(component_id=str(comp.get("id")), designator=designator,
                                footprint=comp.get("footprint") or None)
        for pad in comp.get("pads") or []:
            net = pad.get("net") or None
            pcb_comp.pads.append(PcbPad(designator, str(pad.get("number") or "?"), net, pcb_comp.component_id,
                                        pad.get("primitiveId") or None))
            if net:
                doc.nets.add(str(net))
        pcb_comp.pads.sort(key=lambda p: natural_key(p.number))
        doc.components[designator] = pcb_comp
    for net in raw.get("nets") or []:
        if isinstance(net, str) and net:
            doc.nets.add(net)
    doc.provenance = {"source": "live", "endpoint": endpoint.to_dict(), "read_at": read_at,
                      "components": len(doc.components), "pads": len(doc.pads())}
    return doc


def snapshot_live(client: BridgeClient, endpoint: BridgeEndpoint | None = None, *, include_bom: bool = True,
                  bom_text: str | None = None) -> Snapshot:
    target = endpoint or client._select(None)
    read_at = time.time()
    warnings: list[dict[str, Any]] = []
    project = client.execute("const i = await eda.dmt_Project.getCurrentProjectInfo();"
                             "return { name: i ? (i.friendlyName ?? i.name ?? null) : null, "
                             "uuid: i ? (i.uuid ?? null) : null };", target)
    target.project_name = project.get("name")
    sch_raw = client.execute(SCHEMATIC_JS, target)
    pcb_raw = client.execute(PCB_JS, target)
    schematic = _schematic(sch_raw, target, read_at, warnings)
    pcb = _pcb(pcb_raw, target, read_at)
    bom = None
    bom_source = None
    if bom_text is not None:
        bom = parse_bom_text(bom_text, "live-bom.csv")
        bom_source = "live"
    elif include_bom:
        try:
            bom_reply = client.execute(BOM_JS, target, timeout=30)
            if bom_reply.get("bomCsv"):
                bom = parse_bom_text(str(bom_reply["bomCsv"]), "live-bom.csv")
                bom_source = "live"
            else:
                warnings.append(tr("live.warning.bom_unavailable"))
        except Exception as exc:  # noqa: BLE001 - reported as a warning, never fatal
            warnings.append(tr("live.warning.bom_failed", reason=str(exc)[:160]))
    warnings.append(tr("live.warning.variants_unavailable"))
    return Snapshot(
        schematic=schematic,
        pcb=pcb,
        bom=bom,
        variants=[],
        rules=[],
        project={"name": target.project_name or "live", "path": None, "format": "live",
                 "schematic_files": [], "pcb_files": [], "rules_files": [], "variant_files": [],
                 "endpoint": target.to_dict()},
        provenance={"schematic": "live", "pcb": "live", "bom": bom_source, "variants": None, "rules": None,
                    "channel": "live", "endpoint": target.to_dict(), "read_at": read_at},
        issues=[],
    ), warnings


def live_drc(client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    return client.execute(DRC_JS, endpoint, timeout=60)


def probe_capabilities(client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    return client.execute(PROBE_JS, endpoint)
