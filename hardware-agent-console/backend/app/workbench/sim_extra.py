"""Advanced SPICE-style analyses built on top of :mod:`app.workbench.sim`'s MNA engine.

Analyses implemented here (all pure numpy / stdlib, deterministic, never raise on
user errors — they return ``{"ok": False, "errors": [...]}``):

- noise_analysis      (.noise  热噪声 + PN 结散粒噪声谱密度与积分 RMS)
- transfer_function   (.tf     增益、输入电阻、输出电阻)
- temp_sweep          (.temp 扫描 多温度直流工作点曲线)
- sensitivity         (直流灵敏度：dV/dR 与归一化敏感度排序)
- power_analysis      (静态功耗、功率平衡校验与负载效率)
- loop_stability      (相位裕度 PM / 增益裕度 GM)
- eye_diagram         (眼图折叠轨迹、眼高/眼宽/交叉抖动与热力图)
- group_delay         (群时延 -dφ/dω)
- impedance_analysis  (端口阻抗 Z(f) 幅值/相角/实虚部/谐振点)
- corner_analysis     (极限角最坏情况：逐元件与全组 ±容差极端组合)
- analyze             (统一入口，供工具与 API 路由分发)

All formulas are standard linear-circuit / device-noise theory. Approximations
are documented in each result's ``assumptions`` field.
"""

from __future__ import annotations

import math
import re
import time
from typing import Any

import numpy as np

from . import sim

KB = 1.380649e-23          # Boltzmann constant (J/K)
QE = 1.602176634e-19       # electron charge (C)
KELVIN = 273.15

EXTRA_ANALYSES = (
    "noise", "tf", "temp", "sens", "power", "stability",
    "eye", "group_delay", "impedance", "corner",
)


def _freq_grid(fstart: float, fstop: float, kind: str = "dec", n: int = 20) -> list[float]:
    fstart = float(fstart)
    fstop = float(fstop)
    if fstart <= 0 or fstop <= fstart:
        raise sim.SimError("频率范围无效（需 0 < fstart < fstop）")
    kind = str(kind or "dec").lower()
    n = max(2, int(n))
    if kind == "lin":
        count = max(2, min(n, 800))
        return [fstart + (fstop - fstart) * i / (count - 1) for i in range(count)]
    if kind not in ("dec", "oct"):
        raise sim.SimError("扫描类型必须是 dec/oct/lin")
    per = n if kind == "dec" else max(1, int(round(n * math.log2(10))))
    decades = math.log10(fstop / fstart) if kind == "dec" else math.log2(fstop / fstart)
    count = max(2, min(int(math.ceil(per * decades)) + 1, 800))
    base = 10.0 if kind == "dec" else 2.0
    span = math.log10(fstop / fstart) if kind == "dec" else math.log2(fstop / fstart)
    return [fstart * (base ** (span * i / (count - 1))) for i in range(count)]


def _linear_ac_matrix(circuit: sim.Circuit, freq: float, x_op: np.ndarray) -> np.ndarray:
    A, _ = circuit.build_linear("ac", freq=freq)
    if circuit.nonlinear:
        st: dict[str, Any] = {}
        z_dummy = np.zeros(A.shape[0], dtype=complex)
        for el in circuit.nonlinear:
            circuit._stamp_nl(el, x_op, A, z_dummy, st, ac=True)
    return A


def _pick_node(net: sim.Netlist, node: str) -> str:
    n = str(node or "").strip()
    if not n:
        return next((x for x in net.nodes if x != "0"), net.nodes[0] if net.nodes else "0")
    return n


# ---------------------------------------------------------------------------
# 1. Noise analysis
# ---------------------------------------------------------------------------


def noise_analysis(
    netlist_text: str,
    *,
    out: str = "",
    src: str = "",
    fstart: float = 10.0,
    fstop: float = 1e6,
    kind: str = "dec",
    n: int = 20,
    temp_c: float | None = None,
    options: dict[str, Any] | None = None,
    points: int | None = None,
) -> dict[str, Any]:
    """Compute output noise spectral density (V/sqrt(Hz)) and integrated RMS noise.

    Modelled noise sources:
    - Resistors: Johnson-Nyquist current PSD ``4 k T / R`` injected across the resistor.
    - Diodes: shot noise current PSD ``2 q I_D`` (forward current from DC operating point).
    - BJTs: collector shot noise ``2 q |I_C|`` (simplified; base/re 1/f noise omitted).
    """
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors, "warnings": net.warnings}
    try:
        circuit = sim.Circuit(net, temp_c=temp_c)
        out_node = _pick_node(net, out)
        if out_node not in circuit.node_col and out_node != "0":
            raise sim.SimError(f"输出节点 {out_node!r} 不存在")
        out_col = circuit.col(out_node)
        if out_col < 0:
            raise sim.SimError("输出节点不能是地 0")
        t_k = max(1.0, circuit.temp_c + KELVIN)
        x_op = circuit.solve_op()

        # Build per-element equivalent noise current sources: (label, c1, c2, psd)
        sources: list[tuple[str, int, int, float]] = []
        for el in circuit.elements:
            if el.kind == "r":
                g = 1.0 / circuit.r_value(el)
                psd = 4.0 * KB * t_k * g
                sources.append((el.name, circuit.col(el.nodes[0]), circuit.col(el.nodes[1]), psd))
            elif el.kind == "d":
                p = circuit._diode_p[el.name]
                vd = circuit.v(x_op, el.nodes[0]) - circuit.v(x_op, el.nodes[1])
                id_fwd = max(0.0, sim.Circuit._diode_current(p, vd))
                if id_fwd > 1e-12:
                    sources.append((el.name, circuit.col(el.nodes[0]), circuit.col(el.nodes[1]), 2.0 * QE * id_fwd))

        # Low-frequency (fstart) gain from input source for input-referred noise
        in_src_name = str(src or "").strip()
        if not in_src_name:
            first_v = next((e.name for e in net.elements if e.kind == "v"), "")
            in_src_name = first_v
        gain_mag = 0.0
        saved_ac = {el.name: el.ac_mag for el in circuit.elements if el.kind in ("v", "i")}
        try:
            for el in circuit.elements:
                if el.kind in ("v", "i"):
                    el.ac_mag = 1.0 if el.name == in_src_name else 0.0
            A1 = _linear_ac_matrix(circuit, fstart, x_op)
            _, z1 = circuit.build_linear("ac", freq=fstart)
            x1 = sim._solve_linear(A1, z1)
            gain_mag = abs(complex(x1[circuit.col(out_node)])) if circuit.col(out_node) >= 0 else 0.0
        finally:
            for el in circuit.elements:
                if el.name in saved_ac:
                    el.ac_mag = saved_ac[el.name]

        freqs = _freq_grid(fstart, fstop, kind, int(points) if points is not None else n)
        density: list[float] = []
        n_src = len(sources)
        v_mat = np.zeros((len(freqs), n_src), dtype=float)
        m_out = out_col
        for idx, f in enumerate(freqs):
            if not n_src:
                density.append(0.0)
                continue
            A = _linear_ac_matrix(circuit, f, x_op)
            B = np.zeros((circuit.size, n_src), dtype=complex)
            for j, (_name, c1, c2, _psd) in enumerate(sources):
                if c1 >= 0:
                    B[c1, j] -= 1.0
                if c2 >= 0:
                    B[c2, j] += 1.0
            X = sim._solve_linear(A, B) if circuit.size else np.zeros_like(B)
            for j, (_name, _c1, _c2, psd) in enumerate(sources):
                hj = complex(X[m_out, j]) if m_out >= 0 else 0j
                v_mat[idx, j] = float(abs(hj) ** 2 * psd)
            density.append(math.sqrt(max(0.0, float(np.sum(v_mat[idx])))))

        per_rms: list[float] = []
        for j in range(n_src):
            var_j = float(np.trapezoid(v_mat[:, j], freqs)) if hasattr(np, "trapezoid") else float(np.trapz(v_mat[:, j], freqs))
            per_rms.append(max(0.0, math.sqrt(max(0.0, var_j))))

        dens_arr = np.asarray(density, dtype=float)
        rms_var = float(np.trapezoid(dens_arr * dens_arr, freqs)) if hasattr(np, "trapezoid") else float(np.trapz(dens_arr * dens_arr, freqs))
        rms_v = math.sqrt(max(0.0, rms_var))
        median_density = float(np.median(dens_arr)) if len(dens_arr) else 0.0
        input_referred = (median_density / gain_mag) if gain_mag > 1e-15 else None
        breakdown = sorted(
            [{"name": sources[i][0], "rms_v": sim._sig(per_rms[i], 6),
              "share_pct": round(100.0 * per_rms[i] ** 2 / max(rms_v * rms_v, 1e-30), 2)} for i in range(len(sources))],
            key=lambda d: -d["rms_v"],
        )
        return {
            "ok": True, "analysis": "noise", "out": out_node, "src": in_src_name, "temp_c": round(circuit.temp_c, 3),
            "freq": [sim._sig(f, 7) for f in freqs],
            "noise_v_sqrt_hz": [sim._sig(d, 6) for d in density],
            "density_nv_sqrt_hz": [sim._sig(d * 1e9, 5) for d in density],
            "gain_db_at_fstart": round(20.0 * math.log10(max(gain_mag, 1e-15)), 3) if gain_mag > 0 else None,
            "gain_at_fstart": sim._sig(gain_mag, 6),
            "integrated_noise_rms_v": sim._sig(rms_v, 6),
            "median_density_nv_sqrt_hz": round(median_density * 1e9, 4),
            "input_referred_nv_sqrt_hz": round(input_referred * 1e9, 4) if input_referred is not None else None,
            "source_breakdown": breakdown[:16],
            "assumptions": [
                "电阻约翰逊-奈奎斯特电流噪声 4kTR，只含热噪声（未含闪烁/1f 噪声）",
                "二极管/三极管按直流工作点的正向电流计算散粒噪声 2qI（简化模型）",
                "积分噪声按所设频段对噪声功率谱密度做梯形积分",
            ],
            "summary": (f"噪声分析：输出节点 {out_node} 在 {sim._fmt_eng(fstart, 'Hz')}~{sim._fmt_eng(fstop, 'Hz')} "
                        f"积分 RMS 噪声 {sim._fmt_eng(rms_v, 'V')}，中位噪声谱密度 {median_density * 1e9:.3g} nV/√Hz"
                        + (f"，输入等效 {input_referred * 1e9:.3g} nV/√Hz" if input_referred is not None else "")),
            "warnings": net.warnings,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"],
                "warnings": net.warnings}


def _sqrt_safe(v: float) -> float:
    return math.sqrt(max(0.0, float(v)))


# ---------------------------------------------------------------------------
# 2. Transfer function (.tf)
# ---------------------------------------------------------------------------


def transfer_function(netlist_text: str, *, output: str = "", input_src: str = "", options: dict[str, Any] | None = None) -> dict[str, Any]:
    """DC transfer function from a voltage/current source to a node (or branch current).

    Reports DC gain, input resistance seen by the source and output resistance
    (with independent sources zeroed and a 1 A test current driven into the output).
    """
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    opts = dict(options or {})
    try:
        circuit = sim.Circuit(net, temp_c=opts.get("temp_c"))
        in_name = str(input_src or opts.get("source") or next((e.name for e in net.elements if e.kind == "v"), "")).strip()
        src_el = next((e for e in circuit.elements if e.name.lower() == in_name.lower() and e.kind in ("v", "i")), None)
        if src_el is None:
            raise sim.SimError(f"输入源 {in_name!r} 不存在（必须是 V 或 I 源）")
        out_name = str(output or opts.get("node") or "").strip()
        if not out_name:
            # choose last non-source node
            out_name = net.nodes[-1] if net.nodes else "0"
        m_cur = re.match(r"^[Ii]\(([^)]+)\)$", out_name)
        out_kind = "current" if m_cur else "voltage"
        out_node = m_cur.group(1) if m_cur else out_name
        if out_kind == "current" and out_node not in circuit.branch_col:
            raise sim.SimError(f"输出支路 {out_node!r} 不存在")
        if out_kind == "voltage" and out_node != "0" and out_node not in circuit.node_col:
            raise sim.SimError(f"输出节点 {out_node!r} 不存在")

        x_op = circuit.solve_op()
        A, _ = circuit.build_linear("op", t=0.0)
        if circuit.nonlinear:
            st: dict[str, Any] = {}
            z_tmp = np.zeros(circuit.size)
            for el in circuit.nonlinear:
                circuit._stamp_nl(el, x_op, A, z_tmp, st, ac=True)

        def read_out(xv: np.ndarray) -> float:
            if out_kind == "current":
                return float(xv[circuit.branch_col[out_node]])
            return circuit.v(xv, out_node)

        saved = [(el, el.ac_mag) for el in circuit.elements if el.kind in ("v", "i")]
        try:
            for el, _ in saved:
                el.ac_mag = 0.0
            z = np.zeros(circuit.size)
            if src_el.kind == "v":
                z[circuit.branch_col[src_el.name]] = 1.0
            else:
                c1, c2 = circuit.col(src_el.nodes[0]), circuit.col(src_el.nodes[1])
                circuit._stamp_i(z, c1, c2, 1.0)
            x = sim._solve_linear(A, z)
            gain = read_out(x)
            if src_el.kind == "v":
                i_drawn = -float(x[circuit.branch_col[src_el.name]])
                rin = 1.0 / i_drawn if abs(i_drawn) > 1e-15 else None
            else:
                vin_drop = circuit.v(x, src_el.nodes[0]) - circuit.v(x, src_el.nodes[1])
                rin = abs(vin_drop) if abs(vin_drop) > 1e-15 else None

            # Output resistance: input zeroed, 1 A test current injected into output node
            z_out = np.zeros(circuit.size)
            if out_kind == "voltage" and out_node != "0":
                oc = circuit.col(out_node)
                z_out[oc] += 1.0  # push 1 A from ground into output node -> V(out) is Rout
                xo = sim._solve_linear(A, z_out)
                rout = float(xo[oc])
            else:
                rout = None
        finally:
            for el, mag in saved:
                el.ac_mag = mag

        op_nodes = circuit.op_report(x_op)["nodes"]
        return {
            "ok": True, "analysis": "tf", "input": src_el.name, "output": out_name, "output_kind": out_kind,
            "gain": sim._sig(gain, 7), "gain_db": round(20.0 * math.log10(max(abs(gain), 1e-15)), 4),
            "input_resistance_ohm": sim._sig(rin, 7) if rin is not None and math.isfinite(rin) else None,
            "output_resistance_ohm": sim._sig(rout, 7) if rout is not None and math.isfinite(rout) else None,
            "dc_op_nodes": op_nodes,
            "assumptions": ["小信号线性化工作点处的直流传递函数（频率趋近 0，电容开路、电感短路）",
                            "输入电阻 = 1V 激励下从电源吸取电流的倒数；输出电阻 = 独立源置零后 1A 测试电流法"],
            "summary": (f"传递函数 {src_el.name} → {out_name}：增益 {gain:.5g} ({20 * math.log10(max(abs(gain), 1e-15)):.2f} dB)"
                        + (f"，Rin {sim._fmt_eng(rin, 'Ω')}" if rin is not None else "")
                        + (f"，Rout {sim._fmt_eng(rout, 'Ω')}" if rout is not None else "")),
            "warnings": net.warnings,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# 3. Temperature sweep
# ---------------------------------------------------------------------------


def temp_sweep(netlist_text: str, *, tstart: float = -40.0, tstop: float = 125.0, points: int = 34,
               node: str = "", options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Solve DC operating points at evenly spaced temperatures."""
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    try:
        points = max(2, min(int(points), 200))
        tstart_f, tstop_f = float(tstart), float(tstop)
        if abs(tstop_f - tstart_f) < 1e-9:
            raise sim.SimError("温度扫描起止温度不能相同")
        temps = [tstart_f + (tstop_f - tstart_f) * i / (points - 1) for i in range(points)]
        nodes = list(net.nodes)
        sigs: dict[str, list[float]] = {n: [] for n in nodes}
        cur_sigs: dict[str, list[float]] = {e.name: [] for e in net.elements if e.kind == "v"}
        opts = dict(options or {})
        failures = 0
        for t in temps:
            res = sim.simulate(netlist_text, "op", {**opts, "temp_c": t})
            if not res.get("ok"):
                failures += 1
                for n in nodes:
                    sigs[n].append(0.0)
                for nm in cur_sigs:
                    cur_sigs[nm].append(0.0)
                continue
            for n in nodes:
                sigs[n].append(float(res["op"]["nodes"][n]))
            for nm in cur_sigs:
                cur_sigs[nm].append(float(res["op"]["branches"].get(f"I({nm})", 0.0)))
        metrics: dict[str, Any] = {}
        span = tstop_f - tstart_f
        for n, ys in sigs.items():
            if not ys:
                continue
            metrics[n] = {
                "min": round(min(ys), 6), "max": round(max(ys), 6),
                "start": round(ys[0], 6), "end": round(ys[-1], 6),
                "drift_per_c": round((ys[-1] - ys[0]) / span, 8) if span else 0.0,
                "drift_ppm_per_c": round((ys[-1] - ys[0]) / max(abs(ys[0]), 1e-12) * 1e6 / span, 3) if span and ys[0] else None,
            }
        watch = _pick_node(net, node)
        wm = metrics.get(watch) or next(iter(metrics.values()), {})
        return {
            "ok": True, "analysis": "temp", "temp_c": [round(t, 4) for t in temps],
            "signals": {n: [round(v, 7) for v in ys] for n, ys in sigs.items()},
            "branch_currents": {nm: [round(v, 8) for v in ys] for nm, ys in cur_sigs.items()},
            "metrics": metrics, "failures": failures, "watch": watch,
            "summary": f"温度扫描 {tstart_f:g}~{tstop_f:g}°C（{points} 点）：节点 {watch} 范围 {wm.get('min')}~{wm.get('max')} V",
            "warnings": net.warnings,
            "assumptions": [
                "二极管/三极管饱和电流按温度每升 10°C 翻倍（Is(T)=Is27·2^((T-27)/10)），Vt=kT/q 随温度精确变化",
                "MOS 阈值温度系数近似 -2mV/°C；电阻按 R=R20·(1+TC·(T-20)) 缩放（未写 TC 的电阻视为零温度系数）",
            ],
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# 4. DC sensitivity analysis
# ---------------------------------------------------------------------------


def sensitivity_analysis(netlist_text: str, *, node: str = "", rel_step: float = 0.005,
                         options: dict[str, Any] | None = None) -> dict[str, Any]:
    """DC operating-point sensitivity dV(node)/dP for every resistor value and source DC.

    Uses central finite differences on the MNA operating point. Returns absolute
    derivative (V/Ω or V/V) and normalized sensitivity S = dln(V)/dln(P).
    """
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    try:
        opts = dict(options or {})
        circuit = sim.Circuit(net, temp_c=opts.get("temp_c"))
        target = _pick_node(net, node)
        if target not in circuit.node_col and target != "0":
            raise sim.SimError(f"观测节点 {target!r} 不存在")
        base_v = circuit.v(circuit.solve_op(), target)
        rel = max(1e-5, min(abs(float(rel_step)), 0.2))
        rows: list[dict[str, Any]] = []
        for el in circuit.elements:
            if el.kind == "r":
                orig = el.value
                h = max(orig * rel, 1e-9)
                try:
                    el.value = orig + h
                    vp = circuit.v(circuit.solve_op(), target)
                    el.value = max(1e-9, orig - h)
                    vm = circuit.v(circuit.solve_op(), target)
                finally:
                    el.value = orig
                dv_dp = (vp - vm) / (2.0 * h)
                s_norm = dv_dp * orig / base_v if abs(base_v) > 1e-15 else None
                rows.append({
                    "name": el.name, "kind": "resistor", "nominal": orig, "unit": "V/Ω",
                    "dV_dp": sim._sig(dv_dp, 6), "normalized_sensitivity": round(s_norm, 6) if s_norm is not None else None,
                    "abs_normalized": abs(s_norm) if s_norm is not None else 0.0,
                    "delta_v_for_1pct_v": sim._sig(dv_dp * orig * 0.01, 6),
                })
            elif el.kind in ("v", "i"):
                orig_dc = el.dc
                h = max(abs(orig_dc) * rel, 1e-4 if el.kind == "i" else 1e-3)
                # Temporarily force DC source value via solve_op(overrides=...) for accuracy
                try:
                    vp = circuit.v(circuit.solve_op(overrides={el.name: orig_dc + h}), target)
                    vm = circuit.v(circuit.solve_op(overrides={el.name: orig_dc - h}), target)
                finally:
                    el.dc = orig_dc
                dv_dp = (vp - vm) / (2.0 * h)
                s_norm = dv_dp * orig_dc / base_v if abs(base_v) > 1e-15 and abs(orig_dc) > 1e-15 else None
                rows.append({
                    "name": el.name, "kind": "source", "nominal": orig_dc, "unit": "V/V" if el.kind == "v" else "V/A",
                    "dV_dp": sim._sig(dv_dp, 6), "normalized_sensitivity": round(s_norm, 6) if s_norm is not None else None,
                    "abs_normalized": abs(s_norm) if s_norm is not None else 0.0,
                    "delta_v_for_1pct_v": sim._sig(dv_dp * abs(orig_dc) * 0.01, 6),
                })
        rows.sort(key=lambda r: -r["abs_normalized"])
        return {
            "ok": True, "analysis": "sens", "node": target, "base_voltage_v": sim._sig(base_v, 7),
            "rows": rows, "most_sensitive": rows[0]["name"] if rows else None,
            "summary": f"灵敏度分析（节点 {target} = {base_v:.5g}V）：最敏感参数 {rows[0]['name'] if rows else '无'}",
            "warnings": net.warnings,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# 5. Power analysis
# ---------------------------------------------------------------------------


def power_analysis(netlist_text: str, *, load_ref: str = "", options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Static power balance and per-device dissipation at the DC operating point."""
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    try:
        res = sim.simulate(netlist_text, "op", options or {})
        if not res.get("ok"):
            return {"ok": False, "errors": res.get("errors") or ["工作点求解失败"]}
        op = res["op"]
        dissip: list[dict[str, Any]] = []
        for d in op["devices"]:
            t = d["type"]
            if t in ("电压源", "电流源"):
                continue
            p = d.get("power_w")
            if p is None:
                if "vce" in d and "ic" in d:
                    p = abs(float(d["vce"]) * float(d["ic"]))
                elif "vds" in d and "id" in d:
                    p = abs(float(d["vds"]) * float(d["id"]))
                elif "voltage" in d and "current" in d and "源" not in t and "电压源" not in t and "电流源" not in t:
                    p = abs(float(d["voltage"]) * float(d["current"]))
            if p is not None:
                dissip.append({"name": d["name"], "type": t, "power_w": round(abs(float(p)), 8),
                               "voltage": d.get("voltage", d.get("vce", d.get("vds"))),
                               "current": d.get("current", d.get("ic", d.get("id")))})
        source_out = 0.0
        source_absorbed = 0.0
        for d in op["devices"]:
            if "power_w" in d and d["type"] in ("电压源", "电流源"):
                pw = float(d["power_w"])
                # In this MNA sign convention, sources delivering power have negative vv*i
                if pw < 0:
                    source_out += -pw
                else:
                    source_absorbed += pw
        total_diss = sum(d["power_w"] for d in dissip)
        p_load = next((d["power_w"] for d in dissip if d["name"].lower() == str(load_ref).lower()), None)
        efficiency = (100.0 * p_load / source_out) if (p_load is not None and source_out > 1e-12) else None
        diss_top = sorted(dissip, key=lambda x: -x["power_w"])
        return {
            "ok": True, "analysis": "power",
            "source_output_w": round(source_out, 8), "source_absorbed_w": round(source_absorbed, 8),
            "total_dissipation_w": round(total_diss, 8),
            "balance_error_w": round(source_out + source_absorbed - total_diss, 8),
            "load_ref": load_ref or None, "load_power_w": p_load,
            "efficiency_pct": round(efficiency, 3) if efficiency is not None else None,
            "devices": diss_top, "node_voltages": op["nodes"],
            "summary": (f"功耗分析：电源输出 {source_out:.4g}W，器件耗散 {total_diss:.4g}W"
                        + (f"，负载 {load_ref} 功率 {p_load:.4g}W（效率 {efficiency:.2f}%）" if efficiency is not None else "")),
            "assumptions": ["按直流工作点计算静态功耗，不含开关纹波损耗与漏电之外的动态损耗"],
            "warnings": net.warnings,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# 6. Loop stability (phase & gain margin)
# ---------------------------------------------------------------------------


def loop_stability_from_ac(ac: dict[str, Any], *, node: str = "", target_db: float = 0.0) -> dict[str, Any]:
    freqs = [float(f) for f in (ac.get("freq") or [])]
    sig = ((ac.get("signals") or {}).get(node)) or {}
    db = [float(v) for v in sig.get("mag_db") or []]
    ph = [float(v) for v in sig.get("phase_deg") or []]
    if len(freqs) < 2 or len(db) != len(freqs):
        return {"ok": False, "errors": [f"交流结果中缺少节点 {node!r} 的增益曲线"]}

    crossovers: list[dict[str, Any]] = []
    for i in range(1, len(db)):
        if (db[i - 1] - target_db) * (db[i] - target_db) <= 0 and db[i] != db[i - 1]:
            frac = (target_db - db[i - 1]) / (db[i] - db[i - 1])
            lf = math.log10(freqs[i - 1]) + frac * (math.log10(freqs[i]) - math.log10(freqs[i - 1]))
            f_c = 10 ** lf
            p_c = ph[i - 1] + frac * (ph[i] - ph[i - 1])
            # For negative-feedback loop gain: PM = 180 + phase. Handle phase wrapped beyond -360 too.
            pm = 180.0 + p_c
            while pm <= -180.0:
                pm += 360.0
            while pm > 180.0:
                pm -= 360.0
            crossovers.append({"freq_hz": round(f_c, 5), "phase_deg": round(p_c, 3),
                               "phase_margin_deg": round(pm, 3)})

    gain_cross: list[dict[str, Any]] = []
    for m in range(0, 12):
        level = -180.0 - 360.0 * m
        for i in range(1, len(ph)):
            if (ph[i - 1] - level) * (ph[i] - level) <= 0 and ph[i] != ph[i - 1]:
                frac = (level - ph[i - 1]) / (ph[i] - ph[i - 1])
                lf = math.log10(freqs[i - 1]) + frac * (math.log10(freqs[i]) - math.log10(freqs[i - 1]))
                g_db = db[i - 1] + frac * (db[i] - db[i - 1])
                gain_cross.append({"freq_hz": round(10 ** lf, 5), "gain_db": round(g_db, 3),
                                   "gain_margin_db": round(-g_db, 3)})
                break

    return {
        "ok": True, "node": node, "target_db": target_db,
        "gain_crossover_hz": crossovers[0]["freq_hz"] if crossovers else None,
        "phase_margin_deg": crossovers[0]["phase_margin_deg"] if crossovers else None,
        "crossovers": crossovers[:6],
        "phase_crossover_hz": gain_cross[0]["freq_hz"] if gain_cross else None,
        "gain_margin_db": gain_cross[0]["gain_margin_db"] if gain_cross else None,
        "gain_margins": gain_cross[:6],
        "stable_hint": (crossovers[0]["phase_margin_deg"] > 0) if crossovers else None,
        "assumptions": ["PM = 180° + 环路增益在增益交越频率处的相位（负反馈惯例，节点相位须为环路传递函数相位）"],
    }


def loop_stability(netlist_text: str, *, node: str = "", fstart: float = 1.0, fstop: float = 1e8,
                   points: int = 60, kind: str = "dec", target_db: float = 0.0, options: dict[str, Any] | None = None) -> dict[str, Any]:
    run = sim.simulate(netlist_text, "ac", {"fstart": fstart, "fstop": fstop, "points": points, "sweep": kind, **(options or {})})
    if not run.get("ok"):
        return {"ok": False, "errors": run.get("errors") or ["交流分析失败"]}
    ac = run["ac"]
    target = _pick_node_from_names(ac["signal_names"], node)
    out = loop_stability_from_ac(ac, node=target, target_db=target_db)
    if out.get("ok"):
        pm = out.get("phase_margin_deg")
        gm = out.get("gain_margin_db")
        out["summary"] = (f"环路稳定性（{target}）：交越频率 {sim._fmt_eng(out['gain_crossover_hz'], 'Hz') if out['gain_crossover_hz'] else '未找到'}，"
                          f"相位裕度 {pm if pm is not None else 'N/A'}°，增益裕度 {gm if gm is not None else 'N/A'} dB")
        out["freq"] = ac["freq"]
        out["mag_db"] = ac["signals"][target]["mag_db"]
        out["phase_deg"] = ac["signals"][target]["phase_deg"]
    return out


def _pick_node_from_names(names: list[str], wanted: str) -> str:
    w = str(wanted or "").strip()
    if w:
        return w
    for n in names:
        if not n.startswith("I("):
            return n
    return names[0] if names else ""


# ---------------------------------------------------------------------------
# 7. Eye diagram
# ---------------------------------------------------------------------------


def eye_diagram(
    netlist_text: str | None = None,
    *,
    tran: dict[str, Any] | None = None,
    node: str = "",
    bitrate: float = 1e6,
    threshold_v: float | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fold a transient waveform into 2-UI eye windows and measure eye height/width."""
    started = time.perf_counter()
    if tran is None:
        if not netlist_text:
            return {"ok": False, "errors": ["眼图分析需要网表或瞬态结果"]}
        opts = {"max_record": 3000, **(options or {})}
        run = sim.simulate(netlist_text, "tran", opts)
        if not run.get("ok"):
            return {"ok": False, "errors": run.get("errors") or ["瞬态仿真失败"]}
        tran = run["tran"]
    sigs = tran.get("signals") or {}
    target = node if node in sigs else next((n for n in sigs if not str(n).startswith("I(")), "")
    if not target:
        return {"ok": False, "errors": [f"瞬态结果中找不到节点 {node!r}"]}
    t = np.asarray(tran.get("t") or [], dtype=float)
    y = np.asarray(sigs[target], dtype=float)
    if len(t) < 32 or bitrate <= 0:
        return {"ok": False, "errors": ["瞬态数据点不足或比特率无效（需要至少几十个采样点）"]}
    ui = 1.0 / float(bitrate)
    span = float(t[-1] - t[0])
    if span < 2.0 * ui:
        return {"ok": False, "errors": [f"仿真时长 {span:.3g}s 短于 2 个比特周期 ({2*ui:.3g}s)，请增大 tstop 或降低 bitrate"]}
    dt = ui / 64.0
    tg = np.arange(float(t[0]), float(t[-1]), dt)
    if len(tg) < 200:
        return {"ok": False, "errors": ["眼图重采样点过少"]}
    yg = np.interp(tg, t, y)
    # Discard the first half-UI to avoid startup transient bias, fold into 2-UI windows
    win_len = int(round(2.0 * ui / dt))
    n_win = (len(tg) - 1) // win_len
    n_win = min(n_win, 120)
    traces: list[list[float]] = []
    for k in range(n_win):
        seg = yg[1 + k * win_len: 1 + (k + 1) * win_len]
        if len(seg) == win_len:
            traces.append([round(float(v), 6) for v in seg])

    all_vals = np.concatenate([np.asarray(tr, dtype=float) for tr in traces]) if traces else yg
    lo, hi = float(np.percentile(all_vals, 2)), float(np.percentile(all_vals, 98))
    span_v = max(hi - lo, 1e-9)
    th = float(threshold_v) if threshold_v is not None else (lo + hi) / 2.0

    # Eye center is at 1.0 UI in 2-UI folding (after a crossing near 0 and near 2 UI);
    # measure distribution across a central slice (0.9~1.1 UI) and look for low/high clusters.
    center_slice = [v for tr in traces for v in tr[int(0.9 * win_len):int(1.1 * win_len) + 1]]
    if not center_slice:
        center_slice = list(map(float, all_vals))
    cs = np.asarray(center_slice, dtype=float)
    highs = cs[cs >= th]
    lows = cs[cs < th]
    h_mean = float(np.mean(highs)) if len(highs) else hi
    l_mean = float(np.mean(lows)) if len(lows) else lo
    h_std = float(np.std(highs)) if len(highs) > 1 else 0.0
    l_std = float(np.std(lows)) if len(lows) > 1 else 0.0
    eye_height = max(0.0, (h_mean - l_mean) - 2.0 * (h_std + l_std))

    # Crossing times within the window (positions where trace crosses threshold)
    cross_pos: list[float] = []
    for tr in traces[:120]:
        for j in range(1, len(tr)):
            if (tr[j - 1] - th) * (tr[j] - th) <= 0 and tr[j] != tr[j - 1]:
                frac = (th - tr[j - 1]) / (tr[j] - tr[j - 1])
                cross_pos.append((j - 1 + frac) / (win_len - 1) * 2.0)
    early_cross = [c for c in cross_pos if c < 1.0]
    late_cross = [c for c in cross_pos if c >= 1.0]
    jitter_ui = 0.0
    eye_width_ui = 2.0
    if early_cross and late_cross:
        early_p = float(np.percentile(early_cross, 75))
        late_p = float(np.percentile(late_cross, 25))
        eye_width_ui = max(0.0, min(1.0, late_p - early_p))
        cross_arr = np.asarray(early_cross + late_cross, dtype=float)
        jitter_ui = float(np.std(cross_arr) / 1.0)

    # 2D density heatmap (phase bins x voltage bins) for UI rendering
    pbins, vbins = 80, 40
    all_flat = np.concatenate([np.asarray(tr, dtype=float) for tr in traces]) if traces else np.zeros(1)
    ph_flat = np.tile(np.linspace(0.0, 2.0, win_len), len(traces)) if traces else np.zeros(1)
    hist, _p_edges, v_edges = np.histogram2d(
        ph_flat, all_flat, bins=[pbins, vbins],
        range=[[0.0, 2.0], [min(l_mean, lo) - 0.05 * span_v, max(h_mean, hi) + 0.05 * span_v]],
    )
    heat = hist.astype(int).tolist()

    return {
        "ok": True, "analysis": "eye", "node": target, "bitrate_baud": float(bitrate), "ui_s": ui,
        "threshold_v": round(th, 6),
        "eye_height_v": round(eye_height, 6), "eye_width_ui": round(eye_width_ui, 4),
        "eye_width_ps": round(eye_width_ui * ui * 1e12, 3), "jitter_std_ui": round(jitter_ui, 4),
        "level_high_mean_v": round(h_mean, 6), "level_low_mean_v": round(l_mean, 6),
        "min_v": round(float(np.min(all_vals)), 6), "max_v": round(float(np.max(all_vals)), 6),
        "traces": traces[:40], "trace_points": win_len, "windows": len(traces),
        "phase_bins": pbins, "voltage_edges": [round(float(v), 6) for v in v_edges],
        "heatmap": heat,
        "summary": f"眼图（{target} @ {float(bitrate)/1e6:.4g} Mbit/s）：眼高 {eye_height*1e3:.3g} mV，眼宽 {eye_width_ui:.3f} UI，共 {len(traces)} 个窗口",
        "assumptions": ["按 2 UI 窗口折叠波形，阈值默认取高低电平 2%~98% 分位中点；眼高扣除中心 0.9~1.1 UI 切片 ±2σ 离散度"],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


# ---------------------------------------------------------------------------
# 8. Group delay
# ---------------------------------------------------------------------------


def group_delay(netlist_text: str | None = None, *, ac: dict[str, Any] | None = None, node: str = "",
                fstart: float = 1.0, fstop: float = 1e6, points: int = 50, kind: str = "dec") -> dict[str, Any]:
    """Group delay τg(f) = -dφ/dω computed from unwrapped AC phase."""
    if ac is None:
        if not netlist_text:
            return {"ok": False, "errors": ["群时延分析需要网表或交流结果"]}
        run = sim.simulate(netlist_text, "ac", {"fstart": fstart, "fstop": fstop, "points": points, "sweep": kind})
        if not run.get("ok"):
            return {"ok": False, "errors": run.get("errors") or ["交流分析失败"]}
        ac = run["ac"]
    freqs = np.asarray(ac.get("freq") or [], dtype=float)
    names = list(ac.get("signal_names") or [])
    target = node if node in (ac.get("signals") or {}) else _pick_node_from_names(names, "")
    sig = (ac.get("signals") or {}).get(target) or {}
    ph = np.asarray(sig.get("phase_deg") or [], dtype=float)
    if len(freqs) < 3 or len(ph) != len(freqs):
        return {"ok": False, "errors": [f"节点 {target!r} 交流相位数据不足"]}
    omega = 2.0 * np.pi * freqs
    ph_rad = np.deg2rad(ph)
    gd = -np.gradient(ph_rad, omega)
    gd_vals = [sim._sig(float(v), 6) for v in gd]
    return {
        "ok": True, "analysis": "group_delay", "node": target,
        "freq": [sim._sig(float(f), 7) for f in freqs],
        "group_delay_s": gd_vals,
        "group_delay_ms": [round(v * 1e3, 6) for v in gd_vals],
        "min_s": sim._sig(float(np.min(gd)), 6), "max_s": sim._sig(float(np.max(gd)), 6),
        "mean_s": sim._sig(float(np.mean(gd)), 6),
        "summary": f"群时延（{target}）：均值 {float(np.mean(gd)) * 1e6:.4g} µs，范围 {float(np.min(gd)) * 1e6:.4g}~{float(np.max(gd)) * 1e6:.4g} µs",
    }


# ---------------------------------------------------------------------------
# 9. Port impedance Z(f)
# ---------------------------------------------------------------------------


def impedance_analysis(
    netlist_text: str,
    *,
    node_p: str = "",
    node_n: str = "0",
    fstart: float = 1.0,
    fstop: float = 1e6,
    points: int = 60,
    kind: str = "dec",
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Measure port impedance Z(f) by injecting a 1 A AC test current source."""
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    try:
        np_node = _pick_node(net, node_p)
        nn_node = str(node_n or "0").strip() or "0"
        if nn_node.lower() in ("gnd", "ground"):
            nn_node = "0"
        test_name = "IZTEST"
        idx = 2
        existing = {e.name.upper() for e in net.elements}
        while test_name.upper() in existing:
            test_name = f"IZTEST{idx}"
            idx += 1
        aug = f"{netlist_text.rstrip()}\n{test_name} {np_node} {nn_node} DC 0 AC 1\n"
        run = sim.simulate(aug, "ac", {"fstart": fstart, "fstop": fstop, "points": points, "sweep": kind, **(options or {})})
        if not run.get("ok"):
            return {"ok": False, "errors": run.get("errors") or ["阻抗分析交流求解失败"]}
        ac = run["ac"]
        freqs = np.asarray(ac["freq"], dtype=float)

        def complex_series(name: str) -> np.ndarray:
            s = (ac["signals"] or {}).get(name)
            if s is None:
                return np.zeros_like(freqs, dtype=complex)
            mag = 10.0 ** (np.asarray(s["mag_db"], dtype=float) / 20.0)
            ph = np.deg2rad(np.asarray(s["phase_deg"], dtype=float))
            return mag * np.exp(1j * ph)

        zc = complex_series(np_node) - complex_series(nn_node)
        zmag = np.abs(zc)
        zph = np.degrees(np.angle(zc))
        imin = int(np.argmin(zmag))
        imax = int(np.argmax(zmag))
        return {
            "ok": True, "analysis": "impedance", "node_p": np_node, "node_n": nn_node,
            "freq": [sim._sig(float(f), 7) for f in freqs],
            "z_mag_ohm": [sim._sig(float(v), 7) for v in zmag],
            "z_real_ohm": [sim._sig(float(v), 7) for v in zc.real],
            "z_imag_ohm": [sim._sig(float(v), 7) for v in zc.imag],
            "z_phase_deg": [sim._sig(float(v), 5) for v in zph],
            "min_mag_ohm": sim._sig(float(zmag[imin]), 6), "min_mag_freq_hz": sim._sig(float(freqs[imin]), 6),
            "max_mag_ohm": sim._sig(float(zmag[imax]), 6), "max_mag_freq_hz": sim._sig(float(freqs[imax]), 6),
            "dc_ohm": sim._sig(float(zmag[0]), 6),
            "summary": f"阻抗分析（{np_node} ↔ {nn_node}）：最小 |Z| {float(zmag[imin]):.4g}Ω @ {float(freqs[imin]):.4g}Hz，最大 |Z| {float(zmag[imax]):.4g}Ω @ {float(freqs[imax]):.4g}Hz",
            "assumptions": ["在端口并联注入 1A 小信号交流电流源，由端口复电压直接得 Z(f) = V/I"],
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# 10. Worst-case corner analysis
# ---------------------------------------------------------------------------


def corner_analysis(
    netlist_text: str,
    *,
    watch: str = "",
    analysis: str = "op",
    tolerance: float = 0.1,
    include_all: bool = True,
    full_factorial: bool = False,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate circuit extremes under ±tolerance on R/C/L values.

    Generates one-at-a-time min/max corners plus all-min / all-max corners and
    reports the full envelope for the observed quantity.
    """
    started = time.perf_counter()
    net = sim.parse_netlist(netlist_text)
    if net.errors:
        return {"ok": False, "errors": net.errors}
    try:
        tol = abs(float(tolerance))
        kind = str(analysis or "op").lower()
        if kind not in ("op", "tran", "ac", "dc"):
            raise sim.SimError("极限角分析支持 analysis = op/tran/ac/dc")
        opts = dict(options or {})
        if kind == "tran":
            opts.setdefault("max_record", 150)
        target = str(watch or "").strip() or _pick_node(net, "")
        if kind == "ac":
            target = target if target in [n for e in net.elements for n in e.nodes] else _pick_node(net, "")

        passive = [el for el in net.elements if el.kind in ("r", "c", "l")]
        base_lines = dict(net.source_lines)
        line_of = {el.name: el.line for el in passive}

        def run_scaled(factors: dict[str, float]) -> float | None:
            lines = dict(base_lines)
            for pname, fac in factors.items():
                ln = line_of[pname]
                el = next(e for e in passive if e.name == pname)
                tok = lines[ln].split()
                tok[3] = f"{el.value * fac:.9g}"
                lines[ln] = " ".join(tok)
            txt = "\n".join(lines[k] for k in sorted(lines))
            res = sim.simulate(txt, kind, opts)
            if not res.get("ok"):
                return None
            val = sim._mc_observe(res, kind, target)
            return float(val) if val is not None else None

        nominal = run_scaled({})
        if nominal is None:
            raise sim.SimError(f"标称参数求解失败（节点 {target!r} 或分析类型无效）")
        corners: list[dict[str, Any]] = [{"name": "nominal", "factors": "all 0%", "value": sim._sig(nominal, 7)}]
        for el in passive:
            for sign, tag in ((-1.0, "min"), (1.0, "max")):
                val = run_scaled({el.name: 1.0 + sign * tol})
                if val is not None:
                    corners.append({"name": f"{el.name}_{tag}", "factors": f"{el.name} {sign * tol * 100:+.1f}%", "value": sim._sig(val, 7)})
        if include_all:
            for sign, tag in ((-1.0, "all_min"), (1.0, "all_max")):
                val = run_scaled({el.name: 1.0 + sign * tol for el in passive})
                if val is not None:
                    corners.append({"name": tag, "factors": f"全部 {sign * tol * 100:+.1f}%", "value": sim._sig(val, 7)})
        if full_factorial and len(passive) <= 8:
            import itertools
            for signs in itertools.product((-1.0, 1.0), repeat=len(passive)):
                vals_map = {el.name: 1.0 + s * tol for el, s in zip(passive, signs)}
                val = run_scaled(vals_map)
                if val is not None:
                    tag = " ".join(f"{el.name}{'-' if s < 0 else '+'}" for el, s in zip(passive, signs))
                    corners.append({"name": f"combo_{len(corners)}", "factors": tag, "value": sim._sig(val, 7)})
        vals = [c["value"] for c in corners]
        vmin, vmax = min(vals), max(vals)
        worst_lo = next(c for c in corners if c["value"] == vmin)
        worst_hi = next(c for c in corners if c["value"] == vmax)
        return {
            "ok": True, "analysis": "corner", "measure_kind": kind, "watch": target, "tolerance": tol,
            "nominal": sim._sig(nominal, 7), "min": vmin, "max": vmax,
            "spread_pct": round((vmax - vmin) / max(abs(nominal), 1e-15) * 100.0, 3),
            "min_case": worst_lo["name"], "max_case": worst_hi["name"],
            "corners": corners,
            "summary": f"极限角分析（±{tol * 100:g}% 容差，观测 {target}）：标称 {nominal:.5g}，范围 {vmin:.5g} ~ {vmax:.5g}",
            "warnings": net.warnings,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "errors": [str(exc) if isinstance(exc, sim.SimError) else f"{type(exc).__name__}: {exc}"]}


# ---------------------------------------------------------------------------
# Unified dispatcher for API & tools
# ---------------------------------------------------------------------------


def analyze(netlist_text: str, analysis: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    a = str(analysis or "auto").lower()
    if a not in EXTRA_ANALYSES:
        return sim.simulate(netlist_text, None if a == "auto" else a, options)
    opts = dict(options or {})
    if a == "noise":
        return noise_analysis(netlist_text, out=str(opts.get("out") or opts.get("node") or ""),
                              src=str(opts.get("src") or opts.get("source") or ""),
                              fstart=float(opts.get("fstart") or 10.0), fstop=float(opts.get("fstop") or 1e6),
                              kind=str(opts.get("sweep") or opts.get("kind") or "dec"), n=int(opts.get("points") or 20),
                              temp_c=opts.get("temp_c"), options=opts)
    if a == "tf":
        return transfer_function(netlist_text, output=str(opts.get("output") or opts.get("node") or ""),
                                 input_src=str(opts.get("input_src") or opts.get("source") or ""), options=opts)
    if a == "temp":
        return temp_sweep(netlist_text, tstart=float(opts.get("tstart") if opts.get("tstart") is not None else opts.get("start", -40.0)),
                          tstop=float(opts.get("tstop") if opts.get("tstop") is not None else opts.get("stop", 125.0)),
                          points=int(opts.get("points") or 34), node=str(opts.get("node") or ""), options=opts)
    if a == "sens":
        return sensitivity_analysis(netlist_text, node=str(opts.get("node") or ""), rel_step=float(opts.get("rel_step") or 0.005), options=opts)
    if a == "power":
        return power_analysis(netlist_text, load_ref=str(opts.get("load_ref") or opts.get("load") or ""), options=opts)
    if a == "stability":
        return loop_stability(netlist_text, node=str(opts.get("node") or ""), fstart=float(opts.get("fstart") or 1.0),
                              fstop=float(opts.get("fstop") or 1e8), points=int(opts.get("points") or 60),
                              kind=str(opts.get("sweep") or "dec"), target_db=float(opts.get("target_db") or 0.0), options=opts)
    if a == "eye":
        return eye_diagram(netlist_text, node=str(opts.get("node") or ""),
                           bitrate=float(opts.get("bitrate") or 1e6), threshold_v=opts.get("threshold_v"), options=opts)
    if a == "group_delay":
        return group_delay(netlist_text, node=str(opts.get("node") or ""), fstart=float(opts.get("fstart") or 1.0),
                           fstop=float(opts.get("fstop") or 1e6), points=int(opts.get("points") or 50),
                           kind=str(opts.get("sweep") or "dec"))
    if a == "impedance":
        return impedance_analysis(netlist_text, node_p=str(opts.get("node_p") or opts.get("node") or ""),
                                  node_n=str(opts.get("node_n") or "0"), fstart=float(opts.get("fstart") or 1.0),
                                  fstop=float(opts.get("fstop") or 1e6), points=int(opts.get("points") or 60),
                                  kind=str(opts.get("sweep") or "dec"), options=opts)
    if a == "corner":
        return corner_analysis(netlist_text, watch=str(opts.get("watch") or opts.get("node") or ""),
                               analysis=str(opts.get("corner_analysis") or opts.get("type") or "op"),
                               tolerance=float(opts.get("tolerance") if opts.get("tolerance") is not None else 0.1),
                               include_all=bool(opts.get("include_all", True)),
                               full_factorial=bool(opts.get("full_factorial", False)), options=opts)
    return sim.simulate(netlist_text, analysis, options)


# ---------------------------------------------------------------------------
# Ready-to-run extra presets (all verified by tests)
# ---------------------------------------------------------------------------

SIM_EXTRA_PRESETS: list[dict[str, Any]] = [
    {
        "id": "xfmr_coupled", "title": "变压器互感耦合（K 互感）", "analysis": "ac",
        "category": "新器件模型", "desc": "10mH / 40mH 互感线圈 k=0.99，观察副边交流变比与频率响应",
        "netlist": "变压器互感耦合\nV1 p 0 AC 1 SIN(0 1 1k)\nL1 p 0 10m\nL2 s 0 40m\nK1 L1 L2 0.99\nRload s 0 1k\n.ac dec 30 100 100k",
        "options": {},
    },
    {
        "id": "buck_switch", "title": "压控开关 Buck 开关电源", "analysis": "tran",
        "category": "电力电子", "desc": "S 压控开关 20kHz PWM 斩波 12V → 约 5V LC 滤波（观察电感电流与输出纹波）",
        "netlist": "PWM Buck 开关电源\nV1 vin 0 12\nVpulse nc 0 PULSE(0 5 0 1u 1u 24u 50u)\nS1 vin sw nc 0 SW(2.5 0.1 0.3 1e6)\nD1 0 sw SCHOTTKY\nL1 sw out 100u\nRload out 0 5\nResr out esr 0.05\nC1 esr 0 100u\n.tran 2u 4m",
        "options": {"tstop": 0.004, "tstep": 0.000002, "max_points": 1500},
    },
    {
        "id": "b_square_amp", "title": "行为源非线性放大/限幅", "analysis": "tran",
        "category": "新器件模型", "desc": "B 行为电压源按输入平方律压缩并用 min/max 限幅 ±6V",
        "netlist": "行为源非线性电路\nV1 in 0 SIN(0 2 2k)\nB1 out 0 V=max(-6, min(6, 2*V(in)))\nRload out 0 1k\n.tran 5u 2.5m",
        "options": {"tstop": 0.0025, "tstep": 0.000005},
    },
    {
        "id": "opamp_noise", "title": "运放放大器噪声分析", "analysis": "noise",
        "category": "高级分析", "desc": "增益 11 倍同相放大器的输出噪声谱密度与 10Hz~1MHz 积分噪声",
        "netlist": "运放噪声分析\nV1 in 0 DC 0 AC 1\nX1 out in fb OPAMP\nR1 out fb 10k\nR2 fb 0 1k\nRsrc in src_in 1k\nCdummy src_in 0 1p",
        "options": {"out": "out", "src": "V1", "fstart": 10, "fstop": 1e6, "points": 25},
    },
    {
        "id": "opamp_tf", "title": "同相运放传递函数与输出阻抗", "analysis": "tf",
        "category": "高级分析", "desc": "非理想运放闭环增益（约 10 倍）、输入电阻与闭环输出电阻",
        "netlist": "同相放大传递函数\nV1 in 0 DC 0 AC 1\nX1 out in fb OPAMP\nR1 out fb 9k\nR2 fb 0 1k",
        "options": {"output": "out", "input_src": "V1"},
    },
    {
        "id": "divider_sens", "title": "精密分压器灵敏度分析", "analysis": "sens",
        "category": "高级分析", "desc": "比较各分压电阻与电源参数对输出电压的敏感度",
        "netlist": "电阻分压灵敏度\nV1 in 0 10\nR1 in out 9.98k\nR2 out 0 10k\nR3 in mid 20k\nR4 mid 0 10k",
        "options": {"node": "out"},
    },
    {
        "id": "divider_corner", "title": "分压电阻极限角（最坏情况）", "analysis": "corner",
        "category": "高级分析", "desc": "±5% 容差下单参数与全参数极端组合对 3.3V 基准分压的影响",
        "netlist": "分压极限角\nV1 ref 0 3.3\nR1 ref out 10k\nR2 out 0 20k",
        "options": {"watch": "out", "tolerance": 0.05, "analysis": "op"},
    },
    {
        "id": "tc_temp_sweep", "title": "温敏电阻分压温度扫描", "analysis": "temp",
        "category": "高级分析", "desc": "NTC/正温度系数电阻（TC=0.0045/°C）分压点随 -40~125°C 的变化",
        "netlist": "温度扫描分压\nV1 vcc 0 3.3\nRt vcc out 10k TC=0.0045\nR2 out 0 10k",
        "options": {"tstart": -40, "tstop": 125, "points": 34, "node": "out"},
    },
    {
        "id": "serdes_eye", "title": "高速串行链路眼图", "analysis": "eye",
        "category": "信号完整性", "desc": "5 Mbps 脉冲经有损 RC 互连后的眼图、眼高与眼宽",
        "netlist": "有损互连眼图\nV1 tx 0 PWL(0 0 1u 0 1.05u 3.3 2u 3.3 2.05u 0 3u 0 3.05u 3.3 5u 3.3 5.05u 0 6u 0 6.05u 3.3 7u 3.3 7.05u 0 8u 0 8.05u 3.3 9u 3.3 9.05u 0 10u 0)\nRs tx line 22\nCw line 0 150p\nRt line 0 50\n.tran 0.01u 200u",
        "options": {"node": "line", "bitrate": 1e6, "tstop": 0.0002, "tstep": 1e-8},
    },
    {
        "id": "rc_group_delay", "title": "二阶 RC 网络群时延", "analysis": "group_delay",
        "category": "高级分析", "desc": "两级 RC 滤波器相位斜率对应的群时延曲线",
        "netlist": "二阶 RC 群时延\nV1 in 0 AC 1\nR1 in a 1k\nC1 a 0 10n\nR2 a out 1k\nC2 out 0 10n",
        "options": {"node": "out", "fstart": 100, "fstop": 100000, "points": 60},
    },
    {
        "id": "tank_z", "title": "LC 并联谐振阻抗曲线", "analysis": "impedance",
        "category": "高级分析", "desc": "100µH 电感与 1nF 电容并联谐振（谐振点约 503kHz，阻抗峰值明显）",
        "netlist": "LC 并联谐振阻抗\nL1 top 0 100u\nC1 top 0 1n\nR1 top 0 100k\nRport top 0 10meg",
        "options": {"node_p": "top", "fstart": 50000, "fstop": 5000000, "points": 80},
    },
    {
        "id": "power_load", "title": "稳压电源静态功耗分析", "analysis": "power",
        "category": "高级分析", "desc": "电源输出功率与各负载/限流电阻耗散的功率平衡校验",
        "netlist": "多负载功耗分析\nV1 vcc 0 5\nR1 vcc led_a 330\nD1 led_a 0 LED\nR2 vcc p2 1k\nR3 p2 0 470\nC1 p2 0 10u",
        "options": {"load_ref": "R2"},
    },
    {
        "id": "loop_3pole_pm", "title": "三极点反馈环路相位裕度", "analysis": "stability",
        "category": "高级分析", "desc": "三个 10kHz RC 极点（隔离缓冲）+ 环路增益 2.828，理论 0dB 交越相位 -135°（PM≈45°）",
        "netlist": "三极点环路增益\nV1 in 0 AC 1\nR1 in n1 1k\nC1 n1 0 15.9n\nE1 b1 0 n1 0 1\nR2 b1 n2 1k\nC2 n2 0 15.9n\nE2 b2 0 n2 0 1\nR3 b2 n3 1k\nC3 n3 0 15.9n\nE3 loop_out 0 n3 0 2.828\n.ac dec 40 100 10meg",
        "options": {"node": "loop_out", "fstart": 100, "fstop": 10000000, "points": 40},
    },
]
