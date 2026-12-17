import type { RunEvent, RunStatus } from "./types";

export const RUN_STATUSES: readonly RunStatus[] = ["done", "blocked", "handoff"] as const;

export function isRunStatus(value: unknown): value is RunStatus {
  return typeof value === "string" && (RUN_STATUSES as readonly string[]).includes(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Runtime contract check for data crossing the SSE boundary. */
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
  const artifacts = value.artifacts;
  if (
    !isRecord(artifacts) ||
    !isRecord(artifacts.gerber_check) ||
    !Array.isArray(artifacts.bom_matches) ||
    !isRecord(artifacts.order_snapshot)
  ) {
    throw new Error("运行快照缺少 artifacts.gerber_check / bom_matches / order_snapshot");
  }
  if (typeof value.run_id !== "string" || typeof value.workflow_name !== "string") {
    throw new Error("运行快照缺少工作流信息");
  }
  return value as unknown as RunEvent;
}
