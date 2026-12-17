export type RunStatus = "done" | "blocked" | "handoff";

export type ScenarioId =
  | "pcb_prototype"
  | "smt_assembly"
  | "bom_sourcing"
  | "fa_market"
  | "part_search";

export type ResumeDecision = "approve" | "reject" | "takeover" | "abort";

export type MatchStatus = "exact" | "partial" | "none";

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

export interface HardwareArtifacts {
  gerber_check: GerberCheckArtifact;
  bom_matches: BomMatchRow[];
  order_snapshot: OrderSnapshot;
}

export interface NextAction {
  type: "approval" | "manual_takeover" | "external_handoff";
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
}

export interface RunFileRef {
  name: string;
  kind?: string;
  size?: number;
}
