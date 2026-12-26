import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/lib/utils";

export const WB_COLORS = {
  bg: "#0c110f",
  panel: "#121a16",
  panel2: "#17211c",
  border: "#243129",
  text: "#e8efe9",
  muted: "#8a9a91",
  dim: "#5f6f67",
  accent: "#7ce8b4",
  lime: "#c9f25c",
  warn: "#f5c26b",
  err: "#ff8b82",
};

export const CARD = "rounded-lg border border-[#243129] bg-[#121a16]";
export const INPUT =
  "h-8 rounded-md border border-[#2b3a31] bg-[#0f1613] px-2.5 font-mono text-xs text-[#e8efe9] outline-none placeholder:text-[#5f6f67] focus:border-[#3f7a5f]";

type Tone = "default" | "ok" | "warn" | "err" | "accent" | "lime";

const TONES: Record<Tone, string> = {
  default: "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6]",
  ok: "border-[#2c5a45] bg-[#10281f] text-[#7ce8b4]",
  warn: "border-[#5a4a26] bg-[#2a2114] text-[#f5c26b]",
  err: "border-[#5c2f2c] bg-[#2a1513] text-[#ff8b82]",
  accent: "border-[#2f4a5a] bg-[#101f28] text-[#8fd3ff]",
  lime: "border-[#4a5a2a] bg-[#1f2a12] text-[#c9f25c]",
};

export function WbBadge({
  children,
  tone = "default",
  className,
}: {
  children: ReactNode;
  tone?: Tone;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] leading-none tracking-wide",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function WbButton({
  children,
  onClick,
  variant = "ghost",
  disabled,
  type = "button",
  className,
  title,
}: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "ghost" | "danger" | "quiet";
  disabled?: boolean;
  type?: "button" | "submit";
  className?: string;
  title?: string;
}) {
  const styles: Record<string, string> = {
    primary: "border-[#7ce8b4] bg-[#7ce8b4] text-[#0c110f] hover:bg-[#9af2c8]",
    ghost: "border-[#2b3a31] bg-[#131c18] text-[#b9c7bf] hover:border-[#3f7a5f] hover:text-[#e8efe9]",
    danger: "border-[#5c2f2c] bg-[#1c1211] text-[#ff8b82] hover:border-[#8a403a]",
    quiet: "border-transparent bg-transparent text-[#8a9a91] hover:text-[#e8efe9]",
  };
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "inline-flex h-7 shrink-0 items-center justify-center gap-1.5 rounded-md border px-2.5 font-mono text-[11px] transition-colors disabled:cursor-not-allowed disabled:opacity-40",
        styles[variant],
        className,
      )}
    >
      {children}
    </button>
  );
}

export function WbSpinner({ label = "加载中…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 font-mono text-xs text-[#8a9a91]">
      <span className="h-2 w-2 animate-soft-pulse rounded-full bg-[#c9f25c]" />
      {label}
    </div>
  );
}

export function WbError({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-lg border border-[#5c2f2c] bg-[#1c1211] px-3 py-2.5 text-xs text-[#ff8b82]">
      <div className="min-w-0 whitespace-pre-wrap break-words font-mono">{error}</div>
      {onRetry && (
        <WbButton variant="danger" onClick={onRetry}>
          重试
        </WbButton>
      )}
    </div>
  );
}

export function WbGateNotice({ hint }: { hint?: string }) {
  return (
    <div
      data-testid="wb-gate-notice"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#5a4a26] bg-[#2a2114] px-3 py-2 text-xs text-[#f5c26b]"
    >
      <span>
        🔒 未配置 API Key：{hint || "所有生成 / 工具 / 仿真 / 推理 / 建板都会被强制拒绝（403 api_key_required）。"}
      </span>
      <Link to="/lab?tab=keys" className="font-mono text-[11px] underline hover:text-[#ffe1a6]">
        去配置 API Key →
      </Link>
    </div>
  );
}

export function WbEmpty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-dashed border-[#2b3a31] px-4 py-8 text-center">
      <div className="text-sm text-[#9fb0a6]">{title}</div>
      {hint && <div className="mt-1 font-mono text-[11px] text-[#5f6f67]">{hint}</div>}
    </div>
  );
}

export function JsonBlock({
  value,
  className,
  maxH = "360px",
}: {
  value: unknown;
  className?: string;
  maxH?: string;
}) {
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <pre
      className={cn(
        "scroll-slim overflow-auto rounded-md border border-[#1f2b25] bg-[#0b100e] p-2.5 font-mono text-[11px] leading-relaxed text-[#b9c7bf]",
        className,
      )}
      style={{ maxHeight: maxH }}
    >
      {text}
    </pre>
  );
}

export function KV({ k, v, mono = true }: { k: string; v: ReactNode; mono?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <div className="font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">{k}</div>
      <div className={cn("truncate text-xs text-[#e8efe9]", mono && "font-mono")}>{v}</div>
    </div>
  );
}

export function Section({
  title,
  extra,
  children,
  className,
}: {
  title: string;
  extra?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn(CARD, "p-3.5", className)}>
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#7ce8b4]">{title}</h2>
        {extra}
      </div>
      {children}
    </section>
  );
}

export function ScreenShell({
  eyebrow,
  title,
  subtitle,
  actions,
  children,
}: {
  eyebrow: string;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 flex-wrap items-end justify-between gap-3 border-b border-[#1d2a23] px-5 pb-3 pt-4 md:px-7">
        <div className="min-w-0">
          <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#7ce8b4]">{eyebrow}</div>
          <h1 className="mt-1 truncate text-[17px] font-semibold text-[#e8efe9]">{title}</h1>
          {subtitle && <p className="mt-0.5 truncate text-xs text-[#8a9a91]">{subtitle}</p>}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-5 py-4 md:px-7">{children}</div>
    </div>
  );
}

export function useLoad<T>(
  loader: () => Promise<T>,
  deps: unknown[],
): { data: T | null; error: string; loading: boolean; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    loader()
      .then((d) => {
        if (alive) {
          setData(d);
          setLoading(false);
        }
      })
      .catch((e: unknown) => {
        if (alive) {
          setError(e instanceof Error ? e.message : String(e));
          setLoading(false);
        }
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1) };
}

export function errText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export function fmtTime(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}
