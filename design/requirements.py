"""Parse a one-sentence hardware request into structured requirements.

The parser is deterministic and bilingual. It extracts only what the sentence states; unknown values stay empty and
are listed as assumptions, never invented.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_VOLTAGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:v|volt|伏|V)\b", re.IGNORECASE)
_MCU_ORDER = (
    ("esp32-s3", ("esp32-s3", "esp32s3", "esp32 s3")),
    ("esp32-c3", ("esp32-c3", "esp32c3", "esp32 c3")),
    ("esp32", ("esp32",)),
    ("stm32f103", ("stm32f103", "stm32 f103")),
    ("stm32", ("stm32",)),
    ("rp2040", ("rp2040", "raspberry pi pico", "pico")),
    ("nrf52840", ("nrf52840", "nrf52")),
    ("ch32v", ("ch32v", "ch32")),
    ("samd21", ("samd21", "samd")),
    ("gd32", ("gd32",)),
)
_SENSORS = (
    ("imu", ("imu", "加速度", "陀螺仪", "姿态", "6轴", "六轴", "accelerometer", "gyroscope")),
    ("barometer", ("barometer", "气压", "高度计", "altimeter", "pressure sensor")),
    ("temperature", ("temperature", "温度", "thermistor", "热敏")),
    ("humidity", ("humidity", "湿度")),
    ("current", ("current sense", "电流检测", "电流采样", "电流")),
    ("voltage", ("voltage sense", "电压检测", "电压采样")),
    ("light", ("light sensor", "光照", "亮度", "lux")),
    ("gnss", ("gps", "gnss", "北斗", "定位")),
    ("camera", ("camera", "摄像头", "图像")),
    ("microphone", ("microphone", "麦克风", "audio", "音频")),
    ("distance", ("tof", "测距", "distance sensor", "激光测距")),
    ("magnetic", ("magnetometer", "磁力", "compass", "指南针")),
)
_OUTPUTS = (
    ("motor", ("motor", "电机", "马达", "bldc", "stepper")),
    ("servo", ("servo", "舵机")),
    ("esc", ("esc", "电调")),
    ("relay", ("relay", "继电器")),
    ("led", ("led", "灯", "照明")),
    ("buzzer", ("buzzer", "蜂鸣器")),
    ("heater", ("heater", "加热")),
    ("display", ("display", "screen", "屏幕", "oled", "lcd")),
    ("speaker", ("speaker", "扬声器", "喇叭")),
)
_INTERFACES = (
    ("i2c", ("i2c", "i²c")), ("spi", ("spi",)), ("uart", ("uart", "serial", "串口")),
    ("can", ("can", "can fd", "canfd")), ("rs485", ("rs485", "485")), ("rs232", ("rs232", "232")),
    ("ethernet", ("ethernet", "网口", "以太网")), ("usb", ("usb", "type-c", "typec", "usb-c")),
    ("pwm", ("pwm",)), ("adc", ("adc", "模拟输入")), ("sd", ("sd卡", "microsd", "sd/mmc")),
    ("mipi", ("mipi",)), ("pcie", ("pcie",)), ("hdmi", ("hdmi",)),
)
_CONSTRAINTS = (
    ("low_power", ("low power", "低功耗", "低功耗", "battery powered", "电池供电")),
    ("compact", ("small", "compact", "mini", "小型", "紧凑", "迷你")),
    ("industrial", ("industrial", "工业", "宽温", "-40")),
    ("automotive", ("automotive", "车规", "aec-q")),
    ("low_cost", ("low cost", "低成本", "便宜", "cheap")),
    ("waterproof", ("waterproof", "防水", "ip67", "ip68")),
    ("emc", ("emc", "emi", "认证", "ce", "fcc")),
    ("redundant", ("redundant", "冗余", "backup")),
)


@dataclass
class Requirement:
    raw: str
    language: str
    mcu: str | None = None
    wireless: list[str] = field(default_factory=list)
    usb: bool = False
    input_voltages: list[float] = field(default_factory=list)
    power_source: str | None = None
    battery: bool = False
    sensors: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    interfaces: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw, "language": self.language, "mcu": self.mcu, "wireless": self.wireless,
            "usb": self.usb, "inputVoltages": self.input_voltages, "powerSource": self.power_source,
            "battery": self.battery, "sensors": self.sensors, "outputs": self.outputs,
            "interfaces": self.interfaces, "constraints": self.constraints, "assumptions": self.assumptions,
            "extra": self.extra,
        }


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def parse_requirements(text: str) -> Requirement:
    raw = " ".join((text or "").split())
    lower = raw.lower()
    language = "zh" if re.search(r"[\u3400-\u9fff]", raw) else "en"
    requirement = Requirement(raw=raw, language=language)

    for name, words in _MCU_ORDER:
        if _has(lower, words):
            requirement.mcu = name
            break

    if re.search(r"wi-?fi|无线|联网|wlan", lower):
        requirement.wireless.append("wifi")
    if re.search(r"\bble\b|蓝牙|bluetooth", lower):
        requirement.wireless.append("ble")
    if re.search(r"lora|lorawan|433|868|915", lower):
        requirement.wireless.append("lora")
    if re.search(r"usb[- ]?c|type[- ]?c|typec|\busb\b", lower):
        requirement.usb = True
        if "usb" not in requirement.interfaces:
            requirement.interfaces.append("usb")

    for match in _VOLTAGE.finditer(raw):
        try:
            value = float(match.group(1))
        except ValueError:
            continue
        if 0 < value <= 1000 and value not in requirement.input_voltages:
            requirement.input_voltages.append(value)

    if re.search(r"battery|电池|锂电|18650|li-?ion|lipo|磷酸铁锂", lower):
        requirement.battery = True
        requirement.power_source = "battery"
    elif re.search(r"\bpoe\b|以太网供电", lower):
        requirement.power_source = "poe"
    elif requirement.usb and not requirement.input_voltages:
        requirement.power_source = "usb"
    elif requirement.input_voltages:
        requirement.power_source = "dc"

    for name, words in _SENSORS:
        if _has(lower, words):
            requirement.sensors.append(name)
    for name, words in _OUTPUTS:
        if _has(lower, words):
            requirement.outputs.append(name)
    for name, words in _INTERFACES:
        if _has(lower, words) and name not in requirement.interfaces:
            requirement.interfaces.append(name)
    for name, words in _CONSTRAINTS:
        if _has(lower, words):
            requirement.constraints.append(name)

    if not requirement.mcu:
        requirement.assumptions.append(
            "No MCU family was named; the planner proposes a generic controller block instead of inventing a part.")
    if not requirement.input_voltages and not requirement.usb and not requirement.battery:
        requirement.assumptions.append(
            "No input voltage was stated; the power block must be confirmed before component selection.")
    if not requirement.interfaces and not requirement.sensors and not requirement.outputs:
        requirement.assumptions.append(
            "No interface, sensor or output was stated; the planner produces a minimal controller/power/debug plan.")
    return requirement


def summarize(requirement: Requirement) -> dict[str, str]:
    labels = {
        "mcu": requirement.mcu or "-", "wireless": ", ".join(requirement.wireless) or "-",
        "voltage": ", ".join(f"{value:g} V" for value in requirement.input_voltages) or "-",
        "sensors": ", ".join(requirement.sensors) or "-", "outputs": ", ".join(requirement.outputs) or "-",
        "interfaces": ", ".join(requirement.interfaces) or "-", "constraints": ", ".join(requirement.constraints) or "-",
    }
    return {
        "zh": (f"MCU={labels['mcu']}；无线={labels['wireless']}；输入={labels['voltage']}；"
               f"传感器={labels['sensors']}；输出={labels['outputs']}；接口={labels['interfaces']}；"
               f"约束={labels['constraints']}"),
        "en": (f"MCU={labels['mcu']}; wireless={labels['wireless']}; input={labels['voltage']}; "
               f"sensors={labels['sensors']}; outputs={labels['outputs']}; interfaces={labels['interfaces']}; "
               f"constraints={labels['constraints']}"),
    }
