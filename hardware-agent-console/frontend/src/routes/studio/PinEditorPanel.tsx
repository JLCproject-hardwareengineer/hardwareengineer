import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { cn } from "@/lib/utils";

import {
  fmtMs,
  studioApi,
  type PinComponent,
  type PinEdit,
  type PinEditResult,
  type ProjectPins,
  type StudioProject,
} from "./studioApi";
import { Badge, EmptyState, Spinner, StatTile } from "./ui";

interface Props {
  project: StudioProject;
  busy: boolean;
  routeStrategy: string;
  routeChamfer: boolean;
  onApplied: (proj: StudioProject) => void;
  onOpenLayout: () => void;
}

const UNCONNECTED = "";
const ALL_TYPES = "__all__";
const PAGE_SIZES = [6, 8, 12, 20];

const compType = (c: PinComponent): string => c.display_role || c.role || "其他元件";

export function PinEditorPanel({ project, busy, routeStrategy, routeChamfer, onApplied, onOpenLayout }: Props) {
  const [pins, setPins] = useState<ProjectPins | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [selectedRef, setSelectedRef] = useState<string>("");
  const [typeFilter, setTypeFilter] = useState<string>(ALL_TYPES);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const pageSizeRef = useRef(pageSize);
  pageSizeRef.current = pageSize;
  const selectedRefRef = useRef(selectedRef);
  selectedRefRef.current = selectedRef;
  const loadedProjectRef = useRef("");
  const [edits, setEdits] = useState<PinEdit[]>([]);
  const [swapSource, setSwapSource] = useState<{ ref: string; pad: string } | null>(null);
  const [customNets, setCustomNets] = useState<string[]>([]);
  const [newNet, setNewNet] = useState("");
  const [newNetError, setNewNetError] = useState("");
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState("");
  const [result, setResult] = useState<PinEditResult | null>(null);
  const [note, setNote] = useState("");

  const loadPins = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const data = await studioApi.projectPins(project.id);
      const isNewProject = loadedProjectRef.current !== project.id;
      loadedProjectRef.current = project.id;
      setPins(data);
      const currentRef = selectedRefRef.current;
      let targetRef = "";
      if (!isNewProject && currentRef && data.components.some((c) => c.ref === currentRef)) {
        targetRef = currentRef;
      } else {
        const mcu = data.components.find((c) => String(c.role || "").startsWith("mcu_"));
        targetRef = mcu?.ref || data.components[0]?.ref || "";
      }
      setSelectedRef(targetRef);
      if (isNewProject) {
        setTypeFilter(ALL_TYPES);
        setSearch("");
        const idx = data.components.findIndex((c) => c.ref === targetRef);
        setPage(idx >= 0 ? Math.floor(idx / pageSizeRef.current) + 1 : 1);
      }
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [project.id]);

  useEffect(() => {
    setEdits([]);
    setSwapSource(null);
    setApplyError("");
    setNote("");
    void loadPins();
  }, [project.id, project.revision, loadPins]);

  useEffect(() => {
    setCustomNets([]);
    setNewNet("");
    setNewNetError("");
    setResult(null);
    setTypeFilter(ALL_TYPES);
    setSearch("");
    setPage(1);
  }, [project.id]);

  const components = pins?.components || [];
  const types = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of components) {
      const t = compType(c);
      counts.set(t, (counts.get(t) || 0) + 1);
    }
    const list = Array.from(counts, ([name, count]) => ({ name, count }));
    // MCU first so the main chip is always one click away, then stable order.
    const mcuIdx = list.findIndex((t) => /MCU/i.test(t.name));
    if (mcuIdx > 0) list.unshift(list.splice(mcuIdx, 1)[0]);
    return list;
  }, [components]);

  const byType = useMemo(
    () => (typeFilter === ALL_TYPES ? components : components.filter((c) => compType(c) === typeFilter)),
    [components, typeFilter],
  );
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return byType;
    return byType.filter((c) =>
      [c.ref, c.value, c.mpn, c.package, c.display_role, c.part_code || ""].some((s) => String(s).toLowerCase().includes(q)),
    );
  }, [byType, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const paged = useMemo(() => filtered.slice((safePage - 1) * pageSize, safePage * pageSize), [filtered, safePage, pageSize]);

  const editCountByRef = useMemo(() => {
    const m = new Map<string, number>();
    for (const e of edits) m.set(e.ref, (m.get(e.ref) || 0) + 1);
    return m;
  }, [edits]);
  const pendingInType = (name: string): number => {
    if (name === ALL_TYPES) return edits.length;
    return components.reduce((s, c) => s + (compType(c) === name ? editCountByRef.get(c.ref) || 0 : 0), 0);
  };

  useEffect(() => {
    if (page !== safePage) setPage(safePage);
  }, [page, safePage]);

  // Keep the right pane in sync with the current type/search/page view: when the
  // selected component is not on the visible page, jump to the first one shown.
  useEffect(() => {
    if (!pins || loading) return;
    if (selectedRef && paged.some((c) => c.ref === selectedRef)) return;
    const first = paged[0];
    if (first) {
      setSelectedRef(first.ref);
      setSwapSource((prev) => (prev && prev.ref !== first.ref ? null : prev));
    }
  }, [pins, loading, paged, selectedRef]);

  const selected = components.find((c) => c.ref === selectedRef) || null;
  const netNames = useMemo(() => {
    const base = (pins?.nets || []).map((n) => n.name);
    for (const n of customNets) if (!base.includes(n)) base.push(n);
    return base;
  }, [pins, customNets]);

  const stagedSet = useMemo(() => {
    const map = new Map<string, PinEdit>();
    for (const e of edits) if (e.op === "set" && e.pad) map.set(`${e.ref}.${e.pad}`, e);
    return map;
  }, [edits]);

  const stagedSwapPads = useMemo(() => {
    const set = new Set<string>();
    for (const e of edits) {
      if (e.op === "swap") {
        if (e.a) set.add(`${e.ref}.${e.a}`);
        if (e.b) set.add(`${e.ref}.${e.b}`);
      }
    }
    return set;
  }, [edits]);

  const displayNet = (comp: PinComponent, padNum: string): string => {
    const staged = stagedSet.get(`${comp.ref}.${padNum}`);
    if (staged) return staged.net || UNCONNECTED;
    const orig = comp.pads.find((p) => p.num === padNum);
    return orig?.net || UNCONNECTED;
  };

  const onChangeNet = (comp: PinComponent, padNum: string, value: string, originalNet: string | null) => {
    setResult(null);
    setNote("");
    setApplyError("");
    setEdits((prev) => {
      const rest = prev.filter((e) => !(e.op === "set" && e.ref === comp.ref && e.pad === padNum));
      const restNoSwap = rest.filter((e) => !(e.op === "swap" && e.ref === comp.ref && (e.a === padNum || e.b === padNum)));
      if (value === (originalNet || UNCONNECTED)) return restNoSwap;
      const next: PinEdit = value === UNCONNECTED
        ? { op: "disconnect", ref: comp.ref, pad: padNum }
        : { op: "set", ref: comp.ref, pad: padNum, net: value };
      return [...restNoSwap, next];
    });
  };

  const onSwapClick = (comp: PinComponent, padNum: string) => {
    setResult(null);
    setNote("");
    setApplyError("");
    if (!swapSource) {
      setSwapSource({ ref: comp.ref, pad: padNum });
      return;
    }
    if (swapSource.ref !== comp.ref) {
      setSwapSource({ ref: comp.ref, pad: padNum });
      setNote("引脚交换仅支持同一元件内的两个焊盘，已重新选择交换源。");
      return;
    }
    if (swapSource.pad === padNum) {
      setSwapSource(null);
      return;
    }
    const a = swapSource.pad;
    const b = padNum;
    const netA = displayNet(comp, a);
    const netB = displayNet(comp, b);
    if (netA === netB) {
      setSwapSource(null);
      setNote(`${comp.ref}.${a} 与 ${comp.ref}.${b} 在同一网络，无需交换。`);
      return;
    }
    setEdits((prev) => {
      const cleaned = prev.filter((e) => {
        if (e.ref !== comp.ref) return true;
        if (e.op === "set" && (e.pad === a || e.pad === b)) return false;
        if (e.op === "disconnect" && (e.pad === a || e.pad === b)) return false;
        if (e.op === "swap" && [e.a, e.b].some((p) => p === a || p === b)) return false;
        return true;
      });
      return [...cleaned, { op: "swap", ref: comp.ref, a, b }];
    });
    setSwapSource(null);
  };

  const addCustomNet = () => {
    const name = newNet.trim();
    if (!name) return;
    if (/\s/.test(name) || name.length > 40) {
      setNewNetError("网络名不能包含空白，且最长 40 个字符");
      return;
    }
    if (netNames.includes(name)) {
      setNewNetError(`网络「${name}」已存在`);
      return;
    }
    setCustomNets((prev) => [...prev, name]);
    setNewNet("");
    setNewNetError("");
    setNote(`已添加自定义网络「${name}」，可在焊盘下拉框中选择它；至少连接 2 个焊盘才会参与布线。`);
  };

  const apply = async () => {
    if (!edits.length || applying || busy) return;
    setApplying(true);
    setApplyError("");
    setNote("");
    try {
      const res = await studioApi.editPins(project.id, {
        edits,
        reroute: true,
        strategy: routeStrategy,
        chamfer: routeChamfer,
      });
      setResult(res.pin_edit_result);
      if (res.pin_edit_result.changed) {
        setEdits([]);
        setSwapSource(null);
        setCustomNets([]);
        onApplied(res);
      }
    } catch (err) {
      setApplyError(err instanceof Error ? err.message : String(err));
    } finally {
      setApplying(false);
    }
  };

  const busyNow = busy || applying;

  if (loading && !pins) {
    return (
      <div className="flex min-h-0 flex-1 items-center justify-center gap-2 text-[11.5px] text-muted">
        <Spinner className="text-accent" /> 正在载入元件引脚表…
      </div>
    );
  }

  if (loadError && !pins) {
    return (
      <EmptyState
        title="引脚表加载失败"
        hint={loadError}
        action={
          <button type="button" onClick={() => void loadPins()} className="mt-1 h-7 rounded-lg border border-line bg-white px-3 text-[11px] font-medium text-ink-soft hover:border-accent/50">
            重试
          </button>
        }
      />
    );
  }

  const totalPads = components.reduce((s, c) => s + c.pin_count, 0);
  const connectedPads = components.reduce((s, c) => s + c.connected_count, 0);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line/60 px-3 py-1.5">
        <span className="eyebrow text-[8px] text-muted">引脚编辑 · PIN EDITOR</span>
        <span className="text-[10px] text-muted">
          可逐脚改网络 / 新建网络 / 同元件两脚交换；应用后自动重建网表并重新布线（策略 {routeStrategy} · 倒角 {routeChamfer ? "开" : "关"}）
        </span>
        <span className="ml-auto flex items-center gap-1.5">
          {edits.length > 0 && (
            <Badge tone="warn">待应用修改 {edits.length}</Badge>
          )}
          <button
            type="button"
            onClick={() => {
              setEdits([]);
              setSwapSource(null);
              setResult(null);
              setNote("");
              setApplyError("");
            }}
            disabled={!edits.length || busyNow}
            className="inline-flex h-7 items-center rounded-lg border border-line bg-white px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
          >
            清空修改
          </button>
          <button
            type="button"
            onClick={() => void apply()}
            disabled={!edits.length || busyNow}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-2.5 text-[10.5px] font-semibold text-panel transition hover:bg-ink-soft disabled:opacity-45"
          >
            {busyNow ? <Spinner /> : (
              <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6" />
              </svg>
            )}
            {applying ? "应用并重新布线中…" : "应用并重新布线"}
          </button>
        </span>
      </div>

      {(note || applyError || result) && (
        <div className="shrink-0 space-y-1 px-3 py-2">
          {applyError && (
            <div className="rounded-lg border border-red-300 bg-red-50 px-2.5 py-1.5 text-[11px] leading-relaxed text-red-700">
              应用引脚修改失败：{applyError}
            </div>
          )}
          {note && (
            <div className="rounded-lg border border-line bg-paper/70 px-2.5 py-1.5 text-[11px] leading-relaxed text-ink-soft">{note}</div>
          )}
          {result && (
            <div className={cn("rounded-lg border px-2.5 py-1.5 text-[11px] leading-relaxed", result.changed ? "border-emerald-300/70 bg-emerald-50/70 text-emerald-900" : "border-amber-300 bg-amber-50 text-amber-900")}>
              {result.changed ? (
                <>
                  <b className="font-medium">已应用 {result.applied.length} 处引脚修改并重新布线</b>（r{project.revision}）：
                  {result.applied.join("；")}
                </>
              ) : (
                <b className="font-medium">没有生效的引脚修改。</b>
              )}
              {result.warnings.length > 0 && (
                <div className="mt-0.5 text-[10.5px] opacity-85">提示：{result.warnings.join("；")}</div>
              )}
            </div>
          )}
        </div>
      )}

      {/* body */}
      <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
        <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <StatTile label="元件数 / 焊盘数" value={`${components.length} / ${totalPads}`} sub={`已连接焊盘 ${connectedPads} · 未连接 ${totalPads - connectedPads}`} />
          <StatTile label="网络数" value={pins?.nets?.length ?? 0} sub={`含 ${pins?.nets?.filter((n) => n.class === "power").length ?? 0} 个电源网`} />
          <StatTile label="当前布线" value={`${project.summary.routed_connections}/${project.summary.total_connections}`} sub={`过孔 ${project.summary.vias} · 线长 ${project.summary.wire_length_mm} mm`} />
          <StatTile label="DRC 几何违规" value={project.summary.drc_geometry_violations} sub={`布线耗时 ${fmtMs(project.summary.route_elapsed_ms)}`} tone={project.summary.drc_geometry_violations === 0 ? "ok" : "err"} />
        </div>

        {/* type pages */}
        <div className="mt-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="按元件类型分页">
          <span className="eyebrow mr-1 text-[8px] text-muted">元件类型 · TYPE PAGES</span>
          <button
            type="button"
            onClick={() => {
              setTypeFilter(ALL_TYPES);
              setPage(1);
            }}
            aria-pressed={typeFilter === ALL_TYPES}
            className={cn(
              "inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[10.5px] font-medium transition",
              typeFilter === ALL_TYPES
                ? "border-ink bg-ink text-panel"
                : "border-line bg-white text-ink-soft hover:border-accent/50 hover:text-accent-dark",
            )}
          >
            全部
            <span className={cn("rounded-full px-1 font-mono text-[9px]", typeFilter === ALL_TYPES ? "bg-panel/15 text-panel" : "bg-ink/[0.06] text-muted")}>
              {components.length}
            </span>
          </button>
          {types.map((t) => {
            const active = typeFilter === t.name;
            const pending = pendingInType(t.name);
            return (
              <button
                key={t.name}
                type="button"
                onClick={() => {
                  setTypeFilter(t.name);
                  setPage(1);
                }}
                aria-pressed={active}
                className={cn(
                  "inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[10.5px] font-medium transition",
                  active
                    ? "border-ink bg-ink text-panel"
                    : "border-line bg-white text-ink-soft hover:border-accent/50 hover:text-accent-dark",
                )}
              >
                {t.name}
                <span className={cn("rounded-full px-1 font-mono text-[9px]", active ? "bg-panel/15 text-panel" : "bg-ink/[0.06] text-muted")}>{t.count}</span>
                {pending > 0 && (
                  <span
                    title={`该类型有 ${pending} 处待应用修改`}
                    className={cn("inline-block h-1.5 w-1.5 rounded-full", active ? "bg-amber-300" : "bg-amber-500")}
                  />
                )}
              </button>
            );
          })}
          <span className="ml-auto text-[10px] text-muted">
            {types.length} 类 · {components.length} 个元件
          </span>
        </div>

        <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,270px)_minmax(0,1fr)]">
          {/* component list */}
          <section className="rounded-xl border border-line/80 bg-white/80">
            <div className="border-b border-line/70 p-2">
              <input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="筛选位号 / 型号 / 封装，例如 U1、LED、排针"
                className="h-8 w-full rounded-lg border border-line bg-white px-2.5 text-[11px] text-ink outline-none placeholder:text-muted/80 focus:border-accent/60"
                aria-label="筛选元件"
              />
              <div className="mt-1 flex items-center gap-1.5 px-0.5 text-[9.5px] text-muted">
                <span className="truncate">
                  {typeFilter === ALL_TYPES ? "全部类型" : `类型：${typeFilter}`}
                  {search.trim() ? ` · 搜索“${search.trim()}”` : ""}
                </span>
                {(typeFilter !== ALL_TYPES || search.trim()) && (
                  <button
                    type="button"
                    onClick={() => {
                      setTypeFilter(ALL_TYPES);
                      setSearch("");
                      setPage(1);
                    }}
                    className="ml-auto shrink-0 rounded border border-line bg-white px-1.5 py-0.5 text-[9.5px] text-ink-soft transition hover:border-accent/50 hover:text-accent-dark"
                  >
                    重置筛选
                  </button>
                )}
              </div>
            </div>
            <ul className="scroll-slim max-h-[338px] overflow-auto p-1.5">
              {paged.length === 0 && (
                <li className="px-2 py-3 text-center text-[11px] text-muted">
                  {filtered.length === 0 && (typeFilter !== ALL_TYPES || search.trim())
                    ? "当前类型/搜索条件下没有匹配的元件"
                    : "没有匹配的元件"}
                </li>
              )}
              {paged.map((c) => {
                const active = c.ref === selectedRef;
                const stagedCount = editCountByRef.get(c.ref) || 0;
                return (
                  <li key={c.ref}>
                    <button
                      type="button"
                      data-testid={`pin-comp-${c.ref}`}
                      onClick={() => {
                        setSelectedRef(c.ref);
                        if (swapSource && swapSource.ref !== c.ref) setSwapSource(null);
                      }}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition",
                        active ? "bg-ink text-panel" : "text-ink-soft hover:bg-ink/[0.06]",
                      )}
                    >
                      <span className={cn("w-[42px] shrink-0 font-mono text-[11px] font-semibold", active ? "text-panel" : "text-ink")}>{c.ref}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[11px] font-medium">{c.value || c.mpn}</span>
                        <span className={cn("block truncate text-[9.5px]", active ? "text-panel/70" : "text-muted")}>
                          {c.package} · {c.connected_count}/{c.pin_count} 焊盘已连接
                        </span>
                      </span>
                      {stagedCount > 0 && (
                        <span
                          title={`该元件有 ${stagedCount} 处待应用修改`}
                          className={cn(
                            "shrink-0 rounded px-1 text-[9px] font-medium",
                            active ? "bg-amber-300/90 text-ink" : "bg-amber-100 text-amber-900",
                          )}
                        >
                          待改 {stagedCount}
                        </span>
                      )}
                      {c.part_code && (
                        <span className={cn("shrink-0 rounded px-1 font-mono text-[9px]", active ? "bg-panel/15 text-panel" : "bg-accent-soft text-accent-dark")}>{c.part_code}</span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
            <div className="flex items-center justify-between gap-1.5 border-t border-line/70 px-2 py-1.5 text-[10px] text-muted">
              <select
                aria-label="每页元件数"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="h-6 rounded-md border border-line bg-white px-1 text-[10px] text-ink-soft outline-none focus:border-accent/60"
              >
                {PAGE_SIZES.map((n) => (
                  <option key={n} value={n}>
                    每页 {n}
                  </option>
                ))}
              </select>
              <span className="tabular-nums">
                第 {safePage}/{totalPages} 页 · {filtered.length} 个
              </span>
              <span className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="上一页"
                  disabled={safePage <= 1}
                  onClick={() => setPage(safePage - 1)}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-white text-[12px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-35"
                >
                  ‹
                </button>
                <button
                  type="button"
                  aria-label="下一页"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage(safePage + 1)}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-white text-[12px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-35"
                >
                  ›
                </button>
              </span>
            </div>
          </section>

          {/* pin table */}
          <section className="min-w-0 rounded-xl border border-line/80 bg-white/80">
            {!selected ? (
              <div className="px-3 py-8 text-center text-[11.5px] text-muted">请选择一个元件查看它的焊盘与网络。</div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 border-b border-line/70 px-3 py-2">
                  <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-panel">{selected.ref}</span>
                  <span className="text-[12px] font-semibold text-ink">{selected.value}</span>
                  <span className="text-[10.5px] text-muted">{selected.display_role} · {selected.mpn} · {selected.package} · {selected.footprint_name || "封装"}</span>
                  <Badge tone="idle">{selected.pin_count} 焊盘</Badge>
                  <span className="ml-auto flex flex-wrap items-center gap-1.5">
                    <input
                      value={newNet}
                      onChange={(e) => {
                        setNewNet(e.target.value);
                        setNewNetError("");
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") addCustomNet();
                      }}
                      placeholder="新网络名，如 LED_STATUS"
                      className="h-7 w-[170px] rounded-lg border border-line bg-white px-2 text-[10.5px] text-ink outline-none placeholder:text-muted/70 focus:border-accent/60"
                      aria-label="新建网络名"
                    />
                    <button
                      type="button"
                      onClick={addCustomNet}
                      disabled={!newNet.trim()}
                      className="inline-flex h-7 items-center rounded-lg border border-line bg-white px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
                    >
                      + 新建网络
                    </button>
                  </span>
                </div>
                {newNetError && <div className="border-b border-line/70 bg-amber-50 px-3 py-1.5 text-[10.5px] text-amber-900">{newNetError}</div>}
                {swapSource && swapSource.ref === selected.ref && (
                  <div className="flex items-center justify-between gap-2 border-b border-line/70 bg-accent-soft/70 px-3 py-1.5 text-[10.5px] text-accent-dark">
                    <span>已选择交换源 <b className="font-mono">{swapSource.ref}.{swapSource.pad}</b>，请点击同一元件另一个焊盘上的「⇄」完成交换。</span>
                    <button type="button" onClick={() => setSwapSource(null)} className="shrink-0 rounded border border-line bg-white px-1.5 py-0.5 text-[10px] hover:border-accent/50">
                      取消
                    </button>
                  </div>
                )}
                <div className="scroll-slim max-h-[420px] overflow-auto">
                  <table className="w-full border-collapse text-left text-[11px]">
                    <thead className="sticky top-0 z-10 bg-panel/95 text-[10px] text-muted backdrop-blur">
                      <tr>
                        <th className="w-[64px] px-3 py-1.5 font-medium">焊盘</th>
                        <th className="w-[150px] px-2 py-1.5 font-medium">引脚名</th>
                        <th className="px-2 py-1.5 font-medium">网络（可改）</th>
                        <th className="w-[118px] px-2 py-1.5 text-right font-medium">操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.pads.map((pad) => {
                        const key = `${selected.ref}.${pad.num}`;
                        const staged = stagedSet.get(key);
                        const swapped = stagedSwapPads.has(key);
                        const isSwapSrc = swapSource?.ref === selected.ref && swapSource?.pad === pad.num;
                        const curNet = displayNet(selected, pad.num);
                        const dirty = Boolean(staged) || swapped;
                        return (
                          <tr key={pad.num} className={cn("border-t border-line/50", dirty && "bg-amber-50/60", isSwapSrc && "bg-accent-soft/70")}>
                            <td className="px-3 py-1.5 font-mono text-[10.5px] font-semibold text-ink">{pad.num}</td>
                            <td className="px-2 py-1.5 text-[10.5px] text-ink-soft">
                              <span className="block truncate" title={pad.name}>{pad.name || "—"}</span>
                            </td>
                            <td className="px-2 py-1.5">
                              <select
                                value={curNet}
                                disabled={busyNow || swapped}
                                onChange={(e) => onChangeNet(selected, pad.num, e.target.value, pad.net)}
                                className={cn(
                                  "h-6 w-full max-w-[260px] rounded-md border bg-white px-1.5 text-[10.5px] outline-none focus:border-accent/60 disabled:opacity-60",
                                  dirty ? "border-amber-400 text-amber-900" : "border-line text-ink",
                                )}
                                aria-label={`${selected.ref} 焊盘 ${pad.num} 网络`}
                              >
                                <option value={UNCONNECTED}>（未连接）</option>
                                {netNames.map((n) => (
                                  <option key={n} value={n}>
                                    {n}
                                  </option>
                                ))}
                              </select>
                              {swapped && <span className="ml-1 inline-block align-middle"><Badge tone="warn">交换中</Badge></span>}
                            </td>
                            <td className="px-2 py-1.5 text-right">
                              <button
                                type="button"
                                onClick={() => onSwapClick(selected, pad.num)}
                                disabled={busyNow || swapped}
                                title="同元件内交换两个焊盘的网络"
                                className={cn(
                                  "inline-flex h-6 items-center gap-1 rounded-md border px-2 text-[10px] font-medium transition disabled:opacity-45",
                                  isSwapSrc
                                    ? "border-accent bg-accent text-panel"
                                    : "border-line bg-white text-ink-soft hover:border-accent/50 hover:text-accent-dark",
                                )}
                              >
                                ⇄ {isSwapSrc ? "交换源" : "交换"}
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-3 py-2 text-[10px] text-muted">
                  <span>下拉框改网络 → 自动记录为「设置/断开」修改；「⇄」在同元件任意两焊盘间交换网络；支持新建自定义网络。</span>
                  <button type="button" onClick={onOpenLayout} className="shrink-0 rounded-md border border-line bg-white px-2 py-0.5 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
                    查看 2D 布线 →
                  </button>
                </div>
              </>
            )}
          </section>
        </div>

        {/* staged edits */}
        {edits.length > 0 && (
          <section className="mt-3 rounded-xl border border-amber-300/70 bg-amber-50/60 p-3">
            <div className="flex items-center justify-between gap-2">
              <div className="eyebrow text-amber-900">待应用修改 · PENDING EDITS（{edits.length}）</div>
              <span className="text-[10px] text-amber-900/80">应用后将重建网表、重新自动布线并刷新 DRC 与 3D 模型</span>
            </div>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {edits.map((e, i) => {
                const label = e.op === "swap"
                  ? `${e.ref}.${e.a} ⇄ ${e.ref}.${e.b}（交换网络）`
                  : e.op === "disconnect"
                    ? `断开 ${e.ref}.${e.pad}`
                    : `${e.ref}.${e.pad} → ${e.net}`;
                return (
                  <li key={`${e.op}-${e.ref}-${e.pad || e.a}-${i}`} className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-2 py-1 text-[10.5px] text-ink">
                    <span className="font-mono">{label}</span>
                    <button
                      type="button"
                      onClick={() => setEdits((prev) => prev.filter((_, idx) => idx !== i))}
                      disabled={busyNow}
                      aria-label={`移除修改 ${label}`}
                      className="rounded px-1 text-muted transition hover:bg-red-50 hover:text-red-600 disabled:opacity-40"
                    >
                      ×
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {result?.changed && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-300/70 bg-emerald-50/70 px-3 py-2 text-[11px] text-emerald-900">
            <span>
              重新布线完成（r{project.revision}）：布通 <b>{project.summary.routed_connections}/{project.summary.total_connections}</b> · 过孔 <b>{project.summary.vias}</b> · 线长 <b>{project.summary.wire_length_mm} mm</b> · 几何违规 <b>{project.summary.drc_geometry_violations}</b>
            </span>
            <button type="button" onClick={onOpenLayout} className="h-7 rounded-lg bg-ink px-2.5 text-[10.5px] font-semibold text-panel transition hover:bg-ink-soft">
              查看 2D 布线 →
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
