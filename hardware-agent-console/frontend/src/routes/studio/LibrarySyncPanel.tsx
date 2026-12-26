import { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

import { fmtDate, studioApi, type CatalogStatus, type SyncJob, type SyncPreset } from "./studioApi";
import { Badge, Spinner } from "./ui";

interface Props {
  onFinished: () => void | Promise<void>;
}

const JOB_STATUS_LABEL: Record<string, { label: string; tone: "ok" | "warn" | "err" | "accent" | "idle" }> = {
  queued: { label: "排队中", tone: "idle" },
  running: { label: "同步中", tone: "accent" },
  done: { label: "已完成", tone: "ok" },
  cancelled: { label: "已取消", tone: "warn" },
  error: { label: "出错", tone: "err" },
};

export function LibrarySyncPanel({ onFinished }: Props) {
  const [presets, setPresets] = useState<SyncPreset[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [pages, setPages] = useState(1);
  const [maxParts, setMaxParts] = useState(12);
  const [fetchDetail, setFetchDetail] = useState(true);
  const [forceRefresh, setForceRefresh] = useState(false);
  const [extraKeywords, setExtraKeywords] = useState("");
  const [job, setJob] = useState<SyncJob | null>(null);
  const [history, setHistory] = useState<SyncJob[]>([]);
  const [starting, setStarting] = useState(false);
  const [err, setErr] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [catalog, setCatalog] = useState<CatalogStatus | null>(null);
  const [enumScope, setEnumScope] = useState<"catalog" | "presets" | "custom">("catalog");
  const [enumPages, setEnumPages] = useState(20);
  const [enumPageSize, setEnumPageSize] = useState(100);
  const [enumDetail, setEnumDetail] = useState(false);
  const [enumDetailBudget, setEnumDetailBudget] = useState(25);
  const [enumDelay, setEnumDelay] = useState(0.45);
  const [enumReset, setEnumReset] = useState(false);
  const [enumStarting, setEnumStarting] = useState(false);

  const finishedRef = useRef(onFinished);
  finishedRef.current = onFinished;

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [pres, jobs] = await Promise.all([studioApi.libraryPresets(), studioApi.libraryJobs(5)]);
        if (!alive) return;
        setPresets(pres.presets || []);
        setSelectedIds(pres.default_ids?.length ? pres.default_ids : (pres.presets || []).map((p) => p.id));
        const items = jobs.items || [];
        setHistory(items);
        const active = items.find((j) => j.status === "queued" || j.status === "running");
        const latest = active || items[0] || null;
        if (latest) setJob(latest);
        try {
          setCatalog(await studioApi.catalogStatus());
        } catch {
          /* remote size is auxiliary; offline use still works */
        }
      } catch {
        /* presets are auxiliary; manual single-keyword sync still works */
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  // poll the active job until it reaches a terminal state
  useEffect(() => {
    if (!job || (job.status !== "queued" && job.status !== "running")) return undefined;
    const jobId = job.id;
    const timer = window.setInterval(async () => {
      try {
        const fresh = await studioApi.libraryJob(jobId);
        setJob(fresh);
        if (fresh.status !== "queued" && fresh.status !== "running") {
          window.clearInterval(timer);
          try {
            const jobs = await studioApi.libraryJobs(5);
            setHistory(jobs.items || []);
          } catch {
            /* ignore */
          }
          void finishedRef.current();
        }
      } catch {
        /* transient network error: keep polling */
      }
    }, 1100);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);

  const togglePreset = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const customList = extraKeywords
    .split(/[,，\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const presetKeywordCount = presets.filter((p) => selectedIds.includes(p.id)).reduce((s, p) => s + p.keyword_count, 0);
  const totalKeywords = presetKeywordCount + customList.length;
  const running = starting || Boolean(job && (job.status === "queued" || job.status === "running"));

  const start = async () => {
    if (running) return;
    if (!totalKeywords) {
      setErr("请至少选择一个品类预设，或输入自定义关键词");
      return;
    }
    setStarting(true);
    setErr("");
    try {
      const res = await studioApi.librarySyncBatch({
        preset_ids: selectedIds,
        keywords: customList,
        pages,
        page_size: 20,
        max_parts: maxParts,
        fetch_detail: fetchDetail,
        force_refresh: forceRefresh,
        delay_s: 0.2,
        detail_delay_s: fetchDetail ? 0.25 : 0,
      });
      setJob(res.job);
      setHistory((prev) => [res.job, ...prev.filter((j) => j.id !== res.job.id)].slice(0, 5));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setStarting(false);
    }
  };

  const startEnum = async () => {
    if (running) return;
    const keywords = enumScope === "custom" ? customList : enumScope === "presets" ? selectedIds.map((id) => {
      const p = presets.find((x) => x.id === id);
      return p?.keywords?.[0] || id;
    }) : [];
    if (enumScope !== "catalog" && !keywords.length) {
      setErr("枚举范围为自定义时，请先在上方输入关键词；品类预设时请至少选择一个预设");
      return;
    }
    setEnumStarting(true);
    setErr("");
    try {
      const res = await studioApi.enumerateCatalog({
        scope: enumScope,
        keywords: enumScope === "custom" ? keywords : undefined,
        preset_ids: enumScope === "presets" ? selectedIds : undefined,
        pages: enumPages,
        page_size: enumPageSize,
        fetch_detail: enumDetail,
        detail_budget: enumDetail ? enumDetailBudget : 0,
        delay_s: enumDelay,
        detail_delay_s: 0.3,
        force_refresh: forceRefresh,
        reset_cursor: enumReset,
      });
      setJob(res.job);
      setHistory((prev) => [res.job, ...prev.filter((j) => j.id !== res.job.id)].slice(0, 5));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setEnumStarting(false);
    }
  };

  const cancel = async () => {
    if (!job || cancelling) return;
    setCancelling(true);
    try {
      const res = await studioApi.cancelLibraryJob(job.id);
      setJob(res.job);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setCancelling(false);
    }
  };

  const statusInfo = job ? JOB_STATUS_LABEL[job.status] || { label: job.status, tone: "idle" as const } : null;
  const pct = job ? Math.round((job.progress || 0) * 100) : 0;

  return (
    <div className="mt-3 rounded-xl border border-line/80 bg-paper/45 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-[12px] font-semibold text-ink">批量增量同步 · 按品类把官方库越扩越大</div>
          <div className="mt-0.5 text-[10.5px] leading-relaxed text-muted">
            按品类关键词逐个调用 JLCPCB SMT 搜索 API + EasyEDA 官方库 API：自动限速、已存在的料号跳过、单个关键词失败不影响整批，后台任务可取消、可断点续传（再次同步自动跳过已有料号）。
          </div>
        </div>
        <Badge tone="accent">官方 API · 非整站爬取</Badge>
      </div>

      {/* presets */}
      <div className="mt-2.5">
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
          <span className="eyebrow text-muted">品类预设（已选 {selectedIds.length}/{presets.length} · 约 {presetKeywordCount} 个关键词）</span>
          <span className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSelectedIds(presets.map((p) => p.id))}
              disabled={running || !presets.length}
              className="h-6 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
            >
              全选
            </button>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              disabled={running || !presets.length}
              className="h-6 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
            >
              清空
            </button>
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {presets.length === 0 && <span className="text-[10.5px] text-muted">品类预设加载中…</span>}
          {presets.map((p) => {
            const active = selectedIds.includes(p.id);
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => togglePreset(p.id)}
                disabled={running}
                title={p.keywords.join("、")}
                className={cn(
                  "inline-flex h-7 items-center gap-1.5 rounded-lg border px-2 text-[10.5px] font-medium transition disabled:opacity-50",
                  active ? "border-accent/50 bg-accent-soft text-accent-dark" : "border-line bg-surface text-muted hover:border-accent/40 hover:text-ink-soft",
                )}
              >
                <span className={cn("h-1.5 w-1.5 rounded-full", active ? "bg-accent" : "bg-line")} />
                {p.label}
                <span className="font-mono text-[9px] opacity-70">{p.keyword_count}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* controls */}
      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        <input
          value={extraKeywords}
          onChange={(e) => setExtraKeywords(e.target.value)}
          placeholder="追加关键词（逗号/空格分隔），例如 STM32H743, LIS3DH"
          className="h-8 min-w-[220px] flex-1 rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink outline-none placeholder:text-muted/80 focus:border-accent/60"
          aria-label="追加批量同步关键词"
        />
        <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
          <span>每个关键词页数</span>
          <select
            value={pages}
            onChange={(e) => setPages(Number(e.target.value))}
            disabled={running}
            className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            aria-label="每个关键词页数"
          >
            {[1, 2, 3, 4].map((n) => (
              <option key={n} value={n}>
                {n} 页
              </option>
            ))}
          </select>
        </label>
        <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
          <span>每关键词最多入库</span>
          <select
            value={maxParts}
            onChange={(e) => setMaxParts(Number(e.target.value))}
            disabled={running}
            className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            aria-label="每个关键词最多入库元件数"
          >
            {[8, 12, 20, 30].map((n) => (
              <option key={n} value={n}>
                {n} 个
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => setFetchDetail(!fetchDetail)}
          disabled={running}
          title="逐个调用 EasyEDA 官方库 API 获取官方符号/封装（带限速；失败时仍保留元数据 + 合成封装）"
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10.5px] font-medium transition disabled:opacity-50",
            fetchDetail ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface text-muted",
          )}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", fetchDetail ? "bg-accent" : "bg-line")} />
          拉取官方封装
        </button>
        <button
          type="button"
          onClick={() => setForceRefresh(!forceRefresh)}
          disabled={running}
          title="强制重新拉取并更新已存在的料号（默认跳过已有，增量更快）"
          className={cn(
            "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10.5px] font-medium transition disabled:opacity-50",
            forceRefresh ? "border-amber-400 bg-amber-50 text-amber-900" : "border-line bg-surface text-muted",
          )}
        >
          <span className={cn("h-1.5 w-1.5 rounded-full", forceRefresh ? "bg-amber-500" : "bg-line")} />
          强制刷新已有
        </button>
        <button
          type="button"
          onClick={() => void start()}
          disabled={running || !totalKeywords}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-semibold text-panel transition hover:bg-ink-soft disabled:opacity-45"
        >
          {starting ? <Spinner /> : null}
          {starting ? "正在创建任务…" : `开始批量同步（约 ${totalKeywords} 关键词${pages > 1 ? ` × ${pages} 页` : ""}）`}
        </button>
      </div>

      {err && <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[10.5px] text-amber-900">{err}</div>}

      {/* full-catalog enumeration */}
      <div className="mt-3 rounded-xl border border-accent/30 bg-surface/70 p-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="text-[12px] font-semibold text-ink">全库枚举 · 官方接口分页持续补全</div>
            <div className="mt-0.5 text-[10.5px] leading-relaxed text-muted">
              空关键词按料号顺序调用官方 SMT 搜索接口逐页拉取，自动限速、跳过已入库料号；游标存本地 SQLite，
              取消后下次从断点继续。单组查询最多覆盖约前 10 万条，全目录需多次运行逐步逼近。
            </div>
          </div>
          <Badge tone="accent">断点续传 · 官方 API</Badge>
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px]">
          <span className="text-ink-soft">
            官方目录 <b className="font-mono text-ink">{(catalog?.remote_total || 0).toLocaleString()}</b> 料号
          </span>
          <span className="text-ink-soft">
            本地镜像 <b className="font-mono text-ink">{(catalog?.local_total || 0).toLocaleString()}</b>
          </span>
          <span className="text-ink-soft">
            覆盖率 <b className="font-mono text-accent-dark">{((catalog?.coverage || 0) * 100).toFixed(4)}%</b>
          </span>
          <span className="text-muted">
            单组查询上限 <b className="font-mono text-ink-soft">{(catalog?.api_window || 0).toLocaleString()}</b> 条
          </span>
          {catalog?.cursor && Number(catalog.cursor.page) > 1 && (
            <span className="font-mono text-muted">
              游标：关键词 {catalog.cursor.keyword_index || 0} · 第 {catalog.cursor.page} 页
            </span>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2">
          <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
            <span>范围</span>
            <select
              value={enumScope}
              onChange={(e) => setEnumScope(e.target.value as "catalog" | "presets" | "custom")}
              disabled={running}
              aria-label="枚举范围"
              className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            >
              <option value="catalog">全目录（空关键词）</option>
              <option value="presets">品类预设</option>
              <option value="custom">自定义关键词</option>
            </select>
          </label>
          <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
            <span>本次页数</span>
            <select
              value={enumPages}
              onChange={(e) => setEnumPages(Number(e.target.value))}
              disabled={running}
              aria-label="本次枚举页数"
              className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            >
              {[10, 20, 50, 100, 200, 500, 1000].map((n) => (
                <option key={n} value={n}>
                  {n} 页
                </option>
              ))}
            </select>
          </label>
          <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
            <span>每页</span>
            <select
              value={enumPageSize}
              onChange={(e) => setEnumPageSize(Number(e.target.value))}
              disabled={running}
              aria-label="每页枚举条数"
              className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            >
              {[20, 50, 100].map((n) => (
                <option key={n} value={n}>
                  {n} 条
                </option>
              ))}
            </select>
          </label>
          <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
            <span>请求间隔</span>
            <select
              value={enumDelay}
              onChange={(e) => setEnumDelay(Number(e.target.value))}
              disabled={running}
              aria-label="枚举请求间隔"
              className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
            >
              {[0.25, 0.45, 1, 2].map((n) => (
                <option key={n} value={n}>
                  {n} 秒
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => setEnumDetail(!enumDetail)}
            disabled={running}
            title="额外调用 EasyEDA 官方接口取符号/封装；带预算与限速，失败时仍保留元数据"
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10.5px] font-medium transition disabled:opacity-50",
              enumDetail ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface text-muted",
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", enumDetail ? "bg-accent" : "bg-line")} />
            官方符号/封装
          </button>
          {enumDetail && (
            <label className="flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-[10.5px] text-muted">
              <span>详情预算</span>
              <select
                value={enumDetailBudget}
                onChange={(e) => setEnumDetailBudget(Number(e.target.value))}
                disabled={running}
                aria-label="官方详情预算"
                className="bg-transparent text-[10.5px] font-medium text-ink outline-none"
              >
                {[10, 25, 50, 100, 200].map((n) => (
                  <option key={n} value={n}>
                    {n} 个
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            onClick={() => setEnumReset(!enumReset)}
            disabled={running}
            title="从头重新枚举（会覆盖已有料号的元数据，谨慎使用）"
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10.5px] font-medium transition disabled:opacity-50",
              enumReset ? "border-amber-400 bg-amber-50 text-amber-900" : "border-line bg-surface text-muted",
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", enumReset ? "bg-amber-500" : "bg-line")} />
            从头开始
          </button>
          <button
            type="button"
            onClick={() => void startEnum()}
            disabled={running}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 text-[11px] font-semibold text-panel transition hover:bg-accent-dark disabled:opacity-45"
          >
            {enumStarting && <Spinner />}
            {enumStarting ? "正在创建任务…" : `开始枚举（${enumPages} 页 × ${enumPageSize} 条）`}
          </button>
        </div>
        {catalog?.note && <div className="mt-1.5 text-[9.5px] leading-relaxed text-muted">{catalog.note}</div>}
      </div>

      {/* active / latest job */}
      {job && statusInfo && (
        <div className="mt-2.5 rounded-lg border border-line bg-surface/85 p-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={statusInfo.tone}>{statusInfo.label}</Badge>
            <span className="font-mono text-[9.5px] text-muted">{job.id}</span>
            <span className="text-[10.5px] text-ink-soft">
              {job.done_steps}/{job.total_steps} 步 · 关键词 <b className="font-mono">{job.current || "—"}</b>
            </span>
            <span className="ml-auto flex items-center gap-1.5 font-mono text-[10px]">
              <span className="text-emerald-700">新增 +{job.added}</span>
              <span className="text-sky-700">更新 ~{job.updated}</span>
              <span className="text-muted">跳过 {job.skipped}</span>
              <span className={job.failed ? "text-red-600" : "text-muted"}>失败 {job.failed}</span>
              {job.total_in_db > 0 && <span className="text-ink">本地库 {job.total_in_db}</span>}
            </span>
          </div>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-paper" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="批量同步进度">
            <div
              className={cn(
                "h-full rounded-full transition-[width] duration-500",
                job.status === "error" ? "bg-red-500" : job.status === "cancelled" ? "bg-amber-500" : job.status === "done" ? "bg-emerald-600" : "bg-accent",
              )}
              style={{ width: `${Math.max(2, pct)}%` }}
            />
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-muted">
            <span>{pct}%</span>
            {job.message && <span className="min-w-0 flex-1 truncate text-ink-soft" title={job.message}>{job.message}</span>}
            {(job.status === "queued" || job.status === "running") && (
              <button
                type="button"
                onClick={() => void cancel()}
                disabled={cancelling || job.cancel_requested}
                className="shrink-0 rounded-md border border-line bg-surface px-2 py-0.5 text-[10px] font-medium text-ink-soft transition hover:border-red-300 hover:text-red-600 disabled:opacity-45"
              >
                {job.cancel_requested ? "正在取消…" : cancelling ? "取消中…" : "取消任务"}
              </button>
            )}
            {job.status === "done" && (
              <span className="text-emerald-700">可继续调大页数/每关键词数量，再次同步只会补新增料号。</span>
            )}
          </div>
          {job.items && job.items.length > 0 && (
            <ul className="scroll-slim mt-1.5 flex max-h-[64px] flex-wrap gap-1 overflow-auto">
              {job.items.slice(-16).map((it, i) => (
                <li key={`${it.code || it.keyword}-${i}`} className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-1.5 py-0.5 font-mono text-[9px]">
                  {it.code ? <span className="font-semibold text-ink">{it.code}</span> : <span className="text-muted">{it.keyword}</span>}
                  {it.mpn && <span className="text-muted">{it.mpn}</span>}
                  <span
                    className={cn(
                      "rounded px-1",
                      it.status === "added" ? "bg-emerald-50 text-emerald-700" : it.status === "updated" || it.status === "detail_failed_fallback" ? "bg-sky-50 text-sky-700" : it.status === "exists" ? "bg-paper text-muted" : "bg-amber-50 text-amber-800",
                    )}
                  >
                    {it.status}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* job history */}
      {history.length > 1 && (
        <div className="mt-2">
          <div className="eyebrow mb-1 text-muted">批量任务记录</div>
          <ul className="space-y-1 text-[10px] text-muted">
            {history.filter((h) => h.id !== job?.id).slice(0, 3).map((h) => (
              <li key={h.id} className="flex items-center gap-2">
                <span className="w-[88px] shrink-0 font-mono text-[9px]">{fmtDate(h.started_at || h.created_at || null)}</span>
                <Badge tone={(JOB_STATUS_LABEL[h.status] || { tone: "idle" as const }).tone}>{(JOB_STATUS_LABEL[h.status] || { label: h.status }).label}</Badge>
                <span className="min-w-0 flex-1 truncate">
                  {h.done_steps}/{h.total_steps} 步 · {h.kind === "enumerate" ? "全库枚举" : `${h.keywords.length} 关键词`}
                </span>
                <span className="shrink-0 font-mono text-[9px]">+{h.added} / ~{h.updated}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
