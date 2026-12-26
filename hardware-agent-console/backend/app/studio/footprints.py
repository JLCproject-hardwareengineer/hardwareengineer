"""Footprint parsing, synthesis and 3D body inference for the PCB Studio.

Coordinate conventions
----------------------
* Footprint-local pads are in millimetres with the origin at the component
  anchor, +x right and +y down (matching the board / canvas coordinate space).
* EasyEDA (立创EDA) data uses 10 mil units -> 1 unit = 0.254 mm.
* Pad layer is one of ``top``, ``bottom`` or ``multi`` (through-hole).
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable

EASYEDA_UNIT_MM = 0.254

BODY_DEFAULT_COLORS = {
    "qfp": "#1b1d1f",
    "qfn": "#1b1d1f",
    "sop": "#1b1d1f",
    "sot23": "#1b1d1f",
    "sot223": "#1b1d1f",
    "chip": "#1b1d1f",
    "led": "#f3f0e6",
    "usb_c": "#b9bdc2",
    "header": "#1f2124",
    "button": "#232527",
    "crystal": "#c7cbcf",
    "diode": "#1b1d1f",
    "module": "#1b1d1f",
    "can": "#c7cbcf",
    "block": "#202326",
    "hole": "#0e1012",
}


def _f(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def round_mm(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


def rotate_xy(x: float, y: float, deg: float) -> tuple[float, float]:
    """Rotate in the y-down board coordinate system (positive = clockwise)."""
    rad = math.radians(deg % 360)
    c, s = math.cos(rad), math.sin(rad)
    return (x * c - y * s, x * s + y * c)


def _swaps_axes(deg: float) -> bool:
    r = int(round(deg)) % 180
    return 40 <= r <= 140


# ---------------------------------------------------------------------------
# EasyEDA (立创EDA / EasyEDA official library) parsing
# ---------------------------------------------------------------------------


def _parse_easyeda_pads(shapes: Iterable[str], head_x: float, head_y: float) -> list[dict[str, Any]]:
    pads: list[dict[str, Any]] = []
    for raw in shapes:
        if not raw.startswith("PAD~"):
            continue
        parts = raw.split("~")
        if len(parts) < 10:
            continue
        shape = parts[1].strip().upper()
        px, py = _f(parts[2]), _f(parts[3])
        w, h = _f(parts[4]), _f(parts[5])
        layer_id = parts[6].strip()
        number = parts[8].strip()
        hole_radius = _f(parts[9]) if len(parts) > 9 else 0.0
        rotation = _f(parts[11]) if len(parts) > 11 else 0.0
        if abs(rotation) % 180 == 90:
            w, h = h, w
        layer = {"1": "top", "2": "bottom", "11": "multi"}.get(layer_id, "top")
        x = (px - head_x) * EASYEDA_UNIT_MM
        y = (py - head_y) * EASYEDA_UNIT_MM
        drill = round(hole_radius * 2 * EASYEDA_UNIT_MM, 3) if hole_radius > 0 else 0.0
        if drill > 0 and layer == "top":
            layer = "multi"
        pads.append(
            {
                "num": number or str(len(pads) + 1),
                "x": round_mm(x),
                "y": round_mm(y),
                "w": round_mm(w * EASYEDA_UNIT_MM),
                "h": round_mm(h * EASYEDA_UNIT_MM),
                "shape": "rect" if shape == "RECT" else "oval" if shape == "OVAL" else "ellipse" if shape == "ELLIPSE" else "poly",
                "layer": layer,
                "drill": round_mm(drill),
                "plated": drill > 0,
            }
        )
    return pads


def parse_easyeda_package(package_doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Convert an EasyEDA package ``dataStr`` document into our footprint dict."""
    if not package_doc:
        return None
    head = package_doc.get("head") or {}
    shapes = package_doc.get("shape") or []
    head_x = _f(head.get("x"))
    head_y = _f(head.get("y"))
    pads = _parse_easyeda_pads(shapes, head_x, head_y)
    if not pads:
        return None

    c_para = head.get("c_para") or {}
    model_name = str(c_para.get("3DModel") or "")
    pkg_name = str(c_para.get("package") or "")
    model_3d: dict[str, Any] = {"uuid": None, "name": model_name}
    for raw in shapes:
        if raw.startswith("SVGNODE~"):
            try:
                import json

                node = json.loads(raw.split("~", 1)[1])
                attrs = node.get("attrs") or {}
                if attrs.get("uuid"):
                    model_3d["uuid"] = attrs.get("uuid")
                if attrs.get("title") and not model_3d["name"]:
                    model_3d["name"] = attrs.get("title")
            except Exception:  # noqa: BLE001 - best-effort metadata only
                pass
            break

    xs = [p["x"] - p["w"] / 2 for p in pads] + [p["x"] + p["w"] / 2 for p in pads]
    ys = [p["y"] - p["h"] / 2 for p in pads] + [p["y"] + p["h"] / 2 for p in pads]
    bbox = {
        "x0": round_mm(min(xs)),
        "y0": round_mm(min(ys)),
        "x1": round_mm(max(xs)),
        "y1": round_mm(max(ys)),
        "w": round_mm(max(xs) - min(xs)),
        "h": round_mm(max(ys) - min(ys)),
    }
    body = infer_body(pkg_name or model_name, model_name=model_name, pads=pads, category=str(pkg_name), name=model_name)
    return {
        "name": pkg_name or model_name or "footprint",
        "pads": pads,
        "bbox": bbox,
        "body": body,
        "model_3d": model_3d,
        "source": "jlc_library",
    }


def parse_symbol_pins(symbol_doc: dict[str, Any] | None) -> list[dict[str, str]]:
    """Extract pin numbers + names from an EasyEDA symbol document."""
    if not symbol_doc:
        return []
    pins: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in symbol_doc.get("shape") or []:
        if not raw.startswith("P~"):
            continue
        head = raw.split("^")[0].split("~")
        number = head[3].strip() if len(head) > 3 else ""
        tokens = raw.split("~")
        name = ""
        for idx, token in enumerate(tokens):
            if token in ("start", "end", "middle") and idx >= 1:
                candidate = tokens[idx - 1].strip()
                if candidate and not candidate.startswith("#") and not candidate.startswith("M "):
                    name = candidate
                break
        if not number or number in seen:
            continue
        seen.add(number)
        pins.append({"number": number, "name": name or number})
    return pins


# ---------------------------------------------------------------------------
# 3D body inference
# ---------------------------------------------------------------------------


def _parse_model_dims(model_name: str) -> dict[str, float]:
    dims: dict[str, float] = {}
    for key, pattern in {
        "w": r"(?:^|_)L(\d+(?:\.\d+)?)",
        "d": r"(?:^|_)W(\d+(?:\.\d+)?)",
        "h": r"(?:^|_)H(\d+(?:\.\d+)?)",
    }.items():
        m = re.search(pattern, model_name or "")
        if m:
            dims[key] = float(m.group(1))
    return dims


def _classify_kind(text: str, pads: list[dict[str, Any]]) -> str:
    t = (text or "").upper()
    if "USB" in t or "TYPE-C" in t or "TYPEC" in t:
        return "usb_c"
    if "HDR" in t or "HEADER" in t or "PINHEADER" in t or "PIN-HEADER" in t:
        return "header"
    if "LQFP" in t or "TQFP" in t or "QFP" in t:
        return "qfp"
    if "QFN" in t or "DFN" in t:
        return "qfn"
    if "SOT-23" in t or "SOT23" in t or "SOT-323" in t or "SOT-523" in t:
        return "sot23"
    if "SOT-223" in t or "SOT223" in t or "TO-252" in t or "DPAK" in t:
        return "sot223"
    if "SOP" in t or "SOIC" in t or "TSSOP" in t or "SSOP" in t or "MSOP" in t:
        return "sop"
    if "SMA" in t or "SMB" in t or "SMC" in t or "SOD" in t or "DO-214" in t:
        return "diode"
    if "LED" in t:
        return "led"
    if "CRYSTAL" in t or "XTAL" in t or "HC-49" in t or "3225" in t or "2520" in t or "5032" in t:
        return "crystal"
    if "KEY" in t or "TACT" in t or "SWITCH" in t or "SW-" in t:
        return "button"
    if "TO-220" in t or "TO220" in t:
        return "module"
    if "0603" in t or "0805" in t or "0402" in t or "1206" in t or "1210" in t or "2512" in t or "CHIP" in t:
        return "chip"
    if "BATTERY" in t or "BUZZER" in t or "ELECTROLYTIC" in t or "CAP-" in t:
        return "can"
    drill_pads = [p for p in pads if p.get("drill", 0) > 0]
    if drill_pads and len(drill_pads) >= max(2, len(pads) // 2) and len(pads) > 6:
        return "header"
    if len(pads) >= 16:
        return "qfp"
    return "block"


def infer_body(
    package: str = "",
    *,
    model_name: str = "",
    pads: list[dict[str, Any]] | None = None,
    category: str = "",
    name: str = "",
) -> dict[str, Any]:
    """Infer a renderable 3D body descriptor from package metadata and pads."""
    pads = pads or []
    text = " ".join([package or "", model_name or "", category or "", name or ""])
    kind = _classify_kind(text, pads)
    dims = _parse_model_dims(model_name)

    if pads:
        xs = [p["x"] - p["w"] / 2 for p in pads] + [p["x"] + p["w"] / 2 for p in pads]
        ys = [p["y"] - p["h"] / 2 for p in pads] + [p["y"] + p["h"] / 2 for p in pads]
        span_w = max(xs) - min(xs)
        span_h = max(ys) - min(ys)
        cx = (max(xs) + min(xs)) / 2
        cy = (max(ys) + min(ys)) / 2
    else:
        span_w = span_h = 4.0
        cx = cy = 0.0

    # Pull nominal package dimensions from strings like "LQFP-48(7x7)" or "0603".
    body_w = dims.get("w", 0.0)
    body_d = dims.get("d", dims.get("w", 0.0))
    body_h = dims.get("h", 0.0)

    m = re.search(r"(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)", package or "")
    if m and kind in ("qfp", "qfn", "sop"):
        body_w = body_w or float(m.group(1))
        body_d = body_d or float(m.group(2))

    if kind in ("chip", "led"):
        size = 1.6
        m2 = re.search(r"(0402|0603|0805|1206|1210|2512)", text)
        size = {"0402": 1.0, "0603": 1.6, "0805": 2.0, "1206": 3.2, "1210": 3.2, "2512": 6.3}.get(m2.group(1), 1.6) if m2 else 1.6
        body_w = body_w or size
        body_d = body_d or size * (0.5 if size <= 2.0 else 0.5)
        body_h = body_h or 0.55
    elif kind in ("qfp", "qfn", "sop", "sot23", "sot223", "diode", "crystal", "button", "usb_c", "header", "can", "module", "block"):
        if not body_w or not body_d:
            if kind == "qfp":
                # pad span includes leads (~1.5 mm each side)
                body_w = body_w or max(2.0, span_w - 2.6)
                body_d = body_d or max(2.0, span_h - 2.6)
            elif kind == "qfn":
                body_w = body_w or max(2.0, span_w - 0.2)
                body_d = body_d or max(2.0, span_h - 0.2)
            elif kind == "sop":
                body_w = body_w or max(2.0, span_w - 2.0)
                body_d = body_d or max(2.0, span_h - 0.6)
            elif kind == "sot23":
                body_w = body_w or max(1.2, span_w - 1.1)
                body_d = body_d or max(1.0, span_h - 1.4)
            elif kind == "sot223":
                body_w = body_w or max(3.0, span_w - 1.4)
                body_d = body_d or max(3.0, span_h - 2.2)
            elif kind == "usb_c":
                body_w = body_w or max(8.0, min(span_w, 9.2))
                body_d = body_d or max(6.0, min(span_h, 7.4))
            elif kind == "header":
                body_w = body_w or max(2.2, span_w)
                body_d = body_d or max(2.2, span_h)
            elif kind == "crystal":
                body_w = body_w or max(2.4, span_w - 0.8)
                body_d = body_d or max(1.8, span_h - 0.8)
            elif kind == "button":
                body_w = body_w or min(6.0, max(3.0, span_w * 0.82))
                body_d = body_d or min(6.0, max(3.0, span_h * 0.82))
            elif kind == "can":
                body_w = body_w or max(3.0, span_w * 0.7)
                body_d = body_w
            else:
                body_w = body_w or max(2.0, span_w - 1.0)
                body_d = body_d or max(2.0, span_h - 1.0)

    heights = {
        "qfp": 1.4, "qfn": 0.85, "sop": 1.5, "sot23": 1.1, "sot223": 1.65,
        "chip": 0.55, "led": 0.6, "usb_c": 3.2, "header": 2.5, "button": 3.6,
        "crystal": 0.8, "diode": 2.3, "module": 3.0, "can": 4.0, "block": 1.8,
        "hole": 0.0,
    }
    body_h = body_h or heights.get(kind, 1.4)

    color = BODY_DEFAULT_COLORS.get(kind, "#202326")
    # Category-aware colouring for passives / LEDs / connectors.
    cat = (category or "").lower()
    if kind == "chip":
        if "resistor" in cat or "电阻" in cat:
            color = "#1c1d1f"
        elif "capacitor" in cat or "电容" in cat:
            color = "#b9884f"
        elif "inductor" in cat or "电感" in cat:
            color = "#6f7377"
    if kind == "led":
        lt = text.lower()
        color = "#f1ede2"
        if "red" in lt or "红" in lt:
            color = "#d9483b"
        elif "green" in lt or "绿" in lt:
            color = "#3fae6a"
        elif "blue" in lt or "蓝" in lt:
            color = "#3b6fd9"
        elif "ws2812" in lt or "sk6812" in lt:
            color = "#202326"
    if kind == "usb_c":
        color = "#b8bdc3"
    if kind == "crystal":
        color = "#c9cdd1"

    return {
        "type": kind,
        "w": round_mm(max(0.6, body_w)),
        "d": round_mm(max(0.6, body_d)),
        "h": round_mm(max(0.0, body_h)),
        "color": color,
        "cx": round_mm(cx),
        "cy": round_mm(cy),
    }


# ---------------------------------------------------------------------------
# Synthetic footprints (used when no library part is available)
# ---------------------------------------------------------------------------


def _pad(num: str, x: float, y: float, w: float, h: float, **kw: Any) -> dict[str, Any]:
    pad = {
        "num": num,
        "x": round_mm(x),
        "y": round_mm(y),
        "w": round_mm(w),
        "h": round_mm(h),
        "shape": kw.get("shape", "rect"),
        "layer": kw.get("layer", "top"),
        "drill": round_mm(kw.get("drill", 0.0)),
        "plated": kw.get("drill", 0.0) > 0,
    }
    return pad


def _finish(name: str, pads: list[dict[str, Any]], body: dict[str, Any], model_name: str = "") -> dict[str, Any]:
    xs = [p["x"] - p["w"] / 2 for p in pads] + [p["x"] + p["w"] / 2 for p in pads]
    ys = [p["y"] - p["h"] / 2 for p in pads] + [p["y"] + p["h"] / 2 for p in pads]
    bbox = {
        "x0": round_mm(min(xs)), "y0": round_mm(min(ys)),
        "x1": round_mm(max(xs)), "y1": round_mm(max(ys)),
        "w": round_mm(max(xs) - min(xs)), "h": round_mm(max(ys) - min(ys)),
    }
    return {
        "name": name,
        "pads": pads,
        "bbox": bbox,
        "body": body,
        "model_3d": {"uuid": None, "name": model_name or name},
        "source": "synthesized",
    }


def synth_chip(kind: str = "resistor", size: str = "0603") -> dict[str, Any]:
    dims = {
        "0402": (1.0, 0.5, 0.6, 0.55, 0.55, 0.65),
        "0603": (1.6, 0.8, 0.9, 0.95, 0.8, 0.85),
        "0805": (2.0, 1.25, 1.0, 1.45, 1.0, 1.1),
        "1206": (3.2, 1.6, 1.1, 1.8, 1.5, 1.6),
    }.get(size, (1.6, 0.8, 0.9, 0.95, 0.8, 0.85))
    body_len, body_w, pad_w, pad_h, _, pad_len = dims
    gap = body_len / 2 + (pad_len - body_len) / 2 - 0.1
    # Pad centre sits roughly on the component end; slightly inside for solder fillet.
    px = body_len / 2 + pad_len / 2 - 0.25
    pads = [
        _pad("1", -px, 0, pad_len, pad_h, shape="rect"),
        _pad("2", px, 0, pad_len, pad_h, shape="rect"),
    ]
    kind_color = {"resistor": "#1c1d1f", "capacitor": "#b9884f", "led": "#e2574a", "inductor": "#6f7377"}.get(kind, "#1c1d1f")
    body = {
        "type": "led" if kind == "led" else "chip",
        "w": round_mm(body_len), "d": round_mm(body_w), "h": 0.55,
        "color": kind_color, "cx": 0.0, "cy": 0.0, "_kind": kind,
    }
    return _finish(f"{kind.upper()}-{size}", pads, body)


def synth_qfp(pins: int, body: float = 7.0, pitch: float = 0.5, height: float = 1.4, name: str = "LQFP") -> dict[str, Any]:
    per_side = pins // 4
    lead_len, lead_w = 1.5, 0.3
    span = body / 2 + lead_len / 2
    pads: list[dict[str, Any]] = []
    idx = 0
    nums = list(range(1, pins + 1))
    # left side (top to bottom), bottom, right (bottom to top), top (right to left)
    for i in range(per_side):
        pads.append(_pad(str(nums[idx]), -span, -(per_side - 1) * pitch / 2 + i * pitch, lead_len, lead_w, shape="oval"))
        idx += 1
    for i in range(per_side):
        pads.append(_pad(str(nums[idx]), -(per_side - 1) * pitch / 2 + i * pitch, span, lead_w, lead_len, shape="oval"))
        idx += 1
    for i in range(per_side):
        pads.append(_pad(str(nums[idx]), span, (per_side - 1) * pitch / 2 - i * pitch, lead_len, lead_w, shape="oval"))
        idx += 1
    for i in range(per_side):
        pads.append(_pad(str(nums[idx]), (per_side - 1) * pitch / 2 - i * pitch, -span, lead_w, lead_len, shape="oval"))
        idx += 1
    body_spec = {"type": "qfp", "w": body, "d": body, "h": height, "color": BODY_DEFAULT_COLORS["qfp"], "cx": 0.0, "cy": 0.0}
    return _finish(f"{name}-{pins}_L{body}-P{pitch}", pads, body_spec)


def synth_sop(pins: int, body_w: float = 3.9, body_l: float = 4.9, pitch: float = 1.27, height: float = 1.5) -> dict[str, Any]:
    per_side = pins // 2
    lead_len = 1.0
    span_y = body_l / 2 + lead_len / 2
    pads: list[dict[str, Any]] = []
    for i in range(per_side):
        y = -(per_side - 1) * pitch / 2 + i * pitch
        pads.append(_pad(str(i + 1), -span_y, y, lead_len, 0.5, shape="oval"))
    for i in range(per_side):
        y = (per_side - 1) * pitch / 2 - i * pitch
        pads.append(_pad(str(pins - i), span_y, y, lead_len, 0.5, shape="oval"))
    # Rotate layout: wide axis horizontal, pins left/right.
    return _finish(f"SOP-{pins}", pads, {"type": "sop", "w": body_l, "d": body_w, "h": height, "color": BODY_DEFAULT_COLORS["sop"], "cx": 0.0, "cy": 0.0})


def synth_sot23(pins: int = 5) -> dict[str, Any]:
    pads: list[dict[str, Any]] = []
    if pins == 3:
        pads = [
            _pad("1", -0.95, 1.15, 0.6, 1.0, shape="oval"),
            _pad("2", 0.95, 1.15, 0.6, 1.0, shape="oval"),
            _pad("3", 0.0, -1.15, 0.6, 1.0, shape="oval"),
        ]
    else:
        xs = [-0.95, 0.0, 0.95] if pins >= 3 else [-0.5]
        for i, x in enumerate(xs):
            pads.append(_pad(str(i + 1), x, 1.15, 0.6, 1.0, shape="oval"))
        for i, x in enumerate(xs[: max(1, pins - 3)]):
            pads.append(_pad(str(pins - i), x, -1.15, 0.6, 1.0, shape="oval"))
    return _finish(f"SOT-23-{pins}", pads, {"type": "sot23", "w": 2.9, "d": 1.6, "h": 1.1, "color": BODY_DEFAULT_COLORS["sot23"], "cx": 0.0, "cy": 0.0})


def synth_sot223() -> dict[str, Any]:
    pads = [
        _pad("1", -2.3, 3.2, 1.0, 1.6, shape="oval"),
        _pad("2", 0.0, 3.2, 1.0, 1.6, shape="oval"),
        _pad("3", 2.3, 3.2, 1.0, 1.6, shape="oval"),
        _pad("4", 0.0, -3.2, 3.4, 1.6, shape="rect"),
    ]
    return _finish("SOT-223", pads, {"type": "sot223", "w": 6.5, "d": 3.5, "h": 1.65, "color": BODY_DEFAULT_COLORS["sot223"], "cx": 0.0, "cy": 0.0})


def synth_header(cols: int = 4, rows: int = 1, pitch: float = 2.54) -> dict[str, Any]:
    pads: list[dict[str, Any]] = []
    x0 = -(cols - 1) * pitch / 2
    y0 = -(rows - 1) * pitch / 2
    idx = 1
    for r in range(rows):
        for c in range(cols):
            pads.append(
                _pad(str(idx), x0 + c * pitch, y0 + r * pitch, 1.7, 1.7, shape="ellipse", layer="multi", drill=1.0)
            )
            idx += 1
    body_w = cols * pitch
    body_d = rows * pitch
    return _finish(
        f"PinHeader-{rows}x{cols}_P{pitch}",
        pads,
        {"type": "header", "w": round_mm(body_w), "d": round_mm(body_d), "h": 2.5, "color": BODY_DEFAULT_COLORS["header"], "cx": 0.0, "cy": 0.0},
    )


def synth_usb_c() -> dict[str, Any]:
    pads: list[dict[str, Any]] = []
    # 12 signal/power SMD pads (0.5 mm pitch) + 4 shell THT pads.
    names = ["A1", "A4", "A5", "A6", "A7", "A8", "B5", "B6", "B7", "B8", "B9", "B12"]
    for i, name in enumerate(names):
        y = -2.75 + i * 0.5
        pads.append(_pad(name, -4.32, y, 1.15, 0.3, shape="oval"))
    for i, x in enumerate([-3.25, -1.0, 1.0, 3.25]):
        pads.append(_pad(str(13 + i), x, 3.55, 1.2, 1.9, shape="rect", layer="multi", drill=0.6))
    return _finish(
        "USB-C-SMD_16P",
        pads,
        {"type": "usb_c", "w": 8.94, "d": 7.35, "h": 3.2, "color": "#b8bdc3", "cx": 0.0, "cy": 0.0},
    )


def synth_button() -> dict[str, Any]:
    pads = [
        _pad("1", -3.2, 0.0, 1.3, 1.1, shape="oval"),
        _pad("2", 3.2, 0.0, 1.3, 1.1, shape="oval"),
        _pad("3", -3.2, 2.3, 1.3, 1.1, shape="oval"),
        _pad("4", 3.2, 2.3, 1.3, 1.1, shape="oval"),
    ]
    # Pads 1&2 are internally the same node, 3&4 the other; provide 2 pads for routing simplicity.
    pads = [
        _pad("1", -3.15, 1.15, 1.3, 1.1, shape="oval"),
        _pad("2", 3.15, 1.15, 1.3, 1.1, shape="oval"),
    ]
    return _finish(
        "TACT-SMD-3x6",
        pads,
        {"type": "button", "w": 3.6, "d": 3.0, "h": 2.5, "color": BODY_DEFAULT_COLORS["button"], "cx": 0.0, "cy": 1.15},
    )


def synth_crystal_3225() -> dict[str, Any]:
    pads = [
        _pad("1", -1.1, 0.85, 0.8, 0.9, shape="oval"),
        _pad("2", 1.1, 0.85, 0.8, 0.9, shape="oval"),
        _pad("3", 1.1, -0.85, 0.8, 0.9, shape="oval"),
        _pad("4", -1.1, -0.85, 0.8, 0.9, shape="oval"),
    ]
    return _finish(
        "XTAL-3225",
        pads,
        {"type": "crystal", "w": 3.2, "d": 2.5, "h": 0.8, "color": BODY_DEFAULT_COLORS["crystal"], "cx": 0.0, "cy": 0.0},
    )


def synth_mounting_hole(diameter: float = 3.2, pad: float = 5.6) -> dict[str, Any]:
    pads = [_pad("1", 0.0, 0.0, pad, pad, shape="ellipse", layer="multi", drill=diameter)]
    pads[0]["mechanical"] = True
    return _finish(
        "MountingHole",
        pads,
        {"type": "hole", "w": pad, "d": pad, "h": 0.0, "color": "#0e1012", "cx": 0.0, "cy": 0.0},
    )


def synth_testpad(num: str, x: float = 0.0, y: float = 0.0, size: float = 1.5) -> dict[str, Any]:
    # Plated test land (routable copper pad, NOT a mechanical drill hole).
    return _finish("TestPad-SMD-1.5", [_pad(num, x, y, size, size, shape="ellipse")], {"type": "block", "w": size, "d": size, "h": 0.05, "color": "#c79a45", "cx": x, "cy": y})


def synth_sot23_8() -> dict[str, Any]:
    """SOT-23-8 (pitch 0.65 mm, counter-clockwise pin 1 bottom-left -> 4 top-left, 5 top-right -> 8 bottom-right)."""
    ys = [-0.975, -0.325, 0.325, 0.975]
    pads: list[dict[str, Any]] = []
    left_nums = ["4", "3", "2", "1"]
    right_nums = ["5", "6", "7", "8"]
    for y, num in zip(ys, left_nums):
        pads.append(_pad(num, -1.05, y, 1.0, 0.38, shape="rect"))
    for y, num in zip(ys, right_nums):
        pads.append(_pad(num, 1.05, y, 1.0, 0.38, shape="rect"))
    pads.sort(key=lambda p: int(p["num"]))
    return _finish("SOT-23-8_L2.9-W1.6-P0.65", pads, {"type": "sot23", "w": 1.7, "d": 2.9, "h": 1.1, "color": BODY_DEFAULT_COLORS["sot23"], "cx": 0.0, "cy": 0.0})


def synth_tssop16() -> dict[str, Any]:
    """TSSOP-16 (pitch 0.65 mm, 0.38 mm lead width -> >=0.25 mm pad-to-pad gap)."""
    pads: list[dict[str, Any]] = []
    for i in range(8):
        y = -2.275 + i * 0.65
        pads.append(_pad(str(i + 1), -2.7, y, 1.3, 0.38, shape="oval"))
    for i in range(8):
        y = -2.275 + i * 0.65
        pads.append(_pad(str(16 - i), 2.7, y, 1.3, 0.38, shape="oval"))
    return _finish("TSSOP-16_L5.0-W4.4-P0.65", pads, {"type": "sop", "w": 4.4, "d": 5.0, "h": 1.0, "color": BODY_DEFAULT_COLORS["sop"], "cx": 0.0, "cy": 0.0})


def synth_tp4056() -> dict[str, Any]:
    """TP4056 ESOP-8 with exposed thermal pad 9 (EP -> GND)."""
    ys = [-1.905, -0.635, 0.635, 1.905]
    pads: list[dict[str, Any]] = []
    for y, num in zip(ys, (1, 2, 3, 4)):
        pads.append(_pad(str(num), -2.6, y, 1.3, 0.65, shape="rect"))
    for y, num in zip(ys, (8, 7, 6, 5)):
        pads.append(_pad(str(num), 2.6, y, 1.3, 0.65, shape="rect"))
    pads.append(_pad("9", 0.0, 0.0, 2.4, 2.4, shape="rect"))
    return _finish("ESOP-8-EP_L4.9-W3.9-P1.27", pads, {"type": "sop", "w": 3.9, "d": 4.9, "h": 1.5, "color": BODY_DEFAULT_COLORS["sop"], "cx": 0.0, "cy": 0.0})


def synth_tf_socket() -> dict[str, Any]:
    """MicroSD (TF) card socket signal pads 1..8 at 1.1 mm pitch (SD standard numbering)."""
    pads: list[dict[str, Any]] = []
    for i in range(8):
        x = -(7 * 1.1) / 2 + i * 1.1
        pads.append(_pad(str(i + 1), x, 3.2, 0.7, 1.5, shape="rect"))
    return _finish("TF-SOCKET-8P-P1.1", pads, {"type": "block", "w": 11.8, "d": 11.2, "h": 1.8, "color": "#b8bec6", "cx": 0.0, "cy": 0.0})


def synth_dc_terminal() -> dict[str, Any]:
    """2P 5.08 mm screw terminal block for external DC input."""
    pads = [
        _pad("1", -2.54, 0.0, 2.4, 2.6, shape="ellipse", layer="multi", drill=1.4),
        _pad("2", 2.54, 0.0, 2.4, 2.6, shape="ellipse", layer="multi", drill=1.4),
    ]
    return _finish("CONN-TH_2P-P5.08mm", pads, {"type": "header", "w": 10.16, "d": 7.4, "h": 8.0, "color": "#2b5c8f", "cx": 0.0, "cy": 0.0})


SYNTH_TEMPLATES = {
    "r0603": lambda: synth_chip("resistor", "0603"),
    "r0805": lambda: synth_chip("resistor", "0805"),
    "c0603": lambda: synth_chip("capacitor", "0603"),
    "c0805": lambda: synth_chip("capacitor", "0805"),
    "led0603": lambda: synth_chip("led", "0603"),
    "lqfp48": lambda: synth_qfp(48, 7.0, 0.5, 1.4, "LQFP"),
    "tqfp32": lambda: synth_qfp(32, 7.0, 0.8, 1.0, "TQFP"),
    "sop8": lambda: synth_sop(8),
    "sot23": lambda: synth_sot23(3),
    "sot23_5": lambda: synth_sot23(5),
    "sot223": synth_sot223,
    "header_1x4": lambda: synth_header(4, 1),
    "header_1x6": lambda: synth_header(6, 1),
    "header_1x8": lambda: synth_header(8, 1),
    "header_2x5": lambda: synth_header(5, 2),
    "usb_c": synth_usb_c,
    "button": synth_button,
    "crystal": synth_crystal_3225,
    "hole_m3": synth_mounting_hole,
}


# ---------------------------------------------------------------------------
# Extra role-specific synthetic footprints (fallbacks when official data is unavailable)
# ---------------------------------------------------------------------------


def synth_diode(size: str = "sma") -> dict[str, Any]:
    if size == "sod123":
        w, d, h, pad_w, pad_h, px = 2.7, 1.6, 1.1, 0.9, 1.0, 1.75
    else:  # SMA / DO-214AC
        w, d, h, pad_w, pad_h, px = 4.3, 2.6, 2.1, 1.5, 1.7, 2.9
    pads = [
        _pad("1", -px, 0.0, pad_w, pad_h, shape="rect"),
        _pad("2", px, 0.0, pad_w, pad_h, shape="rect"),
    ]
    return _finish(f"DIODE-{size.upper()}", pads, {"type": "diode", "w": w, "d": d, "h": h, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0})


def synth_ws2812() -> dict[str, Any]:
    pads = [
        _pad("1", -2.0, 1.9, 1.2, 1.0, shape="rect"),
        _pad("2", -0.65, 1.9, 1.0, 1.0, shape="rect"),
        _pad("3", 0.65, 1.9, 1.0, 1.0, shape="rect"),
        _pad("4", 2.0, 1.9, 1.2, 1.0, shape="rect"),
    ]
    # Pads are along the bottom edge only in this simplified fallback (rotated 5050).
    return _finish(
        "LED-SMD_4P-L5.0-W5.0",
        pads,
        {"type": "led", "w": 5.0, "d": 5.0, "h": 1.6, "color": "#202326", "cx": 0.0, "cy": 0.0},
    )


def synth_sensor(name: str, pins: int, w: float = 3.0, d: float = 3.0, h: float = 1.0) -> dict[str, Any]:
    pads: list[dict[str, Any]] = []
    if pins == 4:
        # 4-pin DFN sensor (AHT20 style): single row, 0.8 mm pitch, 0.55 mm pads.
        pos = [(-1.2, 1.55), (-0.4, 1.55), (0.4, 1.55), (1.2, 1.55)]
    else:
        pos = [(-1.0, 1.9), (0.0, 1.9), (1.0, 1.9), (1.0, -1.9), (0.0, -1.9), (-1.0, -1.9)]
    for i, (x, y) in enumerate(pos, start=1):
        pads.append(_pad(str(i), x, y, 0.55, 0.9, shape="rect"))
    return _finish("SENSOR-SMD", pads, {"type": "qfn", "w": w, "d": d, "h": h, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0})


def synth_buzzer() -> dict[str, Any]:
    pads = [
        _pad("1", -3.2, 0.0, 1.6, 1.4, shape="oval"),
        _pad("2", 3.2, 0.0, 1.6, 1.4, shape="oval"),
    ]
    return _finish("BUZZER-SMD-8530", pads, {"type": "can", "w": 8.5, "d": 8.5, "h": 3.2, "color": "#1f2124", "cx": 0.0, "cy": 0.0})


def synth_button4() -> dict[str, Any]:
    pads = [
        _pad("1", -3.15, -0.75, 1.3, 1.1, shape="oval"),
        _pad("2", 3.15, -0.75, 1.3, 1.1, shape="oval"),
        _pad("3", -3.15, 1.15, 1.3, 1.1, shape="oval"),
        _pad("4", 3.15, 1.15, 1.3, 1.1, shape="oval"),
    ]
    return _finish(
        "TACT-SMD-5.1x5.1",
        pads,
        {"type": "button", "w": 5.1, "d": 5.1, "h": 2.6, "color": BODY_DEFAULT_COLORS["button"], "cx": 0.0, "cy": 0.2},
    )


ROLE_PIN_FALLBACKS: dict[str, dict[str, str]] = {
    "button_tact": {"1": "1", "2": "2", "3": "1", "4": "2"},
    "crystal": {"XIN": "1", "GND1": "2", "XOUT": "3", "GND2": "4"},
    "diode": {"A": "2", "K": "1"},
    "sensor_aht20": {"VDD": "1", "SDA": "2", "GND": "3", "SCL": "4"},
    "sensor_bh1750": {"VCC": "1", "GND": "2", "SDA": "3", "SCL": "4", "ADDR": "5", "DVI": "6"},
    "flash_w25q64": {"CS": "1", "DO": "2", "WP": "3", "GND": "4", "DI": "5", "CLK": "6", "HOLD": "7", "VCC": "8"},
    "eeprom_at24c02": {"A0": "1", "A1": "2", "A2": "3", "GND": "4", "SDA": "5", "SCL": "6", "WP": "7", "VCC": "8"},
    "led_rgb_ws2812": {"VDD": "1", "DOUT": "2", "GND": "3", "DIN": "4"},
    "buzzer_smd": {"+": "1", "-": "2"},
    "usb_uart_ch340c": {"VCC": "16", "GND": "1", "TXD": "2", "RXD": "3", "D+": "5", "D-": "6"},
    "usb_uart_cp2102": {"VDD": "6", "VIO": "5", "GND": "3", "TXD": "26", "RXD": "25", "D+": "4", "D-": "5"},
    "can_transceiver": {"TXD": "1", "D": "1", "GND": "2", "VCC": "3", "RXD": "4", "R": "4", "CANL": "6", "CANH": "7", "RS": "8"},
    "rs485_transceiver": {"RO": "1", "RE": "2", "DE": "3", "DI": "4", "GND": "5", "A": "6", "B": "7", "VCC": "8"},
    "ina219": {"IN+": "1", "IN-": "2", "GND": "3", "VS": "4", "VCC": "4", "SCL": "5", "SDA": "6", "A0": "7", "A1": "8"},
    "charger_tp4056": {"TEMP": "1", "PROG": "2", "GND": "3", "VCC": "4", "BAT": "5", "STDBY": "6", "CHRG": "7", "CE": "8", "EP": "9"},
    "motor_drv8833": {
        "NSLEEP": "1", "AOUT1": "2", "AISEN": "3", "AOUT2": "4", "BOUT2": "5", "BISEN": "6", "BOUT1": "7",
        "NFAULT": "8", "BIN1": "9", "BIN2": "10", "VCP": "11", "VM": "12", "GND": "13", "VINT": "14", "AIN2": "15", "AIN1": "16",
    },
    "eth_w5500": {
        "TXN": "1", "TXP": "2", "RXN": "5", "RXP": "6", "EXRES1": "10", "TOCAP": "20", "VBG": "18", "1V2O": "22",
        "SPDLED": "24", "LINKLED": "25", "DUPLED": "26", "ACTLED": "27", "VDD": "28", "GND": "29", "XI": "30", "XO": "31",
        "SCSN": "32", "SCLK": "33", "MISO": "34", "MOSI": "35", "INTN": "36", "RSTN": "37",
        "AGND": "48", "AVDD": "21",
    },
    "header_1x4": {"1": "1", "2": "2", "3": "3", "4": "4"},
    "sd_socket": {"DAT2": "1", "CD": "2", "DAT3": "2", "CMD": "3", "MOSI": "3", "VDD": "4", "CLK": "5", "SCK": "5", "VSS": "6", "GND": "6", "DAT0": "7", "MISO": "7", "DAT1": "8"},
}


def role_fallback_footprint(role: str, package: str = "", category: str = "") -> dict[str, Any] | None:
    """Deterministic footprint templates keyed by design role (used only when no official footprint)."""
    pkg = f"{package} {category}".lower()
    if role.startswith("res_"):
        return synth_chip("resistor", "0805" if "0805" in pkg else "0603")
    if role.startswith("cap_"):
        return synth_chip("capacitor", "0805" if "0805" in pkg else "0603")
    if role in ("led_red", "led_green", "led_blue", "led_yellow"):
        return synth_chip("led", "0603")
    if role == "led_rgb_ws2812":
        return synth_ws2812()
    if role == "button_tact":
        return synth_button4()
    if role.startswith("crystal"):
        return synth_crystal_3225()
    if role == "header_1x6":
        return synth_header(6, 1)
    if role == "header_1x8":
        return synth_header(8, 1)
    if role == "header_2x5":
        return synth_header(5, 2)
    if role == "header_1x4":
        return synth_header(4, 1)
    if role == "diode_ss34":
        return synth_diode("sma")
    if role == "diode_1n4148w":
        return synth_diode("sod123")
    if role == "fet_2n7002":
        return synth_sot23(3)
    if role == "sensor_aht20":
        return synth_sensor("AHT20", 4)
    if role == "sensor_bh1750":
        return synth_sensor("BH1750", 6)
    if role in ("flash_w25q64", "eeprom_at24c02"):
        return synth_sop(8)
    if role == "buzzer_smd":
        return synth_buzzer()
    if role in ("mcu_stm32",):
        return synth_qfp(48, 7.0, 0.5, 1.4, "LQFP")
    if role in ("mcu_atmega",):
        return synth_qfp(32, 7.0, 0.8, 1.0, "TQFP")
    if role == "ldo_ams1117":
        return synth_sot223()
    if role == "usb_c_16p":
        return synth_usb_c()
    if role == "usb_uart_ch340c":
        return synth_sop(16)
    if role == "header_1x4":
        return synth_header(4, 1)
    if role == "ina219":
        return synth_sot23_8()
    if role == "motor_drv8833":
        return synth_tssop16()
    if role == "charger_tp4056":
        return synth_tp4056()
    if role == "sd_socket":
        return synth_tf_socket()
    if role == "eth_w5500":
        return synth_qfp(48, 7.0, 0.5, 1.4, "LQFP-48")
    if role in ("can_transceiver", "rs485_transceiver"):
        return synth_sop(8)
    if role == "test_point":
        return synth_testpad("1")
    if role == "dc_terminal":
        return synth_dc_terminal()
    if role in ("battery_conn", "header_2p"):
        return synth_header(2, 1, pitch=2.0)
    if role in ("crystal_12m", "crystal_25m"):
        return synth_crystal_3225()
    return None
