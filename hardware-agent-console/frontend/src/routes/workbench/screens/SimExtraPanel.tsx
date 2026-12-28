import { useEffect, useMemo, useState } from "react";

import { WaveformChart, TRACE_COLORS } from "../WaveformChart";
import { wbApi, type SimExtraPreset } from "../wbApi";
import type { SimAnalysis, SimExtraResult, SimResult } from "../wbTypes";
import { INPUT, Section, WbBadge, WbButton, WbGateNotice, WbSpinner, errText } from "../ui";

export const EXTRA_ANALYSES: { id: string; label: string }[] = [
  { id: "noise", label: "噪声谱" },
  { id: "tf", label: "传递函数 / 阻抗" },
  { id: "temp", label: "温度扫描" },
  { id: "sens", label: "灵敏度分析" },
  { id: "power", label: "静态功耗" },
  { id: "stability", label: "相位裕度 / 稳定性" },
  { id: "eye", label: "高速眼图" },
  { id: "group_delay", label: "群时延" },
  { id: "impedance", label: "阻抗曲线" },
  { id: "corner", label: "极限角 / 最坏情况" },
];

export const FALLBACK_EXTRA_PRESETS: SimExtraPreset[] = [
  {
    id: "opamp_noise",
    title: "运放放大器噪声分析",
    analysis: "noise",
    category: "高级分析",
    desc: "增益 11 倍同相放大器的输出噪声谱密度与积分噪声",
    netlist: "运放噪声分析\nV1 in 0 DC 0 AC 1\nX1 out in fb OPAMP\nR1 out fb 10k\nR2 fb 0 1k\nRsrc in src_in 1k\nCdummy src_in 0 1p",
    options: { out: "out", src: "V1", fstart: 10, fstop: 1e6, points: 25 },
  },
  {
    id: "opamp_tf",
    title: "同相运放传递函数与输出阻抗",
    analysis: "tf",
    category: "高级分析",
    desc: "非理想运放闭环增益（约 10 倍）、输入电阻与闭环输出电阻",
    netlist: "同相放大传递函数\nV1 in 0 DC 0 AC 1\nX1 out in fb OPAMP\nR1 out fb 9k\nR2 fb 0 1k",
    options: { output: "out", input_src: "V1" },
  },
  {
    id: "tc_temp_sweep",
    title: "温敏电阻分压温度扫描",
    analysis: "temp",
    category: "高级分析",
    desc: "正温度系数电阻（TC=0.0045/°C）分压点随 -40~125°C 的变化",
    netlist: "温度扫描分压\nV1 vcc 0 3.3\nRt vcc out 10k TC=0.0045\nR2 out 0 10k",
    options: { tstart: -40, tstop: 125, points: 34, node: "out" },
  },
  {
    id: "divider_sens",
    title: "精密分压器灵敏度分析",
    analysis: "sens",
    category: "高级分析",
    desc: "比较各分压电阻与电源参数对输出电压的敏感度",
    netlist: "电阻分压灵敏度\nV1 in 0 10\nR1 in out 9.98k\nR2 out 0 10k\nR3 in mid 20k\nR4 mid 0 10k",
    options: { node: "out" },
  },
  {
    id: "power_load",
    title: "稳压电源静态功耗分析",
    analysis: "power",
    category: "高级分析",
    desc: "电源输出功率与各负载/限流电阻耗散的功率平衡校验",
    netlist: "多负载功耗分析\nV1 vcc 0 5\nR1 vcc led_a 330\nD1 led_a 0 LED\nR2 vcc p2 1k\nR3 p2 0 470\nC1 p2 0 10u",
    options: { load_ref: "R2" },
  },
  {
    id: "loop_3pole_pm",
    title: "三极点反馈环路相位裕度",
    analysis: "stability",
    category: "高级分析",
    desc: "三个 10kHz RC 极点 + 环路增益 2.828（PM≈45°）",
    netlist: "三极点环路增益\nV1 in 0 AC 1\nR1 in n1 1k\nC1 n1 0 15.9n\nE1 b1 0 n1 0 1\nR2 b1 n2 1k\nC2 n2 0 15.9n\nE2 b2 0 n2 0 1\nR3 b2 n3 1k\nC3 n3 0 15.9n\nE3 loop_out 0 n3 0 2.828\n.ac dec 40 100 10meg",
    options: { node: "loop_out", fstart: 100, fstop: 1e7, points: 40 },
  },
  {
    id: "serdes_eye",
    title: "高速串行链路眼图",
    analysis: "eye",
    category: "信号完整性",
    desc: "脉冲经有损 RC 互连后的眼图、眼高与眼宽",
    netlist: "有损互连眼图\nV1 tx 0 PULSE(0 3.3 0 10n 10n 100n 200n)\nRs tx line 22\nCw line 0 150p\nRt line 0 50\n.tran 5n 20u",
    options: { node: "line", bitrate: 5e6, tstop: 2e-5, tstep: 5e-9 },
  },
  {
    id: "rc_group_delay",
    title: "二阶 RC 网络群时延",
    analysis: "group_delay",
    category: "高级分析",
    desc: "两级 RC 滤波器相位斜率对应的群时延曲线",
    netlist: "二阶 RC 群时延\nV1 in 0 AC 1\nR1 in a 1k\nC1 a 0 10n\nR2 a out 1k\nC2 out 0 10n",
    options: { node: "out", fstart: 100, fstop: 100000, points: 60 },
  },
  {
    id: "tank_z",
    title: "LC 并联谐振阻抗曲线",
    analysis: "impedance",
    category: "高级分析",
    desc: "100µH 电感与 1nF 电容并联谐振",
    netlist: "LC 并联谐振阻抗\nL1 top 0 100u\nC1 top 0 1n\nR1 top 0 100k\nRport top 0 10meg",
    options: { node_p: "top", fstart: 50000, fstop: 5000000, points: 80 },
  },
  {
    id: "divider_corner",
    title: "分压电阻极限角（最坏情况）",
    analysis: "corner",
    category: "高级分析",
    desc: "容差下单参数与全参数极端组合对基准分压的影响",
    netlist: "分压极限角\nV1 ref 0 3.3\nR1 ref out 10k\nR2 out 0 20k",
    options: { watch: "out", tolerance: 0.05, corner_analysis: "op" },
  },
  {
    id: "xfmr_coupled",
    title: "变压器互感耦合（K 互感）",
    analysis: "ac",
    category: "新器件模型",
    desc: "10mH / 40mH 互感线圈 k=0.99，观察副边交流变比",
    netlist: "变压器互感耦合\nV1 p 0 AC 1 SIN(0 1 1k)\nL1 p 0 10m\nL2 s 0 40m\nK1 L1 L2 0.99\nRload s 0 1k\n.ac dec 30 100 100k",
    options: {},
  },
  {
    id: "buck_switch",
    title: "压控开关 Buck 开关电源（S 开关 + 肖特基）",
    analysis: "tran",
    category: "电力电子",
    desc: "S 压控开关 PWM 斩波 LC 滤波",
    netlist: "PWM Buck 开关电源\nV1 vin 0 12\nVpulse nc 0 PULSE(0 5 0 1u 1u 24u 50u)\nS1 vin sw nc 0 SW(2.5 0.1 0.3 1e6)\nD1 0 sw SCHOTTKY\nL1 sw out 100u\nRload out 0 5\nResr out esr 0.05\nC1 esr 0 100u\n.tran 2u 4m",
    options: { tstop: 0.004, tstep: 0.000002, max_points: 1500 },
  },
  {
    id: "b_square_amp",
    title: "行为源非线性放大/限幅（B 源）",
    analysis: "tran",
    category: "新器件模型",
    desc: "B 行为电压源按输入压缩并用 min/max 限幅 ±6V",
    netlist: "行为源非线性电路\nV1 in 0 SIN(0 2 2k)\nB1 out 0 V=max(-6, min(6, 2*V(in)))\nRload out 0 1k\n.tran 5u 2.5m",
    options: { tstop: 0.0025, tstep: 0.000005 },
  },
];

export function fmtEng(v: unknown, unit = ""): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return v == null ? "—" : String(v);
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

export function MetricGrid({ items }: { items: { label: string; value: unknown; hint?: string }[] }) {
  if (!items.length) return null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4" data-testid="sim-metric-grid">
      {items.map((it) => (
        <div key={it.label} className="rounded-md border border-[#243129] bg-[#0f1613] px-3 py-2">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#8a9a91]">{it.label}</div>
          <div className="mt-1 font-mono text-sm font-semibold text-[#e8efe9]">
            {typeof it.value === "number" ? fmtEng(it.value) : String(it.value ?? "—")}
          </div>
          {it.hint && <div className="mt-0.5 font-mono text-[10px] text-[#5f6f67]">{it.hint}</div>}
        </div>
      ))}
    </div>
  );
}

export function SimpleTable({ rows, columns }: { rows: Record<string, unknown>[]; columns?: string[] }) {
  if (!rows.length) return null;
  const cols = columns || Array.from(new Set(rows.flatMap((r) => Object.keys(r)))).slice(0, 8);
  return (
    <div className="max-h-80 overflow-auto rounded-md border border-[#243129]">
      <table className="w-full min-w-[440px] border-collapse text-left font-mono text-[11px]">
        <thead className="sticky top-0 bg-[#17211c] text-[10px] uppercase tracking-wider text-[#8a9a91]">
          <tr className="border-b border-[#243129]">
            {cols.map((c) => <th key={c} className="px-2.5 py-1.5">{c}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 200).map((row, i) => (
            <tr key={i} className="border-b border-[#1a241f] text-[#d5e2da]">
              {cols.map((c) => {
                const v = row[c];
                const text = typeof v === "number" ? fmtEng(v) : typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "—");
                return <td key={c} className="px-2.5 py-1">{text}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EyeDiagram({ traces, threshold }: { traces: number[][]; threshold?: number }) {
  if (!traces.length) return null;
  const n = traces[0].length || 1;
  const all = traces.flat();
  const minV = Math.min(...all, threshold ?? 0);
  const maxV = Math.max(...all, threshold ?? 1);
  const span = maxV - minV || 1;
  const W = 720, H = 240, padL = 40, padB = 22;
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-60 w-full rounded-md border border-[#243129] bg-[#0b110e]" data-testid="eye-svg">
        {[0, 0.5, 1].map((u) => (
          <line key={u} x1={padL + u * (W - padL - 12)} y1={10} x2={padL + u * (W - padL - 12)} y2={H - padB} stroke="#2b3a31" strokeDasharray="4 4" />
        ))}
        {threshold !== undefined && (
          <line x1={padL} y1={10 + (1 - (threshold - minV) / span) * (H - padB - 16)} x2={W - 12} y2={10 + (1 - (threshold - minV) / span) * (H - padB - 16)} stroke="#f5c26b" strokeDasharray="3 3" />
        )}
        {traces.slice(0, 200).map((tr, i) => {
          const pts = tr.map((v, j) => `${(padL + (j / Math.max(1, n - 1)) * (W - padL - 12)).toFixed(1)},${(10 + (1 - (v - minV) / span) * (H - padB - 16)).toFixed(1)}`).join(" ");
          return <polyline key={i} points={pts} fill="none" stroke={TRACE_COLORS[i % TRACE_COLORS.length]} strokeOpacity={0.22} strokeWidth={1.1} />;
        })}
        <text x={padL} y={H - 6} fontSize={10} fill="#8a9a91" fontFamily="monospace">0 UI</text>
        <text x={padL + (W - padL - 12) / 2 - 10} y={H - 6} fontSize={10} fill="#8a9a91" fontFamily="monospace">1 UI</text>
        <text x={W - 46} y={H - 6} fontSize={10} fill="#8a9a91" fontFamily="monospace">2 UI</text>
      </svg>
    </div>
  );
}

const QUICK_FIELDS: Record<string, string[]> = {
  noise: ["out", "src", "fstart", "fstop", "points"],
  tf: ["output", "input_src"],
  temp: ["tstart", "tstop", "points", "node"],
  sens: ["node", "rel_step"],
  power: ["load_ref"],
  stability: ["node", "fstart", "fstop", "points"],
  eye: ["node", "bitrate", "threshold_v"],
  group_delay: ["node", "fstart", "fstop", "points"],
  impedance: ["node_p", "node_n", "fstart", "fstop", "points"],
  corner: ["watch", "tolerance", "full_factorial"],
};

type NotifyFn = (text: string, kind?: "info" | "ok" | "err") => void;

export function SimExtraPanel({ notify, gateLocked, initialNetlist }: { notify: NotifyFn; gateLocked?: boolean; initialNetlist?: string }) {
  const [presets, setPresets] = useState<SimExtraPreset[]>(FALLBACK_EXTRA_PRESETS);
  const [analysis, setAnalysis] = useState("noise");
  const [presetId, setPresetId] = useState("opamp_noise");
  const [netlist, setNetlist] = useState(FALLBACK_EXTRA_PRESETS[0].netlist || initialNetlist || "");
  const [optionsText, setOptionsText] = useState(JSON.stringify(FALLBACK_EXTRA_PRESETS[0].options, null, 2));
  const [result, setResult] = useState<SimExtraResult | null>(null);
  const [spiceResult, setSpiceResult] = useState<SimResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [acNode, setAcNode] = useState("");

  useEffect(() => {
    let alive = true;
    wbApi.simExtraPresets()
      .then((r) => {
        if (alive && r.presets?.length) {
          setPresets(r.presets);
          // Keep current preset selection if still valid, otherwise keep state.
        }
      })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const applyPreset = (p: SimExtraPreset) => {
    setPresetId(p.id);
    setAnalysis(p.analysis);
    setNetlist(p.netlist);
    setOptionsText(JSON.stringify(p.options || {}, null, 2));
    setError("");
  };

  const pickAnalysis = (id: string) => {
    setAnalysis(id);
    const p = presets.find((x) => x.analysis === id) || FALLBACK_EXTRA_PRESETS.find((x) => x.analysis === id);
    if (p) applyPreset(p);
  };

  const parsedOptions = useMemo(() => {
    try {
      return JSON.parse(optionsText || "{}") as Record<string, unknown>;
    } catch {
      return null;
    }
  }, [optionsText]);

  const setQuickOpt = (key: string, val: unknown) => {
    const base = parsedOptions || {};
    const next = { ...base, [key]: val };
    setOptionsText(JSON.stringify(next, null, 2));
  };

  const runAnalysis = async () => {
    if (gateLocked) {
      notify("未配置 API Key：扩展仿真分析已被锁定（403 api_key_required）", "err");
      return;
    }
    if (!netlist.trim()) {
      notify("请先输入网表或选择扩展预设", "err");
      return;
    }
    const opts = parsedOptions;
    if (!opts) {
      setError("options JSON 格式错误，请检查括号与引号");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const isStandardSpice = analysis === "ac" || analysis === "tran" || analysis === "op" || analysis === "dc";
      if (isStandardSpice) {
        const r = await wbApi.simRun(netlist, analysis as SimAnalysis, { ...opts, max_record: 1200 });
        setSpiceResult(r);
        setResult(null);
        if (r.ok) {
          const names = r.ac?.signal_names || r.tran?.signal_names || [];
          setAcNode(names.find((n) => n === (opts.node as string)) || names.find((n) => n !== "in" && n !== "vcc") || names[0] || "");
          notify(`仿真完成（${analysis}）`, "ok");
        } else {
          notify("仿真未收敛或网表有误", "err");
        }
      } else {
        const r = await wbApi.simExtra(analysis, netlist, opts);
        setResult(r);
        setSpiceResult(null);
        if (r.ok) notify(r.summary || `${analysis} 分析完成`, "ok");
        else notify((r.errors || []).join("; ") || "分析失败", "err");
      }
    } catch (e) {
      setError(errText(e));
      notify(errText(e), "err");
    } finally {
      setLoading(false);
    }
  };

  const renderExtraResult = (r: SimExtraResult) => {
    if (!r.ok) return <div className="rounded-md border border-[#5c2f2c] bg-[#1c1211] p-3 font-mono text-xs text-[#ff8b82]">{(r.errors || ["分析失败"]).join("\n")}</div>;
    const a = (r.analysis as string) || analysis;
    switch (a) {
      case "noise":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "积分噪声 RMS", value: fmtEng(r.integrated_noise_rms_v as number, " V") },
              { label: "中值噪声密度", value: fmtEng(r.median_density_nv_sqrt_hz as number, " nV/√Hz") },
              { label: "输入参考噪声", value: fmtEng(r.input_referred_nv_sqrt_hz as number, " nV/√Hz") },
              { label: "fstart 处增益", value: r.gain_db_at_fstart != null ? `${Number(r.gain_db_at_fstart).toFixed(2)} dB` : "—" },
            ]} />
            {Array.isArray(r.freq) && Array.isArray(r.density_nv_sqrt_hz) && (
              <WaveformChart x={r.freq as number[]} logX traces={[{ name: "输出噪声 nV/√Hz", values: r.density_nv_sqrt_hz as number[], color: TRACE_COLORS[0] }]} xLabel="频率 Hz" yLabel="nV/√Hz" />
            )}
            {Array.isArray(r.source_breakdown) && (
              <Section title="噪声源贡献分解">
                <SimpleTable rows={r.source_breakdown as Record<string, unknown>[]} columns={["name", "rms_v", "share_pct"]} />
              </Section>
            )}
          </div>
        );
      case "tf":
        return (
          <MetricGrid items={[
            { label: "传递函数增益", value: r.gain },
            { label: "增益 (dB)", value: r.gain_db },
            { label: "输入电阻 Rin", value: fmtEng(r.input_resistance_ohm as number, " Ω") },
            { label: "输出电阻 Rout", value: fmtEng(r.output_resistance_ohm as number, " Ω") },
          ]} />
        );
      case "temp": {
        const sig = (r.signals || {}) as Record<string, number[]>;
        return (
          <div className="space-y-3">
            <MetricGrid items={Object.entries((r.metrics || {}) as Record<string, unknown>).slice(0, 8).map(([k, v]) => ({ label: k, value: v as number }))} />
            <WaveformChart x={(r.temp_c || []) as number[]} traces={Object.entries(sig).slice(0, 6).map(([k, vals], i) => ({ name: k, values: vals, color: TRACE_COLORS[i % TRACE_COLORS.length] }))} xLabel="温度 °C" yLabel="电压 V" />
          </div>
        );
      }
      case "sens":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "分析节点", value: r.node },
              { label: "基准电压", value: fmtEng(r.base_voltage_v as number, " V") },
              { label: "最敏感参数", value: (r.most_sensitive as Record<string, unknown>)?.name ?? r.most_sensitive ?? "—" },
            ]} />
            <SimpleTable rows={(r.rows || []) as Record<string, unknown>[]} columns={["name", "kind", "nominal", "unit", "dV_dp", "normalized_sensitivity", "delta_v_for_1pct_v"]} />
          </div>
        );
      case "power":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "电源输出功率", value: fmtEng(r.source_output_w as number, " W") },
              { label: "总耗散功率", value: fmtEng(r.total_dissipation_w as number, " W") },
              { label: "能量平衡误差", value: fmtEng(r.balance_error_w as number, " W") },
              { label: "负载功率", value: fmtEng(r.load_power_w as number, " W") },
              { label: "负载效率", value: r.efficiency_pct != null ? `${Number(r.efficiency_pct).toFixed(2)} %` : "—" },
            ]} />
            <SimpleTable rows={(r.devices || []) as Record<string, unknown>[]} columns={["name", "type", "power_w", "voltage", "current"]} />
          </div>
        );
      case "stability":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "增益交越频率 fc", value: fmtEng(r.gain_crossover_hz as number, " Hz") },
              { label: "相位裕度 PM", value: r.phase_margin_deg != null ? `${Number(r.phase_margin_deg).toFixed(2)}°` : "—" },
              { label: "相位交越频率", value: fmtEng(r.phase_crossover_hz as number, " Hz") },
              { label: "增益裕度 GM", value: r.gain_margin_db != null ? `${Number(r.gain_margin_db).toFixed(2)} dB` : "—" },
            ]} />
            {Array.isArray(r.freq) && Array.isArray(r.mag_db) && (
              <WaveformChart x={r.freq as number[]} logX traces={[{ name: "环路增益 dB", values: r.mag_db as number[], color: TRACE_COLORS[0] }]} xLabel="频率 Hz" yLabel="dB" />
            )}
          </div>
        );
      case "eye":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "眼高", value: fmtEng(r.eye_height_v as number, " V") },
              { label: "眼宽", value: r.eye_width_ui != null ? `${Number(r.eye_width_ui).toFixed(3)} UI` : "—" },
              { label: "码率", value: fmtEng(r.bitrate_baud as number, " Baud") },
              { label: "判决门限", value: fmtEng(r.threshold_v as number, " V") },
            ]} />
            <EyeDiagram traces={(r.traces || []) as number[][]} threshold={r.threshold_v as number | undefined} />
          </div>
        );
      case "group_delay":
        return (
          <div className="space-y-3">
            <MetricGrid items={[{ label: "节点", value: r.node }]} />
            <WaveformChart x={(r.freq || []) as number[]} logX traces={[{ name: "群时延 ms", values: (r.group_delay_ms || []) as number[], color: TRACE_COLORS[0] }]} xLabel="频率 Hz" yLabel="ms" unit="ms" />
          </div>
        );
      case "impedance":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "最小阻抗", value: fmtEng(r.min_mag_ohm as number, " Ω") },
              { label: "最大阻抗", value: fmtEng(r.max_mag_ohm as number, " Ω") },
            ]} />
            <WaveformChart x={(r.freq || []) as number[]} logX traces={[{ name: "|Z| (Ω)", values: (r.z_mag_ohm || []) as number[], color: TRACE_COLORS[0] }]} xLabel="频率 Hz" yLabel="Ω" unit="Ω" />
            <WaveformChart x={(r.freq || []) as number[]} logX traces={[
              { name: "Z 实部", values: (r.z_real_ohm || []) as number[], color: TRACE_COLORS[1] },
              { name: "Z 虚部", values: (r.z_imag_ohm || []) as number[], color: TRACE_COLORS[2] },
            ]} xLabel="频率 Hz" yLabel="Ω" unit="Ω" />
          </div>
        );
      case "corner":
        return (
          <div className="space-y-3">
            <MetricGrid items={[
              { label: "标称值", value: r.nominal },
              { label: "最小值", value: r.min },
              { label: "最大值", value: r.max },
              { label: "离散度 spread", value: r.spread_pct != null ? `${Number(r.spread_pct).toFixed(3)} %` : "—" },
            ]} />
            <SimpleTable rows={(r.corners || []) as Record<string, unknown>[]} columns={["name", "factors", "value"]} />
          </div>
        );
      default:
        return <pre className="max-h-80 overflow-auto rounded-md bg-[#0f1613] p-3 font-mono text-xs text-[#c9f25c]">{JSON.stringify(r, null, 2)}</pre>;
    }
  };

  const renderSpice = (r: SimResult) => {
    if (!r.ok) return <div className="font-mono text-xs text-[#ff8b82]">{(r.errors || []).join("; ")}</div>;
    if (r.ac) {
      const names = r.ac.signal_names || [];
      const sig = r.ac.signals?.[acNode || names[0]];
      return (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {names.filter((n) => !n.startsWith("I(")).slice(0, 16).map((n) => (
              <button key={n} type="button" onClick={() => setAcNode(n)} className={`rounded border px-2 py-0.5 font-mono text-[11px] ${acNode === n ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]" : "border-[#2b3a31] text-[#9fb0a6]"}`}>{n}</button>
            ))}
          </div>
          {sig && (
            <>
              <WaveformChart x={r.ac.freq} logX traces={[{ name: `${acNode || "signal"} mag (dB)`, values: sig.mag_db, color: TRACE_COLORS[0] }]} xLabel="频率 Hz" yLabel="dB" />
              <WaveformChart x={r.ac.freq} logX traces={[{ name: "相位 (°)", values: sig.phase_deg, color: TRACE_COLORS[2] }]} xLabel="频率 Hz" yLabel="deg" unit="°" />
            </>
          )}
        </div>
      );
    }
    if (r.tran) {
      const names = r.tran.signal_names.filter((n) => !n.startsWith("I(")).slice(0, 6);
      return (
        <WaveformChart
          x={r.tran.t}
          traces={names.map((n, i) => ({ name: n, values: r.tran!.signals[n] || [], color: TRACE_COLORS[i % TRACE_COLORS.length] }))}
          xLabel="时间 s"
          yLabel="V / A"
        />
      );
    }
    return null;
  };

  const isSpiceKind = ["ac", "tran", "op", "dc"].includes(analysis);

  return (
    <div className="space-y-4" data-testid="sim-extra-panel">
      {gateLocked && <WbGateNotice hint="高级分析（噪声 / 传递函数 / 温度 / 灵敏度 / 功耗 / 稳定性 / 眼图 / 群时延 / 阻抗 / 极限角）与新器件模型仿真已被锁定。" />}
      <Section title="扩展电路分析与高级器件模型" extra={<WbBadge tone="accent">10 类高级分析 + K/S/B/模型参数</WbBadge>}>
        <div className="flex flex-wrap gap-1.5">
          {EXTRA_ANALYSES.map((a) => (
            <button
              key={a.id}
              type="button"
              onClick={() => pickAnalysis(a.id)}
              className={`rounded-md border px-2.5 py-1 text-xs transition ${analysis === a.id ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]" : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"}`}
            >
              {a.label}
            </button>
          ))}
        </div>

        <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
          <div className="space-y-2.5">
            <label className="block text-[11px] text-[#8a9a91]">扩展预设电路（含 K 互感 / S 压控开关 / B 行为源 / TC 温漂）</label>
            <select
              aria-label="扩展预设"
              className={`${INPUT} w-full`}
              value={presets.some((p) => p.id === presetId) ? presetId : ""}
              onChange={(e) => {
                const p = presets.find((x) => x.id === e.target.value);
                if (p) applyPreset(p);
              }}
            >
              <option value="">— 自定义网表 —</option>
              {Array.from(new Set(presets.map((p) => p.category || "高级分析"))).map((cat) => (
                <optgroup key={cat} label={cat}>
                  {presets.filter((p) => (p.category || "高级分析") === cat).map((p) => (
                    <option key={p.id} value={p.id}>{p.title}</option>
                  ))}
                </optgroup>
              ))}
            </select>
            <p className="text-[11px] leading-relaxed text-[#8a9a91]">{presets.find((p) => p.id === presetId)?.desc}</p>
            <div>
              <div className="mb-1 text-[11px] text-[#8a9a91]">常用参数快速编辑</div>
              <div className="grid grid-cols-2 gap-2">
                {(QUICK_FIELDS[analysis] || []).map((key) => {
                  const val = parsedOptions?.[key];
                  if (typeof val === "boolean") {
                    return (
                      <label key={key} className="flex items-center gap-1.5 text-xs text-[#9fb0a6]">
                        <input type="checkbox" checked={val} onChange={(e) => setQuickOpt(key, e.target.checked)} /> {key}
                      </label>
                    );
                  }
                  return (
                    <label key={key} className="flex flex-col gap-0.5 text-[10px] text-[#8a9a91]">
                      {key}
                      <input
                        aria-label={`参数 ${key}`}
                        className={INPUT}
                        value={typeof val === "number" || typeof val === "string" ? val : String(val ?? "")}
                        onChange={(e) => {
                          const raw = e.target.value;
                          const n = Number(raw);
                          setQuickOpt(key, raw !== "" && Number.isFinite(n) && !["out", "src", "output", "input_src", "node", "watch", "node_p", "node_n"].includes(key) ? n : raw);
                        }}
                      />
                    </label>
                  );
                })}
              </div>
            </div>
            <div>
              <div className="mb-1 text-[11px] text-[#8a9a91]">options JSON</div>
              <textarea aria-label="扩展分析 options" className={`${INPUT} h-24 w-full py-1.5`} value={optionsText} onChange={(e) => setOptionsText(e.target.value)} />
            </div>
          </div>
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs text-[#9fb0a6]">SPICE 网表（支持 .model 参数覆盖、TC=、K/S/B 器件）</span>
              <WbButton variant="primary" onClick={() => void runAnalysis()} disabled={loading || gateLocked}>
                {gateLocked ? "🔒 需先配置 API Key" : loading ? "求解中…" : `▶ 运行${isSpiceKind ? "仿真" : "分析"}`}
              </WbButton>
            </div>
            <textarea aria-label="扩展分析网表" className={`${INPUT} h-44 w-full py-2`} value={netlist} onChange={(e) => setNetlist(e.target.value)} />
          </div>
        </div>
      </Section>

      {error && <div className="rounded-lg border border-[#5c2f2c] bg-[#1c1211] p-3 font-mono text-xs text-[#ff8b82]">{error}</div>}
      {loading && <WbSpinner label="正在求解扩展模型与扫描…" />}

      {result && !loading && (
        <Section title={`分析结果 · ${(EXTRA_ANALYSES.find((a) => a.id === result.analysis)?.label) || result.analysis || analysis}`} extra={<WbBadge tone={result.ok ? "ok" : "err"}>{result.ok ? "通过" : "失败"}</WbBadge>}>
          {result.summary && <p className="mb-3 text-xs leading-relaxed text-[#b8c7bd]">{result.summary}</p>}
          {renderExtraResult(result)}
        </Section>
      )}

      {spiceResult && !loading && (
        <Section title="新器件模型仿真波形（AC / 瞬态）" extra={spiceResult.ok ? <WbBadge tone="ok">完成</WbBadge> : <WbBadge tone="err">失败</WbBadge>}>
          {spiceResult.summary && <p className="mb-2 text-xs text-[#9fb0a6]">{spiceResult.summary}</p>}
          {renderSpice(spiceResult)}
        </Section>
      )}
    </div>
  );
}

export default SimExtraPanel;
