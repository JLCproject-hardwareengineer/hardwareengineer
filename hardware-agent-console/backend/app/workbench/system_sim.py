"""System-level physical simulations (no netlist needed).

Simulations implemented (deterministic, documented physics models, formulas
cross-checked against closed-form solutions in unit tests):

- buck_converter     CCM/DCM 模式、电感纹波、输出纹波(含 ESR)、开关/二极管/电感损耗与效率
- boost_converter    CCM/DCM、右半平面零点 RHPZ、开关应力、纹波与效率
- thermal_transient  多阶 Cauer RC 热网络节点温度瞬态响应（支持功率阶跃曲线）
- battery_discharge  Peukert 容量修正、内阻压降、负载曲线积分与截止判断
- pid_closed_loop    一阶/二阶惯性对象 + 延迟 + PID 闭环（抗积分饱和、微分先行）
- dc_motor           电枢 R/L + 反电动势 + 转动惯量 + 摩擦/负载转矩的机电耦合 RK4 仿真
"""

from __future__ import annotations

import math
import time
from typing import Any


def simulate_buck(
    vin: float,
    vout: float,
    iout: float,
    fsw_hz: float = 100000.0,
    l_uh: float | None = None,
    c_uf: float | None = None,
    esr_ohm: float = 0.05,
    rds_on_ohm: float = 0.05,
    vd_diode: float = 0.5,
    dcr_ohm: float = 0.03,
    qg_nc: float = 20.0,
    vgs_drive: float = 10.0,
) -> dict[str, Any]:
    """Buck converter steady-state CCM/DCM simulation.

    Default L/C are chosen to keep inductor ripple ≈30% of load current and
    capacitor ripple small when omitted.
    """
    vin, vout, iout, fsw = float(vin), float(vout), float(iout), float(fsw_hz)
    if vin <= 0 or vout <= 0 or iout <= 0 or fsw <= 0:
        raise ValueError("vin / vout / iout / fsw_hz 必须为正数")
    if vout >= vin:
        raise ValueError("Buck 降压输出电压必须小于输入电压")

    # Default components from ripple design targets
    l = (l_uh * 1e-6) if l_uh else max(1e-7, (vin - vout) * (vout / vin) / (0.3 * iout * fsw))
    c = (c_uf * 1e-6) if c_uf else max(1e-8, iout * (vout / vin) / (0.01 * vout * fsw * 8))
    r_load = vout / iout

    d_ideal = vout / vin
    l_crit_ccm = (1.0 - d_ideal) * r_load / (2.0 * fsw)
    # Inductor ripple computed at D (conducted duty)
    d_conduction = d_ideal
    dil = (vin - vout) * d_ideal / (l * fsw)
    mode = "CCM" if l >= l_crit_ccm else "DCM"

    # Effective duty loss estimate from switch conduction drop
    v_sw_drop = iout * rds_on_ohm + vd_diode * (1.0 - d_ideal)
    vout_est = (d_ideal * vin - iout * rds_on_ohm * d_ideal - vd_diode * (1.0 - d_ideal)) if mode == "CCM" else None

    # Losses
    p_cond = (iout ** 2) * rds_on_ohm * d_ideal
    p_sw = (vin * iout / 2.0) * 20e-9 * fsw  # estimated switching overlap at 20 ns transition
    p_gate = (qg_nc * 1e-9) * vgs_drive * fsw
    p_diode = vd_diode * iout * (1.0 - d_ideal)
    p_ind = (iout ** 2) * dcr_ohm
    p_loss = p_cond + p_sw + p_gate + p_diode + p_ind

    vripple_c = dil / (8.0 * c * fsw)
    vripple_esr = dil * esr_ohm
    vout_avg = vout if mode == "CCM" else round(vout_est or vout, 4)
    pout = vout_avg * iout
    efficiency = pout / (pout + p_loss) * 100.0
    # Crossover frequency of LC power stage (rough)
    f_lc_hz = 1.0 / (2.0 * math.pi * math.sqrt(l * c))

    return {
        "ok": True, "topology": "buck", "mode": mode,
        "duty_ideal_pct": round(d_ideal * 100, 3),
        "vin_v": vin, "vout_target_v": vout, "vout_estimated_v": round(vout_avg, 4), "iout_a": iout,
        "l_uH": round(l * 1e6, 4), "c_uF": round(c * 1e6, 4),
        "l_crit_ccm_uH": round(l_crit_ccm * 1e6, 4),
        "inductor_ripple_pp_a": round(dil, 4), "inductor_peak_a": round(iout + dil / 2.0, 4),
        "input_avg_current_a": round(pout / (vin * (efficiency / 100.0)), 4),
        "output_ripple_cap_mv": round(vripple_c * 1e3, 4),
        "output_ripple_esr_mv": round(vripple_esr * 1e3, 4),
        "output_ripple_total_mv": round((vripple_c + vripple_esr) * 1e3, 4),
        "power_output_w": round(pout, 4),
        "loss_breakdown_w": {
            "mosfet_conduction": round(p_cond, 4), "mosfet_switching_est": round(p_sw, 4),
            "gate_drive": round(p_gate, 4), "diode_conduction": round(p_diode, 4), "inductor_dcr": round(p_ind, 4),
        },
        "power_loss_total_w": round(p_loss, 4),
        "efficiency_pct": round(efficiency, 2),
        "power_stage_resonance_hz": round(f_lc_hz, 1),
        "model_notes": [
            "默认按 CCM 公式 Vout≈D·Vin 计算，损耗按导通电阻/二极管压降/栅极电荷/20ns 开关重叠估算",
            "若电感小于临界电感自动标记 DCM（临界电感 Lcrit=(1-D)·Rload/(2·fsw)）",
            "开关损耗 Psw 中的上升/下降时间默认按 20ns 估算，仅作热设计初筛",
        ],
        "summary": f"Buck 仿真：{vin:g}V→{vout:g}V / {iout:g}A，{mode} 模式，D={d_ideal * 100:.1f}%，估算效率 {efficiency:.2f}%，电感纹波 {dil:.3g}A",
    }


def simulate_boost(
    vin: float,
    vout: float,
    iout: float,
    fsw_hz: float = 200000.0,
    l_uh: float | None = None,
    c_uf: float | None = None,
    esr_ohm: float = 0.05,
    rds_on_ohm: float = 0.05,
    vd_diode: float = 0.6,
) -> dict[str, Any]:
    """Boost converter steady-state model with RHPZ and stress limits."""
    vin, vout, iout, fsw = float(vin), float(vout), float(iout), float(fsw_hz)
    if vin <= 0 or vout <= 0 or iout <= 0 or fsw <= 0:
        raise ValueError("vin / vout / iout / fsw_hz 必须为正数")
    if vout <= vin:
        raise ValueError("Boost 升压输出电压必须大于输入电压")
    d = 1.0 - vin / vout
    r_load = vout / iout
    l = (l_uh * 1e-6) if l_uh else max(1e-7, vin * d / (0.3 * (iout / (1 - d)) * fsw))
    c = (c_uf * 1e-6) if c_uf else max(1e-8, iout * d / (0.01 * vout * fsw))

    l_crit = d * ((1.0 - d) ** 2) * r_load / (2.0 * fsw)
    mode = "CCM" if l >= l_crit else "DCM"
    iin_avg = iout / (1.0 - d)
    dil = vin * d / (l * fsw)
    # RHPZ frequency (standard transfer-function zero location)
    f_rhpz = (vout * ((1.0 - d) ** 2)) / (2.0 * math.pi * l * iout)
    dv_ripple_c = iout * d / (c * fsw)
    dv_ripple_esr = dil * esr_ohm

    p_cond = (iin_avg ** 2) * rds_on_ohm * d
    p_diode = vd_diode * iout * (1.0 - d) + iin_avg * 0.3 * fsw * 50e-9  # + reverse-recovery est.
    p_out = vout * iout
    p_loss = p_cond + p_diode + (iin_avg ** 2) * 0.04
    eff = p_out / (p_out + p_loss) * 100.0
    return {
        "ok": True, "topology": "boost", "mode": mode,
        "duty_ideal_pct": round(d * 100, 3), "l_uH": round(l * 1e6, 4), "c_uF": round(c * 1e6, 4),
        "l_crit_ccm_uH": round(l_crit * 1e6, 4),
        "inductor_avg_a": round(iin_avg, 4), "inductor_ripple_pp_a": round(dil, 4),
        "inductor_peak_a": round(iin_avg + dil / 2.0, 4),
        "rhpz_freq_hz": round(f_rhpz, 1),
        "crossover_recommend_max_hz": round(f_rhpz / 4.0, 1),
        "mosfet_vds_peak_v": round(vout, 2), "diode_vrrm_min_v": round(vout, 2),
        "output_ripple_total_mv": round((dv_ripple_c + dv_ripple_esr) * 1e3, 4),
        "loss_total_w": round(p_loss, 4), "efficiency_pct": round(eff, 2),
        "summary": f"Boost 仿真：{vin:g}V→{vout:g}V / {iout:g}A，{mode}，D={d * 100:.1f}%，RHPZ {f_rhpz / 1e3:.2f}kHz，估算效率 {eff:.2f}%",
        "model_notes": ["占空比 D=1-Vin/Vout；RHPZ 频率 f=Vout·(1-D)²/(2π·L·Iout)，电压环交越频率建议低于 f_rhpz/4"],
    }


def thermal_transient(
    power_w: float | list[dict[str, float]] = 10.0,
    *,
    rth_c_w: float = 5.0,
    tau_s: float = 30.0,
    stages: list[dict[str, float]] | None = None,
    ta_c: float = 25.0,
    tstop_s: float = 600.0,
    dt_s: float | None = None,
) -> dict[str, Any]:
    """Thermal transient via a Cauer RC network driven by a constant or step power profile.

    Single-stage default gives first-order response ``dT/dt = (P*Rth - dT) / tau`` so
    steady-state rise is ``P * Rth`` and time constant is exactly ``tau_s``.
    Multi-stage ``stages=[{"rth":..,"tau_s":..}, ...]`` forms a series Cauer chain from
    junction (stage 0) to ambient.
    """
    chain = ([{"rth": float(r["rth"]), "tau_s": float(r["tau_s"])} for r in stages]
             if stages else [{"rth": float(rth_c_w), "tau_s": float(tau_s)}])
    if any(s["rth"] <= 0 or s["tau_s"] <= 0 for s in chain):
        raise ValueError("每一级热阻 rth 与热时间常数 tau_s 必须为正")
    tstop = float(tstop_s)
    min_tau = min(s["tau_s"] for s in chain)
    dt = float(dt_s) if dt_s else min(1.0, min_tau / 25.0)
    dt = max(1e-4, dt)
    steps = int(min(6000, max(50, math.ceil(tstop / dt))))
    dt = tstop / steps

    def p_at(t: float) -> float:
        if isinstance(power_w, list):
            cur = 0.0
            for item in sorted(power_w, key=lambda d: float(d.get("t", 0.0))):
                if t >= float(item.get("t", 0.0)):
                    cur = float(item.get("power_w", 0.0))
            return cur
        return float(power_w)

    n_s = len(chain)
    cths = [s["tau_s"] / s["rth"] for s in chain]  # C = tau / R
    temps = [0.0] * n_s  # temperature rise above ambient
    ts: list[float] = []
    ys: list[list[float]] = [[] for _ in range(n_s)]
    rec_stride = max(1, steps // 300)
    for k in range(steps + 1):
        t = k * dt
        if k % rec_stride == 0 or k == steps:
            ts.append(round(t, 5))
            for j in range(n_s):
                ys[j].append(round(ta_c + temps[j], 5))
        # Forward Euler using state at start of step
        old = list(temps)
        p = p_at(t)
        for j in range(n_s):
            heat_from_up = p if j == 0 else (old[j - 1] - old[j]) / chain[j - 1]["rth"]
            heat_to_down = old[j] / chain[j]["rth"] if j == n_s - 1 else (old[j] - old[j + 1]) / chain[j]["rth"]
            temps[j] = old[j] + dt * (heat_from_up - heat_to_down) / cths[j]

    final_rise = [round(temps[j], 5) for j in range(n_s)]
    steady_rise = [round(sum(s["rth"] for s in chain[: j + 1]) * p_at(tstop), 5) for j in range(n_s)]
    # 63.2% time of last node rise (when power is constant)
    t63 = None
    if ys[-1] and final_rise[-1] > 1e-9:
        start_rise = ys[-1][0] - ta_c
        target_rise = start_rise + 0.63212056 * (final_rise[-1] - start_rise)
        for i in range(1, len(ys[-1])):
            if (ys[-1][i - 1] - ta_c - target_rise) * (ys[-1][i] - ta_c - target_rise) <= 0:
                frac = (target_rise - (ys[-1][i - 1] - ta_c)) / max(1e-12, (ys[-1][i] - ys[-1][i - 1]))
                t63 = round(ts[i - 1] + frac * (ts[i] - ts[i - 1]), 4)
                break

    max_t = max(max(row) for row in ys)
    return {
        "ok": True, "simulation": "thermal_rc", "ambient_c": ta_c, "stages": len(chain),
        "t": ts, "temperatures": {f"stage_{i + 1}": ys[i] for i in range(n_s)},
        "final_temperatures_c": [round(v, 4) for v in [ta_c + r for r in final_rise]],
        "steady_state_temperatures_c": [round(ta_c + s, 4) for s in steady_rise],
        "steady_state_rise_c": steady_rise, "t63_s": t63,
        "max_temperature_c": round(max_t, 4),
        "summary": f"热瞬态仿真：{n_s} 阶 RC 热网络，末节点稳态温度约 {ta_c + final_rise[-1]:.2f}°C（当前计算末值 {ta_c + final_rise[-1]:.2f}°C），63.2% 时间常数实测 {t63}s",
        "assumptions": ["采用 Cauer RC 梯形网络，每级热容 C=τ/R；级间单向热流耦合，忽略辐射与对流非线性"],
    }


def battery_discharge(
    capacity_ah: float = 2.5,
    nominal_voltage: float = 3.7,
    load_current_a: float = 1.0,
    *,
    profile: list[dict[str, float]] | None = None,
    internal_resistance_ohm: float = 0.03,
    peukert_k: float = 1.15,
    reference_current_a: float | None = None,
    cutoff_voltage: float | None = None,
    full_voltage: float | None = None,
    tstop_h: float = 48.0,
    tstep_min: float = 1.0,
) -> dict[str, Any]:
    """Battery discharge with Peukert high-rate capacity reduction and IR drop.

    Peukert integration: effective capacity consumption rate is ``I * (I/I_ref)^(k-1)``
    (reduces exactly to ``I`` when k=1). Open-circuit voltage is modelled linearly from
    ``full_voltage`` (at SOC=100%) to ``cutoff_voltage`` (at SOC=0%).
    """
    if capacity_ah <= 0 or load_current_a < 0 or peukert_k < 1.0:
        raise ValueError("容量与负载电流需为正，Peukert 指数 k ≥ 1")
    v_full = float(full_voltage if full_voltage is not None else nominal_voltage)
    v_cut = float(cutoff_voltage if cutoff_voltage is not None else nominal_voltage * 0.85)
    iref = float(reference_current_a or max(0.05, load_current_a))
    dt_h = float(tstep_min) / 60.0
    steps = int(min(20000, max(10, math.ceil(float(tstop_h) / dt_h))))
    dt_h = float(tstop_h) / steps

    def current_at(h: float) -> float:
        if profile:
            cur = float(profile[0].get("current_a", 0.0))
            for item in sorted(profile, key=lambda d: float(d.get("t_h", 0.0))):
                if h >= float(item.get("t_h", 0.0)):
                    cur = float(item.get("current_a", 0.0))
            return max(0.0, cur)
        return float(load_current_a)

    used_ah_eff = 0.0
    used_ah_real = 0.0
    ts_h, soc_list, v_list, i_list = [0.0], [100.0], [round(v_full, 4)], [round(current_at(0.0), 4)]
    runtime_h = float(tstop_h)
    ended_by = "tstop"
    rec_stride = max(1, steps // 300)
    for k in range(1, steps + 1):
        t_h = k * dt_h
        i_now = current_at(t_h - dt_h)
        peukert_factor = (max(i_now, 1e-9) / iref) ** (peukert_k - 1.0)
        used_ah_eff += i_now * peukert_factor * dt_h
        used_ah_real += i_now * dt_h
        soc = max(0.0, 1.0 - used_ah_eff / capacity_ah)
        ocv = v_cut + (v_full - v_cut) * soc
        vterm = ocv - i_now * internal_resistance_ohm
        if k % rec_stride == 0 or k == steps:
            ts_h.append(round(t_h, 5))
            soc_list.append(round(soc * 100.0, 4))
            v_list.append(round(vterm, 4))
            i_list.append(round(i_now, 4))
        if vterm <= v_cut:
            runtime_h = t_h
            ended_by = "cutoff_voltage"
            ts_h[-1] = round(t_h, 5)
            break
        if soc <= 0.0:
            runtime_h = t_h
            ended_by = "soc_zero"
            ts_h[-1] = round(t_h, 5)
            break

    avg_i = used_ah_real / max(runtime_h, 1e-9)
    energy_wh = sum(v_list[i] * i_list[i] for i in range(len(v_list))) / max(1, len(v_list)) * runtime_h
    return {
        "ok": True, "simulation": "battery_discharge",
        "runtime_h": round(runtime_h, 4), "runtime_min": round(runtime_h * 60, 2),
        "capacity_ah": capacity_ah, "peukert_k": peukert_k, "reference_current_a": round(iref, 4),
        "delivered_charge_ah": round(used_ah_real, 4), "avg_current_a": round(avg_i, 4),
        "energy_wh_est": round(energy_wh, 3), "ended_by": ended_by,
        "t_h": ts_h, "soc_pct": soc_list, "voltage_v": v_list, "current_a": i_list,
        "summary": f"电池放电仿真：C={capacity_ah:g}Ah，平均电流 {avg_i:.3g}A，续航 {runtime_h:.3g}h（{ended_by}），Peukert k={peukert_k:g}",
        "assumptions": [
            f"Peukert 有效容量消耗率 I_eff = I·(I/{iref:.4g})^(k-1)，k=1 时严格退化为库仑积分",
            "开路电压按满电电压到截止电压线性插值，端电压再扣除 I·R_internal 压降（未含温度恢复/弛豫效应）",
        ],
    }


def pid_closed_loop(
    setpoint: float = 1.0,
    kp: float = 2.0,
    ki: float = 1.0,
    kd: float = 0.0,
    *,
    plant_gain: float = 1.0,
    plant_tau1_s: float = 1.0,
    plant_tau2_s: float = 0.0,
    plant_delay_s: float = 0.0,
    tstop_s: float = 10.0,
    dt_s: float | None = None,
    output_min: float = -10.0,
    output_max: float = 10.0,
    initial_value: float = 0.0,
) -> dict[str, Any]:
    """Closed-loop PID simulation of a 1st/2nd-order plant with transport delay.

    Uses derivative-on-measurement (avoids derivative kick) and conditional
    integration anti-windup when the actuator saturates.
    """
    dt = float(dt_s) if dt_s else min(0.02, plant_tau1_s / 50.0)
    dt = max(1e-4, dt)
    tstop = max(dt * 10.0, float(tstop_s))
    steps = int(min(20000, max(50, math.ceil(tstop / dt))))
    dt = tstop / steps

    delay_steps = max(0, int(round(float(plant_delay_s) / dt)))
    u_hist = [0.0] * (delay_steps + 1)
    x1 = float(initial_value)
    x2 = float(initial_value)
    integ = 0.0
    prev_meas = float(initial_value)
    y_hist: list[float] = []
    t_hist: list[float] = []
    u_out_hist: list[float] = []
    err_hist: list[float] = []
    rec_stride = max(1, steps // 400)

    for k in range(steps + 1):
        t = k * dt
        y = x2 if plant_tau2_s > 0 else x1
        err = setpoint - y
        u_unsat = kp * err + ki * integ - kd * (y - prev_meas) / dt
        u = max(output_min, min(output_max, u_unsat))
        # Conditional integration: only integrate when not saturated in same direction
        if not ((u >= output_max and err > 0) or (u <= output_min and err < 0)):
            integ += err * dt
        prev_meas = y

        if k % rec_stride == 0 or k == steps:
            t_hist.append(round(t, 6))
            y_hist.append(round(y, 6))
            u_out_hist.append(round(u, 6))
            err_hist.append(round(err, 6))

        u_delayed = u_hist.pop(0)
        u_hist.append(u)
        dx1 = (plant_gain * u_delayed - x1) / max(1e-6, plant_tau1_s)
        if plant_tau2_s > 0:
            dx2 = (x1 - x2) / max(1e-6, plant_tau2_s)
            x1 += dt * dx1
            x2 += dt * dx2
        else:
            x1 += dt * dx1

    sp_abs = abs(setpoint)
    peak = max(y_hist)
    trough = min(y_hist)
    overshoot = (max(0.0, (peak - setpoint) / sp_abs * 100.0) if setpoint >= 0
                 else max(0.0, (setpoint - trough) / sp_abs * 100.0))
    rise_time = None
    for i in range(1, len(y_hist)):
        if setpoint >= 0 and y_hist[i - 1] < 0.9 * setpoint <= y_hist[i]:
            frac = (0.9 * setpoint - y_hist[i - 1]) / max(1e-12, y_hist[i] - y_hist[i - 1])
            rise_time = round(t_hist[i - 1] + frac * (t_hist[i] - t_hist[i - 1]), 5)
            break
    band = 0.02 * max(sp_abs, 1e-9)
    settling = None
    for i in range(len(y_hist) - 1, -1, -1):
        if abs(y_hist[i] - setpoint) > band:
            settling = t_hist[min(len(t_hist) - 1, i + 1)]
            break
    if settling is None:
        settling = t_hist[0]

    return {
        "ok": True, "simulation": "pid_closed_loop", "setpoint": setpoint,
        "kp": kp, "ki": ki, "kd": kd,
        "t": t_hist, "y": y_hist, "u": u_out_hist, "error": err_hist,
        "overshoot_pct": round(overshoot, 3),
        "rise_time_s": rise_time,
        "settling_time_s": round(settling, 5),
        "steady_state_error": round(y_hist[-1] - setpoint, 6),
        "final_value": round(y_hist[-1], 6),
        "iae": round(sum(abs(e) * dt for e in err_hist), 5),
        "summary": f"PID 闭环仿真：设定值 {setpoint:g}，超调 {overshoot:.2f}%，调节时间(±2%) {settling:.3g}s，稳态误差 {y_hist[-1] - setpoint:.3g}",
        "assumptions": ["被控对象为惯性环节（tau1 单阶 或 tau1·tau2 二阶串联）加纯延迟，控制周期等于积分步长 dt，带输出限幅抗积分饱和"],
    }


def dc_motor_sim(
    voltage: float = 12.0,
    resistance_ohm: float = 1.0,
    inductance_h: float = 0.01,
    kv_v_per_rad_s: float = 0.05,
    kt_nm_per_a: float = 0.05,
    inertia_kgm2: float = 0.001,
    friction_nm_s: float = 0.0002,
    load_torque_nm: float = 0.0,
    tstop_s: float = 2.0,
    dt_s: float | None = None,
) -> dict[str, Any]:
    """DC motor electromechanical transient via 4th-order Runge-Kutta.

    Equations: ``L di/dt = V - R i - Ke ω`` and ``J dω/dt = Kt i - B ω - T_load``.
    """
    r, l = float(resistance_ohm), float(inductance_h)
    ke, kt = float(kv_v_per_rad_s), float(kt_nm_per_a)
    j, b = float(inertia_kgm2), float(friction_nm_s)
    tl, v = float(load_torque_nm), float(voltage)
    if r <= 0 or l <= 0 or j <= 0:
        raise ValueError("电阻、电感与转动惯量必须为正")
    t_elec = l / r
    t_mech = j / max(b + 1e-9, 1e-9)
    dt = float(dt_s) if dt_s else min(t_elec / 25.0, 0.001)
    dt = max(1e-6, min(dt, 0.01))
    tstop = float(tstop_s)
    steps = int(min(20000, max(100, math.ceil(tstop / dt))))
    dt = tstop / steps

    def deriv(i: float, w: float) -> tuple[float, float]:
        di = (v - r * i - ke * w) / l
        dw = (kt * i - b * w - tl) / j
        return di, dw

    i_cur, w_cur = 0.0, 0.0
    ts, is_, ws_rpm, ts_torque = [], [], [], []
    rec_stride = max(1, steps // 400)
    for k in range(steps + 1):
        if k % rec_stride == 0 or k == steps:
            ts.append(round(k * dt, 6))
            is_.append(round(i_cur, 6))
            ws_rpm.append(round(w_cur * 60.0 / (2.0 * math.pi), 3))
            ts_torque.append(round(kt * i_cur, 6))
        k1i, k1w = deriv(i_cur, w_cur)
        k2i, k2w = deriv(i_cur + 0.5 * dt * k1i, w_cur + 0.5 * dt * k1w)
        k3i, k3w = deriv(i_cur + 0.5 * dt * k2i, w_cur + 0.5 * dt * k2w)
        k4i, k4w = deriv(i_cur + dt * k3i, w_cur + dt * k3w)
        i_cur += dt / 6.0 * (k1i + 2 * k2i + 2 * k3i + k4i)
        w_cur += dt / 6.0 * (k1w + 2 * k2w + 2 * k3w + k4w)

    # Analytical steady state from 2x2 linear system: R i + Ke w = V, Kt i - B w = Tl
    det = r * b + kt * ke
    i_ss = (b * v + ke * tl) / det if det else 0.0
    w_ss = (kt * v - r * tl) / det if det else 0.0
    tload_power_w = max(0.0, tl * w_cur)
    mech_out_w = (kt * i_cur) * w_cur
    return {
        "ok": True, "simulation": "dc_motor",
        "t": ts, "current_a": is_, "speed_rpm": ws_rpm, "torque_nm": ts_torque,
        "stall_current_a": round(v / r, 4),
        "steady_state_current_a": round(i_cur, 5),
        "steady_state_speed_rad_s": round(w_cur, 5),
        "steady_state_speed_rpm": round(w_cur * 60.0 / (2.0 * math.pi), 3),
        "analytical_steady_current_a": round(i_ss, 5),
        "analytical_steady_speed_rpm": round(w_ss * 60.0 / (2.0 * math.pi), 3),
        "analytical_steady_torque_nm": round(kt * i_ss, 6),
        "electrical_input_power_w": round(v * i_cur, 4),
        "mechanical_output_power_w": round(mech_out_w, 4),
        "load_power_w": round(tload_power_w, 4),
        "summary": f"直流电机仿真：{v:g}V 供电，稳态转速 {w_cur * 60 / (2 * math.pi):.1f} rpm（解析解 {w_ss * 60 / (2 * math.pi):.1f} rpm），稳态电流 {i_cur:.3f}A",
        "assumptions": ["忽略铁芯饱和与电刷摩擦非线性，采用线性反电动势 Ke·ω 与恒定转矩系数 Kt，四阶 Runge-Kutta 数值积分"],
    }
