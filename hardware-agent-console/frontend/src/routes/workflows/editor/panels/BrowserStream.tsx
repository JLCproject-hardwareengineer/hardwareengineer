import {
  CursorArrowIcon,
  ExclamationTriangleIcon,
  GlobeIcon,
  LockClosedIcon,
  ReloadIcon,
} from "@radix-ui/react-icons";
import type RFB from "@novnc/novnc";
import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import type { RunStatus, ScenarioId } from "@/api/types";
import { cn } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { SCENARIO_MAP } from "../scenarios";

type VncState = "idle" | "connecting" | "connected" | "disconnected" | "error";

interface VncDisconnectDetail {
  clean?: boolean;
}

const DEMO_ROWS = [
  { user: "STM32F103C8T6", matched: "STM32F103C8T6", price: "¥8.64", label: "完全匹配", tone: "exact" },
  { user: "AMS1117-3.3", matched: "AMS1117-3.3", price: "¥0.42", label: "完全匹配", tone: "exact" },
  {
    user: "ESP32-S3-WROOM-1-N8",
    matched: "ESP32-S3-WROOM-1-N8R2",
    price: "¥21.50",
    label: "部分匹配",
    tone: "partial",
  },
  { user: "TS-1187A-B-A-B", matched: "—", price: "—", label: "无匹配", tone: "none" },
] as const;

const PRINT_DEMO_ROWS = [
  { user: "PETG-BLACK-1KG", matched: "PETG-BLACK-1KG", price: "¥89.00", label: "完全匹配", tone: "exact" },
  { user: "M3-HEAT-INSERT-OD4.2", matched: "M3-HEAT-INSERT-OD4.2", price: "¥0.35", label: "完全匹配", tone: "exact" },
  {
    user: "M3x8-SCREW-SS304",
    matched: "M3x10-SCREW-SS304",
    price: "¥0.22",
    label: "部分匹配",
    tone: "partial",
  },
  { user: "SILICA-GEL-DESICCANT", matched: "—", price: "—", label: "无匹配", tone: "none" },
] as const;

const DEMO_TONE: Record<string, string> = {
  exact: "bg-[#E8F6EF] text-[#0C6B4F]",
  partial: "bg-[#FEF3DD] text-[#9A5A08]",
  none: "bg-[#FCE8E4] text-[#A83A28]",
};

const DEMO_CRUMB: Record<ScenarioId, string> = {
  smt_assembly: "SMT 贴片下单 / 步骤 3 · 物料匹配",
  pcb_prototype: "PCB 生成与打样 / 步骤 2 · 工艺确认",
  bom_sourcing: "BOM 配单 / 步骤 2 · 库存匹配",
  fa_market: "FA 商城 / 步骤 2 · 交期核对",
  part_search: "器件检索 / 步骤 2 · 规格书提取",
  print_modeling: "3D 打印建模 / 步骤 3 · 切片参数确认",
};

const DEMO_NAV = ["PCB打样", "SMT贴片", "元器件", "钢网", "3D打印"];
const DEMO_ACTIVE_NAV: Record<ScenarioId, number> = {
  smt_assembly: 1,
  pcb_prototype: 0,
  bom_sourcing: 2,
  fa_market: 2,
  part_search: 2,
  print_modeling: 4,
};
const DEMO_NEXT: Record<ScenarioId, string> = {
  smt_assembly: "下一步：核对费用 ›",
  pcb_prototype: "下一步：核对费用 ›",
  bom_sourcing: "下一步：核对配单 ›",
  fa_market: "下一步：核对询价 ›",
  part_search: "下一步：生成摘要 ›",
  print_modeling: "下一步：核对切片费用 ›",
};

function DemoBrowserViewport({
  scenario,
  status,
}: {
  scenario: ScenarioId;
  status: RunStatus | null;
}) {
  const meta = SCENARIO_MAP[scenario];
  const extracting = status !== "done";
  const activeNav = DEMO_ACTIVE_NAV[scenario];
  const steps = ["上传文件", "解析参数", "规则匹配", "人工确认"];
  const isPrintModel = scenario === "print_modeling";
  const rows = isPrintModel ? PRINT_DEMO_ROWS : DEMO_ROWS;
  const tableTitle = isPrintModel ? "耗材与配件匹配" : "匹配结果清单";

  return (
    <div
      data-testid="demo-browser-viewport"
      aria-label={`${meta.label} 页面演示视图`}
      className="absolute inset-0 z-0 flex flex-col overflow-hidden bg-[#F4F7FB] text-[#1B2430]"
    >
      {/* Website top navigation */}
      <div className="flex h-[24px] shrink-0 items-center justify-between border-b border-[#E3E8EF] bg-white px-2.5">
        <div className="flex items-center gap-1.5">
          <span className="flex h-[15px] w-[15px] items-center justify-center rounded-[4px] bg-[#1F5BD8] text-[8px] font-black leading-none text-white">
            J
          </span>
          <span className="text-[8.5px] font-bold tracking-tight text-[#15233B]">JLC 嘉立创</span>
          {DEMO_NAV.map((item, index) => (
            <span
              key={item}
              className={cn(
                "text-[6.5px]",
                index === activeNav ? "ml-1 font-semibold text-[#1F5BD8]" : "text-[#6B7686]",
              )}
            >
              {item}
            </span>
          ))}
        </div>
        <div className="flex items-center gap-1.5 text-[6.5px] text-[#6B7686]">
          <span>购物车 0</span>
          <span className="h-[12px] w-[12px] rounded-full bg-[#DDE5F2]" />
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col px-3 pb-2 pt-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-[6.5px] tracking-[0.04em] text-[#8A95A5]">
              {DEMO_CRUMB[scenario]}
            </div>
            <div className="mt-[2px] truncate text-[10.5px] font-bold tracking-tight text-[#15233B]">
              {meta.browserTitle}
            </div>
          </div>
          <div className="mt-[1px] flex shrink-0 items-center gap-1 rounded-full bg-[#E9F0FF] px-1.5 py-[2px] text-[6.5px] font-semibold text-[#1F5BD8]">
            <span className="h-1 w-1 rounded-full bg-[#1F5BD8]" />
            自动匹配完成
          </div>
        </div>

        {/* Mini progress steps */}
        <div className="mt-2 grid grid-cols-4 gap-1.5">
          {steps.map((step, index) => (
            <div key={step} className="min-w-0">
              <div
                className={cn(
                  "h-[2px] rounded-full",
                  index <= 2 ? "bg-[#1F5BD8]" : "bg-[#D9E1EC]",
                )}
              />
              <div
                className={cn(
                  "mt-[3px] truncate text-[6px] font-medium",
                  index <= 2 ? "text-[#344054]" : "text-[#9AA5B4]",
                )}
              >
                {index + 1}. {step}
              </div>
            </div>
          ))}
        </div>

        {/* Match table */}
        <div className="relative mt-2 flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#DCE3ED] bg-white shadow-[0_2px_8px_rgba(19,36,64,0.04)]">
          <div className="flex shrink-0 items-center justify-between border-b border-[#E9EEF5] px-2 py-[5px]">
            <div className="text-[8px] font-bold text-[#15233B]">{tableTitle}</div>
            <div className="flex items-center gap-1.5 text-[6.5px] text-[#6B7686]">
              <span>共 4 行</span>
              <span className="rounded bg-[#F0F4FA] px-1 py-[1px]">需确认 2</span>
            </div>
          </div>

          <div className="grid shrink-0 grid-cols-[16px_1.05fr_1.05fr_42px_46px] items-center gap-1 border-b border-[#EDF1F7] bg-[#F8FAFD] px-2 py-[4px] text-[6px] font-semibold text-[#7B8798]">
            <span>#</span>
            <span>BOM 型号</span>
            <span>匹配型号</span>
            <span>单价</span>
            <span>状态</span>
          </div>

          <div className="scroll-slim min-h-0 flex-1 overflow-y-auto">
            {rows.map((row, index) => (
              <div
                key={row.user}
                className={cn(
                  "relative grid grid-cols-[16px_1.05fr_1.05fr_42px_46px] items-center gap-1 border-b border-[#EDF1F7] px-2 py-[6px] text-[7px] last:border-b-0",
                  extracting && "bg-[#FFFCF5]",
                )}
              >
                {extracting && (
                  <span className="pointer-events-none absolute inset-x-[2px] inset-y-[2px] rounded-[3px] border border-dashed border-[#E7A544]/75 bg-[#FFF6E3]/35" />
                )}
                <span className="relative z-10 font-mono text-[6.5px] text-[#8A95A5]">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="relative z-10 truncate font-mono text-[6.8px] font-semibold text-[#15233B]">
                  {row.user}
                </span>
                <span
                  className={cn(
                    "relative z-10 truncate rounded-[2px] px-[2px] py-[1px] font-mono text-[6.8px] text-[#344054]",
                    extracting && "bg-[#FFF1D2] ring-1 ring-[#E7A544]/45",
                  )}
                >
                  {row.matched}
                </span>
                <span
                  className={cn(
                    "relative z-10 rounded-[2px] px-[2px] py-[1px] font-mono text-[6.8px] text-[#344054]",
                    extracting && row.price !== "—" && "bg-[#FFF1D2] ring-1 ring-[#E7A544]/45",
                  )}
                >
                  {row.price}
                </span>
                <span
                  className={cn(
                    "relative z-10 justify-self-start rounded px-1 py-[1px] text-[6px] font-semibold",
                    DEMO_TONE[row.tone],
                  )}
                >
                  {row.label}
                </span>
              </div>
            ))}
          </div>

          {extracting && (
            <>
              <div className="demo-scan-beam pointer-events-none absolute inset-y-0 left-0 z-20 w-[22px] animate-scan-line" />
              <div className="pointer-events-none absolute right-[26%] top-[50%] z-30 animate-cursor-drift">
                <CursorArrowIcon className="h-3.5 w-3.5 -rotate-12 text-[#15233B] drop-shadow-[0_1px_1px_rgba(255,255,255,0.95)]" />
              </div>
            </>
          )}
        </div>

        <div className="mt-2 flex shrink-0 items-center justify-between gap-2 text-[6.5px] text-[#7B8798]">
          <span className="truncate">已上传：{meta.defaultFiles.join(" · ")}</span>
          <span className="shrink-0 font-semibold text-[#1F5BD8]">{DEMO_NEXT[scenario]}</span>
        </div>
      </div>
    </div>
  );
}

/**
 * Right column: live viewport backed by @novnc/novnc when SKYVERN_VNC_URL is
 * configured on the FastAPI backend. Without it, the panel renders an explicit
 * "DEMO STREAM" preview so the rest of the console stays verifiable offline.
 */
export function BrowserStream() {
  const scenario = useHardwareRunStore((state) => state.scenario);
  const status = useHardwareRunStore((state) => state.status);
  const activeAtomic = useHardwareRunStore((state) => state.activeAtomic);
  const vncUrl = useHardwareRunStore((state) => state.vncUrl);

  const [vncState, setVncState] = useState<VncState>("idle");
  const [vncDetail, setVncDetail] = useState("");
  const [retryNonce, setRetryNonce] = useState(0);
  const vncScreenRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!vncUrl) {
      setVncState("idle");
      setVncDetail("");
      return;
    }
    const target = vncScreenRef.current;
    if (!target) {
      return;
    }

    let disposed = false;
    let rfb: RFB | null = null;
    target.innerHTML = "";
    setVncState("connecting");
    setVncDetail("");

    void import("@novnc/novnc")
      .then(({ default: RFBClass }) => {
        if (disposed || !vncScreenRef.current) {
          return;
        }
        const node = vncScreenRef.current;
        node.innerHTML = "";
        const connection = new RFBClass(node, vncUrl, {
          wsProtocols: ["binary"],
        });
        rfb = connection;
        connection.viewOnly = true;
        connection.focusOnClick = false;
        connection.scaleViewport = true;
        connection.resizeSession = false;
        connection.showDotCursor = true;
        connection.background = "#0C1210";

        connection.addEventListener("connect", () => {
          if (!disposed) {
            setVncState("connected");
          }
        });
        connection.addEventListener("disconnect", (event: Event) => {
          if (disposed) {
            return;
          }
          const detail = (event as CustomEvent<VncDisconnectDetail>).detail;
          setVncState(detail?.clean ? "disconnected" : "error");
          setVncDetail(detail?.clean ? "VNC 会话已结束" : "VNC 连接中断");
        });
        connection.addEventListener("securityfailure", () => {
          if (!disposed) {
            setVncState("error");
            setVncDetail("VNC 安全握手失败，请检查 Skyvern 流地址与认证配置");
          }
        });
      })
      .catch((error: unknown) => {
        if (!disposed) {
          setVncState("error");
          setVncDetail(error instanceof Error ? error.message : "noVNC 模块加载失败");
        }
      });

    return () => {
      disposed = true;
      try {
        rfb?.disconnect();
      } catch {
        // The socket may already be closed.
      }
      target.innerHTML = "";
    };
  }, [vncUrl, retryNonce]);

  const meta = SCENARIO_MAP[scenario];
  const browserUrl = `https://www.jlc.com${meta.browserPath}`;
  const vncConnected = vncState === "connected";
  const vncConnecting = vncState === "connecting" || vncState === "idle";
  const showVncOverlay = Boolean(vncUrl) && !vncConnected;

  const mode = useMemo(() => {
    if (!vncUrl) {
      return { label: "DEMO STREAM", dot: "bg-[#7C6AC7]", tone: "text-[#5B4AA6]" };
    }
    if (vncConnected) {
      return { label: "noVNC 已连接", dot: "bg-accent", tone: "text-accent-dark" };
    }
    if (vncState === "error" || vncState === "disconnected") {
      return { label: "noVNC 异常", dot: "bg-[#C8432F]", tone: "text-[#A53322]" };
    }
    return { label: "noVNC 连接中", dot: "bg-[#D97706] animate-soft-pulse", tone: "text-[#8E4F0A]" };
  }, [vncUrl, vncConnected, vncState]);

  const atomicLabel = activeAtomic?.label ?? "等待 browser_use_atomic 任务";
  const atomicTone =
    status === "done"
      ? { box: "bg-accent-soft text-accent-dark", bar: "bg-accent", border: "border-[#C3DDD0] bg-[#F4FAF7]" }
      : status === "blocked"
        ? { box: "bg-[#FBE5E0] text-[#A53322]", bar: "bg-[#C8432F]", border: "border-[#ECC7BE] bg-[#FFF7F5]" }
        : { box: "bg-[#F3EBFC] text-[#5B3FB5]", bar: "bg-[#7C5CD6]", border: "border-[#DED2F3] bg-[#FCFAFF]" };

  return (
    <section className="panel" aria-label="实时浏览器流">
      <div className="flex h-[42px] shrink-0 items-center justify-between gap-2 border-b border-line/80 px-3.5">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-ink text-signal">
            <GlobeIcon className="h-3.5 w-3.5" />
          </div>
          <span className="whitespace-nowrap text-[13px] font-semibold tracking-[-0.01em]">
            实时浏览器流
          </span>
          <span className="eyebrow hidden whitespace-nowrap text-[8px] text-muted xl:inline">
            BROWSER STREAM
          </span>
        </div>
        <span
          data-testid="browser-stream-mode"
          data-mode={vncUrl ? vncState : "demo"}
          className={cn("inline-flex shrink-0 items-center gap-1.5 text-[9.5px] font-semibold", mode.tone)}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", mode.dot)} />
          {mode.label}
        </span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col p-2.5">
        {/* Browser chrome */}
        <div className="flex h-[30px] shrink-0 items-center gap-2 rounded-t-xl border border-line bg-[#F0EDE5] px-2.5">
          <div className="flex shrink-0 items-center gap-1">
            <span className="h-[6px] w-[6px] rounded-full bg-[#D5A097]" />
            <span className="h-[6px] w-[6px] rounded-full bg-[#E2C58F]" />
            <span className="h-[6px] w-[6px] rounded-full bg-[#A7CDB6]" />
          </div>
          <div className="flex h-[20px] min-w-0 flex-1 items-center gap-1.5 rounded-md border border-line/80 bg-white/80 px-2">
            <LockClosedIcon className="h-[9px] w-[9px] shrink-0 text-muted" />
            <span className="truncate font-mono text-[9px] text-ink-soft">{browserUrl}</span>
          </div>
          <span className="hidden shrink-0 items-center gap-1 font-mono text-[8px] text-muted 2xl:inline-flex">
            <span className="h-1.5 w-1.5 rounded-full bg-accent" />
            chromium-01
          </span>
        </div>

        {/* Viewport */}
        <div className="relative min-h-0 flex-1 overflow-hidden rounded-b-xl border border-t-0 border-line bg-white">
          {!vncConnected && <DemoBrowserViewport scenario={scenario} status={status} />}

          <div
            ref={vncScreenRef}
            data-testid="novnc-screen"
            className={cn(
              "vnc-shell absolute inset-0 z-20 bg-[#0C1210]",
              vncConnected ? "visible opacity-100" : "pointer-events-none opacity-0",
            )}
          />

          {!vncUrl && (
            <div className="pointer-events-none absolute right-2 top-2 z-30 inline-flex items-center gap-1.5 rounded-md border border-[#D8CFF0] bg-white/92 px-1.5 py-[3px] font-mono text-[8px] font-semibold tracking-[0.04em] text-[#5B4AA6] shadow-sm backdrop-blur">
              <span className="h-1.5 w-1.5 rounded-full bg-[#7C6AC7]" />
              DEMO STREAM · VNC 未配置
            </div>
          )}

          {showVncOverlay && (
            <div className="absolute inset-0 z-30 flex flex-col items-center justify-center gap-2.5 bg-[#101815] px-6 text-center text-white">
              {vncConnecting ? (
                <>
                  <span className="h-5 w-5 animate-spin rounded-full border-2 border-white/20 border-t-signal" />
                  <div className="font-mono text-[10.5px] font-medium tracking-wide text-white/90">
                    正在通过 noVNC 连接 Skyvern VNC 流…
                  </div>
                  <div className="max-w-[230px] truncate font-mono text-[8.5px] text-white/45">{vncUrl}</div>
                </>
              ) : (
                <>
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#FBE5E0]/15 text-[#F3A899]">
                    <ExclamationTriangleIcon className="h-4 w-4" />
                  </div>
                  <div className="text-xs font-semibold">无法显示 Skyvern 实时画面</div>
                  <div className="max-w-[260px] text-[10px] leading-relaxed text-white/60">
                    {vncDetail || "VNC 连接中断"}。请检查 SKYVERN_VNC_URL 或 Skyvern 浏览器会话。
                  </div>
                  <Button
                    variant="secondary"
                    size="xs"
                    className="mt-1 border-white/15 bg-white/10 text-white hover:border-white/25 hover:bg-white/15"
                    onClick={() => setRetryNonce((value) => value + 1)}
                  >
                    <ReloadIcon className="h-2.5 w-2.5" />
                    重连 VNC
                  </Button>
                </>
              )}
            </div>
          )}
        </div>

        {/* Current atomic task */}
        <div
          data-testid="atomic-task"
          className={cn(
            "mt-2 flex shrink-0 items-center gap-2.5 rounded-xl border px-2.5 py-[7px] transition-colors",
            activeAtomic ? atomicTone.border : "border-line bg-white/60",
          )}
        >
          <div
            className={cn(
              "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg",
              activeAtomic ? atomicTone.box : "bg-ink/[0.05] text-muted",
            )}
          >
            <CursorArrowIcon className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="eyebrow text-[7.5px] text-muted">CURRENT ATOMIC TASK</div>
            <div
              data-testid="atomic-label"
              title={atomicLabel}
              className="mt-[2px] truncate font-mono text-[11px] font-semibold leading-[1.35] text-ink"
            >
              {atomicLabel}
            </div>
          </div>
          <div className="flex h-5 shrink-0 items-end gap-[3px] px-1" aria-hidden="true">
            {[0, 1, 2, 3].map((index) => (
              <span
                key={index}
                className={cn(
                  "h-[12px] w-[3px] origin-bottom rounded-full animate-bar-grow",
                  activeAtomic ? atomicTone.bar : "bg-muted/30",
                )}
                style={{
                  animationDelay: `${index * 140}ms`,
                  animationPlayState: activeAtomic && status !== "done" ? "running" : "paused",
                }}
              />
            ))}
          </div>
        </div>

        {/* Stream metadata */}
        <div className="mt-1.5 flex shrink-0 items-center justify-between gap-2 px-1 font-mono text-[8px] text-muted">
          <span className="inline-flex shrink-0 items-center gap-1.5">
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
            Skyvern · chromium-01
          </span>
          <span className="truncate">
            {vncUrl ? "noVNC · 1280×800" : "DEMO PREVIEW · 1280×800"}
          </span>
        </div>
      </div>
    </section>
  );
}
