import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { WorkflowPreset } from "@/api/types";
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

const ALL_PARSED: GerberResolutions = { layers: "parsed", quantity: "parsed" };
const ALL_BOM_CONFIRMED: BomDecisions = {
  3: { method: "accepted", mpn: "ESP32-S3-WROOM-1-N8R2", confirmed: true },
  4: { method: "skipped", mpn: null, confirmed: true },
};

describe("SMT preset workflow JSON", () => {
  it("loads the 7-step upload → extract → approval → fee confirmation chain", () => {
    expect(preset.id).toBe("wf_smt_assembly_v1");
    expect(preset.scenario).toBe("smt_assembly");
    expect(preset.nodes).toHaveLength(7);
    expect(preset.nodes.map((node) => node.data.title)).toEqual([
      "上传 Gerber",
      "核对 PCB 参数",
      "进入 SMT 下单",
      "上传 BOM + 坐标",
      "提取匹配表",
      "审批门 · 费用确认",
      "停在费用确认页",
    ]);
    expect(preset.nodes.map((node) => node.type)).toEqual([
      "skyvern_block",
      "api_or_cli",
      "skyvern_block",
      "skyvern_block",
      "browser_use_atomic",
      "approval_gate",
      "skyvern_block",
    ]);
    expect(preset.nodes.map((node) => node.data.order)).toEqual([1, 2, 3, 4, 5, 6, 7]);
    for (let index = 1; index < preset.nodes.length; index += 1) {
      expect(preset.nodes[index].position.y).toBeGreaterThan(preset.nodes[index - 1].position.y);
    }
  });

  it("wires six ordered edges and only uses the four custom hardware node types", () => {
    expect(preset.edges).toHaveLength(6);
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
      "mpn, package, unit_price",
    );
    expect(preset.nodes.find((node) => node.type === "approval_gate")?.data.order).toBe(6);
  });
});

describe("deriveNodeStates", () => {
  it("marks nodes before the approval gate done, gate active on handoff", () => {
    const states = deriveNodeStates(preset.nodes, makeRunEvent("handoff"));
    expect(states["upload-gerber"]).toBe("done");
    expect(states["extract-matches"]).toBe("done");
    expect(states["approval-fee"]).toBe("active");
    expect(states["stop-fee-page"]).toBe("idle");
  });

  it("marks the gate blocked on blocked and every node done on done", () => {
    const blocked = deriveNodeStates(preset.nodes, makeRunEvent("blocked"));
    expect(blocked["approval-fee"]).toBe("blocked");
    expect(blocked["extract-matches"]).toBe("done");
    expect(blocked["stop-fee-page"]).toBe("idle");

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
