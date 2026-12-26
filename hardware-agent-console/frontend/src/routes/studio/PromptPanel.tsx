import { cn } from "@/lib/utils";

import { Spinner } from "./ui";

export interface PromptOptions {
  strategy: string;
  chamfer: boolean;
  layers: number;
  signalWidth: string;
  powerWidth: string;
  clearance: string;
  useAi: boolean;
}

export const DEFAULT_PROMPT_OPTIONS: PromptOptions = {
  strategy: "",
  chamfer: true,
  layers: 0,
  signalWidth: "",
  powerWidth: "",
  clearance: "",
  useAi: false,
};

interface QuickFeature {
  label: string;
  keyword: string;
  match: RegExp;
}

const QUICK_FEATURES: QuickFeature[] = [
  { label: "+ RP2040", keyword: "RP2040 主控", match: /rp2040/i },
  { label: "+ CAN 总线", keyword: "CAN 总线", match: /can\s*总线|can总线|can 收发/i },
  { label: "+ RS485", keyword: "RS485", match: /rs485|rs-485/i },
  { label: "+ 以太网", keyword: "W5500 以太网", match: /w5500|以太网/i },
  { label: "+ 锂电充电", keyword: "TP4056 锂电充电", match: /tp4056|锂电充电|锂电池充电/i },
  { label: "+ 电机驱动", keyword: "DRV8833 电机驱动", match: /drv8833|电机驱动/i },
  { label: "+ INA219", keyword: "INA219 电流检测", match: /ina219/i },
  { label: "+ OLED", keyword: "OLED 显示接口", match: /oled/i },
  { label: "+ TF 卡", keyword: "TF 卡座", match: /tf\s*卡|microsd|sd\s*卡/i },
  { label: "+ IMU", keyword: "MPU6050 IMU", match: /mpu6050|imu|陀螺仪/i },
  { label: "+ GPS", keyword: "GPS 模块接口", match: /gps|atgm336/i },
  { label: "+ DC 输入", keyword: "DC 电源输入", match: /dc\s*输入|dc 电源|dc 座/i },
  { label: "+ 测试点", keyword: "8 个测试点", match: /测试点/i },
  { label: "+ 六层", keyword: "六层板", match: /六层|6\s*层/i },
  { label: "+ 八层", keyword: "八层板", match: /八层|8\s*层/i },
];

interface Props {
  prompt: string;
  onPrompt: (v: string) => void;
  options: PromptOptions;
  onOptions: (patch: Partial<PromptOptions>) => void;
  presets: { label: string; prompt: string }[];
  busy: boolean;
  aiConfigured: boolean;
  gateBlocked?: boolean;
  onSubmit: () => void;
}

export function PromptPanel({ prompt, onPrompt, options, onOptions, presets, busy, aiConfigured, gateBlocked = false, onSubmit }: Props) {
  const canSubmit = prompt.trim().length >= 4 && !busy && !gateBlocked;

  const appendKeyword = (f: QuickFeature) => {
    if (f.match.test(prompt)) return;
    const base = prompt.trim();
    const next = base ? `${base}，${f.keyword}` : f.keyword;
    onPrompt(next.slice(0, 2000));
  };

  return (
    <section className="panel shrink-0 overflow-hidden">
      <div className="panel-header bg-gradient-to-r from-surface via-surface to-accent-soft/40">
        <div className="flex items-center gap-2">
          <span className="flex h-5 w-5 items-center justify-center rounded-md bg-accent/15 text-accent-dark">
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 3 4 7.5v9L12 21l8-4.5v-7.5L12 3Z" />
              <path d="m8 9 4-2 4 2v4l-4 2-4-2V9Z" />
            </svg>
          </span>
          <span className="eyebrow text-accent-dark">STEP 01 · 指令输入</span>
          <span className="text-[11px] font-semibold text-ink">一句话无模板生成 PCB 并自动布线</span>
        </div>
        <span className={cn("inline-flex h-[19px] items-center rounded-full border px-1.5 font-mono text-[9px]", aiConfigured ? "border-accent/35 bg-accent-soft text-accent-dark" : "border-line bg-surface/70 text-muted")}>
          AI {aiConfigured ? "已配置" : "本地规则"}
        </span>
      </div>

      <div className="space-y-2 p-3">
        <textarea
          value={prompt}
          onChange={(e) => onPrompt(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && canSubmit) onSubmit();
          }}
          rows={3}
          maxLength={2000}
          placeholder="描述你的板子：层数（2/4/6/8 层）/ 尺寸 / 颜色 / 主控（RP2040 / STM32 / ATmega / ESP32-C3）/ CAN 总线 / RS485 / 以太网 / 锂电充电 / 电机驱动 / 传感器 / OLED / TF 卡 / 测试点 / 布线策略… 例如：RP2040 全接口开发板，CAN 总线，RS485，W5500 以太网，OLED，TF 卡，8 个测试点，六层板"
          className="scroll-slim block max-h-[140px] min-h-[76px] w-full resize-y rounded-xl border border-line bg-surface px-2.5 py-2 text-[11.5px] leading-relaxed text-ink outline-none transition placeholder:text-muted/75 focus:border-accent/60 focus:ring-2 focus:ring-accent/10"
        />

        <div className="rounded-xl border border-line/70 bg-surface/60 p-1.5">
          <div className="mb-1 flex items-center justify-between px-0.5">
            <span className="eyebrow text-muted">快捷外设 · QUICK ADD</span>
            <span className="font-mono text-[9px] text-muted/80">点击追加关键词</span>
          </div>
          <div className="flex flex-wrap gap-1">
            {QUICK_FEATURES.map((f) => {
              const active = f.match.test(prompt);
              return (
                <button
                  key={f.label}
                  type="button"
                  aria-pressed={active}
                  onClick={() => appendKeyword(f)}
                  disabled={busy}
                  className={cn(
                    "h-[22px] rounded-md border px-1.5 text-[10px] font-medium transition disabled:cursor-not-allowed",
                    active
                      ? "border-accent/45 bg-accent-soft text-accent-dark"
                      : "border-line bg-surface/85 text-ink-soft hover:border-accent/45 hover:bg-accent-soft/60 hover:text-accent-dark",
                  )}
                >
                  {f.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap gap-1">
          {presets.map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => onPrompt(p.prompt)}
              className="h-6 rounded-full border border-line bg-surface/80 px-2 text-[10px] text-ink-soft transition hover:border-accent/50 hover:bg-accent-soft hover:text-accent-dark"
              title={p.prompt}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10px] text-muted transition focus-within:border-accent/50">
            <span className="shrink-0">布线策略</span>
            <select value={options.strategy} onChange={(e) => onOptions({ strategy: e.target.value })} className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none" aria-label="布线策略">
              <option value="">跟随指令</option>
              <option value="fast">快速（加权 A*）</option>
              <option value="balanced">均衡（多起点重启）</option>
              <option value="quality">质量优先（阻挡感知重布 + 退火）</option>
              <option value="dense">高密过孔（3 态转向 A*）</option>
              <option value="lowvia">过孔最少（层偏好）</option>
              <option value="length">线长最短（退火排序）</option>
              <option value="extreme">极致（转向 A* + 协商重布 + 退火）</option>
              <option value="power">电源优先（电源网络先行 + 转向 A*）</option>
              <option value="manhattan">曼哈顿（偶数层横 / 奇数层竖 + 转向 A*）</option>
              <option value="lowbend">最少拐角（高转向罚分）</option>
              <option value="negotiated">协商拥塞（历史拥塞惩罚）</option>
              <option value="evolution">遗传进化（交叉 / 变异 / 精英）</option>
              <option value="tabu">禁忌搜索（禁忌表 / 特赦）</option>
              <option value="aco">蚁群算法（信息素排序）</option>
              <option value="rl">强化学习（Q-Learning）</option>
              <option value="ils">迭代局部搜索（ILS）</option>
              <option value="swarm">粒子群（PSO）</option>
              <option value="beam">束搜索（Beam Search）</option>
              <option value="hybrid">混合优化（协商 + 进化）</option>
            </select>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10px] text-muted transition focus-within:border-accent/50">
            <span className="shrink-0">层数</span>
            <select value={options.layers} onChange={(e) => onOptions({ layers: Number(e.target.value) })} className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none" aria-label="层数">
              <option value={0}>跟随指令</option>
              <option value={2}>2 层</option>
              <option value={4}>4 层</option>
              <option value={6}>6 层</option>
              <option value={8}>8 层</option>
            </select>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10px] text-muted transition focus-within:border-accent/50">
            <span className="shrink-0">信号线宽</span>
            <input value={options.signalWidth} onChange={(e) => onOptions({ signalWidth: e.target.value })} placeholder="自动" inputMode="decimal" className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none placeholder:text-muted/60" aria-label="信号线宽 mm" />
            <span className="shrink-0 font-mono text-[9px]">mm</span>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10px] text-muted transition focus-within:border-accent/50">
            <span className="shrink-0">电源线宽</span>
            <input value={options.powerWidth} onChange={(e) => onOptions({ powerWidth: e.target.value })} placeholder="自动" inputMode="decimal" className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none placeholder:text-muted/60" aria-label="电源线宽 mm" />
            <span className="shrink-0 font-mono text-[9px]">mm</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => onOptions({ chamfer: !options.chamfer })}
            className={cn(
              "inline-flex h-6 items-center gap-1 rounded-lg border px-2 text-[10px] font-medium transition",
              options.chamfer ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface/80 text-muted",
            )}
            title="走线拐角 45° 倒角（经 DRC 验证后才保留，不新增违规）"
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", options.chamfer ? "bg-accent" : "bg-line")} />
            45° 倒角
          </button>
          <label className="flex h-6 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10px] text-muted transition focus-within:border-accent/50">
            <span className="shrink-0">最小间距</span>
            <input value={options.clearance} onChange={(e) => onOptions({ clearance: e.target.value })} placeholder="自动" inputMode="decimal" className="w-10 bg-transparent text-[10.5px] text-ink outline-none placeholder:text-muted/60" aria-label="最小间距 mm" />
            <span className="shrink-0 font-mono text-[9px]">mm</span>
          </label>
          <button
            type="button"
            disabled={!aiConfigured}
            onClick={() => onOptions({ useAi: !options.useAi })}
            title={aiConfigured ? "调用已配置的 AI Agent API 对本地规则解析结果做二次修正" : "未配置 AI_AGENT_API_KEY：仅使用本地规则解析（确定性、离线可用）"}
            className={cn(
              "inline-flex h-6 items-center gap-1 rounded-lg border px-2 text-[10px] font-medium transition",
              options.useAi && aiConfigured ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-surface/80 text-muted",
              !aiConfigured && "cursor-not-allowed opacity-60",
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", options.useAi && aiConfigured ? "bg-accent" : "bg-line")} />
            AI 增强解析
          </button>
        </div>

        <button
          type="button"
          onClick={onSubmit}
          disabled={!canSubmit}
          className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-xl bg-ink text-[12px] font-semibold text-panel shadow-[0_10px_22px_-14px_rgba(24,33,30,0.9)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
        >
          {busy ? <Spinner /> : (
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 3 4 7.5v9L12 21l8-4.5v-7.5L12 3Z" />
              <path d="m8 9 4-2 4 2v4l-4 2-4-2V9Z" />
            </svg>
          )}
          {busy ? "正在从指令生成 PCB → 布线 → DRC → 3D…" : gateBlocked ? "🔒 创建电路板需先配置 API Key" : "生成 PCB + 自动布线"}
        </button>
        <div className="text-center text-[9.5px] text-muted">Ctrl / ⌘ + Enter 运行 · 复杂板建议选「质量优先 / 极致」策略</div>
      </div>
    </section>
  );
}
