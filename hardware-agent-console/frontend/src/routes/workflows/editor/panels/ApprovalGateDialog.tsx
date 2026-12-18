import {
  CheckCircledIcon,
  CrossCircledIcon,
  ExclamationTriangleIcon,
  LockClosedIcon,
  ReloadIcon,
} from "@radix-ui/react-icons";

import { Button } from "@/components/ui/button";
import { cn, formatCurrency } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { useHardwareGuards } from "../hardware/hooks";

function ChecklistRow({
  state,
  title,
  detail,
}: {
  state: "ok" | "warn" | "danger";
  title: string;
  detail: string;
}) {
  return (
    <li className="flex items-start gap-2.5">
      <span
        className={cn(
          "mt-[1px] flex h-4 w-4 shrink-0 items-center justify-center rounded-full",
          state === "ok" && "text-accent",
          state === "warn" && "text-[#D97706]",
          state === "danger" && "text-[#C8432F]",
        )}
      >
        {state === "ok" ? (
          <CheckCircledIcon className="h-3.5 w-3.5" />
        ) : state === "warn" ? (
          <ExclamationTriangleIcon className="h-3.5 w-3.5" />
        ) : (
          <CrossCircledIcon className="h-3.5 w-3.5" />
        )}
      </span>
      <div className="min-w-0">
        <div className="text-[11px] font-semibold leading-[1.45] text-ink">{title}</div>
        <div className="mt-[1px] text-[10px] leading-[1.55] text-muted">{detail}</div>
      </div>
    </li>
  );
}

function Metric({ label, value, tone = "default" }: { label: string; value: string; tone?: "default" | "warn" | "ok" }) {
  return (
    <div className="rounded-xl border border-line/85 bg-white px-3 py-2">
      <div className="eyebrow text-[7.5px] text-muted">{label}</div>
      <div
        className={cn(
          "mt-1 truncate font-mono text-[12.5px] font-semibold tabular tracking-[-0.01em]",
          tone === "warn" && "text-[#9A5608]",
          tone === "ok" && "text-accent-dark",
          tone === "default" && "text-ink",
        )}
      >
        {value}
      </div>
    </div>
  );
}

/**
 * Handoff state approval gate. This is the ONLY place that calls resume with
 * approve / abort, and only from the explicit confirmation button below.
 */
export function ApprovalGateDialog() {
  const open = useHardwareRunStore((state) => state.approvalDialogOpen);
  const isResuming = useHardwareRunStore((state) => state.isResuming);
  const error = useHardwareRunStore((state) => state.error);
  const setApprovalDialogOpen = useHardwareRunStore((state) => state.setApprovalDialogOpen);
  const confirmApproval = useHardwareRunStore((state) => state.confirmApproval);
  const { snapshot, guards } = useHardwareGuards();

  const gate = snapshot?.status === "handoff" ? snapshot.gate : null;
  const dialogOpen = open && gate !== null && guards.progressionComplete;
  const order = snapshot?.artifacts.order_snapshot;
  const decision = guards.approvalDecision;
  const hasAbort = guards.abortCount > 0;
  const gerberOk = guards.allDiffsResolved && guards.abortCount === 0;

  const gerberDetail = hasAbort
    ? `你已在 ${guards.abortCount} 项差异中选择中止流程；确认后将中止本次运行，不提交订单。`
    : guards.unresolvedDiffCount > 0
      ? `还有 ${guards.unresolvedDiffCount} 项差异未处理（${guards.unresolvedDiffLabels.join("、")}）。你仍可先通过审批门，随后在面板中逐行处理。`
      : `全部 ${guards.diffCount} 项差异已采用 Gerber 解析值，提交订单按钮已解锁。`;

  const bomDetail = guards.bomAllConfirmed
    ? `全部 ${guards.bomTotal} 行已人工确认，可继续下单。`
    : `仍有 ${guards.bomPendingCount} 行待确认（部分匹配 / 无匹配）。审批通过后请逐行接受替代料、人工指定型号或跳过。`;

  return (
    <Dialog
      open={dialogOpen}
      onOpenChange={(next) => {
        if (isResuming) {
          return;
        }
        setApprovalDialogOpen(next);
      }}
    >
      <DialogContent className="max-w-[560px] p-0" data-testid="approval-gate-dialog">
        <div className="p-5 pb-4">
          <DialogHeader>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 eyebrow text-[8px] text-[#985408]">
                <LockClosedIcon className="h-3 w-3" />
                HUMAN APPROVAL GATE · HANDOFF
              </span>
              <span className="rounded-full border border-[#E9C483] bg-[#FEF4E2] px-2 py-[2px] font-mono text-[8px] font-semibold text-[#8A4B08]">
                {gate?.id ?? "gate_fee_confirm"}
              </span>
            </div>
            <DialogTitle>{gate?.title ?? "费用确认审批门"}</DialogTitle>
            <DialogDescription>
              Skyvern 已停在费用确认页。请核对订单快照与人工检查项；只有点击下方确认按钮后，前端状态机才会调用
              resume 恢复或中止工作流。
            </DialogDescription>
          </DialogHeader>

          <div className="mt-4 grid grid-cols-2 gap-2">
            <Metric label="ORDER NO. · 订单号" value={order?.order_no ?? "—"} />
            <Metric label="ESTIMATED TOTAL · 预估合计" value={formatCurrency(order?.total)} />
            <Metric
              label="GERBER · 差异处理"
              value={
                hasAbort
                  ? "选择中止流程"
                  : guards.unresolvedDiffCount > 0
                    ? `${guards.resolvedDiffCount}/${guards.diffCount} 项已处理`
                    : `${guards.diffCount}/${guards.diffCount} 项已确认`
              }
              tone={hasAbort || guards.unresolvedDiffCount > 0 ? "warn" : "ok"}
            />
            <Metric
              label="BOM · 物料确认"
              value={`${guards.bomConfirmedCount}/${guards.bomTotal} 行已确认`}
              tone={guards.bomAllConfirmed ? "ok" : "warn"}
            />
          </div>

          <div className="mt-4 rounded-xl border border-line/85 bg-white p-3.5">
            <div className="eyebrow text-[7.5px] text-muted">SNAPSHOT CHECKLIST · 人工检查项</div>
            <ul className="mt-2.5 space-y-2.5">
              <ChecklistRow
                state={hasAbort ? "danger" : gerberOk ? "ok" : "warn"}
                title={`Gerber 制造参数：${guards.resolvedDiffCount}/${guards.diffCount} 项已处理`}
                detail={gerberDetail}
              />
              <ChecklistRow
                state={guards.bomAllConfirmed ? "ok" : "warn"}
                title={`BOM 物料匹配：${guards.bomConfirmedCount}/${guards.bomTotal} 行已确认`}
                detail={bomDetail}
              />
              <ChecklistRow
                state="ok"
                title="人工提交边界"
                detail="审批只恢复工作流，最终核对与提交必须在嘉立创页面由人工完成；本控制台不会自动下单，也不会执行任何资金动作。"
              />
            </ul>
          </div>

          {hasAbort && (
            <div
              role="alert"
              className="mt-3 flex items-start gap-2 rounded-xl border border-[#E7BDB4] bg-[#FFF4F1] px-3 py-2 text-[10.5px] leading-relaxed text-[#8E3A2C]"
            >
              <ExclamationTriangleIcon className="mt-[2px] h-3.5 w-3.5 shrink-0" />
              <span>
                你已在 Gerber 差异行选择「中止流程」。此时确认将调用{" "}
                <code className="rounded bg-[#FBE2DC] px-1 font-mono text-[9.5px]">decision=abort</code>
                ，流程进入 blocked 状态且不会提交订单。
              </span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="mt-3 rounded-xl border border-[#E7BDB4] bg-[#FFF4F1] px-3 py-2 text-[10.5px] leading-relaxed text-[#8E3A2C]"
            >
              {error}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-[#F6F3EC] px-5 py-3">
          <span className="font-mono text-[8px] leading-[1.5] text-muted">
            POST /api/hardware/resume
            <br />
            gate_id={gate?.id ?? "—"} · decision={decision}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={isResuming}
              onClick={() => setApprovalDialogOpen(false)}
            >
              返回核对
            </Button>
            <Button
              data-testid="approval-confirm"
              variant={hasAbort ? "danger" : "primary"}
              size="sm"
              className={cn(!hasAbort && "bg-accent hover:bg-accent-dark active:bg-accent-dark")}
              disabled={isResuming || !snapshot?.gate || !guards.progressionComplete}
              onClick={() => void confirmApproval()}
            >
              {isResuming ? (
                <>
                  <ReloadIcon className="h-3 w-3 animate-spin" />
                  提交决定中…
                </>
              ) : hasAbort ? (
                "确认中止并结束流程"
              ) : (
                "确认并继续工作流"
              )}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
