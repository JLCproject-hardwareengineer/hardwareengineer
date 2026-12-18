import { queryClient, runSnapshotKey } from "@/api/QueryClient";
import type {
  BomDecisions,
  GerberResolutions,
} from "@/routes/workflows/editor/hardware/stateMachine";
import type {
  BomMatchRow,
  GerberField,
  HardwareArtifacts,
  OrderSnapshot,
  RunEvent,
  RunStatus,
  ScenarioId,
} from "@/api/types";
import { useHardwareRunStore } from "@/store/HardwareRunStore";

export const GATE_FEE = {
  id: "gate_fee_confirm",
  title: "费用确认审批门",
  description: "工作流已停在费用确认页，等待人工确认。",
};

export const GATE_MANUAL = {
  id: "gate_manual_takeover",
  title: "人工接管门",
  description: "运行处于阻塞状态，需要人工接管。",
};

export const TEST_FIELDS: GerberField[] = [
  { key: "layers", label: "层数", expected: "4 层", parsed: "2 层", mismatch: true },
  { key: "dimensions", label: "尺寸", expected: "80 × 50 mm", parsed: "80.0 × 50.0 mm", mismatch: false },
  { key: "thickness", label: "板厚", expected: "1.6 mm", parsed: "1.6 mm", mismatch: false },
  { key: "copper", label: "铜厚", expected: "1 oz", parsed: "1 oz", mismatch: false },
  { key: "solder_mask", label: "阻焊颜色", expected: "绿色", parsed: "绿色", mismatch: false },
  { key: "quantity", label: "数量", expected: "10 pcs", parsed: "5 pcs", mismatch: true },
];

export const TEST_BOM_ROWS: BomMatchRow[] = [
  {
    row_index: 1,
    user_mpn: "STM32F103C8T6",
    matched_mpn: "STM32F103C8T6",
    match_status: "exact",
    unit_price: 8.64,
    quantity: 5,
    package: "LQFP-48",
    note: "原型号、封装与极性完全一致",
  },
  {
    row_index: 2,
    user_mpn: "AMS1117-3.3",
    matched_mpn: "AMS1117-3.3",
    match_status: "exact",
    unit_price: 0.42,
    quantity: 10,
    package: "SOT-223",
    note: "原型号完全匹配",
  },
  {
    row_index: 3,
    user_mpn: "ESP32-S3-WROOM-1-N8",
    matched_mpn: "ESP32-S3-WROOM-1-N8R2",
    match_status: "partial",
    unit_price: 21.5,
    quantity: 5,
    package: "SMD Module",
    note: "N8 → N8R2：增加 2MB PSRAM，需确认固件兼容",
  },
  {
    row_index: 4,
    user_mpn: "TS-1187A-B-A-B",
    matched_mpn: null,
    match_status: "none",
    unit_price: null,
    quantity: 10,
    package: "SMD 5.1×5.1",
    note: "嘉立创匹配结果为空，需人工指定型号或跳过",
  },
];

export const TEST_ORDER: OrderSnapshot = {
  order_no: "SMT-20261217-0842",
  snapshot_at: "2026-12-17T12:53:00Z",
  read_only: true,
  selection_mode: "manual_confirmed",
  params: {
    工艺: "SMT 单面贴片",
    层数: "4 层",
    板厚: "1.6 mm",
    铜厚: "1 oz",
    阻焊颜色: "绿色",
    数量: "5 片",
  },
  cart: [
    { name: "SMT 贴片加工费", spec: "单面 · 5 片", qty: 5, unit_price: 8, subtotal: 40 },
    { name: "PCB 打样", spec: "4 层 · 80×50 mm", qty: 5, unit_price: 12, subtotal: 60 },
    { name: "物料套件", spec: "4 项 · 按匹配单价", qty: 5, unit_price: 30.56, subtotal: 152.8 },
    { name: "无铅钢网", spec: "80×50 mm", qty: 1, unit_price: 25, subtotal: 25 },
  ],
  subtotal: 277.8,
  engineering_fee: 17.4,
  total: 295.2,
  currency: "CNY",
  target_url: "https://www.jlc.com/",
};

export function makeArtifacts(): HardwareArtifacts {
  return {
    gerber_check: {
      file_name: "gerber_smt_v1.zip",
      parsed_at: "2026-12-17T12:53:00Z",
      fields: TEST_FIELDS.map((field) => ({ ...field })),
    },
    bom_matches: TEST_BOM_ROWS.map((row) => ({ ...row })),
    order_snapshot: { ...TEST_ORDER, params: { ...TEST_ORDER.params }, cart: TEST_ORDER.cart.map((item) => ({ ...item })) },
    generation: {
      kind: "smt",
      title: "SMT 贴片生成工作台",
      subtitle: "Gerber + BOM + 坐标 → 匹配表 → 贴片程序 → 费用快照",
      generated_at: "2026-12-17T12:53:00Z",
      completed_steps: 8,
      total_steps: 8,
      sections: [
        {
          key: "smt_match",
          title: "BOM 物料匹配表",
          summary: "4 行物料：2 行完全匹配，1 行部分匹配，1 行无匹配。",
          items: [{ label: "匹配策略", value: "不允许自动替换" }],
          table: {
            title: "BOM 匹配明细",
            columns: ["#", "BOM 型号", "匹配型号", "状态"],
            rows: [
              ["01", "STM32F103C8T6", "STM32F103C8T6", "完全匹配"],
              ["03", "ESP32-S3-WROOM-1-N8", "ESP32-S3-WROOM-1-N8R2", "部分匹配"],
            ],
          },
        },
      ],
    },
    outputs: [
      {
        name: "bom_match_table.csv",
        kind: "bom",
        description: "BOM 物料匹配表（逐行状态与单价）",
        step_order: 4,
        media_type: "text/csv; charset=utf-8",
        size_bytes: 512,
      },
    ],
  };
}

export function makeRunEvent(
  status: RunStatus = "handoff",
  scenario: ScenarioId = "smt_assembly",
): RunEvent {
  const artifacts = makeArtifacts();
  const total = scenario === "pcb_prototype" ? 9 : scenario === "smt_assembly" || scenario === "print_modeling" ? 8 : 3;
  const base = {
    run_id: scenario === "smt_assembly" ? "run_test_smt" : `run_test_${scenario}`,
    revision: 1,
    scenario,
    workflow_id: "wf_smt_assembly_v1",
    workflow_name: "SMT 贴片下单",
    artifacts,
    active_atomic: {
      label: "等待你的请求：下一步「继续」",
      fields: ["mpn", "package", "unit_price"],
      target_url: "https://www.jlc.com/smt/order",
      source: "skyvern-browser-use",
    },
    progress: {
      completed: total,
      total,
      step_title: null,
      awaiting_step: null,
    },
    suggestions: [] as string[],
    stage_reports: [] as RunEvent["stage_reports"],
    agent: {
      configured: false,
      mode: "local" as const,
      provider: "local-engine",
      base_url: "",
      model: "local-hardware-generator",
      turns: 0,
      last_turn: null,
      history: [],
    },
    vnc_url: null,
    created_at: "2026-12-17T12:53:00Z",
  };

  if (status === "done") {
    return {
      ...base,
      stage: "fee_confirmation",
      status,
      gate: null,
      blocker: null,
      next_action: {
        type: "external_handoff",
        label: "打开嘉立创页面人工确认",
        url: "https://www.jlc.com/",
      },
    };
  }

  if (status === "blocked") {
    return {
      ...base,
      stage: "operator_aborted",
      status,
      gate: GATE_MANUAL,
      blocker: {
        code: "OPERATOR_ABORTED",
        title: "操作员选择中止流程",
        reason: "你在 Gerber 参数差异处理中选择了中止流程，系统未向嘉立创提交订单。",
      },
      next_action: {
        type: "manual_takeover",
        label: "请求人工接管",
        gate_id: "gate_manual_takeover",
      },
    };
  }

  return {
    ...base,
    stage: "approval_gate",
    status: "handoff",
    gate: GATE_FEE,
    blocker: null,
    next_action: {
      type: "approval",
      label: "审阅费用确认审批门",
      gate_id: "gate_fee_confirm",
    },
  };
}

export function seedRun(
  event: RunEvent,
  options: { gerber?: GerberResolutions; bom?: BomDecisions } = {},
): void {
  queryClient.clear();
  queryClient.setQueryData(runSnapshotKey(event.run_id), event);
  useHardwareRunStore.setState({
    scenario: event.scenario,
    runId: event.run_id,
    revision: event.revision,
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
    streamState: "connected",
    isStarting: false,
    isStepping: false,
    isResuming: false,
    error: null,
    messages: [],
    lastPrompt: null,
    gerberResolutions: options.gerber ?? {},
    bomDecisions: options.bom ?? {},
    approvalDialogOpen: false,
    manualMpnRowIndex: null,
    externalHandoffOpen: false,
    generationDialogOpen: false,
  });
}
