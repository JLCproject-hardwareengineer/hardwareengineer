import type { Dict } from "./studioApi";

interface Props {
  footprint?: { pads?: Dict[]; body?: Dict; name?: string } | null;
  className?: string;
  showNumbers?: boolean;
}

/** Lightweight footprint preview rendered straight from pad geometry (mm). */
export function FootprintPreview({ footprint, className, showNumbers = true }: Props) {
  const pads = footprint?.pads ?? [];
  const body = footprint?.body ?? null;
  if (!pads.length && !body) {
    return (
      <div className={`flex items-center justify-center text-[10px] text-muted ${className ?? ""}`}>
        无封装焊盘数据
      </div>
    );
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const acc = (x0: number, y0: number, x1: number, y1: number) => {
    minX = Math.min(minX, x0);
    minY = Math.min(minY, y0);
    maxX = Math.max(maxX, x1);
    maxY = Math.max(maxY, y1);
  };
  pads.forEach((p) => {
    const w = Number(p.w) || 0.4;
    const h = Number(p.h) || 0.4;
    acc(Number(p.x) - w / 2, Number(p.y) - h / 2, Number(p.x) + w / 2, Number(p.y) + h / 2);
  });
  if (body && body.type !== "hole") {
    const bw = Number(body.w) || 0;
    const bd = Number(body.d) || 0;
    const cx = Number(body.cx) || 0;
    const cy = Number(body.cy) || 0;
    if (bw > 0 && bd > 0) acc(cx - bw / 2, cy - bd / 2, cx + bw / 2, cy + bd / 2);
  }
  if (!Number.isFinite(minX)) {
    minX = -2;
    minY = -2;
    maxX = 2;
    maxY = 2;
  }
  const bw = Math.max(0.5, maxX - minX);
  const bh = Math.max(0.5, maxY - minY);
  const margin = Math.max(bw, bh) * 0.1 + 0.4;
  const vx = minX - margin;
  const vy = minY - margin;
  const vw = bw + 2 * margin;
  const vh = bh + 2 * margin;
  const fontSize = Math.max(0.3, Math.min(1.1, Math.min(bw, bh) * 0.12));
  const showNums = showNumbers && pads.length > 0 && pads.length <= 96;

  return (
    <svg viewBox={`${vx} ${vy} ${vw} ${vh}`} className={className} preserveAspectRatio="xMidYMid meet" role="img" aria-label="封装焊盘预览">
      {body && body.type !== "hole" && Number(body.w) > 0 && Number(body.d) > 0 && (
        <rect
          x={(Number(body.cx) || 0) - Number(body.w) / 2}
          y={(Number(body.cy) || 0) - Number(body.d) / 2}
          width={Number(body.w)}
          height={Number(body.d)}
          rx={Math.min(Number(body.w), Number(body.d)) * 0.08}
          fill="#20272a"
          stroke="#0e1315"
          strokeWidth={Math.max(0.04, vw / 400)}
          opacity={0.92}
        />
      )}
      {pads.map((p, i) => {
        const w = Math.max(0.08, Number(p.w) || 0.4);
        const h = Math.max(0.08, Number(p.h) || 0.4);
        const x = Number(p.x) || 0;
        const y = Number(p.y) || 0;
        const bottom = p.layer === "bottom";
        const fill = bottom ? "#7fa8cf" : "#e3b755";
        const shape = String(p.shape || "rect");
        const stroke = "#2c2210";
        const sw = Math.max(0.025, vw / 700);
        let el;
        if (shape === "round" || Math.abs(w - h) < 0.02) {
          el = <circle cx={x} cy={y} r={Math.min(w, h) / 2} fill={fill} stroke={stroke} strokeWidth={sw} />;
        } else if (shape === "oval") {
          el = <rect x={x - w / 2} y={y - h / 2} width={w} height={h} rx={Math.min(w, h) / 2} ry={Math.min(w, h) / 2} fill={fill} stroke={stroke} strokeWidth={sw} />;
        } else {
          el = <rect x={x - w / 2} y={y - h / 2} width={w} height={h} rx={Math.min(w, h) * 0.12} fill={fill} stroke={stroke} strokeWidth={sw} />;
        }
        return (
          <g key={`${p.num}-${i}`}>
            {el}
            {showNums && (
              <text
                x={x}
                y={y + fontSize * 0.34}
                textAnchor="middle"
                fontSize={fontSize}
                fontFamily="JetBrains Mono, Consolas, monospace"
                fontWeight={600}
                fill={bottom || Number(p.drill) > 0 ? "#14202a" : "#241a08"}
                style={{ pointerEvents: "none" }}
              >
                {String(p.num ?? i + 1)}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
