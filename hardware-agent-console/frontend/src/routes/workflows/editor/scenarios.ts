import type { ScenarioId } from "@/api/types";

export interface ScenarioMeta {
  id: ScenarioId;
  index: string;
  label: string;
  selectorHint: string;
  file: string;
  browserTitle: string;
  browserPath: string;
  defaultPrompt: string;
  defaultFiles: string[];
}

export const SCENARIOS: ScenarioMeta[] = [
  {
    id: "pcb_prototype",
    index: "01",
    label: "PCB打样",
    selectorHint: "PCB 生成 Agent · 需求→网表→BOM→版图→布线→DRC→Gerber→打样（每条请求推进一步）",
    file: "pcb-prototype.json",
    browserTitle: "PCB 生成与打样下单 / 工艺确认",
    browserPath: "/pcb/order",
    defaultPrompt: "设计一块 4 层 STM32+ESP32 开发板，80×50 mm、1.6 mm 板厚、沉金工艺、5 片打样；生成原理图网表、版图、DRC 并导出 Gerber。",
    defaultFiles: ["gerber_pcb_rev_b.zip", "ipc356_drill.txt"],
  },
  {
    id: "smt_assembly",
    index: "02",
    label: "SMT贴片",
    selectorHint: "SMT 贴片生成 · Gerber/BOM/坐标 → 匹配表 → 贴片程序 → 钢网 → 回流曲线",
    file: "smt-assembly.json",
    browserTitle: "SMT 贴片下单 / 物料匹配",
    browserPath: "/smt/order",
    defaultPrompt: "按 5 片 PCBA 打样生成 SMT 贴片方案：解析 Gerber/BOM/坐标，输出匹配表、贴片程序、钢网和回流焊曲线，缺料型号先标出来不要自动替换。",
    defaultFiles: ["gerber_smt_v1.zip", "bom_5pcs.xlsx", "pick_place.csv"],
  },
  {
    id: "bom_sourcing",
    index: "03",
    label: "BOM配单",
    selectorHint: "库存、阶梯价与替代料确认",
    file: "bom-sourcing.json",
    browserTitle: "BOM 配单 / 库存匹配",
    browserPath: "/bom/order",
    defaultPrompt: "配 5 套 BOM，替代料必须标注差异，不允许自动替换缺料型号。",
    defaultFiles: ["bom_5sets.xlsx"],
  },
  {
    id: "fa_market",
    index: "04",
    label: "FA商城",
    selectorHint: "交期、MOQ 与可替代料询价",
    file: "fa-market.json",
    browserTitle: "FA 商城 / 询价确认",
    browserPath: "/fa/quote",
    defaultPrompt: "为 ESP32-S3-WROOM-1-N8 找 FA 商城可替代料，核对交期和 MOQ，不要自动询价。",
    defaultFiles: ["fa_demand.csv"],
  },
  {
    id: "part_search",
    index: "05",
    label: "器件搜索与规格书",
    selectorHint: "参数化检索与规格书提取",
    file: "part-search.json",
    browserTitle: "器件检索 / 规格书提取",
    browserPath: "/parts/search",
    defaultPrompt: "找一颗 3.3V 输入、1A 输出、SOT-23-5 封装的 LDO，并提取规格书关键参数。",
    defaultFiles: ["requirements.txt"],
  },
  {
    id: "print_modeling",
    index: "06",
    label: "3D打印建模",
    selectorHint: "3D 建模生成 · 板框/限高 → 外壳结构 → STL → 打印参数 → 可打印性 → 切片报价",
    file: "print-modeling.json",
    browserTitle: "3D 打印建模 / 切片参数确认",
    browserPath: "/3d/print/order",
    defaultPrompt: "根据 4 层 80×50 mm 板框生成 PETG 外壳 3D 模型（92×64×28 mm，壁厚 2.4 mm、层高 0.20 mm、填充 25%、装配公差 ±0.25 mm），并核对可打印性。",
    defaultFiles: ["gerber_pcb_rev_b.zip", "enclosure_spec.md"],
  },
];

export const SCENARIO_MAP: Record<ScenarioId, ScenarioMeta> = SCENARIOS.reduce(
  (acc, item) => {
    acc[item.id] = item;
    return acc;
  },
  {} as Record<ScenarioId, ScenarioMeta>,
);

export const DEFAULT_SCENARIO: ScenarioId = "pcb_prototype";
