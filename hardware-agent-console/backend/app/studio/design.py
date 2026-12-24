"""Circuit design generation: netlist + BOM + placement for the PCB Studio.

Everything here is deterministic and uses the real JLC / EasyEDA library parts
copied into the local mirror (with clearly-labelled synthetic fallbacks).
"""

from __future__ import annotations

import copy
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import jlc_library
from .footprints import ROLE_PIN_FALLBACKS, role_fallback_footprint, rotate_xy, round_mm, synth_mounting_hole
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
        "gpio": [
            ("PD2", "32"), ("PD3", "1"), ("PD4", "2"), ("PD5", "9"), ("PD6", "10"),
            ("PD7", "11"), ("PB0", "12"), ("PB1", "13"), ("PC0", "23"), ("PC1", "24"),
            ("PC2", "25"), ("PC3", "26"),
        ],
        "reset_net": "RESET",
        "crystal_role": "crystal_16m",
        "crystal_value": "16 MHz",
    },
}

PREFIX_BY_ROLE = {
    "mcu_stm32": "U", "mcu_atmega": "U", "ldo_ams1117": "U", "sensor_aht20": "U", "sensor_bh1750": "U",
    "flash_w25q64": "U", "eeprom_at24c02": "U", "usb_c_16p": "J", "header_1x8": "J", "header_2x5": "J",
    "header_1x6": "J", "button_tact": "SW", "crystal_8m": "Y", "crystal_16m": "Y",
    "fet_2n7002": "Q", "buzzer_smd": "LS", "led_rgb_ws2812": "LED", "diode_ss34": "D", "diode_1n4148w": "D",
}

ROLE_VALUES = {
    "mcu_stm32": "STM32F103C8T6", "mcu_atmega": "ATMEGA328P-AU", "ldo_ams1117": "AMS1117-3.3",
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

ROLE_DISPLAY = {
    "mcu_stm32": "MCU 主控", "mcu_atmega": "MCU 主控", "ldo_ams1117": "3.3V LDO 稳压",
    "usb_c_16p": "USB Type-C 16P", "header_1x8": "GPIO 引出排针", "header_2x5": "SWD 调试排针",
    "header_1x6": "扩展排针", "button_tact": "轻触按键", "crystal_8m": "无源晶振", "crystal_16m": "无源晶振",
    "fet_2n7002": "N-MOSFET", "buzzer_smd": "蜂鸣器", "led_rgb_ws2812": "可寻址 RGB 灯珠",
    "diode_ss34": "肖特基二极管", "diode_1n4148w": "开关二极管", "sensor_aht20": "I2C 温湿度传感器",
    "sensor_bh1750": "I2C 光照传感器", "flash_w25q64": "SPI NOR Flash", "eeprom_at24c02": "I2C EEPROM",
}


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

    # -- component + net helpers ------------------------------------------------
    def _next_ref(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f"{prefix}{self.counters[prefix]}"

    def add(self, role: str, *, value: str | None = None, ref: str | None = None, part: dict[str, Any] | None = None) -> dict[str, Any]:
        part = part or _role_part(role)
        if part is None:
            raise ValueError(f"缺少元件：{role}")
        fp = copy.deepcopy(part["footprint"])
        prefix = PREFIX_BY_ROLE.get(role)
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
            name = _normalize_pin_name(str(pin.get("name") or ""))
            if not name:
                continue
            pin_map.setdefault(name, []).append(str(pin.get("number")))
            base = name.split("/")[0].split("-")[0]
            if base and base != name:
                pin_map.setdefault(base, []).append(str(pin.get("number")))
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
            "pins": [],
            "x": 0.0,
            "y": 0.0,
            "rotation": 0,
            "side": "top",
            "mechanical": False,
            "bom_excluded": False,
            "attribution": part.get("attribution", jlc_library.JLC_ATTRIBUTION),
        }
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
            # USB data to MCU when supported
            if mcu_info["usb_dp"] and mcu_info["usb_dm"]:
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

        ldo = self.add("ldo_ams1117")
        self.connect_named("GND", ldo, "GND", fallback=["1"])
        self.connect_named("+3V3", ldo, "VOUT", fallback=["2", "4"])
        self.connect_named("+5V", ldo, "VIN", fallback=["3"])
        # LDO capacitors
        for role, net in (("cap_10u_0805", "+5V"), ("cap_100n", "+5V"), ("cap_10u_0805", "+3V3"), ("cap_100n", "+3V3")):
            c = self.add(role)
            self.connect(net, c, "1")
            self.connect("GND", c, "2")
        # MCU decoupling: one 100nF per VDD pin + bulk
        for _ in range(min(3, len(mcu_info["power_pins"]))):
            c = self.add("cap_100n")
            self.connect("+3V3", c, "1")
            self.connect("GND", c, "2")
        bulk = self.add("cap_10u_0805")
        self.connect("+3V3", bulk, "1")
        self.connect("GND", bulk, "2")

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

        if f["buttons"] >= 1:
            sw = self.add("button_tact", value="复位按键 RESET")
            ba, bb = self._button_pads(sw)
            self.connect(reset_net, sw, ba)
            self.connect("GND", sw, bb)

        if mcu_info["boot0"]:
            boot = self.add("res_10k")
            self.connect("BOOT0", mcu, mcu_info["boot0"])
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

        if f["crystal"]:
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
            for net in ("XTAL_IN", "XTAL_OUT"):
                c = self.add("cap_22p")
                self.connect(net, c, "1")
                self.connect("GND", c, "2")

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

    def _build_headers(self) -> None:
        f = self.features
        mcu = self.mcu
        assert mcu is not None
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
            self.connect("SWDIO", mcu, info["swdio"])
            self.connect("SWCLK", mcu, info["swclk"])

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
        mcu = self.mcu
        assert mcu is not None
        self.connect("I2C_SDA", mcu, info["i2c_sda"])
        self.connect("I2C_SCL", mcu, info["i2c_scl"])

    def _connect_spi_to_mcu(self) -> None:
        if self.spi_used:
            return
        self.spi_used = True
        info = MCU_PINOUT[self.spec["mcu"]]
        mcu = self.mcu
        assert mcu is not None
        for net, key in (("SPI_SCK", "spi_sck"), ("SPI_MISO", "spi_miso"), ("SPI_MOSI", "spi_mosi"), ("SPI_CS", "spi_cs")):
            self.connect(net, mcu, info[key])

    def _build_sensor_and_memory(self) -> None:
        f = self.features
        if f["sensor"]:
            role = f["sensor"]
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
            self._ensure_i2c_pullups()
            self._connect_i2c_to_mcu()

        if f["flash"]:
            fl = self.add("flash_w25q64")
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
        self._build_reset_and_crystal()
        self._build_leds()
        self._build_headers()
        self._build_sensor_and_memory()
        self._build_rgb()
        self._build_buzzer()
        self._build_mounting_holes()
        self._finalize_components()
        self._finalize_nets()
        placement = self._place_all()
        self._attach_pins_to_components()
        bom = self._build_bom()
        design = {
            "components": self.components,
            "nets": list(self.nets.values()),
            "placement": placement,
            "bom": bom,
            "warnings": self.warnings + self._pin_notes,
            "role_parts": {k: v for k, v in (_ROLE_PARTS or {}).items()},
        }
        return design

    def _finalize_components(self) -> None:
        # Compute local courtyard (pads bbox inflated + body rect) before placement.
        for comp in self.components:
            fp = comp["footprint"]
            pads = fp.get("pads") or []
            body = fp.get("body") or {}
            xs0 = [p["x"] - p["w"] / 2 for p in pads] or [0.0]
            xs1 = [p["x"] + p["w"] / 2 for p in pads] or [0.0]
            ys0 = [p["y"] - p["h"] / 2 for p in pads] or [0.0]
            ys1 = [p["y"] + p["h"] / 2 for p in pads] or [0.0]
            x0, x1, y0, y1 = min(xs0) - 0.7, max(xs1) + 0.7, min(ys0) - 0.7, max(ys1) + 0.7
            if body and body.get("type") != "hole":
                bx, by = float(body.get("cx") or 0.0), float(body.get("cy") or 0.0)
                bw, bd = float(body.get("w") or 0.0) / 2 + 0.35, float(body.get("d") or 0.0) / 2 + 0.35
                x0, x1 = min(x0, bx - bw), max(x1, bx + bw)
                y0, y1 = min(y0, by - bd), max(y1, by + bd)
            comp["courtyard_local"] = {"x0": round_mm(x0), "y0": round_mm(y0), "x1": round_mm(x1), "y1": round_mm(y1)}
            comp["size"] = {"w": round_mm(x1 - x0), "h": round_mm(y1 - y0)}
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
    def _seed_for(self, comp: dict[str, Any], W: float, H: float, ordinal: dict[str, int]) -> tuple[float, float, int]:
        role = comp["role"]
        kind = role.split("_")[0]
        if role == "hole":
            return (-1, -1, 0)  # handled separately
        if role == "usb_c_16p":
            return (W * 0.25, 5.2, 0)
        if role == "ldo_ams1117":
            return (W * 0.60, 11.5, 0)
        if role.startswith("mcu_"):
            return (W * 0.40, H * 0.52, 0)
        if role.startswith("crystal_"):
            return (W * 0.40 - 10.6, H * 0.52 - 4.2, 0)
        if role == "header_1x8":
            k = ordinal["header_1x8"] = ordinal.get("header_1x8", 0) + 1
            if k == 1:
                return (W - 15.0, 3.6, 0)
            return (W - 4.2, H * 0.56, 90)
        if role == "header_2x5":
            return (W - 16.5, H - 8.0, 0)
        if role == "button_tact":
            k = ordinal["button"] = ordinal.get("button", 0) + 1
            if k == 1:
                return (W * 0.255, H - 7.4, 0)
            return (W * 0.36, H - 7.4, 0)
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
        for comp in self.components:
            if comp["role"] == "hole":
                continue
            sx, sy, rot = self._seed_for(comp, W, H, ordinal)
            sx = round(round(sx / 0.25) * 0.25, 2)
            sy = round(round(sy / 0.25) * 0.25, 2)
            chosen = None
            # Spiral search on a 0.5 mm lattice around the seed.
            candidates: list[tuple[float, float]] = [(sx, sy)]
            for ring in range(1, 44):
                r = ring * 0.5
                pts: list[tuple[float, float]] = []
                steps = max(4, ring * 4)
                for s in range(steps):
                    ang = 2 * math.pi * s / steps
                    pts.append((round(round((sx + r * math.cos(ang)) / 0.25) * 0.25, 2), round(round((sy + r * math.sin(ang)) / 0.25) * 0.25, 2)))
                candidates.extend(pts)
                if ring >= 12 and chosen is not None:
                    break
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
                return False, []
            comp["x"], comp["y"], comp["rotation"] = round_mm(chosen[0]), round_mm(chosen[1]), rot
            placed_rects.append(chosen[2])
            placements.append({"ref": comp["ref"], "x": comp["x"], "y": comp["y"], "rotation": rot, "rect": chosen[2]})
        return True, placements

    def _place_all(self) -> dict[str, Any]:
        W, H = float(self.spec["width_mm"]), float(self.spec["height_mm"])
        adjustments: list[str] = []
        original = (W, H)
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
        self._apply_geometry(W, H)
        return {"board_w": W, "board_h": H, "adjustments": adjustments, "grid_mm": self.spec["grid_mm"]}

    def _apply_geometry(self, W: float, H: float) -> None:
        for comp in self.components:
            rot = int(comp.get("rotation") or 0)
            x, y = float(comp["x"]), float(comp["y"])
            pads_world: list[dict[str, Any]] = []
            for pad in comp["footprint"].get("pads") or []:
                px, py = rotate_xy(pad["x"], pad["y"], rot)
                w, h = pad["w"], pad["h"]
                if abs(rot) % 180 == 90:
                    w, h = h, w
                pads_world.append({**pad, "x": round_mm(x + px), "y": round_mm(y + py), "w": w, "h": h})
            comp["pads_world"] = pads_world
            comp["courtyard_world"] = self._geom_rect(comp, x, y, rot)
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
