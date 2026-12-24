import { fmtNum, wbApi } from "../wbApi";
import type { ExampleItem, ScreenProps } from "../wbTypes";
import { CARD, ScreenShell, WbBadge, WbButton, WbEmpty, WbError, WbSpinner, useLoad } from "../ui";

export function ExampleStats({ item }: { item: ExampleItem }) {
  const s = item.summary || {};
  const routed = Number(s.routed || 0);
  const total = Number(s.total_connections || 0);
  return (
    <div className="mt-3 flex flex-wrap gap-1.5">
      {s.size && <WbBadge>{String(s.size)}</WbBadge>}
      {s.layers ? <WbBadge>{String(s.layers)} 层</WbBadge> : null}
      {s.solder_mask_color && <WbBadge>{String(s.solder_mask_color)}</WbBadge>}
      {s.surface_finish && <WbBadge>{String(s.surface_finish)}</WbBadge>}
      <WbBadge tone="accent">{fmtNum(Number(s.components || 0))} 元件</WbBadge>
      <WbBadge tone="accent">{fmtNum(Number(s.nets || 0))} 网络</WbBadge>
      <WbBadge tone={total > 0 && routed >= total ? "ok" : "default"}>
        布线 {routed}/{total}
      </WbBadge>
      <WbBadge tone={s.drc_clean ? "ok" : "warn"}>
        {s.drc_clean ? "DRC 通过" : `DRC ${Number(s.drc_violations || 0)} 项`}
      </WbBadge>
      {s.total_cost !== undefined && <WbBadge tone="lime">¥{Number(s.total_cost).toFixed(2)}</WbBadge>}
      {s.bom_lines !== undefined && <WbBadge>{String(s.bom_lines)} BOM 行</WbBadge>}
    </div>
  );
}

export function ExamplesScreen({ navigate }: ScreenProps) {
  const { data, error, loading, reload } = useLoad(() => wbApi.examples(), []);

  return (
    <ScreenShell
      eyebrow="EXAMPLES · 项目实例"
      title="示例项目"
      subtitle="独立于 AI Agent 存放的完整项目实例：流程步骤、BOM、布线、DRC 与导出文件"
      actions={<WbButton onClick={reload}>刷新</WbButton>}
    >
      {loading && !data && <WbSpinner label="读取实例列表…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {data && data.examples.length === 0 && (
        <WbEmpty title="还没有项目实例" hint="通过 /flow 创建流程，或运行工作台实例构建命令生成" />
      )}
      {data && data.examples.length > 0 && (
        <div className="flex flex-col gap-3">
          {data.examples.map((ex) => (
            <div key={ex.id} className={`${CARD} p-4`}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-semibold text-[#e8efe9]">{ex.title}</h2>
                    <WbBadge tone="accent">{ex.id}</WbBadge>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#9fb0a6]">{ex.prompt}</p>
                </div>
                <WbButton variant="primary" onClick={() => navigate("example", { id: ex.id })}>
                  查看详情 →
                </WbButton>
              </div>
              <ExampleStats item={ex} />
              <div className="mt-3 flex flex-wrap items-center gap-3 font-mono text-[10px] text-[#5f6f67]">
                <span>{ex.steps} 个步骤</span>
                <span>{ex.artifacts.length} 个导出文件</span>
                {ex.created_via && <span>{ex.created_via}</span>}
              </div>
            </div>
          ))}
        </div>
      )}
    </ScreenShell>
  );
}
