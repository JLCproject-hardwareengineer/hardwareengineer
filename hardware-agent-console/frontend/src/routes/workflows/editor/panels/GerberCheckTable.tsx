import { CheckIcon, LayersIcon, LockClosedIcon } from "@radix-ui/react-icons";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { useHardwareGuards } from "../hardware/hooks";

function ResolutionButton({
  selected,
  tone,
  onClick,
  ariaLabel,
  children,
}: {
  selected: boolean;
  tone: "parsed" | "abort";
  onClick: () => void;
  ariaLabel: string;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={ariaLabel}
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-md border px-2 text-[10px] font-medium leading-none transition-colors duration-150",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35",
        tone === "parsed"
          ? selected
            ? "border-accent bg-accent text-white shadow-sm"
            : "border-[#C7B99E] bg-white text-ink-soft hover:border-accent hover:text-accent-dark"
          : selected
            ? "border-[#C8432F] bg-[#C8432F] text-white shadow-sm"
            : "border-[#E2BFB7] bg-white text-[#9B3B2B] hover:border-[#C8432F] hover:bg-[#FDF0EC]",
      )}
    >
      {selected && <CheckIcon className="h-2.5 w-2.5" />}
      {children}
    </button>
  );
}

/**
 * Left hardware panel: expected vs Gerber-parsed manufacturing parameters.
 * Any mismatch disables "提交订单" until every mismatch row is explicitly
 * resolved; choosing "中止流程" keeps the button disabled.
 */
export function GerberCheckTable() {
  const { snapshot, guards } = useHardwareGuards();
  const scenario = useHardwareRunStore((state) => state.scenario);
  const gerberResolutions = useHardwareRunStore((state) => state.gerberResolutions);
  const setGerberResolution = useHardwareRunStore((state) => state.setGerberResolution);
  const setExternalHandoffOpen = useHardwareRunStore((state) => state.setExternalHandoffOpen);
  const isStarting = useHardwareRunStore((state) => state.isStarting);

  const isModelCheck = scenario === "print_modeling";
  const panelTitle = isModelCheck ? "3D 模型参数核对" : "Gerber 参数核对";
  const panelEyebrow = isModelCheck ? "MODEL CHECK" : "GERBER CHECK";
  const parsedColumn = isModelCheck ? "模型解析值" : "GERBER 解析";

  const fields = snapshot?.artifacts.gerber_check.fields ?? [];
  const submitEnabled = guards.hasSnapshot && guards.gerberSubmitEnabled && !isStarting;

  let disabledReason: string | undefined;
  if (!snapshot) {
    disabledReason = isModelCheck ? "尚未生成模型解析结果：请发送请求推进步骤" : "尚未生成 Gerber 解析结果：请发送请求推进步骤";
  } else if (!guards.progressionComplete) {
    disabledReason =
      snapshot.next_action.type === "await_user_request"
        ? `等待你的请求继续执行下一步（${guards.stepsCompleted}/${guards.stepsTotal}）`
        : "前置步骤尚未全部完成，到达审批门后可提交订单";
  } else if (guards.unresolvedDiffCount > 0) {
    disabledReason = `尚有 ${guards.unresolvedDiffCount} 项差异未处理：${guards.unresolvedDiffLabels.join("、")}`;
  } else if (guards.abortCount > 0) {
    disabledReason = "已在差异行选择中止流程，无法提交订单";
  } else if (guards.status === "blocked") {
    disabledReason = "流程处于阻塞状态，请先请求人工接管";
  }

  return (
    <section className="panel" aria-label={isModelCheck ? "3D 模型参数核对" : "Gerber 参数核对"}>
      <div className="panel-header">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-ink text-signal">
            <LayersIcon className="h-3.5 w-3.5" />
          </div>
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[-0.01em]">
            {panelTitle}
          </span>
          <span className="eyebrow hidden whitespace-nowrap text-[8px] text-muted 2xl:inline">
            {panelEyebrow}
          </span>
        </div>

        {snapshot ? (
          guards.diffCount > 0 ? (
            <span
              data-testid="gerber-diff-badge"
              className="inline-flex h-[21px] shrink-0 items-center gap-1.5 rounded-full border border-[#E9C483] bg-[#FEF4E2] px-2 font-mono text-[9px] font-semibold text-[#8E4F0A]"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-[#D97706]" />
              {guards.diffCount} 项差异
            </span>
          ) : (
            <span
              data-testid="gerber-diff-badge"
              className="inline-flex h-[21px] shrink-0 items-center gap-1.5 rounded-full border border-[#B9DACB] bg-[#E8F4EE] px-2 font-mono text-[9px] font-semibold text-[#0A5A43]"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-accent" />
              参数一致
            </span>
          )
        ) : (
          <span className="h-[21px] w-[72px] animate-pulse rounded-full bg-ink/[0.06]" />
        )}
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto" data-testid="gerber-table">
        <div className="sticky top-0 z-10 grid grid-cols-[76px_minmax(0,1fr)_minmax(0,1fr)] items-center gap-2 border-b border-line/70 bg-panel/95 px-3 py-[5px] backdrop-blur">
          <span className="eyebrow text-[7.5px] text-muted/90">参数</span>
          <span className="eyebrow text-[7.5px] text-muted/90">期望参数</span>
          <span className="eyebrow text-[7.5px] text-muted/90">{parsedColumn}</span>
        </div>

        {!snapshot &&
          Array.from({ length: 6 }).map((_, index) => (
            <div
              key={index}
              className="grid grid-cols-[76px_minmax(0,1fr)_minmax(0,1fr)] items-center gap-2 border-b border-line/50 px-3 py-[7px]"
            >
              <span className="h-2.5 w-10 animate-pulse rounded bg-ink/[0.07]" />
              <span className="h-2.5 w-16 animate-pulse rounded bg-ink/[0.07]" />
              <span className="h-2.5 w-16 animate-pulse rounded bg-ink/[0.07]" />
            </div>
          ))}

        {fields.map((field) => {
          const resolution = gerberResolutions[field.key];
          if (!field.mismatch) {
            return (
              <div
                key={field.key}
                data-testid={`gerber-row-${field.key}`}
                data-mismatch="false"
                className="grid grid-cols-[76px_minmax(0,1fr)_minmax(0,1fr)] items-center gap-2 border-b border-line/55 px-3 py-[4px]"
              >
                <span className="text-[11px] leading-[15px] text-muted">{field.label}</span>
                <span className="truncate text-[11px] leading-[15px] text-ink-soft">{field.expected}</span>
                <span className="inline-flex min-w-0 items-center gap-1 text-[11px] font-medium leading-[15px] text-ink">
                  <CheckIcon className="h-2.5 w-2.5 shrink-0 text-accent" />
                  <span className="truncate">{field.parsed}</span>
                </span>
              </div>
            );
          }

          return (
            <div key={field.key} data-testid={`gerber-row-${field.key}`} data-mismatch="true">
              <div
                className={cn(
                  "grid grid-cols-[76px_minmax(0,1fr)_minmax(0,1fr)] items-center gap-2 border-b border-[#F1E3C8] px-3 py-[4px]",
                  resolution === "abort" ? "bg-[#FFF4F1]" : "bg-[#FFF9ED]",
                )}
              >
                <span className="flex items-center gap-1 text-[11px] font-semibold leading-[15px] text-ink">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 shrink-0 rounded-full",
                      resolution === "abort" ? "bg-[#C8432F]" : "bg-[#D97706]",
                    )}
                  />
                  {field.label}
                </span>
                <span className="truncate text-[11px] leading-[15px] text-ink-soft">{field.expected}</span>
                <span
                  className={cn(
                    "truncate text-[11px] font-semibold leading-[15px]",
                    resolution === "abort"
                      ? "text-[#A53322] line-through decoration-[#C8432F]/50"
                      : "text-[#B45309]",
                  )}
                >
                  {field.parsed}
                </span>
              </div>

              <div
                data-testid={`gerber-action-${field.key}`}
                className={cn(
                  "flex items-center justify-between gap-2 border-b border-line/65 px-3 py-[3px]",
                  resolution === "abort" ? "bg-[#FFF8F6]" : "bg-[#FFFCF6]",
                )}
              >
                <span
                  className={cn(
                    "truncate text-[9.5px] leading-[1.3]",
                    resolution === "abort" ? "text-[#A53322]" : "text-[#8A6A3C]",
                  )}
                >
                  {resolution === "parsed"
                    ? "已采用 Gerber 解析值"
                    : resolution === "abort"
                      ? snapshot?.status === "blocked"
                        ? "流程已中止，人工接管后可改选"
                        : "已标记中止，确认审批时将终止"
                      : "存在差异，请人工选择"}
                </span>
                <div className="flex shrink-0 items-center gap-1.5">
                  <ResolutionButton
                    tone="parsed"
                    selected={resolution === "parsed"}
                    onClick={() => setGerberResolution(field.key, "parsed")}
                    ariaLabel={`对${field.label}使用解析值`}
                  >
                    使用解析值
                  </ResolutionButton>
                  <ResolutionButton
                    tone="abort"
                    selected={resolution === "abort"}
                    onClick={() => setGerberResolution(field.key, "abort")}
                    ariaLabel={`对${field.label}中止流程`}
                  >
                    中止流程
                  </ResolutionButton>
                </div>
              </div>
            </div>
          );
        })}

        {!snapshot && (
          <div className="px-3 py-2 text-[10px] text-muted">
            {isModelCheck ? "等待 3D 模型解析结果并核对打印参数…" : "等待 Gerber 解析结果并核对制造参数…"}
          </div>
        )}
        {snapshot && fields.length === 0 && (
          <div className="px-3 py-3 text-[10px] leading-[1.5] text-muted">
            {isModelCheck
              ? "模型参数解析结果尚未生成：请在左侧发送请求推进下一步。"
              : "Gerber 参数解析结果尚未生成：请在左侧发送请求推进下一步。"}
          </div>
        )}
      </div>

      <div className="flex h-[44px] shrink-0 items-center justify-between gap-2 border-t border-line/80 bg-panel px-3">
        <div className="min-w-0">
          {snapshot ? (
            guards.diffCount === 0 ? (
              <div className="text-[10px] font-medium text-accent-dark">未发现制造参数差异</div>
            ) : (
              <>
                <div
                  data-testid="gerber-progress"
                  className="flex items-center gap-2 text-[10px] font-medium text-ink-soft"
                >
                  <span>
                    差异处理{" "}
                    <span className="font-mono tabular text-ink">
                      {guards.resolvedDiffCount}/{guards.diffCount}
                    </span>
                  </span>
                  <span className="h-1 w-[42px] overflow-hidden rounded-full bg-ink/[0.08]">
                    <span
                      className={cn(
                        "block h-full rounded-full transition-all duration-300",
                        guards.abortCount > 0 ? "bg-[#C8432F]" : "bg-accent",
                      )}
                      style={{
                        width: `${guards.diffCount === 0 ? 0 : (guards.resolvedDiffCount / guards.diffCount) * 100}%`,
                      }}
                    />
                  </span>
                </div>
                <div
                  className={cn(
                    "mt-[2px] truncate text-[9px] leading-[1.2]",
                    guards.abortCount > 0 ? "text-[#A53322]" : "text-muted",
                  )}
                >
                  {guards.abortCount > 0
                    ? "已选择中止流程，提交订单保持禁用"
                    : guards.unresolvedDiffCount > 0
                      ? `待处理：${guards.unresolvedDiffLabels.join("、")}`
                      : "差异已全部人工确认，可提交订单"}
                </div>
              </>
            )
          ) : (
            <span className="text-[10px] text-muted">等待解析快照…</span>
          )}
        </div>

        <Button
          data-testid="gerber-submit"
          size="sm"
          disabled={!submitEnabled}
          title={!submitEnabled ? disabledReason : "打开人工确认入口"}
          onClick={() => setExternalHandoffOpen(true)}
        >
          {!submitEnabled && <LockClosedIcon className="h-3 w-3" />}
          提交订单
        </Button>
      </div>
    </section>
  );
}
