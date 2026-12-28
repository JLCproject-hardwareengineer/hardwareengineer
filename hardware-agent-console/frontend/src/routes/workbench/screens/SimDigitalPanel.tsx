import { useEffect, useState } from "react";

import { wbApi, type LogicPreset } from "../wbApi";
import type { SimExtraResult } from "../wbTypes";
import { INPUT, Section, WbBadge, WbButton, WbGateNotice, WbSpinner, errText } from "../ui";
import { SimpleTable } from "./SimExtraPanel";

const FALLBACK_LOGIC: LogicPreset[] = [
  {
    id: "full_adder",
    title: "1 位全加器（组合逻辑 + 真值表）",
    netlist: "xor g1 a b ax\nxor g2 ax cin sum\nand g3 a b g_ab\nand g4 ax cin g_ac\nor g5 g_ab g_ac cout",
    vectors: [{ a: 0, b: 0, cin: 0 }, { a: 1, b: 0, cin: 1 }, { a: 1, b: 1, cin: 1 }],
    inputs: ["a", "b", "cin"],
    outputs: ["sum", "cout"],
  },
  {
    id: "mux2",
    title: "2 选 1 数据选择器 MUX",
    netlist: "not g1 sel ns\nand g2 a ns y1\nand g3 b sel y2\nor g4 y1 y2 out",
    vectors: [{ a: 1, b: 0, sel: 0 }, { a: 1, b: 0, sel: 1 }, { a: 0, b: 1, sel: 0 }],
    inputs: ["a", "b", "sel"],
    outputs: ["out"],
  },
  {
    id: "counter4",
    title: "4 位同步二进制计数器（D 触发器 + 门）",
    netlist: [
      "not n0 q0 t0",
      "xor x1 q1 q0 d1",
      "and a1 q1 q0 m1",
      "xor x2 q2 m1 d2",
      "and a2 m1 q2 m2",
      "xor x3 q3 m2 d3",
      "dff ff0 clk t0 q0",
      "dff ff1 clk d1 q1",
      "dff ff2 clk d2 q2",
      "dff ff3 clk d3 q3",
    ].join("\n"),
    vectors: Array.from({ length: 17 }, () => ({})),
    outputs: ["q0", "q1", "q2", "q3"],
  },
  {
    id: "shift4",
    title: "4 位移位寄存器（D 触发器链）",
    netlist: "dff s1 clk din q1\ndff s2 clk q1 q2\ndff s3 clk q2 q3\ndff s4 clk q3 q4",
    vectors: [...Array.from({ length: 4 }, () => ({ din: 1 })), ...Array.from({ length: 6 }, () => ({ din: 0 }))],
    inputs: ["din"],
    outputs: ["q1", "q2", "q3", "q4"],
  },
];

const FALLBACK_VERILOG = [
  {
    id: "fallback_counter",
    label: "4 位同步计数器（内置示例）",
    code: "module counter4(input clk, output reg [3:0] q);\n  always @(posedge clk) begin\n    q <= q + 4'd1;\n  end\nendmodule\n",
  },
];

type NotifyFn = (text: string, kind?: "info" | "ok" | "err") => void;

export function SimDigitalPanel({ notify, gateLocked }: { notify: NotifyFn; gateLocked?: boolean }) {
  const [mode, setMode] = useState<"logic" | "verilog">("logic");
  const [logicPresets, setLogicPresets] = useState<LogicPreset[]>(FALLBACK_LOGIC);
  const [gates, setGates] = useState<string[]>(["and", "or", "not", "nand", "nor", "xor", "xnor", "buf", "dff"]);
  const [logicId, setLogicId] = useState("full_adder");
  const [netlist, setNetlist] = useState(FALLBACK_LOGIC[0].netlist);
  const [clock, setClock] = useState("clk");
  const [logicVectorsText, setLogicVectorsText] = useState("");

  const [verilogPresets, setVerilogPresets] = useState<{ id: string; label?: string; code: string }[]>(FALLBACK_VERILOG);
  const [verilogId, setVerilogId] = useState("fallback_counter");
  const [code, setCode] = useState(FALLBACK_VERILOG[0].code);
  const [cycles, setCycles] = useState(24);
  const [vVectorsText, setVVectorsText] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SimExtraResult | null>(null);

  useEffect(() => {
    let alive = true;
    wbApi.simLogicPresets()
      .then((r) => {
        if (alive && r.presets?.length) {
          setLogicPresets(r.presets);
          setLogicId(r.presets[0].id);
          setNetlist(r.presets[0].netlist);
        }
        if (alive && r.gates?.length) setGates(r.gates);
      })
      .catch(() => {});
    wbApi.simVerilogPresets()
      .then((r) => {
        if (alive && r.presets?.length) {
          setVerilogPresets(r.presets);
          setVerilogId(r.presets[0].id);
          setCode(r.presets[0].code);
        }
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const runLogic = async () => {
    if (gateLocked) {
      notify("未配置 API Key：数字逻辑仿真已被锁定（403 api_key_required）", "err");
      return;
    }
    setLoading(true);
    setError("");
    try {
      let vectors: Record<string, unknown>[] | undefined;
      if (logicVectorsText.trim()) vectors = JSON.parse(logicVectorsText);
      const p = logicPresets.find((x) => x.id === logicId);
      const r = await wbApi.simLogic({
        netlist,
        vectors: vectors ?? null,
        clock: clock || "clk",
        inputs: p?.inputs || null,
        outputs: p?.outputs || null,
        truth_table: true,
      });
      setResult(r);
      notify(r.ok ? r.summary || "数字逻辑仿真完成" : "逻辑仿真失败", r.ok ? "ok" : "err");
    } catch (e) {
      setError(errText(e));
      notify(errText(e), "err");
    } finally {
      setLoading(false);
    }
  };

  const runVerilog = async () => {
    if (gateLocked) {
      notify("未配置 API Key：Verilog RTL 仿真已被锁定（403 api_key_required）", "err");
      return;
    }
    setLoading(true);
    setError("");
    try {
      let vectors: Record<string, unknown>[] | undefined;
      if (vVectorsText.trim()) vectors = JSON.parse(vVectorsText);
      const r = await wbApi.simVerilog({
        code,
        cycles,
        vectors: vectors ?? null,
        clock: clock || "clk",
      });
      setResult(r);
      notify(r.ok ? `Verilog 仿真完成（${String(r.vectors_run ?? cycles)} 个时钟向量）` : String(r.error || "Verilog 仿真失败"), r.ok ? "ok" : "err");
    } catch (e) {
      setError(errText(e));
      notify(errText(e), "err");
    } finally {
      setLoading(false);
    }
  };

  const renderLogicResult = (r: SimExtraResult) => {
    if (!r.ok) return <div className="font-mono text-xs text-[#ff8b82]">{String(r.error || r.summary || "仿真失败")}</div>;
    const tt = Array.isArray(r.truth_table) ? (r.truth_table as Record<string, unknown>[]) : null;
    const ttCols = Array.isArray(r.truth_table_columns) ? (r.truth_table_columns as string[]) : undefined;
    const trace = Array.isArray(r.trace) ? (r.trace as Record<string, unknown>[]) : [];
    const flatTrace = trace.map((row) => {
      const out: Record<string, unknown> = { step: row.step };
      for (const [k, v] of Object.entries((row.inputs as Record<string, unknown>) || {})) out[`in.${k}`] = v;
      for (const [k, v] of Object.entries((row.outputs as Record<string, unknown>) || {})) out[`out.${k}`] = v;
      if (!Object.keys(row.outputs || {}).length && row.state) {
        for (const [k, v] of Object.entries((row.state as Record<string, unknown>) || {})) out[`q.${k}`] = v;
      }
      return out;
    });
    return (
      <div className="space-y-3" data-testid="logic-result">
        <div className="flex flex-wrap gap-2">
          <WbBadge tone="ok">{r.sequential ? "时序电路" : "组合电路"}</WbBadge>
          <WbBadge>门数 {String(r.gate_count ?? "—")}</WbBadge>
          <WbBadge>DFF {String(r.dff_count ?? 0)}</WbBadge>
          <WbBadge tone={r.converged ? "ok" : "warn"}>收敛：{r.converged ? "是" : "否"}</WbBadge>
          <WbBadge>向量 {String(r.vectors_run ?? 0)}</WbBadge>
        </div>
        {tt && tt.length > 0 && (
          <Section title={`真值表（${tt.length} 行）`}>
            <SimpleTable rows={tt} columns={ttCols} />
          </Section>
        )}
        {flatTrace.length > 0 && (
          <Section title={`激励-响应时序表（${flatTrace.length} 步）`}>
            <SimpleTable rows={flatTrace} />
          </Section>
        )}
      </div>
    );
  };

  const renderVerilogResult = (r: SimExtraResult) => {
    if (!r.ok) return <div className="rounded-md border border-[#5c2f2c] bg-[#1c1211] p-3 font-mono text-xs text-[#ff8b82]">{String(r.error || "Verilog 仿真失败")}</div>;
    const trace = Array.isArray(r.trace) ? (r.trace as Record<string, unknown>[]) : [];
    const flat = trace.map((row) => {
      const out: Record<string, unknown> = { step: row.step };
      for (const [k, v] of Object.entries((row.inputs as Record<string, unknown>) || {})) out[`in.${k}`] = v;
      for (const [k, v] of Object.entries((row.outputs as Record<string, unknown>) || {})) out[`out.${k}`] = v;
      return out;
    });
    const ports = r.ports;
    const portText = Array.isArray(ports) ? ports.join(", ") : ports && typeof ports === "object" ? Object.keys(ports as object).join(", ") : String(ports ?? "");
    return (
      <div className="space-y-3" data-testid="verilog-result">
        <div className="flex flex-wrap gap-2">
          <WbBadge tone="accent">模块 {String(r.module || "—")}</WbBadge>
          <WbBadge tone="ok">引擎 {String(r.engine || "python_rtl_sim")}</WbBadge>
          <WbBadge>向量 {String(r.vectors_run ?? 0)}</WbBadge>
          <WbBadge>耗时 {String(r.ms ?? "—")} ms</WbBadge>
        </div>
        {portText && <div className="font-mono text-xs text-[#8a9a91]">端口：{portText}</div>}
        <Section title={`RTL 仿真迹线（${flat.length} 步）`}>
          <SimpleTable rows={flat} />
        </Section>
      </div>
    );
  };

  return (
    <div className="space-y-4" data-testid="sim-digital-panel">
      {gateLocked && <WbGateNotice hint="数字门逻辑与 Verilog RTL 仿真已被锁定：配置 API Key 后才能运行。" />}

      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => { setMode("logic"); setResult(null); setError(""); }} className={`rounded-md border px-3 py-1.5 text-xs ${mode === "logic" ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]" : "border-[#2b3a31] text-[#9fb0a6]"}`}>数字门逻辑仿真</button>
        <button type="button" onClick={() => { setMode("verilog"); setResult(null); setError(""); }} className={`rounded-md border px-3 py-1.5 text-xs ${mode === "verilog" ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]" : "border-[#2b3a31] text-[#9fb0a6]"}`}>Verilog RTL 仿真</button>
        <div className="ml-auto flex flex-wrap items-center gap-1">
          {gates.map((g) => <WbBadge key={g} tone="default">{g}</WbBadge>)}
        </div>
      </div>

      {mode === "logic" ? (
        <Section title="数字门级逻辑仿真" extra={<WbBadge tone="accent">支持组合真值表 / DFF 时序 / 总线</WbBadge>}>
          <div className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-3">
              <select
                aria-label="数字逻辑预设"
                className={INPUT}
                value={logicId}
                onChange={(e) => {
                  const p = logicPresets.find((x) => x.id === e.target.value);
                  if (!p) return;
                  setLogicId(p.id);
                  setNetlist(p.netlist);
                  setResult(null);
                }}
              >
                {logicPresets.map((p) => <option key={p.id} value={p.id}>{p.title || p.id}</option>)}
              </select>
              <label className="flex items-center gap-2 text-xs text-[#8a9a91]">
                时钟名
                <input aria-label="数字逻辑时钟" className={INPUT} value={clock} onChange={(e) => setClock(e.target.value)} />
              </label>
              <div className="flex items-center justify-end">
                <WbButton variant="primary" onClick={() => void runLogic()} disabled={loading || gateLocked}>
                  {gateLocked ? "🔒 需先配置 API Key" : loading ? "仿真中…" : "▶ 运行逻辑仿真"}
                </WbButton>
              </div>
            </div>
            <textarea aria-label="数字逻辑门网表" className={`${INPUT} h-40 w-full py-2`} value={netlist} onChange={(e) => setNetlist(e.target.value)} />
            <label className="block text-xs text-[#8a9a91]">
              自定义输入激励向量 JSON（可选；留空时组合电路自动生成完整真值表，时序电路使用预设/默认时钟步）
              <textarea aria-label="逻辑激励向量 JSON" className={`${INPUT} mt-1 h-20 w-full py-1.5`} placeholder='[{"a":0,"b":1},{"a":1,"b":1}]' value={logicVectorsText} onChange={(e) => setLogicVectorsText(e.target.value)} />
            </label>
          </div>
        </Section>
      ) : (
        <Section title="Verilog-2001 RTL 行为级仿真" extra={<WbBadge tone="lime">always / assign / NBA / case / for / 位选与拼接</WbBadge>}>
          <div className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-3">
              <select
                aria-label="Verilog 模板预设"
                className={INPUT}
                value={verilogId}
                onChange={(e) => {
                  const p = verilogPresets.find((x) => x.id === e.target.value);
                  if (!p) return;
                  setVerilogId(p.id);
                  setCode(p.code);
                  setResult(null);
                }}
              >
                {verilogPresets.map((p) => <option key={p.id} value={p.id}>{p.label || p.id}</option>)}
              </select>
              <label className="flex items-center gap-2 text-xs text-[#8a9a91]">
                时钟周期数
                <input aria-label="Verilog 仿真周期数" type="number" min={4} max={500} className={INPUT} value={cycles} onChange={(e) => setCycles(Math.max(4, Math.min(500, Number(e.target.value) || 24)))} />
              </label>
              <div className="flex items-center justify-end">
                <WbButton variant="primary" onClick={() => void runVerilog()} disabled={loading || gateLocked}>
                  {gateLocked ? "🔒 需先配置 API Key" : loading ? "仿真中…" : "▶ 运行 Verilog 仿真"}
                </WbButton>
              </div>
            </div>
            <textarea aria-label="Verilog 源码" spellCheck={false} className={`${INPUT} h-64 w-full py-2`} value={code} onChange={(e) => setCode(e.target.value)} />
            <label className="block text-xs text-[#8a9a91]">
              自定义输入向量 JSON（可选；每个元素对应一个时钟周期，clk=0 后 clk=1 采样输出）
              <textarea aria-label="Verilog 激励向量 JSON" className={`${INPUT} mt-1 h-16 w-full py-1.5`} placeholder='[{"din":1},{"din":0}]' value={vVectorsText} onChange={(e) => setVVectorsText(e.target.value)} />
            </label>
          </div>
        </Section>
      )}

      {error && <div className="rounded-lg border border-[#5c2f2c] bg-[#1c1211] p-3 font-mono text-xs text-[#ff8b82]">{error}</div>}
      {loading && <WbSpinner label="正在执行数字引擎…" />}
      {result && !loading && (
        <Section title="数字仿真结果">
          {result.summary && <p className="mb-3 text-xs leading-relaxed text-[#b8c7bd]">{result.summary}</p>}
          {mode === "logic" ? renderLogicResult(result) : renderVerilogResult(result)}
        </Section>
      )}
    </div>
  );
}

export default SimDigitalPanel;
