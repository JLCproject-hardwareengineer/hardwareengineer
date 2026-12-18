import type { RunEvent, RunStatus } from "./types";

export const RUN_STATUSES: readonly RunStatus[] = ["done", "blocked", "handoff"] as const;

export const NEXT_ACTION_TYPES = [
  "approval",
  "manual_takeover",
  "external_handoff",
  "await_user_request",
] as const;

export function isRunStatus(value: unknown): value is RunStatus {
  return typeof value === "string" && (RUN_STATUSES as readonly string[]).includes(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Runtime contract check for data crossing the SSE / HTTP boundary. */
export function assertRunEvent(value: unknown): RunEvent {
  if (!isRecord(value)) {
    throw new Error("运行快照格式错误：期望对象");
  }
  if (typeof value.run_id !== "string" || typeof value.revision !== "number") {
    throw new Error("运行快照缺少 run_id / revision");
  }
  if (!isRunStatus(value.status)) {
    throw new Error(`非法的运行状态：${String(value.status)}`);
  }
  if (typeof value.stage !== "string" || !isRecord(value.next_action)) {
    throw new Error("运行快照缺少 stage / next_action");
  }
  const actionType = value.next_action.type;
  if (
    typeof actionType !== "string" ||
    !(NEXT_ACTION_TYPES as readonly string[]).includes(actionType)
  ) {
    throw new Error(`非法的 next_action.type：${String(actionType)}`);
  }
  const artifacts = value.artifacts;
  if (
    !isRecord(artifacts) ||
    !isRecord(artifacts.gerber_check) ||
    !Array.isArray(artifacts.bom_matches) ||
    !isRecord(artifacts.order_snapshot)
  ) {
    throw new Error("运行快照缺少 artifacts.gerber_check / bom_matches / order_snapshot");
  }
  if (
    artifacts.generation !== undefined &&
    artifacts.generation !== null &&
    (!isRecord(artifacts.generation) || !Array.isArray(artifacts.generation.sections))
  ) {
    throw new Error("运行快照的 artifacts.generation 非法");
  }
  if (artifacts.outputs !== undefined && !Array.isArray(artifacts.outputs)) {
    throw new Error("运行快照的 artifacts.outputs 非法");
  }
  if (typeof value.run_id !== "string" || typeof value.workflow_name !== "string") {
    throw new Error("运行快照缺少工作流信息");
  }
  if (value.progress !== undefined && value.progress !== null) {
    const progress = value.progress;
    if (
      !isRecord(progress) ||
      typeof progress.completed !== "number" ||
      typeof progress.total !== "number" ||
      !Number.isFinite(progress.completed) ||
      !Number.isFinite(progress.total) ||
      progress.completed < 0 ||
      progress.total < 0 ||
      progress.completed > progress.total
    ) {
      throw new Error("运行快照的 progress 非法");
    }
    if (
      progress.awaiting_step !== undefined &&
      progress.awaiting_step !== null &&
      typeof progress.awaiting_step !== "string"
    ) {
      throw new Error("运行快照的 progress.awaiting_step 非法");
    }
  }
  if (value.stage_label !== undefined && value.stage_label !== null && typeof value.stage_label !== "string") {
    throw new Error("运行快照的 stage_label 非法");
  }
  if (value.agent !== undefined) {
    if (!isRecord(value.agent) || typeof value.agent.configured !== "boolean") {
      throw new Error("运行快照的 agent 非法");
    }
  }
  if (value.stage_reports !== undefined && !Array.isArray(value.stage_reports)) {
    throw new Error("运行快照的 stage_reports 非法");
  }
  if (value.suggestions !== undefined && !Array.isArray(value.suggestions)) {
    throw new Error("运行快照的 suggestions 非法");
  }
  return value as unknown as RunEvent;
}
