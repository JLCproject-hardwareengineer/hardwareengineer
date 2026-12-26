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
  /** Component ref to auto-select (e.g. clicked on the 2D board view). */
  focusRef?: string | null;
  onFocusHandled?: () => void;
}

const UNCONNECTED = "";
const ALL_TYPES = "__all__";
const PAGE_SIZES = [6, 8, 12, 20];
const PAD_SHAPES = ["rect", "ellipse", "oval", "circle", "roundrect"];
const PAD_LAYERS: { id: string; label: string }[] = [
  { id: "top", label: "顶层" },
  { id: "bottom", label: "底层" },
  { id: "multi", label: "通孔（多层）" },
];

const compType = (c: PinComponent): string => c.display_role || c.role || "其他元件";

function round3(v: number): number {
  return Math.round(v * 1000) / 1000;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

interface GeomPad {
  /** Stable identity (original pad number) used for selection. */
  key: string;
  /** Displayed pad number (may be a staged rename). */
  num: string;
  name: string;
  label: string;
  net: string | null;
  x: number;
  y: number;
  w: number;
  h: number;
  shape: string;
  layer: string;
  drill: number;
  staged?: "update" | "add";
}

function geomPads(comp: PinComponent): GeomPad[] {
  const n = comp.pads.length;
  return comp.pads.map((p, i) => {
    const has = Number.isFinite(p.x) && Number.isFinite(p.y);
    const w = Number.isFinite(p.w) && Number(p.w) > 0 ? Number(p.w) : 0.9;
    const h = Number.isFinite(p.h) && Number(p.h) > 0 ? Number(p.h) : 0.9;
    const drill = Number(p.drill) || 0;
    return {
      key: p.num,
      num: p.num,
      name: p.name || "",
      label: p.label || p.name || p.num,
      net: p.net ?? null,
      x: has ? Number(p.x) : (i - (n - 1) / 2) * 1.9,
      y: has ? Number(p.y) : 0,
      w,
      h,
      shape: p.shape || (drill > 0 ? "ellipse" : "rect"),
      layer: p.layer || (drill > 0 ? "multi" : "top"),
      drill,
    };
  });
}

interface PadDraft {
  x: string;
  y: string;
  w: string;
  h: string;
  drill: string;
  shape: string;
  layer: string;
  label: string;
  newNum: string;
}

function draftFromPad(p: GeomPad): PadDraft {
  return {
    x: String(round3(p.x)),
    y: String(round3(p.y)),
    w: String(round3(p.w)),
    h: String(round3(p.h)),
    drill: String(round3(p.drill)),
    shape: p.shape,
    layer: p.layer,
    label: p.label,
    newNum: p.num,
  };
}

function nextPadNumber(comp: PinComponent): string {
  let max = 0;
  for (const p of comp.pads) {
    const m = /^(\d+)$/.exec(String(p.num));
    if (m) max = Math.max(max, Number(m[1]));
  }
  return String(max + 1);
}

/* ------------------------------------------------------------------ */
/* Footprint canvas                                                    */
/* ------------------------------------------------------------------ */

interface FootprintCanvasProps {
  comp: PinComponent;
  pads: GeomPad[];
  selectedPad: string | null;
  netColor: (net: string | null) => string;
  onSelectPad: (key: string) => void;
  onMovePad: (key: string, x: number, y: number) => void;
}

function FootprintCanvas({ comp, pads, selectedPad, netColor, onSelectPad, onMovePad }: FootprintCanvasProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [preview, setPreview] = useState<{ key: string; x: number; y: number } | null>(null);
  const dragRef = useRef<{ key: string; startX: number; startY: number; ox: number; oy: number; scale: number; moved: boolean; lx: number; ly: number } | null>(null);

  const vb = useMemo(() => {
    let minX = -3;
    let maxX = 3;
    let minY = -3;
    let maxY = 3;
    const ext = (x0: number, y0: number, x1: number, y1: number) => {
      if (!Number.isFinite(x0) || !Number.isFinite(y0) || !Number.isFinite(x1) || !Number.isFinite(y1)) return;
      minX = Math.min(minX, x0, x1);
      maxX = Math.max(maxX, x0, x1);
      minY = Math.min(minY, y0, y1);
      maxY = Math.max(maxY, y0, y1);
    };
    for (const p of pads) ext(p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2);
    const cy = comp.courtyard_local;
    if (cy) ext(Number(cy.x0), Number(cy.y0), Number(cy.x1), Number(cy.y1));
    const b = comp.body;
    if (b && Number(b.w) > 0 && Number(b.d) > 0) {
      const bx = Number(b.cx) || 0;
      const by = Number(b.cy) || 0;
      ext(bx - Number(b.w) / 2, by - Number(b.d) / 2, bx + Number(b.w) / 2, by + Number(b.d) / 2);
    }
    const pad = Math.max(1.0, (maxX - minX) * 0.14, (maxY - minY) * 0.14);
    return { x: minX - pad, y: minY - pad, w: maxX - minX + pad * 2, h: maxY - minY + pad * 2 };
  }, [pads, comp]);

  const startDrag = (e: React.PointerEvent<SVGGElement>, p: GeomPad) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    onSelectPad(p.key);
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const scale = rect.width > 2 ? vb.w / rect.width : 1;
    dragRef.current = { key: p.key, startX: e.clientX, startY: e.clientY, ox: p.x, oy: p.y, scale, moved: false, lx: p.x, ly: p.y };
    if (typeof svg.setPointerCapture === "function") {
      try {
        svg.setPointerCapture(e.pointerId);
      } catch {
        /* ignore */
      }
    }
  };

  const onPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = (e.clientX - d.startX) * d.scale;
    const dy = (e.clientY - d.startY) * d.scale;
    if (!d.moved && Math.hypot(dx, dy) < 0.08) return;
    d.moved = true;
    d.lx = d.ox + dx;
    d.ly = d.oy + dy;
    setPreview({ key: d.key, x: d.lx, y: d.ly });
  };

  const onPointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    const d = dragRef.current;
    if (!d) return;
    dragRef.current = null;
    setPreview(null);
    if (typeof svgRef.current?.releasePointerCapture === "function") {
      try {
        svgRef.current?.releasePointerCapture(e.pointerId);
      } catch {
        /* ignore */
      }
    }
    if (d.moved) onMovePad(d.key, round3(d.lx), round3(d.ly));
  };

  const cy = comp.courtyard_local;
  const body = comp.body;
  const firstPad = pads[0];

  return (
    <div className="relative overflow-hidden rounded-xl border border-line/80 bg-paper/70">
      <div className="flex items-center justify-between gap-2 border-b border-line/60 px-2.5 py-1.5">
        <span className="eyebrow text-[8px] text-muted">封装视图 · FOOTPRINT CANVAS</span>
        <span className="text-[9.5px] text-muted">点击焊盘选择 · 拖动焊盘修改坐标（需「暂存焊盘修改」后应用）</span>
      </div>
      <svg
        ref={svgRef}
        data-testid="footprint-canvas"
        viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`}
        preserveAspectRatio="xMidYMid meet"
        className="block h-[268px] w-full touch-none select-none"
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        {/* origin crosshair */}
        <line x1={-0.6} y1={0} x2={0.6} y2={0} stroke="rgba(128,145,160,0.55)" strokeWidth={Math.max(0.02, vb.w / 900)} />
        <line x1={0} y1={-0.6} x2={0} y2={0.6} stroke="rgba(128,145,160,0.55)" strokeWidth={Math.max(0.02, vb.w / 900)} />

        {/* courtyard */}
        {cy && (
          <rect
            x={Number(cy.x0)}
            y={Number(cy.y0)}
            width={Math.max(0.1, Number(cy.x1) - Number(cy.x0))}
            height={Math.max(0.1, Number(cy.y1) - Number(cy.y0))}
            fill="none"
            stroke="rgba(128,145,160,0.85)"
            strokeWidth={Math.max(0.03, vb.w / 700)}
            strokeDasharray={`${vb.w / 90} ${vb.w / 140}`}
          />
        )}

        {/* component body */}
        {body && Number(body.w) > 0 && Number(body.d) > 0 && (
          <rect
            x={(Number(body.cx) || 0) - Number(body.w) / 2}
            y={(Number(body.cy) || 0) - Number(body.d) / 2}
            width={Number(body.w)}
            height={Number(body.d)}
            rx={Math.min(Number(body.w), Number(body.d)) * 0.1}
            fill="rgba(120,130,140,0.22)"
            stroke="rgba(128,145,160,0.9)"
            strokeWidth={Math.max(0.03, vb.w / 700)}
          />
        )}

        {/* pin-1 marker */}
        {firstPad && (
          <circle cx={firstPad.x - firstPad.w / 2 - 0.32} cy={firstPad.y} r={clamp(vb.w / 140, 0.1, 0.24)} fill="#10b981" opacity={0.9} />
        )}

        {/* pads */}
        {pads.map((p) => {
          const isSel = selectedPad === p.key;
          const dragging = preview?.key === p.key;
          const px = dragging ? preview.x : p.x;
          const py = dragging ? preview.y : p.y;
          const fill = p.staged === "add" ? "rgba(245,158,11,0.28)" : netColor(p.net);
          const stroke = isSel ? "#10b981" : p.staged ? "#f59e0b" : "rgba(15,23,42,0.6)";
          const sw = isSel ? Math.max(0.07, vb.w / 220) : Math.max(0.025, vb.w / 600);
          const round = p.shape === "circle" || p.shape === "round" || Math.abs(p.w - p.h) < 0.02;
          const ell = p.shape === "ellipse" || p.shape === "oval";
          const numFs = clamp(Math.min(p.w, p.h) * 0.72, 0.26, 0.62);
          const nameFs = clamp(Math.min(p.w, p.h) * 0.5, 0.24, 0.44);
          return (
            <g
              key={p.key}
              className="cursor-pointer"
              onPointerDown={(e) => startDrag(e, p)}
              data-pad={p.num}
              data-selected={isSel ? "true" : undefined}
            >
              <title>{`${comp.ref}.${p.num}${p.name ? " " + p.name : ""} · ${p.net || "未连接"} · (${p.x.toFixed(2)}, ${p.y.toFixed(2)}) mm · ${p.w.toFixed(2)}×${p.h.toFixed(2)} mm`}</title>
              {round ? (
                <circle cx={px} cy={py} r={Math.min(p.w, p.h) / 2} fill={fill} stroke={stroke} strokeWidth={sw} strokeDasharray={p.staged === "add" ? "0.3 0.2" : undefined} opacity={0.92} />
              ) : ell ? (
                <ellipse cx={px} cy={py} rx={p.w / 2} ry={p.h / 2} fill={fill} stroke={stroke} strokeWidth={sw} strokeDasharray={p.staged === "add" ? "0.3 0.2" : undefined} opacity={0.92} />
              ) : (
                <rect
                  x={px - p.w / 2}
                  y={py - p.h / 2}
                  width={p.w}
                  height={p.h}
                  rx={p.shape === "roundrect" ? Math.min(p.w, p.h) * 0.25 : Math.min(p.w, p.h) * 0.12}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={sw}
                  strokeDasharray={p.staged === "add" ? "0.3 0.2" : undefined}
                  opacity={0.92}
                />
              )}
              {p.drill > 0 && <circle cx={px} cy={py} r={Math.min(p.drill / 2, Math.min(p.w, p.h) / 2 - 0.02)} fill="rgba(10,14,13,0.92)" />}
              {p.drill <= 0 && (
                <text
                  x={px}
                  y={py}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize={numFs}
                  fontFamily="JetBrains Mono, Consolas, monospace"
                  fontWeight={700}
                  fill="#ffffff"
                  stroke="rgba(0,0,0,0.55)"
                  strokeWidth={numFs * 0.18}
                  paintOrder="stroke"
                  style={{ pointerEvents: "none" }}
                >
                  {p.num}
                </text>
              )}
              {pads.length <= 24 && p.label && p.label !== p.num && (
                <text
                  x={px}
                  y={py + p.h / 2 + nameFs * 1.15}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize={nameFs}
                  fontFamily="JetBrains Mono, Consolas, monospace"
                  fill="rgb(var(--ink-soft-rgb, 90 104 116))"
                  style={{ pointerEvents: "none" }}
                >
                  {p.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 border-t border-line/60 px-2.5 py-1 text-[9.5px] text-muted">
        <span>{pads.length} 个焊盘</span>
        {firstPad && <span>绿色圆点 = 1 脚位置</span>}
        {comp.footprint_modified && <span className="font-medium text-amber-700">封装已修改（可「恢复原始封装」）</span>}
        <span className="ml-auto font-mono">
          {selectedPad ? `已选焊盘 ${selectedPad}` : "未选择焊盘"}
        </span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Main panel                                                          */
/* ------------------------------------------------------------------ */

export function PinEditorPanel({ project, busy, routeStrategy, routeChamfer, onApplied, onOpenLayout, focusRef, onFocusHandled }: Props) {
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
  const focusRefRef = useRef<string | null | undefined>(focusRef);
  focusRefRef.current = focusRef;
  const onFocusHandledRef = useRef(onFocusHandled);
  onFocusHandledRef.current = onFocusHandled;
  const [edits, setEdits] = useState<PinEdit[]>([]);
  const [swapSource, setSwapSource] = useState<{ ref: string; pad: string } | null>(null);
  const [customNets, setCustomNets] = useState<string[]>([]);
  const [newNet, setNewNet] = useState("");
  const [newNetError, setNewNetError] = useState("");
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState("");
  const [result, setResult] = useState<PinEditResult | null>(null);
  const [note, setNote] = useState("");
  // geometry editing state
  const [padSel, setPadSel] = useState<string | null>(null);
  const [padDraft, setPadDraft] = useState<PadDraft | null>(null);
  const [newPadNum, setNewPadNum] = useState("1");
  const [moveDraft, setMoveDraft] = useState<{ x: string; y: string; rotation: number }>({ x: "0", y: "0", rotation: 0 });
  const [confirmKey, setConfirmKey] = useState<string | null>(null);

  const loadPins = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const data = await studioApi.projectPins(project.id);
      const isNewProject = loadedProjectRef.current !== project.id;
      loadedProjectRef.current = project.id;
      setPins(data);
      const currentRef = selectedRefRef.current;
      const wanted = focusRefRef.current;
      const focusComp = wanted ? data.components.find((c) => c.ref === wanted) : undefined;
      let targetRef = "";
      if (!isNewProject && currentRef && data.components.some((c) => c.ref === currentRef)) {
        targetRef = currentRef;
      } else if (focusComp) {
        targetRef = focusComp.ref;
      } else {
        const mcu = data.components.find((c) => String(c.role || "").startsWith("mcu_"));
        targetRef = mcu?.ref || data.components[0]?.ref || "";
      }
      setSelectedRef(targetRef);
      if (isNewProject || focusComp) {
        setTypeFilter(ALL_TYPES);
        setSearch("");
        const idx = data.components.findIndex((c) => c.ref === targetRef);
        setPage(idx >= 0 ? Math.floor(idx / pageSizeRef.current) + 1 : 1);
      }
      if (wanted) onFocusHandledRef.current?.();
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
    setPadSel(null);
    setPadDraft(null);
    setConfirmKey(null);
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

  // React to a new focus request coming from the 2D board view while mounted.
  useEffect(() => {
    if (!focusRef || !pins) return;
    if (pins.components.some((c) => c.ref === focusRef)) {
      setTypeFilter(ALL_TYPES);
      setSearch("");
      setSelectedRef(focusRef);
      const idx = pins.components.findIndex((c) => c.ref === focusRef);
      if (idx >= 0) setPage(Math.floor(idx / pageSizeRef.current) + 1);
    }
    onFocusHandledRef.current?.();
  }, [focusRef, pins]);

  const selected = components.find((c) => c.ref === selectedRef) || null;
  const netNames = useMemo(() => {
    const base = (pins?.nets || []).map((n) => n.name);
    for (const n of customNets) if (!base.includes(n)) base.push(n);
    return base;
  }, [pins, customNets]);

  const netColorMap = useMemo(() => {
    const m = new Map<string, string>();
    for (const n of pins?.nets || []) if (n.color) m.set(n.name, n.color);
    return m;
  }, [pins]);
  const netColor = useCallback((net: string | null): string => (net && netColorMap.get(net)) || "#b08a3e", [netColorMap]);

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

  // Reset per-component geometry drafts when the component / pad changes.
  useEffect(() => {
    setPadSel(null);
    setPadDraft(null);
    setConfirmKey(null);
  }, [selectedRef]);

  useEffect(() => {
    setConfirmKey(null);
    if (!selected) {
      setNewPadNum("1");
      setMoveDraft({ x: "0", y: "0", rotation: 0 });
      return;
    }
    setNewPadNum(nextPadNumber(selected));
    setMoveDraft({ x: String(round3(Number(selected.x) || 0)), y: String(round3(Number(selected.y) || 0)), rotation: Number(selected.rotation) || 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRef, selected?.pads, selected?.x, selected?.y, selected?.rotation]);

  useEffect(() => {
    if (!padSel || !selected) {
      setPadDraft(null);
      return;
    }
    const base = geomPads(selected).find((p) => p.key === padSel);
    if (!base) {
      setPadDraft(null);
      return;
    }
    const staged = edits.find((e) => e.ref === selected.ref && e.op === "update_pad" && e.pad === padSel);
    const effective: GeomPad = staged
      ? {
          ...base,
          x: staged.x ?? base.x,
          y: staged.y ?? base.y,
          w: staged.w ?? base.w,
          h: staged.h ?? base.h,
          drill: staged.drill ?? base.drill,
          shape: staged.shape ?? base.shape,
          layer: staged.layer ?? base.layer,
          label: staged.label ?? base.label,
          num: staged.new_num ?? base.num,
        }
      : base;
    setPadDraft(draftFromPad(effective));
    // Only re-init when the selected pad/component changes, not on every staged edit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [padSel, selectedRef, selected?.pads]);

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

  /* ---------------- staged edit helpers (geometry ops) ---------------- */

  const stageEdit = (next: PinEdit) => {
    setResult(null);
    setNote("");
    setApplyError("");
    setEdits((prev) => {
      const out = prev.filter((e) => {
        if (e.ref !== next.ref) return true;
        switch (next.op) {
          case "set":
          case "disconnect":
          case "connect":
            if ((e.op === "set" || e.op === "disconnect" || e.op === "connect") && e.pad === next.pad) return false;
            if (e.op === "swap" && (e.a === next.pad || e.b === next.pad)) return false;
            return true;
          case "update_pad":
            if (e.op === "update_pad" && e.pad === next.pad) return false;
            if (next.new_num && next.new_num !== next.pad) {
              if ((e.op === "set" || e.op === "disconnect" || e.op === "connect") && e.pad === next.pad) return false;
              if (e.op === "swap" && (e.a === next.pad || e.b === next.pad)) return false;
            }
            return true;
          case "remove_pad":
            if (e.pad === next.pad && ["update_pad", "remove_pad", "set", "disconnect", "connect"].includes(e.op)) return false;
            if (e.op === "swap" && (e.a === next.pad || e.b === next.pad)) return false;
            return true;
          case "add_pad":
            if (e.op === "add_pad" && e.pad === next.pad) return false;
            return true;
          case "reset_footprint":
            return !["update_pad", "remove_pad", "add_pad", "reset_footprint"].includes(e.op);
          case "move_comp":
            return e.op !== "move_comp";
          default:
            return true;
        }
      });
      return [...out, next];
    });
  };

  const stageUpdatePad = (ref: string, pad: string, patch: Partial<PinEdit>) => {
    setResult(null);
    setNote("");
    setApplyError("");
    setEdits((prev) => {
      const idx = prev.findIndex((e) => e.ref === ref && e.op === "update_pad" && e.pad === pad);
      const base: PinEdit = idx >= 0 ? { ...prev[idx] } : { op: "update_pad", ref, pad };
      const merged: PinEdit = { ...base, ...patch };
      let out = prev.filter((e) => !(e.ref === ref && e.op === "update_pad" && e.pad === pad));
      if (merged.new_num && merged.new_num !== pad) {
        out = out.filter(
          (e) =>
            !(e.ref === ref && (e.op === "set" || e.op === "disconnect" || e.op === "connect") && e.pad === pad) &&
            !(e.ref === ref && e.op === "swap" && (e.a === pad || e.b === pad)),
        );
      }
      return [...out, merged];
    });
  };

  const stagePadDraft = () => {
    if (!selected || !padSel || !padDraft) return;
    const base = geomPads(selected).find((p) => p.key === padSel);
    if (!base) return;
    const staged = edits.find((e) => e.ref === selected.ref && e.op === "update_pad" && e.pad === padSel);
    const eff: GeomPad = staged
      ? {
          ...base,
          x: staged.x ?? base.x,
          y: staged.y ?? base.y,
          w: staged.w ?? base.w,
          h: staged.h ?? base.h,
          drill: staged.drill ?? base.drill,
          shape: staged.shape ?? base.shape,
          layer: staged.layer ?? base.layer,
          label: staged.label ?? base.label,
          num: staged.new_num ?? base.num,
        }
      : base;
    const nx = Number(padDraft.x);
    const ny = Number(padDraft.y);
    const nw = Number(padDraft.w);
    const nh = Number(padDraft.h);
    const nd = Number(padDraft.drill);
    if (!Number.isFinite(nx) || !Number.isFinite(ny) || Math.abs(nx) > 60 || Math.abs(ny) > 60) {
      setNote("焊盘 X / Y 需为 -60 ~ 60 mm 的数值");
      return;
    }
    if (!Number.isFinite(nw) || !Number.isFinite(nh) || nw < 0.15 || nh < 0.15 || nw > 25 || nh > 25) {
      setNote("焊盘宽 / 高需在 0.15 ~ 25 mm 之间");
      return;
    }
    if (!Number.isFinite(nd) || nd < 0 || nd > 10) {
      setNote("钻孔直径需在 0 ~ 10 mm 之间（0 表示无钻孔）");
      return;
    }
    const newNumTrim = padDraft.newNum.trim();
    if (newNumTrim && /\s/.test(newNumTrim)) {
      setNote("焊盘编号不能包含空白");
      return;
    }
    if (newNumTrim && newNumTrim !== padSel && selected.pads.some((p) => p.num === newNumTrim)) {
      setNote(`焊盘编号「${newNumTrim}」已存在，请使用其他编号`);
      return;
    }
    const patch: Partial<PinEdit> = {};
    if (Math.abs(nx - eff.x) > 1e-6) patch.x = round3(nx);
    if (Math.abs(ny - eff.y) > 1e-6) patch.y = round3(ny);
    if (Math.abs(nw - eff.w) > 1e-6) patch.w = round3(nw);
    if (Math.abs(nh - eff.h) > 1e-6) patch.h = round3(nh);
    if (Math.abs(nd - eff.drill) > 1e-6) patch.drill = round3(nd);
    if (padDraft.shape !== eff.shape) patch.shape = padDraft.shape;
    if (padDraft.layer !== eff.layer) patch.layer = padDraft.layer;
    const labelTrim = padDraft.label.trim();
    if (labelTrim !== (eff.label || "")) patch.label = labelTrim;
    if (newNumTrim && newNumTrim !== eff.num) patch.new_num = newNumTrim;
    if (Object.keys(patch).length === 0) {
      setNote("焊盘参数没有变化，无需加入待应用修改。");
      return;
    }
    stageUpdatePad(selected.ref, padSel, patch);
    setNote(`已暂存 ${selected.ref}.${padSel} 焊盘修改；点击「应用并重新布线」后重建封装几何、网表、DRC 与 3D 模型。`);
  };

  const onSelectPad = (key: string) => {
    setConfirmKey(null);
    setPadSel(key);
  };

  const onMovePad = (key: string, x: number, y: number) => {
    if (!selected) return;
    stageUpdatePad(selected.ref, key, { x, y });
    setPadSel(key);
    setPadDraft((prev) => (prev && padSel === key ? { ...prev, x: String(round3(x)), y: String(round3(y)) } : prev));
    setNote(`${selected.ref}.${key} 已拖动到 (${x.toFixed(2)}, ${y.toFixed(2)}) mm，待应用。`);
  };

  const stageAddPad = () => {
    if (!selected) return;
    const num = newPadNum.trim();
    if (!num) {
      setNote("请填写新增焊盘的编号");
      return;
    }
    if (/\s/.test(num) || num.length > 20) {
      setNote("焊盘编号不能包含空白，且最长 20 个字符");
      return;
    }
    if (selected.pads.some((p) => p.num === num) || edits.some((e) => e.ref === selected.ref && e.op === "add_pad" && e.pad === num)) {
      setNote(`焊盘编号「${num}」已存在，请使用其他编号`);
      return;
    }
    stageEdit({ op: "add_pad", ref: selected.ref, pad: num });
    setNote(`已暂存为 ${selected.ref} 新增焊盘 ${num}（默认位于封装右侧，1.4×1.4 mm 矩形焊盘，可在表格中改网络）。`);
  };

  const stageRemovePad = () => {
    if (!selected || !padSel) return;
    const key = `remove:${selected.ref}.${padSel}`;
    if (confirmKey !== key) {
      setConfirmKey(key);
      return;
    }
    setConfirmKey(null);
    stageEdit({ op: "remove_pad", ref: selected.ref, pad: padSel });
    setNote(`已暂存删除 ${selected.ref} 焊盘 ${padSel}（其网络连接一并移除）。`);
    setPadSel(null);
    setPadDraft(null);
  };

  const stageResetFootprint = () => {
    if (!selected) return;
    const key = `reset:${selected.ref}`;
    if (confirmKey !== key) {
      setConfirmKey(key);
      return;
    }
    setConfirmKey(null);
    stageEdit({ op: "reset_footprint", ref: selected.ref });
    setPadSel(null);
    setPadDraft(null);
    setNote(`已暂存恢复 ${selected.ref} 的原始封装；点击「应用并重新布线」后生效。`);
  };

  const stageMoveComp = () => {
    if (!selected) return;
    const nx = Number(moveDraft.x);
    const ny = Number(moveDraft.y);
    if (!Number.isFinite(nx) || !Number.isFinite(ny) || nx < -100 || nx > 400 || ny < -100 || ny > 400) {
      setNote("元件 X / Y 需为 -100 ~ 400 mm 的数值");
      return;
    }
    const curX = Number(selected.x) || 0;
    const curY = Number(selected.y) || 0;
    const curR = Number(selected.rotation) || 0;
    if (Math.abs(nx - curX) < 1e-6 && Math.abs(ny - curY) < 1e-6 && moveDraft.rotation === curR) {
      setNote("元件位置与姿态没有变化。");
      return;
    }
    stageEdit({ op: "move_comp", ref: selected.ref, x: round3(nx), y: round3(ny), rotation: moveDraft.rotation });
    setNote(`已暂存 ${selected.ref} 位置 (${round3(nx)}, ${round3(ny)}) mm / 旋转 ${moveDraft.rotation}°；应用后重新计算焊盘世界坐标、DRC 与 3D 模型。`);
  };

  /* ---------------- derived canvas data ---------------- */

  const basePads = useMemo(() => (selected ? geomPads(selected) : []), [selected]);
  const viewPads = useMemo<GeomPad[]>(() => {
    if (!selected) return [];
    const out: GeomPad[] = [];
    for (const p of basePads) {
      const rem = edits.find((e) => e.ref === selected.ref && e.op === "remove_pad" && e.pad === p.key);
      if (rem) continue;
      const up = edits.find((e) => e.ref === selected.ref && e.op === "update_pad" && e.pad === p.key);
      if (!up) {
        out.push(p);
        continue;
      }
      out.push({
        ...p,
        num: up.new_num ?? p.num,
        x: up.x ?? p.x,
        y: up.y ?? p.y,
        w: up.w ?? p.w,
        h: up.h ?? p.h,
        drill: up.drill ?? p.drill,
        shape: up.shape ?? p.shape,
        layer: up.layer ?? p.layer,
        label: up.label ?? p.label,
        net: up.net !== undefined ? up.net : p.net,
        staged: "update",
      });
    }
    let maxRight = 0;
    for (const p of out) maxRight = Math.max(maxRight, p.x + p.w / 2);
    let added = 0;
    for (const e of edits) {
      if (e.ref !== selected.ref || e.op !== "add_pad") continue;
      added += 1;
      out.push({
        key: `__new__${e.pad || added}`,
        num: e.pad || `new${added}`,
        name: "",
        label: e.label || e.pad || "new",
        net: e.net ?? null,
        x: e.x ?? maxRight + 1.8 + (added - 1) * 1.9,
        y: e.y ?? 0,
        w: e.w ?? 1.4,
        h: e.h ?? 1.4,
        shape: e.shape ?? (e.drill ? "ellipse" : "rect"),
        layer: e.layer ?? (e.drill ? "multi" : "top"),
        drill: e.drill ?? 0,
        staged: "add",
      });
    }
    return out;
  }, [selected, basePads, edits]);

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
          <button type="button" onClick={() => void loadPins()} className="mt-1 h-7 rounded-lg border border-line bg-surface px-3 text-[11px] font-medium text-ink-soft hover:border-accent/50">
            重试
          </button>
        }
      />
    );
  }

  const totalPads = components.reduce((s, c) => s + c.pin_count, 0);
  const connectedPads = components.reduce((s, c) => s + c.connected_count, 0);

  const editLabel = (e: PinEdit): string => {
    switch (e.op) {
      case "swap":
        return `${e.ref}.${e.a} ⇄ ${e.ref}.${e.b}（交换网络）`;
      case "disconnect":
        return `断开 ${e.ref}.${e.pad}`;
      case "connect":
        return `${e.ref}.${e.pad} → ${e.net}`;
      case "update_pad": {
        const parts: string[] = [];
        if (e.new_num) parts.push(`编号 ${e.pad}→${e.new_num}`);
        if (e.x !== undefined || e.y !== undefined) parts.push(`位置 (${e.x ?? "?"}, ${e.y ?? "?"}) mm`);
        if (e.w !== undefined || e.h !== undefined) parts.push(`尺寸 ${e.w ?? "?"}×${e.h ?? "?"} mm`);
        if (e.drill !== undefined) parts.push(`钻孔 ${e.drill} mm`);
        if (e.shape) parts.push(`形状 ${e.shape}`);
        if (e.layer) parts.push(`图层 ${e.layer}`);
        if (e.label !== undefined) parts.push(`标签 ${e.label || "（清除）"}`);
        return `${e.ref}.${e.pad} 焊盘修改${parts.length ? `（${parts.join("，")}）` : ""}`;
      }
      case "add_pad":
        return `${e.ref} 新增焊盘 ${e.pad ?? ""}${e.net ? ` → ${e.net}` : ""}`;
      case "remove_pad":
        return `${e.ref} 删除焊盘 ${e.pad}`;
      case "reset_footprint":
        return `${e.ref} 恢复原始封装`;
      case "move_comp":
        return `${e.ref} 位置 (${e.x ?? "?"}, ${e.y ?? "?"}) mm · 旋转 ${e.rotation ?? 0}°`;
      default:
        return `${e.ref}.${e.pad ?? ""} → ${e.net ?? ""}`;
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line/60 px-3 py-1.5">
        <span className="eyebrow text-[8px] text-muted">引脚编辑 · PIN EDITOR</span>
        <span className="text-[10px] text-muted">
          可逐脚改网络 / 新建网络 / 同元件两脚交换；封装画布可看每脚、拖焊盘、改几何 / 重命名 / 增删焊盘 / 恢复原始封装 / 移动元件；应用后自动重建网表并重新布线（策略 {routeStrategy} · 倒角 {routeChamfer ? "开" : "关"}）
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
              setConfirmKey(null);
            }}
            disabled={!edits.length || busyNow}
            className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
          >
            清空修改
          </button>
          <button
            type="button"
            onClick={() => void apply()}
            disabled={!edits.length || busyNow}
            className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-2.5 text-[10.5px] font-semibold text-panel transition hover:opacity-90 disabled:opacity-45"
          >
            {busyNow ? <Spinner /> : (
              <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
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
                  <b className="font-medium">已应用 {result.applied.length} 处引脚修改并重新布线</b>（r{project.revision}）{result.geometry_changed ? " · 含封装几何变更" : ""}：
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
                : "border-line bg-surface text-ink-soft hover:border-accent/50 hover:text-accent-dark",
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
                    : "border-line bg-surface text-ink-soft hover:border-accent/50 hover:text-accent-dark",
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
          <section className="rounded-xl border border-line/80 bg-surface/80">
            <div className="border-b border-line/70 p-2">
              <input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="筛选位号 / 型号 / 封装，例如 U1、LED、排针"
                className="h-8 w-full rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink outline-none placeholder:text-muted/80 focus:border-accent/60"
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
                    className="ml-auto shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 text-[9.5px] text-ink-soft transition hover:border-accent/50 hover:text-accent-dark"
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
                className="h-6 rounded-md border border-line bg-surface px-1 text-[10px] text-ink-soft outline-none focus:border-accent/60"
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
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-surface text-[12px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-35"
                >
                  ‹
                </button>
                <button
                  type="button"
                  aria-label="下一页"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage(safePage + 1)}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md border border-line bg-surface text-[12px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-35"
                >
                  ›
                </button>
              </span>
            </div>
          </section>

          {/* pin table */}
          <section className="min-w-0 rounded-xl border border-line/80 bg-surface/80">
            {!selected ? (
              <div className="px-3 py-8 text-center text-[11.5px] text-muted">请选择一个元件查看它的焊盘与网络。</div>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2 border-b border-line/70 px-3 py-2">
                  <span className="rounded-md bg-ink px-1.5 py-0.5 font-mono text-[11px] font-semibold text-panel">{selected.ref}</span>
                  <span className="text-[12px] font-semibold text-ink">{selected.value}</span>
                  <span className="text-[10.5px] text-muted">{selected.display_role} · {selected.mpn} · {selected.package} · {selected.footprint_name || "封装"}</span>
                  <Badge tone="idle">{selected.pin_count} 焊盘</Badge>
                  {selected.footprint_modified && <Badge tone="warn">封装已修改</Badge>}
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
                      className="h-7 w-[170px] rounded-lg border border-line bg-surface px-2 text-[10.5px] text-ink outline-none placeholder:text-muted/70 focus:border-accent/60"
                      aria-label="新建网络名"
                    />
                    <button
                      type="button"
                      onClick={addCustomNet}
                      disabled={!newNet.trim()}
                      className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
                    >
                      + 新建网络
                    </button>
                  </span>
                </div>
                {newNetError && <div className="border-b border-line/70 bg-amber-50 px-3 py-1.5 text-[10.5px] text-amber-900">{newNetError}</div>}
                {swapSource && swapSource.ref === selected.ref && (
                  <div className="flex items-center justify-between gap-2 border-b border-line/70 bg-accent-soft/70 px-3 py-1.5 text-[10.5px] text-accent-dark">
                    <span>已选择交换源 <b className="font-mono">{swapSource.ref}.{swapSource.pad}</b>，请点击同一元件另一个焊盘上的「⇄」完成交换。</span>
                    <button type="button" onClick={() => setSwapSource(null)} className="shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] hover:border-accent/50">
                      取消
                    </button>
                  </div>
                )}

                {/* footprint canvas + geometry editor */}
                <div className="grid gap-3 border-b border-line/70 p-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,300px)]">
                  <div className="min-w-0 space-y-2">
                    <FootprintCanvas
                      comp={selected}
                      pads={viewPads}
                      selectedPad={padSel}
                      netColor={netColor}
                      onSelectPad={onSelectPad}
                      onMovePad={onMovePad}
                    />
                    <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-line/70 bg-surface/70 px-2 py-1.5 text-[10px] text-muted">
                      <span className="eyebrow text-[8px]">元件位置 · PLACE</span>
                      <label className="flex items-center gap-1">
                        X
                        <input
                          value={moveDraft.x}
                          onChange={(e) => setMoveDraft((d) => ({ ...d, x: e.target.value }))}
                          inputMode="decimal"
                          aria-label="元件 X 坐标"
                          className="h-6 w-14 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60"
                        />
                        mm
                      </label>
                      <label className="flex items-center gap-1">
                        Y
                        <input
                          value={moveDraft.y}
                          onChange={(e) => setMoveDraft((d) => ({ ...d, y: e.target.value }))}
                          inputMode="decimal"
                          aria-label="元件 Y 坐标"
                          className="h-6 w-14 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60"
                        />
                        mm
                      </label>
                      <label className="flex items-center gap-1">
                        旋转
                        <select
                          value={moveDraft.rotation}
                          onChange={(e) => setMoveDraft((d) => ({ ...d, rotation: Number(e.target.value) }))}
                          aria-label="元件旋转角度"
                          className="h-6 rounded-md border border-line bg-surface px-1 text-[10.5px] text-ink outline-none focus:border-accent/60"
                        >
                          {[0, 90, 180, 270].map((r) => (
                            <option key={r} value={r}>{r}°</option>
                          ))}
                        </select>
                      </label>
                      <button
                        type="button"
                        onClick={stageMoveComp}
                        disabled={busyNow}
                        className="ml-auto inline-flex h-6 items-center rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
                      >
                        应用位置 / 姿态
                      </button>
                    </div>
                  </div>

                  {/* pad editor */}
                  <div className="min-w-0 space-y-2">
                    <div className="rounded-xl border border-line/80 bg-surface/70 p-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="eyebrow text-[8px] text-muted">焊盘属性 · PAD EDITOR</span>
                        {padSel && (
                          <span className="rounded bg-ink px-1.5 py-0.5 font-mono text-[10px] font-semibold text-panel">{selected.ref}.{padSel}</span>
                        )}
                      </div>
                      {!padSel || !padDraft ? (
                        <div className="mt-2 text-[10.5px] leading-relaxed text-muted">
                          在封装画布或下方表格中点击一个焊盘，即可编辑坐标 / 尺寸 / 钻孔 / 形状 / 图层 / 标签 / 编号，或删除该焊盘。拖动画布中的焊盘可直接修改坐标。
                        </div>
                      ) : (
                        <div className="mt-2 space-y-1.5">
                          <div className="grid grid-cols-2 gap-1.5">
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">X</span>
                              <input value={padDraft.x} onChange={(e) => setPadDraft({ ...padDraft, x: e.target.value })} inputMode="decimal" aria-label="焊盘 X 坐标" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                              <span className="font-mono text-[9px]">mm</span>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">Y</span>
                              <input value={padDraft.y} onChange={(e) => setPadDraft({ ...padDraft, y: e.target.value })} inputMode="decimal" aria-label="焊盘 Y 坐标" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                              <span className="font-mono text-[9px]">mm</span>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">宽</span>
                              <input value={padDraft.w} onChange={(e) => setPadDraft({ ...padDraft, w: e.target.value })} inputMode="decimal" aria-label="焊盘宽度" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                              <span className="font-mono text-[9px]">mm</span>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">高</span>
                              <input value={padDraft.h} onChange={(e) => setPadDraft({ ...padDraft, h: e.target.value })} inputMode="decimal" aria-label="焊盘高度" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                              <span className="font-mono text-[9px]">mm</span>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">钻孔</span>
                              <input value={padDraft.drill} onChange={(e) => setPadDraft({ ...padDraft, drill: e.target.value })} inputMode="decimal" aria-label="焊盘钻孔" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                              <span className="font-mono text-[9px]">mm</span>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">形状</span>
                              <select value={padDraft.shape} onChange={(e) => setPadDraft({ ...padDraft, shape: e.target.value })} aria-label="焊盘形状" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1 text-[10.5px] text-ink outline-none focus:border-accent/60">
                                {PAD_SHAPES.map((s) => (
                                  <option key={s} value={s}>{s}</option>
                                ))}
                              </select>
                            </label>
                          </div>
                          <div className="grid grid-cols-2 gap-1.5">
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">图层</span>
                              <select value={padDraft.layer} onChange={(e) => setPadDraft({ ...padDraft, layer: e.target.value })} aria-label="焊盘图层" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1 text-[10.5px] text-ink outline-none focus:border-accent/60">
                                {PAD_LAYERS.map((l) => (
                                  <option key={l.id} value={l.id}>{l.label}</option>
                                ))}
                              </select>
                            </label>
                            <label className="flex items-center gap-1 text-[10px] text-muted">
                              <span className="w-8 shrink-0">编号</span>
                              <input value={padDraft.newNum} onChange={(e) => setPadDraft({ ...padDraft, newNum: e.target.value })} aria-label="焊盘新编号" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60" />
                            </label>
                          </div>
                          <label className="flex items-center gap-1 text-[10px] text-muted">
                            <span className="w-8 shrink-0">标签</span>
                            <input value={padDraft.label} onChange={(e) => setPadDraft({ ...padDraft, label: e.target.value })} placeholder="引脚标签（如 VBUS / GND）" aria-label="引脚标签" className="h-6 min-w-0 flex-1 rounded-md border border-line bg-surface px-1.5 text-[10.5px] text-ink outline-none placeholder:text-muted/60 focus:border-accent/60" />
                          </label>
                          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                            <button
                              type="button"
                              onClick={stagePadDraft}
                              disabled={busyNow}
                              className="inline-flex h-6 items-center rounded-md border border-accent/45 bg-accent-soft px-2 text-[10px] font-medium text-accent-dark transition hover:border-accent disabled:opacity-40"
                            >
                              暂存焊盘修改
                            </button>
                            <button
                              type="button"
                              onClick={stageRemovePad}
                              disabled={busyNow}
                              className={cn(
                                "inline-flex h-6 items-center rounded-md border px-2 text-[10px] font-medium transition disabled:opacity-40",
                                confirmKey === `remove:${selected.ref}.${padSel}`
                                  ? "border-red-400 bg-red-500 text-white"
                                  : "border-line bg-surface text-ink-soft hover:border-red-400 hover:text-red-600",
                              )}
                            >
                              {confirmKey === `remove:${selected.ref}.${padSel}` ? "确认删除焊盘？" : "删除焊盘"}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPadSel(null);
                                setPadDraft(null);
                                setConfirmKey(null);
                              }}
                              className="inline-flex h-6 items-center rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-muted transition hover:border-accent/50 hover:text-ink-soft"
                            >
                              取消选择
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="rounded-xl border border-line/80 bg-surface/70 p-2.5">
                      <div className="eyebrow text-[8px] text-muted">封装操作 · FOOTPRINT</div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <label className="flex items-center gap-1 text-[10px] text-muted">
                          <span className="shrink-0">新焊盘号</span>
                          <input
                            value={newPadNum}
                            onChange={(e) => setNewPadNum(e.target.value)}
                            aria-label="新增焊盘编号"
                            className="h-6 w-16 rounded-md border border-line bg-surface px-1.5 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60"
                          />
                        </label>
                        <button
                          type="button"
                          onClick={stageAddPad}
                          disabled={busyNow}
                          className="inline-flex h-6 items-center rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
                        >
                          ＋ 新增焊盘
                        </button>
                        {selected.original_available && (
                          <button
                            type="button"
                            onClick={stageResetFootprint}
                            disabled={busyNow}
                            className={cn(
                              "inline-flex h-6 items-center rounded-md border px-2 text-[10px] font-medium transition disabled:opacity-40",
                              confirmKey === `reset:${selected.ref}`
                                ? "border-red-400 bg-red-500 text-white"
                                : "border-line bg-surface text-ink-soft hover:border-amber-400 hover:text-amber-700",
                            )}
                          >
                            {confirmKey === `reset:${selected.ref}` ? "确认恢复原始封装？" : "恢复原始封装"}
                          </button>
                        )}
                      </div>
                      <div className="mt-1.5 text-[9.5px] leading-relaxed text-muted">
                        新增焊盘默认放在封装右侧 1.4×1.4 mm；恢复原始封装会丢弃本元件尚未应用的焊盘几何 / 增删修改，并还原官方引脚标签。
                      </div>
                    </div>
                  </div>
                </div>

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
                        const isPadSel = padSel === pad.num;
                        const padEdit = edits.find((e) => e.ref === selected.ref && e.op === "update_pad" && e.pad === pad.num);
                        const padRemoved = edits.some((e) => e.ref === selected.ref && e.op === "remove_pad" && e.pad === pad.num);
                        return (
                          <tr
                            key={pad.num}
                            onClick={() => onSelectPad(pad.num)}
                            className={cn(
                              "cursor-pointer border-t border-line/50 transition-colors",
                              dirty && "bg-amber-50/60",
                              isSwapSrc && "bg-accent-soft/70",
                              isPadSel && "bg-accent-soft/45",
                              padRemoved && "opacity-55",
                            )}
                          >
                            <td className="px-3 py-1.5 font-mono text-[10.5px] font-semibold text-ink">
                              <span className="inline-flex items-center gap-1">
                                {pad.num}
                                {(padEdit || padRemoved) && <span className="h-1.5 w-1.5 rounded-full bg-amber-500" title={padRemoved ? "待删除焊盘" : "待修改焊盘几何 / 标签"} />}
                              </span>
                            </td>
                            <td className="px-2 py-1.5 text-[10.5px] text-ink-soft">
                              <span className="block truncate" title={pad.name}>{pad.name || "—"}</span>
                              {pad.label && pad.label !== pad.name && <span className="block truncate text-[9.5px] text-muted">标签 {pad.label}</span>}
                            </td>
                            <td className="px-2 py-1.5">
                              <select
                                value={curNet}
                                disabled={busyNow || swapped || padRemoved}
                                onChange={(e) => onChangeNet(selected, pad.num, e.target.value, pad.net)}
                                className={cn(
                                  "h-6 w-full max-w-[260px] rounded-md border bg-surface px-1.5 text-[10.5px] outline-none focus:border-accent/60 disabled:opacity-60",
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
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onSwapClick(selected, pad.num);
                                }}
                                disabled={busyNow || swapped || padRemoved}
                                title="同元件内交换两个焊盘的网络"
                                className={cn(
                                  "inline-flex h-6 items-center gap-1 rounded-md border px-2 text-[10px] font-medium transition disabled:opacity-45",
                                  isSwapSrc
                                    ? "border-accent bg-accent text-panel"
                                    : "border-line bg-surface text-ink-soft hover:border-accent/50 hover:text-accent-dark",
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
                  <span>下拉框改网络 → 自动记录为「设置/断开」修改；「⇄」在同元件任意两焊盘间交换网络；点击焊盘行可在上方封装画布中编辑几何 / 增删 / 重命名。</span>
                  <button type="button" onClick={onOpenLayout} className="shrink-0 rounded-md border border-line bg-surface px-2 py-0.5 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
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
              <span className="text-[10px] text-amber-900/80">应用后将重建网表与封装几何、重新自动布线并刷新 DRC 与 3D 模型</span>
            </div>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {edits.map((e, i) => {
                const label = editLabel(e);
                return (
                  <li key={`${e.op}-${e.ref}-${e.pad || e.a}-${i}`} className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-surface px-2 py-1 text-[10.5px] text-ink">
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
            <button type="button" onClick={onOpenLayout} className="h-7 rounded-lg bg-ink px-2.5 text-[10.5px] font-semibold text-panel transition hover:opacity-90">
              查看 2D 布线 →
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
