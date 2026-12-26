import { useCallback, useEffect, useRef, useState } from "react";

import { fmtNum, wbApi } from "../wbApi";
import type { ReasonResult, ScreenProps } from "../wbTypes";
import { CARD, INPUT, JsonBlock, Section, ScreenShell, WbBadge, WbButton, WbError, WbEmpty, WbGateNotice, errText } from "../ui";

function ListBlock({ title, items, tone = "default" }: { title: string; items: string[]; tone?: "default" | "warn" }) {
  if (!items?.length) return null;
  return (
    <div>
      <div className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">{title}</div>
      <ul className="flex flex-col gap-1">
        {items.map((it, i) => (
          <li key={i} className={`flex gap-2 text-xs leading-relaxed ${tone === "warn" ? "text-[#f5c26b]" : "text-[#c8d4cd]"}`}>
            <span className="shrink-0 font-mono text-[#5f6f67]">{String(i + 1).padStart(2, "0")}</span>
            <span className="min-w-0 break-words">{it}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ReasonScreen({ params, navigate, notify, gateLocked }: ScreenProps) {
  const [q, setQ] = useState(params.q ?? "");
  const [useWeb, setUseWeb] = useState(true);
  const [useLlm, setUseLlm] = useState(true);
  const [depth, setDepth] = useState("auto");
  const [result, setResult] = useState<ReasonResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const lastNonce = useRef("");
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const run = useCallback(
    async (text: string, opts?: { web?: boolean; llm?: boolean; depth?: string }) => {
      const query = text.trim();
      if (!query) return;
      if (gateLocked) {
        notify("未配置 API Key：推理面板已被锁定（403 api_key_required）", "err");
        return;
      }
      setLoading(true);
      setError("");
      setElapsed(0);
      const started = Date.now();
      const timer = window.setInterval(() => {
        if (aliveRef.current) setElapsed(Date.now() - started);
      }, 200);
      try {
        const res = await wbApi.reason(query, {
          use_web: opts?.web ?? useWeb,
          use_llm: opts?.llm ?? useLlm,
          depth: opts?.depth ?? depth,
        });
        if (aliveRef.current) setResult(res);
        notify(`推理完成 · ${res.intent_label} · ${res.source}${res.cached ? "（缓存）" : ""}`, "ok");
      } catch (e) {
        if (aliveRef.current) setError(errText(e));
      } finally {
        window.clearInterval(timer);
        if (aliveRef.current) setLoading(false);
      }
    },
    [useWeb, useLlm, depth, notify, gateLocked],
  );

  useEffect(() => {
    const nonce = params.nonce ?? params.q ?? "";
    if (!params.q || nonce === lastNonce.current) return;
    lastNonce.current = nonce;
    setQ(params.q);
    void run(params.q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.q, params.nonce]);

  const answer = result?.answer;
  const evidence = result?.evidence;

  return (
    <ScreenShell
      eyebrow="REASON · 推理与证据"
      title="推理面板"
      subtitle="本地确定性分析 + 计算器 + 立创元件库 + 联网检索 + LLM 综合，带结果缓存与自检"
      actions={<WbButton onClick={() => navigate("home")}>首页</WbButton>}
    >
      <div className="flex flex-col gap-3">
        {gateLocked && (
          <WbGateNotice hint="推理面板（本地计算器 / 元件库 / 联网 / LLM 综合）已被锁定：配置 API Key 后才能使用。" />
        )}
        <div className={`${CARD} p-3`}>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className={`${INPUT} min-w-[240px] flex-1`}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void run(q);
              }}
              placeholder="例如：LED 限流电阻怎么算 · 3.3V 供电的 STM32 最小系统选型 · 对比 C8734 和 C14877"
              aria-label="reason query"
            />
            <select className={INPUT} value={depth} onChange={(e) => setDepth(e.target.value)} aria-label="depth">
              <option value="auto">自动深度</option>
              <option value="fast">快速（本地+缓存）</option>
              <option value="deep">深度（联网+LLM）</option>
            </select>
            <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#9fb0a6]">
              <input type="checkbox" checked={useWeb} onChange={(e) => setUseWeb(e.target.checked)} /> 联网
            </label>
            <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#9fb0a6]">
              <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> LLM
            </label>
            <WbButton variant="primary" onClick={() => void run(q)} disabled={loading || !q.trim() || gateLocked}>
              {gateLocked ? "🔒 需先配置 API Key" : loading ? `推理中 ${(elapsed / 1000).toFixed(1)}s` : "开始推理"}
            </WbButton>
          </div>
        </div>

        {error && <WbError error={error} />}
        {loading && !result && (
          <div className="flex items-center gap-2 font-mono text-xs text-[#8a9a91]">
            <span className="h-2 w-2 animate-soft-pulse rounded-full bg-[#c9f25c]" />
            正在收集证据并推理… {(elapsed / 1000).toFixed(1)}s
          </div>
        )}
        {!loading && !result && !error && (
          <WbEmpty title="输入一个硬件问题开始推理" hint="本地分析 → 计算器 / 元件库 / 联网 → LLM 综合 → 自检" />
        )}

        {result && answer && (
          <>
            <div className={`${CARD} p-4`}>
              <div className="flex flex-wrap items-center gap-2">
                <WbBadge tone="lime">{result.intent_label || result.intent}</WbBadge>
                <WbBadge tone={result.source.includes("llm") ? "ok" : "accent"}>{result.source}</WbBadge>
                {result.cached && <WbBadge tone="warn">缓存命中</WbBadge>}
                <span className="font-mono text-[10px] text-[#5f6f67]">
                  置信度 {Math.round((answer.confidence || 0) * 100)}%
                </span>
                <div className="h-1.5 w-24 overflow-hidden rounded-full bg-[#1a241f]">
                  <div
                    className="h-full rounded-full bg-[#7ce8b4]"
                    style={{ width: `${Math.min(100, Math.round((answer.confidence || 0) * 100))}%` }}
                  />
                </div>
              </div>
              <div className="mt-3 whitespace-pre-wrap break-words text-sm leading-relaxed text-[#e8efe9]">
                {answer.summary}
              </div>
              {result.analysis?.parts && result.analysis.parts.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">识别到的元件/型号</span>
                  {result.analysis.parts.map((p) => (
                    <WbBadge key={p} tone="accent">
                      {p}
                    </WbBadge>
                  ))}
                </div>
              )}
            </div>

            <div className="grid gap-3 lg:grid-cols-2">
              <Section title="要点">
                <div className="flex flex-col gap-3">
                  <ListBlock title="需求" items={answer.requirements || []} />
                  <ListBlock title="约束" items={answer.constraints || []} />
                </div>
              </Section>
              <Section title="风险与下一步">
                <div className="flex flex-col gap-3">
                  <ListBlock title="风险" items={answer.risks || []} tone="warn" />
                  <ListBlock title="下一步" items={answer.next_actions || []} />
                </div>
              </Section>
            </div>

            {answer.suggested_tools && answer.suggested_tools.length > 0 && (
              <Section title="建议工具">
                <div className="flex flex-wrap gap-1.5">
                  {answer.suggested_tools.map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => navigate("tool", { name: t })}
                      className="rounded border border-[#2b3a31] bg-[#17211c] px-2 py-0.5 font-mono text-[11px] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
                    >
                      {t} →
                    </button>
                  ))}
                </div>
              </Section>
            )}

            {evidence && evidence.calculators && evidence.calculators.length > 0 && (
              <Section title="计算器结果" extra={<WbBadge>{evidence.calculators.length} 项</WbBadge>}>
                <div className="grid gap-2 md:grid-cols-2">
                  {evidence.calculators.map((c, i) => (
                    <div key={`${c.tool}-${i}`} className="rounded-md border border-[#2b3a31] bg-[#0f1613] p-2.5">
                      <div className="mb-1.5 flex items-center justify-between">
                        <span className="font-mono text-[11px] text-[#7ce8b4]">{c.tool}</span>
                        <WbButton onClick={() => navigate("tool", { name: c.tool })}>打开 →</WbButton>
                      </div>
                      <JsonBlock value={c.result} maxH="200px" />
                    </div>
                  ))}
                </div>
              </Section>
            )}

            {evidence && evidence.catalog && evidence.catalog.length > 0 && (
              <Section title="立创元件证据" extra={<WbBadge>{evidence.catalog.length} 条</WbBadge>}>
                <div className="scroll-slim overflow-x-auto">
                  <table className="w-full min-w-[640px] border-collapse text-left">
                    <thead>
                      <tr className="border-b border-[#243129] font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                        <th className="py-1.5 pr-3">料号</th>
                        <th className="py-1.5 pr-3">型号</th>
                        <th className="py-1.5 pr-3">品牌</th>
                        <th className="py-1.5 pr-3">封装</th>
                        <th className="py-1.5 pr-3 text-right">库存</th>
                        <th className="py-1.5 text-right">单价</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evidence.catalog.map((p) => (
                        <tr
                          key={p.code}
                          className="cursor-pointer border-b border-[#1a241f] hover:bg-[#17211c]"
                          onClick={() => navigate("part", { code: p.code })}
                        >
                          <td className="py-1.5 pr-3 font-mono text-[11px] text-[#7ce8b4]">{p.code}</td>
                          <td className="py-1.5 pr-3 font-mono text-[11px] text-[#e8efe9]">{p.mpn}</td>
                          <td className="py-1.5 pr-3 text-[11px] text-[#b9c7bf]">{p.brand}</td>
                          <td className="py-1.5 pr-3 font-mono text-[11px] text-[#9fb0a6]">{p.package}</td>
                          <td className="py-1.5 pr-3 text-right font-mono text-[11px] text-[#c8d4cd]">{fmtNum(p.stock)}</td>
                          <td className="py-1.5 text-right font-mono text-[11px] text-[#c8d4cd]">{p.price ? `¥${p.price}` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Section>
            )}

            {evidence && evidence.web && evidence.web.length > 0 && (
              <Section title="联网证据" extra={<WbBadge>{evidence.web.length} 条</WbBadge>}>
                <ul className="flex flex-col gap-2">
                  {evidence.web.map((c, i) => (
                    <li key={`${c.url}-${i}`} className="min-w-0">
                      <a href={c.url} target="_blank" rel="noreferrer" className="text-xs text-[#7ce8b4] hover:underline">
                        {i + 1}. {c.title || c.url}
                      </a>
                      {c.source && <span className="ml-1.5 font-mono text-[10px] text-[#5f6f67]">{c.source}</span>}
                      {c.snippet && <div className="mt-0.5 line-clamp-2 text-[11px] text-[#8a9a91]">{c.snippet}</div>}
                    </li>
                  ))}
                </ul>
              </Section>
            )}

            {evidence && evidence.errors && evidence.errors.length > 0 && (
              <div className="rounded border border-[#5a4a26] bg-[#2a2114] px-3 py-2 font-mono text-[11px] text-[#f5c26b]">
                {evidence.errors.map((e, i) => (
                  <div key={i}>! {e}</div>
                ))}
              </div>
            )}

            {result.timings_ms && Object.keys(result.timings_ms).length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(result.timings_ms).map(([k, v]) => (
                  <WbBadge key={k}>
                    {k}: {typeof v === "number" ? `${Math.round(v)}ms` : String(v)}
                  </WbBadge>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </ScreenShell>
  );
}
