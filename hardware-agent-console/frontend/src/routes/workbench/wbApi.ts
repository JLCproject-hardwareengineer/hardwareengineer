import type {
  AgentEvent,
  AgentSession,
  CatalogCategory,
  CatalogPart,
  CatalogSearchResult,
  CatalogStats,
  Flow,
  LegacyCommand,
  LegacyResult,
  Overview,
  ProviderInfo,
  ProvidersResponse,
  ReasonResult,
  SimAnalysis,
  SimResult,
  ToolGroup,
  ToolInfo,
  SimMonteCarloResult,
  SimFourierResult,
  SimSvgResult,
  SimExtraResult,
} from "./wbTypes";

export type { CatalogPart } from "./wbTypes";

export interface SimExtraPreset {
  id: string;
  title: string;
  analysis: string;
  category?: string;
  desc?: string;
  netlist: string;
  options: Record<string, unknown>;
}

export interface LogicPreset {
  id: string;
  title?: string;
  netlist: string;
  vectors?: Record<string, unknown>[];
  inputs?: string[];
  outputs?: string[];
}

const BASE = "/api/wb";

export class WbError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function parseHttpDetail(data: unknown, fallback: string): { message: string; code: string | undefined } {
  const d = (data as { detail?: unknown })?.detail;
  if (typeof d === "string" && d.trim()) return { message: d, code: undefined };
  if (d && typeof d === "object") {
    const obj = d as { message?: string; code?: string };
    return { message: obj.message || fallback, code: obj.code };
  }
  return { message: fallback, code: undefined };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) {
    let info: { message: string; code: string | undefined } = { message: `HTTP ${res.status}`, code: undefined };
    try {
      info = parseHttpDetail(await res.json(), info.message);
    } catch {
      /* keep default */
    }
    throw new WbError(info.message, res.status, info.code);
  }
  return (await res.json()) as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, { method: "POST", body: JSON.stringify(body ?? {}) });
}

export interface SearchParams {
  q?: string;
  category?: string;
  in_stock?: boolean;
  official?: boolean;
  sort?: string;
  limit?: number;
  offset?: number;
}

export const wbApi = {
  health: () => request<Record<string, unknown>>("/health"),
  overview: () => request<Overview>("/overview"),

  catalogStats: () => request<CatalogStats>("/catalog/stats"),
  catalogMemory: () => request<Record<string, unknown>>("/catalog/memory"),
  catalogCategories: (limit = 0) => request<{ categories: CatalogCategory[] }>(`/catalog/categories?limit=${limit}`),
  catalogSearch: (params: SearchParams) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.category) qs.set("category", params.category);
    if (params.in_stock) qs.set("in_stock", "true");
    if (params.official) qs.set("official", "true");
    if (params.sort) qs.set("sort", params.sort);
    qs.set("limit", String(params.limit ?? 20));
    qs.set("offset", String(params.offset ?? 0));
    return request<CatalogSearchResult>(`/catalog/search?${qs.toString()}`);
  },
  catalogPart: (code: string) => request<CatalogPart>(`/catalog/part/${encodeURIComponent(code)}`),

  simRun: (netlist: string, analysis: SimAnalysis = "auto", options: Record<string, unknown> = {}) =>
    post<SimResult>("/sim/run", { netlist, analysis, options }),

  simMonteCarlo: (netlist: string, opts: { runs?: number; tolerance?: number; seed?: number; watch?: string; distribution?: string } = {}) =>
    post<SimMonteCarloResult>("/sim/monte-carlo", { netlist, ...opts }),
  simFourier: (netlist: string, opts: { node?: string; harmonics?: number; fundamental_hz?: number } = {}) =>
    post<SimFourierResult>("/sim/fourier", { netlist, ...opts }),
  simSvg: (netlist: string, width = 960) => post<SimSvgResult>("/sim/svg", { netlist, width }),

  // Expanded simulations: advanced SPICE analyses, digital logic, Verilog RTL, power/thermal/control systems
  simExtra: (analysis: string, netlist: string, options: Record<string, unknown> = {}) => {
    const paths: Record<string, string> = {
      noise: "/sim/noise",
      tf: "/sim/tf",
      temp: "/sim/temp-sweep",
      sens: "/sim/sensitivity",
      power: "/sim/power",
      stability: "/sim/stability",
      eye: "/sim/eye",
      group_delay: "/sim/group-delay",
      impedance: "/sim/impedance",
      corner: "/sim/corner",
    };
    const path = paths[analysis] || `/sim/advanced?analysis=${encodeURIComponent(analysis)}`;
    return post<SimExtraResult>(path, { netlist, options });
  },
  simExtraPresets: () => request<{ presets: SimExtraPreset[]; analyses: string[] }>("/sim/extra-presets"),
  simLogic: (body: { netlist?: string; preset?: string; vectors?: Record<string, unknown>[] | null; clock?: string; inputs?: string[] | null; outputs?: string[] | null; truth_table?: boolean }) =>
    post<SimExtraResult>("/sim/logic", body),
  simLogicPresets: () => request<{ presets: LogicPreset[]; gates: string[] }>("/sim/logic-presets"),
  simVerilog: (body: { code?: string; preset?: string; vectors?: Record<string, unknown>[] | null; cycles?: number; clock?: string | null; module_name?: string | null }) =>
    post<SimExtraResult>("/sim/verilog", body),
  simVerilogPresets: () => request<{ presets: { id: string; label?: string; module_name?: string; code: string }[] }>("/sim/verilog-presets"),
  simSystem: (kind: "buck" | "boost" | "thermal" | "battery" | "pid" | "motor", params: Record<string, unknown>) =>
    post<SimExtraResult>("/sim/system", { kind, params }),

  providers: () => request<ProvidersResponse>("/providers"),
  saveProvider: (pid: string, body: { api_key?: string; model?: string; base_url?: string; make_default?: boolean }) =>
    post<ProviderInfo>(`/providers/${pid}`, body),
  clearProviderKey: (pid: string) => request<ProviderInfo>(`/providers/${pid}/key`, { method: "DELETE" }),
  setDefaultProvider: (pid: string, model?: string) => post<ProviderInfo>(`/providers/${pid}/default`, { model }),
  testProvider: (pid: string, model?: string) =>
    post<{ ok: boolean; content?: string; error?: string; latency_ms?: number; provider?: string; model?: string }>(
      `/providers/${pid}/test`,
      { model },
    ),

  tools: (group?: string) =>
    request<{ tools: ToolInfo[]; groups: ToolGroup[]; count: number }>(`/tools${group ? `?group=${encodeURIComponent(group)}` : ""}`),
  runTool: (name: string, args: Record<string, unknown>) =>
    post<{ ok: boolean; tool: string; result: unknown; error: string; ms: number }>(`/tools/${encodeURIComponent(name)}/run`, { args }),

  flows: () => request<{ flows: { id: string; prompt: string; status: string; current_step: number; total_steps: number }[] }>("/flows"),
  createFlow: (prompt: string, strategy = "balanced") => post<Flow>("/flows", { prompt, strategy, chamfer: true }),
  flow: (fid: string) => request<Flow>(`/flows/${fid}`),
  nextFlow: (fid: string) => post<Flow>(`/flows/${fid}/next`),
  runFlow: (fid: string) => post<Flow>(`/flows/${fid}/run`),

  agentSessions: () => request<{ sessions: { id: string; title: string; updated_at: string; turns: number }[] }>("/agent/sessions"),
  agentSession: (sid: string) => request<AgentSession>(`/agent/sessions/${sid}`),
  deleteSession: (sid: string) => request<{ ok: boolean }>(`/agent/sessions/${sid}`, { method: "DELETE" }),
  agentMessage: (body: { session_id?: string; text: string; use_web?: boolean; use_llm?: boolean }) =>
    post<{ session: AgentSession; turn: Record<string, unknown> }>("/agent/message", body),

  reason: (query: string, opts?: { use_web?: boolean; use_llm?: boolean; depth?: string }) =>
    post<ReasonResult>("/reason", { query, use_web: opts?.use_web ?? true, use_llm: opts?.use_llm ?? true, depth: opts?.depth ?? "auto" }),

  legacyCommands: () => request<{ available: boolean; commands: LegacyCommand[]; count: number }>("/cli/commands"),
  legacyRun: (args: string, timeout_s = 40) => post<LegacyResult>("/cli/run", { args, timeout_s }),

  // Real JLCPCB live lookup + hardware encyclopedia
  jlcPart: (code: string) => request<JlcLivePart>(`/jlc/part/${encodeURIComponent(code)}`),
  jlcQuote: (codes: string[], quantities?: Record<string, number>) =>
    post<JlcQuote>("/jlc/quote", { codes, quantities: quantities || {} }),
  encyclopedia: (q = "", category = "", limit = 50) => {
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (category) qs.set("category", category);
    qs.set("limit", String(limit));
    return request<EncyclopediaResponse>(`/encyclopedia?${qs.toString()}`);
  },
};

export interface JlcLivePart {
  ok: boolean;
  code: string;
  source?: string;
  fetched_at?: string;
  cached?: boolean;
  error?: string;
  part?: {
    code: string;
    mpn: string;
    brand: string;
    category: string;
    package: string;
    description: string;
    stock: number;
    price: number;
    library_type: string;
    url: string;
  };
}

export interface JlcQuoteLine {
  code: string;
  mpn: string;
  brand: string;
  category: string;
  package: string;
  stock: number;
  price: number;
  url: string;
  qty: number;
  line_cost: number;
}

export interface JlcQuote {
  ok: boolean;
  source: string;
  fetched_at: string;
  lines: JlcQuoteLine[];
  line_count: number;
  total_cost: number;
  currency: string;
  order_url: string;
  parts_url: string;
  errors: string[];
  notice: string;
}

export interface EncyclopediaEntry {
  id: string;
  title: string;
  category: string;
  summary: string;
  key_params: string[];
  tips: string[];
  query: string;
  tool: string;
  examples: { code: string; mpn: string; package: string; price: number }[];
}

export interface EncyclopediaResponse {
  total: number;
  categories: { name: string; count: number }[];
  items: EncyclopediaEntry[];
}

/**
 * Stream one agent turn over SSE (POST /agent/stream).  Calls onEvent for every
 * event and resolves with the final "result" payload.
 */
export async function agentStream(
  body: { session_id?: string; text: string; use_web?: boolean; use_llm?: boolean },
  onEvent: (ev: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<{ session_id: string; turn: Record<string, unknown> } | null> {
  const res = await fetch(`${BASE}/agent/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    let info: { message: string; code: string | undefined } = { message: `stream failed: HTTP ${res.status}`, code: undefined };
    try {
      info = parseHttpDetail(await res.json(), info.message);
    } catch {
      /* keep default */
    }
    throw new WbError(info.message, res.status, info.code);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: { session_id: string; turn: Record<string, unknown> } | null = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";
    for (const chunk of chunks) {
      const line = chunk
        .split("\n")
        .find((l) => l.startsWith("data: "));
      if (!line) continue;
      try {
        const ev = JSON.parse(line.slice(6)) as AgentEvent;
        if (ev.type === "result") {
          result = { session_id: String(ev.session_id), turn: (ev.turn as unknown as Record<string, unknown>) || {} };
        }
        onEvent(ev);
      } catch {
        /* ignore malformed chunk */
      }
    }
  }
  return result;
}

export function fmtBytes(n: number | undefined | null): string {
  const v = Number(n || 0);
  if (v >= 1048576) return `${(v / 1048576).toFixed(2)} MB`;
  if (v >= 1024) return `${(v / 1024).toFixed(1)} KB`;
  return `${v} B`;
}

export function fmtNum(n: number | undefined | null): string {
  return Number(n || 0).toLocaleString("en-US");
}

