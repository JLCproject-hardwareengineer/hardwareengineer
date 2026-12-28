"""Digital logic simulator (gate-level + D flip-flops + multi-bit buses).

Supports a compact netlist text or structured dict list:

    and g1 a b n1
    xor g2 a b sum
    dff ff1 clk d q [rst] [width]

Gate types: and, or, not, nand, nor, xor, xnor, buf (optional trailing width 1..64).
D flip-flops trigger on clock rising edge (clk=0 settle -> capture D -> clk=1 update q);
optional reset input performs synchronous active-high reset.

Combinational networks also produce a truth table (up to 8 inputs = 256 rows).
"""

from __future__ import annotations

from typing import Any

GATE_TYPES = ("and", "or", "not", "nand", "nor", "xor", "xnor", "buf")


def _parse_net(netlist: Any) -> tuple[list[dict[str, Any]], list[str]]:
    gates: list[dict[str, Any]] = []
    errors: list[str] = []
    if isinstance(netlist, list):
        for i, item in enumerate(netlist):
            g = dict(item or {})
            t = str(g.get("type") or g.get("kind") or "").lower()
            if t not in GATE_TYPES + ("dff",):
                errors.append(f"第 {i + 1} 项未知逻辑类型 {t!r}")
                continue
            g["type"] = t
            g["inputs"] = [str(x) for x in (g.get("inputs") or [])]
            g["out"] = str(g.get("out") or "")
            g["width"] = max(1, min(64, int(g.get("width") or 1)))
            gates.append(g)
        return gates, errors

    text = str(netlist or "")
    for line_no, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("*") or line.startswith(";"):
            continue
        tok = line.replace(",", " ").split()
        t = tok[0].lower()
        try:
            if t in GATE_TYPES:
                if len(tok) < 4:
                    raise ValueError(f"{t} 需要 名称 输入... 输出")
                width = 1
                body = tok[1:]
                min_ins = 1 if t in ("not", "buf") else 2
                if len(body) - 1 >= min_ins + 2 and body[-1].isdigit():
                    width = max(1, min(64, int(body[-1])))
                    body = body[:-1]
                name, ins, out = body[0], body[1:-1], body[-1]
                expected = 1 if t in ("not", "buf") else 2
                if len(ins) < expected:
                    raise ValueError(f"{t} 至少需要 {expected} 个输入")
                gates.append({"type": t, "name": name, "inputs": ins, "out": out, "width": width})
            elif t == "dff":
                if len(tok) < 5:
                    raise ValueError("dff 需要 名称 clk d q [rst] [width]")
                rest = tok[1:]
                width = 1
                if len(rest) >= 5 and rest[-1].isdigit():
                    width = max(1, min(64, int(rest[-1])))
                    rest = rest[:-1]
                name, clk, d, q = rest[:4]
                rst = rest[4] if len(rest) > 4 else ""
                gates.append({"type": "dff", "name": name, "clk": clk, "d": d, "rst": rst, "out": q,
                              "inputs": [clk, d] + ([rst] if rst else []), "width": width})
            else:
                errors.append(f"第 {line_no} 行未知逻辑元件 {t!r}")
        except ValueError as exc:
            errors.append(f"第 {line_no} 行：{exc}")
    return gates, errors


def _eval_gate(t: str, vals: list[int], width: int) -> int:
    mask = (1 << width) - 1
    a = vals[0]
    if t == "buf":
        return a & mask
    if t == "not":
        return (~a) & mask
    b = vals[1] if len(vals) > 1 else 0
    if t == "and":
        r = a & b
    elif t == "or":
        r = a | b
    elif t == "nand":
        r = ~(a & b)
    elif t == "nor":
        r = ~(a | b)
    elif t == "xor":
        r = a ^ b
    elif t == "xnor":
        r = ~(a ^ b)
    else:
        r = 0
    return r & mask


def simulate_logic(
    netlist: Any,
    vectors: list[dict[str, Any]] | None = None,
    *,
    clock: str = "clk",
    inputs: list[str] | None = None,
    outputs: list[str] | None = None,
    truth_table: bool = True,
) -> dict[str, Any]:
    gates, parse_errors = _parse_net(netlist)
    if parse_errors:
        return {"ok": False, "errors": parse_errors}

    is_seq = any(g["type"] == "dff" for g in gates)
    comb_gates = [g for g in gates if g["type"] != "dff"]
    dffs = [g for g in gates if g["type"] == "dff"]

    driven = {g["out"] for g in gates}
    if clock:
        driven.discard(clock)
    used_in: list[str] = []
    for g in gates:
        for nm in g["inputs"]:
            if nm and nm not in driven and nm not in used_in:
                used_in.append(nm)
    ext_inputs = list(inputs) if inputs else [s for s in used_in if s != clock]

    if not vectors:
        vectors = ([{} for _ in range(8)] if is_seq else
                   [{s: 0 for s in ext_inputs}, {s: 1 for s in ext_inputs}])

    state: dict[str, int] = {w: 0 for w in {nm for g in gates for nm in g["inputs"]} | driven}
    state[clock] = 0

    def settle(sig: dict[str, int]) -> bool:
        for _ in range(200):
            changed = False
            for g in comb_gates:
                vals = [sig.get(nm, 0) for nm in g["inputs"]]
                nv = _eval_gate(g["type"], vals, int(g.get("width") or 1))
                if sig.get(g["out"]) != nv:
                    sig[g["out"]] = nv
                    changed = True
            if not changed:
                return True
        return False

    trace: list[dict[str, Any]] = []
    any_unsettled = False
    for idx, vec in enumerate(list(vectors)[:500]):
        in_vals = {k: int(v) for k, v in dict(vec or {}).items()}
        sig = dict(state)
        sig.update(in_vals)

        if is_seq:
            if clock:
                sig[clock] = 0
            ok1 = settle(sig)
            next_q: dict[str, int] = {}
            for dff in dffs:
                d_val = sig.get(dff["d"], 0) & ((1 << dff["width"]) - 1)
                if dff.get("rst") and sig.get(dff["rst"], 0):
                    d_val = 0
                next_q[dff["out"]] = d_val
            if clock:
                sig[clock] = 1
            for qn, val in next_q.items():
                sig[qn] = val
            ok2 = settle(sig)
            state = dict(sig)
            if not (ok1 and ok2):
                any_unsettled = True
            rec_out = dict(sig)
        else:
            ok = settle(sig)
            if not ok:
                any_unsettled = True
            rec_out = dict(sig)

        want_out = list(outputs) if outputs else sorted(driven - {clock})
        trace.append({
            "step": idx, "inputs": in_vals,
            "outputs": {k: rec_out.get(k, 0) for k in want_out},
            "state": {k: rec_out.get(k, 0) for k in sorted(rec_out) if k != clock},
        })

    result: dict[str, Any] = {
        "ok": not any_unsettled,
        "engine": "python_logic_sim",
        "sequential": is_seq,
        "gate_count": len(comb_gates),
        "dff_count": len(dffs),
        "inputs": ext_inputs,
        "outputs": list(outputs) if outputs else sorted(driven - {clock}),
        "clock": clock if is_seq else None,
        "trace": trace,
        "vectors_run": len(trace),
        "converged": not any_unsettled,
        "summary": (f"数字逻辑仿真：{len(comb_gates)} 个门 + {len(dffs)} 个 D 触发器，执行 {len(trace)} 步"
                    + ("，全部收敛" if not any_unsettled else "，存在组合环路振荡（200 次迭代未收敛）")),
    }
    if any_unsettled:
        result["warnings"] = ["存在反馈组合环路，200 次松弛迭代未收敛（可能是环形振荡器）"]
    if truth_table and not is_seq and len(ext_inputs) <= 8:
        table: list[dict[str, int]] = []
        out_names = list(outputs) if outputs else sorted(driven - {clock})
        n_combos = 1 << len(ext_inputs)
        for combo in range(n_combos):
            sig = {nm: ((combo >> (len(ext_inputs) - 1 - i)) & 1) for i, nm in enumerate(ext_inputs)}
            settle(sig)
            row = {nm: sig.get(nm, 0) for nm in ext_inputs}
            for on in out_names:
                row[on] = sig.get(on, 0)
            table.append(row)
        result["truth_table"] = table
        result["truth_table_columns"] = ext_inputs + out_names
    return result


def _adder4_net() -> str:
    lines: list[str] = []
    for bit in range(4):
        carry = "cin" if bit == 0 else f"c{bit}"
        nxt = f"c{bit + 1}"
        lines += [
            f"xor p{bit} a{bit} b{bit} sum_{bit}",
            f"xor s{bit} sum_{bit} {carry} out{bit}",
            f"and g{bit} a{bit} b{bit} ab{bit}",
            f"and h{bit} sum_{bit} {carry} ac{bit}",
            f"or o{bit} ab{bit} ac{bit} {nxt}",
        ]
    return "\n".join(lines)


LOGIC_PRESETS: list[dict[str, Any]] = [
    {
        "id": "full_adder", "title": "1 位全加器（组合逻辑 + 真值表）",
        "netlist": "xor g1 a b ax\nxor g2 ax cin sum\nand g3 a b g_ab\nand g4 ax cin g_ac\nor g5 g_ab g_ac cout",
        "vectors": [{"a": 0, "b": 0, "cin": 0}, {"a": 1, "b": 0, "cin": 1}, {"a": 1, "b": 1, "cin": 1}],
        "inputs": ["a", "b", "cin"], "outputs": ["sum", "cout"],
    },
    {
        "id": "mux2", "title": "2 选 1 数据选择器 MUX",
        "netlist": "not g1 sel ns\nand g2 a ns y1\nand g3 b sel y2\nor g4 y1 y2 out",
        "vectors": [{"a": 1, "b": 0, "sel": 0}, {"a": 1, "b": 0, "sel": 1}, {"a": 0, "b": 1, "sel": 0}],
        "inputs": ["a", "b", "sel"], "outputs": ["out"],
    },
    {
        "id": "adder4_bus", "title": "4 位行波进位加法器（位 0 示例）",
        "netlist": _adder4_net(),
        "vectors": [{"a0": 1, "b0": 1, "cin": 0}, {"a0": 0, "b0": 1, "cin": 1}],
        "inputs": ["a0", "b0", "cin"], "outputs": ["out0", "c1"],
    },
    {
        "id": "counter4", "title": "4 位同步二进制计数器（D 触发器 + 门）",
        "netlist": "\n".join([
            "not n0 q0 t0",
            "xor x1 q1 q0 d1",
            "and a1 q1 q0 m1",
            "xor x2 q2 m1 d2",
            "and a2 m1 q2 m2",
            "xor x3 q3 m2 d3",
            "dff ff0 clk t0 q0",
            "dff ff1 clk d1 q1",
            "dff ff2 clk d2 q2",
            "dff ff3 clk d3 q3",
        ]),
        "vectors": [{} for _ in range(17)],
        "outputs": ["q0", "q1", "q2", "q3"],
    },
    {
        "id": "shift4", "title": "4 位移位寄存器（D 触发器链）",
        "netlist": "dff s1 clk din q1\ndff s2 clk q1 q2\ndff s3 clk q2 q3\ndff s4 clk q3 q4",
        "vectors": [{"din": 1}] * 4 + [{"din": 0}] * 6,
        "inputs": ["din"], "outputs": ["q1", "q2", "q3", "q4"],
    },
]
