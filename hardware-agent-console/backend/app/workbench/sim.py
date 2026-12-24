"""SPICE-like analog circuit simulation engine for the HardwareEngineer Workbench.

Pure-Python + NumPy modified nodal analysis (MNA) with Newton-Raphson for
nonlinear devices.  Supported analyses: operating point (.op), DC sweep (.dc),
transient (.tran) and small-signal AC (.ac).  Supported elements: R, C, L,
independent V/I sources (DC, SIN, PULSE, PWL, AC), diodes (silicon, LED,
Schottky, Zener), BJT (NPN/PNP), MOSFET (NMOS/PMOS level 1), op-amp (linear
5-terminal / 3-terminal model), VCVS (E) and VCCS (G).

Netlist syntax is a friendly SPICE subset::

    * RC low-pass filter
    V1 in 0 SIN(0 5 1k)
    R1 in out 1k
    C1 out 0 100n
    .tran 10u 5m

Values accept engineering suffixes (k, M, meg, m, u, n, p, f; ``4k7`` style is
allowed).  Uppercase ``M`` means mega, lowercase ``m`` means milli.
"""

from __future__ import annotations

import math
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

VT = 0.025852
GMIN = 1e-10
MAX_NODES = 120
MAX_ELEMENTS = 400
MAX_POINTS = 1500

_SI = {
    "meg": 1e6, "mil": 25.4e-6, "t": 1e12, "g": 1e9, "k": 1e3,
    "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15,
}


class SimError(Exception):
    """User-facing simulation error."""


# ---------------------------------------------------------------------------
# Value / source parsing
# ---------------------------------------------------------------------------


def parse_value(text: Any) -> float:
    """Parse a SPICE-style number with engineering suffix (``4k7``, ``100nF``)."""
    if isinstance(text, (int, float)):
        return float(text)
    s = str(text).strip().replace(" ", "")
    if not s:
        raise ValueError("empty number")
    s = s.replace("µ", "u").replace("μ", "u").replace("Ω", "ohm").replace("ω", "ohm")
    m = re.match(r"^([+-]?\d+)([a-zA-Z])(\d+)$", s)
    if m:
        base, mid, frac = m.groups()
        return float(f"{base}.{frac}") * _suffix(mid)
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([a-zA-Z]*)$", s)
    if not m:
        raise ValueError(f"cannot parse number: {text!r}")
    num = float(m.group(1))
    suf = m.group(2)
    if not suf:
        return num
    return num * _suffix(suf)


def _suffix(suf: str) -> float:
    low = suf.lower()
    if low.startswith("meg"):
        return 1e6
    if low.startswith("mil"):
        return 25.4e-6
    c = suf[0]
    if c == "M":            # uppercase M = mega (friendly convention)
        return 1e6
    if c == "m":
        return 1e-3
    return _SI.get(low[0], 1.0)


def _parse_wave(kind: str, args: list[str]) -> dict[str, Any]:
    kind = kind.upper()
    vals = [parse_value(a) for a in args]
    if kind == "SIN":
        if len(vals) < 3:
            raise ValueError("SIN 需要 offset amplitude frequency")
        return {"type": "SIN", "vo": vals[0], "va": vals[1], "freq": vals[2],
                "td": vals[3] if len(vals) > 3 else 0.0,
                "theta": vals[4] if len(vals) > 4 else 0.0,
                "phase": vals[5] if len(vals) > 5 else 0.0}
    if kind == "PULSE":
        if len(vals) < 2:
            raise ValueError("PULSE 需要 v1 v2 [td tr tf pw per]")
        def opt(i, default):
            return vals[i] if len(vals) > i else default
        return {"type": "PULSE", "v1": vals[0], "v2": vals[1], "td": opt(2, 0.0), "tr": opt(3, 1e-9),
                "tf": opt(4, 1e-9), "pw": opt(5, 1e9), "per": opt(6, 0.0)}
    if kind == "PWL":
        if len(vals) < 2 or len(vals) % 2:
            raise ValueError("PWL 需要成对的 t v 参数")
        return {"type": "PWL", "points": [(vals[i], vals[i + 1]) for i in range(0, len(vals), 2)]}
    if kind == "EXP":
        if len(vals) < 2:
            raise ValueError("EXP 需要 v1 v2 [td1 tau1 td2 tau2]")
        return {"type": "EXP", "v1": vals[0], "v2": vals[1], "td1": vals[2] if len(vals) > 2 else 0.0,
                "tau1": vals[3] if len(vals) > 3 else 1e-3, "td2": vals[4] if len(vals) > 4 else 0.0,
                "tau2": vals[5] if len(vals) > 5 else 1e-3}
    raise ValueError(f"不支持的波形: {kind}")


def wave_value(wave: dict[str, Any] | None, t: float) -> float:
    if not wave:
        return 0.0
    kind = wave["type"]
    if kind == "SIN":
        if t < wave["td"]:
            return wave["vo"]
        tt = t - wave["td"]
        damp = math.exp(-wave["theta"] * tt) if wave["theta"] else 1.0
        return wave["vo"] + wave["va"] * damp * math.sin(2 * math.pi * wave["freq"] * tt + math.radians(wave["phase"]))
    if kind == "PULSE":
        tt = t - wave["td"]
        if tt < 0:
            return wave["v1"]
        per = wave["per"]
        if per > 0:
            tt = tt % per
        tr = max(wave["tr"], 1e-15)
        tf = max(wave["tf"], 1e-15)
        if tt < tr:
            return wave["v1"] + (wave["v2"] - wave["v1"]) * (tt / tr)
        if tt < tr + wave["pw"]:
            return wave["v2"]
        if tt < tr + wave["pw"] + tf:
            return wave["v2"] + (wave["v1"] - wave["v2"]) * ((tt - tr - wave["pw"]) / tf)
        return wave["v1"]
    if kind == "PWL":
        pts = wave["points"]
        if t <= pts[0][0]:
            return pts[0][1]
        for i in range(1, len(pts)):
            t0, v0 = pts[i - 1]
            t1, v1 = pts[i]
            if t <= t1:
                if t1 == t0:
                    return v1
                return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
        return pts[-1][1]
    if kind == "EXP":
        if t < wave["td1"]:
            return wave["v1"]
        v = wave["v1"] + (wave["v2"] - wave["v1"]) * (1 - math.exp(-(t - wave["td1"]) / max(wave["tau1"], 1e-15)))
        if t > wave["td2"]:
            v += (wave["v1"] - wave["v2"]) * (1 - math.exp(-(t - wave["td2"]) / max(wave["tau2"], 1e-15)))
        return v
    return 0.0


# ---------------------------------------------------------------------------
# Netlist data structures and parser
# ---------------------------------------------------------------------------


@dataclass
class Element:
    name: str
    kind: str                 # r c l v i d q m x e g
    nodes: list[str]
    value: float = 0.0
    model: str = ""
    dc: float = 0.0
    ac_mag: float = 0.0
    ac_phase: float = 0.0
    wave: dict[str, Any] | None = None
    raw: str = ""
    line: int = 0


@dataclass
class Netlist:
    title: str = ""
    elements: list[Element] = field(default_factory=list)
    analyses: dict[str, Any] = field(default_factory=dict)
    nodes: list[str] = field(default_factory=list)
    source_lines: list[tuple[int, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _merge_parens(tokens: list[str]) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for tok in tokens:
        if depth > 0:
            buf.append(tok)
            depth += tok.count("(") - tok.count(")")
            if depth <= 0:
                out.append(" ".join(buf))
                buf, depth = [], 0
            continue
        if "(" in tok and tok.count("(") > tok.count(")"):
            buf = [tok]
            depth = tok.count("(") - tok.count(")")
            continue
        out.append(tok)
    if buf:
        out.append(" ".join(buf))
    return out


def _parse_source(el: Element, tokens: list[str], line_no: int) -> None:
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        up = tok.upper()
        if up == "DC":
            if i + 1 >= len(tokens):
                raise ValueError("DC 后缺少数值")
            el.dc = parse_value(tokens[i + 1])
            i += 2
        elif up == "AC":
            if i + 1 >= len(tokens):
                raise ValueError("AC 后缺少幅度")
            el.ac_mag = parse_value(tokens[i + 1])
            i += 2
            if i < len(tokens):
                try:
                    el.ac_phase = parse_value(tokens[i])
                    i += 1
                except ValueError:
                    pass
        else:
            m = re.match(r"^([A-Za-z]+)\s*\((.*)\)$", tok)
            if m:
                kind = m.group(1)
                args = [a for a in re.split(r"[\s,]+", m.group(2).strip()) if a]
                el.wave = _parse_wave(kind, args)
                i += 1
            else:
                try:
                    el.dc = parse_value(tok)
                    i += 1
                except ValueError as exc:
                    raise ValueError(f"无法解析电源参数 {tok!r}") from exc


def parse_netlist(text: str) -> Netlist:
    net = Netlist()
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # join continuation lines
    merged: list[tuple[int, str]] = []
    for idx, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("*") or line.startswith("#"):
            continue
        # strip inline comments
        line = re.split(r"\s*(?://|;)\s*", line)[0].strip()
        if not line:
            continue
        if line.startswith("+") and merged:
            prev_no, prev = merged[-1]
            merged[-1] = (prev_no, prev + " " + line[1:].strip())
        else:
            merged.append((idx, line))
    net.source_lines = list(merged)

    seen_nodes: list[str] = []
    node_set: set[str] = set()

    def add_node(n: str) -> str:
        if n.lower() in ("0", "gnd", "ground"):
            return "0"
        if n not in node_set:
            node_set.add(n)
            seen_nodes.append(n)
        return n

    ended = False
    for line_no, line in merged:
        if ended:
            break
        tokens = line.split()
        head = tokens[0].lower()
        if head.startswith("."):
            try:
                if head == ".end":
                    ended = True
                elif head == ".title":
                    net.title = line[len(tokens[0]):].strip()
                elif head == ".tran":
                    vals = [parse_value(t) for t in tokens[1:] if not t.lower() in ("uic", "steady")]
                    if len(vals) == 1:
                        net.analyses["tran"] = {"tstep": vals[0] / 100.0, "tstop": vals[0]}
                    elif len(vals) >= 2:
                        spec = {"tstep": vals[0], "tstop": vals[1]}
                        if len(vals) >= 3 and vals[2] > 0:
                            spec["tstart"] = vals[2]
                        net.analyses["tran"] = spec
                    else:
                        raise ValueError(".tran 需要 tstep tstop")
                elif head == ".dc":
                    if len(tokens) < 5:
                        raise ValueError(".dc 需要 源名称 起始值 终止值 步长")
                    net.analyses["dc"] = {"source": tokens[1], "start": parse_value(tokens[2]),
                                          "stop": parse_value(tokens[3]), "step": parse_value(tokens[4])}
                elif head == ".ac":
                    if len(tokens) < 5:
                        raise ValueError(".ac 需要 dec|oct|lin 点数 起始频率 终止频率")
                    kind = tokens[1].lower()
                    if kind not in ("dec", "oct", "lin"):
                        raise ValueError(".ac 类型必须是 dec/oct/lin")
                    net.analyses["ac"] = {"type": kind, "n": max(1, int(parse_value(tokens[2]))),
                                          "fstart": parse_value(tokens[3]), "fstop": parse_value(tokens[4])}
                elif head == ".op":
                    net.analyses["op"] = True
                elif head in (".model", ".param", ".options", ".option", ".print", ".plot", ".probe", ".save", ".ic", ".nodeset", ".temp", ".meas"):
                    if head == ".model":
                        net.warnings.append(f"第 {line_no} 行：已忽略 .model（使用内置器件模型）")
                else:
                    net.warnings.append(f"第 {line_no} 行：忽略未知指令 {tokens[0]}")
            except ValueError as exc:
                net.errors.append(f"第 {line_no} 行：{exc}")
            continue

        try:
            kind = head[0]
            if kind not in ("r", "c", "l", "v", "i", "d", "q", "m", "x", "e", "g") or len(tokens) < 3:
                # a reference designator with digits (R1, D2, Q3...) is a malformed element, not a title
                looks_like_part = bool(re.match(r"^[A-Za-z]{1,2}\d+[A-Za-z0-9_]*$", tokens[0]))
                if looks_like_part:
                    raise ValueError(f"{tokens[0]} 参数不足：至少需要 名称 节点1 节点2 ...")
                # treat as title / free text
                if not net.title and len(net.elements) == 0:
                    net.title = line
                else:
                    net.warnings.append(f"第 {line_no} 行：无法识别，已作为注释忽略")
                continue
            tokens = _merge_parens(tokens)
            name = tokens[0]
            if kind in ("r", "c", "l"):
                if len(tokens) < 4:
                    raise ValueError(f"{name} 需要 节点1 节点2 数值")
                n1, n2 = add_node(tokens[1]), add_node(tokens[2])
                val = parse_value(tokens[3])
                if kind in ("r", "l") and val <= 0:
                    raise ValueError(f"{name} 的数值必须大于 0")
                if kind == "c" and val < 0:
                    raise ValueError(f"{name} 的电容不能为负")
                net.elements.append(Element(name=name, kind=kind, nodes=[n1, n2], value=val, raw=line, line=line_no))
            elif kind in ("v", "i"):
                n1, n2 = add_node(tokens[1]), add_node(tokens[2])
                el = Element(name=name, kind=kind, nodes=[n1, n2], raw=line, line=line_no)
                _parse_source(el, tokens[3:], line_no)
                net.elements.append(el)
            elif kind == "d":
                if len(tokens) < 4:
                    raise ValueError(f"{name} 需要 阳极 阴极 [型号]")
                n1, n2 = add_node(tokens[1]), add_node(tokens[2])
                model = tokens[3] if len(tokens) > 3 else "D"
                net.elements.append(Element(name=name, kind="d", nodes=[n1, n2], model=model, raw=line, line=line_no))
            elif kind == "q":
                if len(tokens) < 5:
                    raise ValueError(f"{name} 需要 集电极 基极 发射极 [型号]")
                nodes = [add_node(t) for t in tokens[1:4]]
                model = tokens[4] if len(tokens) > 4 else "NPN"
                net.elements.append(Element(name=name, kind="q", nodes=nodes, model=model, raw=line, line=line_no))
            elif kind == "m":
                if len(tokens) < 5:
                    raise ValueError(f"{name} 需要 漏极 栅极 源极 [衬底] [型号]")
                rest = tokens[1:]
                if len(rest) >= 5:
                    nodes = [add_node(t) for t in rest[:4]]
                    model = rest[4]
                else:
                    nodes = [add_node(t) for t in rest[:3]]
                    model = rest[3] if len(rest) > 3 else "NMOS"
                net.elements.append(Element(name=name, kind="m", nodes=nodes, model=model, raw=line, line=line_no))
            elif kind == "x":
                if len(tokens) < 4:
                    raise ValueError(f"{name} 需要 输出 同相 反相 [电源+ 电源-] 型号")
                model = tokens[-1]
                if not any(tag in model.upper() for tag in ("OP", "AMP", "LM358", "LM324", "NE5532", "TL07", "OPA", "AD8")):
                    raise ValueError(f"{name}：不支持的子电路型号 {model!r}（仅支持运放 OPAMP）")
                nodes = [add_node(t) for t in tokens[1:-1]]
                if len(nodes) not in (3, 5):
                    raise ValueError(f"{name}：运放需要 3 个节点（输出 同相 反相）或 5 个节点（含电源）")
                net.elements.append(Element(name=name, kind="x", nodes=nodes, model="OPAMP", raw=line, line=line_no))
            elif kind == "e":
                if len(tokens) < 6:
                    raise ValueError(f"{name} 需要 输出+ 输出- 控制+ 控制- 增益")
                nodes = [add_node(t) for t in tokens[1:5]]
                gain = parse_value(tokens[5])
                net.elements.append(Element(name=name, kind="e", nodes=nodes, value=gain, raw=line, line=line_no))
            elif kind == "g":
                if len(tokens) < 6:
                    raise ValueError(f"{name} 需要 输出+ 输出- 控制+ 控制- 跨导")
                nodes = [add_node(t) for t in tokens[1:5]]
                gm = parse_value(tokens[5])
                net.elements.append(Element(name=name, kind="g", nodes=nodes, value=gm, raw=line, line=line_no))
        except ValueError as exc:
            net.errors.append(f"第 {line_no} 行：{exc}")

    if len(net.elements) > MAX_ELEMENTS:
        net.errors.append(f"电路规模过大：{len(net.elements)} 个元件，上限 {MAX_ELEMENTS}")
    if len(seen_nodes) > MAX_NODES:
        net.errors.append(f"节点过多：{len(seen_nodes)} 个节点，上限 {MAX_NODES}")
    if not net.elements and not net.errors:
        net.errors.append("网表为空：至少需要一个元件（例如 R1 in 0 1k）")
    net.nodes = seen_nodes
    return net


# ---------------------------------------------------------------------------
# Device model parameters
# ---------------------------------------------------------------------------


def _zener_voltage(model: str) -> float:
    m = re.search(r"(\d+)\s*[vV]\s*(\d+)", model)
    if m:
        return float(f"{m.group(1)}.{m.group(2)}")
    m = re.search(r"(\d+(?:\.\d+)?)", model)
    if m:
        try:
            v = float(m.group(1))
            if 1.0 <= v <= 200:
                return v
        except ValueError:
            pass
    return 5.1


def _diode_params(model: str) -> dict[str, Any]:
    m = (model or "D").upper()
    if "LED" in m:
        return {"Is": 1e-20, "n": 1.8, "Vz": 0.0, "name": "LED"}
    if "SCHOTTKY" in m or m.startswith("SS") or m.startswith("BAT") or "SBD" in m:
        return {"Is": 1e-6, "n": 1.05, "Vz": 0.0, "name": "肖特基二极管"}
    if "ZENER" in m or m.startswith("BZX") or m.startswith("1N47") or m.startswith("ZD") or "稳压" in m:
        vz = _zener_voltage(m)
        return {"Is": 1e-12, "n": 1.0, "Vz": vz, "name": f"齐纳二极管 {vz:g}V"}
    return {"Is": 2.52e-9, "n": 1.752, "Vz": 0.0, "name": "硅二极管"}


def _bjt_params(model: str) -> dict[str, Any]:
    m = (model or "NPN").upper()
    pnp = "PNP" in m
    return {"pnp": pnp, "Is": 1e-14, "bf": 100.0, "br": 1.0, "nf": 1.0, "nr": 1.0,
            "name": "PNP 三极管" if pnp else "NPN 三极管"}


def _mos_params(model: str) -> dict[str, Any]:
    m = (model or "NMOS").upper()
    pmos = "PMOS" in m or m.startswith("P")
    vto = 2.0
    kp = 0.1
    if "2N7000" in m or "2N7002" in m:
        vto, kp = 2.1, 0.15
    elif "AO3400" in m or "IRL" in m or "SI2302" in m:
        vto, kp = 1.0, 0.5
    return {"pmos": pmos, "vto": vto, "kp": kp, "lam": 0.01,
            "name": "PMOS 场效应管" if pmos else "NMOS 场效应管"}


def _describe(el: Element) -> dict[str, Any]:
    if el.kind in ("v", "i"):
        d = {"name": el.name, "type": "电压源" if el.kind == "v" else "电流源", "nodes": el.nodes}
        if el.wave:
            d["wave"] = el.wave["type"]
        else:
            d["dc"] = el.dc
        return d
    if el.kind == "r":
        return {"name": el.name, "type": "电阻", "nodes": el.nodes, "value": el.value}
    if el.kind == "c":
        return {"name": el.name, "type": "电容", "nodes": el.nodes, "value": el.value}
    if el.kind == "l":
        return {"name": el.name, "type": "电感", "nodes": el.nodes, "value": el.value}
    if el.kind == "d":
        return {"name": el.name, "type": _diode_params(el.model)["name"], "nodes": el.nodes, "model": el.model}
    if el.kind == "q":
        return {"name": el.name, "type": _bjt_params(el.model)["name"], "nodes": el.nodes, "model": el.model}
    if el.kind == "m":
        return {"name": el.name, "type": _mos_params(el.model)["name"], "nodes": el.nodes, "model": el.model}
    if el.kind == "x":
        return {"name": el.name, "type": "运算放大器", "nodes": el.nodes, "model": "OPAMP"}
    if el.kind == "e":
        return {"name": el.name, "type": "压控电压源", "nodes": el.nodes, "value": el.value}
    return {"name": el.name, "type": "压控电流源", "nodes": el.nodes, "value": el.value}


# ---------------------------------------------------------------------------
# Circuit (MNA) implementation
# ---------------------------------------------------------------------------


def _pnjlim(vnew: float, vold: float, vt: float, vcrit: float) -> float:
    if vnew > vcrit and abs(vnew - vold) > 2 * vt:
        if vold > 0:
            arg = 1.0 + (vnew - vold) / vt
            if arg > 0:
                vnew = vold + vt * math.log(arg)
            else:
                vnew = vcrit
        else:
            vnew = vt * math.log(vnew / vt)
    return vnew


def _solve_linear(A: np.ndarray, z: np.ndarray) -> np.ndarray:
    try:
        x = np.linalg.solve(A, z)
    except np.linalg.LinAlgError:
        A2 = A.copy()
        A2[np.diag_indices_from(A2)] += 1e-9
        try:
            x = np.linalg.solve(A2, z)
        except np.linalg.LinAlgError as exc:
            raise SimError("矩阵奇异：请检查是否存在悬空节点、电压源短路环路或零电阻回路") from exc
    if not np.all(np.isfinite(x)):
        raise SimError("线性方程组求解发散")
    return x


class Circuit:
    def __init__(self, net: Netlist):
        self.net = net
        self.elements = net.elements
        self.user_nodes = list(net.nodes)
        self.node_col = {n: i for i, n in enumerate(self.user_nodes)}
        self.n_nodes = len(self.user_nodes)
        self.branch_col: dict[str, int] = {}
        self.int_col: dict[str, int] = {}
        nxt = self.n_nodes
        for el in self.elements:
            if el.kind in ("v", "e", "l"):
                self.branch_col[el.name] = nxt
                nxt += 1
            elif el.kind == "x":
                self.int_col[el.name] = nxt
                nxt += 1
                self.branch_col[el.name] = nxt
                nxt += 1
        self.size = nxt
        self.nonlinear = [el for el in self.elements if el.kind in ("d", "q", "m")]
        self._diode_p = {el.name: _diode_params(el.model) for el in self.elements if el.kind == "d"}
        self._bjt_p = {el.name: _bjt_params(el.model) for el in self.elements if el.kind == "q"}
        self._mos_p = {el.name: _mos_params(el.model) for el in self.elements if el.kind == "m"}

    # -- column helpers -----------------------------------------------------
    def col(self, node: str) -> int:
        if node == "0":
            return -1
        return self.node_col.get(node, -1)

    def v(self, x: np.ndarray, node: str) -> float:
        c = self.col(node)
        return 0.0 if c < 0 else float(x[c])

    # -- linear stamping ----------------------------------------------------
    def _stamp_g(self, A, c1: int, c2: int, g) -> None:
        if c1 >= 0:
            A[c1, c1] += g
        if c2 >= 0:
            A[c2, c2] += g
        if c1 >= 0 and c2 >= 0:
            A[c1, c2] -= g
            A[c2, c1] -= g

    def _stamp_i(self, z, c1: int, c2: int, i) -> None:
        if c1 >= 0:
            z[c1] -= i
        if c2 >= 0:
            z[c2] += i

    def source_dc_value(self, el: Element, t: float = 0.0, overrides: dict[str, float] | None = None) -> float:
        if overrides and el.name in overrides:
            return float(overrides[el.name])
        if el.wave is None:
            return float(el.dc)
        return wave_value(el.wave, t)

    def build_linear(self, kind: str, *, t: float = 0.0, freq: float = 0.0,
                     cap_state: dict[str, tuple[float, float]] | None = None,
                     ind_state: dict[str, tuple[float, float]] | None = None,
                     h: float = 0.0, use_trap: bool = True,
                     overrides: dict[str, float] | None = None) -> tuple[np.ndarray, np.ndarray]:
        dtype = complex if kind == "ac" else float
        n = self.size
        A = np.zeros((n, n), dtype=dtype)
        z = np.zeros(n, dtype=dtype)
        # tiny gmin to ground on every node helps floating-node convergence
        if kind != "ac":
            for i in range(self.n_nodes):
                A[i, i] += GMIN
        w = 2.0 * math.pi * freq
        for el in self.elements:
            k = el.kind
            if k == "r":
                g = 1.0 / max(el.value, 1e-12)
                self._stamp_g(A, self.col(el.nodes[0]), self.col(el.nodes[1]), g)
            elif k == "c":
                if kind == "ac":
                    self._stamp_g(A, self.col(el.nodes[0]), self.col(el.nodes[1]), 1j * w * el.value)
                elif kind == "tran":
                    vp, ip = (cap_state or {}).get(el.name, (0.0, 0.0))
                    if use_trap:
                        g = 2.0 * el.value / h
                        ieq = -g * vp - ip
                    else:
                        g = el.value / h
                        ieq = -g * vp
                    c1, c2 = self.col(el.nodes[0]), self.col(el.nodes[1])
                    self._stamp_g(A, c1, c2, g)
                    self._stamp_i(z, c1, c2, ieq)
            elif k == "l":
                br = self.branch_col[el.name]
                c1, c2 = self.col(el.nodes[0]), self.col(el.nodes[1])
                if c1 >= 0:
                    A[c1, br] += 1
                    A[br, c1] += 1
                if c2 >= 0:
                    A[c2, br] -= 1
                    A[br, c2] -= 1
                if kind == "ac":
                    A[br, br] -= 1j * w * el.value
                elif kind == "tran":
                    ip, vp = (ind_state or {}).get(el.name, (0.0, 0.0))
                    req = (2.0 * el.value / h) if use_trap else (el.value / h)
                    A[br, br] -= req
                    z[br] = -req * ip - (vp if use_trap else 0.0)
                else:
                    z[br] = 0.0
            elif k in ("v", "i"):
                c1, c2 = self.col(el.nodes[0]), self.col(el.nodes[1])
                if k == "v":
                    br = self.branch_col[el.name]
                    if c1 >= 0:
                        A[c1, br] += 1
                        A[br, c1] += 1
                    if c2 >= 0:
                        A[c2, br] -= 1
                        A[br, c2] -= 1
                    if kind == "ac":
                        z[br] = el.ac_mag * complex(math.cos(math.radians(el.ac_phase)), math.sin(math.radians(el.ac_phase)))
                    else:
                        z[br] = self.source_dc_value(el, t, overrides)
                else:
                    if kind == "ac":
                        val = el.ac_mag * complex(math.cos(math.radians(el.ac_phase)), math.sin(math.radians(el.ac_phase)))
                    else:
                        val = self.source_dc_value(el, t, overrides)
                    self._stamp_i(z, c1, c2, val)
            elif k == "e":
                br = self.branch_col[el.name]
                op, on, cp, cn = (self.col(x) for x in el.nodes)
                if op >= 0:
                    A[op, br] += 1
                    A[br, op] += 1
                if on >= 0:
                    A[on, br] -= 1
                    A[br, on] -= 1
                if cp >= 0:
                    A[br, cp] -= el.value
                if cn >= 0:
                    A[br, cn] += el.value
            elif k == "g":
                op, on, cp, cn = (self.col(x) for x in el.nodes)
                gm = el.value
                if op >= 0 and cp >= 0:
                    A[op, cp] += gm
                if op >= 0 and cn >= 0:
                    A[op, cn] -= gm
                if on >= 0 and cp >= 0:
                    A[on, cp] -= gm
                if on >= 0 and cn >= 0:
                    A[on, cn] += gm
            elif k == "x":
                out_c, inp_c, inn_c = (self.col(x) for x in el.nodes[:3])
                int_c = self.int_col[el.name]
                br = self.branch_col[el.name]
                rin = 1e6
                rout = 75.0
                gain = 1e5
                self._stamp_g(A, inp_c, inn_c, 1.0 / rin)
                self._stamp_g(A, int_c, out_c, 1.0 / rout)
                # VCVS: V(int) - gain*(V(inp) - V(inn)) = 0, branch current injected at int
                A[int_c, br] += 1
                A[br, int_c] += 1
                if inp_c >= 0:
                    A[br, inp_c] -= gain
                if inn_c >= 0:
                    A[br, inn_c] += gain
        return A, z

    # -- nonlinear stamping -------------------------------------------------
    def _stamp_nl(self, el: Element, x: np.ndarray, A, z, state: dict[str, Any], ac: bool = False) -> None:
        if el.kind == "d":
            self._stamp_diode(el, x, A, z, state, ac)
        elif el.kind == "q":
            self._stamp_bjt(el, x, A, z, state, ac)
        elif el.kind == "m":
            self._stamp_mos(el, x, A, z, state, ac)

    def _stamp_diode(self, el: Element, x: np.ndarray, A, z, state: dict[str, Any], ac: bool) -> None:
        p = self._diode_p[el.name]
        ca, ck = self.col(el.nodes[0]), self.col(el.nodes[1])
        va = 0.0 if ca < 0 else float(x[ca])
        vk = 0.0 if ck < 0 else float(x[ck])
        vraw = va - vk
        nvt = p["n"] * VT
        isat = p["Is"]
        vcrit = nvt * math.log(nvt / (math.sqrt(2.0) * isat))
        if ac:
            v = vraw
        else:
            dstate = state.setdefault("d", {})
            vold = float(dstate.get(el.name, 0.0))
            v = _pnjlim(vraw, vold, nvt, vcrit)
            dstate[el.name] = v
            if abs(v - vraw) > 1e-12:
                state["limited"] = True
        arg = max(-80.0, min(80.0, v / nvt))
        ev = math.exp(arg)
        i = isat * (ev - 1.0)
        g = isat * ev / nvt
        vz = p.get("Vz", 0.0)
        if vz > 0:
            nb = 1.0 * VT
            arg_b = max(-80.0, min(80.0, -(v + vz) / nb))
            eb = math.exp(arg_b)
            i -= 1e-4 * (eb - 1.0)
            g += 1e-4 * eb / nb
        g = max(g, GMIN)
        self._stamp_g(A, ca, ck, g)
        if not ac:
            ieq = i - g * v
            self._stamp_i(z, ca, ck, ieq)

    def _stamp_bjt(self, el: Element, x: np.ndarray, A, z, state: dict[str, Any], ac: bool) -> None:
        p = self._bjt_p[el.name]
        s = -1.0 if p["pnp"] else 1.0
        cc, cb, ce = (self.col(n) for n in el.nodes[:3])
        vc = 0.0 if cc < 0 else float(x[cc])
        vb = 0.0 if cb < 0 else float(x[cb])
        ve = 0.0 if ce < 0 else float(x[ce])
        vbe_raw = s * (vb - ve)
        vbc_raw = s * (vb - vc)
        nfvt = p["nf"] * VT
        nrvt = p["nr"] * VT
        isat = p["Is"]
        if ac:
            vbe, vbc = vbe_raw, vbc_raw
        else:
            qstate = state.setdefault("q", {})
            prev = qstate.get(el.name, (0.0, 0.0))
            vcrit_f = nfvt * math.log(nfvt / (math.sqrt(2.0) * isat))
            vcrit_r = nrvt * math.log(nrvt / (math.sqrt(2.0) * isat))
            vbe = _pnjlim(vbe_raw, prev[0], nfvt, vcrit_f)
            vbc = _pnjlim(vbc_raw, prev[1], nrvt, vcrit_r)
            qstate[el.name] = (vbe, vbc)
            if abs(vbe - vbe_raw) > 1e-12 or abs(vbc - vbc_raw) > 1e-12:
                state["limited"] = True
        ef = math.exp(max(-80.0, min(80.0, vbe / nfvt)))
        er = math.exp(max(-80.0, min(80.0, vbc / nrvt)))
        ifwd = isat * (ef - 1.0)
        ir = isat * (er - 1.0)
        gif = isat * ef / nfvt
        gir = isat * er / nrvt
        bf, br = p["bf"], p["br"]
        ic = (ifwd - ir) - ir / br
        ib = ifwd / bf + ir / br
        ie = -(ic + ib)
        # derivatives wrt (vbe, vbc) for NPN-form currents
        jc = (gif, -gir - gir / br)
        jb = (gif / bf, gir / br)
        je = (-(jc[0] + jb[0]), -(jc[1] + jb[1]))
        rows = [(cc, ic, jc), (cb, ib, jb), (ce, ie, je)]
        # node-voltage mapping: vbe = s*(vb-ve), vbc = s*(vb-vc)
        for col_k, ik, jk in rows:
            if col_k < 0:
                continue
            if cb >= 0:
                A[col_k, cb] += jk[0] + jk[1]
            if ce >= 0:
                A[col_k, ce] -= jk[0]
            if cc >= 0:
                A[col_k, cc] -= jk[1]
            if not ac:
                ieq = s * (ik - (jk[0] * vbe + jk[1] * vbc))
                z[col_k] -= ieq

    def _stamp_mos(self, el: Element, x: np.ndarray, A, z, state: dict[str, Any], ac: bool) -> None:
        p = self._mos_p[el.name]
        s = -1.0 if p["pmos"] else 1.0
        cd, cg, cs = (self.col(n) for n in el.nodes[:3])
        vd = 0.0 if cd < 0 else float(x[cd])
        vg = 0.0 if cg < 0 else float(x[cg])
        vs = 0.0 if cs < 0 else float(x[cs])
        vgs = s * (vg - vs)
        vds = s * (vd - vs)
        vto, kp, lam = p["vto"], p["kp"], p["lam"]
        if vgs <= vto:
            idd = gm = gds = 0.0
        else:
            vov = vgs - vto
            if vds < vov:
                idd = kp * (vov * vds - 0.5 * vds * vds) * (1 + lam * vds)
                gm = kp * vds * (1 + lam * vds)
                gds = kp * (vov - vds) * (1 + lam * vds) + kp * (vov * vds - 0.5 * vds * vds) * lam
            else:
                idd = 0.5 * kp * vov * vov * (1 + lam * vds)
                gm = kp * vov * (1 + lam * vds)
                gds = 0.5 * kp * vov * vov * lam
        gds = max(gds, GMIN)
        # drain row: dI/dvg = gm, dI/dvd = gds, dI/dvs = -(gm+gds); source row is negative
        if cd >= 0:
            if cg >= 0:
                A[cd, cg] += gm
            if cd >= 0:
                A[cd, cd] += gds
            if cs >= 0:
                A[cd, cs] -= (gm + gds)
        if cs >= 0:
            if cg >= 0:
                A[cs, cg] -= gm
            if cd >= 0:
                A[cs, cd] -= gds
            if cs >= 0:
                A[cs, cs] += (gm + gds)
        if not ac:
            ieq = s * (idd - (gm * vgs + gds * vds))
            if cd >= 0:
                z[cd] -= ieq
            if cs >= 0:
                z[cs] += ieq

    # -- Newton solver ------------------------------------------------------
    def _newton(self, A_base, z_base, x0=None, state: dict[str, Any] | None = None, max_iter: int = 80):
        if not self.nonlinear:
            return _solve_linear(A_base, z_base), 0
        n = self.size
        x = np.zeros(n, dtype=float) if x0 is None else np.array(x0, dtype=float, copy=True)
        st = state if state is not None else {}
        for _ in range(max_iter):
            A = A_base.copy()
            z = z_base.copy()
            st.pop("limited", None)
            for el in self.nonlinear:
                self._stamp_nl(el, x, A, z, st, ac=False)
            limited = bool(st.pop("limited", False))
            try:
                x_new = np.linalg.solve(A, z)
            except np.linalg.LinAlgError:
                A2 = A.copy()
                A2[np.diag_indices_from(A2)] += 1e-8
                try:
                    x_new = np.linalg.solve(A2, z)
                except np.linalg.LinAlgError as exc:
                    raise SimError("矩阵奇异：请检查是否存在悬空节点或短路回路") from exc
            if not np.all(np.isfinite(x_new)):
                raise SimError("非线性求解发散")
            dv = float(np.max(np.abs(x_new - x))) if n else 0.0
            vmax = float(np.max(np.abs(x_new))) if n else 0.0
            x = x_new
            if dv < 2e-5 + 2e-5 * vmax and not limited:
                return x, _ + 1
        raise SimError("非线性迭代未收敛（请检查电路连接或增大迭代次数）")

    def solve_newton(self, A_base, z_base, x0=None):
        """Newton with gmin-stepping fallback."""
        try:
            return self._newton(A_base, z_base, x0=x0, state={})
        except SimError as first:
            if not self.nonlinear:
                raise
            x = x0
            for gm in (1e-3, 1e-5, 1e-7, 1e-9, 1e-12):
                A2 = A_base.copy()
                A2[np.diag_indices_from(A2)] += gm
                try:
                    x, _ = self._newton(A2, z_base, x0=x, state={})
                except SimError:
                    continue
            if x is None:
                raise first
            # one final polish without the extra gmin
            try:
                x, _ = self._newton(A_base, z_base, x0=x, state={})
            except SimError:
                pass
            return x, 0

    # -- operating point ----------------------------------------------------
    def solve_op(self, t: float = 0.0, x0=None, overrides: dict[str, float] | None = None) -> np.ndarray:
        A, z = self.build_linear("op", t=t, overrides=overrides)
        x, _ = self.solve_newton(A, z, x0=x0)
        return x

    def op_report(self, x: np.ndarray) -> dict[str, Any]:
        nodes = {n: _sig(self.v(x, n), 7) for n in self.user_nodes}
        branches: dict[str, float] = {}
        devices: list[dict[str, Any]] = []
        for el in self.elements:
            k = el.kind
            if k == "v":
                i = float(x[self.branch_col[el.name]])
                branches[f"I({el.name})"] = _sig(i, 7)
                vv = self.v(x, el.nodes[0]) - self.v(x, el.nodes[1])
                devices.append({"name": el.name, "type": "电压源", "voltage": _sig(vv, 6), "current": _sig(i, 6),
                                "power_w": _sig(vv * i, 6)})
            elif k == "i":
                vv = self.v(x, el.nodes[0]) - self.v(x, el.nodes[1])
                devices.append({"name": el.name, "type": "电流源", "voltage": _sig(vv, 6), "current": _sig(el.dc, 6),
                                "power_w": _sig(-vv * el.dc, 6)})
            elif k == "l":
                i = float(x[self.branch_col[el.name]])
                branches[f"I({el.name})"] = _sig(i, 7)
                devices.append({"name": el.name, "type": "电感", "current": _sig(i, 6), "voltage": 0.0})
            elif k == "r":
                va, vb = self.v(x, el.nodes[0]), self.v(x, el.nodes[1])
                i = (va - vb) / max(el.value, 1e-12)
                devices.append({"name": el.name, "type": "电阻", "current": _sig(i, 6), "voltage": _sig(va - vb, 6),
                                "power_w": _sig(i * i * el.value, 6)})
            elif k == "c":
                va, vb = self.v(x, el.nodes[0]), self.v(x, el.nodes[1])
                devices.append({"name": el.name, "type": "电容", "voltage": _sig(va - vb, 6), "current": 0.0})
            elif k == "d":
                p = self._diode_p[el.name]
                vd = self.v(x, el.nodes[0]) - self.v(x, el.nodes[1])
                idio = self._diode_current(p, vd)
                devices.append({"name": el.name, "type": p["name"], "voltage": _sig(vd, 6), "current": _sig(idio, 6),
                                "on": bool(vd > 0.35 or (p.get("Vz", 0) > 0 and vd < -p["Vz"] * 0.8))})
            elif k == "q":
                p = self._bjt_p[el.name]
                vc, vb, ve = (self.v(x, n) for n in el.nodes[:3])
                s = -1.0 if p["pnp"] else 1.0
                vbe, vbc = s * (vb - ve), s * (vb - vc)
                ic, ib, _ie, _ = self._bjt_eval(p, vbe, vbc)
                ic, ib = s * ic, s * ib
                region = "截止" if vbe < 0.45 else ("饱和" if vbc > 0.35 else "放大")
                devices.append({"name": el.name, "type": p["name"], "vbe": _sig(vbe, 5), "vce": _sig(s * (vc - ve), 5),
                                "ic": _sig(ic, 6), "ib": _sig(ib, 6), "beta": _sig(ic / ib if abs(ib) > 1e-12 else 0, 5),
                                "region": region})
            elif k == "m":
                p = self._mos_p[el.name]
                vd, vg, vs = (self.v(x, n) for n in el.nodes[:3])
                s = -1.0 if p["pmos"] else 1.0
                vgs, vds = s * (vg - vs), s * (vd - vs)
                idd, gm, gds = self._mos_eval(p, vgs, vds)
                idd = s * idd
                if vgs <= p["vto"]:
                    region = "截止"
                elif vds < vgs - p["vto"]:
                    region = "线性区"
                else:
                    region = "饱和区"
                devices.append({"name": el.name, "type": p["name"], "vgs": _sig(vgs, 5), "vds": _sig(vds, 5),
                                "id": _sig(idd, 6), "gm": _sig(gm, 5), "region": region})
            elif k == "x":
                out, inp, inn = (self.v(x, n) for n in el.nodes[:3])
                devices.append({"name": el.name, "type": "运放", "vout": _sig(out, 6), "vp": _sig(inp, 6),
                                "vn": _sig(inn, 6), "vdiff": _sig(inp - inn, 8)})
        return {"nodes": nodes, "branches": branches, "devices": devices}

    @staticmethod
    def _diode_current(p: dict[str, Any], vd: float) -> float:
        nvt = p["n"] * VT
        arg = max(-80.0, min(80.0, vd / nvt))
        i = p["Is"] * (math.exp(arg) - 1.0)
        vz = p.get("Vz", 0.0)
        if vz > 0:
            arg_b = max(-80.0, min(80.0, -(vd + vz) / VT))
            i -= 1e-4 * (math.exp(arg_b) - 1.0)
        return i

    @staticmethod
    def _bjt_eval(p: dict[str, Any], vbe: float, vbc: float):
        nfvt, nrvt, isat = p["nf"] * VT, p["nr"] * VT, p["Is"]
        ef = math.exp(max(-80.0, min(80.0, vbe / nfvt)))
        er = math.exp(max(-80.0, min(80.0, vbc / nrvt)))
        ifwd, ir = isat * (ef - 1.0), isat * (er - 1.0)
        ic = (ifwd - ir) - ir / p["br"]
        ib = ifwd / p["bf"] + ir / p["br"]
        return ic, ib, -(ic + ib), (isat * ef / nfvt, isat * er / nrvt)

    @staticmethod
    def _mos_eval(p: dict[str, Any], vgs: float, vds: float):
        vto, kp, lam = p["vto"], p["kp"], p["lam"]
        if vgs <= vto:
            return 0.0, 0.0, 0.0
        vov = vgs - vto
        if vds < vov:
            idd = kp * (vov * vds - 0.5 * vds * vds) * (1 + lam * vds)
            gm = kp * vds * (1 + lam * vds)
            gds = kp * (vov - vds) * (1 + lam * vds) + kp * (vov * vds - 0.5 * vds * vds) * lam
        else:
            idd = 0.5 * kp * vov * vov * (1 + lam * vds)
            gm = kp * vov * (1 + lam * vds)
            gds = 0.5 * kp * vov * vov * lam
        return idd, gm, gds

    # -- transient ----------------------------------------------------------
    def run_tran(self, spec: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
        tstop = float(spec.get("tstop") or 0)
        if tstop <= 0:
            raise SimError("瞬态仿真需要正的终止时间 tstop")
        max_steps = int(options.get("max_steps") or 2000)
        max_steps = max(50, min(max_steps, 6000))
        tstep = spec.get("tstep")
        h = float(tstep) if tstep and tstep > 0 else tstop / 1000.0
        adjusted = False
        if tstop / h > max_steps:
            h = tstop / max_steps
            adjusted = True
        steps = max(1, int(math.ceil(tstop / h - 1e-12)))
        warnings: list[str] = list(self.net.warnings)
        if adjusted:
            warnings.append(f"步长调整为 {_fmt_eng(h)}s（共 {steps} 步）")
        method = str(options.get("integration") or "trap").lower()
        use_trap = method == "trap"

        # initial operating point at t = 0
        try:
            x = self.solve_op(t=0.0)
        except SimError as exc:
            x = np.zeros(self.size)
            warnings.append(f"初始工作点未收敛（{exc}），从零状态开始")
        cap_state: dict[str, tuple[float, float]] = {}
        ind_state: dict[str, tuple[float, float]] = {}
        for el in self.elements:
            if el.kind == "c":
                cap_state[el.name] = (self.v(x, el.nodes[0]) - self.v(x, el.nodes[1]), 0.0)
            elif el.kind == "l":
                ind_state[el.name] = (float(x[self.branch_col[el.name]]), 0.0)

        signal_names = list(self.user_nodes) + [f"I({el.name})" for el in self.elements if el.kind == "v"]
        max_record = max(20, int(options.get("max_record") or 1200))
        record_stride = max(1, int(math.ceil(steps / float(max_record))))
        times: list[float] = []
        series: dict[str, list[float]] = {name: [] for name in signal_names}

        def snapshot(tval: float, xv: np.ndarray) -> None:
            times.append(_sig(tval, 7))
            for n in self.user_nodes:
                series[n].append(_sig(self.v(xv, n), 6))
            for el in self.elements:
                if el.kind == "v":
                    series[f"I({el.name})"].append(_sig(float(xv[self.branch_col[el.name]]), 6))

        snapshot(0.0, x)
        be_steps = 0
        for step in range(1, steps + 1):
            t_new = min(step * h, tstop)
            step_h = t_new - (step - 1) * h
            ok = False
            last_exc: Exception | None = None
            for trap in ((use_trap and step > 1, False) if (use_trap and step > 1) else (False,)):
                try:
                    A, z = self.build_linear("tran", t=t_new, cap_state=cap_state, ind_state=ind_state,
                                             h=step_h, use_trap=trap)
                    x_new, _ = self._newton(A, z, x0=x, state={})
                    ok = True
                    used_trap = trap
                    break
                except SimError as exc:
                    last_exc = exc
            if not ok:
                raise SimError(f"瞬态仿真在 t={_fmt_eng(t_new)}s 处未收敛：{last_exc}")
            # update reactive states
            for el in self.elements:
                if el.kind == "c":
                    vp, ip = cap_state[el.name]
                    vnew = self.v(x_new, el.nodes[0]) - self.v(x_new, el.nodes[1])
                    if used_trap:
                        g = 2.0 * el.value / step_h
                        inew = g * (vnew - vp) - ip
                    else:
                        g = el.value / step_h
                        inew = g * (vnew - vp)
                    cap_state[el.name] = (vnew, inew)
                elif el.kind == "l":
                    ip, vp = ind_state[el.name]
                    inew = float(x_new[self.branch_col[el.name]])
                    vnew = self.v(x_new, el.nodes[0]) - self.v(x_new, el.nodes[1])
                    ind_state[el.name] = (inew, vnew)
            if not used_trap:
                be_steps += 1
            x = x_new
            if step % record_stride == 0 or step == steps:
                snapshot(t_new, x)

        metrics = {}
        for name in signal_names:
            metrics[name] = _tran_metrics(times, series[name])
        return {
            "t": times,
            "signals": series,
            "metrics": metrics,
            "steps": steps,
            "step_size_s": h,
            "tstop_s": tstop,
            "be_steps": be_steps,
            "warnings": warnings,
            "signal_names": signal_names,
        }

    # -- DC sweep -----------------------------------------------------------
    def run_dc(self, spec: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
        src_name = str(spec.get("source") or "")
        el = next((e for e in self.elements if e.name.lower() == src_name.lower() and e.kind in ("v", "i")), None)
        if el is None:
            raise SimError(f"直流扫描的源 {src_name!r} 不存在（必须是 V 或 I 源）")
        start = float(spec.get("start") or 0.0)
        stop = float(spec.get("stop") or 0.0)
        step = float(spec.get("step") or 0.0)
        if step == 0 or (stop - start) * step < 0:
            raise SimError("直流扫描的步长方向与范围不一致")
        count = int(math.floor((stop - start) / step + 1e-9)) + 1
        count = max(2, min(count, 800))
        values = [start + i * step for i in range(count)]
        values[-1] = min(max(values[-1], min(start, stop)), max(start, stop)) if abs(values[-1] - stop) < abs(step) * 1e-6 else values[-1]
        signal_names = list(self.user_nodes) + [f"I({e.name})" for e in self.elements if e.kind == "v"]
        series: dict[str, list[float]] = {name: [] for name in signal_names}
        x = None
        for val in values:
            x = self.solve_op(overrides={el.name: val}, x0=x)
            for n in self.user_nodes:
                series[n].append(_sig(self.v(x, n), 6))
            for e in self.elements:
                if e.kind == "v":
                    series[f"I({e.name})"].append(_sig(float(x[self.branch_col[e.name]]), 6))
        metrics = {}
        for name in signal_names:
            ys = series[name]
            m = {"start": ys[0], "end": ys[-1], "min": min(ys), "max": max(ys)}
            lo, hi = min(ys), max(ys)
            if hi - lo > 1e-6:
                mid = (hi + lo) / 2.0
                for i in range(1, len(ys)):
                    if (ys[i - 1] - mid) * (ys[i] - mid) <= 0 and ys[i] != ys[i - 1]:
                        frac = (mid - ys[i - 1]) / (ys[i] - ys[i - 1])
                        m["midpoint_at"] = _sig(values[i - 1] + frac * (values[i] - values[i - 1]), 6)
                        break
            metrics[name] = m
        return {"source": el.name, "sweep": [_sig(v, 7) for v in values], "signals": series,
                "metrics": metrics, "points": len(values), "signal_names": signal_names,
                "warnings": list(self.net.warnings)}

    # -- AC small signal ----------------------------------------------------
    def run_ac(self, spec: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
        fstart = float(spec.get("fstart") or 1.0)
        fstop = float(spec.get("fstop") or 1e6)
        if fstart <= 0 or fstop <= fstart:
            raise SimError("交流分析的频率范围无效（需 0 < fstart < fstop）")
        kind = str(spec.get("type") or "dec").lower()
        n = int(spec.get("n") or 20)
        warnings = list(self.net.warnings)
        if kind == "lin":
            count = max(2, min(n, 800))
            freqs = [fstart + (fstop - fstart) * i / (count - 1) for i in range(count)]
        else:
            per = n if kind == "dec" else max(1, int(round(n * math.log2(10))))
            decades = math.log10(fstop / fstart) if kind == "dec" else math.log2(fstop / fstart)
            count = int(math.ceil(per * decades)) + 1
            count = max(2, min(count, 800))
            if kind == "dec":
                freqs = [fstart * (10 ** (math.log10(fstop / fstart) * i / (count - 1))) for i in range(count)]
            else:
                freqs = [fstart * (2 ** (math.log2(fstop / fstart) * i / (count - 1))) for i in range(count)]

        # ensure an AC excitation exists
        has_ac = any(el.ac_mag > 0 for el in self.elements if el.kind in ("v", "i"))
        if not has_ac:
            first_v = next((el for el in self.elements if el.kind == "v"), None)
            if first_v is None:
                raise SimError("交流分析需要至少一个电压源或电流源（可写 AC 1）")
            first_v.ac_mag = 1.0
            first_v.ac_phase = 0.0
            warnings.append(f"未指定 AC 激励，已对 {first_v.name} 施加 1V 小信号")

        x_op = None
        if self.nonlinear:
            x_op = self.solve_op()
        signal_names = list(self.user_nodes)
        mags: dict[str, list[float]] = {n: [] for n in signal_names}
        phases: dict[str, list[float]] = {n: [] for n in signal_names}
        for f in freqs:
            A, z = self.build_linear("ac", freq=f)
            if self.nonlinear and x_op is not None:
                st: dict[str, Any] = {}
                for el in self.nonlinear:
                    self._stamp_nl(el, x_op, A, z, st, ac=True)
            x = _solve_linear(A, z)
            for n in signal_names:
                c = self.col(n)
                val = 0.0j if c < 0 else complex(x[c])
                mags[n].append(val)
        signals: dict[str, dict[str, list[float]]] = {}
        metrics: dict[str, Any] = {}
        for n in signal_names:
            vals = mags[n]
            db = [20.0 * math.log10(max(abs(v), 1e-12)) for v in vals]
            ph = [math.degrees(a) for a in np.unwrap(np.angle(np.array(vals)))]
            signals[n] = {"mag_db": [_sig(v, 5) for v in db], "phase_deg": [_sig(v, 5) for v in ph]}
            metrics[n] = _ac_metrics(freqs, db, ph)
        return {"freq": [_sig(f, 7) for f in freqs], "signals": signals, "metrics": metrics,
                "points": len(freqs), "signal_names": signal_names, "warnings": warnings}

    # -- small signal jacobian at OP (for AC) is handled in _stamp_nl(ac=True)


# ---------------------------------------------------------------------------
# Metrics & formatting helpers
# ---------------------------------------------------------------------------


def _sig(x: float, n: int = 6) -> float:
    if x is None:
        return 0.0
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(v):
        return 0.0
    if v == 0:
        return 0.0
    return float(f"{v:.{n}g}")


def _fmt_eng(x: float, unit: str = "") -> str:
    ax = abs(x)
    if ax == 0:
        return f"0{unit}"
    if ax >= 1e9:
        return f"{x/1e9:.4g}G{unit}"
    if ax >= 1e6:
        return f"{x/1e6:.4g}M{unit}"
    if ax >= 1e3:
        return f"{x/1e3:.4g}k{unit}"
    if ax >= 1:
        return f"{x:.4g}{unit}"
    if ax >= 1e-3:
        return f"{x*1e3:.4g}m{unit}"
    if ax >= 1e-6:
        return f"{x*1e6:.4g}u{unit}"
    if ax >= 1e-9:
        return f"{x*1e9:.4g}n{unit}"
    return f"{x*1e12:.4g}p{unit}"


def _tran_metrics(t: list[float], y: list[float]) -> dict[str, Any]:
    if not y:
        return {}
    ymin, ymax = min(y), max(y)
    n = len(y)
    mean = sum(y) / n
    rms = math.sqrt(sum(v * v for v in y) / n)
    m: dict[str, Any] = {"min": _sig(ymin, 6), "max": _sig(ymax, 6), "pp": _sig(ymax - ymin, 6),
                         "mean": _sig(mean, 6), "rms": _sig(rms, 6), "start": _sig(y[0], 6), "end": _sig(y[-1], 6)}
    # periodic frequency estimation from rising crossings of the mean level
    if ymax - ymin > 1e-6:
        level = (ymax + ymin) / 2.0
        crossings: list[float] = []
        for i in range(1, n):
            if y[i - 1] < level <= y[i]:
                frac = (level - y[i - 1]) / (y[i] - y[i - 1]) if y[i] != y[i - 1] else 0.0
                crossings.append(t[i - 1] + frac * (t[i] - t[i - 1]))
        if len(crossings) >= 3:
            periods = [crossings[i] - crossings[i - 1] for i in range(1, len(crossings))]
            avg = sum(periods) / len(periods)
            if avg > 0:
                m["frequency_hz"] = _sig(1.0 / avg, 5)
                m["period_s"] = _sig(avg, 5)
                m["cycles"] = len(crossings) - 1
        # 10%-90% rise time of the first rising edge
        lo, hi = ymin + 0.1 * (ymax - ymin), ymin + 0.9 * (ymax - ymin)
        t10 = t90 = None
        for i in range(1, n):
            if t10 is None and y[i - 1] <= lo < y[i]:
                t10 = t[i - 1] + (lo - y[i - 1]) / (y[i] - y[i - 1]) * (t[i] - t[i - 1])
            if t10 is not None and t90 is None and y[i - 1] <= hi < y[i]:
                t90 = t[i - 1] + (hi - y[i - 1]) / (y[i] - y[i - 1]) * (t[i] - t[i - 1])
                break
        if t10 is not None and t90 is not None and t90 > t10:
            m["rise_time_s"] = _sig(t90 - t10, 5)
    return m


def _ac_metrics(freqs: list[float], db: list[float], ph: list[float]) -> dict[str, Any]:
    peak_i = max(range(len(db)), key=lambda i: db[i])
    peak = db[peak_i]
    thresh = peak - 3.0103
    low_cut = None
    high_cut = None
    # low-side crossing (gain rises through threshold)
    if db[0] < thresh:
        for i in range(1, len(db)):
            if db[i - 1] < thresh <= db[i]:
                frac = (thresh - db[i - 1]) / (db[i] - db[i - 1]) if db[i] != db[i - 1] else 0.0
                lf = math.log10(freqs[i - 1]) + frac * (math.log10(freqs[i]) - math.log10(freqs[i - 1]))
                low_cut = 10 ** lf
                break
    if db[-1] < thresh:
        for i in range(len(db) - 1, 0, -1):
            if db[i - 1] >= thresh > db[i]:
                frac = (thresh - db[i]) / (db[i - 1] - db[i]) if db[i - 1] != db[i] else 0.0
                lf = math.log10(freqs[i]) - frac * (math.log10(freqs[i]) - math.log10(freqs[i - 1]))
                high_cut = 10 ** lf
                break
    m: dict[str, Any] = {
        "peak_db": _sig(peak, 5), "peak_freq_hz": _sig(freqs[peak_i], 5),
        "start_db": _sig(db[0], 5), "end_db": _sig(db[-1], 5),
    }
    if low_cut is not None:
        m["cutoff_low_hz"] = _sig(low_cut, 5)
    if high_cut is not None:
        m["cutoff_high_hz"] = _sig(high_cut, 5)
    if low_cut is not None and high_cut is not None and high_cut > low_cut:
        m["bandwidth_hz"] = _sig(high_cut - low_cut, 5)
    elif low_cut is None and high_cut is not None:
        m["bandwidth_hz"] = _sig(high_cut, 5)
    # phase at high cutoff
    if high_cut is not None:
        try:
            i = min(range(len(freqs)), key=lambda k: abs(math.log10(freqs[k]) - math.log10(high_cut)))
            m["phase_at_cutoff_deg"] = _sig(ph[i], 5)
        except ValueError:
            pass
    return m


# ---------------------------------------------------------------------------
# Top-level API
# ---------------------------------------------------------------------------


def _parsed_summary(net: Netlist) -> dict[str, Any]:
    return {
        "title": net.title or "未命名电路",
        "nodes": net.nodes,
        "elements": [_describe(el) for el in net.elements],
        "element_count": len(net.elements),
        "analyses": sorted(net.analyses.keys()),
        "warnings": net.warnings,
        "errors": net.errors,
    }


def _pick_analysis(net: Netlist, analysis: str | None, options: dict[str, Any]) -> str:
    a = (analysis or "auto").lower()
    if a in ("", "auto"):
        for key in ("tran", "dc", "ac", "op"):
            if key in net.analyses:
                return key
        # infer a transient run for sources with waveforms
        if any(el.wave for el in net.elements if el.kind in ("v", "i")):
            return "tran"
        return "op"
    if a in ("tran", "dc", "ac", "op"):
        return a
    raise SimError(f"未知分析类型 {analysis!r}（支持 auto/op/tran/dc/ac）")


def _infer_spec(net: Netlist, kind: str, options: dict[str, Any]) -> dict[str, Any]:
    if kind in net.analyses and isinstance(net.analyses[kind], dict):
        return dict(net.analyses[kind])
    if kind == "tran":
        if options.get("tstop"):
            return {"tstop": float(options["tstop"]), "tstep": options.get("tstep")}
        # infer from waveform frequencies: 5 periods of the lowest frequency, else 1 ms
        freqs = [el.wave["freq"] for el in net.elements if el.wave and el.wave.get("type") == "SIN" and el.wave.get("freq")]
        tstop = 5.0 / min(freqs) if freqs else 1e-3
        return {"tstop": tstop, "tstep": tstop / 500.0}
    if kind == "dc":
        src = options.get("source") or next((el.name for el in net.elements if el.kind == "v"), None)
        if not src:
            raise SimError("直流扫描需要一个电压源或电流源")
        return {"source": src, "start": float(options.get("start", 0.0)),
                "stop": float(options.get("stop", 5.0)), "step": float(options.get("step", 0.1))}
    if kind == "ac":
        return {"type": str(options.get("sweep") or "dec"), "n": int(options.get("points") or 20),
                "fstart": float(options.get("fstart") or 1.0), "fstop": float(options.get("fstop") or 1e6)}
    return {}


def _op_summary(net: Netlist, report: dict[str, Any]) -> str:
    nodes = report["nodes"]
    parts = [f"{k}={v:g}V" for k, v in list(nodes.items())[:8]]
    return f"工作点求解完成：{len(net.nodes)} 个节点，" + "，".join(parts) + ("…" if len(nodes) > 8 else "")


def simulate(netlist_text: str, analysis: str | None = None, options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse and simulate a netlist.  Never raises for user errors."""
    started = time.perf_counter()
    opts = dict(options or {})
    net = parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "analysis": analysis or "auto", "errors": net.errors, "warnings": net.warnings,
                "parsed": _parsed_summary(net), "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    try:
        kind = _pick_analysis(net, analysis, opts)
        circuit = Circuit(net)
        result: dict[str, Any] = {"ok": True, "analysis": kind, "errors": [], "parsed": _parsed_summary(net)}
        if kind == "op":
            x = circuit.solve_op(t=0.0)
            report = circuit.op_report(x)
            result["op"] = report
            result["summary"] = _op_summary(net, report)
            result["warnings"] = list(net.warnings)
        elif kind == "tran":
            spec = _infer_spec(net, "tran", opts)
            res = circuit.run_tran(spec, opts)
            result["tran"] = res
            result["warnings"] = res.get("warnings", [])
            m = res["metrics"]
            sig = [n for n in res["signal_names"] if not n.startswith("I(")]
            first = sig[0] if sig else None
            if first and first in m:
                fm = m[first]
                extra = f"，约 {_fmt_eng(fm['frequency_hz'], 'Hz')}" if fm.get("frequency_hz") else ""
                result["summary"] = (f"瞬态仿真完成：{res['steps']} 步（{_fmt_eng(res['tstop_s'], 's')}），"
                                     f"节点 {first} 范围 {fm['min']:g}V ~ {fm['max']:g}V{extra}")
            else:
                result["summary"] = f"瞬态仿真完成：{res['steps']} 步"
        elif kind == "dc":
            spec = _infer_spec(net, "dc", opts)
            res = circuit.run_dc(spec, opts)
            result["dc"] = res
            result["warnings"] = res.get("warnings", [])
            first = res["signal_names"][0] if res["signal_names"] else None
            if first:
                fm = res["metrics"][first]
                result["summary"] = (f"直流扫描完成：{res['source']} {spec['start']:g}→{spec['stop']:g}，"
                                     f"共 {res['points']} 点，{first} 从 {fm['start']:g}V 变化到 {fm['end']:g}V")
            else:
                result["summary"] = "直流扫描完成"
        elif kind == "ac":
            spec = _infer_spec(net, "ac", opts)
            res = circuit.run_ac(spec, opts)
            result["ac"] = res
            result["warnings"] = res.get("warnings", [])
            sig = res["signal_names"][0] if res["signal_names"] else None
            if sig:
                fm = res["metrics"][sig]
                bits = [f"峰值 {fm['peak_db']:.2f} dB @ {_fmt_eng(fm['peak_freq_hz'], 'Hz')}"]
                if fm.get("cutoff_high_hz"):
                    bits.append(f"上限截止 {_fmt_eng(fm['cutoff_high_hz'], 'Hz')}")
                if fm.get("cutoff_low_hz"):
                    bits.append(f"下限截止 {_fmt_eng(fm['cutoff_low_hz'], 'Hz')}")
                result["summary"] = "交流小信号分析完成：" + "，".join(bits)
            else:
                result["summary"] = "交流小信号分析完成"
        result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return result
    except SimError as exc:
        return {"ok": False, "analysis": analysis or "auto", "errors": [str(exc)], "warnings": net.warnings,
                "parsed": _parsed_summary(net), "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "analysis": analysis or "auto", "errors": [f"{type(exc).__name__}: {exc}"],
                "warnings": net.warnings, "parsed": _parsed_summary(net),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}


# ---------------------------------------------------------------------------
# Monte Carlo (deterministic RNG), Fourier/THD and hand-written SVG schematic
# ---------------------------------------------------------------------------


def _mc_observe(res: dict[str, Any], kind: str, node: str) -> float | None:
    if kind == "op":
        val = (res.get("op") or {}).get("nodes", {}).get(node)
        return float(val) if val is not None else None
    data = res.get(kind) or {}
    m = (data.get("metrics") or {}).get(node) or {}
    if kind == "tran":
        val = m.get("max", m.get("rms"))
    elif kind == "ac":
        val = m.get("cutoff_high_hz") or m.get("peak_db")
    elif kind == "dc":
        val = m.get("end", m.get("midpoint_at"))
    else:
        val = None
    return float(val) if val is not None and math.isfinite(float(val)) else None


def monte_carlo(netlist_text: str, *, analysis: str = "auto", runs: int = 100,
                tolerance: float = 0.05, seed: int = 20261218, watch: str = "",
                distribution: str = "uniform", options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Seeded Monte Carlo tolerance analysis: perturb R/C/L values and observe one node.

    Uses Python's deterministic PRNG; the same netlist + seed always gives the same run.
    Never raises for user errors.
    """
    started = time.perf_counter()
    net = parse_netlist(netlist_text)
    opts = dict(options or {})
    if net.errors:
        return {"ok": False, "errors": net.errors, "warnings": net.warnings,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    try:
        runs = max(2, min(int(runs), 500))
        tol = abs(float(tolerance))
        dist = "gaussian" if str(distribution).lower() in ("gauss", "gaussian", "normal") else "uniform"
        kind = _pick_analysis(net, analysis, opts)
        node = str(watch or "").strip() or next((n for n in net.nodes if n != "0"), "")
        if not node:
            raise SimError("蒙特卡洛分析需要至少一个可观测节点")
        if kind == "tran":
            opts.setdefault("max_record", 150)
        rng = random.Random(int(seed))
        base = dict(net.source_lines)
        samples: list[float] = []
        failures: list[str] = []
        for _ in range(runs):
            lines = dict(base)
            for el in net.elements:
                if el.kind not in ("r", "c", "l") or el.line not in lines or not el.value:
                    continue
                tok = lines[el.line].split()
                if len(tok) < 4:
                    continue
                delta = rng.uniform(-tol, tol) if dist == "uniform" else rng.gauss(0.0, tol)
                factor = max(1e-6, 1.0 + delta)
                tok[3] = f"{el.value * factor:.9g}"
                lines[el.line] = " ".join(tok)
            text = "\n".join(lines[k] for k in sorted(lines))
            res = simulate(text, kind, opts)
            if not res.get("ok"):
                failures.append(str((res.get("errors") or ["failed"])[0])[:120])
                continue
            value = _mc_observe(res, kind, node)
            if value is not None:
                samples.append(value)
        if not samples:
            raise SimError("所有蒙特卡洛样本均求解失败：" + (failures[0] if failures else "未知原因"))
        arr = np.asarray(samples, dtype=float)
        lo, hi = float(np.min(arr)), float(np.max(arr))
        bins = 12
        counts, edges = np.histogram(arr, bins=bins)
        measure = {"op": f"节点 {node} 工作点电压 (V)", "tran": f"节点 {node} 瞬态峰值 (V)",
                   "ac": f"节点 {node} 截止频率/增益", "dc": f"节点 {node} 扫描终点 (V)"}[kind]
        return {
            "ok": True, "analysis": kind, "seed": int(seed), "runs": runs,
            "successful": len(samples), "failed": len(failures),
            "tolerance": tol, "distribution": dist, "watch": node, "measure": measure,
            "samples": [round(float(v), 6) for v in samples[:300]],
            "stats": {
                "mean": round(float(np.mean(arr)), 6), "std": round(float(np.std(arr)), 6),
                "min": round(lo, 6), "max": round(hi, 6),
                "p5": round(float(np.percentile(arr, 5)), 6), "p50": round(float(np.percentile(arr, 50)), 6),
                "p95": round(float(np.percentile(arr, 95)), 6),
                "cv_pct": round(float(np.std(arr) / max(abs(np.mean(arr)), 1e-12) * 100), 3),
            },
            "histogram": {
                "edges": [round(float(v), 6) for v in edges],
                "counts": [int(v) for v in counts],
            },
            "failures": failures[:5],
            "warnings": net.warnings,
            "summary": (f"蒙特卡洛 {runs} 次（种子 {seed}，容差 ±{tol * 100:g}% {dist}）："
                        f"{measure} 均值 {np.mean(arr):.4g}，标准差 {np.std(arr):.4g}，"
                        f"范围 {lo:.4g} ~ {hi:.4g}，成功 {len(samples)}/{runs}"),
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except SimError as exc:
        return {"ok": False, "errors": [str(exc)], "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [f"{type(exc).__name__}: {exc}"],
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}


def fourier_from_tran(tran: dict[str, Any], *, node: str = "", harmonics: int = 10,
                      fundamental_hz: float = 0.0) -> dict[str, Any]:
    """Hand-written DFT at harmonic frequencies (Hann window) + THD/SNR from a transient result."""
    try:
        t = np.asarray(tran.get("t") or [], dtype=float)
        sigs = tran.get("signals") or {}
        name = str(node or "").strip() or next((n for n in sigs if not str(n).startswith("I(")), "")
        if not name or name not in sigs:
            raise SimError(f"瞬态结果中没有节点 {name!r} 的波形")
        if len(t) < 16 or (t[-1] - t[0]) <= 0:
            raise SimError("瞬态波形采样点不足，无法进行傅里叶分析")
        y = np.asarray(sigs[name], dtype=float)
        step = float((t[-1] - t[0]) / (len(t) - 1))
        tu = np.linspace(float(t[0]), float(t[-1]), len(t))
        yu = np.interp(tu, t, y)
        dc = float(np.mean(yu))
        yu = yu - dc
        f0 = float(fundamental_hz or (tran.get("metrics", {}).get(name, {}) or {}).get("frequency_hz") or 0.0)
        win = np.hanning(len(yu))
        gain = float(np.sum(win))
        if f0 <= 0:
            # coarse FFT peak + parabolic interpolation; avoids guessing half the
            # real frequency when the record is too short for crossing metrics
            spectrum = np.abs(np.fft.rfft(yu * win))
            if len(spectrum) > 2:
                k = 1 + int(np.argmax(spectrum[1:]))
                if 0 < k < len(spectrum) - 1:
                    a, b, c = (float(spectrum[k - 1]), float(spectrum[k]), float(spectrum[k + 1]))
                    denom = a - 2.0 * b + c
                    delta = 0.5 * (a - c) / denom if abs(denom) > 1e-12 else 0.0
                    delta = max(-0.5, min(0.5, delta))
                else:
                    delta = 0.0
                f0 = (k + delta) / (float(t[-1] - t[0]))
            else:
                f0 = 1.0 / float(t[-1] - t[0])
        z = np.ones(len(yu), dtype=complex)
        base = np.exp(-2j * np.pi * f0 * tu)
        rows: list[dict[str, Any]] = []
        for k in range(1, max(1, min(int(harmonics), 40)) + 1):
            z *= base
            amp = 2.0 * float(abs(np.sum(yu * win * z))) / gain
            rows.append({"n": k, "freq_hz": round(f0 * k, 4), "amplitude": round(amp, 8),
                         "db_rel": round(20 * math.log10(max(amp, 1e-12) / max(rows[0]["amplitude"], 1e-12)), 2)
                         if rows else 0.0})
        fundamental = rows[0]["amplitude"]
        harm_power = sum(r["amplitude"] ** 2 for r in rows[1:])
        thd = 100.0 * math.sqrt(harm_power) / max(fundamental, 1e-12)
        snr = 20 * math.log10(max(fundamental, 1e-12) / max(math.sqrt(harm_power), 1e-12))
        return {
            "ok": True, "node": name, "samples": len(t), "fundamental_hz": round(f0, 4),
            "fundamental_amplitude": round(fundamental, 8), "dc_offset": round(dc, 8),
            "harmonics": rows, "thd_percent": round(thd, 4), "snr_db": round(snr, 2),
            "summary": (f"傅里叶分析：基波 {f0:.4g} Hz / {fundamental:.4g} V，"
                        f"THD {thd:.3f}%，信噪比 {snr:.1f} dB"),
        }
    except SimError as exc:
        return {"ok": False, "errors": [str(exc)]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [f"{type(exc).__name__}: {exc}"]}


def _svg_escape(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def schematic_svg(netlist_text: str, *, width: int = 960) -> dict[str, Any]:
    """Hand-written netlist-to-SVG schematic renderer (no drawing library)."""
    net = parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors, "warnings": net.warnings}
    nodes = list(net.nodes) or ["0"]
    if any("0" in el.nodes for el in net.elements) and "0" not in nodes:
        nodes.append("0")
    cols = max(1, len(nodes))
    gap = max(84, min(150, (int(width) - 160) // max(1, cols - 1)))
    x0 = 80
    left = x0
    right = x0 + gap * (cols - 1)
    rail = {n: x0 + i * gap for i, n in enumerate(nodes)}
    rows = max(1, len(net.elements))
    height = 110 + rows * 74 + 40
    w = max(320, right + 90)
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {height}" width="{w}" height="{height}" role="img">',
        f"<title>{_svg_escape(net.title or '未命名电路')}</title>",
        f"<desc>由网表自动绘制的原理图：{len(net.elements)} 个元件，{len(nodes)} 个节点</desc>",
        f'<rect width="{w}" height="{height}" fill="#ffffff"/>',
        '<style>.wire{stroke:#2563eb;stroke-width:1.6;fill:none}.sym{stroke:#111827;stroke-width:1.8;fill:none}'
        '.lbl{font:12px ui-monospace,monospace;fill:#111827}.val{font:11px ui-monospace,monospace;fill:#4b5563}'
        '.nd{font:12px ui-monospace,monospace;fill:#1d4ed8}.title{font:500 15px sans-serif;fill:#111827}</style>',
        f'<text class="title" x="20" y="28">{_svg_escape(net.title or "未命名电路")}</text>',
    ]
    for n, x in rail.items():
        ys = [110 + i * 74 for i, el in enumerate(net.elements) if n in el.nodes]
        y1, y2 = (min(ys), max(ys)) if ys else (110, 110)
        out.append(f'<line class="wire" x1="{x}" y1="{y1}" x2="{x}" y2="{y2}"/>')
        label = "GND" if n == "0" else n
        out.append(f'<text class="nd" x="{x}" y="52" text-anchor="middle">{_svg_escape(label)}</text>')
        out.append(f'<circle cx="{x}" cy="{y1}" r="2.5" fill="#1d4ed8"/>')
    for i, el in enumerate(net.elements):
        y = 110 + i * 74
        xs = [rail[n] for n in el.nodes if n in rail]
        cx = int(sum(xs) / len(xs)) if xs else left
        a, b = (min(xs), max(xs)) if xs else (left, left + 60)
        out.append(f'<line class="wire" x1="{a}" y1="{y}" x2="{b}" y2="{y}"/>')
        kind = el.kind
        if kind in ("r", "c", "l"):
            suffix = {"r": "Ω", "c": "F", "l": "H"}[kind]
            value_text = f"{el.value:g}{suffix}"
        elif kind in ("v", "i"):
            value_text = (el.wave or {}).get("type", f"{el.dc:g}{'V' if kind == 'v' else 'A'}")
        else:
            value_text = str(el.model or _describe(el).get("type", ""))
        out.append(f'<text class="lbl" x="{cx}" y="{y - 18}" text-anchor="middle">{_svg_escape(el.name)}</text>')
        out.append(f'<text class="val" x="{cx}" y="{y + 26}" text-anchor="middle">{_svg_escape(value_text)}</text>')
        if kind == "r":
            pts = " ".join(f"{cx - 22 + j * 8},{y + (0 if j % 2 else -6)}" for j in range(6))
            out.append(f'<polyline class="sym" points="{pts}"/>')
        elif kind == "c":
            out.append(f'<line class="sym" x1="{cx - 4}" y1="{y - 10}" x2="{cx - 4}" y2="{y + 10}"/>')
            out.append(f'<line class="sym" x1="{cx + 4}" y1="{y - 10}" x2="{cx + 4}" y2="{y + 10}"/>')
        elif kind == "l":
            for k in range(3):
                out.append(f'<path class="sym" d="M{cx - 21 + k * 14} {y} a7 7 0 0 1 14 0"/>')
        elif kind in ("v", "i"):
            out.append(f'<circle class="sym" cx="{cx}" cy="{y}" r="12"/>')
            out.append(f'<text class="lbl" x="{cx}" y="{y + 4}" text-anchor="middle">{kind.upper()}</text>')
        elif kind == "d":
            out.append(f'<path class="sym" d="M{cx - 12} {y - 9} L{cx - 12} {y + 9} L{cx + 5} {y} Z"/>')
            out.append(f'<line class="sym" x1="{cx + 6}" y1="{y - 9}" x2="{cx + 6}" y2="{y + 9}"/>')
        else:
            out.append(f'<rect class="sym" x="{cx - 20}" y="{y - 12}" width="40" height="24" rx="4"/>')
            out.append(f'<text class="lbl" x="{cx}" y="{y + 4}" text-anchor="middle">{kind.upper()}</text>')
            for j, n in enumerate(el.nodes[:3]):
                nx = rail.get(n, cx)
                ny = y - 8 + j * 8
                out.append(f'<line class="wire" x1="{nx}" y1="{ny}" x2="{cx - 20}" y2="{ny}"/>')
    out.append("</svg>")
    svg = "\n".join(out)
    return {"ok": True, "svg": svg, "width": w, "height": height,
            "elements": len(net.elements), "nodes": nodes, "title": net.title or "未命名电路",
            "warnings": net.warnings}


def netlist_help() -> dict[str, Any]:
    """Machine-readable syntax reference used by the UI and AI tools."""
    return {
        "title": "SPICE 风格网表语法",
        "elements": [
            {"syntax": "R1 in out 1k", "desc": "电阻（Ω，支持 4k7 / 1M / 100m 等写法）"},
            {"syntax": "C1 out 0 100n", "desc": "电容（F）"},
            {"syntax": "L1 a b 10u", "desc": "电感（H）"},
            {"syntax": "V1 in 0 DC 5", "desc": "直流电压源"},
            {"syntax": "V1 in 0 SIN(0 5 1k)", "desc": "正弦源：偏置 幅度 频率 [延迟 阻尼 相位]"},
            {"syntax": "V1 in 0 PULSE(0 5 0 1n 1n 0.5m 1m)", "desc": "脉冲源：v1 v2 [延迟 上升 下降 脉宽 周期]"},
            {"syntax": "V1 in 0 PWL(0 0 1m 5 2m 0)", "desc": "折线源"},
            {"syntax": "V1 in 0 AC 1", "desc": "交流小信号激励（幅度 相位）"},
            {"syntax": "I1 in 0 DC 1m", "desc": "电流源（方向：从节点1 经源流到节点2）"},
            {"syntax": "D1 a k LED", "desc": "二极管：D 硅 / LED / SCHOTTKY / ZENER5V1"},
            {"syntax": "Q1 c b e NPN", "desc": "三极管：NPN 或 PNP"},
            {"syntax": "M1 d g s NMOS", "desc": "MOS 管：NMOS 或 PMOS（可选第 4 个衬底节点）"},
            {"syntax": "X1 out inp inn OPAMP", "desc": "运放（或 5 节点：输出 同相 反相 电源+ 电源- OPAMP）"},
            {"syntax": "E1 out 0 inp inn 100", "desc": "压控电压源（增益）"},
            {"syntax": "G1 out 0 inp inn 1m", "desc": "压控电流源（跨导）"},
        ],
        "directives": [
            {"syntax": ".tran 10u 5m", "desc": "瞬态分析：步长 终止时间"},
            {"syntax": ".dc V1 0 5 0.1", "desc": "直流扫描：源 起始 终止 步长"},
            {"syntax": ".ac dec 20 1 1meg", "desc": "交流分析：dec/oct/lin 每十倍频点数 起始 终止"},
            {"syntax": ".op", "desc": "直流工作点"},
            {"syntax": ".end", "desc": "网表结束"},
        ],
        "notes": [
            "节点 0 / gnd 为地；首行非元件文本会被当作标题。",
            "后缀区分大小写：M=1e6（兆），m=1e-3（毫），u/n/p/f 为微/纳/皮/飞。",
            "注释使用 * 开头或行内 //、; 。",
            "分析类型可在界面或工具参数中覆盖网表指令。",
        ],
    }
