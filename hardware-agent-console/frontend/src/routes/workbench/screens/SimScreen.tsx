import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { WaveformChart, TRACE_COLORS, type ChartTrace } from "../WaveformChart";
import { SIM_HELP, SIM_PRESETS, type SimPreset } from "../simPresets";
import { wbApi } from "../wbApi";
import type { ScreenProps, SimAnalysis, SimResult, SimMonteCarloResult, SimFourierResult, SimSvgResult } from "../wbTypes";
import { CARD, ScreenShell, Section, WbBadge, WbButton, WbError, WbGateNotice, WbSpinner, errText } from "../ui";
import { SimExtraPanel } from "./SimExtraPanel";
import { SimDigitalPanel } from "./SimDigitalPanel";
import { SimSystemPanel } from "./SimSystemPanel";

const ANALYSES: { id: SimAnalysis; label: string }[] = [
  { id: "auto", label: "自动" },
  { id: "op", label: "工作点" },
  { id: "tran", label: "瞬态" },
  { id: "dc", label: "直流扫描" },
  { id: "ac", label: "交流" },
];

function fmtEng(v: number | undefined | null, unit = ""): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  if (a === 0) return `0${unit}`;
  if (a >= 1e9) return `${+(v / 1e9).toPrecision(4)}G${unit}`;
  if (a >= 1e6) return `${+(v / 1e6).toPrecision(4)}M${unit}`;
  if (a >= 1e3) return `${+(v / 1e3).toPrecision(4)}k${unit}`;
  if (a >= 1) return `${+v.toPrecision(4)}${unit}`;
  if (a >= 1e-3) return `${+(v * 1e3).toPrecision(4)}m${unit}`;
  if (a >= 1e-6) return `${+(v * 1e6).toPrecision(4)}u${unit}`;
  if (a >= 1e-9) return `${+(v * 1e9).toPrecision(4)}n${unit}`;
  return `${+(v * 1e12).toPrecision(4)}p${unit}`;
}

function fmtVal(v: unknown): string {
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : String(+v.toPrecision(6));
  if (typeof v === "boolean") return v ? "是" : "否";
  return v == null ? "—" : String(v);
}

const PRESET_GROUPS: SimPreset["group"][] = ["基础", "滤波与谐振", "电源与二极管", "放大电路", "晶体管"];

export function SimScreen({ params, navigate: _navigate, notify, gateLocked }: ScreenProps) {
  const initial = useMemo(() => {
    const q = (params.q || "").trim();
    if (q) {
      const byId = SIM_PRESETS.find((p) => p.id === q);
      if (byId) return { presetId: byId.id, netlist: byId.netlist, analysis: "auto" as SimAnalysis, autoRun: true };
      return { presetId: "", netlist: q.replace(/;\s*/g, "\n"), analysis: "auto" as SimAnalysis, autoRun: true };
    }
    const byParam = SIM_PRESETS.find((p) => p.id === params.preset);
    const p = byParam || SIM_PRESETS[0];
    return {
      presetId: p.id,
      netlist: params.netlist ? params.netlist.replace(/;\s*/g, "\n") : p.netlist,
      analysis: (params.analysis as SimAnalysis) || "auto",
      autoRun: true,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [presetId, setPresetId] = useState(initial.presetId);
  const [netlist, setNetlist] = useState(initial.netlist);
  const [analysis, setAnalysis] = useState<SimAnalysis>(initial.analysis);
  const [result, setResult] = useState<SimResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [showHelp, setShowHelp] = useState(false);
  const [ranAt, setRanAt] = useState("");
  const [mc, setMc] = useState<SimMonteCarloResult | null>(null);
  const [fourier, setFourier] = useState<SimFourierResult | null>(null);
  const [svg, setSvg] = useState<SimSvgResult | null>(null);
  const [extraBusy, setExtraBusy] = useState("");
  const [mcRuns, setMcRuns] = useState(100);
  const [mcTol, setMcTol] = useState(5);
  const [simMode, setSimMode] = useState<"spice" | "advanced" | "digital" | "system">("spice");
  const runSeq = useRef(0);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const pickDefaultTraces = useCallback((res: SimResult) => {
    const nodesOf = (names: string[]) => names.filter((n) => !n.startsWith("I("));
    if (res.tran) {
      const nodes = nodesOf(res.tran.signal_names);
      const interesting = nodes.filter((n) => n !== "in" && n !== "vcc");
      setSelected((interesting.length ? interesting : nodes).slice(0, 4));
    } else if (res.dc) {
      const nodes = nodesOf(res.dc.signal_names);
      setSelected(nodes.slice(0, 4));
    } else if (res.ac) {
      setSelected(res.ac.signal_names.slice(0, 4));
    } else {
      setSelected([]);
    }
  }, []);

  const run = useCallback(
    async (override?: { netlist?: string; analysis?: SimAnalysis }) => {
      const text = override?.netlist ?? netlist;
      const kind = override?.analysis ?? analysis;
      if (gateLocked) {
        notify("未配置 API Key：电路仿真已被锁定（403 api_key_required）", "err");
        return;
      }
      if (!text.trim()) {
        notify("请先输入网表，或选择一个预设电路", "err");
        return;
      }
      const seq = ++runSeq.current;
      setLoading(true);
      setError("");
      try {
        const res = await wbApi.simRun(text, kind, { max_record: 1000 });
        if (!aliveRef.current || seq !== runSeq.current) return;
        setResult(res);
        if (res.ok) {
          pickDefaultTraces(res);
          setRanAt(new Date().toLocaleTimeString("zh-CN", { hour12: false }));
          notify(`${res.summary || "仿真完成"} · ${res.elapsed_ms ?? 0} ms`, "ok");
        } else {
          setSelected([]);
        }
      } catch (e) {
        if (!aliveRef.current || seq !== runSeq.current) return;
        setError(errText(e));
        setResult(null);
      } finally {
        if (aliveRef.current && seq === runSeq.current) setLoading(false);
      }
    },
    [analysis, netlist, notify, pickDefaultTraces, gateLocked],
  );

  useEffect(() => {
    if (initial.autoRun) void run({ netlist: initial.netlist, analysis: initial.analysis });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const runExtra = async (which: "mc" | "fourier" | "svg") => {
    if (gateLocked) {
      notify("未配置 API Key：仿真分析已被锁定（403 api_key_required）", "err");
      return;
    }
    if (!netlist.trim()) {
      notify("请先输入网表", "err");
      return;
    }
    setExtraBusy(which);
    setError("");
    try {
      if (which === "mc") {
        const r = await wbApi.simMonteCarlo(netlist, { runs: mcRuns, tolerance: mcTol / 100 });
        setMc(r);
        notify(r.ok ? r.summary || "蒙特卡洛完成" : "蒙特卡洛分析失败", r.ok ? "ok" : "err");
      } else if (which === "fourier") {
        const r = await wbApi.simFourier(netlist, { harmonics: 10 });
        setFourier(r);
        notify(r.ok ? r.summary || "傅里叶分析完成" : "傅里叶分析失败", r.ok ? "ok" : "err");
      } else {
        const r = await wbApi.simSvg(netlist, 960);
        setSvg(r);
        notify(r.ok ? "SVG 原理图已生成" : "SVG 生成失败", r.ok ? "ok" : "err");
      }
    } catch (e) {
      setError(errText(e));
    } finally {
      setExtraBusy("");
    }
  };

  const downloadSvg = () => {
    if (!svg?.svg) return;
    const url = URL.createObjectURL(new Blob([svg.svg], { type: "image/svg+xml" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "circuit.svg";
    a.click();
    URL.revokeObjectURL(url);
  };

  const choosePreset = (id: string) => {
    const p = SIM_PRESETS.find((x) => x.id === id);
    if (!p) return;
    setPresetId(id);
    setNetlist(p.netlist);
    setAnalysis(p.analysis);
    void run({ netlist: p.netlist, analysis: p.analysis });
  };

  const toggleSignal = (name: string) => {
    setSelected((prev) => (prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name]));
  };

  const kind = result?.analysis || "";
  const activePreset = SIM_PRESETS.find((p) => p.id === presetId);

  const tranTraces: ChartTrace[] = useMemo(() => {
    if (!result?.tran) return [];
    return selected
      .filter((n) => result.tran!.signals[n])
      .map((n, i) => ({ name: n, values: result.tran!.signals[n], color: TRACE_COLORS[i % TRACE_COLORS.length] }));
  }, [result, selected]);

  const dcTraces: ChartTrace[] = useMemo(() => {
    if (!result?.dc) return [];
    return selected
      .filter((n) => result.dc!.signals[n])
      .map((n, i) => ({ name: n, values: result.dc!.signals[n], color: TRACE_COLORS[i % TRACE_COLORS.length] }));
  }, [result, selected]);

  const acMagTraces: ChartTrace[] = useMemo(() => {
    if (!result?.ac) return [];
    return selected
      .filter((n) => result.ac!.signals[n])
      .map((n, i) => ({ name: n, values: result.ac!.signals[n].mag_db, color: TRACE_COLORS[i % TRACE_COLORS.length] }));
  }, [result, selected]);

  const acPhaseTraces: ChartTrace[] = useMemo(() => {
    if (!result?.ac) return [];
    return selected
      .filter((n) => result.ac!.signals[n])
      .map((n, i) => ({ name: n, values: result.ac!.signals[n].phase_deg, color: TRACE_COLORS[i % TRACE_COLORS.length] }));
  }, [result, selected]);

  const deviceCols = useMemo(() => {
    const devs = result?.op?.devices || [];
    const cols: string[] = [];
    for (const d of devs) {
      for (const k of Object.keys(d)) {
        if (k !== "name" && k !== "type" && !cols.includes(k)) cols.push(k);
      }
    }
    return cols.slice(0, 8);
  }, [result]);

  return (
    <ScreenShell
      eyebrow="WORKBENCH · SIMULATION"
      title="电路仿真引擎"
      subtitle="SPICE MNA + 高级噪声/稳定性/眼图/极限角 + 数字逻辑 / Verilog RTL + 电源热电池电机多物理场"
      actions={
        simMode === "spice" ? (
          <>
            <WbBadge tone="accent">NumPy MNA</WbBadge>
            <WbButton onClick={() => void runExtra("mc")} disabled={!!extraBusy || gateLocked}>{extraBusy === "mc" ? "采样中…" : "蒙特卡洛"}</WbButton>
            <WbButton onClick={() => void runExtra("fourier")} disabled={!!extraBusy || gateLocked}>{extraBusy === "fourier" ? "分析中…" : "傅里叶 / THD"}</WbButton>
            <WbButton onClick={() => void runExtra("svg")} disabled={!!extraBusy || gateLocked}>{extraBusy === "svg" ? "绘制中…" : "SVG 原理图"}</WbButton>
            <WbButton onClick={() => setShowHelp((v) => !v)}>{showHelp ? "收起语法" : "语法帮助"}</WbButton>
            <WbButton variant="primary" onClick={() => void run()} disabled={loading || gateLocked}>
              {gateLocked ? "🔒 需先配置 API Key" : loading ? "求解中…" : "▶ 运行仿真"}
            </WbButton>
          </>
        ) : undefined
      }
    >
      {gateLocked && (
        <div className="mb-4">
          <WbGateNotice hint="电路仿真（工作点 / 瞬态 / 直流扫描 / 交流 / 蒙特卡洛 / 傅里叶 / SVG）已被锁定：配置 API Key 后才能运行。" />
        </div>
      )}
      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="仿真引擎模式">
        {(
          [
            { id: "spice", label: "SPICE 基础与 MC" },
            { id: "advanced", label: "高级分析与新器件" },
            { id: "digital", label: "数字逻辑 / Verilog" },
            { id: "system", label: "电源·热·电池·控制·电机" },
          ] as const
        ).map((m) => (
          <button
            key={m.id}
            type="button"
            role="tab"
            aria-selected={simMode === m.id}
            onClick={() => setSimMode(m.id)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              simMode === m.id
                ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                : "border-[#2b3a31] bg-[#121a16] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>
      {simMode === "advanced" && <SimExtraPanel notify={notify} gateLocked={gateLocked} initialNetlist={netlist} />}
      {simMode === "digital" && <SimDigitalPanel notify={notify} gateLocked={gateLocked} />}
      {simMode === "system" && <SimSystemPanel notify={notify} gateLocked={gateLocked} />}
      {simMode === "spice" && (
      <div className="grid gap-4 xl:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
        {/* ------------------------------ left column ------------------------------ */}
        <div className="flex min-w-0 flex-col gap-4">
          <Section
            title="预设电路"
            extra={activePreset ? <WbBadge tone="lime">{activePreset.group}</WbBadge> : <WbBadge>自定义</WbBadge>}
          >
            <select
              aria-label="预设电路"
              className="h-8 w-full rounded-md border border-[#2b3a31] bg-[#0f1613] px-2 font-mono text-xs text-[#e8efe9] outline-none focus:border-[#3f7a5f]"
              value={presetId}
              onChange={(e) => choosePreset(e.target.value)}
            >
              <option value="">— 自定义网表 —</option>
              {PRESET_GROUPS.map((g) => (
                <optgroup key={g} label={g}>
                  {SIM_PRESETS.filter((p) => p.group === g).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <p className="mt-2 text-[11px] leading-relaxed text-[#8a9a91]">
              {activePreset ? activePreset.hint : "直接编辑下方网表，支持 SPICE 子集语法（R/C/L/V/I/D/Q/M/X/E/G 与 .op/.tran/.dc/.ac）。"}
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {SIM_PRESETS.slice(0, 6).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => choosePreset(p.id)}
                  className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                    presetId === p.id
                      ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                      : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
                  }`}
                >
                  {p.name}
                </button>
              ))}
            </div>
          </Section>

          <Section
            title="网表编辑器"
            extra={<span className="font-mono text-[10px] text-[#5f6f67]">Ctrl+Enter 运行</span>}
          >
            <div className="mb-2 flex flex-wrap gap-1">
              {ANALYSES.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => setAnalysis(a.id)}
                  className={`rounded border px-2 py-1 font-mono text-[10px] transition-colors ${
                    analysis === a.id
                      ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                      : "border-[#2b3a31] bg-[#131c18] text-[#8a9a91] hover:text-[#e8efe9]"
                  }`}
                >
                  {a.label}
                </button>
              ))}
            </div>
            <textarea
              aria-label="网表"
              spellCheck={false}
              value={netlist}
              onChange={(e) => {
                setNetlist(e.target.value);
                setPresetId("");
              }}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                  e.preventDefault();
                  void run();
                }
              }}
              rows={15}
              className="scroll-slim w-full resize-y rounded-md border border-[#2b3a31] bg-[#0b100e] p-2.5 font-mono text-[11px] leading-relaxed text-[#dfe9e3] outline-none placeholder:text-[#5f6f67] focus:border-[#3f7a5f]"
              placeholder={"V1 in 0 5\nR1 in out 1k\nC1 out 0 100n\n.tran 10u 5m"}
            />
            <div className="mt-2 flex items-center justify-between gap-2">
              <span className="font-mono text-[10px] text-[#5f6f67]">
                {netlist.split("\n").filter((l) => l.trim() && !l.trim().startsWith("*")).length} 行 · {result?.parsed?.element_count ?? "—"} 个元件
              </span>
              <WbButton variant="primary" onClick={() => void run()} disabled={loading || gateLocked}>
                {gateLocked ? "🔒 需先配置 API Key" : loading ? "求解中…" : "运行"}
              </WbButton>
            </div>
          </Section>

          {showHelp && (
            <Section title="网表语法速查">
              <div className="flex flex-col gap-1">
                {SIM_HELP.map((h) => (
                  <div key={h.syntax} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-2 border-b border-[#1b2620] pb-1 last:border-0">
                    <code className="truncate font-mono text-[10px] text-[#c9f25c]" title={h.syntax}>
                      {h.syntax}
                    </code>
                    <span className="text-[10px] leading-relaxed text-[#8a9a91]">{h.desc}</span>
                  </div>
                ))}
              </div>
              <p className="mt-2 font-mono text-[10px] leading-relaxed text-[#5f6f67]">
                节点 0/gnd 为地；后缀区分大小写：M=1e6（兆），m=1e-3（毫）；支持 4k7 写法；* 或 // 开头为注释。
              </p>
            </Section>
          )}

          {result?.parsed && (
            <Section
              title="解析摘要"
              extra={
                <div className="flex flex-wrap gap-1">
                  {result.parsed.analyses.map((a) => (
                    <WbBadge key={a} tone="accent">
                      {a}
                    </WbBadge>
                  ))}
                </div>
              }
            >
              <div className="text-xs font-medium text-[#e8efe9]">{result.parsed.title}</div>
              <div className="mt-2 flex flex-wrap gap-1">
                {result.parsed.nodes.map((n) => (
                  <span key={n} className="rounded border border-[#2b3a31] bg-[#17211c] px-1.5 py-0.5 font-mono text-[10px] text-[#9fb0a6]">
                    {n}
                  </span>
                ))}
              </div>
              <div className="mt-2 max-h-36 overflow-y-auto scroll-slim">
                {result.parsed.elements.map((el) => (
                  <div key={el.name} className="flex items-baseline gap-2 font-mono text-[10px] leading-relaxed">
                    <span className="w-10 shrink-0 text-[#c9f25c]">{el.name}</span>
                    <span className="w-20 shrink-0 truncate text-[#8fd3ff]">{el.type}</span>
                    <span className="truncate text-[#8a9a91]">
                      {(el.nodes || []).join(" · ")}
                      {el.value != null ? ` · ${el.value}` : ""}
                      {el.wave ? ` · ${el.wave}` : el.dc != null ? ` · DC ${el.dc}` : ""}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          )}
        </div>

        {/* ------------------------------ right column ------------------------------ */}
        <div className="flex min-w-0 flex-col gap-4">
          {error && <WbError error={error} onRetry={() => void run()} />}
          {loading && !result && <WbSpinner label="求解电路方程…" />}

          {!loading && !result && !error && (
            <div className={CARD + " flex min-h-[240px] flex-col items-center justify-center gap-2 p-8 text-center"}>
              <div className="font-mono text-sm text-[#9fb0a6]">选择左侧预设电路，或直接编辑网表后运行</div>
              <div className="font-mono text-[11px] text-[#5f6f67]">
                支持 .op 工作点、.tran 瞬态、.dc 直流扫描、.ac 交流小信号
              </div>
            </div>
          )}

          {result && !result.ok && (
            <div className={CARD + " p-4"}>
              <div className="mb-2 font-mono text-[11px] uppercase tracking-[0.14em] text-[#ff8b82]">仿真失败</div>
              <ul className="flex flex-col gap-1.5">
                {result.errors.map((e, i) => (
                  <li key={i} className="rounded border border-[#5c2f2c] bg-[#1c1211] px-3 py-2 font-mono text-xs text-[#ff8b82]">
                    {e}
                  </li>
                ))}
              </ul>
              {!!result.warnings?.length && (
                <ul className="mt-2 flex flex-col gap-1">
                  {result.warnings.map((w, i) => (
                    <li key={i} className="font-mono text-[11px] text-[#f5c26b]">
                      ! {w}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {result?.ok && (
            <>
              <div className={CARD + " p-3.5"}>
                <div className="flex flex-wrap items-center gap-2">
                  <WbBadge tone="ok">{kind.toUpperCase()} 分析</WbBadge>
                  <WbBadge tone="accent">{result.elapsed_ms ?? 0} ms</WbBadge>
                  {ranAt && <WbBadge>{ranAt}</WbBadge>}
                  {result.parsed && <WbBadge>{result.parsed.element_count} 元件</WbBadge>}
                  {result.parsed && <WbBadge>{result.parsed.nodes.length} 节点</WbBadge>}
                </div>
                <div className="mt-2 text-sm font-medium leading-relaxed text-[#e8efe9]">{result.summary}</div>
                {!!result.warnings?.length && (
                  <div className="mt-2 flex flex-col gap-1">
                    {result.warnings.map((w, i) => (
                      <div key={i} className="font-mono text-[11px] text-[#f5c26b]">
                        ! {w}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* ------------------------------ OP ------------------------------ */}
              {kind === "op" && result.op && (
                <>
                  <Section title="节点电压">
                    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {Object.entries(result.op.nodes).map(([name, val]) => (
                        <div key={name} className="rounded-md border border-[#1f2b25] bg-[#0b100e] px-3 py-2">
                          <div className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">{name}</div>
                          <div className="mt-0.5 font-mono text-lg font-semibold text-[#7ce8b4]">
                            {fmtVal(val)} <span className="text-xs font-normal text-[#8a9a91]">V</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </Section>
                  <Section title="器件工作点">
                    <div className="overflow-x-auto scroll-slim">
                      <table className="w-full min-w-[560px] border-collapse text-left font-mono text-[11px]">
                        <thead>
                          <tr className="border-b border-[#243129] text-[10px] uppercase tracking-wider text-[#5f6f67]">
                            <th className="py-1.5 pr-3">器件</th>
                            <th className="py-1.5 pr-3">类型</th>
                            {deviceCols.map((c) => (
                              <th key={c} className="py-1.5 pr-3">
                                {c}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {result.op.devices.map((d) => (
                            <tr key={d.name} className="border-b border-[#16201b] last:border-0">
                              <td className="py-1.5 pr-3 text-[#c9f25c]">{d.name}</td>
                              <td className="py-1.5 pr-3 text-[#8fd3ff]">{d.type}</td>
                              {deviceCols.map((c) => (
                                <td key={c} className="py-1.5 pr-3 text-[#cfdad4]">
                                  {d[c] == null ? "—" : fmtVal(d[c])}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Section>
                </>
              )}

              {/* ------------------------------ TRAN ------------------------------ */}
              {kind === "tran" && result.tran && (
                <>
                  <Section
                    title="时域波形"
                    extra={
                      <span className="font-mono text-[10px] text-[#5f6f67]">
                        {result.tran.steps} 步 · 步长 {fmtEng(result.tran.step_size_s, "s")} · {result.tran.t.length} 采样点
                      </span>
                    }
                  >
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {result.tran.signal_names.map((n) => {
                        const on = selected.includes(n);
                        const idx = selected.indexOf(n);
                        return (
                          <button
                            key={n}
                            type="button"
                            onClick={() => toggleSignal(n)}
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                              on ? "border-transparent text-[#0c110f]" : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:text-[#e8efe9]"
                            }`}
                            style={on ? { background: TRACE_COLORS[(idx < 0 ? 0 : idx) % TRACE_COLORS.length] } : undefined}
                          >
                            {n}
                          </button>
                        );
                      })}
                    </div>
                    <WaveformChart
                      x={result.tran.t}
                      traces={tranTraces}
                      xLabel="时间"
                      yLabel="电压 (V)"
                      unit="s"
                      formatX={(v) => fmtEng(v, "")}
                    />
                    <div className="mt-1 text-right font-mono text-[10px] text-[#5f6f67]">时间 (s)</div>
                  </Section>
                  <Section title="测量结果">
                    <div className="overflow-x-auto scroll-slim">
                      <table className="w-full min-w-[640px] border-collapse text-left font-mono text-[11px]">
                        <thead>
                          <tr className="border-b border-[#243129] text-[10px] uppercase tracking-wider text-[#5f6f67]">
                            <th className="py-1.5 pr-3">信号</th>
                            <th className="py-1.5 pr-3">最小</th>
                            <th className="py-1.5 pr-3">最大</th>
                            <th className="py-1.5 pr-3">峰峰</th>
                            <th className="py-1.5 pr-3">有效值</th>
                            <th className="py-1.5 pr-3">频率</th>
                            <th className="py-1.5 pr-3">上升时间</th>
                          </tr>
                        </thead>
                        <tbody>
                          {result.tran.signal_names.map((n) => {
                            const m = result.tran!.metrics[n] || {};
                            const unit = n.startsWith("I(") ? "A" : "V";
                            return (
                              <tr key={n} className="border-b border-[#16201b] last:border-0">
                                <td className="py-1.5 pr-3 text-[#c9f25c]">{n}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.min)} {unit}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.max)} {unit}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.pp)} {unit}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.rms)} {unit}</td>
                                <td className="py-1.5 pr-3">{m.frequency_hz ? fmtEng(m.frequency_hz, "Hz") : "—"}</td>
                                <td className="py-1.5 pr-3">{m.rise_time_s ? fmtEng(m.rise_time_s, "s") : "—"}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </Section>
                </>
              )}

              {/* ------------------------------ DC ------------------------------ */}
              {kind === "dc" && result.dc && (
                <>
                  <Section
                    title={`直流扫描特性 · ${result.dc.source}`}
                    extra={<span className="font-mono text-[10px] text-[#5f6f67]">{result.dc.points} 点</span>}
                  >
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {result.dc.signal_names.map((n) => {
                        const on = selected.includes(n);
                        const idx = selected.indexOf(n);
                        return (
                          <button
                            key={n}
                            type="button"
                            onClick={() => toggleSignal(n)}
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                              on ? "border-transparent text-[#0c110f]" : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:text-[#e8efe9]"
                            }`}
                            style={on ? { background: TRACE_COLORS[(idx < 0 ? 0 : idx) % TRACE_COLORS.length] } : undefined}
                          >
                            {n}
                          </button>
                        );
                      })}
                    </div>
                    <WaveformChart
                      x={result.dc.sweep}
                      traces={dcTraces}
                      xLabel={`${result.dc.source} (V)`}
                      yLabel="节点电压 (V)"
                      unit="V"
                      formatX={(v) => fmtEng(v, "")}
                    />
                    <div className="mt-1 text-right font-mono text-[10px] text-[#5f6f67]">扫描源 {result.dc.source}</div>
                  </Section>
                  <Section title="扫描测量">
                    <div className="overflow-x-auto scroll-slim">
                      <table className="w-full min-w-[560px] border-collapse text-left font-mono text-[11px]">
                        <thead>
                          <tr className="border-b border-[#243129] text-[10px] uppercase tracking-wider text-[#5f6f67]">
                            <th className="py-1.5 pr-3">信号</th>
                            <th className="py-1.5 pr-3">起始</th>
                            <th className="py-1.5 pr-3">结束</th>
                            <th className="py-1.5 pr-3">最小</th>
                            <th className="py-1.5 pr-3">最大</th>
                            <th className="py-1.5 pr-3">中点对应值</th>
                          </tr>
                        </thead>
                        <tbody>
                          {result.dc.signal_names.map((n) => {
                            const m = result.dc!.metrics[n] || {};
                            return (
                              <tr key={n} className="border-b border-[#16201b] last:border-0">
                                <td className="py-1.5 pr-3 text-[#c9f25c]">{n}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.start)}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.end)}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.min)}</td>
                                <td className="py-1.5 pr-3">{fmtVal(m.max)}</td>
                                <td className="py-1.5 pr-3">{m.midpoint_at != null ? fmtVal(m.midpoint_at) : "—"}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </Section>
                </>
              )}

              {/* ------------------------------ AC ------------------------------ */}
              {kind === "ac" && result.ac && (
                <>
                  <Section
                    title="幅频特性"
                    extra={<span className="font-mono text-[10px] text-[#5f6f67]">{result.ac.points} 频点</span>}
                  >
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {result.ac.signal_names.map((n) => {
                        const on = selected.includes(n);
                        const idx = selected.indexOf(n);
                        return (
                          <button
                            key={n}
                            type="button"
                            onClick={() => toggleSignal(n)}
                            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                              on ? "border-transparent text-[#0c110f]" : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:text-[#e8efe9]"
                            }`}
                            style={on ? { background: TRACE_COLORS[(idx < 0 ? 0 : idx) % TRACE_COLORS.length] } : undefined}
                          >
                            {n}
                          </button>
                        );
                      })}
                    </div>
                    <WaveformChart
                      x={result.ac.freq}
                      traces={acMagTraces}
                      logX
                      xLabel="频率"
                      yLabel="增益 (dB)"
                      unit="Hz"
                      formatX={(v) => fmtEng(v, "")}
                    />
                    <div className="mt-1 text-right font-mono text-[10px] text-[#5f6f67]">频率 (Hz, 对数坐标)</div>
                  </Section>
                  <Section title="相频特性">
                    <WaveformChart
                      x={result.ac.freq}
                      traces={acPhaseTraces}
                      logX
                      height={210}
                      xLabel="频率"
                      yLabel="相位 (°)"
                      unit="Hz"
                      formatX={(v) => fmtEng(v, "")}
                    />
                  </Section>
                  <Section title="频率响应指标">
                    <div className="overflow-x-auto scroll-slim">
                      <table className="w-full min-w-[640px] border-collapse text-left font-mono text-[11px]">
                        <thead>
                          <tr className="border-b border-[#243129] text-[10px] uppercase tracking-wider text-[#5f6f67]">
                            <th className="py-1.5 pr-3">信号</th>
                            <th className="py-1.5 pr-3">峰值</th>
                            <th className="py-1.5 pr-3">峰值频率</th>
                            <th className="py-1.5 pr-3">下限截止</th>
                            <th className="py-1.5 pr-3">上限截止</th>
                            <th className="py-1.5 pr-3">带宽</th>
                            <th className="py-1.5 pr-3">截止相位</th>
                          </tr>
                        </thead>
                        <tbody>
                          {result.ac.signal_names.map((n) => {
                            const m = result.ac!.metrics[n] || {};
                            return (
                              <tr key={n} className="border-b border-[#16201b] last:border-0">
                                <td className="py-1.5 pr-3 text-[#c9f25c]">{n}</td>
                                <td className="py-1.5 pr-3">{m.peak_db != null ? `${m.peak_db.toFixed(2)} dB` : "—"}</td>
                                <td className="py-1.5 pr-3">{fmtEng(m.peak_freq_hz, "Hz")}</td>
                                <td className="py-1.5 pr-3">{m.cutoff_low_hz ? fmtEng(m.cutoff_low_hz, "Hz") : "—"}</td>
                                <td className="py-1.5 pr-3">{m.cutoff_high_hz ? fmtEng(m.cutoff_high_hz, "Hz") : "—"}</td>
                                <td className="py-1.5 pr-3">{m.bandwidth_hz ? fmtEng(m.bandwidth_hz, "Hz") : "—"}</td>
                                <td className="py-1.5 pr-3">
                                  {m.phase_at_cutoff_deg != null ? `${m.phase_at_cutoff_deg.toFixed(1)}°` : "—"}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </Section>
                </>
              )}
            </>
          )}

          {mc && (
            <Section title="蒙特卡洛容差分析" extra={<WbBadge tone="accent">{mc.successful}/{mc.runs} 次成功</WbBadge>}>
              {!mc.ok ? (
                <div className="font-mono text-xs text-[#ff8b82]">{(mc.errors || []).join("; ")}</div>
              ) : (
                <>
                  <div className="mb-3 flex flex-wrap items-end gap-3">
                    <label className="font-mono text-[11px] text-[#8a9a91]">
                      次数 <input aria-label="蒙特卡洛次数" className="ml-1 w-20 rounded border border-[#2b3a31] bg-[#0f1613] px-2 py-1 font-mono text-xs" type="number" min={2} max={500} value={mcRuns} onChange={(e) => setMcRuns(Number(e.target.value))} />
                    </label>
                    <label className="font-mono text-[11px] text-[#8a9a91]">
                      容差 ±<input aria-label="蒙特卡洛容差" className="ml-1 w-20 rounded border border-[#2b3a31] bg-[#0f1613] px-2 py-1 font-mono text-xs" type="number" min={0} max={50} step={1} value={mcTol} onChange={(e) => setMcTol(Number(e.target.value))} />%
                    </label>
                    <WbButton onClick={() => void runExtra("mc")} disabled={!!extraBusy}>重新采样</WbButton>
                  </div>
                  <div className="mb-3 font-mono text-xs text-[#e8efe9]">{mc.summary}</div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {([["均值", mc.stats.mean], ["标准差", mc.stats.std], ["P5", mc.stats.p5], ["P95", mc.stats.p95]] as const).map(([label, val]) => (
                      <div key={label} className="rounded-md border border-[#1f2b25] bg-[#0b100e] px-3 py-2">
                        <div className="font-mono text-[10px] text-[#5f6f67]">{label}</div>
                        <div className="font-mono text-base text-[#7ce8b4]">{Number(val).toFixed(4)}</div>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 flex h-20 items-end gap-1">
                    {mc.histogram.counts.map((c, i) => (
                      <div key={i} title={`${c} 个样本`} className="flex-1 rounded-t bg-[#3f9e72]" style={{ height: `${Math.max(2, (c / Math.max(...mc.histogram.counts, 1)) * 100)}%` }} />
                    ))}
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-[#5f6f67]">种子 {mc.seed} · {mc.distribution} · {mc.measure} · 离散系数 {mc.stats.cv_pct}%</div>
                </>
              )}
            </Section>
          )}

          {fourier && (
            <Section title="傅里叶 / 失真分析" extra={<WbBadge tone="accent">THD {fourier.thd_percent.toFixed(3)}%</WbBadge>}>
              {!fourier.ok ? (
                <div className="font-mono text-xs text-[#ff8b82]">{(fourier.errors || []).join("; ")}</div>
              ) : (
                <>
                  <div className="mb-3 font-mono text-xs text-[#e8efe9]">{fourier.summary}</div>
                  <div className="overflow-x-auto scroll-slim">
                    <table className="w-full min-w-[420px] border-collapse text-left font-mono text-[11px]">
                      <thead><tr className="border-b border-[#243129] text-[10px] uppercase tracking-wider text-[#5f6f67]"><th className="py-1.5 pr-3">谐波</th><th className="py-1.5 pr-3">频率</th><th className="py-1.5 pr-3">幅度</th><th className="py-1.5 pr-3">相对 dB</th></tr></thead>
                      <tbody>
                        {fourier.harmonics.map((h) => (
                          <tr key={h.n} className="border-b border-[#1a241f]"><td className="py-1.5 pr-3">{h.n}</td><td className="py-1.5 pr-3">{fmtEng(h.freq_hz, "Hz")}</td><td className="py-1.5 pr-3">{h.amplitude.toFixed(6)}</td><td className="py-1.5 pr-3">{h.db_rel.toFixed(2)}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </Section>
          )}

          {svg && (
            <Section title="SVG 原理图" extra={svg.ok ? <WbBadge tone="ok">{svg.elements} 元件 · {svg.nodes?.length} 节点</WbBadge> : undefined}>
              {!svg.ok ? (
                <div className="font-mono text-xs text-[#ff8b82]">{(svg.errors || []).join("; ")}</div>
              ) : (
                <>
                  <div className="mb-2 flex items-center gap-2">
                    <WbButton onClick={downloadSvg}>下载 SVG</WbButton>
                    <span className="font-mono text-[11px] text-[#8a9a91]">手写渲染 · 无绘图库</span>
                  </div>
                  <div className="max-h-[380px] overflow-auto rounded border border-[#243129] bg-white p-2" dangerouslySetInnerHTML={{ __html: svg.svg || "" }} />
                </>
              )}
            </Section>
          )}
        </div>
      </div>
      )}
    </ScreenShell>
  );
}
