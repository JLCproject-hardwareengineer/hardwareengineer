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

  return (
    <section className="panel shrink-0">
      <div className="panel-header">
        <div className="flex items-center gap-2">
          <span className="eyebrow text-accent-dark">STEP 01 · 指令输入</span>
          <span className="text-[11px] font-semibold text-ink">一句话无模板生成 PCB 并自动布线</span>
        </div>
        <span className={cn("inline-flex h-[19px] items-center rounded-full border px-1.5 font-mono text-[9px]", aiConfigured ? "border-accent/35 bg-accent-soft text-accent-dark" : "border-line bg-white/70 text-muted")}>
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
          placeholder="描述你的板子：层数 / 尺寸 / 阻焊颜色 / 表面处理 / 主控 / 传感器 / LED / 蜂鸣器 / 排针 / 布线策略… 例如：做一个 85x60mm 四层黑色沉金 STM32F103 开发板，带 AHT20 温湿度传感器、4 颗 LED、蜂鸣器、USB-C、SWD"
          className="scroll-slim block max-h-[140px] min-h-[76px] w-full resize-y rounded-xl border border-line bg-white px-2.5 py-2 text-[11.5px] leading-relaxed text-ink outline-none transition placeholder:text-muted/75 focus:border-accent/60 focus:ring-2 focus:ring-accent/10"
        />

        <div className="flex flex-wrap gap-1">
          {presets.map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => onPrompt(p.prompt)}
              className="h-6 rounded-full border border-line bg-white/80 px-2 text-[10px] text-ink-soft transition hover:border-accent/50 hover:bg-accent-soft hover:text-accent-dark"
              title={p.prompt}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10px] text-muted">
            <span className="shrink-0">布线策略</span>
            <select value={options.strategy} onChange={(e) => onOptions({ strategy: e.target.value })} className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none" aria-label="布线策略">
              <option value="">跟随指令</option>
              <option value="fast">快速</option>
              <option value="balanced">均衡</option>
              <option value="quality">质量优先</option>
              <option value="dense">高密过孔</option>
            </select>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10px] text-muted">
            <span className="shrink-0">层数</span>
            <select value={options.layers} onChange={(e) => onOptions({ layers: Number(e.target.value) })} className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none" aria-label="层数">
              <option value={0}>跟随指令</option>
              <option value={2}>2 层</option>
              <option value={4}>4 层</option>
            </select>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10px] text-muted">
            <span className="shrink-0">信号线宽</span>
            <input value={options.signalWidth} onChange={(e) => onOptions({ signalWidth: e.target.value })} placeholder="自动" inputMode="decimal" className="min-w-0 flex-1 bg-transparent text-[10.5px] text-ink outline-none placeholder:text-muted/60" aria-label="信号线宽 mm" />
            <span className="shrink-0 font-mono text-[9px]">mm</span>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10px] text-muted">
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
              options.chamfer ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-white/80 text-muted",
            )}
            title="走线拐角 45° 倒角（经 DRC 验证后才保留，不新增违规）"
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", options.chamfer ? "bg-accent" : "bg-line")} />
            45° 倒角
          </button>
          <label className="flex h-6 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10px] text-muted">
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
              options.useAi && aiConfigured ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-white/80 text-muted",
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
          className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-xl bg-ink text-[12px] font-semibold text-panel shadow-[0_10px_22px_-14px_rgba(24,33,30,0.9)] transition hover:bg-ink-soft disabled:cursor-not-allowed disabled:opacity-45"
        >
          {busy ? <Spinner /> : (
            <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 3 4 7.5v9L12 21l8-4.5v-7.5L12 3Z" />
              <path d="m8 9 4-2 4 2v4l-4 2-4-2V9Z" />
            </svg>
          )}
          {busy ? "正在从指令生成 PCB → 布线 → DRC → 3D…" : gateBlocked ? "🔒 创建电路板需先配置 API Key" : "生成 PCB + 自动布线"}
        </button>
        <div className="text-center text-[9.5px] text-muted">Ctrl / ⌘ + Enter 运行 · 布线较慢时可先选「快速」策略</div>
      </div>
    </section>
  );
}
