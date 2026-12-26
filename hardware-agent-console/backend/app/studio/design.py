"""Circuit design generation: netlist + BOM + placement for the PCB Studio.

Everything here is deterministic and uses the real JLC / EasyEDA library parts
copied into the local mirror (with clearly-labelled synthetic fallbacks).
"""

from __future__ import annotations

import copy
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import jlc_library
from .extra_roles import (
    EXTRA_PREFIX_BY_ROLE,
    EXTRA_ROLE_DISPLAY,
    EXTRA_ROLE_VALUES,
    build_pin_labels,
    extra_role_part,
)
from .footprints import (
    ROLE_PIN_FALLBACKS,
    role_fallback_footprint,
    rotate_xy,
    round_mm,
    synth_mounting_hole,
    synth_testpad,
)
from .layers import build_stackup, layer_count
from .prompt_parser import MCU_INFO

ROLE_PARTS_PATH = Path(__file__).resolve().parent / "role_parts.json"

POWER_NETS = ("GND", "+5V", "+3V3")
SIGNAL_PALETTE = [
    "#c8432f", "#d97706", "#0e6b50", "#2563a8", "#7c3a9e", "#b0336b", "#0f766e",
    "#a8551a", "#365f8a", "#5b6b1f", "#8a2f4d", "#3f6f8f", "#6b4bb8", "#a16207",
    "#0d7a6f", "#b23c3c", "#3d6b35", "#8c5a2b", "#4c5fa8", "#9a3f7a",
]

# Verified pin maps for supported MCUs (pad numbers in the official LQFP/TQFP footprint).
MCU_PINOUT: dict[str, dict[str, Any]] = {
    "mcu_stm32": {
        "power_pins": ["1", "9", "24", "36", "48"],
        "ground_pins": ["8", "23", "35", "47"],
        "nrst": "7",
        "boot0": "44",
        "xtal_in": "5",
        "xtal_out": "6",
        "usb_dm": "32",
        "usb_dp": "33",
        "swdio": "34",
        "swclk": "37",
        "i2c_scl": "42",
        "i2c_sda": "43",
        "spi_sck": "15",
        "spi_miso": "16",
        "spi_mosi": "17",
        "spi_cs": "14",
        "uart_tx": "30",
        "uart_rx": "31",
        "uart2_tx": "12",
        "uart2_rx": "13",
        "can_tx": "46",
        "can_rx": "45",
        "gpio": [
            ("PA0", "10"), ("PA1", "11"), ("PB0", "18"), ("PB1", "19"), ("PB2", "20"),
            ("PB10", "21"), ("PB11", "22"), ("PB12", "25"), ("PB13", "26"), ("PB14", "27"),
            ("PB15", "28"), ("PA8", "29"), ("PA15", "38"), ("PB3", "39"), ("PB4", "40"),
            ("PB5", "41"), ("PB8", "45"), ("PB9", "46"), ("PC13", "2"),
        ],
        "reset_net": "RESET_NRST",
        "crystal_role": "crystal_8m",
        "crystal_value": "8 MHz",
    },
    "mcu_atmega": {
        "power_pins": ["4", "6", "18"],
        "ground_pins": ["3", "5", "21"],
        "nrst": "29",
        "boot0": None,
        "xtal_in": "7",
        "xtal_out": "8",
        "usb_dm": None,
        "usb_dp": None,
        "swdio": None,
        "swclk": None,
        "i2c_scl": "28",
        "i2c_sda": "27",
        "spi_sck": "17",
        "spi_miso": "16",
        "spi_mosi": "15",
        "spi_cs": "14",
        "uart_tx": "31",
        "uart_rx": "30",
        "uart2_tx": None,
        "uart2_rx": None,
        "can_tx": None,
        "can_rx": None,
        "gpio": [
            ("PD2", "32"), ("PD3", "1"), ("PD4", "2"), ("PD5", "9"), ("PD6", "10"),
            ("PD7", "11"), ("PB0", "12"), ("PB1", "13"), ("PC0", "23"), ("PC1", "24"),
            ("PC2", "25"), ("PC3", "26"),
        ],
        "reset_net": "RESET",
        "crystal_role": "crystal_16m",
        "crystal_value": "16 MHz",
    },
    # ESP32-C3-MINI-1-N4 (C2838502) pad numbers follow the official EasyEDA symbol:
    # 3=3V3, 8=EN, 12=IO0 (boot strap, active-low download), 26=IO18/USB_D-,
    # 27=IO19/USB_D+, 30=RXD0, 31=TXD0; pins 1/2/11/14/36..53 are GND.
    "mcu_esp32c3": {
        "power_pins": ["3"],
        "ground_pins": ["1", "2", "11", "14", "36", "37", "38", "39", "40", "41", "42",
                        "43", "44", "45", "46", "47", "48", "49", "50", "51", "52", "53"],
        "nrst": "8",
        "boot0": "12",
        "boot0_active_low": True,
        "xtal_in": None,
        "xtal_out": None,
        "usb_dm": "26",
        "usb_dp": "27",
        "swdio": None,
        "swclk": None,
        "i2c_scl": "23",
        "i2c_sda": "22",
        "spi_sck": "20",
        "spi_miso": "5",
        "spi_mosi": "21",
        "spi_cs": "16",
        "uart_tx": "31",
        "uart_rx": "30",
        "uart2_tx": None,
        "uart2_rx": None,
        "can_tx": None,
        "can_rx": None,
        "gpio": [
            ("IO0", "12"), ("IO1", "13"), ("IO3", "6"), ("IO4", "18"), ("IO5", "19"),
        ],
        "reset_net": "RESET_EN",
        "crystal_role": None,
        "crystal_value": None,
    },
    # RP2040 QFN-56 (official LCSC C2040 footprint, pad numbers cross-checked with
    # RP2040 datasheet section 2.2 / EasyEDA official symbol C2040):
    # IOVDD 1/10/22/33/42/49, USB_VDD 48, ADC_AVDD 43, VREG_IN 44 -> +3V3;
    # VREG_VOUT 45 -> CORE_DVDD -> DVDD 23/50; GND EP 57; TESTEN 19 -> GND.
    "mcu_rp2040": {
        "power_pins": ["1", "10", "22", "33", "42", "49", "43", "44", "48"],
        "ground_pins": ["57"],
        "nrst": "26",
        "boot0": None,
        "xtal_in": "20",
        "xtal_out": "21",
        "usb_dm": "46",
        "usb_dp": "47",
        "swdio": "25",
        "swclk": "24",
        "i2c_scl": "5",
        "i2c_sda": "4",
        "spi_sck": "13",
        "spi_miso": "15",
        "spi_mosi": "14",
        "spi_cs": "16",
        "uart_tx": "2",
        "uart_rx": "3",
        "uart2_tx": "6",
        "uart2_rx": "7",
        "can_tx": None,
        "can_rx": None,
        "usb_series_r": True,
        "gpio": [
            ("GPIO6", "8"), ("GPIO7", "9"), ("GPIO8", "11"), ("GPIO9", "12"),
            ("GPIO14", "17"), ("GPIO15", "18"), ("GPIO16", "27"), ("GPIO17", "28"),
            ("GPIO18", "29"), ("GPIO19", "30"), ("GPIO20", "31"), ("GPIO21", "32"),
            ("GPIO22", "34"), ("GPIO23", "35"), ("GPIO24", "36"), ("GPIO25", "37"),
            ("GPIO26", "38"), ("GPIO27", "39"), ("GPIO28", "40"), ("GPIO29", "41"),
        ],
        "reset_net": "RESET_RUN",
        "crystal_role": "crystal_12m",
        "crystal_value": "12 MHz",
    },
}

MCU_PAD_ALIASES: dict[str, dict[str, str]] = {
    # Extra aliases beyond symbol pin names (symbol names like PA0 / GPIO6 / IO4 are
    # harvested dynamically from the MCU part's official symbol pins).
    "mcu_esp32c3": {"TXD0": "31", "RXD0": "30", "EN": "8", "CHIP_PU": "8", "USB_D-": "26", "USB_D+": "27"},
    "mcu_rp2040": {"SWDIO": "25", "SWCLK": "24", "RESET": "26", "RUN": "26"},
}

PREFIX_BY_ROLE = {
    "mcu_stm32": "U", "mcu_atmega": "U", "mcu_esp32c3": "U", "ldo_ams1117": "U", "sensor_aht20": "U", "sensor_bh1750": "U",
    "usb_uart_ch340c": "U", "usb_uart_cp2102": "U",
    "flash_w25q64": "U", "eeprom_at24c02": "U", "usb_c_16p": "J", "header_1x8": "J", "header_2x5": "J",
    "header_1x6": "J", "button_tact": "SW", "crystal_8m": "Y", "crystal_16m": "Y",
    "fet_2n7002": "Q", "buzzer_smd": "LS", "led_rgb_ws2812": "LED", "diode_ss34": "D", "diode_1n4148w": "D",
}

ROLE_VALUES = {
    "mcu_stm32": "STM32F103C8T6", "mcu_atmega": "ATMEGA328P-AU", "mcu_esp32c3": "ESP32-C3-MINI-1-N4",
    "ldo_ams1117": "AMS1117-3.3", "usb_uart_ch340c": "CH340C", "usb_uart_cp2102": "CP2102N-A02-GQFN28R",
    "usb_c_16p": "TYPE-C-31-M-12", "res_10k": "10K", "res_1k": "1K", "res_330r": "330Ω",
    "res_4k7": "4.7K", "res_5k1": "5.1K", "res_100k": "100K", "res_1m": "1M", "res_2k2": "2.2K", "res_0r": "0Ω",
    "cap_100n": "100nF", "cap_1u": "1uF", "cap_10u_0603": "10uF", "cap_22p": "22pF", "cap_10u_0805": "10uF",
    "cap_4u7": "4.7uF", "led_red": "红色 LED", "led_green": "绿色 LED", "led_blue": "蓝色 LED",
    "led_rgb_ws2812": "WS2812B", "button_tact": "轻触按键 5.1×5.1", "crystal_8m": "8 MHz 3225",
    "crystal_16m": "16 MHz 3225", "header_1x8": "1×8P 2.54mm 排针", "header_2x5": "2×5P 2.54mm 排针",
    "header_1x6": "1×6P 2.54mm 排针", "diode_ss34": "SS34", "diode_1n4148w": "1N4148W", "fet_2n7002": "2N7002",
    "sensor_aht20": "AHT20", "sensor_bh1750": "BH1750FVI-TR", "flash_w25q64": "W25Q64JVSSIQ",
    "eeprom_at24c02": "AT24C02C-SSHM-T", "buzzer_smd": "MLT-8530 蜂鸣器",
}
PREFIX_BY_ROLE.update(EXTRA_PREFIX_BY_ROLE)
PREFIX_BY_ROLE["mcu_rp2040"] = "U"
ROLE_VALUES.update(EXTRA_ROLE_VALUES)
ROLE_VALUES["mcu_rp2040"] = "RP2040"

ROLE_DISPLAY = {
    "mcu_stm32": "MCU 主控", "mcu_atmega": "MCU 主控", "mcu_esp32c3": "Wi-Fi/BLE 主控",
    "ldo_ams1117": "3.3V LDO 稳压", "usb_uart_ch340c": "USB 转串口", "usb_uart_cp2102": "USB 转串口",
    "usb_c_16p": "USB Type-C 16P", "header_1x8": "GPIO 引出排针", "header_2x5": "SWD 调试排针",
    "header_1x6": "扩展排针", "button_tact": "轻触按键", "crystal_8m": "无源晶振", "crystal_16m": "无源晶振",
    "fet_2n7002": "N-MOSFET", "buzzer_smd": "蜂鸣器", "led_rgb_ws2812": "可寻址 RGB 灯珠",
    "diode_ss34": "肖特基二极管", "diode_1n4148w": "开关二极管", "sensor_aht20": "I2C 温湿度传感器",
    "sensor_bh1750": "I2C 光照传感器", "flash_w25q64": "SPI NOR Flash", "eeprom_at24c02": "I2C EEPROM",
}
ROLE_DISPLAY.update(EXTRA_ROLE_DISPLAY)
ROLE_DISPLAY["mcu_rp2040"] = "MCU 主控"


def _load_role_parts() -> dict[str, str]:
    if ROLE_PARTS_PATH.is_file():
        try:
            return json.loads(ROLE_PARTS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


_ROLE_PARTS: dict[str, str] | None = None
_SEED_FALLBACK: dict[str, dict[str, Any]] | None = None


def _role_part(role: str) -> dict[str, Any] | None:
    global _ROLE_PARTS, _SEED_FALLBACK
    if role == "mcu_rp2040":
        try:
            rp = jlc_library.get_part("C2040")
            if rp and rp.get("footprint"):
                return rp
        except Exception:  # noqa: BLE001
            pass
    extra = extra_role_part(role)
    if extra is not None:
        return extra
    if _ROLE_PARTS is None:
        _ROLE_PARTS = _load_role_parts()
    code = _ROLE_PARTS.get(role)
    if code:
        try:
            part = jlc_library.get_part(code)
        except Exception:  # noqa: BLE001
            part = None
        if part:
            return part
        # Fallback to bundled seed file when the SQLite mirror has not been initialised.
        if _SEED_FALLBACK is None:
            _SEED_FALLBACK = {}
            if jlc_library.SEED_PATH.is_file():
                for rec in json.loads(jlc_library.SEED_PATH.read_text(encoding="utf-8")):
                    _SEED_FALLBACK[rec["code"]] = rec
        if code in _SEED_FALLBACK:
            return _SEED_FALLBACK[code]
    # Last resort: synthesise a role-specific footprint so the design still works.
    fp = role_fallback_footprint(role)
    if fp is None:
        return None
    return {
        "code": f"GEN-{role}",
        "mpn": ROLE_VALUES.get(role, role),
        "brand": "本地合成",
        "category": "",
        "package": fp["name"],
        "description": ROLE_VALUES.get(role, role),
        "stock": 0,
        "jlc_class": "synthesized",
        "price": 0.0,
        "footprint": fp,
        "footprint_source": "synthesized",
        "symbol": {"svg": "", "pins": []},
        "footprint_svg": "",
        "model_3d": fp.get("model_3d") or {"uuid": None, "name": fp["name"]},
        "source": "synthesized",
        "source_label": "本地合成封装（未找到嘉立创库元件）",
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }


def _normalize_pin_name(name: str) -> str:
    return name.strip().upper().replace(" ", "")


def compute_courtyard(comp: dict[str, Any]) -> dict[str, float]:
    """Compute local courtyard rectangle from current footprint pads + body."""
    fp = comp["footprint"]
    pads = fp.get("pads") or []
    body = fp.get("body") or {}
    xs0 = [float(p["x"]) - float(p["w"]) / 2 for p in pads] or [0.0]
    xs1 = [float(p["x"]) + float(p["w"]) / 2 for p in pads] or [0.0]
    ys0 = [float(p["y"]) - float(p["h"]) / 2 for p in pads] or [0.0]
    ys1 = [float(p["y"]) + float(p["h"]) / 2 for p in pads] or [0.0]
    x0, x1, y0, y1 = min(xs0) - 0.7, max(xs1) + 0.7, min(ys0) - 0.7, max(ys1) + 0.7
    if body and body.get("type") != "hole":
        bx, by = float(body.get("cx") or 0.0), float(body.get("cy") or 0.0)
        bw, bd = float(body.get("w") or 0.0) / 2 + 0.35, float(body.get("d") or 0.0) / 2 + 0.35
        x0, x1 = min(x0, bx - bw), max(x1, bx + bw)
        y0, y1 = min(y0, by - bd), max(y1, by + bd)
    return {"x0": round_mm(x0), "y0": round_mm(y0), "x1": round_mm(x1), "y1": round_mm(y1)}


def _rot_courtyard_rect(comp: dict[str, Any], x: float, y: float, rot: int) -> dict[str, float]:
    cy = comp["courtyard_local"]
    corners = [rotate_xy(cx, cy_, rot) for cx, cy_ in ((cy["x0"], cy["y0"]), (cy["x1"], cy["y0"]), (cy["x1"], cy["y1"]), (cy["x0"], cy["y1"]))]
    xs = [x + c[0] for c in corners]
    ys = [y + c[1] for c in corners]
    return {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)}


def update_world_geometry(comp: dict[str, Any]) -> None:
    """Recompute pads_world / courtyard_world / body_world after footprint or pose edits."""
    rot = int(comp.get("rotation") or 0)
    x, y = float(comp["x"]), float(comp["y"])
    pads_world: list[dict[str, Any]] = []
    for pad in comp["footprint"].get("pads") or []:
        px, py = rotate_xy(float(pad["x"]), float(pad["y"]), rot)
        w, h = float(pad["w"]), float(pad["h"])
        if abs(rot) % 180 == 90:
            w, h = h, w
        pads_world.append({**pad, "num": str(pad["num"]), "x": round_mm(x + px), "y": round_mm(y + py), "w": round_mm(w), "h": round_mm(h)})
    comp["pads_world"] = pads_world
    comp["courtyard_world"] = _rot_courtyard_rect(comp, x, y, rot)
    comp["courtyard_local"] = compute_courtyard(comp)
    cy = comp["courtyard_local"]
    comp["courtyard_world"] = _rot_courtyard_rect(comp, x, y, rot)
    comp["size"] = {"w": round_mm(cy["x1"] - cy["x0"]), "h": round_mm(cy["y1"] - cy["y0"])}
    body = comp["footprint"].get("body") or {}
    bcx, bcy = rotate_xy(float(body.get("cx") or 0.0), float(body.get("cy") or 0.0), rot)
    bw, bd = float(body.get("w") or 0.0), float(body.get("d") or 0.0)
    if abs(rot) % 180 == 90:
        bw, bd = bd, bw
    comp["body_world"] = {
        "type": body.get("type", "block"),
        "x": round_mm(x + bcx), "y": round_mm(y + bcy), "w": round_mm(bw), "d": round_mm(bd),
        "h": round_mm(float(body.get("h") or 0.0)), "color": body.get("color", "#202326"),
    }


def refresh_design_geometry(design: dict[str, Any]) -> None:
    """Rebuild local courtyards and world geometry for every component (shared by router/DRC/3D)."""
    for comp in design.get("components") or []:
        comp["pin_labels"] = build_pin_labels(comp)
        update_world_geometry(comp)
    # Keep netlist pins aligned with existing pads.
    existing = {(c["ref"], str(p["num"])) for c in design.get("components") or [] for p in (c["footprint"].get("pads") or [])}
    nets = design.get("nets") or []
    for net in nets:
        net["pins"] = [p for p in net.get("pins") or [] if (p["ref"], str(p["pad"])) in existing]
        net["pad_count"] = len(net["pins"])
    lookup: dict[tuple[str, str], str] = {}
    for net in nets:
        for p in net["pins"]:
            lookup[(p["ref"], str(p["pad"]))] = net["name"]
    for comp in design.get("components") or []:
        comp["pins"] = [
            {"num": str(p["num"]), "net": lookup.get((comp["ref"], str(p["num"])))}
            for p in (comp["footprint"].get("pads") or [])
        ]


class DesignBuilder:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec
        self.features = spec["features"]
        self.components: list[dict[str, Any]] = []
        self.by_ref: dict[str, dict[str, Any]] = {}
        self.nets: dict[str, dict[str, Any]] = {}
        self.warnings: list[str] = []
        self.counters: dict[str, int] = {}
        self.gpio_cursor = 0
        self.gpio_pool: list[tuple[str, str]] = list(MCU_PINOUT[spec["mcu"]]["gpio"])
        self.mcu: dict[str, Any] | None = None
        self.i2c_used = False
        self.spi_used = False
        self.gpio_used: set[str] = set()
        self._pin_notes: list[str] = []
        self.pin_owner: dict[str, str] = {}          # MCU pad -> net (one net per pad)
        self.pin_assignment: list[dict[str, Any]] = []
        self.pin_conflicts: list[dict[str, str]] = []
        self.user_pin_map: dict[str, str] = {}
        self._mcu_aliases: dict[str, str] = {}
        self._mcu_valid_pads: set[str] = set()

    # -- component + net helpers ------------------------------------------------
    def _next_ref(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f"{prefix}{self.counters[prefix]}"

    def add(self, role: str, *, value: str | None = None, ref: str | None = None, part: dict[str, Any] | None = None) -> dict[str, Any]:
        part = part or _role_part(role)
        if part is None:
            raise ValueError(f"缺少元件：{role}")
        fp = copy.deepcopy(part["footprint"])
        prefix = EXTRA_PREFIX_BY_ROLE.get(role) or PREFIX_BY_ROLE.get(role)
        if not prefix:
            if role.startswith("res_"):
                prefix = "R"
            elif role.startswith("cap_"):
                prefix = "C"
            elif role.startswith("led_"):
                prefix = "LED"
            else:
                prefix = "U"
        ref = ref or self._next_ref(prefix)
        pin_map: dict[str, list[str]] = {}
        for pin in (part.get("symbol") or {}).get("pins") or []:
            if part.get("explicit_pin_map"):
                break
            name = _normalize_pin_name(str(pin.get("name") or ""))
            if not name:
                continue
            pin_map.setdefault(name, []).append(str(pin.get("number")))
            base = name.split("/")[0].split("-")[0]
            if base and base != name:
                pin_map.setdefault(base, []).append(str(pin.get("number")))
        if part.get("explicit_pin_map"):
            pin_map = {k: [str(n) for n in v] for k, v in part["explicit_pin_map"].items()}
        fallback = ROLE_PIN_FALLBACKS.get(role) or {}
        for name, num in fallback.items():
            key = _normalize_pin_name(name)
            if key not in pin_map:
                pin_map[key] = [num] if isinstance(num, str) else list(num)
        comp = {
            "ref": ref,
            "role": role,
            "display_role": ROLE_DISPLAY.get(role, "电阻" if role.startswith("res_") else "电容" if role.startswith("cap_") else "LED" if role.startswith("led_") else role),
            "name": part.get("mpn") or ROLE_VALUES.get(role, role),
            "value": value or ROLE_VALUES.get(role, part.get("mpn") or role),
            "part_code": part.get("code"),
            "mpn": part.get("mpn"),
            "brand": part.get("brand", ""),
            "package": part.get("package", ""),
            "footprint": fp,
            "footprint_name": part.get("footprint_name") or (fp or {}).get("name", ""),
            "footprint_source": part.get("footprint_source", "synthesized"),
            "source_label": part.get("source_label", ""),
            "jlc_class": part.get("jlc_class", ""),
            "price": part.get("price"),
            "stock": part.get("stock", 0),
            "datasheet": part.get("datasheet", ""),
            "lcsc_url": part.get("lcsc_url", ""),
            "symbol_svg": (part.get("symbol") or {}).get("svg", ""),
            "pin_map": pin_map,
            "pin_labels": dict(part.get("pin_labels") or {}),
            "pins": [],
            "x": 0.0,
            "y": 0.0,
            "rotation": 0,
            "side": "top",
            "mechanical": False,
            "bom_excluded": False,
            "attribution": part.get("attribution", jlc_library.JLC_ATTRIBUTION),
        }
        comp["pin_labels"] = build_pin_labels(comp)
        self.components.append(comp)
        self.by_ref[ref] = comp
        return comp

    def _ensure_net(self, name: str, cls: str | None = None) -> dict[str, Any]:
        if name not in self.nets:
            if cls is None:
                cls = "power" if name in POWER_NETS else "signal"
            width = self.spec["power_width_mm"] if cls == "power" else self.spec["signal_width_mm"]
            self.nets[name] = {"name": name, "class": cls, "width": width, "pins": []}
        return self.nets[name]

    def connect(self, net: str, comp: dict[str, Any] | str, pad: str) -> None:
        if isinstance(comp, str):
            comp = self.by_ref[comp]
        pad = str(pad)
        pad_nums = {str(p["num"]) for p in comp["footprint"].get("pads") or []}
        if pad not in pad_nums:
            note = f"{comp['ref']} 封装不含焊盘 {pad}，已忽略网络 {net} 的该连接"
            if note not in self._pin_notes:
                self._pin_notes.append(note)
            return
        self._ensure_net(net)
        pin = {"ref": comp["ref"], "pad": pad}
        if pin not in self.nets[net]["pins"]:
            self.nets[net]["pins"].append(pin)

    def pads_for(self, comp: dict[str, Any], *names: str) -> list[str]:
        out: list[str] = []
        pad_nums = {str(p["num"]) for p in comp["footprint"].get("pads") or []}
        for name in names:
            key = _normalize_pin_name(name)
            for num in comp.get("pin_map", {}).get(key, []):
                if num in pad_nums and num not in out:
                    out.append(num)
        return out

    def connect_named(self, net: str, comp: dict[str, Any], *names: str, fallback: list[str] | None = None) -> None:
        pads = self.pads_for(comp, *names)
        if not pads and fallback:
            pad_nums = {str(p["num"]) for p in comp["footprint"].get("pads") or []}
            pads = [p for p in fallback if p in pad_nums]
        for pad in pads:
            self.connect(net, comp, pad)

    def take_gpio(self) -> tuple[str, str] | None:
        while self.gpio_cursor < len(self.gpio_pool):
            pin = self.gpio_pool[self.gpio_cursor]
            self.gpio_cursor += 1
            if pin[1] in self.gpio_used:
                continue
            self.gpio_used.add(pin[1])
            return pin
        return None

    def _init_mcu_pin_control(self, mcu: dict[str, Any]) -> None:
        """Build pad validity/alias tables and reserve fixed-function pads from GPIO pool."""
        info = MCU_PINOUT[self.spec["mcu"]]
        self._mcu_valid_pads = {str(p["num"]) for p in mcu["footprint"].get("pads") or []}
        part_pins = []
        try:
            part = _role_part(self.spec["mcu"]) or {}
            part_pins = (part.get("symbol") or {}).get("pins") or []
        except Exception:  # noqa: BLE001
            part_pins = []
        for pin in part_pins:
            nm = str(pin.get("name") or "").strip().upper()
            num = str(pin.get("number") or "")
            if nm and num and nm not in ("GND", "VDD", "VSS") and not nm.startswith(("GND", "VSS", "IOVDD", "DVDD", "VREG", "AVDD", "AGND")):
                self._mcu_aliases.setdefault(nm, num)
        for k, v in (MCU_PAD_ALIASES.get(self.spec["mcu"]) or {}).items():
            self._mcu_aliases.setdefault(k.upper(), str(v))
        # Pool name aliases (e.g. PA0 / GPIO6 / IO4) always resolve.
        for nm, pad in self.gpio_pool:
            self._mcu_aliases.setdefault(nm.upper(), str(pad))
        # Reserve dedicated fixed pins so take_gpio never collides with them.
        for key in ("nrst", "boot0", "xtal_in", "xtal_out", "swdio", "swclk", "i2c_scl", "i2c_sda",
                    "spi_sck", "spi_miso", "spi_mosi", "spi_cs", "uart_tx", "uart_rx"):
            if info.get(key):
                self.gpio_used.add(str(info[key]))
        self.gpio_used.update(self._mcu_valid_pads - {str(p) for _, p in self.gpio_pool})
        self.user_pin_map = self._resolve_user_pin_map(self.spec.get("pin_map"))

    def _resolve_user_pin_map(self, raw: Any) -> dict[str, str]:
        out: dict[str, str] = {}
        if not isinstance(raw, dict):
            return out
        for net_key, target in raw.items():
            net = str(net_key or "").strip()
            t = str(target or "").strip().upper()
            if not net or len(net) > 40 or not t:
                continue
            pad = self._mcu_aliases.get(t) or (t if t in self._mcu_valid_pads else None)
            if pad and pad in self._mcu_valid_pads:
                out[net] = pad
                out[net.upper()] = pad
            else:
                self.warnings.append(f"用户指定引脚映射 {net}={target} 未匹配到 MCU 焊盘，已忽略")
        return out

    def _record_assignment(self, net: str, pad: str, pin_name: str, source: str) -> None:
        for a in self.pin_assignment:
            if a["net"] == net and a["pad"] == pad:
                return
        self.pin_assignment.append({"net": net, "ref": self.mcu["ref"] if self.mcu else "U1", "pad": str(pad), "pin_name": pin_name or net, "source": source})

    def _mcu_connect(self, net: str, default_pad: Any = None, pin_name: str = "", *, fallback_pool: bool = True, warn: bool = True) -> str | None:
        """Connect an MCU net to a single pad with user override + one-net-per-pad conflict guard."""
        if self.mcu is None:
            return None
        mcu = self.mcu
        candidates: list[tuple[str, str]] = []
        user_pad = self.user_pin_map.get(net) or self.user_pin_map.get(net.upper())
        if user_pad:
            candidates.append((str(user_pad), "user_spec"))
        if default_pad:
            dp = str(default_pad)
            if all(dp != c[0] for c in candidates):
                candidates.append((dp, "default"))
        chosen: tuple[str, str] | None = None
        for pad, src in candidates:
            if pad not in self._mcu_valid_pads:
                if src == "user_spec" and warn:
                    self.warnings.append(f"网络 {net} 的用户指定 MCU 焊盘 {pad} 不存在")
                continue
            owner = self.pin_owner.get(pad)
            if owner and owner != net:
                rec = {"net": net, "ref": mcu["ref"], "pad": pad, "existing_net": owner, "source": src}
                if not any(c["net"] == net and c["pad"] == pad and c["source"] == src for c in self.pin_conflicts):
                    self.pin_conflicts.append(rec)
                    self.warnings.append(f"MCU {mcu['ref']} 焊盘 {pad} 已分配给网络 {owner}，网络 {net} 未强行并联（已尝试改用其他引脚）")
                continue
            chosen = (pad, src)
            break
        if chosen is not None:
            pad, src = chosen
            self.connect(net, mcu, pad)
            self.pin_owner[pad] = net
            self.gpio_used.add(pad)
            self._record_assignment(net, pad, pin_name or net, src)
            return pad
        if fallback_pool:
            got = self.take_gpio()
            if got is not None:
                pn, pad = got
                self.connect(net, mcu, pad)
                self.pin_owner[pad] = net
                self._record_assignment(net, pad, pin_name or pn or net, "pool")
                return str(pad)
        if warn:
            self.warnings.append(f"网络 {net} 未能分配到可用的 MCU 引脚（引脚不足或冲突）")
        return None

    def _take_signal_pin(self, net: str, *, warn: bool = True, pin_name: str = "") -> str | None:
        if self.mcu is None:
            return None
        user_pad = self.user_pin_map.get(net) or self.user_pin_map.get(net.upper())
        if user_pad and (user_pad not in self.pin_owner or self.pin_owner[user_pad] == net):
            self.connect(net, self.mcu, user_pad)
            self.pin_owner[user_pad] = net
            self.gpio_used.add(user_pad)
            self._record_assignment(net, user_pad, pin_name or net, "user_spec")
            return user_pad
        got = self.take_gpio()
        if got is None:
            if warn:
                self.warnings.append(f"MCU GPIO 不足，网络 {net} 未连接到 MCU")
            return None
        pn, pad = got
        self.connect(net, self.mcu, pad)
        self.pin_owner[str(pad)] = net
        self._record_assignment(net, str(pad), pin_name or net, "pool")
        return str(pad)

    def _audit_mcu_pin_nets(self) -> None:
        """Catch any residual MCU pad tied to two distinct net names."""
        if self.mcu is None:
            return
        ref = self.mcu["ref"]
        pad_nets: dict[str, set[str]] = {}
        for name, net in self.nets.items():
            for pin in net["pins"]:
                if pin["ref"] == ref:
                    pad_nets.setdefault(str(pin["pad"]), set()).add(name)
        for pad, names in sorted(pad_nets.items()):
            if len(names) > 1:
                self.pin_conflicts.append({"ref": ref, "pad": pad, "net": sorted(names)[0], "existing_net": "/".join(sorted(names)), "source": "audit"})
                self.warnings.append(f"引脚审计：MCU {ref} 焊盘 {pad} 同时出现在网络 {', '.join(sorted(names))}，请用引脚映射调整")

    # -- blocks ------------------------------------------------------------------
    def _build_power_and_usb(self) -> None:
        f = self.features
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        mcu = self.add(self.spec["mcu"], value=MCU_INFO[self.spec["mcu"]]["mpn"])
        self.mcu = mcu
        for pad in mcu_info["power_pins"]:
            self.connect("+3V3", mcu, pad)
        for pad in mcu_info["ground_pins"]:
            self.connect("GND", mcu, pad)
        self._init_mcu_pin_control(mcu)
        if self.spec["mcu"] == "mcu_rp2040":
            # Internal 1.1V buck converter: VREG_VOUT (45) feeds DVDD (23, 50) via CORE_DVDD,
            # never tied to +3V3. 1uF decoupling on VREG_VOUT and DVDD nodes.
            for pad in ("45", "23", "50"):
                self.connect("CORE_DVDD", mcu, pad)
            self.connect("GND", mcu, "19")  # TESTEN must be tied to GND
            for net, count in (("CORE_DVDD", 2), ("+3V3", 2)):
                for _ in range(count):
                    c_core = self.add("cap_1u")
                    self.connect(net, c_core, "1")
                    self.connect("GND", c_core, "2")
                    c_core["placed_near"] = mcu["ref"]
            self.warnings.append("RP2040 内置 LDO/开关电源：VREG_VOUT(45) 经 CORE_DVDD 网络供电 DVDD(23/50)，已按 1uF 去耦连接，切勿外接到 3.3V")

        if f["usb_c"]:
            usb = self.add("usb_c_16p")
            # Pin-name based groups (official 立创EDA symbol) with pad-number fallback.
            gnd_named = self.pads_for(usb, "GND", "EH")
            if gnd_named:
                for pad in gnd_named:
                    self.connect("GND", usb, pad)
            else:
                for pad in ["A1B12", "B1A12", "A1", "B1", "A12", "B12", "1", "2", "3", "4", "13", "14", "15", "16"]:
                    self.connect("GND", usb, pad)
            vbus = self.pads_for(usb, "VBUS")
            for pad in vbus or ["A4B9", "B4A9", "A4", "B4", "A9", "B9"]:
                self.connect("+5V", usb, pad)
            for pad in self.pads_for(usb, "CC1") or ["A5"]:
                self.connect("USB_CC1", usb, pad)
            for pad in self.pads_for(usb, "CC2") or ["B5"]:
                self.connect("USB_CC2", usb, pad)
            dp = self.pads_for(usb, "DP1", "DP2")
            for pad in dp or ["A6", "B6"]:
                self.connect("USB_DP", usb, pad)
            dm = self.pads_for(usb, "DN1", "DN2")
            for pad in dm or ["A7", "B7"]:
                self.connect("USB_DM", usb, pad)
            # CC pull-downs 5.1k
            for cc in ("USB_CC1", "USB_CC2"):
                if cc in self.nets:
                    r = self.add("res_5k1")
                    self.connect(cc, r, "1")
                    self.connect("GND", r, "2")
                    r["placed_near"] = usb["ref"]
            # USB data goes either to the MCU native USB or to the USB-UART bridge
            # (never both on the same D+/D- pair).
            if f.get("usb_uart"):
                pass  # bridge is wired in _build_usb_uart()
            elif mcu_info["usb_dp"] and mcu_info["usb_dm"]:
                if mcu_info.get("usb_series_r"):
                    r_dp = self.add("res_27r", value="27Ω USB 串联电阻")
                    r_dm = self.add("res_27r", value="27Ω USB 串联电阻")
                    for r_ser, net_usb, net_mcu in ((r_dp, "USB_DP", "USB_DP_MCU"), (r_dm, "USB_DM", "USB_DM_MCU")):
                        self.connect(net_usb, r_ser, "1")
                        self.connect(net_mcu, r_ser, "2")
                        r_ser["placed_near"] = usb["ref"]
                    self.connect("USB_DP_MCU", mcu, mcu_info["usb_dp"])
                    self.connect("USB_DM_MCU", mcu, mcu_info["usb_dm"])
                else:
                    self.connect("USB_DP", mcu, mcu_info["usb_dp"])
                    self.connect("USB_DM", mcu, mcu_info["usb_dm"])
            elif "USB_DP" in self.nets:
                # Drop dangling connector-only data nets on MCUs without USB.
                self.nets.pop("USB_DP", None)
                self.nets.pop("USB_DM", None)
            # VBUS bulk + decoupling
            c_bulk = self.add("cap_10u_0805")
            self.connect("+5V", c_bulk, "1")
            self.connect("GND", c_bulk, "2")
            c_hf = self.add("cap_100n")
            self.connect("+5V", c_hf, "1")
            self.connect("GND", c_hf, "2")
            c_bulk["placed_near"] = usb["ref"]
            c_hf["placed_near"] = usb["ref"]

        ldo = self.add("ldo_ams1117")
        self.connect_named("GND", ldo, "GND", fallback=["1"])
        self.connect_named("+3V3", ldo, "VOUT", fallback=["2", "4"])
        self.connect_named("+5V", ldo, "VIN", fallback=["3"])
        # LDO capacitors
        for role, net in (("cap_10u_0805", "+5V"), ("cap_100n", "+5V"), ("cap_10u_0805", "+3V3"), ("cap_100n", "+3V3")):
            c = self.add(role)
            self.connect(net, c, "1")
            self.connect("GND", c, "2")
            c["placed_near"] = ldo["ref"]
        # MCU decoupling: one 100nF per VDD pin group + bulk
        for _ in range(min(4, len(mcu_info["power_pins"]))):
            c = self.add("cap_100n")
            self.connect("+3V3", c, "1")
            self.connect("GND", c, "2")
            c["placed_near"] = mcu["ref"]
        bulk = self.add("cap_10u_0805")
        self.connect("+3V3", bulk, "1")
        self.connect("GND", bulk, "2")
        bulk["placed_near"] = mcu["ref"]

    def _build_reset_and_crystal(self) -> None:
        f = self.features
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        mcu = self.mcu
        assert mcu is not None
        reset_net = mcu_info["reset_net"]
        self.connect(reset_net, mcu, mcu_info["nrst"])

        r_pu = self.add("res_10k")
        self.connect("+3V3", r_pu, "1")
        self.connect(reset_net, r_pu, "2")
        c_rst = self.add("cap_100n")
        self.connect(reset_net, c_rst, "1")
        self.connect("GND", c_rst, "2")
        r_pu["placed_near"] = mcu["ref"]
        c_rst["placed_near"] = mcu["ref"]

        if f["buttons"] >= 1:
            sw = self.add("button_tact", value="复位按键 RESET")
            ba, bb = self._button_pads(sw)
            self.connect(reset_net, sw, ba)
            self.connect("GND", sw, bb)

        if mcu_info["boot0"]:
            boot = self.add("res_10k")
            self.connect("BOOT0", mcu, mcu_info["boot0"])
            if mcu_info.get("boot0_active_low"):
                # ESP32-C3 GPIO0 is a strapping pin: pull up for normal SPI boot,
                # pressing the key pulls it low to enter download mode.
                self.connect("+3V3", boot, "1")
                self.connect("BOOT0", boot, "2")
                if f["buttons"] >= 2:
                    sw2 = self.add("button_tact", value="BOOT 下载按键")
                    ba, bb = self._button_pads(sw2)
                    self.connect("BOOT0", sw2, ba)
                    self.connect("GND", sw2, bb)
            else:
                self.connect("BOOT0", boot, "1")
                self.connect("GND", boot, "2")
                if f["buttons"] >= 2:
                    sw2 = self.add("button_tact", value="BOOT 按键")
                    ba, bb = self._button_pads(sw2)
                    self.connect("BOOT0", sw2, ba)
                    self.connect("+3V3", sw2, bb)
        elif f["buttons"] >= 2:
            gpio = self.take_gpio()
            if gpio:
                name, pad = gpio
                sw2 = self.add("button_tact", value="用户按键 KEY1")
                self.connect(f"KEY_{name}", mcu, pad)
                ba, bb = self._button_pads(sw2)
                self.connect(f"KEY_{name}", sw2, ba)
                self.connect("GND", sw2, bb)

        if f["crystal"] and mcu_info.get("crystal_role"):
            y_role = mcu_info["crystal_role"]
            y = self.add(y_role)
            # Standard 4-pad 3225 crystal: 1 = XIN, 2 = GND, 3 = XOUT, 4 = GND (name map if available).
            xin_pads = self.pads_for(y, "XIN", "1") or ["1"]
            xout_pads = self.pads_for(y, "XOUT", "3") or ["3"]
            gnd_pads = [p for p in (self.pads_for(y, "GND1", "GND2", "GND", "2", "4") or ["2", "4"])]
            self.connect("XTAL_IN", y, xin_pads[0])
            self.connect("XTAL_OUT", y, xout_pads[0])
            for pad in gnd_pads:
                if pad not in (xin_pads[0], xout_pads[0]):
                    self.connect("GND", y, pad)
            self.connect("XTAL_IN", mcu, mcu_info["xtal_in"])
            self.connect("XTAL_OUT", mcu, mcu_info["xtal_out"])
            y["placed_near"] = mcu["ref"]
            for net in ("XTAL_IN", "XTAL_OUT"):
                c = self.add("cap_22p")
                self.connect(net, c, "1")
                self.connect("GND", c, "2")
                c["placed_near"] = y["ref"]

    def _button_pads(self, sw: dict[str, Any]) -> tuple[str, str]:
        """Pick two diagonally opposite pads so the switch is never bypassed.

        Works for both the 2-pad and 4-pad tact switch footprints: pin 1 and pin 4
        always belong to different internal contacts.
        """
        pad_nums = [str(p["num"]) for p in sw["footprint"].get("pads") or []]
        if "4" in pad_nums:
            return "1" if "1" in pad_nums else pad_nums[0], "4"
        return pad_nums[0], pad_nums[1] if len(pad_nums) > 1 else pad_nums[0]

    def _led_pads(self, led: dict[str, Any]) -> tuple[str, str]:
        anode = self.pads_for(led, "A", "ANODE")
        cathode = self.pads_for(led, "K", "C", "CATHODE")
        return (anode[0] if anode else "1", cathode[0] if cathode else "2")

    def _build_leds(self) -> None:
        f = self.features
        mcu = self.mcu
        assert mcu is not None
        # Power LED
        r = self.add("res_1k")
        self.connect("+3V3", r, "1")
        self.connect("PWR_LED_A", r, "2")
        led = self.add("led_green", value="电源指示 LED")
        a, k = self._led_pads(led)
        self.connect("PWR_LED_A", led, a)
        self.connect("GND", led, k)
        r["placed_near"] = led["ref"]

        colors = ["led_red", "led_green", "led_blue"]
        for i in range(int(f["leds"])):
            gpio = self.take_gpio()
            if gpio is None:
                self.warnings.append("MCU GPIO 不足，部分 LED 未连接")
                break
            pin_name, pad = gpio
            net_mcu = f"LED{i + 1}"
            self.connect(net_mcu, mcu, pad)
            r = self.add("res_330r", value="330Ω")
            self.connect(net_mcu, r, "1")
            self.connect(f"LED{i + 1}_A", r, "2")
            led = self.add(colors[i % 3], value=f"用户 LED{i + 1}")
            a, k = self._led_pads(led)
            self.connect(f"LED{i + 1}_A", led, a)
            self.connect("GND", led, k)
            r["placed_near"] = led["ref"]

    def _ensure_uart_to_mcu(self) -> None:
        if "UART_MCU" in self.counters:
            return
        self.counters["UART_MCU"] = 1
        info = MCU_PINOUT[self.spec["mcu"]]
        if info.get("uart_tx"):
            self._mcu_connect("UART_TX", info["uart_tx"], pin_name="UART_TX")
        if info.get("uart_rx"):
            self._mcu_connect("UART_RX", info["uart_rx"], pin_name="UART_RX")

    def _build_usb_uart(self) -> None:
        """USB Type-C to UART bridge (CH340C by default, CP2102N optional)."""
        f = self.features
        if not f.get("usb_uart"):
            return
        chip = str(f.get("uart_chip") or "ch340c").lower()
        role = "usb_uart_cp2102" if chip == "cp2102" else "usb_uart_ch340c"
        bridge = self.add(role)
        if role == "usb_uart_ch340c":
            for p in (self.pads_for(bridge, "VCC", "VDD") or ["16"]) + (self.pads_for(bridge, "V3") or ["4"]):
                self.connect("+3V3", bridge, p)
            gnd = self.pads_for(bridge, "GND") or ["1"]
            txd = self.pads_for(bridge, "TXD") or ["2"]
            rxd = self.pads_for(bridge, "RXD") or ["3"]
            dp = self.pads_for(bridge, "D+") or ["5"]
            dm = self.pads_for(bridge, "D-") or ["6"]
        else:
            # CP2102N self-powered at 3.3 V: VDD/VREGIN to +3V3, VBUS sense to +5V.
            for p in (self.pads_for(bridge, "VDD") or ["6"]) + (self.pads_for(bridge, "VREGIN") or ["7"]):
                self.connect("+3V3", bridge, p)
            for p in self.pads_for(bridge, "VBUS") or ["8"]:
                self.connect("+5V", bridge, p)
            gnd = self.pads_for(bridge, "GND") or ["3"]
            txd = self.pads_for(bridge, "TXD") or ["26"]
            rxd = self.pads_for(bridge, "RXD") or ["25"]
            dp = self.pads_for(bridge, "D+") or ["4"]
            dm = self.pads_for(bridge, "D-") or ["5"]
        for p in gnd:
            self.connect("GND", bridge, p)
        for p in txd:
            self.connect("UART_RX", bridge, p)   # bridge TXD -> MCU RX
        for p in rxd:
            self.connect("UART_TX", bridge, p)   # bridge RXD -> MCU TX
        for p in dp:
            self.connect("USB_DP", bridge, p)
        for p in dm:
            self.connect("USB_DM", bridge, p)
        c = self.add("cap_100n")
        self.connect("+3V3", c, "1")
        self.connect("GND", c, "2")
        self._ensure_uart_to_mcu()

    def _build_extra_buttons(self) -> None:
        """Buttons beyond RESET + BOOT/USER get their own GPIO and 10K pull-up."""
        f = self.features
        mcu = self.mcu
        assert mcu is not None
        for i in range(2, int(f.get("buttons") or 0)):
            gpio = self.take_gpio()
            if gpio is None:
                self.warnings.append("MCU GPIO 不足，部分用户按键未连接")
                break
            pin_name, pad = gpio
            net = f"KEY_{pin_name}"
            sw = self.add("button_tact", value=f"用户按键 KEY{i - 1}")
            ba, bb = self._button_pads(sw)
            self.connect(net, mcu, pad)
            self.connect(net, sw, ba)
            self.connect("GND", sw, bb)
            r = self.add("res_10k", value="10K 按键上拉")
            self.connect("+3V3", r, "1")
            self.connect(net, r, "2")

    def _build_headers(self) -> None:
        f = self.features
        mcu = self.mcu
        assert mcu is not None
        if f.get("uart_header"):
            hdr = self.add("header_1x6", value="UART 扩展排针 1×6")
            self.connect("+3V3", hdr, "1")
            self.connect("GND", hdr, "2")
            self.connect("UART_TX", hdr, "3")
            self.connect("UART_RX", hdr, "4")
            self.connect("+5V", hdr, "5")
            self.connect("GND", hdr, "6")
            self._ensure_uart_to_mcu()
        if f.get("display_header"):
            dsp = self.add("header_1x6", value="I2C 显示模块接口 1×6")
            self.connect("+3V3", dsp, "1")
            self.connect("GND", dsp, "2")
            self.connect("I2C_SCL", dsp, "3")
            self.connect("I2C_SDA", dsp, "4")
            for pad_num, label in (("5", "DISP_RST"), ("6", "DISP_INT")):
                gpio = self.take_gpio()
                if gpio is None:
                    self.warnings.append("MCU GPIO 不足，I2C 显示接口的 RST/INT 未连接")
                    break
                pin_name, mcu_pad = gpio
                self.connect(label, mcu, mcu_pad)
                self.connect(label, dsp, pad_num)
            self._ensure_i2c_pullups()
            self._connect_i2c_to_mcu()
        for h in range(int(f["headers"])):
            hdr = self.add("header_1x8", value="GPIO 扩展排针 1×8")
            self.connect("+3V3", hdr, "1")
            self.connect("GND", hdr, "2")
            for pad_num in range(3, 9):
                gpio = self.take_gpio()
                if gpio is None:
                    self.warnings.append("MCU GPIO 不足，扩展排针部分引脚未连接")
                    break
                pin_name, mcu_pad = gpio
                net = f"IO_{pin_name}"
                self.connect(net, mcu, mcu_pad)
                self.connect(net, hdr, str(pad_num))
        if f["swd"] and MCU_PINOUT[self.spec["mcu"]]["swdio"]:
            swd = self.add("header_2x5", value="SWD 调试口 2×5")
            info = MCU_PINOUT[self.spec["mcu"]]
            self.connect("+3V3", swd, "1")
            self.connect("SWDIO", swd, "2")
            self.connect("GND", swd, "3")
            self.connect("SWCLK", swd, "4")
            self.connect("GND", swd, "5")
            self.connect("GND", swd, "9")
            self.connect(info["reset_net"], swd, "10")
            self._mcu_connect("SWDIO", info["swdio"], pin_name="SWDIO")
            self._mcu_connect("SWCLK", info["swclk"], pin_name="SWCLK")

    def _ensure_i2c_pullups(self) -> None:
        if "I2C_PU" in self.counters:
            return
        self.counters["I2C_PU"] = 1
        for net in ("I2C_SDA", "I2C_SCL"):
            r = self.add("res_4k7")
            self.connect("+3V3", r, "1")
            self.connect(net, r, "2")

    def _connect_i2c_to_mcu(self) -> None:
        if self.i2c_used:
            return
        self.i2c_used = True
        info = MCU_PINOUT[self.spec["mcu"]]
        self._mcu_connect("I2C_SDA", info["i2c_sda"], pin_name="I2C_SDA")
        self._mcu_connect("I2C_SCL", info["i2c_scl"], pin_name="I2C_SCL")

    def _connect_spi_to_mcu(self, include_cs: bool = True) -> None:
        info = MCU_PINOUT[self.spec["mcu"]]
        for net, key in (("SPI_SCK", "spi_sck"), ("SPI_MISO", "spi_miso"), ("SPI_MOSI", "spi_mosi")):
            tag = f"SPI_MCU_{net}"
            if tag not in self.counters:
                self.counters[tag] = 1
                self._mcu_connect(net, info[key], pin_name=net)
        self.spi_used = True
        if include_cs and "SPI_CS_CONN" not in self.counters:
            self.counters["SPI_CS_CONN"] = 1
            self._mcu_connect("SPI_CS", info["spi_cs"], pin_name="SPI_CS")

    def _build_sensor_and_memory(self) -> None:
        f = self.features
        sensor_roles = list(f.get("sensors") or [])
        if not sensor_roles and f.get("sensor"):
            sensor_roles = [f["sensor"]]
        for role in sensor_roles:
            if role not in ("sensor_aht20", "sensor_bh1750"):
                self.warnings.append(f"未知传感器类型：{role}")
                continue
            sensor = self.add(role)
            self.connect_named("+3V3", sensor, "VDD", "VCC", fallback=["1"])
            self.connect_named("GND", sensor, "GND", "VSS", fallback=["3"])
            self.connect_named("I2C_SDA", sensor, "SDA", fallback=["2"])
            self.connect_named("I2C_SCL", sensor, "SCL", fallback=["4"])
            if role == "sensor_bh1750":
                self.connect_named("GND", sensor, "ADDR", fallback=["5"])
                self.connect_named("+3V3", sensor, "DVI", fallback=["6"])
            c = self.add("cap_100n")
            self.connect("+3V3", c, "1")
            self.connect("GND", c, "2")
            c["placed_near"] = sensor["ref"]
            sensor["placed_near"] = self.mcu["ref"] if self.mcu else None
        if sensor_roles:
            self._ensure_i2c_pullups()
            self._connect_i2c_to_mcu()

        if f["eeprom"]:
            ee = self.add("eeprom_at24c02")
            for name in ("A0", "A1", "A2", "WP"):
                self.connect_named("GND", ee, name)
            self.connect_named("+3V3", ee, "VCC", "VDD", fallback=["8"])
            self.connect_named("GND", ee, "GND", "VSS", fallback=["4"])
            self.connect_named("I2C_SDA", ee, "SDA", fallback=["5"])
            self.connect_named("I2C_SCL", ee, "SCL", fallback=["6"])
            c = self.add("cap_100n")
            self.connect("+3V3", c, "1")
            self.connect("GND", c, "2")
            c["placed_near"] = ee["ref"]
            ee["placed_near"] = self.mcu["ref"] if self.mcu else None
            self._ensure_i2c_pullups()
            self._connect_i2c_to_mcu()

        if f["flash"]:
            fl = self.add("flash_w25q64")
            if self.spec["mcu"] == "mcu_rp2040":
                # RP2040 boots from QSPI flash (dedicated QSPI_* pads 51-56), NOT general SPI1.
                # W25Q64 SOIC-8: 1 CS#, 2 DO/IO1, 3 WP#/IO2, 4 GND, 5 DI/IO0, 6 CLK, 7 HOLD#/IO3, 8 VCC.
                self.connect("QSPI_SS", fl, "1")
                self.connect("QSPI_SD1", fl, "2")
                self.connect("QSPI_SD2", fl, "3")
                self.connect("GND", fl, "4")
                self.connect("QSPI_SD0", fl, "5")
                self.connect("QSPI_SCLK", fl, "6")
                self.connect("QSPI_SD3", fl, "7")
                self.connect("+3V3", fl, "8")
                self.connect("QSPI_SS", self.mcu, "56")
                self.connect("QSPI_SD1", self.mcu, "55")
                self.connect("QSPI_SD2", self.mcu, "54")
                self.connect("QSPI_SD0", self.mcu, "53")
                self.connect("QSPI_SCLK", self.mcu, "52")
                self.connect("QSPI_SD3", self.mcu, "51")
                for pad in ("51", "52", "53", "54", "55", "56"):
                    self.gpio_used.add(pad)
                    self._record_assignment(f"QSPI_{pad}", pad, f"QSPI pad {pad}", "fixed_qspi")
                c = self.add("cap_100n")
                self.connect("+3V3", c, "1")
                self.connect("GND", c, "2")
                c["placed_near"] = fl["ref"]
                fl["placed_near"] = self.mcu["ref"]
                # BOOTSEL button pulls flash CS low during reset so ROM enters USB boot.
                sw_boot = self.add("button_tact", value="BOOTSEL 下载按键 (QSPI_CS)")
                ba, bb = self._button_pads(sw_boot)
                self.connect("QSPI_SS", sw_boot, ba)
                self.connect("GND", sw_boot, bb)
            else:
                self.connect_named("SPI_CS", fl, "CS", "CS#", fallback=["1"])
                self.connect_named("SPI_MISO", fl, "DO", "MISO", "SO", fallback=["2"])
                self.connect_named("+3V3", fl, "WP", "WP#", fallback=["3"])
                self.connect_named("GND", fl, "GND", "VSS", fallback=["4"])
                self.connect_named("SPI_MOSI", fl, "DI", "MOSI", "SI", fallback=["5"])
                self.connect_named("SPI_SCK", fl, "CLK", "SCK", fallback=["6"])
                self.connect_named("+3V3", fl, "HOLD", "HOLD#", fallback=["7"])
                self.connect_named("+3V3", fl, "VCC", "VDD", fallback=["8"])
                c = self.add("cap_100n")
                self.connect("+3V3", c, "1")
                self.connect("GND", c, "2")
                c["placed_near"] = fl["ref"]
                fl["placed_near"] = self.mcu["ref"]
                self._connect_spi_to_mcu()

    def _build_rgb(self) -> None:
        count = int(self.features["rgb"])
        if count <= 0:
            return
        mcu = self.mcu
        assert mcu is not None
        gpio = self.take_gpio()
        prev_net = None
        if gpio:
            pin_name, pad = gpio
            prev_net = f"RGB_{pin_name}_DIN"
            self.connect(prev_net, mcu, pad)
        else:
            self.warnings.append("MCU GPIO 不足，WS2812 灯珠数据线未连接到 MCU")
        for i in range(count):
            led = self.add("led_rgb_ws2812", value=f"WS2812 RGB 灯珠 {i + 1}")
            vdd = self.pads_for(led, "VDD") or ["1"]
            dout = self.pads_for(led, "DOUT") or ["2"]
            gnd = self.pads_for(led, "GND") or ["3"]
            din = self.pads_for(led, "DIN") or ["4"]
            self.connect("+5V", led, vdd[0])
            self.connect("GND", led, gnd[0])
            if prev_net:
                self.connect(prev_net, led, din[0])
            next_net = f"RGB_D{i}"
            if i + 1 < count:
                self.connect(next_net, led, dout[0])
                prev_net = next_net
            c = self.add("cap_100n")
            self.connect("+5V", c, "1")
            self.connect("GND", c, "2")

    def _build_buzzer(self) -> None:
        if not self.features["buzzer"]:
            return
        mcu = self.mcu
        assert mcu is not None
        gpio = self.take_gpio()
        if gpio is None:
            self.warnings.append("MCU GPIO 不足，蜂鸣器未连接")
            return
        pin_name, mcu_pad = gpio
        q = self.add("fet_2n7002", value="2N7002 蜂鸣器驱动")
        gate = (self.pads_for(q, "G") or ["1"])[0]
        source = (self.pads_for(q, "S") or ["2"])[0]
        drain = (self.pads_for(q, "D") or ["3"])[0]
        r = self.add("res_330r", value="330Ω 栅极电阻")
        self.connect(f"BUZZER_{pin_name}", mcu, mcu_pad)
        self.connect(f"BUZZER_{pin_name}", r, "1")
        self.connect("BUZZER_G", r, "2")
        self.connect("BUZZER_G", q, gate)
        self.connect("GND", q, source)
        self.connect("BUZZER_N", q, drain)
        ls = self.add("buzzer_smd", value="MLT-8530 蜂鸣器")
        self.connect("+5V", ls, (self.pads_for(ls, "+", "1") or ["1"])[0])
        self.connect("BUZZER_N", ls, (self.pads_for(ls, "-", "2") or ["2"])[0])
        d = self.add("diode_ss34", value="SS34 续流二极管")
        a = (self.pads_for(d, "A", "ANODE") or ["2"])[0]
        k = (self.pads_for(d, "K", "CATHODE") or ["1"])[0]
        self.connect("BUZZER_N", d, a)
        self.connect("+5V", d, k)

    # -- extended peripheral modules ------------------------------------------------
    def _add_decaps(self, near: dict[str, Any], count: int = 2, net: str = "+3V3", role: str = "cap_100n") -> None:
        for _ in range(count):
            c = self.add(role)
            self.connect(net, c, "1")
            self.connect("GND", c, "2")
            c["placed_near"] = near["ref"]

    def _status_led(self, net_k: str, near_ref: str, led_role: str = "led_green", rail: str = "+3V3", tag: str = "") -> None:
        led = self.add(led_role)
        a, k = self._led_pads(led)
        a_net = f"{net_k}_A"
        self.connect(net_k, led, k)
        self.connect(a_net, led, a)
        r = self.add("res_330r")
        self.connect(rail, r, "1")
        self.connect(a_net, r, "2")
        led["placed_near"] = near_ref
        r["placed_near"] = near_ref

    def _build_can_bus(self) -> None:
        if not self.features.get("can_bus"):
            return
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        can = self.add("can_transceiver")
        self.connect("CAN_TX", can, "1")
        self.connect("GND", can, "2")
        self.connect("+3V3", can, "3")
        self.connect("CAN_RX", can, "4")
        # Pin 5 Vref intentionally left NC per SN65HVD230 datasheet.
        self.connect("CAN_L", can, "6")
        self.connect("CAN_H", can, "7")
        self.connect("CAN_RS", can, "8")
        r_rs = self.add("res_10k", value="10K CAN 斜率控制")
        self.connect("CAN_RS", r_rs, "1")
        self.connect("GND", r_rs, "2")
        r_rs["placed_near"] = can["ref"]
        r_term = self.add("res_120r")
        self.connect("CAN_H", r_term, "1")
        self.connect("CAN_L", r_term, "2")
        r_term["placed_near"] = can["ref"]
        self._add_decaps(can, 2)
        can["placed_near"] = self.mcu["ref"] if self.mcu else None
        self._mcu_connect("CAN_TX", mcu_info.get("can_tx"), pin_name="CAN_TX")
        self._mcu_connect("CAN_RX", mcu_info.get("can_rx"), pin_name="CAN_RX")
        if not mcu_info.get("can_tx") or not mcu_info.get("can_rx"):
            self.warnings.append("CAN 总线：当前主控未映射硬件 CAN 控制器引脚（STM32 已映射 PB9/PB8），CAN_TX/CAN_RX 已接至 GPIO（RP2040 可用 PIO-CAN，ATmega/ESP32-C3 需软件控制器或外扩 SPI-CAN）")
        hdr = self.add("header_1x4", value="CAN 总线接口 1×4")
        for pad, net in (("1", "CAN_H"), ("2", "CAN_L"), ("3", "GND"), ("4", "+3V3")):
            self.connect(net, hdr, pad)
        hdr["pin_labels"].update({"1": "CAN_H", "2": "CAN_L", "3": "GND", "4": "3V3"})

    def _build_rs485(self) -> None:
        if not self.features.get("rs485"):
            return
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        rs = self.add("rs485_transceiver")
        self.connect("RS485_RX", rs, "1")
        self.connect("RS485_DE", rs, "2")
        self.connect("RS485_DE", rs, "3")
        self.connect("RS485_TX", rs, "4")
        self.connect("GND", rs, "5")
        self.connect("RS485_A", rs, "6")
        self.connect("RS485_B", rs, "7")
        self.connect("+3V3", rs, "8")
        r_ab = self.add("res_120r")
        self.connect("RS485_A", r_ab, "1")
        self.connect("RS485_B", r_ab, "2")
        r_pd = self.add("res_10k", value="10K DE 下拉")
        self.connect("RS485_DE", r_pd, "1")
        self.connect("GND", r_pd, "2")
        self._add_decaps(rs, 2)
        r_ab["placed_near"] = r_pd["placed_near"] = rs["ref"]
        rs["placed_near"] = self.mcu["ref"] if self.mcu else None
        self._mcu_connect("RS485_RX", mcu_info.get("uart2_rx"), pin_name="RS485_RX")
        self._mcu_connect("RS485_TX", mcu_info.get("uart2_tx"), pin_name="RS485_TX")
        self._mcu_connect("RS485_DE", None, pin_name="RS485_DE")
        if not mcu_info.get("uart2_rx") or not mcu_info.get("uart2_tx"):
            self.warnings.append("RS-485：当前主控使用剩余 GPIO/第二串口资源承载 RS485_TX/RX（若与 UART 打印冲突请用 pin_map 指定引脚）")
        hdr = self.add("header_1x4", value="RS-485 接口 1×4")
        for pad, net in (("1", "RS485_A"), ("2", "RS485_B"), ("3", "GND"), ("4", "+3V3")):
            self.connect(net, hdr, pad)
        hdr["pin_labels"].update({"1": "RS485_A", "2": "RS485_B", "3": "GND", "4": "3V3"})

    def _build_ethernet_w5500(self) -> None:
        if not self.features.get("ethernet_w5500"):
            return
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        eth = self.add("eth_w5500")
        for pad in ("4", "8", "11", "15", "17", "21", "28"):
            self.connect("+3V3", eth, pad)
        for pad in ("3", "9", "14", "16", "19", "29", "48", "23"):
            self.connect("GND", eth, pad)  # pad 23 RSVD must be tied to GND per datasheet
        self.connect("ETH_TXN", eth, "1")
        self.connect("ETH_TXP", eth, "2")
        self.connect("ETH_RXN", eth, "5")
        self.connect("ETH_RXP", eth, "6")
        # EXRES1 12.4k 1% to GND, TOCAP 4.7uF, internal 1.2V regulator output 10nF.
        self.connect("ETH_EXRES", eth, "10")
        r_ex = self.add("res_12k4")
        self.connect("ETH_EXRES", r_ex, "1")
        self.connect("GND", r_ex, "2")
        self.connect("ETH_TOCAP", eth, "20")
        c_to = self.add("cap_4u7")
        self.connect("ETH_TOCAP", c_to, "1")
        self.connect("GND", c_to, "2")
        self.connect("ETH_1V2O", eth, "22")
        c_12 = self.add("cap_10n")
        self.connect("ETH_1V2O", c_12, "1")
        self.connect("GND", c_12, "2")
        r_ex["placed_near"] = c_to["placed_near"] = c_12["placed_near"] = eth["ref"]
        # 25 MHz crystal on XI(30)/XO(31) with 22pF load caps.
        y = self.add("crystal_25m")
        self.connect_named("ETH_XI", y, "XIN", fallback=["1"])
        self.connect_named("ETH_XO", y, "XOUT", fallback=["3"])
        self.connect("GND", y, "2")
        self.connect("GND", y, "4")
        self.connect("ETH_XI", eth, "30")
        self.connect("ETH_XO", eth, "31")
        for net in ("ETH_XI", "ETH_XO"):
            c_l = self.add("cap_22p")
            self.connect(net, c_l, "1")
            self.connect("GND", c_l, "2")
            c_l["placed_near"] = y["ref"]
        y["placed_near"] = eth["ref"]
        # SPI + separate ETH_CS (never shares SPI_CS flash select).
        self.connect("SPI_SCK", eth, "33")
        self.connect("SPI_MISO", eth, "34")
        self.connect("SPI_MOSI", eth, "35")
        self._connect_spi_to_mcu(include_cs=False)
        self.connect("ETH_CS", eth, "32")
        self._mcu_connect("ETH_CS", None, pin_name="ETH_CS")
        self.connect("ETH_INT", eth, "36")
        self._mcu_connect("ETH_INT", None, pin_name="ETH_INT", warn=False)
        self.connect(mcu_info["reset_net"], eth, "37")
        self._add_decaps(eth, 4)
        # Link / speed LEDs (active-low open-drain outputs with 330R series from +3V3).
        self.connect("ETH_LINKLED", eth, "25")
        self._status_led("ETH_LINKLED", eth["ref"], "led_green")
        self.connect("ETH_SPDLED", eth, "24")
        self._status_led("ETH_SPDLED", eth["ref"], "led_green")
        eth["placed_near"] = self.mcu["ref"] if self.mcu else None
        # External magnetics / RJ45 module interface (W5500 has no internal PHY magnetics).
        mag = self.add("header_1x8", value="以太网变压器/RJ45 模块接口 1×8")
        for pad, net in (("1", "ETH_TXP"), ("2", "ETH_TXN"), ("3", "ETH_RXP"), ("4", "ETH_RXN"), ("5", "+3V3"), ("6", "GND"), ("7", "GND"), ("8", "GND")):
            self.connect(net, mag, pad)
        mag["pin_labels"].update({"1": "TXP", "2": "TXN", "3": "RXP", "4": "RXN", "5": "3V3", "6": "GND", "7": "GND", "8": "GND"})
        self.warnings.append("W5500 以太网：TXP/TXN/RXP/RXN 必须外接带网络变压器的 RJ45 模块（经 1×8 接口排针引出）；PMODE[2:0] 内部上拉默认全能力自协商")

    def _build_charger(self) -> None:
        if not self.features.get("charger"):
            return
        chg = self.add("charger_tp4056")
        # Verified TP4056 ESOP-8 pinout: 1 TEMP, 2 PROG, 3 GND, 4 VCC, 5 BAT, 6 STDBY, 7 CHRG, 8 CE, 9 EP.
        self.connect("GND", chg, "1")
        self.connect("CHRG_PROG", chg, "2")
        self.connect("GND", chg, "3")
        self.connect("+5V", chg, "4")
        self.connect("BAT+", chg, "5")
        self.connect("STDBY_STAT", chg, "6")
        self.connect("CHRG_STAT", chg, "7")
        self.connect("CHRG_CE", chg, "8")
        self.connect("GND", chg, "9")
        r_prog = self.add("res_2k2", value="2.2K 充电电流设定 ~545mA")
        self.connect("CHRG_PROG", r_prog, "1")
        self.connect("GND", r_prog, "2")
        r_ce = self.add("res_10k")
        self.connect("+5V", r_ce, "1")
        self.connect("CHRG_CE", r_ce, "2")
        r_prog["placed_near"] = r_ce["placed_near"] = chg["ref"]
        # Open-drain charge status LEDs (cathode on STDBY/CHRG, anode via 1K to +5V).
        led_c = self.add("led_red", value="充电中 LED")
        ac, kc = self._led_pads(led_c)
        self.connect("CHRG_STAT", led_c, kc)
        self.connect("CHRG_STAT_A", led_c, ac)
        rc = self.add("res_1k")
        self.connect("+5V", rc, "1")
        self.connect("CHRG_STAT_A", rc, "2")
        led_s = self.add("led_green", value="充满指示 LED")
        as_, ks = self._led_pads(led_s)
        self.connect("STDBY_STAT", led_s, ks)
        self.connect("STDBY_STAT_A", led_s, as_)
        rs_led = self.add("res_1k")
        self.connect("+5V", rs_led, "1")
        self.connect("STDBY_STAT_A", rs_led, "2")
        for item in (led_c, rc, led_s, rs_led):
            item["placed_near"] = chg["ref"]
        for net in ("+5V", "BAT+"):
            cb = self.add("cap_10u_0805")
            self.connect(net, cb, "1")
            self.connect("GND", cb, "2")
            cb["placed_near"] = chg["ref"]
        bat = self.add("battery_conn")
        self.connect("BAT+", bat, "1")
        self.connect("GND", bat, "2")
        bat["pin_labels"].update({"1": "BAT+", "2": "GND"})
        bat["placed_near"] = chg["ref"]
        # 2x100k battery voltage sense divider to MCU ADC-capable GPIO.
        r_hi = self.add("res_100k")
        self.connect("BAT+", r_hi, "1")
        self.connect("BAT_ADC", r_hi, "2")
        r_lo = self.add("res_100k")
        self.connect("BAT_ADC", r_lo, "1")
        self.connect("GND", r_lo, "2")
        r_hi["placed_near"] = r_lo["placed_near"] = chg["ref"]
        self._mcu_connect("BAT_ADC", None, pin_name="BAT_ADC", warn=False)
        self.warnings.append("TP4056 充电：PROG=2.2kΩ（约 545mA），TEMP 接 GND 关闭温度检测，CE 10kΩ 上拉常开；电池电压分压接 BAT_ADC（需软件开启 ADC 读取）")

    def _build_motor_driver(self) -> None:
        if not self.features.get("motor_driver"):
            return
        m = self.add("motor_drv8833")
        # Verified DRV8833PWPR pinout (TI SLVSAR1E).
        self.connect("MOTOR_NSLEEP", m, "1")
        self.connect("MOTOR_A1", m, "2")
        self.connect("GND", m, "3")
        self.connect("MOTOR_A2", m, "4")
        self.connect("MOTOR_B2", m, "5")
        self.connect("GND", m, "6")
        self.connect("MOTOR_B1", m, "7")
        self.connect("MOTOR_FAULT", m, "8")
        self.connect("MOTOR_BIN1", m, "9")
        self.connect("MOTOR_BIN2", m, "10")
        self.connect("MOTOR_VCP", m, "11")
        self.connect("+5V", m, "12")
        self.connect("GND", m, "13")
        self.connect("MOTOR_VINT", m, "14")
        self.connect("MOTOR_AIN2", m, "15")
        self.connect("MOTOR_AIN1", m, "16")
        # VCP-to-VM charge pump cap 10nF + VINT bypass 2.2uF + VM bulk.
        c_vcp = self.add("cap_10n")
        self.connect("MOTOR_VCP", c_vcp, "1")
        self.connect("+5V", c_vcp, "2")
        c_vint = self.add("cap_2u2")
        self.connect("MOTOR_VINT", c_vint, "1")
        self.connect("GND", c_vint, "2")
        self._add_decaps(m, 2, "+5V", "cap_100n")
        self._add_decaps(m, 1, "+5V", "cap_10u_0805")
        for c in (c_vcp, c_vint):
            c["placed_near"] = m["ref"]
        # nSLEEP & nFAULT pull-ups to +3V3.
        for net in ("MOTOR_NSLEEP", "MOTOR_FAULT"):
            r = self.add("res_10k")
            self.connect("+3V3", r, "1")
            self.connect(net, r, "2")
            r["placed_near"] = m["ref"]
        self._mcu_connect("MOTOR_AIN1", None, pin_name="MOTOR_AIN1")
        self._mcu_connect("MOTOR_AIN2", None, pin_name="MOTOR_AIN2")
        self._mcu_connect("MOTOR_BIN1", None, pin_name="MOTOR_BIN1")
        self._mcu_connect("MOTOR_BIN2", None, pin_name="MOTOR_BIN2")
        self._mcu_connect("MOTOR_NSLEEP", None, pin_name="MOTOR_NSLEEP", warn=False)
        self._mcu_connect("MOTOR_FAULT", None, pin_name="MOTOR_FAULT", warn=False)
        m["placed_near"] = self.mcu["ref"] if self.mcu else None
        hdr = self.add("header_1x4", value="直流电机输出 A/B 1×4")
        for pad, net in (("1", "MOTOR_A1"), ("2", "MOTOR_A2"), ("3", "MOTOR_B1"), ("4", "MOTOR_B2")):
            self.connect(net, hdr, pad)
        hdr["pin_labels"].update({"1": "OUT_A1", "2": "OUT_A2", "3": "OUT_B1", "4": "OUT_B2"})

    def _build_ina219(self) -> None:
        if not self.features.get("ina219"):
            return
        ina = self.add("ina219")
        # Verified INA219AIDCNR SOT-23-8 pinout (TI SBOS448G).
        self.connect("+5V", ina, "1")
        self.connect("+5V_SENSE", ina, "2")
        self.connect("GND", ina, "3")
        self.connect("+3V3", ina, "4")
        self.connect("I2C_SCL", ina, "5")
        self.connect("I2C_SDA", ina, "6")
        self.connect("GND", ina, "7")
        self.connect("GND", ina, "8")
        r_sh = self.add("res_0r1")
        self.connect("+5V", r_sh, "1")
        self.connect("+5V_SENSE", r_sh, "2")
        r_sh["placed_near"] = ina["ref"]
        self._add_decaps(ina, 1)
        ina["placed_near"] = self.mcu["ref"] if self.mcu else None
        self._ensure_i2c_pullups()
        self._connect_i2c_to_mcu()
        hdr = self.add("header_1x4", value="+5V_SENSE 负载检测输出 1×4")
        for pad, net in (("1", "+5V_SENSE"), ("2", "GND"), ("3", "+5V"), ("4", "GND")):
            self.connect(net, hdr, pad)
        hdr["pin_labels"].update({"1": "+5V_SENSE", "2": "GND", "3": "+5V_IN", "4": "GND"})

    def _build_oled(self) -> None:
        if not self.features.get("oled"):
            return
        oled = self.add("header_1x4", value="OLED 0.96寸 I2C 接口 1×4")
        for pad, net in (("1", "GND"), ("2", "+3V3"), ("3", "I2C_SCL"), ("4", "I2C_SDA")):
            self.connect(net, oled, pad)
        oled["pin_labels"].update({"1": "GND", "2": "VCC", "3": "SCL", "4": "SDA"})
        self._ensure_i2c_pullups()
        self._connect_i2c_to_mcu()

    def _build_sd_card(self) -> None:
        if not self.features.get("sd_card"):
            return
        sd = self.add("sd_socket")
        # microSD SPI mode pinout: 1 DAT2, 2 DAT3/CS, 3 CMD(MOSI), 4 VDD, 5 CLK, 6 GND, 7 DAT0(MISO), 8 DAT1.
        self.connect("SD_DAT2", sd, "1")
        self.connect("SD_CS", sd, "2")
        self.connect("SPI_MOSI", sd, "3")
        self.connect("+3V3", sd, "4")
        self.connect("SPI_SCK", sd, "5")
        self.connect("GND", sd, "6")
        self.connect("SPI_MISO", sd, "7")
        self.connect("SD_DAT1", sd, "8")
        for net in ("SD_DAT2", "SD_CS", "SD_DAT1"):
            r = self.add("res_10k", value="10K SD 上拉")
            self.connect("+3V3", r, "1")
            self.connect(net, r, "2")
            r["placed_near"] = sd["ref"]
        self._add_decaps(sd, 1)
        self._mcu_connect("SD_CS", None, pin_name="SD_CS")
        self._connect_spi_to_mcu(include_cs=False)

    def _build_imu(self) -> None:
        if not self.features.get("imu"):
            return
        imu = self.add("header_1x8", value="MPU-6050 IMU 模块接口 1×8")
        for pad, net in (("1", "+3V3"), ("2", "GND"), ("3", "I2C_SCL"), ("4", "I2C_SDA"), ("5", "GND"), ("6", "IMU_INT")):
            self.connect(net, imu, pad)
        self._mcu_connect("IMU_INT", None, pin_name="IMU_INT", warn=False)
        imu["pin_labels"].update({"1": "VCC", "2": "GND", "3": "SCL", "4": "SDA", "5": "AD0(GND)", "6": "INT", "7": "XCL(NC)", "8": "XDA(NC)"})
        self._ensure_i2c_pullups()
        self._connect_i2c_to_mcu()

    def _build_gps(self) -> None:
        if not self.features.get("gps"):
            return
        mcu_info = MCU_PINOUT[self.spec["mcu"]]
        gps = self.add("header_1x6", value="GNSS/GPS 模块接口 1×6")
        self.connect("+5V", gps, "1")
        self.connect("GND", gps, "2")
        self.connect("GPS_TXD", gps, "3")
        self.connect("GPS_RXD", gps, "4")
        self.connect("GPS_PPS", gps, "5")
        self.connect("GND", gps, "6")
        gps["pin_labels"].update({"1": "+5V", "2": "GND", "3": "GPS_TX→MCU_RX", "4": "GPS_RX←MCU_TX", "5": "PPS", "6": "GND"})
        self._mcu_connect("GPS_TXD", mcu_info.get("uart2_rx") if not self.features.get("rs485") else None, pin_name="GPS_TXD")
        self._mcu_connect("GPS_RXD", mcu_info.get("uart2_tx") if not self.features.get("rs485") else None, pin_name="GPS_RXD")
        self._mcu_connect("GPS_PPS", None, pin_name="GPS_PPS", warn=False)

    def _build_dc_input(self) -> None:
        if not self.features.get("dc_input"):
            return
        dc = self.add("dc_terminal")
        self.connect("DC_IN_RAW", dc, "1")
        self.connect("GND", dc, "2")
        dc["pin_labels"].update({"1": "DC_IN(+)", "2": "GND(-)"})
        d = self.add("diode_ss34", value="SS34 DC 防反接")
        a = (self.pads_for(d, "A", "ANODE") or ["2"])[0]
        k = (self.pads_for(d, "K", "CATHODE") or ["1"])[0]
        self.connect("DC_IN_RAW", d, a)
        self.connect("+5V", d, k)
        d["placed_near"] = dc["ref"]
        self.warnings.append("DC 电源输入：端子经 SS34 防反接二极管接入 +5V 母线（压降约 0.4V），推荐输入 6.5–9V 稳压直流（经 AMS1117 降至 3.3V），避免与 USB 同时大电流供电")

    def _build_test_points(self) -> None:
        n = int(self.features.get("test_points") or 0)
        if n <= 0:
            return
        candidates = [
            "GND", "+3V3", "+5V", "I2C_SDA", "I2C_SCL", "SPI_SCK", "UART_TX", "UART_RX",
            "CAN_H", "CAN_L", "RS485_A", "RS485_B", "BAT+", "ETH_TXP", "ETH_RXP", "CORE_DVDD",
        ]
        nets_avail = [c for c in candidates if c in self.nets and len(self.nets[c]["pins"]) >= 2]
        for i in range(min(n, 32)):
            if not nets_avail:
                self.warnings.append("测试点：板上可用测试网络不足，部分测试点未放置")
                break
            net = nets_avail[i % len(nets_avail)]
            fp = copy.deepcopy(synth_testpad("1"))
            ref = self._next_ref("TP")
            comp = {
                "ref": ref, "role": "test_point", "display_role": "测试点", "name": "TestPad SMD 1.5mm",
                "value": f"测试点 {net}", "part_code": None, "mpn": "TestPad-1.5", "brand": "", "package": "SMD-TP-1.5",
                "footprint": fp, "footprint_name": fp["name"], "footprint_source": "synthesized",
                "source_label": "本地合成 SMD 测试焊盘（不计入 SMT BOM）", "jlc_class": "synthesized", "price": 0.0, "stock": 0,
                "datasheet": "", "lcsc_url": "", "symbol_svg": "", "pin_map": {}, "pin_labels": {"1": f"TP:{net}"}, "pins": [],
                "x": 0.0, "y": 0.0, "rotation": 0, "side": "top", "mechanical": False, "bom_excluded": True,
                "attribution": jlc_library.JLC_ATTRIBUTION,
            }
            self.components.append(comp)
            self.by_ref[ref] = comp
            self.connect(net, comp, "1")

    def _build_mounting_holes(self) -> None:
        n = int(self.features["mounting_holes"])
        if n <= 0:
            return
        for i in range(n):
            fp = copy.deepcopy(synth_mounting_hole(3.2, 5.6))
            comp = {
                "ref": f"H{i + 1}", "role": "hole", "display_role": "M3 安装孔", "name": "MountingHole M3",
                "value": "M3 安装孔", "part_code": None, "mpn": "MountingHole-M3", "brand": "", "package": "M3-HOLE",
                "footprint": fp, "footprint_name": fp["name"], "footprint_source": "synthesized",
                "source_label": "机械安装孔（非金属化）", "jlc_class": "mechanical", "price": 0.0, "stock": 0,
                "datasheet": "", "lcsc_url": "", "symbol_svg": "", "pin_map": {}, "pins": [],
                "x": 0.0, "y": 0.0, "rotation": 0, "side": "top", "mechanical": True, "bom_excluded": True,
                "attribution": jlc_library.JLC_ATTRIBUTION,
            }
            self.components.append(comp)
            self.by_ref[comp["ref"]] = comp

    # -- build ---------------------------------------------------------------------
    def build(self) -> dict[str, Any]:
        self._build_power_and_usb()
        self._build_usb_uart()
        self._build_reset_and_crystal()
        self._build_extra_buttons()
        self._build_sensor_and_memory()
        self._build_can_bus()
        self._build_rs485()
        self._build_ethernet_w5500()
        self._build_charger()
        self._build_motor_driver()
        self._build_ina219()
        self._build_oled()
        self._build_sd_card()
        self._build_imu()
        self._build_gps()
        self._build_dc_input()
        self._build_rgb()
        self._build_buzzer()
        self._build_leds()
        self._build_headers()
        self._build_test_points()
        self._build_mounting_holes()
        self._audit_mcu_pin_nets()
        self._finalize_components()
        self._finalize_nets()
        for comp in self.components:
            comp["pin_labels"] = build_pin_labels(comp)
        placement = self._place_all()
        self._attach_pins_to_components()
        bom = self._build_bom()
        layers = layer_count(self.spec)
        self.spec["layers"] = layers
        stackup = build_stackup(layers, float(self.spec.get("thickness_mm") or 1.6), float(self.spec.get("copper_oz") or 1.0))
        design = {
            "components": self.components,
            "nets": list(self.nets.values()),
            "placement": placement,
            "bom": bom,
            "stackup": stackup,
            "warnings": self.warnings + self._pin_notes,
            "role_parts": {k: v for k, v in (_ROLE_PARTS or {}).items()},
            "pin_assignment": self.pin_assignment,
            "pin_conflicts": self.pin_conflicts,
            "original_footprints": {c["ref"]: copy.deepcopy(c["footprint"]) for c in self.components},
            "original_pin_labels": {c["ref"]: copy.deepcopy(c["pin_labels"]) for c in self.components},
        }
        return design

    def _finalize_components(self) -> None:
        # Compute local courtyard (pads bbox inflated + body rect) before placement.
        for comp in self.components:
            comp["courtyard_local"] = compute_courtyard(comp)
            comp["pin_labels"] = build_pin_labels(comp)
            cy = comp["courtyard_local"]
            comp["size"] = {"w": round_mm(cy["x1"] - cy["x0"]), "h": round_mm(cy["y1"] - cy["y0"])}
        # Remove single-pin nets (nothing to connect).
        for name in list(self.nets):
            if len(self.nets[name]["pins"]) < 2:
                self.nets.pop(name)

    def _finalize_nets(self) -> None:
        power_order = {"GND": 0, "+5V": 1, "+3V3": 2}
        names = sorted(self.nets, key=lambda n: (0 if n in power_order else 1, power_order.get(n, 99), n))
        palette_i = 0
        for idx, name in enumerate(names, start=1):
            net = self.nets[name]
            net["id"] = idx
            if name in power_order:
                net["color"] = {"GND": "#2f6b5e", "+5V": "#c8432f", "+3V3": "#d97706"}[name]
            else:
                net["color"] = SIGNAL_PALETTE[palette_i % len(SIGNAL_PALETTE)]
                palette_i += 1
            net["pad_count"] = len(net["pins"])
        # Attach nets to component pins.
        pin_lookup: dict[tuple[str, str], str] = {}
        for name, net in self.nets.items():
            for p in net["pins"]:
                pin_lookup[(p["ref"], str(p["pad"]))] = name
        for comp in self.components:
            comp["pins"] = []
            for pad in comp["footprint"].get("pads") or []:
                comp["pins"].append({"num": str(pad["num"]), "net": pin_lookup.get((comp["ref"], str(pad["num"])))})

    def _attach_pins_to_components(self) -> None:
        # Recompute net names on pins after placement (pins unchanged, kept for clarity).
        pass

    # -- placement ---------------------------------------------------------------
    @staticmethod
    def _pads_outward_on_comp(comp: dict[str, Any], pad_nums: tuple[str, ...]) -> tuple[float, float]:
        pts = [(float(p["x"]), float(p["y"])) for p in comp["footprint"]["pads"] if str(p["num"]) in pad_nums]
        if not pts:
            return (1.0, 0.0)
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        n = math.hypot(mx, my) or 1.0
        return (mx / n, my / n)

    def _mcu_outward_dir(self, net_names: tuple[str, ...] | list[str]) -> tuple[float, float] | None:
        """Average outward unit vector from MCU center through the net's MCU pads (local pads)."""
        mcu = self.mcu
        if not mcu or not mcu.get("footprint"):
            return None
        target_pads: set[str] = set()
        for nm in net_names:
            net = self.nets.get(nm)
            if net:
                for pin in net["pins"]:
                    if pin["ref"] == mcu["ref"]:
                        target_pads.add(str(pin["pad"]))
        if not target_pads:
            return None
        pts = [(float(p["x"]), float(p["y"])) for p in mcu["footprint"]["pads"] if str(p["num"]) in target_pads]
        if not pts:
            return None
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        norm = math.hypot(mx, my)
        if norm < 1e-6:
            return None
        return (mx / norm, my / norm)

    @staticmethod
    def _ray_to_edge(cx: float, cy: float, dx: float, dy: float, W: float, H: float, inset: float) -> tuple[float, float]:
        ts: list[float] = []
        if dx > 1e-6:
            ts.append((W - inset - cx) / dx)
        elif dx < -1e-6:
            ts.append((inset - cx) / dx)
        if dy > 1e-6:
            ts.append((H - inset - cy) / dy)
        elif dy < -1e-6:
            ts.append((inset - cy) / dy)
        t = min((v for v in ts if v > 0), default=0.0)
        return (cx + dx * t, cy + dy * t)

    def _seed_for(self, comp: dict[str, Any], W: float, H: float, ordinal: dict[str, int]) -> tuple[float, float, int]:
        role = comp["role"]
        kind = role.split("_")[0]
        if role == "hole":
            return (-1, -1, 0)  # handled separately
        mcu_cx = float(self.mcu["x"]) if self.mcu and (self.mcu.get("x") or self.mcu.get("y")) else W * 0.40
        mcu_cy = float(self.mcu["y"]) if self.mcu and (self.mcu.get("x") or self.mcu.get("y")) else H * 0.52
        # Passive cluster placement near its owner chip (decoupling / pull-up placement quality).
        near_ref = comp.get("placed_near")
        if near_ref and near_ref in self.by_ref and role.startswith(("res_", "cap_")):
            tgt = self.by_ref[near_ref]
            tx, ty = float(tgt.get("x") or mcu_cx), float(tgt.get("y") or mcu_cy)
            k = ordinal[f"near:{near_ref}:{role[:3]}"] = ordinal.get(f"near:{near_ref}:{role[:3]}", 0) + 1
            ang = k * 2.3999632  # golden-angle phyllotaxis ring around the chip
            # Keep a wide trace-escape moat between chip pad ring and decoupling ring:
            # tight passive rings wall off fine-pitch MCU fanout lanes.
            tcy = tgt.get("courtyard_local") or {}
            half_ext = max(float(tcy.get("x1", 4)) - float(tcy.get("x0", -4)), float(tcy.get("y1", 4)) - float(tcy.get("y0", -4))) / 2.0 if tcy else 4.0
            if str(tgt.get("role") or "").startswith("mcu_"):
                half_ext = max(half_ext, 5.2)
            rad = half_ext + 5.8 + 2.2 * ((k - 1) // 12)
            return (tx + rad * math.cos(ang), ty + rad * math.sin(ang), 0)
        if role == "usb_c_16p":
            native_usb = "USB_DP_MCU" in self.nets or ("USB_DP" in self.nets and not self.features.get("usb_uart"))
            if native_usb:
                d_usb = self._mcu_outward_dir(["USB_DP_MCU", "USB_DP"])
                if d_usb:
                    ux, uy = self._ray_to_edge(mcu_cx, mcu_cy, d_usb[0], d_usb[1], W, H, 6.2)
                    return (ux, max(5.5, min(H - 5.5, uy)) if abs(d_usb[1]) > 0.7 else uy, 0)
            return (W * 0.25, 5.2, 0)
        if role == "ldo_ams1117":
            return (W * 0.60, 11.5, 0)
        if role.startswith("mcu_"):
            return (W * 0.40, H * 0.52, 0)
        if role.startswith("crystal_"):
            if role == "crystal_25m" and comp.get("placed_near") in self.by_ref:
                tgt = self.by_ref[comp["placed_near"]]
                tx, ty = float(tgt.get("x") or mcu_cx), float(tgt.get("y") or mcu_cy)
                # Place 25 MHz crystal beside the W5500 XI/XO pads (pads 30/31 on top/right side).
                side_dx, side_dy = self._pads_outward_on_comp(tgt, ("30", "31"))
                return (tx + side_dx * 8.8 - side_dy * 2.0, ty + side_dy * 8.8 + side_dx * 2.0, 0)
            d_xt = self._mcu_outward_dir(["XTAL_IN"])
            if d_xt:
                return (mcu_cx + d_xt[0] * 8.6 - d_xt[1] * 3.2, mcu_cy + d_xt[1] * 8.6 + d_xt[0] * 3.2, 0)
            return (W * 0.40 - 10.6, H * 0.52 - 4.2, 0)
        if role == "header_1x8" and "以太网" in str(comp.get("value") or ""):
            return (W * 0.88, H * 0.26, 0)
        if role == "header_1x8" and "MPU-6050" in str(comp.get("value") or ""):
            return (W * 0.20, H * 0.82, 0)
        if role == "header_1x8":
            k = ordinal["header_1x8"] = ordinal.get("header_1x8", 0) + 1
            if k == 1:
                return (W - 15.0, 3.6, 0)
            if k == 2:
                return (W - 4.2, H * 0.56, 90)
            if k == 3:
                return (W - 4.2, H * 0.30, 90)
            return (4.2, H * 0.56, 90)
        if role == "header_1x6":
            k = ordinal["header_1x6"] = ordinal.get("header_1x6", 0) + 1
            if k == 1:
                return (W - 9.5, H * 0.80, 0)
            return (W * 0.22, H - 3.8, 0)
        if role == "header_2x5":
            d_swd = self._mcu_outward_dir(["SWDIO", "SWCLK"])
            if d_swd:
                sx, sy = self._ray_to_edge(mcu_cx, mcu_cy, d_swd[0], d_swd[1], W, H, 11.5)
                return (sx, sy, 0 if abs(d_swd[1]) > 0.7 else 90)
            return (W - 16.5, H - 8.0, 0)
        if role in ("usb_uart_ch340c", "usb_uart_cp2102"):
            return (W * 0.42, 9.5, 0)
        if role == "button_tact":
            k = ordinal["button"] = ordinal.get("button", 0) + 1
            if k == 1:
                return (W * 0.255, H - 7.4, 0)
            if k == 2:
                return (W * 0.36, H - 7.4, 0)
            if k == 3:
                return (W * 0.47, H - 7.4, 0)
            return (W * 0.58, H - 7.4, 0)
        if role.startswith("led_") and role != "led_rgb_ws2812":
            k = ordinal["led"] = ordinal.get("led", 0) + 1
            return (W * 0.50 + (k - 1) * 6.6, H - 4.9, 0)
        if role == "led_rgb_ws2812":
            k = ordinal["rgb"] = ordinal.get("rgb", 0) + 1
            return (W * 0.52 + (k - 1) * 7.0, H - 10.2, 0)
        if role.startswith("res_"):
            k = ordinal["res"] = ordinal.get("res", 0) + 1
            # Cluster resistors right/below the MCU with a 2-column grid seed.
            return (W * 0.40 + 9.6 + ((k - 1) % 2) * 5.0, H * 0.52 - 7.0 + ((k - 1) // 2) * 3.0, 0)
        if role.startswith("cap_"):
            k = ordinal["cap"] = ordinal.get("cap", 0) + 1
            return (W * 0.40 + 9.4 + ((k - 1) % 2) * 4.8, H * 0.52 + 2.2 + ((k - 1) // 2) * 2.7, 0)
        if role.startswith("sensor_"):
            return (W - 9.8, 13.5, 0)
        if role in ("flash_w25q64", "eeprom_at24c02"):
            k = ordinal["mem"] = ordinal.get("mem", 0) + 1
            return (W - 9.8, 14.0 + k * 9.0, 0)
        if role == "test_point":
            k = ordinal["tp"] = ordinal.get("tp", 0) + 1
            return (6.0 + (k - 1) * 5.2, H - 3.0, 0)
        if role == "header_1x4":
            if any(k in str(comp.get("value") or "") for k in ("CAN", "RS-485")):
                base_dir = self._mcu_outward_dir(["CAN_TX"] if "CAN" in str(comp.get("value")) else ["RS485_TX"])
                if base_dir:
                    hx, hy = self._ray_to_edge(mcu_cx, mcu_cy, base_dir[0], base_dir[1], W, H, 6.0)
                    k = ordinal["comm_hdr"] = ordinal.get("comm_hdr", 0) + 1
                    return (hx - base_dir[1] * (k - 1) * 11.0, hy + base_dir[0] * (k - 1) * 11.0, 0)
            k = ordinal["header_1x4"] = ordinal.get("header_1x4", 0) + 1
            return (W - 12.0 - ((k - 1) % 2) * 16.0, H - 4.4 - ((k - 1) // 2) * 7.0, 0)
        if role == "dc_terminal":
            return (7.5, H - 12.0, 0)
        if role == "battery_conn":
            return (14.0, H - 12.0, 0)
        if role == "sd_socket":
            d_spi = self._mcu_outward_dir(["SPI_SCK", "SPI_MOSI"])
            if d_spi:
                return self._ray_to_edge(mcu_cx, mcu_cy, d_spi[0], d_spi[1], W, H, 13.0) + (90 if abs(d_spi[0]) > 0.7 else 0,)
            return (W - 13.0, H * 0.52, 90)
        if role == "eth_w5500":
            d_spi = self._mcu_outward_dir(["SPI_SCK", "SPI_MOSI"])
            if d_spi:
                return (min(W - 15, max(15, mcu_cx + d_spi[0] * 22.0)), min(H - 15, max(15, mcu_cy + d_spi[1] * 22.0)), 0)
            return (W * 0.76, H * 0.30, 0)
        if role == "motor_drv8833":
            return (W * 0.74, H * 0.72, 0)
        if role == "charger_tp4056":
            return (W * 0.18, H * 0.36, 0)
        if role == "can_transceiver":
            d_c = self._mcu_outward_dir(["CAN_TX", "CAN_RX"])
            if d_c:
                return (min(W - 14, max(14, mcu_cx + d_c[0] * 17.0)), min(H - 14, max(14, mcu_cy + d_c[1] * 17.0)), 0)
        if role == "rs485_transceiver":
            d_r = self._mcu_outward_dir(["RS485_TX", "RS485_RX"])
            if d_r:
                return (min(W - 14, max(14, mcu_cx + d_r[0] * 17.0)), min(H - 14, max(14, mcu_cy + d_r[1] * 17.0)), 0)
        if role == "header_1x4" and any(k in str(comp.get("value") or "") for k in ("CAN", "RS-485")):
            base_dir = self._mcu_outward_dir(["CAN_TX"] if "CAN" in str(comp.get("value")) else ["RS485_TX"])
            if base_dir:
                hx, hy = self._ray_to_edge(mcu_cx, mcu_cy, base_dir[0], base_dir[1], W, H, 6.0)
                # Offset slightly so CAN & RS485 headers on similar direction do not stack.
                k = ordinal["comm_hdr"] = ordinal.get("comm_hdr", 0) + 1
                return (hx - base_dir[1] * (k - 1) * 11.0, hy + base_dir[0] * (k - 1) * 11.0, 0)
        if role in ("can_transceiver", "rs485_transceiver"):
            k = ordinal["comm_ic"] = ordinal.get("comm_ic", 0) + 1
            return (W * 0.80, H * 0.48 + (k - 1) * 9.0, 0)
        if role in ("fet_2n7002", "buzzer_smd", "diode_ss34", "diode_1n4148w"):
            k = ordinal["buz"] = ordinal.get("buz", 0) + 1
            return (W * 0.70 + ((k - 1) % 2) * 6.0, H - 16.0 - ((k - 1) // 2) * 6.0, 0)
        return (W * 0.5, H * 0.5, 0)

    def _geom_rect(self, comp: dict[str, Any], x: float, y: float, rot: int) -> dict[str, float]:
        cy = comp["courtyard_local"]
        corners = [rotate_xy(cx, cy_, rot) for cx, cy_ in ((cy["x0"], cy["y0"]), (cy["x1"], cy["y0"]), (cy["x1"], cy["y1"]), (cy["x0"], cy["y1"]))]
        xs = [x + c[0] for c in corners]
        ys = [y + c[1] for c in corners]
        return {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)}

    @staticmethod
    def _rects_overlap(a: dict[str, float], b: dict[str, float], gap: float = 0.45) -> bool:
        return not (a["x1"] + gap <= b["x0"] or b["x1"] + gap <= a["x0"] or a["y1"] + gap <= b["y0"] or b["y1"] + gap <= a["y0"])

    def _try_place(self, W: float, H: float) -> tuple[bool, list[dict[str, Any]]]:
        placed_rects: list[dict[str, float]] = []
        placements: list[dict[str, Any]] = []
        ordinal: dict[str, int] = {}
        # Mounting holes first (fixed at corners).
        holes = [c for c in self.components if c["role"] == "hole"]
        n_holes = len(holes)
        hole_positions: list[tuple[float, float]] = []
        if n_holes >= 4:
            hole_positions = [(4.2, 4.2), (W - 4.2, 4.2), (4.2, H - 4.2), (W - 4.2, H - 4.2)]
        elif n_holes >= 2:
            hole_positions = [(4.2, 4.2), (W - 4.2, H - 4.2)]
        for i, hp in enumerate(hole_positions):
            hole = holes[i]
            hole["x"], hole["y"], hole["rotation"] = round_mm(hp[0]), round_mm(hp[1]), 0
            rect = self._geom_rect(hole, hole["x"], hole["y"], 0)
            placed_rects.append(rect)
            placements.append({"ref": hole["ref"], "x": hole["x"], "y": hole["y"], "rotation": 0, "rect": rect})
        for hole in holes[len(hole_positions):]:
            hole["x"], hole["y"] = W / 2, H / 2
            hole["excluded"] = True

        edge = 0.9
        snap = 0.2 if abs(float(self.spec.get("grid_mm") or 0.25) - 0.2) < 1e-6 else 0.25

        def _snap(v: float) -> float:
            return round(round(v / snap) * snap, 3)

        for comp in self.components:
            if comp["role"] == "hole":
                continue
            sx, sy, rot = self._seed_for(comp, W, H, ordinal)
            sx = _snap(sx)
            sy = _snap(sy)
            chosen = None
            # Spiral search on a fine lattice around the seed.
            candidates: list[tuple[float, float]] = [(sx, sy)]
            for ring in range(1, 52):
                r = ring * 0.5
                pts: list[tuple[float, float]] = []
                steps = max(8, ring * 6)
                for s in range(steps):
                    ang = 2 * math.pi * s / steps
                    pts.append((_snap(sx + r * math.cos(ang)), _snap(sy + r * math.sin(ang))))
                candidates.extend(pts)
                for cx_, cy_ in candidates if ring == 1 else pts:
                    rect = self._geom_rect(comp, cx_, cy_, rot)
                    if rect["x0"] < edge or rect["y0"] < edge or rect["x1"] > W - edge or rect["y1"] > H - edge:
                        continue
                    if any(self._rects_overlap(rect, other, 0.35) for other in placed_rects):
                        continue
                    chosen = (cx_, cy_, rect)
                    break
                if chosen is not None:
                    break
            if chosen is None:
                # Deterministic global board scan (nearest free slot to seed, then 90-deg rotation).
                best_global: tuple[float, float, float, int, dict[str, float]] | None = None
                gx = 2.0
                while gx < W - 1.5:
                    gy = 2.0
                    while gy < H - 1.5:
                        for try_rot in (rot, (rot + 90) % 180):
                            rect = self._geom_rect(comp, _snap(gx), _snap(gy), try_rot)
                            if rect["x0"] < edge or rect["y0"] < edge or rect["x1"] > W - edge or rect["y1"] > H - edge:
                                continue
                            if any(self._rects_overlap(rect, other, 0.35) for other in placed_rects):
                                continue
                            d2 = (gx - sx) ** 2 + (gy - sy) ** 2
                            if best_global is None or d2 < best_global[0]:
                                best_global = (d2, _snap(gx), _snap(gy), try_rot, rect)
                        gy += 2.0
                    gx += 2.0
                if best_global is None:
                    return False, []
                rot = best_global[3]
                chosen = (best_global[1], best_global[2], best_global[4])
            comp["x"], comp["y"], comp["rotation"] = round_mm(chosen[0]), round_mm(chosen[1]), rot
            placed_rects.append(chosen[2])
            placements.append({"ref": comp["ref"], "x": comp["x"], "y": comp["y"], "rotation": rot, "rect": chosen[2]})
        return True, placements

    def _place_all(self) -> dict[str, Any]:
        W, H = float(self.spec["width_mm"]), float(self.spec["height_mm"])
        adjustments: list[str] = []
        original = (W, H)
        # Density guard: pre-size outline so total courtyard area keeps routable channels.
        # Over-packed boards cause A* perimeter fences and unrouted fanout pins.
        area_cy = sum(max(1.0, float(c["courtyard_local"]["x1"] - c["courtyard_local"]["x0"])) * max(1.0, float(c["courtyard_local"]["y1"] - c["courtyard_local"]["y0"])) for c in self.components if c["role"] != "hole")
        fine_pitch = float(self.spec.get("grid_mm") or 0.25) <= 0.2
        target_cov = 0.22 if fine_pitch else (0.25 if len(self.components) >= 60 else 0.32)
        if area_cy > 0 and W * H < area_cy / target_cov:
            need = area_cy / target_cov
            scale = math.sqrt(need / max(1.0, W * H))
            W = float(math.ceil(W * scale))
            H = float(math.ceil(H * scale))
        ok = False
        for attempt in range(6):
            for comp in self.components:
                comp.pop("excluded", None)
            ok, _ = self._try_place(W, H)
            if ok:
                break
            W = round(W + 8.0, 1)
            H = round(H + 6.0, 1)
        if not ok:
            self.warnings.append("自动布局未完全收敛，部分元件可能重叠，请缩小元件数量或手动调整")
        if (W, H) != original:
            adjustments.append(f"板框由 {original[0]:g}×{original[1]:g} mm 自动扩展到 {W:g}×{H:g} mm 以容纳全部元件与布线空间")
        self.spec["width_mm"], self.spec["height_mm"] = W, H
        self.spec["actual_width_mm"], self.spec["actual_height_mm"] = W, H
        sa_info: dict[str, Any] = {"optimized": False}
        if ok and self.spec.get("placement_optimize", True) and len(self.components) <= 260:
            sa_info = self._optimize_placement(W, H)
            adjustments.append(
                f"模拟退火布局优化：信号线网半周长总长 HPWL 由 {sa_info['hpwl_before_mm']:.1f} mm 收敛至 {sa_info['hpwl_after_mm']:.1f} mm（退火接受 {sa_info['accepted_moves']} 次移动）"
            )
        self._apply_geometry(W, H)
        return {
            "board_w": W, "board_h": H, "adjustments": adjustments, "grid_mm": self.spec["grid_mm"],
            "hpwl_before_mm": sa_info.get("hpwl_before_mm"), "hpwl_after_mm": sa_info.get("hpwl_after_mm"),
            "placement_optimized": sa_info.get("optimized", False), "accepted_moves": sa_info.get("accepted_moves", 0),
        }

    def _optimize_placement(self, W: float, H: float) -> dict[str, Any]:
        """Deterministic simulated-annealing placement using exact pad-level HPWL.

        Every net's half-perimeter wirelength (HPWL) is evaluated on its actual pad
        positions rotated with the component (not component centers), which gives
        correct pin-side forces on multi-pin MCUs and shortens escape lanes.
        Strict legality: courtyards never overlap and stay inside board bounds.
        Fixed iteration budget -> bit-for-bit reproducible for a given spec.
        """
        edge = 0.9
        comps = [c for c in self.components if not c.get("excluded")]
        movable = [c for c in comps if c["role"] != "hole"]
        n_mov = len(movable)
        if n_mov == 0:
            return {"optimized": False, "hpwl_before_mm": 0.0, "hpwl_after_mm": 0.0, "accepted_moves": 0}
        mov_index = {c["ref"]: i for i, c in enumerate(movable)}
        ref_to_comp = {c["ref"]: c for c in comps}

        # Precompute per-net member pad offsets for rotations 0/90/180/270.
        def rot_off(px: float, py: float) -> tuple[tuple[float, float], ...]:
            return ((px, py), (-py, px), (-px, -py), (py, -px))

        net_offsets: dict[str, list[tuple[int, tuple[tuple[float, float], ...]]]] = {}
        comp_nets: list[list[str]] = [[] for _ in movable]
        for name, net in self.nets.items():
            entries: list[tuple[int, tuple[tuple[float, float], ...]]] = []
            seen_m: set[int] = set()
            for pin in net["pins"]:
                if pin["ref"] not in mov_index:
                    continue
                ci = mov_index[pin["ref"]]
                c = movable[ci]
                for pad in c["footprint"].get("pads") or []:
                    if str(pad["num"]) != str(pin["pad"]):
                        continue
                    entries.append((ci, rot_off(float(pad["x"]), float(pad["y"]))))
                if ci not in seen_m:
                    seen_m.add(ci)
                    comp_nets[ci].append(name)
            if len(entries) >= 2:
                net_offsets[name] = entries

        net_weight = {name: (0.04 if net.get("class") == "power" else 1.0) for name in net_offsets}
        pos = {c["ref"]: (float(c["x"]), float(c["y"]), int(c["rotation"]) % 360) for c in comps}
        anchor = {i: (float(movable[i]["x"]), float(movable[i]["y"])) for i in range(n_mov)}
        near_ref: dict[int, str] = {}
        for i, c in enumerate(movable):
            target = c.get("placed_near")
            if target and target in ref_to_comp and target != c["ref"]:
                near_ref[i] = target

        all_rects: dict[str, dict[str, float]] = {}

        def rebuild_rects() -> None:
            all_rects.clear()
            for c in comps:
                px, py, pr = pos[c["ref"]]
                all_rects[c["ref"]] = self._geom_rect(c, px, py, pr)

        rebuild_rects()

        def net_hpwl(name: str) -> float:
            xs: list[float] = []
            ys: list[float] = []
            for ci, roff in net_offsets[name]:
                px, py, pr = pos[movable[ci]["ref"]]
                dx, dy = roff[(pr // 90) % 4]
                xs.append(px + dx)
                ys.append(py + dy)
            return max(xs) - min(xs) + max(ys) - min(ys)

        def signal_hpwl() -> float:
            return round(sum(net_hpwl(nm) for nm, net in self.nets.items() if net.get("class") != "power" and nm in net_offsets), 2)

        hpwl_before = signal_hpwl()
        best_signal_hpwl = hpwl_before
        best_snapshot = dict(pos)

        def local_cost(i: int) -> float:
            c = movable[i]
            px, py, _ = pos[c["ref"]]
            val = sum(net_weight[nm] * net_hpwl(nm) for nm in comp_nets[i])
            ax, ay = anchor[i]
            is_conn = c["role"] in ("usb_c_16p", "button_tact", "header_1x8", "header_1x6", "header_2x5", "header_1x4", "sd_socket", "dc_terminal")
            w_anchor = 1.1 if is_conn else 0.14
            val += w_anchor * (abs(px - ax) + abs(py - ay))
            if i in near_ref:
                tx, ty, _ = pos[near_ref[i]]
                val += 2.0 * (abs(px - tx) + abs(py - ty))
            return val

        rng = random.Random(20261225)
        iters = min(2800, max(500, 16 * n_mov))
        accepted = 0
        for step in range(iters):
            frac = step / max(1, iters - 1)
            temp = 2.4 * ((0.10 / 2.4) ** frac)
            scale = 4.0 * (1.0 - frac) + 0.4
            i = rng.randrange(n_mov)
            c = movable[i]
            ox, oy, orot = pos[c["ref"]]
            before_c = local_cost(i)
            if rng.random() < 0.86:
                nx = round(round((ox + rng.uniform(-scale, scale)) / 0.25) * 0.25, 2)
                ny = round(round((oy + rng.uniform(-scale, scale)) / 0.25) * 0.25, 2)
                nr = orot
            else:
                nx, ny = ox, oy
                nr = (orot + rng.choice((90, 180, 270))) % 360
            rect_cand = self._geom_rect(c, nx, ny, nr)
            if rect_cand["x0"] < edge or rect_cand["y0"] < edge or rect_cand["x1"] > W - edge or rect_cand["y1"] > H - edge:
                continue
            bad = False
            for other_c in comps:
                if other_c["ref"] == c["ref"]:
                    continue
                if self._rects_overlap(rect_cand, all_rects[other_c["ref"]], 0.35):
                    bad = True
                    break
            if bad:
                continue
            old_rect = all_rects[c["ref"]]
            all_rects[c["ref"]] = rect_cand
            pos[c["ref"]] = (nx, ny, nr)
            delta = local_cost(i) - before_c
            if delta <= 0 or rng.random() < math.exp(-delta / max(1e-6, temp)):
                accepted += 1
                if step % 12 == 0 or step == iters - 1:
                    cur_hpwl = signal_hpwl()
                    if cur_hpwl < best_signal_hpwl:
                        best_signal_hpwl = cur_hpwl
                        best_snapshot = dict(pos)
            else:
                pos[c["ref"]] = (ox, oy, orot)
                all_rects[c["ref"]] = old_rect

        if signal_hpwl() < best_signal_hpwl:
            best_snapshot = dict(pos)
        pos = best_snapshot
        for c in movable:
            px, py, pr = pos[c["ref"]]
            c["x"], c["y"], c["rotation"] = round_mm(px), round_mm(py), pr
        rebuild_rects()
        hpwl_after = signal_hpwl()
        rects = list(all_rects.values())
        overlaps = 0
        for a_i in range(len(rects)):
            for b_i in range(a_i + 1, len(rects)):
                if self._rects_overlap(rects[a_i], rects[b_i], 0.1):
                    overlaps += 1
        if overlaps:
            return {"optimized": False, "hpwl_before_mm": round(hpwl_before, 2), "hpwl_after_mm": round(hpwl_before, 2), "accepted_moves": 0}
        return {
            "optimized": True,
            "hpwl_before_mm": round(hpwl_before, 2),
            "hpwl_after_mm": round(min(hpwl_after, hpwl_before), 2),
            "accepted_moves": accepted,
            "hpwl_unit": "mm (pad-level signal nets)",
        }

    def _apply_geometry(self, W: float, H: float) -> None:
        for comp in self.components:
            update_world_geometry(comp)

    # -- BOM ---------------------------------------------------------------------
    def _build_bom(self) -> dict[str, Any]:
        grouped: dict[str, dict[str, Any]] = {}
        for comp in self.components:
            if comp.get("bom_excluded") or comp.get("mechanical"):
                continue
            code = comp.get("part_code") or f"GEN-{comp['role']}"
            key = f"{code}|{comp.get('value')}"
            row = grouped.get(key)
            if row is None:
                row = grouped[key] = {
                    "part_code": code, "mpn": comp.get("mpn") or comp["name"], "value": comp.get("value"),
                    "brand": comp.get("brand", ""), "package": comp.get("package", ""),
                    "footprint": comp.get("footprint_name", ""), "qty": 0, "refs": [],
                    "unit_price": float(comp.get("price") or 0.0), "stock": int(comp.get("stock") or 0),
                    "jlc_class": comp.get("jlc_class", ""), "footprint_source": comp.get("footprint_source", ""),
                    "lcsc_url": comp.get("lcsc_url", ""), "datasheet": comp.get("datasheet", ""),
                    "display_role": comp.get("display_role", ""),
                }
            row["qty"] += 1
            row["refs"].append(comp["ref"])
        rows = sorted(grouped.values(), key=lambda r: (r["display_role"], r["mpn"]))
        total = 0.0
        for row in rows:
            row["extended_price"] = round(row["unit_price"] * row["qty"], 4)
            row["shortage"] = bool(row["stock"] < row["qty"])
            total += row["extended_price"]
        return {
            "rows": rows,
            "component_count": sum(len(r["refs"]) for r in rows),
            "line_count": len(rows),
            "total_cost": round(total, 2),
            "currency": "CNY",
            "price_note": "单价取自嘉立创 SMT 元件库参考价（人民币，随行就市，仅供估算）",
        }


def build_design(spec: dict[str, Any]) -> dict[str, Any]:
    builder = DesignBuilder(spec)
    return builder.build()
