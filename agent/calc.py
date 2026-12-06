"""Electronics calculators for the hw-audit agent: pure functions, SI units, bilingual warnings."""

import math
import numbers
import re
import unicodedata

_E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
_E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
        3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
_E96 = (
    1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30,
    1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74,
    1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
    2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09,
    3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
    4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 5.00, 5.11, 5.23, 5.36, 5.49,
    5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
    7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76,
)
_E_SERIES = {"E12": _E12, "E24": _E24, "E96": _E96}
_STD_POWER_W = (0.0625, 0.1, 0.125, 0.25, 0.5, 1.0, 2.0)
_I2C_TR_MAX_S = {"standard": 1000e-9, "fast": 300e-9, "fast_plus": 120e-9, "high_speed": 80e-9}
_COMMON_COPPER_UM = {"0.5 oz": 17.5, "1 oz": 35.0, "2 oz": 70.0, "3 oz": 105.0}
_PREFIX = {
    "p": 1e-12, "n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "\u03bc": 1e-6,
    "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "g": 1e9,
}
_SYMBOLS = {
    "resistance": ("\u03a9", "ohm", "R"),
    "capacitance": ("F",),
    "inductance": ("H",),
    "voltage": ("V",),
    "current": ("A",),
    "frequency": ("Hz",),
    "power": ("W",),
    "time": ("s",),
    "length": ("m",),
}
_LENGTH_SPECIAL = {"mil": 25.4e-6, "in": 0.0254, "inch": 0.0254, "cm": 1e-2}
_UNIT_TABLES = {
    "length": {"m": 1.0, "mm": 1e-3, "um": 1e-6, "\u00b5m": 1e-6, "mil": 25.4e-6, "inch": 0.0254},
    "resistance": {"ohm": 1.0, "kohm": 1e3, "Mohm": 1e6},
    "capacitance": {"F": 1.0, "uF": 1e-6, "\u00b5F": 1e-6, "nF": 1e-9, "pF": 1e-12},
    "current": {"A": 1.0, "mA": 1e-3, "uA": 1e-6, "\u00b5A": 1e-6},
    "voltage": {"V": 1.0, "mV": 1e-3},
}
_NUMBER_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_R_NOTATION_RE = re.compile(r"([+-]?\d+)(\D)(\d+)(.*)")


def _req(name, value, minimum=None, strict=False):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a number, got {value!r}")
    x = float(value)
    if not math.isfinite(x):
        raise ValueError(f"{name} must be finite")
    if minimum is not None and (x <= minimum if strict else x < minimum):
        bound = "greater than" if strict else "at least"
        raise ValueError(f"{name} must be {bound} {minimum:g}")
    return x


def _out(result, formula, inputs, warnings=(), references=()):
    if any(isinstance(v, float) and not math.isfinite(v) for v in result.values()):
        raise ValueError("calculation overflowed to a non-finite value")
    return {"result": result, "formula": formula, "inputs": inputs,
            "warnings": list(warnings), "references": list(references)}


def _warn(zh, en):
    return {"zh": zh, "en": en}


def _series_values(series, lo=1e-6, hi=1e12):
    vals = {float(f"{base:g}e{k}") for base in _E_SERIES[series] for k in range(-6, 13)}
    return sorted(v for v in vals if lo <= v <= hi)


def _bracket(value, series, lo=1e-6, hi=1e12):
    vals = _series_values(series, lo, hi)
    lower = max((v for v in vals if v <= value), default=None)
    upper = min((v for v in vals if v >= value), default=None)
    return lower, upper


def _closest(value, lower, upper):
    return min((v for v in (lower, upper) if v is not None), key=lambda v: abs(v - value))


def parse_value(text, kind):
    """Parse values such as '4k7', '2u2', '100nF', '3V3' or '8mil' into SI floats."""
    if kind not in _SYMBOLS:
        raise ValueError(f"unknown kind {kind!r}")
    if not isinstance(text, str):
        raise ValueError("value text must be a string")
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).replace("\u2212", "-")
    value = _parse_plain(s, kind)
    if value is None:
        value = _parse_r_notation(s, kind)
    if value is None or not math.isfinite(value):
        raise ValueError(f"cannot parse {text!r} as {kind}")
    return value


def _parse_plain(s, kind):
    m = _NUMBER_RE.match(s)
    if m is None:
        return None
    scale = _suffix_scale(s[m.end():], kind)
    return None if scale is None else float(m.group()) * scale


def _suffix_scale(rest, kind):
    if rest == "":
        return 1.0
    if kind == "length" and rest in _LENGTH_SPECIAL:
        return _LENGTH_SPECIAL[rest]
    for symbol in _SYMBOLS[kind]:
        if rest == symbol:
            return 1.0
        if rest.endswith(symbol) and rest[: -len(symbol)] in _PREFIX:
            return _PREFIX[rest[: -len(symbol)]]
    return _PREFIX.get(rest)


def _parse_r_notation(s, kind):
    m = _R_NOTATION_RE.fullmatch(s)
    if m is None:
        return None
    whole, letter, frac, rest = m.groups()
    scale = _letter_scale(letter, kind)
    if scale is None or rest not in ("",) + _SYMBOLS[kind]:
        return None
    return float(f"{whole}.{frac}") * scale


def _letter_scale(letter, kind):
    if kind == "length" and letter == "m":
        return 1.0
    if letter in _PREFIX:
        return _PREFIX[letter]
    if letter in _SYMBOLS[kind]:
        return 1.0
    return None

def ohm_law(voltage_v=None, current_a=None, resistance_ohm=None):
    """Solve V = I * R for the single argument passed as None; resistance must be >= 0."""
    raw = {"voltage_v": voltage_v, "current_a": current_a, "resistance_ohm": resistance_ohm}
    minimum = {"voltage_v": None, "current_a": None, "resistance_ohm": 0.0}
    inputs = {k: None if x is None else _req(k, x, minimum[k]) for k, x in raw.items()}
    unknown = [k for k, x in inputs.items() if x is None]
    if len(unknown) != 1:
        raise ValueError("exactly one of voltage_v, current_a, resistance_ohm must be None")
    v, i, r = inputs["voltage_v"], inputs["current_a"], inputs["resistance_ohm"]
    target = unknown[0]
    if target == "voltage_v":
        v, formula = i * r, "V = I * R"
    elif target == "current_a":
        if r == 0.0:
            raise ValueError("resistance_ohm must be greater than 0 to solve current_a")
        i, formula = v / r, "I = V / R"
    else:
        if i == 0.0:
            raise ValueError("current_a must be non-zero to solve resistance_ohm")
        r, formula = v / i, "R = V / I"
    result = {"solved_for": target, "voltage_v": v, "current_a": i,
              "resistance_ohm": r, "power_w": v * i}
    return _out(result, formula, inputs, [], ["Ohm's law"])


def voltage_divider(vin_v, r_top_ohm, r_bottom_ohm, load_ohm=None):
    """Vout = Vin * Rb / (Rt + Rb); with a load, Rb is replaced by Rb || RL."""
    vin = _req("vin_v", vin_v)
    rt = _req("r_top_ohm", r_top_ohm, 0.0)
    rb = _req("r_bottom_ohm", r_bottom_ohm, 0.0)
    if rt + rb <= 0.0:
        raise ValueError("r_top_ohm + r_bottom_ohm must be greater than 0")
    rl = None if load_ohm is None else _req("load_ohm", load_ohm, 0.0, strict=True)
    v_unloaded = vin * rb / (rt + rb)
    rb_eff = rb if rl is None else rb * rl / (rb + rl)
    ratio = rb_eff / (rt + rb_eff)
    vout = vin * ratio
    err = 0.0 if v_unloaded == 0.0 else (vout - v_unloaded) / v_unloaded * 100.0
    warnings = []
    if abs(err) > 1.0:
        warnings.append(_warn("负载使分压比偏离空载值超过 1%。",
                              "Load shifts the divider ratio by more than 1% from the unloaded value."))
    result = {"vout_v": vout, "vout_unloaded_v": v_unloaded, "ratio": ratio,
              "rb_effective_ohm": rb_eff, "error_percent_vs_unloaded": err}
    inputs = {"vin_v": vin, "r_top_ohm": rt, "r_bottom_ohm": rb, "load_ohm": rl}
    return _out(result, "Vout = Vin * Rb / (Rt + Rb) ; with load: Rb_eff = Rb * RL / (Rb + RL)",
                inputs, warnings, ["Ohm's law"])


def led_resistor(supply_v, forward_v, current_a, series_resistor_ohm_list_e24=True):
    """R = (Vs - Vf) / I; with the flag True the resistor is the nearest E24 value."""
    vs = _req("supply_v", supply_v, 0.0)
    vf = _req("forward_v", forward_v, 0.0)
    i = _req("current_a", current_a, 0.0, strict=True)
    use_e24 = bool(series_resistor_ohm_list_e24)
    inputs = {"supply_v": vs, "forward_v": vf, "current_a": i,
              "series_resistor_ohm_list_e24": use_e24}
    formula = "R = (Vs - Vf) / I ; P = I^2 * R ; nearest E24 value when flag is True"
    headroom = vs - vf
    if headroom <= 0.0:
        keys = ("resistance_raw_ohm", "nearest_e24_ohm", "resistance_used_ohm",
                "actual_current_a", "power_w", "recommended_power_rating_w")
        warn = _warn("LED 正向电压不低于电源电压，串联电阻无法建立目标电流。",
                     "LED forward voltage is not below the supply voltage; "
                     "a series resistor cannot set the current.")
        return _out({k: None for k in keys}, formula, inputs, [warn], ["Ohm's law"])
    r_raw = headroom / i
    r_e24 = _closest(r_raw, *_bracket(r_raw, "E24"))
    r_used = r_e24 if use_e24 else r_raw
    power = i * i * r_used
    rating = next((p for p in _STD_POWER_W if p >= 2.0 * power), None)
    warnings = []
    if rating is None:
        warnings.append(_warn("所需功率超过最大标准功率等级 2 W，请改用更大功率电阻或并联电阻。",
                              "Required power exceeds the largest standard rating (2 W); "
                              "use a higher-power or parallel resistor."))
    result = {"resistance_raw_ohm": r_raw, "nearest_e24_ohm": r_e24,
              "resistance_used_ohm": r_used, "actual_current_a": headroom / r_used,
              "power_w": power, "recommended_power_rating_w": rating}
    return _out(result, formula, inputs, warnings, ["Ohm's law", "E-series IEC 60063"])


def _junction(power_w, theta, ambient_c, tj_max_c):
    tj = ambient_c + power_w * theta
    margin = tj_max_c - tj
    warnings = []
    if margin < 10.0:
        warnings.append(_warn("结温余量不足 10°C，请增加散热铜箔或降低功耗。",
                              "Junction temperature margin is below 10 C; "
                              "add copper area or reduce dissipation."))
    return tj, margin, warnings


def ldo_dissipation(vin_v, vout_v, iout_a, quiescent_a=0.0, theta_ja_c_per_w=None,
                    ambient_c=25.0, tj_max_c=125.0):
    """P = (Vin - Vout) * Iout + Vin * Iq; Tj = Ta + P * theta_JA when theta is given."""
    vin = _req("vin_v", vin_v, 0.0, strict=True)
    vout = _req("vout_v", vout_v, 0.0)
    iout = _req("iout_a", iout_a, 0.0)
    iq = _req("quiescent_a", quiescent_a, 0.0)
    ta = _req("ambient_c", ambient_c, -273.15)
    tmax = _req("tj_max_c", tj_max_c)
    if vout > vin:
        raise ValueError("vout_v cannot exceed vin_v for an LDO")
    power = (vin - vout) * iout + vin * iq
    total = iout + iq
    eff = vout * iout / (vin * total) if total > 0.0 else 0.0
    tj, margin, warnings, theta = None, None, [], None
    if theta_ja_c_per_w is not None:
        theta = _req("theta_ja_c_per_w", theta_ja_c_per_w, 0.0)
        tj, margin, warnings = _junction(power, theta, ta, tmax)
    result = {"power_dissipation_w": power, "efficiency": eff, "dropout_v": vin - vout,
              "junction_temp_c": tj, "margin_c": margin}
    inputs = {"vin_v": vin, "vout_v": vout, "iout_a": iout, "quiescent_a": iq,
              "theta_ja_c_per_w": theta, "ambient_c": ta, "tj_max_c": tmax}
    formula = ("P = (Vin - Vout) * Iout + Vin * Iq ; efficiency = Vout * Iout / (Vin * (Iout + Iq)) ; "
               "Tj = Ta + P * theta_JA ; margin = Tj_max - Tj")
    return _out(result, formula, inputs, warnings, ["JEDEC JESD51"])

def buck_inductor(vin_v, vout_v, fsw_hz, iout_a, ripple_ratio=0.3):
    """Buck CCM inductor: D = Vout/Vin, dI = ratio*Iout, L = (Vin-Vout)*D/(fsw*dI); Vout > Vin is rejected."""
    vin = _req("vin_v", vin_v, 0.0, strict=True)
    vout = _req("vout_v", vout_v, 0.0, strict=True)
    fsw = _req("fsw_hz", fsw_hz, 0.0, strict=True)
    iout = _req("iout_a", iout_a, 0.0, strict=True)
    ratio = _req("ripple_ratio", ripple_ratio, 0.0, strict=True)
    if vout > vin:
        raise ValueError("vout_v cannot exceed vin_v for a buck converter")
    duty = vout / vin
    di = ratio * iout
    ind = (vin - vout) * duty / (fsw * di)
    warnings = []
    if vout == vin:
        warnings.append(_warn("Vout 等于 Vin，占空比为 1，没有开关纹波，电感值为 0。",
                              "Vout equals Vin: duty cycle is 1, there is no switching ripple, "
                              "and L = 0."))
    result = {"inductance_h": ind, "duty_cycle": duty, "ripple_current_a": di,
              "peak_current_a": iout + di / 2.0}
    inputs = {"vin_v": vin, "vout_v": vout, "fsw_hz": fsw, "iout_a": iout, "ripple_ratio": ratio}
    formula = "D = Vout / Vin ; dI = ripple_ratio * Iout ; L = (Vin - Vout) * D / (fsw * dI) ; Ipk = Iout + dI / 2"
    return _out(result, formula, inputs, warnings, ["Erickson-Maksimovic 2001"])


def buck_output_ripple(fsw_hz, cout_f, ripple_current_a, esr_ohm=0.0):
    """Output ripple: capacitive dI/(8*fsw*C) and ESR dI*ESR, combined as root-sum-square."""
    fsw = _req("fsw_hz", fsw_hz, 0.0, strict=True)
    c = _req("cout_f", cout_f, 0.0, strict=True)
    di = _req("ripple_current_a", ripple_current_a, 0.0)
    esr = _req("esr_ohm", esr_ohm, 0.0)
    v_cap = di / (8.0 * fsw * c)
    v_esr = di * esr
    v_total = math.sqrt(v_cap ** 2 + v_esr ** 2)
    result = {"dvout_cap_v": v_cap, "dvout_esr_v": v_esr, "dvout_total_v": v_total}
    inputs = {"fsw_hz": fsw, "cout_f": c, "ripple_current_a": di, "esr_ohm": esr}
    formula = ("dVout_cap = dI / (8 * fsw * C) ; dVout_esr = dI * ESR ; "
               "dVout_total = sqrt(dVout_cap^2 + dVout_esr^2)")
    return _out(result, formula, inputs, [], ["Erickson-Maksimovic 2001"])


def capacitor_reactance(frequency_hz, capacitance_f):
    """Capacitive reactance Xc = 1 / (2 * pi * f * C)."""
    f = _req("frequency_hz", frequency_hz, 0.0, strict=True)
    c = _req("capacitance_f", capacitance_f, 0.0, strict=True)
    result = {"reactance_ohm": 1.0 / (2.0 * math.pi * f * c)}
    return _out(result, "Xc = 1 / (2 * pi * f * C)", {"frequency_hz": f, "capacitance_f": c},
                [], ["IEC 60050-131"])


def rc_lowpass(resistance_ohm, capacitance_f):
    """First-order RC low-pass: fc = 1 / (2 * pi * R * C) and tau = R * C."""
    r = _req("resistance_ohm", resistance_ohm, 0.0, strict=True)
    c = _req("capacitance_f", capacitance_f, 0.0, strict=True)
    tau = r * c
    result = {"cutoff_hz": 1.0 / (2.0 * math.pi * tau), "tau_s": tau}
    return _out(result, "fc = 1 / (2 * pi * R * C) ; tau = R * C",
                {"resistance_ohm": r, "capacitance_f": c}, [], ["IEC 60050-131"])


def crystal_load_caps(load_capacitance_f, stray_capacitance_f=3e-12):
    """Equal crystal capacitors from CL = Cd/2 + Cstray, so Cd = 2 * (CL - Cstray)."""
    cl = _req("load_capacitance_f", load_capacitance_f, 0.0, strict=True)
    cs = _req("stray_capacitance_f", stray_capacitance_f, 0.0)
    if cl <= cs:
        raise ValueError("load_capacitance_f must exceed stray_capacitance_f")
    cd = 2.0 * (cl - cs)
    warnings = []
    if cd < 5e-12 or cd > 47e-12:
        warnings.append(_warn("计算出的晶振匹配电容超出常见 MCU 范围 5-47 pF（仅作提示，请以晶振和 MCU 数据手册为准）。",
                              "Computed crystal capacitor is outside the typical MCU range of 5-47 pF "
                              "(hint only; check the crystal and MCU datasheets)."))
    inputs = {"load_capacitance_f": cl, "stray_capacitance_f": cs}
    return _out({"c1_f": cd, "c2_f": cd}, "Cd = 2 * (CL - Cstray) ; C1 = C2 = Cd",
                inputs, warnings, ["crystal load-capacitance formula"])

def i2c_pullup(vdd_v, bus_capacitance_f, speed="standard", vol_v=0.4, sink_current_a=0.003):
    """Pull-up limits Rmin = (Vdd - Vol) / Iol and Rmax = tr_max / (0.8473 * Cb) per UM10204."""
    vdd = _req("vdd_v", vdd_v, 0.0, strict=True)
    cb = _req("bus_capacitance_f", bus_capacitance_f, 0.0, strict=True)
    vol = _req("vol_v", vol_v, 0.0)
    iol = _req("sink_current_a", sink_current_a, 0.0, strict=True)
    if speed not in _I2C_TR_MAX_S:
        raise ValueError(f"speed must be one of {sorted(_I2C_TR_MAX_S)}")
    if vol >= vdd:
        raise ValueError("vol_v must be below vdd_v")
    tr_max = _I2C_TR_MAX_S[speed]
    r_min = (vdd - vol) / iol
    r_max = tr_max / (0.8473 * cb)
    feasible = r_min <= r_max
    nearest = None
    if feasible:
        in_range = [r for r in _series_values("E24") if r_min <= r <= r_max]
        if in_range:
            mid = math.sqrt(r_min * r_max)
            nearest = min(in_range, key=lambda r: abs(math.log(r / mid)))
    warnings = []
    if not feasible:
        warnings.append(_warn("无有效上拉电阻：Rmin 大于 Rmax，请减小总线电容或提高供电电压。",
                              "No valid pull-up: Rmin exceeds Rmax; reduce bus capacitance "
                              "or raise the supply voltage."))
    if cb > 400e-12:
        warnings.append(_warn("总线电容超过 I2C 规范上限 400 pF。",
                              "Bus capacitance exceeds the 400 pF I2C limit."))
    result = {"r_min_ohm": r_min, "r_max_ohm": r_max, "tr_max_s": tr_max,
              "feasible": feasible, "nearest_e24_in_range": nearest}
    inputs = {"vdd_v": vdd, "bus_capacitance_f": cb, "speed": speed,
              "vol_v": vol, "sink_current_a": iol}
    return _out(result, "Rmin = (Vdd - Vol) / Iol ; Rmax = tr_max / (0.8473 * Cb)",
                inputs, warnings, ["I2C-bus spec UM10204"])


def trace_width_ipc2152(current_a, copper_oz=1.0, temp_rise_c=10.0, external=True):
    """IPC-2221 empirical model I = k * dT^0.44 * A^0.725 (A in mil^2); k = 0.048 external, 0.024 internal."""
    i = _req("current_a", current_a, 0.0, strict=True)
    oz = _req("copper_oz", copper_oz, 0.0, strict=True)
    dt = _req("temp_rise_c", temp_rise_c, 0.0, strict=True)
    k = 0.048 if external else 0.024
    area = (i / (k * dt ** 0.44)) ** (1.0 / 0.725)
    width_mil = area / (1.378 * oz)
    width_mm = width_mil * 0.0254
    warnings = []
    if width_mm < 0.1:
        warnings.append(_warn("线宽小于 0.1 mm，超出 IPC-2221 经验公式的校准范围。",
                              "Width is below 0.1 mm, outside the IPC-2221 calibration range."))
    if i > 10.0:
        warnings.append(_warn("电流超过 10 A，超出 IPC-2221 经验公式的校准范围。",
                              "Current above 10 A is outside the IPC-2221 calibration range."))
    result = {"width_mm": width_mm, "width_mil": width_mil, "area_mil2": area,
              "thickness_um": 35.0 * oz}
    inputs = {"current_a": i, "copper_oz": oz, "temp_rise_c": dt, "external": bool(external)}
    formula = ("A = (I / (k * dT^0.44))^(1/0.725) mil^2, k = 0.048 external / 0.024 internal ; "
               "width_mil = A / (1.378 * oz) ; width_mm = width_mil * 0.0254")
    return _out(result, formula, inputs, warnings, ["IPC-2221", "IPC-2152"])


def microstrip_z0(width_m, height_m, er, thickness_m=0.0):
    """Hammerstad-Jensen microstrip Z0 and eps_eff; the thickness correction is not implemented."""
    w = _req("width_m", width_m, 0.0, strict=True)
    h = _req("height_m", height_m, 0.0, strict=True)
    eps_r = _req("er", er, 1.0)
    t = _req("thickness_m", thickness_m, 0.0)
    u = w / h
    eps_eff = (eps_r + 1.0) / 2.0 + (eps_r - 1.0) / 2.0 * (1.0 + 12.0 * h / w) ** -0.5
    if u <= 1.0:
        z0 = 60.0 / math.sqrt(eps_eff) * math.log(8.0 / u + u / 4.0)
    else:
        z0 = 120.0 * math.pi / (math.sqrt(eps_eff) * (u + 1.393 + 0.667 * math.log(u + 1.444)))
    formula = ("eps_eff = (er+1)/2 + (er-1)/2 * (1+12*h/w)^-0.5 ; u = w/h ; "
               "u<=1: Z0 = 60/sqrt(eps_eff)*ln(8/u+u/4) ; "
               "u>1: Z0 = 120*pi/(sqrt(eps_eff)*(u+1.393+0.667*ln(u+1.444)))")
    warnings = []
    if t > 0.0:
        warnings.append(_warn("未应用厚度修正，结果按零厚度模型计算。",
                              "thickness correction not applied; result uses the zero-thickness model."))
    else:
        formula += " ; thickness ignored (set 0)"
    result = {"z0_ohm": z0, "eps_eff": eps_eff, "thickness_correction_applied": False}
    inputs = {"width_m": w, "height_m": h, "er": eps_r, "thickness_m": t}
    return _out(result, formula, inputs, warnings, ["Hammerstad-Jensen 1980"])


def diff_microstrip_z(width_m, height_m, spacing_m, er):
    """Edge-coupled pair: Zdiff = 2 * Z0 * (1 - 0.48 * exp(-0.96 * S / H)) (Wadell approximation)."""
    s = _req("spacing_m", spacing_m, 0.0, strict=True)
    single = microstrip_z0(width_m, height_m, er)
    z0 = single["result"]["z0_ohm"]
    h = single["inputs"]["height_m"]
    zdiff = 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * s / h))
    result = {"z0_single_ohm": z0, "zdiff_ohm": zdiff, "eps_eff": single["result"]["eps_eff"]}
    inputs = {"width_m": single["inputs"]["width_m"], "height_m": h,
              "spacing_m": s, "er": single["inputs"]["er"]}
    warnings = [_warn("精度约为 ±10%，量产前需用场求解器（field solver）验证。",
                      "Accuracy is roughly +/-10%; verify with a field solver before production.")]
    return _out(result, "Z0 from microstrip_z0 ; Zdiff = 2 * Z0 * (1 - 0.48 * exp(-0.96 * S / H))",
                inputs, warnings, ["Wadell 1991", "Hammerstad-Jensen 1980"])

def resistor_e_series(value_ohm, series="E24"):
    """Nearest E12, E24 or E96 value for 1 ohm to 10 Mohm (IEC 60063)."""
    v = _req("value_ohm", value_ohm, 0.0, strict=True)
    key = str(series).upper()
    if key not in _E_SERIES:
        raise ValueError("series must be 'E12', 'E24' or 'E96'")
    if not 1.0 <= v <= 1e7:
        raise ValueError("value_ohm must be between 1 ohm and 10 Mohm")
    lower, upper = _bracket(v, key, 1.0, 1e7)
    nearest = _closest(v, lower, upper)
    result = {"nearest_ohm": nearest, "error_percent": (nearest - v) / v * 100.0,
              "lower_ohm": lower, "upper_ohm": upper}
    return _out(result, "nearest E-series value to R ; error_percent = (nearest - R) / R * 100",
                {"value_ohm": v, "series": key}, [], ["E-series IEC 60063"])


def _resistor_list(values_ohm):
    if not isinstance(values_ohm, (list, tuple)) or not values_ohm:
        raise ValueError("values_ohm must be a non-empty list of resistances")
    return [_req(f"values_ohm[{n}]", v, 0.0, strict=True) for n, v in enumerate(values_ohm)]


def series_resistance(values_ohm):
    """Series combination R = R1 + R2 + ... + Rn."""
    vals = _resistor_list(values_ohm)
    return _out({"resistance_ohm": math.fsum(vals)}, "R = R1 + R2 + ... + Rn",
                {"values_ohm": vals}, [], ["Kirchhoff's laws"])


def parallel_resistance(values_ohm):
    """Parallel combination 1/R = 1/R1 + 1/R2 + ... + 1/Rn."""
    vals = _resistor_list(values_ohm)
    return _out({"resistance_ohm": 1.0 / math.fsum(1.0 / v for v in vals)},
                "1/R = 1/R1 + 1/R2 + ... + 1/Rn", {"values_ohm": vals}, [], ["Kirchhoff's laws"])


def _bits(bits):
    if isinstance(bits, bool) or not isinstance(bits, numbers.Integral) or not 1 <= bits <= 32:
        raise ValueError("bits must be an integer from 1 to 32")
    return int(bits)


def adc_resolution(bits, vref_v):
    """Ideal ADC: codes = 2^N and LSB = Vref / 2^N."""
    n = _bits(bits)
    vref = _req("vref_v", vref_v, 0.0, strict=True)
    codes = 2 ** n
    lsb = vref / codes
    result = {"codes": codes, "lsb_v": lsb, "full_scale_v": vref,
              "max_code_voltage_v": (codes - 1) * lsb}
    return _out(result, "codes = 2^N ; LSB = Vref / 2^N ; full_scale = Vref",
                {"bits": n, "vref_v": vref}, [], ["IEEE 1241"])


def adc_code_to_voltage(code, bits, vref_v):
    """Ideal ADC transfer V = code * Vref / 2^N for 0 <= code <= 2^N - 1."""
    n = _bits(bits)
    vref = _req("vref_v", vref_v, 0.0, strict=True)
    if isinstance(code, bool) or not isinstance(code, numbers.Integral) or not 0 <= code <= 2 ** n - 1:
        raise ValueError(f"code must be an integer from 0 to {2 ** n - 1}")
    lsb = vref / 2 ** n
    result = {"voltage_v": int(code) * lsb, "lsb_v": lsb}
    return _out(result, "V = code * Vref / 2^N", {"code": int(code), "bits": n, "vref_v": vref},
                [], ["IEEE 1241"])


def battery_life(capacity_mah, average_current_ma, efficiency=0.9, derate=0.8):
    """Linear runtime estimate: hours = capacity * derate * efficiency / average current."""
    cap = _req("capacity_mah", capacity_mah, 0.0, strict=True)
    current = _req("average_current_ma", average_current_ma, 0.0, strict=True)
    eff = _req("efficiency", efficiency, 0.0, strict=True)
    dr = _req("derate", derate, 0.0, strict=True)
    if eff > 1.0 or dr > 1.0:
        raise ValueError("efficiency and derate must not exceed 1")
    hours = cap * dr * eff / current
    inputs = {"capacity_mah": cap, "average_current_ma": current, "efficiency": eff, "derate": dr}
    return _out({"hours": hours, "days": hours / 24.0},
                "hours = capacity_mah * derate * efficiency / average_current_ma ; days = hours / 24",
                inputs, [], ["linear capacity model"])


def opamp_gain(topology, rf_ohm, rg_ohm):
    """Ideal op-amp closed-loop gain: inverting -Rf/Rg, noninverting 1 + Rf/Rg."""
    rf = _req("rf_ohm", rf_ohm, 0.0, strict=True)
    rg = _req("rg_ohm", rg_ohm, 0.0, strict=True)
    if topology == "inverting":
        gain, formula = -rf / rg, "Av = -Rf / Rg"
    elif topology == "noninverting":
        gain, formula = 1.0 + rf / rg, "Av = 1 + Rf / Rg"
    else:
        raise ValueError("topology must be 'inverting' or 'noninverting'")
    result = {"gain": gain, "gain_db": 20.0 * math.log10(abs(gain))}
    return _out(result, formula, {"topology": topology, "rf_ohm": rf, "rg_ohm": rg},
                [], ["Sedra-Smith ideal op-amp"])

def copper_weight(oz):
    """Foil thickness for a copper weight in oz (1 oz = 35 um nominal, IPC-4562)."""
    w = _req("oz", oz, 0.0, strict=True)
    um = 35.0 * w
    result = {"thickness_um": um, "thickness_mil": um / 25.4,
              "common_thickness_um": dict(_COMMON_COPPER_UM)}
    return _out(result, "thickness_um = 35 * oz ; thickness_mil = thickness_um / 25.4",
                {"oz": w}, [], ["IPC-4562"])


def _unit_kind(unit, other):
    if unit in ("C", "K") or (unit == "F" and other in ("C", "K")):
        return "temperature"
    for kind, table in _UNIT_TABLES.items():
        if unit in table:
            return kind
    raise ValueError(f"unknown unit {unit!r}")


def _to_kelvin(x, unit):
    if unit == "C":
        return x + 273.15
    if unit == "F":
        return (x - 32.0) * 5.0 / 9.0 + 273.15
    return x


def _from_kelvin(k, unit):
    if unit == "C":
        return k - 273.15
    if unit == "F":
        return (k - 273.15) * 9.0 / 5.0 + 32.0
    return k


def unit_convert(value, from_unit, to_unit):
    """Convert within one dimension: length, resistance, capacitance, current, voltage or temperature."""
    x = _req("value", value)
    kind = _unit_kind(from_unit, to_unit)
    if _unit_kind(to_unit, from_unit) != kind:
        raise ValueError(f"cannot convert {from_unit} to {to_unit}: different dimensions")
    if kind == "temperature":
        kelvin = _to_kelvin(x, from_unit)
        if kelvin < 0.0:
            raise ValueError("temperature is below absolute zero")
        y = _from_kelvin(kelvin, to_unit)
        formula = "T_K = T_from + 273.15 (C) or (T_F - 32) * 5/9 + 273.15 (F) ; convert K to target"
    else:
        table = _UNIT_TABLES[kind]
        y = x * table[from_unit] / table[to_unit]
        formula = "y = x * factor(from_unit) / factor(to_unit), factors in SI base units"
    return _out({"value": y, "unit": to_unit}, formula,
                {"value": x, "from_unit": from_unit, "to_unit": to_unit}, [], ["NIST SP 811"])


def thermal_junction(power_w, theta_ja_c_per_w, ambient_c=25.0, tj_max_c=125.0):
    """Junction temperature Tj = Ta + P * theta_JA and margin to Tj_max."""
    p = _req("power_w", power_w, 0.0)
    theta = _req("theta_ja_c_per_w", theta_ja_c_per_w, 0.0)
    ta = _req("ambient_c", ambient_c, -273.15)
    tmax = _req("tj_max_c", tj_max_c)
    tj, margin, warnings = _junction(p, theta, ta, tmax)
    inputs = {"power_w": p, "theta_ja_c_per_w": theta, "ambient_c": ta, "tj_max_c": tmax}
    return _out({"junction_temp_c": tj, "margin_c": margin},
                "Tj = Ta + P * theta_JA ; margin = Tj_max - Tj", inputs, warnings, ["JEDEC JESD51"])


def _rail_spec(index, rail):
    if not isinstance(rail, dict):
        raise ValueError(f"rails[{index}] must be a dict")
    name = rail.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError(f"rails[{index}].name must be a non-empty string")
    source = rail.get("input_rail")
    if source is not None and (not isinstance(source, str) or not source):
        raise ValueError(f"rails[{index}].input_rail must be a non-empty string or None")
    efficiency = _req(f"rails[{index}].efficiency", rail.get("efficiency", 1.0), 0.0, strict=True)
    if efficiency > 1.0:
        raise ValueError(f"rails[{index}].efficiency must not exceed 1")
    return {"name": name,
            "voltage_v": _req(f"rails[{index}].voltage_v", rail.get("voltage_v"), 0.0, strict=True),
            "current_a": _req(f"rails[{index}].current_a", rail.get("current_a"), 0.0),
            "efficiency": efficiency, "input_rail": source}


def power_budget(rails):
    """Per-rail output and input power, load per input rail and totals; input_rail None is the source."""
    if not isinstance(rails, (list, tuple)) or not rails:
        raise ValueError("rails must be a non-empty list of dicts")
    specs = [_rail_spec(n, r) for n, r in enumerate(rails)]
    names = [s["name"] for s in specs]
    if len(set(names)) != len(names) or "primary" in names:
        raise ValueError("rail names must be unique and cannot be 'primary'")
    if any(s["input_rail"] is not None and s["input_rail"] not in names for s in specs):
        raise ValueError("input_rail refers to an undefined rail")
    rows = {s["name"]: dict(s, output_power_w=s["voltage_v"] * s["current_a"]) for s in specs}
    children = {}
    for row in rows.values():
        if row["input_rail"] is not None:
            children.setdefault(row["input_rail"], []).append(row["name"])
    totals = {}

    def total_input(name):
        row = rows[name]
        load = row["output_power_w"] + sum(total_input(c) for c in children.get(name, []))
        totals[name] = load / row["efficiency"]
        return totals[name]

    primary = sum(total_input(r["name"]) for r in rows.values() if r["input_rail"] is None)
    if len(totals) != len(rows):
        raise ValueError("input rails form a cycle")
    out_rows = [dict(r, input_power_w=r["output_power_w"] / r["efficiency"],
                     total_input_power_w=totals[r["name"]]) for r in rows.values()]
    loads = {"primary": primary}
    for name, kids in children.items():
        loads[name] = sum(totals[k] for k in kids)
    output_total = sum(r["output_power_w"] for r in rows.values())
    result = {"rails": out_rows,
              "totals": {"output_power_w": output_total, "primary_input_power_w": primary,
                         "loss_w": primary - output_total},
              "loads_by_input_rail": loads}
    formula = ("input_power = output / efficiency ; total_input = (own output + child total_input) "
               "/ efficiency ; loss = primary_input - output_total")
    return _out(result, formula, {"rails": [dict(s) for s in specs]}, [], ["power budget"])
