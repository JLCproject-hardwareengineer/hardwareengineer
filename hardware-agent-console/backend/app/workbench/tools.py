"""Tool registry for the HardwareEngineer Workbench agent.

Every tool is a plain Python callable with a JSON-Schema input contract, so the
same registry drives the GUI tool runner, the agent loop, and the MCP server
(``python -m app.workbench.mcp_server``).

Groups: catalog · calc · pcb · bom · sim · research · ai · legacy · system
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import time
from typing import Any, Callable

TOOLS: dict[str, dict[str, Any]] = {}
GROUP_TITLES = {
    "catalog": "立创元件库",
    "calc": "电子计算",
    "pcb": "PCB 设计引擎",
    "bom": "BOM 与选型",
    "sim": "电路仿真",
    "research": "联网研究",
    "ai": "AI 推理与模型",
    "legacy": "旧版命令行",
    "system": "系统与项目",
}


def tool(name: str, group: str, title: str, description: str,
         properties: dict[str, Any] | None = None, required: list[str] | None = None):
    schema = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = required

    def deco(fn: Callable[[dict[str, Any]], Any]):
        TOOLS[name] = {
            "name": name, "group": group, "title": title, "description": description,
            "schema": schema, "handler": fn,
        }
        return fn

    return deco


def is_board_creation_tool(name: str) -> bool:
    """Tools that generate/route/DRC/export a circuit board from a prompt."""
    spec = TOOLS.get(name)
    return bool(spec and spec.get("group") == "pcb")


def run_tool(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if not spec:
        return {"ok": False, "tool": name, "error": f"unknown tool: {name}", "result": None, "ms": 0}
    if is_board_creation_tool(name):
        from . import agent_config
        try:
            agent_config.require_agent_api_key()
        except agent_config.AgentAPIKeyRequired as exc:
            return {"ok": False, "tool": name, "error": "api_key_required", "code": "api_key_required",
                    "detail": exc.detail, "result": None, "ms": 0}
    started = time.perf_counter()
    try:
        result = spec["handler"](dict(args or {}))
        return {"ok": True, "tool": name, "result": result, "error": "", "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "tool": name, "error": f"{type(exc).__name__}: {exc}", "result": None,
                "ms": round((time.perf_counter() - started) * 1000, 1)}


def list_tools(group: str | None = None) -> list[dict[str, Any]]:
    items = []
    for spec in TOOLS.values():
        if group and spec["group"] != group:
            continue
        items.append({"name": spec["name"], "group": spec["group"], "group_title": GROUP_TITLES.get(spec["group"], spec["group"]),
                      "title": spec["title"], "description": spec["description"], "schema": spec["schema"]})
    return items


def groups_summary() -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for spec in TOOLS.values():
        counts[spec["group"]] = counts.get(spec["group"], 0) + 1
    return [{"id": g, "title": GROUP_TITLES.get(g, g), "count": counts.get(g, 0)} for g in GROUP_TITLES if counts.get(g)]


# ---------------------------------------------------------------------------
# Value parsing helpers
# ---------------------------------------------------------------------------

_MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3,
         "M": 1e6, "G": 1e9, "meg": 1e6, "Meg": 1e6}


def parse_quantity(value: Any, kind: str = "ohm") -> float:
    """Parse engineering notation: 4k7, 100nF, 10uH, 2.2M, 4700, 0.1u."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(" ", "").replace("Ω", "").replace("ohm", "").replace("F", "").replace("H", "")
    if not text:
        raise ValueError("empty value")
    text = text.replace(",", ".")
    # 4k7 style (multiplier letter between digits)
    m = re.fullmatch(r"(\d+)([pnuµmkKMG])(\d+)", text)
    if m:
        return float(f"{m.group(1)}.{m.group(3)}") * _MULT[m.group(2)]
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(meg|Meg|[pnuµmkKMG])?", text)
    if not m:
        raise ValueError(f"cannot parse value: {value!r}")
    return float(m.group(1)) * _MULT.get(m.group(2) or "", 1.0)


def _num(args: dict[str, Any], key: str, default: float | None = None) -> float:
    raw = args.get(key, default)
    if raw is None:
        raise ValueError(f"missing required number: {key}")
    return float(raw)


def _fmt(value: float, digits: int = 4) -> str:
    if value == 0:
        return "0"
    if abs(value) >= 1000 or abs(value) < 0.001:
        return f"{value:.{digits}g}"
    return f"{round(value, digits):g}"


E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1]


def _nearest_e24(ohms: float) -> float:
    if ohms <= 0:
        return 0.0
    decade = 10 ** math.floor(math.log10(ohms))
    best = min((v * decade for v in E24), key=lambda v: abs(v - ohms))
    return round(best, 6)


# ===========================================================================
# CATALOG
# ===========================================================================


@tool("catalog_stats", "catalog", "元件库统计", "Return sharded LCSC catalog statistics (parts, shards, sizes, memory).")
def _catalog_stats(_args):
    from . import catalog as cat
    return cat.get_store().stats()


@tool("catalog_search", "catalog", "搜索立创元件", "Keyword search across the sharded LCSC catalog with filters and sorting.",
      properties={"query": {"type": "string"}, "category": {"type": "string"}, "package": {"type": "string"},
                  "in_stock": {"type": "boolean"}, "sort": {"type": "string", "enum": ["relevance", "stock", "price_asc", "price_desc", "code"]},
                  "limit": {"type": "integer", "minimum": 1, "maximum": 100}, "offset": {"type": "integer", "minimum": 0}},
      required=["query"])
def _catalog_search(args):
    from . import catalog as cat
    return cat.get_store().search(
        str(args.get("query") or ""), category=str(args.get("category") or ""), package=str(args.get("package") or ""),
        in_stock=args.get("in_stock") if isinstance(args.get("in_stock"), bool) else None,
        sort=str(args.get("sort") or "relevance"), limit=int(args.get("limit") or 10), offset=int(args.get("offset") or 0),
    )


@tool("catalog_get", "catalog", "元件详情", "Fetch one catalog part by LCSC code (e.g. C8734).",
      properties={"code": {"type": "string"}}, required=["code"])
def _catalog_get(args):
    from . import catalog as cat
    rec = cat.get_store().get(str(args.get("code") or ""))
    if not rec:
        raise KeyError(f"part not found: {args.get('code')}")
    return rec


@tool("catalog_categories", "catalog", "元件分类", "List catalog categories with part counts.",
      properties={"limit": {"type": "integer"}})
def _catalog_categories(args):
    from . import catalog as cat
    return {"categories": cat.get_store().categories(int(args.get("limit") or 0))}


@tool("catalog_compare", "catalog", "元件对比", "Compare up to 8 parts side by side (stock, price, package, category).",
      properties={"codes": {"type": "array", "items": {"type": "string"}}}, required=["codes"])
def _catalog_compare(args):
    from . import catalog as cat
    store = cat.get_store()
    rows = []
    for code in (args.get("codes") or [])[:8]:
        rec = store.get(str(code))
        if rec:
            rows.append({k: rec.get(k) for k in ("code", "mpn", "brand", "category", "package", "stock", "price", "jlc_class", "official")})
    return {"rows": rows, "missing": [c for c in (args.get("codes") or []) if not store.get(str(c))]}


@tool("catalog_memory", "catalog", "内存占用", "Report the query engine memory budget, cache usage and RSS.",
      properties={})
def _catalog_memory(_args):
    from . import catalog as cat
    return cat.get_store().memory_report()


# ===========================================================================
# CALCULATORS
# ===========================================================================


@tool("calc_ohm", "calc", "欧姆定律", "Solve V=IR and P=VI from any two of voltage, current, resistance, power.",
      properties={"voltage": {"type": "number"}, "current": {"type": "number"}, "resistance": {"type": "number"}, "power": {"type": "number"}})
def _calc_ohm(args):
    v, i, r, p = (args.get(k) for k in ("voltage", "current", "resistance", "power"))
    if v is not None and i is not None:
        r = v / i if i else None
        p = v * i
    elif v is not None and r is not None:
        i = v / r if r else None
        p = v * v / r if r else None
    elif v is not None and p is not None:
        i = p / v if v else None
        r = v * v / p if p else None
    elif i is not None and r is not None:
        v = i * r
        p = i * i * r
    elif i is not None and p is not None:
        v = p / i if i else None
        r = p / (i * i) if i else None
    elif r is not None and p is not None:
        i = math.sqrt(p / r) if r else None
        v = p / i if i else None
    else:
        raise ValueError("provide at least two of voltage/current/resistance/power")
    return {"voltage_V": v, "current_A": i, "resistance_ohm": r, "power_W": p,
            "formula": "V=I·R, P=V·I, P=I²·R, P=V²/R"}


@tool("calc_voltage_divider", "calc", "电阻分压", "Compute output voltage and Thevenin impedance of a resistor divider.",
      properties={"vin": {"type": "number"}, "r1": {"type": "number"}, "r2": {"type": "number"}}, required=["vin", "r1", "r2"])
def _calc_voltage_divider(args):
    vin, r1, r2 = _num(args, "vin"), _num(args, "r1"), _num(args, "r2")
    vout = vin * r2 / (r1 + r2)
    return {"vout_V": round(vout, 4), "divider_current_mA": round(vin / (r1 + r2) * 1000, 4),
            "r1_power_mW": round((vin - vout) ** 2 / r1 * 1000, 4) if r1 else None,
            "zout_ohm": round(r1 * r2 / (r1 + r2), 2), "formula": "Vout = Vin·R2/(R1+R2)"}


@tool("calc_rc_filter", "calc", "RC 滤波", "First-order RC low-pass cutoff frequency and time constant.",
      properties={"r": {"type": "number"}, "c": {"type": "number"}, "c_value": {"type": "string"}}, required=["r"])
def _calc_rc_filter(args):
    r = _num(args, "r")
    c = float(args["c"]) if args.get("c") is not None else parse_quantity(args.get("c_value"), "F")
    fc = 1.0 / (2 * math.pi * r * c)
    return {"fc_Hz": round(fc, 2), "fc_kHz": round(fc / 1000, 4), "tau_s": r * c,
            "settle_99pct_ms": round(r * c * 5 * 1000, 4), "formula": "fc = 1/(2πRC)"}


@tool("calc_lc_resonance", "calc", "LC 谐振", "LC tank resonance frequency and reactance.",
      properties={"l": {"type": "number"}, "c": {"type": "number"}, "l_value": {"type": "string"}, "c_value": {"type": "string"}}, required=[])
def _calc_lc_resonance(args):
    l = float(args["l"]) if args.get("l") is not None else parse_quantity(args.get("l_value"), "H")
    c = float(args["c"]) if args.get("c") is not None else parse_quantity(args.get("c_value"), "F")
    f0 = 1.0 / (2 * math.pi * math.sqrt(l * c))
    x = math.sqrt(l / c)
    return {"f0_Hz": round(f0, 2), "f0_kHz": round(f0 / 1000, 3), "f0_MHz": round(f0 / 1e6, 4),
            "characteristic_impedance_ohm": round(x, 2), "formula": "f0 = 1/(2π√(LC)), Z0=√(L/C)"}


@tool("calc_led_resistor", "calc", "LED 限流电阻", "Compute the LED series resistor, nearest E24 value, and power dissipation.",
      properties={"vsupply": {"type": "number"}, "vf": {"type": "number"}, "current_mA": {"type": "number"}},
      required=["vsupply", "vf", "current_mA"])
def _calc_led_resistor(args):
    vs, vf, i = _num(args, "vsupply"), _num(args, "vf"), _num(args, "current_mA") / 1000.0
    if vs <= vf:
        raise ValueError("supply voltage must exceed LED forward voltage")
    r = (vs - vf) / i
    r_e24 = _nearest_e24(r)
    actual_i = (vs - vf) / r_e24
    p = (vs - vf) * actual_i
    return {"resistor_ohm": round(r, 2), "nearest_e24_ohm": r_e24, "actual_current_mA": round(actual_i * 1000, 2),
            "resistor_power_mW": round(p * 1000, 2), "recommended_rating": "1/4W" if p < 0.2 else ("1/2W" if p < 0.4 else "1W"),
            "formula": "R=(Vs−Vf)/I"}


@tool("calc_ldo_power", "calc", "LDO 功耗与温升", "LDO dissipation, efficiency and junction temperature estimate.",
      properties={"vin": {"type": "number"}, "vout": {"type": "number"}, "iout": {"type": "number"},
                  "theta_ja": {"type": "number"}, "ta": {"type": "number"}, "tj_max": {"type": "number"}},
      required=["vin", "vout", "iout"])
def _calc_ldo_power(args):
    vin, vout, iout = _num(args, "vin"), _num(args, "vout"), _num(args, "iout")
    theta = _num(args, "theta_ja", 50.0)
    ta = _num(args, "ta", 25.0)
    tj_max = _num(args, "tj_max", 125.0)
    pd = (vin - vout) * iout
    tj = ta + pd * theta
    return {"dissipation_W": round(pd, 4), "efficiency_pct": round(vout / vin * 100, 2),
            "theta_ja_C_per_W": theta, "tj_C": round(tj, 1), "margin_C": round(tj_max - tj, 1),
            "ok": tj <= tj_max, "formula": "Pd=(Vin−Vout)·Iout, Tj=Ta+Pd·θJA"}


@tool("calc_buck_duty", "calc", "Buck 占空比与电感", "Buck converter duty cycle, inductor ripple current and minimum inductance.",
      properties={"vin": {"type": "number"}, "vout": {"type": "number"}, "fsw_khz": {"type": "number"},
                  "iout": {"type": "number"}, "ripple_ratio": {"type": "number"}}, required=["vin", "vout", "fsw_khz", "iout"])
def _calc_buck_duty(args):
    vin, vout, fsw, iout = _num(args, "vin"), _num(args, "vout"), _num(args, "fsw_khz") * 1000, _num(args, "iout")
    ratio = _num(args, "ripple_ratio", 0.3)
    if vout >= vin:
        raise ValueError("vout must be lower than vin for a buck converter")
    duty = vout / vin
    d_il = iout * ratio
    l_min = (vin - vout) * duty / (fsw * d_il)
    return {"duty": round(duty, 4), "duty_pct": round(duty * 100, 2), "delta_il_A": round(d_il, 3),
            "l_min_uH": round(l_min * 1e6, 2), "i_peak_A": round(iout + d_il / 2, 3),
            "formula": "D=Vout/Vin, ΔIL=Io·r, L=(Vin−Vout)·D/(fsw·ΔIL)"}


@tool("calc_555_astable", "calc", "555 多谐振荡", "NE555 astable frequency, high/low times and duty cycle.",
      properties={"r1": {"type": "number"}, "r2": {"type": "number"}, "c_value": {"type": "string"}}, required=["r1", "r2", "c_value"])
def _calc_555_astable(args):
    r1, r2, c = _num(args, "r1"), _num(args, "r2"), parse_quantity(args.get("c_value"), "F")
    f = 1.44 / ((r1 + 2 * r2) * c)
    th, tl = 0.693 * (r1 + r2) * c, 0.693 * r2 * c
    return {"frequency_Hz": round(f, 2), "t_high_ms": round(th * 1000, 4), "t_low_ms": round(tl * 1000, 4),
            "duty_pct": round((r1 + r2) / (r1 + 2 * r2) * 100, 2), "formula": "f=1.44/((R1+2R2)C)"}


@tool("calc_555_monostable", "calc", "555 单稳态", "NE555 monostable pulse width.",
      properties={"r": {"type": "number"}, "c_value": {"type": "string"}}, required=["r", "c_value"])
def _calc_555_monostable(args):
    r, c = _num(args, "r"), parse_quantity(args.get("c_value"), "F")
    return {"pulse_width_ms": round(1.1 * r * c * 1000, 4), "formula": "t=1.1·R·C"}


@tool("calc_opamp_gain", "calc", "运放增益", "Inverting / non-inverting op-amp gain and bandwidth hint.",
      properties={"topology": {"type": "string", "enum": ["inverting", "non-inverting", "diff"]},
                  "r_in": {"type": "number"}, "r_f": {"type": "number"}, "r1": {"type": "number"}, "r2": {"type": "number"},
                  "gbw_mhz": {"type": "number"}}, required=["topology"])
def _calc_opamp_gain(args):
    topo = args.get("topology")
    if topo == "inverting":
        r_in, r_f = _num(args, "r_in"), _num(args, "r_f")
        gain = -r_f / r_in
    elif topo == "non-inverting":
        r_f = float(args.get("r_f", args.get("r1", 0)) or 0)
        r_g = float(args.get("r_in", args.get("r2", 0)) or 0)
        if r_g == 0:
            raise ValueError("non-inverting topology needs r_in (or r2) > 0")
        gain = 1 + r_f / r_g
    else:
        r1, r2 = _num(args, "r1"), _num(args, "r2")
        gain = r2 / r1
    out = {"gain": round(gain, 4), "gain_db": round(20 * math.log10(abs(gain)), 2) if gain else None}
    if args.get("gbw_mhz") and abs(gain) > 0:
        out["closed_loop_bw_khz"] = round(_num(args, "gbw_mhz") * 1000 / abs(gain), 2)
    return out


@tool("calc_trace_width", "calc", "走线宽度 (IPC-2221)", "IPC-2221 conductor width for a current and temperature rise.",
      properties={"current_a": {"type": "number"}, "delta_t_c": {"type": "number"}, "copper_oz": {"type": "number"},
                  "layer": {"type": "string", "enum": ["external", "internal"]}}, required=["current_a"])
def _calc_trace_width(args):
    i = _num(args, "current_a")
    dt = _num(args, "delta_t_c", 10.0)
    oz = _num(args, "copper_oz", 1.0)
    layer = args.get("layer", "external")
    k = 0.048 if layer == "external" else 0.024
    area_mil2 = (i / (k * dt ** 0.44)) ** (1 / 0.725)
    thick_mil = oz * 1.378
    width_mil = area_mil2 / thick_mil
    width_mm = width_mil * 0.0254
    return {"width_mm": round(width_mm, 3), "width_mil": round(width_mil, 1), "area_mil2": round(area_mil2, 1),
            "recommended_mm": round(math.ceil(width_mm * 2) / 2 + 0.05, 2), "copper_oz": oz, "layer": layer,
            "formula": "A=(I/(k·ΔT^0.44))^(1/0.725), W=A/(oz·1.378)"}


@tool("calc_via_current", "calc", "过孔载流", "Plated through-hole via current capacity estimate (IPC-2152 style).",
      properties={"drill_mm": {"type": "number"}, "plating_um": {"type": "number"}, "delta_t_c": {"type": "number"}}, required=["drill_mm"])
def _calc_via_current(args):
    d = _num(args, "drill_mm")
    plating = _num(args, "plating_um", 25.0)
    dt = _num(args, "delta_t_c", 10.0)
    wall_mm = plating / 1000.0
    area_mil2 = math.pi * (d * 39.37) * (wall_mm * 39.37)
    current = 0.048 * (area_mil2 ** 0.725) * (dt ** 0.44)
    return {"wall_area_mil2": round(area_mil2, 2), "current_a": round(current, 2), "note": "single via, no thermal relief; derate for stacked vias"}


@tool("calc_thermal", "calc", "热设计估算", "Junction temperature from power, thermal resistance and ambient.",
      properties={"power_w": {"type": "number"}, "theta_ja": {"type": "number"}, "ta": {"type": "number"}, "tj_max": {"type": "number"}},
      required=["power_w", "theta_ja"])
def _calc_thermal(args):
    p, theta = _num(args, "power_w"), _num(args, "theta_ja")
    ta, tjmax = _num(args, "ta", 25.0), _num(args, "tj_max", 125.0)
    tj = ta + p * theta
    return {"tj_c": round(tj, 1), "rise_c": round(p * theta, 1), "max_power_at_ta_w": round((tjmax - ta) / theta, 3) if theta else None,
            "ok": tj <= tjmax, "formula": "Tj = Ta + P·θJA"}


@tool("calc_battery_life", "calc", "电池续航", "Battery runtime from capacity, average current and derating.",
      properties={"capacity_mah": {"type": "number"}, "avg_current_ma": {"type": "number"}, "derating": {"type": "number"}},
      required=["capacity_mah", "avg_current_ma"])
def _calc_battery_life(args):
    cap, cur = _num(args, "capacity_mah"), _num(args, "avg_current_ma")
    derate = _num(args, "derating", 0.85)
    hours = cap * derate / cur
    return {"hours": round(hours, 2), "days": round(hours / 24, 2), "usable_mah": round(cap * derate, 1),
            "formula": "t = C·η / I"}


@tool("calc_crystal_load_caps", "calc", "晶振负载电容", "Crystal load capacitor values from CL and stray capacitance.",
      properties={"cl_pf": {"type": "number"}, "cstray_pf": {"type": "number"}}, required=["cl_pf"])
def _calc_crystal_load_caps(args):
    cl, cs = _num(args, "cl_pf"), _num(args, "cstray_pf", 4.0)
    c = 2 * (cl - cs)
    return {"c1_pf": round(c, 2), "c2_pf": round(c, 2), "nearest_pf": round(c * 2) / 2, "formula": "C1=C2=2(CL−Cstray)"}


@tool("calc_i2c_pullup", "calc", "I2C 上拉电阻", "I2C pull-up range from bus capacitance, speed and sink current.",
      properties={"vdd": {"type": "number"}, "bus_cap_pf": {"type": "number"},
                  "speed_khz": {"type": "number", "enum": [100, 400, 1000]}, "sink_ma": {"type": "number"}}, required=["vdd", "bus_cap_pf"])
def _calc_i2c_pullup(args):
    vdd, c = _num(args, "vdd"), _num(args, "bus_cap_pf") * 1e-12
    speed = int(_num(args, "speed_khz", 100))
    tr = {100: 1000e-9, 400: 300e-9, 1000: 120e-9}.get(speed, 1000e-9)
    r_max = tr / (0.8473 * c)
    r_min = (vdd - 0.4) / (_num(args, "sink_ma", 3.0) / 1000.0)
    return {"r_max_ohm": round(r_max, 1), "r_min_ohm": round(r_min, 1), "recommended_ohm": round(min(max(2200, r_min * 1.2), r_max * 0.8)),
            "valid_range": r_min <= r_max, "formula": "Rp_max=tr/(0.8473·Cbus), Rp_min=(Vdd−0.4)/Iol"}


@tool("calc_rs485_termination", "calc", "RS-485 终端匹配", "RS-485 termination and failsafe bias resistor sizing.",
      properties={"vdd": {"type": "number"}, "nodes": {"type": "integer"}, "z0": {"type": "number"}}, required=[])
def _calc_rs485_termination(args):
    vdd, nodes, z0 = _num(args, "vdd", 5.0), int(_num(args, "nodes", 2)), _num(args, "z0", 120.0)
    r_bias = (vdd - 0.2) / 0.001 - 2 * z0 * (nodes - 1) if nodes > 1 else 1000
    return {"termination_ohm": round(z0, 1), "terminators": 2, "failsafe_bias_ohm": round(max(560, r_bias), 0),
            "note": "bias resistors at master only; keep stub < 30 cm"}


@tool("calc_pullup", "calc", "上拉电阻", "Pull-up resistor for a desired low-level voltage / sink current.",
      properties={"vdd": {"type": "number"}, "vol_max": {"type": "number"}, "sink_ma": {"type": "number"}}, required=["vdd"])
def _calc_pullup(args):
    vdd, vmax, sink = _num(args, "vdd"), _num(args, "vol_max", 0.4), _num(args, "sink_ma", 4.0) / 1000.0
    r = (vdd - vmax) / sink
    return {"pullup_ohm": round(r, 1), "nearest_e24_ohm": _nearest_e24(r), "current_ma": round((vdd - vmax) / _nearest_e24(r) * 1000, 3)}


@tool("calc_decoupling", "calc", "去耦电容", "Bulk decoupling capacitance for a load transient and allowed ripple.",
      properties={"i_step_a": {"type": "number"}, "dt_us": {"type": "number"}, "dv_mv": {"type": "number"}}, required=["i_step_a", "dt_us", "dv_mv"])
def _calc_decoupling(args):
    i, dt, dv = _num(args, "i_step_a"), _num(args, "dt_us") * 1e-6, _num(args, "dv_mv") * 1e-3
    c = i * dt / dv
    return {"bulk_capacitance_uF": round(c * 1e6, 2), "ceramic_count_100nF": max(1, math.ceil(i / 0.5)),
            "formula": "C = I·Δt/ΔV"}


@tool("calc_adc_resolution", "calc", "ADC 分辨率", "ADC LSB size and quantization error.",
      properties={"bits": {"type": "integer"}, "vref": {"type": "number"}}, required=["bits", "vref"])
def _calc_adc_resolution(args):
    bits, vref = int(_num(args, "bits")), _num(args, "vref")
    lsb = vref / (2 ** bits)
    return {"lsb_mv": round(lsb * 1000, 4), "counts": 2 ** bits, "quantization_error_mv": round(lsb * 500, 4)}


@tool("calc_pwm_duty", "calc", "PWM 占空比", "Duty cycle needed to average a target voltage from a digital output.",
      properties={"vin": {"type": "number"}, "vout": {"type": "number"}}, required=["vin", "vout"])
def _calc_pwm_duty(args):
    vin, vout = _num(args, "vin"), _num(args, "vout")
    duty = vout / vin
    return {"duty_pct": round(duty * 100, 2), "duty_8bit": int(round(duty * 255)), "ok": 0 <= duty <= 1}


@tool("calc_microstrip_impedance", "calc", "微带线阻抗", "Microstrip characteristic impedance estimate (Hammerstad-Jensen simplified).",
      properties={"h_mm": {"type": "number"}, "w_mm": {"type": "number"}, "t_mm": {"type": "number"}, "er": {"type": "number"}},
      required=["h_mm", "w_mm", "er"])
def _calc_microstrip_impedance(args):
    h, w, t, er = _num(args, "h_mm"), _num(args, "w_mm"), _num(args, "t_mm", 0.035), _num(args, "er", 4.3)
    z0 = 87 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))
    return {"z0_ohm": round(z0, 2), "er": er, "note": "approximation; verify with field solver for >1 GHz"}


@tool("calc_unit_convert", "calc", "单位换算", "Parse engineering notation (4k7, 100nF, 10uH, 2.2M) into base units.",
      properties={"value": {"type": "string"}}, required=["value"])
def _calc_unit_convert(args):
    raw = str(args.get("value") or "")
    v = parse_quantity(raw)
    return {"input": raw, "value": v, "in_ohm_or_base": v, "kilo": v / 1e3, "milli": v * 1e3, "micro": v * 1e6, "nano": v * 1e9}


@tool("calc_resistor_network", "calc", "电阻串并联", "Equivalent resistance for series or parallel resistor networks.",
      properties={"resistors": {"type": "array", "items": {"type": "number"}}, "mode": {"type": "string", "enum": ["series", "parallel"]}},
      required=["resistors", "mode"])
def _calc_resistor_network(args):
    vals = [float(v) for v in (args.get("resistors") or [])]
    if not vals:
        raise ValueError("resistors must not be empty")
    if args.get("mode") == "series":
        eq = sum(vals)
    else:
        eq = 1.0 / sum(1.0 / v for v in vals)
    return {"equivalent_ohm": round(eq, 4), "count": len(vals), "mode": args.get("mode")}


# ===========================================================================
# PCB ENGINE
# ===========================================================================


def _studio():
    from app.studio import autorouter, design, drc, exporters, model3d, prompt_parser
    return prompt_parser, design, autorouter, drc, exporters, model3d


def _spec_for(prompt: str) -> dict[str, Any]:
    prompt_parser, *_ = _studio()
    return prompt_parser.parse_prompt_local(prompt)


@tool("pcb_parse_prompt", "pcb", "解析硬件需求", "Turn a natural-language board request into a structured hardware spec.",
      properties={"prompt": {"type": "string"}}, required=["prompt"])
def _pcb_parse(args):
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    return _spec_for(prompt)


@tool("pcb_build_design", "pcb", "生成原理图与布局", "Build netlist, BOM and placement from a board request.",
      properties={"prompt": {"type": "string"}}, required=["prompt"])
def _pcb_build(args):
    _, design, *_ = _studio()
    prompt = str(args.get("prompt") or "")
    spec = _spec_for(prompt)
    d = design.build_design(spec)
    return {
        "spec": spec,
        "components": [{"ref": c.get("ref"), "name": c.get("name"), "value": c.get("value"), "package": c.get("package"), "role": c.get("role")} for c in d.get("components", [])],
        "nets": [{"name": n.get("name"), "pins": n.get("pins")} for n in d.get("nets", [])],
        "bom": d.get("bom"),
        "board": d.get("board") or spec.get("board"),
    }


@tool("pcb_full_flow", "pcb", "完整 PCB 流程", "Run design → auto-route → DRC → 3D scene for a board request and return a compact report.",
      properties={"prompt": {"type": "string"}, "strategy": {"type": "string", "enum": ["fast", "balanced", "quality", "dense"]},
                  "chamfer": {"type": "boolean"}}, required=["prompt"])
def _pcb_flow(args):
    from . import flow as flow_mod
    res = flow_mod.run_pipeline(str(args.get("prompt") or ""), strategy=str(args.get("strategy") or "balanced"),
                                chamfer=args.get("chamfer", True))
    return {k: res[k] for k in ("spec", "summary", "components", "bom", "drc", "route", "scene", "timings") if k in res}


@tool("pcb_route", "pcb", "自动布线", "Run the two-layer A* maze router on a board request, with rip-up and reroute on failed nets.",
      properties={"prompt": {"type": "string"}, "strategy": {"type": "string", "enum": ["fast", "balanced", "quality", "dense"]},
                  "rip_up_passes": {"type": "number"}},
      required=["prompt"])
def _pcb_route(args):
    _, design, autorouter, *_ = _studio()
    spec = _spec_for(str(args.get("prompt") or ""))
    spec["route_strategy"] = str(args.get("strategy") or spec.get("route_strategy") or "balanced")
    if args.get("rip_up_passes") is not None:
        spec["rip_up_passes"] = int(args["rip_up_passes"])
    d = design.build_design(spec)
    routing = autorouter.route_board(d, spec)
    return {"summary": routing.get("summary"), "spec": {k: spec.get(k) for k in ("layers", "width_mm", "height_mm", "strategy")}}


@tool("pcb_drc", "pcb", "设计规则检查",
      "Run DRC on a board request. Optional checks: dangling traces, per-net via limit and minimum trace length.",
      properties={"prompt": {"type": "string"}, "drc_options": {"type": "object"}}, required=["prompt"])
def _pcb_drc(args):
    _, design, autorouter, drc, *_ = _studio()
    spec = _spec_for(str(args.get("prompt") or ""))
    if args.get("drc_options"):
        spec["drc_options"] = dict(args["drc_options"])
    d = design.build_design(spec)
    routing = autorouter.route_board(d, spec)
    res = drc.run_drc(d, routing, spec)
    return {"clean": res.get("clean"), "violation_count": res.get("violation_count"), "counts_by_rule": res.get("counts_by_rule"),
            "violations": (res.get("violations") or [])[:10], "rules": res.get("rules")}


@tool("pcb_manufacturability", "pcb", "可制造性评分",
      "Score routing completeness, layer balance, via density and DRC risk with concrete improvement advice.",
      properties={"prompt": {"type": "string"}}, required=["prompt"])
def _pcb_manufacturability(args):
    _, design, autorouter, drc, *_ = _studio()
    spec = _spec_for(str(args.get("prompt") or ""))
    d = design.build_design(spec)
    routing = autorouter.route_board(d, spec)
    res = drc.run_drc(d, routing, spec)
    return drc.manufacturability_report(d, routing, spec, res)


@tool("pcb_export", "pcb", "导出制造文件", "Export Gerber/BOM/CPL/netlist/manifest/STL for a board request (text or size summary).",
      properties={"prompt": {"type": "string"}, "kind": {"type": "string", "enum": ["gerber", "bom", "cpl", "netlist", "manifest", "stl", "obj"]},
                  "max_chars": {"type": "integer"}}, required=["prompt", "kind"])
def _pcb_export(args):
    _, design, autorouter, drc, exporters, model3d = _studio()
    prompt = str(args.get("prompt") or "")
    spec = _spec_for(prompt)
    d = design.build_design(spec)
    routing = autorouter.route_board(d, spec)
    kind = args.get("kind")
    if kind == "bom":
        return {"kind": kind, "text": exporters.bom_csv(d)}
    if kind == "cpl":
        return {"kind": kind, "text": exporters.cpl_csv(d)}
    if kind == "netlist":
        return {"kind": kind, "text": exporters.netlist_csv(d, routing)}
    if kind == "manifest":
        return {"kind": kind, "text": exporters.manifest_json("wb", prompt, spec, d, routing)}
    if kind == "stl":
        data = exporters.stl_bytes(d, routing, spec)
        return {"kind": kind, "bytes": len(data), "facets": data.count(b"facet normal")}
    if kind == "obj":
        text = exporters.obj_text(d, routing, spec)
        return {"kind": kind, "bytes": len(text.encode("utf-8"))}
    zip_bytes = exporters.gerber_zip("wb", prompt, spec, d, routing)
    return {"kind": "gerber", "bytes": len(zip_bytes), "files": ["GTL", "GBL", "GTS", "GBS", "GTO", "GKO", "DRL", "BOM", "CPL"]}


# ===========================================================================
# BOM
# ===========================================================================


@tool("bom_parse", "bom", "解析 BOM CSV", "Parse a BOM CSV (columns: designator/comment/footprint/quantity or Chinese aliases).",
      properties={"csv_text": {"type": "string"}}, required=["csv_text"])
def _bom_parse(args):
    text = str(args.get("csv_text") or "").strip()
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for row in reader:
        norm = {str(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        qty_raw = norm.get("quantity") or norm.get("qty") or norm.get("数量") or "1"
        try:
            qty = int(float(qty_raw))
        except ValueError:
            qty = 1
        rows.append({
            "designator": norm.get("designator") or norm.get("ref") or norm.get("位号") or norm.get("reference") or "",
            "comment": norm.get("comment") or norm.get("value") or norm.get("型号") or norm.get("mpn") or "",
            "footprint": norm.get("footprint") or norm.get("package") or norm.get("封装") or "",
            "quantity": max(1, qty),
        })
    return {"rows": rows, "line_count": len(rows)}


@tool("bom_cost", "bom", "BOM 成本", "Sum BOM line costs with quantities and optional assembly overhead.",
      properties={"items": {"type": "array", "items": {"type": "object"}}, "overhead_pct": {"type": "number"}}, required=["items"])
def _bom_cost(args):
    items = args.get("items") or []
    lines = []
    total = 0.0
    for it in items:
        qty = int(it.get("quantity") or it.get("qty") or 1)
        price = float(it.get("price") or 0)
        ext = qty * price
        total += ext
        lines.append({"name": it.get("name") or it.get("comment") or "", "qty": qty, "price": price, "extended": round(ext, 4)})
    overhead = float(args.get("overhead_pct") or 0)
    return {"lines": lines, "subtotal": round(total, 4), "overhead": round(total * overhead / 100, 4),
            "total": round(total * (1 + overhead / 100), 4), "currency": "CNY"}


@tool("bom_match_lcsc", "bom", "BOM 匹配立创料号", "Match BOM lines to LCSC catalog parts with stock/price and estimate cost.",
      properties={"items": {"type": "array", "items": {"type": "object"}}, "in_stock": {"type": "boolean"}}, required=["items"])
def _bom_match(args):
    from . import catalog as cat
    store = cat.get_store()
    matched = []
    total = 0.0
    for it in (args.get("items") or [])[:60]:
        key = str(it.get("mpn") or it.get("comment") or it.get("name") or "").strip()
        qty = int(it.get("quantity") or it.get("qty") or 1)
        if not key:
            continue
        res = store.search(key, in_stock=True if args.get("in_stock", True) else None, limit=3, sort="relevance")
        best = res["items"][0] if res["items"] else None
        if best:
            total += qty * float(best.get("price") or 0)
        matched.append({
            "input": key, "qty": qty,
            "match": {k: best.get(k) for k in ("code", "mpn", "brand", "package", "stock", "price")} if best else None,
            "candidates": [{"code": c["code"], "mpn": c["mpn"], "stock": c["stock"], "price": c["price"]} for c in res["items"][:3]],
        })
    return {"items": matched, "matched": sum(1 for m in matched if m["match"]), "total": len(matched), "estimated_cost": round(total, 4)}


@tool("bom_risk_check", "bom", "BOM 风险检查", "Flag BOM lines that are out of stock, missing price, or have no catalog match.",
      properties={"items": {"type": "array", "items": {"type": "object"}}}, required=["items"])
def _bom_risk_check(args):
    from . import catalog as cat
    store = cat.get_store()
    risks = []
    for it in (args.get("items") or [])[:60]:
        key = str(it.get("code") or it.get("mpn") or it.get("comment") or "").strip()
        if not key:
            continue
        rec = store.get(key) if key.upper().startswith("C") else None
        if rec is None:
            res = store.search(key, limit=1)
            rec = res["items"][0] if res["items"] else None
        if rec is None:
            risks.append({"input": key, "risk": "no_catalog_match"})
        elif not rec.get("in_stock"):
            risks.append({"input": key, "code": rec["code"], "risk": "out_of_stock"})
        elif not rec.get("price"):
            risks.append({"input": key, "code": rec["code"], "risk": "missing_price"})
    return {"risks": risks, "checked": min(len(args.get("items") or []), 60), "clean": not risks}


# ===========================================================================
# RESEARCH / WEB
# ===========================================================================


@tool("web_search", "research", "联网搜索", "Search the web (Bing, Stack Exchange, GitHub) with caching.",
      properties={"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, required=["query"])
def _web_search(args):
    from . import web_search
    return web_search.search(str(args.get("query") or ""), limit=int(args.get("limit") or 8))


@tool("datasheet_lookup", "research", "数据手册检索", "Find datasheet links for a part number via web search.",
      properties={"part": {"type": "string"}}, required=["part"])
def _datasheet_lookup(args):
    from . import web_search
    part = str(args.get("part") or "").strip()
    res = web_search.search(f"{part} datasheet PDF", limit=6)
    links = [r for r in res["results"] if any(k in (r.get("url", "") + r.get("title", "")).lower() for k in ("datasheet", "pdf", "alldatasheet", "st.com", "ti.com", "pdf1"))]
    return {"part": part, "links": links[:5], "results": res["results"][:6], "search_url": web_search.search_url(f"{part} datasheet")}


@tool("research_hardware", "research", "硬件综合调研", "Combine web search, catalog lookups and local reasoning for a hardware topic.",
      properties={"query": {"type": "string"}}, required=["query"])
def _research_hardware(args):
    from . import catalog as cat, reasoning, web_search
    query = str(args.get("query") or "").strip()
    web = web_search.search(query, limit=6)
    codes = re.findall(r"\bC\d{3,9}\b", query.upper())
    store = cat.get_store()
    parts = [store.get(c) for c in codes[:4]]
    catalog_hits = store.search(query, limit=5) if query else {"items": [], "total": 0}
    local = reasoning.analyze_local(query)
    return {"query": query, "web": web["results"][:6], "catalog_total": catalog_hits.get("total", 0),
            "catalog_hits": [{k: i.get(k) for k in ("code", "mpn", "brand", "package", "stock", "price")} for i in catalog_hits.get("items", [])],
            "parts": [p for p in parts if p], "intent": local.get("intent"), "keywords": local.get("keywords"),
            "search_url": web_search.search_url(query)}


# ===========================================================================
# AI / REASONING / PROVIDERS
# ===========================================================================


@tool("reason", "ai", "快速推理", "Run the fast reasoning pipeline: local analysis → parallel evidence → LLM synthesis → self-check.",
      properties={"query": {"type": "string"}, "use_web": {"type": "boolean"}, "use_llm": {"type": "boolean"},
                  "depth": {"type": "string", "enum": ["fast", "auto", "deep"]}}, required=["query"])
def _reason(args):
    from . import reasoning
    return reasoning.reason(str(args.get("query") or ""), use_web=args.get("use_web", True),
                            use_llm=args.get("use_llm", True), depth=str(args.get("depth") or "auto"))


@tool("providers_list", "ai", "模型厂商列表", "List all supported LLM providers with key status (masked).", properties={})
def _providers_list(_args):
    from . import providers
    return providers.list_providers()


@tool("providers_status", "ai", "当前模型状态", "Show the active provider/model and whether a key is configured.", properties={})
def _providers_status(_args):
    from . import providers
    return providers.active_status()


@tool("llm_chat", "ai", "调用大模型", "Send a prompt to the active (or specified) LLM provider.",
      properties={"prompt": {"type": "string"}, "provider": {"type": "string"}, "model": {"type": "string"},
                  "temperature": {"type": "number"}, "max_tokens": {"type": "integer"}}, required=["prompt"])
def _llm_chat(args):
    from . import providers
    res = providers.chat([{"role": "user", "content": str(args.get("prompt") or "")}], provider=args.get("provider"),
                         model=args.get("model"), temperature=float(args.get("temperature", 0.2)),
                         max_tokens=int(args.get("max_tokens") or 800))
    return res


# ===========================================================================
# LEGACY CLI
# ===========================================================================


@tool("legacy_commands", "legacy", "旧版 CLI 命令", "List commands of the legacy hw_audit / hardwareengineer CLI.", properties={})
def _legacy_commands(_args):
    from . import legacy_cli
    return legacy_cli.list_commands()


@tool("legacy_run", "legacy", "运行旧版 CLI", "Run a legacy CLI command (e.g. 'engine list', 'modes', 'taxonomy', 'calc 4k7') and capture output.",
      properties={"args": {"type": "string"}, "timeout_s": {"type": "number"}}, required=["args"])
def _legacy_run(args):
    from . import legacy_cli
    return legacy_cli.run(str(args.get("args") or ""), timeout=float(args.get("timeout_s") or 30))


# ===========================================================================
# SYSTEM / PROJECTS
# ===========================================================================


@tool("system_overview", "system", "系统总览", "Catalog, providers, tools and legacy CLI at a glance.", properties={})
def _system_overview(_args):
    from . import agent_config, catalog as cat, legacy_cli, providers
    store = cat.get_store()
    stats = store.stats()
    return {
        "catalog": {k: stats[k] for k in ("total", "shard_count", "largest_shard_bytes", "disk_bytes", "memory_budget_bytes", "rss_bytes")},
        "providers": providers.active_status(),
        "tools": len(TOOLS),
        "tool_groups": groups_summary(),
        "legacy": legacy_cli.status(),
        "board_creation": {
            "requires_api_key": True,
            "api_key_configured": bool(agent_config.global_api_key_status().get("configured")),
            "message": "创建电路板前必须配置 AI API Key（服务商或 AI Lab）",
        },
    }


@tool("project_list", "system", "项目列表", "List generated workbench projects (no absolute paths).", properties={})
def _project_list(_args):
    from . import store
    return {"projects": store.list_projects()}


@tool("project_get", "system", "项目详情", "Get a generated project by id.", properties={"id": {"type": "string"}}, required=["id"])
def _project_get(args):
    from . import store
    proj = store.get_project(str(args.get("id") or ""))
    if not proj:
        raise KeyError("project not found")
    return proj


@tool("tool_list", "system", "工具列表", "List registered tools, optionally filtered by group.", properties={"group": {"type": "string"}})
def _tool_list(args):
    return {"tools": list_tools(args.get("group") or None), "groups": groups_summary()}


# ===========================================================================
# CIRCUIT SIMULATION (SPICE-like engine in app.workbench.sim)
# ===========================================================================

_SIM_OPT_KEYS = ("tstop", "tstep", "max_steps", "integration", "source", "start", "stop", "step",
                 "fstart", "fstop", "points", "sweep")


def _sim_options(args: dict[str, Any], record: int = 200) -> dict[str, Any]:
    opts: dict[str, Any] = {}
    for key in _SIM_OPT_KEYS:
        if args.get(key) is not None:
            opts[key] = args[key]
    try:
        opts["max_record"] = int(args.get("max_points") or record)
    except (TypeError, ValueError):
        opts["max_record"] = record
    return opts


def _sim_run(args: dict[str, Any], analysis: str | None = None) -> dict[str, Any]:
    from . import sim as sim_engine
    res = sim_engine.simulate(str(args.get("netlist") or ""), analysis, _sim_options(args))
    if not res.get("ok"):
        raise ValueError("; ".join(res.get("errors") or ["仿真失败"]))
    return res


_SIM_NETLIST_PROP = {"type": "string", "description": "SPICE 风格网表文本，例如 V1 in 0 5 / R1 in out 1k / C1 out 0 100n / .tran 10u 5m"}


@tool("sim_run", "sim", "电路仿真（自动分析）",
      "Simulate a SPICE-like netlist. Analysis auto-detects .tran/.dc/.ac/.op or infer from sources; returns node waveforms, metrics and operating point.",
      properties={
          "netlist": _SIM_NETLIST_PROP,
          "analysis": {"type": "string", "enum": ["auto", "op", "tran", "dc", "ac"]},
          "tstop": {"type": "number"}, "tstep": {"type": "number"},
          "source": {"type": "string"}, "start": {"type": "number"}, "stop": {"type": "number"}, "step": {"type": "number"},
          "fstart": {"type": "number"}, "fstop": {"type": "number"}, "points": {"type": "number"},
          "sweep": {"type": "string", "enum": ["dec", "oct", "lin"]},
          "max_steps": {"type": "number"}, "integration": {"type": "string", "enum": ["trap", "be"]},
          "max_points": {"type": "number"},
      }, required=["netlist"])
def _sim_run_tool(args):
    analysis = str(args.get("analysis") or "auto")
    return _sim_run(args, None if analysis == "auto" else analysis)


@tool("sim_parse_netlist", "sim", "解析网表", "Parse and validate a netlist: nodes, elements, analyses and warnings (no simulation).",
      properties={"netlist": _SIM_NETLIST_PROP}, required=["netlist"])
def _sim_parse_tool(args):
    from . import sim as sim_engine
    net = sim_engine.parse_netlist(str(args.get("netlist") or ""))
    return {"ok": not net.errors, "title": net.title, "nodes": net.nodes, "elements": [sim_engine._describe(e) for e in net.elements],
            "analyses": net.analyses, "warnings": net.warnings, "errors": net.errors}


@tool("sim_op", "sim", "直流工作点", "Solve the DC operating point: node voltages, branch currents, device operating points (diode/BJT/MOS/op-amp regions).",
      properties={"netlist": _SIM_NETLIST_PROP}, required=["netlist"])
def _sim_op_tool(args):
    return _sim_run(args, "op")


@tool("sim_tran", "sim", "瞬态仿真", "Transient (time-domain) simulation: waveforms for all nodes, min/max/rms/frequency/rise-time metrics.",
      properties={"netlist": _SIM_NETLIST_PROP, "tstop": {"type": "number"}, "tstep": {"type": "number"},
                  "max_steps": {"type": "number"}, "integration": {"type": "string", "enum": ["trap", "be"]},
                  "max_points": {"type": "number"}}, required=["netlist"])
def _sim_tran_tool(args):
    return _sim_run(args, "tran")


@tool("sim_dc", "sim", "直流扫描", "DC sweep of a voltage/current source: sweep values and node voltage curves.",
      properties={"netlist": _SIM_NETLIST_PROP, "source": {"type": "string"}, "start": {"type": "number"},
                  "stop": {"type": "number"}, "step": {"type": "number"}, "max_points": {"type": "number"}}, required=["netlist"])
def _sim_dc_tool(args):
    return _sim_run(args, "dc")


@tool("sim_ac", "sim", "交流小信号分析", "AC small-signal frequency response: gain in dB and phase for every node, -3 dB cutoff frequencies, bandwidth.",
      properties={"netlist": _SIM_NETLIST_PROP, "fstart": {"type": "number"}, "fstop": {"type": "number"},
                  "points": {"type": "number"}, "sweep": {"type": "string", "enum": ["dec", "oct", "lin"]},
                  "max_points": {"type": "number"}}, required=["netlist"])
def _sim_ac_tool(args):
    return _sim_run(args, "ac")


@tool("sim_help", "sim", "仿真语法帮助", "Netlist syntax reference for the simulation engine (elements, sources, directives, suffixes).", properties={})
def _sim_help_tool(_args):
    from . import sim as sim_engine
    return sim_engine.netlist_help()


@tool("sim_monte_carlo", "sim", "蒙特卡洛容差分析",
      "Deterministic seeded Monte Carlo: perturb R/C/L tolerances and report mean, sigma, percentiles and histogram for one observed node.",
      properties={
          "netlist": _SIM_NETLIST_PROP,
          "analysis": {"type": "string", "enum": ["auto", "op", "tran", "dc", "ac"]},
          "runs": {"type": "number"}, "tolerance": {"type": "number"}, "seed": {"type": "number"},
          "watch": {"type": "string"}, "distribution": {"type": "string", "enum": ["uniform", "gaussian"]},
          "max_points": {"type": "number"},
      }, required=["netlist"])
def _sim_monte_carlo_tool(args):
    from . import sim as sim_engine
    opts = _sim_options(args)
    res = sim_engine.monte_carlo(
        str(args.get("netlist") or ""), analysis=str(args.get("analysis") or "auto"),
        runs=int(args.get("runs") or 100), tolerance=float(args.get("tolerance") if args.get("tolerance") is not None else 0.05),
        seed=int(args.get("seed") or 20261218), watch=str(args.get("watch") or ""),
        distribution=str(args.get("distribution") or "uniform"), options=opts,
    )
    if not res.get("ok"):
        raise ValueError("; ".join(res.get("errors") or ["蒙特卡洛分析失败"]))
    return res


@tool("sim_fourier", "sim", "傅里叶与失真分析",
      "Fourier/THD analysis of a transient waveform: harmonic amplitudes, THD percent, SNR and DC offset (hand-written DFT).",
      properties={
          "netlist": _SIM_NETLIST_PROP, "node": {"type": "string"}, "harmonics": {"type": "number"},
          "fundamental_hz": {"type": "number"}, "tstop": {"type": "number"}, "tstep": {"type": "number"},
          "max_points": {"type": "number"},
      }, required=["netlist"])
def _sim_fourier_tool(args):
    from . import sim as sim_engine
    res = _sim_run(args, "tran")
    out = sim_engine.fourier_from_tran(
        res["tran"], node=str(args.get("node") or ""),
        harmonics=int(args.get("harmonics") or 10),
        fundamental_hz=float(args.get("fundamental_hz") or 0.0),
    )
    if not out.get("ok"):
        raise ValueError("; ".join(out.get("errors") or ["傅里叶分析失败"]))
    return out


@tool("sim_svg", "sim", "导出 SVG 原理图",
      "Render a netlist into a hand-written SVG schematic with wires, rails, symbols and labels (no drawing library).",
      properties={"netlist": _SIM_NETLIST_PROP, "width": {"type": "number"}}, required=["netlist"])
def _sim_svg_tool(args):
    from . import sim as sim_engine
    res = sim_engine.schematic_svg(str(args.get("netlist") or ""), width=int(args.get("width") or 960))
    if not res.get("ok"):
        raise ValueError("; ".join(res.get("errors") or ["SVG 生成失败"]))
    return res
