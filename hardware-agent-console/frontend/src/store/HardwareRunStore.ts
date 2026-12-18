import { create } from "zustand";

import { queryClient, runSnapshotKey, workflowPresetKey } from "@/api/QueryClient";
import {
  fetchAgentConfig,
  resumeHardwareRun,
  saveAgentConfig as saveAgentConfigRequest,
  sendHardwareMessage,
  startHardwareRun,
  testAgentConnection,
} from "@/api/hardware";
import type {
  ActiveAtomic,
  AgentConfigPublic,
  AgentConfigUpdate,
  AgentInfo,
  AgentSource,
  AgentTestResult,
  Blocker,
  BomMatchRow,
  GateInfo,
  NextAction,
  ResumeDecision,
  RunEvent,
  RunFileRef,
  RunProgress,
  RunStatus,
  ScenarioId,
  StageReport,
  WorkflowPreset,
} from "@/api/types";
import { SCENARIO_MAP, DEFAULT_SCENARIO } from "@/routes/workflows/editor/scenarios";
import {
  canResume,
  deriveHardwareGuards,
  type BomDecisions,
  type GerberResolutions,
  type GerberResolution,
} from "@/routes/workflows/editor/hardware/stateMachine";

export type StreamState = "idle" | "connecting" | "connected" | "reconnecting" | "error";

export type ChatTone = "default" | "warning" | "danger" | "success";

export interface ChatMessage {
  id: string;
  role: "assistant" | "user";
  body: string;
  time: string;
  tone?: ChatTone;
  meta?: string[];
  highlights?: string[];
  risks?: string[];
  source?: AgentSource;
}

interface StartRunOptions {
  prompt?: string;
  files?: RunFileRef[];
}

export interface SendUserRequestOptions {
  prompt: string;
  files?: RunFileRef[];
}

export interface HardwareRunState {
  scenario: ScenarioId;
  runId: string | null;
  revision: number;
  status: RunStatus | null;
  stage: string | null;
  workflowName: string | null;
  gate: GateInfo | null;
  blocker: Blocker | null;
  nextAction: NextAction | null;
  activeAtomic: ActiveAtomic | null;
  progress: RunProgress | null;
  stageLabel: string | null;
  agent: AgentInfo | null;
  stageReports: StageReport[];
  suggestions: string[];
  vncUrl: string | null;
  streamState: StreamState;
  isStarting: boolean;
  isStepping: boolean;
  isResuming: boolean;
  error: string | null;
  messages: ChatMessage[];
  lastPrompt: string | null;
  gerberResolutions: GerberResolutions;
  bomDecisions: BomDecisions;
  approvalDialogOpen: boolean;
  manualMpnRowIndex: number | null;
  externalHandoffOpen: boolean;
  generationDialogOpen: boolean;
  agentConfigOpen: boolean;
  agentConfig: AgentConfigPublic | null;
  agentConfigSaving: boolean;
  agentTestRunning: boolean;
  agentTestResult: AgentTestResult | null;

  loadAgentConfig: () => Promise<void>;
  selectScenario: (scenario: ScenarioId) => void;
  resetRun: () => void;
  startRun: (options?: StartRunOptions) => Promise<void>;
  sendUserRequest: (options: SendUserRequestOptions) => Promise<void>;
  applyRunEvent: (event: RunEvent) => void;
  setStreamState: (state: StreamState) => void;
  clearError: () => void;

  setGerberResolution: (fieldKey: string, resolution: GerberResolution) => void;
  acceptAlternative: (row: BomMatchRow) => void;
  skipBomRow: (row: BomMatchRow) => void;
  openManualMpn: (rowIndex: number) => void;
  closeManualMpn: () => void;
  confirmManualMpn: (rowIndex: number, mpn: string) => void;

  setApprovalDialogOpen: (open: boolean) => void;
  /** Only called from the explicit confirmation button inside the approval gate dialog. */
  confirmApproval: () => Promise<boolean>;
  /** Only available while blocked; the click on "请求人工接管" is the confirmation. */
  requestManualTakeover: () => Promise<boolean>;
  setExternalHandoffOpen: (open: boolean) => void;
  setGenerationDialogOpen: (open: boolean) => void;

  setAgentConfigOpen: (open: boolean) => void;
  saveAgentConfig: (update: AgentConfigUpdate) => Promise<boolean>;
  testAgentConfig: () => Promise<void>;
}

function errorText(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return typeof error === "string" ? error : "发生未知错误";
}

function clockNow(): string {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date());
}

function makeMessage(
  role: ChatMessage["role"],
  body: string,
  extra: Partial<Omit<ChatMessage, "role" | "body">> = {},
): ChatMessage {
  return {
    id: `msg_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    role,
    body,
    time: clockNow(),
    tone: "default",
    ...extra,
  };
}

function sourceTag(source: AgentSource, provider?: string, model?: string | null): string {
  if (source === "live_ai") {
    const detail = [provider, model].filter(Boolean).join(" / ");
    return detail ? `live_ai · ${detail}` : "live_ai";
  }
  return "local_engine · 本地引擎";
}

/** Build the assistant chat message for the newest AI Agent turn (never duplicated). */
export function buildTurnMessages(event: RunEvent, existing: ChatMessage[]): ChatMessage[] {
  const turn = event.agent?.last_turn;
  if (!turn) {
    if (event.agent && event.agent.turns === 0) {
      const id = `greeting:${event.run_id}`;
      if (existing.some((message) => message.id === id)) {
        return [];
      }
      const awaiting = event.progress?.awaiting_step;
      return [
        makeMessage(
          "assistant",
          `已创建「${event.workflow_name}」运行，共 ${event.progress?.total ?? 0} 个前置步骤。Agent 不会自动推进：请发送一条请求来执行第 1 步${awaiting ? `「${awaiting}」` : ""}。`,
          { id, tone: "default", meta: ["await_user_request", "0/" + String(event.progress?.total ?? 0)] },
        ),
      ];
    }
    return [];
  }
  const id = `turn:${turn.turn_id}`;
  if (existing.some((message) => message.id === id)) {
    return [];
  }
  const meta: string[] = [];
  if (turn.step_order != null) {
    meta.push(`第 ${turn.step_order}/${event.progress?.total ?? turn.step_order} 步`);
  }
  if (turn.step_title) {
    meta.push(turn.step_title);
  }
  meta.push(sourceTag(turn.source, turn.provider, turn.model));
  if (turn.latency_ms > 0) {
    meta.push(`${turn.latency_ms} ms`);
  }
  if (turn.error) {
    meta.push("已回退本地引擎");
  }
  const tone: ChatTone = turn.risks.length > 0 || turn.error ? "warning" : "default";
  return [
    makeMessage("assistant", turn.reply, {
      id,
      tone,
      meta,
      highlights: turn.highlights,
      risks: turn.risks,
      source: turn.source,
    }),
  ];
}

/**
 * Status messages for gate / blocked / done transitions. Step results come
 * from the AI Agent turn above; this only narrates human-gate state changes.
 */
export function buildAssistantMessages(
  event: RunEvent,
  previousStatus: RunStatus | null,
): ChatMessage[] {
  const messages: ChatMessage[] = [];
  const push = (body: string, tone: ChatTone = "default", meta?: string[]) => {
    messages.push(
      makeMessage("assistant", body, {
        id: `${event.run_id}:${event.revision}:${messages.length}`,
        tone,
        meta,
      }),
    );
  };

  if (event.status === "handoff" && event.gate !== null) {
    if (previousStatus !== "handoff" || event.revision === 2) {
      push(
        `已到达审批门「${event.gate.title}」。流程停在费用确认页，只有你人工确认后才会恢复执行；本控制台不会自动推进。`,
        "warning",
        ["approval_gate", event.gate.id],
      );
    }
    return messages;
  }

  if (previousStatus === "blocked" && event.status === "handoff") {
    push("人工接管已生效。流程回到费用确认审批门，等待你确认。", "warning", ["takeover"]);
    return messages;
  }

  if (event.status === "blocked" && previousStatus !== "blocked") {
    const body =
      event.stage === "operator_aborted"
        ? "流程已按你的决定中止，未向嘉立创提交订单。如需继续，请请求人工接管。"
        : (event.blocker?.reason ?? "流程已阻塞，等待人工接管。");
    push(body, "danger", [event.blocker?.code ?? "blocked"]);
    return messages;
  }

  if (event.status === "done" && previousStatus !== null && previousStatus !== "done") {
    push(
      "审批已通过。费用确认页已解锁，请逐行完成 Gerber 与 BOM 人工确认后，打开嘉立创页面人工提交。",
      "success",
      ["approved"],
    );
  }
  return messages;
}

export function currentRunSnapshot(runId: string | null): RunEvent | null {
  if (!runId) {
    return null;
  }
  return queryClient.getQueryData<RunEvent>(runSnapshotKey(runId)) ?? null;
}

function clearedRunState() {
  return {
    runId: null,
    revision: 0,
    status: null,
    stage: null,
    workflowName: null,
    gate: null,
    blocker: null,
    nextAction: null,
    activeAtomic: null,
    progress: null,
    stageLabel: null,
    agent: null,
    stageReports: [],
    suggestions: [],
    vncUrl: null,
    streamState: "idle" as StreamState,
    isStarting: false,
    isStepping: false,
    isResuming: false,
    error: null,
    messages: [] as ChatMessage[],
    lastPrompt: null as string | null,
    gerberResolutions: {} as GerberResolutions,
    bomDecisions: {} as BomDecisions,
    approvalDialogOpen: false,
    manualMpnRowIndex: null as number | null,
    externalHandoffOpen: false,
    generationDialogOpen: false,
  };
}

export const useHardwareRunStore = create<HardwareRunState>((set, get) => ({
  scenario: DEFAULT_SCENARIO,
  ...clearedRunState(),
  agentConfigOpen: false,
  agentConfig: null,
  agentConfigSaving: false,
  agentTestRunning: false,
  agentTestResult: null,

  loadAgentConfig: async () => {
    try {
      const config = await fetchAgentConfig();
      set({ agentConfig: config });
    } catch (error) {
      set({ error: `读取 AI Agent 配置失败：${errorText(error)}` });
    }
  },

  selectScenario: (scenario) => {
    const state = get();
    if (state.scenario === scenario) {
      return;
    }
    if (state.runId) {
      queryClient.removeQueries({ queryKey: ["hardware", "run"] });
    }
    set({ scenario, ...clearedRunState() });
  },

  resetRun: () => {
    const state = get();
    if (state.runId) {
      queryClient.removeQueries({ queryKey: ["hardware", "run"] });
    }
    set({ ...clearedRunState(), error: null });
  },

  startRun: async (options = {}) => {
    const state = get();
    if (state.isStarting || state.isStepping) {
      return;
    }
    const scenario = state.scenario;
    const meta = SCENARIO_MAP[scenario];
    const preset = queryClient.getQueryData<WorkflowPreset>(workflowPresetKey(scenario));
    const prompt = options.prompt?.trim() ?? "";
    const files =
      options.files && options.files.length > 0
        ? options.files
        : meta.defaultFiles.map((name) => ({ name, kind: "preset" }));

    queryClient.removeQueries({ queryKey: ["hardware", "run"] });
    set({
      ...clearedRunState(),
      streamState: "connecting",
      isStarting: true,
      lastPrompt: prompt || null,
      messages: prompt ? [makeMessage("user", prompt)] : [],
    });

    try {
      const event = await startHardwareRun({
        scenario,
        variables: preset?.variables ?? {},
        files,
        prompt: prompt || undefined,
      });
      get().applyRunEvent(event);
    } catch (error) {
      set({
        isStarting: false,
        streamState: "error",
        error: errorText(error),
      });
    }
  },

  /**
   * One user request = one step. Creates the run on the first request and
   * advances exactly one step on every later request; never auto-advances.
   */
  sendUserRequest: async (options) => {
    const state = get();
    if (state.isStarting || state.isStepping || state.isResuming) {
      return;
    }
    const prompt = options.prompt.trim();
    if (!prompt) {
      return;
    }
    const files = options.files ?? [];

    if (!state.runId) {
      await get().startRun({ prompt, files });
      return;
    }

    if (state.status === "blocked") {
      set({ error: "流程处于 blocked 状态，请先请求人工接管。" });
      return;
    }
    if (state.status === "done") {
      set({ error: "流程已完成，请点击「新建运行」开始新的请求。" });
      return;
    }
    if (state.gate !== null) {
      set({ error: "流程已到达审批门，请先完成审批确认后再继续。" });
      return;
    }

    set({
      isStepping: true,
      error: null,
      lastPrompt: prompt,
      messages: [...state.messages, makeMessage("user", prompt)],
    });
    try {
      const event = await sendHardwareMessage({
        runId: state.runId,
        message: prompt,
        files,
      });
      get().applyRunEvent(event);
    } catch (error) {
      set({ isStepping: false, error: errorText(error) });
    }
  },

  applyRunEvent: (event) => {
    const state = get();
    const isSameRun = state.runId === event.run_id;

    // Stale events from a previous run are always ignored.
    if (!isSameRun && state.runId !== null) {
      return;
    }

    queryClient.setQueryData(runSnapshotKey(event.run_id), event);

    if (isSameRun && event.revision <= state.revision) {
      return;
    }

    const previousStatus = isSameRun ? state.status : null;
    const turnMessages = buildTurnMessages(event, state.messages);
    const statusMessages = buildAssistantMessages(event, previousStatus);

    set({
      runId: event.run_id,
      revision: event.revision,
      scenario: event.scenario,
      status: event.status,
      stage: event.stage,
      workflowName: event.workflow_name,
      gate: event.gate,
      blocker: event.blocker,
      nextAction: event.next_action,
      activeAtomic: event.active_atomic,
      progress: event.progress ?? null,
      stageLabel: event.stage_label ?? null,
      agent: event.agent ?? null,
      stageReports: event.stage_reports ?? [],
      suggestions: event.suggestions ?? [],
      vncUrl: event.vnc_url,
      error: null,
      isStarting: false,
      isStepping: false,
      isResuming: false,
      messages: [...state.messages, ...turnMessages, ...statusMessages],
      approvalDialogOpen: event.gate !== null ? state.approvalDialogOpen && isSameRun : false,
      manualMpnRowIndex: event.status === "blocked" ? null : state.manualMpnRowIndex,
      externalHandoffOpen: event.status === "blocked" ? false : state.externalHandoffOpen,
    });
  },

  setStreamState: (streamState) => set({ streamState }),
  clearError: () => set({ error: null }),

  setGerberResolution: (fieldKey, resolution) => {
    set((state) => ({
      gerberResolutions: { ...state.gerberResolutions, [fieldKey]: resolution },
      error: null,
    }));
  },

  acceptAlternative: (row) => {
    if (row.match_status !== "partial" || !row.matched_mpn) {
      return;
    }
    set((state) => ({
      bomDecisions: {
        ...state.bomDecisions,
        [row.row_index]: { method: "accepted", mpn: row.matched_mpn, confirmed: true },
      },
    }));
  },

  skipBomRow: (row) => {
    set((state) => ({
      bomDecisions: {
        ...state.bomDecisions,
        [row.row_index]: { method: "skipped", mpn: null, confirmed: true },
      },
    }));
  },

  openManualMpn: (rowIndex) => set({ manualMpnRowIndex: rowIndex }),
  closeManualMpn: () => set({ manualMpnRowIndex: null }),

  confirmManualMpn: (rowIndex, rawMpn) => {
    const mpn = rawMpn.trim();
    if (!mpn) {
      return;
    }
    set((state) => ({
      bomDecisions: {
        ...state.bomDecisions,
        [rowIndex]: { method: "manual", mpn, confirmed: true },
      },
      manualMpnRowIndex: null,
    }));
  },

  setApprovalDialogOpen: (open) => {
    const snapshot = currentRunSnapshot(get().runId);
    if (open && (snapshot?.status !== "handoff" || !snapshot.gate)) {
      return;
    }
    if (open && snapshot?.progress && snapshot.progress.completed < snapshot.progress.total) {
      set({ error: "Agent 尚未到达审批门，请等待流程推进完成。" });
      return;
    }
    set({ approvalDialogOpen: open });
  },

  confirmApproval: async () => {
    const state = get();
    const snapshot = currentRunSnapshot(state.runId);
    if (!snapshot || !snapshot.gate) {
      set({ error: "当前没有待确认的审批门。" });
      return false;
    }
    if (snapshot.progress && snapshot.progress.completed < snapshot.progress.total) {
      set({ error: "审批门尚未到达：请等待 Agent 完成前置步骤。" });
      return false;
    }
    const guards = deriveHardwareGuards(snapshot, state.gerberResolutions, state.bomDecisions);
    const decision: Extract<ResumeDecision, "approve" | "abort"> = guards.approvalDecision;
    const intent = {
      decision,
      gateId: snapshot.gate.id,
      explicitConfirmation: true,
    };
    if (!canResume(snapshot, intent)) {
      set({ error: "状态机拒绝恢复：仅 handoff 状态可在人工确认后调用 resume。" });
      return false;
    }

    set({ isResuming: true, error: null });
    try {
      const updated = await resumeHardwareRun(snapshot.run_id, snapshot.gate.id, decision);
      get().applyRunEvent(updated);
      set({ approvalDialogOpen: false, isResuming: false });
      return true;
    } catch (error) {
      set({ isResuming: false, error: errorText(error) });
      return false;
    }
  },

  requestManualTakeover: async () => {
    const state = get();
    const snapshot = currentRunSnapshot(state.runId);
    if (!snapshot || !snapshot.gate) {
      set({ error: "当前没有可接管的人工门。" });
      return false;
    }
    const intent = {
      decision: "takeover" as const,
      gateId: snapshot.gate.id,
      explicitConfirmation: true,
    };
    if (!canResume(snapshot, intent)) {
      set({ error: "状态机拒绝接管：仅 blocked 状态可请求人工接管。" });
      return false;
    }

    set({ isResuming: true, error: null });
    try {
      const updated = await resumeHardwareRun(snapshot.run_id, snapshot.gate.id, "takeover");
      get().applyRunEvent(updated);
      return true;
    } catch (error) {
      set({ isResuming: false, error: errorText(error) });
      return false;
    }
  },

  setExternalHandoffOpen: (open) => set({ externalHandoffOpen: open }),
  setGenerationDialogOpen: (open) => set({ generationDialogOpen: open }),

  setAgentConfigOpen: (open) => set({ agentConfigOpen: open }),

  saveAgentConfig: async (update) => {
    set({ agentConfigSaving: true, agentTestResult: null });
    try {
      const config = await saveAgentConfigRequest(update);
      set({ agentConfig: config, agentConfigSaving: false });
      return true;
    } catch (error) {
      set({ agentConfigSaving: false, error: errorText(error) });
      return false;
    }
  },

  testAgentConfig: async () => {
    set({ agentTestRunning: true, agentTestResult: null });
    try {
      const result = await testAgentConnection();
      set({ agentTestResult: result, agentTestRunning: false });
    } catch (error) {
      set({
        agentTestRunning: false,
        agentTestResult: { ok: false, detail: errorText(error) },
      });
    }
  },
}));

export function resetHardwareRunStoreForTests(): void {
  queryClient.clear();
  useHardwareRunStore.setState({
    scenario: DEFAULT_SCENARIO,
    ...clearedRunState(),
    agentConfigOpen: false,
    agentConfig: null,
    agentConfigSaving: false,
    agentTestRunning: false,
    agentTestResult: null,
  });
}
