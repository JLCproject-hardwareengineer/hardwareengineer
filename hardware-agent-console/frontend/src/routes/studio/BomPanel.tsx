import { fmtPrice, fmtStock, STUDIO_API, type Dict, type StudioProject } from "./studioApi";
import { Badge, StatTile } from "./ui";

export function BomPanel({ project }: { project: StudioProject }) {
  const bom = project.design.bom as Dict;
  const rows = (bom.rows || []) as Dict[];
  const shortages = rows.filter((r) => r.shortage).length;
  const pid = project.id;

  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        <StatTile label="元件总数" value={project.summary.components} sub={`${project.summary.nets} 个网络`} />
        <StatTile label="BOM 行数" value={bom.line_count ?? rows.length} sub="相同料号 + 值自动合并" />
        <StatTile label="参考总价（单板）" value={`¥${Number(bom.total_cost || 0).toFixed(2)}`} sub="取自嘉立创 SMT 库参考价" />
        <StatTile label="库存风险" value={shortages === 0 ? "无缺料" : `${shortages} 行缺料`} sub="按当前库存与用量比对" tone={shortages === 0 ? "ok" : "warn"} />
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="text-[11px] text-muted">
          {String(bom.price_note || "单价仅供估算，以下单时嘉立创实时报价为准")}
        </div>
        <div className="flex items-center gap-1.5">
          <a href={`${STUDIO_API}/projects/${pid}/download/bom.csv`} className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            下载 BOM.csv
          </a>
          <a href={`${STUDIO_API}/projects/${pid}/download/cpl.csv`} className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            下载 CPL.csv
          </a>
        </div>
      </div>

      <div className="mt-2.5 overflow-hidden rounded-xl border border-line/80 bg-surface/80">
        <div className="scroll-slim max-h-[calc(100vh-330px)] min-h-[200px] overflow-auto">
          <table className="w-full border-collapse text-left text-[11px]">
            <thead className="sticky top-0 z-10 bg-panel/95 text-[10px] text-muted backdrop-blur">
              <tr className="border-b border-line/80">
                <th className="px-3 py-2 font-medium">位号</th>
                <th className="px-2 py-2 font-medium">型号 / 值</th>
                <th className="px-2 py-2 font-medium">封装</th>
                <th className="px-2 py-2 font-medium">品牌</th>
                <th className="px-2 py-2 font-medium">立创料号</th>
                <th className="px-2 py-2 font-medium">封装来源</th>
                <th className="px-2 py-2 text-right font-medium">单价</th>
                <th className="px-2 py-2 text-right font-medium">小计</th>
                <th className="px-3 py-2 text-right font-medium">库存</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                const refs = (r.refs || []) as string[];
                return (
                  <tr key={i} className="border-t border-line/55 align-top hover:bg-accent-soft/30">
                    <td className="px-3 py-1.5">
                      <div className="flex max-w-[170px] flex-wrap gap-1">
                        {refs.map((ref) => (
                          <span key={ref} className="rounded border border-line bg-paper/70 px-1 py-[1px] font-mono text-[9.5px] text-ink-soft">
                            {ref}
                          </span>
                        ))}
                        <span className="ml-0.5 text-[10px] text-muted">×{r.qty}</span>
                      </div>
                      <div className="mt-0.5 text-[9.5px] text-muted">{String(r.display_role || "")}</div>
                    </td>
                    <td className="px-2 py-1.5">
                      <div className="font-medium text-ink">{String(r.mpn || "")}</div>
                      <div className="text-[10px] text-muted">{String(r.value || "")}</div>
                    </td>
                    <td className="px-2 py-1.5 text-ink-soft">{String(r.package || "")}</td>
                    <td className="px-2 py-1.5 text-ink-soft">{String(r.brand || "")}</td>
                    <td className="whitespace-nowrap px-2 py-1.5">
                      {r.lcsc_url ? (
                        <a href={String(r.lcsc_url)} target="_blank" rel="noreferrer" className="font-mono text-[10.5px] font-medium text-accent-dark underline decoration-dotted underline-offset-2 hover:text-accent">
                          {String(r.part_code || "")}
                        </a>
                      ) : (
                        <span className="font-mono text-[10.5px]">{String(r.part_code || "—")}</span>
                      )}
                      <div className="mt-0.5 text-[9px] text-muted">{String(r.jlc_class || "") === "base" ? "基础库" : "扩展库"}</div>
                    </td>
                    <td className="px-2 py-1.5">
                      <Badge tone={r.footprint_source === "jlc_library" ? "info" : "idle"}>
                        {r.footprint_source === "jlc_library" ? "官方封装" : "合成封装"}
                      </Badge>
                    </td>
                    <td className="tabular whitespace-nowrap px-2 py-1.5 text-right font-mono text-[10.5px] text-ink-soft">{fmtPrice(r.unit_price)}</td>
                    <td className="tabular whitespace-nowrap px-2 py-1.5 text-right font-mono text-[10.5px] text-ink">{fmtPrice(r.extended_price)}</td>
                    <td className="tabular whitespace-nowrap px-3 py-1.5 text-right font-mono text-[10.5px]">
                      <span className={r.shortage ? "font-semibold text-amber-700" : "text-muted"}>{fmtStock(r.stock)}</span>
                      {r.shortage && <div className="text-[9px] text-amber-700">库存不足</div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
