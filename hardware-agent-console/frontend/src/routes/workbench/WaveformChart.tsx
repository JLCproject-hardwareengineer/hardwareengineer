import { useMemo, useRef, useState, type PointerEvent } from "react";

export interface ChartTrace {
  name: string;
  values: number[];
  color: string;
}

export const TRACE_COLORS = [
  "#7ce8b4",
  "#c9f25c",
  "#8fd3ff",
  "#f5c26b",
  "#ff8b82",
  "#d4a5ff",
  "#5fe0d0",
  "#f2a1c8",
];

function fmtTick(v: number, log = false): string {
  if (log) {
    if (v >= 1e9) return `${+(v / 1e9).toPrecision(3)}G`;
    if (v >= 1e6) return `${+(v / 1e6).toPrecision(3)}M`;
    if (v >= 1e3) return `${+(v / 1e3).toPrecision(3)}k`;
    if (v >= 1) return `${+v.toPrecision(3)}`;
    if (v >= 1e-3) return `${+(v * 1e3).toPrecision(3)}m`;
    return `${+(v * 1e6).toPrecision(3)}u`;
  }
  if (v === 0) return "0";
  const a = Math.abs(v);
  if (a >= 10000 || a < 0.001) return v.toExponential(2).replace("e+", "e");
  return `${+v.toPrecision(4)}`;
}

function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (max - min < 1e-15) {
    const pad = Math.abs(max) > 0 ? Math.abs(max) * 0.1 : 1;
    min -= pad;
    max += pad;
  }
  const span = max - min;
  const raw = span / Math.max(1, count - 1);
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
  const start = Math.ceil(min / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = start; v <= max + step * 1e-6 && ticks.length < 12; v += step) {
    ticks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  }
  return ticks.length >= 2 ? ticks : [min, max];
}

interface Props {
  x: number[];
  traces: ChartTrace[];
  xLabel?: string;
  yLabel?: string;
  logX?: boolean;
  height?: number;
  unit?: string;
  formatX?: (v: number) => string;
}

/**
 * Responsive SVG line chart with grid, ticks and a hover crosshair.  Pure SVG,
 * no external chart library, so it matches the terminal-inspired workbench UI.
 */
export function WaveformChart({
  x,
  traces,
  xLabel = "",
  yLabel = "",
  logX = false,
  height = 250,
  unit = "",
  formatX,
}: Props) {
  const W = 760;
  const H = height;
  const padL = 56;
  const padR = 14;
  const padT = 12;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [hover, setHover] = useState<number | null>(null);

  const xs = useMemo(() => {
    if (logX) return x.map((v) => Math.log10(Math.max(v, 1e-12)));
    return x;
  }, [x, logX]);

  const { xMin, xMax, yMin, yMax } = useMemo(() => {
    const xa = xs.length ? Math.min(...xs) : 0;
    const xb = xs.length ? Math.max(...xs) : 1;
    let ya = Infinity;
    let yb = -Infinity;
    for (const tr of traces) {
      for (const v of tr.values) {
        if (!Number.isFinite(v)) continue;
        if (v < ya) ya = v;
        if (v > yb) yb = v;
      }
    }
    if (!Number.isFinite(ya) || !Number.isFinite(yb)) {
      ya = 0;
      yb = 1;
    }
    if (yb - ya < 1e-12) {
      const pad = Math.abs(yb) > 0 ? Math.abs(yb) * 0.2 : 1;
      ya -= pad;
      yb += pad;
    } else {
      const pad = (yb - ya) * 0.07;
      ya -= pad;
      yb += pad;
    }
    return { xMin: xa, xMax: xb === xa ? xa + 1 : xb, yMin: ya, yMax: yb };
  }, [xs, traces]);

  const sx = (v: number) => padL + ((v - xMin) / (xMax - xMin)) * plotW;
  const sy = (v: number) => padT + (1 - (v - yMin) / (yMax - yMin)) * plotH;

  const xTicks = useMemo(() => {
    if (logX) {
      const lo = Math.ceil(xMin);
      const hi = Math.floor(xMax);
      const decades = Math.max(0, hi - lo);
      const step = Math.max(1, Math.ceil((decades + 1) / 7));
      const out: number[] = [];
      for (let d = lo; d <= hi; d += step) out.push(10 ** d);
      if (out.length < 2) out.push(10 ** xMin, 10 ** xMax);
      return out;
    }
    return niceTicks(xMin, xMax, 6);
  }, [logX, xMin, xMax]);

  const yTicks = useMemo(() => niceTicks(yMin, yMax, 5), [yMin, yMax]);

  const labelX = (v: number) => (formatX ? formatX(v) : fmtTick(v, logX));

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const el = svgRef.current;
    if (!el || !xs.length) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return;
    const px = ((e.clientX - rect.left) / rect.width) * W;
    const t = (px - padL) / plotW;
    if (t < -0.02 || t > 1.02) {
      setHover(null);
      return;
    }
    const target = xMin + Math.min(1, Math.max(0, t)) * (xMax - xMin);
    // binary search nearest sample in xs (monotonic)
    let lo = 0;
    let hi = xs.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (xs[mid] < target) lo = mid + 1;
      else hi = mid;
    }
    const idx = lo > 0 && Math.abs(xs[lo - 1] - target) < Math.abs(xs[lo] - target) ? lo - 1 : lo;
    setHover(idx);
  };

  const hoverX = hover != null && hover < xs.length ? sx(xs[hover]) : 0;
  const tooltipW = 132;
  const tooltipX = hoverX + tooltipW + 16 > W ? hoverX - tooltipW - 8 : hoverX + 8;
  const hasData = traces.some((t) => t.values.length > 0) && x.length > 0;

  return (
    <div className="relative w-full">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full touch-none select-none"
        role="img"
        aria-label={`${yLabel || "波形"} 图表`}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        <rect x={padL} y={padT} width={plotW} height={plotH} fill="#0b100e" stroke="#1f2b25" />
        {yTicks.map((tv) => (
          <g key={`y${tv}`}>
            <line x1={padL} x2={padL + plotW} y1={sy(tv)} y2={sy(tv)} stroke="#1b2620" strokeDasharray="2 3" />
            <text x={padL - 6} y={sy(tv) + 3} textAnchor="end" fontSize="10" fill="#7c8c84" fontFamily="monospace">
              {fmtTick(tv)}
            </text>
          </g>
        ))}
        {xTicks.map((tv) => {
          const tx = sx(logX ? Math.log10(tv) : tv);
          if (tx < padL - 1 || tx > padL + plotW + 1) return null;
          return (
            <g key={`x${tv}`}>
              <line x1={tx} x2={tx} y1={padT} y2={padT + plotH} stroke="#16201b" />
              <text x={tx} y={H - 10} textAnchor="middle" fontSize="10" fill="#7c8c84" fontFamily="monospace">
                {labelX(tv)}
              </text>
            </g>
          );
        })}
        {yLabel && (
          <text x={12} y={padT + 10} fontSize="10" fill="#7ce8b4" fontFamily="monospace">
            {yLabel}
          </text>
        )}
        {xLabel && (
          <text x={padL + plotW} y={H - 1} textAnchor="end" fontSize="10" fill="#5f6f67" fontFamily="monospace">
            {xLabel}
          </text>
        )}
        {hasData &&
          traces.map((tr) => {
            if (!tr.values.length) return null;
            const pts: string[] = [];
            for (let i = 0; i < Math.min(xs.length, tr.values.length); i++) {
              const v = tr.values[i];
              if (!Number.isFinite(v)) continue;
              pts.push(`${sx(xs[i]).toFixed(2)},${sy(v).toFixed(2)}`);
            }
            if (!pts.length) return null;
            return (
              <polyline
                key={tr.name}
                points={pts.join(" ")}
                fill="none"
                stroke={tr.color}
                strokeWidth="1.6"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            );
          })}
        {!hasData && (
          <text x={W / 2} y={H / 2} textAnchor="middle" fontSize="12" fill="#5f6f67" fontFamily="monospace">
            运行仿真后在此显示波形
          </text>
        )}
        {hover != null && hover < xs.length && hasData && (
          <g pointerEvents="none">
            <line x1={hoverX} x2={hoverX} y1={padT} y2={padT + plotH} stroke="#7ce8b4" strokeOpacity="0.5" strokeDasharray="3 3" />
            {traces.map((tr) => {
              const v = tr.values[hover];
              if (v == null || !Number.isFinite(v)) return null;
              return <circle key={tr.name} cx={hoverX} cy={sy(v)} r="3" fill="#0c110f" stroke={tr.color} strokeWidth="1.6" />;
            })}
            <g transform={`translate(${tooltipX}, ${padT + 6})`}>
              <rect width={tooltipW} height={20 + traces.length * 14} rx="4" fill="#0c110f" fillOpacity="0.94" stroke="#2b3a31" />
              <text x="7" y="14" fontSize="10" fill="#c9f25c" fontFamily="monospace">
                {labelX(x[hover])} {unit}
              </text>
              {traces.map((tr, i) => (
                <text key={tr.name} x="7" y={29 + i * 14} fontSize="10" fill={tr.color} fontFamily="monospace">
                  {tr.name}: {Number(tr.values[hover]).toPrecision(5)}
                </text>
              ))}
            </g>
          </g>
        )}
      </svg>
    </div>
  );
}
