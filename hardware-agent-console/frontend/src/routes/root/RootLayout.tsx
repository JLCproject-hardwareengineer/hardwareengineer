import { Link, Outlet } from "react-router-dom";

import { useHardwareRunStore } from "@/store/HardwareRunStore";

function BrandMark() {
  return (
    <div className="flex h-[32px] w-[32px] shrink-0 items-center justify-center rounded-[10px] bg-ink text-signal shadow-[0_6px_14px_-8px_rgba(24,33,30,0.7)]">
      <svg
        viewBox="0 0 24 24"
        className="h-[19px] w-[19px]"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M4.5 7h5l2.2-2.3h7.8" />
        <path d="M4.5 12h4l3 3h8" />
        <path d="M4.5 17h7.5l2.2 2.2h5.3" />
        <circle cx="4.5" cy="7" r="1.5" fill="currentColor" stroke="none" />
        <circle cx="4.5" cy="12" r="1.5" fill="currentColor" stroke="none" />
        <circle cx="4.5" cy="17" r="1.5" fill="currentColor" stroke="none" />
        <circle cx="20" cy="12" r="1.5" fill="currentColor" stroke="none" />
      </svg>
    </div>
  );
}

function ConsoleHeader() {
  const runId = useHardwareRunStore((state) => state.runId);
  const workflowName = useHardwareRunStore((state) => state.workflowName);
  const streamState = useHardwareRunStore((state) => state.streamState);
  const agentConfig = useHardwareRunStore((state) => state.agentConfig);
  const setAgentConfigOpen = useHardwareRunStore((state) => state.setAgentConfigOpen);
  const agentLive = agentConfig?.mode === "live";

  const live = streamState === "connected";
  const streamLabel =
    streamState === "connected"
      ? "实时连接"
      : streamState === "connecting"
        ? "连接中"
        : streamState === "reconnecting"
          ? "重连中"
          : streamState === "error"
            ? "连接异常"
            : "待命";

  return (
    <header className="flex h-[50px] shrink-0 items-center justify-between gap-4 rounded-2xl border border-line/90 bg-panel px-3.5 shadow-panel">
      <div className="flex min-w-0 items-center gap-3">
        <BrandMark />
        <div className="min-w-0">
          <h1 className="truncate text-[14.5px] font-semibold leading-[1.25] tracking-[-0.015em] text-ink">
            嘉立创硬件开发 Agent Console
          </h1>
          <div className="mt-[2px] flex items-center gap-1.5">
            <span className="eyebrow text-[7.5px] leading-none text-muted">
              HARDWARE ENGINEERING WORKBENCH
            </span>
            <span className="h-[3px] w-[3px] rounded-full bg-muted/50" />
            <span className="eyebrow text-[7.5px] leading-none text-accent-dark">SKYVERN RUNTIME</span>
          </div>
        </div>

        <div className="ml-3 hidden min-w-0 items-center gap-2 border-l border-line pl-3 text-[10.5px] text-muted xl:flex">
          <span>工作流</span>
          <span className="text-line">/</span>
          <span className="truncate font-medium text-ink-soft">{workflowName ?? "未启动"}</span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <div
          data-testid="header-run-id"
          title={runId ?? "尚未创建运行"}
          className="hidden h-7 items-center gap-1.5 rounded-lg border border-line bg-white/75 px-2.5 font-mono text-[9.5px] text-ink-soft lg:inline-flex"
        >
          <span className="text-[8px] font-semibold tracking-[0.08em] text-muted">RUN</span>
          <span className="max-w-[110px] truncate font-semibold text-ink">
            {runId ? `#${runId.replace(/^run_/, "")}` : "—"}
          </span>
        </div>

        <div
          className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-white/75 px-2.5 text-[10px] font-medium text-ink-soft"
          title="FastAPI SSE · /api/hardware/events"
        >
          <span
            className={
              live
                ? "h-1.5 w-1.5 rounded-full bg-accent"
                : streamState === "error"
                  ? "h-1.5 w-1.5 rounded-full bg-[#C8432F]"
                  : streamState === "idle"
                    ? "h-1.5 w-1.5 rounded-full bg-muted/50"
                    : "h-1.5 w-1.5 animate-soft-pulse rounded-full bg-[#D97706]"
            }
          />
          <span className="font-mono text-[8.5px] font-semibold tracking-[0.04em] text-muted">SSE</span>
          {streamLabel}
        </div>

        <button
          type="button"
          data-testid="header-agent-mode"
          data-agent-mode={agentConfig?.mode ?? "local"}
          title="AI Agent API 接入配置（OpenAI 兼容 Chat Completions）"
          onClick={() => setAgentConfigOpen(true)}
          className={
            agentLive
              ? "inline-flex h-7 items-center gap-1.5 rounded-lg border border-[#B9DACB] bg-[#E8F4EE] px-2.5 text-[10px] font-medium text-[#0A5A43] transition hover:border-accent"
              : "inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-white/75 px-2.5 text-[10px] font-medium text-ink-soft transition hover:border-[#BDB6A7]"
          }
        >
          <span
            className={
              agentLive
                ? "h-1.5 w-1.5 rounded-full bg-accent"
                : "h-1.5 w-1.5 rounded-full bg-[#D97706]"
            }
          />
          <span className="font-mono text-[8.5px] font-semibold tracking-[0.04em] text-muted">
            AI AGENT
          </span>
          {agentLive ? (agentConfig?.model ?? "LIVE") : "LOCAL"}
        </button>

        <Link
          to="/wb"
          data-testid="header-workbench-link"
          title="打开统一工作台（命令行风格 / 立创元件库 / AI Agent / 分步流程）"
          className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-white/75 px-2.5 text-[10px] font-medium text-ink-soft transition hover:border-accent hover:text-accent-dark"
        >
          <span className="font-mono text-[8.5px] font-semibold tracking-[0.04em] text-muted">WB</span>
          工作台
        </Link>

        <div className="hidden h-7 items-center rounded-lg border border-line bg-white/75 px-2.5 font-mono text-[9px] font-medium text-muted sm:inline-flex">
          v2.0
        </div>

        <div
          className="flex h-7 w-7 items-center justify-center rounded-full border border-[#C4DCCF] bg-accent-soft text-[9px] font-bold text-accent-dark"
          title="硬件工程师 · 人工审批人"
        >
          HW
        </div>
      </div>
    </header>
  );
}

/** Skyvern-style route shell: persistent dashboard chrome around the workflow editor. */
export function RootLayout() {
  return (
    <div className="flex h-screen min-h-0 flex-col gap-2.5 overflow-hidden bg-paper p-3 text-ink">
      <ConsoleHeader />
      <div className="flex min-h-0 flex-1 flex-col">
        <Outlet />
      </div>
    </div>
  );
}
