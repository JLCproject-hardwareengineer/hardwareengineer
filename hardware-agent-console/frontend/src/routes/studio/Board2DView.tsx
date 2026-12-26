import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { cn } from "@/lib/utils";

import type { Dict, StudioProject } from "./studioApi";

interface ViewBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

type LayerFilter = string;

function hexLuminance(hex: string): number {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return 0.2;
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function pointsStr(points: number[][]): string {
  return points.map((p) => `${Number(p[0]).toFixed(3)},${Number(p[1]).toFixed(3)}`).join(" ");
}

export function Board2DView({ project, onOpenPins }: { project: StudioProject; onOpenPins?: (ref: string) => void }) {
  const design = project.design as Dict;
  const routing = project.routing as Dict;
  const board = (project.scene?.board || {}) as Dict;
  const W = Number(board.width_mm) || 60;
  const H = Number(board.height_mm) || 40;
  const maskHex = String(board.solder_mask_hex || "#1f6b43");
  const lightBoard = hexLuminance(maskHex) > 0.56;

  const pal = useMemo(
    () =>
      lightBoard
        ? {
            outline: "#23302b",
            traceTop: "#b4472a",
            traceBottom: "#25689f",
            inner: ["#7c3a9e", "#0f766e", "#b45309", "#be185d", "#1d4ed8", "#4d7c0f"],
            padTop: "#b8860b",
            padBottom: "#396a94",
            padStroke: "#4a3505",
            via: "#b8860b",
            viaHole: "#1b1b1b",
            hole: "#1b1f1e",
            label: "#1f2a25",
            body: "rgba(30,36,34,0.34)",
            bodyStroke: "rgba(40,48,45,0.65)",
            courtyard: "rgba(30,40,36,0.6)",
            ratsnest: "#d2691e",
            glow: "#ff9d2e",
          }
        : {
            outline: "#0c1310",
            traceTop: "#f08a55",
            traceBottom: "#5fb4ea",
            inner: ["#c792ea", "#4fd1c5", "#f6ad55", "#f687b3", "#7aa2f7", "#a3e635"],
            padTop: "#f1c75e",
            padBottom: "#7fa8cf",
            padStroke: "#2a2110",
            via: "#f1c75e",
            viaHole: "#0b0f0e",
            hole: "#0a0e0d",
            label: "#f6f3e8",
            body: "rgba(8,12,11,0.62)",
            bodyStroke: "rgba(240,236,224,0.5)",
            courtyard: "rgba(244,240,228,0.7)",
            ratsnest: "#ffb35c",
            glow: "#fff3ad",
          },
    [lightBoard],
  );

  const fit = useMemo<ViewBox>(() => ({ x: -4, y: -4, w: W + 8, h: H + 8 }), [W, H]);
  const [vb, setVb] = useState<ViewBox>(fit);
  const vbRef = useRef<ViewBox>(vb);
  vbRef.current = vb;
  const [layer, setLayer] = useState<LayerFilter>("all");
  const [netSel, setNetSel] = useState("");
  const [showComponents, setShowComponents] = useState(true);
  const [showPads, setShowPads] = useState(true);
  const [showRatsnest, setShowRatsnest] = useState(true);
  const [showPinNumbers, setShowPinNumbers] = useState(false);
  const [showPinNames, setShowPinNames] = useState(false);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<{ pointerId: number; startX: number; startY: number; vb: ViewBox } | null>(null);

  useEffect(() => {
    setVb(fit);
    setNetSel("");
  }, [fit, project.id]);

  const components = (design.components || []) as Dict[];
  const traces = (routing.traces || []) as Dict[];
  const vias = (routing.vias || []) as Dict[];
  const holes = (project.scene?.holes || []) as Dict[];
  const nets = (design.nets || []) as Dict[];
  const unrouted = (routing.unrouted || []) as Dict[];

  // -- derived: pin -> net map, pads list, ratsnest lines ---------------------
  const pinNet = useMemo(() => {
    const map = new Map<string, string>();
    for (const comp of components) {
      for (const pin of comp.pins || []) {
        if (pin?.net) map.set(`${comp.ref}.${pin.num}`, String(pin.net));
      }
    }
    return map;
  }, [components]);

  const padCountByRef = useMemo(() => {
    const m = new Map<string, number>();
    for (const comp of components) {
      if (comp.role === "hole") continue;
      m.set(String(comp.ref), (comp.pads_world || []).length);
    }
    return m;
  }, [components]);

  const padList = useMemo(() => {
    const out: { key: string; ref: string; num: string; x: number; y: number; w: number; h: number; layer: string; shape: string; drill: number; net: string; label: string }[] = [];
    for (const comp of components) {
      if (comp.role === "hole") continue;
      const pinName = new Map<string, string>();
      for (const pin of comp.pins || []) {
        if (pin?.num && pin?.name) pinName.set(String(pin.num), String(pin.name));
      }
      const pinLabels = (comp.pin_labels || {}) as Dict;
      for (const pad of comp.pads_world || []) {
        const key = `${comp.ref}.${pad.num}`;
        const net = pinNet.get(key) || "";
        const label = String(pinLabels[String(pad.num)] || pinName.get(String(pad.num)) || "");
        out.push({
          key,
          ref: String(comp.ref),
          num: String(pad.num),
          x: Number(pad.x),
          y: Number(pad.y),
          w: Number(pad.w) || 0.3,
          h: Number(pad.h) || 0.3,
          layer: String(pad.layer || "top"),
          shape: String(pad.shape || "rect"),
          drill: Number(pad.drill) || 0,
          net,
          label,
        });
      }
    }
    return out;
  }, [components, pinNet]);

  const netOptions = useMemo(
    () =>
      [...nets]
        .map((n) => ({ name: String(n.name), cls: String(n.class || "signal"), pins: (n.pins || []).length }))
        .sort((a, b) => (a.cls === "power" ? -1 : 0) - (b.cls === "power" ? -1 : 0) || a.name.localeCompare(b.name)),
    [nets],
  );

  const ratsnest = useMemo(() => {
    const padPos = new Map<string, [number, number]>();
    for (const comp of components) {
      for (const pad of comp.pads_world || []) {
        padPos.set(`${comp.ref}.${pad.num}`, [Number(pad.x), Number(pad.y)]);
      }
    }
    const lines: { net: string; a: [number, number]; b: [number, number] }[] = [];
    for (const u of unrouted) {
      const netName = String(u.net || "");
      const net = nets.find((n) => n.name === netName);
      const pins: string[] = (u.pins || net?.pins?.map((p: Dict) => `${p.ref}.${p.pad}`) || []) as string[];
      const pts = pins.map((p) => padPos.get(p)).filter(Boolean) as [number, number][];
      for (let i = 1; i < pts.length; i++) {
        lines.push({ net: netName, a: pts[0], b: pts[i] });
      }
    }
    return lines;
  }, [components, nets, unrouted]);

  const layerCount = Math.max(2, Number(board.layers) || 2);
  const layerList = useMemo(() => {
    const items: { id: string; label: string }[] = [
      { id: "all", label: "全部层" },
      { id: "top", label: "顶层" },
    ];
    for (let i = 1; i <= layerCount - 2; i++) items.push({ id: `inner${i}`, label: `内层${i}` });
    items.push({ id: "bottom", label: "底层" });
    return items;
  }, [layerCount]);
  const layerLabel = (id: string) => layerList.find((x) => x.id === id)?.label || id;
  const layerColor = (id: string) => {
    if (id === "top") return pal.traceTop;
    if (id === "bottom") return pal.traceBottom;
    const m = /^inner(\d+)$/.exec(id);
    const idx = m ? Math.max(0, Number(m[1]) - 1) : 0;
    return pal.inner[idx % pal.inner.length];
  };
  const topCount = traces.filter((t) => (t.layer || "top") === "top").length;
  const bottomCount = traces.filter((t) => (t.layer || "top") === "bottom").length;
  const innerCounts = layerList
    .filter((l) => l.id.startsWith("inner"))
    .map((l) => ({ id: l.id, label: l.label, count: traces.filter((t) => (t.layer || "top") === l.id).length }));
  const drawOrder = ["bottom", ...layerList.filter((l) => l.id.startsWith("inner")).map((l) => l.id), "top"];
  const dimOthers = netSel !== "";

  // -- wheel zoom (native non-passive listener) ---------------------------------
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return undefined;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = svg.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return;
      const cur = vbRef.current;
      const sc = Math.min(rect.width / cur.w, rect.height / cur.h);
      const offX = (rect.width - cur.w * sc) / 2;
      const offY = (rect.height - cur.h * sc) / 2;
      const px = cur.x + (e.clientX - rect.left - offX) / sc;
      const py = cur.y + (e.clientY - rect.top - offY) / sc;
      const factor = e.deltaY < 0 ? 0.86 : 1.16;
      const nw = clamp(cur.w * factor, W / 26, W * 2.4);
      const nh = nw * (cur.h / cur.w);
      const fx = (px - cur.x) / cur.w;
      const fy = (py - cur.y) / cur.h;
      setVb({ x: px - fx * nw, y: py - fy * nh, w: nw, h: nh });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [W]);

  const zoomBy = useCallback(
    (factor: number) => {
      setVb((cur) => {
        const cx = cur.x + cur.w / 2;
        const cy = cur.y + cur.h / 2;
        const nw = clamp(cur.w * factor, W / 26, W * 2.4);
        const nh = nw * (cur.h / cur.w);
        return { x: cx - nw / 2, y: cy - nh / 2, w: nw, h: nh };
      });
    },
    [W],
  );

  const onPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const svg = svgRef.current;
    if (!svg) return;
    dragRef.current = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, vb: vbRef.current };
    svg.setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    const svg = svgRef.current;
    if (!drag || !svg || drag.pointerId !== e.pointerId) return;
    const rect = svg.getBoundingClientRect();
    const sc = Math.min(rect.width / drag.vb.w, rect.height / drag.vb.h);
    if (!Number.isFinite(sc) || sc <= 0) return;
    const dx = (e.clientX - drag.startX) / sc;
    const dy = (e.clientY - drag.startY) / sc;
    if (Math.abs(dx) < 0.05 && Math.abs(dy) < 0.05) return;
    setVb({ ...drag.vb, x: drag.vb.x - dx, y: drag.vb.y - dy });
  };

  const onPointerUp = (e: React.PointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (drag && drag.pointerId === e.pointerId) {
      dragRef.current = null;
      svgRef.current?.releasePointerCapture(e.pointerId);
    }
  };

  const toggleNet = (net: string) => {
    if (!net) return;
    setNetSel((cur) => (cur === net ? "" : net));
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* toolbar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line/70 px-3 py-2">
        <div className="flex items-center gap-0.5 rounded-lg border border-line bg-surface/80 p-0.5">
          {layerList.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              onClick={() => setLayer(id)}
              className={cn("h-6 rounded-md px-2 text-[10.5px] font-medium transition", layer === id ? "bg-ink text-panel" : "text-ink-soft hover:bg-ink/[0.06]")}
            >
              {label}
            </button>
          ))}
        </div>

        <label className="flex h-7 items-center gap-1.5 rounded-lg border border-line bg-surface/80 px-2 text-[10.5px] text-ink-soft">
          <span className="text-muted">网络高亮</span>
          <select
            aria-label="网络高亮"
            value={netSel}
            onChange={(e) => setNetSel(e.target.value)}
            className="h-6 max-w-[170px] bg-transparent font-mono text-[10.5px] text-ink outline-none"
          >
            <option value="">全部网络（{nets.length}）</option>
            {netOptions.map((n) => (
              <option key={n.name} value={n.name}>
                {n.name} · {n.cls === "power" ? "电源" : "信号"} · {n.pins}
              </option>
            ))}
          </select>
        </label>

        {(
          [
            [showComponents, setShowComponents, "元件轮廓"] as const,
            [showPads, setShowPads, "焊盘"] as const,
            [showPinNumbers, setShowPinNumbers, "引脚号"] as const,
            [showPinNames, setShowPinNames, "引脚名"] as const,
            [showRatsnest, setShowRatsnest, "未布通飞线"] as const,
          ]
        ).map(([val, setter, label]) => (
          <button
            key={label}
            type="button"
            onClick={() => setter(!val)}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-lg border px-2 text-[10.5px] font-medium transition",
              val ? "border-accent/35 bg-accent-soft text-accent-dark" : "border-line bg-surface/80 text-muted hover:text-ink-soft",
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", val ? "bg-accent" : "bg-line")} />
            {label}
          </button>
        ))}

        <div className="ml-auto flex items-center gap-1">
          <button type="button" onClick={() => zoomBy(1.25)} className="h-7 w-7 rounded-lg border border-line bg-surface/80 text-[13px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark" aria-label="缩小">
            −
          </button>
          <button type="button" onClick={() => zoomBy(0.8)} className="h-7 w-7 rounded-lg border border-line bg-surface/80 text-[13px] leading-none text-ink-soft transition hover:border-accent/50 hover:text-accent-dark" aria-label="放大">
            +
          </button>
          <button type="button" onClick={() => setVb(fit)} className="h-7 rounded-lg border border-line bg-surface/80 px-2 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            适应板框
          </button>
        </div>
      </div>

      {/* canvas */}
      <div className="paper-dots relative min-h-0 flex-1 overflow-hidden">
        <svg
          ref={svgRef}
          data-testid="board-2d-svg"
          viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`}
          preserveAspectRatio="xMidYMid meet"
          className="h-full w-full cursor-grab touch-none select-none active:cursor-grabbing"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          {/* substrate */}
          <rect x={0} y={0} width={W} height={H} fill={maskHex} stroke={pal.outline} strokeWidth={Math.max(0.1, vb.w / 700)} />
          <rect x={0.25} y={0.25} width={W - 0.5} height={H - 0.5} fill="none" stroke={pal.courtyard} strokeWidth={0.05} opacity={0.35} strokeDasharray="1.2 0.9" />

          {/* copper traces: bottom -> inner layers -> top */}
          {drawOrder.map((lid) => {
            if (layer !== "all" && layer !== lid) return null;
            const list = traces.filter((t) => (t.layer || "top") === lid);
            if (!list.length) return null;
            const color = layerColor(lid);
            const label = layerLabel(lid);
            return (
              <g data-layer={lid} key={lid}>
                {list.map((tr, i) => {
                  const pts = (tr.points || []) as number[][];
                  if (pts.length < 2) return null;
                  const isSel = !!netSel && tr.net === netSel;
                  const op = dimOthers && !isSel ? 0.14 : 1;
                  const w = Number(tr.width) || 0.2;
                  return (
                    <g key={`${lid}${i}`} opacity={op} onClick={() => toggleNet(String(tr.net || ""))} className="cursor-pointer">
                      <title>{`${tr.net} · ${label} · 线宽 ${w} mm · 长 ${Number(tr.length_mm || 0).toFixed(2)} mm`}</title>
                      {isSel && <polyline points={pointsStr(pts)} fill="none" stroke={pal.glow} strokeWidth={w + 0.28} strokeLinecap="round" strokeLinejoin="round" opacity={0.85} />}
                      <polyline points={pointsStr(pts)} fill="none" stroke={color} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" />
                    </g>
                  );
                })}
              </g>
            );
          })}

          {/* pads */}
          {showPads && (
            <g data-layer="pads">
              {padList.map((p) => {
                if (layer !== "all" && p.layer !== "multi" && p.layer !== layer) return null;
                const isSel = !!netSel && p.net === netSel;
                const op = dimOthers && !isSel ? 0.16 : 1;
                const fill = p.layer === "bottom" ? pal.padBottom : pal.padTop;
                const sw = isSel ? 0.14 : Math.max(0.025, vb.w / 900);
                const stroke = isSel ? pal.glow : pal.padStroke;
                const showName = showPinNames && !!p.label && (padCountByRef.get(p.ref) || 0) <= 24;
                const pinText = (showPinNumbers || showName) ? (
                  <g style={{ pointerEvents: "none" }}>
                    {showPinNumbers && (
                      <text
                        x={p.x}
                        y={p.y}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fontSize={clamp(Math.min(p.w, p.h) * 0.8, 0.24, 0.66)}
                        fontFamily="JetBrains Mono, Consolas, monospace"
                        fontWeight={700}
                        fill={lightBoard ? "#2a2004" : "#1c1503"}
                        opacity={op}
                      >
                        {p.num}
                      </text>
                    )}
                    {showName && (
                      <text
                        x={p.x}
                        y={p.y + p.h / 2 + 0.55}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fontSize={clamp(Math.min(p.w, p.h) * 0.62, 0.26, 0.48)}
                        fontFamily="JetBrains Mono, Consolas, monospace"
                        fill={pal.label}
                        stroke={maskHex}
                        strokeWidth={0.24}
                        paintOrder="stroke"
                        opacity={op}
                      >
                        {p.label}
                      </text>
                    )}
                  </g>
                ) : null;
                if (p.shape === "round" || Math.abs(p.w - p.h) < 0.02) {
                  return (
                    <g key={p.key} opacity={op} onClick={() => toggleNet(p.net)} className={p.net ? "cursor-pointer" : undefined}>
                      <title>{`${p.ref}.${p.num}${p.label ? " " + p.label : ""}${p.net ? " · " + p.net : " · 未连接"}`}</title>
                      <circle cx={p.x} cy={p.y} r={Math.min(p.w, p.h) / 2} fill={fill} stroke={stroke} strokeWidth={sw} />
                      {pinText}
                    </g>
                  );
                }
                const rx = p.shape === "oval" ? Math.min(p.w, p.h) / 2 : Math.min(p.w, p.h) * 0.12;
                return (
                  <g key={p.key} opacity={op} onClick={() => toggleNet(p.net)} className={p.net ? "cursor-pointer" : undefined}>
                    <title>{`${p.ref}.${p.num}${p.label ? " " + p.label : ""}${p.net ? " · " + p.net : " · 未连接"}`}</title>
                    <rect x={p.x - p.w / 2} y={p.y - p.h / 2} width={p.w} height={p.h} rx={rx} fill={fill} stroke={stroke} strokeWidth={sw} />
                    {p.drill > 0 && <circle cx={p.x} cy={p.y} r={p.drill / 2} fill={pal.hole} />}
                    {pinText}
                  </g>
                );
              })}
            </g>
          )}

          {/* vias */}
          <g data-layer="vias">
            {vias.map((v, i) => {
              const isSel = !!netSel && v.net === netSel;
              const op = dimOthers && !isSel ? 0.16 : 1;
              const d = Number(v.diameter) || 0.6;
              const dr = Number(v.drill) || 0.3;
              return (
                <g key={`v${i}`} opacity={op} onClick={() => toggleNet(String(v.net || ""))} className="cursor-pointer">
                  <title>{`过孔 · ${v.net} · 外径 ${d} / 孔径 ${dr} mm`}</title>
                  <circle cx={Number(v.x)} cy={Number(v.y)} r={d / 2} fill={pal.via} stroke={isSel ? pal.glow : pal.padStroke} strokeWidth={isSel ? 0.12 : 0.03} />
                  <circle cx={Number(v.x)} cy={Number(v.y)} r={dr / 2} fill={pal.viaHole} />
                </g>
              );
            })}
          </g>

          {/* mounting holes */}
          <g data-layer="holes">
            {holes.map((h, i) => (
              <g key={`h${i}`}>
                <circle cx={Number(h.x)} cy={Number(h.y)} r={(Number(h.pad_d) || 5.6) / 2} fill={pal.via} stroke={pal.outline} strokeWidth={0.05} />
                <circle cx={Number(h.x)} cy={Number(h.y)} r={(Number(h.d) || 3.2) / 2} fill={pal.hole} />
              </g>
            ))}
          </g>

          {/* component bodies + courtyards */}
          {showComponents && (
            <g data-layer="components">
              {components.map((comp) => {
                if (comp.role === "hole") return null;
                const cy = comp.courtyard_world || null;
                const body = comp.body_world || null;
                const size = comp.size || { w: 3, h: 3 };
                const showLabel = Math.min(Number(size.w) || 0, Number(size.h) || 0) >= 1.75 || ["mcu_stm32", "mcu_atmega"].includes(String(comp.role));
                return (
                  <g key={String(comp.ref)}>
                    <title>{`${comp.ref} · ${comp.value || comp.mpn || ""} · ${comp.package || ""}${onOpenPins ? " · 点击位号 / 元件体编辑引脚" : ""}`}</title>
                    {cy && (
                      <rect
                        x={Number(cy.x0)}
                        y={Number(cy.y0)}
                        width={Math.max(0.1, Number(cy.x1) - Number(cy.x0))}
                        height={Math.max(0.1, Number(cy.y1) - Number(cy.y0))}
                        fill="none"
                        stroke={pal.courtyard}
                        strokeWidth={0.07}
                        strokeDasharray="0.55 0.42"
                        opacity={0.8}
                      />
                    )}
                    {body && body.type !== "hole" && Number(body.w) > 0 && (
                      <rect
                        x={Number(body.x) - Number(body.w) / 2}
                        y={Number(body.y) - Number(body.d) / 2}
                        width={Number(body.w)}
                        height={Number(body.d)}
                        rx={Math.min(Number(body.w), Number(body.d)) * 0.12}
                        fill={pal.body}
                        stroke={pal.bodyStroke}
                        strokeWidth={0.05}
                        className={onOpenPins ? "cursor-pointer" : undefined}
                        onClick={onOpenPins ? (e) => { e.stopPropagation(); onOpenPins(String(comp.ref)); } : undefined}
                      />
                    )}
                    {showLabel && (
                      <text
                        x={Number(comp.x)}
                        y={Number(comp.y)}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fontSize={0.95}
                        fontFamily="JetBrains Mono, Consolas, monospace"
                        fontWeight={700}
                        fill={pal.label}
                        stroke={maskHex}
                        strokeWidth={0.32}
                        paintOrder="stroke"
                        style={onOpenPins ? { cursor: "pointer" } : { pointerEvents: "none" }}
                        onClick={onOpenPins ? (e) => { e.stopPropagation(); onOpenPins(String(comp.ref)); } : undefined}
                      >
                        {String(comp.ref)}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          )}

          {/* ratsnest for unrouted connections */}
          {showRatsnest && (
            <g data-layer="ratsnest">
              {ratsnest.map((l, i) => {
                const op = dimOthers && l.net !== netSel ? 0.12 : 0.9;
                return (
                  <line
                    key={`r${i}`}
                    x1={l.a[0]}
                    y1={l.a[1]}
                    x2={l.b[0]}
                    y2={l.b[1]}
                    stroke={pal.ratsnest}
                    strokeWidth={0.11}
                    strokeDasharray="0.65 0.5"
                    opacity={op}
                    strokeLinecap="round"
                  />
                );
              })}
            </g>
          )}
        </svg>

        {netSel && (
          <div className="absolute left-3 top-3 flex items-center gap-2 rounded-lg border border-line bg-panel/95 px-2.5 py-1 text-[10px] text-ink-soft shadow-panel backdrop-blur">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            高亮网络 <span className="font-mono font-semibold text-ink">{netSel}</span>
            <button type="button" onClick={() => setNetSel("")} className="text-muted underline decoration-dotted hover:text-ink">
              清除
            </button>
          </div>
        )}
      </div>

      {/* legend */}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-t border-line/70 px-3 py-1.5 text-[10px] text-muted">
        <span className="flex items-center gap-1"><i className="inline-block h-[3px] w-4 rounded" style={{ background: pal.traceTop }} />顶层走线 {topCount} 段</span>
        {innerCounts.map((ic) => (
          <span key={ic.id} className="flex items-center gap-1"><i className="inline-block h-[3px] w-4 rounded" style={{ background: layerColor(ic.id) }} />{ic.label}走线 {ic.count} 段</span>
        ))}
        <span className="flex items-center gap-1"><i className="inline-block h-[3px] w-4 rounded" style={{ background: pal.traceBottom }} />底层走线 {bottomCount} 段</span>
        <span className="flex items-center gap-1"><i className="inline-block h-2 w-2 rounded-[2px]" style={{ background: pal.padTop }} />焊盘 {padList.length}</span>
        <span className="flex items-center gap-1"><i className="inline-block h-2 w-2 rounded-full" style={{ background: pal.via }} />过孔 {vias.length}</span>
        <span className="flex items-center gap-1"><i className="inline-block h-[2px] w-4 border-t-2 border-dashed" style={{ borderColor: pal.ratsnest }} />未布通飞线 {ratsnest.length} 条</span>
        <span className="ml-auto">滚轮缩放 · 左键拖动平移 · 点击走线 / 焊盘高亮同网络{onOpenPins ? " · 点击位号 / 元件体进入引脚编辑" : ""}</span>
      </div>
    </div>
  );
}
