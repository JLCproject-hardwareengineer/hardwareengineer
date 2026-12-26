"""Extra component roles for complex board generation.

Every chip-level role below uses either:
- a real LCSC catalogue code from the local mirror with a verified footprint, or
- a real LCSC catalogue code paired with a clearly-labelled *synthesized*
  package footprint (``footprint_source == "synthesized"``) whose pad numbers
  follow the manufacturer datasheet pin table.

Module / connector interfaces without a verified package land pattern use
explicit ``GEN-`` codes (never fake C-numbers) and explicit ``pin_labels``.

Datasheet sources used for pin numbers:
- W5500: WIZnet W5500 Datasheet V1.1.0 Table 2 (pp. 8-10).
- SN65HVD230: TI SLOS346O pin functions (1 D, 2 GND, 3 VCC, 4 R, 5 Vref, 6 CANL, 7 CANH, 8 RS).
- SP3485: MaxLinear SP3485 SOIC-8 standard pinout (1 RO, 2 /RE, 3 DE, 4 DI, 5 GND, 6 A, 7 B, 8 VCC).
- TP4056: ESOP-8 pinout (1 TEMP, 2 PROG, 3 GND, 4 VCC, 5 BAT, 6 STDBY, 7 CHRG, 8 CE, 9 EP).
- DRV8833PWPR: TI SLVSAR1E HTSSOP/TSSOP pin functions (1 nSLEEP, 2 AOUT1, 3 AISEN, 4 AOUT2,
  5 BOUT2, 6 BISEN, 7 BOUT1, 8 nFAULT, 9 BIN1, 10 BIN2, 11 VCP, 12 VM, 13 GND, 14 VINT, 15 AIN2, 16 AIN1).
- INA219AIDCNR: TI SBOS448G DCN (SOT-23-8) pin functions (1 IN+, 2 IN-, 3 GND, 4 VS, 5 SCL, 6 SDA, 7 A0, 8 A1).
"""

from __future__ import annotations

import copy
from typing import Any

from . import jlc_library
from .footprints import (
    ROLE_PIN_FALLBACKS,
    role_fallback_footprint,
    synth_chip,
    synth_dc_terminal,
    synth_header,
    synth_sot23_8,
    synth_tf_socket,
    synth_tp4056,
    synth_tssop16,
)

EXTRA_PREFIX_BY_ROLE: dict[str, str] = {
    "can_transceiver": "U",
    "rs485_transceiver": "U",
    "eth_w5500": "U",
    "charger_tp4056": "U",
    "motor_drv8833": "U",
    "ina219": "U",
    "header_1x4": "J",
    "sd_socket": "J",
    "dc_terminal": "J",
    "battery_conn": "BT",
    "crystal_12m": "Y",
    "crystal_25m": "Y",
}

EXTRA_ROLE_VALUES: dict[str, str] = {
    "can_transceiver": "SN65HVD230DR",
    "rs485_transceiver": "SP3485EN-L/TR",
    "eth_w5500": "W5500",
    "charger_tp4056": "TP4056-42-ESOP8",
    "motor_drv8833": "DRV8833PWPR",
    "ina219": "INA219AIDCNR",
    "header_1x4": "1×4P 2.54mm 排针",
    "sd_socket": "TF/MicroSD 卡座 8P (SPI)",
    "dc_terminal": "DC 电源端子 5.08mm 2P",
    "battery_conn": "锂电池 2P 接口 (2.0mm)",
    "crystal_12m": "12 MHz 3225",
    "crystal_25m": "25 MHz 3225",
    "res_120r": "120Ω ±1%",
    "res_12k4": "12.4KΩ ±1%",
    "res_27r": "27Ω ±1%",
    "res_0r1": "0.1Ω 100mΩ 1%",
    "cap_10n": "10nF",
    "cap_2u2": "2.2uF",
}

EXTRA_ROLE_DISPLAY: dict[str, str] = {
    "can_transceiver": "CAN 总线收发器",
    "rs485_transceiver": "RS-485 收发器",
    "eth_w5500": "以太网控制器",
    "charger_tp4056": "锂电池充电管理",
    "motor_drv8833": "双 H 桥电机驱动",
    "ina219": "电流/功率监测",
    "header_1x4": "1×4 接口排针",
    "sd_socket": "TF/MicroSD 卡座",
    "dc_terminal": "DC 电源端子",
    "battery_conn": "电池连接器",
    "crystal_12m": "12 MHz 晶振",
    "crystal_25m": "25 MHz 晶振",
    "test_point": "测试点",
    "res_120r": "终端匹配电阻",
    "res_12k4": "精密偏置电阻",
    "res_27r": "USB 串联匹配电阻",
    "res_0r1": "电流采样电阻",
    "cap_10n": "去耦电容",
    "cap_2u2": "稳压旁路电容",
}

# Real LCSC codes (verified present in local mirror with stock + matching value).
_REAL_LCSC_CODES: dict[str, str] = {
    "can_transceiver": "C12084",
    "rs485_transceiver": "C8963",
    "eth_w5500": "C32843",
    "charger_tp4056": "C16581",
    "motor_drv8833": "C50506",
    "ina219": "C87469",
    "res_120r": "C22787",
    "res_12k4": "C22865",
    "res_27r": "C25190",
    "res_0r1": "C25334",
    "cap_10n": "C1589",
    "cap_2u2": "C23630",
}

# Pin metadata (name, pad number) used to populate pin_map and per-pad pin_labels.
_CHIP_PINS: dict[str, list[tuple[str, str]]] = {
    "can_transceiver": [
        ("TXD", "1"), ("GND", "2"), ("VCC", "3"), ("RXD", "4"),
        ("VREF", "5"), ("CANL", "6"), ("CANH", "7"), ("RS", "8"),
    ],
    "rs485_transceiver": [
        ("RO", "1"), ("RE", "2"), ("DE", "3"), ("DI", "4"),
        ("GND", "5"), ("A", "6"), ("B", "7"), ("VCC", "8"),
    ],
    "ina219": [
        ("IN+", "1"), ("IN-", "2"), ("GND", "3"), ("VS", "4"),
        ("SCL", "5"), ("SDA", "6"), ("A0", "7"), ("A1", "8"),
    ],
    "charger_tp4056": [
        ("TEMP", "1"), ("PROG", "2"), ("GND", "3"), ("VCC", "4"), ("BAT", "5"),
        ("STDBY", "6"), ("CHRG", "7"), ("CE", "8"), ("EP", "9"),
    ],
    "motor_drv8833": [
        ("NSLEEP", "1"), ("AOUT1", "2"), ("AISEN", "3"), ("AOUT2", "4"),
        ("BOUT2", "5"), ("BISEN", "6"), ("BOUT1", "7"), ("NFAULT", "8"),
        ("BIN1", "9"), ("BIN2", "10"), ("VCP", "11"), ("VM", "12"),
        ("GND", "13"), ("VINT", "14"), ("AIN2", "15"), ("AIN1", "16"),
    ],
    "eth_w5500": [
        ("TXN", "1"), ("TXP", "2"), ("AGND", "3"), ("AVDD", "4"), ("RXN", "5"), ("RXP", "6"),
        ("DNC", "7"), ("AVDD", "8"), ("AGND", "9"), ("EXRES1", "10"), ("AVDD", "11"),
        ("NC", "12"), ("NC", "13"), ("AGND", "14"), ("AVDD", "15"), ("AGND", "16"), ("AVDD", "17"),
        ("VBG", "18"), ("AGND", "19"), ("TOCAP", "20"), ("AVDD", "21"), ("1V2O", "22"),
        ("RSVD_GND", "23"), ("SPDLED", "24"), ("LINKLED", "25"), ("DUPLED", "26"), ("ACTLED", "27"),
        ("VDD", "28"), ("GND", "29"), ("XI", "30"), ("XO", "31"), ("SCSn", "32"), ("SCLK", "33"),
        ("MISO", "34"), ("MOSI", "35"), ("INTn", "36"), ("RSTn", "37"),
        ("NC", "38"), ("NC", "39"), ("NC", "40"), ("NC", "41"), ("NC", "42"),
        ("PMODE2", "43"), ("PMODE1", "44"), ("PMODE0", "45"), ("NC", "46"), ("NC", "47"), ("AGND", "48"),
    ],
}


def _synth_part(role: str, footprint: dict[str, Any], *, mpn: str | None = None, package: str | None = None, pins: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    labels = pins or []
    return {
        "code": f"GEN-{role}",
        "mpn": mpn or EXTRA_ROLE_VALUES.get(role, role),
        "brand": "本地合成接口封装",
        "category": "",
        "package": package or footprint.get("name", role),
        "description": EXTRA_ROLE_VALUES.get(role, role),
        "stock": 0,
        "jlc_class": "synthesized",
        "price": 0.0,
        "footprint": footprint,
        "footprint_source": "synthesized",
        "symbol": {"svg": "", "pins": [{"name": n, "number": num} for n, num in labels]},
        "footprint_svg": "",
        "model_3d": footprint.get("model_3d") or {"uuid": None, "name": footprint.get("name", role)},
        "source": "synthesized",
        "source_label": "本地合成封装/模块接口（引脚定义见 pin_labels，非嘉立创官方封装）",
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }


def _real_part_with_fp(role: str, fp_override: dict[str, Any] | None, pins: list[tuple[str, str]]) -> dict[str, Any]:
    code = _REAL_LCSC_CODES[role]
    base: dict[str, Any] | None = None
    try:
        base = jlc_library.get_part(code)
    except Exception:  # noqa: BLE001
        base = None
    fp = copy.deepcopy(fp_override) if fp_override is not None else copy.deepcopy((base or {}).get("footprint") or {})
    if not fp or len(fp.get("pads") or []) != len(pins) and role not in ("charger_tp4056",):
        # Fall back to a clean package footprint if library footprint pad count is wrong.
        fb = role_fallback_footprint(role)
        if fb:
            fp = fb
    fp_source = "synthesized"
    if fp_override is None and base and base.get("footprint_source") == "jlc_library":
        fp_source = base.get("footprint_source")
    pkg = (base or {}).get("package") or fp.get("name", role)
    return {
        "code": code,
        "mpn": (base or {}).get("mpn") or EXTRA_ROLE_VALUES[role],
        "brand": (base or {}).get("brand") or "",
        "category": (base or {}).get("category") or "",
        "package": pkg,
        "description": (base or {}).get("description") or EXTRA_ROLE_VALUES[role],
        "stock": int((base or {}).get("stock") or 0),
        "jlc_class": (base or {}).get("jlc_class") or "",
        "price": (base or {}).get("price"),
        "footprint": fp,
        "footprint_source": fp_source,
        "symbol": {"svg": (base or {}).get("symbol", {}).get("svg", "") if fp_override is None else "", "pins": [{"name": n, "number": num} for n, num in pins]},
        "footprint_svg": (base or {}).get("footprint_svg", "") if fp_override is None else "",
        "model_3d": fp.get("model_3d") or {"uuid": None, "name": fp.get("name", "")},
        "datasheet": (base or {}).get("datasheet") or "",
        "lcsc_url": (base or {}).get("lcsc_url") or f"https://www.lcsc.com/product-detail/{code}.html",
        "source": "jlc_library",
        "source_label": (base or {}).get("source_label") or "嘉立创 SMT 库真实料号 + 数据手册核对封装焊盘",
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }


def extra_role_part(role: str) -> dict[str, Any] | None:
    """Return an extra role part definition, or None if ``role`` is not an extra role."""
    if role in _CHIP_PINS:
        role_pins = _CHIP_PINS[role]
        fp_override: dict[str, Any] | None = None
        if role == "ina219":
            fp_override = synth_sot23_8()
        elif role == "motor_drv8833":
            fp_override = synth_tssop16()
        elif role == "charger_tp4056":
            fp_override = synth_tp4056()
        part = _real_part_with_fp(role, fp_override, role_pins)
        # Drop placeholder NC pseudo-names from pin_map grouping? Keep them out of pin_map so
        # connect_named never groups unrelated NC pins, while pin_labels still shows per-pad labels.
        pm: dict[str, list[str]] = {}
        for name, num in role_pins:
            if name in ("NC",):
                continue
            pm.setdefault(name, []).append(num)
            up = name.upper().replace(" ", "")
            if up not in pm:
                pm.setdefault(up, [])
            if num not in pm[up]:
                pm[up].append(num)
        part["explicit_pin_map"] = pm
        return part

    if role == "res_120r" or role == "res_12k4" or role == "res_27r" or role == "cap_10n" or role == "cap_2u2" or role == "res_0r1":
        base: dict[str, Any] | None = None
        code = _REAL_LCSC_CODES[role]
        try:
            base = jlc_library.get_part(code)
        except Exception:  # noqa: BLE001
            base = None
        size = "1206" if role == "res_0r1" else "0603"
        fp = (base or {}).get("footprint")
        if not fp or len(fp.get("pads") or []) != 2:
            fp = synth_chip("capacitor" if role.startswith("cap_") else "resistor", size)
        return {
            "code": code,
            "mpn": (base or {}).get("mpn") or role,
            "brand": (base or {}).get("brand") or "",
            "category": (base or {}).get("category") or "",
            "package": (base or {}).get("package") or ("1206" if size == "1206" else "0603"),
            "description": (base or {}).get("description") or EXTRA_ROLE_VALUES[role],
            "stock": int((base or {}).get("stock") or 0),
            "jlc_class": (base or {}).get("jlc_class") or "",
            "price": (base or {}).get("price"),
            "footprint": copy.deepcopy(fp),
            "footprint_source": (base or {}).get("footprint_source") or "synthesized",
            "symbol": {"svg": "", "pins": [{"name": "1", "number": "1"}, {"name": "2", "number": "2"}]},
            "footprint_svg": (base or {}).get("footprint_svg", ""),
            "model_3d": fp.get("model_3d") or {"uuid": None, "name": fp.get("name", "")},
            "source_label": (base or {}).get("source_label") or "",
            "attribution": jlc_library.JLC_ATTRIBUTION,
            "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
        }

    if role == "header_1x4":
        return _synth_part(role, synth_header(4, 1), pins=[("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")])
    if role == "sd_socket":
        return _synth_part(role, synth_tf_socket(), pins=[(k, v) for k, v in (("DAT2", "1"), ("DAT3", "2"), ("CMD", "3"), ("VDD", "4"), ("CLK", "5"), ("GND", "6"), ("DAT0", "7"), ("DAT1", "8"))])
    if role == "dc_terminal":
        return _synth_part(role, synth_dc_terminal(), mpn="DC-IN-2P-5.08", pins=[("VIN", "1"), ("GND", "2")])
    if role == "battery_conn":
        return _synth_part(role, synth_header(2, 1, pitch=2.0), mpn="BAT-CONN-2P-2.0", package="PH-2P-2.0mm", pins=[("BAT+", "1"), ("GND", "2")])
    if role in ("crystal_12m", "crystal_25m"):
        code = "C9002" if role == "crystal_12m" else "C13740"
        base: dict[str, Any] | None = None
        try:
            base = jlc_library.get_part(code)
        except Exception:  # noqa: BLE001
            base = None
        fb = role_fallback_footprint(role) or {}
        pm = {"XIN": ["1"], "GND1": ["2"], "XOUT": ["3"], "GND2": ["4"], "GND": ["2", "4"]}
        return {
            "code": code,
            "mpn": (base or {}).get("mpn") or EXTRA_ROLE_VALUES[role],
            "brand": (base or {}).get("brand") or "",
            "category": (base or {}).get("category") or "",
            "package": (base or {}).get("package") or "SMD3225-4P",
            "description": (base or {}).get("description") or EXTRA_ROLE_VALUES[role],
            "stock": int((base or {}).get("stock") or 0),
            "jlc_class": (base or {}).get("jlc_class") or "",
            "price": (base or {}).get("price"),
            "footprint": copy.deepcopy(fb),
            "footprint_source": "synthesized",
            "symbol": {"svg": "", "pins": [{"name": "XIN", "number": "1"}, {"name": "GND1", "number": "2"}, {"name": "XOUT", "number": "3"}, {"name": "GND2", "number": "4"}]},
            "footprint_svg": "",
            "model_3d": fb.get("model_3d") or {"uuid": None, "name": fb.get("name", "")},
            "explicit_pin_map": pm,
            "datasheet": (base or {}).get("datasheet") or "",
            "lcsc_url": (base or {}).get("lcsc_url") or f"https://www.lcsc.com/product-detail/{code}.html",
            "source_label": "嘉立创真实晶振料号 + 合成 SMD3225-4P 焊盘封装（脚位按 1=XIN/3=XOUT 标注）",
            "attribution": jlc_library.JLC_ATTRIBUTION,
            "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
        }
    return None


def build_pin_labels(comp: dict[str, Any]) -> dict[str, str]:
    """Map every pad number of a component to a readable pin name (best effort)."""
    labels: dict[str, str] = {}
    overrides = comp.get("pin_labels") or {}
    for k, v in overrides.items():
        if v is not None and str(v).strip():
            labels[str(k)] = str(v).strip()
    rev: dict[str, list[str]] = {}
    for name, nums in (comp.get("pin_map") or {}).items():
        for n in nums or []:
            rev.setdefault(str(n), []).append(str(name))
    for pad in (comp.get("footprint") or {}).get("pads") or []:
        num = str(pad.get("num"))
        if num in labels:
            continue
        candidates = rev.get(num) or []
        # Prefer descriptive names over pure numeric / single-letter fallback duplicates.
        descriptive = [c for c in candidates if not c.isdigit() and c not in ("A", "B") and len(c) > 1]
        pick = (descriptive[0] if descriptive else (candidates[0] if candidates else num))
        labels[num] = pick
    return labels


def extra_pin_fallbacks() -> dict[str, dict[str, str]]:
    return dict(ROLE_PIN_FALLBACKS)
