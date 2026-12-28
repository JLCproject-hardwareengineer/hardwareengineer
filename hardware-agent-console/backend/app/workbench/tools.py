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
    "footprint": "自定义封装",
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
    """Execute a registered tool.

    Strict global gate: without a configured API key EVERY tool call is rejected with
    ``code=api_key_required`` (no local bypass), matching the product contract that the
    system is unusable until the user configures an API key.
    """
    spec = TOOLS.get(name)
    if not spec:
        return {"ok": False, "tool": name, "error": f"unknown tool: {name}", "result": None, "ms": 0}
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


@tool("calc_rc_charge", "calc", "RC 充电时间与能量",
      "RC charge time to a target voltage, time constant, 5τ settling time, capacitor energy and peak inrush current.",
      properties={"vin": {"type": "number"}, "r": {"type": "number"}, "c_value": {"type": "string"},
                  "v_target": {"type": "number"}}, required=["vin", "r", "c_value", "v_target"])
def _calc_rc_charge(args):
    vin, r, vt = _num(args, "vin"), _num(args, "r"), _num(args, "v_target")
    c = parse_quantity(args.get("c_value"), "F")
    if r <= 0 or c <= 0 or vin <= 0:
        raise ValueError("vin, r and c must be positive")
    ratio = min(max(vt / vin, 0.0), 0.999999)
    tau = r * c
    t = -tau * math.log(1 - ratio)
    return {
        "tau_ms": round(tau * 1000, 4),
        "charge_time_ms": round(t * 1000, 4),
        "settling_5tau_ms": round(5 * tau * 1000, 4),
        "peak_current_ma": round(vin / r * 1000, 3),
        "energy_mj": round(0.5 * c * vin * vin * 1000, 4),
        "charge_uc": round(c * vin * 1e6, 4),
        "formula": "t = -R·C·ln(1 - Vt/Vin), E = ½·C·V², Q = C·V",
    }


@tool("calc_boost_duty", "calc", "Boost 升压占空比与电感",
      "Ideal boost converter duty cycle, average/peak inductor current, ripple, minimum inductance and output ripple.",
      properties={"vin": {"type": "number"}, "vout": {"type": "number"}, "iout": {"type": "number"},
                  "f_sw_hz": {"type": "number"}, "ripple_ratio": {"type": "number"},
                  "l_value": {"type": "string"}, "c_value": {"type": "string"}},
      required=["vin", "vout", "iout", "f_sw_hz"])
def _calc_boost_duty(args):
    vin, vout, iout, fsw = _num(args, "vin"), _num(args, "vout"), _num(args, "iout"), _num(args, "f_sw_hz")
    if vin <= 0 or vout <= vin or fsw <= 0:
        raise ValueError("boost requires 0 < vin < vout and f_sw_hz > 0")
    ripple_ratio = _num(args, "ripple_ratio", 0.3)
    duty = 1.0 - vin / vout
    i_avg = iout / (1.0 - duty)
    delta_i = ripple_ratio * i_avg
    l_min = vin * duty / (delta_i * fsw)
    out: dict[str, Any] = {
        "duty_pct": round(duty * 100, 2),
        "inductor_avg_a": round(i_avg, 3),
        "inductor_peak_a": round(i_avg + delta_i / 2, 3),
        "ripple_ratio": ripple_ratio,
        "min_inductance_uH": round(l_min * 1e6, 3),
        "note": "ideal (lossless) boost; real duty is higher due to diode/MOSFET drops and DCR",
    }
    if args.get("l_value"):
        l = parse_quantity(args["l_value"], "H")
        di = vin * duty / (l * fsw)
        out["inductor_value_uH"] = round(l * 1e6, 3)
        out["ripple_a"] = round(di, 3)
        out["inductor_peak_a"] = round(i_avg + di / 2, 3)
    if args.get("c_value"):
        c = parse_quantity(args["c_value"], "F")
        out["output_ripple_mv"] = round(iout * duty / (fsw * c) * 1000, 3)
    return out


@tool("calc_mosfet_gate_drive", "calc", "MOSFET 栅极驱动",
      "Gate drive current, switching time from total gate charge Qg, gate drive power and gate resistor power.",
      properties={"qg_nc": {"type": "number"}, "vgs": {"type": "number"}, "f_sw_hz": {"type": "number"},
                  "i_drive_ma": {"type": "number"}, "r_gate_ohm": {"type": "number"}},
      required=["qg_nc", "vgs", "f_sw_hz"])
def _calc_mosfet_gate_drive(args):
    qg, vgs, fsw = _num(args, "qg_nc") * 1e-9, _num(args, "vgs"), _num(args, "f_sw_hz")
    if qg <= 0 or vgs <= 0 or fsw <= 0:
        raise ValueError("qg_nc, vgs and f_sw_hz must be positive")
    p_drive = qg * vgs * fsw
    i_drive = _num(args, "i_drive_ma", 0.0) / 1000.0
    if i_drive <= 0 and args.get("r_gate_ohm"):
        i_drive = vgs / _num(args, "r_gate_ohm")
    out: dict[str, Any] = {
        "gate_charge_uc": round(qg * 1e6, 4),
        "gate_drive_power_mw": round(p_drive * 1000, 4),
        "gate_resistor_power_mw": round(p_drive * 500, 4),
        "formula": "P_gate = Qg·Vgs·f_sw, t_sw ≈ Qg/I_drive",
    }
    if i_drive > 0:
        out["drive_current_ma"] = round(i_drive * 1000, 2)
        out["switching_time_ns"] = round(qg / i_drive * 1e9, 2)
    if args.get("r_gate_ohm"):
        out["gate_resistor_ohm"] = _num(args, "r_gate_ohm")
        out["rc_gate_time_ns"] = round(_num(args, "r_gate_ohm") * qg / vgs * 1e9, 2)
    return out


@tool("calc_db_convert", "calc", "dB / dBm / 功率换算",
      "Convert between dB, linear ratio, dBm, mW and Vrms (50 Ω).",
      properties={"value": {"type": "number"}, "kind": {"type": "string", "enum": ["ratio", "db", "dbm", "vrms50"]}},
      required=["value", "kind"])
def _calc_db_convert(args):
    v, kind = _num(args, "value"), str(args.get("kind") or "ratio")
    if kind == "ratio":
        if v <= 0:
            raise ValueError("ratio must be > 0")
        db = 20 * math.log10(v)
        return {"kind": kind, "value": v, "db": round(db, 3), "power_ratio": round(v * v, 6), "dbm": round(db + 30, 3)}
    if kind == "db":
        ratio = 10 ** (v / 20)
        return {"kind": kind, "value": v, "voltage_ratio": round(ratio, 6), "power_ratio": round(10 ** (v / 10), 6),
                "dbm": round(v + 30, 3)}
    if kind == "dbm":
        mw = 10 ** (v / 10)
        w = mw / 1000.0
        return {"kind": kind, "value": v, "milliwatt": round(mw, 6), "watt": round(w, 9),
                "vrms_50ohm": round(math.sqrt(w * 50.0), 6), "vpp_50ohm": round(2 * math.sqrt(2) * math.sqrt(w * 50.0), 6)}
    if kind == "vrms50":
        if v < 0:
            raise ValueError("vrms must be >= 0")
        w = v * v / 50.0
        dbm = 10 * math.log10(w * 1000) if w > 0 else float("-inf")
        return {"kind": kind, "value": v, "watt": round(w, 9), "milliwatt": round(w * 1000, 6),
                "dbm": round(dbm, 3) if w > 0 else None, "vpp_50ohm": round(2 * math.sqrt(2) * v, 6)}
    raise ValueError(f"unknown kind: {kind}")


@tool("calc_uart_baud", "calc", "UART 波特率分频",
      "USARTDIV / BRR mantissa & fraction for a given clock and baud rate, actual baud and error %.",
      properties={"fclk_hz": {"type": "number"}, "baud": {"type": "number"},
                  "oversampling": {"type": "integer", "enum": [8, 16]}}, required=["fclk_hz", "baud"])
def _calc_uart_baud(args):
    fclk, baud = _num(args, "fclk_hz"), _num(args, "baud")
    ovs = int(args.get("oversampling") or 16)
    if fclk <= 0 or baud <= 0 or ovs not in (8, 16):
        raise ValueError("fclk_hz and baud must be positive, oversampling must be 8 or 16")
    div = fclk / (ovs * baud)
    mant = int(div)
    frac = int(round((div - mant) * ovs))
    if frac >= ovs:
        mant, frac = mant + 1, 0
    actual = fclk / (ovs * (mant + frac / ovs))
    return {
        "usartdiv": round(div, 4), "mantissa": mant, "fraction": frac,
        "brr_hex": hex((mant << 4) | frac), "oversampling": ovs,
        "actual_baud": round(actual, 2), "error_pct": round((actual - baud) / baud * 100, 4),
        "ok": abs((actual - baud) / baud) <= 0.02,
    }


@tool("calc_can_bit_timing", "calc", "CAN 位时序",
      "Find prescaler / time-quantum split for a CAN baud rate and sample point from the peripheral clock.",
      properties={"fclk_hz": {"type": "number"}, "baud": {"type": "number"},
                  "sample_point_pct": {"type": "number"}}, required=["fclk_hz", "baud"])
def _calc_can_bit_timing(args):
    fclk, baud = _num(args, "fclk_hz"), _num(args, "baud")
    sp = _num(args, "sample_point_pct", 87.5)
    if fclk <= 0 or baud <= 0:
        raise ValueError("fclk_hz and baud must be positive")
    best = None
    for ntq in range(8, 26):
        brp = round(fclk / (baud * ntq))
        if brp < 1:
            continue
        actual = fclk / (brp * ntq)
        err = abs(actual - baud) / baud
        tseg1 = max(1, min(ntq - 2, int(round(ntq * sp / 100.0)) - 1))
        tseg2 = ntq - 1 - tseg1
        cand = {"prescaler": brp, "ntq": ntq, "sync_seg": 1, "tseg1": tseg1, "tseg2": tseg2,
                "actual_baud": round(actual, 2), "error_pct": round((actual - baud) / baud * 100, 4),
                "sample_point_pct": round((1 + tseg1) / ntq * 100, 2), "sjw": max(1, min(tseg2, 4))}
        if best is None or (err, abs(cand["sample_point_pct"] - sp)) < (best[0], abs(best[1]["sample_point_pct"] - sp)):
            best = (err, cand)
    if best is None:
        raise ValueError("no valid CAN timing for this clock/baud (clock too low)")
    out = best[1]
    out["ok"] = abs(out["error_pct"]) <= 1.0
    out["note"] = "sample point and SJW must be verified against the transceiver/MCU reference and bus length"
    return out


@tool("calc_awg_wire", "calc", "AWG 线径与压降",
      "Copper wire diameter/area from AWG, resistance per metre (with temperature), voltage drop, loss and current-density estimate.",
      properties={"awg": {"type": "integer"}, "length_m": {"type": "number"}, "current_a": {"type": "number"},
                  "temp_c": {"type": "number"}, "max_density_a_per_mm2": {"type": "number"}},
      required=["awg", "length_m", "current_a"])
def _calc_awg_wire(args):
    awg = int(_num(args, "awg"))
    length, current = _num(args, "length_m"), _num(args, "current_a")
    temp = _num(args, "temp_c", 20.0)
    density = _num(args, "max_density_a_per_mm2", 4.0)
    if not 0 <= awg <= 40 or length < 0 or current < 0:
        raise ValueError("awg must be 0..40, length_m and current_a must be >= 0")
    d = 0.127 * (92 ** ((36 - awg) / 39.0))
    area = math.pi * d * d / 4.0
    rho = 0.017241 * (1 + 0.00393 * (temp - 20.0))
    r_per_m = rho / area
    r_total = r_per_m * length
    drop = current * r_total
    return {
        "awg": awg, "diameter_mm": round(d, 4), "area_mm2": round(area, 5),
        "resistance_ohm_per_m": round(r_per_m, 6), "resistance_ohm": round(r_total, 5),
        "voltage_drop_v": round(drop, 4), "power_loss_w": round(current * current * r_total, 4),
        "current_density_a_per_mm2": round(current / area, 3),
        "suggested_max_current_a": round(area * density, 3),
        "note": "ampacity is a rule-of-thumb from current density (default 4 A/mm²); verify insulation rating, bundling and temperature rise",
    }


@tool("calc_opamp_slew", "calc", "运放压摆率与全功率带宽",
      "Full-power bandwidth from slew rate and peak output, or required slew rate for a given frequency/amplitude.",
      properties={"slew_v_per_us": {"type": "number"}, "vpeak": {"type": "number"}, "freq_hz": {"type": "number"}},
      required=["slew_v_per_us", "vpeak"])
def _calc_opamp_slew(args):
    sr, vpk = _num(args, "slew_v_per_us"), _num(args, "vpeak")
    if sr <= 0 or vpk <= 0:
        raise ValueError("slew_v_per_us and vpeak must be positive")
    f_max = sr * 1e6 / (2 * math.pi * vpk)
    out: dict[str, Any] = {
        "full_power_bandwidth_hz": round(f_max, 2),
        "full_power_bandwidth_khz": round(f_max / 1000, 3),
        "max_amplitude_vpp_at_1khz": round(2 * sr * 1e6 / (2 * math.pi * 1000), 3),
        "formula": "f_FPB = SR / (2π·Vpeak)",
    }
    if args.get("freq_hz"):
        f = _num(args, "freq_hz")
        need = 2 * math.pi * f * vpk / 1e6
        out["freq_hz"] = f
        out["required_slew_v_per_us"] = round(need, 3)
        out["ok"] = sr >= need
    return out


@tool("calc_trace_resistance", "calc", "铜走线电阻与压降",
      "Copper trace resistance from length/width/copper weight/temperature, plus voltage drop, loss and current density.",
      properties={"length_mm": {"type": "number"}, "width_mm": {"type": "number"},
                  "thickness_oz": {"type": "number"}, "temp_c": {"type": "number"}, "current_a": {"type": "number"}},
      required=["length_mm", "width_mm"])
def _calc_trace_resistance(args):
    length, width = _num(args, "length_mm"), _num(args, "width_mm")
    oz = _num(args, "thickness_oz", 1.0)
    temp = _num(args, "temp_c", 25.0)
    if length <= 0 or width <= 0 or oz <= 0:
        raise ValueError("length_mm, width_mm and thickness_oz must be positive")
    t_mm = oz * 0.035
    area = width * t_mm
    rho = 0.017241 * (1 + 0.00393 * (temp - 20.0))
    r = rho * (length / 1000.0) / area
    out: dict[str, Any] = {
        "thickness_mm": round(t_mm, 4), "area_mm2": round(area, 5),
        "resistance_milliohm": round(r * 1000, 3), "resistance_ohm": round(r, 6),
        "rho_ohm_mm2_per_m": round(rho, 6),
    }
    if args.get("current_a") is not None:
        i = _num(args, "current_a")
        out["current_a"] = i
        out["voltage_drop_mv"] = round(i * r * 1000, 3)
        out["power_loss_mw"] = round(i * i * r * 1000, 3)
        out["current_density_a_per_mm2"] = round(i / area, 3)
    return out


@tool("calc_diff_pair_impedance", "calc", "差分对阻抗",
      "Edge-coupled microstrip differential impedance estimate from single-ended Z0, spacing and height.",
      properties={"w_mm": {"type": "number"}, "s_mm": {"type": "number"}, "h_mm": {"type": "number"},
                  "t_mm": {"type": "number"}, "er": {"type": "number"}}, required=["w_mm", "s_mm", "h_mm"])
def _calc_diff_pair_impedance(args):
    w, s, h = _num(args, "w_mm"), _num(args, "s_mm"), _num(args, "h_mm")
    t, er = _num(args, "t_mm", 0.035), _num(args, "er", 4.3)
    if w <= 0 or s <= 0 or h <= 0:
        raise ValueError("w_mm, s_mm and h_mm must be positive")
    z0 = 87 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))
    coupling = math.exp(-0.96 * s / h)
    zdiff = 2 * z0 * (1 - 0.48 * coupling)
    return {
        "z0_single_ohm": round(z0, 2), "zdiff_ohm": round(zdiff, 2),
        "coupling_factor": round(coupling, 4),
        "formula": "Zdiff ≈ 2·Z0·(1 - 0.48·e^(-0.96·S/H))",
        "note": "empirical approximation for edge-coupled microstrip; verify with a field solver / fab stackup for production",
    }


@tool("calc_thermal_via", "calc", "散热过孔热阻",
      "Thermal resistance of a plated via array (copper barrel) and temperature rise for a given power.",
      properties={"via_count": {"type": "integer"}, "drill_mm": {"type": "number"},
                  "board_thickness_mm": {"type": "number"}, "plating_um": {"type": "number"},
                  "copper_k_w_per_mk": {"type": "number"}, "power_w": {"type": "number"}},
      required=["via_count"])
def _calc_thermal_via(args):
    n = int(_num(args, "via_count"))
    d = _num(args, "drill_mm", 0.3)
    length = _num(args, "board_thickness_mm", 1.6)
    plating = _num(args, "plating_um", 20.0)
    k = _num(args, "copper_k_w_per_mk", 385.0)
    if n < 1 or d <= 0 or length <= 0 or plating <= 0:
        raise ValueError("via_count >= 1 and geometry must be positive")
    r_inner = d / 2 - plating / 1000.0
    if r_inner <= 0:
        raise ValueError("plating_um too large for drill diameter")
    area = math.pi * ((d / 2) ** 2 - r_inner ** 2) * 1e-6  # m²
    r_one = (length / 1000.0) / (k * area)
    r_total = r_one / n
    out: dict[str, Any] = {
        "via_count": n, "wall_area_mm2": round(area * 1e6, 5),
        "r_single_k_per_w": round(r_one, 3), "r_total_k_per_w": round(r_total, 3),
        "note": "copper barrel only; solder/thermal relief and planes add resistance",
    }
    if args.get("power_w") is not None:
        out["delta_t_c"] = round(_num(args, "power_w") * r_total, 3)
    return out


@tool("calc_heatsink", "calc", "散热器选型",
      "Maximum allowable heatsink-to-ambient thermal resistance from power, Tj_max, ambient and Rθjc/Rθcs.",
      properties={"p_w": {"type": "number"}, "tj_max_c": {"type": "number"}, "ta_c": {"type": "number"},
                  "rth_jc_k_per_w": {"type": "number"}, "rth_cs_k_per_w": {"type": "number"}}, required=["p_w", "tj_max_c"])
def _calc_heatsink(args):
    p, tj = _num(args, "p_w"), _num(args, "tj_max_c")
    ta = _num(args, "ta_c", 25.0)
    rjc = _num(args, "rth_jc_k_per_w", 0.0)
    rcs = _num(args, "rth_cs_k_per_w", 0.5)
    if p <= 0:
        raise ValueError("p_w must be > 0")
    allowed = (tj - ta) / p
    rsa = allowed - rjc - rcs
    return {
        "allowed_total_k_per_w": round(allowed, 3), "rth_sa_max_k_per_w": round(rsa, 3),
        "rth_jc_k_per_w": rjc, "rth_cs_k_per_w": rcs,
        "feasible": rsa > 0,
        "formula": "Rθsa = (Tj_max - Ta)/P - Rθjc - Rθcs",
    }


@tool("calc_current_shunt", "calc", "电流采样电阻",
      "Shunt resistor value for a full-scale sense voltage and max current, dissipation and ADC current resolution.",
      properties={"i_max_a": {"type": "number"}, "v_fullscale_mv": {"type": "number"}, "adc_bits": {"type": "integer"}},
      required=["i_max_a"])
def _calc_current_shunt(args):
    imax, vfs = _num(args, "i_max_a"), _num(args, "v_fullscale_mv", 50.0) / 1000.0
    if imax <= 0 or vfs <= 0:
        raise ValueError("i_max_a and v_fullscale_mv must be positive")
    r = vfs / imax
    out: dict[str, Any] = {
        "shunt_ohm": round(r, 6), "shunt_milliohm": round(r * 1000, 4),
        "nearest_e24_ohm": _nearest_e24(r),
        "power_w": round(imax * imax * r, 4),
        "recommended_rating_w": round(imax * imax * r * 2, 3),
    }
    if args.get("adc_bits"):
        bits = int(_num(args, "adc_bits"))
        out["adc_bits"] = bits
        out["current_lsb_ma"] = round(imax / (2 ** bits) * 1000, 4)
    out["note"] = "choose a 1% or better low-TCR shunt and Kelvin-sense it to the ADC"
    return out


@tool("calc_fuse_select", "calc", "保险丝选型",
      "Fuse current rating from steady current (1.25× margin), nearest standard value and inrush I²t lower bound.",
      properties={"steady_current_a": {"type": "number"}, "inrush_a": {"type": "number"},
                  "inrush_ms": {"type": "number"}, "margin": {"type": "number"}}, required=["steady_current_a"])
def _calc_fuse_select(args):
    i = _num(args, "steady_current_a")
    margin = _num(args, "margin", 1.25)
    if i <= 0 or margin < 1.0:
        raise ValueError("steady_current_a must be > 0 and margin >= 1.0")
    series = [0.5, 0.75, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 10, 12, 15, 20, 25, 30, 40]
    need = i * margin
    pick = next((v for v in series if v >= need), None)
    out: dict[str, Any] = {
        "required_min_rating_a": round(need, 3),
        "recommended_standard_a": pick,
        "margin_pct": round((pick / i - 1) * 100, 1) if pick else None,
        "standard_series_a": series,
    }
    if args.get("inrush_a") and args.get("inrush_ms"):
        i_in, t_ms = _num(args, "inrush_a"), _num(args, "inrush_ms")
        out["inrush_i2t_a2s"] = round(i_in * i_in * t_ms / 1000.0, 5)
        out["note"] = "fuse I²t (melting integral) must exceed the inrush I²t with margin — check the fuse datasheet"
    return out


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
      properties={"prompt": {"type": "string"}, "strategy": {"type": "string", "enum": ["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"]},
                  "chamfer": {"type": "boolean"}}, required=["prompt"])
def _pcb_flow(args):
    from . import flow as flow_mod
    res = flow_mod.run_pipeline(str(args.get("prompt") or ""), strategy=str(args.get("strategy") or "balanced"),
                                chamfer=args.get("chamfer", True))
    return {k: res[k] for k in ("spec", "summary", "components", "bom", "drc", "route", "scene", "timings") if k in res}


@tool("pcb_route", "pcb", "自动布线", "Run the 2/4/6/8-layer multi-engine router (weighted/orientation A*, blocker-aware rip-up, negotiated congestion, anneal/evolution/tabu/ACO/RL/ILS/PSO/beam order search) on a board request.",
      properties={"prompt": {"type": "string"}, "strategy": {"type": "string", "enum": ["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"]},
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


@tool("pcb_panelize", "pcb", "PCB 拼板估算",
      "Estimate panelization: boards per panel, rows/cols, rotation choice, board area utilization and edge-rail allowance.",
      properties={"board_w_mm": {"type": "number"}, "board_h_mm": {"type": "number"},
                  "panel_w_mm": {"type": "number"}, "panel_h_mm": {"type": "number"},
                  "spacing_mm": {"type": "number"}, "rail_mm": {"type": "number"},
                  "rotation_allowed": {"type": "boolean"}},
      required=["board_w_mm", "board_h_mm", "panel_w_mm", "panel_h_mm"])
def _pcb_panelize(args):
    bw, bh = _num(args, "board_w_mm"), _num(args, "board_h_mm")
    pw, ph = _num(args, "panel_w_mm"), _num(args, "panel_h_mm")
    gap = _num(args, "spacing_mm", 2.0)
    rail = _num(args, "rail_mm", 5.0)
    if min(bw, bh, pw, ph) <= 0 or gap < 0 or rail < 0:
        raise ValueError("dimensions must be positive, spacing/rail >= 0")
    usable_w = pw - 2 * rail
    usable_h = ph - 2 * rail

    def fit(w: float, h: float) -> tuple[int, int]:
        cols = int((usable_w + gap) // (w + gap)) if usable_w >= w else 0
        rows = int((usable_h + gap) // (h + gap)) if usable_h >= h else 0
        return max(0, cols), max(0, rows)

    options = []
    for rotated, (w, h) in ((False, (bw, bh)), (True, (bh, bw))):
        if rotated and not args.get("rotation_allowed", True):
            continue
        cols, rows = fit(w, h)
        count = cols * rows
        util = count * bw * bh / (pw * ph) * 100.0
        options.append({"rotated": rotated, "cols": cols, "rows": rows, "count": count, "utilization_pct": round(util, 2)})
    if not options:
        raise ValueError("no placement fits the panel")
    best = max(options, key=lambda o: (o["count"], o["utilization_pct"]))
    return {
        "best": best, "options": options,
        "usable_panel_mm": {"w": round(usable_w, 2), "h": round(usable_h, 2)},
        "spacing_mm": gap, "rail_mm": rail,
        "note": "geometric estimate only: confirm V-cut/mouse-bite clearances, fiducials and conveyor rail rules with the fab",
    }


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


def _bom_rows_from_csv(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text or ""))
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
    return rows


@tool("bom_group", "bom", "BOM 归并汇总",
      "Group BOM CSV lines by comment + footprint, merge designators and sum quantities; returns grouped lines and summary.",
      properties={"csv_text": {"type": "string"}}, required=["csv_text"])
def _bom_group(args):
    rows = _bom_rows_from_csv(str(args.get("csv_text") or ""))
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        key = (r["comment"], r["footprint"])
        g = grouped.setdefault(key, {"comment": r["comment"], "footprint": r["footprint"], "designators": [], "quantity": 0})
        if r["designator"]:
            for d in re.split(r"[,;\s]+", r["designator"]):
                if d and d not in g["designators"]:
                    g["designators"].append(d)
        g["quantity"] += r["quantity"]
    lines = sorted(grouped.values(), key=lambda g: (g["comment"], g["footprint"]))
    return {
        "lines": lines,
        "line_count": len(lines),
        "input_rows": len(rows),
        "total_quantity": sum(g["quantity"] for g in lines),
        "merged_rows": len(rows) - len(lines),
    }


@tool("bom_compare", "bom", "BOM 版本对比",
      "Compare two BOM CSVs: added / removed lines, quantity or footprint changes and unchanged count.",
      properties={"csv_a": {"type": "string"}, "csv_b": {"type": "string"}}, required=["csv_a", "csv_b"])
def _bom_compare(args):
    a_rows = _bom_rows_from_csv(str(args.get("csv_a") or ""))
    b_rows = _bom_rows_from_csv(str(args.get("csv_b") or ""))

    def index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            key = r["designator"] or f"{r['comment']}|{r['footprint']}"
            out[key] = r
        return out

    ia, ib = index(a_rows), index(b_rows)
    added = [ib[k] for k in ib if k not in ia]
    removed = [ia[k] for k in ia if k not in ib]
    changed = []
    for k in ia:
        if k in ib:
            ra, rb = ia[k], ib[k]
            diff = {}
            for field in ("comment", "footprint", "quantity"):
                if ra.get(field) != rb.get(field):
                    diff[field] = {"a": ra.get(field), "b": rb.get(field)}
            if diff:
                changed.append({"key": k, "changes": diff})
    unchanged = sum(1 for k in ia if k in ib and ia[k] == ib[k])
    return {
        "added": added, "removed": removed, "changed": changed, "unchanged": unchanged,
        "a_lines": len(a_rows), "b_lines": len(b_rows),
        "identical": not (added or removed or changed),
    }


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
            "message": "配置模型 API Key 后才能使用任何生成 / 工具 / 仿真 / 导出功能；未配置时全部返回 403 api_key_required",
        },
        "api_gate": agent_config.global_api_key_status(),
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
                 "fstart", "fstop", "points", "sweep", "out", "src", "output", "input_src", "node",
                 "watch", "node_p", "node_n", "temp_c", "rel_step", "tolerance", "target_db", "bitrate",
                 "threshold_v", "load_ref", "full_factorial", "include_all", "corner_analysis", "sweep_kind")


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
    from . import sim as sim_engine, sim_extra
    a = analysis or str(args.get("analysis") or "auto")
    opts = _sim_options(args)
    if args.get("options") and isinstance(args.get("options"), dict):
        opts.update(args["options"])
    if a in sim_extra.EXTRA_ANALYSES:
        if a == "noise" and opts.get("sweep"):
            opts["sweep_kind"] = opts["sweep"]
        res = sim_extra.analyze(str(args.get("netlist") or ""), a, opts)
    else:
        res = sim_engine.simulate(str(args.get("netlist") or ""), analysis, opts)
    if not res.get("ok"):
        raise ValueError("; ".join(res.get("errors") or [str(res.get("error") or "仿真失败")]))
    return res


_SIM_NETLIST_PROP = {"type": "string", "description": "SPICE 风格网表文本，例如 V1 in 0 5 / R1 in out 1k / C1 out 0 100n / .tran 10u 5m"}


@tool("sim_run", "sim", "电路仿真（自动分析）",
      "Simulate a SPICE-like netlist. Analysis auto-detects .tran/.dc/.ac/.op or infer from sources; returns node waveforms, metrics and operating point.",
      properties={
          "netlist": _SIM_NETLIST_PROP,
          "analysis": {"type": "string", "enum": ["auto", "op", "tran", "dc", "ac", "noise", "tf", "temp", "sens", "power", "stability", "eye", "group_delay", "impedance", "corner"]},
          "tstop": {"type": "number"}, "tstep": {"type": "number"},
          "source": {"type": "string"}, "start": {"type": "number"}, "stop": {"type": "number"}, "step": {"type": "number"},
          "fstart": {"type": "number"}, "fstop": {"type": "number"}, "points": {"type": "number"},
          "sweep": {"type": "string", "enum": ["dec", "oct", "lin"]},
          "max_steps": {"type": "number"}, "integration": {"type": "string", "enum": ["trap", "be"]},
          "max_points": {"type": "number"}, "node": {"type": "string"}, "out": {"type": "string"}, "src": {"type": "string"},
          "output": {"type": "string"}, "input_src": {"type": "string"}, "watch": {"type": "string"},
          "node_p": {"type": "string"}, "node_n": {"type": "string"}, "temp_c": {"type": "number"},
          "rel_step": {"type": "number"}, "tolerance": {"type": "number"}, "target_db": {"type": "number"},
          "bitrate": {"type": "number"}, "full_factorial": {"type": "boolean"}, "include_all": {"type": "boolean"},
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


# ---------------------------------------------------------------------------
# Extended simulation tools (SPICE extra analyses, digital logic, Verilog RTL,
# power/thermal/battery/control/motor system simulations)
# ---------------------------------------------------------------------------

_NUM = {"type": "number"}
_STR = {"type": "string"}
_OBJ = {"type": "object"}
_ARR = {"type": "array"}
_BOOL = {"type": "boolean"}
_OPTS_PROP = {"type": "object", "description": "额外仿真选项字典（合并进分析 options）"}


def _ok_or_raise(res: dict[str, Any], fallback: str = "仿真失败") -> dict[str, Any]:
    if isinstance(res, dict) and res.get("ok") is False:
        errs = res.get("errors") or ([res.get("error")] if res.get("error") else None) or [fallback]
        raise ValueError("; ".join(str(e) for e in errs))
    return res


@tool("sim_noise", "sim", "噪声分析 (Noise)",
      "SPICE small-signal noise analysis: output noise V/sqrt(Hz), input-referred noise and integrated RMS noise (Johnson + shot + op-amp model noise).",
      properties={
          "netlist": _SIM_NETLIST_PROP, "out": _STR, "src": _STR, "fstart": _NUM, "fstop": _NUM,
          "points": _NUM, "sweep": {"type": "string", "enum": ["dec", "lin"]}, "temp_c": _NUM, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_noise_tool(args):
    opts = dict(args.get("options") or {})
    opts.update({k: args[k] for k in ("fstart", "fstop", "sweep", "temp_c") if args.get(k) is not None})
    from . import sim_extra
    return _ok_or_raise(sim_extra.noise_analysis(
        str(args.get("netlist") or ""), out=str(args.get("out") or ""), src=str(args.get("src") or ""),
        fstart=float(opts.get("fstart") or 10.0), fstop=float(opts.get("fstop") or 1e6),
        kind=str(opts.get("sweep") or "dec"), n=int(args.get("points") or opts.get("points") or 20),
        temp_c=args.get("temp_c"), options=opts,
    ))


@tool("sim_tf", "sim", "传递函数分析 (.TF)",
      "Compute DC transfer gain, input resistance and output resistance between a source and an output node (SPICE .TF).",
      properties={"netlist": _SIM_NETLIST_PROP, "output": _STR, "input_src": _STR, "options": _OPTS_PROP},
      required=["netlist"])
def _sim_tf_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.transfer_function(
        str(args.get("netlist") or ""), output=str(args.get("output") or args.get("node") or ""),
        input_src=str(args.get("input_src") or ""), options=args.get("options"),
    ))


@tool("sim_temp_sweep", "sim", "温度扫描分析",
      "Solve DC operating points across a temperature range (-55..150°C typical, custom allowed) including diode Is(T), MOSFET Vth(T) and resistor TC= models.",
      properties={
          "netlist": _SIM_NETLIST_PROP, "temp_min": _NUM, "temp_max": _NUM, "points": _NUM, "node": _STR, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_temp_sweep_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.temp_sweep(
        str(args.get("netlist") or ""), tstart=float(args.get("temp_min") if args.get("temp_min") is not None else -40.0),
        tstop=float(args.get("temp_max") if args.get("temp_max") is not None else 125.0),
        points=int(args.get("points") or 34), node=str(args.get("node") or ""), options=args.get("options"),
    ))


@tool("sim_sensitivity", "sim", "灵敏度分析 (Sensitivity)",
      "Finite-difference DC sensitivity of a node voltage to every resistor / element value (absolute V/unit and normalized S=V/X * dX/dV).",
      properties={"netlist": _SIM_NETLIST_PROP, "node": _STR, "rel_step": _NUM, "options": _OPTS_PROP},
      required=["netlist"])
def _sim_sens_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.sensitivity_analysis(
        str(args.get("netlist") or ""), node=str(args.get("node") or ""),
        rel_step=float(args.get("rel_step") or 0.005), options=args.get("options"),
    ))


@tool("sim_power", "sim", "功耗与功率平衡分析",
      "Operating-point power budget: per-device dissipation (W), source delivered power (W) and conservation-of-energy balance check.",
      properties={"netlist": _SIM_NETLIST_PROP, "load_ref": _STR, "options": _OPTS_PROP},
      required=["netlist"])
def _sim_power_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.power_analysis(
        str(args.get("netlist") or ""), load_ref=str(args.get("load_ref") or ""), options=args.get("options"),
    ))


@tool("sim_stability", "sim", "环路稳定性 (相位裕度/增益裕度)",
      "Loop-gain frequency response analysis: unity-gain crossover frequency, phase margin (°), gain margin (dB) and stability verdict.",
      properties={
          "netlist": _SIM_NETLIST_PROP, "node": _STR, "fstart": _NUM, "fstop": _NUM,
          "points": _NUM, "sweep": {"type": "string", "enum": ["dec", "lin"]}, "target_db": _NUM, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_stab_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.loop_stability(
        str(args.get("netlist") or ""), node=str(args.get("node") or ""),
        fstart=float(args.get("fstart") or 1.0), fstop=float(args.get("fstop") or 1e8),
        points=int(args.get("points") or 60), kind=str(args.get("sweep") or "dec"),
        target_db=float(args.get("target_db") or 0.0), options=args.get("options"),
    ))


@tool("sim_eye", "sim", "眼图分析 (Eye Diagram)",
      "Overlay PRBS/transient waveform segments by unit interval (UI) to compute eye height (V), eye width (UI) and 2D voltage-time density heatmap.",
      properties={
          "netlist": _SIM_NETLIST_PROP, "node": _STR, "bitrate": _NUM, "threshold_v": _NUM, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_eye_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.eye_diagram(
        str(args.get("netlist") or ""), node=str(args.get("node") or ""),
        bitrate=float(args.get("bitrate") or 1e6), threshold_v=args.get("threshold_v"), options=args.get("options"),
    ))


@tool("sim_group_delay", "sim", "群延迟分析 (Group Delay)",
      "Frequency-dependent group delay tau_g(f) = -d(phi)/d(omega) from AC phase response (important for filters and pulse fidelity).",
      properties={
          "netlist": _SIM_NETLIST_PROP, "node": _STR, "fstart": _NUM, "fstop": _NUM,
          "points": _NUM, "sweep": {"type": "string", "enum": ["dec", "oct", "lin"]},
      }, required=["netlist"])
def _sim_gd_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.group_delay(
        str(args.get("netlist") or ""), node=str(args.get("node") or ""),
        fstart=float(args.get("fstart") or 1.0), fstop=float(args.get("fstop") or 1e6),
        points=int(args.get("points") or 50), kind=str(args.get("sweep") or "dec"),
    ))


@tool("sim_impedance", "sim", "端口阻抗分析 (Z(f) / PDN 阻抗)",
      "Drive a port with a 1 A AC test source to extract complex impedance magnitude (Ω/dBΩ), phase (°), ESR/resonant peaks and PDN target impedance checks.",
      properties={
          "netlist": _SIM_NETLIST_PROP, "node_p": _STR, "node_n": _STR, "fstart": _NUM, "fstop": _NUM,
          "points": _NUM, "sweep": {"type": "string", "enum": ["dec", "oct", "lin"]}, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_z_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.impedance_analysis(
        str(args.get("netlist") or ""), node_p=str(args.get("node_p") or ""), node_n=str(args.get("node_n") or "0"),
        fstart=float(args.get("fstart") or 1.0), fstop=float(args.get("fstop") or 1e6),
        points=int(args.get("points") or 60), kind=str(args.get("sweep") or "dec"), options=args.get("options"),
    ))


@tool("sim_corner", "sim", "工艺角/最坏情况分析 (Corner)",
      "Worst-case / corner analysis sweeping passive tolerances: one-at-a-time corners or full-factorial combinations, reporting min/max watch node.",
      properties={
          "netlist": _SIM_NETLIST_PROP, "watch": _STR, "analysis_type": {"type": "string", "enum": ["op", "dc", "ac"]},
          "tolerance": _NUM, "include_all": _BOOL, "full_factorial": _BOOL, "options": _OPTS_PROP,
      }, required=["netlist"])
def _sim_corner_tool(args):
    from . import sim_extra
    return _ok_or_raise(sim_extra.corner_analysis(
        str(args.get("netlist") or ""), watch=str(args.get("watch") or ""),
        analysis=str(args.get("analysis_type") or "op"), tolerance=float(args.get("tolerance") if args.get("tolerance") is not None else 0.1),
        include_all=bool(args.get("include_all", True)), full_factorial=bool(args.get("full_factorial", False)),
        options=args.get("options"),
    ))


@tool("sim_extra_presets", "sim", "扩展仿真与器件示例库",
      "Return ready-to-run example netlists for K mutual inductance, S switches (Buck), B behavioral sources, .model overrides, noise, TF, temp, sens, power, stability, eye, group delay, impedance and corner analyses.",
      properties={"category": _STR})
def _sim_extra_presets_tool(args):
    from . import sim_extra
    cat = str(args.get("category") or "").strip()
    items = [p for p in sim_extra.SIM_EXTRA_PRESETS if not cat or cat in str(p.get("category", ""))]
    return {"presets": items, "count": len(items), "extra_analyses": list(sim_extra.EXTRA_ANALYSES),
            "new_elements": ["F (CCCS 电流控制电流源)", "H (CCVS 电流控制电压源)", "S (压控开关 VT/VH/RON/ROFF)", "B (行为源 V=.../I=...)", "K (互感耦合 K L1 L2 k)", ".model 参数覆盖", ".temp 温度与 R 的 TC= 温度系数"]}


@tool("sim_logic", "sim", "数字逻辑门电路仿真",
      "Simulate combinational & sequential (DFF) digital gate netlists (and/or/not/nand/nor/xor/xnor/buf/dff with optional bus width). Produces truth table, vector traces and timing-step states.",
      properties={
          "netlist": {"type": "string", "description": "每行一个门，例如 'xor g1 a b out' 或 'dff ff1 clk d q rst 4'；可用 preset 替代"},
          "preset": _STR, "vectors": _ARR, "clock": _STR, "inputs": _ARR, "outputs": _ARR, "truth_table": _BOOL,
      })
def _sim_logic_tool(args):
    from . import logic_sim
    netlist = args.get("netlist")
    vectors = args.get("vectors")
    inputs = args.get("inputs")
    outputs = args.get("outputs")
    if (not netlist) and args.get("preset"):
        p = next((x for x in logic_sim.LOGIC_PRESETS if x.get("id") == args.get("preset")), None)
        if not p:
            raise ValueError(f"未知逻辑示例「{args['preset']}」，可选：{', '.join(x['id'] for x in logic_sim.LOGIC_PRESETS)}")
        netlist = p["netlist"]
        vectors = vectors if vectors is not None else p.get("vectors")
        inputs = inputs if inputs is not None else p.get("inputs")
        outputs = outputs if outputs is not None else p.get("outputs")
    if not netlist:
        raise ValueError("请提供逻辑网表 netlist 或示例 id preset")
    return _ok_or_raise(logic_sim.simulate_logic(
        netlist, vectors=vectors, clock=str(args.get("clock") or "clk"),
        inputs=inputs, outputs=outputs, truth_table=bool(args.get("truth_table", True)),
    ))


@tool("sim_logic_presets", "sim", "数字逻辑示例库", "List built-in digital logic netlist examples (full adder, MUX, 4-bit adder, counter, shift register).", properties={})
def _sim_logic_presets_tool(args):
    from . import logic_sim
    return {"presets": logic_sim.LOGIC_PRESETS, "count": len(logic_sim.LOGIC_PRESETS)}


def _verilog_preset_vectors(rtl: str, cycles: int) -> list[dict[str, Any]]:
    # Extract input ports and widths for automatic stimulus generation.
    ports: list[tuple[str, int]] = []
    for m in re.finditer(r"\binput\s+(?:wire|reg|logic)?\s*(?:\[(\d+)\s*:\s*0\]\s*)?([A-Za-z_]\w*)", rtl):
        w = int(m.group(1)) + 1 if m.group(1) else 1
        ports.append((m.group(2), w))
    vecs: list[dict[str, Any]] = []
    for i in range(max(4, cycles)):
        v: dict[str, Any] = {}
        for name, w in ports:
            low = name.lower()
            if low in ("clk", "clock"):
                continue
            mask = (1 << min(w, 32)) - 1
            if low in ("rst_n", "reset_n", "rstn", "nrst"):
                v[name] = 0 if i < 2 else 1
            elif low in ("rst", "reset", "clear", "clr"):
                v[name] = 1 if i < 2 else 0
            elif low in ("en", "enable", "ce"):
                v[name] = 1
            else:
                v[name] = ((i * 3 + (i // 5)) & mask) if w > 1 else (i // 3) % 2
        vecs.append(v)
    return vecs


@tool("sim_verilog", "sim", "Verilog RTL 行为仿真",
      "Run synthesizable Verilog-2001 RTL on input vectors with the built-in event-driven simulator (NBA, posedge/negedge, always @*, case, loops). Provide code or a preset template (counter/pwm/...).",
      properties={
          "code": _STR, "preset": _STR, "vectors": _ARR, "cycles": _NUM, "clock": _STR, "module_name": _STR,
      })
def _sim_verilog_tool(args):
    from . import hdl_mage, verilog_sim
    code = str(args.get("code") or "").strip()
    module_name = str(args.get("module_name") or "").strip() or None
    if not code and args.get("preset"):
        key = str(args.get("preset"))
        t = hdl_mage.TEMPLATES.get(key)
        if not t:
            raise ValueError(f"未知 Verilog 模板「{key}」，可选：{', '.join(hdl_mage.TEMPLATES.keys())}")
        module_name = module_name or t["default_name"]
        code = t["rtl"].replace("{mod}", module_name)
    if not code:
        raise ValueError("请提供 Verilog RTL 代码 code 或模板 preset")
    vectors = args.get("vectors")
    if vectors is None:
        vectors = _verilog_preset_vectors(code, int(args.get("cycles") or 24))
    res = verilog_sim.simulate_vectors(code, vectors, clock=args.get("clock") if "clock" in args else "clk", module_name=module_name)
    return _ok_or_raise(res, "Verilog 仿真失败")


@tool("sim_verilog_presets", "sim", "Verilog 模板库", "List built-in Verilog module templates (RTL source + default module name) usable in sim_verilog.", properties={})
def _sim_verilog_presets_tool(args):
    from . import hdl_mage
    items = [{"id": k, "label": v.get("label"), "module_name": v.get("default_name"), "code": v["rtl"].replace("{mod}", v["default_name"])} for k, v in hdl_mage.TEMPLATES.items()]
    return {"presets": items, "count": len(items)}


@tool("sim_buck_converter", "sim", "Buck 降压电源系统仿真",
      "Physics-based Buck converter model with CCM/DCM boundary, inductor current & output voltage ripple, losses (MOSFET Rds_on, diode Vd, inductor DCR, cap ESR), efficiency and gate charge loss.",
      properties={
          "vin": _NUM, "vout": _NUM, "iout": _NUM, "fsw_hz": _NUM, "l_uh": _NUM, "c_uf": _NUM,
          "esr_ohm": _NUM, "rds_on_ohm": _NUM, "vd_diode": _NUM, "dcr_ohm": _NUM, "qg_nc": _NUM, "vgs_drive": _NUM,
      }, required=["vin", "vout", "iout"])
def _sys_buck_tool(args):
    from . import system_sim
    return _ok_or_raise(system_sim.simulate_buck(**{k: args[k] for k in (
        "vin", "vout", "iout", "fsw_hz", "l_uh", "c_uf", "esr_ohm", "rds_on_ohm", "vd_diode", "dcr_ohm", "qg_nc", "vgs_drive"
    ) if args.get(k) is not None}), "Buck 仿真失败")


@tool("sim_boost_converter", "sim", "Boost 升压电源系统仿真",
      "Physics-based Boost converter model with duty cycle, inductor & capacitor sizing, inductor/output ripple, conduction & diode losses and efficiency.",
      properties={
          "vin": _NUM, "vout": _NUM, "iout": _NUM, "fsw_hz": _NUM, "l_uh": _NUM, "c_uf": _NUM,
          "esr_ohm": _NUM, "rds_on_ohm": _NUM, "vd_diode": _NUM,
      }, required=["vin", "vout", "iout"])
def _sys_boost_tool(args):
    from . import system_sim
    return _ok_or_raise(system_sim.simulate_boost(**{k: args[k] for k in (
        "vin", "vout", "iout", "fsw_hz", "l_uh", "c_uf", "esr_ohm", "rds_on_ohm", "vd_diode"
    ) if args.get(k) is not None}), "Boost 仿真失败")


@tool("sim_thermal_transient", "sim", "热瞬态仿真 (Cauer RC 网络)",
      "Transient thermal simulation of semiconductor/PCB heating & cooling using single or multi-stage Foster/Cauer Rth-tau RC networks; returns temperature curves and time constants.",
      properties={
          "power_w": {"description": "Constant heating power (W) or list of {t, power} steps", "type": ["number", "array"]},
          "rth_c_w": _NUM, "tau_s": _NUM, "stages": _ARR, "ta_c": _NUM, "tstop_s": _NUM, "dt_s": _NUM,
      })
def _sys_thermal_tool(args):
    from . import system_sim
    kw = {k: args[k] for k in ("rth_c_w", "tau_s", "stages", "ta_c", "tstop_s", "dt_s") if args.get(k) is not None}
    pw = args.get("power_w")
    return _ok_or_raise(system_sim.thermal_transient(10.0 if pw is None else pw, **kw), "热仿真失败")


@tool("sim_battery_discharge", "sim", "电池放电仿真 (Peukert + 内阻)",
      "Battery pack discharge curve simulation with Peukert high-rate capacity loss, internal resistance sag, configurable OCV curve / cutoff voltage and runtime estimation.",
      properties={
          "capacity_ah": _NUM, "nominal_voltage": _NUM, "load_current_a": _NUM, "profile": _ARR,
          "internal_resistance_ohm": _NUM, "peukert_k": _NUM, "reference_current_a": _NUM,
          "cutoff_voltage": _NUM, "full_voltage": _NUM, "tstop_h": _NUM, "tstep_min": _NUM,
      }, required=["load_current_a"])
def _sys_bat_tool(args):
    from . import system_sim
    kw = {k: args[k] for k in (
        "capacity_ah", "nominal_voltage", "profile", "internal_resistance_ohm", "peukert_k",
        "reference_current_a", "cutoff_voltage", "full_voltage", "tstop_h", "tstep_min",
    ) if args.get(k) is not None}
    return _ok_or_raise(system_sim.battery_discharge(load_current_a=float(args["load_current_a"]), **kw), "电池放电仿真失败")


@tool("sim_pid_control", "sim", "PID 闭环控制仿真",
      "Closed-loop PID simulation for a 1st/2nd-order + transport-delay plant with output saturation anti-windup and derivative-on-measurement. Returns response curve, overshoot and settling time.",
      properties={
          "setpoint": _NUM, "kp": _NUM, "ki": _NUM, "kd": _NUM, "plant_gain": _NUM,
          "plant_tau1_s": _NUM, "plant_tau2_s": _NUM, "plant_delay_s": _NUM, "tstop_s": _NUM,
          "dt_s": _NUM, "output_min": _NUM, "output_max": _NUM, "initial_value": _NUM,
      })
def _sys_pid_tool(args):
    from . import system_sim
    kw = {k: args[k] for k in (
        "setpoint", "kp", "ki", "kd", "plant_gain", "plant_tau1_s", "plant_tau2_s", "plant_delay_s",
        "tstop_s", "dt_s", "output_min", "output_max", "initial_value",
    ) if args.get(k) is not None}
    return _ok_or_raise(system_sim.pid_closed_loop(**kw), "PID 仿真失败")


@tool("sim_motor_dc", "sim", "直流有刷电机仿真 (电磁-机械)",
      "Brushed DC motor electromechanical simulation (V = iR + L di/dt + Ke*w, J dw/dt = Kt*i - B*w - Tload) via RK4; returns speed/current curves and steady-state comparison.",
      properties={
          "voltage": _NUM, "resistance_ohm": _NUM, "inductance_h": _NUM, "kv_v_per_rad_s": _NUM,
          "kt_nm_per_a": _NUM, "inertia_kgm2": _NUM, "friction_nm_s": _NUM, "load_torque_nm": _NUM,
          "tstop_s": _NUM, "dt_s": _NUM,
      })
def _sys_motor_tool(args):
    from . import system_sim
    kw = {k: args[k] for k in (
        "voltage", "resistance_ohm", "inductance_h", "kv_v_per_rad_s", "kt_nm_per_a",
        "inertia_kgm2", "friction_nm_s", "load_torque_nm", "tstop_s", "dt_s",
    ) if args.get(k) is not None}
    return _ok_or_raise(system_sim.dc_motor_sim(**kw), "直流电机仿真失败")


# ---------------------------------------------------------------------------
# Custom footprint & pin-map tools
# ---------------------------------------------------------------------------


def _cf():
    from app.studio import custom_footprints as cf_mod
    return cf_mod


@tool("fp_templates", "footprint", "封装模板列表", "List parametric footprint templates (chip, qfp, qfn, sop, tssop, sot23, sot223, dip, header, bga, to220, grid) and built-in named footprints.", properties={})
def _fp_templates_tool(args):
    return _cf().list_templates()


@tool("fp_from_template", "footprint", "参数化生成封装",
      "Generate a custom footprint from a parametric template (pad pitch, sizes, BGA ball map, exposed pad, through-hole drill, labels), optionally saving it to the custom library.",
      properties={
          "kind": _STR, "name": _STR, "params": _OBJ, "save": _BOOL, "overwrite": _BOOL,
      }, required=["kind"])
def _fp_from_template_tool(args):
    cf_mod = _cf()
    fp = cf_mod.generate_template(str(args.get("kind") or ""), name=args.get("name"), **(args.get("params") or {}))
    saved = False
    if args.get("save"):
        cf_mod.save_footprint(fp["name"], fp, overwrite=bool(args.get("overwrite", True)))
        saved = True
    return {"footprint": fp, "saved": saved, "kicad": cf_mod.export_kicad(fp), "report": cf_mod.inspect_footprint(fp)}


@tool("fp_list_custom", "footprint", "自定义封装列表", "List all user-saved custom footprints with pad counts, bounding boxes and update timestamps.", properties={})
def _fp_list_custom_tool(args):
    items = _cf().list_footprints()
    return {"items": items, "count": len(items)}


@tool("fp_get", "footprint", "读取封装详情", "Fetch a saved custom footprint (or built-in synthesized footprint by template name) together with its KiCad export and DFM report.", properties={"name": _STR}, required=["name"])
def _fp_get_tool(args):
    cf_mod = _cf()
    fp = cf_mod.get_footprint(str(args.get("name") or ""))
    if fp is None:
        raise ValueError(f"未找到封装「{args.get('name')}」")
    return {"footprint": fp, "kicad": cf_mod.export_kicad(fp), "report": cf_mod.inspect_footprint(fp)}


@tool("fp_save_custom", "footprint", "新建/保存自定义封装",
      "Create or overwrite a custom footprint from explicit pad definitions (num, x, y, w, h, shape, layer, drill, plated, label). Runs validation and annular-ring / pad-spacing DFM checks.",
      properties={
          "name": _STR, "footprint": _OBJ, "overwrite": _BOOL, "description": _STR,
      }, required=["name", "footprint"])
def _fp_save_custom_tool(args):
    cf_mod = _cf()
    fp = cf_mod.save_footprint(str(args["name"]), args["footprint"], overwrite=bool(args.get("overwrite", True)), description=str(args.get("description") or ""))
    return {"footprint": fp, "report": cf_mod.inspect_footprint(fp)}


@tool("fp_delete_custom", "footprint", "删除自定义封装", "Delete a saved custom footprint by name from the custom library (does not alter existing boards).", properties={"name": _STR}, required=["name"])
def _fp_delete_custom_tool(args):
    ok = _cf().delete_footprint(str(args.get("name") or ""))
    if not ok:
        raise ValueError(f"自定义封装不存在：{args.get('name')}")
    return {"deleted": args["name"]}


@tool("fp_update_pads", "footprint", "修改封装内焊盘与引脚",
      "Patch specific pads inside a saved custom footprint by pad number (merge x, y, w, h, shape, layer, drill, plated, label), remove pads by number, or append brand-new pads.",
      properties={
          "name": _STR, "updates": _ARR, "add_pads": _ARR, "remove_pads": _ARR,
      }, required=["name"])
def _fp_update_pads_tool(args):
    cf_mod = _cf()
    cur = cf_mod.get_footprint(str(args["name"]))
    if cur is None:
        raise ValueError(f"自定义封装不存在：{args['name']}")
    pads = {str(p["num"]): dict(p) for p in cur["pads"]}
    order = [str(p["num"]) for p in cur["pads"]]
    allowed = {"x", "y", "w", "h", "shape", "layer", "drill", "plated", "label"}
    for up in args.get("updates") or []:
        num = str((up or {}).get("num") or "").strip()
        if num not in pads:
            raise ValueError(f"待修改焊盘 {num} 不存在于封装 {args['name']} 中")
        for k, v in (up or {}).items():
            if k in allowed and v is not None:
                if k == "label" and not str(v).strip():
                    pads[num].pop("label", None)
                else:
                    pads[num][k] = v
    for rm in args.get("remove_pads") or []:
        num = str(rm).strip()
        if num in pads:
            del pads[num]
            order.remove(num)
    for ap in args.get("add_pads") or []:
        num = str((ap or {}).get("num") or "").strip()
        if num in pads:
            raise ValueError(f"新增焊盘 {num} 与现有焊盘重复")
        pads[num] = dict(ap)
        order.append(num)
    merged = [pads[n] for n in order]
    fp = cf_mod.save_footprint(str(args["name"]), {**cur, "pads": merged}, overwrite=True)
    return {"footprint": fp, "report": cf_mod.inspect_footprint(fp)}


@tool("fp_validate", "footprint", "封装 DFM 校验",
      "Validate pad numbers, geometry ranges, drill vs pad size, and compute PCB DFM metrics: min annular ring (孔环宽度), min pad gap (焊盘间距), overlaps and warnings.",
      properties={"footprint": _OBJ}, required=["footprint"])
def _fp_validate_tool(args):
    return _cf().inspect_footprint(args["footprint"])


@tool("fp_export_kicad", "footprint", "导出 KiCad 封装 (.kicad_mod)",
      "Export a saved custom footprint (by name) or inline footprint JSON to a KiCad .kicad_mod S-expression file text.",
      properties={"name": _STR, "footprint": _OBJ}, )
def _fp_export_kicad_tool(args):
    cf_mod = _cf()
    fp = args.get("footprint") or (cf_mod.get_footprint(str(args.get("name") or "")) if args.get("name") else None)
    if not fp:
        raise ValueError("请提供已保存封装 name 或内联 footprint 对象")
    text = cf_mod.export_kicad(fp)
    return {"format": "kicad", "filename": f"{fp.get('name', 'footprint')}.kicad_mod", "content": text}


@tool("fp_import_kicad", "footprint", "导入 KiCad 封装 (.kicad_mod)",
      "Parse KiCad .kicad_mod text (SMD / through-hole / roundrect / oval / np_thru_hole pads, F.Cu/B.Cu layers, drills) into a Studio footprint and optionally save it to the custom library.",
      properties={"text": _STR, "name": _STR, "save": _BOOL, "overwrite": _BOOL}, required=["text"])
def _fp_import_kicad_tool(args):
    cf_mod = _cf()
    fp = cf_mod.import_kicad(str(args.get("text") or ""), name=args.get("name"))
    if args.get("save", True):
        cf_mod.save_footprint(fp["name"], fp, overwrite=bool(args.get("overwrite", True)))
    return {"footprint": fp, "saved": bool(args.get("save", True)), "report": cf_mod.inspect_footprint(fp)}


@tool("fp_apply_to_board", "pcb", "为电路板应用自定义封装与引脚映射",
      "Build a board from a prompt, apply a custom/template footprint to a target component (net remapping by pad number then label), optionally import a CSV pin map, and run routing + DRC to verify manufacturability.",
      properties={
          "prompt": _STR, "ref": _STR, "footprint_name": _STR, "footprint": _OBJ,
          "template_kind": _STR, "template_params": _OBJ, "pin_map_csv": _STR,
          "mode": {"type": "string", "enum": ["move", "strict"]}, "reroute": _BOOL,
      }, required=["prompt", "ref"])
def _fp_apply_board_tool(args):
    cf_mod = _cf()
    _, design, autorouter, drc, *_ = _studio()
    spec = _spec_for(str(args.get("prompt") or ""))
    d = design.build_design(spec)
    ref = str(args["ref"])
    fp = args.get("footprint")
    if fp is None and args.get("footprint_name"):
        fp = cf_mod.get_footprint(str(args["footprint_name"]))
    if fp is None and args.get("template_kind"):
        fp = cf_mod.generate_template(str(args["template_kind"]), **(args.get("template_params") or {}))
    fp_res = None
    if fp is not None:
        fp_res = cf_mod.apply_custom_footprint(d, ref, fp)
    pm_res = None
    if args.get("pin_map_csv"):
        pm_res = cf_mod.import_pin_map(d, spec, str(args["pin_map_csv"]), mode=str(args.get("mode") or "move"))
    if fp_res is None and pm_res is None:
        raise ValueError("请提供 footprint_name / footprint / template_kind 或 pin_map_csv 中的至少一项")
    reroute = bool(args.get("reroute", True))
    routing = autorouter.route_board(d, spec) if reroute else {}
    drc_res = drc.run_drc(d, routing or None, spec)
    target = next((c for c in d["components"] if str(c["ref"]) == ref), None)
    return {
        "component": {"ref": ref, "footprint_name": target.get("footprint_name") or (target.get("footprint") or {}).get("name"),
                      "pad_count": len((target.get("footprint") or {}).get("pads") or []),
                      "pin_labels": target.get("pin_labels"), "pins": target.get("pins")},
        "footprint_result": fp_res,
        "pin_map_result": ({k: pm_res.get(k) for k in ("imported", "skipped", "mode", "changed", "warnings")} if pm_res else None),
        "drc": {"clean": drc_res.get("clean"), "violation_count": drc_res.get("violation_count"), "counts_by_rule": drc_res.get("counts_by_rule")},
        "routing": routing.get("summary") if reroute else None,
        "warnings": (fp_res or {}).get("warnings", []) + (pm_res or {}).get("warnings", []),
    }


# ---------------------------------------------------------------------------
# Extra hardware engineering calculators
# ---------------------------------------------------------------------------

import math as _math


@tool("calc_creepage_clearance", "calc", "电气间隙与爬电距离 (IEC)",
      "Estimate minimum clearance (电气间隙) and creepage distance (爬电距离) from working peak/RMS voltage, pollution degree (1-4) and material group (I/II/III) using IEC 60664 / 60950 style reference tables.",
      properties={
          "voltage_v": _NUM, "pollution_degree": _NUM, "material_group": _STR, "coated": _BOOL,
      }, required=["voltage_v"])
def _calc_creepage_tool(args):
    v = float(args["voltage_v"])
    pd = int(args.get("pollution_degree") or 2)
    mg = str(args.get("material_group") or "I").upper()
    coated = bool(args.get("coated", False))
    if pd not in (1, 2, 3, 4):
        raise ValueError("污染等级 pollution_degree 须为 1~4")
    # Reference clearance table (peak/impulse levels, IEC 60950-1 Table 5A simplified for mains transients)
    cl_table = [(50, 0.4), (100, 0.5), (150, 0.8), (300, 1.5), (600, 2.5), (1000, 4.0), (1500, 6.0), (2000, 8.0), (3000, 13.0), (6000, 25.0)]
    cr_table = {
        "I": [(50, 0.18), (125, 0.45), (250, 1.25), (400, 2.0), (500, 2.5), (630, 3.15), (800, 4.0), (1000, 5.0)],
        "II": [(50, 0.24), (125, 0.6), (250, 1.6), (400, 2.6), (500, 3.2), (630, 4.2), (800, 5.6), (1000, 7.1)],
        "III": [(50, 0.38), (125, 0.9), (250, 2.5), (400, 4.0), (500, 5.0), (630, 6.3), (800, 8.0), (1000, 10.0)],
    }
    pd_mult = {1: 0.6, 2: 1.0, 3: 1.4, 4: 2.0}[pd]

    def interp(tbl, val):
        if val <= tbl[0][0]:
            return tbl[0][1]
        for i in range(1, len(tbl)):
            if val <= tbl[i][0]:
                x0, y0 = tbl[i - 1]
                x1, y1 = tbl[i]
                return y0 + (y1 - y0) * (val - x0) / (x1 - x0)
        return tbl[-1][1] * (val / tbl[-1][0])

    clearance = round(interp(cl_table, v) * pd_mult, 3)
    cr_key = "I" if mg in ("I", "1", "M1") else ("II" if mg in ("II", "2") else "III")
    creepage = round(max(interp(cr_table[cr_key], v) * (1.0 if pd == 2 else pd_mult), clearance), 3)
    if coated:
        creepage = round(min(creepage, clearance), 3)
    return {"voltage_v": v, "pollution_degree": pd, "material_group": cr_key, "clearance_mm": clearance,
            "creepage_mm": creepage, "coated": coated, "basis": "IEC 60950-1 / 60664 reference table interpolation (参考估算，安规认证以目标标准条款实测为准)"}


@tool("calc_tvs_select", "calc", "TVS 瞬态抑制二极管选型",
      "Size TVS standoff voltage VRWM, breakdown VBR, clamping voltage VC and required peak pulse current IPP for an input protection rail.",
      properties={
          "working_voltage_v": _NUM, "transient_energy_j": _NUM, "pulse_duration_us": _NUM, "pulse_power_w": _NUM,
          "bidirectional": _BOOL, "safety_margin": _NUM,
      }, required=["working_voltage_v"])
def _calc_tvs_tool(args):
    vw = float(args["working_voltage_v"])
    margin = float(args.get("safety_margin") or 1.1)
    vrwm = vw * margin
    vbr_min = vrwm * 1.12
    vbr_max = vrwm * 1.24
    vc_typ = round(vrwm * 1.45, 3)
    if args.get("pulse_power_w"):
        ipp = float(args["pulse_power_w"]) / vc_typ
    elif args.get("transient_energy_j") and args.get("pulse_duration_us"):
        # Approx triangular pulse: E = 0.5 * P_peak * t  ->  P_peak = 2E/t, Ipp = P_peak/VC
        t_s = float(args["pulse_duration_us"]) * 1e-6
        p_peak = 2.0 * float(args["transient_energy_j"]) / t_s
        ipp = p_peak / vc_typ
    else:
        ipp = None
    return {
        "working_voltage_v": vw, "recommended_min_VRWM_v": round(vrwm, 3),
        "expected_VBR_range_v": [round(vbr_min, 3), round(vbr_max, 3)], "typical_clamping_VC_v": vc_typ,
        "required_IPP_a": round(ipp, 3) if ipp is not None else None,
        "type": "双向 (bidirectional)" if args.get("bidirectional") else "单向 (unidirectional)",
        "notes": "选型准则：VRWM ≥ 正常工作电压（含容差）；VC 低于被保护器件绝对最大额定值并留 20% 裕量；IPP 满足浪涌脉冲波形（如 8/20µs、10/1000µs）下的峰值脉冲电流。",
    }


@tool("calc_ldo_dropout", "calc", "LDO 压差与热裕量核算",
      "Check minimum input voltage for an LDO from dropout voltage or PMOS Rds(on), and compute dissipation, efficiency and junction temperature margin.",
      properties={
          "vout": _NUM, "iout": _NUM, "dropout_v": _NUM, "rds_on_ohm": _NUM, "ripple_pp_v": _NUM,
          "vin_nominal": _NUM, "ta_c": _NUM, "rth_ja_c_w": _NUM, "tj_max_c": _NUM,
      }, required=["vout", "iout"])
def _calc_ldo_dropout_tool(args):
    vout, iout = float(args["vout"]), float(args["iout"])
    drop = float(args["dropout_v"]) if args.get("dropout_v") is not None else (float(args.get("rds_on_ohm") or 0.0) * iout)
    ripple = float(args.get("ripple_pp_v") or 0.0)
    vin_min_needed = round(vout + drop + ripple / 2, 4)
    vin = float(args.get("vin_nominal") or vin_min_needed)
    p_diss = max(0.0, (vin - vout) * iout)
    eff = vout / vin * 100.0 if vin > 0 else 0.0
    tj = None
    margin_c = None
    if args.get("rth_ja_c_w") is not None:
        tj = round(float(args.get("ta_c") or 25.0) + p_diss * float(args["rth_ja_c_w"]), 2)
        margin_c = round(float(args.get("tj_max_c") or 125.0) - tj, 2)
    return {
        "dropout_v": round(drop, 4), "min_input_voltage_v": vin_min_needed, "vin_nominal_v": round(vin, 4),
        "sufficient_input_voltage": vin >= vin_min_needed, "power_dissipation_w": round(p_diss, 4),
        "efficiency_percent": round(eff, 2), "estimated_tj_c": tj, "tj_margin_c": margin_c,
    }


@tool("calc_opamp_bias_error", "calc", "运放偏置电流误差与补偿",
      "Estimate output voltage error caused by input bias current Ib and offset voltage Vos in a non-inverting amplifier, and find the bias-compensation resistor Rcomp.",
      properties={
          "ib_na": _NUM, "ios_na": _NUM, "vos_uv": _NUM, "r_source_ohm": _NUM, "r1_ground_ohm": _NUM, "r2_feedback_ohm": _NUM,
      }, required=["ib_na", "r_source_ohm", "r1_ground_ohm", "r2_feedback_ohm"])
def _calc_opamp_bias_tool(args):
    ib = float(args["ib_na"]) * 1e-9
    ios = float(args.get("ios_na") or 0.0) * 1e-9
    vos = float(args.get("vos_uv") or 0.0) * 1e-6
    rs = float(args["r_source_ohm"])
    r1 = float(args["r1_ground_ohm"])
    r2 = float(args["r2_feedback_ohm"])
    gain = 1.0 + r2 / r1
    rp_ideal = (r1 * r2) / (r1 + r2)
    rcomp = max(0.0, rp_ideal - rs)
    # With Rcomp compensation, residual input difference current is Ios:
    err_comp = gain * (vos + ios * rs)
    return {
        "closed_loop_gain": round(gain, 4),
        "parallel_resistance_r1_r2_ohm": round(rp_ideal, 2),
        "recommended_rcomp_ohm": round(rcomp, 2),
        "uncompensated_error_v_bound": round(abs(vos * gain) + ib * r2 + gain * ib * abs(rp_ideal - rs), 6),
        "compensated_error_v_typical": round(abs(err_comp), 6),
        "gain_times_vos_only_v": round(gain * vos, 6),
        "formula_note": "未补偿上界 ≈ (1+R2/R1)·Vos + Ib·R2 + (1+R2/R1)·Ib·|Rp-Rs|；加入 Rcomp=Rp-Rs 后残余误差 ≈ (1+R2/R1)·(Vos+Ios·Rs)。",
    }


@tool("calc_shunt_amplifier", "calc", "电流采样放大器设计",
      "Design a low-side / high-side current sense chain: shunt resistor value, power rating, sense voltage range and output voltage swing for a given amplifier gain.",
      properties={
          "max_current_a": _NUM, "target_gain": _NUM, "vref_v": _NUM, "vcc_v": _NUM,
          "shunt_milliohm": _NUM, "sense_full_scale_v": _NUM,
      }, required=["max_current_a", "target_gain"])
def _calc_shunt_amp_tool(args):
    imax = float(args["max_current_a"])
    gain = float(args["target_gain"])
    vref = float(args.get("vref_v") or 0.0)
    vcc = float(args.get("vcc_v") or 3.3)
    fs = args.get("sense_full_scale_v")
    r_shunt = float(args["shunt_milliohm"]) * 1e-3 if args.get("shunt_milliohm") is not None else (
        (float(fs) / gain) / imax if fs is not None else (0.1 * vcc / gain) / imax
    )
    v_shunt_mv = imax * r_shunt * 1e3
    v_out_max = vref + imax * r_shunt * gain
    p_shunt = imax * imax * r_shunt
    return {
        "shunt_resistance_ohm": round(r_shunt, 6),
        "shunt_resistance_mohm": round(r_shunt * 1e3, 4),
        "shunt_voltage_at_max_mv": round(v_shunt_mv, 4),
        "output_voltage_at_max_v": round(v_out_max, 4),
        "shunt_power_w": round(p_shunt, 4),
        "recommended_resistor_power_w": round(p_shunt * 2.0, 4),
        "fits_supply_swing": v_out_max <= vcc * 0.95,
        "notes": "采样电阻功率建议按计算功耗 ≥2 倍余量选型（精密测量建议 ≤1% 温漂 TCR ≤50ppm/°C 合金电阻）。",
    }


@tool("calc_butterworth_lc", "calc", "巴特沃斯 LC 低通滤波器",
      "Synthesize Butterworth LC low-pass ladder values for order N (1-5), source/load impedance R0 and cutoff frequency fc (both T-series-L-first and pi-shunt-C-first topologies).",
      properties={"order": _NUM, "fc_hz": _NUM, "r0_ohm": _NUM, "topology": {"type": "string", "enum": ["pi", "t"]}},
      required=["order", "fc_hz", "r0_ohm"])
def _calc_butter_lc_tool(args):
    n = int(args["order"])
    if n < 1 or n > 5:
        raise ValueError("支持阶数 N = 1..5")
    fc = float(args["fc_hz"])
    r0 = float(args["r0_ohm"])
    topo = str(args.get("topology") or "pi")
    g_table = {
        1: [2.0],
        2: [1.41421356, 1.41421356],
        3: [1.0, 2.0, 1.0],
        4: [0.76536686, 1.84775907, 1.84775907, 0.76536686],
        5: [0.61803399, 1.61803399, 2.0, 1.61803399, 0.61803399],
    }
    omega_c = 2.0 * _math.pi * fc
    elems: list[dict[str, Any]] = []
    for k, gk in enumerate(g_table[n]):
        is_c = (k % 2 == 0) if topo == "pi" else (k % 2 == 1)
        if is_c:
            elems.append({"pos": k + 1, "type": "C_shunt" if topo == "pi" else "C_series", "value_uf": round((gk / (omega_c * r0)) * 1e6, 4)})
        else:
            elems.append({"pos": k + 1, "type": "L_series", "value_uh": round((gk * r0 / omega_c) * 1e6, 4)})
    return {"order": n, "topology": topo, "fc_hz": fc, "r0_ohm": r0, "elements": elems,
            "note": "g 系数来自标准 Butterworth 原型（-3 dB 截止点精确为 fc）；pi 拓扑首件为并联 C（C_shunt），其余 L 均为串联臂 L_series；t 拓扑首件为串联 L，中间 C 为串联 C_series（若需对地并联 C 滤波器请选 pi 拓扑）。"}


@tool("calc_impedance_match_l", "calc", "L 型阻抗匹配网络",
      "Compute L-section impedance matching components (series arm + shunt arm) to transform R_low to R_high at target frequency f0, plus approximate bandwidth.",
      properties={"r_low_ohm": _NUM, "r_high_ohm": _NUM, "freq_hz": _NUM, "highpass": _BOOL},
      required=["r_low_ohm", "r_high_ohm", "freq_hz"])
def _calc_lmatch_tool(args):
    rl = float(args["r_low_ohm"])
    rh = float(args["r_high_ohm"])
    f0 = float(args["freq_hz"])
    if rl <= 0 or rh <= rl:
        raise ValueError("需满足 0 < R_low < R_high（R_high→R_low 也可匹配，请交换两侧顺序输入）")
    q = _math.sqrt(rh / rl - 1.0)
    w = 2.0 * _math.pi * f0
    highpass = bool(args.get("highpass", False))
    # Standard L-match (R_high at shunt side, R_low transformed up by (1+Q^2)):
    # Shunt branch across R_high has reactance X_p = R_high / Q; series branch from R_low has X_s = Q * R_low.
    x_s = q * rl
    x_p = rh / q
    # Low-pass: series L = X_s/w, shunt C with X_C = X_p
    l_lp = x_s / w
    c_lp = 1.0 / (w * x_p)
    # High-pass: series C with X_C = X_s, shunt L = X_p/w
    c_hp = 1.0 / (w * x_s)
    l_hp = x_p / w
    return {
        "q_factor": round(q, 4), "freq_hz": f0, "approx_bandwidth_hz": round(f0 / q, 2),
        "orientation": "低阻端串联臂 + 高阻端并联臂（高阻负载接在并联臂节点）",
        "exact_network": {
            "topology_lowpass": "低阻端串联 L → 高阻端节点对地并联 C",
            "series_l_uh": round(l_lp * 1e6, 5),
            "shunt_c_uf": round(c_lp * 1e6, 5),
            "topology_highpass": "低阻端串联 C → 高阻端节点对地并联 L",
            "series_c_uf": round(c_hp * 1e6, 5),
            "shunt_l_uh": round(l_hp * 1e6, 5),
        },
        "selected_preference": "highpass" if highpass else "lowpass",
    }


@tool("calc_supercap_backup", "calc", "超级电容后备电源计算",
      "Size supercapacitor capacitance for a constant-power or constant-current backup load, accounting for minimum system voltage, ESR droop and DC/DC efficiency.",
      properties={
          "v_full": _NUM, "v_min": _NUM, "backup_time_s": _NUM, "load_power_w": _NUM, "load_current_a": _NUM,
          "esr_ohm": _NUM, "converter_efficiency": _NUM, "aging_margin": _NUM,
      }, required=["v_full", "v_min", "backup_time_s"])
def _calc_supercap_tool(args):
    vf, vmin, t = float(args["v_full"]), float(args["v_min"]), float(args["backup_time_s"])
    esr = float(args.get("esr_ohm") or 0.0)
    eff = min(1.0, max(0.1, float(args.get("converter_efficiency") or 0.9)))
    margin = float(args.get("aging_margin") or 1.25)
    if vf <= vmin:
        raise ValueError("v_full 必须大于 v_min")
    if args.get("load_power_w") is not None:
        p_in = float(args["load_power_w"]) / eff
        # Average discharge current approximation over usable window
        v_avg = (vf + vmin) / 2
        i_avg = p_in / v_avg
        mode = "constant_power_approx"
    elif args.get("load_current_a") is not None:
        i_avg = float(args["load_current_a"]) / eff
        mode = "constant_current"
    else:
        raise ValueError("请提供 load_power_w 或 load_current_a")
    v_droop = i_avg * esr
    dv = vf - vmin - v_droop
    if dv <= 0:
        raise ValueError("ESR 压降超过可用电压窗口，请减小 ESR 或减小负载电流")
    c_farad = (i_avg * t / dv) * margin
    energy_useful_j = 0.5 * c_farad * (vf * vf - vmin * vmin)
    energy_load_j = (float(args.get("load_power_w")) if args.get("load_power_w") is not None else vf * float(args["load_current_a"])) * t
    return {
        "mode": mode, "average_input_current_a": round(i_avg, 4), "esr_droop_v": round(v_droop, 4),
        "usable_voltage_window_v": round(dv, 4), "recommended_capacitance_f": round(c_farad, 3),
        "stored_energy_j": round(energy_useful_j, 2), "required_load_energy_j": round(energy_load_j, 2),
        "efficiency_factor": eff, "aging_margin_factor": margin,
    }


@tool("calc_fan_life_cooling", "calc", "强制风冷散热估算",
      "Estimate required airflow (CFM / m³/h) to remove heat P in an enclosure with target air temperature rise ΔT, plus heatsink thermal resistance target.",
      properties={"power_w": _NUM, "delta_t_c": _NUM, "ambient_c": _NUM, "tj_max_c": _NUM, "rth_jc_c_w": _NUM},
      required=["power_w", "delta_t_c"])
def _calc_fan_cooling_tool(args):
    p = float(args["power_w"])
    dt = float(args["delta_t_c"])
    if dt <= 0:
        raise ValueError("温差 ΔT 必须大于 0")
    # Air volumetric heat capacity ~ 1120 J/(m^3*K) at sea level -> m^3/s = P / (1120 * dT)
    m3_s = p / (1120.0 * dt)
    cfm = m3_s * 2118.88
    m3_h = m3_s * 3600.0
    out = {"power_w": p, "delta_t_c": dt, "required_airflow_m3_s": round(m3_s, 6), "required_airflow_m3_h": round(m3_h, 2), "required_airflow_cfm": round(cfm, 2)}
    if args.get("rth_jc_c_w") is not None and args.get("tj_max_c") is not None:
        ta = float(args.get("ambient_c") or 25.0)
        air_local = ta + dt
        rth_total_max = (float(args["tj_max_c"]) - air_local) / p
        rth_sa_needed = rth_total_max - float(args["rth_jc_c_w"])
        out["local_air_temp_c"] = round(air_local, 2)
        out["max_total_rth_ja_c_w"] = round(rth_total_max, 3)
        out["required_heatsink_rth_sa_c_w"] = round(rth_sa_needed, 3)
        out["heatsink_feasible"] = rth_sa_needed > 0
    return out

