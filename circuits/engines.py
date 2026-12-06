"""Circuit engine registry: analog, digital and mixed-signal reference generators.

Each engine is a deterministic template with an explicit netlist, component values and a documented intent.  A request
is routed to an engine by keyword scoring and, when a model is configured, by a schema-checked LLM choice; the model
never writes circuit records.  The engines share the same EasyEDA writer and can be followed by the real
嘉立创 EDA build/check/3D pipeline (``jlc build``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .easyeda import CircuitSpec, Part, PowerFlag, Wire, write_project
from .led import COLORS, LedSpec, generate as generate_led, parse_spec

AnalogBuilder = Callable[[str], tuple[CircuitSpec, dict[str, Any]]]


@dataclass
class Engine:
    id: str
    category: str
    title: dict[str, str]
    description: dict[str, str]
    keywords: tuple[str, ...]
    builder: AnalogBuilder | None
    status: str = "ready"


def _bom(parts: list[Part]) -> list[dict[str, str]]:
    return [{"designator": part.designator, "value": part.value, "footprint": part.footprint,
             "mpn": "TBD", "lcsc": "TBD", "quantity": "1"} for part in parts]


def _wire(net: str, *points: tuple[float, float]) -> Wire:
    return Wire(net, tuple(points))


def _flag(net: str, x: float, y: float, style: str = "up") -> PowerFlag:
    return PowerFlag(net, x, y, style)


def _spec(name: str, title: str, parts: list[Part], powers: list[PowerFlag], wires: list[Wire],
          *, notes: list[str], board: tuple[float, float] = (1800.0, 1200.0)) -> CircuitSpec:
    return CircuitSpec(name=name, title=title, parts=parts, powers=powers, wires=wires,
                       notes=notes, board_width=board[0], board_height=board[1], bom=_bom(parts))


# ---------------------------------------------------------------------------------------------------------------
# analog: RC low-pass filter
# ---------------------------------------------------------------------------------------------------------------
def _rc_lowpass(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "IN 2P", "HDR-2P_2.54mm", "hdr2", {"1": "IN", "2": "GND"}, 140, 450, 280, 800),
        Part("R1", "1k", "R0603", "res", {"1": "IN", "2": "OUT"}, 360, 450, 620, 800),
        Part("C1", "100nF", "C0603", "cap", {"1": "OUT", "2": "GND"}, 540, 450, 900, 800),
        Part("J2", "OUT 2P", "HDR-2P_2.54mm", "hdr2", {"1": "OUT", "2": "GND"}, 760, 450, 1200, 800),
    ]
    wires = [
        _wire("IN", (110, 450), (110, 520), (340, 520), (340, 450)),
        _wire("OUT", (380, 450), (520, 450)),
        _wire("OUT", (520, 450), (520, 520), (730, 520), (730, 450)),
        _wire("GND", (170, 450), (170, 370), (560, 370)),
        _wire("GND", (560, 450), (560, 370)),
        _wire("GND", (790, 450), (790, 370), (560, 370)),
    ]
    powers = [_flag("GND", 170, 370, "down")]
    analysis = {"type": "rc_lowpass", "r_ohm": 1000, "c_f": 100e-9,
                "cutoff_hz": 1 / (2 * 3.141592653589793 * 1000 * 100e-9),
                "formula": "fc = 1/(2*pi*R*C)"}
    spec = _spec("ANALOG_RC_LOWPASS", "RC low-pass filter (1 kΩ / 100 nF)", parts, powers, wires,
                 notes=["RC low-pass, single pole", "fc ≈ 1.59 kHz", "Replace R/C for the target bandwidth"],
                 board=(1500.0, 1100.0))
    return spec, analysis


# ---------------------------------------------------------------------------------------------------------------
# analog: AMS1117 3.3 V LDO
# ---------------------------------------------------------------------------------------------------------------
def _ldo(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "VIN 2P", "HDR-2P_2.54mm", "hdr2", {"1": "VIN", "2": "GND"}, 140, 500, 260, 800),
        Part("C1", "10uF", "C0603", "cap", {"1": "VIN", "2": "GND"}, 320, 400, 520, 650),
        Part("U1", "AMS1117-3.3", "SOT-223", "reg3",
             {"1": "GND", "2": "3V3", "3": "VIN", "4": "3V3"}, 500, 500, 800, 800),
        Part("C2", "10uF", "C0603", "cap", {"1": "3V3", "2": "GND"}, 700, 400, 1080, 650),
        Part("J2", "3V3 2P", "HDR-2P_2.54mm", "hdr2", {"1": "3V3", "2": "GND"}, 860, 500, 1320, 800),
    ]
    wires = [
        _wire("VIN", (110, 500), (110, 570), (468, 570), (468, 500)),
        _wire("VIN", (300, 400), (300, 570)),
        _wire("3V3", (532, 500), (532, 580), (830, 580), (830, 500)),
        _wire("3V3", (680, 400), (680, 580)),
        _wire("3V3", (500, 532), (500, 620), (830, 620), (830, 580)),
        _wire("GND", (170, 500), (170, 360), (890, 360)),
        _wire("GND", (340, 400), (340, 360)),
        _wire("GND", (500, 468), (500, 360)),
        _wire("GND", (720, 400), (720, 360)),
        _wire("GND", (890, 500), (890, 360)),
    ]
    powers = [_flag("GND", 170, 360, "down")]
    analysis = {"type": "ldo", "vin": 5.0, "vout": 3.3, "dropout_v": 1.7,
                "input_cap": "10uF", "output_cap": "10uF", "note": "AMS1117 dropout is not low; verify thermal."}
    spec = _spec("ANALOG_LDO_3V3", "5 V → 3.3 V LDO (AMS1117)", parts, powers, wires,
                 notes=["AMS1117-3.3, SOT-223", "10 uF input/output capacitors",
                        "Check dropout and thermals at the real load"], board=(1800.0, 1200.0))
    return spec, analysis


# ---------------------------------------------------------------------------------------------------------------
# digital: single AND gate with LED
# ---------------------------------------------------------------------------------------------------------------
def _and_gate(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "A 2P", "HDR-2P_2.54mm", "hdr2", {"1": "A", "2": "GND"}, 140, 500, 260, 950),
        Part("J2", "B 2P", "HDR-2P_2.54mm", "hdr2", {"1": "B", "2": "GND"}, 140, 330, 260, 550),
        Part("U1", "74LVC1G08", "SOT-23-5", "ic5",
             {"1": "A", "2": "B", "3": "GND", "4": "Y", "5": "VCC"}, 450, 450, 700, 750),
        Part("R1", "330Ω", "R0603", "res", {"1": "Y", "2": "LED_A"}, 650, 450, 1050, 750),
        Part("D1", "RED", "LED0603", "led", {"1": "LED_A", "2": "GND"}, 800, 450, 1250, 750),
    ]
    wires = [
        _wire("A", (110, 500), (110, 540), (420, 540), (420, 460)),
        _wire("B", (110, 330), (110, 300), (420, 300), (420, 440)),
        _wire("Y", (480, 440), (630, 450)),
        _wire("LED_A", (670, 450), (780, 450)),
        _wire("GND", (170, 500), (170, 250), (820, 250)),
        _wire("GND", (170, 330), (170, 250)),
        _wire("GND", (450, 420), (450, 250)),
        _wire("GND", (820, 450), (820, 250)),
        _wire("VCC", (450, 480), (450, 530)),
    ]
    powers = [_flag("VCC", 450, 530, "up"), _flag("GND", 170, 250, "down")]
    analysis = {"type": "digital_and", "gate": "74LVC1G08", "logic": "Y = A AND B",
                "inputs": ["A", "B"], "load": "LED + 330Ω"}
    spec = _spec("DIGITAL_AND_GATE", "Digital AND gate with LED", parts, powers, wires,
                 notes=["74LVC1G08 single AND gate", "A/B are active-high inputs", "Output Y → 330Ω → LED → GND"],
                 board=(1700.0, 1200.0))
    return spec, analysis


# ---------------------------------------------------------------------------------------------------------------
# mixed-signal: LM393 comparator
# ---------------------------------------------------------------------------------------------------------------
def _comparator(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "IN 2P", "HDR-2P_2.54mm", "hdr2", {"1": "IN", "2": "GND"}, 140, 600, 260, 950),
        Part("R1", "10k", "R0603", "res", {"1": "VCC", "2": "VREF"}, 330, 660, 550, 1050),
        Part("R2", "10k", "R0603", "res", {"1": "VREF", "2": "GND"}, 330, 480, 550, 650),
        Part("U1", "LM393", "SOIC-8", "ic8",
             {"1": "OUT", "2": "VREF", "3": "IN", "4": "GND", "5": "GND", "6": "GND",
              "7": "OUT2", "8": "VCC"}, 600, 600, 900, 800),
        Part("R3", "10k", "R0603", "res", {"1": "VCC", "2": "OUT"}, 800, 700, 1150, 950),
        Part("R4", "330Ω", "R0603", "res", {"1": "VCC", "2": "LED_A"}, 800, 500, 1150, 650),
        Part("R5", "10k", "R0603", "res", {"1": "VCC", "2": "OUT2"}, 800, 400, 1150, 450),
        Part("D1", "RED", "LED0603", "led", {"1": "LED_A", "2": "OUT"}, 980, 500, 1400, 650),
    ]
    wires = [
        _wire("IN", (110, 600), (110, 590), (570, 590)),
        _wire("VREF", (350, 660), (370, 660), (370, 450), (310, 450), (310, 480)),
        _wire("VREF", (350, 660), (350, 610), (570, 610)),
        _wire("OUT", (570, 630), (570, 660), (820, 660), (820, 700)),
        _wire("OUT", (1000, 500), (1000, 660), (820, 660)),
        _wire("OUT2", (630, 610), (650, 610), (650, 430), (820, 430), (820, 400)),
        _wire("LED_A", (820, 500), (960, 500)),
        _wire("GND", (170, 600), (170, 300), (630, 300)),
        _wire("GND", (350, 480), (350, 300)),
        _wire("GND", (570, 570), (570, 300)),
        _wire("GND", (630, 570), (630, 300)),
        _wire("GND", (630, 590), (630, 300)),
        _wire("VCC", (310, 660), (310, 760), (780, 760)),
        _wire("VCC", (630, 630), (630, 760)),
        _wire("VCC", (780, 700), (780, 760)),
        _wire("VCC", (780, 500), (780, 760)),
        _wire("VCC", (780, 400), (780, 760)),
    ]
    powers = [_flag("GND", 170, 300, "down"), _flag("VCC", 310, 760, "up")]
    analysis = {"type": "comparator", "device": "LM393", "threshold_v": 2.5,
                "vref": "VCC/2 (10k/10k)", "output": "open collector with 10k pull-up",
                "indicator": "LED from VCC through 330Ω to OUT (lights when OUT is low)"}
    spec = _spec("MIXED_COMPARATOR", "LM393 comparator with LED", parts, powers, wires,
                 notes=["LM393 open-collector comparator", "VREF = VCC/2 by 10k/10k",
                        "Second comparator: unused inputs grounded, output pulled up",
                        "LED lights when IN < VREF"], board=(1900.0, 1250.0))
    return spec, analysis


ENGINES: dict[str, Engine] = {
    "analog.led": Engine("analog.led", "analog", {"zh": "LED 指示灯", "en": "LED indicator"},
                         {"zh": "限流电阻 + LED，支持串联/并联/多颗。", "en": "Series resistor + LED; series/parallel arrays."},
                         ("led", "灯", "发光", "indicator", "照明"), None),
    "analog.rc_lowpass": Engine("analog.rc_lowpass", "analog", {"zh": "RC 低通滤波", "en": "RC low-pass"},
                                {"zh": "一阶 RC 低通，1 kΩ / 100 nF。", "en": "Single-pole RC low-pass, 1 kΩ / 100 nF."},
                                ("rc", "lowpass", "low-pass", "低通", "滤波", "filter"), _rc_lowpass),
    "analog.ldo": Engine("analog.ldo", "analog", {"zh": "LDO 稳压", "en": "LDO regulator"},
                         {"zh": "5 V → 3.3 V AMS1117，输入/输出电容。", "en": "5 V → 3.3 V AMS1117 with input/output capacitors."},
                         ("ldo", "regulator", "稳压", "ams1117", "3.3v", "3v3"), _ldo),
    "digital.and": Engine("digital.and", "digital", {"zh": "数字与门", "en": "Digital AND gate"},
                          {"zh": "74LVC1G08 与门 + LED 指示。", "en": "74LVC1G08 AND gate with LED indicator."},
                          ("and gate", "and-gate", "逻辑", "与门", "74lvc", "digital logic"), _and_gate),
    "mixed.comparator": Engine("mixed.comparator", "mixed", {"zh": "混合信号比较器", "en": "Mixed-signal comparator"},
                               {"zh": "LM393 比较器 + 分压基准 + LED。", "en": "LM393 comparator with divider reference and LED."},
                               ("comparator", "比较器", "lm393", "threshold", "阈值"), _comparator),
}


def list_engines() -> list[dict[str, Any]]:
    return [{"id": engine.id, "category": engine.category, "title": engine.title,
             "description": engine.description, "keywords": list(engine.keywords), "status": engine.status}
            for engine in ENGINES.values()]


def _score(text: str, engine: Engine) -> int:
    lower = text.lower()
    return sum(1 for word in engine.keywords if word.lower() in lower)


def select_engine(text: str, engine: str | None = None, llm: Any = None) -> tuple[str, dict[str, Any]]:
    if engine:
        if engine not in ENGINES:
            raise ValueError(f"unknown engine {engine!r}; choose from {', '.join(ENGINES)}")
        return engine, {"method": "explicit", "engine": engine}
    if llm is not None:
        selected, info = _select_with_llm(text, llm)
        if selected:
            return selected, info
    scored = sorted((( _score(text, item), item.id) for item in ENGINES.values()), reverse=True)
    best_score, best = scored[0]
    if best_score <= 0:
        best = "analog.led"
    return best, {"method": "keywords", "engine": best, "scores": {key: value for value, key in scored[:5]}}


ENGINE_SCHEMA = {
    "type": "object",
    "properties": {"engine": {"type": "string", "enum": sorted(ENGINES)},
                   "reason": {"type": "string"}},
    "required": ["engine"],
    "additionalProperties": False,
}


def _select_with_llm(text: str, llm: Any) -> tuple[str | None, dict[str, Any]]:
    from ..llm.prompts import build_system_prompt

    try:
        result = llm.complete_json(
            "plan_generation",
            system=build_system_prompt(
                "Choose the best deterministic circuit engine for the request. "
                "Return only the engine id. Do not invent a new engine.", ENGINE_SCHEMA, "zh"),
            user=text, schema=ENGINE_SCHEMA, total_budget_seconds=20.0)
    except Exception as exc:  # noqa: BLE001 - model failures never block generation
        return None, {"method": "llm_error", "error": str(exc)[:200]}
    if result.status != "ok" or not result.data:
        return None, {"method": "llm_unavailable", "attempts": [a.to_dict() for a in result.attempts]}
    selected = str(result.data.get("engine") or "")
    if selected not in ENGINES:
        return None, {"method": "llm_invalid", "selected": selected}
    return selected, {"method": "llm", "engine": selected, "provider": result.provider,
                      "reason": result.data.get("reason")}


def generate_from_request(text: str, workspace: str | Path = ".", *, engine: str | None = None,
                          out: str | Path = "projects", overwrite: bool = False,
                          llm: Any = None, open_after: bool = False) -> dict[str, Any]:
    workspace_path = Path(workspace).expanduser().resolve()
    engine_id, selection = select_engine(text, engine, llm)
    if engine_id == "analog.led":
        spec = parse_spec(text)
        target = Path(out).expanduser()
        if not target.is_absolute():
            target = workspace_path / target
        result = generate_led(spec, target, overwrite=overwrite, open_after=open_after)
        result["engine"] = engine_id
        result["selection"] = selection
        return result
    builder = ENGINES[engine_id].builder
    if builder is None:
        raise ValueError(f"engine {engine_id} is not implemented")
    circuit, analysis = builder(text)
    target = Path(out).expanduser()
    if not target.is_absolute():
        target = workspace_path / target
    project = write_project(circuit, target, overwrite=overwrite)
    return {"ok": True, "schema": "hw-audit.engine/v1", "engine": engine_id, "selection": selection,
            "analysis": analysis, "project": project, "title": circuit.title,
            "spec": {"engine": engine_id, "title": circuit.title,
                     "parts": [part.designator for part in circuit.parts],
                     "board": {"width": circuit.board_width, "height": circuit.board_height}}}


__all__ = ["ENGINES", "Engine", "generate_from_request", "list_engines", "select_engine"]
