"""Circuit / chip taxonomy used by the agent and the circuit-engine router.

This is the shared vocabulary for the request "analog handles continuous quantities, digital handles 0/1, mixed-signal
bridges them; chips divide into compute, memory, power/signal conditioning, wireless, sensing, connectivity and
optoelectronics".  It is data, not a claim that every leaf has a ready-made engine: the engine registry reports the
implemented subset explicitly.
"""

from __future__ import annotations

from typing import Any

TAXONOMY: dict[str, Any] = {
    "signal": {
        "analog": "连续量：放大、滤波、振荡、基准、电源转换、传感器前端",
        "digital": "0/1：逻辑门、计数器、状态机、存储、接口协议、时钟",
        "mixed": "桥梁：ADC/DAC、比较器、PLL、PWM、模拟前端 + 数字控制",
    },
    "function": {
        "amplification": "运放/仪表放大器/功率放大",
        "oscillation": "RC/LC/晶体/555/PLL 振荡器",
        "filtering": "RC/LC/有源/EMI/SAW/BAW 滤波",
        "power_conversion": "LDO、Buck、Boost、Buck-Boost、Charge Pump、PMIC",
        "interface_drive": "RS-232/485、CAN、USB、I2C、SPI、UART、LVDS、PCIe、HDMI",
        "memory_logic": "SRAM、DRAM、Flash、EEPROM、FIFO、CPLD/FPGA 逻辑",
    },
    "integration": ["SSI", "MSI", "LSI", "VLSI", "ULSI", "SoC", "SiP", "Chiplet"],
    "process": ["bipolar", "CMOS", "BiCMOS", "thick-film", "thin-film", "SiGe", "GaAs", "GaN"],
    "application": ["consumer", "industrial", "automotive", "medical", "military/aerospace"],
    "chips": {
        "compute": ["CPU", "GPU", "MCU", "DSP", "NPU", "FPGA", "ASIC"],
        "memory": ["SRAM", "DRAM", "Flash", "EEPROM", "HBM"],
        "analog_power": ["op-amp", "ADC/DAC", "LDO", "DC-DC", "PMIC", "voltage reference"],
        "wireless": ["RFIC", "PA", "LNA", "SAW/BAW filter", "Wi-Fi", "Bluetooth", "5G"],
        "sensing": ["CIS", "CCD", "MEMS", "temperature", "pressure", "IMU"],
        "optoelectronics": ["LED driver", "display driver", "silicon photonics", "laser driver"],
        "interface_clock": ["USB", "PCIe", "HDMI", "clock generator", "jitter attenuator"],
        "integration_forms": ["SoC", "SiP", "Chiplet", "MCM"],
    },
    "engines": {
        "analog.led": "implemented",
        "analog.rc_lowpass": "implemented",
        "analog.ldo": "implemented",
        "analog.opamp_noninv": "experimental",
        "analog.ne555_astable": "experimental",
        "digital.and": "implemented",
        "digital.shift_register": "experimental",
        "mixed.comparator": "implemented",
    },
}


def summary() -> dict[str, Any]:
    return {
        "schema": "hw-audit.taxonomy/v1",
        "signal": TAXONOMY["signal"],
        "function": TAXONOMY["function"],
        "integration": TAXONOMY["integration"],
        "process": TAXONOMY["process"],
        "application": TAXONOMY["application"],
        "chips": TAXONOMY["chips"],
        "engines": TAXONOMY["engines"],
        "principle": {
            "zh": "模拟处理连续量、数字处理 0/1、混合信号做桥梁；芯片按计算、存储、供电与信号调理、无线收发、感知、连接、光电转换分工。",
            "en": "Analog handles continuous quantities, digital handles 0/1, mixed-signal bridges them; chips divide "
                  "into compute, memory, power/signal conditioning, wireless, sensing, connectivity and optoelectronics.",
        },
    }


def search(query: str) -> list[dict[str, str]]:
    needle = (query or "").strip().lower()
    if not needle:
        return []
    out: list[dict[str, str]] = []
    for group, values in TAXONOMY.items():
        if isinstance(values, dict):
            for key, value in values.items():
                haystack = f"{group} {key} {value}".lower()
                if needle in haystack:
                    out.append({"group": group, "key": key, "value": str(value)})
    return out


__all__ = ["TAXONOMY", "search", "summary"]
