import { API_BASE, apiRequest } from "./client";
import { assertRunEvent } from "./contracts";
import type {
  AgentConfigPublic,
  AgentConfigUpdate,
  AgentTestResult,
  ResumeDecision,
  RunEvent,
  RunFileRef,
  ScenarioId,
} from "./types";

export interface StartRunInput {
  scenario: ScenarioId;
  variables?: Record<string, unknown>;
  files?: RunFileRef[];
  prompt?: string;
}

export async function startHardwareRun(input: StartRunInput): Promise<RunEvent> {
  const payload = await apiRequest<unknown>("/api/hardware/run", {
    method: "POST",
    body: JSON.stringify({
      scenario: input.scenario,
      variables: input.variables ?? {},
      files: input.files ?? [],
      prompt: input.prompt ?? null,
    }),
  });
  return assertRunEvent(payload);
}

export interface SendMessageInput {
  runId: string;
  message: string;
  files?: RunFileRef[];
}

/** Advance the run by exactly one step on behalf of the user's request. */
export async function sendHardwareMessage(input: SendMessageInput): Promise<RunEvent> {
  const payload = await apiRequest<unknown>("/api/hardware/message", {
    method: "POST",
    body: JSON.stringify({
      run_id: input.runId,
      message: input.message,
      files: input.files ?? [],
    }),
  });
  return assertRunEvent(payload);
}

export async function resumeHardwareRun(
  runId: string,
  gateId: string,
  decision: ResumeDecision,
): Promise<RunEvent> {
  const payload = await apiRequest<unknown>("/api/hardware/resume", {
    method: "POST",
    body: JSON.stringify({ run_id: runId, gate_id: gateId, decision }),
  });
  return assertRunEvent(payload);
}

export async function fetchAgentConfig(): Promise<AgentConfigPublic> {
  return apiRequest<AgentConfigPublic>("/api/hardware/agent", { method: "GET" });
}

export async function saveAgentConfig(update: AgentConfigUpdate): Promise<AgentConfigPublic> {
  return apiRequest<AgentConfigPublic>("/api/hardware/agent/config", {
    method: "POST",
    body: JSON.stringify(update),
  });
}

export async function testAgentConnection(): Promise<AgentTestResult> {
  return apiRequest<AgentTestResult>("/api/hardware/agent/test", { method: "POST" });
}

export async function fetchWorkflowPreset(file: string): Promise<unknown> {
  const response = await fetch(`/workflows/${file}`);
  if (!response.ok) {
    throw new Error(`无法加载工作流模板 /workflows/${file}（HTTP ${response.status}）`);
  }
  return response.json();
}

/** Download URL for a generated engineering file unlocked by completed steps. */
export function outputDownloadUrl(runId: string, fileName: string): string {
  return `${API_BASE}/api/hardware/runs/${encodeURIComponent(runId)}/outputs/${encodeURIComponent(fileName)}`;
}
