import {
  ArrowRightIcon,
  CheckCircledIcon,
  ExclamationTriangleIcon,
  LayersIcon,
  LockClosedIcon,
  ReloadIcon,
} from "@radix-ui/react-icons";

import { Button } from "@/components/ui/button";
import type { RunStatus } from "@/api/types";
import { cn } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { FlowRenderer } from "../FlowRenderer";
import { useHardwareGuards, useWorkflowPresetQuery } from "../hardware/hooks";

const STATUS_META: Record<
  RunStatus,
  { code: string; label: string; className: string; dot: string }
> = {
  handoff: {
    code: "HANDOFF",
    label: "等待人工审批",
    className: "border-[#E9C483] bg-[#FEF4E2] text-[#8E4F0A]",
    dot: "bg-[#D97706]",
  },
  blocked: {
    code: "BLOCKED",
    label: "运行阻塞",
    className: "border-[#E7BDB4] bg-[#FCEDE9] text-[#A53322]",
    dot: "bg-[#C8432F]",
  },
  done: {
    code: "DONE",
    label: "审批通过 · 待人工提交",
    className: "border-[#B9DACB] bg-[#E8F4EE] text-[#0A5A43]",
    dot: "bg-accent",
  },
};

export function RunStatusPill({
  status,
  isStarting,
  awaiting = false,
}: {
  status: RunStatus | null;
  isStarting: boolean;
  awaiting?: boolean;
}) {
  if (!status || isStarting) {
    return (
      <span
        data-testid="run-status-pill"
        data-status="starting"
        className="inline-flex h-6 items-center gap-1.5 rounded-full border border-line bg-white/70 px-2.5 font-mono text-[9.5px] font-semibold tracking-[0.04em] text-muted"
      >
        <span className="h-1.5 w-1.5 animate-soft-pulse rounded-full bg-muted" />
        {isStarting ? "STARTING" : "IDLE"}
      </span>
    );
  }
  if (status === "handoff" && awaiting) {
    return (
      <span
        data-testid="run-status-pill"
        data-status="awaiting"
        className="inline-flex h-6 items-center gap-1.5 rounded-full border border-[#C9D8D0] bg-[#F4FAF7] px-2.5 text-[10px] font-medium text-[#0A5A43]"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-accent" />
        <span className="font-mono text-[9.5px] font-semibold tracking-[0.06em]">AWAITING</span>
        <span className="opacity-80">等待你的请求</span>
      </span>
    );
  }
  const meta = STATUS_META[status];
  return (
    <span
      data-testid="run-status-pill"
      data-status={status}
      className={cn(
        "inline-flex h-6 items-center gap-1.5 rounded-full border px-2.5 text-[10px] font-medium",
        meta.className,
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", meta.dot)} />
      <span className="font-mono text-[9.5px] font-semibold tracking-[0.06em]">{meta.code}</span>
      <span className="opacity-80">{meta.label}</span>
    </span>
  );
}

/**
 * Center column: Skyvern-style workflow canvas with a non-blocking approval
 * gate banner, an awaiting-request banner for request-driven stepping, and a
 * generation workbench entry. Resume is never called from this banner itself.
 */
export function WorkflowCanvas() {
  const scenario = useHardwareRunStore((state) => state.scenario);
  const runId = useHardwareRunStore((state) => state.runId);
  const status = useHardwareRunStore((state) => state.status);
  const gate = useHardwareRunStore((state) => state.gate);
  const blocker = useHardwareRunStore((state) => state.blocker);
  const progress = useHardwareRunStore((state) => state.progress);
  const isStarting = useHardwareRunStore((state) => state.isStarting);
  const isStepping = useHardwareRunStore((state) => state.isStepping);
  const isResuming = useHardwareRunStore((state) => state.isResuming);
  const streamState = useHardwareRunStore((state) => state.streamState);
  const setApprovalDialogOpen = useHardwareRunStore((state) => state.setApprovalDialogOpen);
  const requestManualTakeover = useHardwareRunStore((state) => state.requestManualTakeover);
  const sendUserRequest = useHardwareRunStore((state) => state.sendUserRequest);
  const resetRun = useHardwareRunStore((state) => state.resetRun);
  const setGenerationDialogOpen = useHardwareRunStore((state) => state.setGenerationDialogOpen);

  const { data: preset } = useWorkflowPresetQuery(scenario);
  const { snapshot, guards } = useHardwareGuards();
  const showGate = status === "handoff" && gate !== null;
  const awaiting =
    status === "handoff" && gate === null && snapshot?.next_action.type === "await_user_request";
  const showBlocked = status === "blocked" && blocker !== null;
  const outputs = snapshot?.artifacts.outputs ?? [];
  const generation = snapshot?.artifacts.generation ?? null;
  const busy = isStarting || isStepping || isResuming;
  const awaitingStep = progress?.awaiting_step ?? null;

  return (
    <section className="panel" aria-label="工作流画布">
      <div className="flex h-[42px] shrink-0 items-center justify-between gap-3 border-b border-line/80 px-3.5">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-ink text-signal">
            <LayersIcon className="h-3.5 w-3.5" />
          </div>
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[-0.01em]">
            工作流画布
          </span>
          <span className="eyebrow hidden whitespace-nowrap text-[8px] text-muted xl:inline">
            FLOW RENDERER
          </span>
        </div>

        <div className="flex min-w-0 items-center gap-2">
          {preset && (
            <span className="hidden min-w-0 items-center gap-1.5 text-[11px] text-ink-soft lg:flex">
              <span className="truncate font-medium">{preset.name}</span>
              <span className="shrink-0 font-mono text-[9px] text-muted">
                {preset.nodes.length} 步 · v{preset.version}
              </span>
            </span>
          )}
          {runId && (
            <Button
              data-testid="open-generation"
              variant="secondary"
              size="xs"
              title="查看 PCB / SMT / 3D 建模生成产物与可下载文件"
              onClick={() => setGenerationDialogOpen(true)}
              className="h-6 px-2 text-[9.5px]"
            >
              生成产物
              <span className="rounded bg-ink/[0.07] px-1 font-mono text-[8.5px]">
                {outputs.length}
              </span>
            </Button>
          )}
          <RunStatusPill status={status} isStarting={isStarting || isStepping} awaiting={awaiting} />
        </div>
      </div>

      {showGate && (
        <div
          data-testid="approval-gate"
          data-progressing="false"
          className="mx-3 mt-2 flex shrink-0 items-center gap-2.5 rounded-xl border border-[#E9C483] bg-[#FFF8EA] px-2.5 py-1.5 shadow-[0_1px_0_rgba(255,255,255,0.8)_inset]"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#FBE9CB] text-[#985408]">
            <LockClosedIcon className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="eyebrow whitespace-nowrap text-[7.5px] text-[#985408]">
                APPROVAL GATE · HANDOFF · {guards.stepsCompleted}/{guards.stepsTotal}
              </span>
              <span className="truncate text-[11.5px] font-semibold leading-[1.3] text-ink">
                {gate.title}
              </span>
            </div>
            <div className="mt-[2px] truncate text-[10px] leading-[1.3] text-[#77664F]">
              流程停在费用确认页，人工确认费用快照前不会继续执行。
            </div>
          </div>
          <Button
            size="sm"
            className="h-7 bg-[#B45309] px-2.5 text-[10.5px] hover:bg-[#92400E] active:bg-[#78350F]"
            disabled={isResuming}
            onClick={() => setApprovalDialogOpen(true)}
          >
            审阅审批门
            <ArrowRightIcon className="h-3 w-3" />
          </Button>
        </div>
      )}

      {awaiting && (
        <div
          data-testid="awaiting-banner"
          className="mx-3 mt-2 flex shrink-0 items-center gap-2.5 rounded-xl border border-[#C9D8D0] bg-[#F4FAF7] px-2.5 py-1.5"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#DCEFE5] text-[#0A5A43]">
            <span className="relative flex h-2.5 w-2.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-50" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-accent" />
            </span>
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="eyebrow whitespace-nowrap text-[7.5px] text-[#0A5A43]">
                AWAIT USER REQUEST · {guards.stepsCompleted}/{guards.stepsTotal}
              </span>
              <span className="truncate text-[11.5px] font-semibold leading-[1.3] text-ink">
                等待你的请求{awaitingStep ? ` · 下一步「${awaitingStep}」` : ""}
              </span>
            </div>
            <div className="mt-[2px] truncate text-[10px] leading-[1.3] text-[#3F6557]">
              在左侧输入请求（或点击建议）后才会执行下一步；Agent 不会自动推进。
            </div>
          </div>
        </div>
      )}

      {showBlocked && (
        <div
          data-testid="blocked-banner"
          className="mx-3 mt-2 flex shrink-0 items-center gap-2.5 rounded-xl border border-[#E7BDB4] bg-[#FFF5F2] px-2.5 py-1.5"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#FADDD6] text-[#B33A27]">
            <ExclamationTriangleIcon className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="eyebrow whitespace-nowrap text-[7.5px] text-[#B33A27]">
                RUN BLOCKED · {blocker.code}
              </span>
              <span className="truncate text-[11.5px] font-semibold leading-[1.3] text-ink">
                {blocker.title}
              </span>
            </div>
            <div className="mt-[2px] truncate text-[10px] leading-[1.3] text-[#7D534B]" title={blocker.reason}>
              {blocker.reason}
            </div>
          </div>
          <Button
            variant="danger"
            size="sm"
            className="h-7 px-2.5 text-[10.5px]"
            disabled={isResuming}
            onClick={() => void requestManualTakeover()}
          >
            {isResuming ? (
              <>
                <ReloadIcon className="h-3 w-3 animate-spin" />
                接管中…
              </>
            ) : (
              "请求人工接管"
            )}
          </Button>
        </div>
      )}

      {status === "done" && (
        <div
          data-testid="done-banner"
          className="mx-3 mt-2 flex shrink-0 items-center gap-2.5 rounded-xl border border-[#B9DACB] bg-[#E8F4EE] px-2.5 py-1.5"
        >
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#D3EBDF] text-[#0A5A43]">
            <CheckCircledIcon className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="eyebrow whitespace-nowrap text-[7.5px] text-[#0A5A43]">
                DONE · EXTERNAL HANDOFF
              </span>
              <span className="truncate text-[11.5px] font-semibold leading-[1.3] text-ink">
                审批已通过 · 停在嘉立创确认页
              </span>
            </div>
            <div className="mt-[2px] truncate text-[10px] leading-[1.3] text-[#3F6557]">
              人工核对订单号、制造参数与购物车后自行提交；本控制台不会自动下单。
            </div>
          </div>
          <Button
            variant="secondary"
            size="sm"
            data-testid="start-new-run"
            className="h-7 px-2.5 text-[10.5px]"
            disabled={busy}
            onClick={() => resetRun()}
          >
            <ReloadIcon className="h-3 w-3" />
            新建运行
          </Button>
        </div>
      )}

      {streamState === "reconnecting" && !isStarting && (
        <div className="mx-3 mt-2 flex shrink-0 items-center gap-2 rounded-lg border border-line bg-white/70 px-2.5 py-1 text-[10px] text-muted">
          <ReloadIcon className="h-3 w-3 animate-spin" />
          SSE 连接中断，正在自动重连并重新同步运行快照…
        </div>
      )}

      <div className="relative min-h-0 flex-1 paper-dots">
        <FlowRenderer />
        {status === null && !isStarting && !isStepping && (
          <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center">
            <div className="pointer-events-auto flex flex-col items-center gap-2 rounded-2xl border border-line bg-panel/95 px-5 py-4 text-center shadow-panel backdrop-blur">
              <div className="text-xs font-semibold text-ink">尚未开始运行 · 等待你的请求</div>
              <div className="max-w-[260px] text-[11px] leading-relaxed text-muted">
                在左侧输入你的请求并发送，Agent 才会执行第 1 步；之后每发送一条请求只推进一步，不会自动继续，到达审批门后会停下等待人工确认。
              </div>
              <Button
                data-testid="start-with-template"
                size="sm"
                disabled={busy || !preset}
                onClick={() =>
                  void sendUserRequest({
                    prompt: preset?.defaultPrompt ?? "开始执行当前模板的第一步",
                  })
                }
              >
                用模板默认请求开始第 1 步
                <ArrowRightIcon className="h-3 w-3" />
              </Button>
            </div>
          </div>
        )}
        {generation && generation.sections.length > 0 && (
          <div className="pointer-events-none absolute left-3 top-2 z-10 hidden max-w-[230px] rounded-lg border border-line/80 bg-panel/90 px-2.5 py-1.5 text-[9px] leading-[1.5] text-muted shadow-sm backdrop-blur xl:block">
            <span className="font-semibold text-ink-soft">{generation.title}</span>
            <br />
            已生成 {generation.sections.length} 个阶段 · {outputs.length} 个工程文件
          </div>
        )}
      </div>
    </section>
  );
}
