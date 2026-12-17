import { apiRequest } from "./client";
import { assertRunEvent } from "./contracts";
import type { ResumeDecision, RunEvent, RunFileRef, ScenarioId } from "./types";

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
      variables: {
        ...(input.variables ?? {}),
        ...(input.prompt ? { prompt: input.prompt } : {}),
      },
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

export async function fetchWorkflowPreset(file: string): Promise<unknown> {
  const response = await fetch(`/workflows/${file}`);
  if (!response.ok) {
    throw new Error(`无法加载工作流模板 /workflows/${file}（HTTP ${response.status}）`);
  }
  return response.json();
}
