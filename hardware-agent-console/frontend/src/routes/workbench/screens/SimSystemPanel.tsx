import { useState } from "react";

import { WaveformChart, TRACE_COLORS } from "../WaveformChart";
import { wbApi } from "../wbApi";
import type { SimExtraResult } from "../wbTypes";
import { INPUT, Section, WbBadge, WbButton, WbGateNotice, WbSpinner, errText } from "../ui";
import { MetricGrid, fmtEng } from "./SimExtraPanel";

type SystemKind = "buck" | "boost" | "thermal" | "battery" | "pid" | "motor";

const KIND_LABELS: { id: SystemKind; label: string; hint: string }[] = [
  { id: "buck", label: "Buck 降压电源", hint: "计算占空比、电感/电容选型、输出纹波与开关/导通损耗分解及效率" },
  { id: "boost", label: "Boost 升压电源", hint: "计算升压比、电感峰值电流、右半平面零点 RHPZ 频率与功率损耗" },
  { id: "thermal", label: "热瞬态 / 多级 RC 热网络", hint: "多阶热阻热容网络温升曲线、稳态温度与热时间常数 t63" },
  { id: "battery", label: "电池放电 / Peukert 定律", hint: "Peukert 非线性放电倍率、内阻压降、端电压曲线、SOC 与续航时间" },
  { id: "pid", label: "PID 闭环控制", hint: "PID 参数整定仿真：超调量、上升时间、调节时间与稳态误差" },
  { id: "motor", label: "直流电机机电耦合", hint: "电枢电压平衡与转矩平衡微分方程：启动电流、转速爬升与稳态转速" },
];

const DEFAULT_PARAMS: Record<SystemKind, Record<string, number>> = {
  buck: { vin: 12, vout: 5, iout: 2, fsw_hz: 100000, esr_ohm: 0.05, rds_on_ohm: 0.05 },
  boost: { vin: 5, vout: 12, iout: 1, fsw_hz: 200000, esr_ohm: 0.05, rds_on_ohm: 0.05 },
  thermal: { power_w: 10, rth_c_w: 5, tau_s: 30, ta_c: 25, tstop_s: 300 },
  battery: { capacity_ah: 2.5, nominal_voltage: 3.7, load_current_a: 1, internal_resistance_ohm: 0.03, peukert_k: 1.15 },
  pid: { setpoint: 1, kp: 2, ki: 1, kd: 0.2, plant_gain: 1, plant_tau1_s: 1, tstop_s: 10 },
  motor: { voltage: 12, resistance_ohm: 1, inductance_h: 0.01, kv_v_per_rad_s: 0.05, kt_nm_per_a: 0.05, inertia_kgm2: 0.001, tstop_s: 3 },
};

const CURATED_METRICS: Record<SystemKind, string[]> = {
  buck: ["efficiency_pct", "duty_ideal_pct", "duty_actual_pct", "l_uH", "c_uF", "output_ripple_total_mv", "power_loss_total_w", "inductor_peak_current_a", "inductor_rms_current_a"],
  boost: ["efficiency_pct", "duty_ideal_pct", "rhpz_freq_hz", "l_uH", "c_uF", "power_loss_total_w", "inductor_peak_current_a", "output_ripple_mv"],
  thermal: ["max_temperature_c", "t63_s", "power_w", "ta_c"],
  battery: ["runtime_h", "runtime_min", "delivered_charge_ah", "effective_capacity_ah", "end_voltage_v"],
  pid: ["overshoot_pct", "rise_time_s", "settling_time_s", "steady_state_error", "peak_control"],
  motor: ["steady_state_speed_rpm", "analytical_steady_speed_rpm", "steady_state_current_a", "peak_current_a", "rise_time_63_s"],
};

const METRIC_LABELS: Record<string, string> = {
  efficiency_pct: "转换效率 %",
  duty_ideal_pct: "理想占空比 %",
  duty_actual_pct: "含损占空比 %",
  l_uH: "电感 (µH)",
  c_uF: "电容 (µF)",
  output_ripple_total_mv: "输出纹波 (mV)",
  output_ripple_mv: "输出纹波 (mV)",
  power_loss_total_w: "总损耗 (W)",
  inductor_peak_current_a: "电感峰值电流 (A)",
  inductor_rms_current_a: "电感有效电流 (A)",
  rhpz_freq_hz: "RHPZ 频率 (Hz)",
  max_temperature_c: "最高温度 (°C)",
  t63_s: "热时间常数 t63 (s)",
  power_w: "热耗散功率 (W)",
  ta_c: "环境温度 (°C)",
  runtime_h: "续航时间 (h)",
  runtime_min: "续航时间 (min)",
  delivered_charge_ah: "放出电荷 (Ah)",
  effective_capacity_ah: "有效容量 (Ah)",
  end_voltage_v: "截止电压 (V)",
  overshoot_pct: "超调量 (%)",
  rise_time_s: "上升时间 (s)",
  settling_time_s: "调节时间 (s)",
  steady_state_error: "稳态误差",
  peak_control: "峰值控制量",
  steady_state_speed_rpm: "仿真稳态转速 (rpm)",
  analytical_steady_speed_rpm: "解析稳态转速 (rpm)",
  steady_state_current_a: "稳态电流 (A)",
  peak_current_a: "峰值电流 (A)",
  rise_time_63_s: "63% 转速时间 (s)",
};

type NotifyFn = (text: string, kind?: "info" | "ok" | "err") => void;

export function SimSystemPanel({ notify, gateLocked }: { notify: NotifyFn; gateLocked?: boolean }) {
  const [kind, setKind] = useState<SystemKind>("buck");
  const [params, setParams] = useState<Record<string, number>>(DEFAULT_PARAMS.buck);
  const [extraJson, setExtraJson] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SimExtraResult | null>(null);

  const switchKind = (k: SystemKind) => {
    setKind(k);
    setParams(DEFAULT_PARAMS[k]);
    setResult(null);
    setError("");
  };

  const run = async () => {
    if (gateLocked) {
      notify("未配置 API Key：系统级仿真已被锁定（403 api_key_required）", "err");
      return;
    }
    let merged: Record<string, unknown> = { ...params };
    if (extraJson.trim()) {
      try {
        merged = { ...merged, ...(JSON.parse(extraJson) as Record<string, unknown>) };
      } catch (e) {
        setError("附加参数 JSON 格式错误：" + errText(e));
        return;
      }
    }
    setLoading(true);
    setError("");
    try {
      const r = await wbApi.simSystem(kind, merged);
      setResult(r);
      notify(r.ok ? r.summary || "系统仿真完成" : "系统仿真失败", r.ok ? "ok" : "err");
    } catch (e) {
      setError(errText(e));
      notify(errText(e), "err");
    } finally {
      setLoading(false);
    }
  };

  const metricItems = (r: SimExtraResult) => {
    const preferredKeys = CURATED_METRICS[kind].filter((k) => typeof r[k] === "number");
    const keys = preferredKeys.length >= 3 ? preferredKeys : Object.keys(r).filter((k) => typeof r[k] === "number" && k !== "ok" && !preferredKeys.includes(k)).slice(0, 8);
    return keys.slice(0, 10).map((k) => ({ label: METRIC_LABELS[k] || k, value: fmtEng(r[k] as number) }));
  };

  const renderResult = (r: SimExtraResult) => {
    if (!r.ok) return <div className="font-mono text-xs text-[#ff8b82]">{(r.errors || [String(r.error || "仿真失败")]).join("; ")}</div>;
    return (
      <div className="space-y-3" data-testid="system-sim-result">
        <MetricGrid items={metricItems(r)} />
        {Array.isArray(r.loss_breakdown_w) && (
          <Section title="损耗分解 (W)">
            <div className="space-y-1.5">
              {(r.loss_breakdown_w as unknown[]).map((item, idx) => {
                if (Array.isArray(item)) {
                  const [name, val] = item;
                  return (
                    <div key={idx} className="flex items-center gap-2 text-xs font-mono text-[#d5e2da]">
                      <span className="w-36 truncate">{String(name)}</span>
                      <span>{fmtEng(Number(val), " W")}</span>
                    </div>
                  );
                }
                return <pre key={idx} className="text-xs text-[#d5e2da]">{JSON.stringify(item)}</pre>;
              })}
            </div>
          </Section>
        )}
        {Boolean(r.loss_breakdown_w) && !Array.isArray(r.loss_breakdown_w) && typeof r.loss_breakdown_w === "object" && (
          <Section title="损耗分解 (W)">
            <MetricGrid
              items={Object.entries(r.loss_breakdown_w as Record<string, unknown>).map(([k, v]) => ({
                label: k,
                value: typeof v === "number" ? fmtEng(v, " W") : String(v),
              }))}
            />
          </Section>
        )}
        {kind === "thermal" && Array.isArray(r.t) && Boolean(r.temperatures) && (
          <WaveformChart
            x={r.t as number[]}
            traces={Object.entries(r.temperatures as Record<string, number[]>).map(([name, vals], i) => ({ name, values: vals, color: TRACE_COLORS[i % TRACE_COLORS.length] }))}
            xLabel="时间 s"
            yLabel="°C"
            unit="°C"
          />
        )}
        {kind === "battery" && Array.isArray(r.t_h) && (
          <div className="grid gap-3 lg:grid-cols-2">
            <WaveformChart x={r.t_h as number[]} traces={[{ name: "端电压 V", values: (r.voltage_v || []) as number[], color: TRACE_COLORS[0] }]} xLabel="时间 h" yLabel="V" unit="V" />
            <WaveformChart x={r.t_h as number[]} traces={[{ name: "SOC %", values: (r.soc_pct || []) as number[], color: TRACE_COLORS[1] }]} xLabel="时间 h" yLabel="%" unit="%" />
          </div>
        )}
        {kind === "pid" && Array.isArray(r.t) && (
          <WaveformChart x={r.t as number[]} traces={[
            { name: "输出 y", values: (r.y || []) as number[], color: TRACE_COLORS[0] },
            { name: "控制量 u", values: (r.u || []) as number[], color: TRACE_COLORS[2] },
          ]} xLabel="时间 s" yLabel="幅值" />
        )}
        {kind === "motor" && Array.isArray(r.t) && (
          <div className="grid gap-3 lg:grid-cols-2">
            <WaveformChart x={r.t as number[]} traces={[{ name: "转速 rpm", values: (r.speed_rpm || []) as number[], color: TRACE_COLORS[0] }]} xLabel="时间 s" yLabel="rpm" unit=" rpm" />
            <WaveformChart x={r.t as number[]} traces={[{ name: "电流 A", values: (r.current_a || []) as number[], color: TRACE_COLORS[4] }]} xLabel="时间 s" yLabel="A" unit="A" />
          </div>
        )}
        {((r.model_notes as string[]) || (r.assumptions as string[]) || []).length > 0 && (
          <div className="rounded-md border border-[#243129] bg-[#0f1613] p-3 text-xs leading-relaxed text-[#9fb0a6]">
            <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">模型假设与说明</div>
            <ul className="list-disc space-y-0.5 pl-4">
              {(((r.model_notes as string[]) || (r.assumptions as string[])) || []).map((n, i) => <li key={i}>{n}</li>)}
            </ul>
          </div>
        )}
      </div>
    );
  };

  const activeInfo = KIND_LABELS.find((k) => k.id === kind)!;

  return (
    <div className="space-y-4" data-testid="sim-system-panel">
      {gateLocked && <WbGateNotice hint="电源 / 热瞬态 / 电池 / 控制 / 电机系统级仿真已被锁定：配置 API Key 后才能运行。" />}
      <Section title="系统级与多物理场仿真" extra={<WbBadge tone="lime">电源 · 热 · 电池 · 控制 · 机电</WbBadge>}>
        <div className="flex flex-wrap gap-1.5">
          {KIND_LABELS.map((k) => (
            <button
              key={k.id}
              type="button"
              onClick={() => switchKind(k.id)}
              className={`rounded-md border px-2.5 py-1 text-xs transition ${kind === k.id ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]" : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:border-[#3f7a5f]"}`}
            >
              {k.label}
            </button>
          ))}
        </div>
        <p className="mt-2 text-xs text-[#9fb0a6]">{activeInfo.hint}</p>

        <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {Object.entries(params).map(([k, v]) => (
            <label key={k} className="flex flex-col gap-1 text-[11px] font-mono text-[#8a9a91]">
              {k}
              <input
                aria-label={`系统参数 ${k}`}
                type="number"
                step="any"
                className={INPUT}
                value={v}
                onChange={(e) => setParams((prev) => ({ ...prev, [k]: Number(e.target.value) }))}
              />
            </label>
          ))}
        </div>

        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="min-w-[220px] flex-1 text-[11px] text-[#8a9a91]">
            高级附加参数 JSON（可选：覆盖/追加多级热网络 stages、电池 profile、电机 load_torque_nm 等）
            <textarea aria-label="系统附加参数 JSON" className={`${INPUT} mt-1 h-16 w-full py-1.5`} placeholder='{"tstop_s": 500}' value={extraJson} onChange={(e) => setExtraJson(e.target.value)} />
          </label>
          <WbButton variant="primary" onClick={() => void run()} disabled={loading || gateLocked}>
            {gateLocked ? "🔒 需先配置 API Key" : loading ? "计算中…" : `▶ 运行${activeInfo.label}`}
          </WbButton>
        </div>
      </Section>

      {error && <div className="rounded-lg border border-[#5c2f2c] bg-[#1c1211] p-3 font-mono text-xs text-[#ff8b82]">{error}</div>}
      {loading && <WbSpinner label="正在积分系统微分方程…" />}
      {result && !loading && (
        <Section title={`${activeInfo.label} · 仿真结果`} extra={<WbBadge tone={result.ok ? "ok" : "err"}>{result.ok ? "完成" : "失败"}</WbBadge>}>
          {result.summary && <p className="mb-3 text-xs leading-relaxed text-[#b8c7bd]">{result.summary}</p>}
          {renderResult(result)}
        </Section>
      )}
    </div>
  );
}

export default SimSystemPanel;
