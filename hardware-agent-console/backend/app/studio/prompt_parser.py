"""Natural-language command -> PCB board specification.

The parser is deterministic (rule based) and can optionally be refined by the
configured AI Agent API (OpenAI compatible).  If the AI call fails the local
parse result is used and the source is reported honestly.
"""

from __future__ import annotations

import json
import re
from typing import Any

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
}


def _search(pattern: str, text: str, flags: int = re.I) -> re.Match[str] | None:
    return re.search(pattern, text, flags)


def _first_number(text: str) -> int | None:
    m = re.search(r"(\d+)", text or "")
    return int(m.group(1)) if m else None


def _compute_default_size(features: dict[str, Any]) -> tuple[float, float]:
    w, h = 85.0, 60.0
    if features.get("sensor"):
        w += 10.0
    if features.get("headers", 0) >= 2:
        w += 12.0
    if features.get("rgb", 0) > 0:
        h += 6.0
    if features.get("flash"):
        w += 4.0
    if features.get("buzzer"):
        w += 6.0
    return w, h


def parse_prompt_local(prompt: str) -> dict[str, Any]:
    """Deterministic rule-based interpretation of a Chinese/English board request."""
    text = (prompt or "").strip()
    low = text.lower()
    notes: list[str] = []
    warnings: list[str] = []
    features: dict[str, Any] = {}

    # --- MCU -------------------------------------------------------------
    if re.search(r"atmega|avr|arduino|328p|mega328", low):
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
        layers = 4 if int(m.group(1)) >= 4 else 2
        notes.append(f"层数：{layers} 层板")
    elif re.search(r"双层|双面|two[- ]layer|2[- ]layer", low):
        layers = 2
        notes.append("层数：2 层板")
    elif re.search(r"四层|4[- ]?layer|four[- ]layer", low):
        layers = 4
        notes.append("层数：4 层板")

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
    if re.search(r"(不要|无需|不需要|去掉|无)\s*(usb|type[- ]?c|typec|c口)", low):
        usb_c = False
        notes.append("不包含 USB Type-C 接口")
    elif re.search(r"usb|type[- ]?c|typec|c口", low):
        notes.append("USB Type-C 接口：16P 供电 + USB 2.0 数据")

    leds = 2
    m = _search(r"(?:led|灯|指示灯)[^0-9]{0,6}(\d+)\s*(?:颗|个|路)?", low) or _search(r"(\d+)\s*(?:颗|个|路)\s*(?:led|灯|指示灯)", low)
    if m:
        leds = max(1, min(8, int(m.group(1))))
    if re.search(r"流水灯|呼吸灯|状态灯|指示灯|led|灯", low):
        notes.append(f"用户 LED：{leds} 路 + 1 路电源指示")
    else:
        notes.append(f"默认配置 {leds} 路用户 LED + 电源指示灯")

    buttons = 2
    m = _search(r"(\d+)\s*(?:个|颗)?\s*(?:按键|按钮|button)", low)
    if m:
        buttons = max(0, min(4, int(m.group(1))))
    if re.search(r"(不要|无|去掉)\s*(按键|按钮)", low):
        buttons = 0
    notes.append(f"轻触按键：{buttons} 个" + ("（复位 / BOOT）" if mcu == "mcu_stm32" and buttons >= 2 else "（复位 / 功能）" if buttons >= 2 else "（复位）" if buttons == 1 else ""))

    headers = 1
    if re.search(r"(不要|无|去掉)\s*排针", low):
        headers = 0
    else:
        if re.search(r"双排|两排|2\s*个?排针", low) or re.search(r"两个?排针", low):
            headers = 2
        if re.search(r"排针|gpio|引出|扩展|header|io口|引脚", low):
            notes.append(f"GPIO 引出排针：{headers} 组 1×8（2.54mm）")

    swd = mcu == "mcu_stm32"
    if re.search(r"(不要|无|去掉)\s*swd", low):
        swd = False
    if swd:
        notes.append("SWD 调试下载口：2×5 排针")

    crystal = True
    if re.search(r"(不要|无|去掉|内部)\s*(晶振|crystal|时钟)", low):
        crystal = False
        notes.append("不使用外部晶振（内部 RC 时钟）")
    elif mcu == "mcu_stm32":
        notes.append("外部晶振：8 MHz + 22pF 负载电容（USB 时钟需要）")
    else:
        notes.append("外部晶振：16 MHz + 22pF 负载电容")

    sensor = None
    if re.search(r"aht20|温湿度|温湿|温感|湿度|temperature|humidity", low):
        sensor = "sensor_aht20"
        notes.append("I2C 传感器：AHT20 温湿度传感器")
    elif re.search(r"bh1750|光照|光强|lux|light sensor", low):
        sensor = "sensor_bh1750"
        notes.append("I2C 传感器：BH1750FVI 光照强度传感器")
    elif re.search(r"i2c|iic|传感器|sensor", low):
        sensor = "sensor_aht20"
        notes.append("I2C 传感器：AHT20 温湿度传感器（默认）")
    if re.search(r"oled|屏幕|显示屏|lcd|墨水屏", low):
        warnings.append("暂未内置 OLED 屏幕模块，已用排针引出 I2C（SDA/SCL）并预留 +3V3 / GND")

    flash = bool(re.search(r"w25q|spi\s*flash|flash|外部存储|nor flash", low))
    if flash:
        notes.append("SPI Flash：W25Q64JVSSIQ（8 MB）")
    eeprom = bool(re.search(r"eeprom|at24c", low))
    if eeprom:
        notes.append("I2C EEPROM：AT24C02C（2 Kbit）")

    rgb = 0
    m = _search(r"(?:ws2812|rgb|彩灯|幻彩|灯珠)[^0-9]{0,6}(\d+)", low) or _search(r"(\d+)\s*(?:颗|个)\s*(?:ws2812|rgb|彩灯|灯珠)", low)
    if m:
        rgb = max(1, min(8, int(m.group(1))))
    elif re.search(r"ws2812|rgb|彩灯|幻彩|灯珠", low):
        rgb = 2
    if rgb:
        notes.append(f"可寻址 RGB 灯珠：{rgb} 颗 WS2812（5V 供电，单线串接）")

    buzzer = bool(re.search(r"蜂鸣器|buzzer|报警|喇叭", low))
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

    # --- Routing / rules ---------------------------------------------------
    strategy = "balanced"
    if re.search(r"快速|fast|尽快", low):
        strategy = "fast"
    elif re.search(r"高质量|精细|quality|精品|极致", low):
        strategy = "quality"
    elif re.search(r"高密度|dense|紧凑|密", low):
        strategy = "dense"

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

    # --- Title -------------------------------------------------------------
    title = ""
    m = _search(r"(?:名称|名字|工程名|项目名|name)\s*[:：]\s*([^\s，,。；;]{1,24})", text)
    if m:
        title = m.group(1)
    if not title:
        if sensor == "sensor_aht20":
            title = "I2C 温湿度采集板"
        elif sensor == "sensor_bh1750":
            title = "I2C 光照传感器板"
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
        "usb_c": usb_c,
        "leds": leds,
        "buttons": buttons,
        "headers": headers,
        "swd": swd,
        "crystal": crystal,
        "sensor": sensor,
        "flash": flash,
        "eeprom": eeprom,
        "rgb": rgb,
        "buzzer": buzzer,
        "mounting_holes": mounting_holes,
    }
    auto_w, auto_h = _compute_default_size(features)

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
        "signal_width_mm": max(0.2, min_trace),
        "power_width_mm": max(power_width, min_trace),
        "via_diameter_mm": 0.6,
        "via_drill_mm": 0.3,
        "edge_clearance_mm": 0.5,
        "route_strategy": strategy,
        "grid_mm": 0.25,
        "chamfer": True,
        "notes": notes,
        "warnings": warnings,
        "parse_source": "local_rules",
        "parse_model": None,
        "ai_error": None,
    }


AI_SPEC_SYSTEM_PROMPT = """你是 PCB 工程需求分析助手。把用户的自然语言硬件需求解析为严格的 JSON 规格，只输出 JSON，不要解释。
JSON 字段：
- title: 简短中文工程名（<=20字）
- mcu: "mcu_stm32" | "mcu_atmega"
- width_mm, height_mm: 板框尺寸毫米数（数字）
- layers: 2 或 4
- thickness_mm: 板厚（默认 1.6）
- copper_oz: 铜厚盎司（默认 1）
- solder_mask_color: "green"|"black"|"blue"|"red"|"purple"|"white"|"yellow"
- surface_finish: "HASL"|"ENIG"
- features: {usb_c: bool, leds: 0-8, buttons: 0-4, headers: 0-2, swd: bool, crystal: bool, sensor: null|"sensor_aht20"|"sensor_bh1750", flash: bool, eeprom: bool, rgb: 0-8, buzzer: bool, mounting_holes: 0-4}
- min_trace_mm, min_clearance_mm, power_width_mm: 数字（毫米）
- route_strategy: "fast"|"balanced"|"quality"|"dense"
- notes: 字符串数组，中文说明你的解析要点
只填你能确定的字段；不确定的字段不要输出。"""


async def enrich_spec_with_ai(spec: dict[str, Any]) -> dict[str, Any]:
    """Optionally refine the rule-based spec using the configured AI Agent API."""
    from .. import agent_ai

    if not agent_ai.is_configured():
        return spec
    messages = [
        {"role": "system", "content": AI_SPEC_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"instruction": spec["prompt"], "rule_based_draft": {k: spec[k] for k in ("title", "mcu", "width_mm", "height_mm", "layers", "features")}} , ensure_ascii=False)},
    ]
    try:
        content, _usage, model = await agent_ai._chat_completion(messages, max_tokens=700, temperature=0.1)  # noqa: SLF001
        data = agent_ai.parse_agent_json(content)
    except Exception as exc:  # noqa: BLE001 - AI is an optional enhancement layer
        spec["ai_error"] = str(exc)[:200]
        return spec
    if not isinstance(data, dict) or not data:
        spec["ai_error"] = "AI 返回内容无法解析为 JSON，已使用本地规则解析"
        return spec

    applied: list[str] = []
    if isinstance(data.get("title"), str) and 1 <= len(data["title"].strip()) <= 32:
        spec["title"] = data["title"].strip()
        applied.append("title")
    if data.get("mcu") in MCU_INFO:
        spec["mcu"] = data["mcu"]
        applied.append("mcu")
    for key, lo, hi in (("width_mm", 40.0, 300.0), ("height_mm", 30.0, 300.0)):
        val = data.get(key)
        if isinstance(val, (int, float)) and lo <= float(val) <= hi:
            spec[key] = float(val)
            spec["size_auto"] = False
            applied.append(key)
    if data.get("layers") in (2, 4):
        spec["layers"] = int(data["layers"])
        applied.append("layers")
    for key, lo, hi in (("thickness_mm", 0.6, 3.2), ("copper_oz", 0.5, 2.0), ("min_trace_mm", 0.127, 1.0), ("min_clearance_mm", 0.127, 1.0), ("power_width_mm", 0.2, 1.5)):
        val = data.get(key)
        if isinstance(val, (int, float)) and lo <= float(val) <= hi:
            spec[key] = float(val)
            applied.append(key)
    if isinstance(data.get("solder_mask_color"), str):
        c = data["solder_mask_color"].lower()
        for cname, chex in COLOR_MAP.values():
            if cname == c:
                spec["solder_mask_color"] = cname
                spec["solder_mask_hex"] = chex
                applied.append("solder_mask_color")
                break
    if data.get("surface_finish") in ("HASL", "ENIG"):
        spec["surface_finish"] = data["surface_finish"]
        applied.append("surface_finish")
    if data.get("route_strategy") in ("fast", "balanced", "quality", "dense"):
        spec["route_strategy"] = data["route_strategy"]
        applied.append("route_strategy")

    feats = data.get("features")
    if isinstance(feats, dict):
        cur = dict(spec["features"])
        changed = False
        bool_keys = ("usb_c", "swd", "crystal", "flash", "eeprom", "buzzer")
        for k in bool_keys:
            if isinstance(feats.get(k), bool):
                cur[k] = feats[k]
                changed = True
        for k, hi in (("leds", 8), ("buttons", 4), ("headers", 2), ("rgb", 8), ("mounting_holes", 4)):
            if isinstance(feats.get(k), (int, float)) and 0 <= int(feats[k]) <= hi:
                cur[k] = int(feats[k])
                changed = True
        if feats.get("sensor") in (None, "sensor_aht20", "sensor_bh1750"):
            cur["sensor"] = feats.get("sensor")
            changed = True
        if changed:
            spec["features"] = cur
            applied.append("features")
    if isinstance(data.get("notes"), list):
        ai_notes = [str(n).strip() for n in data["notes"] if isinstance(n, (str, int, float)) and str(n).strip()][:6]
        if ai_notes:
            spec["notes"] = [f"AI：{n}" for n in ai_notes] + spec["notes"][:4]
            applied.append("notes")
    if applied:
        spec["parse_source"] = "live_ai"
        spec["parse_model"] = model
        # Recompute auto size when no explicit size was given by user or AI.
        if spec.get("size_auto") and "width_mm" not in applied:
            w, h = _compute_default_size(spec["features"])
            spec["width_mm"], spec["height_mm"] = w, h
    else:
        spec["ai_error"] = "AI 返回字段未通过校验，已使用本地规则解析"
    return spec


async def parse_prompt(prompt: str, *, use_ai: bool = True) -> dict[str, Any]:
    spec = parse_prompt_local(prompt)
    if use_ai:
        spec = await enrich_spec_with_ai(spec)
    # Normalise widths after any AI override.
    spec["signal_width_mm"] = max(0.2, float(spec["min_trace_mm"]))
    spec["power_width_mm"] = max(float(spec["power_width_mm"]), spec["signal_width_mm"])
    return spec
