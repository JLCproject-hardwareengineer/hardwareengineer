import { useEffect, useState } from "react";

import { fmtBytes, fmtNum, wbApi, type CatalogPart } from "@/routes/workbench/wbApi";
import { CatalogDownloadCard } from "./CatalogDownloadCard";
import type { CartLine } from "./types";

export function ChipBrowser({
  cart,
  onAdd,
}: {
  cart: CartLine[];
  onAdd: (code: string) => void;
}) {
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [stats, setStats] = useState<{ total: number; coverage_pct?: number; largest_shard_bytes: number; rss_bytes: number } | null>(null);
  const [items, setItems] = useState<CatalogPart[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<CatalogPart | null>(null);
  const [live, setLive] = useState<{ stock: number; price: number; mpn: string; brand: string; url: string } | null>(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const limit = 24;

  useEffect(() => {
    wbApi.catalogStats().then(setStats).catch(() => undefined);
  }, [refreshTick]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    wbApi
      .catalogSearch({ q, limit, offset })
      .then((r) => {
        if (!alive) return;
        setItems(r.items);
        setTotal(r.total);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [q, offset, refreshTick]);

  const inspect = async (p: CatalogPart) => {
    setSelected(p);
    setLive(null);
    setLiveLoading(true);
    try {
      const r = await wbApi.jlcPart(p.code);
      if (r.ok && r.part) setLive(r.part);
    } catch {
      /* keep catalog data */
    } finally {
      setLiveLoading(false);
    }
  };

  const cartCodes = new Set(cart.map((c) => c.code));

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="hub-chips">
      <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-[#1d2a23] px-4 py-3 md:px-7">
        <div className="relative min-w-[240px] flex-1">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#c9f25c]">›</span>
          <input
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOffset(0);
            }}
            placeholder="查询任意芯片：型号 / 立创料号 / 品牌 / 封装 / 描述…"
            aria-label="芯片库查询"
            data-testid="hub-chip-search"
            className="h-10 w-full rounded-md border border-[#26362d] bg-[#0a0f0c] pl-7 pr-3 font-mono text-[13px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54] focus:border-[#c9f25c]"
          />
        </div>
        {stats && (
          <div className="flex shrink-0 items-center gap-3 font-mono text-[10.5px] text-[#8a9a91]">
            <span>
              收录 <span className="text-[#c9f25c]">{fmtNum(stats.total)}</span> 颗
            </span>
            {stats.coverage_pct !== undefined && <span>覆盖 {stats.coverage_pct}%</span>}
            <span className="hidden lg:inline">最大分片 {fmtBytes(stats.largest_shard_bytes)}</span>
            <span className="hidden lg:inline">内存 {fmtBytes(stats.rss_bytes)}</span>
          </div>
        )}
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-7">
        <div className="mx-auto max-w-[1200px]">
          <CatalogDownloadCard onInstalled={() => setRefreshTick((t) => t + 1)} />
          <div className="mb-3 flex items-center justify-between text-[11px] text-[#8a9a91]">
            <span data-testid="hub-chip-count">
              {q ? `“${q}” 命中 ${fmtNum(total)}` : `全部 ${fmtNum(total)} 颗芯片 · 可逐页浏览`}
            </span>
            <span className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((o) => Math.max(0, o - limit))}
                className="rounded border border-[#2b3a31] px-2 py-1 text-[10px] disabled:opacity-40"
              >
                ← 上一页
              </button>
              <span className="font-mono">第 {Math.floor(offset / limit) + 1} 页</span>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset((o) => o + limit)}
                className="rounded border border-[#2b3a31] px-2 py-1 text-[10px] disabled:opacity-40"
              >
                下一页 →
              </button>
            </span>
          </div>

          {error && <div className="mb-3 rounded border border-[#7a3529] bg-[#241310] px-3 py-2 text-[11px] text-[#ff8b82]">✗ {error}</div>}
          {loading && <div className="py-10 text-center font-mono text-[12px] text-[#c9f25c]">读取立创元件库…</div>}

          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4" data-testid="hub-chip-grid">
            {items.map((p) => (
              <button
                key={p.code}
                type="button"
                onClick={() => void inspect(p)}
                className={`flex flex-col gap-1 rounded-lg border px-3 py-2.5 text-left transition ${
                  selected?.code === p.code
                    ? "border-[#c9f25c] bg-[#142019]"
                    : "border-[#223129] bg-[#0f1512] hover:border-[#3f7a5f]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[12.5px] font-semibold text-[#c9f25c]">{p.code}</span>
                  <span className="font-mono text-[10px] text-[#7ce8b4]">¥{p.price}</span>
                </div>
                <div className="truncate font-mono text-[11.5px] text-[#eef4ef]" title={p.mpn}>
                  {p.mpn || "—"}
                </div>
                <div className="truncate text-[10.5px] text-[#8a9a91]">
                  {(p.brand || "—")} · {(p.package || "—")}
                </div>
                <div className="flex items-center justify-between text-[10px] text-[#5f6f67]">
                  <span className="truncate max-w-[70%]" title={p.category}>
                    {p.category || "—"}
                  </span>
                  <span>库存 {fmtNum(p.stock)}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>

      {selected && (
        <div className="shrink-0 border-t border-[#2b3a31] bg-[#101814] px-4 py-3 md:px-7" data-testid="hub-chip-detail">
          <div className="mx-auto flex max-w-[1200px] flex-wrap items-center gap-4">
            <div className="min-w-[200px] flex-1">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[13px] font-semibold text-[#c9f25c]">{selected.code}</span>
                <span className="font-mono text-[12px] text-[#eef4ef]">{selected.mpn}</span>
                <span className="text-[10px] text-[#8a9a91]">{selected.brand} · {selected.package}</span>
              </div>
              <div className="mt-1 truncate text-[11px] text-[#8a9a91]">{selected.description || selected.category}</div>
            </div>
            <div className="font-mono text-[11px] text-[#9fb0a6]">
              {liveLoading ? (
                <span className="text-[#c9f25c]">实时查询嘉立创…</span>
              ) : live ? (
                <>
                  实时库存 <span className="text-[#7ce8b4]">{fmtNum(live.stock)}</span> · 实时价 <span className="text-[#c9f25c]">¥{live.price}</span>
                </>
              ) : (
                <>库内价 ¥{selected.price} · 库存 {fmtNum(selected.stock)}</>
              )}
            </div>
            <button
              type="button"
              onClick={() => onAdd(selected.code)}
              disabled={cartCodes.has(selected.code)}
              data-testid="hub-chip-add"
              className="rounded bg-[#c9f25c] px-3 py-1.5 text-[11px] font-semibold text-[#0b0e0c] disabled:opacity-40"
            >
              {cartCodes.has(selected.code) ? "已在下单清单" : "+ 加入下单清单"}
            </button>
            {live?.url && (
              <a href={live.url} target="_blank" rel="noreferrer" className="text-[11px] text-[#8a9a91] hover:text-[#c9f25c]">
                立创详情 ↗
              </a>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
