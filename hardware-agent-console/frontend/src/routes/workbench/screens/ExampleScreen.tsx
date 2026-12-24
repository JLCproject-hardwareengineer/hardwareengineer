import { fmtBytes, fmtNum, wbApi } from "../wbApi";
import type { ScreenProps } from "../wbTypes";
import { CARD, JsonBlock, KV, Section, ScreenShell, WbBadge, WbButton, WbError, WbSpinner, fmtTime, useLoad } from "../ui";

function rec(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}
function str(v: unknown, d = "—"): string {
  return v === null || v === undefined || v === "" ? d : String(v);
}
function num(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

export function ExampleScreen({ params, navigate }: ScreenProps) {
  const id = params.id ?? "";
  const { data, error, loading, reload } = useLoad(
    () => (id ? wbApi.example(id) : Promise.reject(new Error("缺少实例 ID"))),
    [id],
  );

  if (loading && !data) {
    return (
      <ScreenShell eyebrow="EXAMPLES · DETAIL" title="加载实例…" subtitle={id}>
        <WbSpinner label="读取实例详情…" />
      </ScreenShell>
    );
  }
  if (error || !data) {
    return (
      <ScreenShell eyebrow="EXAMPLES · DETAIL" title="实例详情" subtitle={id}>
        <WbError error={error || "实例不存在"} onRetry={reload} />
        <div className="mt-3">
          <WbButton onClick={() => navigate("examples")}>← 返回实例列表</WbButton>
        </div>
      </ScreenShell>
    );
  }

  const s = rec(data.summary);
  const route = rec(data.route);
  const drc = rec(data.drc);
  const research = rec(data.research);
  const citations = Array.isArray(research.citations) ? (research.citations as Record<string, unknown>[]) : [];
  const drcClean = Boolean(s.drc_clean);
  const routed = num(route.routed_connections ?? s.routed);
  const totalConn = num(route.total_connections ?? s.total_connections);
  const unrouted = route.unrouted_connections !== undefined ? num(route.unrouted_connections) : Math.max(0, totalConn - routed);

  return (
    <ScreenShell
      eyebrow="EXAMPLES · DETAIL"
      title={data.title}
      subtitle={`${data.id} · ${data.created_via || ""}`}
      actions={
        <>
          <WbButton onClick={() => navigate("examples")}>← 返回实例列表</WbButton>
          <WbButton onClick={() => navigate("flow")}>新建流程</WbButton>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className={`${CARD} p-4`}>
          <div className="flex flex-wrap items-center gap-2">
            {data.tags.map((t) => (
              <WbBadge key={t} tone="accent">
                {t}
              </WbBadge>
            ))}
            <WbBadge>{fmtTime(data.created_at)}</WbBadge>
            {data.project_id && <WbBadge tone="ok">项目 {data.project_id}</WbBadge>}
          </div>
          <p className="mt-2 text-xs leading-relaxed text-[#b9c7bf]">{data.prompt}</p>
          <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <KV k="尺寸" v={str(s.size)} />
            <KV k="层数 / 板厚" v={`${str(s.layers)} 层 · ${str(s.thickness_mm)} mm`} />
            <KV k="阻焊 / 表面处理" v={`${str(s.solder_mask_color)} · ${str(s.surface_finish)}`} />
            <KV k="元件 / 网络" v={`${num(s.components)} / ${num(s.nets)}`} />
            <KV k="布线" v={`${routed} / ${totalConn}`} />
            <KV k="过孔 / 线长" v={`${num(route.via_count ?? s.vias)} · ${num(route.wire_length_mm ?? s.wire_length_mm)} mm`} />
            <KV k="预估成本" v={`¥${num(s.total_cost).toFixed(2)}`} />
            <KV k="BOM 行数" v={String(num(s.bom_lines))} />
            <KV k="布线策略" v={str(route.strategy ?? s.strategy)} />
            <KV k="DRC" v={drcClean ? "通过" : `${num(s.drc_violations ?? drc.violation_count)} 项`} />
          </div>
        </div>

        {!drcClean && (
          <div className="rounded-lg border border-[#5a4a26] bg-[#2a2114] px-3.5 py-2.5 text-xs leading-relaxed text-[#f5c26b]">
            如实说明：该实例的自动布线仍有 {unrouted} 条连接未布通，DRC 报告 {num(drc.violation_count ?? s.drc_violations)} 项问题（
            {Object.entries(rec(drc.counts_by_rule))
              .filter(([, v]) => num(v) > 0)
              .map(([k, v]) => `${k} ${num(v)}`)
              .join(" · ") || "见下方明细"}
            ）。导出文件已生成，投产前需要在 EDA 中手工补线或调整板框后重新 DRC。
          </div>
        )}

        <div className="grid gap-3 lg:grid-cols-2">
          <Section title="流程步骤" extra={<WbBadge>{data.steps.length} 步</WbBadge>}>
            <div className="flex flex-col">
              {data.steps.map((st, i) => (
                <div key={st.id} className="flex items-center justify-between gap-2 border-b border-[#1a241f] py-1.5 last:border-b-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] text-[#5f6f67]">{String(i + 1).padStart(2, "0")}</span>
                    <span className="text-xs text-[#dfe9e3]">{st.title}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <WbBadge tone={st.status === "done" ? "ok" : "err"}>{st.status}</WbBadge>
                    <span className="font-mono text-[10px] text-[#5f6f67]">{st.ms} ms</span>
                  </div>
                </div>
              ))}
            </div>
          </Section>

          <Section title="DRC 明细" extra={<WbBadge tone={drcClean ? "ok" : "warn"}>{drcClean ? "通过" : `${num(drc.violation_count)} 项`}</WbBadge>}>
            {Object.keys(rec(drc.counts_by_rule)).length > 0 && (
              <div className="mb-2 flex flex-wrap gap-1.5">
                {Object.entries(rec(drc.counts_by_rule)).map(([k, v]) => (
                  <WbBadge key={k} tone={num(v) > 0 ? "warn" : "default"}>
                    {k}: {num(v)}
                  </WbBadge>
                ))}
              </div>
            )}
            {Array.isArray(drc.violations) && (drc.violations as unknown[]).length > 0 ? (
              <div className="scroll-slim max-h-[220px] overflow-auto">
                <div className="flex flex-col gap-1">
                  {(drc.violations as Record<string, unknown>[]).map((v, i) => (
                    <div key={i} className="rounded border border-[#2b3a31] bg-[#0f1613] px-2.5 py-1.5 font-mono text-[11px] text-[#c8d4cd]">
                      <span className="text-[#f5c26b]">{str(v.rule || v.kind || v.type, "rule")}</span>{" "}
                      {str(v.message || v.detail || v.text || JSON.stringify(v))}
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="text-xs text-[#8a9a91]">没有违规记录</div>
            )}
          </Section>
        </div>

        <Section title="BOM 清单" extra={<WbBadge>{data.bom_rows.length} 行</WbBadge>}>
          <div className="scroll-slim max-h-[360px] overflow-auto">
            <table className="w-full min-w-[760px] border-collapse text-left">
              <thead>
                <tr className="border-b border-[#243129] font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                  <th className="py-1.5 pr-3">位号</th>
                  <th className="py-1.5 pr-3">型号 / 值</th>
                  <th className="py-1.5 pr-3">封装</th>
                  <th className="py-1.5 pr-3 text-right">数量</th>
                  <th className="py-1.5 pr-3 text-right">单价</th>
                  <th className="py-1.5 pr-3">立创料号</th>
                  <th className="py-1.5 pr-3 text-right">库存</th>
                  <th className="py-1.5">匹配型号</th>
                </tr>
              </thead>
              <tbody>
                {data.bom_rows.map((r, i) => (
                  <tr key={i} className="border-b border-[#1a241f]">
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-[#c8d4cd]">{r.refs}</td>
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-[#e8efe9]">{r.comment}</td>
                    <td className="py-1.5 pr-3 font-mono text-[11px] text-[#9fb0a6]">{r.footprint}</td>
                    <td className="py-1.5 pr-3 text-right font-mono text-[11px] text-[#c8d4cd]">{r.quantity}</td>
                    <td className="py-1.5 pr-3 text-right font-mono text-[11px] text-[#c8d4cd]">{Number(r.unit_price || 0).toFixed(4)}</td>
                    <td className="py-1.5 pr-3 font-mono text-[11px]">
                      {r.lcsc ? (
                        <button type="button" className="text-[#7ce8b4] hover:underline" onClick={() => navigate("part", { code: r.lcsc })}>
                          {r.lcsc}
                        </button>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-1.5 pr-3 text-right font-mono text-[11px] text-[#c8d4cd]">{fmtNum(r.stock)}</td>
                    <td className="py-1.5 font-mono text-[11px] text-[#9fb0a6]">{r.match_mpn || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>

        <div className="grid gap-3 lg:grid-cols-2">
          <Section title="元件清单" extra={<WbBadge>{data.components.length} 个</WbBadge>}>
            <div className="scroll-slim max-h-[260px] overflow-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-[#243129] font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
                    <th className="py-1.5 pr-3">位号</th>
                    <th className="py-1.5 pr-3">名称</th>
                    <th className="py-1.5 pr-3">值</th>
                    <th className="py-1.5">封装</th>
                  </tr>
                </thead>
                <tbody>
                  {data.components.map((c, i) => (
                    <tr key={i} className="border-b border-[#1a241f]">
                      <td className="py-1.5 pr-3 font-mono text-[11px] text-[#c8d4cd]">{c.ref}</td>
                      <td className="py-1.5 pr-3 text-[11px] text-[#e8efe9]">{c.name}</td>
                      <td className="py-1.5 pr-3 font-mono text-[11px] text-[#9fb0a6]">{c.value}</td>
                      <td className="py-1.5 font-mono text-[11px] text-[#9fb0a6]">{c.package}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          <Section title="导出文件" extra={<WbBadge>{data.artifacts.length} 个</WbBadge>}>
            <div className="flex flex-col gap-1.5">
              {data.artifacts.map((a) => (
                <details key={a.name} className="rounded border border-[#2b3a31] bg-[#0f1613] px-2.5 py-1.5">
                  <summary className="flex cursor-pointer items-center justify-between gap-2 font-mono text-[11px] text-[#e8efe9]">
                    <span>{a.name}</span>
                    <span className="text-[10px] text-[#8a9a91]">{fmtBytes(a.bytes)}</span>
                  </summary>
                  {a.preview ? (
                    <pre className="scroll-slim mt-2 max-h-[200px] overflow-auto whitespace-pre-wrap break-words rounded bg-[#0b100e] p-2 font-mono text-[10px] leading-relaxed text-[#b9c7bf]">
                      {a.preview}
                    </pre>
                  ) : (
                    <div className="mt-1.5 font-mono text-[10px] text-[#5f6f67]">二进制文件，已保存到项目目录</div>
                  )}
                </details>
              ))}
            </div>
          </Section>
        </div>

        <Section title="资料引用" extra={<WbBadge>{citations.length} 条</WbBadge>}>
          {citations.length === 0 ? (
            <div className="text-xs text-[#8a9a91]">没有联网引用记录</div>
          ) : (
            <ul className="flex flex-col gap-1.5">
              {citations.map((c, i) => (
                <li key={i} className="min-w-0">
                  <a href={str(c.url, "#")} target="_blank" rel="noreferrer" className="text-xs text-[#7ce8b4] hover:underline">
                    {i + 1}. {str(c.title, str(c.url))}
                  </a>
                  {c.snippet ? <div className="mt-0.5 line-clamp-2 text-[11px] text-[#8a9a91]">{str(c.snippet)}</div> : null}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <details className={`${CARD} p-3`}>
          <summary className="cursor-pointer font-mono text-[11px] uppercase tracking-[0.14em] text-[#7ce8b4]">原始规格数据</summary>
          <div className="mt-2">
            <JsonBlock value={data.spec || {}} maxH="320px" />
          </div>
        </details>
      </div>
    </ScreenShell>
  );
}
