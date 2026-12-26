import { useCallback, useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

import { FootprintPreview } from "./FootprintPreview";
import { LibraryPinEditor } from "./LibraryPinEditor";
import { LibrarySyncPanel } from "./LibrarySyncPanel";
import {
  fmtBytes,
  fmtDate,
  fmtPrice,
  fmtStock,
  studioApi,
  type LibraryListResult,
  type LibraryPartDetail,
  type LibraryStats,
  type SyncLogItem,
  type SyncResult,
} from "./studioApi";
import { Badge, CopyButton, EmptyState, Modal, Spinner, StatTile } from "./ui";

const PAGE_SIZE = 12;

const EMPTY_FILTERS = { q: "", category: "", jlcClass: "", source: "", inStock: false, sort: "stock" };

export function LibraryPanel() {
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [list, setList] = useState<LibraryListResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [logs, setLogs] = useState<SyncLogItem[]>([]);

  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [category, setCategory] = useState("");
  const [jlcClass, setJlcClass] = useState("");
  const [source, setSource] = useState("");
  const [inStock, setInStock] = useState(false);
  const [sort, setSort] = useState("stock");
  const [page, setPage] = useState(1);

  const [detail, setDetail] = useState<LibraryPartDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState<string | null>(null);
  const [detailError, setDetailError] = useState("");
  const reqSeq = useRef(0);

  // sync state
  const [syncKeyword, setSyncKeyword] = useState("");
  const [syncType, setSyncType] = useState<"" | "base" | "expand">("");
  const [syncFetchDetail, setSyncFetchDetail] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState<SyncResult | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQ(q.trim());
      setPage(1);
    }, 240);
    return () => window.clearTimeout(t);
  }, [q]);

  const refreshMeta = useCallback(async () => {
    try {
      const [st, lg] = await Promise.all([studioApi.libraryStats(), studioApi.librarySyncLog()]);
      setStats(st);
      setLogs(lg.items || []);
    } catch {
      /* meta is auxiliary; list fetch reports connection errors */
    }
  }, []);

  useEffect(() => {
    void refreshMeta();
  }, [refreshMeta]);

  useEffect(() => {
    const seq = ++reqSeq.current;
    setLoading(true);
    setError("");
    studioApi
      .libraryParts({
        q: debouncedQ,
        category,
        jlc_class: jlcClass,
        footprint_source: source,
        in_stock: inStock,
        sort,
        page,
        page_size: PAGE_SIZE,
      })
      .then((res) => {
        if (seq !== reqSeq.current) return;
        setList(res);
      })
      .catch((err: unknown) => {
        if (seq !== reqSeq.current) return;
        setError(err instanceof Error ? err.message : String(err));
        setList(null);
      })
      .finally(() => {
        if (seq === reqSeq.current) setLoading(false);
      });
  }, [debouncedQ, category, jlcClass, source, inStock, sort, page]);

  const openPart = async (code: string) => {
    setDetailError("");
    setDetailLoading(code);
    try {
      const d = await studioApi.libraryPart(code);
      setDetail(d);
    } catch (err) {
      setDetail(null);
      setDetailError(`${code}：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDetailLoading(null);
    }
  };

  const refreshList = useCallback(async () => {
    try {
      const res = await studioApi.libraryParts({
        q: debouncedQ,
        category,
        jlc_class: jlcClass,
        footprint_source: source,
        in_stock: inStock,
        sort,
        page,
        page_size: PAGE_SIZE,
      });
      setList(res);
    } catch {
      /* keep the previous list on transient errors */
    }
  }, [debouncedQ, category, jlcClass, source, inStock, sort, page]);

  const handleBatchFinished = useCallback(async () => {
    await refreshMeta();
    setPage(1);
    await refreshList();
  }, [refreshMeta, refreshList]);

  const resetFilters = () => {
    setQ(EMPTY_FILTERS.q);
    setCategory(EMPTY_FILTERS.category);
    setJlcClass(EMPTY_FILTERS.jlcClass);
    setSource(EMPTY_FILTERS.source);
    setInStock(EMPTY_FILTERS.inStock);
    setSort(EMPTY_FILTERS.sort);
    setPage(1);
  };

  const runSync = async () => {
    const kw = syncKeyword.trim();
    if (!kw || syncing) return;
    setSyncing(true);
    setSyncResult(null);
    try {
      const res = await studioApi.librarySync({
        keyword: kw,
        page_size: 8,
        max_parts: 8,
        library_type: syncType || null,
        fetch_detail: syncFetchDetail,
      });
      setSyncResult(res);
      await refreshMeta();
      if (res.ok && (res.added || res.updated)) {
        // refresh the list if the sync touched anything
        setPage(1);
        setList(await studioApi.libraryParts({ q: debouncedQ, category, jlc_class: jlcClass, footprint_source: source, in_stock: inStock, sort, page: 1, page_size: PAGE_SIZE }));
      }
    } catch (err) {
      setSyncResult({ ok: false, keyword: kw, error: err instanceof Error ? err.message : String(err) });
    } finally {
      setSyncing(false);
    }
  };

  const symSrc = detail?.symbol?.svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(detail.symbol.svg)}` : "";
  const fpSvgSrc = detail?.footprint_svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(detail.footprint_svg)}` : "";
  const totalPages = list?.pages ?? 1;

  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      {/* stats */}
      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-5">
        <StatTile label="本地库元件" value={stats ? stats.total : "—"} sub={stats ? `${stats.in_stock} 个有库存 · 数据库 ${fmtBytes(stats.db_bytes)}` : "加载中…"} />
        <StatTile label="基础库 / 扩展库" value={stats ? `${stats.base_library} / ${stats.extended_library}` : "—"} sub="嘉立创 SMT 分类" />
        <StatTile label="官方封装" value={stats ? stats.official_footprints : "—"} sub="来自 EasyEDA 官方库 API" tone="ok" />
        <StatTile label="合成封装" value={stats ? stats.synthesized_footprints : "—"} sub="按封装名本地合成" />
        <StatTile label="最近同步" value={stats?.last_sync ? fmtDate(stats.last_sync.ts) : "尚未同步"} sub={stats?.last_sync ? `${stats.last_sync.kind} · 新增 ${stats.last_sync.added} / 更新 ${stats.last_sync.updated}` : "可在线增量拉取官方库"} />
      </div>

      {/* search + filters */}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label className="relative flex h-8 min-w-[220px] flex-1 items-center rounded-lg border border-line bg-surface focus-within:border-accent/60">
          <svg viewBox="0 0 24 24" className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-muted" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
            <circle cx="11" cy="11" r="6.5" />
            <path d="m16 16 4.5 4.5" />
          </svg>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索料号 C 号 / 型号 MPN / 品牌 / 品类 / 封装，例如 STM32、C8734、LQFP"
            className="h-full w-full bg-transparent pl-8 pr-2 text-[11.5px] text-ink outline-none placeholder:text-muted/80"
          />
        </label>

        <select value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }} className="h-8 max-w-[170px] rounded-lg border border-line bg-surface px-2 text-[11px] text-ink-soft outline-none focus:border-accent/60" aria-label="品类">
          <option value="">全部品类</option>
          {(stats?.categories || []).map((c) => (
            <option key={c.category} value={c.category}>
              {c.category || "未分类"}（{c.count}）
            </option>
          ))}
        </select>
        <select value={jlcClass} onChange={(e) => { setJlcClass(e.target.value); setPage(1); }} className="h-8 rounded-lg border border-line bg-surface px-2 text-[11px] text-ink-soft outline-none focus:border-accent/60" aria-label="库类型">
          <option value="">基础+扩展库</option>
          <option value="base">仅基础库</option>
          <option value="expand">仅扩展库</option>
        </select>
        <select value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }} className="h-8 rounded-lg border border-line bg-surface px-2 text-[11px] text-ink-soft outline-none focus:border-accent/60" aria-label="封装来源">
          <option value="">全部封装来源</option>
          <option value="jlc_library">官方封装</option>
          <option value="synthesized">合成封装</option>
        </select>
        <select value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }} className="h-8 rounded-lg border border-line bg-surface px-2 text-[11px] text-ink-soft outline-none focus:border-accent/60" aria-label="排序">
          <option value="stock">库存优先</option>
          <option value="price">价格从低到高</option>
          <option value="code">料号排序</option>
          <option value="recent">最近更新</option>
        </select>
        <button
          type="button"
          onClick={() => { setInStock(!inStock); setPage(1); }}
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium transition",
            inStock ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface text-muted hover:text-ink-soft",
          )}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", inStock ? "bg-accent" : "bg-line")} />
          仅有库存
        </button>
        <button type="button" onClick={resetFilters} className="h-8 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
          重置
        </button>
      </div>

      {/* results meta */}
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
        <div className="flex items-center gap-2">
          {loading ? <Spinner className="text-accent" /> : null}
          <span>
            {list ? (
              <>
                共 <b className="font-semibold text-ink">{list.total}</b> 个元件 · 第 {list.page}/{list.pages} 页
                {debouncedQ ? <> · 关键词「{debouncedQ}」</> : null}
              </>
            ) : (
              "加载中…"
            )}
          </span>
          <Badge tone="accent" title="本地镜像全部来自嘉立创EDA/EasyEDA官方库及嘉立创 SMT 元件库">
            嘉立创EDA/EasyEDA官方库 · 本地镜像
          </Badge>
        </div>
        <div className="flex items-center gap-1.5">
          <a href={studioApi.libraryExportUrl("json")} className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            导出全库 JSON
          </a>
          <a href={studioApi.libraryExportUrl("csv")} className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            导出全库 CSV
          </a>
        </div>
      </div>

      {error && (
        <div className="mt-3 rounded-xl border border-red-300 bg-red-50 px-3 py-2 text-[11.5px] text-red-700">
          元件库加载失败：{error}（请确认 Studio 后端已启动：uvicorn studio_server:app --port 8010）
        </div>
      )}
      {detailError && (
        <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-800">读取元件详情失败：{detailError}</div>
      )}

      {/* grid */}
      {list && list.items.length === 0 && !loading ? (
        <EmptyState
          title="没有匹配的元件"
          hint="换一个关键词或重置筛选条件；也可以使用下方「在线同步」从嘉立创远程库拉取更多元件到本地镜像。"
          action={
            <button type="button" onClick={resetFilters} className="mt-1 h-7 rounded-lg bg-ink px-3 text-[11px] font-medium text-panel">
              重置筛选
            </button>
          }
        />
      ) : (
        <div className={cn("mt-2.5 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4", loading && "opacity-60")}>
          {(list?.items || []).map((it) => (
            <button
              key={it.code}
              type="button"
              onClick={() => void openPart(it.code)}
              className="group flex flex-col rounded-xl border border-line/80 bg-surface/85 p-2.5 text-left transition hover:-translate-y-[1px] hover:border-accent/50 hover:bg-surface hover:shadow-[0_12px_26px_-20px_rgba(24,33,30,0.5)]"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5">
                  <span className="rounded-md bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent-dark">{it.code}</span>
                  {detailLoading === it.code && <Spinner className="text-accent" />}
                </span>
                <span className="font-mono text-[11px] font-semibold text-ink">{fmtPrice(it.price)}</span>
              </div>
              <div className="mt-1.5 truncate text-[12.5px] font-semibold leading-snug text-ink" title={it.mpn}>
                {it.mpn || "—"}
              </div>
              <div className="mt-0.5 truncate text-[10.5px] text-muted">
                {it.brand || "未知品牌"} · {it.package || "—"} · {it.category || "未分类"}
              </div>
              <div className="mt-1.5 line-clamp-2 min-h-[30px] text-[10.5px] leading-[1.45] text-ink-soft/90">{it.description || "（无描述）"}</div>
              <div className="mt-2 flex flex-wrap items-center gap-1">
                <Badge tone={it.jlc_class === "base" ? "accent" : "idle"}>{it.jlc_class === "base" ? "基础库" : "扩展库"}</Badge>
                <Badge tone={it.footprint_source === "jlc_library" ? "info" : "idle"}>{it.footprint_source === "jlc_library" ? "官方封装" : "合成封装"}</Badge>
                <Badge tone="idle">{it.pad_count} 焊盘</Badge>
                {it.has_symbol && <Badge tone="idle">符号</Badge>}
                {it.has_3d && <Badge tone="idle">3D</Badge>}
                <span className="ml-auto font-mono text-[9.5px] text-muted">库存 {fmtStock(it.stock)}</span>
              </div>
            </button>
          ))}
        </div>
      )}

      {/* pagination */}
      {list && totalPages > 1 && (
        <div className="mt-3 flex items-center justify-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="h-7 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink-soft transition hover:border-accent/50 disabled:opacity-40"
          >
            上一页
          </button>
          {Array.from({ length: totalPages })
            .map((_, i) => i + 1)
            .filter((n) => n === 1 || n === totalPages || Math.abs(n - page) <= 2)
            .reduce<number[]>((acc, n) => {
              if (acc.length && n - acc[acc.length - 1] > 1) acc.push(-1);
              acc.push(n);
              return acc;
            }, [])
            .map((n, i) =>
              n === -1 ? (
                <span key={`gap${i}`} className="px-1 text-[10px] text-muted">
                  …
                </span>
              ) : (
                <button
                  key={n}
                  type="button"
                  onClick={() => setPage(n)}
                  className={cn(
                    "h-7 min-w-[28px] rounded-lg border px-1.5 font-mono text-[10.5px] transition",
                    n === page ? "border-ink bg-ink text-panel" : "border-line bg-surface text-ink-soft hover:border-accent/50",
                  )}
                >
                  {n}
                </button>
              ),
            )}
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="h-7 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink-soft transition hover:border-accent/50 disabled:opacity-40"
          >
            下一页
          </button>
        </div>
      )}

      {/* remote sync */}
      <section className="mt-4 rounded-xl border border-line/80 bg-surface/75 p-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="text-[12px] font-semibold text-ink">从嘉立创在线同步元件到本地镜像</div>
            <div className="mt-0.5 text-[10.5px] leading-relaxed text-muted">
              调用 JLCPCB SMT 元件搜索 API + 嘉立创EDA/EasyEDA 官方库 API（symbol / footprint / 3D 引用），归一化后写入本地 SQLite，离线也能检索与复用。
            </div>
          </div>
          <div className="flex items-center gap-1.5 text-[10px] text-muted">
            <span>数据库：</span>
            <code className="max-w-[300px] truncate rounded bg-paper/80 px-1.5 py-0.5 font-mono text-[9.5px]" title={stats?.db_path}>
              {stats?.db_path || "backend/data/studio/jlc_library.sqlite3"}
            </code>
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <input
            value={syncKeyword}
            onChange={(e) => setSyncKeyword(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void runSync();
            }}
            placeholder="输入要同步的型号 / 品类关键词，例如 STM32F103、AMS1117、TYPE-C、0603 电阻"
            className="h-8 min-w-[240px] flex-1 rounded-lg border border-line bg-surface px-2.5 text-[11.5px] text-ink outline-none placeholder:text-muted/80 focus:border-accent/60"
          />
          <select value={syncType} onChange={(e) => setSyncType(e.target.value as "" | "base" | "expand")} className="h-8 rounded-lg border border-line bg-surface px-2 text-[11px] text-ink-soft outline-none focus:border-accent/60" aria-label="同步库范围">
            <option value="">基础+扩展</option>
            <option value="base">仅基础库</option>
            <option value="expand">仅扩展库</option>
          </select>
          <button
            type="button"
            onClick={() => setSyncFetchDetail(!syncFetchDetail)}
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium transition",
              syncFetchDetail ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface text-muted",
            )}
            title="同步时逐个调用 EasyEDA 官方库 API 获取官方封装/符号（可能因限流变慢；失败时回退为元数据 + 合成封装）"
          >
            拉取官方封装
          </button>
          <button
            type="button"
            onClick={() => void runSync()}
            disabled={syncing || !syncKeyword.trim()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-medium text-panel transition hover:bg-ink-soft disabled:opacity-45"
          >
            {syncing ? <Spinner /> : null}
            {syncing ? "正在同步…" : "在线同步到本地"}
          </button>
        </div>

        {syncResult && (
          <div
            className={cn(
              "mt-2.5 rounded-lg border px-2.5 py-2 text-[11px] leading-relaxed",
              syncResult.ok ? "border-line bg-paper/60 text-ink-soft" : "border-amber-300 bg-amber-50 text-amber-900",
            )}
          >
            {syncResult.ok ? (
              <>
                <span className="font-medium text-ink">「{syncResult.keyword}」同步完成：</span>
                远程命中 {syncResult.remote_total ?? 0} 个 · 扫描 {syncResult.scanned ?? 0} · 候选 {syncResult.candidates ?? 0} · 新增{" "}
                <b>{syncResult.added ?? 0}</b> · 更新 <b>{syncResult.updated ?? 0}</b> · 跳过（已存在）{syncResult.skipped ?? 0} · 失败 {syncResult.failed ?? 0} · 耗时{" "}
                {syncResult.elapsed_ms ?? 0} ms · 本地库共 {syncResult.total_in_db ?? 0} 个元件。
                {!!(syncResult.items && syncResult.items.length) && (
                  <ul className="mt-1.5 flex flex-wrap gap-1">
                    {syncResult.items.slice(0, 12).map((it, i) => (
                      <li key={`${it.code}-${i}`} className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-1.5 py-0.5 font-mono text-[9.5px]">
                        <span className="font-semibold text-ink">{it.code}</span>
                        <span className="text-muted">{it.mpn || ""}</span>
                        <Badge tone={it.status === "exists" ? "idle" : it.status === "added" || it.status === "updated" ? "ok" : "warn"}>{it.status}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <>
                <span className="font-medium">同步失败：</span>
                {syncResult.error || "远程接口不可用"}
                <div className="mt-0.5 text-[10.5px]">
                  本地镜像仍可正常离线检索；远程搜索接口（jlcpcb.com）或 EasyEDA 接口（easyeda.com）可能限流 / 403 / 超时，请稍后重试。
                </div>
              </>
            )}
          </div>
        )}

        <LibrarySyncPanel onFinished={handleBatchFinished} />

        {logs.length > 0 && (
          <div className="mt-2.5">
            <div className="eyebrow mb-1 text-muted">同步日志（最近 {logs.length} 条）</div>
            <ul className="scroll-slim max-h-[110px] space-y-1 overflow-auto text-[10.5px] text-muted">
              {logs.map((lg) => (
                <li key={lg.id} className="flex items-center gap-2">
                  <span className="w-[92px] shrink-0 font-mono text-[9.5px]">{fmtDate(lg.ts)}</span>
                  <Badge tone={lg.kind === "remote_sync" ? "info" : "idle"}>{lg.kind}</Badge>
                  <span className="min-w-0 flex-1 truncate">{lg.query || "—"}</span>
                  <span className="shrink-0 font-mono text-[9.5px]">
                    +{lg.added} / ~{lg.updated} · {lg.fetched} 条
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* attribution */}
      <div className="mt-3 rounded-xl border border-line/70 bg-paper/50 px-3 py-2 text-[10.5px] leading-relaxed text-muted">
        <b className="font-medium text-ink-soft">元件库来源声明：</b>
        {stats?.attribution || "嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com"}。
        <span className="ml-1">{stats?.license_notice ? stats.license_notice.split("【强制要求/Requirement】").pop() : ""}</span>
      </div>

      {/* detail modal */}
      <Modal
        open={detail !== null}
        onClose={() => setDetail(null)}
        title={
          detail ? (
            <span className="flex items-center gap-2">
              <span className="rounded-md bg-accent-soft px-1.5 py-0.5 font-mono text-[11px] font-semibold text-accent-dark">{detail.code}</span>
              <span className="truncate">{detail.mpn || detail.title || "元件详情"}</span>
            </span>
          ) : (
            "元件详情"
          )
        }
        subtitle={detail ? `${detail.brand || "未知品牌"} · ${detail.package || "—"} · ${detail.category || "未分类"}${detail.category_cn ? ` / ${detail.category_cn}` : ""}` : undefined}
      >
        {detail && (
          <div className="grid gap-3.5 p-4 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
            <div className="space-y-3">
              <div className="rounded-xl border border-line/80 bg-surface">
                <div className="flex items-center justify-between border-b border-line/70 px-2.5 py-1.5">
                  <span className="eyebrow text-muted">原理图符号 · SYMBOL</span>
                  <Badge tone="idle">{detail.symbol?.pins?.length ?? 0} 引脚</Badge>
                </div>
                <div className="flex h-[230px] items-center justify-center overflow-hidden bg-surface p-2">
                  {symSrc ? (
                    <img src={symSrc} alt={`${detail.mpn} 原理图符号`} className="max-h-full max-w-full object-contain" />
                  ) : (
                    <span className="text-[11px] text-muted">该元件暂无官方符号 SVG</span>
                  )}
                </div>
              </div>

              <div className="rounded-xl border border-line/80 bg-surface">
                <div className="flex items-center justify-between border-b border-line/70 px-2.5 py-1.5">
                  <span className="eyebrow text-muted">封装焊盘预览 · FOOTPRINT</span>
                  <span className="font-mono text-[9.5px] text-muted">{detail.footprint_name || detail.footprint?.name || detail.package}</span>
                </div>
                <div className="h-[210px] bg-[#f4f1ea] p-2">
                  <FootprintPreview footprint={detail.footprint} className="h-full w-full" />
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-line/70 px-2.5 py-1.5 text-[10px] text-muted">
                  <span>{detail.footprint?.pads?.length ?? 0} 个焊盘 · 顶/底/通孔颜色区分</span>
                  <Badge tone={detail.footprint_source === "jlc_library" ? "info" : "idle"}>{detail.footprint_source === "jlc_library" ? "官方封装数据" : "本地合成封装"}</Badge>
                </div>
                {fpSvgSrc && (
                  <details className="border-t border-line/70 px-2.5 py-1.5 text-[10.5px] text-muted">
                    <summary className="cursor-pointer select-none">查看官方封装 SVG 原始预览</summary>
                    <div className="mt-1.5 h-[220px] overflow-hidden rounded-lg border border-line bg-surface p-2">
                      <img src={fpSvgSrc} alt="官方封装 SVG" className="h-full w-full object-contain" />
                    </div>
                  </details>
                )}
              </div>

              <LibraryPinEditor
                part={detail}
                onUpdated={(updated) => {
                  setDetail(updated);
                  void refreshList();
                  void refreshMeta();
                }}
              />
            </div>

            <div className="min-w-0 space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <StatTile label="参考单价" value={fmtPrice(detail.price)} sub={detail.jlc_class === "base" ? "基础库" : "扩展库"} />
                <StatTile label="库存" value={fmtStock(detail.stock)} sub={detail.source === "jlc_remote_sync" ? "来自在线同步" : "初始镜像"} />
              </div>

              <div className="rounded-xl border border-line/80 bg-surface/85 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="eyebrow text-muted">基本信息</div>
                  <CopyButton text={detail.code} label="复制料号" />
                </div>
                <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1.5 text-[11px] sm:grid-cols-2">
                  {[
                    ["料号（LCSC）", detail.code],
                    ["型号 / MPN", detail.mpn || "—"],
                    ["品牌", detail.brand || "—"],
                    ["封装", detail.package || "—"],
                    ["官方封装名", detail.footprint_name || "—"],
                    ["品类", `${detail.category || "—"}${detail.category_cn ? ` / ${detail.category_cn}` : ""}`],
                    ["原理图引脚", `${detail.symbol?.pins?.length ?? 0}`],
                    ["3D 模型引用", detail.model_3d?.name || detail.model_3d?.uuid || "—"],
                    ["数据来源", detail.source_label || detail.source || "—"],
                    ["同步时间", fmtDate(detail.synced_at)],
                  ].map(([k, v]) => (
                    <div key={k} className="flex items-baseline justify-between gap-2 border-b border-line/40 pb-1">
                      <dt className="shrink-0 text-muted">{k}</dt>
                      <dd className="min-w-0 truncate text-right font-mono text-[10.5px] text-ink" title={String(v)}>
                        {v}
                      </dd>
                    </div>
                  ))}
                </dl>
                {detail.description && <p className="mt-2 text-[11px] leading-relaxed text-ink-soft">{detail.description}</p>}
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  {detail.lcsc_url && (
                    <a href={detail.lcsc_url} target="_blank" rel="noreferrer" className="inline-flex h-7 items-center rounded-lg bg-ink px-2.5 text-[10.5px] font-medium text-panel transition hover:bg-ink-soft">
                      打开立创商城页面 ↗
                    </a>
                  )}
                  {detail.datasheet && (
                    <a href={detail.datasheet} target="_blank" rel="noreferrer" className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
                      数据手册 PDF ↗
                    </a>
                  )}
                  {detail.uuid && <Badge tone="idle">EasyEDA UUID {String(detail.uuid).slice(0, 12)}…</Badge>}
                </div>
              </div>

              {!!(detail.attributes && detail.attributes.length) && (
                <div className="rounded-xl border border-line/80 bg-surface/85 p-3">
                  <div className="eyebrow mb-2 text-muted">器件参数（{detail.attributes.length}）</div>
                  <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-[11px] sm:grid-cols-2">
                    {detail.attributes.map((a, i) => (
                      <div key={`${a.name}-${i}`} className="flex items-baseline justify-between gap-2 border-b border-line/40 pb-1">
                        <dt className="truncate text-muted" title={a.name}>{a.name}</dt>
                        <dd className="shrink-0 font-mono text-[10.5px] text-ink">{a.value}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              )}

              <div className="rounded-xl border border-line/70 bg-paper/60 p-3 text-[10.5px] leading-relaxed text-muted">
                <div>
                  <b className="font-medium text-ink-soft">来源声明：</b>
                  {detail.attribution || "嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com"}
                </div>
                {detail.license && (
                  <details className="mt-1.5">
                    <summary className="cursor-pointer select-none text-ink-soft">查看官方库许可与使用声明全文</summary>
                    <p className="mt-1.5 whitespace-pre-wrap text-[10px] leading-relaxed">{detail.license}</p>
                  </details>
                )}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
