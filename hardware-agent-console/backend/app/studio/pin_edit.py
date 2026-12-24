"""Pin editing for Studio PCB designs.

Users can change which net each component pad belongs to:

* ``set``        - move a pad to another net (or create a brand-new net)
* ``disconnect`` - remove a pad from its net
* ``swap``       - exchange the nets of two pads on the same component

After applying edits the netlist is rebuilt (nets with fewer than two pins are
dropped, net ids / colours are preserved where possible) and the caller can
re-run auto-routing, DRC and the 3D scene so the board is re-routed with the
new pinout.
"""

from __future__ import annotations

import re
from typing import Any

from .design import POWER_NETS, SIGNAL_PALETTE

POWER_COLORS = {"GND": "#2f6b5e", "+5V": "#c8432f", "+3V3": "#d97706"}

_NET_NAME_RE = re.compile(r"^[^\s]{1,40}$")


def _pad_set(comp: dict[str, Any]) -> set[str]:
    return {str(p["num"]) for p in (comp.get("footprint") or {}).get("pads") or []}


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
    """Return editable pin table: every component with its pads, pin names and nets."""
    pin_net: dict[tuple[str, str], str] = {}
    for net in design.get("nets") or []:
        for p in net.get("pins") or []:
            pin_net[(str(p["ref"]), str(p["pad"]))] = net["name"]
    comps: list[dict[str, Any]] = []
    for comp in sorted(design.get("components") or [], key=lambda c: _nat_key(c.get("ref", ""))):
        pads_raw = (comp.get("footprint") or {}).get("pads") or []
        if not pads_raw:
            continue
        names = _reverse_pin_names(comp)
        pads = []
        for pad in pads_raw:
            num = str(pad["num"])
            pads.append({"num": num, "name": names.get(num, ""), "net": pin_net.get((comp["ref"], num))})
        comps.append({
            "ref": comp["ref"],
            "role": comp.get("role", ""),
            "display_role": comp.get("display_role") or comp.get("role", ""),
            "value": comp.get("value", ""),
            "mpn": comp.get("mpn", ""),
            "package": comp.get("package", ""),
            "part_code": comp.get("part_code"),
            "footprint_name": comp.get("footprint_name", ""),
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


def apply_pin_edits(design: dict[str, Any], spec: dict[str, Any], edits: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply pin edits in place to ``design`` and rebuild nets.

    Returns ``{"applied": [...], "warnings": [...], "changed": bool, "nets": int}``.
    Invalid edits are skipped with a warning instead of raising.
    """
    applied: list[str] = []
    warnings: list[str] = []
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

    for idx, raw in enumerate(edits or []):
        edit = raw or {}
        op = str(edit.get("op") or "set").lower()
        ref = str(edit.get("ref") or "").strip()
        if ref not in comps:
            warnings.append(f"第 {idx + 1} 条修改已忽略：元件 {ref or '?'} 不存在")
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
        # default: "set"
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

    if not applied:
        return {"applied": [], "warnings": warnings, "changed": False, "nets": len(design.get("nets") or [])}

    # Drop empty nets; single-pin nets are kept as dangling nets so edits stay
    # reversible and the router simply skips them (0 connections).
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

    lookup: dict[tuple[str, str], str] = {}
    for n in out_nets:
        for p in n["pins"]:
            lookup[(p["ref"], p["pad"])] = n["name"]
    for comp in design.get("components") or []:
        new_pins = []
        for pad in (comp.get("footprint") or {}).get("pads") or []:
            num = str(pad["num"])
            new_pins.append({"num": num, "net": lookup.get((comp["ref"], num))})
        comp["pins"] = new_pins

    dangling = [name for name in order if len(nets[name]["pins"]) == 1]
    if dangling:
        warnings.append("单焊盘悬空网络（恢复布线需至少 2 个焊盘）：" + "、".join(dangling[:8]) + ("…" if len(dangling) > 8 else ""))
    return {"applied": applied, "warnings": warnings, "changed": True, "nets": len(out_nets)}
