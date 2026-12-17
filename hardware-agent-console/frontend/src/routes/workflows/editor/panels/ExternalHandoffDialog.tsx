import {
  ArrowRightIcon,
  CheckCircledIcon,
  ExclamationTriangleIcon,
  ExternalLinkIcon,
} from "@radix-ui/react-icons";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatCurrency } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { useHardwareGuards } from "../hardware/hooks";

/**
 * Final human handoff dialog. It never calls resume or any order endpoint:
 * when the approval gate is still pending it routes the operator back to the
 * gate; once done it only exposes an external link to JLC.
 */
export function ExternalHandoffDialog() {
  const open = useHardwareRunStore((state) => state.externalHandoffOpen);
  const setExternalHandoffOpen = useHardwareRunStore((state) => state.setExternalHandoffOpen);
  const setApprovalDialogOpen = useHardwareRunStore((state) => state.setApprovalDialogOpen);
  const { snapshot, guards } = useHardwareGuards();
  const order = snapshot?.artifacts.order_snapshot;
  const approved = guards.externalHandoffReady;

  return (
    <Dialog open={open} onOpenChange={setExternalHandoffOpen}>
      <DialogContent className="max-w-[500px] p-5">
        <DialogHeader>
          <span className="eyebrow text-[8px] text-muted">EXTERNAL HANDOFF · MANUAL ONLY</span>
          <DialogTitle>提交前人工确认</DialogTitle>
          <DialogDescription>
            订单核对项已满足。本控制台不会在这里提交订单或执行任何资金动作，只会引导你前往嘉立创官方页面人工确认。
          </DialogDescription>
        </DialogHeader>

        <div className="mt-4 rounded-xl border border-line/85 bg-white px-3.5 py-3">
          <div className="flex items-center justify-between gap-2">
            <span className="eyebrow text-[7.5px] text-muted">ORDER</span>
            <span className="font-mono text-[11px] font-semibold text-ink">{order?.order_no ?? "—"}</span>
          </div>
          <div className="mt-2 flex items-center justify-between gap-2 border-t border-dashed border-line pt-2">
            <span className="text-[10.5px] text-muted">预估合计（以嘉立创页面为准）</span>
            <span className="font-mono text-[14px] font-bold tabular text-ink">
              {formatCurrency(order?.total)}
            </span>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2 text-[10px]">
          <div className="rounded-lg border border-line/75 bg-white/70 px-2.5 py-2">
            <span className="text-muted">Gerber 差异</span>
            <div className="mt-0.5 font-medium text-ink">
              {guards.resolvedDiffCount}/{guards.diffCount} 已处理 · 中止 {guards.abortCount}
            </div>
          </div>
          <div className="rounded-lg border border-line/75 bg-white/70 px-2.5 py-2">
            <span className="text-muted">BOM 物料</span>
            <div className="mt-0.5 font-medium text-ink">
              {guards.bomConfirmedCount}/{guards.bomTotal} 行已确认
            </div>
          </div>
        </div>

        {approved ? (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-[#BFDDD0] bg-[#F1F8F4] px-3 py-2.5 text-[10.5px] leading-relaxed text-[#254C40]">
            <CheckCircledIcon className="mt-[2px] h-3.5 w-3.5 shrink-0 text-accent" />
            <span>
              审批门已通过。请打开嘉立创页面，人工核对订单号、制造参数与购物车后自行提交。
            </span>
          </div>
        ) : guards.status === "handoff" ? (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-[#E9C483] bg-[#FFF8EA] px-3 py-2.5 text-[10.5px] leading-relaxed text-[#6E4A1E]">
            <ExclamationTriangleIcon className="mt-[2px] h-3.5 w-3.5 shrink-0 text-[#B45309]" />
            <span>
              审批门仍处于 handoff 等待确认状态。请先审阅并确认审批门，确认前不会解锁嘉立创外链。
            </span>
          </div>
        ) : (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-[#E7BDB4] bg-[#FFF4F1] px-3 py-2.5 text-[10.5px] leading-relaxed text-[#8E3A2C]">
            <ExclamationTriangleIcon className="mt-[2px] h-3.5 w-3.5 shrink-0 text-[#C8432F]" />
            <span>流程处于 blocked 状态。请先关闭此窗口并请求人工接管。</span>
          </div>
        )}

        <DialogFooter>
          <Button variant="secondary" size="sm" onClick={() => setExternalHandoffOpen(false)}>
            返回检查
          </Button>
          {approved && order ? (
            <Button asChild size="sm" className="bg-accent hover:bg-accent-dark active:bg-accent-dark">
              <a
                data-testid="external-jlc-link"
                href={order.target_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                打开嘉立创页面人工确认
                <ExternalLinkIcon className="h-3 w-3" />
              </a>
            </Button>
          ) : guards.status === "handoff" ? (
            <Button
              size="sm"
              onClick={() => {
                setExternalHandoffOpen(false);
                setApprovalDialogOpen(true);
              }}
            >
              先完成审批门
              <ArrowRightIcon className="h-3 w-3" />
            </Button>
          ) : (
            <Button size="sm" disabled>
              等待人工接管
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
