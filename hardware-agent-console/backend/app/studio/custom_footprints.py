"""Custom footprints, parametric footprint templates, KiCad import/export and pin-map import.

Storage lives in ``custom_footprints.json`` inside ``FP_DATA_DIR`` (if set) or the
Studio data directory.  Footprint dicts use the Studio convention:

* millimetres, local origin at the component anchor, +x right, +y down;
* pad layer ``top`` / ``bottom`` / ``multi`` (through-hole uses ``multi`` + ``drill`` > 0);
* shapes ``rect`` / ``oval`` / ``ellipse`` / ``roundrect`` (``circle`` normalises to ``ellipse``).
"""

from __future__ import annotations

import copy
import csv
import io
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from . import footprints as builtin_fp
from . import jlc_library, pin_edit
from .design import refresh_design_geometry

_NAME_RE = re.compile(r"^[^\s/\\:]{1,64}$")
_SHAPES = {"rect", "oval", "ellipse", "roundrect", "circle"}
_LAYERS = {"top", "bottom", "multi"}
_LAYER_ALIAS = {"f.cu": "top", "b.cu": "bottom", "top": "top", "bottom": "bottom", "multi": "multi", "*.cu": "multi"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _store_path() -> Path:
    base = Path(os.environ["FP_DATA_DIR"]) if os.environ.get("FP_DATA_DIR") else jlc_library.data_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "custom_footprints.json"


def _load_store() -> dict[str, Any]:
    path = _store_path()
    if not path.is_file():
        return {"footprints": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"footprints": {}}
    if not isinstance(data, dict) or not isinstance(data.get("footprints"), dict):
        return {"footprints": {}}
    return data


def _save_store(data: dict[str, Any]) -> None:
    path = _store_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _num(val: Any, default: float) -> float:
    try:
        v = float(val)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def validate_footprint(data: dict[str, Any], name: str | None = None) -> dict[str, Any]:
    """Validate and normalise a custom footprint dict; raises ``ValueError`` on bad input."""
    if not isinstance(data, dict):
        raise ValueError("封装数据必须是 JSON 对象")
    fp_name = str(name or data.get("name") or "").strip()
    if not _NAME_RE.match(fp_name):
        raise ValueError("封装名称须为 1-64 个字符，且不能包含空格、斜杠或冒号")
    raw_pads = data.get("pads")
    if not isinstance(raw_pads, list) or not raw_pads:
        raise ValueError("封装至少需要 1 个焊盘")
    if len(raw_pads) > 2000:
        raise ValueError("单个封装焊盘数量不能超过 2000")

    pads: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, rp in enumerate(raw_pads):
        if not isinstance(rp, dict):
            raise ValueError(f"第 {i + 1} 个焊盘不是对象")
        num = str(rp.get("num") if rp.get("num") is not None else "").strip()
        if not num or len(num) > 20 or any(ch.isspace() for ch in num):
            raise ValueError(f"第 {i + 1} 个焊盘编号无效：「{num}」（不能为空、含空格或超过 20 字符）")
        if num in seen:
            raise ValueError(f"焊盘编号「{num}」重复")
        seen.add(num)
        x, y = _num(rp.get("x"), float("nan")), _num(rp.get("y"), float("nan"))
        w, h = _num(rp.get("w"), float("nan")), _num(rp.get("h"), float("nan"))
        if not all(math.isfinite(v) for v in (x, y, w, h)):
            raise ValueError(f"焊盘 {num} 的 x/y/w/h 必须是有效数字")
        if not (-200.0 <= x <= 200.0 and -200.0 <= y <= 200.0):
            raise ValueError(f"焊盘 {num} 坐标超出范围（-200 ~ 200 mm）")
        if not (0.05 <= w <= 100.0 and 0.05 <= h <= 100.0):
            raise ValueError(f"焊盘 {num} 尺寸超出范围（0.05 ~ 100 mm）")
        shape = str(rp.get("shape") or "rect").strip().lower()
        if shape not in _SHAPES:
            raise ValueError(f"焊盘 {num} 形状「{shape}」不支持（可选 rect / oval / ellipse / roundrect / circle）")
        if shape == "circle":
            shape = "ellipse"
            h = w
        drill = _num(rp.get("drill"), 0.0)
        if drill < 0 or drill > 20.0:
            raise ValueError(f"焊盘 {num} 钻孔直径须在 0 ~ 20 mm 之间")
        if drill > 0 and drill >= min(w, h) - 1e-6:
            raise ValueError(f"焊盘 {num} 钻孔直径 {drill:g} mm 必须小于焊盘最小边长 {min(w, h):g} mm")
        layer = _LAYER_ALIAS.get(str(rp.get("layer") or ("multi" if drill > 0 else "top")).strip().lower())
        if layer is None or layer not in _LAYERS:
            raise ValueError(f"焊盘 {num} 层「{rp.get('layer')}」无效（可选 top / bottom / multi）")
        if drill > 0 and layer == "top":
            layer = "multi"
        if drill == 0 and layer == "multi":
            layer = "top"
        plated = bool(rp.get("plated")) if rp.get("plated") is not None else drill > 0
        pad: dict[str, Any] = {
            "num": num,
            "x": round(x, 3),
            "y": round(y, 3),
            "w": round(w, 3),
            "h": round(h, 3),
            "shape": shape,
            "layer": layer,
            "drill": round(drill, 3),
            "plated": plated,
        }
        lbl = str(rp.get("label") or "").strip()[:40]
        if lbl:
            pad["label"] = lbl
        pads.append(pad)

    xs = [p["x"] - p["w"] / 2 for p in pads] + [p["x"] + p["w"] / 2 for p in pads]
    ys = [p["y"] - p["h"] / 2 for p in pads] + [p["y"] + p["h"] / 2 for p in pads]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    bbox = {
        "x0": round(x0, 3), "y0": round(y0, 3), "x1": round(x1, 3), "y1": round(y1, 3),
        "w": round(x1 - x0, 3), "h": round(y1 - y0, 3),
    }
    rb = data.get("body") if isinstance(data.get("body"), dict) else {}
    body = {
        "type": str(rb.get("type") or data.get("body_type") or "block"),
        "w": round(max(0.2, _num(rb.get("w"), max(0.4, bbox["w"] * 0.75))), 3),
        "d": round(max(0.2, _num(rb.get("d"), max(0.4, bbox["h"] * 0.75))), 3),
        "h": round(max(0.0, _num(rb.get("h"), 1.2)), 3),
        "color": str(rb.get("color") or "#1b1d1f"),
        "cx": round(_num(rb.get("cx"), 0.0), 3),
        "cy": round(_num(rb.get("cy"), 0.0), 3),
    }
    return {
        "name": fp_name,
        "pads": pads,
        "bbox": bbox,
        "body": body,
        "model_3d": {"uuid": None, "name": fp_name},
        "source": "custom",
    }


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


def list_footprints() -> list[dict[str, Any]]:
    store = _load_store()["footprints"]
    out = []
    for name in sorted(store.keys()):
        entry = store[name] or {}
        fp = entry.get("data") or {}
        pads = fp.get("pads") or []
        out.append({
            "name": name,
            "pad_count": len(pads),
            "width_mm": (fp.get("bbox") or {}).get("w", 0),
            "height_mm": (fp.get("bbox") or {}).get("h", 0),
            "updated_at": entry.get("updated_at"),
            "description": entry.get("description", ""),
            "footprint": fp,
        })
    return out


def get_footprint(name: str) -> dict[str, Any] | None:
    name = str(name or "").strip()
    entry = _load_store()["footprints"].get(name)
    if entry:
        return copy.deepcopy(entry.get("data"))
    synth = builtin_fp.SYNTH_TEMPLATES.get(name)
    if synth is not None:
        fp = copy.deepcopy(synth())
        fp["source"] = "synthesized"
        return fp
    return None


def save_footprint(name: str, data: dict[str, Any], overwrite: bool = True, description: str = "") -> dict[str, Any]:
    fp = validate_footprint(data, name=name)
    store = _load_store()
    if not overwrite and name in store["footprints"]:
        raise ValueError(f"封装「{name}」已存在（如需覆盖请设置 overwrite=true）")
    store["footprints"][name] = {
        "data": fp,
        "updated_at": _now(),
        "description": str(description or data.get("description") or "")[:200],
    }
    _save_store(store)
    return fp


def delete_footprint(name: str) -> bool:
    store = _load_store()
    if name not in store["footprints"]:
        return False
    del store["footprints"][name]
    _save_store(store)
    return True


# ---------------------------------------------------------------------------
# Parametric templates
# ---------------------------------------------------------------------------

TEMPLATE_DEFS: list[dict[str, Any]] = [
    {"kind": "chip", "title": "片式元件 (0201–2512)", "params": {"size": "0603", "land_w": 0.9, "land_h": 0.95, "land_dx": 0.0}, "notes": "可选 size=0201/0402/0603/0805/1206/1210/1812/2512；可用 land_w/land_h/land_dx 自定义焊盘与间距"},
    {"kind": "qfp", "title": "QFP / LQFP 四边引脚", "params": {"pins": 48, "pitch": 0.5, "body": 7.0, "lead_w": 0.3, "lead_l": 1.4, "ep": False, "ep_size": 3.5}, "notes": "引脚数须为 4 的倍数；ep=true 时添加中心散热焊盘（编号 pins+1）"},
    {"kind": "qfn", "title": "QFN 方形扁平无引脚", "params": {"pins": 32, "pitch": 0.5, "body": 5.0, "pad_w": 0.28, "pad_l": 0.85, "ep_size": 3.1, "ep_num": 33}, "notes": "ep_size>0 时生成编号 ep_num 的中央裸焊盘；自动添加 pad label 便于按名称映射网络"},
    {"kind": "sop", "title": "SOP / SOIC 两侧引脚", "params": {"pins": 8, "pitch": 1.27, "body_w": 3.9, "body_l": 4.9, "lead_w": 0.55, "lead_l": 1.05}, "notes": "pins 为偶数；左列自上而下 1..n/2，右列自下而上，逆时针编号"},
    {"kind": "tssop", "title": "TSSOP / SSOP 细间距", "params": {"pins": 16, "pitch": 0.65, "body_w": 4.4, "body_l": 5.0, "lead_w": 0.32, "lead_l": 0.95}, "notes": "TSSOP/SSOP 默认 0.65 mm 间距，可改 pitch"},
    {"kind": "sot23", "title": "SOT-23 (3/4/5/6 脚)", "params": {"pins": 5, "pitch": 0.95, "span_y": 2.3}, "notes": "支持 3、4、5、6 引脚 SOT-23 封装"},
    {"kind": "sot223", "title": "SOT-223 三端稳压", "params": {"pitch": 2.3, "span_y": 6.4, "tab_w": 3.4}, "notes": "1-2-3 三引脚 + 大散热焊盘 4"},
    {"kind": "dip", "title": "DIP 直插封装", "params": {"pins": 8, "pitch": 2.54, "row_span": 7.62, "pad_dia": 1.6, "drill": 0.8}, "notes": "通孔封装（layer=multi），1 号脚方形焊盘"},
    {"kind": "header", "title": "排针 / 排母 (多排多列)", "params": {"cols": 4, "rows": 1, "pitch": 2.54, "pad_dia": 1.7, "drill": 1.0, "smd": False}, "notes": "可设 1xN / 2xN / 多排；smd=true 生成贴片焊盘（无需钻孔）"},
    {"kind": "bga", "title": "BGA 球栅阵列", "params": {"rows": 8, "cols": 8, "pitch": 0.8, "ball_dia": 0.45, "depopulate_corners": 0, "start_letter": "A"}, "notes": "行列标签 A1..（跳过字母 I/O/Q/S/X/Z 可设 letter_alphabet 自定义）；depopulate_corners 挖空四角数量"},
    {"kind": "to220", "title": "TO-220 功率封装", "params": {"pins": 3, "pitch": 2.54, "row_span": 5.08, "drill": 1.2, "pad_dia": 2.4, "tab": True}, "notes": "TO-220-3 通孔功率封装，可选散热片安装孔"},
    {"kind": "grid", "title": "任意网格阵列焊盘", "params": {"rows": 4, "cols": 4, "pitch_x": 2.0, "pitch_y": 2.0, "pad_w": 1.2, "pad_h": 1.2, "drill": 0.0, "numbered_by_row": True}, "notes": "自定义任意行列焊盘矩阵，支持通孔（drill>0）或表贴"},
]

_CHIP_DIMS = {
    # size: (body_l, body_w, land_dx_from_center, land_w, land_h)
    "0201": (0.6, 0.3, 0.30, 0.30, 0.32),
    "0402": (1.0, 0.5, 0.48, 0.55, 0.60),
    "0603": (1.6, 0.8, 0.78, 0.90, 0.95),
    "0805": (2.0, 1.25, 0.95, 1.05, 1.30),
    "1206": (3.2, 1.6, 1.45, 1.20, 1.75),
    "1210": (3.2, 2.5, 1.45, 1.20, 2.65),
    "1812": (4.5, 3.2, 2.05, 1.50, 3.30),
    "2512": (6.3, 3.2, 2.85, 1.80, 3.40),
}

BGA_LETTERS = "ABCDEFGHJKLMNPRSTUVW"


def _bga_label(r: int, c: int, alphabet: str) -> str:
    return f"{alphabet[r % len(alphabet)]}{c + 1}"


def generate_template(kind: str, name: str | None = None, **params: Any) -> dict[str, Any]:
    """Generate a validated footprint from a parametric template kind."""
    kind = str(kind or "").strip().lower()
    if kind == "soic" or kind == "ssop":
        kind = "sop" if kind == "soic" else "tssop"
    pads: list[dict[str, Any]] = []
    body = {"type": "block", "w": 4.0, "d": 4.0, "h": 1.2, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}
    fp_name = name or kind.upper()

    if kind == "chip":
        size = str(params.get("size") or "0603")
        bl, bw, dx, lw, lh = _CHIP_DIMS.get(size, _CHIP_DIMS["0603"])
        lw = _num(params.get("land_w"), lw)
        lh = _num(params.get("land_h"), lh)
        dx = dx + _num(params.get("land_dx"), 0.0)
        pads = [
            {"num": "1", "x": -round(dx, 3), "y": 0, "w": round(lw, 3), "h": round(lh, 3), "shape": "rect"},
            {"num": "2", "x": round(dx, 3), "y": 0, "w": round(lw, 3), "h": round(lh, 3), "shape": "rect"},
        ]
        fp_name = name or f"CUSTOM-{size}"
        body = {"type": "chip", "w": bl, "d": bw, "h": _num(params.get("height"), 0.55), "color": str(params.get("color") or "#1c1d1f"), "cx": 0.0, "cy": 0.0}

    elif kind in ("qfp", "qfn"):
        is_qfn = kind == "qfn"
        pins = int(_num(params.get("pins"), 32))
        if pins < 4 or pins > 400 or pins % 4 != 0:
            raise ValueError("QFP/QFN 引脚数须为 4 ~ 400 且是 4 的倍数")
        per = pins // 4
        pitch = _num(params.get("pitch"), 0.5)
        body_d = _num(params.get("body"), 5.0 if is_qfn else 7.0)
        lead_w = _num(params.get("pad_w" if is_qfn else "lead_w"), 0.28 if is_qfn else 0.3)
        lead_l = _num(params.get("pad_l" if is_qfn else "lead_l"), 0.85 if is_qfn else 1.4)
        span = body_d / 2 + lead_l / 2 - (0.1 if is_qfn else 0.2)
        yspan = (per - 1) * pitch / 2
        for i in range(per):
            pads.append({"num": str(i + 1), "x": -round(span, 3), "y": round(-yspan + i * pitch, 3), "w": round(lead_l, 3), "h": round(lead_w, 3), "shape": "rect" if is_qfn else "oval"})
        for i in range(per):
            pads.append({"num": str(per + i + 1), "x": round(-yspan + i * pitch, 3), "y": round(span, 3), "w": round(lead_w, 3), "h": round(lead_l, 3), "shape": "rect" if is_qfn else "oval"})
        for i in range(per):
            pads.append({"num": str(2 * per + i + 1), "x": round(span, 3), "y": round(yspan - i * pitch, 3), "w": round(lead_l, 3), "h": round(lead_w, 3), "shape": "rect" if is_qfn else "oval"})
        for i in range(per):
            pads.append({"num": str(3 * per + i + 1), "x": round(yspan - i * pitch, 3), "y": round(-span, 3), "w": round(lead_w, 3), "h": round(lead_l, 3), "shape": "rect" if is_qfn else "oval"})
        has_ep = bool(params.get("ep")) if is_qfn else bool(params.get("ep", False))
        if is_qfn:
            ep_size = _num(params.get("ep_size"), 3.1)
            has_ep = ep_size > 0
        else:
            ep_size = _num(params.get("ep_size"), max(1.5, body_d * 0.5))
        if has_ep and ep_size > 0:
            ep_num = str(params.get("ep_num") or (pins + 1))
            pads.append({"num": ep_num, "x": 0.0, "y": 0.0, "w": round(ep_size, 3), "h": round(ep_size, 3), "shape": "rect", "label": "EP"})
        fp_name = name or f"{'QFN' if is_qfn else 'LQFP'}-{pins}_{body_d:g}x{body_d:g}mm"
        body = {"type": "qfn" if is_qfn else "qfp", "w": body_d, "d": body_d, "h": _num(params.get("height"), 0.85 if is_qfn else 1.4), "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind in ("sop", "tssop"):
        is_tssop = kind == "tssop"
        pins = int(_num(params.get("pins"), 16 if is_tssop else 8))
        if pins < 2 or pins % 2 != 0 or pins > 200:
            raise ValueError("SOP/TSSOP 引脚数须为 2 ~ 200 的偶数")
        per = pins // 2
        pitch = _num(params.get("pitch"), 0.65 if is_tssop else 1.27)
        bw = _num(params.get("body_w"), 4.4 if is_tssop else 3.9)
        bl = _num(params.get("body_l"), 5.0 if is_tssop else 4.9)
        lead_w = _num(params.get("lead_w"), 0.32 if is_tssop else 0.55)
        lead_l = _num(params.get("lead_l"), 0.95 if is_tssop else 1.05)
        sx = bw / 2 + lead_l / 2 - 0.1
        yspan = (per - 1) * pitch / 2
        for i in range(per):
            pads.append({"num": str(i + 1), "x": -round(sx, 3), "y": round(-yspan + i * pitch, 3), "w": round(lead_l, 3), "h": round(lead_w, 3), "shape": "oval"})
        for i in range(per):
            pads.append({"num": str(pins - i), "x": round(sx, 3), "y": round(yspan - i * pitch, 3), "w": round(lead_l, 3), "h": round(lead_w, 3), "shape": "oval"})
        fp_name = name or f"{'TSSOP' if is_tssop else 'SOIC'}-{pins}_{bl:g}x{bw:g}_P{pitch:g}"
        body = {"type": "sop", "w": bl, "d": bw, "h": _num(params.get("height"), 1.0 if is_tssop else 1.5), "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind == "sot23":
        pins = int(_num(params.get("pins"), 5))
        if pins not in (3, 4, 5, 6):
            raise ValueError("SOT-23 引脚数仅支持 3 / 4 / 5 / 6")
        pitch = _num(params.get("pitch"), 0.95)
        sy = _num(params.get("span_y"), 2.3) / 2
        xs = [-pitch, 0.0, pitch]
        if pins == 3:
            pads = [
                {"num": "1", "x": xs[0], "y": sy, "w": 0.65, "h": 1.0, "shape": "oval"},
                {"num": "2", "x": xs[2], "y": sy, "w": 0.65, "h": 1.0, "shape": "oval"},
                {"num": "3", "x": 0.0, "y": -sy, "w": 0.65, "h": 1.0, "shape": "oval"},
            ]
        else:
            top_n = pins // 2
            bot_n = pins - top_n
            b_spacing = (2 * pitch) if bot_n == 2 and pins == 4 else pitch
            t_spacing = (2 * pitch) if top_n == 2 else pitch
            for i in range(bot_n):
                pads.append({"num": str(i + 1), "x": round((i - (bot_n - 1) / 2) * b_spacing, 3), "y": sy, "w": 0.65, "h": 1.0, "shape": "oval"})
            for i in range(top_n):
                col = top_n - 1 - i
                pads.append({"num": str(bot_n + i + 1), "x": round((col - (top_n - 1) / 2) * t_spacing, 3), "y": -sy, "w": 0.65, "h": 1.0, "shape": "oval"})
        fp_name = name or f"SOT-23-{pins}_P{pitch:g}"
        body = {"type": "sot23", "w": 2.9, "d": 1.6, "h": 1.1, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind == "sot223":
        pitch = _num(params.get("pitch"), 2.3)
        sy = _num(params.get("span_y"), 6.4) / 2
        tab_w = _num(params.get("tab_w"), 3.4)
        pads = [
            {"num": "1", "x": -pitch, "y": sy, "w": 1.0, "h": 1.6, "shape": "oval"},
            {"num": "2", "x": 0.0, "y": sy, "w": 1.0, "h": 1.6, "shape": "oval"},
            {"num": "3", "x": pitch, "y": sy, "w": 1.0, "h": 1.6, "shape": "oval"},
            {"num": "4", "x": 0.0, "y": -sy, "w": round(tab_w, 3), "h": 1.6, "shape": "rect"},
        ]
        fp_name = name or "SOT-223"
        body = {"type": "sot223", "w": 6.5, "d": 3.5, "h": 1.65, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind in ("dip", "header", "to220"):
        if kind == "dip":
            pins = int(_num(params.get("pins"), 8))
            if pins < 2 or pins % 2 != 0:
                raise ValueError("DIP 引脚数须为正偶数")
            pitch = _num(params.get("pitch"), 2.54)
            row_span = _num(params.get("row_span"), 7.62)
            per = pins // 2
            for i in range(per):
                pads.append({"num": str(i + 1), "x": -row_span / 2, "y": round((i - (per - 1) / 2) * pitch, 3), "w": 0, "h": 0, "shape": "rect" if i == 0 else "ellipse", "drill": _num(params.get("drill"), 0.8), "layer": "multi"})
            for i in range(per):
                pads.append({"num": str(pins - i), "x": row_span / 2, "y": round(((per - 1) - i - (per - 1) / 2) * pitch, 3), "w": 0, "h": 0, "shape": "ellipse", "drill": _num(params.get("drill"), 0.8), "layer": "multi"})
            pd = _num(params.get("pad_dia"), 1.6)
            for p in pads:
                p["w"] = p["h"] = pd
            fp_name = name or f"DIP-{pins}_W{row_span:g}mm"
            body = {"type": "block", "w": max(6.0, per * pitch), "d": row_span * 0.65, "h": 3.3, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}
        elif kind == "header":
            cols = max(1, min(50, int(_num(params.get("cols"), 4))))
            rows = max(1, min(20, int(_num(params.get("rows"), 1))))
            pitch = _num(params.get("pitch"), 2.54)
            pd = _num(params.get("pad_dia"), 1.7)
            drill = 0.0 if params.get("smd") else _num(params.get("drill"), 1.0)
            for r in range(rows):
                for c in range(cols):
                    pads.append({
                        "num": str(r * cols + c + 1),
                        "x": round((c - (cols - 1) / 2) * pitch, 3),
                        "y": round((r - (rows - 1) / 2) * pitch, 3),
                        "w": pd, "h": pd, "shape": "rect" if (r == 0 and c == 0) else "ellipse",
                        "layer": "multi" if drill > 0 else "top", "drill": drill,
                    })
            fp_name = name or f"HDR-{rows}x{cols}_P{pitch:g}"
            body = {"type": "header", "w": cols * pitch, "d": rows * pitch, "h": _num(params.get("height"), 2.5), "color": "#1f2124", "cx": 0.0, "cy": 0.0}
        else:  # to220
            pins = int(_num(params.get("pins"), 3))
            pitch = _num(params.get("pitch"), 2.54)
            row_span = _num(params.get("row_span"), 5.08)
            pd = _num(params.get("pad_dia"), 2.4)
            drill = _num(params.get("drill"), 1.2)
            for i in range(pins):
                pads.append({"num": str(i + 1), "x": round((i - (pins - 1) / 2) * pitch, 3), "y": row_span / 2, "w": pd, "h": pd, "shape": "rect" if i == 0 else "ellipse", "layer": "multi", "drill": drill})
            if params.get("tab", True):
                pads.append({"num": str(pins + 1), "x": 0.0, "y": -1.5, "w": 5.6, "h": 5.6, "shape": "ellipse", "layer": "multi", "drill": 3.4, "plated": False, "label": "TAB"})
            fp_name = name or f"TO-220-{pins}"
            body = {"type": "block", "w": 10.0, "d": 4.5, "h": 4.5, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind == "bga":
        rows = int(_num(params.get("rows"), 8))
        cols = int(_num(params.get("cols"), 8))
        if not (1 <= rows <= 60 and 1 <= cols <= 60) or rows * cols > 2000:
            raise ValueError("BGA 行列须在 1~60 之间且总球数不超过 2000")
        pitch = _num(params.get("pitch"), 0.8)
        dia = _num(params.get("ball_dia"), min(0.6, pitch * 0.6))
        dep = max(0, int(_num(params.get("depopulate_corners"), 0)))
        alpha = str(params.get("letter_alphabet") or BGA_LETTERS).upper()
        idx = 1
        for r in range(rows):
            for c in range(cols):
                if dep > 0 and ((r < dep and c < dep) or (r < dep and c >= cols - dep) or (r >= rows - dep and c < dep) or (r >= rows - dep and c >= cols - dep)):
                    continue
                pads.append({
                    "num": str(idx),
                    "label": _bga_label(r, c, alpha),
                    "x": round((c - (cols - 1) / 2) * pitch, 3),
                    "y": round((r - (rows - 1) / 2) * pitch, 3),
                    "w": round(dia, 3), "h": round(dia, 3), "shape": "ellipse",
                })
                idx += 1
        span = max(rows, cols) * pitch
        fp_name = name or f"BGA-{rows}x{cols}_P{pitch:g}"
        body = {"type": "qfn", "w": span, "d": span, "h": _num(params.get("height"), 1.1), "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}

    elif kind == "grid":
        rows = max(1, min(60, int(_num(params.get("rows"), 4))))
        cols = max(1, min(60, int(_num(params.get("cols"), 4))))
        px = _num(params.get("pitch_x"), 2.0)
        py = _num(params.get("pitch_y"), 2.0)
        pw = _num(params.get("pad_w"), 1.2)
        ph = _num(params.get("pad_h"), 1.2)
        drill = _num(params.get("drill"), 0.0)
        by_row = params.get("numbered_by_row", True)
        for r in range(rows):
            for c in range(cols):
                n = r * cols + c + 1 if by_row else c * rows + r + 1
                pads.append({
                    "num": str(n),
                    "x": round((c - (cols - 1) / 2) * px, 3),
                    "y": round((r - (rows - 1) / 2) * py, 3),
                    "w": pw, "h": ph, "shape": "rect" if n == 1 else "rect",
                    "layer": "multi" if drill > 0 else "top", "drill": drill,
                })
        fp_name = name or f"GRID-{rows}x{cols}_P{px:g}x{py:g}"
    else:
        raise ValueError(f"未知封装模板「{kind}」，可选：{', '.join(t['kind'] for t in TEMPLATE_DEFS)}")

    labels = params.get("labels")
    if isinstance(labels, dict):
        for p in pads:
            lbl = str(labels.get(p["num"]) or "").strip()
            if lbl:
                p["label"] = lbl[:40]

    clean_params = {k: v for k, v in params.items() if isinstance(v, (int, float, str, bool))}
    out = validate_footprint({"name": fp_name, "pads": pads, "body": body}, name=fp_name)
    out["source"] = "template"
    out["template"] = {"kind": kind, "params": clean_params}
    return out


def list_templates() -> dict[str, Any]:
    return {
        "parametric": TEMPLATE_DEFS,
        "builtin": sorted(builtin_fp.SYNTH_TEMPLATES.keys()),
    }


def _rect_gap(a: dict[str, Any], b: dict[str, Any]) -> float:
    dx = max(0.0, abs(a["x"] - b["x"]) - (a["w"] + b["w"]) / 2)
    dy = max(0.0, abs(a["y"] - b["y"]) - (a["h"] + b["h"]) / 2)
    if dx == 0 and dy == 0:
        return -min(a["w"], b["w"], a["h"], b["h"])  # overlapping
    return math.hypot(dx, dy)


def inspect_footprint(data: dict[str, Any]) -> dict[str, Any]:
    """Validate a footprint and run DFM-style checks (annular ring, pad spacing, courtyard)."""
    fp = validate_footprint(data)
    pads = fp["pads"]
    warnings: list[str] = []
    annulars: list[float] = []
    th_count = 0
    for p in pads:
        if p["drill"] > 0:
            th_count += 1
            ring = (min(p["w"], p["h"]) - p["drill"]) / 2
            annulars.append(round(ring, 4))
            if p.get("plated", True) and ring < 0.15:
                warnings.append(f"焊盘 {p['num']} 金属化孔环宽仅 {ring:.3f} mm（建议 ≥0.15 mm 以保证孔铜可靠性）")
            if p["layer"] == "multi" and p["drill"] <= 0:
                warnings.append(f"焊盘 {p['num']} 标记为多层但钻孔为 0")
    min_gap: float | None = None
    overlaps: list[str] = []
    for i in range(len(pads)):
        for j in range(i + 1, len(pads)):
            g = _rect_gap(pads[i], pads[j])
            if min_gap is None or g < min_gap:
                min_gap = round(g, 4)
            if g < -1e-4 and pads[i]["layer"] == pads[j]["layer"]:
                overlaps.append(f"{pads[i]['num']}&{pads[j]['num']}")
            elif 0 <= g < 0.1 and pads[i]["layer"] == pads[j]["layer"]:
                warnings.append(f"焊盘 {pads[i]['num']} 与 {pads[j]['num']} 间距仅 {g:.3f} mm（易连锡，建议 ≥0.15 mm）")
                break
    if overlaps:
        warnings.append(f"同层焊盘存在重叠：{', '.join(overlaps[:10])}" + ("…" if len(overlaps) > 10 else ""))
    return {
        "ok": True,
        "footprint": fp,
        "pad_count": len(pads),
        "th_count": th_count,
        "smd_count": len(pads) - th_count,
        "width_mm": fp["bbox"]["w"],
        "height_mm": fp["bbox"]["h"],
        "min_annular_ring_mm": min(annulars) if annulars else None,
        "min_pad_gap_mm": min_gap,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# KiCad .kicad_mod S-expression export / import
# ---------------------------------------------------------------------------


def _kicad_layer(pad: dict[str, Any]) -> str:
    return {"top": "F.Cu", "bottom": "B.Cu", "multi": "*.Cu"}.get(pad.get("layer", "top"), "F.Cu")


def export_kicad(fp: dict[str, Any]) -> str:
    """Serialize a footprint dict to KiCad ``.kicad_mod`` text."""
    fp = validate_footprint(fp)
    name = fp["name"].replace('"', "")
    lines = [
        f'(footprint "{name}"',
        "  (version 20221018)",
        '  (generator "HardwareEngineer")',
        f'  (layer "{_kicad_layer(fp["pads"][0])}")',
        f'  (descr "Custom footprint {name} exported by HardwareEngineer")',
        f'  (attr {"through_hole" if any(p["layer"] == "multi" for p in fp["pads"]) else "smd"})',
    ]
    body = fp["body"]
    bw, bd = body["w"] / 2, body["d"] / 2
    lines.append(f'  (fp_rect (start {-bw:.3f} {-bd:.3f}) (end {bw:.3f} {bd:.3f}) (layer "F.SilkS") (width 0.12) (fill none))')
    for p in fp["pads"]:
        kind = "thru_hole" if p["layer"] == "multi" and p["drill"] > 0 else "smd"
        shape_map = {"rect": "rect", "oval": "oval", "ellipse": "oval", "roundrect": "roundrect"}
        sh = shape_map.get(p["shape"], "rect")
        cu = _kicad_layer(p)
        layers = f'"{cu}" "F.Paste" "F.Mask"' if kind == "smd" and cu == "F.Cu" else (
            f'"{cu}" "B.Paste" "B.Mask"' if kind == "smd" else '"*.Cu" "*.Mask"'
        )
        pad_line = f'  (pad "{p["num"]}" {kind} {sh} (at {p["x"]:g} {p["y"]:g}) (size {p["w"]:g} {p["h"]:g}) (layers {layers})'
        if p["drill"] > 0:
            pad_line += f' (drill {p["drill"]:g})'
        if p["shape"] == "roundrect":
            pad_line += " (roundrect_rratio 0.25)"
        if not p.get("plated", True) and kind == "thru_hole":
            pad_line = pad_line.replace("thru_hole", "np_thru_hole")
        pad_line += ")"
        lines.append(pad_line)
    lines.append(")")
    return "\n".join(lines) + "\n"


def _parse_sexp(text: str) -> list[Any]:
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', text)
    stack: list[list[Any]] = []
    root: list[Any] = []
    for tok in tokens:
        if tok == "(":
            node: list[Any] = []
            if stack:
                stack[-1].append(node)
            else:
                root = node
            stack.append(node)
        elif tok == ")":
            if not stack:
                raise ValueError("KiCad 文件括号不匹配（多余的右括号）")
            stack.pop()
        else:
            if not stack:
                continue
            if tok.startswith('"') and tok.endswith('"'):
                val = tok[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            else:
                try:
                    val = float(tok)
                except ValueError:
                    val = tok
            stack[-1].append(val)
    if stack:
        raise ValueError("KiCad 文件括号不匹配（未闭合的左括号）")
    return root


def _children(node: list[Any], tag: str) -> list[list[Any]]:
    return [x for x in node[1:] if isinstance(x, list) and x and x[0] == tag]


def _child(node: list[Any], tag: str) -> list[Any] | None:
    for x in node[1:]:
        if isinstance(x, list) and x and x[0] == tag:
            return x
    return None


def _after(node: list[Any], tag: str) -> list[Any]:
    out = []
    for x in node[1:]:
        if x == tag:
            return out
        out.append(x)
    return out


def import_kicad(text: str, name: str | None = None) -> dict[str, Any]:
    """Parse KiCad ``.kicad_mod`` text into a Studio custom footprint dict."""
    if not text or "(" not in text:
        raise ValueError("请提供有效的 KiCad .kicad_mod 文本内容")
    tree = _parse_sexp(text)
    if not tree or tree[0] != "footprint":
        raise ValueError("不是有效的 KiCad 封装文件（根节点应为 footprint）")
    raw_name = str(tree[1]) if len(tree) > 1 and isinstance(tree[1], str) else "CUSTOM_KICAD"
    safe_name = re.sub(r"[^\w\-.+一-龥]+", "_", name or raw_name).strip("_")[:64] or "CUSTOM_KICAD"
    pads: list[dict[str, Any]] = []
    for node in _children(tree, "pad"):
        # (pad "num" type shape (at ...) (size ...) (layers ...) (drill ...))
        if len(node) < 4:
            continue
        num = str(node[1])
        ptype = str(node[2]).lower()
        shape = str(node[3]).lower()
        at = _child(node, "at") or [0.0, 0.0]
        size = _child(node, "size") or [1.0, 1.0]
        drill_node = _child(node, "drill")
        drill = float(drill_node[1]) if drill_node and len(drill_node) > 1 and isinstance(drill_node[1], (int, float)) else 0.0
        x = float(at[1]) if len(at) > 1 and isinstance(at[1], (int, float)) else 0.0
        y = float(at[2]) if len(at) > 2 and isinstance(at[2], (int, float)) else 0.0
        w = float(size[1]) if len(size) > 1 and isinstance(size[1], (int, float)) else 1.0
        h = float(size[2]) if len(size) > 2 and isinstance(size[2], (int, float)) else w
        layers_node = _child(node, "layers") or []
        layers_str = " ".join(str(x) for x in layers_node[1:])
        if ptype == "np_thru_hole":
            layer = "multi"
        elif ptype == "thru_hole" or drill > 0:
            layer = "multi"
        elif "F.Cu" in layers_str:
            layer = "top"
        elif "B.Cu" in layers_str:
            layer = "bottom"
        else:
            layer = "top"
        shape_norm = "rect" if shape == "rect" else ("roundrect" if shape == "roundrect" else "oval")
        # Skip mechanical pads with no size
        if w <= 0 or h <= 0:
            continue
        pad = {
            "num": num,
            "x": round(x, 3),
            "y": round(y, 3),
            "w": round(w, 3),
            "h": round(h, 3),
            "shape": shape_norm,
            "layer": layer if ptype != "np_thru_hole" else "multi",
            "drill": round(max(0.0, drill), 3),
            "plated": ptype != "np_thru_hole" and drill > 0,
        }
        if ptype == "np_thru_hole" and drill >= min(w, h):
            # Non-plated mechanical mounting hole: enlarge copper-free ring or keep oval w/h above drill
            pad["w"] = round(drill + 0.2, 3)
            pad["h"] = round(drill + 0.2, 3)
        pads.append(pad)
    if not pads:
        raise ValueError("KiCad 文件中没有可识别的焊盘 (pad ...)")
    body_type = "sop" if len(pads) > 4 else "block"
    body = {"type": body_type, "w": max(1.0, max(p["x"] for p in pads) - min(p["x"] for p in pads)) * 0.7 or 2.0, "d": max(1.0, max(p["y"] for p in pads) - min(p["y"] for p in pads)) * 0.7 or 2.0, "h": 1.2, "color": "#1b1d1f", "cx": 0.0, "cy": 0.0}
    return validate_footprint({"name": safe_name, "pads": pads, "body": body}, name=safe_name)


# ---------------------------------------------------------------------------
# Apply footprint to component & batch pin-map import
# ---------------------------------------------------------------------------


def apply_custom_footprint(design: dict[str, Any], ref: str, footprint: dict[str, Any]) -> dict[str, Any]:
    """Replace ``ref``'s footprint, remapping existing nets by pad number then label."""
    fp = validate_footprint(footprint)
    ref = str(ref or "").strip()
    comp = next((c for c in design.get("components") or [] if str(c["ref"]) == ref), None)
    if comp is None:
        raise ValueError(f"元件 {ref or '?'} 不存在于当前设计中")

    design.setdefault("original_footprints", {}).setdefault(ref, copy.deepcopy(comp.get("footprint") or {}))
    design.setdefault("original_pin_labels", {}).setdefault(ref, copy.deepcopy(comp.get("pin_labels") or {}))

    old_labels = dict(comp.get("pin_labels") or {})
    # Enrich fallback labels from pin_map reverse lookup
    for fname, nums in (comp.get("pin_map") or {}).items():
        for n in nums or []:
            old_labels.setdefault(str(n), str(fname))

    new_pads = fp["pads"]
    by_num = {str(p["num"]): p for p in new_pads}
    by_label: dict[str, list[dict[str, Any]]] = {}
    for p in new_pads:
        lbl = str(p.get("label") or "").strip()
        if lbl:
            by_label.setdefault(lbl.lower(), []).append(p)

    # Map each old pad -> new pad num (None if dropped)
    old_pad_nums: set[str] = set()
    for net in design.get("nets") or []:
        for p in net.get("pins") or []:
            if str(p.get("ref")) == ref:
                old_pad_nums.add(str(p["pad"]))
    old_pad_nums.update(str(p["num"]) for p in (comp.get("footprint") or {}).get("pads") or [])

    pad_remap: dict[str, str | None] = {}
    used_new: set[str] = set()
    for old_num in sorted(old_pad_nums):
        lbl = str(old_labels.get(old_num) or "").strip()
        target_num: str | None = None
        if old_num in by_num and old_num not in used_new:
            target_num = old_num
        else:
            candidates = by_label.get(lbl.lower(), []) if lbl else []
            for cand in candidates:
                if str(cand["num"]) not in used_new:
                    target_num = str(cand["num"])
                    break
            if target_num is None and lbl and lbl in by_num and lbl not in used_new:
                target_num = lbl
        pad_remap[old_num] = target_num
        if target_num is not None:
            used_new.add(target_num)

    # Rewrite net pins for this ref
    dropped: list[dict[str, Any]] = []
    old_net_pads: set[str] = set()
    for net in design.get("nets") or []:
        kept_pins = []
        for p in net.get("pins") or []:
            if str(p.get("ref")) != ref:
                kept_pins.append(p)
                continue
            old_pad = str(p["pad"])
            old_net_pads.add(old_pad)
            new_pad = pad_remap.get(old_pad)
            if new_pad is None:
                dropped.append({"pad": old_pad, "net": net.get("name")})
            else:
                kept_pins.append({"ref": ref, "pad": new_pad})
        net["pins"] = kept_pins

    new_pin_labels = {str(k): str(v) for k, v in (comp.get("pin_labels") or {}).items()}
    # Remap existing custom labels to new pad numbers and merge footprint labels
    remapped_labels: dict[str, str] = {}
    for old_num, lbl in new_pin_labels.items():
        new_num = pad_remap.get(old_num)
        if new_num and new_num not in remapped_labels and lbl:
            remapped_labels[new_num] = lbl
    for p in new_pads:
        lbl = str(p.get("label") or "").strip()
        if lbl and str(p["num"]) not in remapped_labels:
            remapped_labels[str(p["num"])] = lbl

    comp["footprint"] = copy.deepcopy(fp)
    comp["footprint_name"] = fp["name"]
    comp["footprint_source"] = "custom"
    comp["footprint_modified"] = True
    comp["pin_labels"] = remapped_labels
    comp["pin_map"] = {}  # old pin_map pad numbers may no longer apply

    design["nets"] = [n for n in design.get("nets") or [] if n.get("pins")]
    refresh_design_geometry(design)
    for net in design.get("nets") or []:
        net["pad_count"] = len(net.get("pins") or [])
    design["nets"] = [n for n in design.get("nets") if (n.get("pad_count") or 0) > 0]

    warnings: list[str] = []
    if dropped:
        warnings.append(f"{ref} 更换封装后有 {len(dropped)} 个旧焊盘在新封装中找不到对应编号或引脚名，其网络已移除：" + "、".join(f"{d['pad']}({d['net']})" for d in dropped[:8]) + ("…" if len(dropped) > 8 else ""))
    warnings.append(f"{ref} 焊盘数量：原 {len(old_pad_nums)} → 新 {len(new_pads)}；建议执行自动布线更新铜皮并检查 DRC")

    return {
        "changed": True,
        "ref": ref,
        "footprint": fp["name"],
        "pad_count": len(new_pads),
        "old_pad_count": len(old_pad_nums),
        "old_connected_count": len(old_net_pads),
        "mapped": len(old_net_pads) - len(dropped),
        "dropped": dropped,
        "warnings": warnings,
        "nets": len(design.get("nets") or []),
        "pin_labels": comp["pin_labels"],
    }


def parse_pin_map_input(items: Any) -> list[dict[str, Any]]:
    """Accept CSV text, whitespace-separated lines or a list of dicts for pin-map import."""
    rows: list[dict[str, Any]] = []
    if isinstance(items, str):
        txt = items.strip()
        if not txt:
            return []
        if txt.startswith("["):
            return parse_pin_map_input(json.loads(txt))
        # CSV (comma/semicolon/tab) or whitespace separated
        sample = txt.splitlines()[0]
        delim = "," if "," in sample else (";" if ";" in sample else ("\t" if "\t" in sample else None))
        if delim:
            reader = csv.reader(io.StringIO(txt), delimiter=delim)
            raw_rows = [[c.strip() for c in r if c is not None and str(c).strip()] for r in reader]
            raw_rows = [r for r in raw_rows if r]
        else:
            raw_rows = [[c.strip() for c in re.split(r"[\s,]+", line.strip()) if c.strip()] for line in txt.splitlines() if line.strip() and not line.strip().startswith("#")]
        for r in raw_rows:
            low = [c.lower() for c in r]
            if low and low[0] in ("ref", "designator", "位号", "component"):
                continue
            if len(r) < 2:
                rows.append({"ref": r[0] if r else "", "pad": "", "net": None, "_bad": "每行至少需要 ref, pad"})
                continue
            rows.append({"ref": r[0], "pad": r[1], "net": r[2] if len(r) > 2 else "", "label": r[3] if len(r) > 3 else None})
        return rows
    if isinstance(items, list):
        for it in items:
            if not isinstance(it, dict):
                rows.append({"ref": "", "pad": "", "_bad": "条目必须是对象 {ref, pad, net}"})
                continue
            rows.append({
                "ref": it.get("ref") or it.get("designator") or it.get("component") or "",
                "pad": it.get("pad") if it.get("pad") is not None else (it.get("pin") if it.get("pin") is not None else it.get("num")),
                "net": it.get("net"),
                "label": it.get("label"),
            })
        return rows
    raise ValueError("引脚映射表必须是 CSV 文本或对象列表")


def import_pin_map(design: dict[str, Any], spec: dict[str, Any], items: Any, mode: str = "move") -> dict[str, Any]:
    """Batch import pin-net assignments (and optional pin labels) into ``design`` in place.

    ``mode="move"`` moves pads to the target net (default); ``mode="strict"`` refuses to
    move a pad that is already connected to a different net.
    """
    mode = str(mode or "move").lower()
    rows = parse_pin_map_input(items)
    pin_net: dict[tuple[str, str], str] = {}
    for n in design.get("nets") or []:
        for p in n.get("pins") or []:
            pin_net[(str(p["ref"]), str(p["pad"]))] = str(n["name"])
    comps = {str(c["ref"]): c for c in design.get("components") or []}

    edits: list[dict[str, Any]] = []
    extra_warnings: list[str] = []
    skipped = 0
    for r in rows:
        ref = str(r.get("ref") or "").strip()
        pad = str(r.get("pad") if r.get("pad") is not None else "").strip()
        if r.get("_bad") or not ref or not pad:
            skipped += 1
            extra_warnings.append(f"已跳过无效行（ref={ref or '?'}, pad={pad or '?'}）：{r.get('_bad') or '字段缺失'}")
            continue
        if ref not in comps:
            skipped += 1
            extra_warnings.append(f"元件 {ref} 不存在，已跳过其引脚映射")
            continue
        comp = comps[ref]
        pads_exist = {str(p["num"]) for p in (comp.get("footprint") or {}).get("pads") or []}
        if pad not in pads_exist:
            skipped += 1
            extra_warnings.append(f"{ref} 的封装不含焊盘 {pad}，已跳过")
            continue
        net_raw = r.get("net")
        net = str(net_raw).strip() if net_raw is not None else ""
        if mode == "strict" and net:
            cur = pin_net.get((ref, pad))
            if cur and cur != net:
                skipped += 1
                extra_warnings.append(f"严格模式：{ref}.{pad} 当前属于网络 {cur}，拒绝改接到 {net}")
                continue
        edits.append({"op": "set", "ref": ref, "pad": pad, "net": net})
        if r.get("label") is not None and str(r.get("label")).strip():
            edits.append({"op": "label_pin", "ref": ref, "pad": pad, "label": str(r["label"]).strip()[:40]})

    result = pin_edit.apply_pin_edits(design, spec, edits)
    result["warnings"] = (result.get("warnings") or []) + extra_warnings
    result["imported"] = len(rows) - skipped
    result["skipped"] = skipped
    result["mode"] = mode
    return result
