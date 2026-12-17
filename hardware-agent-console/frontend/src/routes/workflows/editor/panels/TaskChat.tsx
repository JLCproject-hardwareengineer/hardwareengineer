import {
  ArrowRightIcon,
  ChatBubbleIcon,
  Cross2Icon,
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
  const messages = useHardwareRunStore((state) => state.messages);
  const streamState = useHardwareRunStore((state) => state.streamState);
  const isStarting = useHardwareRunStore((state) => state.isStarting);
  const isResuming = useHardwareRunStore((state) => state.isResuming);
  const error = useHardwareRunStore((state) => state.error);
  const bootstrap = useHardwareRunStore((state) => state.bootstrap);
  const selectScenario = useHardwareRunStore((state) => state.selectScenario);
  const startRun = useHardwareRunStore((state) => state.startRun);
  const clearError = useHardwareRunStore((state) => state.clearError);

  const { data: preset } = useWorkflowPresetQuery(scenario);

  const [draft, setDraft] = useState("");
  const [attachedFiles, setAttachedFiles] = useState<RunFileRef[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) {
      node.scrollTop = node.scrollHeight;
    }
  }, [messages.length, isStarting, error]);

  const streamMeta = STREAM_META[streamState];
  const busy = isStarting || isResuming;

  const activeHint = useMemo(() => {
    const selected = SCENARIOS.find((item) => item.id === scenario);
    return selected?.selectorHint ?? "";
  }, [scenario]);

  async function handleSend() {
    if (busy) {
      return;
    }
    const prompt = draft.trim();
    if (!prompt && attachedFiles.length === 0) {
      return;
    }
    const finalPrompt = prompt || `请处理附件并运行「${preset?.name ?? "当前"}」模板。`;
    const files = attachedFiles;
    setDraft("");
    setAttachedFiles([]);
    await startRun({ prompt: finalPrompt, files });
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
        <span
          data-testid="stream-indicator"
          data-state={streamState}
          className={cn("inline-flex items-center gap-1.5 text-[9.5px] font-medium", streamMeta.text)}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", streamMeta.dot)} />
          {streamMeta.label}
        </span>
      </div>

      {/* Scenario template selector */}
      <div className="shrink-0 border-b border-line/70 px-3 pb-2.5 pt-2.5">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="eyebrow text-[8px] text-muted">场景模板 · SCENARIO</span>
          <span className="font-mono text-[8.5px] text-muted">05 PRESETS</span>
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
                disabled={isStarting}
                data-testid={`scenario-${item.id}`}
                onClick={() => void selectScenario(item.id)}
                className={cn(
                  "group flex h-[27px] items-center gap-1.5 rounded-lg border px-2 text-left text-[11px] font-medium transition-all duration-150",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed disabled:opacity-60",
                  item.id === "part_search" && "col-span-2",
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

      {/* Conversation stream */}
      <div
        ref={scrollRef}
        data-testid="chat-messages"
        className="scroll-slim min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3"
      >
        {messages.length === 0 && !isStarting && (
          <div className="rounded-xl border border-dashed border-line bg-white/50 px-3 py-3 text-[11px] leading-relaxed text-muted">
            选择上方的场景模板，描述你的硬件任务。Skyvern 会把流程推进到人工审批门，不会自动下单。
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
            <div key={message.id} data-testid="chat-message-assistant" data-tone={tone} className="flex items-start gap-2">
              <div
                className={cn(
                  "mt-[1px] flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[7px] text-[9px] font-bold shadow-sm",
                  TONE_AVATAR[tone],
                )}
                aria-hidden="true"
              >
                S
              </div>
              <div className="min-w-0 flex-1">
                <div
                  className={cn(
                    "rounded-2xl rounded-tl-md border px-2.5 py-2 text-[11.5px] leading-[1.62] shadow-[0_1px_1px_rgba(24,33,30,0.03)]",
                    TONE_BUBBLE[tone],
                  )}
                >
                  {message.body}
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
                <div className="mt-1 pl-1 font-mono text-[8.5px] text-muted/80">Skyvern · {message.time}</div>
              </div>
            </div>
          );
        })}

        {isStarting && (
          <div className="flex items-center gap-2 text-[10.5px] text-muted" data-testid="chat-typing">
            <span className="flex h-[22px] w-[22px] items-center justify-center rounded-[7px] bg-ink text-[9px] font-bold text-signal">
              S
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-1.5">
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent" />
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent [animation-delay:160ms]" />
              <span className="h-1 w-1 animate-soft-pulse rounded-full bg-accent [animation-delay:320ms]" />
              正在启动 Skyvern 工作流…
            </span>
          </div>
        )}
      </div>

      {/* Composer */}
      <div className="shrink-0 border-t border-line/80 bg-panel px-3 pb-3 pt-2.5">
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
            placeholder="描述硬件任务，或补充 Gerber / BOM 要求…"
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
              aria-label="发送任务"
              className="h-7 w-7 rounded-lg p-0"
              disabled={busy || (!draft.trim() && attachedFiles.length === 0)}
              onClick={() => void handleSend()}
            >
              {isStarting ? (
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
              onClick={() => {
                clearError();
                if (!useHardwareRunStore.getState().runId) {
                  void startRun();
                }
              }}
            >
              重试
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
