"""Pin & footprint editing for Studio PCB designs.

Supported operations (applied sequentially in one request):

* ``set`` / ``connect``  - move a pad to another net (or create a brand-new net)
* ``disconnect``         - remove a pad from its net
* ``swap``               - exchange the nets of two pads on the same component
* ``update_pad``         - edit pad local geometry (``x, y, w, h, shape, layer, drill, plated``),
                           rename pad number (``new_num``) and/or set pin label (``label``)
* ``add_pad``            - add a new pad to a component footprint (optional ``net`` / ``label``)
* ``remove_pad``         - remove a pad from a component footprint and its net
* ``reset_footprint``    - restore the original build-time footprint from ``original_footprints``
* ``move_comp``          - move / rotate a component on the board (``x, y, rotation``)

After applying edits the netlist is rebuilt (net ids / colours / widths preserved
where possible), ``pads_world`` / courtyards / ``body_world`` are refreshed via
``refresh_design_geometry`` so the router, DRC, Gerber/BOM/CPL exporters and the
3D scene all read consistent geometry.  The caller re-runs auto-routing (or, when
``reroute=False``, DRC + 3D scene only and warns that traces are stale).
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

from .design import POWER_NETS, SIGNAL_PALETTE, refresh_design_geometry
from .extra_roles import build_pin_labels

POWER_COLORS = {"GND": "#2f6b5e", "+5V": "#c8432f", "+3V3": "#d97706"}

_NET_NAME_RE = re.compile(r"^[^\s]{1,40}$")
_PAD_NUM_RE = re.compile(r"^[^\s]{1,20}$")
_SHAPES = {"rect", "ellipse", "oval", "circle", "roundrect"}
_LAYERS = {"top", "bottom", "multi"}


def _pad_set(comp: dict[str, Any]) -> set[str]:
    return {str(p["num"]) for p in (comp.get("footprint") or {}).get("pads") or []}


def _local_pad(comp: dict[str, Any], num: str) -> dict[str, Any] | None:
    for p in (comp.get("footprint") or {}).get("pads") or []:
        if str(p["num"]) == num:
            return p
    return None


def _fnum(val: Any, lo: float, hi: float) -> float | None:
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(max(lo, min(hi, v)), 4)


def _reverse_pin_names(comp: dict[str, Any]) -> dict[str, str]:
    rev: dict[str, list[str]] = {}
    for name, nums in (comp.get("pin_map") or {}).items():
        for n in nums or []:
            rev.setdefault(str(n), []).append(name)
    return {k: "/".join(dict.fromkeys(v)) for k, v in rev.items()}


def _nat_key(ref: str) -> tuple[str, int, str]:
    m = re.match(r"^([A-Za-z_]+)(\d+)$", ref or "")
    if m:
        return (m.group(1), int(m.group(2)), ref)
    return (ref or "", 0, ref)


def pin_table(design: dict[str, Any]) -> dict[str, Any]:
    """Return editable pin table: every component with full pad geometry, labels and nets."""
    pin_net: dict[tuple[str, str], str] = {}
    for net in design.get("nets") or []:
        for p in net.get("pins") or []:
            pin_net[(str(p["ref"]), str(p["pad"]))] = net["name"]
    originals = design.get("original_footprints") or {}
    comps: list[dict[str, Any]] = []
    for comp in sorted(design.get("components") or [], key=lambda c: _nat_key(c.get("ref", ""))):
        pads_raw = (comp.get("footprint") or {}).get("pads") or []
        if not pads_raw:
            continue
        names = _reverse_pin_names(comp)
        labels = build_pin_labels(comp)
        pads = []
        for pad in pads_raw:
            num = str(pad["num"])
            pads.append({
                "num": num,
                "name": names.get(num, ""),
                "label": labels.get(num) or names.get(num) or num,
                "net": pin_net.get((comp["ref"], num)),
                "x": round(float(pad.get("x") or 0.0), 4),
                "y": round(float(pad.get("y") or 0.0), 4),
                "w": round(float(pad.get("w") or 0.5), 4),
                "h": round(float(pad.get("h") or 0.5), 4),
                "shape": str(pad.get("shape") or "rect"),
                "layer": str(pad.get("layer") or "top"),
                "drill": round(float(pad.get("drill") or 0.0), 4),
                "plated": bool(pad.get("plated", True if float(pad.get("drill") or 0.0) > 0 else False)),
            })
        body = (comp.get("footprint") or {}).get("body") or {}
        comps.append({
            "ref": comp["ref"],
            "role": comp.get("role", ""),
            "display_role": comp.get("display_role") or comp.get("role", ""),
            "value": comp.get("value", ""),
            "mpn": comp.get("mpn", ""),
            "package": comp.get("package", ""),
            "part_code": comp.get("part_code"),
            "footprint_name": comp.get("footprint_name", ""),
            "footprint_source": comp.get("footprint_source") or "",
            "footprint_modified": bool(comp.get("footprint_modified")),
            "x": round(float(comp.get("x") or 0.0), 4),
            "y": round(float(comp.get("y") or 0.0), 4),
            "rotation": int(comp.get("rotation") or 0) % 360,
            "body": {
                "type": body.get("type", "block"),
                "cx": float(body.get("cx") or 0.0),
                "cy": float(body.get("cy") or 0.0),
                "w": float(body.get("w") or 0.0),
                "d": float(body.get("d") or 0.0),
                "h": float(body.get("h") or 0.0),
                "color": body.get("color", "#202326"),
            },
            "courtyard_local": comp.get("courtyard_local") or None,
            "original_available": comp["ref"] in originals,
            "pin_count": len(pads),
            "connected_count": sum(1 for p in pads if p["net"]),
            "pads": pads,
        })
    nets = [
        {
            "name": n["name"],
            "class": n.get("class", "signal"),
            "width": n.get("width"),
            "color": n.get("color", "#888888"),
            "pad_count": len(n.get("pins") or []),
        }
        for n in design.get("nets") or []
    ]
    return {"components": comps, "nets": nets}


def _clean_pad_map(comp: dict[str, Any], old_num: str, new_num: str | None) -> None:
    """Replace or remove ``old_num`` inside ``pin_map`` lists (keeping function names intact)."""
    pm = comp.get("pin_map") or {}
    for key in list(pm.keys()):
        nums: list[str] = []
        for n in pm.get(key) or []:
            s = str(n)
            if s == old_num:
                if new_num is not None and new_num not in nums:
                    nums.append(new_num)
            elif s not in nums:
                nums.append(s)
        if nums:
            pm[key] = nums
        else:
            pm.pop(key, None)


def apply_pin_edits(design: dict[str, Any], spec: dict[str, Any], edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply pin/geometry edits in place to ``design`` and rebuild nets + world geometry.

    Returns ``{"applied": [...], "warnings": [...], "changed": bool, "geometry_changed": bool, "nets": int}``.
    Invalid edits are skipped with a warning instead of raising.
    """
    applied: list[str] = []
    warnings: list[str] = []
    geom_changed = False
    comps = {str(c["ref"]): c for c in design.get("components") or []}
    pad_sets = {ref: _pad_set(c) for ref, c in comps.items()}

    # Working copy of nets: name -> {"class", "width", "color", "pins": [[ref, pad], ...]}
    nets: dict[str, dict[str, Any]] = {}
    for n in design.get("nets") or []:
        name = str(n["name"])
        nets[name] = {
            "class": n.get("class") or ("power" if name in POWER_NETS else "signal"),
            "width": n.get("width"),
            "color": n.get("color"),
            "pins": [[str(p["ref"]), str(p["pad"])] for p in (n.get("pins") or [])],
        }
    pin_net: dict[tuple[str, str], str] = {
        (ref, pad): name for name, n in nets.items() for ref, pad in n["pins"]
    }

    def _remove(ref: str, pad: str) -> str | None:
        cur = pin_net.pop((ref, pad), None)
        if cur is not None and cur in nets:
            nets[cur]["pins"] = [x for x in nets[cur]["pins"] if not (x[0] == ref and x[1] == pad)]
        return cur

    def _add(net_name: str, ref: str, pad: str) -> None:
        if net_name not in nets:
            nets[net_name] = {
                "class": "power" if net_name in POWER_NETS else "signal",
                "width": None,
                "color": None,
                "pins": [],
            }
        if [ref, pad] not in nets[net_name]["pins"]:
            nets[net_name]["pins"].append([ref, pad])
        pin_net[(ref, pad)] = net_name

    def _rename_pad_net(ref: str, old_num: str, new_num: str) -> None:
        cur = pin_net.pop((ref, old_num), None)
        if cur is not None and cur in nets:
            for pair in nets[cur]["pins"]:
                if pair[0] == ref and pair[1] == old_num:
                    pair[1] = new_num
            pin_net[(ref, new_num)] = cur

    for idx, raw in enumerate(edits or []):
        edit = raw or {}
        op = str(edit.get("op") or "set").lower()
        ref = str(edit.get("ref") or "").strip()
        if ref not in comps:
            warnings.append(f"第 {idx + 1} 条修改已忽略：元件 {ref or '?'} 不存在")
            continue
        comp = comps[ref]
        foot = comp.setdefault("footprint", {"pads": []})
        fp_pads = foot.setdefault("pads", [])

        if op == "move_comp":
            changes: list[str] = []
            nx = _fnum(edit.get("x"), -100.0, 400.0) if edit.get("x") is not None else None
            ny = _fnum(edit.get("y"), -100.0, 400.0) if edit.get("y") is not None else None
            if edit.get("x") is not None and nx is None:
                warnings.append(f"{ref} 的 X 坐标无效，已忽略该字段")
            if edit.get("y") is not None and ny is None:
                warnings.append(f"{ref} 的 Y 坐标无效，已忽略该字段")
            if nx is not None and abs(nx - float(comp.get("x") or 0.0)) > 1e-6:
                comp["x"] = nx
                changes.append(f"X={nx:g}mm")
            if ny is not None and abs(ny - float(comp.get("y") or 0.0)) > 1e-6:
                comp["y"] = ny
                changes.append(f"Y={ny:g}mm")
            if edit.get("rotation") is not None:
                rot_f = _fnum(edit.get("rotation"), -360.0, 720.0)
                if rot_f is None or abs(rot_f - round(rot_f)) > 1e-6 or int(round(rot_f)) % 90 != 0:
                    warnings.append(f"{ref} 旋转角需为 90° 的倍数（0/90/180/270）")
                else:
                    nr = int(rot_f) % 360
                    if nr != int(comp.get("rotation") or 0) % 360:
                        comp["rotation"] = nr
                        changes.append(f"旋转={nr}°")
            if changes:
                refresh_comp_geometry(comp)
                applied.append(f"{ref} 位置/姿态调整（{'，'.join(changes)}）")
                geom_changed = True
                # Warn about courtyard collisions or out-of-board placement right away.
                bw = float(spec.get("actual_width_mm") or spec.get("width_mm") or 0.0)
                bh = float(spec.get("actual_height_mm") or spec.get("height_mm") or 0.0)
                cw = comp.get("courtyard_world") or {}
                if bw > 0 and bh > 0 and (cw.get("x0", 0) < 0 or cw.get("y0", 0) < 0 or cw.get("x1", 0) > bw or cw.get("y1", 0) > bh):
                    warnings.append(f"{ref} 外框超出板框边界（DRC 将报告板边间距违规）")
                for other in design.get("components") or []:
                    if other["ref"] == ref:
                        continue
                    oc = other.get("courtyard_world") or {}
                    if not cw or not oc:
                        continue
                    if cw.get("x0", 0) < oc.get("x1", 0) - 0.05 and cw.get("x1", 0) > oc.get("x0", 0) + 0.05 \
                            and cw.get("y0", 0) < oc.get("y1", 0) - 0.05 and cw.get("y1", 0) > oc.get("y0", 0) + 0.05:
                        warnings.append(f"{ref} 移动后与 {other['ref']} 的外框重叠（请重新布线前检查 DRC）")
            else:
                warnings.append(f"{ref} 的位置/旋转未发生变化")
            continue

        if op == "reset_footprint":
            orig = (design.get("original_footprints") or {}).get(ref)
            if not orig:
                warnings.append(f"{ref} 没有保存原始封装快照，无法恢复（合成/新建元件）")
                continue
            comp["footprint"] = copy.deepcopy(orig)
            orig_labels = (design.get("original_pin_labels") or {}).get(ref)
            if orig_labels is not None:
                comp["pin_labels"] = copy.deepcopy(orig_labels)
            else:
                comp["pin_labels"] = build_pin_labels(comp)
            comp["footprint_modified"] = False
            new_set = _pad_set(comp)
            for pad_num in list(pad_sets[ref]):
                if pad_num not in new_set:
                    _remove(ref, pad_num)
                    pin_net.pop((ref, pad_num), None)
            pad_sets[ref] = new_set
            refresh_comp_geometry(comp)
            geom_changed = True
            applied.append(f"{ref} 恢复原始封装（{len(new_set)} 个焊盘，已清理不存在的焊盘网络）")
            continue

        if op == "add_pad":
            num_raw = edit.get("pad") if edit.get("pad") is not None else (edit.get("new_num") or edit.get("num"))
            if num_raw is None or not str(num_raw).strip():
                numeric = [int(n) for n in pad_sets[ref] if str(n).isdigit()]
                num = str(max(numeric) + 1) if numeric else f"P{len(pad_sets[ref]) + 1}"
            else:
                num = str(num_raw).strip()
            if not _PAD_NUM_RE.match(num):
                warnings.append(f"{ref} 新焊盘编号「{num}」无效（不能含空格，最长 20 字符）")
                continue
            if num in pad_sets[ref]:
                warnings.append(f"{ref} 已存在焊盘 {num}，无法重复新增")
                continue
            xs_right = [float(p.get("x") or 0.0) + float(p.get("w") or 1.0) / 2.0 for p in fp_pads]
            def_x = round(max(xs_right) + 1.8, 2) if xs_right else 0.0
            px = _fnum(edit.get("x"), -60.0, 60.0) if edit.get("x") is not None else def_x
            py = _fnum(edit.get("y"), -60.0, 60.0) if edit.get("y") is not None else 0.0
            pw = _fnum(edit.get("w"), 0.15, 25.0) if edit.get("w") is not None else 1.4
            ph = _fnum(edit.get("h"), 0.15, 25.0) if edit.get("h") is not None else (pw or 1.4)
            drill = _fnum(edit.get("drill"), 0.0, 10.0) if edit.get("drill") is not None else 0.0
            shape = str(edit.get("shape") or ("ellipse" if (drill or 0) > 0 else "rect")).lower()
            if shape == "circle":
                shape = "ellipse"
            if shape not in _SHAPES:
                shape = "rect"
            layer = str(edit.get("layer") or ("multi" if (drill or 0) > 0 else "top")).lower()
            if layer not in _LAYERS:
                layer = "multi" if (drill or 0) > 0 else "top"
            if px is None or py is None or pw is None or ph is None or drill is None:
                warnings.append(f"{ref} 新焊盘几何数值无效")
                continue
            new_pad: dict[str, Any] = {
                "num": num, "x": px, "y": py, "w": pw, "h": ph,
                "shape": shape, "layer": layer, "drill": drill,
                "plated": bool(edit.get("plated")) if edit.get("plated") is not None else (drill > 0),
            }
            fp_pads.append(new_pad)
            pad_sets[ref].add(num)
            label_txt = str(edit.get("label") or "").strip()[:40]
            if label_txt:
                comp.setdefault("pin_labels", {})[num] = label_txt
            net_name = str(edit.get("net") or "").strip()
            if net_name:
                if not _NET_NAME_RE.match(net_name):
                    warnings.append(f"新焊盘 {ref}.{num} 已创建，但网络名「{net_name}」无效，保持未连接")
                else:
                    _add(net_name, ref, num)
            comp["footprint_modified"] = True
            refresh_comp_geometry(comp)
            geom_changed = True
            msg = f"{ref} 新增焊盘 {num}（{px:g}, {py:g} mm，{pw:g}×{ph:g} mm）"
            if net_name and _NET_NAME_RE.match(net_name):
                msg += f" → {net_name}"
            applied.append(msg)
            continue

        if op == "remove_pad":
            pad_rm = str(edit.get("pad") or "").strip()
            if not pad_rm or pad_rm not in pad_sets[ref]:
                warnings.append(f"第 {idx + 1} 条修改已忽略：{ref} 的封装不含焊盘 {pad_rm or '?'}")
                continue
            old_net = _remove(ref, pad_rm)
            pin_net.pop((ref, pad_rm), None)
            foot["pads"] = [p for p in fp_pads if str(p["num"]) != pad_rm]
            pad_sets[ref].discard(pad_rm)
            _clean_pad_map(comp, pad_rm, None)
            if isinstance(comp.get("pin_labels"), dict):
                comp["pin_labels"].pop(pad_rm, None)
            comp["footprint_modified"] = True
            refresh_comp_geometry(comp)
            geom_changed = True
            applied.append(f"{ref} 删除焊盘 {pad_rm}（原网络 {old_net or '未连接'}）")
            continue

        if op == "update_pad":
            pad_u = str(edit.get("pad") or "").strip()
            if not pad_u or pad_u not in pad_sets[ref]:
                warnings.append(f"第 {idx + 1} 条修改已忽略：{ref} 的封装不含焊盘 {pad_u or '?'}")
                continue
            target = _local_pad(comp, pad_u)
            if target is None:
                warnings.append(f"{ref}.{pad_u} 焊盘数据缺失")
                continue
            changes: list[str] = []
            pad_changed = False
            for field, lo, hi, label_name in (
                ("x", -60.0, 60.0, "X"), ("y", -60.0, 60.0, "Y"),
                ("w", 0.15, 25.0, "宽"), ("h", 0.15, 25.0, "高"),
            ):
                if edit.get(field) is None:
                    continue
                val = _fnum(edit.get(field), lo, hi)
                if val is None:
                    warnings.append(f"{ref}.{pad_u} 的 {label_name} 数值无效，已忽略")
                    continue
                if abs(val - float(target.get(field) or 0.0)) > 1e-6:
                    target[field] = val
                    changes.append(f"{label_name}={val:g}")
                    pad_changed = True
            if edit.get("drill") is not None:
                dv = _fnum(edit.get("drill"), 0.0, 10.0)
                if dv is None:
                    warnings.append(f"{ref}.{pad_u} 的钻孔数值无效，已忽略")
                elif abs(dv - float(target.get("drill") or 0.0)) > 1e-6:
                    target["drill"] = dv
                    if dv == 0:
                        target["layer"] = "top"
                    elif dv > 0 and target.get("layer") == "top" and edit.get("layer") is None:
                        target["layer"] = "multi"
                    changes.append(f"钻孔={dv:g}mm")
                    pad_changed = True
            if edit.get("plated") is not None and bool(edit.get("plated")) != bool(target.get("plated", False)):
                target["plated"] = bool(edit.get("plated"))
                pad_changed = True
            if edit.get("shape") is not None:
                sh = str(edit.get("shape") or "").lower().strip()
                if sh == "circle":
                    sh = "ellipse"
                if sh not in _SHAPES:
                    warnings.append(f"{ref}.{pad_u} 不支持的焊盘形状「{sh}」（可选 rect / ellipse / oval / roundrect）")
                elif sh != str(target.get("shape") or "rect"):
                    target["shape"] = sh
                    changes.append(f"形状={sh}")
                    pad_changed = True
            if edit.get("layer") is not None:
                ly = str(edit.get("layer") or "").lower().strip()
                if ly not in _LAYERS:
                    warnings.append(f"{ref}.{pad_u} 不支持的焊盘层「{ly}」（可选 top / bottom / multi）")
                elif ly != str(target.get("layer") or "top"):
                    target["layer"] = ly
                    changes.append(f"层={ly}")
                    pad_changed = True

            label_override_given = edit.get("label") is not None
            if label_override_given:
                lbl = str(edit.get("label") or "").strip()[:40]
                labels_d = comp.setdefault("pin_labels", {})
                old_lbl = labels_d.get(pad_u)
                if lbl:
                    if old_lbl != lbl:
                        labels_d[pad_u] = lbl
                        pad_changed = True
                elif pad_u in labels_d:
                    labels_d.pop(pad_u, None)
                    pad_changed = True

            new_num_raw = edit.get("new_num")
            final_num = pad_u
            if new_num_raw is not None and str(new_num_raw).strip() and str(new_num_raw).strip() != pad_u:
                new_num = str(new_num_raw).strip()
                if not _PAD_NUM_RE.match(new_num):
                    warnings.append(f"{ref}.{pad_u} 新编号「{new_num}」无效（不能含空格，最长 20 字符）")
                elif new_num in pad_sets[ref]:
                    warnings.append(f"{ref} 已存在焊盘 {new_num}，焊盘编号修改已忽略（其余修改仍生效）")
                else:
                    target["num"] = new_num
                    _rename_pad_net(ref, pad_u, new_num)
                    _clean_pad_map(comp, pad_u, new_num)
                    labels_d = comp.setdefault("pin_labels", {})
                    if pad_u in labels_d and not label_override_given:
                        labels_d[new_num] = labels_d.pop(pad_u)
                    elif label_override_given and pad_u in labels_d:
                        labels_d[new_num] = labels_d.pop(pad_u)
                    pad_sets[ref].discard(pad_u)
                    pad_sets[ref].add(new_num)
                    changes.append(f"焊盘编号 {pad_u}→{new_num}")
                    final_num = new_num
                    pad_changed = True

            if pad_changed:
                comp["footprint_modified"] = True
                refresh_comp_geometry(comp)
                geom_changed = True
                applied.append(f"{ref}.{final_num} 焊盘更新（{'，'.join(changes)}）" if changes else f"{ref}.{final_num} 焊盘属性已更新")
            else:
                warnings.append(f"{ref}.{pad_u} 焊盘参数无变化")
            continue

        if op == "swap":
            a = str(edit.get("a") or "").strip()
            b = str(edit.get("b") or "").strip()
            if not a or not b:
                warnings.append(f"第 {idx + 1} 条修改已忽略：交换需要两个焊盘编号")
                continue
            if a == b:
                warnings.append(f"{ref} 的两个焊盘相同（{a}），无需交换")
                continue
            missing = [p for p in (a, b) if p not in pad_sets.get(ref, set())]
            if missing:
                warnings.append(f"第 {idx + 1} 条修改已忽略：{ref} 的封装不含焊盘 {', '.join(missing)}")
                continue
            na = pin_net.get((ref, a))
            nb = pin_net.get((ref, b))
            if na == nb:
                warnings.append(f"{ref}.{a} 与 {ref}.{b} 已在同一网络「{na or '未连接'}」，无需交换")
                continue
            _remove(ref, a)
            _remove(ref, b)
            if nb:
                _add(nb, ref, a)
            if na:
                _add(na, ref, b)
            applied.append(f"{ref}.{a}（{na or '空'}）↔ {ref}.{b}（{nb or '空'}）")
            continue
        if op == "label_pin":
            pad_l = str(edit.get("pad") or "").strip()
            if not pad_l or pad_l not in pad_sets[ref]:
                warnings.append(f"第 {idx + 1} 条修改已忽略：{ref} 的封装不含焊盘 {pad_l or '?'}")
                continue
            lbl = str(edit.get("label") or "").strip()[:40]
            labels_d = comp.setdefault("pin_labels", {})
            if lbl:
                if labels_d.get(pad_l) != lbl:
                    labels_d[pad_l] = lbl
                    applied.append(f"{ref}.{pad_l} 引脚名设为「{lbl}」")
                else:
                    warnings.append(f"{ref}.{pad_l} 引脚名已是「{lbl}」")
            elif pad_l in labels_d:
                labels_d.pop(pad_l, None)
                applied.append(f"{ref}.{pad_l} 清除自定义引脚名（恢复默认）")
            else:
                warnings.append(f"{ref}.{pad_l} 没有自定义引脚名可清除")
            continue
        if op == "rename_net":
            old_name = str(edit.get("net") or "").strip()
            new_name = str(edit.get("new_net") or edit.get("label") or "").strip()
            if not old_name or old_name not in nets:
                warnings.append(f"第 {idx + 1} 条修改已忽略：网络「{old_name or '?'}」不存在")
                continue
            if not _NET_NAME_RE.match(new_name):
                warnings.append(f"第 {idx + 1} 条修改已忽略：新网络名「{new_name}」无效（不能为空/含空白，最长 40 字符）")
                continue
            if old_name == new_name:
                warnings.append(f"网络「{old_name}」名称未变化")
                continue
            old_pins = list(nets[old_name]["pins"])
            for r_pin, p_pin in old_pins:
                _remove(r_pin, p_pin)
                _add(new_name, r_pin, p_pin)
            nets.pop(old_name, None)
            applied.append(f"网络改名 {old_name} → {new_name}（{len(old_pins)} 个焊盘）")
            continue
        pad = str(edit.get("pad") or "").strip()
        if not pad or pad not in pad_sets.get(ref, set()):
            warnings.append(f"第 {idx + 1} 条修改已忽略：{ref} 的封装不含焊盘 {pad or '?'}")
            continue
        if op == "disconnect":
            old = _remove(ref, pad)
            if old is None:
                warnings.append(f"{ref}.{pad} 本来就没有连接")
            else:
                applied.append(f"断开 {ref}.{pad}（原网络 {old}）")
            continue
        # default: "set" / "connect"
        net = str(edit.get("net") or "").strip()
        if not net:
            old = _remove(ref, pad)
            if old is None:
                warnings.append(f"{ref}.{pad} 本来就没有连接")
            else:
                applied.append(f"断开 {ref}.{pad}（原网络 {old}）")
            continue
        if not _NET_NAME_RE.match(net):
            warnings.append(f"第 {idx + 1} 条修改已忽略：网络名「{net}」不能包含空白且最长 40 字符")
            continue
        old = pin_net.get((ref, pad))
        if old == net:
            warnings.append(f"{ref}.{pad} 已经连接到 {net}，无需修改")
            continue
        _remove(ref, pad)
        _add(net, ref, pad)
        applied.append(f"{ref}.{pad}：{old or '未连接'} → {net}")

    net_changed = _nets_touched(edits)
    need_net_rebuild = net_changed or geom_changed
    if not applied and not geom_changed:
        return {
            "applied": [], "warnings": warnings, "changed": False,
            "geometry_changed": False, "nets": len(design.get("nets") or []),
        }

    # Drop empty nets; single-pin nets are kept as dangling nets so edits stay
    # reversible and the router simply skips them (0 connections).
    if need_net_rebuild:
        old_by_name = {str(n["name"]): n for n in design.get("nets") or []}
        old_order = [str(n["name"]) for n in design.get("nets") or []]
        kept = [name for name in nets if len(nets[name]["pins"]) >= 1]
        order = [name for name in old_order if name in kept]
        order += sorted(name for name in kept if name not in order)

        used_ids: set[int] = set()
        max_id = max([int(n.get("id") or 0) for n in design.get("nets") or []] or [0])
        palette_used = {n.get("color") for n in design.get("nets") or [] if n.get("color")}
        palette_i = 0
        signal_count = sum(1 for n in design.get("nets") or [] if n.get("class") != "power")
        out_nets: list[dict[str, Any]] = []
        for name in order:
            src = old_by_name.get(name)
            if src and src.get("id") is not None and int(src["id"]) not in used_ids:
                nid = int(src["id"])
            else:
                max_id += 1
                nid = max_id
            used_ids.add(nid)
            color = (src or {}).get("color")
            if not color:
                if name in POWER_COLORS:
                    color = POWER_COLORS[name]
                else:
                    for _ in range(len(SIGNAL_PALETTE)):
                        candidate = SIGNAL_PALETTE[palette_i % len(SIGNAL_PALETTE)]
                        palette_i += 1
                        if candidate not in palette_used:
                            color = candidate
                            break
                    color = color or SIGNAL_PALETTE[signal_count % len(SIGNAL_PALETTE)]
                palette_used.add(color)
            cls = nets[name]["class"]
            width = nets[name].get("width")
            if not width:
                default_w = 0.3 if cls == "power" else 0.2
                width = float(spec.get("power_width_mm") or default_w) if cls == "power" else float(spec.get("signal_width_mm") or default_w)
            pins = [[r, p] for r, p in nets[name]["pins"]]
            out_nets.append({
                "id": nid,
                "name": name,
                "class": cls,
                "width": width,
                "color": color,
                "pad_count": len(pins),
                "pins": [{"ref": r, "pad": p} for r, p in pins],
            })
        out_nets.sort(key=lambda n: n["id"])
        design["nets"] = out_nets

        dangling = [name for name in order if len(nets[name]["pins"]) == 1]
        if dangling:
            warnings.append("单焊盘悬空网络（恢复布线需至少 2 个焊盘）：" + "、".join(dangling[:8]) + ("…" if len(dangling) > 8 else ""))

    refresh_design_geometry(design)
    return {
        "applied": applied,
        "warnings": warnings,
        "changed": bool(applied) or geom_changed,
        "geometry_changed": geom_changed,
        "nets": len(design.get("nets") or []),
    }


def refresh_comp_geometry(comp: dict[str, Any]) -> None:
    from .design import update_world_geometry

    update_world_geometry(comp)


def _nets_touched(edits: list[dict[str, Any]]) -> bool:
    for e in edits or []:
        op = str((e or {}).get("op") or "set").lower()
        if op in ("set", "connect", "disconnect", "swap", "rename_net"):
            return True
    return False
