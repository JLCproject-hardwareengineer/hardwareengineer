import { useCallback, useEffect, useRef, useState } from "react";

import { FEATURE_STEPS } from "./steps";
import type { FlowContext, StepOutput } from "./types";

interface StepRecord {
  input: string;
  output?: StepOutput;
  error?: string;
  ms?: number;
}

export function CuiFlow({
  onCodes,
  onGoOrder,
}: {
  onCodes: (codes: string[]) => void;
  onGoOrder: () => void;
}) {
  const [records, setRecords] = useState<Record<string, StepRecord>>({});
  const [cursor, setCursor] = useState(0);
  const [busy, setBusy] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const ctxRef = useRef<FlowContext>({ prompt: "", flowId: "", netlist: "" });
  const activeRef = useRef<HTMLTextAreaElement | null>(null);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!busy) activeRef.current?.focus();
  }, [cursor, busy]);

  const draft = (id: string) => drafts[id] ?? records[id]?.input ?? "";
  const setDraft = (id: string, value: string) => setDrafts((d) => ({ ...d, [id]: value }));

  const generate = useCallback(
    async (index: number, override?: string) => {
      const step = FEATURE_STEPS[index];
      if (!step || busy) return;
      const input = override !== undefined ? override : draft(step.id);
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
        if (out.codes?.length) onCodes(out.codes);
        setRecords((r) => ({
          ...r,
          [step.id]: { input, output: out, ms: Math.round(performance.now() - t0) },
        }));
        setCursor(Math.min(FEATURE_STEPS.length - 1, index + 1));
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
    [busy, drafts, onCodes],
  );

  const reset = () => {
    ctxRef.current = { prompt: "", flowId: "", netlist: "" };
    setRecords({});
    setDrafts({});
    setCursor(0);
    setBusy(false);
  };

  const doneCount = FEATURE_STEPS.filter((s) => records[s.id]?.output).length;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[#1d2a23] px-4 py-2.5 md:px-7">
        <div className="flex items-center gap-2 text-[11px] text-[#8a9a91]">
          <span className="text-[#c9f25c]">CUI</span>
          <span>逐功能方框输入 · 输入完成即生成 · 自动进入下一个</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10px] text-[#8a9a91]">
            <span className="text-[#c9f25c]">{doneCount}</span> / {FEATURE_STEPS.length}
          </span>
          <button
            type="button"
            onClick={reset}
            data-testid="hub-reset"
            className="rounded border border-[#2b3a31] bg-[#131c18] px-2.5 py-1 text-[10px] text-[#b9c7bf] hover:border-[#3f7a5f]"
          >
            重新开始
          </button>
          <button
            type="button"
            onClick={onGoOrder}
            data-testid="hub-go-order"
            className="rounded bg-[#c9f25c] px-2.5 py-1 text-[10px] font-semibold text-[#0b0e0c] hover:bg-[#d7fa72]"
          >
            下单界面 →
          </button>
        </div>
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-7" data-testid="hub-flow">
        <div className="mx-auto flex max-w-[920px] flex-col gap-4">
          {FEATURE_STEPS.map((step, i) => {
            const rec = records[step.id];
            const state = rec?.output ? "done" : i === cursor ? "active" : "locked";
            const isGenerating = busy && i === cursor && !rec;

            if (state === "locked") {
              return (
                <div
                  key={step.id}
                  data-testid={`hub-box-${step.id}`}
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
                data-testid={`hub-box-${step.id}`}
                data-state={state}
                className={`rounded-lg border transition-colors ${
                  state === "active"
                    ? "border-[#3f7a5f] bg-[#101814] shadow-[0_0_0_1px_rgba(201,242,92,0.08)]"
                    : "border-[#223129] bg-[#0f1512]"
                }`}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[#1d2a23] px-4 py-2.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="text-[10px] font-semibold tracking-[0.1em] text-[#c9f25c]">{step.tag}</span>
                    <span className="text-[13px] font-semibold text-[#eef4ef]">{step.title}</span>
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

                <div className="px-4 py-3.5">
                  <p className="text-[11.5px] leading-relaxed text-[#8a9a91]">{step.hint}</p>

                  {state === "done" && rec?.output ? (
                    <>
                      <div className="mt-2.5 text-[11.5px] text-[#b9c7bf]" data-testid={`hub-input-${step.id}`}>
                        <span className="text-[#c9f25c]">› </span>
                        {rec.input.trim() ? rec.input.split("\n")[0] : "(使用默认 / 上下文)"}
                      </div>
                      <pre
                        className="scroll-slim mt-2.5 max-h-[280px] overflow-auto rounded-md border border-[#1d2a23] bg-[#0a0f0c] p-3.5 text-[11.5px] leading-[1.65] text-[#dfe9e3] whitespace-pre-wrap break-words"
                        data-testid={`hub-output-${step.id}`}
                      >
                        {rec.output.lines.join("\n")}
                      </pre>
                      <div className="mt-2.5 flex items-center gap-3 text-[10.5px]">
                        <button type="button" onClick={() => void generate(i, rec.input)} className="text-[#8a9a91] hover:text-[#c9f25c]">
                          重新生成
                        </button>
                        <button type="button" onClick={() => setCursor(i)} className="text-[#8a9a91] hover:text-[#c9f25c]">
                          编辑
                        </button>
                        {i + 1 < FEATURE_STEPS.length && (
                          <button type="button" onClick={() => setCursor(i + 1)} className="ml-auto text-[#c9f25c] hover:underline">
                            下一步 →
                          </button>
                        )}
                        {i === FEATURE_STEPS.length - 1 && (
                          <button type="button" onClick={onGoOrder} className="ml-auto text-[#c9f25c] hover:underline">
                            查看下单界面 →
                          </button>
                        )}
                      </div>
                    </>
                  ) : (
                    <>
                      <div
                        className={`mt-3 flex items-start gap-2.5 rounded-md border bg-[#0a0f0c] px-3.5 py-3 ${
                          isGenerating ? "border-[#3f7a5f]" : "border-[#26362d] focus-within:border-[#c9f25c]"
                        }`}
                      >
                        <span className="mt-[1px] text-[15px] font-semibold text-[#c9f25c]">›</span>
                        <textarea
                          ref={state === "active" ? activeRef : undefined}
                          value={draft(step.id)}
                          disabled={busy}
                          rows={step.id === "sim" ? 10 : 5}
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
                          data-testid={`hub-input-${step.id}`}
                          className="min-h-[110px] w-full resize-y bg-transparent font-mono text-[13px] leading-[1.7] text-[#eef4ef] outline-none placeholder:text-[#4d5c54]"
                        />
                      </div>

                      {rec?.error && (
                        <div className="mt-2.5 rounded border border-[#7a3529] bg-[#241310] px-3 py-2 text-[11.5px] text-[#ff8b82]" data-testid={`hub-error-${step.id}`}>
                          ✗ {rec.error}
                        </div>
                      )}

                      <div className="mt-3 flex items-center gap-2.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void generate(i)}
                          data-testid={`hub-generate-${step.id}`}
                          className="inline-flex h-8 items-center gap-1.5 rounded-md bg-[#c9f25c] px-3.5 text-[11.5px] font-semibold text-[#0b0e0c] transition hover:bg-[#d7fa72] disabled:opacity-50"
                        >
                          {isGenerating ? "生成中…" : "开始生成 ↵"}
                        </button>
                        {step.example && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => setDraft(step.id, step.example!)}
                            data-testid={`hub-example-${step.id}`}
                            className="inline-flex h-8 items-center rounded-md border border-[#2b3a31] bg-[#131c18] px-3 text-[10.5px] text-[#8a9a91] hover:border-[#3f7a5f] hover:text-[#eef4ef] disabled:opacity-50"
                          >
                            填入示例
                          </button>
                        )}
                        <span className="text-[10.5px] text-[#5f6f67]">Ctrl+Enter 生成</span>
                      </div>
                    </>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      </div>
    </div>
  );
}
