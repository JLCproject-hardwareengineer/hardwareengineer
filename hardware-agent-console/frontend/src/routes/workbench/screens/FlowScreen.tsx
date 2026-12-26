import { useCallback, useEffect, useRef, useState } from "react";

import { fmtBytes, fmtNum, wbApi } from "../wbApi";
import type { Flow, ScreenProps } from "../wbTypes";
import { CARD, JsonBlock, KV, Section, ScreenShell, WbBadge, WbButton, WbError, WbGateNotice, WbSpinner, errText } from "../ui";

const STRATEGIES: { id: string; label: string; hint: string }[] = [
  { id: "fast", label: "快速", hint: "加权 A*，速度最快" },
  { id: "balanced", label: "均衡", hint: "加权 A* + 多起点重启" },
  { id: "quality", label: "质量", hint: "阻挡感知拆线重布 + 退火排序" },
  { id: "dense", label: "高密", hint: "3 态转向 A* + 低过孔代价" },
  { id: "lowvia", label: "少过孔", hint: "高过孔代价 + 顶层横/底层纵偏好" },
  { id: "length", label: "短线长", hint: "线长优先退火排序" },
  { id: "extreme", label: "极致", hint: "转向 A* + 协商重布 + 模拟退火（较慢）" },
  { id: "power", label: "电源优先", hint: "电源网络先行 + 转向 A* + 退火排序" },
  { id: "manhattan", label: "曼哈顿", hint: "偶数层横走 / 奇数层竖走 + 转向 A*" },
  { id: "lowbend", label: "少拐角", hint: "高转向罚分 3 态 A* + 退火排序" },
  { id: "negotiated", label: "协商", hint: "历史拥塞惩罚协商 + 转向 A* + 退火" },
  { id: "evolution", label: "进化", hint: "交叉 / 变异 / 精英保留的进化排序" },
  { id: "tabu", label: "禁忌", hint: "禁忌表 / 特赦的禁忌搜索排序" },
  { id: "aco", label: "蚁群", hint: "信息素矩阵 + 轮盘选择的蚁群排序" },
  { id: "rl", label: "强化学习", hint: "Q-Learning 动作价值表 + 邻域动作" },
  { id: "ils", label: "ILS", hint: "迭代局部搜索：两邻域改进 + 随机扰动" },
  { id: "swarm", label: "粒子群", hint: "PSO 权重向量 + 个体/全局最优引导" },
  { id: "beam", label: "束搜索", hint: "每层保留前二候选顺序的束搜索" },
  { id: "hybrid", label: "混合", hint: "协商拥塞 + 遗传进化组合优化（较慢）" },
];

function rec(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}
function arr(v: unknown): Record<string, unknown>[] {
  return Array.isArray(v) ? (v as Record<string, unknown>[]) : [];
}
function str(v: unknown, d = "—"): string {
  return v === null || v === undefined || v === "" ? d : String(v);
}
function num(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

function StatGrid({ items }: { items: [string, string | number][] }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {items.map(([k, v]) => (
        <div key={k} className={`${CARD} px-3 py-2`}>
          <KV k={k} v={String(v)} />
        </div>
      ))}
    </div>
  );
}

function MiniTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <div className="scroll-slim overflow-x-auto">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-[#243129] font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">
            {head.map((h) => (
              <th key={h} className="py-1.5 pr-3">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-[#1a241f]">
              {r.map((c, j) => (
                <td key={j} className="py-1.5 pr-3 font-mono text-[11px] text-[#c8d4cd]">
                  {String(c)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StepResult({
  stepId,
  result,
  navigate,
}: {
  stepId: string;
  result: Record<string, unknown> | null;
  navigate: ScreenProps["navigate"];
}) {
  const r = rec(result);
  if (!result) return <JsonBlock value={result} />;

  if (stepId === "spec") {
    const features = rec(r.features);
    return (
      <div className="flex flex-col gap-3">
        <div className={`${CARD} p-4`}>
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">标题</div>
          <div className="mt-1 text-lg font-semibold text-[#e8efe9]">{str(r.title)}</div>
        </div>
        <StatGrid
          items={[
            ["主控", str(r.mcu)],
            ["层数", str(r.layers)],
            ["尺寸 mm", `${str(r.width_mm)} × ${str(r.height_mm)}`],
            ["阻焊颜色", str(r.color)],
            ["表面处理", str(r.surface_finish)],
            ["布线策略", str(r.route_strategy)],
            ["倒角", r.chamfer ? "是" : "否"],
          ]}
        />
        {Object.keys(features).length > 0 && (
          <Section title="功能特性">
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(features).map(([k, v]) => (
                <WbBadge key={k} tone={v ? "ok" : "default"}>
                  {k}: {Array.isArray(v) ? v.join(",") : String(v)}
                </WbBadge>
              ))}
            </div>
          </Section>
        )}
        {arr(r.notes).length > 0 && (
          <Section title="解析说明">
            <ul className="flex flex-col gap-1 text-xs text-[#b9c7bf]">
              {arr(r.notes).map((n, i) => (
                <li key={i}>· {str(n)}</li>
              ))}
            </ul>
          </Section>
        )}
        {arr(r.warnings).length > 0 && (
          <Section title="提示">
            <ul className="flex flex-col gap-1 text-xs text-[#f5c26b]">
              {arr(r.warnings).map((n, i) => (
                <li key={i}>! {str(n)}</li>
              ))}
            </ul>
          </Section>
        )}
      </div>
    );
  }

  if (stepId === "research") {
    return (
      <div className="flex flex-col gap-3">
        <Section title="检索词">
          <div className="flex flex-wrap gap-1.5">
            {arr(r.queries).map((q, i) => (
              <WbBadge key={i} tone="accent">
                {str(q)}
              </WbBadge>
            ))}
          </div>
        </Section>
        <Section title="参考资料" extra={<WbBadge>{arr(r.citations).length} 条</WbBadge>}>
          {arr(r.citations).length === 0 ? (
            <div className="text-xs text-[#8a9a91]">没有取到网页结果（可能离线或被限流）</div>
          ) : (
            <ul className="flex flex-col gap-2">
              {arr(r.citations).map((c, i) => (
                <li key={i} className="min-w-0">
                  <a
                    href={str(c.url, "#")}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-[#7ce8b4] hover:underline"
                  >
                    {i + 1}. {str(c.title, str(c.url))}
                  </a>
                  {c.snippet ? <div className="mt-0.5 line-clamp-2 text-[11px] text-[#8a9a91]">{str(c.snippet)}</div> : null}
                </li>
              ))}
            </ul>
          )}
        </Section>
        {arr(r.key_parts).length > 0 && (
          <Section title="关键元件（立创库）">
            <MiniTable
              head={["料号", "型号", "品牌", "封装", "库存", "单价"]}
              rows={arr(r.key_parts).map((p) => [
                str(p.code),
                str(p.mpn),
                str(p.brand),
                str(p.package),
                fmtNum(num(p.stock)),
                p.price ? `¥${p.price}` : "—",
              ])}
            />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {arr(r.key_parts).map((p, i) => (
                <WbButton key={i} onClick={() => navigate("part", { code: str(p.code) })}>
                  {str(p.code)} →
                </WbButton>
              ))}
            </div>
          </Section>
        )}
        {arr(r.errors).length > 0 && (
          <div className="rounded border border-[#5a4a26] bg-[#2a2114] px-3 py-2 font-mono text-[11px] text-[#f5c26b]">
            {arr(r.errors).map((e, i) => (
              <div key={i}>{str(e)}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (stepId === "design") {
    const comps = arr(r.components);
    const nets = arr(r.nets);
    return (
      <div className="flex flex-col gap-3">
        <StatGrid
          items={[
            ["元件数", comps.length],
            ["网络数", nets.length],
            ["BOM 行数", arr(rec(r.bom).rows).length],
          ]}
        />
        <Section title="元件清单" extra={<WbBadge>{comps.length} 个</WbBadge>}>
          <div className="scroll-slim max-h-[360px] overflow-auto">
            <MiniTable
              head={["位号", "名称", "值", "封装"]}
              rows={comps.map((c) => [str(c.ref), str(c.name), str(c.value), str(c.package)])}
            />
          </div>
        </Section>
        <Section title="网络" extra={<WbBadge>{nets.length} 个</WbBadge>}>
          <div className="flex flex-wrap gap-1.5">
            {nets.map((n, i) => (
              <span key={i} className="rounded border border-[#2b3a31] bg-[#17211c] px-1.5 py-0.5 font-mono text-[10px] text-[#9fb0a6]">
                {str(n.name)} <span className="text-[#7ce8b4]">{num(n.pins)}</span>
              </span>
            ))}
          </div>
        </Section>
        {arr(r.warnings).length > 0 && (
          <div className="rounded border border-[#5a4a26] bg-[#2a2114] px-3 py-2 text-xs text-[#f5c26b]">
            {arr(r.warnings).map((w, i) => (
              <div key={i}>! {str(w)}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (stepId === "route") {
    const total = num(r.total_connections);
    const routed = num(r.routed_connections);
    const unrouted = r.unrouted_connections !== undefined ? num(r.unrouted_connections) : Math.max(0, total - routed);
    const pct = total > 0 ? Math.round((routed / total) * 100) : 0;
    return (
      <div className="flex flex-col gap-3">
        <StatGrid
          items={[
            ["已布通", `${routed} / ${total} (${pct}%)`],
            ["未布通", unrouted],
            ["过孔", num(r.via_count)],
            ["线长 mm", num(r.wire_length_mm)],
            ["策略", str(r.strategy)],
            ["轮次", str(r.passes)],
            ["耗时 ms", num(r.elapsed_ms)],
          ]}
        />
        <div className={`${CARD} p-3`}>
          <div className="h-2 w-full overflow-hidden rounded-full bg-[#1a241f]">
            <div className="h-full rounded-full bg-[#7ce8b4]" style={{ width: `${pct}%` }} />
          </div>
          {unrouted > 0 && (
            <div className="mt-2 text-[11px] text-[#f5c26b]">
              仍有 {unrouted} 条连接未布通；后续 DRC 会如实报告，可尝试 quality 策略或调整板框。
            </div>
          )}
        </div>
      </div>
    );
  }

  if (stepId === "drc") {
    const clean = Boolean(r.clean);
    const byRule = rec(r.counts_by_rule);
    const violations = arr(r.violations);
    return (
      <div className="flex flex-col gap-3">
        <div
          className={`flex items-center gap-3 rounded-lg border px-4 py-3 ${
            clean ? "border-[#2c5a45] bg-[#10281f]" : "border-[#5a4a26] bg-[#2a2114]"
          }`}
        >
          <span className={`font-mono text-lg ${clean ? "text-[#7ce8b4]" : "text-[#f5c26b]"}`}>{clean ? "✓" : "!"}</span>
          <div>
            <div className={`text-sm font-semibold ${clean ? "text-[#7ce8b4]" : "text-[#f5c26b]"}`}>
              {clean ? "DRC 通过" : `DRC 发现 ${num(r.violation_count)} 项问题`}
            </div>
            <div className="mt-0.5 text-[11px] text-[#8a9a91]">
              检查项 {num(r.checked)} 个 · 展示 {violations.length} 条
            </div>
          </div>
        </div>
        {Object.keys(byRule).length > 0 && (
          <Section title="按规则统计">
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(byRule).map(([k, v]) => (
                <WbBadge key={k} tone={num(v) > 0 ? "warn" : "default"}>
                  {k}: {num(v)}
                </WbBadge>
              ))}
            </div>
          </Section>
        )}
        {violations.length > 0 && (
          <Section title="违规明细">
            <div className="flex flex-col gap-1.5">
              {violations.map((v, i) => (
                <div key={i} className="rounded border border-[#2b3a31] bg-[#0f1613] px-2.5 py-1.5 font-mono text-[11px] text-[#c8d4cd]">
                  <span className="text-[#f5c26b]">{str(v.rule || v.kind || v.type, "rule")}</span>{" "}
                  {str(v.message || v.detail || v.text || JSON.stringify(v))}
                </div>
              ))}
            </div>
          </Section>
        )}
      </div>
    );
  }

  if (stepId === "bom") {
    const rows = arr(r.rows);
    return (
      <div className="flex flex-col gap-3">
        <StatGrid
          items={[
            ["BOM 行数", num(r.line_count)],
            ["已匹配立创料号", num(r.matched)],
            ["预估成本", `¥${num(r.estimated_cost).toFixed(2)}`],
          ]}
        />
        <Section title="BOM 匹配明细" extra={<WbBadge>{rows.length} 行</WbBadge>}>
          <div className="scroll-slim max-h-[380px] overflow-auto">
            <MiniTable
              head={["位号", "型号/值", "封装", "数量", "单价", "立创料号", "库存"]}
              rows={rows.map((b) => [
                str(b.refs),
                str(b.comment),
                str(b.footprint),
                num(b.quantity),
                num(b.unit_price).toFixed(4),
                str(b.lcsc),
                fmtNum(num(b.stock)),
              ])}
            />
          </div>
        </Section>
      </div>
    );
  }

  if (stepId === "export") {
    const files = arr(r.files);
    return (
      <div className="flex flex-col gap-3">
        <StatGrid
          items={[
            ["文件数", files.length],
            ["总大小", fmtBytes(num(r.total_bytes))],
          ]}
        />
        <Section title="导出文件">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {files.map((f, i) => (
              <div key={i} className={`${CARD} flex items-center justify-between gap-2 px-3 py-2`}>
                <span className="truncate font-mono text-xs text-[#e8efe9]">{str(f.name)}</span>
                <span className="shrink-0 font-mono text-[10px] text-[#8a9a91]">{fmtBytes(num(f.bytes))}</span>
              </div>
            ))}
          </div>
        </Section>
      </div>
    );
  }

  if (stepId === "done") {
    const s = rec(r.summary);
    const artifacts = arr(r.artifacts);
    return (
      <div className="flex flex-col gap-3">
        <div className="rounded-lg border border-[#2c5a45] bg-[#10281f] px-4 py-3">
          <div className="font-mono text-sm font-semibold text-[#7ce8b4]">✓ 流程完成 · {str(r.project_id)}</div>
          <div className="mt-1 text-xs text-[#b9c7bf]">{str(r.title || s.title)}</div>
        </div>
        <StatGrid
          items={[
            ["元件数", num(s.components)],
            ["网络数", num(s.nets)],
            ["布通", `${num(s.routed)} / ${num(s.total_connections)}`],
            ["过孔", num(s.vias)],
            ["线长 mm", num(s.wire_length_mm)],
            ["DRC", s.drc_clean ? "通过" : `${num(s.drc_violations)} 项`],
            ["预估成本", `¥${num(s.total_cost).toFixed(2)}`],
            ["BOM 行数", num(s.bom_lines)],
          ]}
        />
        <Section title="导出文件">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {artifacts.map((f, i) => (
              <div key={i} className={`${CARD} flex items-center justify-between gap-2 px-3 py-2`}>
                <span className="truncate font-mono text-xs text-[#e8efe9]">{str(f.name)}</span>
                <span className="shrink-0 font-mono text-[10px] text-[#8a9a91]">{fmtBytes(num(f.bytes))}</span>
              </div>
            ))}
          </div>
        </Section>
      </div>
    );
  }

  return <JsonBlock value={result} />;
}

export function FlowScreen({ params, navigate, notify, gateLocked }: ScreenProps) {
  const flowId = params.flow_id;
  const [prompt, setPrompt] = useState(params.prompt ?? "");
  const [strategy, setStrategy] = useState(params.strategy ?? "balanced");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const [flow, setFlow] = useState<Flow | null>(null);
  const [shown, setShown] = useState(0);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [auto, setAuto] = useState(true);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const [elapsed, setElapsed] = useState(0);

  const aliveRef = useRef(true);
  const runningRef = useRef(false);
  const timerRef = useRef<number | null>(null);
  const autoRef = useRef(true);
  const advanceRef = useRef<(idx: number) => void>(() => undefined);

  useEffect(() => {
    autoRef.current = auto;
  }, [auto]);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!running) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const id = window.setInterval(() => setElapsed(Date.now() - started), 250);
    return () => window.clearInterval(id);
  }, [running]);

  const clearTimer = () => {
    if (timerRef.current) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const runStep = useCallback(
    async (idx: number) => {
      if (!flowId || runningRef.current) return;
      runningRef.current = true;
      setRunning(true);
      setError("");
      try {
        const f = await wbApi.nextFlow(flowId);
        if (!aliveRef.current) return;
        setFlow(f);
        setShown(idx);
        const st = f.steps[idx];
        if (st?.status === "done" && f.status === "running" && idx + 1 < f.steps.length) {
          clearTimer();
          timerRef.current = window.setTimeout(() => {
            timerRef.current = null;
            if (autoRef.current && aliveRef.current) advanceRef.current(idx + 1);
          }, 1800);
        }
      } catch (e) {
        if (aliveRef.current) setError(errText(e));
      } finally {
        runningRef.current = false;
        if (aliveRef.current) setRunning(false);
      }
    },
    [flowId],
  );

  const advanceTo = useCallback(
    (idx: number) => {
      clearTimer();
      setShown(idx);
      void runStep(idx);
    },
    [runStep],
  );

  useEffect(() => {
    advanceRef.current = advanceTo;
  }, [advanceTo]);

  useEffect(() => {
    if (!flowId) return;
    let alive = true;
    clearTimer();
    setLoading(true);
    setError("");
    setFlow(null);
    wbApi
      .flow(flowId)
      .then((f) => {
        if (!alive) return;
        const total = f.steps.length;
        let idx = f.current_step;
        if (f.status === "done" || idx >= total) idx = Math.max(0, total - 1);
        setFlow(f);
        setShown(idx);
        setLoading(false);
        const st = f.steps[idx];
        if (st && st.status !== "done") {
          void runStep(idx);
        } else if (st && st.status === "done" && f.status === "running" && idx + 1 < total) {
          timerRef.current = window.setTimeout(() => {
            timerRef.current = null;
            if (autoRef.current && aliveRef.current) advanceRef.current(idx + 1);
          }, 1200);
        }
      })
      .catch((e: unknown) => {
        if (alive) {
          setError(errText(e));
          setLoading(false);
        }
      });
    return () => {
      alive = false;
      clearTimer();
    };
  }, [flowId, tick, runStep]);

  const create = async () => {
    if (!prompt.trim()) return;
    if (gateLocked) {
      setCreateError("未配置 API Key：新建流程已被锁定（403 api_key_required）");
      return;
    }
    setCreating(true);
    setCreateError("");
    try {
      const f = await wbApi.createFlow(prompt.trim(), strategy);
      notify(`已创建流程 ${f.id}（${f.total_steps} 步）`, "ok");
      navigate("flow", { flow_id: f.id });
    } catch (e) {
      setCreateError(errText(e));
    } finally {
      setCreating(false);
    }
  };

  if (!flowId) {
    return (
      <ScreenShell
        eyebrow="FLOW · NEW"
        title="新建 PCB 流程"
        subtitle="8 个步骤 · 每一步独立一屏 · 本步完成后自动跳转下一步"
      >
        <div className="flex max-w-[860px] flex-col gap-3">
          {gateLocked && (
            <WbGateNotice hint="新建 PCB 流程（解析 → 原理图/BOM → 自动布线 → DRC → 导出）已被锁定：配置 API Key 后才能创建。" />
          )}
          <div className={`${CARD} p-3.5`}>
            <label className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]" htmlFor="flow-prompt">
              板子需求
            </label>
            <textarea
              id="flow-prompt"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={4}
              placeholder="描述尺寸、层数、阻焊颜色、主控、外设、接口与工艺要求…"
              className="mt-1.5 w-full resize-y rounded-md border border-[#2b3a31] bg-[#0f1613] p-2.5 text-[13px] leading-relaxed text-[#e8efe9] outline-none placeholder:text-[#5f6f67] focus:border-[#3f7a5f]"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">布线策略</span>
            {STRATEGIES.map((s) => (
              <button
                key={s.id}
                type="button"
                title={s.hint}
                onClick={() => setStrategy(s.id)}
                className={`rounded-md border px-2.5 py-1 font-mono text-[11px] ${
                  strategy === s.id
                    ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                    : "border-[#2b3a31] bg-[#131c18] text-[#9fb0a6] hover:border-[#3f7a5f]"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>
          <div>
            <WbButton variant="primary" onClick={() => void create()} disabled={creating || !prompt.trim() || gateLocked}>
              {gateLocked ? "🔒 需先配置 API Key" : creating ? "创建中…" : "创建流程并开始 →"}
            </WbButton>
          </div>
          {createError && <WbError error={createError} />}
          <div className="font-mono text-[11px] leading-relaxed text-[#5f6f67]">
            流程：需求解析 → 资料研究 → 原理图与 BOM → 自动布线 → DRC → 立创元件匹配 → 导出制造文件 → 完成
          </div>
        </div>
      </ScreenShell>
    );
  }

  if (loading && !flow) {
    return (
      <ScreenShell eyebrow="FLOW" title="加载流程…" subtitle={flowId}>
        <WbSpinner label="读取流程状态…" />
      </ScreenShell>
    );
  }

  if (!flow) {
    return (
      <ScreenShell eyebrow="FLOW" title="流程" subtitle={flowId}>
        <WbError error={error || "流程不存在"} onRetry={() => setTick((t) => t + 1)} />
      </ScreenShell>
    );
  }

  const total = flow.steps.length;
  const idx = Math.min(shown, total - 1);
  const step = flow.steps[idx];
  const nextStep = idx + 1 < total ? flow.steps[idx + 1] : null;
  const stepDone = step.status === "done";
  const stepError = step.status === "error";
  const active = !stepDone && !stepError;

  return (
    <ScreenShell
      eyebrow={`FLOW · ${flow.id}`}
      title={flow.title || "PCB 设计流程"}
      subtitle={flow.prompt}
      actions={
        <>
          <WbButton onClick={() => navigate("flow")}>+ 新建流程</WbButton>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {gateLocked && <WbGateNotice hint="流程执行（布线 / DRC / 导出）已被锁定：配置 API Key 后才能继续执行步骤。" />}
        <div className="flex gap-1">
          {flow.steps.map((s, i) => (
            <div
              key={s.id}
              title={`${i + 1}. ${s.title} · ${s.status}`}
              className={`h-1.5 flex-1 rounded-full ${
                s.status === "done"
                  ? "bg-[#7ce8b4]"
                  : i === idx
                    ? "bg-[#c9f25c]"
                    : s.status === "error"
                      ? "bg-[#ff8b82]"
                      : "bg-[#1f2b25]"
              }`}
            />
          ))}
        </div>

        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-[#7ce8b4]">
              STEP {idx + 1} / {total}
            </div>
            <h2 className="mt-1 text-xl font-semibold text-[#e8efe9]">{step.title}</h2>
            <p className="mt-0.5 text-xs text-[#8a9a91]">{step.subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {stepDone && <WbBadge tone="ok">完成 {step.ms} ms</WbBadge>}
            {stepError && <WbBadge tone="err">失败</WbBadge>}
            {active && <WbBadge tone="lime">执行中</WbBadge>}
            {flow.status === "running" && stepDone && nextStep && (
              <>
                <label className="flex items-center gap-1.5 font-mono text-[10px] text-[#8a9a91]">
                  <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> 自动跳转
                </label>
                <WbButton variant="primary" onClick={() => advanceTo(idx + 1)} disabled={gateLocked}>
                  下一步：{nextStep.title} →
                </WbButton>
              </>
            )}
          </div>
        </div>

        {error && <WbError error={error} onRetry={() => setTick((t) => t + 1)} />}

        {active && (
          <div className={`${CARD} flex items-center gap-3 p-4`}>
            <span className="h-2 w-2 animate-soft-pulse rounded-full bg-[#c9f25c]" />
            <div className="font-mono text-xs text-[#b9c7bf]">
              正在执行「{step.title}」… {(elapsed / 1000).toFixed(1)}s
            </div>
          </div>
        )}

        {stepError && (
          <div className="flex flex-col gap-2">
            <WbError error={step.error || "步骤执行失败"} />
            <div>
              <WbButton variant="primary" onClick={() => void runStep(idx)} disabled={running || gateLocked}>
                重试该步骤
              </WbButton>
            </div>
          </div>
        )}

        {stepDone && (
          <>
            <StepResult stepId={step.id} result={step.result} navigate={navigate} />
            {flow.status === "running" && nextStep && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#2b3a31] bg-[#0f1613] px-3.5 py-2.5">
                <div className="font-mono text-[11px] text-[#8a9a91]">
                  {auto ? "下一步完成后自动跳转" : "自动跳转已关闭"} · 下一步：
                  <span className="text-[#c9f25c]">
                    {" "}
                    STEP {idx + 2} {nextStep.title}
                  </span>
                </div>
                <WbButton variant="primary" onClick={() => advanceTo(idx + 1)} disabled={gateLocked}>
                  立即继续 →
                </WbButton>
              </div>
            )}
            {flow.status === "done" && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#2c5a45] bg-[#10281f] px-3.5 py-3">
                <div className="text-xs text-[#b9c7bf]">
                  全部 {total} 步完成，项目已保存。可以新建流程，或在 Agent 中继续修改需求。
                </div>
                <div className="flex gap-2">
                  <WbButton onClick={() => navigate("flow")}>新建流程</WbButton>
                  <WbButton onClick={() => navigate("providers")}>服务商 / API Key</WbButton>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </ScreenShell>
  );
}
