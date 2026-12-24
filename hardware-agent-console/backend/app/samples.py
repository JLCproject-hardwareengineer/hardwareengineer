"""Deterministic hardware fixtures and local generation builders.

The console is request-driven: every workflow step is executed when the user
sends a request. This module owns the deterministic engineering outputs each
step contributes (PCB generation, SMT assembly generation, 3D modeling
generation, plus BOM / FA / part-search fixtures). When a live AI Agent API is
configured its reply and review notes enrich the step report; the structured
artifacts themselves stay reproducible and auditable.

No invented stock claims are exposed as live data: this is an explicit
acceptance fixture set for the console.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import (
    ActiveAtomic,
    Artifacts,
    BomMatchRow,
    CartItem,
    GateInfo,
    GenerationArtifact,
    GenerationSection,
    GenerationTable,
    GerberCheckArtifact,
    GerberField,
    OrderSnapshot,
    SectionItem,
)

GATE_FEE = GateInfo(
    id="gate_fee_confirm",
    title="费用确认审批门",
    description="工作流已停在费用确认页；人工确认费用与参数快照后才允许恢复执行。",
)
GATE_MANUAL = GateInfo(
    id="gate_manual_takeover",
    title="人工接管门",
    description="运行处于阻塞状态，需人工接管后才能回到审批流程。",
)

WAITING_ORDER_NO = "待生成"

SCENARIO_META: dict[str, dict[str, Any]] = {
    "pcb_prototype": {
        "workflow_id": "wf_pcb_prototype_v1",
        "workflow_name": "PCB 打样下单",
        "prefix": "PCB",
        "order_no": "PCB-20261217-0417",
        "gerber_file": "gerber_pcb_rev_b.zip",
        "process": "4 层 FR-4 打样",
        "atomic_fields": ["layer_count", "dimensions", "thickness", "drc_errors"],
        "atomic_target": "https://www.jlc.com/pcb/order",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "pcb",
        "generation_title": "PCB 生成工作台",
        "generation_subtitle": "需求 → 原理图 / 网表 → 封装 BOM → 版图 → 布线 → DRC → Gerber → 工艺报价",
        "default_prompt": "设计一块 4 层 STM32+ESP32 开发板，80×50 mm、1.6 mm 板厚、沉金工艺、5 片打样；生成原理图网表、版图、DRC 并导出 Gerber。",
    },
    "smt_assembly": {
        "workflow_id": "wf_smt_assembly_v1",
        "workflow_name": "SMT 贴片下单",
        "prefix": "SMT",
        "order_no": "SMT-20261217-0842",
        "gerber_file": "gerber_smt_v1.zip",
        "process": "SMT 单面贴片",
        "atomic_fields": ["mpn", "package", "unit_price"],
        "atomic_target": "https://www.jlc.com/smt/order",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "smt",
        "generation_title": "SMT 贴片生成工作台",
        "generation_subtitle": "Gerber + BOM + 坐标 → 匹配表 → 极性校验 → 贴片程序 → 钢网 → 回流曲线 → 费用快照",
        "default_prompt": "按 5 片 PCBA 打样生成 SMT 贴片方案：解析 Gerber/BOM/坐标，输出匹配表、贴片程序、钢网和回流焊曲线，缺料型号先标出来不要自动替换。",
    },
    "bom_sourcing": {
        "workflow_id": "wf_bom_sourcing_v1",
        "workflow_name": "BOM 配单",
        "prefix": "BOM",
        "order_no": "BOM-20261217-0931",
        "gerber_file": "gerber_ref_v1.zip",
        "process": "BOM 配单 · 人工确认替代料",
        "atomic_fields": ["mpn", "stock_qty", "unit_price"],
        "atomic_target": "https://www.jlc.com/bom/order",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "bom",
        "generation_title": "BOM 配单工作台",
        "generation_subtitle": "上传 BOM → 解析位号封装 → 库存 / 阶梯价 → 替代料确认 → 配单报价",
        "default_prompt": "配 5 套 BOM，替代料必须标注差异，不允许自动替换缺料型号。",
    },
    "fa_market": {
        "workflow_id": "wf_fa_market_v1",
        "workflow_name": "FA 商城询价",
        "prefix": "FA",
        "order_no": "FA-20261217-0208",
        "gerber_file": "gerber_fa_v1.zip",
        "process": "FA 商城 · 交期与 MOQ 核对",
        "atomic_fields": ["mpn", "lead_time", "moq"],
        "atomic_target": "https://www.jlc.com/fa/quote",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "fa",
        "generation_title": "FA 商城询价工作台",
        "generation_subtitle": "输入 FA 需求 → 检索可替代料 → 提取交期 / MOQ → 询价快照",
        "default_prompt": "为 ESP32-S3-WROOM-1-N8 找 FA 商城可替代料，核对交期和 MOQ，不要自动询价。",
    },
    "part_search": {
        "workflow_id": "wf_part_search_v1",
        "workflow_name": "器件搜索与规格书",
        "prefix": "SRC",
        "order_no": "SRC-20261217-0156",
        "gerber_file": "gerber_ref_v1.zip",
        "process": "器件检索 · 规格书人工复核",
        "atomic_fields": ["mpn", "package", "datasheet_url"],
        "atomic_target": "https://www.jlc.com/parts/search",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "part",
        "generation_title": "器件搜索与规格书工作台",
        "generation_subtitle": "输入器件规格 → 参数化检索 → 提取规格书关键参数 → 选型摘要",
        "default_prompt": "找一颗 3.3V 输入、1A 输出、SOT-23-5 封装的 LDO，并提取规格书关键参数。",
    },
    "print_modeling": {
        "workflow_id": "wf_print_modeling_v1",
        "workflow_name": "3D 打印建模",
        "prefix": "3DP",
        "order_no": "3DP-20261217-0625",
        "gerber_file": "enclosure_rev_a.step",
        "process": "3D 打印 · PETG 外壳",
        "atomic_fields": ["wall_thickness", "infill", "support_rule"],
        "atomic_target": "https://www.jlc.com/3d/print/order",
        "vnc_env": "SKYVERN_VNC_URL",
        "generation_kind": "model3d",
        "generation_title": "3D 打印建模工作台",
        "generation_subtitle": "需求 → 板框 / 限高 → 外壳结构 → STL / STEP 模型 → 打印参数 → 可打印性 → 切片估算 → 报价",
        "default_prompt": "根据 4 层 80×50 mm 板框生成 PETG 外壳 3D 模型（92×64×28 mm，壁厚 2.4 mm、层高 0.20 mm、填充 25%、装配公差 ±0.25 mm），并核对可打印性。",
    },
}

# Ordered pre-gate steps per scenario. Titles mirror the pre-gate node titles in
# frontend/public/workflows/<scenario>.json so the canvas and engine agree.
SCENARIO_STEPS: dict[str, list[tuple[str, str]]] = {
    "pcb_prototype": [
        ("capture_requirements", "解析 PCB 需求"),
        ("generate_schematic", "生成原理图与网表"),
        ("generate_footprints_bom", "生成封装与 BOM"),
        ("generate_layout", "生成 PCB 版图"),
        ("route_impedance", "布线布铜与阻抗控制"),
        ("run_drc_dfm", "运行 DRC / DFM 检查"),
        ("export_gerber", "导出 Gerber + 钻孔"),
        ("parse_gerber", "解析 Gerber 参数"),
        ("select_process", "选择打样工艺"),
    ],
    "smt_assembly": [
        ("capture_smt_requirements", "解析 SMT 贴片需求"),
        ("upload_files", "上传 Gerber / BOM / 坐标"),
        ("check_pcb_params", "核对 PCB 与工艺参数"),
        ("extract_matches", "生成 BOM 物料匹配表"),
        ("validate_centroid", "生成贴片坐标与极性校验"),
        ("generate_program", "生成 SMT 贴片程序"),
        ("generate_stencil", "生成钢网与拼板方案"),
        ("generate_reflow_quote", "生成回流曲线与费用快照"),
    ],
    "bom_sourcing": [
        ("upload_bom", "上传 BOM"),
        ("parse_parts", "解析位号与封装"),
        ("query_stock", "查询库存与价格"),
        ("extract_alternatives", "提取替代料"),
    ],
    "fa_market": [
        ("input_fa_demand", "输入 FA 需求"),
        ("search_alternatives", "检索可替代料"),
        ("extract_lead_time", "提取交期与 MOQ"),
    ],
    "part_search": [
        ("input_spec", "输入器件规格"),
        ("search_parts", "参数化器件检索"),
        ("extract_datasheet", "提取规格书"),
    ],
    "print_modeling": [
        ("capture_model_requirements", "解析 3D 建模需求"),
        ("extract_board_constraints", "提取板框 / 接口 / 限高"),
        ("design_enclosure", "生成外壳结构与装配特征"),
        ("generate_model", "生成 3D 模型 STL / STEP"),
        ("extract_model_params", "提取模型打印参数"),
        ("check_printability", "壁厚 / 公差 / 可打印性核对"),
        ("slice_estimate", "切片与耗材 / 工时估算"),
        ("select_print_process", "选择打印工艺与后处理"),
    ],
}

# Engine label per pre-gate step (mirrors node types in the preset JSON).
STEP_ENGINES: dict[str, list[str]] = {
    "pcb_prototype": [
        "skyvern_block",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "skyvern_block",
    ],
    "smt_assembly": [
        "skyvern_block",
        "skyvern_block",
        "api_or_cli",
        "browser_use_atomic",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
    ],
    "bom_sourcing": ["skyvern_block", "api_or_cli", "api_or_cli", "browser_use_atomic"],
    "fa_market": ["skyvern_block", "browser_use_atomic", "browser_use_atomic"],
    "part_search": ["skyvern_block", "browser_use_atomic", "browser_use_atomic"],
    "print_modeling": [
        "skyvern_block",
        "api_or_cli",
        "api_or_cli",
        "api_or_cli",
        "browser_use_atomic",
        "api_or_cli",
        "api_or_cli",
        "skyvern_block",
    ],
}


def step_engine(scenario: str, step_index: int) -> str:
    engines = STEP_ENGINES.get(scenario, [])
    if 0 <= step_index < len(engines):
        return engines[step_index]
    return "api_or_cli"


# ---------------------------------------------------------------------------
# Gerber / model parsed parameter fixtures
# ---------------------------------------------------------------------------

GERBER_FIELDS: list[GerberField] = [
    GerberField(key="layers", label="层数", expected="4 层", parsed="2 层", mismatch=True),
    GerberField(key="dimensions", label="尺寸", expected="80 × 50 mm", parsed="80.0 × 50.0 mm"),
    GerberField(key="thickness", label="板厚", expected="1.6 mm", parsed="1.6 mm"),
    GerberField(key="copper", label="铜厚", expected="1 oz", parsed="1 oz"),
    GerberField(key="solder_mask", label="阻焊颜色", expected="绿色", parsed="绿色"),
    GerberField(key="quantity", label="数量", expected="10 pcs", parsed="5 pcs", mismatch=True),
]

PCB_GERBER_FIELDS: list[GerberField] = [
    GerberField(key="layers", label="层数", expected="4 层", parsed="2 层", mismatch=True),
    GerberField(key="dimensions", label="尺寸", expected="80 × 50 mm", parsed="80.0 × 50.0 mm"),
    GerberField(key="thickness", label="板厚", expected="1.6 mm", parsed="1.6 mm"),
    GerberField(key="copper", label="铜厚", expected="1 oz", parsed="0.5 oz", mismatch=True),
    GerberField(key="solder_mask", label="阻焊颜色", expected="绿色", parsed="绿色"),
    GerberField(key="quantity", label="数量", expected="5 pcs", parsed="5 pcs"),
]

PRINT_FIELDS: list[GerberField] = [
    GerberField(key="dimensions", label="外形尺寸", expected="92 × 64 × 28 mm", parsed="92.4 × 64.0 × 28.0 mm"),
    GerberField(key="wall_thickness", label="壁厚", expected="2.4 mm", parsed="1.8 mm", mismatch=True),
    GerberField(key="layer_height", label="层高", expected="0.20 mm", parsed="0.20 mm"),
    GerberField(key="material", label="材料", expected="PETG", parsed="PETG"),
    GerberField(key="infill", label="填充率", expected="25%", parsed="15%", mismatch=True),
    GerberField(key="tolerance", label="装配公差", expected="±0.25 mm", parsed="±0.25 mm"),
]

BOM_MATCHES: list[BomMatchRow] = [
    BomMatchRow(
        row_index=1,
        user_mpn="STM32F103C8T6",
        matched_mpn="STM32F103C8T6",
        match_status="exact",
        unit_price=8.64,
        quantity=5,
        package="LQFP-48",
        note="原型号、封装与极性完全一致",
    ),
    BomMatchRow(
        row_index=2,
        user_mpn="AMS1117-3.3",
        matched_mpn="AMS1117-3.3",
        match_status="exact",
        unit_price=0.42,
        quantity=10,
        package="SOT-223",
        note="原型号完全匹配",
    ),
    BomMatchRow(
        row_index=3,
        user_mpn="ESP32-S3-WROOM-1-N8",
        matched_mpn="ESP32-S3-WROOM-1-N8R2",
        match_status="partial",
        unit_price=21.50,
        quantity=5,
        package="SMD Module",
        note="N8 → N8R2：增加 2MB PSRAM，需确认固件兼容",
    ),
    BomMatchRow(
        row_index=4,
        user_mpn="TS-1187A-B-A-B",
        matched_mpn=None,
        match_status="none",
        unit_price=None,
        quantity=10,
        package="SMD 5.1×5.1",
        note="嘉立创匹配结果为空，需人工指定型号或跳过",
    ),
]

PCB_BOM_MATCHES: list[BomMatchRow] = [
    *[row.model_copy(deep=True) for row in BOM_MATCHES],
    BomMatchRow(
        row_index=5,
        user_mpn="YXC-8.000M-3225",
        matched_mpn="YXC-8.000M-3225",
        match_status="exact",
        unit_price=1.35,
        quantity=5,
        package="SMD-3225",
        note="8 MHz 无源晶振，负载电容 12 pF 完全一致",
    ),
]

PRINT_BOM_MATCHES: list[BomMatchRow] = [
    BomMatchRow(
        row_index=1,
        user_mpn="PETG-BLACK-1KG",
        matched_mpn="PETG-BLACK-1KG",
        match_status="exact",
        unit_price=89.00,
        quantity=1,
        package="1.75 mm / 1 kg",
        note="常用打印耗材，原型号完全匹配",
    ),
    BomMatchRow(
        row_index=2,
        user_mpn="M3-HEAT-INSERT-OD4.2",
        matched_mpn="M3-HEAT-INSERT-OD4.2",
        match_status="exact",
        unit_price=0.35,
        quantity=8,
        package="OD 4.2 × L 5.7 mm",
        note="热熔铜螺母，封装尺寸完全一致",
    ),
    BomMatchRow(
        row_index=3,
        user_mpn="M3x8-SCREW-SS304",
        matched_mpn="M3x10-SCREW-SS304",
        match_status="partial",
        unit_price=0.22,
        quantity=8,
        package="M3 × 10 mm",
        note="长度 8 → 10 mm：需确认沉孔深度是否足够",
    ),
    BomMatchRow(
        row_index=4,
        user_mpn="SILICA-GEL-DESICCANT",
        matched_mpn=None,
        match_status="none",
        unit_price=None,
        quantity=2,
        package="5 g / 包",
        note="未匹配到干燥剂，需人工指定或跳过该行",
    ),
]

PRINT_CART: list[CartItem] = [
    CartItem(name="3D 打印服务费（PETG）", spec="0.20 mm 层高 · 2 套", qty=2, unit_price=68.00, subtotal=136.00),
    CartItem(name="外壳后处理（去支撑 / 打磨）", spec="喷砂 · 2 套", qty=2, unit_price=12.00, subtotal=24.00),
    CartItem(name="热熔铜螺母 M3", spec="4 颗/套", qty=2, unit_price=6.50, subtotal=13.00),
    CartItem(name="结构校验与切片报告", spec="STL + G-code 预览", qty=1, unit_price=15.00, subtotal=15.00),
]

PCB_CART: list[CartItem] = [
    CartItem(name="PCB 打样（4 层 · 80×50 mm）", spec="FR-4 TG150 · 5 片", qty=5, unit_price=18.00, subtotal=90.00),
    CartItem(name="阻抗测试条", spec="50Ω ±10%", qty=1, unit_price=15.00, subtotal=15.00),
    CartItem(name="飞针测试", spec="全测", qty=1, unit_price=20.00, subtotal=20.00),
    CartItem(name="沉金表面处理", spec="2U 金厚", qty=5, unit_price=6.00, subtotal=30.00),
]

SMT_CART: list[CartItem] = [
    CartItem(name="SMT 贴片加工费", spec="单面 · 5 片", qty=5, unit_price=8.00, subtotal=40.00),
    CartItem(name="PCB 打样", spec="4 层 · 80×50 mm", qty=5, unit_price=12.00, subtotal=60.00),
    CartItem(name="物料套件", spec="4 项 · 按匹配单价", qty=5, unit_price=30.56, subtotal=152.80),
    CartItem(name="无铅钢网", spec="80×50 mm", qty=1, unit_price=25.00, subtotal=25.00),
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Order snapshots
# ---------------------------------------------------------------------------


def _waiting_order(at: str) -> OrderSnapshot:
    return OrderSnapshot(
        order_no=WAITING_ORDER_NO,
        snapshot_at=at,
        read_only=True,
        selection_mode="manual_confirmed",
        params={},
        cart=[],
        subtotal=0.0,
        engineering_fee=0.0,
        total=0.0,
        target_url="https://www.jlc.com/",
    )


def _order_for(scenario: str, meta: dict[str, Any], at: str) -> OrderSnapshot:
    if scenario == "pcb_prototype":
        params = {
            "工艺": meta["process"],
            "层数": "4 层",
            "尺寸": "80 × 50 mm",
            "板厚": "1.6 mm",
            "铜厚": "1 oz",
            "阻焊颜色": "绿色",
            "表面处理": "沉金 2U",
            "数量": "5 片",
        }
        cart = PCB_CART
        subtotal, engineering_fee, total = 155.00, 25.00, 180.00
    elif scenario == "print_modeling":
        params = {
            "工艺": meta["process"],
            "材料": "PETG",
            "层高": "0.20 mm",
            "壁厚": "2.4 mm",
            "填充率": "25%",
            "数量": "2 套",
        }
        cart = PRINT_CART
        subtotal, engineering_fee, total = 188.00, 12.50, 200.50
    else:
        params = {
            "工艺": meta["process"],
            "层数": "4 层",
            "板厚": "1.6 mm",
            "铜厚": "1 oz",
            "阻焊颜色": "绿色",
            "数量": "5 片",
        }
        cart = SMT_CART
        subtotal, engineering_fee, total = 277.80, 17.40, 295.20

    return OrderSnapshot(
        order_no=meta["order_no"],
        snapshot_at=at,
        read_only=True,
        selection_mode="manual_confirmed",
        params=params,
        cart=[item.model_copy(deep=True) for item in cart],
        subtotal=subtotal,
        engineering_fee=engineering_fee,
        total=total,
        target_url="https://www.jlc.com/",
    )


# ---------------------------------------------------------------------------
# Generation workbench sections (rich, step-gated)
# ---------------------------------------------------------------------------


def _i(label: str, value: str, detail: str | None = None) -> SectionItem:
    return SectionItem(label=label, value=value, detail=detail)


def _s(
    key: str,
    title: str,
    summary: str,
    items: list[SectionItem],
    table: GenerationTable | None = None,
) -> GenerationSection:
    return GenerationSection(key=key, title=title, summary=summary, items=items, table=table)


def _pcb_sections() -> list[GenerationSection]:
    return [
        _s(
            "pcb_requirements",
            "PCB 需求解析",
            "识别为 4 层 STM32 + ESP32 开发板打样需求，锁定叠层、外形、工艺与人工确认边界。",
            [
                _i("层数", "4 层"),
                _i("外形尺寸", "80 × 50 mm"),
                _i("板厚 / 铜厚", "1.6 mm / 1 oz"),
                _i("阻焊 / 丝印", "绿色 / 白色"),
                _i("表面处理", "沉金 2U"),
                _i("打样数量", "5 片"),
                _i("设计规则", "最小线宽/线距 6/6 mil"),
                _i("阻抗控制", "USB 90Ω 差分 · 射频 50Ω 单端"),
            ],
        ),
        _s(
            "pcb_schematic",
            "原理图与网表",
            "生成层次化原理图 KICAD 工程与 S-expression 网表，共 28 个器件、46 个网络。",
            [
                _i("主控 MCU", "STM32F103C8T6 · LQFP-48"),
                _i("无线模组", "ESP32-S3-WROOM-1-N8 · SMD"),
                _i("电源", "AMS1117-3.3 · SOT-223"),
                _i("接口", "USB Type-C / SWD / UART / BOOT"),
                _i("器件 / 网络", "28 器件 · 46 网络"),
                _i("网表格式", "KiCad S-expression"),
            ],
            GenerationTable(
                title="关键网络",
                columns=["网络名", "类别", "连接引脚"],
                rows=[
                    ["USB_DP", "差分 90Ω", "U1.12 · J1.A6 · ESD1.1"],
                    ["USB_DM", "差分 90Ω", "U1.13 · J1.A7 · ESD1.2"],
                    ["+3V3", "电源", "U2.2 · U1.24 · U3.2 · C1..C8"],
                    ["+5V_USB", "电源", "J1.A4 · F1.1 · U2.3"],
                    ["ESP_RF", "射频 50Ω", "U3.1 · ANT1.1 · L1.2"],
                    ["SWDIO", "调试", "U1.34 · J2.2"],
                ],
            ),
        ),
        _s(
            "pcb_footprints_bom",
            "封装分配与 BOM",
            "28 个器件全部映射到嘉立创基础库封装；BOM 共 5 行，其中 2 行需人工确认。",
            [
                _i("封装种类", "14 种"),
                _i("贴装器件", "28 / 28（无插件）"),
                _i("BOM 行数", "5 行"),
                _i("基础库命中", "3 行（完全匹配）"),
                _i("需人工确认", "2 行（部分匹配 1 · 无匹配 1）"),
                _i("极性器件", "6 个（需坐标/丝印双重校验）"),
            ],
            GenerationTable(
                title="BOM 摘要",
                columns=["位号", "MPN", "封装", "数量"],
                rows=[
                    ["U1", "STM32F103C8T6", "LQFP-48", "1"],
                    ["U2", "AMS1117-3.3", "SOT-223", "1"],
                    ["U3", "ESP32-S3-WROOM-1-N8", "SMD Module", "1"],
                    ["SW1, SW2", "TS-1187A-B-A-B", "SMD 5.1×5.1", "2"],
                    ["Y1", "YXC-8.000M-3225", "SMD-3225", "1"],
                ],
            ),
        ),
        _s(
            "pcb_layout",
            "PCB 版图与布局",
            "完成 80×50 mm 四层板布局：电源区、主控区、射频区、接口区分区摆放，板框与定位孔已锁定。",
            [
                _i("板框", "80 × 50 mm · 圆角 R2"),
                _i("叠层", "SIG / GND / PWR / SIG（FR-4 TG150）"),
                _i("功能分区", "电源 · 主控 · 射频 · 接口"),
                _i("器件放置", "28 / 28"),
                _i("定位孔", "4 × M3（孔距 74 × 44 mm）"),
                _i("射频净空", "天线区域全层禁铜 12 × 8 mm"),
            ],
            GenerationTable(
                title="布局关键坐标",
                columns=["位号", "封装", "X (mm)", "Y (mm)", "旋转"],
                rows=[
                    ["U1", "LQFP-48", "38.0", "26.0", "0°"],
                    ["U2", "SOT-223", "14.0", "34.0", "0°"],
                    ["U3", "SMD Module", "60.0", "30.0", "0°"],
                    ["J1", "USB-C 16P", "6.5", "22.0", "90°"],
                    ["Y1", "SMD-3225", "38.0", "12.0", "0°"],
                ],
            ),
        ),
        _s(
            "pcb_routing",
            "布线布铜与阻抗控制",
            "46 个信号网络全部布通（100%），USB 差分 90Ω、射频 50Ω 按阻抗线宽完成并铺铜。",
            [
                _i("信号网络", "46 / 46 已布通（100%）"),
                _i("过孔", "38 个（0.3/0.6 mm）"),
                _i("差分对", "USB_DP/DM · 90Ω ±10%"),
                _i("射频线", "ESP_RF · 50Ω 共面波导"),
                _i("铺铜", "GND 双层 + PWR 电源岛"),
                _i("线宽 / 线距", "6 / 6 mil · 1 oz 铜厚"),
            ],
        ),
        _s(
            "pcb_drc",
            "DRC / DFM 检查",
            "DRC 0 错误，DFM 最小孔径与线宽满足 4 层打样工艺；仅 1 条丝印压焊盘建议需在投板前微调。",
            [
                _i("DRC 错误", "0"),
                _i("DRC 警告", "1（丝印压焊盘 SW1）"),
                _i("未连接网络", "0"),
                _i("安全间距违规", "0"),
                _i("最小孔径 / 线宽", "0.3 mm / 0.15 mm"),
                _i("DFM 结论", "通过 · 1 条可制造性建议"),
            ],
        ),
        _s(
            "pcb_gerber",
            "Gerber + 钻孔导出",
            "导出 11 个制造文件：4 层铜箔、阻焊、丝印、板框、2 个 Excellon 钻孔与 IPC-356 网表。",
            [
                _i("文件总数", "11 个"),
                _i("层文件", "TOP / IN1 / IN2 / BOT / SM / SP / SS / OUT"),
                _i("钻孔文件", "PTH.drl · NPTH.drl（Excellon）"),
                _i("网表测试", "IPC-356 1 份"),
                _i("压缩包", "gerber_pcb_rev_b.zip"),
                _i("校验", "SHA256 已生成 · 可追溯"),
            ],
            GenerationTable(
                title="制造文件清单",
                columns=["文件名", "类型", "说明"],
                rows=[
                    ["gerber_pcb_rev_b.zip", "Gerber X2", "完整打样包"],
                    ["BOARD_OUTLINE.gm1", "机械层", "80×50 mm 板框"],
                    ["PTH.drl / NPTH.drl", "Excellon", "金属化 / 非金属化孔"],
                    ["ipc356_drill.txt", "IPC-356", "网络连通性测试"],
                ],
            ),
        ),
        _s(
            "pcb_parse_check",
            "Gerber 解析核对",
            "解析 Gerber 后发现 2 项与期望参数不一致（层数、铜厚），提交订单保持禁用直到人工逐行处理。",
            [
                _i("解析层数", "2 层 ≠ 期望 4 层"),
                _i("解析铜厚", "0.5 oz ≠ 期望 1 oz"),
                _i("解析尺寸", "80.0 × 50.0 mm ✓"),
                _i("解析板厚", "1.6 mm ✓"),
                _i("解析阻焊", "绿色 ✓"),
                _i("安全门禁", "2 项差异未处理 → 禁止提交"),
            ],
        ),
        _s(
            "pcb_process_quote",
            "打样工艺与费用快照",
            "选择 4 层 FR-4 TG150 沉金打样工艺，生成只读订单快照（5 片 · 预估合计 ¥180.00），后续动作仅限人工确认。",
            [
                _i("打样工艺", "4 层 FR-4 TG150"),
                _i("表面处理", "沉金 2U"),
                _i("交期", "3–4 天"),
                _i("工程费", "¥25.00"),
                _i("预估合计", "¥180.00"),
                _i("选型模式", "人工确认 · 只读快照"),
            ],
        ),
    ]


def _smt_sections() -> list[GenerationSection]:
    return [
        _s(
            "smt_requirements",
            "SMT 贴片需求解析",
            "识别为 5 片单面 SMT 打样：Top 面 28 个贴装点、4 行 BOM、3 个 Mark 点，缺料不得自动替换。",
            [
                _i("贴片面", "Top 单面贴装"),
                _i("PCBA 数量", "5 片"),
                _i("贴装点数", "28 个"),
                _i("最小封装", "0402"),
                _i("极性器件", "6 个"),
                _i("特殊约束", "缺料仅标注，不自动替换"),
            ],
        ),
        _s(
            "smt_files",
            "Gerber / BOM / 坐标解析",
            "完成制造文件归档与解析：Gerber 层识别成功，BOM 4 行、坐标 28 行，位号一致性 28/28。",
            [
                _i("Gerber 文件", "gerber_smt_v1.zip"),
                _i("BOM 行数", "4 行"),
                _i("坐标行数", "28 行（mm 单位）"),
                _i("位号一致性", "28 / 28 ✓"),
                _i("Mark 点", "3 个（板角 1 mm 圆）"),
                _i("极性校验", "6 个器件 · 极性标记已读取"),
            ],
        ),
        _s(
            "smt_param_check",
            "PCB 与工艺参数核对",
            "Gerber 解析发现层数与数量 2 项差异；工艺边 5 mm、板厚 1.6 mm、阻焊绿色等其余参数一致。",
            [
                _i("层数", "解析 2 层 ≠ 期望 4 层"),
                _i("数量", "解析 5 pcs ≠ 期望 10 pcs"),
                _i("板厚 / 尺寸", "1.6 mm · 80 × 50 mm ✓"),
                _i("阻焊 / 铜厚", "绿色 · 1 oz ✓"),
                _i("工艺边", "5 mm"),
                _i("拼板方式", "1 × 1"),
            ],
        ),
        _s(
            "smt_bom_match",
            "BOM 物料匹配表",
            "browser_use_atomic 提取 4 行匹配：2 行完全匹配（绿色，自动确认），1 行部分匹配（黄色），1 行无匹配（红色）。",
            [
                _i("BOM 总行数", "4 行"),
                _i("完全匹配", "2 行（自动确认）"),
                _i("部分匹配", "1 行（ESP32-S3-N8 → N8R2）"),
                _i("无匹配", "1 行（TS-1187A-B-A-B）"),
                _i("安全规则", "部分 / 无匹配必须逐行人工处理"),
                _i("选型模式", "只读展示 · 人工确认"),
            ],
            GenerationTable(
                title="匹配结果（browser_use_atomic）",
                columns=["#", "BOM 型号", "匹配型号", "状态", "单价"],
                rows=[
                    ["01", "STM32F103C8T6", "STM32F103C8T6", "完全匹配", "¥8.64"],
                    ["02", "AMS1117-3.3", "AMS1117-3.3", "完全匹配", "¥0.42"],
                    ["03", "ESP32-S3-WROOM-1-N8", "ESP32-S3-WROOM-1-N8R2", "部分匹配", "¥21.50"],
                    ["04", "TS-1187A-B-A-B", "—", "无匹配", "—"],
                ],
            ),
        ),
        _s(
            "smt_centroid",
            "贴片坐标与极性校验",
            "28 个贴装坐标全部落在焊盘中心 ±0.05 mm，6 个极性器件方向与丝印一致，无偏移风险。",
            [
                _i("坐标条目", "28 / 28"),
                _i("极性器件", "6 / 6 方向校验通过"),
                _i("偏移风险", "0"),
                _i("旋转角度", "0° / 90° / 180° / 270°"),
                _i("高度限值", "最高器件 2.4 mm（模组）"),
                _i("坐标文件", "pick_place.csv · mm · Top"),
            ],
            GenerationTable(
                title="坐标示例",
                columns=["位号", "封装", "X (mm)", "Y (mm)", "旋转"],
                rows=[
                    ["U1", "LQFP-48", "38.00", "26.00", "0°"],
                    ["U2", "SOT-223", "14.00", "34.00", "0°"],
                    ["U3", "SMD Module", "60.00", "30.00", "0°"],
                    ["SW1", "SMD 5.1×5.1", "20.00", "10.00", "90°"],
                    ["C1", "0402", "30.50", "20.00", "180°"],
                ],
            ),
        ),
        _s(
            "smt_program",
            "SMT 贴片程序",
            "生成松下 NPM-W2 贴片程序：12 支飞达、8 吸嘴贴装头、28 点，理论 CPH 12,500，预计贴装 38 秒。",
            [
                _i("贴片设备", "松下 NPM-W2"),
                _i("贴装头 / 吸嘴", "8 吸嘴 · 3 种规格"),
                _i("飞达数量", "12 支（8mm×8 / 12mm×3 / 16mm×1）"),
                _i("贴装点数", "28 点"),
                _i("理论产能 / 节拍", "12,500 CPH · 38 s"),
                _i("换线 / 首件", "8 min · 首件检查 2 项"),
            ],
            GenerationTable(
                title="飞达分配",
                columns=["料站", "飞达", "封装", "物料"],
                rows=[
                    ["F01", "8 mm", "0402", "10kΩ 电阻 ×8"],
                    ["F05", "12 mm", "SOT-223", "AMS1117-3.3"],
                    ["F08", "16 mm", "LQFP-48", "STM32F103C8T6"],
                    ["F11", "16 mm", "SMD Module", "ESP32-S3-WROOM-1-N8"],
                ],
            ),
        ),
        _s(
            "smt_stencil",
            "钢网与拼板方案",
            "无铅激光钢网 0.12 mm、开口面积比 0.72；1×1 拼板配 5 mm 工艺边与 4 个定位孔，Mark 点 3 个。",
            [
                _i("钢网类型", "无铅激光切割"),
                _i("钢网厚度", "0.12 mm"),
                _i("最小开口 / 面积比", "0.30 mm · 0.72"),
                _i("钢网外形", "370 × 470 mm"),
                _i("工艺边 / 定位孔", "5 mm · 4 × Φ2.0 mm"),
                _i("Mark 点", "3 个 · 1.0 mm 圆"),
            ],
        ),
        _s(
            "smt_reflow_quote",
            "回流曲线与费用快照",
            "SAC305 无铅 8 温区曲线：峰值 245°C、液相以上 60 秒；生成只读费用快照，预估合计 ¥295.20。",
            [
                _i("焊膏", "SAC305 无铅"),
                _i("温区 / 峰值温度", "8 区 · 245°C"),
                _i("预热 / 液相时间", "150–180°C 80 s · TAL 60 s"),
                _i("链速", "90 cm/min"),
                _i("工程费 / 预估合计", "¥17.40 · ¥295.20"),
                _i("交期", "3–5 天"),
            ],
            GenerationTable(
                title="回流焊温区设定",
                columns=["温区", "Z1–Z2", "Z3–Z5", "Z6–Z8"],
                rows=[
                    ["上温区 (°C)", "160 / 175", "195 / 235 / 250", "230 / 205 / 160"],
                    ["下温区 (°C)", "155 / 170", "190 / 230 / 245", "225 / 200 / 155"],
                ],
            ),
        ),
    ]


def _print_sections() -> list[GenerationSection]:
    return [
        _s(
            "print_requirements",
            "3D 建模需求解析",
            "识别为 PCB 配套 PETG 外壳建模：2 套、装配公差 ±0.25 mm，需预留 USB-C / 按键 / 天线开窗。",
            [
                _i("目标零件", "PCB 配套外壳（上下壳）"),
                _i("数量", "2 套"),
                _i("目标材料", "PETG"),
                _i("期望壁厚", "2.4 mm"),
                _i("期望填充率", "25%"),
                _i("装配公差", "±0.25 mm"),
            ],
        ),
        _s(
            "print_constraints",
            "板框 / 接口 / 限高提取",
            "从 Gerber 与结构需求提取板框 80×50 mm、4 个 M3 安装孔、USB-C 开口 9.2×3.4 mm、最大限高 8.5 mm。",
            [
                _i("PCB 板框", "80 × 50 mm · R2 圆角"),
                _i("安装孔位", "4 × M3 · 74 × 44 mm 孔距"),
                _i("板面限高", "最高 8.5 mm（ESP32 模组）"),
                _i("接口开窗", "USB-C 9.2 × 3.4 mm · SWD 4P"),
                _i("内部净空", "PCB 顶面 + 2.0 mm 装配余量"),
                _i("外形目标", "92 × 64 × 28 mm"),
            ],
        ),
        _s(
            "print_enclosure",
            "外壳结构与装配特征",
            "生成上下壳结构：2.4 mm 名义壁厚、4 个 M3 铜螺母柱、6 条散热栅、4 个卡扣、USB-C / 按键 / 天线开窗。",
            [
                _i("壁厚（设计值）", "2.4 mm"),
                _i("M3 热熔铜螺母柱", "4 个 · 外径 6.2 mm"),
                _i("散热栅", "6 条 · 2.0 × 14 mm"),
                _i("卡扣", "4 个 · 干涉量 0.15 mm"),
                _i("开窗", "USB-C · 按键 ×2 · 天线净空"),
                _i("分型面", "Z = 14.0 mm 处止口定位"),
            ],
        ),
        _s(
            "print_model",
            "3D 模型生成（STL / STEP）",
            "生成可打印的封闭外壳网格：28 个三角面片、92.4×64.0×28.0 mm、解析壁厚 1.8 mm；已导出 STL。",
            [
                _i("输出格式", "STL（ASCII）· STEP · 3MF"),
                _i("外形尺寸", "92.4 × 64.0 × 28.0 mm"),
                _i("网格面片", "28 triangles（水密）"),
                _i("实测壁厚", "1.8 mm（解析值）"),
                _i("文件", "enclosure.stl · enclosure_a.step"),
                _i("模型校验", "流形 / 水密通过"),
            ],
        ),
        _s(
            "print_params",
            "模型打印参数提取",
            "browser_use_atomic 提取模型参数：壁厚解析 1.8 mm、填充率解析 15%，与期望 2.4 mm / 25% 不一致。",
            [
                _i("外形尺寸", "92.4 × 64.0 × 28.0 mm ✓"),
                _i("壁厚", "解析 1.8 mm ≠ 期望 2.4 mm"),
                _i("填充率", "解析 15% ≠ 期望 25%"),
                _i("层高 / 材料", "0.20 mm · PETG ✓"),
                _i("装配公差", "±0.25 mm ✓"),
                _i("匹配耗材", "4 项中有 2 项需人工确认"),
            ],
        ),
        _s(
            "print_check",
            "壁厚 / 公差 / 可打印性核对",
            "可打印性检查通过但壁厚与填充率低于期望：1.8 mm 壁厚可打印，但抗压与手感需人工确认是否采用解析值。",
            [
                _i("最小壁厚", "1.8 mm ≥ 0.8 mm ✓（偏低）"),
                _i("悬垂角度", "最大 48°（免支撑）"),
                _i("桥接长度", "最大 6.0 mm ✓"),
                _i("装配间隙", "0.25 mm 单边 ✓"),
                _i("打印方向", "底面朝下 · 无需支撑"),
                _i("风险", "壁厚 / 填充率 2 项差异待人工处理"),
            ],
        ),
        _s(
            "print_slice",
            "切片与耗材 / 工时估算",
            "按解析值 1.8 mm 壁厚、15% 填充切片：单套耗材 96 g、约 3.2 m 线材、打印 4 小时 10 分，含底盘膜与后处理。",
            [
                _i("层高 / 喷嘴", "0.20 mm · 0.4 mm"),
                _i("填充率", "15%（解析值 · 待确认）"),
                _i("单套耗材 / 线材", "96 g · 约 3.2 m"),
                _i("单套打印时间", "4 h 10 min"),
                _i("2 套合计", "192 g · 8 h 20 min"),
                _i("支撑 / 底盘", "免支撑 · 5 mm 裙边"),
            ],
        ),
        _s(
            "print_quote",
            "打印工艺与费用快照",
            "选择 PETG 0.20 mm 层高、喷砂后处理与热熔铜螺母装配，生成只读快照（2 套 · 预估合计 ¥200.50）。",
            [
                _i("打印工艺", "FDM · PETG · 0.20 mm"),
                _i("后处理", "去支撑 + 喷砂 + M3 热熔螺母"),
                _i("工程费", "¥12.50"),
                _i("预估合计", "¥200.50"),
                _i("交期", "3–4 天"),
                _i("选型模式", "人工确认 · 只读快照"),
            ],
        ),
    ]


def _generic_sections(scenario: str, meta: dict[str, Any]) -> list[GenerationSection]:
    if scenario == "bom_sourcing":
        return [
            _s(
                "bom_parse",
                "BOM 解析",
                "解析 BOM 位号、封装与数量，识别 4 行关键物料与 2 行需人工确认的替代料。",
                [_i("BOM 行数", "4 行"), _i("位号数", "28 个"), _i("封装种类", "4 种"), _i("人工确认", "2 行")],
            ),
            _s(
                "bom_stock",
                "库存与阶梯价查询",
                "查询嘉立创库存与阶梯价：2 行现货充足，1 行部分匹配，1 行无库存需替代。",
                [_i("现货充足", "2 行"), _i("部分匹配", "1 行"), _i("无匹配", "1 行"), _i("价格口径", "含税单价")],
            ),
            _s(
                "bom_alternatives",
                "替代料提取",
                "browser_use_atomic 提取替代料并标注差异，所有替换均等待人工确认。",
                [_i("替代料候选", "1 条"), _i("无匹配行", "1 行"), _i("自动替换", "禁止"), _i("确认方式", "逐行人工选择")],
            ),
            _s(
                "bom_quote",
                "配单费用快照",
                "生成 5 套 BOM 配单只读快照，费用与交期以嘉立创页面为准。",
                [_i("数量", "5 套"), _i("预估合计", "¥295.20"), _i("交期", "3–5 天"), _i("选型模式", "人工确认 · 只读")],
            ),
        ]
    if scenario == "fa_market":
        return [
            _s(
                "fa_demand",
                "FA 需求解析",
                "解析替代料询价需求：目标型号 ESP32-S3-WROOM-1-N8，需核对交期与 MOQ。",
                [_i("目标型号", "ESP32-S3-WROOM-1-N8"), _i("询价数量", "5 pcs"), _i("关注项", "交期 · MOQ · 单价"), _i("自动询价", "关闭")],
            ),
            _s(
                "fa_alternatives",
                "可替代料检索",
                "browser_use_atomic 检索到 2 个可替代型号，均标注差异与风险。",
                [_i("候选数量", "2 条"), _i("P2P 兼容", "1 条"), _i("需改固件", "1 条"), _i("自动替换", "禁止")],
            ),
            _s(
                "fa_quote",
                "交期与 MOQ 核对",
                "提取交期与 MOQ 并生成只读询价快照，最终询价由人工在 FA 商城确认。",
                [_i("最短交期", "7 天"), _i("MOQ", "1 pcs"), _i("参考单价", "¥21.50"), _i("询价状态", "待人工确认")],
            ),
        ]
    return [
        _s(
            "part_spec",
            "器件规格解析",
            "解析选型规格：3.3V 输入、1A 输出、SOT-23-5 封装的 LDO。",
            [_i("输入电压", "≤ 3.6 V"), _i("输出电流", "1 A"), _i("封装", "SOT-23-5"), _i("静态电流", "< 100 µA")],
        ),
        _s(
            "part_search",
            "参数化器件检索",
            "browser_use_atomic 参数化检索到 3 颗候选 LDO，按库存与价格排序。",
            [_i("候选数量", "3 颗"), _i("有库存", "2 颗"), _i("需人工确认", "1 颗"), _i("排序依据", "库存 · 单价 · 封装")],
        ),
        _s(
            "part_datasheet",
            "规格书提取",
            "提取规格书关键参数与降额曲线，标注热阻与输出电容要求。",
            [_i("压差", "260 mV @ 1 A"), _i("热阻 θJA", "120 °C/W"), _i("输出电容", "≥ 10 µF"), _i("规格书", "已提取 · 人工复核")],
        ),
    ]


def build_generation(scenario: str, completed: int, at: str | None = None) -> GenerationArtifact:
    meta = SCENARIO_META[scenario]
    at = at or _now_iso()
    steps = SCENARIO_STEPS[scenario]
    total = len(steps)
    done = max(0, min(completed, total))
    if scenario == "pcb_prototype":
        all_sections = _pcb_sections()
    elif scenario == "smt_assembly":
        all_sections = _smt_sections()
    elif scenario == "print_modeling":
        all_sections = _print_sections()
    else:
        all_sections = _generic_sections(scenario, meta)
    sections = all_sections[:done]
    return GenerationArtifact(
        kind=meta["generation_kind"],
        title=meta["generation_title"],
        subtitle=meta["generation_subtitle"],
        generated_at=at,
        completed_steps=done,
        total_steps=total,
        sections=[section.model_copy(deep=True) for section in sections],
    )


def build_artifacts(scenario: str, completed: int = 0, at: str | None = None) -> Artifacts:
    """Build the cumulative artifacts visible after `completed` pre-gate steps."""
    meta = SCENARIO_META[scenario]
    at = at or _now_iso()
    steps = SCENARIO_STEPS[scenario]
    total = len(steps)
    done = max(0, min(completed, total))

    # Gerber / model fields become visible after the parse / extract step.
    if scenario == "pcb_prototype":
        fields = (
            [field.model_copy(deep=True) for field in PCB_GERBER_FIELDS] if done >= 8 else []
        )
    elif scenario == "smt_assembly":
        fields = (
            [field.model_copy(deep=True) for field in GERBER_FIELDS] if done >= 3 else []
        )
    elif scenario == "print_modeling":
        fields = (
            [field.model_copy(deep=True) for field in PRINT_FIELDS] if done >= 5 else []
        )
    else:
        threshold = 2 if total >= 3 else 1
        fields = [field.model_copy(deep=True) for field in GERBER_FIELDS] if done >= threshold else []

    gerber = GerberCheckArtifact(file_name=meta["gerber_file"], parsed_at=at, fields=fields)

    if scenario == "pcb_prototype":
        bom_ready = done >= 3
        bom_source = PCB_BOM_MATCHES
    elif scenario == "smt_assembly":
        bom_ready = done >= 4
        bom_source = BOM_MATCHES
    elif scenario == "print_modeling":
        bom_ready = done >= 5
        bom_source = PRINT_BOM_MATCHES
    else:
        bom_ready = done >= max(1, total - 1)
        bom_source = BOM_MATCHES
    bom_matches = [row.model_copy(deep=True) for row in bom_source] if bom_ready else []

    order = _order_for(scenario, meta, at) if done >= total else _waiting_order(at)

    return Artifacts(
        gerber_check=gerber,
        bom_matches=bom_matches,
        order_snapshot=order,
        generation=build_generation(scenario, done, at),
        outputs=[],
    )


# ---------------------------------------------------------------------------
# Active atomic task label helpers
# ---------------------------------------------------------------------------


def active_atomic(scenario: str, status: str) -> ActiveAtomic:
    meta = SCENARIO_META[scenario]
    fields: list[str] = list(meta["atomic_fields"])
    prefix = {"handoff": "待人工确认：", "done": "提取完成：", "blocked": "提取暂停："}.get(
        status, "待人工确认："
    )
    return ActiveAtomic(
        label=f"{prefix}{', '.join(fields)}",
        fields=fields,
        target_url=meta["atomic_target"],
    )


def awaiting_atomic(scenario: str, next_title: str | None) -> ActiveAtomic:
    meta = SCENARIO_META[scenario]
    fields: list[str] = list(meta["atomic_fields"])
    if next_title:
        label = f"等待你的请求：下一步「{next_title}」"
    else:
        label = f"等待你的请求：{meta['generation_title']}"
    return ActiveAtomic(
        label=label,
        fields=fields,
        target_url=meta["atomic_target"],
        source="ai-agent",
    )


def step_atomic(scenario: str, title: str, engine: str) -> ActiveAtomic:
    """Atomic-task banner shown right after a step is executed."""
    meta = SCENARIO_META[scenario]
    fields: list[str] = list(meta["atomic_fields"])
    if engine == "browser_use_atomic":
        label = f"提取完成：{', '.join(fields)}"
        source = "skyvern-browser-use"
    else:
        label = f"已完成：{title}"
        source = "ai-agent"
    return ActiveAtomic(
        label=label,
        fields=fields,
        target_url=meta["atomic_target"],
        source=source,
    )
