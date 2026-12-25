const BASE = "/api/lab";

export class LabError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function isApiKeyGateError(e: unknown): boolean {
  return e instanceof LabError && (e.code === "api_key_required" || e.status === 403);
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    let code: string | undefined;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
      else if (data.detail && typeof data.detail === "object") {
        const d = data.detail as { message?: string; code?: string };
        message = d.message || message;
        code = d.code;
      }
    } catch {
      /* keep default */
    }
    throw new LabError(message, res.status, code);
  }
  return (await res.json()) as T;
}

export const labApi = {
  get: <T = Record<string, unknown>>(path: string) => call<T>("GET", path),
  post: <T = Record<string, unknown>>(path: string, body?: unknown) => call<T>("POST", path, body ?? {}),
  put: <T = Record<string, unknown>>(path: string, body?: unknown) => call<T>("PUT", path, body ?? {}),
};

export interface ProviderOption {
  id: string;
  name: string;
  name_zh?: string;
  model: string;
  models: string[];
  base_url: string;
  has_key: boolean;
  key_masked: string;
}

export interface AgentConfigResponse {
  shared: { use_shared?: boolean; has_key: boolean; key_masked: string; provider?: string; model?: string; base_url?: string };
  agents: Record<string, { use_shared?: boolean; has_key: boolean; key_masked: string; provider?: string; model?: string; base_url?: string }>;
  roles: { id: string; label: string }[];
  api_gate: { configured: boolean; message: string; sources: string[]; key_masked: string; default_provider: string; default_model: string };
  providers_available: ProviderOption[];
  default_provider: string;
  providers_configured: string[];
}

export interface BoardItem {
  id: string;
  title: string;
  source: string;
  subtitle: string;
  components?: number;
  updated_at?: string;
}

export interface OverviewResponse {
  api_gate: AgentConfigResponse["api_gate"];
  agent_roles: { id: string; label: string; capability: string }[];
  jlc_official_cli: { available: boolean; version?: string; path?: string; mode?: string; note?: string };
  hil_serial_ports: { device: string; description: string }[];
  pyserial_available: boolean;
  verilog_external_tools: Record<string, boolean>;
  capabilities_note: { explanation: string };
}

export interface ImageItem {
  kind?: string;
  label?: string;
  url: string;
  bytes?: number;
  source?: string;
}

export interface ExperimentResult {
  id: string;
  name: string;
  category: string;
  verdict: string;
  summary: string;
  metrics?: Record<string, unknown>;
  assumptions?: string[];
  waveform?: { x_label?: string; y_label?: string; series?: { label: string; x: number[]; y: number[] }[] } | Record<string, unknown> | null;
  ms?: number;
}

export interface MultiAgentTask {
  id: string;
  role: string;
  title: string;
  label: string;
  deps: string[];
  status: string;
  budget_tokens: number;
  tokens_used: number;
  budget_exceeded?: boolean;
  elapsed_ms: number;
  summary: Record<string, unknown> | null;
  error: string;
  artifacts: { label: string; url: string; filename?: string }[];
  llm_config: { provider?: string; model?: string; key_source?: string; use_shared?: boolean };
}

export interface MultiAgentRun {
  id: string;
  goal: string;
  status: string;
  total_tokens: number;
  elapsed_ms?: number;
  planner?: { planner_source?: string; architecture_decision?: string; planner_error?: string };
  tasks: MultiAgentTask[];
  events: { ts: string; kind: string; message: string }[];
  cross_layer_report?: Record<string, unknown>;
  artifact_urls?: { label: string; url: string }[];
}
