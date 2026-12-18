import {
  ArrowRightIcon,
  CubeIcon,
  LockClosedIcon,
} from "@radix-ui/react-icons";
import { useEffect, useState, type FormEvent } from "react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { BomMatchRow, MatchStatus } from "@/api/types";
import { cn, formatCurrency } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { useHardwareGuards } from "../hardware/hooks";
import { bomResolutionFor, type BomResolution } from "../hardware/stateMachine";

const MATCH_STYLE: Record<
  MatchStatus,
  { box: string; badge: string; dot: string; label: string }
> = {
  exact: {
    box: "border-[#BFDDD0] bg-[#F4FAF7]",
    badge: "border-[#B5D8C8] bg-[#E3F4EC] text-[#0B6148]",
    dot: "bg-accent",
    label: "完全匹配",
  },
  partial: {
    box: "border-[#EBD29F] bg-[#FFFAEF]",
    badge: "border-[#E7BE75] bg-[#FEF0D5] text-[#8E4F0A]",
    dot: "bg-[#D97706]",
    label: "部分匹配",
  },
  none: {
    box: "border-[#E9BFB6] bg-[#FFF7F5]",
    badge: "border-[#E4B6AC] bg-[#FBE5E0] text-[#A53322]",
    dot: "bg-[#C8432F]",
    label: "无匹配",
  },
};

function resolutionLabel(resolution: BomResolution): string {
  switch (resolution.method) {
    case "exact":
      return "已确认 · 原型号";
    case "accepted":
      return "已确认 · 替代料";
    case "manual":
      return "已确认 · 人工指定";
    case "skipped":
      return "已确认 · 跳过";
  }
}

function resolutionNote(row: BomMatchRow, resolution: BomResolution | null): string {
  if (!resolution) {
    return row.note ?? "等待人工确认：接受替代料 / 人工指定型号 / 跳过该行";
  }
  switch (resolution.method) {
    case "exact":
      return row.note ?? "原型号完全匹配，已自动确认";
    case "accepted":
      return `已接受替代料 ${resolution.mpn}${row.note ? ` · ${row.note}` : ""}`;
    case "manual":
      return `人工指定 ${resolution.mpn} · 单价以嘉立创页面为准`;
    case "skipped":
      return "已确认跳过该行，不加入本次下单";
  }
}

function ActionButton({
  children,
  disabled,
  selected,
  title,
  onClick,
}: {
  children: string;
  disabled?: boolean;
  selected?: boolean;
  title?: string;
  onClick?: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      title={title}
      onClick={onClick}
      className={cn(
        "inline-flex h-[20px] items-center rounded-md border px-1.5 text-[9.5px] font-medium leading-none transition-colors duration-150",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35",
        "disabled:cursor-not-allowed disabled:border-line/80 disabled:bg-[#F4F1EA] disabled:text-muted/45",
        !disabled &&
          (selected
            ? "border-ink bg-ink text-white shadow-sm"
            : "border-[#D3CCBD] bg-white text-ink-soft hover:border-ink/35 hover:bg-[#F8F5EE] hover:text-ink"),
      )}
    >
      {children}
    </button>
  );
}

function ManualMpnDialog() {
  const manualMpnRowIndex = useHardwareRunStore((state) => state.manualMpnRowIndex);
  const closeManualMpn = useHardwareRunStore((state) => state.closeManualMpn);
  const confirmManualMpn = useHardwareRunStore((state) => state.confirmManualMpn);
  const { snapshot } = useHardwareGuards();
  const targetRow = snapshot?.artifacts.bom_matches.find(
    (row) => row.row_index === manualMpnRowIndex,
  );
  const [mpn, setMpn] = useState("");

  useEffect(() => {
    if (manualMpnRowIndex === null) {
      setMpn("");
      return;
    }
    const existing = snapshot?.artifacts.bom_matches.find((row) => row.row_index === manualMpnRowIndex);
    setMpn(existing?.matched_mpn ?? "");
    // Only reset when a different row opens the dialog.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [manualMpnRowIndex]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!targetRow || !mpn.trim()) {
      return;
    }
    confirmManualMpn(targetRow.row_index, mpn);
  }

  return (
    <Dialog
      open={manualMpnRowIndex !== null && Boolean(targetRow)}
      onOpenChange={(open) => {
        if (!open) {
          closeManualMpn();
        }
      }}
    >
      <DialogContent className="max-w-[430px] p-5">
        <DialogHeader>
          <span className="eyebrow text-[8px] text-[#985408]">MANUAL MPN · HUMAN INPUT</span>
          <DialogTitle>人工指定型号</DialogTitle>
          <DialogDescription>
            {targetRow
              ? `第 ${String(targetRow.row_index).padStart(2, "0")} 行 · 原型号 ${targetRow.user_mpn} · ${
                  MATCH_STYLE[targetRow.match_status].label
                }`
              : "请选择需要人工处理的 BOM 行。"}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit}>
          <label htmlFor="manual-mpn-input" className="mt-4 block text-[11px] font-medium text-ink-soft">
            指定 MPN / 立创商城编号
          </label>
          <input
            id="manual-mpn-input"
            data-testid="manual-mpn-input"
            value={mpn}
            onChange={(event) => setMpn(event.target.value)}
            autoFocus
            autoComplete="off"
            spellCheck={false}
            placeholder="例如 STM32F103C8T6 或 C8734"
            className="mt-1.5 h-10 w-full rounded-lg border border-line bg-white px-3 font-mono text-[12px] text-ink placeholder:text-muted/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
          />
          <p className="mt-2 text-[10.5px] leading-relaxed text-muted">
            该选择只写入本次运行的 BOM 人工确认结果，不会修改选型策略，也不会自动替换其他行。
          </p>
          <DialogFooter>
            <Button variant="secondary" size="sm" onClick={closeManualMpn}>
              取消
            </Button>
            <Button
              type="submit"
              size="sm"
              data-testid="manual-mpn-confirm"
              disabled={!targetRow || !mpn.trim()}
            >
              确认指定型号
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Center hardware panel: browser_use JSON array rendered as match rows.
 * Exact rows are auto-confirmed (green). Partial (yellow) and none (red) rows
 * must each be resolved via accept-alternative / manual MPN / skip before
 * "继续下单" becomes enabled.
 */
export function BomMatchTable() {
  const { snapshot, guards } = useHardwareGuards();
  const scenario = useHardwareRunStore((state) => state.scenario);
  const bomDecisions = useHardwareRunStore((state) => state.bomDecisions);
  const acceptAlternative = useHardwareRunStore((state) => state.acceptAlternative);
  const skipBomRow = useHardwareRunStore((state) => state.skipBomRow);
  const openManualMpn = useHardwareRunStore((state) => state.openManualMpn);
  const setExternalHandoffOpen = useHardwareRunStore((state) => state.setExternalHandoffOpen);
  const isStarting = useHardwareRunStore((state) => state.isStarting);
  const isResuming = useHardwareRunStore((state) => state.isResuming);

  const isModelCheck = scenario === "print_modeling";
  const panelTitle = isModelCheck ? "耗材与配件匹配" : "BOM 物料匹配";
  const panelEyebrow = isModelCheck ? "MATERIAL MATCH" : "BOM MATCH";

  const rows = snapshot?.artifacts.bom_matches ?? [];
  const exactCount = rows.filter((row) => row.match_status === "exact").length;
  const partialCount = rows.filter((row) => row.match_status === "partial").length;
  const noneCount = rows.filter((row) => row.match_status === "none").length;
  const continueEnabled =
    guards.hasSnapshot && guards.continueOrderEnabled && !isStarting && !isResuming;

  let disabledReason: string | undefined;
  if (!snapshot) {
    disabledReason = isModelCheck ? "尚未生成耗材与配件匹配结果：请发送请求推进步骤" : "尚未生成 BOM 匹配结果：请发送请求推进步骤";
  } else if (!guards.progressionComplete) {
    disabledReason =
      snapshot.next_action.type === "await_user_request"
        ? `等待你的请求继续执行下一步（${guards.stepsCompleted}/${guards.stepsTotal}）`
        : "前置步骤尚未全部完成，到达审批门后可继续下单";
  } else if (rows.length === 0) {
    disabledReason = "没有可确认的 BOM 行";
  } else if (guards.bomPendingCount > 0) {
    disabledReason = `还有 ${guards.bomPendingCount} 行 BOM 未确认`;
  } else if (guards.status === "blocked") {
    disabledReason = "流程处于阻塞状态，请先请求人工接管";
  }

  return (
    <section className="panel" aria-label={isModelCheck ? "耗材与配件匹配" : "BOM 物料匹配"}>
      <div className="panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-ink text-signal">
            <CubeIcon className="h-3.5 w-3.5" />
          </div>
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[-0.01em]">
            {panelTitle}
          </span>
          <span className="eyebrow hidden whitespace-nowrap text-[8px] text-muted 2xl:inline">
            {panelEyebrow}
          </span>
        </div>

        {snapshot ? (
          <div className="flex shrink-0 items-center gap-2">
            <span className="hidden items-center gap-1.5 text-[8.5px] font-semibold sm:flex">
              <span className="inline-flex items-center gap-1 rounded-full border border-[#B5D8C8] bg-[#E3F4EC] px-1.5 py-[2px] text-[#0B6148]">
                <span className="h-1 w-1 rounded-full bg-accent" />
                完全 {exactCount}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-[#E7BE75] bg-[#FEF0D5] px-1.5 py-[2px] text-[#8E4F0A]">
                <span className="h-1 w-1 rounded-full bg-[#D97706]" />
                部分 {partialCount}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-[#E4B6AC] bg-[#FBE5E0] px-1.5 py-[2px] text-[#A53322]">
                <span className="h-1 w-1 rounded-full bg-[#C8432F]" />
                无匹配 {noneCount}
              </span>
            </span>
            <span
              data-testid="bom-confirmed-count"
              className="font-mono text-[9.5px] font-medium text-muted"
            >
              已确认 <span className="font-semibold text-ink">{guards.bomConfirmedCount}</span>/{guards.bomTotal}
            </span>
          </div>
        ) : (
          <span className="h-[21px] w-[120px] animate-pulse rounded-full bg-ink/[0.06]" />
        )}
      </div>

      <div className="scroll-slim min-h-0 flex-1 space-y-1.5 overflow-y-auto px-2.5 py-2" data-testid="bom-table">
        {!snapshot &&
          Array.from({ length: 4 }).map((_, index) => (
            <div key={index} className="h-[51px] animate-pulse rounded-lg border border-line/60 bg-white/50" />
          ))}

        {snapshot && rows.length === 0 && (
          <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-line px-3 text-center text-[11px] text-muted">
            {guards.progressionComplete
              ? "本次 BOM 未包含需要匹配的物料行"
              : isModelCheck
                ? "耗材与配件匹配表尚未生成：请在左侧发送请求推进下一步"
                : "BOM 物料匹配表尚未生成：请在左侧发送请求推进下一步"}
          </div>
        )}

        {rows.map((row) => {
          const style = MATCH_STYLE[row.match_status];
          const resolution = bomResolutionFor(row, bomDecisions);
          const confirmed = resolution !== null;
          const matchedDisplay =
            resolution?.method === "skipped"
              ? "不采购"
              : resolution?.method === "manual"
                ? resolution.mpn
                : (row.matched_mpn ?? "未匹配");
          const acceptDisabled = row.match_status !== "partial" || !row.matched_mpn;
          const acceptTitle =
            row.match_status === "exact"
              ? "原型号完全匹配，已自动确认"
              : row.match_status === "none"
                ? "没有可接受的替代料，请人工指定或跳过"
                : "接受嘉立创匹配到的替代料";
          const note = resolutionNote(row, resolution);

          return (
            <div
              key={row.row_index}
              data-testid={`bom-row-${row.row_index}`}
              data-match-status={row.match_status}
              data-confirmed={confirmed ? "true" : "false"}
              className={cn("rounded-lg border px-2.5 py-[5px] transition-colors", style.box)}
            >
              <div className="flex items-center gap-2">
                <span className="w-[17px] shrink-0 font-mono text-[9px] tabular text-muted/85">
                  {String(row.row_index).padStart(2, "0")}
                </span>

                <div className="flex min-w-0 flex-1 items-center gap-1.5">
                  <span
                    className="min-w-0 max-w-[48%] truncate font-mono text-[11px] font-semibold leading-[15px] text-ink"
                    title={row.user_mpn}
                  >
                    {row.user_mpn}
                  </span>
                  <ArrowRightIcon className="h-2.5 w-2.5 shrink-0 text-muted/65" />
                  <span
                    className={cn(
                      "truncate font-mono text-[10.5px] font-medium leading-[15px]",
                      resolution?.method === "skipped"
                        ? "text-muted line-through"
                        : resolution?.method === "manual"
                          ? "text-accent-dark"
                          : row.match_status === "none" && !confirmed
                            ? "text-[#A53322]"
                            : "text-ink-soft",
                    )}
                    title={matchedDisplay}
                  >
                    {matchedDisplay}
                  </span>
                  {resolution && (
                    <span
                      data-testid={`bom-resolution-${row.row_index}`}
                      className={cn(
                        "shrink-0 whitespace-nowrap rounded-[5px] px-1.5 py-[1.5px] text-[8.5px] font-semibold leading-[1.3]",
                        resolution.method === "skipped"
                          ? "bg-ink/[0.07] text-ink-soft"
                          : "bg-[#DCEFE5] text-[#0A5A43] ring-1 ring-inset ring-[#BCDDCC]",
                      )}
                    >
                      {resolutionLabel(resolution)}
                    </span>
                  )}
                </div>

                <span className="w-[48px] shrink-0 text-right font-mono text-[11px] font-semibold leading-[15px] tabular text-ink">
                  {resolution?.method === "skipped" ? "—" : formatCurrency(row.unit_price)}
                </span>
                <span
                  className={cn(
                    "inline-flex h-[20px] w-[58px] shrink-0 items-center justify-center gap-1 rounded-full border text-[9px] font-semibold",
                    style.badge,
                  )}
                >
                  <span className={cn("h-1.5 w-1.5 rounded-full", style.dot)} />
                  {style.label}
                </span>
              </div>

              <div className="mt-[4px] flex items-center justify-between gap-2 pl-[25px]">
                <span
                  className={cn(
                    "min-w-0 flex-1 truncate text-[9.5px] leading-[1.4]",
                    confirmed ? "text-ink-soft/80" : "text-muted",
                  )}
                  title={note}
                >
                  {note}
                </span>
                <div className="flex shrink-0 items-center gap-1">
                  <ActionButton
                    disabled={acceptDisabled}
                    selected={resolution?.method === "accepted"}
                    title={acceptTitle}
                    onClick={() => acceptAlternative(row)}
                  >
                    接受替代料
                  </ActionButton>
                  <ActionButton
                    selected={resolution?.method === "manual"}
                    title="人工输入指定的 MPN 或立创编号"
                    onClick={() => openManualMpn(row.row_index)}
                  >
                    人工指定型号
                  </ActionButton>
                  <ActionButton
                    selected={resolution?.method === "skipped"}
                    title="跳过该行，不加入本次下单"
                    onClick={() => skipBomRow(row)}
                  >
                    跳过该行
                  </ActionButton>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex h-[44px] shrink-0 items-center justify-between gap-2 border-t border-line/80 bg-panel px-3">
        <div className="min-w-0">
          {snapshot ? (
            <>
              <div className="flex items-center gap-1.5 text-[10px] font-medium text-ink-soft">
                <span>
                  已确认{" "}
                  <span className="font-mono tabular text-ink">
                    {guards.bomConfirmedCount}/{guards.bomTotal}
                  </span>
                </span>
                <span className="text-muted/50">·</span>
                <span className={guards.bomAllConfirmed ? "text-accent-dark" : "text-[#8E4F0A]"}>
                  {guards.bomAllConfirmed
                    ? "全部 BOM 行已确认"
                    : `还有 ${guards.bomPendingCount} 行待确认`}
                </span>
              </div>
              <div className="mt-[2px] truncate text-[9px] leading-[1.2] text-muted">
                完全匹配自动确认；部分匹配与无匹配必须逐行处理
              </div>
            </>
          ) : (
            <span className="text-[10px] text-muted">
              {isModelCheck ? "等待模型耗材匹配表…" : "等待 browser_use 返回匹配表…"}
            </span>
          )}
        </div>

        <Button
          data-testid="bom-continue"
          size="sm"
          disabled={!continueEnabled}
          title={!continueEnabled ? disabledReason : "打开人工确认入口"}
          onClick={() => setExternalHandoffOpen(true)}
        >
          {!continueEnabled && <LockClosedIcon className="h-3 w-3" />}
          继续下单
          {continueEnabled && <ArrowRightIcon className="h-3 w-3" />}
        </Button>
      </div>

      <ManualMpnDialog />
    </section>
  );
}
