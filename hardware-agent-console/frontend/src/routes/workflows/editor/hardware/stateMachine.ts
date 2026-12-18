import type {
  HardwareArtifacts,
  BomMatchRow,
  GerberField,
  ResumeDecision,
  RunEvent,
  RunStatus,
  HardwareNodeType,
} from "@/api/types";

export type GerberResolution = "parsed" | "abort";

export type GerberResolutions = Record<string, GerberResolution>;

export type BomDecisionMethod = "accepted" | "manual" | "skipped";

export interface BomDecision {
  method: BomDecisionMethod;
  mpn: string | null;
  confirmed: true;
}

export type BomDecisions = Record<number, BomDecision>;

export type BomResolution =
  | { method: "exact" | "accepted"; mpn: string; confirmed: true }
  | { method: "manual"; mpn: string; confirmed: true }
  | { method: "skipped"; mpn: null; confirmed: true };

export interface HardwareGuards {
  hasSnapshot: boolean;
  status: RunStatus | null;
  diffFields: GerberField[];
  diffCount: number;
  resolvedDiffCount: number;
  unresolvedDiffCount: number;
  unresolvedDiffLabels: string[];
  parsedCount: number;
  abortCount: number;
  allDiffsResolved: boolean;
  gerberSubmitEnabled: boolean;
  bomTotal: number;
  bomConfirmedCount: number;
  bomPendingCount: number;
  bomAllConfirmed: boolean;
  continueOrderEnabled: boolean;
  approvalGateRequired: boolean;
  manualTakeoverRequired: boolean;
  approvalDecision: Extract<ResumeDecision, "approve" | "abort">;
  externalHandoffReady: boolean;
  /** Sequential pre-gate progress streamed by the backend timeline. */
  stepsCompleted: number;
  stepsTotal: number;
  progressionComplete: boolean;
}

export const EMPTY_GUARDS: HardwareGuards = {
  hasSnapshot: false,
  status: null,
  diffFields: [],
  diffCount: 0,
  resolvedDiffCount: 0,
  unresolvedDiffCount: 0,
  unresolvedDiffLabels: [],
  parsedCount: 0,
  abortCount: 0,
  allDiffsResolved: false,
  gerberSubmitEnabled: false,
  bomTotal: 0,
  bomConfirmedCount: 0,
  bomPendingCount: 0,
  bomAllConfirmed: false,
  continueOrderEnabled: false,
  approvalGateRequired: false,
  manualTakeoverRequired: false,
  approvalDecision: "approve",
  externalHandoffReady: false,
  stepsCompleted: 0,
  stepsTotal: 0,
  progressionComplete: false,
};

export function diffGerberFields(artifacts: HardwareArtifacts | null | undefined): GerberField[] {
  return artifacts?.gerber_check.fields.filter((field) => field.mismatch) ?? [];
}

export function bomResolutionFor(
  row: BomMatchRow,
  decisions: BomDecisions,
): BomResolution | null {
  const decision = decisions[row.row_index];
  if (decision) {
    return { method: decision.method, mpn: decision.mpn, confirmed: true } as BomResolution;
  }
  if (row.match_status === "exact" && row.matched_mpn) {
    return { method: "exact", mpn: row.matched_mpn, confirmed: true };
  }
  return null;
}

export function isBomRowConfirmed(row: BomMatchRow, decisions: BomDecisions): boolean {
  return bomResolutionFor(row, decisions) !== null;
}

/**
 * Pure safety derivation shared by the UI and the unit tests.
 *
 * 1. Gerber: submit is enabled only when every mismatch row was explicitly
 *    resolved, at least one resolution is "use parsed", and the run is not blocked.
 * 2. BOM: continue is enabled only when every row is confirmed (exact rows are
 *    auto-confirmed) and the run is not blocked.
 */
export function deriveHardwareGuards(
  snapshot: RunEvent | null | undefined,
  gerberResolutions: GerberResolutions,
  bomDecisions: BomDecisions,
): HardwareGuards {
  if (!snapshot) {
    return EMPTY_GUARDS;
  }

  const diffFields = diffGerberFields(snapshot.artifacts);
  const diffKeys = diffFields.map((field) => field.key);
  const resolvedKeys = diffKeys.filter((key) => {
    const value = gerberResolutions[key];
    return value === "parsed" || value === "abort";
  });
  const unresolvedKeys = diffKeys.filter((key) => !resolvedKeys.includes(key));
  const abortCount = diffKeys.filter((key) => gerberResolutions[key] === "abort").length;
  const parsedCount = diffKeys.filter((key) => gerberResolutions[key] === "parsed").length;
  const allDiffsResolved = unresolvedKeys.length === 0;
  const bomRows = snapshot.artifacts.bom_matches;
  const bomConfirmedCount = bomRows.filter((row) => isBomRowConfirmed(row, bomDecisions)).length;
  const bomAllConfirmed = bomRows.length > 0 && bomConfirmedCount === bomRows.length;

  // While the agent is still walking the pre-gate timeline, order actions stay
  // locked even if the operator already resolved every row by hand.
  const stepsTotal = snapshot.progress?.total ?? 0;
  const stepsCompleted = snapshot.progress?.completed ?? 0;
  const progressionComplete = !snapshot.progress || stepsCompleted >= stepsTotal;

  const gerberSubmitEnabled =
    progressionComplete && allDiffsResolved && abortCount === 0 && snapshot.status !== "blocked";
  const continueOrderEnabled =
    progressionComplete && bomAllConfirmed && snapshot.status !== "blocked";
  const approvalDecision: HardwareGuards["approvalDecision"] =
    abortCount > 0 ? "abort" : "approve";

  return {
    hasSnapshot: true,
    status: snapshot.status,
    diffFields,
    diffCount: diffKeys.length,
    resolvedDiffCount: resolvedKeys.length,
    unresolvedDiffCount: unresolvedKeys.length,
    unresolvedDiffLabels: diffFields
      .filter((field) => unresolvedKeys.includes(field.key))
      .map((field) => field.label),
    parsedCount,
    abortCount,
    allDiffsResolved,
    gerberSubmitEnabled,
    bomTotal: bomRows.length,
    bomConfirmedCount,
    bomPendingCount: bomRows.length - bomConfirmedCount,
    bomAllConfirmed,
    continueOrderEnabled,
    approvalGateRequired: snapshot.status === "handoff" && snapshot.gate !== null,
    manualTakeoverRequired:
      snapshot.status === "blocked" && snapshot.next_action.type === "manual_takeover",
    approvalDecision,
    externalHandoffReady: snapshot.status === "done",
    stepsCompleted,
    stepsTotal,
    progressionComplete,
  };
}

export interface ResumeIntent {
  decision: ResumeDecision;
  gateId: string;
  /** True only after the operator explicitly confirmed in the approval gate. */
  explicitConfirmation: boolean;
}

/**
 * Single gatekeeper for POST /api/hardware/resume.
 *
 * - handoff: approve / abort / reject are allowed only with explicit confirmation.
 * - blocked: only takeover is allowed, and only at the manual-takeover gate.
 */
export function canResume(snapshot: RunEvent | null | undefined, intent: ResumeIntent): boolean {
  if (!snapshot || !snapshot.gate) {
    return false;
  }
  if (intent.gateId !== snapshot.gate.id) {
    return false;
  }
  // The approval gate only opens once the agent reached it.
  if (snapshot.progress && snapshot.progress.completed < snapshot.progress.total) {
    return false;
  }
  if (intent.decision === "takeover") {
    return (
      snapshot.status === "blocked" &&
      snapshot.next_action.type === "manual_takeover"
    );
  }
  return snapshot.status === "handoff" && intent.explicitConfirmation;
}

export type NodeRuntimeState = "done" | "active" | "blocked" | "idle";

interface NodeLike {
  id: string;
  type?: string;
}

/**
 * Derive node visuals from the run status.
 * handoff + progress -> nodes completed so far are done, the next one is
 *                       active, the gate lights up once every pre-gate step
 *                       finished (gate stays idle while steps are running)
 * handoff (no progress) -> nodes before approval_gate done, gate active
 * blocked -> nodes before gate done, gate blocked
 * done    -> every node done
 */
export function deriveNodeStates(
  nodes: NodeLike[],
  snapshot: RunEvent | null | undefined,
): Record<string, NodeRuntimeState> {
  const result: Record<string, NodeRuntimeState> = {};
  if (!snapshot) {
    nodes.forEach((node) => {
      result[node.id] = "idle";
    });
    return result;
  }
  if (snapshot.status === "done") {
    nodes.forEach((node) => {
      result[node.id] = "done";
    });
    return result;
  }
  const gateIndex = nodes.findIndex((node) => node.type === "approval_gate");

  if (snapshot.status === "handoff" && snapshot.progress) {
    const preGateCount = gateIndex < 0 ? nodes.length : gateIndex;
    const total = Math.min(snapshot.progress.total, preGateCount);
    const completed = Math.max(0, Math.min(snapshot.progress.completed, total));
    nodes.forEach((node, index) => {
      if (gateIndex < 0) {
        result[node.id] = index < completed ? "done" : index === completed ? "active" : "idle";
        return;
      }
      if (index < gateIndex) {
        result[node.id] = index < completed ? "done" : index === completed ? "active" : "idle";
      } else if (index === gateIndex) {
        result[node.id] = completed >= preGateCount ? "active" : "idle";
      } else {
        result[node.id] = "idle";
      }
    });
    return result;
  }

  nodes.forEach((node, index) => {
    if (gateIndex < 0) {
      result[node.id] = index === 0 ? (snapshot.status === "blocked" ? "blocked" : "active") : "idle";
      return;
    }
    if (index < gateIndex) {
      result[node.id] = "done";
    } else if (index === gateIndex) {
      result[node.id] = snapshot.status === "blocked" ? "blocked" : "active";
    } else {
      result[node.id] = "idle";
    }
  });
  return result;
}

export interface HardwareStageDefinition {
  title: string;
  engine: "skyvern_block" | "browser_use_atomic" | "approval_gate" | "api_or_cli";
  statusLabel: string;
}

export const HARDWARE_NODE_TYPES: readonly HardwareNodeType[] = [
  "skyvern_block",
  "browser_use_atomic",
  "approval_gate",
  "api_or_cli",
] as const;
