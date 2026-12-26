"""Design-rule check (DRC) for a routed board.

All checks use exact 2D geometry (capsules for traces, rounded rectangles for
pads, circles for vias) instead of the routing grid, so the report reflects the
manufacturing data that would actually be exported.
"""

from __future__ import annotations

import math
from typing import Any

from .layers import all_layer_names, layer_count, pad_layers

EPS = 1e-6


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _point_rect_dist(px: float, py: float, r: tuple[float, float, float, float]) -> float:
    dx = r[0] - px if px < r[0] else (px - r[2] if px > r[2] else 0.0)
    dy = r[1] - py if py < r[1] else (py - r[3] if py > r[3] else 0.0)
    return math.hypot(dx, dy)


def _seg_point_dist(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> float:
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    if l2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = _clamp(((px - ax) * vx + (py - ay) * vy) / l2, 0.0, 1.0)
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _seg_rect_dist(ax: float, ay: float, bx: float, by: float, r: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = r
    if x0 <= ax <= x1 and y0 <= ay <= y1:
        return 0.0
    if x0 <= bx <= x1 and y0 <= by <= y1:
        return 0.0
    # Segment crossing any rectangle edge?
    edges = (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x1, y1, x0, y1),
        (x0, y1, x0, y0),
    )
    if x1 >= min(ax, bx) and x0 <= max(ax, bx) and y1 >= min(ay, by) and y0 <= max(ay, by):
        for ex0, ey0, ex1, ey1 in edges:
            if _seg_intersect(ax, ay, bx, by, ex0, ey0, ex1, ey1):
                return 0.0
    best = min(_point_rect_dist(ax, ay, r), _point_rect_dist(bx, by, r))
    for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        d = _seg_point_dist(ax, ay, bx, by, cx, cy)
        if d < best:
            best = d
    return best


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_seg(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return min(ax, bx) - EPS <= px <= max(ax, bx) + EPS and min(ay, by) - EPS <= py <= max(ay, by) + EPS


def _seg_intersect(ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float) -> bool:
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if (o1 > EPS and o2 < -EPS or o1 < -EPS and o2 > EPS) and (o3 > EPS and o4 < -EPS or o3 < -EPS and o4 > EPS):
        return True
    if abs(o1) <= EPS and _on_seg(ax, ay, bx, by, cx, cy):
        return True
    if abs(o2) <= EPS and _on_seg(ax, ay, bx, by, dx, dy):
        return True
    if abs(o3) <= EPS and _on_seg(cx, cy, dx, dy, ax, ay):
        return True
    if abs(o4) <= EPS and _on_seg(cx, cy, dx, dy, bx, by):
        return True
    return False


def _seg_seg_dist(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> float:
    if _seg_intersect(ax, ay, bx, by, cx, cy, dx, dy):
        return 0.0
    return min(
        _seg_point_dist(ax, ay, bx, by, cx, cy),
        _seg_point_dist(ax, ay, bx, by, dx, dy),
        _seg_point_dist(cx, cy, dx, dy, ax, ay),
        _seg_point_dist(cx, cy, dx, dy, bx, by),
    )


def _rect_rect_dist(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    dx = a[0] - b[2] if a[0] > b[2] else (b[0] - a[2] if b[0] > a[2] else 0.0)
    dy = a[1] - b[3] if a[1] > b[3] else (b[1] - a[3] if b[1] > a[3] else 0.0)
    return math.hypot(dx, dy)


def _bbox_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


# ---------------------------------------------------------------------------
# Scene extraction
# ---------------------------------------------------------------------------


def _pad_shape(pad: dict[str, Any]) -> tuple[tuple[float, float, float, float], float]:
    """Return (core rectangle, corner radius) so pad = core rect dilated by radius."""
    x, y = float(pad["x"]), float(pad["y"])
    w, h = float(pad["w"]), float(pad["h"])
    x0, x1 = x - w / 2.0, x + w / 2.0
    y0, y1 = y - h / 2.0, y + h / 2.0
    shape = str(pad.get("shape") or "rect").lower()
    if shape in ("oval", "ellipse") or (pad.get("drill") or 0) > 0:
        r = min(w, h) / 2.0
        if shape == "ellipse" and abs(w - h) > 0.3:
            # Stretched ellipse: approximate with stadium (slightly conservative).
            pass
        return (x0 + r, y0 + r, x1 - r, y1 - r), r
    return (x0, y0, x1, y1), 0.0


class _Scene:
    def __init__(self, design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any]) -> None:
        self.spec = spec
        self.W = float(spec.get("actual_width_mm") or spec.get("width_mm") or 60.0)
        self.H = float(spec.get("actual_height_mm") or spec.get("height_mm") or 40.0)
        self.layers = layer_count(spec)
        self.layer_names = all_layer_names(self.layers)
        self.nets = {int(n["id"]): n["name"] for n in design.get("nets") or []}
        self.pads: list[dict[str, Any]] = []
        self.traces: list[dict[str, Any]] = []  # segments
        self.vias: list[dict[str, Any]] = []
        self._extract_pads(design)
        if routing:
            self._extract_traces(routing.get("traces") or [])
            self._extract_vias(routing.get("vias") or [])

    def net_name(self, net_id: Any) -> str:
        try:
            return self.nets.get(int(net_id), str(net_id))
        except (TypeError, ValueError):
            return str(net_id)

    def _extract_pads(self, design: dict[str, Any]) -> None:
        for comp in design.get("components") or []:
            ref = comp["ref"]
            pin_net = {str(p.get("num")): p.get("net") for p in comp.get("pins") or []}
            for pad in comp.get("pads_world") or []:
                num = str(pad.get("num"))
                net = pin_net.get(num)
                net_id = 0
                if net:
                    for n in design.get("nets") or []:
                        if n["name"] == net:
                            net_id = int(n["id"])
                            break
                layer_attr = pad.get("layer") or "top"
                # Through-hole pads exist on every copper layer (2/4/6/8).
                layers = tuple(pad_layers(layer_attr, self.layers))
                core, r = _pad_shape(pad)
                x0, y0, x1, y1 = core
                self.pads.append({
                    "ref": ref,
                    "num": num,
                    "net_id": net_id,
                    "net": net or "",
                    "layers": layers,
                    "core": core,
                    "r": r,
                    "x": float(pad["x"]),
                    "y": float(pad["y"]),
                    "w": float(pad["w"]),
                    "h": float(pad["h"]),
                    "bbox": (x0 - r, y0 - r, x1 + r, y1 + r),
                    "mechanical": bool(pad.get("mechanical")) or comp.get("role") == "hole",
                })

    def _extract_traces(self, traces: list[dict[str, Any]]) -> None:
        for tr in traces:
            pts = tr.get("points") or []
            w = float(tr.get("width") or 0.2)
            layer = str(tr.get("layer") or "top")
            net = tr.get("net") or self.net_name(tr.get("net_id"))
            net_id = int(tr.get("net_id") or 0)
            for a, b in zip(pts, pts[1:]):
                ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
                if abs(ax - bx) < 1e-9 and abs(ay - by) < 1e-9:
                    continue
                hw = w / 2.0
                self.traces.append({
                    "net": net,
                    "net_id": net_id,
                    "layer": layer,
                    "width": w,
                    "ax": ax, "ay": ay, "bx": bx, "by": by,
                    "fanout": bool(tr.get("fanout")),
                    "length_mm": round(math.hypot(bx - ax, by - ay), 3),
                    "bbox": (min(ax, bx) - hw, min(ay, by) - hw, max(ax, bx) + hw, max(ay, by) + hw),
                })

    def _extract_vias(self, vias: list[dict[str, Any]]) -> None:
        for v in vias:
            x, y = float(v["x"]), float(v["y"])
            d = float(v.get("diameter") or 0.6)
            drill = float(v.get("drill") or 0.3)
            self.vias.append({
                "net": v.get("net") or self.net_name(v.get("net_id")),
                "net_id": int(v.get("net_id") or 0),
                "x": x, "y": y, "r": d / 2.0, "diameter": d, "drill": drill,
                "fanout": bool(v.get("fanout")),
                "bbox": (x - d / 2.0, y - d / 2.0, x + d / 2.0, y + d / 2.0),
            })


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_drc(
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    spec: dict[str, Any],
    limit: int = 60,
) -> dict[str, Any]:
    """Check clearance, edge, width, via and connectivity rules.

    Returns ``{"clean": bool, "violation_count": int, "violations": [...],
    "counts_by_rule": {...}, "rules": {...}, "checked": {...}, "unrouted": [...]}``.
    """
    scn = _Scene(design, routing, spec)
    clear = float(spec.get("min_clearance_mm") or 0.2)
    edge = float(spec.get("edge_clearance_mm") or 0.5)
    min_track = float(spec.get("min_track_mm") or 0.15)
    min_via_d = 0.4
    min_ring = 0.1
    min_drill = 0.2

    counts: dict[str, int] = {}
    violations: list[dict[str, Any]] = []

    def flag(rule: str, message: str, *, nets: tuple[str, ...] = (), layer: str = "", x: float | None = None, y: float | None = None,
             gap: float | None = None, required: float | None = None) -> None:
        counts[rule] = counts.get(rule, 0) + 1
        if len(violations) < limit:
            v: dict[str, Any] = {"rule": rule, "message": message}
            if nets:
                v["nets"] = list(nets)
            if layer:
                v["layer"] = layer
            if x is not None and y is not None:
                v["x"] = round(x, 3)
                v["y"] = round(y, 3)
            if gap is not None:
                v["gap_mm"] = round(gap, 3)
            if required is not None:
                v["required_mm"] = round(required, 3)
            violations.append(v)

    # ---- 1) Track width -------------------------------------------------------
    for t in scn.traces:
        if t["width"] < min_track - 1e-6:
            flag(
                "min_track_width",
                f"走线宽度 {t['width']:.3f} mm 小于最小线宽 {min_track:.3f} mm",
                nets=(t["net"],), layer=t["layer"], x=t["ax"], y=t["ay"],
                gap=t["width"], required=min_track,
            )

    # ---- 2) Via annular ring / drill ------------------------------------------
    for v in scn.vias:
        ring = (v["diameter"] - v["drill"]) / 2.0
        if ring < min_ring - 1e-6:
            flag(
                "via_annular_ring",
                f"过孔环宽 {ring:.3f} mm 小于 {min_ring:.3f} mm（孔径 {v['drill']} mm / 外径 {v['diameter']} mm）",
                nets=(v["net"],), x=v["x"], y=v["y"], gap=ring, required=min_ring,
            )
        if v["diameter"] < min_via_d - 1e-6:
            flag(
                "via_diameter",
                f"过孔外径 {v['diameter']:.3f} mm 小于 {min_via_d:.3f} mm",
                nets=(v["net"],), x=v["x"], y=v["y"], gap=v["diameter"], required=min_via_d,
            )
        if v["drill"] < min_drill - 1e-6:
            flag(
                "via_drill",
                f"过孔孔径 {v['drill']:.3f} mm 小于 {min_drill:.3f} mm",
                nets=(v["net"],), x=v["x"], y=v["y"], gap=v["drill"], required=min_drill,
            )

    # ---- 3) Edge clearance ------------------------------------------------------
    for p in scn.pads:
        if p["mechanical"]:
            continue
        core, r = p["core"], p["r"]
        d = min(core[0], core[1], scn.W - core[2], scn.H - core[3]) - r
        if d < edge - 1e-4:
            flag("edge_clearance", f"焊盘 {p['ref']}.{p['num']} 距板边 {d:.3f} mm < {edge:.3f} mm",
                 nets=(p["net"],), layer="/".join(p["layers"]), x=p["x"], y=p["y"], gap=d, required=edge)
    for t in scn.traces:
        d = min(t["ax"], t["bx"], t["ay"], t["by"], scn.W - t["ax"], scn.W - t["bx"], scn.H - t["ay"], scn.H - t["by"]) - t["width"] / 2.0
        if d < edge - 1e-4:
            flag("edge_clearance", f"{t['net']} 走线距板边 {d:.3f} mm < {edge:.3f} mm",
                 nets=(t["net"],), layer=t["layer"], x=t["ax"], y=t["ay"], gap=d, required=edge)
    for v in scn.vias:
        d = min(v["x"], v["y"], scn.W - v["x"], scn.H - v["y"]) - v["r"]
        if d < edge - 1e-4:
            flag("edge_clearance", f"{v['net']} 过孔距板边 {d:.3f} mm < {edge:.3f} mm",
                 nets=(v["net"],), x=v["x"], y=v["y"], gap=d, required=edge)

    # ---- 4) Trace-to-trace clearance --------------------------------------------
    tr = scn.traces
    for i in range(len(tr)):
        a = tr[i]
        for j in range(i + 1, len(tr)):
            b = tr[j]
            if a["layer"] != b["layer"] or a["net_id"] == b["net_id"]:
                continue
            need = clear + a["width"] / 2.0 + b["width"] / 2.0
            if not _bbox_overlap(a["bbox"], b["bbox"], pad=clear):
                continue
            d = _seg_seg_dist(a["ax"], a["ay"], a["bx"], a["by"], b["ax"], b["ay"], b["bx"], b["by"]) - a["width"] / 2.0 - b["width"] / 2.0
            if d < clear - 1e-4:
                mx, my = (a["ax"] + a["bx"]) / 2.0, (a["ay"] + a["by"]) / 2.0
                flag("clearance_trace_trace", f"{a['net']} 与 {b['net']} 走线间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(a["net"], b["net"]), layer=a["layer"], x=mx, y=my, gap=d, required=clear)

    # ---- 5) Via-to-trace clearance ------------------------------------------------
    for v in scn.vias:
        for a in tr:
            if a["net_id"] == v["net_id"]:
                continue
            if not _bbox_overlap(v["bbox"], a["bbox"], pad=clear):
                continue
            d = _seg_point_dist(a["ax"], a["ay"], a["bx"], a["by"], v["x"], v["y"]) - a["width"] / 2.0 - v["r"]
            if d < clear - 1e-4:
                flag("clearance_via_trace", f"{v['net']} 过孔与 {a['net']} 走线间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(v["net"], a["net"]), layer=a["layer"], x=v["x"], y=v["y"], gap=d, required=clear)

    # ---- 6) Via-to-pad clearance ----------------------------------------------------
    for v in scn.vias:
        for p in scn.pads:
            if p["net_id"] == v["net_id"]:
                continue
            if not _bbox_overlap(v["bbox"], p["bbox"], pad=clear):
                continue
            d = _point_rect_dist(v["x"], v["y"], p["core"]) - v["r"] - p["r"]
            if d < clear - 1e-4:
                flag("clearance_via_pad", f"{v['net']} 过孔与 {p['ref']}.{p['num']} 焊盘间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(v["net"], p["net"]), layer="/".join(p["layers"]), x=v["x"], y=v["y"], gap=d, required=clear)

    # ---- 7) Pad-to-trace clearance ---------------------------------------------------
    for p in scn.pads:
        for a in tr:
            if a["net_id"] == p["net_id"]:
                continue
            if a["layer"] not in p["layers"]:
                continue
            if not _bbox_overlap(p["bbox"], a["bbox"], pad=clear):
                continue
            d = _seg_rect_dist(a["ax"], a["ay"], a["bx"], a["by"], p["core"]) - a["width"] / 2.0 - p["r"]
            if d < clear - 1e-4:
                flag("clearance_trace_pad", f"{a['net']} 走线与 {p['ref']}.{p['num']} 焊盘间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(a["net"], p["net"]), layer=a["layer"], x=p["x"], y=p["y"], gap=d, required=clear)

    # ---- 8) Pad-to-pad clearance / overlap -------------------------------------------
    pads = scn.pads
    for i in range(len(pads)):
        p = pads[i]
        for j in range(i + 1, len(pads)):
            q = pads[j]
            if p["net_id"] == q["net_id"]:
                continue
            if not (set(p["layers"]) & set(q["layers"])):
                continue
            if not _bbox_overlap(p["bbox"], q["bbox"], pad=clear):
                continue
            d = _rect_rect_dist(p["core"], q["core"]) - p["r"] - q["r"]
            if d < -1e-4:
                flag("pad_overlap", f"{p['ref']}.{p['num']} 与 {q['ref']}.{q['num']} 焊盘重叠 {abs(d):.3f} mm",
                     nets=(p["net"], q["net"]), layer="/".join(p["layers"]), x=p["x"], y=p["y"], gap=d, required=clear)
            elif d < clear - 1e-4:
                flag("clearance_pad_pad", f"{p['ref']}.{p['num']} 与 {q['ref']}.{q['num']} 焊盘间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(p["net"], q["net"]), layer="/".join(p["layers"]), x=p["x"], y=p["y"], gap=d, required=clear)

    # ---- 9) Via-to-via clearance ------------------------------------------------------
    vias = scn.vias
    for i in range(len(vias)):
        v = vias[i]
        for j in range(i + 1, len(vias)):
            w = vias[j]
            if v["net_id"] == w["net_id"]:
                continue
            if not _bbox_overlap(v["bbox"], w["bbox"], pad=clear):
                continue
            d = math.hypot(v["x"] - w["x"], v["y"] - w["y"]) - v["r"] - w["r"]
            if d < clear - 1e-4:
                flag("clearance_via_via", f"{v['net']} 与 {w['net']} 过孔间距 {d:.3f} mm < {clear:.3f} mm",
                     nets=(v["net"], w["net"]), x=v["x"], y=v["y"], gap=d, required=clear)

    # ---- 10) Connectivity (unrouted connections reported by the router) -----------------
    unrouted = list((routing or {}).get("unrouted") or [])
    for u in unrouted:
        flag(
            "unrouted_connection",
            f"{u.get('net', '?')} 仍有未布通引脚：{', '.join(u.get('pins') or [])}",
            nets=(str(u.get("net") or ""),),
        )

    # ---- 11) Optional advanced rules (opt-in via spec["drc_options"]) -----------
    opts = spec.get("drc_options") or {}
    if opts.get("check_dangling_traces"):
        tol = float(opts.get("dangling_tolerance_mm") or 0.08)

        def endpoint_connected(tt: dict[str, Any], x: float, y: float) -> bool:
            for p in scn.pads:
                if tt["layer"] in p["layers"] and _point_rect_dist(x, y, p["core"]) <= p["r"] + tol:
                    return True
            for v in scn.vias:
                if math.hypot(x - v["x"], y - v["y"]) <= v["r"] + tol:
                    return True
            for other in scn.traces:
                if other is tt or other["layer"] != tt["layer"] or other["net_id"] != tt["net_id"]:
                    continue
                if _seg_point_dist(other["ax"], other["ay"], other["bx"], other["by"], x, y) <= other["width"] / 2.0 + tol:
                    return True
            return False

        for tt in scn.traces:
            for x, y in ((tt["ax"], tt["ay"]), (tt["bx"], tt["by"])):
                if not endpoint_connected(tt, x, y):
                    flag("dangling_trace", f"{tt['net']} 走线端点 ({x:.2f}, {y:.2f}) 未连接到焊盘、过孔或同网络走线",
                         nets=(tt["net"],), layer=tt["layer"], x=x, y=y)
                    break

    max_vias = opts.get("max_vias_per_net")
    if max_vias:
        vias_by_net: dict[str, int] = {}
        for v in scn.vias:
            vias_by_net[v["net"]] = vias_by_net.get(v["net"], 0) + 1
        for net_name, count in vias_by_net.items():
            if count > int(max_vias):
                flag("via_count_exceeded", f"网络 {net_name} 使用 {count} 个过孔，超过上限 {max_vias}",
                     nets=(net_name,))

    min_len = float(opts.get("min_trace_length_mm") or 0)
    if min_len > 0:
        for tt in scn.traces:
            if tt.get("length_mm", 0) < min_len:
                flag("trace_too_short", f"{tt['net']} 走线仅 {tt.get('length_mm', 0):.3f} mm，小于 {min_len:.3f} mm",
                     nets=(tt["net"],), layer=tt["layer"], x=tt["ax"], y=tt["ay"],
                     gap=float(tt.get("length_mm", 0)), required=min_len)

    total = sum(counts.values())
    return {
        "clean": total == 0,
        "violation_count": total,
        "shown": len(violations),
        "violations": violations,
        "counts_by_rule": counts,
        "unrouted": unrouted,
        "rules": {
            "min_clearance_mm": clear,
            "edge_clearance_mm": edge,
            "min_track_mm": min_track,
            "min_via_diameter_mm": min_via_d,
            "min_via_annular_ring_mm": min_ring,
            "min_via_drill_mm": min_drill,
            "drc_options": dict(opts),
        },
        "checked": {
            "pads": len(scn.pads),
            "trace_segments": len(scn.traces),
            "vias": len(scn.vias),
            "nets": len(design.get("nets") or []),
            "layers": scn.layers,
        },
    }


def manufacturability_report(
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    spec: dict[str, Any],
    drc_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scorecard for routing completeness, layer balance, via density and DRC risk.

    Read-only: never changes the board or the DRC verdict.
    """
    scn = _Scene(design, routing, spec)
    summary = (routing or {}).get("summary") or {}
    traces = scn.traces
    vias = scn.vias
    layer_lengths = {name: 0.0 for name in scn.layer_names}
    for t in traces:
        seg_len = float(t.get("length_mm") or math.hypot(t["bx"] - t["ax"], t["by"] - t["ay"]))
        layer_lengths[t["layer"]] = layer_lengths.get(t["layer"], 0.0) + seg_len
    top = layer_lengths.get("top", 0.0)
    bottom = layer_lengths.get("bottom", 0.0)
    inner = sum(v for k, v in layer_lengths.items() if k.startswith("inner"))
    total_len = sum(layer_lengths.values())
    w = float(spec.get("actual_width_mm") or spec.get("width_mm") or 1.0)
    h = float(spec.get("actual_height_mm") or spec.get("height_mm") or 1.0)
    area = max(w * h, 1e-6)
    unrouted = int(summary.get("unrouted_connections") or 0)
    violations = int((drc_result or {}).get("violation_count") or 0)
    score = 100.0
    score -= min(45.0, unrouted * 5.0)
    score -= min(35.0, violations * 2.0)
    if total_len > 0:
        score -= min(10.0, abs(top - bottom) / total_len * 30.0)
    score -= min(10.0, len(vias) / max(area / 100.0, 1.0) * 0.5)
    score = max(0.0, round(score, 1))
    grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D"))
    rec: list[str] = []
    if unrouted:
        rec.append(f"还有 {unrouted} 条未布通连接，优先检查受阻网络的引脚密度与线宽")
    if violations:
        rec.append(f"DRC 仍有 {violations} 项违规，先处理几何间距再考虑缩短走线")
    if scn.layers == 2 and total_len and abs(top - bottom) / total_len > 0.35:
        rec.append("上下层走线长度差异较大，可调整过孔位置以均衡铜层分布")
    if scn.layers > 2 and total_len > 0 and inner <= 0:
        rec.append("多层板内层尚未走线，可提高内层利用率以缓解顶层/底层拥塞")
    if vias and len(vias) / max(area / 100.0, 1.0) > 8:
        rec.append("过孔密度偏高，考虑改用更宽的布线通道或减少换层次数")
    if not rec:
        rec.append("布线与 DRC 指标良好，可进入制造文件导出")
    return {
        "score": score,
        "grade": grade,
        "metrics": {
            "routed_connections": int(summary.get("routed_connections") or 0),
            "total_connections": int(summary.get("total_connections") or 0),
            "unrouted_connections": unrouted,
            "via_count": len(vias),
            "vias_per_100mm2": round(len(vias) / area * 100.0, 2),
            "total_length_mm": round(total_len, 2),
            "top_length_mm": round(top, 2),
            "bottom_length_mm": round(bottom, 2),
            "inner_length_mm": round(inner, 2),
            "layer_lengths": {k: round(v, 2) for k, v in layer_lengths.items()},
            "layers": scn.layers,
            "layer_balance_pct": round(min(top, bottom) / max(top, bottom, 1e-6) * 100.0, 1),
            "drc_violations": violations,
            "board_area_mm2": round(area, 2),
        },
        "recommendations": rec,
    }
