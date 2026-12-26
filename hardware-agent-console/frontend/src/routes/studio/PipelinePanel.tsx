import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

import { fmtDate, fmtMs, STRATEGY_LABELS, type ProjectListItem, type StudioProject } from "./studioApi";
import { Badge, EmptyState, Spinner } from "./ui";

const RUN_STEPS = [
  { label: "解析指令 → 硬件规格", hint: "层数 / 尺寸 / 主控 / 特性 / 布线策略" },
  { label: "生成原理图网表 / BOM / 自动布局", hint: "按角色映射立创料号与封装，网格螺旋布局" },
  { label: "自动布线（双层 A* 迷宫 + 多轮重启择优）", hint: "细线宽/粗线宽分走廊 · 焊盘/过孔禁布 · 可选倒角" },
  { label: "设计规则检查 DRC", hint: "2D 精确几何 · 间距 / 线宽 / 板边 / 过孔 / 连通性" },
  { label: "生成 PCB 板 3D 模型场景", hint: "板体 / 元件体 / 焊盘 / 走线 / 过孔 / 安装孔" },
];

const STEP_INDEX: Record<string, number> = { parse: 0, design: 1, route: 2, drc: 3, scene: 4 };
const OPTIMIZER_BADGE: Record<string, string> = {
  anneal: "退火搜索",
  evolution: "进化搜索",
  tabu: "禁忌搜索",
  aco: "蚁群搜索",
  rl: "强化学习",
  ils: "ILS 局部搜索",
  swarm: "粒子群搜索",
  beam: "束搜索",
};

interface Props {
  project: StudioProject | null;
  running: boolean;
  runStart: number | null;
  history: ProjectListItem[];
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  loadingProject: boolean;
}

export function PipelinePanel({ project, running, runStart, history, onOpen, onDelete, loadingProject }: Props) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!running) return undefined;
    const t = window.setInterval(() => setNow(Date.now()), 120);
    return () => window.clearInterval(t);
  }, [running]);

  const elapsed = running && runStart ? Math.max(0, now - runStart) : 0;

  return (
    <section className="panel min-h-0 flex-1">
      <div className="panel-header">
        <div className="flex items-center gap-2">
          <span className="eyebrow text-accent-dark">STEP 02 · 生成流水线</span>
          {running ? <Badge tone="accent">运行中 {(elapsed / 1000).toFixed(1)}s</Badge> : project ? <Badge tone="ok">完成 · r{project.revision}</Badge> : <Badge tone="idle">待命</Badge>}
        </div>
        {project && !running && <span className="font-mono text-[9.5px] text-muted">总耗时 {fmtMs(project.timings?.total_ms)}</span>}
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3">
        {running ? (
          <ol className="space-y-1.5">
            {RUN_STEPS.map((s, i) => {
              const active = i === 0 && elapsed < 450 ? true : i === 1;
              return (
                <li key={s.label} className={cn("flex items-start gap-2 rounded-xl border px-2.5 py-2", i === 0 ? "border-accent/40 bg-accent-soft/60" : "border-line/70 bg-surface/60")}>
                  <span className="mt-[1px] flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[9px] font-semibold text-panel">{i + 1}</span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5 text-[11px] font-semibold text-ink">
                      {s.label}
                      {active && <Spinner className="text-accent" />}
                    </span>
                    <span className="mt-0.5 block text-[10px] leading-snug text-muted">{s.hint}</span>
                  </span>
                </li>
              );
            })}
            <li className="flex items-center gap-2 px-1 pt-1 text-[10px] text-muted">
              <Spinner className="text-accent" />
              正在调用 Studio 后端流水线（布线阶段可能耗时数秒）…
            </li>
          </ol>
        ) : project ? (
          <ol className="space-y-1.5">
            {project.log.map((e) => (
              <li key={e.step} className="rounded-xl border border-line/70 bg-surface/65 px-2.5 py-2">
                <div className="flex items-center gap-2">
                  <span className={cn("flex h-4 w-4 shrink-0 items-center justify-center rounded-full font-mono text-[9px] font-semibold", e.status === "warn" ? "bg-amber-500 text-white" : "bg-ink text-panel")}>
                    {(STEP_INDEX[e.step] ?? 0) + 1}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[11px] font-semibold text-ink" title={e.label}>
                    {e.label}
                  </span>
                  <span className="shrink-0 font-mono text-[9.5px] text-muted">{fmtMs(e.ms)}</span>
                </div>
                <div className="mt-1 pl-6 text-[10px] leading-relaxed text-ink-soft">{e.detail}</div>
                {e.status === "warn" && <div className="mt-1 pl-6"><Badge tone="warn">存在待处理项 · 见 DRC</Badge></div>}
              </li>
            ))}
          </ol>
        ) : loadingProject ? (
          <div className="flex h-full items-center justify-center gap-2 text-[11px] text-muted">
            <Spinner className="text-accent" /> 正在载入工程…
          </div>
        ) : (
          <EmptyState
            title="还没有工程"
            hint="在左侧输入一条自然语言指令并点击「生成 PCB 3D 模型 + 自动布线」。流水线会依次完成：解析 → 网表/BOM/布局 → 自动布线 → DRC → 3D 模型。"
          />
        )}

        {/* summary chips */}
        {project && !running && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Badge tone="idle">{project.summary.board.width_mm}×{project.summary.board.height_mm} mm</Badge>
            <Badge tone="idle">{project.summary.board.layers} 层 · {project.summary.board.thickness_mm}mm</Badge>
            <Badge tone="idle">{STRATEGY_LABELS[project.summary.strategy] || project.summary.strategy}</Badge>
            <Badge tone={project.summary.routed_pct >= 85 ? "ok" : "warn"}>布通 {project.summary.routed_pct}%</Badge>
            <Badge tone={project.summary.drc_geometry_violations === 0 ? "ok" : "err"}>几何违规 {project.summary.drc_geometry_violations}</Badge>
            <Badge tone="idle">拐角 {project.summary.bends ?? 0}</Badge>
            {(project.summary.order_search_steps ?? 0) > 0 && <Badge tone="idle">{OPTIMIZER_BADGE[project.summary.optimizer || ""] || "退火搜索"} {project.summary.order_search_steps} 步</Badge>}
            {(project.summary.blocker_ripups ?? 0) > 0 && <Badge tone="idle">阻挡重布 {project.summary.blocker_ripups}</Badge>}
            {(project.summary.negotiation_rounds ?? 0) > 0 && <Badge tone="idle">协商拥塞 {project.summary.negotiation_rounds} 轮</Badge>}
            {(project.summary.inner_length_mm ?? 0) > 0 && <Badge tone="idle">内层线长 {project.summary.inner_length_mm} mm</Badge>}
          </div>
        )}

        {/* history */}
        <div className="mt-3.5 border-t border-line/70 pt-2.5">
          <div className="flex items-center justify-between">
            <span className="eyebrow text-muted">工程记录 · HISTORY（{history.length}）</span>
            <span className="text-[9.5px] text-muted">保存在本地 backend/data/studio/runs</span>
          </div>
          {history.length === 0 ? (
            <div className="mt-2 text-[10.5px] text-muted">暂无历史工程。</div>
          ) : (
            <ul className="mt-1.5 space-y-1">
              {history.map((it) => {
                const active = project?.id === it.id;
                return (
                  <li key={it.id}>
                    <div
                      className={cn(
                        "group flex items-center gap-1.5 rounded-lg border px-2 py-1.5 transition",
                        active ? "border-accent/45 bg-accent-soft/70" : "border-line/60 bg-surface/55 hover:border-accent/35 hover:bg-surface",
                      )}
                    >
                      <button type="button" onClick={() => onOpen(it.id)} className="flex min-w-0 flex-1 items-center gap-2 text-left">
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="truncate text-[11px] font-semibold text-ink">{it.summary?.title || it.prompt.slice(0, 18)}</span>
                            {it.has_package && <Badge tone="accent">工程包</Badge>}
                          </span>
                          <span className="mt-0.5 block truncate text-[9.5px] text-muted">
                            {fmtDate(it.created_at)} · {it.summary?.components ?? 0} 元件 · 布通 {it.summary?.routed_pct ?? 0}% · {STRATEGY_LABELS[it.summary?.strategy || ""] || it.summary?.strategy || ""}
                          </span>
                        </span>
                        <Badge tone={(it.summary?.drc_geometry_violations ?? 0) === 0 ? "ok" : "err"}>DRC {it.summary?.drc_geometry_violations ?? 0}</Badge>
                      </button>
                      <button
                        type="button"
                        aria-label={`删除工程 ${it.id}`}
                        onClick={() => onDelete(it.id)}
                        className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-muted opacity-0 transition hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                      >
                        <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                          <path d="M6 6l12 12M18 6L6 18" />
                        </svg>
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
