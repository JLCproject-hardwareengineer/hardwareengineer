"""Manufacturing & engineering exports: Gerber, Excellon drill, BOM, CPL, netlist.

Everything is derived from the in-memory design + routing result so the studio
can deliver a complete fabrication package (zip) without external tools.
"""

from __future__ import annotations

import csv
import datetime as _dt
import io
import json
import zipfile
from typing import Any

from . import jlc_library
from .layers import all_layer_names, gerber_layer_attrs, layer_count, layer_index, layer_name, pad_layers
from .model3d import build_mesh, build_scene, to_obj_text, to_stl_bytes


# ---------------------------------------------------------------------------
# Gerber RS-274X
# ---------------------------------------------------------------------------


def _gcoord(v: float) -> int:
    return int(round(v * 1_000_000))


class _Gerber:
    def __init__(self, name: str) -> None:
        self.name = name
        self.apertures: dict[tuple[Any, ...], int] = {}
        self.lines: list[str] = []
        self._cur_ap: int | None = None
        self._cur_xy: tuple[int, int] | None = None

    def _ap(self, spec: tuple[Any, ...]) -> int:
        if spec not in self.apertures:
            self.apertures[spec] = 10 + len(self.apertures)
        return self.apertures[spec]

    def _ap_spec(self, spec: tuple[Any, ...]) -> str:
        d = self.apertures[spec]
        kind = spec[0]
        if kind == "C":
            return f"%ADD{d}C,{spec[1]:.6f}*%"
        if kind == "R":
            return f"%ADD{d}R,{spec[1]:.6f}X{spec[2]:.6f}*%"
        return f"%ADD{d}O,{spec[1]:.6f}X{spec[2]:.6f}*%"

    def use(self, spec: tuple[Any, ...]) -> None:
        d = self._ap(spec)
        if self._cur_ap != d:
            self.lines.append(f"D{d}*")
            self._cur_ap = d

    def flash(self, spec: tuple[Any, ...], x: float, y: float) -> None:
        self.use(spec)
        self.lines.append(f"X{_gcoord(x)}Y{_gcoord(y)}D03*")
        self._cur_xy = (_gcoord(x), _gcoord(y))

    def line(self, spec: tuple[Any, ...], pts: list[list[float]] | list[tuple[float, float]]) -> None:
        if len(pts) < 2:
            return
        self.use(spec)
        x0, y0 = pts[0]
        self.lines.append(f"X{_gcoord(x0)}Y{_gcoord(y0)}D02*")
        for p in pts[1:]:
            self.lines.append(f"X{_gcoord(p[0])}Y{_gcoord(p[1])}D01*")
        self._cur_xy = (_gcoord(pts[-1][0]), _gcoord(pts[-1][1]))

    def render(self, func: str = "Copper,L1,Top") -> str:
        head = [
            f"G04 {self.name} - Hardware Agent Studio (JLCPCB / EasyEDA library) *",
            "%FSLAX46Y46*%",
            "%MOMM*%",
            "%LPD*%",
            f"G04 Layer {func}*",
            "%TF.FileFunction," + func + "*%",
        ]
        for spec in self.apertures:
            head.append(self._ap_spec(spec))
        return "\n".join(head + self.lines + ["M02*"]) + "\n"


def _pad_aperture(pad: dict[str, Any], inflate: float = 0.0) -> tuple[Any, ...]:
    w = float(pad["w"]) + 2 * inflate
    h = float(pad["h"]) + 2 * inflate
    shape = str(pad.get("shape") or "rect").lower()
    if shape == "ellipse" or (pad.get("drill") or 0) > 0 and abs(w - h) < 0.05:
        return ("C", round(max(w, h), 4))
    if shape == "oval":
        return ("O", round(w, 4), round(h, 4))
    return ("R", round(w, 4), round(h, 4))


def gerber_copper(design: dict[str, Any], routing: dict[str, Any], layer: str, title: str, layers: int | None = None) -> str:
    if layers is None:
        layers = int((routing.get("summary") or {}).get("layers") or 2)
    L = layer_count({"layers": layers})
    gb = _Gerber(f"{title} {layer} copper")
    # Pads on this layer (through-hole pads are flashed on every copper layer).
    for comp in design.get("components") or []:
        for pad in comp.get("pads_world") or []:
            pl = pad.get("layer") or "top"
            if layer not in pad_layers(pl, L):
                continue
            spec = _pad_aperture(pad)
            gb.flash(spec, float(pad["x"]), float(pad["y"]))
            if pad.get("drill"):
                gb.flash(("C", round(float(pad["drill"]), 4)), float(pad["x"]), float(pad["y"]))
    # Traces.
    for tr in routing.get("traces") or []:
        if tr.get("layer") != layer:
            continue
        w = round(float(tr.get("width") or 0.2), 4)
        pts = [[float(p[0]), float(p[1])] for p in tr.get("points") or []]
        gb.line(("C", w), pts)
    # Through-hole vias: copper land on every copper layer.
    for v in routing.get("vias") or []:
        gb.flash(("C", round(float(v.get("diameter") or 0.6), 4)), float(v["x"]), float(v["y"]))
    gb.lines.append("G04 vias and pads flashed*")
    idx = layer_index(layer, L)
    if idx is None:
        idx = 0
    _ext, func = gerber_layer_attrs(idx, L)
    return gb.render(func)


def gerber_mask(design: dict[str, Any], layer: str, title: str, inflate: float = 0.05) -> str:
    gb = _Gerber(f"{title} {layer} solder mask openings")
    for comp in design.get("components") or []:
        for pad in comp.get("pads_world") or []:
            pl = pad.get("layer") or "top"
            if pl != layer and pl != "multi":
                continue
            gb.flash(_pad_aperture(pad, inflate), float(pad["x"]), float(pad["y"]))
    func = "Soldermask,Top" if layer == "top" else "Soldermask,Bot"
    return gb.render(func)


def gerber_silkscreen(design: dict[str, Any], title: str) -> str:
    gb = _Gerber(f"{title} silkscreen")
    for comp in design.get("components") or []:
        body = comp.get("body_world") or {}
        if comp.get("role") == "hole":
            continue
        w = float(body.get("w") or 1.0) / 2.0
        d = float(body.get("d") or 1.0) / 2.0
        cx, cy = float(body.get("x") or comp["x"]), float(body.get("y") or comp["y"])
        if comp.get("role") in ("header_1x6", "header_1x8", "header_2x5"):
            # Outline around the pin field.
            pts = comp.get("pads_world") or []
            if pts:
                xs = [float(p["x"]) for p in pts]
                ys = [float(p["y"]) for p in pts]
                x0, x1, y0, y1 = min(xs) - 1.27, max(xs) + 1.27, min(ys) - 1.27, max(ys) + 1.27
                loop = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
                gb.line(("C", 0.15), loop)
            continue
        loop = [[cx - w, cy - d], [cx + w, cy - d], [cx + w, cy + d], [cx - w, cy + d], [cx - w, cy - d]]
        gb.line(("C", 0.12), loop)
    return gb.render("Legend,Top")


def gerber_outline(spec: dict[str, Any], title: str) -> str:
    W = float(spec.get("actual_width_mm") or spec.get("width_mm") or 60.0)
    H = float(spec.get("actual_height_mm") or spec.get("height_mm") or 40.0)
    gb = _Gerber(f"{title} board outline")
    gb.line(("C", 0.1), [[0, 0], [W, 0], [W, H], [0, H], [0, 0]])
    return gb.render("Profile,NP")


def excellon_drill(design: dict[str, Any], routing: dict[str, Any], title: str) -> str:
    tools: dict[float, list[tuple[float, float]]] = {}

    def add(dia: float, x: float, y: float) -> None:
        key = round(float(dia), 3)
        tools.setdefault(key, []).append((x, y))

    for comp in design.get("components") or []:
        for pad in comp.get("pads_world") or []:
            drill = float(pad.get("drill") or 0.0)
            if drill > 0:
                add(drill, float(pad["x"]), float(pad["y"]))
    seen_via: set[tuple[float, float]] = set()
    for v in routing.get("vias") or []:
        key = (round(float(v["x"]), 3), round(float(v["y"]), 3))
        if key in seen_via:
            continue
        seen_via.add(key)
        add(float(v.get("drill") or 0.3), key[0], key[1])

    lines = [
        f"M48; {title} drill file - Hardware Agent Studio",
        "METRIC,TZ",
    ]
    order = sorted(tools.keys())
    for i, dia in enumerate(order, start=1):
        lines.append(f"T{i}C{dia:.3f}")
    lines.append("%")
    lines.append("G90")
    lines.append("G05")
    for i, dia in enumerate(order, start=1):
        lines.append(f"T{i}")
        for x, y in tools[dia]:
            lines.append(f"X{x:.3f}Y{y:.3f}")
    lines.append("T0")
    lines.append("M30")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Tabular exports
# ---------------------------------------------------------------------------


def bom_csv(design: dict[str, Any]) -> str:
    rows = (design.get("bom") or {}).get("rows") or []
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "Item", "Qty", "Designators", "Value", "MPN", "Package", "Brand",
        "JLCPCB Part #", "Footprint Source", "Unit Price (CNY)", "Extended (CNY)",
        "Stock", "Datasheet", "LCSC URL",
    ])
    for i, r in enumerate(rows, start=1):
        w.writerow([
            i, r.get("qty"), " ".join(r.get("refs") or []), r.get("value") or "",
            r.get("mpn") or "", r.get("package") or "", r.get("brand") or "",
            r.get("part_code") or "", r.get("footprint_source") or "",
            f"{float(r.get('unit_price') or 0):.4f}", f"{float(r.get('extended_price') or 0):.4f}",
            r.get("stock") or 0, r.get("datasheet") or "", r.get("lcsc_url") or "",
        ])
    return buf.getvalue()


def cpl_csv(design: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
    for comp in design.get("components") or []:
        if comp.get("role") == "hole" or comp.get("bom_excluded"):
            continue
        w.writerow([
            comp["ref"], comp.get("value") or comp.get("mpn") or "", comp.get("footprint_name") or "",
            f"{float(comp['x']):.3f}", f"{float(comp['y']):.3f}", int(comp.get("rotation") or 0), "Top",
        ])
    return buf.getvalue()


def netlist_csv(design: dict[str, Any], routing: dict[str, Any] | None) -> str:
    stats = {int(k): v for k, v in ((routing or {}).get("net_stats") or {}).items()}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Net", "Class", "Width (mm)", "Pin Count", "Routed Pins", "Connections", "Routed", "Length (mm)", "Vias", "Pins"])
    for net in design.get("nets") or []:
        st = stats.get(int(net["id"]), {})
        pins = " ".join(f"{p['ref']}.{p['pad']}" for p in net.get("pins") or [])
        w.writerow([
            net["name"], net.get("class", "signal"), f"{float(net.get('width') or 0.2):.2f}",
            len(net.get("pins") or []), st.get("routed_pins", 0), st.get("connections", 0),
            st.get("routed_connections", 0), st.get("length_mm", 0.0), st.get("vias", 0), pins,
        ])
    return buf.getvalue()


def traces_json(routing: dict[str, Any]) -> str:
    payload = {
        "traces": routing.get("traces") or [],
        "vias": routing.get("vias") or [],
        "net_stats": routing.get("net_stats") or {},
        "unrouted": routing.get("unrouted") or [],
        "summary": routing.get("summary") or {},
    }
    return json.dumps(payload, ensure_ascii=False, indent=1)


def manifest_json(
    project_id: str,
    prompt: str,
    spec: dict[str, Any],
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    drc: dict[str, Any] | None,
    model_scene: dict[str, Any] | None,
) -> str:
    payload = {
        "generator": "Hardware Agent Studio (嘉立创硬件开发工作台)",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "project_id": project_id,
        "prompt": prompt,
        "spec": spec,
        "design": design,
        "routing": routing,
        "drc": drc,
        "model": {"board": (model_scene or {}).get("board"), "stats": (model_scene or {}).get("stats")},
        "library_attribution": jlc_library.JLC_ATTRIBUTION,
        "library_license": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }
    return json.dumps(payload, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# Full fabrication package
# ---------------------------------------------------------------------------


def gerber_zip(project_id: str, prompt: str, spec: dict[str, Any], design: dict[str, Any], routing: dict[str, Any]) -> bytes:
    title = str(spec.get("title") or spec.get("project_name") or "PCB").replace(" ", "_")[:40]
    prefix = f"{project_id[:8]}_{title}"
    L = layer_count(spec)
    copper_files: dict[str, str] = {}
    for idx in range(L):
        lname = layer_name(idx, L)
        ext, _func = gerber_layer_attrs(idx, L)
        copper_files[f"{prefix}.{ext}"] = gerber_copper(design, routing, lname, title, layers=L)
    files: dict[str, str | bytes] = {
        **copper_files,
        f"{prefix}.GTS": gerber_mask(design, "top", title),
        f"{prefix}.GBS": gerber_mask(design, "bottom", title),
        f"{prefix}.GTO": gerber_silkscreen(design, title),
        f"{prefix}.GKO": gerber_outline(spec, title),
        f"{prefix}.DRL": excellon_drill(design, routing, title),
        "BOM.csv": "\ufeff" + bom_csv(design),
        "CPL.csv": "\ufeff" + cpl_csv(design),
        "Netlist.csv": "\ufeff" + netlist_csv(design, routing),
        "Manifest.json": manifest_json(project_id, prompt, spec, design, routing, None, None),
        "README.txt": (
            "Hardware Agent Studio - fabrication package\r\n"
            f"Project: {title} ({project_id})\r\n"
            f"Board: {spec.get('actual_width_mm')} x {spec.get('actual_height_mm')} mm, {spec.get('layers')} layers, {spec.get('thickness_mm')} mm\r\n"
            f"Routing: {routing.get('summary', {}).get('routed_connections')}/{routing.get('summary', {}).get('total_connections')} connections, "
            f"{routing.get('summary', {}).get('via_count')} vias\r\n"
            f"Layers: {', '.join(gerber_layer_attrs(i, L)[0] for i in range(L))} copper, GTS/GBS solder mask, GTO silkscreen, GKO outline, DRL Excellon drill\r\n"
            f"Copper stackup: {L} layers (through-hole vias, inner layers routed as signal layers)\r\n"
            "Component data source: " + jlc_library.JLC_ATTRIBUTION + "\r\n"
            "License: " + jlc_library.EASYEDA_LICENSE_FALLBACK + "\r\n"
        ),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def stl_bytes(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any], include_components: bool = True) -> bytes:
    tris = build_mesh(design, routing, spec, include_components=include_components)
    return to_stl_bytes(tris)


def obj_text(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any], include_components: bool = True) -> str:
    tris = build_mesh(design, routing, spec, include_components=include_components)
    return to_obj_text(tris)


def scene_json(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any]) -> dict[str, Any]:
    return build_scene(design, routing, spec)
