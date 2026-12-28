// Typed client for the Hardware Agent Studio API (backend: backend/studio_server.py).

export const STUDIO_API = "/api/studio";

export class StudioApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.code = code;
    this.name = "StudioApiError";
    this.status = status;
  }
}

async function jfetch<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch (err) {
    throw new StudioApiError(`无法连接 Studio 后端：${err instanceof Error ? err.message : String(err)}`, 0);
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    let code: string | undefined;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (body?.detail !== undefined) {
        if (typeof body.detail === "string") {
          detail = body.detail;
        } else if (body.detail && typeof body.detail === "object") {
          const obj = body.detail as { message?: string; code?: string };
          detail = obj.message || JSON.stringify(body.detail);
          code = obj.code;
        } else {
          detail = JSON.stringify(body.detail);
        }
      }
    } catch {
      /* non-JSON error body */
    }
    throw new StudioApiError(detail, res.status, code);
  }
  return (await res.json()) as T;
}

function post<T>(url: string, body?: unknown): Promise<T> {
  return jfetch<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
}

// ---------------------------------------------------------------------------
// Types (loose where the payload is deeply nested design data)
// ---------------------------------------------------------------------------

export type Dict = Record<string, any>;

export interface StudioHealth {
  ok: boolean;
  app: string;
  version: string;
  steps: string[];
  strategies: { id: string; label: string; hint: string }[];
  presets: { label: string; prompt: string }[];
  library: { total: number; official_footprints: number; in_stock: number; db_path: string; attribution: string };
  cli: { mode: string; detected: boolean; authenticated: boolean; binary: string; note: string };
  ai: { configured: boolean; model: string | null };
  generation?: { template_free: boolean; note: string };
  video_styles?: { id: string; label: string; hint: string }[];
  board_creation?: { requires_api_key: boolean; api_key_configured: boolean; message?: string };
  attribution: string;
  license_notice: string;
}

export interface VideoResult {
  style: string;
  name: string;
  bytes: number;
  frames: number;
  fps: number;
  seconds: number;
  title: string;
  download: string;
  project_id: string;
  attribution: string;
}

export interface VideoItem {
  style: string;
  name: string;
  bytes: number;
  modified: string;
  download: string;
}

export interface StudioSpec {
  title: string;
  prompt: string;
  mcu: string;
  width_mm: number;
  height_mm: number;
  actual_width_mm?: number;
  actual_height_mm?: number;
  size_auto: boolean;
  layers: number;
  thickness_mm: number;
  copper_oz: number;
  solder_mask_color: string;
  solder_mask_hex: string;
  surface_finish: string;
  features: Dict;
  min_trace_mm: number;
  min_clearance_mm: number;
  signal_width_mm: number;
  power_width_mm: number;
  via_diameter_mm: number;
  via_drill_mm: number;
  edge_clearance_mm: number;
  route_strategy: string;
  grid_mm: number;
  chamfer: boolean;
  notes: string[];
  warnings: string[];
  parse_source: string;
  parse_model?: string | null;
  ai_error?: string | null;
  [k: string]: unknown;
}

export interface LogEntry {
  step: string;
  label: string;
  status: "done" | "warn" | "pending" | "error";
  ms: number;
  detail: string;
}

export interface Artifact {
  id: string;
  label: string;
  href: string;
  hint: string;
}

export interface StudioSummary {
  title: string;
  prompt: string;
  mcu: string;
  board: {
    width_mm: number;
    height_mm: number;
    requested_width_mm: number;
    requested_height_mm: number;
    layers: number;
    thickness_mm: number;
    copper_oz: number;
    solder_mask_color: string;
    solder_mask_hex: string;
    surface_finish: string;
  };
  components: number;
  nets: number;
  bom_lines: number;
  bom_cost: number;
  routed_connections: number;
  total_connections: number;
  routed_pct: number;
  unrouted_connections: number;
  vias: number;
  wire_length_mm: number;
  traces: number;
  strategy: string;
  algorithm?: string;
  optimizer?: string;
  bends?: number;
  order_search_steps?: number;
  blocker_ripups?: number;
  negotiation_rounds?: number;
  layer_lengths?: Record<string, number>;
  inner_length_mm?: number;
  stackup?: Dict;
  chamfer: boolean;
  route_elapsed_ms: number;
  drc_clean: boolean;
  drc_violations: number;
  drc_geometry_violations: number;
  parse_source: string;
  parse_model?: string | null;
  timings: Record<string, number>;
  hpwl_before_mm?: number;
  hpwl_after_mm?: number;
  placement_optimized?: boolean;
  pin_conflicts_count?: number;
  post_opt_runs?: number;
  post_opt_accepted?: number;
  via_cost?: number;
  diff_pairs?: { pair: string; plus: string; minus: string; length_a_mm: number; length_b_mm: number; skew_mm: number }[];
  diff_pair_skew_max_mm?: number;
}

export interface StudioProject {
  id: string;
  prompt: string;
  created_at: string;
  updated_at: string;
  revision: number;
  spec: StudioSpec;
  design: Dict;
  routing: Dict;
  drc: Dict;
  scene: Dict;
  log: LogEntry[];
  timings: Record<string, number>;
  summary: StudioSummary;
  package: PackageInfo | null;
  artifacts: Artifact[];
  last_cli?: Dict | null;
  applied?: string[];
}

export interface ProjectListItem {
  id: string;
  created_at: string;
  updated_at: string;
  prompt: string;
  revision: number;
  summary: StudioSummary;
  has_package: boolean;
}

export interface CreateProjectBody {
  prompt: string;
  use_ai?: boolean;
  strategy?: string;
  chamfer?: boolean;
  layers?: number;
  signal_width_mm?: number;
  power_width_mm?: number;
  min_clearance_mm?: number;
  pin_map?: Record<string, string>;
  placement_optimize?: boolean;
  via_cost?: number;
  post_optimize?: boolean;
}

export interface RerouteBody {
  strategy?: string;
  chamfer?: boolean;
  layers?: number;
  signal_width_mm?: number;
  power_width_mm?: number;
  min_clearance_mm?: number;
  via_cost?: number;
  post_optimize?: boolean;
}

export interface ParseResult {
  spec: StudioSpec;
  parse_ms: number;
  parse_source: string;
}

export interface LibraryStats {
  total: number;
  in_stock: number;
  base_library: number;
  extended_library: number;
  official_footprints: number;
  synthesized_footprints: number;
  categories: { category: string; count: number }[];
  seed_count: number;
  last_sync: { ts: string; kind: string; query: string; added: number; updated: number } | null;
  db_path: string;
  db_bytes: number;
  attribution: string;
  license_notice: string;
}

export interface LibraryPartSummary {
  code: string;
  mpn: string;
  brand: string;
  category: string;
  package: string;
  description: string;
  stock: number;
  jlc_class: string;
  price: number | null;
  footprint_source: string;
  footprint_name: string;
  pad_count: number;
  body_type: string;
  has_symbol: boolean;
  has_footprint_svg: boolean;
  has_3d: boolean;
  source: string;
  source_label: string;
  synced_at: string;
  pins: number;
}

export interface LibraryListResult {
  items: LibraryPartSummary[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
  attribution: string;
}

export interface LibraryPartDetail extends Dict {
  code: string;
  mpn: string;
  brand: string;
  category: string;
  package: string;
  description: string;
  stock: number;
  jlc_class: string;
  price: number | null;
  lcsc_url: string;
  datasheet: string;
  attributes: { name: string; value: string }[];
  footprint: { name?: string; pads?: Dict[]; body?: Dict; [k: string]: any };
  footprint_source: string;
  footprint_name: string;
  symbol: { svg: string; pins: { number: string; name: string }[]; edited?: boolean; original_pins?: { number: string; name: string }[] };
  footprint_svg?: string;
  model_3d?: { uuid?: string | null; name?: string };
  license?: string;
  attribution: string;
  source?: string;
  source_label?: string;
  synced_at?: string;
}

export interface LibraryQuery {
  q?: string;
  category?: string;
  jlc_class?: string;
  footprint_source?: string;
  in_stock?: boolean;
  page?: number;
  page_size?: number;
  sort?: string;
}

export interface SyncResult {
  ok: boolean;
  keyword: string;
  error?: string;
  remote_total?: number;
  scanned?: number;
  candidates?: number;
  added?: number;
  updated?: number;
  failed?: number;
  skipped?: number;
  elapsed_ms?: number;
  items?: { code: string; mpn?: string; package?: string; stock?: number; price?: number | null; footprint_source?: string; pads?: number; status: string; error?: string }[];
  total_in_db?: number;
  attribution?: string;
}

export interface SyncLogItem {
  id: number;
  ts: string;
  kind: string;
  query: string;
  fetched: number;
  added: number;
  updated: number;
  status: string;
  message: string;
}

export interface SyncPreset {
  id: string;
  label: string;
  keywords: string[];
  keyword_count: number;
}

export interface SyncPresetsResult {
  presets: SyncPreset[];
  default_ids: string[];
  total_keywords: number;
  attribution: string;
  rate_limit_note: string;
}

export interface SyncJobItem {
  code: string;
  mpn?: string;
  package?: string;
  status: string;
  error?: string;
  keyword?: string;
}

export interface SyncJob {
  id: string;
  kind: string;
  status: "queued" | "running" | "done" | "cancelled" | "error" | string;
  params: Dict;
  keywords: string[];
  total_steps: number;
  done_steps: number;
  progress: number;
  added: number;
  updated: number;
  failed: number;
  skipped: number;
  total_in_db: number;
  current: string;
  items: SyncJobItem[];
  message: string;
  cancel_requested: boolean;
  started_at: string | null;
  finished_at: string | null;
  created_at?: string;
}

export interface SyncBatchBody {
  preset_ids?: string[];
  keywords?: string[];
  all_presets?: boolean;
  pages?: number;
  page_size?: number;
  max_parts?: number;
  library_type?: "base" | "expand" | null;
  fetch_detail?: boolean;
  force_refresh?: boolean;
  delay_s?: number;
  detail_delay_s?: number;
}

export interface CatalogStatus {
  remote_total: number;
  local_total: number;
  official_footprints: number;
  coverage: number;
  api_window: number;
  cursor: { keyword_index?: number; page?: number };
  last_enumeration: Record<string, number | string>;
  note: string;
  attribution: string;
}

export interface EnumerateBody {
  scope: "catalog" | "presets" | "custom";
  preset_ids?: string[];
  keywords?: string[];
  pages: number;
  page_size: number;
  fetch_detail: boolean;
  detail_budget: number;
  delay_s: number;
  detail_delay_s: number;
  force_refresh: boolean;
  reset_cursor: boolean;
}

export interface PinPad {
  num: string;
  name: string;
  net: string | null;
  label?: string;
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  shape?: string;
  layer?: string;
  drill?: number;
  plated?: boolean;
}

export interface PinComponentBody {
  type?: string;
  cx?: number;
  cy?: number;
  w?: number;
  d?: number;
  h?: number;
  color?: string;
}

export interface PinComponent {
  ref: string;
  role: string;
  display_role: string;
  value: string;
  mpn: string;
  package: string;
  part_code?: string | null;
  footprint_name?: string;
  footprint_source?: string;
  footprint_modified?: boolean;
  x?: number;
  y?: number;
  rotation?: number;
  body?: PinComponentBody;
  courtyard_local?: { x0: number; y0: number; x1: number; y1: number } | null;
  original_available?: boolean;
  pin_count: number;
  connected_count: number;
  pads: PinPad[];
}

export interface ProjectPins {
  project_id: string;
  revision: number;
  components: PinComponent[];
  nets: { name: string; class: string; width: number | null; color: string; pad_count: number }[];
  attribution: string;
}

export type PinEditOp =
  | "set"
  | "swap"
  | "disconnect"
  | "connect"
  | "update_pad"
  | "add_pad"
  | "remove_pad"
  | "reset_footprint"
  | "move_comp"
  | "label_pin"
  | "rename_net";

export interface PinEdit {
  op: PinEditOp;
  ref: string;
  pad?: string;
  net?: string | null;
  new_net?: string | null;
  a?: string;
  b?: string;
  new_num?: string;
  label?: string;
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  shape?: string;
  layer?: string;
  drill?: number;
  plated?: boolean;
  rotation?: number;
}

export interface CustomPad {
  num: string;
  label?: string;
  x: number;
  y: number;
  w: number;
  h: number;
  shape: string;
  layer: string;
  drill?: number;
  plated?: boolean;
}

export interface CustomFootprint {
  name: string;
  pads: CustomPad[];
  bbox?: { x0: number; y0: number; x1: number; y1: number; w?: number; h?: number };
  body?: PinComponentBody;
  model_3d?: Dict;
  source?: string;
  description?: string;
}

export interface CustomFootprintSummary {
  name: string;
  pad_count: number;
  width_mm: number;
  height_mm: number;
  updated_at?: string;
  description?: string;
  footprint: CustomFootprint;
}

export interface FootprintTemplateDef {
  kind: string;
  title: string;
  params: Dict;
  notes?: string;
}

export interface FootprintIndexResult {
  custom: CustomFootprintSummary[];
  templates: { parametric: FootprintTemplateDef[]; builtin: string[] };
  shapes: string[];
  layers: string[];
}

export interface FootprintResult extends StudioProject {
  footprint_result?: Dict | null;
  pin_map_result?: Dict | null;
}

export interface PinEditResult {
  applied: string[];
  warnings: string[];
  changed: boolean;
  nets: number;
  geometry_changed?: boolean;
}

export interface PinEditResponse extends StudioProject {
  pin_edit_result: PinEditResult;
}

export interface CliStatus {
  binary: string;
  binary_origin: string;
  detected: boolean;
  candidates: { name: string; path: string; found: boolean }[];
  credentials: { app_id_set: boolean; app_key_set: boolean; source: string };
  authenticated: boolean;
  mode: "cli_ready" | "cli_no_credentials" | "command_only" | string;
  note: string;
  config_path: string;
  templates: Record<string, string[]>;
  actions: { id: string; label: string }[];
  attribution: string;
}

export interface CliConfigView {
  executable: string;
  app_id: string;
  app_key_set: boolean;
  timeout_s: number;
  templates: Record<string, string[]>;
  config_path: string;
  status: CliStatus;
}

export interface CliCommand {
  id: string;
  label: string;
  argv: string[];
  command: string;
  requires_credentials: boolean;
  optional: boolean;
}

export interface ProjectCommands {
  project_id: string;
  commands: CliCommand[];
  cli_status: CliStatus;
  package_dir: string;
  has_package: boolean;
  import_steps: string[];
}

export interface PackageInfo {
  project_id: string;
  dir: string;
  files: { name: string; size: number; path: string }[];
  commands: CliCommand[];
  scripts: { windows: string; unix: string };
  import_steps: string[];
  cli_status: CliStatus;
  attribution: string;
  parts: Dict[];
  created_at?: string;
}

export interface CliRunResult {
  executed: boolean;
  ok: boolean;
  action: string;
  reason?: string;
  binary?: string;
  cwd?: string;
  commands?: CliCommand[];
  cli_status?: CliStatus;
  results?: { action: string; argv: string[]; command: string; exit_code: number; ok: boolean; stdout: string; stderr: string }[];
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export const studioApi = {
  health: () => jfetch<StudioHealth>(`${STUDIO_API}/health`),
  parse: (prompt: string, useAi = false) => post<ParseResult>(`${STUDIO_API}/parse`, { prompt, use_ai: useAi }),
  createProject: (body: CreateProjectBody) => post<StudioProject>(`${STUDIO_API}/projects`, body),
  listProjects: () => jfetch<{ items: ProjectListItem[]; total: number }>(`${STUDIO_API}/projects`),
  getProject: (id: string) => jfetch<StudioProject>(`${STUDIO_API}/projects/${id}`),
  deleteProject: (id: string) => jfetch<{ ok: boolean }>(`${STUDIO_API}/projects/${id}`, { method: "DELETE" }),
  reroute: (id: string, body: RerouteBody) => post<StudioProject>(`${STUDIO_API}/projects/${id}/reroute`, body),
  runDrc: (id: string) => post<{ drc: Dict; summary: StudioSummary }>(`${STUDIO_API}/projects/${id}/drc`),

  // PCB video (rendered locally from the project scene)
  renderVideo: (id: string, body: { style: string; seconds: number; fps: number }) =>
    post<VideoResult>(`${STUDIO_API}/projects/${id}/video`, body),
  listVideos: (id: string) => jfetch<{ items: VideoItem[]; styles: string[] }>(`${STUDIO_API}/projects/${id}/videos`),
  videoDownloadUrl: (id: string, style: string) => `${STUDIO_API}/projects/${id}/download/video-${style}`,

  // library
  libraryStats: () => jfetch<LibraryStats>(`${STUDIO_API}/library/stats`),
  libraryParts: (query: LibraryQuery) => {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([k, v]) => {
      if (v === undefined || v === null || v === "" || v === false) return;
      params.set(k, String(v));
    });
    return jfetch<LibraryListResult>(`${STUDIO_API}/library/parts?${params.toString()}`);
  },
  libraryPart: (code: string) => jfetch<LibraryPartDetail>(`${STUDIO_API}/library/parts/${encodeURIComponent(code)}`),
  librarySync: (body: { keyword: string; page_size?: number; max_parts?: number; library_type?: string | null; fetch_detail?: boolean }) =>
    post<SyncResult>(`${STUDIO_API}/library/sync`, body),
  librarySyncLog: () => jfetch<{ items: SyncLogItem[]; attribution: string }>(`${STUDIO_API}/library/sync-log`),
  libraryExportUrl: (fmt: "json" | "csv") => `${STUDIO_API}/library/export?fmt=${fmt}`,
  libraryPresets: () => jfetch<SyncPresetsResult>(`${STUDIO_API}/library/presets`),
  librarySyncBatch: (body: SyncBatchBody) => post<{ ok: boolean; job: SyncJob; keyword_count: number; unknown_presets: string[] }>(`${STUDIO_API}/library/sync-batch`, body),
  catalogStatus: () => jfetch<CatalogStatus>(`${STUDIO_API}/library/catalog-status`),
  enumerateCatalog: (body: EnumerateBody) =>
    post<{ ok: boolean; job: SyncJob; keyword_count: number; scope: string }>(`${STUDIO_API}/library/enumerate`, body),
  libraryJobs: (limit = 6) => jfetch<{ items: SyncJob[]; attribution: string }>(`${STUDIO_API}/library/jobs?limit=${limit}`),
  libraryJob: (id: string) => jfetch<SyncJob>(`${STUDIO_API}/library/jobs/${encodeURIComponent(id)}`),
  cancelLibraryJob: (id: string) => post<{ ok: boolean; job: SyncJob }>(`${STUDIO_API}/library/jobs/${encodeURIComponent(id)}/cancel`),
  updateLibraryPins: (code: string, body: { pins?: { number: string; name: string }[]; reset?: boolean }) =>
    jfetch<LibraryPartDetail>(`${STUDIO_API}/library/parts/${encodeURIComponent(code)}/pins`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  // project pin editing (net reassignment / pin swap, then re-route)
  projectPins: (id: string) => jfetch<ProjectPins>(`${STUDIO_API}/projects/${id}/pins`),
  editPins: (id: string, body: { edits: PinEdit[]; reroute?: boolean; strategy?: string | null; chamfer?: boolean | null }) =>
    post<PinEditResponse>(`${STUDIO_API}/projects/${id}/pins`, body),

  // custom footprints & batch pin-map import
  listFootprints: () => jfetch<FootprintIndexResult>(`${STUDIO_API}/footprints`),
  getFootprint: (name: string) => jfetch<{ name: string; footprint: CustomFootprint; kicad: string }>(`${STUDIO_API}/footprints/${encodeURIComponent(name)}`),
  saveFootprint: (name: string, footprint: CustomFootprint, description?: string, overwrite = true) =>
    post<{ ok: boolean; name: string; pad_count: number; footprint: CustomFootprint }>(`${STUDIO_API}/footprints`, { name, footprint, overwrite, description }),
  updateFootprint: (name: string, footprint: CustomFootprint, description?: string) =>
    jfetch<{ ok: boolean; name: string; pad_count: number; footprint: CustomFootprint }>(`${STUDIO_API}/footprints/${encodeURIComponent(name)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, footprint, overwrite: true, description }),
    }),
  deleteFootprint: (name: string) =>
    jfetch<{ ok: boolean; deleted: string }>(`${STUDIO_API}/footprints/${encodeURIComponent(name)}`, { method: "DELETE" }),
  footprintFromTemplate: (kind: string, params: Dict, name?: string, save = false, overwrite = true) =>
    post<{ ok: boolean; saved: boolean; footprint: CustomFootprint; kicad: string }>(`${STUDIO_API}/footprints/template`, { kind, name: name || null, params, save, overwrite }),
  exportFootprint: (body: { format: "kicad" | "json"; name?: string | null; footprint?: CustomFootprint }) =>
    post<{ format: string; filename: string; content: string }>(`${STUDIO_API}/footprints/export`, body),
  importFootprint: (body: { format: "kicad" | "json"; text?: string; name?: string | null; footprint?: CustomFootprint; save?: boolean; overwrite?: boolean }) =>
    post<{ ok: boolean; saved: boolean; name: string; pad_count: number; footprint: CustomFootprint }>(`${STUDIO_API}/footprints/import`, body),
  applyFootprint: (id: string, body: { ref: string; name?: string | null; footprint?: CustomFootprint; reroute?: boolean; strategy?: string | null; chamfer?: boolean | null }) =>
    post<FootprintResult>(`${STUDIO_API}/projects/${id}/footprint`, body),
  importPinMap: (id: string, body: { items: string | Dict[]; mode?: "move" | "strict"; reroute?: boolean; strategy?: string | null; chamfer?: boolean | null }) =>
    post<FootprintResult>(`${STUDIO_API}/projects/${id}/pin-map`, body),

  // CLI bridge
  cliStatus: () => jfetch<CliStatus>(`${STUDIO_API}/cli/status`),
  cliGetConfig: () => jfetch<CliConfigView>(`${STUDIO_API}/cli/config`),
  cliSetConfig: (body: { executable?: string; app_id?: string; app_key?: string; timeout_s?: number; templates?: Record<string, string[]> }) =>
    post<CliConfigView>(`${STUDIO_API}/cli/config`, body),
  projectCommands: (id: string) => jfetch<ProjectCommands>(`${STUDIO_API}/projects/${id}/commands`),
  makePackage: (id: string) => post<PackageInfo>(`${STUDIO_API}/projects/${id}/package`),
  runCli: (id: string, action: string) => post<CliRunResult>(`${STUDIO_API}/projects/${id}/cli/${action}`),
  packageFileUrl: (id: string, name: string) => `${STUDIO_API}/projects/${id}/package/file/${encodeURIComponent(name)}`,
};

// ---------------------------------------------------------------------------
// Small display helpers shared by studio components
// ---------------------------------------------------------------------------

export function fmtBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

export function fmtPrice(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  if (n >= 100) return `¥${n.toFixed(1)}`;
  if (n >= 1) return `¥${n.toFixed(2)}`;
  return `¥${n.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`;
}

export function fmtStock(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n >= 100000) return `${(n / 10000).toFixed(1)} 万`;
  return n.toLocaleString("zh-CN");
}

export function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  // Backend timestamps are naive local ISO strings (2025-01-01T12:00:00).
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (m) return `${m[2]}-${m[3]} ${m[4]}:${m[5]}`;
  return iso.slice(0, 16).replace("T", " ");
}

export function fmtMs(ms: number | null | undefined): string {
  const n = Number(ms ?? 0);
  if (n >= 1000) return `${(n / 1000).toFixed(2)} s`;
  return `${Math.round(n)} ms`;
}

export const STRATEGY_LABELS: Record<string, string> = {
  fast: "快速（加权 A*）",
  balanced: "均衡（多起点重启）",
  quality: "质量优先（阻挡感知重布 + 退火）",
  dense: "高密过孔（3 态转向 A*）",
  lowvia: "过孔最少（层偏好）",
  length: "线长最短（退火排序）",
  extreme: "极致（转向 A* + 协商重布 + 退火）",
  power: "电源优先（电源先行 + 转向 A*）",
  manhattan: "曼哈顿（横/纵层偏好 + 转向 A*）",
  lowbend: "最少拐角（高转向罚分）",
  negotiated: "协商拥塞（历史惩罚 + 转向 A*）",
  evolution: "遗传进化（交叉/变异/精英）",
  tabu: "禁忌搜索（禁忌表/特赦）",
  aco: "蚁群算法（信息素排序 + 转向 A*）",
  rl: "强化学习（Q-Learning + 转向 A*）",
  ils: "迭代局部搜索（ILS + 转向 A*）",
  swarm: "粒子群（PSO 权重 + 转向 A*）",
  beam: "束搜索（Beam + 转向 A*）",
  hybrid: "混合优化（协商拥塞 + 进化）",
};

export const CLI_MODE_LABELS: Record<string, { label: string; tone: "ok" | "warn" | "idle" }> = {
  cli_ready: { label: "CLI 就绪 · 可执行", tone: "ok" },
  cli_no_credentials: { label: "已检测到 CLI · 缺凭据", tone: "warn" },
  command_only: { label: "仅命令模式", tone: "idle" },
};

export const DRC_RULE_LABELS: Record<string, string> = {
  unrouted_connection: "未布通连接",
  min_track_width: "走线宽度不足",
  via_annular_ring: "过孔环宽不足",
  via_diameter: "过孔外径不足",
  via_drill: "过孔孔径不足",
  edge_clearance: "板边间距不足",
  clearance_trace_trace: "走线-走线间距不足",
  clearance_via_trace: "过孔-走线间距不足",
  clearance_via_pad: "过孔-焊盘间距不足",
  clearance_trace_pad: "走线-焊盘间距不足",
  clearance_pad_pad: "焊盘-焊盘间距不足",
  clearance_via_via: "过孔-过孔间距不足",
  pad_overlap: "焊盘重叠",
};
