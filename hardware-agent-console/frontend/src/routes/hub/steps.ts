import { wbApi } from "@/routes/workbench/wbApi";
import type { SimResult } from "@/routes/workbench/wbTypes";
import type { FeatureStep } from "./types";

export const DEFAULT_NETLIST = `* RC low-pass filter
V1 in 0 DC 0 AC 1 SIN(0 1 1000)
R1 in out 1k
C1 out 0 1u
.tran 0.00005 0.005
.ac dec 20 10 100k
.end`;

function num(v: unknown, fallback: number): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function fmt(n: unknown, digits = 4): string {
  const v = Number(n);
  return Number.isFinite(v) ? Number(v.toFixed(digits)).toString() : String(n ?? "—");
}

export const FEATURE_STEPS: FeatureStep[] = [
  {
    id: "reason",
    title: "需求解析",
    tag: "01 / REASON",
    hint: "描述你要做的电路板，解析设计意图、约束与推荐工具（基于真实立创元件库）",
    placeholder: "例如：做一个 40x30mm 双层板，STM32F103，两个 LED，SWD 接口",
    example: "做一个 40x30mm 双层板，STM32F103，两个 LED，SWD 接口",
    multiline: true,
    run: async (input) => {
      const r = await wbApi.reason(input, { use_web: false, use_llm: false });
      const lines: string[] = [
        `intent      ${r.intent_label} (${r.intent})`,
        `confidence  ${fmt(r.answer.confidence * 100, 1)}%`,
      ];
      const c = r.analysis.constraints as Record<string, unknown> | undefined;
      if (Array.isArray(c?.board_mm)) lines.push(`board_mm    [${(c.board_mm as unknown[]).join(", ")}]`);
      if (c && Object.keys(c).length) lines.push(`constraints ${JSON.stringify(c)}`);
      if (r.analysis.parts?.length) lines.push(`parts       ${r.analysis.parts.join(", ")}`);
      if (r.analysis.calculators?.length) lines.push(`calcs       ${r.analysis.calculators.join(", ")}`);
      lines.push(`summary     ${r.answer.summary}`);
      r.answer.next_actions.slice(0, 3).forEach((a, i) => lines.push(`next[${i}]     ${a}`));
      return { lines, patch: { prompt: input } };
    },
  },
  {
    id: "catalog",
    title: "元件检索",
    tag: "02 / CATALOG",
    hint: "在 729 万真实立创元件库中检索料号 / 型号 / 关键词；结果可直接加入下单清单",
    placeholder: "例如：STM32F103C8T6 或 C8734",
    example: "STM32F103C8T6",
    multiline: true,
    run: async (input) => {
      const r = await wbApi.catalogSearch({ q: input, limit: 8 });
      const lines: string[] = [`query       ${r.query}`, `matches     ${r.total} (returned ${r.returned}, ${r.took_ms}ms)`];
      if (!r.items.length) {
        lines.push("(无匹配结果)");
      } else {
        lines.push("CODE        MPN / BRAND / PACKAGE / STOCK / PRICE");
        r.items.forEach((p) => {
          lines.push(
            `${p.code.padEnd(11)} ${(p.mpn || "—").slice(0, 22)} · ${(p.brand || "—").slice(0, 14)} · ${(p.package || "—").slice(0, 12)} · ${p.stock} · ¥${p.price}`,
          );
        });
      }
      return { lines, codes: r.items.slice(0, 4).map((p) => p.code) };
    },
  },
  {
    id: "calc",
    title: "电路计算",
    tag: "03 / CALC",
    hint: "LED 限流电阻计算，输入 JSON 参数（vsupply / vf / current_mA）",
    placeholder: '{"vsupply":5,"vf":2,"current_mA":10}',
    example: '{"vsupply":5,"vf":2,"current_mA":10}',
    multiline: true,
    run: async (input, ctx) => {
      let args: Record<string, unknown> = {};
      try {
        args = input.trim() ? (JSON.parse(input) as Record<string, unknown>) : {};
      } catch {
        throw new Error('请输入合法的 JSON 参数，例如 {"vsupply":5,"vf":2,"current_mA":10}');
      }
      const payload = {
        vsupply: num(args.vsupply, 5),
        vf: num(args.vf, 2),
        current_mA: num(args.current_mA, 10),
      };
      const r = await wbApi.runTool("calc_led_resistor", payload);
      if (!r.ok) throw new Error(r.error || "计算失败");
      const result = (r.result || {}) as Record<string, unknown>;
      const lines = Object.entries(result).map(([k, v]) => `${k.padEnd(14)} ${fmt(v, 6)}`);
      lines.unshift(`tool         calc_led_resistor (${r.ms}ms)`);
      if (ctx.prompt) lines.push(`context      ${ctx.prompt.slice(0, 60)}`);
      return { lines };
    },
  },
  {
    id: "sim",
    title: "电路仿真",
    tag: "04 / SPICE",
    hint: "手写 SPICE 网表，运行工作点 / 瞬态 / 交流分析（可点击填入示例）",
    placeholder: "输入 SPICE 网表",
    example: DEFAULT_NETLIST,
    multiline: true,
    run: async (input, ctx) => {
      const netlist = input.trim() || ctx.netlist || DEFAULT_NETLIST;
      const r: SimResult = await wbApi.simRun(netlist, "auto");
      if (!r.ok) throw new Error(r.errors.join("; ") || "仿真失败");
      const lines: string[] = [
        `analysis     ${r.analysis} (${r.elapsed_ms ?? 0}ms)`,
        `elements     ${r.parsed?.element_count ?? 0} · nodes ${r.parsed?.nodes.length ?? 0}`,
      ];
      if (r.op?.nodes) {
        Object.entries(r.op.nodes).forEach(([k, v]) => lines.push(`V(${k.padEnd(10)}) ${fmt(v, 6)} V`));
      }
      if (r.tran?.metrics) {
        Object.entries(r.tran.metrics).forEach(([k, m]) =>
          lines.push(`tran.${k.padEnd(9)} min ${fmt(m.min)} max ${fmt(m.max)} rms ${fmt(m.rms)}`),
        );
      }
      if (r.ac?.metrics) {
        Object.entries(r.ac.metrics).forEach(([k, m]) => lines.push(`ac.${k.padEnd(11)} ${JSON.stringify(m)}`));
      }
      if (r.summary) lines.push(`summary      ${r.summary}`);
      r.warnings.slice(0, 3).forEach((w) => lines.push(`warn         ${w}`));
      return { lines, patch: { netlist } };
    },
  },
  {
    id: "flow",
    title: "PCB 流程生成",
    tag: "05 / PCB FLOW",
    hint: "根据需求生成分步 PCB 设计流程（原理图 / 布局 / 布线 / DRC / 导出）",
    placeholder: "板级需求描述（留空则沿用第 1 步）",
    multiline: true,
    run: async (input, ctx) => {
      const prompt = input.trim() || ctx.prompt || "做一个 40x30mm 双层板，STM32F103，两个 LED，SWD 接口";
      const f = await wbApi.createFlow(prompt, "balanced");
      const lines: string[] = [`flow         ${f.id}`, `title        ${f.title}`, `steps        ${f.total_steps} · strategy ${f.strategy}`];
      f.steps.forEach((s) => lines.push(`  ${String(s.index).padStart(2, "0")} ${s.title} — ${s.subtitle}`));
      return { lines, patch: { prompt, flowId: f.id } };
    },
  },
  {
    id: "drc",
    title: "设计规则检查",
    tag: "06 / DRC",
    hint: "运行 DRC 与可制造性检查，输出违规项与评分",
    placeholder: "板级需求描述（留空则沿用前面步骤）",
    multiline: true,
    run: async (input, ctx) => {
      const prompt = input.trim() || ctx.prompt || "做一个 40x30mm 双层板，STM32F103，两个 LED";
      const r = await wbApi.runTool("pcb_drc", { prompt });
      if (!r.ok) throw new Error(r.error || "DRC 失败");
      const res = (r.result || {}) as Record<string, unknown>;
      const counts = (res.counts_by_rule || res.counts || {}) as Record<string, unknown>;
      const lines: string[] = [`tool         pcb_drc (${r.ms}ms)`];
      if (res.summary) lines.push(`summary      ${JSON.stringify(res.summary)}`);
      Object.entries(counts).forEach(([k, v]) => lines.push(`  ${k.padEnd(24)} ${fmt(v, 0)}`));
      if (!Object.keys(counts).length) lines.push(`result       ${JSON.stringify(res).slice(0, 400)}`);
      return { lines, patch: { prompt } };
    },
  },
  {
    id: "order",
    title: "实时下单报价",
    tag: "07 / ORDER",
    hint: "接入嘉立创真实接口，按料号实时查询库存/价格并生成下单清单（最终下单在 jlc.com 人工完成）",
    placeholder: "输入立创料号，多个用空格或逗号分隔，如 C8734 C10000",
    example: "C8734 C10000",
    multiline: true,
    run: async (input, ctx) => {
      const codes = input
        .trim()
        .split(/[\s,，;；]+/)
        .map((c) => c.trim().toUpperCase())
        .filter((c) => /^C\d+$/.test(c));
      if (!codes.length) throw new Error("请输入至少一个立创料号，例如 C8734 C10000");
      const q = await wbApi.jlcQuote(codes);
      if (!q.ok) throw new Error(q.errors.join("; ") || "实时报价失败");
      const lines: string[] = [
        `source       ${q.source} · ${q.fetched_at}`,
        `items        ${q.line_count} · total ¥${q.total_cost}`,
      ];
      q.lines.forEach((l) =>
        lines.push(`${l.code.padEnd(11)} ${(l.mpn || "—").slice(0, 20)} · stock ${l.stock} · ¥${l.price} × ${l.qty} = ¥${l.line_cost}`),
      );
      lines.push(`order_url    ${q.order_url}`);
      lines.push(q.notice);
      return { lines, codes: q.lines.map((l) => l.code), patch: { prompt: ctx.prompt } };
    },
  },
];
