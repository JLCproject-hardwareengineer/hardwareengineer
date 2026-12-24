import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { FEATURE_STEPS, type FlowContext, type StepOutput } from "./steps";

type StepState = "done" | "active" | "locked";

interface StepRecord {
  input: string;
  output?: StepOutput;
  error?: string;
  ms?: number;
}

export function OpenCodePage() {
  const [records, setRecords] = useState<Record<string, StepRecord>>({});
  const [cursor, setCursor] = useState(0);
  const [busy, setBusy] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const ctxRef = useRef<FlowContext>({ prompt: "", flowId: "", netlist: "" });
  const activeRef = useRef<HTMLInputElement | null>(null);
  const activeAreaRef = useRef<HTMLTextAreaElement | null>(null);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!busy) (activeRef.current ?? activeAreaRef.current)?.focus();
  }, [cursor, busy]);

  const draft = (id: string, fallback: string) => drafts[id] ?? records[id]?.input ?? fallback;
  const setDraft = (id: string, value: string) => setDrafts((d) => ({ ...d, [id]: value }));

  const generate = useCallback(
    async (index: number, override?: string) => {
      const step = FEATURE_STEPS[index];
      if (!step || busy) return;
      const input = override !== undefined ? override : draft(step.id, "");
      setDrafts((d) => ({ ...d, [step.id]: input }));
      setBusy(true);
      setRecords((r) => {
        const next = { ...r };
        delete next[step.id];
        return next;
      });
      const t0 = performance.now();
      try {
        const out = await step.run(input, ctxRef.current);
        if (!aliveRef.current) return;
        if (out.patch) ctxRef.current = { ...ctxRef.current, ...out.patch };
        setRecords((r) => ({
          ...r,
          [step.id]: { input, output: out, ms: Math.round(performance.now() - t0) },
        }));
        setCursor(Math.min(FEATURE_STEPS.length, index + 1));
      } catch (e) {
        if (!aliveRef.current) return;
        setRecords((r) => ({
          ...r,
          [step.id]: { input, error: e instanceof Error ? e.message : String(e), ms: Math.round(performance.now() - t0) },
        }));
      } finally {
        if (aliveRef.current) setBusy(false);
      }
    },
    [busy, drafts, records],
  );

  const reset = () => {
    ctxRef.current = { prompt: "", flowId: "", netlist: "" };
    setRecords({});
    setDrafts({});
    setCursor(0);
    setBusy(false);
  };

  const doneCount = FEATURE_STEPS.filter((s) => records[s.id]?.output).length;
  const progress = Math.round((doneCount / FEATURE_STEPS.length) * 100);

  return (
    <div className="flex h-screen min-h-0 flex-col overflow-hidden bg-[#0b0e0c] font-mono text-[#dfe9e3]">
      {/* OpenCode-style top status bar */}
      <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-[#1d2a23] bg-[#0d130f] px-4 md:px-7">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-[#c9f25c] text-[13px] font-bold text-[#0b0e0c]">
            ◈
          </span>
          <span className="truncate text-[12px] font-semibold tracking-[0.12em] text-[#f0f6f1]">OPENCODE</span>
          <span className="hidden text-[11px] text-[#5f6f67] sm:inline">/ hardware-engineer</span>
        </div>

        <div className="flex items-center gap-3 text-[10px] text-[#8a9a91]">
          <span className="hidden md:inline">
            <span className="text-[#c9f25c]">{doneCount}</span> / {FEATURE_STEPS.length} 功能已生成
          </span>
          <div className="hidden h-1 w-24 overflow-hidden rounded-full bg-[#1d2a23] sm:block">
            <div className="h-full rounded-full bg-[#c9f25c] transition-all" style={{ width: `${progress}%` }} />
          </div>
          {busy ? (
            <span className="flex items-center gap-1.5 text-[#c9f25c]">
              <span className="h-1.5 w-1.5 animate-soft-pulse rounded-full bg-[#c9f25c]" />
              GENERATING
            </span>
          ) : (
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-[#7ce8b4]" />
              READY
            </span>
          )}
          <button
            type="button"
            onClick={reset}
            data-testid="oc-reset"
            className="rounded border border-[#2b3a31] bg-[#131c18] px-2 py-1 text-[10px] text-[#b9c7bf] hover:border-[#3f7a5f] hover:text-[#f0f6f1]"
          >
            重新开始
          </button>
          <Link to="/wb" className="hidden rounded px-1.5 py-1 text-[10px] text-[#8a9a91] hover:text-[#c9f25c] sm:inline">
            /wb
          </Link>
          <Link to="/studio" className="hidden rounded px-1.5 py-1 text-[10px] text-[#8a9a91] hover:text-[#c9f25c] sm:inline">
            /studio
          </Link>
        </div>
      </header>

      {/* Sequential boxed input fields */}
      <main className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-7" data-testid="oc-flow">
        <div className="mx-auto flex max-w-[860px] flex-col gap-3">
          {FEATURE_STEPS.map((step, i) => {
            const rec = records[step.id];
            const state: StepState = rec?.output ? "done" : i === cursor ? "active" : "locked";
            const isGenerating = busy && i === cursor && !rec;
            const value = draft(step.id, "");

            if (state === "locked") {
              return (
                <div
                  key={step.id}
                  data-testid={`oc-box-${step.id}`}
                  data-state="locked"
                  className="rounded-lg border border-[#18221d] bg-[#0e1310] px-4 py-3 opacity-50"
                >
                  <div className="flex items-center gap-2 text-[11px] text-[#5f6f67]">
                    <span className="text-[#3d4c44]">{step.tag}</span>
                    <span>{step.title}</span>
                    <span className="ml-auto text-[9px] tracking-[0.08em]">LOCKED</span>
                  </div>
                </div>
              );
            }

            return (
              <section
                key={step.id}
                data-testid={`oc-box-${step.id}`}
                data-state={state}
                className={`rounded-lg border transition-colors ${
                  state === "active"
                    ? "border-[#3f7a5f] bg-[#101814] shadow-[0_0_0_1px_rgba(201,242,92,0.08)]"
                    : "border-[#223129] bg-[#0f1512]"
                }`}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[#1d2a23] px-4 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="text-[10px] font-semibold tracking-[0.1em] text-[#c9f25c]">{step.tag}</span>
                    <span className="text-[12px] font-semibold text-[#eef4ef]">{step.title}</span>
                  </div>
                  <div className="flex shrink-0 items-center gap-2 text-[9px] tracking-[0.08em]">
                    {rec?.ms !== undefined && <span className="text-[#5f6f67]">{rec.ms}ms</span>}
                    {state === "done" ? (
                      <span className="text-[#7ce8b4]">✓ DONE</span>
                    ) : isGenerating ? (
                      <span className="text-[#c9f25c]">… RUNNING</span>
                    ) : (
                      <span className="text-[#c9f25c]">▸ INPUT</span>
                    )}
                  </div>
                </div>

                <div className="px-4 py-3">
                  <p className="text-[11px] leading-relaxed text-[#8a9a91]">{step.hint}</p>

                  {state === "done" && rec?.output ? (
                    <>
                      <div className="mt-2 text-[11px] text-[#b9c7bf]" data-testid={`oc-input-${step.id}`}>
                        <span className="text-[#c9f25c]">› </span>
                        {rec.input.trim() ? rec.input.split("\n")[0] : "(使用默认 / 上下文)"}
                      </div>
                      <pre
                        className="scroll-slim mt-2 max-h-[240px] overflow-auto rounded-md border border-[#1d2a23] bg-[#0a0f0c] p-3 text-[11px] leading-[1.6] text-[#dfe9e3] whitespace-pre-wrap break-words"
                        data-testid={`oc-output-${step.id}`}
                      >
                        {rec.output.lines.join("\n")}
                      </pre>
                      <div className="mt-2 flex items-center gap-3 text-[10px]">
                        <button
                          type="button"
                          onClick={() => void generate(i, rec.input)}
                          className="text-[#8a9a91] hover:text-[#c9f25c]"
                        >
                          重新生成
                        </button>
                        <button
                          type="button"
                          onClick={() => setCursor(i)}
                          className="text-[#8a9a91] hover:text-[#c9f25c]"
                        >
                          编辑输入
                        </button>
                        {i + 1 < FEATURE_STEPS.length && (
                          <button
                            type="button"
                            onClick={() => setCursor(i + 1)}
                            className="ml-auto text-[#c9f25c] hover:underline"
                          >
                            下一步 →
                          </button>
                        )}
                      </div>
                    </>
                  ) : (
                    <>
                      <div
                        className={`mt-2.5 flex items-start gap-2 rounded-md border bg-[#0a0f0c] px-3 py-2 ${
                          isGenerating ? "border-[#3f7a5f]" : "border-[#26362d] focus-within:border-[#c9f25c]"
                        }`}
                      >
                        <span className="mt-[1px] text-[13px] font-semibold text-[#c9f25c]">›</span>
                        {step.multiline ? (
                          <textarea
                            ref={state === "active" ? activeAreaRef : undefined}
                            value={value}
                            disabled={busy}
                            rows={7}
                            spellCheck={false}
                            onChange={(e) => setDraft(step.id, e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                                e.preventDefault();
                                void generate(i);
                              }
                            }}
                            placeholder={step.placeholder}
                            aria-label={`${step.title} 输入`}
                            data-testid={`oc-input-${step.id}`}
                            className="min-h-0 w-full resize-y bg-transparent font-mono text-[12px] leading-relaxed text-[#eef4ef] outline-none placeholder:text-[#4d5c54]"
                          />
                        ) : (
                          <input
                            ref={state === "active" ? activeRef : undefined}
                            value={value}
                            disabled={busy}
                            spellCheck={false}
                            autoComplete="off"
                            onChange={(e) => setDraft(step.id, e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void generate(i);
                              }
                            }}
                            placeholder={step.placeholder}
                            aria-label={`${step.title} 输入`}
                            data-testid={`oc-input-${step.id}`}
                            className="h-7 min-w-0 flex-1 bg-transparent font-mono text-[12px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54]"
                          />
                        )}
                      </div>

                      {rec?.error && (
                        <div className="mt-2 rounded border border-[#7a3529] bg-[#241310] px-3 py-2 text-[11px] text-[#ff8b82]" data-testid={`oc-error-${step.id}`}>
                          ✗ {rec.error}
                        </div>
                      )}

                      <div className="mt-2.5 flex items-center gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void generate(i)}
                          data-testid={`oc-generate-${step.id}`}
                          className="inline-flex h-7 items-center gap-1.5 rounded-md bg-[#c9f25c] px-3 text-[11px] font-semibold text-[#0b0e0c] transition hover:bg-[#d7fa72] disabled:opacity-50"
                        >
                          {isGenerating ? "生成中…" : "生成 ↵"}
                        </button>
                        {step.example && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => setDraft(step.id, step.example!)}
                            data-testid={`oc-example-${step.id}`}
                            className="inline-flex h-7 items-center rounded-md border border-[#2b3a31] bg-[#131c18] px-2.5 text-[10px] text-[#8a9a91] hover:border-[#3f7a5f] hover:text-[#eef4ef] disabled:opacity-50"
                          >
                            填入示例
                          </button>
                        )}
                        {step.multiline && <span className="text-[10px] text-[#5f6f67]">Ctrl+Enter 生成</span>}
                        {!step.multiline && <span className="text-[10px] text-[#5f6f67]">Enter 生成</span>}
                      </div>
                    </>
                  )}
                </div>
              </section>
            );
          })}

          {doneCount === FEATURE_STEPS.length && (
            <div
              data-testid="oc-complete"
              className="rounded-lg border border-[#3f7a5f] bg-[#101c15] px-4 py-3 text-center text-[11px] text-[#7ce8b4]"
            >
              ✓ 全部 {FEATURE_STEPS.length} 个功能已生成完毕 · 点击「重新开始」可再次运行
            </div>
          )}
        </div>
      </main>

      <footer className="flex h-8 shrink-0 items-center justify-between border-t border-[#1d2a23] bg-[#0d130f] px-4 text-[10px] text-[#5f6f67] md:px-7">
        <span>一个功能一个方框 · 输入完成即生成 · 自动进入下一个</span>
        <span>OPENCODE · TYPESCRIPT</span>
      </footer>
    </div>
  );
}
