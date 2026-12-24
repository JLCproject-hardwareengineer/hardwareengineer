"""Real downloadable engineering files generated from a run snapshot.

Every file is produced deterministically from the same fixtures that drive the
workflow artifacts, and only appears once the step that generates it has been
completed by a user request. The 3D modeling flow emits a genuine watertight
ASCII STL hollow enclosure (28 triangles) built from the parsed dimensions.
"""

from __future__ import annotations

import json
import math
from typing import Any

from .models import GeneratedFile
from .samples import (
    BOM_MATCHES,
    PCB_BOM_MATCHES,
    PRINT_BOM_MATCHES,
    SCENARIO_META,
    SCENARIO_STEPS,
)

JSON_MEDIA = "application/json; charset=utf-8"
CSV_MEDIA = "text/csv; charset=utf-8"
TEXT_MEDIA = "text/plain; charset=utf-8"
STL_MEDIA = "model/stl"


def _json_bytes(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    def cell(value: Any) -> str:
        text = "" if value is None else str(value)
        if any(ch in text for ch in [",", '"', "\n"]):
            return '"' + text.replace('"', '""') + '"'
        return text

    lines = [",".join(cell(col) for col in header)]
    lines.extend(",".join(cell(col) for col in row) for row in rows)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 3D model: watertight ASCII STL hollow enclosure (open-top box with rim)
# ---------------------------------------------------------------------------


def build_enclosure_stl(
    width: float = 92.4,
    depth: float = 64.0,
    height: float = 28.0,
    wall: float = 1.8,
) -> str:
    """Return an ASCII STL of a hollow open-top box with wall thickness `wall`."""
    w, d, h, t = float(width), float(depth), float(height), float(wall)
    if t <= 0 or t * 2 >= min(w, d) or t >= h:
        raise ValueError("wall thickness leaves no cavity")

    ix0, ix1 = t, w - t
    iy0, iy1 = t, d - t
    zf = t

    a = (0.0, 0.0, 0.0)
    b = (w, 0.0, 0.0)
    c = (w, d, 0.0)
    d0 = (0.0, d, 0.0)
    a1 = (0.0, 0.0, h)
    b1 = (w, 0.0, h)
    c1 = (w, d, h)
    d1 = (0.0, d, h)

    quads: list[tuple[tuple[float, float, float], ...]] = [
        # outer shell
        (a, d0, c, b),
        (a, b, b1, a1),
        (b, c, c1, b1),
        (c, d0, d1, c1),
        (d0, a, a1, d1),
        # cavity floor (+z) and inner walls (normals point into the cavity)
        ((ix0, iy0, zf), (ix1, iy0, zf), (ix1, iy1, zf), (ix0, iy1, zf)),
        ((ix0, iy0, zf), (ix0, iy0, h), (ix1, iy0, h), (ix1, iy0, zf)),
        ((ix1, iy0, zf), (ix1, iy0, h), (ix1, iy1, h), (ix1, iy1, zf)),
        ((ix1, iy1, zf), (ix1, iy1, h), (ix0, iy1, h), (ix0, iy1, zf)),
        ((ix0, iy1, zf), (ix0, iy1, h), (ix0, iy0, h), (ix0, iy0, zf)),
        # top rim (+z)
        (a1, b1, (ix1, iy0, h), (ix0, iy0, h)),
        (b1, c1, (ix1, iy1, h), (ix1, iy0, h)),
        (c1, d1, (ix0, iy1, h), (ix1, iy1, h)),
        (d1, a1, (ix0, iy0, h), (ix0, iy1, h)),
    ]

    def sub(p: tuple[float, float, float], q: tuple[float, float, float]) -> tuple[float, float, float]:
        return (p[0] - q[0], p[1] - q[1], p[2] - q[2])

    def cross(p: tuple[float, float, float], q: tuple[float, float, float]) -> tuple[float, float, float]:
        return (p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0])

    def fmt(p: tuple[float, float, float]) -> str:
        return f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}"

    lines: list[str] = [
        f"solid jlc_enclosure_{str(w).replace('.', 'p')}x{str(d).replace('.', 'p')}x{str(h).replace('.', 'p')}_w{str(t).replace('.', 'p')}",
    ]
    for quad in quads:
        p0, p1, p2, _ = quad
        n = cross(sub(p1, p0), sub(p2, p0))
        length = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2) or 1.0
        normal = (n[0] / length, n[1] / length, n[2] / length)
        for tri in ((quad[0], quad[1], quad[2]), (quad[0], quad[2], quad[3])):
            lines.append(f"  facet normal {fmt(normal)}")
            lines.append("    outer loop")
            for vertex in tri:
                lines.append(f"      vertex {fmt(vertex)}")
            lines.append("    endloop")
            lines.append("  endfacet")
    lines.append(f"endsolid {lines[0].split(' ', 1)[1]}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# PCB generation files
# ---------------------------------------------------------------------------


def _pcb_files(completed: int) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}

    if completed >= 1:
        files["pcb_requirements.json"] = {
            "kind": "json",
            "description": "需求解析与叠层 / 工艺参数",
            "step_order": 1,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "project": "STM32_ESP32_DEVBOARD_REV_B",
                    "layers": 4,
                    "board_mm": {"width": 80.0, "height": 50.0},
                    "thickness_mm": 1.6,
                    "copper_oz": 1,
                    "solder_mask": "green",
                    "silkscreen": "white",
                    "surface_finish": "ENIG 2U",
                    "quantity": 5,
                    "design_rules_mil": {"min_trace": 6, "min_space": 6},
                    "impedance": {"usb_diff_ohm": 90, "rf_single_ohm": 50},
                    "generated_by": "local-hardware-generator",
                    "disclaimer": "Fixture output for human review; re-verify in EDA before fabrication.",
                }
            ),
        }

    if completed >= 2:
        nets = [
            ("USB_DP", ["U1.12", "J1.A6", "ESD1.1"]),
            ("USB_DM", ["U1.13", "J1.A7", "ESD1.2"]),
            ("+3V3", ["U2.2", "U1.24", "U3.2", "C1.1", "C2.1", "C3.1", "C4.1"]),
            ("+5V_USB", ["J1.A4", "F1.1", "U2.3"]),
            ("GND", ["U1.23", "U2.1", "U3.20", "J1.A1", "J1.B1", "C1.2", "C2.2", "C3.2", "C4.2"]),
            ("ESP_RF", ["U3.1", "ANT1.1", "L1.2"]),
            ("SWDIO", ["U1.34", "J2.2"]),
            ("SWCLK", ["U1.37", "J2.3"]),
            ("NRST", ["U1.7", "R1.2", "C5.1", "J2.4"]),
            ("BOOT0", ["U1.44", "R2.2", "SW1.1"]),
            ("UART0_TX", ["U1.30", "U3.34"]),
            ("UART0_RX", ["U1.31", "U3.35"]),
            ("OSC_IN", ["U1.5", "Y1.1", "C6.1"]),
            ("OSC_OUT", ["U1.6", "Y1.2", "C7.1"]),
            ("LED_STATUS", ["U1.2", "R3.2", "LED1.1"]),
        ]
        netlist_lines = [
            "(export (version D)",
            "  (design (source schematic_summary.kicad_sch))",
            f"  (components {28})",
            f"  (nets {len(nets)})",
        ]
        for code, (name, nodes) in enumerate(nets, start=1):
            netlist_lines.append(f'  (net (code "{code}") (name "{name}")')
            for node in nodes:
                ref, pin = node.split(".")
                netlist_lines.append(f'    (node (ref "{ref}") (pin "{pin}"))')
            netlist_lines.append("  )")
        netlist_lines.append(")")
        files["netlist.net"] = {
            "kind": "netlist",
            "description": "KiCad S-expression 网表摘要（15 个关键网络）",
            "step_order": 2,
            "media_type": TEXT_MEDIA,
            "content": "\n".join(netlist_lines) + "\n",
        }

    if completed >= 3:
        rows = [
            [
                str(row.row_index),
                row.user_mpn,
                row.matched_mpn or "",
                row.match_status,
                "" if row.unit_price is None else f"{row.unit_price:.2f}",
                row.quantity,
                row.package or "",
                row.note or "",
            ]
            for row in PCB_BOM_MATCHES
        ]
        files["bom.csv"] = {
            "kind": "bom",
            "description": "封装分配与 BOM 匹配表（5 行）",
            "step_order": 3,
            "media_type": CSV_MEDIA,
            "content": _csv(
                ["row_index", "user_mpn", "matched_mpn", "match_status", "unit_price", "quantity", "package", "note"],
                rows,
            ),
        }

    if completed >= 4:
        placement = [
            ["U1", "LQFP-48", "38.00", "26.00", "0", "top"],
            ["U2", "SOT-223", "14.00", "34.00", "0", "top"],
            ["U3", "SMD Module", "60.00", "30.00", "0", "top"],
            ["Y1", "SMD-3225", "38.00", "12.00", "0", "top"],
            ["SW1", "SMD 5.1x5.1", "20.00", "10.00", "90", "top"],
            ["SW2", "SMD 5.1x5.1", "26.00", "10.00", "90", "top"],
            ["J1", "USB-C-16P", "6.50", "22.00", "90", "top"],
            ["J2", "HDR-1x4-2.54", "72.00", "34.00", "0", "top"],
            ["R1", "0402", "34.00", "18.00", "180", "top"],
            ["R2", "0402", "34.00", "16.00", "180", "top"],
            ["R3", "0402", "42.00", "18.00", "180", "top"],
            ["C1", "0402", "30.50", "20.00", "180", "top"],
            ["C2", "0402", "30.50", "22.00", "180", "top"],
            ["C3", "0402", "44.00", "20.00", "180", "top"],
            ["C4", "0402", "44.00", "22.00", "180", "top"],
            ["C5", "0402", "34.00", "12.00", "0", "top"],
            ["C6", "0402", "36.00", "9.50", "0", "top"],
            ["C7", "0402", "40.00", "9.50", "0", "top"],
            ["C8", "0402", "18.00", "26.00", "0", "top"],
            ["L1", "0402", "56.00", "12.00", "90", "top"],
            ["F1", "0603", "10.00", "30.00", "0", "top"],
            ["LED1", "0402", "48.00", "36.00", "0", "top"],
            ["ESD1", "SOT-23-6", "16.00", "18.00", "0", "top"],
            ["TP1", "TESTPOINT", "50.00", "44.00", "0", "top"],
            ["TP2", "TESTPOINT", "54.00", "44.00", "0", "top"],
            ["TP3", "TESTPOINT", "58.00", "44.00", "0", "top"],
            ["MH1", "MH-M3", "5.00", "5.00", "0", "top"],
            ["MH2", "MH-M3", "75.00", "45.00", "0", "top"],
        ]
        files["placement.csv"] = {
            "kind": "placement",
            "description": "28 个器件的布局坐标（mm · Top）",
            "step_order": 4,
            "media_type": CSV_MEDIA,
            "content": _csv(["designator", "footprint", "x_mm", "y_mm", "rotation_deg", "side"], placement),
        }

    if completed >= 5:
        files["routing_report.txt"] = {
            "kind": "report",
            "description": "布线布铜与阻抗控制报告",
            "step_order": 5,
            "media_type": TEXT_MEDIA,
            "content": "\n".join(
                [
                    "JLC HARDWARE AGENT · ROUTING REPORT",
                    "===================================",
                    "Project         : STM32_ESP32_DEVBOARD_REV_B",
                    "Stackup         : SIG / GND / PWR / SIG (FR-4 TG150)",
                    "Signal nets     : 46 / 46 routed (100%)",
                    "Vias            : 38 (0.30 / 0.60 mm)",
                    "USB diff pair   : USB_DP / USB_DM · 90 ohm +/-10%",
                    "RF trace        : ESP_RF · 50 ohm coplanar waveguide",
                    "Copper pour     : GND on L2/L4 + +3V3 island on L3",
                    "Trace / space   : 6 / 6 mil · 1 oz copper",
                    "Note            : Fixture summary for human review.",
                ]
            )
            + "\n",
        }

    if completed >= 6:
        files["drc_report.txt"] = {
            "kind": "report",
            "description": "DRC / DFM 检查报告（0 错误 · 1 警告）",
            "step_order": 6,
            "media_type": TEXT_MEDIA,
            "content": "\n".join(
                [
                    "JLC HARDWARE AGENT · DRC / DFM REPORT",
                    "======================================",
                    "DRC errors          : 0",
                    "DRC warnings        : 1",
                    "  - [WARN] silkscreen overlaps pad at SW1 (nudge 0.2 mm recommended)",
                    "Unconnected nets    : 0",
                    "Clearance violations: 0",
                    "Min drill / trace   : 0.30 mm / 0.15 mm",
                    "DFM verdict         : PASS with 1 cosmetic recommendation",
                ]
            )
            + "\n",
        }

    if completed >= 7:
        files["gerber_manifest.json"] = {
            "kind": "json",
            "description": "Gerber / 钻孔 / IPC-356 制造文件清单",
            "step_order": 7,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "archive": "gerber_pcb_rev_b.zip",
                    "files": [
                        {"name": "gerber_pcb_rev_b.zip", "type": "Gerber X2", "note": "full fabrication package"},
                        {"name": "BOARD_OUTLINE.gm1", "type": "mechanical", "note": "80 x 50 mm outline"},
                        {"name": "TOP.gtl", "type": "copper", "note": "top copper"},
                        {"name": "IN1.g2", "type": "copper", "note": "inner layer 1 GND"},
                        {"name": "IN2.g3", "type": "copper", "note": "inner layer 2 PWR"},
                        {"name": "BOT.gbl", "type": "copper", "note": "bottom copper"},
                        {"name": "TOP_MASK.gts", "type": "soldermask", "note": "top solder mask"},
                        {"name": "TOP_SILK.gto", "type": "silkscreen", "note": "top silkscreen"},
                        {"name": "PTH.drl", "type": "Excellon", "note": "plated through holes"},
                        {"name": "NPTH.drl", "type": "Excellon", "note": "non-plated holes"},
                        {"name": "ipc356_drill.txt", "type": "IPC-356", "note": "netlist test"},
                    ],
                    "sha256_note": "computed at export time in production adapter",
                    "generated_by": "local-hardware-generator",
                }
            ),
        }

    return files


# ---------------------------------------------------------------------------
# SMT assembly generation files
# ---------------------------------------------------------------------------


def _smt_files(completed: int) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}

    if completed >= 2:
        files["file_parse_report.json"] = {
            "kind": "json",
            "description": "Gerber / BOM / 坐标解析归档报告",
            "step_order": 2,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "gerber": "gerber_smt_v1.zip",
                    "bom_rows": 4,
                    "centroid_rows": 28,
                    "designator_match": "28/28",
                    "fiducials": 3,
                    "polarized_parts": 6,
                    "units": "mm",
                    "side": "Top",
                }
            ),
        }

    if completed >= 4:
        rows = [
            [
                row.row_index,
                row.user_mpn,
                row.matched_mpn or "",
                row.match_status,
                "" if row.unit_price is None else f"{row.unit_price:.2f}",
                row.quantity,
                row.package or "",
                row.note or "",
            ]
            for row in BOM_MATCHES
        ]
        files["bom_match_table.csv"] = {
            "kind": "bom",
            "description": "browser_use_atomic 返回的 4 行物料匹配表",
            "step_order": 4,
            "media_type": CSV_MEDIA,
            "content": _csv(
                ["row_index", "user_mpn", "matched_mpn", "match_status", "unit_price", "quantity", "package", "note"],
                rows,
            ),
        }

    if completed >= 5:
        # 28 placement points mirroring the PCB designators.
        points = [
            ("U1", "LQFP-48", 38.00, 26.00, 0, "IC"),
            ("U2", "SOT-223", 14.00, 34.00, 0, "IC"),
            ("U3", "SMD Module", 60.00, 30.00, 0, "MODULE"),
            ("Y1", "SMD-3225", 38.00, 12.00, 0, "XTAL"),
            ("SW1", "SMD 5.1x5.1", 20.00, 10.00, 90, "SWITCH"),
            ("SW2", "SMD 5.1x5.1", 26.00, 10.00, 90, "SWITCH"),
            ("J1", "USB-C-16P", 6.50, 22.00, 90, "CONN"),
            ("J2", "HDR-1x4-2.54", 72.00, 34.00, 0, "CONN"),
            ("R1", "0402", 34.00, 18.00, 180, "RES"),
            ("R2", "0402", 34.00, 16.00, 180, "RES"),
            ("R3", "0402", 42.00, 18.00, 180, "RES"),
            ("C1", "0402", 30.50, 20.00, 180, "CAP"),
            ("C2", "0402", 30.50, 22.00, 180, "CAP"),
            ("C3", "0402", 44.00, 20.00, 180, "CAP"),
            ("C4", "0402", 44.00, 22.00, 180, "CAP"),
            ("C5", "0402", 34.00, 12.00, 0, "CAP"),
            ("C6", "0402", 36.00, 9.50, 0, "CAP"),
            ("C7", "0402", 40.00, 9.50, 0, "CAP"),
            ("C8", "0402", 18.00, 26.00, 0, "CAP"),
            ("L1", "0402", 56.00, 12.00, 90, "IND"),
            ("F1", "0603", 10.00, 30.00, 0, "FUSE"),
            ("LED1", "0402", 48.00, 36.00, 0, "LED"),
            ("ESD1", "SOT-23-6", 16.00, 18.00, 0, "ESD"),
            ("TP1", "TESTPOINT", 50.00, 44.00, 0, "TP"),
            ("TP2", "TESTPOINT", 54.00, 44.00, 0, "TP"),
            ("TP3", "TESTPOINT", 58.00, 44.00, 0, "TP"),
            ("MH1", "MH-M3", 5.00, 5.00, 0, "HOLE"),
            ("MH2", "MH-M3", 75.00, 45.00, 0, "HOLE"),
        ]
        rows = [
            [ref, fp, f"{x:.2f}", f"{y:.2f}", rot, "Top", "Y" if kind in {"IC", "MODULE", "SWITCH", "CONN", "LED", "ESD"} else "N", kind]
            for ref, fp, x, y, rot, kind in points
        ]
        files["placement_centroid.csv"] = {
            "kind": "csv",
            "description": "28 个贴装点坐标与极性标记（mm · Top）",
            "step_order": 5,
            "media_type": CSV_MEDIA,
            "content": _csv(["designator", "footprint", "mid_x_mm", "mid_y_mm", "rotation_deg", "side", "polarized", "category"], rows),
        }

    if completed >= 6:
        files["feeder_setup.csv"] = {
            "kind": "csv",
            "description": "12 支飞达料站分配表",
            "step_order": 6,
            "media_type": CSV_MEDIA,
            "content": _csv(
                ["feeder", "width_mm", "part", "package", "qty_per_board", "nozzle"],
                [
                    ["F01", 8, "10k 0402 resistor", "0402", 6, "N1-0.4"],
                    ["F02", 8, "1k 0402 resistor", "0402", 2, "N1-0.4"],
                    ["F03", 8, "100nF 0402 capacitor", "0402", 6, "N2-0.4"],
                    ["F04", 8, "10uF 0402 capacitor", "0402", 2, "N2-0.4"],
                    ["F05", 12, "AMS1117-3.3", "SOT-223", 1, "N3-0.8"],
                    ["F06", 8, "ESD SOT-23-6", "SOT-23-6", 1, "N3-0.5"],
                    ["F07", 8, "8MHz crystal", "SMD-3225", 1, "N2-0.6"],
                    ["F08", 16, "STM32F103C8T6", "LQFP-48", 1, "N4-0.5"],
                    ["F09", 12, "USB-C 16P", "SMD", 1, "N5-0.8"],
                    ["F10", 8, "Tact switch", "SMD 5.1x5.1", 2, "N3-0.7"],
                    ["F11", 16, "ESP32-S3-WROOM-1-N8", "SMD Module", 1, "N5-1.0"],
                    ["F12", 8, "Inductor / fuse / LED", "0402/0603", 3, "N2-0.5"],
                ],
            ),
        }
        files["smt_program.json"] = {
            "kind": "json",
            "description": "SMT 贴片程序（设备 / 吸嘴 / 节拍 / 飞达）",
            "step_order": 6,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "machine": "Panasonic NPM-W2",
                    "heads": 8,
                    "nozzles": ["N1-0.4", "N2-0.4", "N2-0.5", "N2-0.6", "N3-0.5", "N3-0.7", "N3-0.8", "N4-0.5"],
                    "feeder_count": 12,
                    "placement_points": 28,
                    "theoretical_cph": 12500,
                    "placement_seconds": 38,
                    "changeover_minutes": 8,
                    "first_article_check": ["polarity", "solder joint"],
                    "side": "Top",
                }
            ),
        }

    if completed >= 7:
        files["stencil_spec.json"] = {
            "kind": "json",
            "description": "钢网与拼板规格",
            "step_order": 7,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "type": "laser-cut lead-free stencil",
                    "thickness_mm": 0.12,
                    "min_aperture_mm": 0.30,
                    "area_ratio": 0.72,
                    "frame_mm": {"width": 370, "height": 470},
                    "panelization": {"cols": 1, "rows": 1, "process_edge_mm": 5},
                    "tooling_holes": 4,
                    "fiducials": 3,
                }
            ),
        }

    if completed >= 8:
        files["reflow_profile.csv"] = {
            "kind": "csv",
            "description": "SAC305 无铅 8 温区回流焊曲线",
            "step_order": 8,
            "media_type": CSV_MEDIA,
            "content": _csv(
                ["zone", "top_c", "bottom_c", "note"],
                [
                    ["Z1", 160, 155, "soak start"],
                    ["Z2", 175, 170, "soak"],
                    ["Z3", 195, 190, "ramp"],
                    ["Z4", 235, 230, "reflow"],
                    ["Z5", 250, 245, "peak zone"],
                    ["Z6", 230, 225, "cooling start"],
                    ["Z7", 205, 200, "cooling"],
                    ["Z8", 160, 155, "cooling end"],
                ],
            ),
        }

    return files


# ---------------------------------------------------------------------------
# 3D print modeling generation files
# ---------------------------------------------------------------------------


def _print_files(completed: int) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}

    if completed >= 2:
        files["board_constraints.json"] = {
            "kind": "json",
            "description": "从 Gerber 提取的板框 / 接口 / 限高约束",
            "step_order": 2,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "pcb_outline_mm": {"width": 80.0, "height": 50.0, "corner_radius": 2.0},
                    "mounting_holes": {"count": 4, "thread": "M3", "pitch_mm": {"x": 74.0, "y": 44.0}},
                    "max_component_height_mm": 8.5,
                    "clearance_above_pcb_mm": 2.0,
                    "openings": [
                        {"name": "USB-C", "size_mm": [9.2, 3.4]},
                        {"name": "SWD", "size_mm": [10.2, 5.0]},
                        {"name": "antenna_keepout", "size_mm": [12.0, 8.0]},
                    ],
                    "target_enclosure_mm": {"width": 92.0, "depth": 64.0, "height": 28.0},
                }
            ),
        }

    if completed >= 3:
        files["enclosure_features.json"] = {
            "kind": "json",
            "description": "外壳结构与装配特征",
            "step_order": 3,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "shell": {"type": "two-part snap enclosure", "split_z_mm": 14.0},
                    "nominal_wall_mm": 2.4,
                    "heat_insert_bosses": {"count": 4, "outer_diameter_mm": 6.2, "insert": "M3 OD4.2 x L5.7"},
                    "cooling_slots": {"count": 6, "size_mm": [2.0, 14.0]},
                    "snap_fits": {"count": 4, "interference_mm": 0.15},
                    "tolerance_mm": 0.25,
                }
            ),
        }

    if completed >= 4:
        stl = build_enclosure_stl(width=92.4, depth=64.0, height=28.0, wall=1.8)
        files["enclosure.stl"] = {
            "kind": "stl",
            "description": "可打印壳体 STL（92.4×64×28 mm · 壁厚 1.8 mm · 28 面片）",
            "step_order": 4,
            "media_type": STL_MEDIA,
            "content": stl,
        }

    if completed >= 5:
        files["model_params.json"] = {
            "kind": "json",
            "description": "模型打印参数提取结果（含 2 项差异）",
            "step_order": 5,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "expected": {
                        "dimensions_mm": [92.0, 64.0, 28.0],
                        "wall_thickness_mm": 2.4,
                        "layer_height_mm": 0.20,
                        "material": "PETG",
                        "infill_percent": 25,
                        "tolerance_mm": 0.25,
                    },
                    "parsed": {
                        "dimensions_mm": [92.4, 64.0, 28.0],
                        "wall_thickness_mm": 1.8,
                        "layer_height_mm": 0.20,
                        "material": "PETG",
                        "infill_percent": 15,
                        "tolerance_mm": 0.25,
                    },
                    "mismatches": ["wall_thickness", "infill"],
                    "safety": "Order submission stays disabled until every mismatch is resolved by a human.",
                }
            ),
        }

    if completed >= 6:
        files["print_dfm_report.txt"] = {
            "kind": "report",
            "description": "可打印性 / 壁厚 / 公差检查报告",
            "step_order": 6,
            "media_type": TEXT_MEDIA,
            "content": "\n".join(
                [
                    "JLC HARDWARE AGENT · 3D PRINT DFM REPORT",
                    "========================================",
                    "Parsed wall thickness : 1.8 mm (expected 2.4 mm)  [DIFF]",
                    "Parsed infill         : 15% (expected 25%)          [DIFF]",
                    "Min printable wall    : 0.8 mm  PASS (thin side)",
                    "Max overhang          : 48 deg  PASS (support-free)",
                    "Max bridge            : 6.0 mm  PASS",
                    "Fit clearance         : 0.25 mm per side PASS",
                    "Print orientation     : bottom down, no support",
                    "Verdict               : printable; wall / infill need human decision",
                ]
            )
            + "\n",
        }

    if completed >= 7:
        files["slice_estimate.json"] = {
            "kind": "json",
            "description": "切片与耗材 / 工时估算（按解析值）",
            "step_order": 7,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "layer_height_mm": 0.20,
                    "nozzle_mm": 0.4,
                    "infill_percent_parsed": 15,
                    "support": "none",
                    "single_set": {"filament_g": 96, "filament_m": 3.2, "print_time": "4h10m"},
                    "two_sets": {"filament_g": 192, "print_time": "8h20m"},
                    "brim_mm": 5,
                }
            ),
        }

    return files


# ---------------------------------------------------------------------------
# Generic scenario files
# ---------------------------------------------------------------------------


def _generic_files(scenario: str, completed: int) -> dict[str, dict[str, Any]]:
    total = len(SCENARIO_STEPS[scenario])
    if completed < total:
        return {}
    meta = SCENARIO_META[scenario]
    if scenario == "bom_sourcing":
        rows = [
            [r.row_index, r.user_mpn, r.matched_mpn or "", r.match_status, r.unit_price or "", r.quantity, r.package or ""]
            for r in BOM_MATCHES
        ]
        return {
            "bom_sourcing_report.csv": {
                "kind": "csv",
                "description": "BOM 配单匹配与确认清单",
                "step_order": total,
                "media_type": CSV_MEDIA,
                "content": _csv(["row_index", "user_mpn", "matched_mpn", "match_status", "unit_price", "quantity", "package"], rows),
            }
        }
    if scenario == "fa_market":
        return {
            "fa_quote_snapshot.json": {
                "kind": "json",
                "description": "FA 商城交期 / MOQ 询价快照（只读）",
                "step_order": total,
                "media_type": JSON_MEDIA,
                "content": _json_bytes(
                    {
                        "target_mpn": "ESP32-S3-WROOM-1-N8",
                        "alternatives": [
                            {"mpn": "ESP32-S3-WROOM-1-N8R2", "lead_time_days": 7, "moq": 1, "unit_price": 21.50, "note": "adds 2MB PSRAM"},
                            {"mpn": "ESP32-S3-WROOM-1-N16R8", "lead_time_days": 10, "moq": 1, "unit_price": 26.80, "note": "different flash/psram"},
                        ],
                        "auto_inquiry": False,
                        "manual_confirmation_required": True,
                    }
                ),
            }
        }
    return {
        "part_selection_summary.json": {
            "kind": "json",
            "description": "LDO 选型与规格书关键参数摘要",
            "step_order": total,
            "media_type": JSON_MEDIA,
            "content": _json_bytes(
                {
                    "requirement": {"vin_max_v": 3.6, "iout_a": 1.0, "package": "SOT-23-5"},
                    "candidates": [
                        {"mpn": "ME6211C33M5G-N", "vin_max_v": 6.0, "iout_a": 0.5, "note": "current below requirement"},
                        {"mpn": "XC6220B331MR-G", "vin_max_v": 5.5, "iout_a": 1.0, "dropout_mv": 260, "theta_ja_c_w": 120},
                        {"mpn": "RT9193-33GB", "vin_max_v": 5.5, "iout_a": 0.3, "note": "current below requirement"},
                    ],
                    "datasheet_extracted": True,
                    "manual_review_required": True,
                }
            ),
        }
    }


def generate_output_files(scenario: str, completed: int) -> dict[str, dict[str, Any]]:
    """All downloadable files unlocked at `completed` steps (name -> spec)."""
    if scenario == "pcb_prototype":
        files = _pcb_files(completed)
    elif scenario == "smt_assembly":
        files = _smt_files(completed)
    elif scenario == "print_modeling":
        files = _print_files(completed)
    else:
        files = _generic_files(scenario, completed)
    return files


def list_outputs(scenario: str, completed: int) -> list[GeneratedFile]:
    files = generate_output_files(scenario, completed)
    result: list[GeneratedFile] = []
    for name, spec in files.items():
        result.append(
            GeneratedFile(
                name=name,
                kind=spec["kind"],
                description=spec["description"],
                step_order=spec["step_order"],
                media_type=spec["media_type"],
                size_bytes=len(spec["content"].encode("utf-8")),
            )
        )
    return result


def read_output(scenario: str, completed: int, file_name: str) -> dict[str, Any] | None:
    files = generate_output_files(scenario, completed)
    spec = files.get(file_name)
    if spec is None:
        return None
    return {"name": file_name, **spec}
