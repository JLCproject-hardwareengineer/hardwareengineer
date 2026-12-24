export type ScreenParams = Record<string, string | undefined>;

export interface ScreenProps {
  params: ScreenParams;
  navigate: (screen: ScreenId, params?: ScreenParams) => void;
  notify: (text: string, kind?: "info" | "ok" | "err") => void;
}

export type ScreenId =
  | "home"
  | "agent"
  | "flow"
  | "catalog"
  | "part"
  | "providers"
  | "tools"
  | "tool"
  | "legacy"
  | "examples"
  | "example"
  | "reason"
  | "sim"
  | "help";

export interface CatalogPart {
  code: string;
  mpn: string;
  brand: string;
  category: string;
  package: string;
  description: string;
  stock: number;
  price: number;
  price_text?: string;
  flags?: number;
  official?: boolean;
  in_stock?: boolean;
  jlc_class?: string;
  source?: string;
  score?: number | null;
}

export interface CatalogSearchResult {
  query: string;
  total: number;
  returned: number;
  offset: number;
  limit: number;
  sort: string;
  scanned_blocks: number;
  took_ms: number;
  items: CatalogPart[];
}

export interface CatalogShard {
  file: string;
  bytes: number;
  count: number;
  first_code: string;
  last_code: string;
  blocks: number;
}

export interface CatalogStats {
  format: string;
  available: boolean;
  total: number;
  target_total?: number;
  coverage_pct?: number;
  shard_count: number;
  shard_max_bytes: number;
  largest_shard_bytes: number;
  disk_bytes: number;
  block_records: number;
  generated_at: string;
  shards: CatalogShard[];
  categories: number;
  memory_budget_bytes: number;
  cache: { blocks: number; bytes: number; max_bytes: number; hits: number; misses: number };
  rss_bytes: number;
  meta?: Record<string, unknown>;
}

export interface CatalogCategory {
  name: string;
  count: number;
}

export interface ProviderInfo {
  id: string;
  name: string;
  name_zh: string;
  featured: boolean;
  base_url: string;
  default_base_url: string;
  models: string[];
  model: string;
  env: string[];
  key_hint: string;
  docs: string;
  notes: string;
  has_key: boolean;
  key_source: string;
  key_masked: string;
  updated_at?: string;
}

export interface ProvidersResponse {
  default: string;
  providers: ProviderInfo[];
  configured: string[];
  featured: string[];
  count: number;
}

export interface ToolInfo {
  name: string;
  group: string;
  group_title: string;
  title: string;
  description: string;
  schema: Record<string, unknown>;
}

export interface ToolGroup {
  id: string;
  title: string;
  count: number;
}

export interface FlowStep {
  id: string;
  index: number;
  title: string;
  subtitle: string;
  status: "pending" | "running" | "done" | "error";
  result: Record<string, unknown> | null;
  error: string;
  ms: number;
}

export interface Flow {
  id: string;
  prompt: string;
  title: string;
  strategy: string;
  chamfer: boolean;
  status: "running" | "done" | "error";
  current_step: number;
  total_steps: number;
  project_id: string | null;
  created_at: string;
  updated_at: string;
  steps: FlowStep[];
}

export interface Citation {
  title: string;
  url: string;
  snippet?: string;
  source?: string;
}

export interface AgentMessage {
  role: "user" | "assistant";
  content: string;
  ts?: string;
  intent?: string;
  intent_label?: string;
  confidence?: number;
  source?: string;
  citations?: Citation[];
  tool_calls?: { tool: string; ok: boolean; ms: number; summary: Record<string, unknown> }[];
  project_id?: string | null;
  suggested_tools?: string[];
}

export interface AgentSession {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: AgentMessage[];
  turns?: AgentTurn[];
}

export interface AgentTurn {
  id: string;
  prompt: string;
  content: string;
  tool_calls: { tool: string; ok: boolean; ms: number; summary: Record<string, unknown> }[];
  reasoning: ReasonResult;
  project_id?: string | null;
  ms: number;
}

export interface AgentEvent {
  type: string;
  stage?: string;
  status?: string;
  label?: string;
  detail?: string;
  ms?: number;
  tool?: string;
  ok?: boolean;
  summary?: Record<string, unknown>;
  content?: string;
  message?: AgentMessage;
  session_id?: string;
  turn?: AgentTurn;
  error?: string;
  project_id?: string;
  [key: string]: unknown;
}

export interface ReasonResult {
  query: string;
  intent: string;
  intent_label: string;
  analysis: { constraints?: Record<string, unknown>; parts?: string[]; keywords?: string[]; calculators?: string[] };
  answer: {
    summary: string;
    requirements: string[];
    constraints: string[];
    risks: string[];
    next_actions: string[];
    suggested_tools: string[];
    citations: string[];
    confidence: number;
  };
  evidence: {
    web: Citation[];
    catalog: { code: string; mpn: string; brand: string; package: string; stock: number; price: number }[];
    calculators: { tool: string; result: Record<string, unknown> }[];
    errors: string[];
  };
  source: string;
  cached?: boolean;
  timings_ms: Record<string, number>;
}

export interface LegacyCommand {
  name: string;
  description: string;
  subcommands?: string[];
}

export interface LegacyResult {
  ok: boolean;
  args: string;
  exit_code: number;
  stdout: string;
  stderr: string;
  ms: number;
}

export interface ExampleSummary {
  title?: string;
  size?: string;
  layers?: number;
  components?: number;
  nets?: number;
  routed?: number;
  total_connections?: number;
  vias?: number;
  wire_length_mm?: number;
  strategy?: string;
  drc_clean?: boolean;
  drc_violations?: number;
  total_cost?: number;
  bom_lines?: number;
  solder_mask_color?: string;
  surface_finish?: string;
  [key: string]: unknown;
}

export interface ExampleItem {
  id: string;
  title: string;
  prompt: string;
  created_at: string;
  created_via: string;
  location: string;
  summary: ExampleSummary;
  artifacts: string[];
  steps: number;
}

export interface ExampleDetail extends Omit<ExampleItem, "steps" | "artifacts"> {
  tags: string[];
  project_id?: string;
  spec?: Record<string, unknown>;
  steps: { id: string; title: string; status: string; ms: number }[];
  components: { ref: string; name: string; value: string; package: string }[];
  bom_rows: {
    refs: string;
    comment: string;
    footprint: string;
    quantity: number;
    unit_price: number;
    lcsc: string;
    stock: number;
    match_mpn: string;
    verified?: boolean;
  }[];
  route?: Record<string, unknown>;
  drc?: Record<string, unknown>;
  research?: { citations?: Citation[]; queries?: string[]; key_parts?: Record<string, unknown>[]; errors?: string[] };
  artifacts: { name: string; bytes: number; preview?: string }[];
}

export interface Overview {
  catalog: { total: number; shard_count: number; largest_shard_bytes: number; disk_bytes: number; memory_budget_bytes: number; rss_bytes: number };
  providers: { default: string; model: string; has_key: boolean; key_source: string; base_url: string; configured: number; total: number };
  tools: number;
  tool_groups: ToolGroup[];
  legacy: { available: boolean; commands: number; command_names: string[] };
  examples: number;
}


// ---------------------------------------------------------------------------
// Circuit simulation
// ---------------------------------------------------------------------------

export type SimAnalysis = "auto" | "op" | "tran" | "dc" | "ac";

export interface SimDevice {
  name: string;
  type: string;
  [key: string]: unknown;
}

export interface SimOpReport {
  nodes: Record<string, number>;
  branches: Record<string, number>;
  devices: SimDevice[];
}

export interface SimTranMetrics {
  min?: number;
  max?: number;
  pp?: number;
  mean?: number;
  rms?: number;
  start?: number;
  end?: number;
  frequency_hz?: number;
  period_s?: number;
  cycles?: number;
  rise_time_s?: number;
}

export interface SimTranResult {
  t: number[];
  signals: Record<string, number[]>;
  metrics: Record<string, SimTranMetrics>;
  steps: number;
  step_size_s: number;
  tstop_s: number;
  be_steps: number;
  warnings: string[];
  signal_names: string[];
}

export interface SimDcResult {
  source: string;
  sweep: number[];
  signals: Record<string, number[]>;
  metrics: Record<string, SimTranMetrics & { midpoint_at?: number }>;
  points: number;
  signal_names: string[];
  warnings: string[];
}

export interface SimAcMetrics {
  peak_db?: number;
  peak_freq_hz?: number;
  start_db?: number;
  end_db?: number;
  cutoff_low_hz?: number;
  cutoff_high_hz?: number;
  bandwidth_hz?: number;
  phase_at_cutoff_deg?: number;
}

export interface SimAcResult {
  freq: number[];
  signals: Record<string, { mag_db: number[]; phase_deg: number[] }>;
  metrics: Record<string, SimAcMetrics>;
  points: number;
  signal_names: string[];
  warnings: string[];
}

export interface SimElementInfo {
  name: string;
  type: string;
  nodes?: string[];
  value?: number;
  model?: string;
  wave?: string;
  dc?: number;
}

export interface SimParsed {
  title: string;
  nodes: string[];
  elements: SimElementInfo[];
  element_count: number;
  analyses: string[];
  warnings: string[];
  errors: string[];
}

export interface SimResult {
  ok: boolean;
  analysis: string;
  errors: string[];
  warnings: string[];
  summary?: string;
  parsed?: SimParsed;
  op?: SimOpReport;
  tran?: SimTranResult;
  dc?: SimDcResult;
  ac?: SimAcResult;
  elapsed_ms?: number;
}


export interface SimMonteCarloResult {
  ok: boolean;
  errors?: string[];
  summary?: string;
  seed: number;
  runs: number;
  successful: number;
  failed: number;
  tolerance: number;
  distribution: string;
  watch: string;
  measure: string;
  samples: number[];
  stats: { mean: number; std: number; min: number; max: number; p5: number; p50: number; p95: number; cv_pct: number };
  histogram: { edges: number[]; counts: number[] };
  failures?: string[];
  elapsed_ms?: number;
}

export interface SimFourierResult {
  ok: boolean;
  errors?: string[];
  summary?: string;
  node: string;
  samples: number;
  fundamental_hz: number;
  fundamental_amplitude: number;
  dc_offset: number;
  harmonics: { n: number; freq_hz: number; amplitude: number; db_rel: number }[];
  thd_percent: number;
  snr_db: number;
}

export interface SimSvgResult {
  ok: boolean;
  errors?: string[];
  svg?: string;
  width?: number;
  height?: number;
  elements?: number;
  nodes?: string[];
  title?: string;
}
