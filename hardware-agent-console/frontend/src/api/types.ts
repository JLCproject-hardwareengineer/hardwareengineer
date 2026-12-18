export type RunStatus = "done" | "blocked" | "handoff";

export type ScenarioId =
  | "pcb_prototype"
  | "smt_assembly"
  | "bom_sourcing"
  | "fa_market"
  | "part_search"
  | "print_modeling";

export type ResumeDecision = "approve" | "reject" | "takeover" | "abort";

export type MatchStatus = "exact" | "partial" | "none";

export type AgentSource = "live_ai" | "local_engine";

export type HardwareNodeType =
  | "skyvern_block"
  | "browser_use_atomic"
  | "approval_gate"
  | "api_or_cli";

export interface WorkflowNodeData {
  order: number;
  title: string;
  subtitle: string;
  kind: string;
  [key: string]: unknown;
}

export interface WorkflowNodeDefinition {
  id: string;
  type: HardwareNodeType;
  position: { x: number; y: number };
  data: WorkflowNodeData;
}

export interface WorkflowEdgeDefinition {
  id: string;
  source: string;
  target: string;
}

export interface WorkflowPreset {
  id: string;
  scenario: ScenarioId;
  name: string;
  version: string;
  description: string;
  defaultPrompt: string;
  variables: Record<string, unknown>;
  nodes: WorkflowNodeDefinition[];
  edges: WorkflowEdgeDefinition[];
}

export interface GerberField {
  key: string;
  label: string;
  expected: string;
  parsed: string;
  mismatch: boolean;
  note?: string | null;
}

export interface GerberCheckArtifact {
  file_name: string;
  parsed_at: string;
  fields: GerberField[];
}

export interface BomMatchRow {
  row_index: number;
  user_mpn: string;
  matched_mpn: string | null;
  match_status: MatchStatus;
  unit_price: number | null;
  quantity: number;
  package?: string | null;
  note?: string | null;
}

export interface CartItem {
  name: string;
  spec?: string | null;
  qty: number;
  unit_price: number;
  subtotal: number;
}

export interface OrderSnapshot {
  order_no: string;
  snapshot_at: string;
  read_only: boolean;
  selection_mode: string;
  params: Record<string, string>;
  cart: CartItem[];
  subtotal: number;
  engineering_fee: number;
  total: number;
  currency: string;
  target_url: string;
}

export interface SectionItem {
  label: string;
  value: string;
  detail?: string | null;
}

export interface GenerationTable {
  title: string;
  columns: string[];
  rows: string[][];
}

export interface GenerationSection {
  key: string;
  title: string;
  summary: string;
  items: SectionItem[];
  table: GenerationTable | null;
}

export interface GenerationArtifact {
  kind: "pcb" | "smt" | "model3d" | "bom" | "fa" | "part";
  title: string;
  subtitle: string;
  generated_at: string;
  completed_steps: number;
  total_steps: number;
  sections: GenerationSection[];
}

export interface GeneratedFile {
  name: string;
  kind: string;
  description: string;
  step_order: number;
  media_type: string;
  size_bytes: number;
}

export interface HardwareArtifacts {
  gerber_check: GerberCheckArtifact;
  bom_matches: BomMatchRow[];
  order_snapshot: OrderSnapshot;
  generation?: GenerationArtifact | null;
  outputs?: GeneratedFile[];
}

export interface NextAction {
  type: "approval" | "manual_takeover" | "external_handoff" | "await_user_request";
  label: string;
  description?: string | null;
  gate_id?: string | null;
  url?: string | null;
}

export interface GateInfo {
  id: string;
  title: string;
  description: string;
}

export interface Blocker {
  code: string;
  title: string;
  reason: string;
}

export interface ActiveAtomic {
  label: string;
  fields: string[];
  target_url?: string | null;
  source: string;
}

/** How far the user-driven agent has advanced through the pre-gate steps. */
export interface RunProgress {
  completed: number;
  total: number;
  step_title?: string | null;
  awaiting_step?: string | null;
}

export interface StageReport {
  step_id: string;
  order: number;
  title: string;
  engine: string;
  status: "done" | "pending";
  request?: string | null;
  summary?: string | null;
  reply?: string | null;
  highlights: string[];
  risks: string[];
  source?: AgentSource | null;
  at?: string | null;
}

export interface AgentTurn {
  turn_id: string;
  reply: string;
  summary: string;
  highlights: string[];
  risks: string[];
  suggestions: string[];
  source: AgentSource;
  provider: string;
  model?: string | null;
  latency_ms: number;
  step_id?: string | null;
  step_order?: number | null;
  step_title?: string | null;
  user_message: string;
  tokens?: number | null;
  error?: string | null;
  at: string;
}

export interface AgentInfo {
  configured: boolean;
  mode: "live" | "local";
  provider: string;
  base_url: string;
  model: string;
  turns: number;
  last_turn: AgentTurn | null;
  history: AgentTurn[];
}

export interface AgentConfigPublic {
  configured: boolean;
  mode: "live" | "local";
  provider: string;
  base_url: string;
  model: string;
  api_key_hint: string;
  env_file: string;
  json_mode: boolean;
}

export interface AgentConfigUpdate {
  base_url?: string;
  model?: string;
  api_key?: string;
  provider?: string;
  json_mode?: boolean;
  clear_key?: boolean;
}

export interface AgentTestResult {
  ok: boolean;
  mode?: string;
  model?: string;
  provider?: string;
  latency_ms?: number;
  sample?: string;
  detail?: string;
}

export interface RunEvent {
  run_id: string;
  revision: number;
  scenario: ScenarioId;
  workflow_id: string;
  workflow_name: string;
  stage: string;
  status: RunStatus;
  artifacts: HardwareArtifacts;
  next_action: NextAction;
  gate: GateInfo | null;
  blocker: Blocker | null;
  active_atomic: ActiveAtomic;
  vnc_url: string | null;
  created_at: string;
  progress?: RunProgress | null;
  stage_label?: string | null;
  agent: AgentInfo;
  stage_reports: StageReport[];
  suggestions: string[];
}

export interface RunFileRef {
  name: string;
  kind?: string;
  size?: number;
}
