import { useCallback, useEffect, useRef, useState } from "react";

import { fmtNum, wbApi, type SearchParams } from "../wbApi";
import type { CatalogCategory, CatalogSearchResult, CatalogStats, ScreenProps } from "../wbTypes";
import { CARD, INPUT, Section, ScreenShell, WbBadge, WbButton, WbEmpty, WbError, WbSpinner, errText } from "../ui";

const PAGE = 25;

const SORTS: { id: string; label: string }[] = [
  { id: "relevance", label: "相关度" },
  { id: "stock", label: "库存优先" },
  { id: "price_asc", label: "单价从低到高" },
  { id: "price_desc", label: "单价从高到低" },
  { id: "code", label: "料号顺序" },
];

export function CatalogScreen({ params, navigate, notify }: ScreenProps) {
  const [input, setInput] = useState(params.q ?? "");
  const [category, setCategory] = useState(params.category ?? "");
  const [inStock, setInStock] = useState(false);
  const [official, setOfficial] = useState(false);
  const [sort, setSort] = useState("relevance");
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<CatalogSearchResult | null>(null);
  const [cats, setCats] = useState<CatalogCategory[]>([]);
  const [stats, setStats] = useState<CatalogStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const lastNonce = useRef<string>("");
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    wbApi
      .catalogCategories(24)
      .then((r) => setCats(r.categories || []))
      .catch(() => undefined);
    wbApi
      .catalogStats()
      .then(setStats)
      .catch(() => undefined);
    return () => {
      if (timerRef.current) window.clearInterval(timerRef.current);
    };
  }, []);

  const run = useCallback(
    async (q: string, opts: { category?: string; inStock?: boolean; official?: boolean; sort?: string; offset?: number } = {}) => {
      const nextOffset = opts.offset ?? 0;
      const body: SearchParams = {
        q: q.trim() || undefined,
        category: opts.category || undefined,
        in_stock: opts.inStock || undefined,
        official: opts.official || undefined,
        sort: opts.sort || "relevance",
        limit: PAGE,
        offset: nextOffset,
      };
      if (!body.q && !body.category) {
        notify("请输入关键词或选择分类", "err");
        return;
      }
      setLoading(true);
      setError("");
      setElapsed(0);
      const started = Date.now();
      if (timerRef.current) window.clearInterval(timerRef.current);
      timerRef.current = window.setInterval(() => setElapsed(Date.now() - started), 200);
      try {
        const res = await wbApi.catalogSearch(body);
        setResult(res);
        setOffset(nextOffset);
      } catch (e) {
        setError(errText(e));
      } finally {
        if (timerRef.current) window.clearInterval(timerRef.current);
        setLoading(false);
      }
    },
    [notify],
  );

  useEffect(() => {
    const nonce = params.nonce ?? params.q ?? "";
    if (nonce === lastNonce.current) return;
    lastNonce.current = nonce;
    if (params.q || params.category) {
      const q = params.q ?? "";
      setInput(q);
      setCategory(params.category ?? "");
      void run(q, { category: params.category ?? "", inStock, official, sort, offset: 0 });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.q, params.nonce, params.category]);

  const submit = () => {
    if (!input.trim() && !category) {
      notify("请输入关键词或选择分类", "err");
      return;
    }
    void run(input, { category, inStock, official, sort, offset: 0 });
  };

  return (
    <ScreenShell
      eyebrow="CATALOG · 立创元件库"
      title="元件检索"
      subtitle="分片压缩存储 · 按需解压 · 内存预算 100MB 内 · 关键词流式扫描"
      actions={
        <WbButton onClick={() => navigate("home")}>首页</WbButton>
      }
    >
      <div className="flex flex-col gap-3">
        {stats && (
          <div className={`${CARD} p-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#9fb0a6]">
              <span>
                已收录 <b className="text-[#7ce8b4]">{fmtNum(stats.total)}</b> / {fmtNum(stats.target_total ?? 7742265)} 条立创器件（{(stats.coverage_pct ?? 0).toFixed(1)}%）
              </span>
              <span>
                {stats.shard_count} 个分片 · 最大 {Math.round((stats.largest_shard_bytes ?? 0) / 1048576)} MB · 后台持续扩充中
              </span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded bg-[#1d2821]">
              <div className="h-full rounded bg-[#3f9e72]" style={{ width: `${Math.min(100, stats.coverage_pct ?? 0)}%` }} />
            </div>
          </div>
        )}
        <div className={`${CARD} p-3`}>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className={`${INPUT} min-w-[220px] flex-1`}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") submit();
              }}
              placeholder="型号 / 料号 / 描述，例如 STM32F103C8T6 或 C8734"
              aria-label="catalog query"
            />
            <select className={INPUT} value={category} onChange={(e) => setCategory(e.target.value)} aria-label="category">
              <option value="">全部分类</option>
              {category && !cats.some((c) => c.name === category) && <option value={category}>{category}</option>}
              {cats.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name} ({c.count})
                </option>
              ))}
            </select>
            <select className={INPUT} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="sort">
              {SORTS.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#9fb0a6]">
              <input type="checkbox" checked={inStock} onChange={(e) => setInStock(e.target.checked)} /> 有库存
            </label>
            <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#9fb0a6]">
              <input type="checkbox" checked={official} onChange={(e) => setOfficial(e.target.checked)} /> 官方库
            </label>
            <WbButton variant="primary" onClick={submit} disabled={loading}>
              {loading ? "扫描中…" : "检索"}
            </WbButton>
          </div>
          {cats.length > 0 && !result && (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {cats.map((c) => (
                <button
                  key={c.name}
                  type="button"
                  onClick={() => {
                    setCategory(c.name);
                    void run(input, { category: c.name, inStock, official, sort, offset: 0 });
                  }}
                  className="rounded border border-[#2b3a31] bg-[#17211c] px-1.5 py-0.5 font-mono text-[10px] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
                >
                  {c.name} <span className="text-[#7ce8b4]">{fmtNum(c.count)}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {loading && <WbSpinner label={`正在流式扫描分片… ${(elapsed / 1000).toFixed(1)}s`} />}
        {error && <WbError error={error} onRetry={submit} />}

        {!loading && !result && !error && (
          <WbEmpty title="输入关键词或点击上方分类开始检索" hint="例：/catalog STM32F103C8T6 · /catalog 0.1uF · /part C8734" />
        )}

        {result && !loading && (
          <Section
            title={`结果 · ${fmtNum(result.total)} 条`}
            extra={
              <span className="font-mono text-[10px] text-[#5f6f67]">
                扫描 {result.scanned_blocks} 块 · {result.took_ms} ms · 排序 {result.sort}
              </span>
            }
          >
            {result.items.length === 0 ? (
              <WbEmpty title="没有匹配的元件" hint="尝试更短的关键词，或去掉筛选条件" />
            ) : (
              <div className="scroll-slim overflow-x-auto">
                <table className="w-full min-w-[820px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-[#243129] font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                      <th className="py-1.5 pr-3">料号</th>
                      <th className="py-1.5 pr-3">型号</th>
                      <th className="py-1.5 pr-3">品牌</th>
                      <th className="py-1.5 pr-3">封装</th>
                      <th className="py-1.5 pr-3 text-right">库存</th>
                      <th className="py-1.5 pr-3 text-right">单价</th>
                      <th className="py-1.5">描述</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.items.map((p) => (
                      <tr
                        key={p.code}
                        className="cursor-pointer border-b border-[#1a241f] hover:bg-[#17211c]"
                        onClick={() => navigate("part", { code: p.code })}
                      >
                        <td className="py-1.5 pr-3 font-mono text-xs text-[#7ce8b4]">{p.code}</td>
                        <td className="py-1.5 pr-3 font-mono text-xs text-[#e8efe9]">{p.mpn || "—"}</td>
                        <td className="py-1.5 pr-3 text-xs text-[#b9c7bf]">{p.brand || "—"}</td>
                        <td className="py-1.5 pr-3 font-mono text-[11px] text-[#9fb0a6]">{p.package || "—"}</td>
                        <td className="py-1.5 pr-3 text-right font-mono text-xs text-[#e8efe9]">{fmtNum(p.stock)}</td>
                        <td className="py-1.5 pr-3 text-right font-mono text-xs text-[#e8efe9]">
                          {p.price ? `¥${p.price}` : "—"}
                        </td>
                        <td className="max-w-[320px] truncate py-1.5 text-xs text-[#8a9a91]" title={p.description}>
                          {p.description}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-[10px] text-[#5f6f67]">
                <WbBadge>第 {result.offset + 1}–{result.offset + result.items.length} 条</WbBadge>
                <span>共 {fmtNum(result.total)} 条</span>
              </div>
              <div className="flex items-center gap-2">
                <WbButton
                  disabled={offset <= 0}
                  onClick={() => void run(result.query, { category, inStock, official, sort, offset: Math.max(0, offset - PAGE) })}
                >
                  ← 上一页
                </WbButton>
                <WbButton
                  disabled={offset + PAGE >= result.total}
                  onClick={() => void run(result.query, { category, inStock, official, sort, offset: offset + PAGE })}
                >
                  下一页 →
                </WbButton>
              </div>
            </div>
          </Section>
        )}
      </div>
    </ScreenShell>
  );
}
