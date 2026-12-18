import {
  ArrowRightIcon,
  ChatBubbleIcon,
  Cross2Icon,
  ExclamationTriangleIcon,
  PlusIcon,
  ReloadIcon,
} from "@radix-ui/react-icons";
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import type { RunFileRef } from "@/api/types";
import { cn } from "@/lib/utils";
import { useHardwareRunStore, type ChatTone, type StreamState } from "@/store/HardwareRunStore";
import { SCENARIOS } from "../scenarios";
import { useWorkflowPresetQuery } from "../hardware/hooks";

const STREAM_META: Record<StreamState, { label: string; dot: string; text: string }> = {
  idle: { label: "SSE 待命", dot: "bg-muted/50", text: "text-muted" },
  connecting: { label: "SSE 连接中", dot: "bg-[#D97706] animate-soft-pulse", text: "text-[#8E4F0A]" },
  connected: { label: "SSE 已连接", dot: "bg-accent", text: "text-accent-dark" },
  reconnecting: { label: "SSE 重连中", dot: "bg-[#D97706] animate-soft-pulse", text: "text-[#8E4F0A]" },
  error: { label: "SSE 中断", dot: "bg-[#C8432F]", text: "text-[#A53322]" },
};

const TONE_BUBBLE: Record<ChatTone, string> = {
  default: "border-line/85 bg-white text-ink-soft",
  warning: "border-[#F0D8AE] bg-[#FFF9ED] text-[#5C4A2E]",
  danger: "border-[#EFC7BE] bg-[#FFF4F1] text-[#7D3B31]",
  success: "border-[#BFDDD0] bg-[#F1F8F4] text-[#254C40]",
};

const TONE_AVATAR: Record<ChatTone, string> = {
  default: "bg-ink text-signal",
  warning: "bg-[#B45309] text-white",
  danger: "bg-[#B33A27] text-white",
  success: "bg-accent text-white",
};

function fileKindFromName(name: string): string {
  const lower = name.toLowerCase();
  if (lower.endsWith(".zip") || lower.includes("gerber")) return "gerber";
  if (lower.includes("bom") || lower.endsWith(".xlsx") || lower.endsWith(".csv")) return "bom";
  return "upload";
}

export function TaskChat() {
  const scenario = useHardwareRunStore((state) => state.scenario);
  const runId = useHardwareRunStore((state) => state.runId);
  const status = useHardwareRunStore((state) => state.status);
  const gate = useHardwareRunStore((state) => state.gate);
  const progress = useHardwareRunStore((state) => state.progress);
  const suggestions = useHardwareRunStore((state) => state.suggestions);
  const messages = useHardwareRunStore((state) => state.messages);
  const streamState = useHardwareRunStore((state) => state.streamState);
  const isStarting = useHardwareRunStore((state) => state.isStarting);
  const isStepping = useHardwareRunStore((state) => state.isStepping);
  const isResuming = useHardwareRunStore((state) => state.isResuming);
  const error = useHardwareRunStore((state) => state.error);
  const agentConfig = useHardwareRunStore((state) => state.agentConfig);
  const loadAgentConfig = useHardwareRunStore((state) => state.loadAgentConfig);
  const selectScenario = useHardwareRunStore((state) => state.selectScenario);
  const sendUserRequest = useHardwareRunStore((state) => state.sendUserRequest);
  const resetRun = useHardwareRunStore((state) => state.resetRun);
  const clearError = useHardwareRunStore((state) => state.clearError);
  const setAgentConfigOpen = useHardwareRunStore((state) => state.setAgentConfigOpen);

  const { data: preset } = useWorkflowPresetQuery(scenario);

  const [draft, setDraft] = useState("");
  const [attachedFiles, setAttachedFiles] = useState<RunFileRef[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    void loadAgentConfig();
  }, [loadAgentConfig]);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) {
      node.scrollTop = node.scrollHeight;
    }
  }, [messages.length, isStarting, isStepping, error, suggestions.length]);

  const streamMeta = STREAM_META[streamState];
  const busy = isStarting || isStepping || isResuming;
  const agentLive = agentConfig?.mode === "live";
  const awaitingStep = progress?.awaiting_step ?? null;

  const activeHint = useMemo(() => {
    const selected = SCENARIOS.find((item) => item.id === scenario);
    return selected?.selectorHint ?? "";
  }, [scenario]);

  const phaseLabel = useMemo(() => {
    if (!runId) {
      return "尚未开始 · 发送第一条请求后执行第 1 步";
    }
    if (status === "blocked") {
      return "运行阻塞 · 请在画布中请求人工接管";
    }
    if (status === "done") {
      return "流程已完成 · 打开嘉立创页面人工确认";
    }
    if (gate) {
      return `审批门待确认 · ${gate.title}`;
    }
    const done = progress?.completed ?? 0;
    const total = progress?.total ?? 0;
    if (awaitingStep) {
      return `等待你的请求 · 下一步「${awaitingStep}」（${done}/${total}）`;
    }
    return `等待你的请求（${done}/${total}）`;
  }, [runId, status, gate, progress, awaitingStep]);

  const canSendSuggestion = Boolean(runId) && !gate && status !== "blocked" && status !== "done";

  async function handleSend() {
    if (busy) {
      return;
    }
    const prompt = draft.trim();
    if (!prompt && attachedFiles.length === 0) {
      return;
    }
    const finalPrompt = prompt || `请处理附件并执行「${preset?.name ?? "当前"}」的下一步。`;
    const files = attachedFiles;
    setDraft("");
    setAttachedFiles([]);
    await sendUserRequest({ prompt: finalPrompt, files });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void handleSend();
    }
  }

  function handleFiles(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? []);
    if (selected.length === 0) {
      return;
    }
    setAttachedFiles((previous) => [
      ...previous,
      ...selected.slice(0, 6 - previous.length).map((file) => ({
        name: file.name,
        kind: fileKindFromName(file.name),
        size: file.size,
      })),
    ]);
    event.target.value = "";
  }

  async function handleSuggestion(text: string) {
    if (busy || !canSendSuggestion) {
      return;
    }
    await sendUserRequest({ prompt: text, files: attachedFiles });
    setAttachedFiles([]);
  }

  return (
    <aside className="panel" aria-label="任务对话">
      <div className="flex h-[42px] shrink-0 items-center justify-between gap-2 border-b border-line/80 px-3.5">
        <div className="flex items-center gap-2">
          <div className="flex h-6 w-6 items-center justify-center rounded-lg bg-ink text-signal">
            <ChatBubbleIcon className="h-3.5 w-3.5" />
          </div>
          <span className="text-[13px] font-semibold tracking-[-0.01em]">任务对话</span>
          <span className="eyebrow text-[8px] text-muted">TASK CHAT</span>
        </div>
        <div className="flex items-center gap-1.5">
          <span
            data-testid="stream-indicator"
            data-state={streamState}
            title="FastAPI SSE · /api/hardware/events"
            className={cn("inline-flex items-center gap-1.5 text-[9.5px] font-medium", streamMeta.text)}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", streamMeta.dot)} />
            {streamMeta.label}
          </span>
        </div>
      </div>

      {/* AI Agent API status */}
      <div className="shrink-0 border-b border-line/60 px-3 py-2">
        <button
          type="button"
          data-testid="agent-config-open"
          data-agent-mode={agentConfig?.mode ?? "local"}
          onClick={() => setAgentConfigOpen(true)}
          className={cn(
            "flex w-full items-center gap-2 rounded-xl border px-2.5 py-2 text-left transition",
            agentLive
              ? "border-[#B9DACB] bg-[#F1F8F4] hover:border-accent"
              : "border-line bg-white/70 hover:border-[#BDB6A7] hover:bg-white",
          )}
        >
          <span
            className={cn(
              "h-2 w-2 shrink-0 rounded-full",
              agentLive ? "bg-accent" : "bg-[#D97706]",
            )}
          />
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-1.5">
              <span className="eyebrow text-[8px] text-muted">AI AGENT API</span>
              <span
                className={cn(
                  "rounded px-1 py-[1px] font-mono text-[8px] font-semibold",
                  agentLive ? "bg-[#DCEFE5] text-[#0A5A43]" : "bg-[#FEF0D5] text-[#8E4F0A]",
                )}
              >
                {agentLive ? "LIVE" : "LOCAL FALLBACK"}
              </span>
            </span>
            <span className="mt-[2px] block truncate font-mono text-[9.5px] text-ink-soft">
              {agentLive
                ? `${agentConfig?.provider ?? "openai"} · ${agentConfig?.model ?? ""}`
                : "未配置 API Key · 使用本地工程引擎"}
            </span>
          </span>
          <span className="shrink-0 text-[9px] font-medium text-accent-dark">配置 ›</span>
        </button>
      </div>

      {/* Scenario template selector */}
      <div className="shrink-0 border-b border-line/70 px-3 pb-2.5 pt-2.5">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="eyebrow text-[8px] text-muted">场景模板 · SCENARIO</span>
          <div className="flex items-center gap-1.5">
            {runId && (
              <button
                type="button"
                data-testid="new-run"
                disabled={busy}
                title="放弃当前运行并以新的请求重新开始"
                onClick={() => resetRun()}
                className="rounded border border-line bg-white px-1.5 py-[1px] text-[8.5px] font-medium text-ink-soft transition hover:border-[#BDB6A7] hover:text-ink disabled:opacity-50"
              >
                新建运行
              </button>
            )}
            <span className="font-mono text-[8.5px] text-muted">
              {String(SCENARIOS.length).padStart(2, "0")} PRESETS
            </span>
          </div>
        </div>
        <div role="radiogroup" aria-label="场景模板" className="grid grid-cols-2 gap-1.5">
          {SCENARIOS.map((item) => {
            const selected = item.id === scenario;
            return (
              <button
                key={item.id}
                type="button"
                role="radio"
                aria-checked={selected}
                title={item.selectorHint}
                disabled={busy}
                data-testid={`scenario-${item.id}`}
                onClick={() => selectScenario(item.id)}
                className={cn(
                  "group flex h-[27px] items-center gap-1.5 rounded-lg border px-2 text-left text-[11px] font-medium transition-all duration-150",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed disabled:opacity-60",
                  selected
                    ? "border-ink bg-ink text-white shadow-sm"
                    : "border-line bg-white/60 text-ink-soft hover:border-[#BDB6A7] hover:bg-white hover:text-ink",
                )}
              >
                <span
                  className={cn(
                    "font-mono text-[8.5px] font-semibold tabular",
                    selected ? "text-signal" : "text-muted/80",
                  )}
                >
                  {item.index}
                </span>
                <span className="truncate">{item.label}</span>
                {selected && (
                  <span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-signal shadow-[0_0_0_3px_rgba(201,242,92,0.18)]" />
                )}
              </button>
            );
          })}
        </div>
        <div className="mt-2 flex items-center gap-1.5 truncate text-[10px] leading-[1.4] text-muted">
          <span className="h-1 w-1 shrink-0 rounded-full bg-accent/70" />
          <span className="truncate">{activeHint}</span>
        </div>
      </div>

      {/* Phase strip */}
      <div
        data-testid="phase-strip"
        data-phase={gate ? "gate" : (status ?? "idle")}
        className={cn(
          "flex shrink-0 items-center gap-1.5 border-b border-line/60 px-3 py-1.5 text-[9.5px] font-medium",
          gate
            ? "bg-[#FFF8EA] text-[#8E4F0A]"
            : status === "blocked"
              ? "bg-[#FFF4F1] text-[#A53322]"
              : status === "done"
                ? "bg-[#F1F8F4] text-[#0A5A43]"
                : "bg-white/50 text-muted",
        )}
      >
        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-70" />
        <span className="truncate">{phaseLabel}</span>
      </div>

      {/* Conversation stream */}
      <div
        ref={scrollRef}
        data-testid="chat-messages"
        className="scroll-slim min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3"
      >
        {messages.length === 0 && !busy && (
          <div className="rounded-xl border border-dashed border-line bg-white/50 px-3 py-3 text-[11px] leading-relaxed text-muted">
            选择上方的场景模板并输入你的请求。每发送一条请求，AI Agent 只推进一步：
            {preset?.name ?? "当前模板"} 全部前置步骤完成后会停在审批门，等待人工确认，不会自动继续或下单。
          </div>
        )}

        {messages.map((message) => {
          if (message.role === "user") {
            return (
              <div key={message.id} data-testid="chat-message-user" className="flex flex-col items-end">
                <div className="max-w-[90%] rounded-2xl rounded-br-md bg-ink px-3 py-2 text-[11.5px] leading-[1.6] text-white shadow-sm">
                  {message.body}
                </div>
                <span className="mt-1 pr-1 font-mono text-[8.5px] text-muted/80">{message.time}</span>
              </div>
            );
          }
          const tone = message.tone ?? "default";
          return (
            <div
              key={message.id}
              data-testid="chat-message-assistant"
              data-tone={tone}
              data-source={message.source ?? "system"}
              className="flex items-start gap-2"
            >
              <div
                className={cn(
                  "mt-[1px] flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[7px] text-[9px] font-bold shadow-sm",
                  TONE_AVATAR[tone],
                )}
                aria-hidden="true"
              >
                AI
              </div>
              <div className="min-w-0 flex-1">
                <div
                  className={cn(
                    "rounded-2xl rounded-tl-md border px-2.5 py-2 text-[11.5px] leading-[1.62] shadow-[0_1px_1px_rgba(24,33,30,0.03)]",
                    TONE_BUBBLE[tone],
                  )}
                >
                  <div className="whitespace-pre-wrap break-words">{message.body}</div>

                  {message.highlights && message.highlights.length > 0 && (
                    <ul className="mt-1.5 space-y-[3px] border-t border-current/10 pt-1.5">
                      {message.highlights.map((item, index) => (
                        <li key={`h-${index}`} className="flex items-start gap-1 text-[10.5px] leading-[1.5]">
                          <span className="mt-[5px] h-1 w-1 shrink-0 rounded-full bg-accent" />
                          <span className="min-w-0 break-words">{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}

                  {message.risks && message.risks.length > 0 && (
                    <ul
                      data-testid="chat-risks"
                      className="mt-1.5 space-y-[3px] rounded-lg border border-[#F0D8AE] bg-[#FFFDF6] px-2 py-1.5"
                    >
                      {message.risks.map((item, index) => (
                        <li
                          key={`r-${index}`}
                          className="flex items-start gap-1 text-[10px] leading-[1.5] text-[#7A4B10]"
                        >
                          <ExclamationTriangleIcon className="mt-[2px] h-2.5 w-2.5 shrink-0" />
                          <span className="min-w-0 break-words">{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}

                  {message.meta && message.meta.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {message.meta.map((tag) => (
                        <span
                          key={tag}
                          className="rounded bg-ink/[0.055] px-1.5 py-[1px] font-mono text-[8.5px] leading-[1.4] text-muted"
                        >
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="mt-1 pl-1 font-mono text-[8.5px] text-muted/80">
                  {message.source === "live_ai" ? "AI Agent API" : "Hardware Agent"} · {message.time}
                </div>
              </div>
            </div>
          );
        })}

        {(isStarting || isStepping) && (
          <div className="flex items-center gap-2 text-[10.5px] text-muted" data-testid="chat-typing">
            <span className="flex h-[22px] w-[22px] items-center justify-center rounded-[7px] bg-ink text-[9px] font-bold text-signal">
              AI
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-1.5">
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent" />
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent [animation-delay:160ms]" />
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent [animation-delay:320ms]" />
              {isStepping ? "AI Agent 正在执行当前步骤…" : "正在创建运行并执行第 1 步…"}
            </span>
          </div>
        )}
      </div>

      {/* Composer */}
      <div className="shrink-0 border-t border-line/80 bg-panel px-3 pb-3 pt-2.5">
        {suggestions.length > 0 && (
          <div data-testid="suggestions" className="mb-2 flex flex-wrap gap-1.5">
            {suggestions.map((suggestion, index) => (
              <button
                key={suggestion}
                type="button"
                data-testid={`suggestion-${index}`}
                disabled={busy || !canSendSuggestion}
                title={
                  canSendSuggestion
                    ? "点击后作为你的请求发送，只推进一步"
                    : "当前状态不接受新的步骤请求"
                }
                onClick={() => void handleSuggestion(suggestion)}
                className="inline-flex max-w-full items-center gap-1 rounded-full border border-[#C9D8D0] bg-[#F4FAF7] px-2 py-[3px] text-[9.5px] font-medium text-[#0A5A43] transition hover:border-accent hover:bg-[#E8F5EE] disabled:cursor-not-allowed disabled:opacity-45"
              >
                <ArrowRightIcon className="h-2.5 w-2.5 shrink-0" />
                <span className="truncate">{suggestion}</span>
              </button>
            ))}
          </div>
        )}

        {attachedFiles.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {attachedFiles.map((file, index) => (
              <span
                key={`${file.name}-${index}`}
                className="inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-white px-1.5 py-[3px] font-mono text-[9px] text-ink-soft"
              >
                <span className="truncate">{file.name}</span>
                <button
                  type="button"
                  aria-label={`移除附件 ${file.name}`}
                  className="rounded p-0.5 text-muted transition hover:bg-ink/5 hover:text-ink"
                  onClick={() =>
                    setAttachedFiles((previous) => previous.filter((_, itemIndex) => itemIndex !== index))
                  }
                >
                  <Cross2Icon className="h-2.5 w-2.5" />
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="rounded-xl border border-line bg-white p-2 shadow-[0_1px_2px_rgba(24,33,30,0.04)] transition focus-within:border-[#A7B8AF] focus-within:ring-2 focus-within:ring-accent/10">
          <textarea
            aria-label="任务描述"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            rows={2}
            placeholder="输入你的请求（发送一次只推进一步）…"
            className="scroll-slim block max-h-[92px] min-h-[40px] w-full resize-none bg-transparent px-0.5 text-[11.5px] leading-[1.6] text-ink placeholder:text-muted/70 focus:outline-none"
          />
          <div className="mt-1.5 flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-1.5">
              <input
                ref={fileInputRef}
                data-testid="chat-file-input"
                type="file"
                multiple
                accept=".zip,.gbr,.ger,.xlsx,.xls,.csv,.txt,.pdf,.json"
                className="hidden"
                onChange={handleFiles}
              />
              <button
                type="button"
                aria-label="添加附件"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-line bg-white text-ink-soft transition hover:border-[#BDB6A7] hover:bg-[#F7F4ED] hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/35"
              >
                <PlusIcon className="h-3 w-3" />
              </button>
              <span className="truncate text-[9px] text-muted">Enter 发送 · Shift+Enter 换行</span>
            </div>
            <Button
              size="sm"
              aria-label="发送请求"
              data-testid="chat-send"
              className="h-7 w-7 rounded-lg p-0"
              disabled={busy || (!draft.trim() && attachedFiles.length === 0)}
              onClick={() => void handleSend()}
            >
              {busy ? (
                <ReloadIcon className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <ArrowRightIcon className="h-3.5 w-3.5" />
              )}
            </Button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-2 flex items-start gap-2 rounded-lg border border-[#EFC7BE] bg-[#FFF4F1] px-2.5 py-1.5 text-[10px] leading-[1.5] text-[#8E3A2C]"
          >
            <span className="mt-[5px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#C8432F]" />
            <span className="min-w-0 flex-1 break-words">{error}</span>
            <button
              type="button"
              className="shrink-0 font-medium underline decoration-[#C8432F]/40 underline-offset-2 hover:text-[#6F291F]"
              onClick={() => clearError()}
            >
              关闭
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
