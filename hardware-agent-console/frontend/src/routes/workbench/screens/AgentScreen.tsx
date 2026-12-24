import { useCallback, useEffect, useRef, useState } from "react";

import { agentStream, wbApi } from "../wbApi";
import type { AgentEvent, AgentMessage, AgentSession, ScreenProps } from "../wbTypes";
import { CARD, ScreenShell, WbBadge, WbButton, WbEmpty, WbError, errText, fmtTime } from "../ui";

interface SessionRow {
  id: string;
  title: string;
  updated_at: string;
  turns: number;
}

function ToolCalls({ calls }: { calls: NonNullable<AgentMessage["tool_calls"]> }) {
  if (!calls?.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {calls.map((c, i) => (
        <span
          key={`${c.tool}-${i}`}
          className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] ${
            c.ok ? "border-[#2c5a45] bg-[#10281f] text-[#7ce8b4]" : "border-[#5c2f2c] bg-[#2a1513] text-[#ff8b82]"
          }`}
          title={JSON.stringify(c.summary)}
        >
          {c.ok ? "✓" : "✗"} {c.tool} <span className="text-[#5f6f67]">{c.ms}ms</span>
        </span>
      ))}
    </div>
  );
}

function MessageBlock({
  msg,
  navigate,
}: {
  msg: AgentMessage;
  navigate: ScreenProps["navigate"];
}) {
  if (msg.role === "user") {
    return (
      <div className="flex gap-2.5">
        <span className="shrink-0 font-mono text-sm font-semibold text-[#c9f25c]">›</span>
        <div className="min-w-0 whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[#e8efe9]">
          {msg.content}
        </div>
      </div>
    );
  }
  return (
    <div className={`${CARD} p-3.5`}>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <WbBadge tone="lime">AGENT</WbBadge>
        {msg.intent_label && <WbBadge tone="accent">{msg.intent_label}</WbBadge>}
        {typeof msg.confidence === "number" && msg.confidence > 0 && (
          <WbBadge>置信度 {Math.round(msg.confidence * 100)}%</WbBadge>
        )}
        {msg.source && <WbBadge>{msg.source}</WbBadge>}
        {msg.project_id && <WbBadge tone="ok">项目 {msg.project_id}</WbBadge>}
      </div>
      <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[#dfe9e3]">{msg.content}</div>
      {msg.tool_calls && <ToolCalls calls={msg.tool_calls} />}
      {msg.citations && msg.citations.length > 0 && (
        <div className="mt-2.5 border-t border-[#1f2b25] pt-2">
          <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">参考来源</div>
          <ul className="flex flex-col gap-1">
            {msg.citations.map((c, i) => (
              <li key={`${c.url}-${i}`} className="truncate text-[11px]">
                <a href={c.url} target="_blank" rel="noreferrer" className="text-[#7ce8b4] hover:underline">
                  {i + 1}. {c.title || c.url}
                </a>
                {c.source && <span className="ml-1.5 font-mono text-[10px] text-[#5f6f67]">{c.source}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {msg.suggested_tools && msg.suggested_tools.length > 0 && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[10px] text-[#5f6f67]">建议工具</span>
          {msg.suggested_tools.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => navigate("tool", { name: t })}
              className="rounded border border-[#2b3a31] bg-[#17211c] px-1.5 py-0.5 font-mono text-[10px] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
            >
              {t}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function AgentScreen({ params, navigate, notify }: ScreenProps) {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [sid, setSid] = useState<string | undefined>(params.session_id);
  const [session, setSession] = useState<AgentSession | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [stages, setStages] = useState<AgentEvent[]>([]);
  const [liveAnswer, setLiveAnswer] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const sidRef = useRef<string | undefined>(params.session_id);
  const streamingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const lastNonce = useRef<string>("");
  const aliveRef = useRef(true);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const refreshSessions = useCallback(() => {
    wbApi
      .agentSessions()
      .then((r) => {
        if (aliveRef.current) setSessions(r.sessions || []);
      })
      .catch(() => undefined);
  }, []);

  const loadSession = useCallback(async (id: string) => {
    try {
      const s = await wbApi.agentSession(id);
      if (aliveRef.current) {
        setSession(s);
        setLoadError("");
      }
    } catch (e) {
      if (aliveRef.current) setLoadError(errText(e));
    }
  }, []);

  useEffect(() => {
    aliveRef.current = true;
    refreshSessions();
    if (sidRef.current) void loadSession(sidRef.current);
    return () => {
      aliveRef.current = false;
      abortRef.current?.abort();
    };
  }, [loadSession, refreshSessions]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [session, stages, liveAnswer, pending]);

  const send = useCallback(
    async (text: string) => {
      const clean = text.trim();
      if (!clean || streamingRef.current) return;
      streamingRef.current = true;
      setStreaming(true);
      setError("");
      setStages([]);
      setLiveAnswer("");
      setPending(clean);
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const res = await agentStream(
          { session_id: sidRef.current, text: clean, use_web: true, use_llm: true },
          (ev) => {
            if (!aliveRef.current) return;
            if (ev.session_id) {
              sidRef.current = String(ev.session_id);
              setSid(String(ev.session_id));
            }
            if (ev.type === "stage" || ev.type === "tool" || ev.type === "project") {
              setStages((prev) => [...prev, ev]);
            } else if (ev.type === "answer" && typeof ev.content === "string") {
              setLiveAnswer(ev.content);
            }
          },
          ctrl.signal,
        );
        const finalSid = res?.session_id || sidRef.current;
        if (finalSid) {
          sidRef.current = finalSid;
          setSid(finalSid);
          const s = await wbApi.agentSession(finalSid);
          if (aliveRef.current) setSession(s);
        }
        refreshSessions();
      } catch (e) {
        if (!ctrl.signal.aborted && aliveRef.current) setError(errText(e));
      } finally {
        streamingRef.current = false;
        if (aliveRef.current) {
          setStreaming(false);
          setPending("");
          setLiveAnswer("");
          setStages([]);
        }
      }
    },
    [refreshSessions],
  );

  useEffect(() => {
    const nonce = params.nonce ?? params.q ?? "";
    if (!params.q || nonce === lastNonce.current) return;
    lastNonce.current = nonce;
    if (params.session_id && params.session_id !== sidRef.current) {
      sidRef.current = params.session_id;
      setSid(params.session_id);
      setSession(null);
    }
    void send(params.q);
  }, [params.q, params.nonce, params.session_id, send]);

  const startNew = () => {
    abortRef.current?.abort();
    sidRef.current = undefined;
    setSid(undefined);
    setSession(null);
    setError("");
    setLoadError("");
    notify("已切换为新会话，直接在底部命令行输入内容即可", "ok");
  };

  const removeSession = async (id: string) => {
    try {
      await wbApi.deleteSession(id);
      refreshSessions();
      if (id === sidRef.current) startNew();
    } catch (e) {
      notify(errText(e), "err");
    }
  };

  const messages = session?.messages || [];

  return (
    <ScreenShell
      eyebrow="AGENT · 无模板 · 工具驱动"
      title="AI Agent"
      subtitle="规划 → 调用工具 → 证据推理 → 回答；底部命令行直接输入即发送，不加载任何项目模板"
      actions={
        <>
          <WbButton onClick={startNew}>+ 新会话</WbButton>
          <WbButton onClick={() => navigate("reason")}>推理面板</WbButton>
        </>
      }
    >
      <div className="flex h-full min-h-0 flex-col gap-3">
        {sessions.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">会话</span>
            {sessions.slice(0, 12).map((s) => (
              <span
                key={s.id}
                className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                  s.id === sid
                    ? "border-[#4a5a2a] bg-[#1f2a12] text-[#c9f25c]"
                    : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6]"
                }`}
              >
                <button
                  type="button"
                  className="max-w-[180px] truncate hover:text-[#e8efe9]"
                  title={`${s.title} · ${fmtTime(s.updated_at)}`}
                  onClick={() => {
                    sidRef.current = s.id;
                    setSid(s.id);
                    void loadSession(s.id);
                  }}
                >
                  {s.title || "未命名"}
                </button>
                <button
                  type="button"
                  className="text-[#5f6f67] hover:text-[#ff8b82]"
                  title="删除会话"
                  onClick={() => void removeSession(s.id)}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        {loadError && <WbError error={loadError} />}

        <div className="scroll-slim flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
          {messages.length === 0 && !streaming && (
            <WbEmpty
              title="还没有对话"
              hint="在底部命令行输入问题，例如：LED 限流电阻怎么算 · 对比 C8734 和 C14877 · 帮我做一个 4 层 STM32 控制板"
            />
          )}
          {messages.map((m, i) => (
            <MessageBlock key={`${m.ts || ""}-${i}`} msg={m} navigate={navigate} />
          ))}

          {streaming && (
            <div className={`${CARD} p-3.5`}>
              {pending && (
                <div className="mb-3 flex gap-2.5">
                  <span className="shrink-0 font-mono text-sm font-semibold text-[#c9f25c]">›</span>
                  <div className="min-w-0 whitespace-pre-wrap break-words text-[13px] text-[#e8efe9]">{pending}</div>
                </div>
              )}
              <div className="flex flex-col gap-1">
                {stages.map((ev, i) => {
                  if (ev.type === "stage") {
                    return (
                      <div key={i} className="flex items-center gap-2 font-mono text-[11px]">
                        <span className={ev.status === "done" ? "text-[#7ce8b4]" : "text-[#c9f25c]"}>
                          {ev.status === "done" ? "✓" : "▸"}
                        </span>
                        <span className="text-[#b9c7bf]">{ev.label || ev.stage}</span>
                        {ev.detail && <span className="truncate text-[#5f6f67]">{ev.detail}</span>}
                        {typeof ev.ms === "number" && <span className="text-[#5f6f67]">{ev.ms}ms</span>}
                      </div>
                    );
                  }
                  if (ev.type === "tool") {
                    return (
                      <div key={i} className="flex items-center gap-2 font-mono text-[11px]">
                        <span className={ev.ok ? "text-[#7ce8b4]" : "text-[#ff8b82]"}>{ev.ok ? "✓" : "✗"}</span>
                        <span className="text-[#9fb0a6]">{ev.tool}</span>
                        <span className="text-[#5f6f67]">{ev.ms}ms</span>
                      </div>
                    );
                  }
                  return (
                    <div key={i} className="flex items-center gap-2 font-mono text-[11px] text-[#7ce8b4]">
                      <span>◆</span>
                      <span>已创建项目 {String(ev.project_id || "")}</span>
                    </div>
                  );
                })}
                {liveAnswer && (
                  <div className="mt-2 whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[#dfe9e3]">
                    {liveAnswer}
                  </div>
                )}
                {!liveAnswer && (
                  <div className="mt-1 flex items-center gap-2 font-mono text-[11px] text-[#c9f25c]">
                    <span className="h-1.5 w-1.5 animate-soft-pulse rounded-full bg-[#c9f25c]" />
                    推理中…
                  </div>
                )}
              </div>
            </div>
          )}
          {error && <WbError error={error} />}
          <div ref={bottomRef} />
        </div>
      </div>
    </ScreenShell>
  );
}
