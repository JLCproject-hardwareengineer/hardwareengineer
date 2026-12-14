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


# ---------------------------------------------------------------------------------------------------------------
# analog: non-inverting op-amp amplifier (LM358)
# ---------------------------------------------------------------------------------------------------------------
def _opamp_noninv(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "IN 2P", "HDR-2P_2.54mm", "hdr2", {"1": "IN", "2": "GND"}, 140, 600, 260, 600),
        Part("R1", "10k", "R0603", "res", {"1": "IN", "2": "INP"}, 350, 590, 520, 590),
        Part("U1", "LM358", "SOIC-8", "ic8",
             {"1": "OUT", "2": "FB", "3": "INP", "4": "GND", "5": "GND", "6": "GND",
              "7": "", "8": "VCC"}, 600, 600, 900, 600),
        Part("R2", "100k", "R0603", "res", {"1": "OUT", "2": "FB"}, 800, 700, 1050, 700),
        Part("R3", "10k", "R0603", "res", {"1": "FB", "2": "GND"}, 700, 500, 1050, 500),
        Part("R4", "330Ω", "R0603", "res", {"1": "OUT", "2": "LED_A"}, 900, 500, 1150, 500),
        Part("D1", "RED", "LED0603", "led", {"1": "LED_A", "2": "GND"}, 1000, 500, 1250, 500),
        Part("C1", "100nF", "C0603", "cap", {"1": "VCC", "2": "GND"}, 400, 750, 520, 850),
        Part("J2", "OUT 2P", "HDR-2P_2.54mm", "hdr2", {"1": "OUT", "2": "GND"}, 1200, 600, 1320, 600),
    ]
    wires = []
    powers = [
        _flag("IN", 110, 600, "up"), _flag("GND", 170, 600, "down"),
        _flag("IN", 330, 590, "up"), _flag("INP", 370, 590, "up"),
        _flag("OUT", 570, 630, "up"), _flag("FB", 570, 610, "up"),
        _flag("INP", 570, 590, "up"), _flag("GND", 570, 570, "down"),
        _flag("GND", 630, 570, "down"), _flag("GND", 630, 590, "down"),
        _flag("VCC", 630, 630, "up"),
        _flag("OUT", 780, 700, "up"), _flag("FB", 820, 700, "up"),
        _flag("FB", 680, 500, "up"), _flag("GND", 720, 500, "down"),
        _flag("OUT", 880, 500, "up"), _flag("LED_A", 920, 500, "up"),
        _flag("LED_A", 980, 500, "up"), _flag("GND", 1020, 500, "down"),
        _flag("VCC", 380, 750, "up"), _flag("GND", 420, 750, "down"),
        _flag("OUT", 1170, 600, "up"), _flag("GND", 1230, 600, "down"),
    ]
    analysis = {"type": "non_inverting_opamp", "device": "LM358", "gain": 11,
                "formula": "G = 1 + R2/R3", "r_in": "10k", "r_feedback": "100k",
                "supply": "single supply; verify input common-mode and output swing"}
    spec = _spec("ANALOG_OPAMP_NONINV", "Non-inverting amplifier (LM358, G=11)", parts, powers, wires,
                 notes=["LM358 dual op-amp, channel A", "G = 1 + 100k/10k = 11",
                        "Single-supply: bias the input or use a split supply", "Unused channel inputs grounded"],
                 board=(1800.0, 1100.0))
    return spec, analysis


# ---------------------------------------------------------------------------------------------------------------
# analog: NE555 astable oscillator
# ---------------------------------------------------------------------------------------------------------------
def _ne555_astable(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "VCC 2P", "HDR-2P_2.54mm", "hdr2", {"1": "VCC", "2": "GND"}, 140, 700, 260, 700),
        Part("U1", "NE555", "SOIC-8", "ic8",
             {"1": "GND", "2": "THR", "3": "OUT", "4": "VCC", "5": "CTRL", "6": "THR",
              "7": "DIS", "8": "VCC"}, 600, 600, 900, 600),
        Part("R1", "10k", "R0603", "res", {"1": "VCC", "2": "DIS"}, 800, 720, 1050, 720),
        Part("R2", "100k", "R0603", "res", {"1": "DIS", "2": "THR"}, 800, 620, 1050, 620),
        Part("C1", "10uF", "C0603", "cap", {"1": "THR", "2": "GND"}, 900, 450, 1050, 450),
        Part("C2", "10nF", "C0603", "cap", {"1": "CTRL", "2": "GND"}, 800, 450, 1050, 450),
        Part("R3", "330Ω", "R0603", "res", {"1": "OUT", "2": "LED_A"}, 400, 350, 650, 350),
        Part("D1", "RED", "LED0603", "led", {"1": "LED_A", "2": "GND"}, 500, 350, 750, 350),
    ]
    wires = []
    powers = [
        _flag("VCC", 110, 700, "up"), _flag("GND", 170, 700, "down"),
        _flag("GND", 570, 630, "down"), _flag("THR", 570, 610, "up"),
        _flag("OUT", 570, 590, "up"), _flag("VCC", 570, 570, "up"),
        _flag("CTRL", 630, 570, "up"), _flag("THR", 630, 590, "up"),
        _flag("DIS", 630, 610, "up"), _flag("VCC", 630, 630, "up"),
        _flag("VCC", 780, 720, "up"), _flag("DIS", 820, 720, "up"),
        _flag("DIS", 780, 620, "up"), _flag("THR", 820, 620, "up"),
        _flag("THR", 880, 450, "up"), _flag("GND", 920, 450, "down"),
        _flag("CTRL", 780, 450, "up"), _flag("GND", 820, 450, "down"),
        _flag("OUT", 380, 350, "up"), _flag("LED_A", 420, 350, "up"),
        _flag("LED_A", 480, 350, "up"), _flag("GND", 520, 350, "down"),
    ]
    analysis = {"type": "ne555_astable", "device": "NE555", "r1_ohm": 10000, "r2_ohm": 100000,
                "c_f": 10e-6, "frequency_hz": 1.44 / ((10000 + 2 * 100000) * 10e-6),
                "duty": ">50% (R1+R2 charge, R2 discharge)"}
    spec = _spec("ANALOG_NE555_ASTABLE", "NE555 astable oscillator", parts, powers, wires,
                 notes=["NE555 astable, R1=10k, R2=100k, C1=10uF", "f ≈ 0.68 Hz with these values",
                        "C2 10nF on CTRL", "OUT → 330Ω → LED → GND"], board=(1600.0, 1100.0))
    return spec, analysis


# ---------------------------------------------------------------------------------------------------------------
# digital: 74HC595 shift register with four LEDs
# ---------------------------------------------------------------------------------------------------------------
def _shift_register(text: str) -> tuple[CircuitSpec, dict[str, Any]]:
    parts = [
        Part("J1", "SER 2P", "HDR-2P_2.54mm", "hdr2", {"1": "SER", "2": "GND"}, 140, 800, 260, 800),
        Part("J2", "SRCLK 2P", "HDR-2P_2.54mm", "hdr2", {"1": "SRCLK", "2": "GND"}, 140, 650, 260, 650),
        Part("J3", "RCLK 2P", "HDR-2P_2.54mm", "hdr2", {"1": "RCLK", "2": "GND"}, 140, 500, 260, 500),
        Part("U1", "74HC595", "DIP-16", "ic16",
             {"1": "QB", "2": "QC", "3": "QD", "4": "", "5": "", "6": "", "7": "",
              "8": "GND", "9": "", "10": "VCC", "11": "SRCLK", "12": "RCLK",
              "13": "GND", "14": "SER", "15": "QA", "16": "VCC"}, 700, 700, 700, 700),
        Part("R1", "330Ω", "R0603", "res", {"1": "QA", "2": "LED_A"}, 950, 800, 1150, 800),
        Part("R2", "330Ω", "R0603", "res", {"1": "QB", "2": "LED_B"}, 950, 700, 1150, 700),
        Part("R3", "330Ω", "R0603", "res", {"1": "QC", "2": "LED_C"}, 950, 600, 1150, 600),
        Part("R4", "330Ω", "R0603", "res", {"1": "QD", "2": "LED_D"}, 950, 500, 1150, 500),
        Part("D1", "RED", "LED0603", "led", {"1": "LED_A", "2": "GND"}, 1050, 800, 1300, 800),
        Part("D2", "GREEN", "LED0603", "led", {"1": "LED_B", "2": "GND"}, 1050, 700, 1300, 700),
        Part("D3", "BLUE", "LED0603", "led", {"1": "LED_C", "2": "GND"}, 1050, 600, 1300, 600),
        Part("D4", "YELLOW", "LED0603", "led", {"1": "LED_D", "2": "GND"}, 1050, 500, 1300, 500),
    ]
    powers = [
        _flag("SER", 110, 800, "up"), _flag("GND", 170, 800, "down"),
        _flag("SRCLK", 110, 650, "up"), _flag("GND", 170, 650, "down"),
        _flag("RCLK", 110, 500, "up"), _flag("GND", 170, 500, "down"),
        _flag("QB", 670, 770, "up"), _flag("QC", 670, 750, "up"),
        _flag("QD", 670, 730, "up"), _flag("GND", 670, 630, "down"),
        _flag("VCC", 730, 770, "up"), _flag("QA", 730, 750, "up"),
        _flag("SER", 730, 730, "up"), _flag("GND", 730, 710, "down"),
        _flag("RCLK", 730, 690, "up"), _flag("SRCLK", 730, 670, "up"),
        _flag("VCC", 730, 650, "up"),
        _flag("QA", 930, 800, "up"), _flag("LED_A", 970, 800, "up"),
        _flag("QB", 930, 700, "up"), _flag("LED_B", 970, 700, "up"),
        _flag("QC", 930, 600, "up"), _flag("LED_C", 970, 600, "up"),
        _flag("QD", 930, 500, "up"), _flag("LED_D", 970, 500, "up"),
        _flag("LED_A", 1030, 800, "up"), _flag("GND", 1070, 800, "down"),
        _flag("LED_B", 1030, 700, "up"), _flag("GND", 1070, 700, "down"),
        _flag("LED_C", 1030, 600, "up"), _flag("GND", 1070, 600, "down"),
        _flag("LED_D", 1030, 500, "up"), _flag("GND", 1070, 500, "down"),
    ]
    analysis = {"type": "shift_register", "device": "74HC595", "bits": 8, "driven": 4,
                "interface": "SER / SRCLK / RCLK", "outputs": ["QA", "QB", "QC", "QD"],
                "note": "Unused QE-QH and QH' left unconnected; OE tied low, SRCLR tied high."}
    spec = _spec("DIGITAL_SHIFT_REGISTER", "74HC595 shift register with 4 LEDs", parts, powers, [],
                 notes=["74HC595 8-bit serial-in/parallel-out", "QA-QD drive 330Ω + LEDs",
                        "SER/SRCLK/RCLK are 3.3-5 V logic inputs", "OE low, SRCLR high"],
                 board=(1900.0, 1150.0))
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
    "analog.opamp_noninv": Engine(
        "analog.opamp_noninv", "analog", {"zh": "运放同相放大", "en": "Non-inverting op-amp"},
        {"zh": "LM358 同相放大，G=11，反馈/去耦/指示。", "en": "LM358 non-inverting amplifier, G=11, feedback, decoupling and LED."},
        ("opamp", "op-amp", "运放", "amplifier", "放大", "lm358", "non-inverting"), _opamp_noninv,
        status="experimental"),
    "analog.ne555_astable": Engine(
        "analog.ne555_astable", "analog", {"zh": "555 无稳态振荡", "en": "NE555 astable oscillator"},
        {"zh": "NE555 无稳态多谐振荡器 + LED。", "en": "NE555 astable multivibrator with LED."},
        ("555", "ne555", "astable", "oscillator", "振荡", "方波"), _ne555_astable,
        status="experimental"),
    "digital.and": Engine("digital.and", "digital", {"zh": "数字与门", "en": "Digital AND gate"},
                          {"zh": "74LVC1G08 与门 + LED 指示。", "en": "74LVC1G08 AND gate with LED indicator."},
                          ("and gate", "and-gate", "逻辑", "与门", "74lvc", "digital logic"), _and_gate),
    "digital.shift_register": Engine(
        "digital.shift_register", "digital", {"zh": "74HC595 移位寄存器", "en": "74HC595 shift register"},
        {"zh": "8 位串入并出移位寄存器，4 路 LED 输出，SER/SRCLK/RCLK 接口。",
         "en": "8-bit serial-in/parallel-out shift register driving four LEDs via SER/SRCLK/RCLK."},
        ("595", "74hc595", "shift register", "移位寄存器", "串转并", "led driver", "spi output"),
        _shift_register, status="experimental"),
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
        raise ValueError("could not select a circuit engine from the request; specify --engine or clarify the topology")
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
