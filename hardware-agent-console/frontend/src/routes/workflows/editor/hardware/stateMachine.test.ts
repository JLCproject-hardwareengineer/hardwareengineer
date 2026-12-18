import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { WorkflowPreset } from "@/api/types";
import { SCENARIOS, DEFAULT_SCENARIO } from "../scenarios";
import {
  canResume,
  deriveHardwareGuards,
  deriveNodeStates,
  HARDWARE_NODE_TYPES,
  type BomDecisions,
  type GerberResolutions,
} from "./stateMachine";
import { makeRunEvent } from "@/test/fixtures";

const preset = JSON.parse(
  readFileSync(resolve(process.cwd(), "public/workflows/smt-assembly.json"), "utf8"),
) as WorkflowPreset;
const pcbPreset = JSON.parse(
  readFileSync(resolve(process.cwd(), "public/workflows/pcb-prototype.json"), "utf8"),
) as WorkflowPreset;
const printPreset = JSON.parse(
  readFileSync(resolve(process.cwd(), "public/workflows/print-modeling.json"), "utf8"),
) as WorkflowPreset;

const ALL_PARSED: GerberResolutions = { layers: "parsed", quantity: "parsed" };
const ALL_BOM_CONFIRMED: BomDecisions = {
  3: { method: "accepted", mpn: "ESP32-S3-WROOM-1-N8R2", confirmed: true },
  4: { method: "skipped", mpn: null, confirmed: true },
};

describe("SMT generation preset workflow JSON", () => {
  it("loads the 8-step request-driven SMT generation chain ending at the approval gate", () => {
    expect(preset.id).toBe("wf_smt_assembly_v1");
    expect(preset.scenario).toBe("smt_assembly");
    expect(preset.nodes).toHaveLength(10);
    expect(preset.nodes.map((node) => node.data.title)).toEqual([
      "解析 SMT 贴片需求",
      "上传 Gerber / BOM / 坐标",
      "核对 PCB 与工艺参数",
      "生成 BOM 物料匹配表",
      "生成贴片坐标与极性校验",
      "生成 SMT 贴片程序",
      "生成钢网与拼板方案",
      "生成回流曲线与费用快照",
      "审批门 · 费用确认",
      "停在费用确认页",
    ]);
    expect(preset.nodes.map((node) => node.type)).toEqual([
      "skyvern_block",
      "skyvern_block",
      "api_or_cli",
      "browser_use_atomic",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "approval_gate",
      "skyvern_block",
    ]);
    expect(preset.nodes.map((node) => node.data.order)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    for (let index = 1; index < preset.nodes.length; index += 1) {
      expect(preset.nodes[index].position.y).toBeGreaterThan(preset.nodes[index - 1].position.y);
    }
  });

  it("wires nine ordered edges and only uses the four custom hardware node types", () => {
    expect(preset.edges).toHaveLength(9);
    preset.edges.forEach((edge, index) => {
      expect(edge.source).toBe(preset.nodes[index].id);
      expect(edge.target).toBe(preset.nodes[index + 1].id);
    });
    const usedTypes = new Set(preset.nodes.map((node) => node.type));
    expect([...HARDWARE_NODE_TYPES].sort()).toEqual(
      ["api_or_cli", "approval_gate", "browser_use_atomic", "skyvern_block"].sort(),
    );
    for (const type of usedTypes) {
      expect(HARDWARE_NODE_TYPES).toContain(type);
    }
    expect(preset.nodes.find((node) => node.type === "browser_use_atomic")?.data.subtitle).toContain(
      "匹配 / 替代 / 缺料",
    );
    expect(preset.nodes.find((node) => node.type === "approval_gate")?.data.order).toBe(9);
  });
});

describe("scenario catalog and PCB / 3D print presets", () => {
  it("offers six scenario templates with PCB generation as the default agent", () => {
    expect(SCENARIOS.map((item) => item.id)).toEqual([
      "pcb_prototype",
      "smt_assembly",
      "bom_sourcing",
      "fa_market",
      "part_search",
      "print_modeling",
    ]);
    expect(DEFAULT_SCENARIO).toBe("pcb_prototype");
    expect(SCENARIOS.find((item) => item.id === "print_modeling")?.label).toBe("3D打印建模");
  });

  it("loads the 9-step PCB generation chain: requirements → schematic → BOM → layout → routing → DRC → Gerber", () => {
    expect(pcbPreset.id).toBe("wf_pcb_prototype_v1");
    expect(pcbPreset.nodes).toHaveLength(11);
    expect(pcbPreset.nodes.map((node) => node.data.title)).toEqual([
      "解析 PCB 需求",
      "生成原理图与网表",
      "生成封装与 BOM",
      "生成 PCB 版图",
      "布线布铜与阻抗控制",
      "运行 DRC / DFM 检查",
      "导出 Gerber + 钻孔",
      "解析 Gerber 参数",
      "选择打样工艺",
      "审批门 · 打样下单",
      "停在订单确认页",
    ]);
    expect(pcbPreset.nodes.map((node) => node.type)).toEqual([
      "skyvern_block",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "skyvern_block",
      "approval_gate",
      "skyvern_block",
    ]);
    const gateIndex = pcbPreset.nodes.findIndex((node) => node.type === "approval_gate");
    expect(gateIndex).toBe(9);
    expect(pcbPreset.edges).toHaveLength(10);
    pcbPreset.edges.forEach((edge, index) => {
      expect(edge.source).toBe(pcbPreset.nodes[index].id);
      expect(edge.target).toBe(pcbPreset.nodes[index + 1].id);
      expect(pcbPreset.nodes[index + 1].position.y).toBeGreaterThan(pcbPreset.nodes[index].position.y);
    });
  });

  it("loads the 8-step 3D modeling generation chain with a browser_use_atomic extraction step", () => {
    expect(printPreset.id).toBe("wf_print_modeling_v1");
    expect(printPreset.scenario).toBe("print_modeling");
    expect(printPreset.nodes).toHaveLength(10);
    expect(printPreset.nodes.map((node) => node.data.title)).toEqual([
      "解析 3D 建模需求",
      "提取板框 / 接口 / 限高",
      "生成外壳结构与装配特征",
      "生成 3D 模型 STL / STEP",
      "提取模型打印参数",
      "壁厚 / 公差 / 可打印性核对",
      "切片与耗材 / 工时估算",
      "选择打印工艺与后处理",
      "审批门 · 3D 打印下单",
      "停在打印下单页",
    ]);
    expect(printPreset.nodes.map((node) => node.type)).toEqual([
      "skyvern_block",
      "api_or_cli",
      "api_or_cli",
      "api_or_cli",
      "browser_use_atomic",
      "api_or_cli",
      "api_or_cli",
      "skyvern_block",
      "approval_gate",
      "skyvern_block",
    ]);
    expect(
      printPreset.nodes.find((node) => node.type === "browser_use_atomic")?.data.subtitle,
    ).toContain("壁厚 / 填充 / 支撑");
    expect(printPreset.edges).toHaveLength(9);
  });
});

describe("request-driven step progress", () => {
  const progressEvent = (completed: number, total: number) => ({
    ...makeRunEvent("handoff"),
    progress: { completed, total, step_title: null, awaiting_step: "下一步标题" },
  });

  it("lights nodes step by step as each user request advances one step", () => {
    const states = deriveNodeStates(preset.nodes, progressEvent(2, 8));
    expect(states["capture-smt-requirements"]).toBe("done");
    expect(states["upload-files"]).toBe("done");
    expect(states["check-pcb-params"]).toBe("active");
    expect(states["extract-matches"]).toBe("idle");
    expect(states["generate-reflow-quote"]).toBe("idle");
    expect(states["approval-smt"]).toBe("idle");
    expect(states["stop-smt-page"]).toBe("idle");

    const starting = deriveNodeStates(preset.nodes, progressEvent(0, 8));
    expect(starting["capture-smt-requirements"]).toBe("active");
    expect(starting["upload-files"]).toBe("idle");
    expect(starting["approval-smt"]).toBe("idle");

    const reachedGate = deriveNodeStates(preset.nodes, progressEvent(8, 8));
    expect(reachedGate["generate-reflow-quote"]).toBe("done");
    expect(reachedGate["approval-smt"]).toBe("active");
    expect(reachedGate["stop-smt-page"]).toBe("idle");
  });

  it("locks submit / continue and resume until every pre-gate step was requested and completed", () => {
    const midRun = progressEvent(3, 8);
    const guards = deriveHardwareGuards(midRun, ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(guards.progressionComplete).toBe(false);
    expect(guards.stepsCompleted).toBe(3);
    expect(guards.stepsTotal).toBe(8);
    expect(guards.gerberSubmitEnabled).toBe(false);
    expect(guards.continueOrderEnabled).toBe(false);
    expect(
      canResume(midRun, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(false);

    const arrived = progressEvent(8, 8);
    const arrivedGuards = deriveHardwareGuards(arrived, ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(arrivedGuards.progressionComplete).toBe(true);
    expect(arrivedGuards.gerberSubmitEnabled).toBe(true);
    expect(arrivedGuards.continueOrderEnabled).toBe(true);
    expect(
      canResume(arrived, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(true);
  });

  it("keeps an awaiting-request snapshot (gate=null) from counting as an approval gate", () => {
    const awaiting = {
      ...makeRunEvent("handoff"),
      gate: null,
      next_action: { type: "await_user_request" as const, label: "等待你的请求" },
      progress: { completed: 3, total: 8, step_title: null, awaiting_step: "生成贴片坐标与极性校验" },
    };
    const guards = deriveHardwareGuards(awaiting, ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(guards.approvalGateRequired).toBe(false);
    expect(guards.progressionComplete).toBe(false);
    expect(guards.gerberSubmitEnabled).toBe(false);
    expect(guards.continueOrderEnabled).toBe(false);
    expect(
      canResume(awaiting, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(false);
  });
});

describe("deriveNodeStates", () => {
  it("marks nodes before the approval gate done, gate active on handoff", () => {
    const states = deriveNodeStates(preset.nodes, makeRunEvent("handoff"));
    expect(states["capture-smt-requirements"]).toBe("done");
    expect(states["generate-reflow-quote"]).toBe("done");
    expect(states["approval-smt"]).toBe("active");
    expect(states["stop-smt-page"]).toBe("idle");
  });

  it("marks the gate blocked on blocked and every node done on done", () => {
    const blocked = deriveNodeStates(preset.nodes, makeRunEvent("blocked"));
    expect(blocked["approval-smt"]).toBe("blocked");
    expect(blocked["generate-reflow-quote"]).toBe("done");
    expect(blocked["stop-smt-page"]).toBe("idle");

    const done = deriveNodeStates(preset.nodes, makeRunEvent("done"));
    expect(Object.values(done).every((state) => state === "done")).toBe(true);
  });

  it("returns all idle without a snapshot", () => {
    const states = deriveNodeStates(preset.nodes, null);
    expect(Object.values(states).every((state) => state === "idle")).toBe(true);
  });
});

describe("Gerber submit guard", () => {
  it("disables submit on the initial fixture with two unresolved mismatches", () => {
    const guards = deriveHardwareGuards(makeRunEvent("handoff"), {}, {});
    expect(guards.diffCount).toBe(2);
    expect(guards.unresolvedDiffCount).toBe(2);
    expect(guards.unresolvedDiffLabels).toEqual(["层数", "数量"]);
    expect(guards.gerberSubmitEnabled).toBe(false);
    expect(guards.approvalGateRequired).toBe(true);
    expect(guards.manualTakeoverRequired).toBe(false);
  });

  it("requires every mismatch row to be resolved before enabling submit", () => {
    const event = makeRunEvent("handoff");
    let guards = deriveHardwareGuards(event, { layers: "parsed" }, {});
    expect(guards.resolvedDiffCount).toBe(1);
    expect(guards.gerberSubmitEnabled).toBe(false);

    guards = deriveHardwareGuards(event, ALL_PARSED, {});
    expect(guards.resolvedDiffCount).toBe(2);
    expect(guards.abortCount).toBe(0);
    expect(guards.allDiffsResolved).toBe(true);
    expect(guards.gerberSubmitEnabled).toBe(true);
    expect(guards.approvalDecision).toBe("approve");
  });

  it("keeps submit disabled when any row chooses abort, even after all rows are resolved", () => {
    const event = makeRunEvent("handoff");
    const mixed: GerberResolutions = { layers: "parsed", quantity: "abort" };
    const guards = deriveHardwareGuards(event, mixed, {});
    expect(guards.allDiffsResolved).toBe(true);
    expect(guards.abortCount).toBe(1);
    expect(guards.parsedCount).toBe(1);
    expect(guards.gerberSubmitEnabled).toBe(false);
    expect(guards.approvalDecision).toBe("abort");
  });

  it("keeps submit disabled while the run is blocked and enables it after approval when resolved", () => {
    const blocked = deriveHardwareGuards(makeRunEvent("blocked"), ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(blocked.manualTakeoverRequired).toBe(true);
    expect(blocked.gerberSubmitEnabled).toBe(false);
    expect(blocked.continueOrderEnabled).toBe(false);

    const done = deriveHardwareGuards(makeRunEvent("done"), ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(done.externalHandoffReady).toBe(true);
    expect(done.gerberSubmitEnabled).toBe(true);
    expect(done.continueOrderEnabled).toBe(true);
  });
});

describe("BOM continue guard", () => {
  it("auto-confirms exact matches but stays disabled while partial / none rows are pending", () => {
    const guards = deriveHardwareGuards(makeRunEvent("handoff"), {}, {});
    expect(guards.bomTotal).toBe(4);
    expect(guards.bomConfirmedCount).toBe(2);
    expect(guards.bomPendingCount).toBe(2);
    expect(guards.bomAllConfirmed).toBe(false);
    expect(guards.continueOrderEnabled).toBe(false);
  });

  it("enables continue only after both pending rows are explicitly confirmed", () => {
    const event = makeRunEvent("handoff");
    const partialOnly = deriveHardwareGuards(
      event,
      {},
      { 3: { method: "accepted", mpn: "ESP32-S3-WROOM-1-N8R2", confirmed: true } },
    );
    expect(partialOnly.bomConfirmedCount).toBe(3);
    expect(partialOnly.continueOrderEnabled).toBe(false);

    const all = deriveHardwareGuards(event, {}, ALL_BOM_CONFIRMED);
    expect(all.bomConfirmedCount).toBe(4);
    expect(all.bomPendingCount).toBe(0);
    expect(all.bomAllConfirmed).toBe(true);
    expect(all.continueOrderEnabled).toBe(true);
  });

  it("accepts manual and skipped decisions as explicit confirmations", () => {
    const decision = {
      3: { method: "manual" as const, mpn: "ESP32-S3-WROOM-1-N8", confirmed: true as const },
      4: { method: "skipped" as const, mpn: null, confirmed: true as const },
    };
    const guards = deriveHardwareGuards(makeRunEvent("handoff"), {}, decision);
    expect(guards.bomAllConfirmed).toBe(true);
    expect(guards.continueOrderEnabled).toBe(true);
  });

  it("has no snapshot guards enabled", () => {
    const guards = deriveHardwareGuards(null, ALL_PARSED, ALL_BOM_CONFIRMED);
    expect(guards.hasSnapshot).toBe(false);
    expect(guards.gerberSubmitEnabled).toBe(false);
    expect(guards.continueOrderEnabled).toBe(false);
    expect(guards.approvalGateRequired).toBe(false);
  });
});

describe("resume gatekeeper", () => {
  it("allows approve only from handoff at the matching gate with explicit confirmation", () => {
    const handoff = makeRunEvent("handoff");
    expect(
      canResume(handoff, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(true);
    expect(
      canResume(handoff, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: false,
      }),
    ).toBe(false);
    expect(
      canResume(handoff, {
        decision: "approve",
        gateId: "gate_manual_takeover",
        explicitConfirmation: true,
      }),
    ).toBe(false);
    expect(
      canResume(handoff, {
        decision: "takeover",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(false);
  });

  it("allows only takeover from blocked at the manual takeover gate", () => {
    const blocked = makeRunEvent("blocked");
    expect(
      canResume(blocked, {
        decision: "takeover",
        gateId: "gate_manual_takeover",
        explicitConfirmation: true,
      }),
    ).toBe(true);
    expect(
      canResume(blocked, {
        decision: "approve",
        gateId: "gate_manual_takeover",
        explicitConfirmation: true,
      }),
    ).toBe(false);
    expect(
      canResume(blocked, {
        decision: "takeover",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(false);
  });

  it("refuses every resume after done or without a snapshot", () => {
    const done = makeRunEvent("done");
    expect(
      canResume(done, {
        decision: "approve",
        gateId: "gate_fee_confirm",
        explicitConfirmation: true,
      }),
    ).toBe(false);
    expect(
      canResume(null, {
        decision: "takeover",
        gateId: "gate_manual_takeover",
        explicitConfirmation: true,
      }),
    ).toBe(false);
  });
});
