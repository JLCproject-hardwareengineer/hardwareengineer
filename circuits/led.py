"""Deterministic LED reference-circuit generator.

The generator does not invent component stock: it computes the electrical values, emits a real EasyEDA Pro folder
project with a schematic and a routed PCB, writes a BOM with explicit ``TBD`` supplier fields where no verified LCSC
part is known, and prints an ASCII schematic.  A configured LLM may *extract* the request parameters, but the
calculation and the emitted records are always deterministic and schema-checked.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .easyeda import CircuitSpec, Part, PowerFlag, Track, Wire, write_project

E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2,
       6.8, 7.5, 8.2, 9.1)
COLORS: dict[str, dict[str, Any]] = {
    "red": {"zh": "红色", "vf": 1.8, "wavelength": 625, "lcsc": ""},
    "orange": {"zh": "橙色", "vf": 2.0, "wavelength": 605, "lcsc": ""},
    "yellow": {"zh": "黄色", "vf": 2.0, "wavelength": 590, "lcsc": ""},
    "green": {"zh": "绿色", "vf": 2.1, "wavelength": 525, "lcsc": ""},
    "blue": {"zh": "蓝色", "vf": 3.0, "wavelength": 470, "lcsc": ""},
    "white": {"zh": "白色", "vf": 3.0, "wavelength": None, "lcsc": ""},
    "warm_white": {"zh": "暖白", "vf": 3.0, "wavelength": None, "lcsc": ""},
    "ir": {"zh": "红外", "vf": 1.2, "wavelength": 940, "lcsc": ""},
    "uv": {"zh": "紫外", "vf": 3.4, "wavelength": 395, "lcsc": ""},
}
POWER_RATINGS = (0.0625, 0.1, 0.125, 0.25, 0.5, 1.0, 2.0)
TOPOLOGIES = ("auto", "simple", "series", "parallel")
MAX_SERIES = 4
MAX_PARALLEL = 6


@dataclass
class LedSpec:
    supply_v: float = 5.0
    color: str = "red"
    current_a: float = 0.01
    count: int = 1
    topology: str = "auto"
    package: str = "0603"
    title: str = "LED indicator"
    request: str = ""
    assumptions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "supplyV": self.supply_v, "color": self.color,
            "colorZh": COLORS.get(self.color, {}).get("zh", self.color),
            "forwardV": COLORS.get(self.color, {}).get("vf", 2.0),
            "currentA": self.current_a, "currentMA": round(self.current_a * 1000, 3),
            "count": self.count, "topology": self.topology, "package": self.package,
            "title": self.title, "request": self.request, "assumptions": self.assumptions,
        }


# ---------------------------------------------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------------------------------------------
def _first_float(pattern: str, text: str) -> float | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except (TypeError, ValueError):
        return None


def _color(text: str) -> str | None:
    pairs = (
        ("warm_white", ("暖白", "warm white", "warm-white")),
        ("white", ("白色", "白光", "white")),
        ("blue", ("蓝色", "蓝光", "blue")),
        ("green", ("绿色", "绿光", "green")),
        ("yellow", ("黄色", "黄光", "yellow", "amber", "琥珀")),
        ("orange", ("橙色", "橙光", "orange")),
        ("red", ("红色", "红光", "red")),
        ("uv", ("紫外", "uv")),
        ("ir", ("红外", "ir")),
    )
    lower = text.lower()
    for name, words in pairs:
        if any(word in lower for word in words):
            return name
    return None


def _current(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(ma|毫安|a|安|amps?)\b", text, re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    if unit in ("ma", "毫安"):
        value /= 1000.0
    if value <= 0:
        return None
    if value > 1.0:
        value = 1.0
    return value


def _count(text: str) -> int | None:
    match = re.search(r"(\d+)\s*(?:个|颗|只|pcs?)", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)\s+(?:[A-Za-z]+\s+){0,3}(?:leds?|lights?)\b", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"(?:led|灯|发光二极管)\s*[x×]\s*(\d+)", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def parse_spec(text: str, *, supply: float | None = None, color: str | None = None,
               current: float | None = None, count: int | None = None, topology: str | None = None,
               package: str | None = None, title: str | None = None) -> LedSpec:
    raw = " ".join((text or "").split())
    spec = LedSpec(request=raw)
    spec.supply_v = float(supply) if supply is not None else (_first_float(r"(\d+(?:\.\d+)?)\s*(?:v|伏)", raw) or 5.0)
    detected_color = _color(raw)
    spec.color = (color or detected_color or "red").lower()
    if spec.color not in COLORS:
        spec.assumptions.append(f"Unknown colour {spec.color!r}; using red forward voltage.")
        spec.color = "red"
    spec.current_a = float(current) if current is not None else (_current(raw) or 0.01)
    if current is not None and spec.current_a > 1.0:
        spec.current_a /= 1000.0
        spec.assumptions.append("Explicit --current above 1 was interpreted as mA.")
    spec.count = int(count) if count is not None else (_count(raw) or 1)
    spec.topology = (topology or ("series" if re.search(r"串联|series", raw, re.I) else
                                  "parallel" if re.search(r"并联|parallel", raw, re.I) else "auto")).lower()
    if spec.topology not in TOPOLOGIES:
        spec.topology = "auto"
    spec.count = max(1, min(spec.count,
                            MAX_SERIES if spec.topology == "series" else MAX_PARALLEL))
    if package:
        spec.package = package
    else:
        match = re.search(r"(0402|0603|0805|1206)", raw)
        spec.package = match.group(1) if match else "0603"
    spec.title = title or f"{spec.supply_v:g}V {COLORS[spec.color]['zh']} LED"
    if not raw:
        spec.assumptions.append("No request text; using a 5 V single red LED at 10 mA.")
    if not re.search(r"(\d+(?:\.\d+)?)\s*(?:v|伏)", raw, re.IGNORECASE) and supply is None:
        spec.assumptions.append("Supply voltage not stated; assumed 5 V.")
    if _current(raw) is None and current is None:
        spec.assumptions.append("Current not stated; assumed 10 mA.")
    return spec


LLM_SPEC_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "supplyV": {"type": "number", "minimum": 0.5, "maximum": 48},
        "color": {"type": "string", "enum": sorted(COLORS)},
        "currentMA": {"type": "number", "minimum": 0.1, "maximum": 100},
        "count": {"type": "integer", "minimum": 1, "maximum": 6},
        "topology": {"type": "string", "enum": list(TOPOLOGIES)},
        "package": {"type": "string", "enum": ["0402", "0603", "0805", "1206"]},
        "title": {"type": "string"},
        "assumptions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["supplyV", "color", "currentMA", "count"],
    "additionalProperties": False,
}


def parse_with_llm(text: str, llm: Any) -> tuple[LedSpec | None, dict[str, Any]]:
    """Ask the configured agent model to extract only the parameters; never executes model output."""
    from ..llm.prompts import build_system_prompt

    if llm is None:
        return None, {"status": "offline"}
    system = ("You extract LED circuit parameters from a user request. Do not invent a different circuit. "
              "If a value is absent, use 5 V, red, 10 mA and 1 LED. Return only the requested JSON object.")
    result = llm.complete_json(
        "plan_generation", system=build_system_prompt(system, LLM_SPEC_SCHEMA, "zh"),
        user=text, schema=LLM_SPEC_SCHEMA, total_budget_seconds=25.0)
    if result.status != "ok" or not result.data:
        return None, {"status": "unavailable", "attempts": [a.to_dict() for a in result.attempts]}
    data = result.data
    try:
        spec = LedSpec(
            supply_v=float(data["supplyV"]), color=str(data["color"]).lower(),
            current_a=float(data["currentMA"]) / 1000.0, count=int(data["count"]),
            topology=str(data.get("topology") or "auto"), package=str(data.get("package") or "0603"),
            title=str(data.get("title") or "LED indicator"), request=text,
            assumptions=[str(item) for item in (data.get("assumptions") or [])],
        )
    except (KeyError, TypeError, ValueError) as exc:
        return None, {"status": "schema_rejected", "reason": str(exc)[:160]}
    spec.count = max(1, min(spec.count, MAX_PARALLEL))
    if spec.color not in COLORS:
        spec.color = "red"
    return spec, {"status": "ok", "provider": result.provider}


# ---------------------------------------------------------------------------------------------------------------
# electrical calculation
# ---------------------------------------------------------------------------------------------------------------
def _next_e24(value: float) -> float:
    if value <= 0:
        return E24[0]
    decade = 10 ** math.floor(math.log10(value))
    for step in E24:
        candidate = step * decade
        if candidate >= value * 0.999999:
            return candidate
    return 10.0 * decade


def _format_ohm(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:g}MΩ"
    if value >= 1000:
        return f"{value / 1000:g}kΩ"
    return f"{value:g}Ω"


def _power_rating(power: float) -> tuple[float | None, float]:
    for rating in POWER_RATINGS:
        if rating >= power * 2.0:
            return rating, rating / power if power > 0 else float("inf")
    return None, 0.0


def calculate(spec: LedSpec) -> dict[str, Any]:
    vf = float(COLORS[spec.color]["vf"])
    count = max(1, spec.count)
    topology = spec.topology
    warnings: list[dict[str, str]] = []
    assumptions = list(spec.assumptions)
    if topology == "auto":
        topology = "series" if count > 1 and spec.supply_v > vf * count + 0.5 else (
            "simple" if count == 1 else "parallel")
    if topology == "simple":
        count = 1
    if topology == "series" and count > MAX_SERIES:
        count = MAX_SERIES
        warnings.append({"zh": "串联链最多支持 4 颗 LED，已按 4 颗计算。", "en": "Series chain capped at 4 LEDs."})
    if topology == "series" and spec.supply_v <= vf * count + 0.2:
        topology = "parallel"
        warnings.append({"zh": "电源电压不足以驱动该串联链，已改为每颗独立限流并联。",
                         "en": "Supply cannot drive the series chain; using one resistor per LED in parallel."})
    headroom = spec.supply_v - vf * count if topology == "series" else spec.supply_v - vf
    if headroom <= 0.05:
        return {
            "ok": False, "topology": topology, "forwardV": vf, "count": count,
            "headroomV": round(headroom, 4), "warnings": warnings + [{
                "zh": "LED 正向电压不低于电源电压，无法用串联电阻设定电流。请提高电源或减少串联数量。",
                "en": "LED forward voltage is not below the supply; raise the supply or reduce the series count.",
            }],
            "assumptions": assumptions,
        }
    raw = headroom / spec.current_a
    resistor = _next_e24(raw)
    actual_current = headroom / resistor
    resistor_power = actual_current * actual_current * resistor
    rating, margin = _power_rating(resistor_power)
    led_power = vf * actual_current
    total_current = actual_current * (count if topology == "parallel" else 1)
    if rating is None:
        warnings.append({"zh": "电阻功耗超过 2 W 参考范围，请改用更高功率或并联电阻。",
                         "en": "Resistor dissipation exceeds the 2 W reference range; use a higher-power or parallel resistor."})
    if resistor < 10:
        warnings.append({"zh": "计算电阻小于 10 Ω，电源容差和 LED 正向电压离散会显著改变电流。",
                         "en": "The resistor is below 10 ohm; supply tolerance and LED Vf spread will strongly affect current."})
    if actual_current > spec.current_a * 1.12:
        warnings.append({"zh": "E24 取整后实际电流比目标高 12% 以上，请核对亮度与功耗。",
                         "en": "The E24-rounded resistor raises current by more than 12%; verify brightness and dissipation."})
    dropout = headroom / spec.supply_v if spec.supply_v else 0
    if dropout < 0.15:
        warnings.append({"zh": "电阻上的余量不足电源电压的 15%，电源纹波会明显调制 LED 电流。",
                         "en": "Headroom is below 15% of the supply; supply ripple will modulate the LED current."})
    return {
        "ok": True, "topology": topology, "forwardV": vf, "count": count,
        "supplyV": spec.supply_v, "targetCurrentA": spec.current_a,
        "headroomV": round(headroom, 4), "resistanceRawOhm": round(raw, 4),
        "resistanceOhm": round(resistor, 4), "resistanceLabel": _format_ohm(resistor),
        "actualCurrentA": round(actual_current, 6), "actualCurrentMA": round(actual_current * 1000, 3),
        "resistorPowerW": round(resistor_power, 6), "resistorRatingW": rating,
        "resistorDerating": round(margin, 2) if margin else None,
        "ledPowerW": round(led_power, 6), "totalCurrentA": round(total_current, 6),
        "warnings": warnings, "assumptions": assumptions,
    }


# ---------------------------------------------------------------------------------------------------------------
# circuit construction
# ---------------------------------------------------------------------------------------------------------------
def _sch_geometry(spec: LedSpec, calc: dict[str, Any]) -> dict[str, Any]:
    topology = calc["topology"]
    count = calc["count"]
    parts: list[dict[str, Any]] = []
    wires: list[Wire] = []
    powers: list[PowerFlag] = []
    # Power input connector: VCC flag above pin 1, GND flag below pin 2.
    j_x, j_y = 200.0, 520.0
    parts.append({"designator": "J1", "value": f"{spec.supply_v:g}V IN", "kind": "hdr2",
                  "pins": {"1": "VCC", "2": "GND"}, "x": j_x, "y": j_y})
    wires.append(Wire("VCC", ((170, j_y), (170, j_y + 50))))
    wires.append(Wire("GND", ((230, j_y), (230, j_y - 50))))
    powers.append(PowerFlag("VCC", 170, j_y + 50, "up"))
    powers.append(PowerFlag("GND", 230, j_y - 50, "down"))
    if topology == "series":
        base_y = 520.0
        r_x = 430.0
        parts.append({"designator": "R1", "value": calc["resistanceLabel"], "kind": "res",
                      "pins": {"1": "VCC", "2": "LED_A1"}, "x": r_x, "y": base_y})
        wires.append(Wire("VCC", ((r_x - 20, base_y), (r_x - 20, base_y + 50))))
        powers.append(PowerFlag("VCC", r_x - 20, base_y + 50, "up"))
        nets = [f"LED_A1"] + [f"LED_K{i + 1}" for i in range(1, count)]
        for index in range(count):
            d_x = 620.0 + index * 160.0
            anode = "LED_A1" if index == 0 else f"LED_K{index}"
            cathode = f"LED_K{index + 1}" if index < count - 1 else "GND"
            parts.append({"designator": f"D{index + 1}", "value": COLORS[spec.color]["zh"],
                          "kind": "led", "pins": {"1": anode, "2": cathode}, "x": d_x, "y": base_y})
            if index == 0:
                wires.append(Wire(anode, ((r_x + 20, base_y), (d_x - 20, base_y))))
            else:
                wires.append(Wire(anode, ((d_x - 160 + 20, base_y), (d_x - 20, base_y))))
            if index == count - 1:
                wires.append(Wire("GND", ((d_x + 20, base_y), (d_x + 20, base_y - 50))))
                powers.append(PowerFlag("GND", d_x + 20, base_y - 50, "down"))
    else:
        rows = 1 if count <= 3 else 2
        for index in range(count):
            row = index // 3
            col = index % 3
            base_y = 600.0 - row * 220.0
            r_x = 430.0 + col * 230.0
            d_x = 600.0 + col * 230.0
            net = f"LED_A{index + 1}"
            parts.append({"designator": f"R{index + 1}", "value": calc["resistanceLabel"], "kind": "res",
                          "pins": {"1": "VCC", "2": net}, "x": r_x, "y": base_y})
            parts.append({"designator": f"D{index + 1}", "value": COLORS[spec.color]["zh"], "kind": "led",
                          "pins": {"1": net, "2": "GND"}, "x": d_x, "y": base_y})
            wires.append(Wire("VCC", ((r_x - 20, base_y), (r_x - 20, base_y + 50))))
            powers.append(PowerFlag("VCC", r_x - 20, base_y + 50, "up"))
            wires.append(Wire(net, ((r_x + 20, base_y), (d_x - 20, base_y))))
            wires.append(Wire("GND", ((d_x + 20, base_y), (d_x + 20, base_y - 50))))
            powers.append(PowerFlag("GND", d_x + 20, base_y - 50, "down"))
    return {"parts": parts, "wires": wires, "powers": powers}


def _pcb_layout(spec: LedSpec, calc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[Track], float, float]:
    topology = calc["topology"]
    count = calc["count"]
    parts: list[dict[str, Any]] = []
    tracks: list[Track] = []
    if topology == "series":
        board_w = max(2400.0, 1500.0 + max(0, count - 1) * 400.0 + 700.0)
    else:
        board_w = max(2400.0, 1200.0 + max(1, count) * 500.0)
    board_h = 1600.0
    j_x, j_y = 300.0, 800.0
    parts.append({"designator": "J1", "value": "POWER", "kind": "hdr2", "pcb_x": j_x, "pcb_y": j_y})
    rail_top = 1250.0
    rail_bottom = 350.0
    # J1.1 -> top rail; J1.2 -> bottom rail
    tracks.append(Track("VCC", ((j_x - 50, j_y), (j_x - 50, rail_top)), width=15))
    tracks.append(Track("GND", ((j_x + 50, j_y), (j_x + 50, rail_bottom)), width=15))
    if topology == "series":
        r_x = 800.0
        parts.append({"designator": "R1", "value": calc["resistanceLabel"], "kind": "res",
                      "pcb_x": r_x, "pcb_y": 800.0})
        tracks.append(Track("VCC", ((j_x - 50, rail_top), (r_x - 29.66, rail_top),
                                    (r_x - 29.66, 800)), width=15))
        tracks.append(Track("LED_A1", ((r_x + 29.66, 800.0), (1500.0 - 31.1, 800.0)), width=15))
        for index in range(count):
            d_x = 1500.0 + index * 400.0
            anode = "LED_A1" if index == 0 else f"LED_K{index}"
            cathode = f"LED_K{index + 1}" if index < count - 1 else "GND"
            parts.append({"designator": f"D{index + 1}", "value": COLORS[spec.color]["zh"], "kind": "led",
                          "pcb_x": d_x, "pcb_y": 800.0})
            if index > 0:
                tracks.append(Track(anode, ((d_x - 400.0 + 31.1, 800.0), (d_x - 31.1, 800.0)), width=15))
            if index == count - 1:
                tracks.append(Track("GND", ((d_x + 31.1, 800.0), (d_x + 31.1, rail_bottom),
                                            (j_x + 50, rail_bottom)), width=15))
    else:
        for index in range(count):
            r_x = 800.0 + index * 500.0
            d_x = 1150.0 + index * 500.0
            net = f"LED_A{index + 1}"
            parts.append({"designator": f"R{index + 1}", "value": calc["resistanceLabel"], "kind": "res",
                          "pcb_x": r_x, "pcb_y": 800.0})
            parts.append({"designator": f"D{index + 1}", "value": COLORS[spec.color]["zh"], "kind": "led",
                          "pcb_x": d_x, "pcb_y": 800.0})
            tracks.append(Track("VCC", ((r_x - 29.66, rail_top), (r_x - 29.66, 800.0)), width=15))
            tracks.append(Track(net, ((r_x + 29.66, 800.0), (d_x - 31.1, 800.0)), width=15))
            tracks.append(Track("GND", ((d_x + 31.1, 800.0), (d_x + 31.1, rail_bottom)), width=15))
        # rails (draw last so T-junctions are explicit)
        tracks.append(Track("VCC", ((j_x - 50, rail_top), (800.0 + (count - 1) * 500.0 - 29.66, rail_top)),
                            width=15))
        tracks.append(Track("GND", ((j_x + 50, rail_bottom), (1150.0 + (count - 1) * 500.0 + 31.1,
                                                              rail_bottom)), width=15))
    return parts, tracks, board_w, board_h


def build_spec(spec: LedSpec, calc: dict[str, Any]) -> CircuitSpec:
    sch = _sch_geometry(spec, calc)
    pcb_parts, tracks, board_w, board_h = _pcb_layout(spec, calc)
    pcb_by_ref = {part["designator"]: part for part in pcb_parts}
    parts: list[Part] = []
    for entry in sch["parts"]:
        ref = entry["designator"]
        pcb = pcb_by_ref.get(ref, {})
        kind = entry["kind"]
        footprint = {"res": f"R{spec.package}", "led": f"LED{spec.package}", "hdr2": "HDR-2P_2.54mm"}[kind]
        value = entry["value"]
        parts.append(Part(
            designator=ref, value=value, footprint=footprint, kind=kind, pins=entry["pins"],
            x=entry["x"], y=entry["y"], pcb_x=float(pcb.get("pcb_x", 0.0)),
            pcb_y=float(pcb.get("pcb_y", 0.0)),
            lcsc=(COLORS[spec.color]["lcsc"] if kind == "led" else "") or "",
            mpn="", name={"res": "R", "led": f"LED-{spec.color.upper()}", "hdr2": "POWER"}[kind],
        ))
    bom = []
    for part in parts:
        bom.append({
            "designator": part.designator, "value": part.value, "footprint": part.footprint,
            "mpn": "TBD", "lcsc": "TBD", "quantity": "1",
        })
    nets: dict[str, list[str]] = {}
    for part in parts:
        for pin, net in part.pins.items():
            nets.setdefault(net, []).append(f"{part.designator}.{pin}")
    notes = [
        f"{spec.title} / {spec.supply_v:g} V / {calc['actualCurrentMA']:g} mA / {spec.color}",
        f"R = {calc['resistanceLabel']} (E24), P = {calc['resistorPowerW'] * 1000:.1f} mW",
        f"{calc['topology']} topology, {calc['count']} LED(s)",
        "Generated by hw-audit; verify Vf, footprint, polarity and supplier part before ordering.",
    ]
    circuit = CircuitSpec(
        name=_project_name(spec, calc), title=spec.title, parts=parts, powers=sch["powers"],
        wires=sch["wires"], tracks=tracks, notes=notes,
        board_width=board_w, board_height=board_h, bom=bom,
    )
    circuit.netlist = nets  # type: ignore[attr-defined]
    return circuit


def _project_name(spec: LedSpec, calc: dict[str, Any] | None = None) -> str:
    topology = (calc or {}).get("topology", spec.topology)
    count = int((calc or {}).get("count", spec.count) or spec.count)
    mode = "SER" if topology == "series" else "PAR" if topology == "parallel" else "ONE"
    safe = re.sub(r"[^A-Za-z0-9]+", "_", f"LED_{spec.supply_v:g}V_{spec.color}_{count}X_{mode}").strip("_")
    return safe.upper()


# ---------------------------------------------------------------------------------------------------------------
# text rendering
# ---------------------------------------------------------------------------------------------------------------
def render_ascii(spec: LedSpec, calc: dict[str, Any]) -> str:
    color = COLORS[spec.color]
    if not calc.get("ok"):
        return "  VCC ──[ ? ]── ✗ no headroom ── GND"
    r = calc["resistanceLabel"]
    current = f"{calc['actualCurrentMA']:g} mA"
    topology = calc["topology"]
    lines: list[str] = []
    if topology == "series":
        chain = "──▶|──".join("" for _ in range(calc["count"]))
        lines.append(f"  VCC ──[ R1 {r} ]──{chain}── GND")
    else:
        for index in range(calc["count"]):
            prefix = "  VCC " if index == 0 else "      "
            lines.append(f"{prefix}──[ R{index + 1} {r} ]──▶|── GND")
    lines.append("")
    lines.append(f"  {color['zh']} LED · {current} · {spec.supply_v:g} V · Vf={calc['forwardV']:g} V")
    lines.append(f"  R={r} · P_R={calc['resistorPowerW'] * 1000:.1f} mW · "
                 f"rating={calc['resistorRatingW'] or 'TBD'} W")
    return "\n".join(lines)


def render_summary(spec: LedSpec, calc: dict[str, Any], project: dict[str, Any] | None = None) -> str:
    lines = [render_ascii(spec, calc), ""]
    lines.append(f"  topology : {calc['topology']}  LEDs: {calc['count']}  colour: {COLORS[spec.color]['zh']}")
    lines.append(f"  supply   : {spec.supply_v:g} V   target: {spec.current_a * 1000:g} mA   "
                 f"actual: {calc['actualCurrentMA']:g} mA")
    if calc.get("ok"):
        lines.append(f"  resistor : {calc['resistanceLabel']}  (raw {calc['resistanceRawOhm']:.1f} Ω, "
                     f"E24 {calc['resistanceOhm']:.1f} Ω)")
        lines.append(f"  power    : resistor {calc['resistorPowerW'] * 1000:.1f} mW / "
                     f"rating {calc['resistorRatingW'] or 'TBD'} W; LED {calc['ledPowerW'] * 1000:.1f} mW")
    if project:
        lines.append(f"  project  : {project['project']}")
        lines.append(f"  schematic: {project['schematic']}")
        lines.append(f"  pcb      : {project['pcb']}")
    for warning in calc.get("warnings") or []:
        lines.append(f"  ! {warning.get('zh') or warning.get('en')}")
    for assumption in calc.get("assumptions") or []:
        lines.append(f"  · {assumption}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------
# generation + open
# ---------------------------------------------------------------------------------------------------------------
def generate(spec: LedSpec, target: str | Path, *, overwrite: bool = False, open_after: bool = False) -> dict[str, Any]:
    calc = calculate(spec)
    if not calc.get("ok"):
        return {"ok": False, "spec": spec.to_dict(), "calculation": calc,
                "message": {"zh": "电源电压不足，未生成工程。", "en": "Supply headroom is insufficient; no project written."}}
    circuit = build_spec(spec, calc)
    project = write_project(circuit, target, overwrite=overwrite)
    result = {
        "ok": True, "schema": "hw-audit.led/v1", "spec": spec.to_dict(), "calculation": calc,
        "project": project, "netlist": getattr(circuit, "netlist", {}),
        "ascii": render_ascii(spec, calc), "bom": circuit.bom,
        "warnings": calc.get("warnings") or [], "assumptions": calc.get("assumptions") or [],
        "safety": {
            "supplierFields": "BOM MPN/LCSC are TBD until a verified part is chosen; hw-audit never invents stock.",
            "verification": "Open the project, run ERC/DRC in EasyEDA Pro, and verify the LED datasheet.",
        },
    }
    if open_after:
        result["open"] = open_in_easyeda(project["index"])
    return result


def open_in_easyeda(index_path: str | Path) -> dict[str, Any]:
    path = Path(index_path).expanduser().resolve()
    if not path.is_file():
        return {"ok": False, "reason": "project index not found", "path": str(path)}
    client = find_client()
    try:
        if client:
            subprocess.Popen([client, str(path)], close_fds=True,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) if os.name == "nt" else 0)
            return {"ok": True, "method": "client", "client": client, "path": str(path)}
        if os.name == "nt" and hasattr(os, "startfile"):
            os.startfile(str(path))  # type: ignore[attr-defined]
            return {"ok": True, "method": "file-association", "path": str(path)}
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
            return {"ok": True, "method": "open", "path": str(path)}
        subprocess.Popen(["xdg-open", str(path)])
        return {"ok": True, "method": "xdg-open", "path": str(path)}
    except Exception as exc:  # noqa: BLE001 - reported, never fatal
        return {"ok": False, "reason": str(exc)[:240], "path": str(path), "client": client}


def find_client() -> str | None:
    env = os.environ.get("EASYEDA_PRO_CLIENT") or os.environ.get("LCEDA_PRO_CLIENT")
    if env and Path(env).is_file():
        return str(Path(env))
    names = ("easyeda-pro.exe", "lceda-pro.exe", "easyeda-pro", "lceda-pro")
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    candidates: list[Path] = []
    if os.name == "nt":
        bases = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
                 Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"]
        for base in bases:
            for name in ("easyeda-pro", "lceda-pro"):
                candidates.append(base / name / f"{name}.exe")
    else:
        candidates.extend([Path("/Applications/easyeda-pro.app/Contents/MacOS/easyeda-pro"),
                           Path("/Applications/lceda-pro.app/Contents/MacOS/lceda-pro"),
                           Path("/usr/bin/easyeda-pro"), Path("/usr/bin/lceda-pro")])
    return next((str(path) for path in candidates if path.is_file()), None)


# ---------------------------------------------------------------------------------------------------------------
# public entry
# ---------------------------------------------------------------------------------------------------------------
def make_led(text: str, target: str | Path, *, supply: float | None = None, color: str | None = None,
             current: float | None = None, count: int | None = None, topology: str | None = None,
             package: str | None = None, title: str | None = None, overwrite: bool = False,
             open_after: bool = False, llm: Any = None) -> dict[str, Any]:
    llm_info: dict[str, Any] = {"status": "not_requested"}
    if llm is not None:
        spec, llm_info = parse_with_llm(text, llm)
        if spec is None:
            spec = parse_spec(text, supply=supply, color=color, current=current, count=count,
                              topology=topology, package=package, title=title)
    else:
        spec = parse_spec(text, supply=supply, color=color, current=current, count=count,
                          topology=topology, package=package, title=title)
    result = generate(spec, target, overwrite=overwrite, open_after=open_after)
    result["llm"] = llm_info
    return result


__all__ = [
    "COLORS", "E24", "LedSpec", "LLM_SPEC_SCHEMA", "build_spec", "calculate", "find_client", "generate", "make_led",
    "open_in_easyeda", "parse_spec", "parse_with_llm", "render_ascii", "render_summary",
]
