"""Natural-language command -> PCB board specification.

The parser is deterministic (rule based) and can optionally be refined by the
configured AI Agent API (OpenAI compatible).  If the AI call fails the local
parse result is used and the source is reported honestly.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import Counter, OrderedDict
from typing import Any

from .layers import normalize_layers

COLOR_MAP = {
    "绿色": ("green", "#1f6b4a"),
    "绿油": ("green", "#1f6b4a"),
    "green": ("green", "#1f6b4a"),
    "黑色": ("black", "#16181a"),
    "黑油": ("black", "#16181a"),
    "black": ("black", "#16181a"),
    "蓝色": ("blue", "#1f4e8c"),
    "蓝油": ("blue", "#1f4e8c"),
    "blue": ("blue", "#1f4e8c"),
    "红色": ("red", "#a3322a"),
    "红油": ("red", "#a3322a"),
    "red": ("red", "#a3322a"),
    "紫色": ("purple", "#5b3a8c"),
    "紫油": ("purple", "#5b3a8c"),
    "purple": ("purple", "#5b3a8c"),
    "白色": ("white", "#e8e6df"),
    "white": ("white", "#e8e6df"),
    "黄色": ("yellow", "#c9a227"),
    "yellow": ("yellow", "#c9a227"),
}

MCU_INFO = {
    "mcu_stm32": {"mpn": "STM32F103C8T6", "family": "STM32F103", "label": "STM32F103C8T6 (LQFP-48, ARM Cortex-M3)"},
    "mcu_atmega": {"mpn": "ATMEGA328P-AU", "family": "ATmega328P", "label": "ATmega328P-AU (TQFP-32, AVR)"},
    "mcu_esp32c3": {"mpn": "ESP32-C3-MINI-1-N4", "family": "ESP32-C3", "label": "ESP32-C3-MINI-1-N4 (Wi-Fi/BLE, RISC-V)"},
    "mcu_rp2040": {"mpn": "RP2040", "family": "RP2040", "label": "RP2040 (LQFN-56, 双核 Cortex-M0+)"},
}

ROUTE_STRATEGIES = (
    "fast", "balanced", "quality", "dense", "lowvia", "length", "extreme",
    "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu",
    "aco", "rl", "ils", "swarm", "beam", "hybrid",
)

# Keyword → strategy id, in priority order.  Also used to detect fields the
# user explicitly pinned so AI enrichment never overrides them.
_STRATEGY_KEYWORD_RULES: tuple[tuple[str, str], ...] = (
    (r"快速|fast|尽快", "fast"),
    (r"超强|最强|极致|极限|深度优化|extreme|全力", "extreme"),
    (r"遗传|进化|evolution|genetic", "evolution"),
    (r"禁忌|tabu", "tabu"),
    (r"协商|拥塞|negotiat", "negotiated"),
    (r"曼哈顿|横平竖直|正交布线|manhattan", "manhattan"),
    (r"少拐角|最少拐角|拐角最少|lowbend|min[- ]?bend", "lowbend"),
    (r"电源优先|功耗优先|大电流优先|power[- ]?first", "power"),
    (r"蚁群|信息素|ant[- ]?colony|\baco\b", "aco"),
    (r"强化学习|q[- ]?learning|reinforcement|\brl\b", "rl"),
    (r"迭代局部|局部搜索|\bils\b", "ils"),
    (r"粒子群|群体智能|swarm|\bpso\b", "swarm"),
    (r"束搜索|beam", "beam"),
    (r"混合策略|混合布线|组合策略|hybrid", "hybrid"),
    (r"少过孔|最少过孔|低过孔|lowvia|via[- ]?min", "lowvia"),
    (r"最短线长|线长优先|长度优先|等长|length", "length"),
    (r"高质量|精细|quality|精品", "quality"),
    (r"高密度|dense|紧凑|密", "dense"),
)


def _detect_strategy(low: str) -> str | None:
    for pattern, name in _STRATEGY_KEYWORD_RULES:
        if re.search(pattern, low):
            return name
    return None


def recommend_strategy(spec: dict[str, Any]) -> tuple[str, str]:
    """Deterministic complexity-based routing strategy recommendation.

    Scores board complexity from layer count and enabled peripherals, then maps
    the score band to a strategy whose runtime matches the complexity.
    """
    layers = normalize_layers(spec.get("layers") or 2)
    f = spec.get("features") or {}
    score = 0
    if layers >= 4:
        score += 1
    if layers >= 6:
        score += 1
    for k in ("usb_uart", "flash", "eeprom", "display_header", "uart_header", "buzzer",
              "can_bus", "rs485", "ethernet_w5500", "charger", "motor_driver", "sd_card"):
        if f.get(k):
            score += 1
    score += len(f.get("sensors") or [])
    if int(f.get("leds") or 0) >= 4:
        score += 1
    if int(f.get("rgb") or 0) > 0:
        score += 1
    if int(f.get("headers") or 0) >= 2:
        score += 1
    if f.get("rich"):
        score += 1
    if score <= 2:
        return "fast", "外设少、网络规模小（复杂度评分低），快速加权 A* 足够"
    if score <= 5:
        return "balanced", "中等复杂度，均衡多起点重启策略性价比高"
    if score <= 8:
        return "quality", "外设较多，阻挡感知拆线重布 + 退火排序提升布通率"
    if layers >= 6:
        return "hybrid", f"高复杂度 + {layers} 层多层板，协商拥塞 + 遗传进化组合优化"
    return "extreme", f"高复杂度（复杂外设组合），3 态转向 A* + 深度排序搜索"


def _search(pattern: str, text: str, flags: int = re.I) -> re.Match[str] | None:
    return re.search(pattern, text, flags)


def _first_number(text: str) -> int | None:
    m = re.search(r"(\d+)", text or "")
    return int(m.group(1)) if m else None


def _compute_default_size(features: dict[str, Any]) -> tuple[float, float]:
    """Estimate a practical board outline from the requested feature set.

    More peripherals need more placement area; the design builder still
    auto-expands the outline when the spiral placer cannot fit everything.
    """
    w, h = 85.0, 60.0
    sensors = features.get("sensors") or ([features["sensor"]] if features.get("sensor") else [])
    if sensors:
        w += 10.0 + 5.0 * (len(sensors) - 1)
    headers = int(features.get("headers", 0) or 0)
    if headers >= 2:
        w += 12.0 + 4.0 * (headers - 2)
    rgb = int(features.get("rgb", 0) or 0)
    if rgb > 0:
        h += 6.0 + (3.0 if rgb > 4 else 0.0)
    if features.get("flash"):
        w += 4.0
    if features.get("eeprom"):
        w += 2.0
    if features.get("buzzer"):
        w += 6.0
    if features.get("usb_uart"):
        w += 6.0
    if features.get("display_header"):
        w += 5.0
    if features.get("uart_header"):
        w += 4.0
    buttons = int(features.get("buttons", 0) or 0)
    if buttons > 2:
        w += 3.0 * (buttons - 2)
    if features.get("mcu") == "mcu_esp32c3":
        w += 8.0
        h += 4.0
    if features.get("mcu") == "mcu_rp2040":
        w += 10.0
        h += 6.0
    for key, dw, dh in (
        ("can_bus", 6.0, 0.0), ("rs485", 6.0, 0.0), ("ethernet_w5500", 24.0, 10.0),
        ("charger", 10.0, 6.0), ("motor_driver", 12.0, 4.0), ("ina219", 6.0, 0.0),
        ("oled", 5.0, 0.0), ("sd_card", 8.0, 6.0), ("imu", 5.0, 0.0),
        ("gps", 6.0, 4.0), ("dc_input", 6.0, 2.0),
    ):
        if features.get(key):
            w += dw
            h += dh
    if features.get("test_points"):
        h += 2.0
    return w, h


def parse_prompt_local(prompt: str) -> dict[str, Any]:
    """Deterministic rule-based interpretation of a Chinese/English board request.

    Supports a "rich" preset triggered by words such as 全功能 / 旗舰 / 复杂 /
    物联网 / 数据采集, which turns on the full peripheral set (USB-C + USB-UART,
    dual I2C sensors, SPI Flash, EEPROM, display header, UART header, RGB,
    buzzer, extra keys and GPIO headers).
    """
    text = (prompt or "").strip()
    low = text.lower()
    notes: list[str] = []
    warnings: list[str] = []
    features: dict[str, Any] = {}

    rich = bool(re.search(
        r"全功能|旗舰|复杂|丰富|高配|豪华|全配|尽可能多|越多越好|全外设|实验平台|综合开发|"
        r"物联网|网关|数据采集|all[- ]?in[- ]?one|flagship|complex|rich",
        low,
    ))

    # --- MCU -------------------------------------------------------------
    if re.search(r"rp[- ]?2040|树莓派.*(?:pico|mcu)|\bpico\b", low):
        mcu = "mcu_rp2040"
        notes.append("主控：RP2040（双核 Cortex-M0+，LQFN-56，需外挂 QSPI Flash 启动）")
    elif re.search(r"esp32|esp-?c3|wifi|wi-fi|无线|蓝牙|ble|物联网|\biot\b", low):
        mcu = "mcu_esp32c3"
        notes.append("主控：ESP32-C3-MINI-1-N4（RISC-V，Wi-Fi + BLE 5.0，内置 USB Serial/JTAG）")
    elif re.search(r"atmega|avr|arduino|328p|mega328", low):
        mcu = "mcu_atmega"
        notes.append("主控：ATmega328P-AU（AVR，TQFP-32）")
    else:
        mcu = "mcu_stm32"
        if re.search(r"stm32|stm|f103|cortex|mcu|单片机|主控", low):
            notes.append("主控：STM32F103C8T6（ARM Cortex-M3，LQFP-48）")
        else:
            notes.append("未指定主控，默认采用 STM32F103C8T6 最小系统")

    # --- Board size --------------------------------------------------------
    size_auto = True
    width_mm: float | None = None
    height_mm: float | None = None
    m = _search(r"(\d+(?:\.\d+)?)\s*(?:mm|毫米)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?", text)
    if not m:
        m = _search(r"(?:长|width)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?\s*(?:宽|高|height|depth)?\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?", text)
    if m:
        width_mm, height_mm = float(m.group(1)), float(m.group(2))
        if width_mm >= height_mm:
            size_auto = False
            notes.append(f"板框尺寸：{width_mm:g} × {height_mm:g} mm")
        else:
            width_mm, height_mm = height_mm, width_mm
            size_auto = False
            notes.append(f"板框尺寸：{width_mm:g} × {height_mm:g} mm")
        if width_mm < 40 or height_mm < 30:
            warnings.append("板框偏小，放置不下时工程会自动外扩并记录调整项")

    # --- Layers ------------------------------------------------------------
    layers = 2
    m = _search(r"(\d+)\s*层", text)
    if m:
        layers = normalize_layers(int(m.group(1)))
        notes.append(f"层数：{layers} 层板（支持 2/4/6/8 层）")
    elif re.search(r"双层|双面|two[- ]layer|2[- ]layer", low):
        layers = 2
        notes.append("层数：2 层板")
    elif re.search(r"四层|four[- ]layer|4[- ]?layer", low):
        layers = 4
        notes.append("层数：4 层板")
    elif re.search(r"六层|six[- ]layer|6[- ]?layer", low):
        layers = 6
        notes.append("层数：6 层板")
    elif re.search(r"八层|eight[- ]layer|8[- ]?layer", low):
        layers = 8
        notes.append("层数：8 层板")

    thickness = 1.6
    m = _search(r"(?:板厚|厚度|thickness)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?", text)
    if m:
        thickness = float(m.group(1))
        notes.append(f"板厚：{thickness:g} mm")

    copper_oz = 1.0
    m = _search(r"(\d+(?:\.\d+)?)\s*oz", low)
    if m:
        copper_oz = float(m.group(1))
        notes.append(f"铜厚：{copper_oz:g} oz")

    color_name, color_hex = "green", "#1f6b4a"
    for key, (cname, chex) in COLOR_MAP.items():
        if key in low:
            color_name, color_hex = cname, chex
            notes.append(f"阻焊颜色：{cname}")
            break

    surface = "HASL"
    if re.search(r"沉金|enig|gold", low):
        surface = "ENIG"
        notes.append("表面处理：沉金 ENIG")

    # --- Features ----------------------------------------------------------
    usb_c = True
    no_usb = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(usb|type[- ]?c|typec|c口)", low))
    if no_usb:
        usb_c = False
        notes.append("不包含 USB Type-C 接口")
    elif re.search(r"usb|type[- ]?c|typec|c口", low):
        notes.append("USB Type-C 接口：16P 供电 + USB 2.0 数据")
    elif rich:
        notes.append("全功能配置：USB Type-C 接口")

    # USB-UART bridge (CH340C / CP2102N) and optional UART header.
    no_uart = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(usb\s*转\s*串口|usb-?uart|串口|uart|ch340|cp2102)", low))
    uart_chip = "cp2102" if "cp2102" in low else "ch340c"
    usb_uart = False
    uart_header = False
    if not no_uart:
        if re.search(r"usb\s*转\s*串口|usb-?uart|ch340|cp2102|串口下载|串口调试|usb\s*串口", low):
            usb_uart = True
        elif re.search(r"串口|uart", low):
            usb_uart = True
        if re.search(r"串口排针|uart\s*排针|串口引出|uart\s*header|串口接口|uart\s*接口|扩展串口|串口扩展", low):
            uart_header = True
        if rich:
            usb_uart = True
            uart_header = True
    if usb_uart:
        usb_c = True
        notes.append(f"USB 转串口：{'CP2102N' if uart_chip == 'cp2102' else 'CH340C'}（USB D+/D- → UART TX/RX，与 MCU 交叉连接）")
    if uart_header:
        notes.append("UART 扩展排针：1×6（+3V3 / GND / TX / RX / +5V / GND）")

    # LEDs.
    leds = 2
    leds_explicit = False
    m = _search(r"(\d+)\s*(?:颗|个|路)\s*(?:led|灯|指示灯)", low) or _search(r"(?:led|指示灯|灯)\s*(?:[×x*]|[:：])?\s*(\d+)\s*(?:颗|个|路)?", low)
    if m:
        leds = max(1, min(12, int(m.group(1))))
        leds_explicit = True
    if rich and not leds_explicit:
        leds = 4
    if re.search(r"流水灯|呼吸灯|状态灯|指示灯|led|灯", low) or rich:
        notes.append(f"用户 LED：{leds} 路 + 1 路电源指示")
    else:
        notes.append(f"默认配置 {leds} 路用户 LED + 电源指示灯")

    # Buttons.
    buttons = 2
    buttons_explicit = False
    m = _search(r"(\d+)\s*(?:个|颗)?\s*(?:按键|按钮|button)", low)
    if m:
        buttons = max(0, min(6, int(m.group(1))))
        buttons_explicit = True
    if re.search(r"(不要|无|去掉)\s*(按键|按钮)", low):
        buttons = 0
    elif rich and (not buttons_explicit or buttons < 4):
        buttons = 4
    notes.append(f"轻触按键：{buttons} 个" + ("（复位 / BOOT）" if mcu == "mcu_stm32" and buttons >= 2 else "（复位 / 功能）" if buttons >= 2 else "（复位）" if buttons == 1 else ""))

    # GPIO headers.
    headers = 1
    headers_explicit = False
    if re.search(r"(不要|无|去掉)\s*排针", low):
        headers = 0
    else:
        if re.search(r"四排|四组|4\s*组?排针", low):
            headers = 4
            headers_explicit = True
        elif re.search(r"三排|三组|3\s*组?排针", low):
            headers = 3
            headers_explicit = True
        elif re.search(r"双排|两排|2\s*个?排针|两组|2\s*组", low) or re.search(r"两个?排针", low):
            headers = 2
            headers_explicit = True
        if rich and not headers_explicit:
            headers = 2
        if re.search(r"排针|gpio|引出|扩展|header|io口|引脚", low) or rich:
            notes.append(f"GPIO 引出排针：{headers} 组 1×8（2.54mm）")

    swd = mcu in ("mcu_stm32", "mcu_rp2040")
    if re.search(r"(不要|无|去掉)\s*swd", low):
        swd = False
    if swd:
        notes.append("SWD 调试下载口：2×5 排针")

    crystal = True
    if mcu == "mcu_esp32c3":
        crystal = False
        notes.append("ESP32-C3 内置晶振与 USB Serial/JTAG，无需外部晶振与 SWD")
    elif re.search(r"(不要|无|去掉|内部)\s*(晶振|crystal|时钟)", low):
        crystal = False
        notes.append("不使用外部晶振（内部 RC 时钟）")
    elif mcu == "mcu_stm32":
        notes.append("外部晶振：8 MHz + 22pF 负载电容（USB 时钟需要）")
    elif mcu == "mcu_rp2040":
        notes.append("外部晶振：12 MHz + 22pF 负载电容（RP2040 USB 时钟需要）")
    else:
        notes.append("外部晶振：16 MHz + 22pF 负载电容")

    # I2C / SPI peripherals.  Multiple I2C sensors can coexist on one bus.
    no_sensor = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(传感器|sensor|i2c|iic)", low))
    sensors: list[str] = []
    if not no_sensor:
        if re.search(r"aht20|温湿度|温湿|温感|湿度|temperature|humidity", low):
            sensors.append("sensor_aht20")
        if re.search(r"bh1750|光照|光强|lux|light sensor", low):
            sensors.append("sensor_bh1750")
        if not sensors and re.search(r"i2c|iic|传感器|sensor", low):
            sensors.append("sensor_aht20")
        if rich and not sensors:
            sensors = ["sensor_aht20", "sensor_bh1750"]
    for role in sensors:
        if role == "sensor_aht20":
            notes.append("I2C 传感器：AHT20 温湿度传感器")
        else:
            notes.append("I2C 传感器：BH1750FVI 光照强度传感器")

    display_header = bool(re.search(r"oled|屏幕|显示屏|lcd|墨水屏|显示模块|i2c\s*屏|display", low))
    if re.search(r"(不要|无需|不需要|去掉|无)\s*(屏幕|显示屏|oled|lcd|显示)", low):
        display_header = False
    if rich and not display_header:
        display_header = True
    oled = bool(re.search(r"oled", low)) and not re.search(r"(不要|无需|不需要|去掉|无)\s*(oled|屏幕|显示屏)", low)
    if oled:
        notes.append("OLED 显示模块接口：1×4 排针（GND / VCC / SCL / SDA）")
    elif display_header:
        notes.append("I2C 显示模块接口：1×6 排针（+3V3 / GND / SCL / SDA / RST / INT）")

    no_flash = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(flash|外部存储|nor flash)", low))
    flash = bool(re.search(r"w25q|spi\s*flash|flash|外部存储|nor flash", low))
    if mcu == "mcu_rp2040" and not no_flash:
        flash = True  # RP2040 has no internal flash: QSPI boot flash is required hardware.
    if rich and not no_flash:
        flash = True
    if flash:
        notes.append("QSPI NOR Flash：W25Q64JVSSIQ（8 MB，RP2040 专用 QSPI 脚位）" if mcu == "mcu_rp2040" else "SPI Flash：W25Q64JVSSIQ（8 MB）")
    no_eeprom = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(eeprom|at24c)", low))
    eeprom = bool(re.search(r"eeprom|at24c", low))
    if rich and not no_eeprom:
        eeprom = True
    if eeprom:
        notes.append("I2C EEPROM：AT24C02C（2 Kbit）")

    rgb = 0
    rgb_explicit = False
    m = _search(r"(?:ws2812|rgb|彩灯|幻彩|灯珠)[^0-9]{0,6}(\d+)", low) or _search(r"(\d+)\s*(?:颗|个)\s*(?:ws2812|rgb|彩灯|灯珠)", low)
    if m:
        rgb = max(1, min(16, int(m.group(1))))
        rgb_explicit = True
    elif re.search(r"ws2812|rgb|彩灯|幻彩|灯珠", low):
        rgb = 2
        rgb_explicit = True
    if rich and not rgb_explicit:
        rgb = 4
    if rgb:
        notes.append(f"可寻址 RGB 灯珠：{rgb} 颗 WS2812（5V 供电，单线串接）")

    no_buzzer = bool(re.search(r"(不要|无需|不需要|去掉|无)\s*(蜂鸣器|buzzer|喇叭)", low))
    buzzer = bool(re.search(r"蜂鸣器|buzzer|报警|喇叭", low))
    if rich and not no_buzzer:
        buzzer = True
    if buzzer:
        notes.append("蜂鸣器：MLT-8530（SOT/无源，2N7002 驱动）")

    mounting_holes = 4
    if re.search(r"(不要|无|去掉)\s*(安装孔|定位孔|固定孔)", low):
        mounting_holes = 0
    else:
        m = _search(r"(\d+)\s*(?:个|颗)?\s*(?:安装孔|定位孔|固定孔|mounting)", low)
        if m:
            mounting_holes = max(0, min(4, int(m.group(1))))
        if re.search(r"安装孔|定位孔|固定孔|mounting|m3", low):
            notes.append(f"机械安装孔：{mounting_holes} × M3（3.2 mm 非金属化孔）")

    # --- Extended industrial / power / communication modules -----------------
    def _neg(pattern: str) -> bool:
        return bool(re.search(r"(?:不要|无需|不需要|去掉|无)\s*(?:" + pattern + r")", low))

    can_bus = (bool(re.search(r"can\s*总线|can_bus|sn65hvd230|tja1051|canopen", low)) or bool(re.search(r"\bCAN\b", text))) and not _neg(r"can")
    rs485 = bool(re.search(r"rs[- ]?485|485\s*(?:通信|总线|接口)|sp3485|max485|modbus", low)) and not _neg(r"rs[- ]?485|485")
    eth_w5500 = bool(re.search(r"以太网|ethernet|w5500|网口|rj45", low)) and not _neg(r"以太网|ethernet|w5500|网口")
    charger = bool(re.search(r"tp4056|锂电.*充电|电池充电|充电管理|锂电池充电|锂电池接口", low)) and not _neg(r"充电|tp4056")
    motor_driver = bool(re.search(r"电机驱动|drv8833|直流电机|马达驱动|电机控制", low)) and not _neg(r"电机|马达")
    ina219 = bool(re.search(r"ina219|电流检测|功率监测|功耗监测|电流监测", low)) and not _neg(r"电流|功率")
    sd_card = bool(re.search(r"sd\s*卡|tf\s*卡|micro\s*sd|存储卡|tf卡座", low)) and not _neg(r"sd\s*卡|tf\s*卡|存储卡")
    imu = bool(re.search(r"mpu[- ]?6050|陀螺仪|加速度计|\bimu\b|姿态传感器|六轴", low)) and not _neg(r"陀螺仪|加速度计|imu")
    gps = bool(re.search(r"\bgps\b|\bgnss\b|北斗|定位模块|neo-?6|atgm336", low)) and not _neg(r"gps|gnss|定位")
    dc_input = bool(re.search(r"dc\s*输入|直流输入|外部供电端子|电源端子|外接电源|dc\s*电源", low)) and not _neg(r"dc\s*输入|电源端子|直流输入")

    test_points = 0
    m_tp = _search(r"(\d+)\s*(?:个|颗|只)?\s*(?:测试点|test\s*points?)", low)
    if _neg(r"\d*\s*测试点"):
        test_points = 0
    elif m_tp:
        test_points = max(1, min(16, int(m_tp.group(1))))
    elif re.search(r"测试点|test\s*points?", low):
        test_points = 4

    pin_map: dict[str, str] = {}
    for m_pm in re.finditer(r"([A-Za-z_][A-Za-z0-9_]{1,31})\s*[=＝]\s*((?:P[A-Z]|GPIO|IO)\d+)", text, flags=re.I):
        pin_map[m_pm.group(1)] = m_pm.group(2).upper()

    for flag_on, label in (
        (can_bus, "CAN 总线收发：SN65HVD230（含 120Ω 终端与斜率电阻）"),
        (rs485, "RS-485 收发：SP3485（3.3V，DE//RE 联动 + 120Ω 终端）"),
        (eth_w5500, "以太网：W5500（SPI 独立片选 ETH_CS，25MHz 晶振，需外接网络变压器模块）"),
        (charger, "锂电池充电：TP4056（约 545mA，状态 LED + 电池电压分压检测）"),
        (motor_driver, "双路直流电机驱动：DRV8833（VCP/VINT 旁路完整）"),
        (ina219, "电流/功率监测：INA219 + 0.1Ω 采样电阻"),
        (sd_card, "TF/MicroSD 卡座（SPI 模式，独立 SD_CS，CMD/DAT 上拉）"),
        (imu, "IMU 姿态传感器接口：MPU-6050 I2C 模块排针 + INT"),
        (gps, "GNSS/GPS 模块接口（TX/RX/PPS 1×6 排针）"),
        (dc_input, "外部 DC 电源输入端子（SS34 防反接保护）"),
    ):
        if flag_on:
            notes.append(label)
    if test_points:
        notes.append(f"SMD 测试点：{test_points} 个（电源/地/关键总线，不计入 SMT 贴片 BOM）")
    if pin_map:
        notes.append("用户指定引脚映射：" + "、".join(f"{k}={v}" for k, v in list(pin_map.items())[:6]))

    # --- Routing / rules ---------------------------------------------------
    strategy = "balanced"
    detected_strategy = _detect_strategy(low)
    if detected_strategy:
        strategy = detected_strategy
    elif rich and re.search(r"复杂|全功能|旗舰", low):
        strategy = "extreme"
        notes.append("复杂板默认采用 extreme 策略（转向惩罚 + 阻挡感知拆线重布 + 退火排序）")

    min_trace = 0.2
    m = _search(r"(?:线宽|trace\s*width|走线宽度?)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?", text)
    if m:
        min_trace = max(0.1, min(2.0, float(m.group(1))))
        notes.append(f"最小线宽：{min_trace:g} mm")
    clearance = 0.2
    m = _search(r"(?:间距|安全间距|clearance)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)?", text)
    if m:
        clearance = max(0.1, min(1.5, float(m.group(1))))
        notes.append(f"最小间距：{clearance:g} mm")
    power_width = 0.3
    if re.search(r"加粗电源|粗电源|电源线加粗|thick power", low):
        power_width = 0.4
        notes.append("电源/地走线加粗至 0.4 mm")

    grid_mm = 0.25
    if mcu == "mcu_rp2040":
        # RP2040 is 0.4 mm pitch LQFN-56 with 0.2 mm pad width. A 0.15 mm trace and
        # 0.1 mm clearance (JLC standard 4 mil space capability) plus 0.2 mm routing
        # grid (exact submultiple of 0.4 mm pitch) are required to fan out LQFN-56
        # without violating adjacent-pad clearance. Only applied when the user
        # did not explicitly specify trace width / clearance numbers.
        if not _search(r"(?:线宽|trace\s*width|走线宽度?)\s*[:：]?\s*(\d+(?:\.\d+)?)", text):
            min_trace = 0.15
        if not _search(r"(?:间距|安全间距|clearance)\s*[:：]?\s*(\d+(?:\.\d+)?)", text):
            clearance = 0.1
        if not re.search(r"加粗电源|粗电源", low):
            power_width = 0.25
        grid_mm = 0.2
        notes.append("细间距扇出规则：0.15mm 线宽 / 0.10mm 间距 / 0.2mm 网格（适配 LQFN-56 0.4mm 脚距，嘉立创 4mil 工艺能力内）")
    elif rich or (can_bus or rs485 or eth_w5500 or charger or motor_driver
                  or ina219 or oled or sd_card or imu or gps or dc_input):
        # Dense multi-peripheral boards: 0.5 mm-pitch LQFP MCU power pins cannot be
        # escaped when a 0.3 mm power trace with 0.2 mm clearance is used (halo margin
        # 0.3501 mm > 0.35 mm pad-edge-to-axis gap). Relax defaults to JLC's standard
        # 0.15 mm (6 mil) clearance and 0.25 mm power trace unless user specified them.
        user_clear = _search(r"(?:间距|安全间距|clearance)\s*[:：]?\s*(\d+(?:\.\d+)?)", text)
        user_pwr = re.search(r"加粗电源|粗电源|电源线加粗|thick power", low)
        changed = False
        if not user_clear:
            clearance = 0.15
            changed = True
        if not user_pwr:
            power_width = 0.25
            changed = True
        if changed:
            notes.append("复杂外设板默认细间距工艺：0.15mm 间距 / 0.25mm 电源线宽（保障 LQFP 电源脚扇出，符合嘉立创 6mil 工艺）")

    # --- Title -------------------------------------------------------------
    title = ""
    m = _search(r"(?:名称|名字|工程名|项目名|name)\s*[:：]\s*([^\s，,。；;]{1,24})", text)
    if m:
        title = m.group(1)
    if not title:
        if mcu == "mcu_rp2040":
            title = "RP2040 综合工业开发板" if (rich or eth_w5500) else "RP2040 高性能开发板"
        elif mcu == "mcu_esp32c3":
            title = "ESP32-C3 全功能物联网开发板" if rich else "ESP32-C3 物联网开发板"
        elif sensors and len(sensors) > 1:
            title = "多传感器数据采集板"
        elif sensors and sensors[0] == "sensor_aht20":
            title = "I2C 温湿度采集板"
        elif sensors and sensors[0] == "sensor_bh1750":
            title = "I2C 光照传感器板"
        elif rich:
            title = "全功能 STM32 综合开发板"
        elif buzzer and rgb:
            title = "声光提示控制板"
        elif rgb:
            title = "WS2812 灯效控制板"
        elif flash or eeprom:
            title = "带存储的 MCU 扩展板"
        elif headers >= 2:
            title = "MCU GPIO 扩展板"
        elif mcu == "mcu_atmega":
            title = "ATmega328P 最小系统板"
        else:
            title = "STM32F103 最小系统板"

    features = {
        "mcu": mcu,
        "usb_c": usb_c,
        "usb_uart": usb_uart,
        "uart_chip": uart_chip,
        "uart_header": uart_header,
        "leds": leds,
        "buttons": buttons,
        "headers": headers,
        "swd": swd,
        "crystal": crystal,
        "sensor": sensors[0] if sensors else None,
        "sensors": sensors,
        "display_header": display_header,
        "flash": flash,
        "eeprom": eeprom,
        "rgb": rgb,
        "buzzer": buzzer,
        "mounting_holes": mounting_holes,
        "rich": rich,
        "can_bus": can_bus,
        "rs485": rs485,
        "ethernet_w5500": eth_w5500,
        "charger": charger,
        "motor_driver": motor_driver,
        "ina219": ina219,
        "oled": oled,
        "sd_card": sd_card,
        "imu": imu,
        "gps": gps,
        "dc_input": dc_input,
        "test_points": test_points,
    }
    auto_w, auto_h = _compute_default_size(features)
    recommended_strategy, strategy_reason = recommend_strategy({"layers": layers, "features": features})
    if not detected_strategy and re.search(r"自动(?:选择)?(?:布线)?策略|推荐策略|智能策略|auto(?:matic)?[- ]?strategy", low):
        strategy = recommended_strategy
        notes.append(f"智能策略推荐：{recommended_strategy}（{strategy_reason}）")

    return {
        "title": title[:32],
        "prompt": prompt,
        "mcu": mcu,
        "width_mm": width_mm if width_mm is not None else auto_w,
        "height_mm": height_mm if height_mm is not None else auto_h,
        "size_auto": size_auto,
        "layers": layers,
        "thickness_mm": thickness,
        "copper_oz": copper_oz,
        "solder_mask_color": color_name,
        "solder_mask_hex": color_hex,
        "surface_finish": surface,
        "features": features,
        "min_trace_mm": min_trace,
        "min_clearance_mm": clearance,
        "signal_width_mm": max(0.1 if grid_mm == 0.2 else 0.2, min_trace),
        "power_width_mm": max(power_width, min_trace),
        "via_diameter_mm": 0.5 if grid_mm == 0.2 else 0.6,
        "via_drill_mm": 0.25 if grid_mm == 0.2 else 0.3,
        "edge_clearance_mm": 0.5,
        "route_strategy": strategy,
        "recommended_strategy": recommended_strategy,
        "strategy_reason": strategy_reason,
        "grid_mm": grid_mm,
        "chamfer": True,
        "pin_map": pin_map,
        "placement_optimize": True,
        "notes": notes,
        "warnings": warnings,
        "parse_source": "local_rules",
        "parse_model": None,
        "ai_error": None,
    }


AI_SPEC_SYSTEM_PROMPT = """你是 PCB 工程需求分析助手。把用户的自然语言硬件需求解析为严格的 JSON 规格，只输出 JSON，不要解释。
JSON 字段：
- title: 简短中文工程名（<=20字）
- mcu: "mcu_stm32" | "mcu_atmega" | "mcu_esp32c3" | "mcu_rp2040"
- width_mm, height_mm: 板框尺寸毫米数（数字）
- layers: 2、4、6 或 8（多层板内层会参与自动布线，过孔为通孔）
- thickness_mm: 板厚（默认 1.6）
- copper_oz: 铜厚盎司（默认 1）
- solder_mask_color: "green"|"black"|"blue"|"red"|"purple"|"white"|"yellow"
- surface_finish: "HASL"|"ENIG"
- features: {usb_c: bool, usb_uart: bool, uart_chip: "ch340c"|"cp2102", uart_header: bool, leds: 0-12, buttons: 0-6, headers: 0-4, swd: bool, crystal: bool, sensor: null|"sensor_aht20"|"sensor_bh1750", sensors: ["sensor_aht20"|"sensor_bh1750"], display_header: bool, flash: bool, eeprom: bool, rgb: 0-16, buzzer: bool, mounting_holes: 0-4, can_bus: bool, rs485: bool, ethernet_w5500: bool, charger: bool, motor_driver: bool, ina219: bool, oled: bool, sd_card: bool, imu: bool, gps: bool, dc_input: bool, test_points: 0-16}
- pin_map: 可选，对象 {信号网络名: MCU焊盘名或编号}，例如 {"I2C_SDA": "PB7", "SPI_CS": "PA4"}，仅当用户明确指定引脚时填写
- min_trace_mm, min_clearance_mm, power_width_mm: 数字（毫米）
- route_strategy: "fast"|"balanced"|"quality"|"dense"|"lowvia"|"length"|"extreme"|"power"|"manhattan"|"lowbend"|"negotiated"|"evolution"|"tabu"|"aco"|"rl"|"ils"|"swarm"|"beam"|"hybrid"
- notes: 字符串数组，中文说明你的解析要点
硬性规则：
1. 只输出一个 JSON 对象，不要 Markdown 代码块、不要注释、不要多余文字。
2. explicit_user_fields 中列出的字段是用户在指令里明确写明的约束，必须与 rule_based_draft 保持一致，不要改动。
3. 只填你能确定的字段；不确定的字段不要输出。"""


# In-process cache of validated raw AI dicts: prompt+model -> (dict, model).
_AI_SPEC_CACHE: "OrderedDict[str, tuple[dict[str, Any], str]]" = OrderedDict()
_AI_SPEC_CACHE_MAX = 64


def clear_ai_spec_cache() -> None:
    """Clear the in-process AI spec cache (used by tests and manual refresh)."""
    _AI_SPEC_CACHE.clear()


def _ai_cache_enabled() -> bool:
    return os.getenv("AI_SPEC_CACHE", "1").strip().lower() not in ("0", "false", "off", "no")


def _explicit_constraints(prompt: str) -> set[str]:
    """Return spec paths (e.g. ``layers`` or ``features.leds``) the user explicitly stated."""
    text = (prompt or "").strip()
    low = text.lower()
    out: set[str] = set()
    if _search(r"\d+(?:\.\d+)?\s*(?:mm|毫米)?\s*[x×*]\s*\d+(?:\.\d+)?", text) or _search(
        r"(?:长|width)\s*[:：]?\s*\d", text
    ):
        out.update({"width_mm", "height_mm"})
    if _search(r"\d+\s*层", text) or re.search(
        r"双层|双面|四层|六层|八层|two[- ]layer|four[- ]layer|six[- ]layer|eight[- ]layer", low
    ):
        out.add("layers")
    if _search(r"(?:板厚|厚度|thickness)\s*[:：]?\s*\d", text):
        out.add("thickness_mm")
    if _search(r"\d+(?:\.\d+)?\s*oz", low):
        out.add("copper_oz")
    if any(k in low for k in COLOR_MAP):
        out.add("solder_mask_color")
    if re.search(r"沉金|enig|gold|喷锡|hasl", low):
        out.add("surface_finish")
    if _detect_strategy(low):
        out.add("route_strategy")
    if re.search(r"esp32|esp-?c3|atmega|avr|arduino|stm32|\bstm\b|f103|rp[- ]?2040", low):
        out.add("mcu")
    if re.search(r"[A-Za-z_][A-Za-z0-9_]*\s*[=＝]\s*(?:P[A-Z]|GPIO|IO)\d+", text, flags=re.I):
        out.add("pin_map")
    if _search(r"(?:名称|名字|工程名|项目名|name)\s*[:：]", text):
        out.add("title")
    if _search(r"(?:线宽|trace\s*width|走线宽度?)\s*[:：]?\s*\d", text):
        out.add("min_trace_mm")
    if _search(r"(?:间距|安全间距|clearance)\s*[:：]?\s*\d", text):
        out.add("min_clearance_mm")
    feat_rules = (
        ("leds", r"\d+\s*(?:颗|个|路)\s*(?:led|灯|指示灯)|(?:led|指示灯)\s*[:×x*]\s*\d+"),
        ("buttons", r"\d+\s*(?:个|颗)\s*(?:按键|按钮|button)|不要\s*(?:按键|按钮)|无按键"),
        ("headers", r"四排|三排|双排|两排|\d+\s*组排针|\d+\s*个排针|不要排针|无排针"),
        ("rgb", r"ws2812|rgb|彩灯|幻彩|灯珠"),
        ("usb_c", r"usb|type[- ]?c|typec|c口"),
        ("usb_uart", r"串口|uart|ch340|cp2102|usb-?uart"),
        ("swd", r"swd"),
        ("crystal", r"晶振|crystal"),
        ("sensors", r"aht20|bh1750|温湿度|温感|光照|光强|传感器|sensor|i2c|iic"),
        ("display_header", r"oled|屏幕|显示屏|lcd|墨水屏|display"),
        ("flash", r"w25q|flash|外部存储"),
        ("eeprom", r"eeprom|at24c"),
        ("buzzer", r"蜂鸣器|buzzer"),
        ("mounting_holes", r"安装孔|定位孔|固定孔|mounting"),
        ("can_bus", r"can\s*总线|sn65hvd230|\bCAN\b"),
        ("rs485", r"rs[- ]?485|sp3485|max485|modbus"),
        ("ethernet_w5500", r"以太网|ethernet|w5500|网口|rj45"),
        ("charger", r"tp4056|充电管理|锂电.*充电"),
        ("motor_driver", r"电机驱动|drv8833|马达驱动"),
        ("ina219", r"ina219|电流检测|功率监测"),
        ("oled", r"oled"),
        ("sd_card", r"sd\s*卡|tf\s*卡|micro\s*sd|存储卡"),
        ("imu", r"mpu[- ]?6050|陀螺仪|加速度计|\bimu\b"),
        ("gps", r"\bgps\b|\bgnss\b|北斗"),
        ("dc_input", r"dc\s*输入|直流输入|电源端子"),
        ("test_points", r"\d+\s*(?:个|颗)?\s*测试点"),
    )
    for key, pattern in feat_rules:
        if re.search(pattern, low):
            out.add(f"features.{key}")
    if "features.usb_uart" in out:
        out.add("features.uart_chip")
    return out


def _same_value(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def _vote_dicts(dicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Self-consistency majority vote across multiple model samples."""
    if not dicts:
        return {}
    if len(dicts) == 1:
        return dict(dicts[0])
    keys: list[str] = []
    for d in dicts:
        for k in d:
            if k not in keys:
                keys.append(k)
    out: dict[str, Any] = {}
    for k in keys:
        vals = [d[k] for d in dicts if k in d and d[k] is not None]
        if not vals:
            continue
        if k == "features":
            sub = [v for v in vals if isinstance(v, dict)]
            if sub:
                out[k] = _vote_dicts(sub)
            continue
        if isinstance(vals[0], dict):
            sub = [v for v in vals if isinstance(v, dict)]
            out[k] = _vote_dicts(sub)
            continue
        encoded = [json.dumps(v, sort_keys=True, ensure_ascii=False) for v in vals]
        winner = Counter(encoded).most_common(1)[0][0]
        out[k] = json.loads(winner)
    return out


async def enrich_spec_with_ai(spec: dict[str, Any]) -> dict[str, Any]:
    """Refine the rule-based spec with the configured AI Agent API.

    Algorithm improvements over the naive single-shot merge:
    - Raw JSON object extraction (``extract_json_object``) so spec fields are not
      stripped by the chat-reply normalizer, plus a repair retry when the model
      returns malformed JSON.
    - Explicit-constraint protection: fields the user already pinned in the
      prompt win over AI suggestions; conflicts are reported, never silently
      applied.
    - Optional self-consistency (``AI_SPEC_SAMPLES`` > 1): majority vote per field.
    - In-process cache (``AI_SPEC_CACHE=0`` to disable) and honest ``ai_meta``
      telemetry (attempts, applied fields, conflicts, latency, cache hit).
    """
    from .. import agent_ai

    started = time.perf_counter()
    spec.setdefault("ai_meta", {
        "attempts": 0, "samples": 0, "applied": [], "conflicts": [],
        "cached": False, "latency_ms": 0, "model": None,
    })
    spec["ai_conflicts"] = []
    if not agent_ai.is_configured():
        return spec

    prompt = str(spec.get("prompt") or "")
    explicit = _explicit_constraints(prompt)
    samples = max(1, min(3, int(os.getenv("AI_SPEC_SAMPLES", "1") or "1")))
    messages = [
        {"role": "system", "content": AI_SPEC_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({
            "instruction": prompt,
            "rule_based_draft": {
                k: spec[k] for k in ("title", "mcu", "width_mm", "height_mm", "layers", "features")
            },
            "explicit_user_fields": sorted(explicit),
        }, ensure_ascii=False)},
    ]
    cache_key = json.dumps(
        [agent_ai.get_model(), agent_ai.get_base_url(), samples, prompt], ensure_ascii=False
    )
    raw_data: dict[str, Any] | None = None
    model = str(agent_ai.get_model())
    attempts = 0
    cached_hit = False
    last_err: str | None = None

    if _ai_cache_enabled() and cache_key in _AI_SPEC_CACHE:
        raw_data, model = _AI_SPEC_CACHE[cache_key]
        cached_hit = True

    if raw_data is None:
        async def _sample_once(msgs: list[dict[str, str]], temp: float) -> tuple[dict[str, Any] | None, str | None, str]:
            nonlocal attempts
            attempts += 1
            try:
                content, _usage, mdl = await agent_ai._chat_completion(msgs, max_tokens=800, temperature=temp)
            except Exception as exc:  # noqa: BLE001 - AI is an optional enhancement layer
                return None, f"{type(exc).__name__}: {str(exc)[:140]}", ""
            obj = agent_ai.extract_json_object(content)
            if obj is None:
                return None, "模型输出不是合法 JSON", mdl
            return obj, None, mdl

        if samples > 1:
            results = await asyncio.gather(*[_sample_once(messages, 0.2) for _ in range(samples)])
        else:
            results = [await _sample_once(messages, 0.1)]
        objs = [r[0] for r in results if r[0] is not None]
        for _obj, err, _m in results:
            if err:
                last_err = err
        for _obj, _err, mdl in results:
            if mdl:
                model = mdl

        # Repair retry: send the failure reason back once, ask for strict JSON only.
        if not objs and attempts < 4 and (last_err or "").find("JSON") >= 0:
            repair_messages = messages + [
                {"role": "user", "content": "上次输出不是合法 JSON 对象。请只输出一个合法 JSON 对象（不要代码块、不要解释）。"},
            ]
            obj, err, mdl = await _sample_once(repair_messages, 0.0)
            if err:
                last_err = err
            if mdl:
                model = mdl
            if obj is not None:
                objs.append(obj)

        if objs:
            raw_data = _vote_dicts(objs)
            if _ai_cache_enabled():
                _AI_SPEC_CACHE[cache_key] = (dict(raw_data), model)
                while len(_AI_SPEC_CACHE) > _AI_SPEC_CACHE_MAX:
                    _AI_SPEC_CACHE.popitem(last=False)

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    meta = spec["ai_meta"]
    meta.update({
        "attempts": attempts, "samples": samples, "cached": cached_hit,
        "latency_ms": elapsed_ms, "model": model if (raw_data or cached_hit) else None,
    })

    if not raw_data:
        spec["ai_error"] = last_err or "AI 未返回可用规格，已使用本地规则解析"
        meta["model"] = None
        return spec

    data = raw_data
    applied: list[str] = []
    conflicts: list[str] = []

    def _offer(key: str, value: Any, label: str | None = None) -> bool:
        """Set spec[key] = value unless the user pinned a different value."""
        if key in explicit and not _same_value(spec.get(key), value):
            conflicts.append(f"{label or key}: AI={value!r} / 用户={spec.get(key)!r}")
            return False
        spec[key] = value
        applied.append(key)
        return True

    if isinstance(data.get("title"), str) and 1 <= len(data["title"].strip()) <= 32:
        _offer("title", data["title"].strip())
    if data.get("mcu") in MCU_INFO:
        _offer("mcu", data["mcu"])
    for key, lo, hi in (("width_mm", 40.0, 300.0), ("height_mm", 30.0, 300.0)):
        val = data.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and lo <= float(val) <= hi:
            if _offer(key, float(val)):
                spec["size_auto"] = False
    if data.get("layers") in (2, 4, 6, 8) and not isinstance(data.get("layers"), bool):
        _offer("layers", normalize_layers(data["layers"]))
    for key, lo, hi in (
        ("thickness_mm", 0.6, 3.2), ("copper_oz", 0.5, 2.0),
        ("min_trace_mm", 0.127, 1.0), ("min_clearance_mm", 0.127, 1.0), ("power_width_mm", 0.2, 1.5),
    ):
        val = data.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and lo <= float(val) <= hi:
            _offer(key, float(val))
    if isinstance(data.get("solder_mask_color"), str):
        c = data["solder_mask_color"].lower()
        for cname, chex in COLOR_MAP.values():
            if cname == c:
                if _offer("solder_mask_color", cname):
                    spec["solder_mask_hex"] = chex
                break
    if data.get("surface_finish") in ("HASL", "ENIG"):
        _offer("surface_finish", data["surface_finish"])
    if data.get("route_strategy") in ROUTE_STRATEGIES:
        _offer("route_strategy", data["route_strategy"])

    feats = data.get("features")
    if isinstance(feats, dict):
        cur = dict(spec["features"])

        def offer_feat(fk: str, fv: Any) -> None:
            nonlocal changed
            full = f"features.{fk}"
            if full in explicit and not _same_value(cur.get(fk), fv):
                conflicts.append(f"{full}: AI={fv!r} / 用户={cur.get(fk)!r}")
                return
            cur[fk] = fv
            changed = True
            applied.append(full)

        changed = False
        bool_keys = ("usb_c", "usb_uart", "uart_header", "display_header", "swd", "crystal", "flash", "eeprom", "buzzer",
                     "can_bus", "rs485", "ethernet_w5500", "charger", "motor_driver", "ina219", "oled", "sd_card", "imu", "gps", "dc_input")
        for k in bool_keys:
            if isinstance(feats.get(k), bool):
                offer_feat(k, feats[k])
        for k, hi in (("leds", 12), ("buttons", 6), ("headers", 4), ("rgb", 16), ("mounting_holes", 4), ("test_points", 16)):
            if isinstance(feats.get(k), (int, float)) and not isinstance(feats.get(k), bool) and 0 <= int(feats[k]) <= hi:
                offer_feat(k, int(feats[k]))
        if feats.get("uart_chip") in ("ch340c", "cp2102"):
            offer_feat("uart_chip", feats["uart_chip"])
        valid_sensors = ("sensor_aht20", "sensor_bh1750")
        if isinstance(feats.get("sensors"), list):
            picked = [s for s in valid_sensors if s in feats["sensors"]]
            offer_feat("sensors", picked)
            offer_feat("sensor", picked[0] if picked else None)
        elif feats.get("sensor") in (None, *valid_sensors):
            offer_feat("sensor", feats.get("sensor"))
            offer_feat("sensors", [feats["sensor"]] if feats.get("sensor") else [])
        if changed:
            spec["features"] = cur
    if isinstance(data.get("pin_map"), dict):
        clean_map: dict[str, str] = {}
        for k, v in list(data["pin_map"].items())[:32]:
            ks, vs = str(k).strip(), str(v).strip().upper()
            if ks and len(ks) <= 32 and vs and len(vs) <= 20 and re.match(r"^[A-Za-z0-9_.+-]+$", ks):
                clean_map[ks] = vs
        if clean_map:
            _offer("pin_map", clean_map)
    if isinstance(data.get("notes"), list):
        ai_notes = [str(n).strip() for n in data["notes"] if isinstance(n, (str, int, float)) and str(n).strip()][:6]
        if ai_notes:
            spec["notes"] = [f"AI：{n}" for n in ai_notes] + spec["notes"][:4]
            applied.append("notes")

    meta["applied"] = sorted(set(applied))
    meta["conflicts"] = conflicts
    spec["ai_conflicts"] = conflicts
    if conflicts:
        spec["notes"] = [f"冲突保护（保留用户明确指定值）：{c}" for c in conflicts[:3]] + spec["notes"]
    if applied:
        spec["parse_source"] = "live_ai"
        spec["parse_model"] = model
        spec["ai_error"] = None
        # Recompute auto size when no explicit size was given by user or AI.
        if spec.get("size_auto") and "width_mm" not in applied and "height_mm" not in applied:
            w, h = _compute_default_size(spec["features"])
            spec["width_mm"], spec["height_mm"] = w, h
    else:
        spec["ai_error"] = (
            "AI 建议与用户明确指定的字段冲突，已保留用户参数" if conflicts
            else "AI 返回字段未通过校验，已使用本地规则解析"
        )
        meta["model"] = None
    spec["recommended_strategy"], spec["strategy_reason"] = recommend_strategy(spec)
    return spec


async def parse_prompt(prompt: str, *, use_ai: bool = True) -> dict[str, Any]:
    spec = parse_prompt_local(prompt)
    if use_ai:
        spec = await enrich_spec_with_ai(spec)
    # Normalise widths after any AI override.
    spec["signal_width_mm"] = max(0.1 if float(spec.get("grid_mm") or 0.25) <= 0.2 else 0.2, float(spec["min_trace_mm"]))
    spec["power_width_mm"] = max(float(spec["power_width_mm"]), spec["signal_width_mm"])
    return spec
