import { create } from "zustand";

import { queryClient, runSnapshotKey, workflowPresetKey } from "@/api/QueryClient";
import {
  resumeHardwareRun,
  startHardwareRun,
} from "@/api/hardware";
import type {
  ActiveAtomic,
  Blocker,
  BomMatchRow,
  GateInfo,
  NextAction,
  ResumeDecision,
  RunEvent,
  RunFileRef,
  RunStatus,
  ScenarioId,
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
}

interface StartRunOptions {
  prompt?: string;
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
  vncUrl: string | null;
  streamState: StreamState;
  isStarting: boolean;
  isResuming: boolean;
  error: string | null;
  messages: ChatMessage[];
  lastPrompt: string | null;
  gerberResolutions: GerberResolutions;
  bomDecisions: BomDecisions;
  approvalDialogOpen: boolean;
  manualMpnRowIndex: number | null;
  externalHandoffOpen: boolean;

  bootstrap: () => Promise<void>;
  selectScenario: (scenario: ScenarioId) => Promise<void>;
  startRun: (options?: StartRunOptions) => Promise<void>;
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

export function buildAssistantMessages(
  event: RunEvent,
  previousStatus: RunStatus | null,
): ChatMessage[] {
  const idPrefix = `${event.run_id}:${event.revision}`;
  const messages: ChatMessage[] = [];
  const push = (body: string, tone: ChatTone = "default", meta?: string[]) => {
    messages.push(
      makeMessage("assistant", body, {
        id: `${idPrefix}:${messages.length}`,
        tone,
        meta,
      }),
    );
  };

  if (previousStatus === null) {
    const diffCount = event.artifacts.gerber_check.fields.filter((field) => field.mismatch).length;
    const pendingBom = event.artifacts.bom_matches.filter((row) => row.match_status !== "exact").length;
    push(
      `已运行「${event.workflow_name}」。Gerber 解析发现 ${diffCount} 项参数差异，BOM 匹配有 ${pendingBom} 行需要人工处理。`,
      diffCount > 0 || pendingBom > 0 ? "warning" : "default",
      [event.workflow_name],
    );
    if (event.status === "handoff") {
      push(
        `已触发审批门「${event.gate?.title ?? "费用确认"}」。流程暂留在费用确认页，等待人工确认后才会继续。`,
        "warning",
        ["handoff"],
      );
    } else if (event.status === "blocked") {
      push(event.blocker?.reason ?? "流程已阻塞，等待人工接管。", "danger", [event.stage]);
    } else {
      push("流程已完成，等待人工跳转嘉立创页面核对。", "success");
    }
    return messages;
  }

  if (previousStatus === "blocked" && event.status === "handoff") {
    push("人工接管已生效。流程回到费用确认审批门，等待你确认。", "warning", ["takeover"]);
  } else if (event.status === "done") {
    push(
      "审批已通过。费用确认页已解锁，请逐行完成 Gerber 与 BOM 人工确认后，打开嘉立创页面人工提交。",
      "success",
      ["approved"],
    );
  } else if (event.status === "blocked") {
    const body =
      event.stage === "operator_aborted"
        ? "流程已按你的决定中止，未向嘉立创提交订单。如需继续，请请求人工接管。"
        : (event.blocker?.reason ?? "流程已阻塞，等待人工接管。");
    push(body, "danger", [event.blocker?.code ?? "blocked"]);
  } else {
    push(`运行状态已更新：${event.gate?.title ?? event.stage}。`, "default");
  }
  return messages;
}

export function currentRunSnapshot(runId: string | null): RunEvent | null {
  if (!runId) {
    return null;
  }
  return queryClient.getQueryData<RunEvent>(runSnapshotKey(runId)) ?? null;
}

export const useHardwareRunStore = create<HardwareRunState>((set, get) => ({
  scenario: DEFAULT_SCENARIO,
  runId: null,
  revision: 0,
  status: null,
  stage: null,
  workflowName: null,
  gate: null,
  blocker: null,
  nextAction: null,
  activeAtomic: null,
  vncUrl: null,
  streamState: "idle",
  isStarting: false,
  isResuming: false,
  error: null,
  messages: [],
  lastPrompt: null,
  gerberResolutions: {},
  bomDecisions: {},
  approvalDialogOpen: false,
  manualMpnRowIndex: null,
  externalHandoffOpen: false,

  bootstrap: async () => {
    const state = get();
    if (state.isStarting || state.runId) {
      return;
    }
    await state.startRun();
  },

  selectScenario: async (scenario) => {
    const state = get();
    if (state.scenario === scenario && state.runId !== null) {
      return;
    }
    set({ scenario });
    await get().startRun();
  },

  startRun: async (options = {}) => {
    const state = get();
    const scenario = state.scenario;
    const meta = SCENARIO_MAP[scenario];
    const preset = queryClient.getQueryData<WorkflowPreset>(workflowPresetKey(scenario));
    const prompt = options.prompt?.trim() || meta.defaultPrompt;
    const files =
      options.files && options.files.length > 0
        ? options.files
        : meta.defaultFiles.map((name) => ({ name, kind: "preset" }));

    queryClient.removeQueries({ queryKey: ["hardware", "run"] });
    set({
      runId: null,
      revision: 0,
      status: null,
      stage: null,
      workflowName: null,
      gate: null,
      blocker: null,
      nextAction: null,
      activeAtomic: null,
      vncUrl: null,
      streamState: "connecting",
      isStarting: true,
      isResuming: false,
      error: null,
      lastPrompt: prompt,
      gerberResolutions: {},
      bomDecisions: {},
      approvalDialogOpen: false,
      manualMpnRowIndex: null,
      externalHandoffOpen: false,
      messages: [makeMessage("user", prompt)],
    });

    try {
      const event = await startHardwareRun({
        scenario,
        variables: preset?.variables ?? {},
        files,
        prompt,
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
    const nextMessages = [...state.messages, ...buildAssistantMessages(event, previousStatus)];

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
      vncUrl: event.vnc_url,
      error: null,
      isStarting: false,
      isResuming: false,
      messages: nextMessages,
      approvalDialogOpen:
        event.status === "handoff" ? state.approvalDialogOpen && isSameRun : false,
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
    if (open && snapshot?.status !== "handoff") {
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
}));

export function resetHardwareRunStoreForTests(): void {
  queryClient.clear();
  useHardwareRunStore.setState({
    scenario: DEFAULT_SCENARIO,
    runId: null,
    revision: 0,
    status: null,
    stage: null,
    workflowName: null,
    gate: null,
    blocker: null,
    nextAction: null,
    activeAtomic: null,
    vncUrl: null,
    streamState: "idle",
    isStarting: false,
    isResuming: false,
    error: null,
    messages: [],
    lastPrompt: null,
    gerberResolutions: {},
    bomDecisions: {},
    approvalDialogOpen: false,
    manualMpnRowIndex: null,
    externalHandoffOpen: false,
  });
}
