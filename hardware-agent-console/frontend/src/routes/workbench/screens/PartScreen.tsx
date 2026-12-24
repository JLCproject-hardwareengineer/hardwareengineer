import { fmtNum, wbApi } from "../wbApi";
import type { ScreenProps } from "../wbTypes";
import { CARD, KV, Section, ScreenShell, WbBadge, WbButton, WbError, WbSpinner, useLoad } from "../ui";

export function PartScreen({ params, navigate }: ScreenProps) {
  const code = (params.code ?? "").trim().toUpperCase();
  const { data, error, loading, reload } = useLoad(
    () => (code ? wbApi.catalogPart(code) : Promise.reject(new Error("缺少料号，用法：/part C8734"))),
    [code],
  );

  const lcscUrl = code ? `https://www.lcsc.com/product-detail/${encodeURIComponent(code)}.html` : "";

  return (
    <ScreenShell
      eyebrow="CATALOG · PART"
      title={data ? `${data.code} · ${data.mpn || "—"}` : code || "元件详情"}
      subtitle={data?.description || "立创元件库料号详情"}
      actions={
        <>
          <WbButton onClick={() => navigate("catalog", data?.mpn ? { q: data.mpn } : {})}>← 返回检索</WbButton>
          {data && (
            <a
              href={lcscUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-7 items-center rounded-md border border-[#2b3a31] bg-[#131c18] px-2.5 font-mono text-[11px] text-[#b9c7bf] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
            >
              立创商城页面 ↗
            </a>
          )}
        </>
      }
    >
      {loading && <WbSpinner label="读取元件记录…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {data && (
        <div className="flex flex-col gap-3">
          <div className={`${CARD} p-4`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xl font-semibold text-[#7ce8b4]">{data.code}</span>
              <span className="font-mono text-sm text-[#e8efe9]">{data.mpn || "—"}</span>
              {data.official && <WbBadge tone="ok">官方库</WbBadge>}
              {data.in_stock && <WbBadge tone="lime">有库存</WbBadge>}
              {data.jlc_class && <WbBadge tone="accent">{data.jlc_class}</WbBadge>}
              {data.source && <WbBadge>{data.source}</WbBadge>}
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[#b9c7bf]">{data.description || "无描述"}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <WbButton
                variant="primary"
                onClick={() =>
                  navigate("agent", {
                    q: `请分析立创元件 ${data.code}（${data.mpn || "未知型号"}，${data.package || "未知封装"}）的关键参数、常见替代料与选型风险。`,
                  })
                }
              >
                让 Agent 分析 →
              </WbButton>
              <WbButton
                onClick={() =>
                  navigate("reason", {
                    q: `立创元件 ${data.code} ${data.mpn || ""} 的选型要点、替代料与设计注意事项`,
                  })
                }
              >
                推理与证据 →
              </WbButton>
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <Section title="核心参数">
              <div className="grid grid-cols-2 gap-3">
                <KV k="品牌" v={data.brand || "—"} mono={false} />
                <KV k="分类" v={data.category || "—"} mono={false} />
                <KV k="封装" v={data.package || "—"} />
                <KV k="库存" v={fmtNum(data.stock)} />
                <KV k="单价" v={data.price ? `¥${data.price}` : "—"} />
                <KV k="价格文本" v={data.price_text || "—"} />
                <KV k="官方库" v={data.official ? "是" : "否"} />
                <KV k="有库存" v={data.in_stock ? "是" : "否"} />
                <KV k="来源" v={data.source || "—"} />
                <KV k="状态位" v={String(data.flags ?? 0)} />
              </div>
            </Section>
            <Section title="原始记录">
              <pre className="scroll-slim max-h-[280px] overflow-auto rounded-md border border-[#1f2b25] bg-[#0b100e] p-2.5 font-mono text-[11px] leading-relaxed text-[#b9c7bf]">
                {JSON.stringify(data, null, 2)}
              </pre>
            </Section>
          </div>
        </div>
      )}
    </ScreenShell>
  );
}
