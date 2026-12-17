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
    selectorHint: "Gerber 解析与制造参数核对",
    file: "pcb-prototype.json",
    browserTitle: "PCB 打样下单 / 工艺确认",
    browserPath: "/pcb/order",
    defaultPrompt: "4 层板，80×50 mm，1.6 mm 板厚，绿色阻焊，先核对 Gerber 再下单。",
    defaultFiles: ["gerber_pcb_rev_b.zip", "ipc356_drill.txt"],
  },
  {
    id: "smt_assembly",
    index: "02",
    label: "SMT贴片",
    selectorHint: "Gerber + BOM + 坐标 → 费用确认",
    file: "smt-assembly.json",
    browserTitle: "SMT 贴片下单 / 物料匹配",
    browserPath: "/smt/order",
    defaultPrompt: "按 5 片 PCBA 打样，BOM 里缺料的型号先标出来，不要自动替换。",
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
];

export const SCENARIO_MAP: Record<ScenarioId, ScenarioMeta> = SCENARIOS.reduce(
  (acc, item) => {
    acc[item.id] = item;
    return acc;
  },
  {} as Record<ScenarioId, ScenarioMeta>,
);

export const DEFAULT_SCENARIO: ScenarioId = "smt_assembly";
