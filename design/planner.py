"""Deterministic block planner and catalogue-backed candidate selection.

The planner explains a design as blocks, not as a finished schematic. It selects candidates from the local knowledge
database and labels every score as a heuristic. Missing catalogue data produces an explicit unresolved item with a
suggested query; it never produces an invented LCSC id.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..knowledge.db import search_components, search_knowledge, stats
from .requirements import Requirement

MCU_TERMS: dict[str, list[str]] = {
    "esp32-s3": ["ESP32-S3-WROOM-1", "ESP32-S3", "ESP32-S3 module"],
    "esp32-c3": ["ESP32-C3-MINI", "ESP32-C3", "ESP32-C3 module"],
    "esp32": ["ESP32 module", "ESP32-WROOM", "ESP32"],
    "stm32f103": ["STM32F103C8T6", "STM32F103", "STM32"],
    "stm32": ["STM32", "STM32F4", "STM32G4"],
    "rp2040": ["RP2040", "RP2040 microcontroller"],
    "nrf52840": ["nRF52840", "nRF52840 module"],
    "ch32v": ["CH32V", "CH32V003"],
    "samd21": ["SAMD21", "ATSAMD21"],
    "gd32": ["GD32", "GD32F103"],
}
SENSOR_TERMS: dict[str, list[str]] = {
    "imu": ["6-axis IMU", "IMU sensor", "accelerometer gyroscope"],
    "barometer": ["barometric pressure sensor", "pressure sensor", "BMP"],
    "temperature": ["temperature sensor", "thermistor"],
    "humidity": ["humidity sensor"],
    "current": ["current sense amplifier", "current sensor", "shunt monitor"],
    "voltage": ["voltage monitor", "ADC"],
    "light": ["ambient light sensor", "lux sensor"],
    "gnss": ["GNSS module", "GPS module"],
    "camera": ["camera module", "image sensor"],
    "microphone": ["MEMS microphone", "audio ADC"],
    "distance": ["ToF distance sensor", "laser distance"],
    "magnetic": ["magnetometer", "compass sensor"],
}
OUTPUT_TERMS: dict[str, list[str]] = {
    "motor": ["motor driver", "H-bridge", "BLDC driver"],
    "servo": ["servo connector", "3-pin header"],
    "esc": ["ESC connector", "bullet connector"],
    "relay": ["relay driver", "MOSFET", "relay"],
    "led": ["LED", "LED driver", "MOSFET"],
    "buzzer": ["buzzer", "piezo"],
    "heater": ["MOSFET", "heater driver"],
    "display": ["OLED display", "LCD display", "display module"],
    "speaker": ["audio amplifier", "speaker"],
}
INTERFACE_TERMS: dict[str, list[str]] = {
    "can": ["CAN transceiver", "CAN FD transceiver"],
    "rs485": ["RS-485 transceiver"],
    "rs232": ["RS-232 transceiver"],
    "ethernet": ["Ethernet PHY", "Ethernet magnetics", "RJ45 connector"],
    "sd": ["microSD card slot"],
}
PREFIXES = {
    "mcu": "U", "regulator": "U", "sensor": "U", "ic": "U", "module": "U", "display": "U",
    "connector": "J", "protection": "D", "diode": "D", "led": "D", "transistor": "Q",
    "inductor": "L", "fuse": "F", "switch": "SW", "capacitor": "C", "resistor": "R",
}


@dataclass
class Block:
    id: str
    title: dict[str, str]
    role: dict[str, str]
    required: bool
    search_terms: list[str]
    category: str | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "role": self.role, "required": self.required,
            "searchTerms": self.search_terms, "category": self.category, "candidates": self.candidates,
            "unresolved": self.unresolved, "notes": self.notes,
        }


def _block(block_id: str, zh: str, en: str, role_zh: str, role_en: str, terms: list[str],
           *, required: bool = True, category: str | None = None) -> Block:
    return Block(id=block_id, title={"zh": zh, "en": en}, role={"zh": role_zh, "en": role_en},
                 required=required, search_terms=terms, category=category)


def _score(item: dict[str, Any], term: str, category: str | None) -> float:
    score = 0.45
    if category and item.get("category") == category:
        score += 0.20
    if item.get("source") == "live":
        score += 0.10
    elif item.get("source") in ("seed", "bom"):
        score += 0.05
    if item.get("basic"):
        score += 0.05
    if item.get("stock"):
        score += 0.05
    haystack = " ".join(str(item.get(key) or "") for key in ("mpn", "description", "package", "category")).lower()
    words = [word.lower() for word in term.replace("/", " ").split() if len(word) > 1]
    if words and any(word in haystack for word in words):
        score += 0.10
    return round(min(score, 0.95), 2)


def _candidates(conn: Any, terms: list[str], category: str | None, limit: int = 4) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for term in terms:
        rows = search_components(conn, term, limit=limit, category=category)
        if not rows and category:
            rows = search_components(conn, term, limit=limit)
        for item in rows:
            key = str(item.get("lcsc") or item.get("mpn") or item.get("id"))
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "lcsc": item.get("lcsc") or None, "mpn": item.get("mpn") or None,
                "manufacturer": item.get("manufacturer") or None, "package": item.get("package") or None,
                "category": item.get("category") or None, "description": item.get("description") or None,
                "source": item.get("source"), "basic": item.get("basic"), "stock": item.get("stock"),
                "score": _score(item, term, category), "matchedTerm": term,
                "scoreMeaning": "heuristic ranking, not a probability of correctness",
            })
    out.sort(key=lambda item: (-float(item["score"]), str(item.get("lcsc") or "")))
    return out[:limit]


def _fill(conn: Any, block: Block) -> Block:
    block.candidates = _candidates(conn, block.search_terms, block.category)
    if not block.candidates:
        block.unresolved.append({
            "block": block.id,
            "suggestedQuery": block.search_terms[0] if block.search_terms else "",
            "reason": {"zh": "本地知识库没有匹配候选；请导入或同步元件库后重新生成。",
                       "en": "No local catalogue candidate matched; import or sync the component library and rerun."},
        })
    return block


def _add_supporting(conn: Any, items: list[dict[str, Any]], *, purpose_zh: str, purpose_en: str,
                    terms: list[str], category: str, quantity: int) -> None:
    candidates = _candidates(conn, terms, category, limit=2)
    items.append({
        "purpose": {"zh": purpose_zh, "en": purpose_en}, "quantity": quantity,
        "selected": candidates[0] if candidates else None, "alternatives": candidates[1:],
        "unresolved": None if candidates else {
            "suggestedQuery": terms[0] if terms else "",
            "reason": {"zh": "未找到匹配的支撑元件。", "en": "No matching supporting component found."},
        },
    })


def build_blocks(conn: Any, requirement: Requirement) -> tuple[list[Block], list[dict[str, Any]]]:
    blocks: list[Block] = []
    supporting: list[dict[str, Any]] = []

    mcu_terms = MCU_TERMS.get(requirement.mcu or "", ["microcontroller", "MCU", "controller"])
    blocks.append(_fill(conn, _block(
        "mcu", "主控 / 控制器", "Controller / MCU",
        "运行固件、提供接口并协调整板。", "Runs firmware, exposes interfaces and coordinates the board.",
        mcu_terms, category="mcu")))

    input_voltage = max(requirement.input_voltages) if requirement.input_voltages else (
        5.0 if requirement.usb else (3.7 if requirement.battery else None))
    if input_voltage is not None or requirement.usb or requirement.battery:
        power_terms = ["3.3V regulator", "buck converter", "step-down converter", "LDO"]
        if input_voltage:
            power_terms.insert(0, f"{input_voltage:g}V to 3.3V regulator")
        blocks.append(_fill(conn, _block(
            "power", "电源转换", "Power conversion",
            "把输入电压转换为 3.3 V（以及需要的其他电源轨）。",
            "Converts the input to 3.3 V (and any other required rails).",
            power_terms, category="regulator")))

    if requirement.usb:
        blocks.append(_fill(conn, _block(
            "usb", "USB 接口", "USB interface",
            "提供 USB 连接、ESD 保护和 Type-C 配置。",
            "Provides the USB connection, ESD protection and Type-C configuration.",
            ["USB-C connector", "Type-C receptacle", "USB connector"], category="connector")))
        blocks.append(_fill(conn, _block(
            "usb.esd", "USB ESD 保护", "USB ESD protection",
            "在连接器处吸收 ESD 和浪涌。", "Clamps ESD and surge at the connector.",
            ["USB ESD protection", "ESD protection", "TVS diode"], category="protection")))
        _add_supporting(conn, supporting, purpose_zh="USB-C CC 下拉电阻（5.1 kΩ）",
                        purpose_en="USB-C CC pull-down resistors (5.1 kΩ)",
                        terms=["5.1k resistor 0402", "5.1k resistor"], category="resistor", quantity=2)

    wireless_needed = bool(requirement.wireless) and requirement.mcu not in ("esp32", "esp32-s3", "esp32-c3")
    if wireless_needed:
        terms = ["Wi-Fi module", "BLE module", "ESP32 module"]
        if "ble" in requirement.wireless and "wifi" not in requirement.wireless:
            terms = ["BLE module", "nRF52 module", "Bluetooth module"]
        blocks.append(_fill(conn, _block(
            "wireless", "无线连接", "Wireless connectivity",
            "增加 Wi-Fi/BLE 连接（如果主控本身没有集成）。",
            "Adds Wi-Fi/BLE connectivity when the MCU does not integrate it.",
            terms, category="module")))

    for sensor in requirement.sensors:
        blocks.append(_fill(conn, _block(
            f"sensor.{sensor}", f"传感器 / {sensor}", f"Sensor / {sensor}",
            "把物理量转换为电信号，并通过数字或模拟接口输出。",
            "Converts a physical quantity to an electrical signal with a digital or analog interface.",
            SENSOR_TERMS.get(sensor, [sensor]), category="sensor")))

    for output in requirement.outputs:
        blocks.append(_fill(conn, _block(
            f"output.{output}", f"输出 / {output}", f"Output / {output}",
            "驱动外部执行器，并处理电流、反电动势和隔离。",
            "Drives an external actuator and handles current, back-EMF and isolation.",
            OUTPUT_TERMS.get(output, [output]), category=None)))

    for interface in requirement.interfaces:
        if interface == "usb":
            continue  # the dedicated USB block already covers the connector, ESD and CC resistors
        if interface in INTERFACE_TERMS:
            blocks.append(_fill(conn, _block(
                f"interface.{interface}", f"接口 / {interface}", f"Interface / {interface}",
                "提供物理层收发器、连接器或端接。", "Provides the physical-layer transceiver, connector or termination.",
                INTERFACE_TERMS[interface], category=None)))
        elif interface in ("i2c", "spi", "uart", "pwm", "adc", "gpio"):
            blocks.append(_interface_note(interface))
        else:
            blocks.append(_interface_note(interface))

    if input_voltage is not None or requirement.usb or requirement.battery:
        blocks.append(_fill(conn, _block(
            "protection", "输入保护", "Input protection",
            "限制浪涌、反接、过压和 ESD。", "Limits inrush, reverse polarity, overvoltage and ESD.",
            ["PTC fuse", "TVS diode", "reverse polarity protection"], category=None)))

    blocks.append(_fill(conn, _block(
        "debug", "调试与测试", "Debug and test",
        "提供复位、启动、SWD/UART 和电源测试点。",
        "Provides reset, boot, SWD/UART and power test points.",
        ["SWD header", "JTAG header", "test point", "tactile switch"], category=None)))

    _add_supporting(conn, supporting, purpose_zh="主控/电源去耦电容（100 nF）",
                    purpose_en="MCU/power decoupling capacitors (100 nF)",
                    terms=["100nF capacitor 0402", "100nF capacitor"], category="capacitor", quantity=10)
    _add_supporting(conn, supporting, purpose_zh="电源储能电容（10 µF）",
                    purpose_en="Bulk power capacitors (10 µF)",
                    terms=["10uF capacitor 0805", "10uF capacitor"], category="capacitor", quantity=4)
    _add_supporting(conn, supporting, purpose_zh="通用上拉/下拉电阻（10 kΩ）",
                    purpose_en="General pull-up/pull-down resistors (10 kΩ)",
                    terms=["10k resistor 0402", "10k resistor"], category="resistor", quantity=6)
    return blocks, supporting


def _interface_note(interface: str) -> Block:
    return _block(
        f"interface.{interface}", f"接口 / {interface}", f"Interface / {interface}",
        "由主控或外部器件提供；本计划只标注设计注意事项，不虚构具体器件。",
        "Provided by the MCU or an external device; this plan records design notes rather than inventing a part.",
        [], required=False, category=None)


def _assign_designators(blocks: list[Block], supporting: list[dict[str, Any]]) -> tuple[list[dict[str, Any]],
                                                                                       list[dict[str, Any]],
                                                                                       list[dict[str, Any]]]:
    counters: dict[str, int] = {}
    bom: list[dict[str, Any]] = []
    operations: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for block in blocks:
        if not block.candidates:
            unresolved.extend(block.unresolved)
            continue
        selected = block.candidates[0]
        prefix = PREFIXES.get(str(selected.get("category") or ""), "U")
        counters[prefix] = counters.get(prefix, 0) + 1
        designator = f"{prefix}{counters[prefix]}"
        entry = {
            "designator": designator, "block": block.id,
            "lcsc": selected.get("lcsc"), "mpn": selected.get("mpn"),
            "manufacturer": selected.get("manufacturer"), "package": selected.get("package"),
            "category": selected.get("category"), "description": selected.get("description"),
            "source": selected.get("source"), "score": selected.get("score"),
            "scoreMeaning": selected.get("scoreMeaning"), "quantity": 1,
            "alternatives": block.candidates[1:],
            "needsDatasheetReview": True,
        }
        bom.append(entry)
        if selected.get("lcsc"):
            index = len(operations)
            operations.append({
                "op": "place_component", "lcsc": str(selected["lcsc"]), "designator": designator,
                "x": 100 + (index % 4) * 120, "y": 100 + (index // 4) * 100,
            })
        else:
            unresolved.append({
                "block": block.id, "suggestedQuery": block.search_terms[0] if block.search_terms else "",
                "reason": {"zh": "候选没有 LCSC 编号，无法生成可绘制操作。",
                           "en": "The candidate has no LCSC id, so no draw operation was generated."},
            })
    for item in supporting:
        selected = item.get("selected")
        if not selected:
            unresolved.append({"block": "support", **item["unresolved"]})
            continue
        prefix = PREFIXES.get(str(selected.get("category") or ""), "U")
        counters[prefix] = counters.get(prefix, 0) + 1
        bom.append({
            "designator": f"{prefix}{counters[prefix]}", "block": "support",
            "lcsc": selected.get("lcsc"), "mpn": selected.get("mpn"),
            "manufacturer": selected.get("manufacturer"), "package": selected.get("package"),
            "category": selected.get("category"), "description": selected.get("description"),
            "source": selected.get("source"), "score": selected.get("score"),
            "scoreMeaning": selected.get("scoreMeaning"), "quantity": item.get("quantity", 1),
            "alternatives": item.get("alternatives") or [], "needsDatasheetReview": True,
            "purpose": item.get("purpose"),
        })
    return bom, operations, unresolved


def _risks(requirement: Requirement) -> list[dict[str, str]]:
    risks = [{
        "zh": "这是块级设计计划，不是完成原理图；连线、取值、ERC/DRC 均未生成。",
        "en": "This is a block-level plan, not a finished schematic; connectivity, values and ERC/DRC are not generated.",
    }, {
        "zh": "候选来自本地知识库匹配，不构成设计保证；必须核对数据手册、生命周期和库存。",
        "en": "Candidates are catalogue matches, not a design guarantee; verify datasheets, lifecycle and stock.",
    }]
    if requirement.usb:
        risks.append({"zh": "USB-C 的 CC 电阻、VBUS 保护和 ESD 必须按连接器角色核对。",
                      "en": "USB-C CC resistors, VBUS protection and ESD must be verified for the connector role."})
    if requirement.battery:
        risks.append({"zh": "电池系统需要过充/过放/过流/热保护，并进行真实电池测试。",
                      "en": "Battery systems need overcharge/overdischarge/overcurrent/thermal protection and real-cell testing."})
    if requirement.wireless:
        risks.append({"zh": "无线模块需要天线净空、RF 走线和认证；模块认证不自动覆盖整机。",
                      "en": "Wireless modules need antenna clearance, RF routing and certification; module certification does not cover the whole product."})
    if any(output in requirement.outputs for output in ("motor", "esc", "servo")):
        risks.append({"zh": "电机/电调负载存在反电动势和浪涌，需验证驱动、续流和电流检测。",
                      "en": "Motor/ESC loads create back-EMF and surge; verify drivers, freewheeling and current sensing."})
    if "industrial" in requirement.constraints:
        risks.append({"zh": "工业温度范围会影响器件降额、电解电容和连接器选型。",
                      "en": "Industrial temperature ranges affect derating, electrolytic capacitors and connectors."})
    if "low_power" in requirement.constraints:
        risks.append({"zh": "低功耗产品的待机电流由稳压器静态电流和漏电决定，需要实测。",
                      "en": "Standby current is dominated by regulator quiescent current and leakage; measure it."})
    return risks


def _citations(conn: Any, requirement: Requirement, blocks: list[Block]) -> list[dict[str, Any]]:
    queries = [requirement.raw]
    queries.extend(block.title["en"] for block in blocks[:4])
    seen: set[int] = set()
    out: list[dict[str, Any]] = []
    for query in queries:
        for item in search_knowledge(conn, query, limit=4):
            if item["chunk_id"] in seen:
                continue
            seen.add(item["chunk_id"])
            out.append(item)
            if len(out) >= 8:
                return out
    return out


def plan_design(conn: Any, requirement: Requirement) -> dict[str, Any]:
    from .requirements import summarize
    from ..knowledge.importers import seed_knowledge

    before = stats(conn)
    if before["components"] == 0:
        seed_knowledge(conn)
    blocks, supporting = build_blocks(conn, requirement)
    bom, operations, unresolved = _assign_designators(blocks, supporting)
    catalog = stats(conn)
    return {
        "schema": "hw-audit.design/v1",
        "requirement": requirement.to_dict(),
        "requirementSummary": summarize(requirement),
        "summary": {
            "blocks": len(blocks), "bomCandidates": len(bom), "resolved": len(bom),
            "unresolved": len(unresolved), "catalogComponents": catalog["components"],
            "catalogDocuments": catalog["documents"],
        },
        "blocks": [block.to_dict() for block in blocks],
        "supportingComponents": supporting,
        "bomCandidates": bom,
        "unresolved": unresolved,
        "schematicPlan": {"schema": "hw-audit.draw/v1", "name": "Generated block plan",
                          "operations": operations},
        "risks": _risks(requirement),
        "nextSteps": [{
            "zh": "确认需求假设和未解析块，补齐输入电压、接口和机械约束。",
            "en": "Confirm assumptions and unresolved blocks; fill in input voltage, interfaces and mechanical constraints.",
        }, {
            "zh": "导入或同步元件库，例如 hw-audit knowledge import 或 knowledge sync。",
            "en": "Import or sync the component library, e.g. hw-audit knowledge import or knowledge sync.",
        }, {
            "zh": "核对候选数据手册、封装、生命周期和库存。",
            "en": "Verify candidate datasheets, footprints, lifecycle and stock.",
        }, {
            "zh": "补全连线、取值和保护电路，然后运行 ERC/DRC 与 crosscheck。",
            "en": "Complete connectivity, values and protection, then run ERC/DRC and crosscheck.",
        }],
        "citations": _citations(conn, requirement, blocks),
        "catalog": catalog,
    }
