"""3D board model builder + STL / OBJ export.

``build_scene`` produces a JSON-serialisable description of the assembled board
(substrate, drilled holes, component bodies, pads, traces, vias) used by the
Three.js viewer in the studio frontend.  ``export_stl`` / ``export_obj`` turn
the same data into triangle meshes (millimetres) for preview, 3D printing or
handing to mechanical CAD.
"""

from __future__ import annotations

import math
import struct
from typing import Any

Layer = list[tuple[float, float, float]]  # triangle: 3 vertices (x, y, z)


# ---------------------------------------------------------------------------
# Scene description
# ---------------------------------------------------------------------------


def _mask_hex(spec: dict[str, Any]) -> str:
    v = spec.get("solder_mask_hex")
    if v:
        return str(v)
    color = str(spec.get("solder_mask_color") or "绿色")
    return {
        "黑色": "#14181a",
        "蓝色": "#18407a",
        "红色": "#8f1d1d",
        "白色": "#e8e6df",
        "紫色": "#4a2b6b",
        "黄色": "#c9a227",
        "绿色": "#1f6b43",
    }.get(color, "#1f6b43")


def build_scene(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any]) -> dict[str, Any]:
    W = float(spec.get("actual_width_mm") or spec.get("width_mm") or 60.0)
    H = float(spec.get("actual_height_mm") or spec.get("height_mm") or 40.0)
    thickness = float(spec.get("thickness_mm") or 1.6)
    layers = int(spec.get("layers") or 2)
    mask_hex = _mask_hex(spec)
    finish = str(spec.get("surface_finish") or "有铅喷锡")
    finish_hex = {
        "沉金": "#d4af37",
        "无铅喷锡": "#c7ccd1",
        "有铅喷锡": "#c7ccd1",
        "OSP": "#b9a779",
    }.get(finish, "#c7ccd1")

    components: list[dict[str, Any]] = []
    holes: list[dict[str, Any]] = []
    for comp in design.get("components") or []:
        body = comp.get("body_world") or {}
        pads_world = comp.get("pads_world") or []
        if comp.get("role") == "hole" or body.get("type") == "hole":
            d = 3.2
            for pad in pads_world:
                if pad.get("drill"):
                    d = float(pad["drill"])
            holes.append({
                "ref": comp["ref"],
                "x": round(float(body.get("x", comp["x"])), 3),
                "y": round(float(body.get("y", comp["y"])), 3),
                "d": d,
                "pad_d": round(max((float(p.get("w") or 0) for p in pads_world), default=5.6), 3),
            })
            continue
        pads = [
            {
                "num": str(p.get("num")),
                "x": round(float(p["x"]), 3),
                "y": round(float(p["y"]), 3),
                "w": round(float(p["w"]), 3),
                "h": round(float(p["h"]), 3),
                "layer": p.get("layer") or "top",
                "shape": p.get("shape") or "rect",
                "drill": float(p.get("drill") or 0.0),
            }
            for p in pads_world
        ]
        components.append({
            "ref": comp["ref"],
            "role": comp.get("role", ""),
            "display_role": comp.get("display_role", ""),
            "value": comp.get("value", ""),
            "mpn": comp.get("mpn", ""),
            "package": comp.get("footprint_name", ""),
            "footprint_source": comp.get("footprint_source", ""),
            "x": round(float(comp["x"]), 3),
            "y": round(float(comp["y"]), 3),
            "rotation": int(comp.get("rotation") or 0),
            "body": {
                "type": body.get("type", "block"),
                "x": round(float(body.get("x", comp["x"])), 3),
                "y": round(float(body.get("y", comp["y"])), 3),
                "w": round(float(body.get("w") or 1.0), 3),
                "d": round(float(body.get("d") or 1.0), 3),
                "h": round(float(body.get("h") or 0.5), 3),
                "color": body.get("color", "#202326"),
            },
            "courtyard": comp.get("courtyard_world"),
            "pads": pads,
            "pins": [{"num": str(p.get("num")), "net": p.get("net")} for p in comp.get("pins") or []],
        })

    traces: list[dict[str, Any]] = []
    vias: list[dict[str, Any]] = []
    unrouted: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    if routing:
        for tr in routing.get("traces") or []:
            traces.append({
                "net": tr.get("net"),
                "net_id": tr.get("net_id"),
                "net_class": tr.get("net_class", "signal"),
                "layer": tr.get("layer", "top"),
                "width": round(float(tr.get("width") or 0.2), 3),
                "points": [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in tr.get("points") or []],
                "length_mm": tr.get("length_mm"),
                "fanout": bool(tr.get("fanout")),
            })
        for v in routing.get("vias") or []:
            vias.append({
                "x": round(float(v["x"]), 3),
                "y": round(float(v["y"]), 3),
                "net": v.get("net"),
                "net_id": v.get("net_id"),
                "diameter": round(float(v.get("diameter") or 0.6), 3),
                "drill": round(float(v.get("drill") or 0.3), 3),
            })
        unrouted = list(routing.get("unrouted") or [])
        summary = dict(routing.get("summary") or {})

    pad_count = sum(len(c["pads"]) for c in components)
    stats = {
        "board_volume_mm3": round(W * H * thickness, 1),
        "components": len(components),
        "holes": len(holes),
        "pads": pad_count,
        "traces": len(traces),
        "vias": len(vias),
        "unrouted": len(unrouted),
        "triangle_estimate": 12 * (len(components) + len(holes) + 1) + 20 * len(vias),
    }
    return {
        "board": {
            "width_mm": W,
            "height_mm": H,
            "thickness_mm": thickness,
            "layers": layers,
            "solder_mask_color": str(spec.get("solder_mask_color") or "绿色"),
            "solder_mask_hex": mask_hex,
            "surface_finish": finish,
            "finish_hex": finish_hex,
            "copper_oz": float(spec.get("copper_oz") or 1.0),
            "title": spec.get("title") or "",
            "units": "mm",
        },
        "components": components,
        "holes": holes,
        "traces": traces,
        "vias": vias,
        "routing_summary": summary,
        "stats": stats,
        "attribution": {
            "library": "嘉立创EDA / EasyEDA 官方元件库 & 嘉立创 SMT 元件库（本地镜像）",
            "note": "封装与 3D 预览由本地设计数据实时生成，非官方 3D 模型文件。",
        },
    }


# ---------------------------------------------------------------------------
# Triangle mesh generation
# ---------------------------------------------------------------------------


def _box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> list[Layer]:
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = [
        (4, 5, 6), (4, 6, 7),   # top
        (0, 2, 1), (0, 3, 2),   # bottom
        (0, 1, 5), (0, 5, 4),   # front (y0)
        (2, 3, 7), (2, 7, 6),   # back (y1)
        (1, 2, 6), (1, 6, 5),   # right (x1)
        (3, 0, 4), (3, 4, 7),   # left (x0)
    ]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _cylinder(cx: float, cy: float, z0: float, z1: float, r: float, seg: int = 20) -> list[Layer]:
    tris: list[Layer] = []
    ring = [(cx + r * math.cos(2 * math.pi * k / seg), cy + r * math.sin(2 * math.pi * k / seg)) for k in range(seg)]
    cb = (cx, cy, z0)
    ct = (cx, cy, z1)
    for k in range(seg):
        a = ring[k]
        b = ring[(k + 1) % seg]
        a0, b0 = (a[0], a[1], z0), (b[0], b[1], z0)
        a1, b1 = (a[0], a[1], z1), (b[0], b[1], z1)
        tris.append((a0, b0, b1))
        tris.append((a0, b1, a1))
        tris.append((ct, a1, b1))
        tris.append((cb, b0, a0))
    return tris


def build_mesh(
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    spec: dict[str, Any],
    include_components: bool = True,
    include_board: bool = True,
    base_z: float = 0.0,
) -> list[Layer]:
    """Return a triangle soup (mm, Z up) for the assembled board."""
    scene = build_scene(design, routing, spec)
    b = scene["board"]
    W, H, T = float(b["width_mm"]), float(b["height_mm"]), float(b["thickness_mm"])
    tris: list[Layer] = []
    if include_board:
        tris.extend(_box(0.0, 0.0, base_z, W, H, base_z + T))
    if include_components:
        for c in scene["components"]:
            body = c["body"]
            h = max(0.05, float(body["h"]))
            bx, by, bw, bd = float(body["x"]), float(body["y"]), float(body["w"]), float(body["d"])
            z0, z1 = base_z + T, base_z + T + h
            if body.get("type") == "can":
                tris.extend(_cylinder(bx, by, z0, z1, min(bw, bd) / 2.0, seg=24))
            elif body.get("type") == "header" or c["role"].startswith("header"):
                # Body block + vertical pins.
                plate = 2.5
                tris.extend(_box(bx - bw / 2, by - bd / 2, z0, bx + bw / 2, by + bd / 2, z0 + min(h, plate)))
                for pad in c["pads"]:
                    if pad.get("drill", 0) > 0:
                        pin_h = max(h, 2.6)
                        tris.extend(_cylinder(float(pad["x"]), float(pad["y"]), base_z + T, base_z + T + pin_h, 0.32, seg=8))
            else:
                tris.extend(_box(bx - bw / 2, by - bd / 2, z0, bx + bw / 2, by + bd / 2, z1))
    return tris


# ---------------------------------------------------------------------------
# Exporters
# ---------------------------------------------------------------------------


def to_stl_bytes(tris: list[Layer], header: str = "Hardware Agent Studio PCB 3D model (units: mm)") -> bytes:
    head = header.encode("ascii", errors="replace")[:80].ljust(80, b" ")
    out = bytearray(head)
    out.extend(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        out.extend(struct.pack(
            "<12fH",
            nx / ln, ny / ln, nz / ln,
            a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2],
            0,
        ))
    return bytes(out)


def to_obj_text(tris: list[Layer], object_name: str = "pcb_board") -> str:
    lines = ["# Hardware Agent Studio PCB 3D model (units: mm)", f"o {object_name}"]
    for a, b, c in tris:
        lines.append(f"v {a[0]:.4f} {a[1]:.4f} {a[2]:.4f}")
        lines.append(f"v {b[0]:.4f} {b[1]:.4f} {b[2]:.4f}")
        lines.append(f"v {c[0]:.4f} {c[1]:.4f} {c[2]:.4f}")
    for i in range(len(tris)):
        base = i * 3 + 1
        lines.append(f"f {base} {base + 1} {base + 2}")
    return "\n".join(lines) + "\n"
