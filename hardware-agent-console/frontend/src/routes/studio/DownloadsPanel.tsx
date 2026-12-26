import { fmtBytes, type StudioProject } from "./studioApi";

const ICONS: Record<string, string> = {
  "model.stl": "M12 3 3 7.5v9L12 21l9-4.5v-9L12 3Zm0 0v9m0 0 9-4.5M12 12 3 7.5",
  "model.obj": "M4 7l8-4 8 4-8 4-8-4Zm0 5l8 4 8-4M4 17l8 4 8-4",
  "scene.json": "{ }",
  "gerber.zip": "M5 4h14v16H5zM9 4v4m6-4v4M9 12h6M9 16h6",
  "bom.csv": "M5 4h14v16H5zM8 9h8M8 13h8M8 17h5",
  "cpl.csv": "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  "netlist.csv": "M5 6h5l2 6h7M5 18h5l2-6",
  "schematic.json": "M3 12h4l2-5 4 10 2-5h6",
  "design.json": "M4 5h16v14H4zM8 9h8M8 13h5",
  "traces.json": "M4 16c4 0 4-8 8-8s4 8 8 8",
};

export function DownloadsPanel({ project, onOpenCli }: { project: StudioProject; onOpenCli: () => void }) {
  const s = project.summary;
  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-[12.5px] font-semibold text-ink">全部产物一键下载</div>
          <div className="mt-0.5 text-[11px] text-muted">
            所有文件由当前设计数据与最新布线结果实时生成 · 工程 {project.id} · 版本 r{project.revision}
          </div>
        </div>
        <button
          type="button"
          onClick={onOpenCli}
          className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-2.5 text-[11px] font-medium text-panel transition hover:bg-ink-soft"
        >
          去生成嘉立创工程包 →
        </button>
      </div>

      <div className="mt-3 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
        {project.artifacts.map((a) => (
          <a
            key={a.id}
            href={a.href}
            className="group flex items-start gap-2.5 rounded-xl border border-line/80 bg-surface/85 p-3 transition hover:border-accent/50 hover:bg-surface hover:shadow-[0_10px_24px_-18px_rgba(24,33,30,0.45)]"
          >
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-paper/70 text-ink-soft transition group-hover:border-accent/40 group-hover:bg-accent-soft group-hover:text-accent-dark">
              {ICONS[a.id] === "{ }" ? (
                <span className="font-mono text-[10px] font-semibold">{"{ }"}</span>
              ) : (
                <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d={ICONS[a.id] || "M12 4v12m0 0-4-4m4 4 4-4M5 20h14"} />
                </svg>
              )}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-center justify-between gap-2">
                <span className="truncate text-[12px] font-semibold text-ink">{a.label}</span>
                <span className="shrink-0 font-mono text-[9.5px] text-muted">{a.id}</span>
              </span>
              <span className="mt-0.5 block text-[10.5px] leading-relaxed text-muted">{a.hint}</span>
              <span className="mt-1.5 inline-flex items-center gap-1 text-[10.5px] font-medium text-accent-dark">
                下载
                <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 4v12m0 0-4-4m4 4 4-4M5 20h14" />
                </svg>
              </span>
            </span>
          </a>
        ))}
      </div>

      <div className="mt-3 grid gap-2.5 lg:grid-cols-3">
        <div className="rounded-xl border border-line/80 bg-surface/75 p-3">
          <div className="eyebrow text-muted">制造参数</div>
          <dl className="mt-2 space-y-1.5 text-[11px]">
            {[
              ["板框", `${s.board.width_mm} × ${s.board.height_mm} mm`],
              ["层数 / 板厚", `${s.board.layers} 层 / ${s.board.thickness_mm} mm`],
              ["铜厚", `${s.board.copper_oz} oz`],
              ["阻焊 / 表面处理", `${s.board.solder_mask_color} / ${s.board.surface_finish}`],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2">
                <dt className="text-muted">{k}</dt>
                <dd className="font-mono text-ink">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="rounded-xl border border-line/80 bg-surface/75 p-3">
          <div className="eyebrow text-muted">布线摘要</div>
          <dl className="mt-2 space-y-1.5 text-[11px]">
            {[
              ["布通连接", `${s.routed_connections} / ${s.total_connections}（${s.routed_pct}%）`],
              ["过孔 / 走线段", `${s.vias} / ${s.traces}`],
              ["总走线长度", `${s.wire_length_mm} mm`],
              ["策略 / 倒角", `${s.strategy} / ${s.chamfer ? "开" : "关"}`],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2">
                <dt className="text-muted">{k}</dt>
                <dd className="font-mono text-ink">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="rounded-xl border border-line/80 bg-surface/75 p-3">
          <div className="eyebrow text-muted">3D 模型</div>
          <dl className="mt-2 space-y-1.5 text-[11px]">
            {[
              ["底板体积", `${(project.scene?.stats?.board_volume_mm3 ?? 0).toFixed(0)} mm³`],
              ["元件体", String(project.scene?.stats?.components ?? 0)],
              ["安装孔", String(project.scene?.stats?.holes ?? 0)],
              ["STL 预计大小", fmtBytes(84 + 50 * (project.scene?.stats?.triangle_estimate ?? 0))],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2">
                <dt className="text-muted">{k}</dt>
                <dd className="font-mono text-ink">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <p className="mt-3 text-[10.5px] leading-relaxed text-muted">
        提示：Gerber 采用 RS-274X、钻孔采用 Excellon（METRIC，mm，TZ）；下单前请在嘉立创下单页核对板框、层数、板厚、铜厚、阻焊与表面处理参数是否与生产选项一致。本工具不提供付款或自动下单能力。
      </p>
    </div>
  );
}
