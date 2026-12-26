import { cn } from "@/lib/utils";

import { DRC_RULE_LABELS, fmtMs, type Dict, type StudioProject } from "./studioApi";
import { Badge, Spinner, StatTile } from "./ui";

export function DrcPanel({ project, busy, onRerun }: { project: StudioProject; busy: boolean; onRerun: () => void }) {
  const drc = project.drc as Dict;
  const rules = (drc.rules || {}) as Dict;
  const checked = (drc.checked || {}) as Dict;
  const counts = (drc.counts_by_rule || {}) as Record<string, number>;
  const violations = (drc.violations || []) as Dict[];
  const unrouted = (drc.unrouted || []) as Dict[];
  const geo = Object.entries(counts)
    .filter(([k]) => k !== "unrouted_connection")
    .reduce((s, [, v]) => s + v, 0);

  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {drc.clean ? <Badge tone="ok">DRC 通过</Badge> : geo === 0 ? <Badge tone="warn">几何通过 · 仍有未布通</Badge> : <Badge tone="err">存在几何违规</Badge>}
          <span className="text-[11px] text-muted">
            间距规则基于 2D 精确几何（焊盘 / 走线 / 过孔 / 板边） · 耗时 {fmtMs(project.timings?.drc_ms)}
          </span>
        </div>
        <button
          type="button"
          onClick={onRerun}
          disabled={busy}
          className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-50"
        >
          {busy ? <Spinner /> : null}
          重新运行 DRC
        </button>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2.5 lg:grid-cols-5">
        <StatTile label="排版状态" value={drc.clean ? "PASS" : `${drc.violation_count ?? 0} 项`} sub={drc.clean ? "连通性与间距全部满足" : "详见下方列表定位到坐标"} tone={drc.clean ? "ok" : geo === 0 ? "warn" : "err"} />
        <StatTile label="几何违规" value={geo} sub="线宽 / 间距 / 板边 / 过孔 / 重叠" tone={geo === 0 ? "ok" : "err"} />
        <StatTile label="未布通连接" value={counts.unrouted_connection ?? 0} sub={`共 ${project.summary.total_connections} 条连接需布通`} tone={(counts.unrouted_connection ?? 0) === 0 ? "ok" : "warn"} />
        <StatTile label="检查对象" value={`${checked.pads ?? 0} 焊盘`} sub={`${checked.trace_segments ?? 0} 走线段 · ${checked.vias ?? 0} 过孔 · ${checked.nets ?? 0} 网络`} />
        <StatTile label="规则阈值" value={`${rules.min_clearance_mm} mm`} sub={`最小间距 · 线宽 ≥ ${rules.min_track_mm} mm`} />
      </div>

      <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(0,320px)_minmax(0,1fr)]">
        <div className="space-y-3">
          <section className="rounded-xl border border-line/80 bg-surface/75 p-3">
            <div className="eyebrow mb-2 text-muted">规则参数</div>
            <dl className="space-y-1.5 text-[11px]">
              {[
                ["最小走线宽度", `${rules.min_track_mm} mm`],
                ["最小安全间距", `${rules.min_clearance_mm} mm`],
                ["板边安全间距", `${rules.edge_clearance_mm} mm`],
                ["过孔最小外径", `${rules.min_via_diameter_mm} mm`],
                ["过孔最小孔径", `${rules.min_via_drill_mm} mm`],
                ["过孔最小环宽", `${rules.min_via_annular_ring_mm} mm`],
              ].map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-2">
                  <dt className="text-muted">{k}</dt>
                  <dd className="font-mono text-ink">{v}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="rounded-xl border border-line/80 bg-surface/75 p-3">
            <div className="eyebrow mb-2 text-muted">按规则统计</div>
            {Object.keys(counts).length === 0 ? (
              <div className="text-[11px] text-emerald-700">没有触发任何 DRC 规则。</div>
            ) : (
              <ul className="space-y-1.5">
                {Object.entries(counts).map(([rule, n]) => (
                  <li key={rule} className="flex items-center justify-between gap-2 text-[11px]">
                    <span className="flex min-w-0 items-center gap-1.5">
                      <Badge tone={rule === "unrouted_connection" ? "warn" : "err"}>{n}</Badge>
                      <span className="truncate text-ink-soft">{DRC_RULE_LABELS[rule] || rule}</span>
                    </span>
                    <code className="shrink-0 font-mono text-[9.5px] text-muted">{rule}</code>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <div className="space-y-3">
          <section className="rounded-xl border border-line/80 bg-surface/75">
            <div className="flex items-center justify-between border-b border-line/70 px-3 py-2">
              <div className="eyebrow text-muted">违规明细</div>
              <span className="text-[10px] text-muted">
                显示 {violations.length} / {drc.violation_count ?? 0} 项
              </span>
            </div>
            {violations.length === 0 ? (
              <div className="px-3 py-6 text-center text-[11.5px] text-emerald-700">全部检查项通过，没有需要处理的违规。</div>
            ) : (
              <div className="scroll-slim max-h-[300px] overflow-auto">
                <table className="w-full border-collapse text-left text-[11px]">
                  <thead className="sticky top-0 bg-panel/95 text-[10px] text-muted backdrop-blur">
                    <tr>
                      <th className="px-3 py-1.5 font-medium">规则</th>
                      <th className="px-2 py-1.5 font-medium">说明</th>
                      <th className="px-2 py-1.5 font-medium">位置</th>
                      <th className="px-2 py-1.5 font-medium">实测 / 要求</th>
                    </tr>
                  </thead>
                  <tbody>
                    {violations.map((v, i) => (
                      <tr key={i} className="border-t border-line/60 align-top">
                        <td className="whitespace-nowrap px-3 py-1.5">
                          <span className={cn("font-medium", v.rule === "unrouted_connection" ? "text-amber-700" : "text-red-700")}>{DRC_RULE_LABELS[v.rule] || v.rule}</span>
                        </td>
                        <td className="px-2 py-1.5 text-ink-soft">{String(v.message || "")}</td>
                        <td className="whitespace-nowrap px-2 py-1.5 font-mono text-[10px] text-muted">
                          {v.x !== undefined && v.y !== undefined ? `(${v.x}, ${v.y})` : "—"}
                          {v.layer ? ` · ${v.layer}` : ""}
                        </td>
                        <td className="whitespace-nowrap px-2 py-1.5 font-mono text-[10px] text-muted">
                          {v.gap_mm !== undefined ? `${v.gap_mm} mm` : "—"}
                          {v.required_mm !== undefined ? ` / ${v.required_mm} mm` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-xl border border-line/80 bg-surface/75">
            <div className="flex items-center justify-between border-b border-line/70 px-3 py-2">
              <div className="eyebrow text-muted">未布通连接（{unrouted.length}）</div>
              <span className="text-[10px] text-muted">可在「2D 布线」开启飞线查看，或切换布线策略后重试</span>
            </div>
            {unrouted.length === 0 ? (
              <div className="px-3 py-4 text-center text-[11px] text-emerald-700">所有连接均已布通。</div>
            ) : (
              <ul className="scroll-slim max-h-[220px] divide-y divide-line/60 overflow-auto">
                {unrouted.map((u, i) => (
                  <li key={i} className="flex items-center justify-between gap-2 px-3 py-1.5 text-[11px]">
                    <span className="font-mono font-medium text-ink">{String(u.net)}</span>
                    <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-muted">{(u.pins || []).join(" · ")}</span>
                    <Badge tone="warn">{String(u.reason || "no path")}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
