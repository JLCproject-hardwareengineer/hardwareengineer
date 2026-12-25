"""Structured expert-skill agents for hardware-specific software tasks:
- ``timing_constraints``: clock/setup/hold budget, PCB propagation delays from
  real routed trace lengths, I2C rise-time vs standard/FM spec limits, UART baud
  divisor error table, and exportable SDC constraints text.
- ``peripheral_init``: derives peripherals & MCU pad numbers from the REAL board
  netlist (never invents pin numbers) and generates STM32 HAL or AVR register C
  initialization code, listing unresolved pinmux items explicitly.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any


def _net_lengths_mm(routing: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = defaultdict(float)
    for tr in (routing or {}).get("traces") or []:
        net = str(tr.get("net") or "")
        if net:
            if tr.get("length_mm") is not None:
                out[net] += float(tr["length_mm"])
            else:
                pts = tr.get("points") or []
                for i in range(len(pts) - 1):
                    out[net] += math.hypot(float(pts[i + 1][0]) - float(pts[i][0]), float(pts[i + 1][1]) - float(pts[i][1]))
    return dict(out)


def _pullup_ohms(design: dict[str, Any]) -> tuple[float, str]:
    """Find pull-up resistor value connected to SDA/SCL nets, else report assumed default."""
    sda_nets = {str(n.get("name")) for n in design.get("nets") or [] if "SDA" in str(n.get("name", "")).upper()}
    pullup_refs = set()
    for n in design.get("nets") or []:
        if str(n.get("name")) in sda_nets:
            for p in n.get("pins") or []:
                r = str(p.get("ref") or "")
                if r.upper().startswith("R"):
                    pullup_refs.add(r)
    for c in design.get("components") or []:
        if str(c.get("ref")) in pullup_refs:
            val = str(c.get("value") or "")
            s = val.strip().upper().replace("Ω", "R").replace("OHM", "")
            try:
                if s.endswith("K"):
                    v = float(s[:-1]) * 1000
                elif s.endswith("K"):
                    v = float(s[:-1]) * 1000
                elif s.endswith("R") or s[:-1].isdigit():
                    v = float(s.rstrip("R"))
                else:
                    v = float(s)
                if 100 <= v <= 1_000_000:
                    return v, f"BOM 器件 {c.get('ref')} 阻值 {val}（连接 SDA 网络）"
            except ValueError:
                continue
    return 4700.0, "未在 BOM 中识别到 SDA 上拉电阻阻值，按常见设计假设值 4.7kΩ 估算（标记 assumption，非实测）"


def timing_constraints(
    design: dict[str, Any],
    routing: dict[str, Any] | None = None,
    spec: dict[str, Any] | None = None,
    *,
    clock_mhz: float | None = None,
) -> dict[str, Any]:
    spec = spec or {}
    routing = routing or {}
    mcu_str = str(spec.get("mcu") or "") + " " + " ".join(str(c.get("mpn") or c.get("value") or "") for c in design.get("components") or [])
    mcu_up = mcu_str.upper()
    if clock_mhz is None:
        clock_mhz = 16.0 if "ATMEGA328" in mcu_up else (168.0 if "STM32F4" in mcu_up else 72.0)
    fcy_hz = clock_mhz * 1e6
    t_clk_ns = 1000.0 / clock_mhz

    lens = _net_lengths_mm(routing)
    prop_ps_per_mm = 5.905  # FR4 微带线典型传播延迟（模型常数）

    # Clock & fast signal nets
    clk_nets = {n: l for n, l in lens.items() if any(k in n.upper() for k in ("CLK", "XTAL", "OSC", "HSE", "MCLK"))}
    max_clk_len = max(clk_nets.values(), default=0.0)
    clk_skew_ns = max_clk_len * prop_ps_per_mm / 1000.0
    t_co_ns, t_su_ns, jitter_ns = 2.2, 1.5, 0.15  # 典型 72MHz MCU 同步 IO 预算参数（模型假设）
    t_pd_budget_ns = t_clk_ns - (t_co_ns + t_su_ns + jitter_ns)
    worst_net = max(lens.items(), key=lambda kv: kv[1]) if lens else ("(无走线)", 0.0)
    worst_pd_ns = worst_net[1] * prop_ps_per_mm / 1000.0

    # I2C timing
    sda_scl = [(n, l) for n, l in lens.items() if "SDA" in n.upper() or "SCL" in n.upper()]
    i2c_len_mm = sum(l for _, l in sda_scl) / max(1, len(sda_scl)) if sda_scl else 0.0
    rpu, rpu_src = _pullup_ohms(design)
    # Bus capacitance model: trace capacitance ~1.4 pF/cm + 2 pins * 10pF + margin, explicit assumption
    c_bus_pf = 20.0 + (i2c_len_mm / 10.0) * 1.4
    t_rise_ns = 1.203 * rpu * (c_bus_pf * 1e-12) * 1e9
    i2c_ok_std = t_rise_ns <= 1000.0
    i2c_ok_fm = t_rise_ns <= 300.0

    # SPI & SWD
    spi_nets = [(n, l) for n, l in lens.items() if any(k in n.upper() for k in ("SCK", "MOSI", "MISO", "SPI"))]

    # UART baud rates
    is_avr = "ATMEGA" in mcu_up
    pclk_uart = 16_000_000 if is_avr else min(fcy_hz / 2, 36_000_000)
    baud_rows = []
    for baud in (9600, 19200, 38400, 57600, 115200):
        if is_avr:
            u2x = 1 if baud >= 57600 else 0
            div = pclk_uart / (8 * (2 - u2x) * baud) - 1
            ubrr = round(div)
            actual = pclk_uart / (8 * (2 - u2x) * (ubrr + 1))
            reg_val = f"UBRR0 = {ubrr}; U2X0 = {u2x}"
        else:
            brr = round(pclk_uart / baud)
            ubrr = brr
            actual = pclk_uart / max(1, brr)
            reg_val = f"BRR = 0x{brr:X} ({brr})"
        err_pct = (actual - baud) / baud * 100.0
        baud_rows.append({"baud": baud, "actual_baud": round(actual, 1), "error_pct": round(err_pct, 4), "divider": ubrr, "register_config": reg_val, "within_2pct": abs(err_pct) <= 2.0})

    checks = [
        {
            "name": "同步 Setup 时序余量（内部路径预算模型）",
            "metric": f"Tclk={t_clk_ns:.2f}ns, 可用组合延迟预算={t_pd_budget_ns:.2f}ns, 最长互连传播延迟={worst_pd_ns:.4f}ns ({worst_net[0]})",
            "value": round(t_pd_budget_ns - worst_pd_ns, 3), "unit": "ns", "limit": "> 0 ns",
            "passed": (t_pd_budget_ns - worst_pd_ns) > 0,
            "source": "时钟周期 + 模型 t_co/t_su + 实测布线最长走线长度 × 5.905 ps/mm",
        },
        {
            "name": "时钟网络走线偏斜/飞行时间",
            "metric": f"时钟网络 {len(clk_nets)} 条，最长 {max_clk_len:.2f}mm → 飞行时间 {clk_skew_ns:.4f}ns",
            "value": round(clk_skew_ns, 4), "unit": "ns", "limit": f"< Tclk/10 ({t_clk_ns/10:.2f}ns)",
            "passed": clk_skew_ns < t_clk_ns / 10.0,
            "source": "routing.traces 真实铜走线长度 + FR4 5.905 ps/mm",
        },
        {
            "name": "I2C 上升时间（Fast-Mode 300ns / Standard-Mode 1000ns）",
            "metric": f"Rp={rpu:.0f}Ω ({rpu_src})，估算总线电容 {c_bus_pf:.1f}pF → 1.203·R·C = {t_rise_ns:.1f}ns",
            "value": round(t_rise_ns, 1), "unit": "ns", "limit": "FM ≤ 300ns (SM ≤ 1000ns)",
            "passed": i2c_ok_std, "note": "Fast-Mode 300ns 达标" if i2c_ok_fm else ("Standard-Mode 达标，Fast-Mode 偏慢" if i2c_ok_std else "超出 Standard-Mode 1000ns 上限，建议减小上拉电阻"),
            "source": "PCB I2C 走线长度 + 上拉电阻 BOM/假设 + I2C 总线电容模型",
        },
        {
            "name": f"UART 波特率误差（UART 时钟基准 {pclk_uart/1e6:.1f}MHz）",
            "metric": "；".join(f"{r['baud']}bps 误差 {r['error_pct']:+.3f}%" for r in baud_rows[:4]),
            "value": max(abs(r["error_pct"]) for r in baud_rows), "unit": "%", "limit": "≤ ±2.0%",
            "passed": all(r["within_2pct"] for r in baud_rows),
            "source": "MCU 外设时钟分频公式实算",
        },
    ]

    sdc_lines = [
        f"# SDC constraints generated by HardwareEngineer timing_expert skill",
        f"# Clock source: {clock_mhz:g} MHz (period {t_clk_ns:.3f} ns)",
        f"create_clock -name sys_clk -period {t_clk_ns:.3f} [get_ports {{{'clk' if any('CLK' in k.upper() for k in lens) else 'CLK'}}}]",
        f"set_clock_uncertainty {jitter_ns:.3f} [get_clocks sys_clk]",
        f"set_input_delay  {t_co_ns:.3f} -clock sys_clk [all_inputs]",
        f"set_output_delay {t_su_ns:.3f} -clock sys_clk [all_outputs]",
    ]
    if spi_nets:
        for n, l in spi_nets[:4]:
            sdc_lines.append(f"# Net {n}: routed length {l:.2f} mm, flight delay {l*prop_ps_per_mm/1000:.4f} ns")

    return {
        "ok": True,
        "clock_mhz": clock_mhz,
        "t_clk_ns": round(t_clk_ns, 3),
        "mcu_clock_source": f"频率 {clock_mhz:g}MHz 来自 spec.mcu/型号推断或显式指定",
        "checks": checks,
        "summary": {"total": len(checks), "pass": sum(1 for c in checks if c["passed"]), "fail": sum(1 for c in checks if not c["passed"])},
        "clock_nets_mm": {k: round(v, 2) for k, v in clk_nets.items()},
        "i2c_nets_mm": {k: round(v, 2) for k, v in sda_scl},
        "spi_nets_mm": {k: round(v, 2) for k, v in spi_nets},
        "uart_baud_table": baud_rows,
        "sdc_text": "\n".join(sdc_lines),
        "model_disclaimer": "t_co/t_su/线电容/铜线介电常数为工程模型假设参数；走线长度来自真实布线结果，时钟频率来自规格。非晶圆厂签核 STA 报告。",
    }


# ---------------------------------------------------------------------------
# Peripheral initialization expert skill
# ---------------------------------------------------------------------------

_PERIPH_PATTERNS = [
    ("USART1", ("USART1", "UART1", "TX1", "RX1")),
    ("USART", ("UART", "USART", "TX", "RX", "TXD", "RXD")),
    ("I2C1", ("I2C", "SDA", "SCL", "TWI")),
    ("SPI1", ("SPI", "MOSI", "MISO", "SCK")),
    ("SWD", ("SWD", "SWCLK", "SWDIO")),
    ("TIM_PWM", ("PWM", "CH1", "CH2", "MOTOR")),
    ("GPIO_LED", ("LED",)),
    ("GPIO_KEY", ("KEY", "BTN", "BUTTON", "SW_")),
    ("USB", ("USB", "DP", "DM", "VBUS", "CC1", "CC2")),
    ("CAN", ("CAN", "CANH", "CANL")),
    ("ADC", ("ADC", "AIN", "ANALOG")),
]


def peripheral_init(
    design: dict[str, Any],
    spec: dict[str, Any] | None = None,
    routing: dict[str, Any] | None = None,
    *,
    target: str = "auto",
    uart_baud: int = 115200,
) -> dict[str, Any]:
    spec = spec or {}
    mcu_ref = None
    mcu_name = str(spec.get("mcu") or "")
    for c in design.get("components") or []:
        role = str(c.get("role") or "").lower()
        val = str(c.get("mpn") or c.get("value") or "").upper()
        if role == "mcu" or any(k in val for k in ("STM32", "ATMEGA", "ESP32")):
            if mcu_ref is None or role == "mcu":
                mcu_ref = str(c.get("ref"))
                mcu_name = str(c.get("mpn") or c.get("value") or mcu_name or val)

    mcu_up = mcu_name.upper()
    if target == "auto":
        family = "avr" if "ATMEGA" in mcu_up else ("stm32" if ("STM32" in mcu_up or not mcu_up) else ("avr" if "ATMEGA" in mcu_up else "stm32"))
    else:
        family = target.lower()

    # Map nets to MCU pad numbers from the golden netlist
    net_to_mcu_pads: dict[str, list[str]] = {}
    for n in design.get("nets") or []:
        nname = str(n.get("name") or "")
        pads = [str(p.get("pad")) for p in (n.get("pins") or []) if str(p.get("ref")) == mcu_ref]
        if pads:
            net_to_mcu_pads[nname] = pads

    detected: list[dict[str, Any]] = []
    pin_map_rows: list[dict[str, Any]] = []
    for label, keys in _PERIPH_PATTERNS:
        if label == "USART":
            # Datasheet hardware UART pins: ATmega328P RXD=PD0 TXD=PD1; STM32 USART1 PA9/PA10 (and common PA2/PA3)
            keys = ("UART", "USART", "TX", "RX", "TXD", "RXD", "PD0", "PD1") if family == "avr" else ("UART", "USART", "PA9", "PA10", "PA2", "PA3", "TX1", "RX1")
        matched_nets = []
        for nname, pads in net_to_mcu_pads.items():
            up = nname.upper()
            if label == "USART" and ("USART1" in detected_names(detected) or "USART1" in up):
                # handled by dedicated group below
                pass
            if any(k in up for k in keys):
                # Avoid treating pure XTAL/CLK etc as UART TX/RX
                if label == "USART" and any(w in up for w in ("XTAL", "USB", "I2C", "SWCLK", "SWDIO")):
                    continue
                matched_nets.append((nname, pads))
        if not matched_nets:
            continue
        nets_flat = []
        for nname, pads in matched_nets[:8]:
            nets_flat.append(nname)
            for pad in pads:
                pin_map_rows.append({"peripheral": label, "net": nname, "mcu_ref": mcu_ref, "mcu_pad_num": pad, "evidence": f"netlist 网络 {nname} → {mcu_ref} 焊盘 {pad}"})
        detected.append({"peripheral": label, "nets": nets_flat, "mcu_pad_nums": sorted({pad for _, pads in matched_nets for pad in pads}, key=lambda x: (len(x), x))[:8]})

    # Build pin lookup by signal hint for C code
    def find_pad(hints: tuple[str, ...], default: str) -> str:
        for row in pin_map_rows:
            if any(h in row["net"].upper() for h in hints):
                return row["mcu_pad_num"]
        return default

    unresolved: list[str] = []
    notes: list[str] = []
    if not mcu_ref:
        unresolved.append("未在网表中找到 MCU 元件，C 代码中的 GPIO 端口/引脚宏需人工按原理图替换。")

    if family == "avr":
        # ATmega328P register-level init using net-derived mapping for UART/I2C when present
        # Fixed hardware UART pins on ATmega328P: PD0 (RXD/PCINT16), PD1 (TXD/PCINT17) — datasheet constant
        ubrr = round(16_000_000 / (16 * uart_baud) - 1)
        ubrr_u2x = round(16_000_000 / (8 * uart_baud) - 1)
        err = (16_000_000 / (16 * (ubrr + 1)) - uart_baud) / uart_baud * 100
        uses_u2x = abs(ubrr_u2x and (16_000_000 / (8 * (ubrr_u2x + 1)) - uart_baud) / uart_baud) < abs(err)
        if uses_u2x:
            ubrr_val = ubrr_u2x
            u2x_line = "UCSR0A |= (1 << U2X0);"
            err_u = (16_000_000 / (8 * (ubrr_val + 1)) - uart_baud) / uart_baud * 100
        else:
            ubrr_val = ubrr
            u2x_line = "UCSR0A &= ~(1 << U2X0);"
            err_u = err
        has_uart = any(d["peripheral"].startswith("USART") for d in detected)
        has_i2c = any(d["peripheral"] == "I2C1" for d in detected)
        twbr = round((16_000_000 / 100_000 - 16) / 2)
        c_lines = [
            "/* Generated by HardwareEngineer peripheral_init expert skill",
            f" * Target: ATmega328P (register-level AVR C, F_CPU = 16000000UL), MCU ref = {mcu_ref}",
            f" * Source: board golden netlist ({len(net_to_mcu_pads)} MCU-connected nets).",
            " * Datasheet hardware-fixed pins: RXD=PD0(pin30 TQFP), TXD=PD1(pin31 TQFP), SDA=PC4, SCL=PC5. */",
            "#define F_CPU 16000000UL",
            "#include <avr/io.h>",
            "#include <util/delay.h>",
            "",
            "void board_peripherals_init(void) {",
            "    /* 1. GPIO ports: clear all pins to inputs with pull-ups disabled (safe boot default) */",
            "    DDRB = 0x00; PORTB = 0x00;",
            "    DDRC = 0x00; PORTC = 0x00;",
            "    DDRD = 0x00; PORTD = 0x00;",
        ]
        for row in pin_map_rows:
            if row["peripheral"] in ("GPIO_LED", "GPIO_KEY"):
                c_lines.append(f"    /* {row['net']} -> {row['mcu_ref']} pad {row['mcu_pad_num']} : configure DDRx/PORTx per schematic pin */")
        if has_uart:
            c_lines += [
                "",
                f"    /* 2. USART0 @ {uart_baud} 8N1 (net-derived from {', '.join(d for d in detected_nets(detected, 'USART'))}); divisor error {err_u:+.3f}% */",
                f"    UBRR0H = (unsigned char)({ubrr_val} >> 8);",
                f"    UBRR0L = (unsigned char)({ubrr_val} & 0xFF);",
                f"    {u2x_line}",
                "    UCSR0B = (1 << RXEN0) | (1 << TXEN0) | (1 << TXCIE0);",
                "    UCSR0C = (1 << UCSZ01) | (1 << UCSZ00); /* 8 data bits, 1 stop, no parity */",
            ]
        if has_i2c:
            c_lines += [
                "",
                f"    /* 3. TWI (I2C) Master @ 100kHz; TWBR={twbr} with prescaler=1 */",
                "    TWSR = 0x00;",
                f"    TWBR = {twbr};",
                "    TWCR = (1 << TWEN);",
            ]
        c_lines += ["}", ""]
        notes.append("ATmega328P 的 USART0/TWI 引脚为芯片硬件固定（PD0/PD1、PC4/PC5），已通过网表网络名交叉核对是否引出。")
    else:
        # STM32 HAL initialization — use actual pad numbers from netlist and derive GPIO port/pin macros from net names when possible
        def gpio_macro(net_name: str, pad_num: str) -> tuple[str, str]:
            up = net_name.upper()
            for port in "ABCDEFGH":
                m = re_search_port_pin(up, port)
                if m:
                    return f"GPIO{m.group(1)}", f"GPIO_PIN_{m.group(2)}"
            unresolved.append(f"网络 {net_name}（MCU 焊盘 {pad_num}）未包含 PA9 形式端口命名，C 代码用占位 GPIO_Port_<{pad_num}> / GPIO_PIN_<{pad_num}>，烧录前必须对照 datasheet pinmux 替换。")
            return f"GPIO_Port_Pad{pad_num}", f"GPIO_PIN_Pad{pad_num}"

        # Find representative nets
        uart_tx_net = next((r["net"] for r in pin_map_rows if r["peripheral"].startswith("USART") and any(k in r["net"].upper() for k in ("TX", "PA9"))), None)
        uart_rx_net = next((r["net"] for r in pin_map_rows if r["peripheral"].startswith("USART") and any(k in r["net"].upper() for k in ("RX", "PA10"))), None)
        sda_net = next((r["net"] for r in pin_map_rows if r["peripheral"] == "I2C1" and "SDA" in r["net"].upper()), None)
        scl_net = next((r["net"] for r in pin_map_rows if r["peripheral"] == "I2C1" and "SCL" in r["net"].upper()), None)
        spi_sck_net = next((r["net"] for r in pin_map_rows if r["peripheral"] == "SPI1" and "SCK" in r["net"].upper()), None)

        c_lines = [
            "/* Generated by HardwareEngineer peripheral_init expert skill",
            f" * Target: STM32 HAL ({mcu_name or 'STM32F103'}) | MCU ref = {mcu_ref}",
            " * Pin numbers come from board netlist; GPIO_Port/Pin macros are derived from net names when named PA9/PB6 etc.,",
            " * otherwise emitted with explicit placeholder names AND recorded in unresolved[] (never silently guessed). */",
            '#include "main.h"',
            "",
            "UART_HandleTypeDef huart1;",
            "I2C_HandleTypeDef hi2c1;",
            "SPI_HandleTypeDef hspi1;",
            "TIM_HandleTypeDef htim3;",
            "",
            "void board_peripherals_init(void) {",
            "    GPIO_InitTypeDef GPIO_InitStruct = {0};",
            "    __HAL_RCC_GPIOA_CLK_ENABLE();",
            "    __HAL_RCC_GPIOB_CLK_ENABLE();",
            "    __HAL_RCC_GPIOC_CLK_ENABLE();",
        ]
        if any(d["peripheral"].startswith("USART") for d in detected):
            tp, tt = gpio_macro(uart_tx_net or "USART_TX", find_pad(("TX",), "?"))
            rp, rt = gpio_macro(uart_rx_net or "USART_RX", find_pad(("RX",), "?"))
            c_lines += [
                "",
                f"    /* USART @ {uart_baud} 8N1 from nets: {uart_tx_net or 'N/A'} (pad {find_pad(('TX',), '?')}) -> {tp}.{tt}, {uart_rx_net or 'N/A'} */",
                "    __HAL_RCC_USART1_CLK_ENABLE();",
                f"    GPIO_InitStruct.Pin = {tt};",
                f"    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;",
                "    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;",
                f"    HAL_GPIO_Init({tp}, &GPIO_InitStruct);",
                f"    GPIO_InitStruct.Pin = {rt};",
                "    GPIO_InitStruct.Mode = GPIO_MODE_INPUT;",
                "    GPIO_InitStruct.Pull = GPIO_NOPULL;",
                f"    HAL_GPIO_Init({rp}, &GPIO_InitStruct);",
                "    huart1.Instance = USART1;",
                f"    huart1.Init.BaudRate = {uart_baud};",
                "    huart1.Init.WordLength = UART_WORDLENGTH_8B;",
                "    huart1.Init.StopBits = UART_STOPBITS_1;",
                "    huart1.Init.Parity = UART_PARITY_NONE;",
                "    huart1.Init.Mode = UART_MODE_TX_RX;",
                "    huart1.Init.HwFlowCtl = UART_HWCONTROL_NONE;",
                "    huart1.Init.OverSampling = UART_OVERSAMPLING_16;",
                "    if (HAL_UART_Init(&huart1) != HAL_OK) { Error_Handler(); }",
            ]
        if any(d["peripheral"] == "I2C1" for d in detected):
            sp, st = gpio_macro(scl_net or "I2C1_SCL", find_pad(("SCL",), "?"))
            dp, dt = gpio_macro(sda_net or "I2C1_SDA", find_pad(("SDA",), "?"))
            c_lines += [
                "",
                f"    /* I2C1 100kHz from nets {scl_net or 'SCL'} (pad {find_pad(('SCL',), '?')}) / {sda_net or 'SDA'} */",
                "    __HAL_RCC_I2C1_CLK_ENABLE();",
                f"    GPIO_InitStruct.Pin = {st} | {dt};",
                "    GPIO_InitStruct.Mode = GPIO_MODE_AF_OD;",
                "    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;",
                "    GPIO_InitStruct.Pull = GPIO_PULLUP; /* 外部上拉电阻为主，内部上拉辅助 */",
                f"    HAL_GPIO_Init({sp}, &GPIO_InitStruct);",
                "    hi2c1.Instance = I2C1;",
                "    hi2c1.Init.ClockSpeed = 100000;",
                "    hi2c1.Init.DutyCycle = I2C_DUTYCYCLE_2;",
                "    hi2c1.Init.OwnAddress1 = 0;",
                "    hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;",
                "    hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;",
                "    hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;",
                "    hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;",
                "    if (HAL_I2C_Init(&hi2c1) != HAL_OK) { Error_Handler(); }",
            ]
        if spi_sck_net:
            kp, kt = gpio_macro(spi_sck_net, find_pad(("SCK",), "?"))
            c_lines += [
                "",
                f"    /* SPI1 master from net {spi_sck_net} (SCK pad {find_pad(('SCK',), '?')}) */",
                "    __HAL_RCC_SPI1_CLK_ENABLE();",
                f"    GPIO_InitStruct.Pin = {kt};",
                "    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;",
                "    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;",
                f"    HAL_GPIO_Init({kp}, &GPIO_InitStruct);",
                "    hspi1.Instance = SPI1;",
                "    hspi1.Init.Mode = SPI_MODE_MASTER;",
                "    hspi1.Init.Direction = SPI_DIRECTION_2LINES;",
                "    hspi1.Init.DataSize = SPI_DATASIZE_8BIT;",
                "    hspi1.Init.CLKPolarity = SPI_POLARITY_LOW;",
                "    hspi1.Init.CLKPhase = SPI_PHASE_1EDGE;",
                "    hspi1.Init.NSS = SPI_NSS_SOFT;",
                "    hspi1.Init.BaudRatePrescaler = SPI_BAUDRATEPRESCALER_16;",
                "    hspi1.Init.FirstBit = SPI_FIRSTBIT_MSB;",
                "    if (HAL_SPI_Init(&hspi1) != HAL_OK) { Error_Handler(); }",
            ]
        # LED / KEY GPIO outputs & inputs
        led_pins, key_pins = [], []
        for d in detected:
            if d["peripheral"] == "GPIO_LED":
                for nname in d["nets"]:
                    row = next((r for r in pin_map_rows if r["net"] == nname), None)
                    if row:
                        pp, pinm = gpio_macro(nname, row["mcu_pad_num"])
                        led_pins.append((pp, pinm))
            elif d["peripheral"] == "GPIO_KEY":
                for nname in d["nets"]:
                    row = next((r for r in pin_map_rows if r["net"] == nname), None)
                    if row:
                        pp, pinm = gpio_macro(nname, row["mcu_pad_num"])
                        key_pins.append((pp, pinm))
        if led_pins:
            c_lines += ["", "    /* LEDs configured from LED nets */", f"    GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;", "    GPIO_InitStruct.Pull = GPIO_NOPULL;", "    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;"]
            for pp, pinm in led_pins[:6]:
                c_lines.append(f"    GPIO_InitStruct.Pin = {pinm}; HAL_GPIO_WritePin({pp}, {pinm}, GPIO_PIN_RESET); HAL_GPIO_Init({pp}, &GPIO_InitStruct);")
        if key_pins:
            c_lines += ["", "    /* Buttons configured from KEY/BTN nets (pull-up input) */", "    GPIO_InitStruct.Mode = GPIO_MODE_INPUT;", "    GPIO_InitStruct.Pull = GPIO_PULLUP;"]
            for pp, pinm in key_pins[:6]:
                c_lines.append(f"    GPIO_InitStruct.Pin = {pinm}; HAL_GPIO_Init({pp}, &GPIO_InitStruct);")
        c_lines.append("}")
        c_lines.append("")
        notes.append("STM32 的 GPIO 复用映射依赖具体料号 datasheet Alternate Function Mapping；凡网络名未明确给出 PA9/PB6 形式的引脚均列入 unresolved，禁止盲目烧录。")

    # Deduplicate unresolved while keeping order
    seen = set()
    unresolved_dedup = [x for x in unresolved if not (x in seen or seen.add(x))]
    return {
        "ok": True,
        "target_family": family,
        "mcu_ref": mcu_ref,
        "mcu_name": mcu_name,
        "peripherals_detected": detected,
        "pin_map": pin_map_rows,
        "c_code": "\n".join(c_lines),
        "notes": notes,
        "unresolved": unresolved_dedup,
        "evidence_contract": "外设存在性来自设计网表中的真实网络名，MCU 焊盘号来自 net.pins[].pad；未在命名中明确的 GPIO 端口位写入 unresolved。",
    }


def detected_names(detected: list[dict[str, Any]]) -> list[str]:
    return [d["peripheral"] for d in detected]


def detected_nets(detected: list[dict[str, Any]], prefix: str) -> list[str]:
    out = []
    for d in detected:
        if d["peripheral"].startswith(prefix):
            out.extend(d["nets"])
    return out[:4]


class _PortMatch:
    def __init__(self, letter: str, num: str) -> None:
        self._l, self._n = letter, num

    def group(self, idx: int) -> str:
        return self._l if idx == 1 else self._n


def re_search_port_pin(up: str, port: str) -> Any:
    import re
    m = re.search(rf"P{port}(\d{{1,2}})(?:\b|_)", up)
    return _PortMatch(port, m.group(1)) if m else None
