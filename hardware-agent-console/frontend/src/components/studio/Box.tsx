import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * Strongly-typed layout / card / metric primitives shared by the Studio UI.
 *
 * Design goals:
 * - strict string-union variants (no `any`, no free-form variant strings)
 * - theme-token driven (`panel`, `surface`, `ink`, `line`, `accent`) so they adapt
 *   automatically to `.studio-shell[data-theme="dark" | "light"]`
 * - generic `value` slot on `MetricCard<T>` so callers keep exact literal types
 */

export type BoxVariant = "solid" | "subtle" | "outline" | "ghost";
export type BoxTone = "neutral" | "accent" | "success" | "warning" | "danger";
export type BoxPadding = "none" | "xs" | "sm" | "md" | "lg";
export type BoxRadius = "md" | "lg" | "xl" | "2xl";
export type MetricTone = "default" | "accent" | "success" | "warning" | "danger";

const PADDING_MAP: Record<BoxPadding, string> = {
  none: "",
  xs: "p-2",
  sm: "p-2.5",
  md: "p-3.5",
  lg: "p-5",
};

const RADIUS_MAP: Record<BoxRadius, string> = {
  md: "rounded-md",
  lg: "rounded-lg",
  xl: "rounded-xl",
  "2xl": "rounded-2xl",
};

function toneBoxClasses(variant: BoxVariant, tone: BoxTone): string {
  if (tone === "accent") {
    if (variant === "outline") return "border-accent/40 bg-surface text-ink";
    if (variant === "ghost") return "border-transparent bg-transparent text-ink hover:bg-accent-soft/50";
    return "border-accent/35 bg-accent-soft text-ink";
  }
  if (tone === "success") {
    if (variant === "outline") return "border-emerald-400/35 bg-surface text-ink";
    return "border-emerald-400/30 bg-emerald-500/[0.08] text-ink";
  }
  if (tone === "warning") {
    if (variant === "outline") return "border-amber-400/40 bg-surface text-ink";
    return "border-amber-400/35 bg-amber-500/[0.09] text-ink";
  }
  if (tone === "danger") {
    if (variant === "outline") return "border-red-400/40 bg-surface text-ink";
    return "border-red-400/35 bg-red-500/[0.09] text-ink";
  }
  if (variant === "solid") return "border-line/80 bg-panel text-ink shadow-panel";
  if (variant === "subtle") return "border-line/60 bg-surface text-ink";
  if (variant === "outline") return "border-line bg-transparent text-ink";
  return "border-transparent bg-transparent text-ink";
}

export interface BoxProps extends HTMLAttributes<HTMLDivElement> {
  variant?: BoxVariant;
  tone?: BoxTone;
  padding?: BoxPadding;
  radius?: BoxRadius;
}

export function Box({
  variant = "solid",
  tone = "neutral",
  padding = "none",
  radius = "xl",
  className,
  children,
  ...rest
}: BoxProps) {
  return (
    <div
      className={cn(
        "min-w-0 border transition-colors",
        RADIUS_MAP[radius],
        PADDING_MAP[padding],
        toneBoxClasses(variant, tone),
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}

export interface PanelBoxProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title?: ReactNode;
  eyebrow?: ReactNode;
  subtitle?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  footer?: ReactNode;
  tone?: BoxTone;
  variant?: BoxVariant;
  bodyPadding?: BoxPadding;
  /** Keep the panel body filling remaining flex height and scroll internally. */
  bodyClassName?: string;
  children?: ReactNode;
}

export function PanelBox({
  title,
  eyebrow,
  subtitle,
  icon,
  actions,
  footer,
  tone = "neutral",
  variant = "solid",
  bodyPadding = "md",
  bodyClassName,
  className,
  children,
  ...rest
}: PanelBoxProps) {
  const hasHeader = Boolean(title || eyebrow || subtitle || icon || actions);
  return (
    <Box
      variant={variant}
      tone={tone}
      radius="2xl"
      padding="none"
      className={cn("flex flex-col overflow-hidden", className)}
      {...rest}
    >
      {hasHeader && (
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line/80 px-3.5 py-2.5">
          <div className="flex min-w-0 items-center gap-2.5">
            {icon && (
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-accent/30 bg-accent-soft text-accent-dark">
                {icon}
              </span>
            )}
            <div className="min-w-0">
              {eyebrow && <div className="eyebrow text-[8px] text-accent-dark">{eyebrow}</div>}
              {title && <div className="truncate text-[12.5px] font-semibold text-ink">{title}</div>}
              {subtitle && <div className="truncate text-[10px] text-muted">{subtitle}</div>}
            </div>
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
        </div>
      )}
      <div className={cn("min-h-0 flex-1", PADDING_MAP[bodyPadding], bodyClassName)}>{children}</div>
      {footer && <div className="shrink-0 border-t border-line/70 px-3.5 py-2">{footer}</div>}
    </Box>
  );
}

const METRIC_ACCENT_CLASS: Record<MetricTone, { bar: string; text: string; glow: string }> = {
  default: { bar: "bg-ink-soft", text: "text-ink", glow: "bg-ink/[0.04]" },
  accent: { bar: "bg-accent", text: "text-accent-dark", glow: "bg-accent/10" },
  success: { bar: "bg-emerald-500", text: "text-emerald-600", glow: "bg-emerald-500/10" },
  warning: { bar: "bg-amber-500", text: "text-amber-500", glow: "bg-amber-500/10" },
  danger: { bar: "bg-red-500", text: "text-red-500", glow: "bg-red-500/10" },
};

export interface MetricCardProps<T extends ReactNode = ReactNode> {
  label: string;
  value: T;
  unit?: string;
  sub?: ReactNode;
  icon?: ReactNode;
  tone?: MetricTone;
  /** Optional 0..100 progress bar under the value. */
  progress?: number;
  footer?: ReactNode;
  onClick?: () => void;
  testId?: string;
  className?: string;
}

export function MetricCard<T extends ReactNode = ReactNode>({
  label,
  value,
  unit,
  sub,
  icon,
  tone = "default",
  progress,
  footer,
  onClick,
  testId,
  className,
}: MetricCardProps<T>) {
  const palette = METRIC_ACCENT_CLASS[tone];
  const pct = progress === undefined ? undefined : Math.max(0, Math.min(100, progress));
  const inner = (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className="eyebrow truncate text-[8px] text-muted">{label}</span>
        {icon && <span className={cn("shrink-0 opacity-80", palette.text)}>{icon}</span>}
      </div>
      <div className={cn("tabular mt-1 flex items-baseline gap-1 text-[18px] font-bold leading-tight tracking-tight", palette.text)}>
        <span className="truncate">{value}</span>
        {unit && <span className="shrink-0 font-mono text-[10px] font-medium text-muted">{unit}</span>}
      </div>
      {sub && <div className="mt-1 truncate text-[10px] leading-snug text-muted">{sub}</div>}
      {pct !== undefined && <ProgressBar value={pct} tone={tone} className="mt-2" />}
      {footer && <div className="mt-2 border-t border-line/50 pt-1.5 text-[9.5px] text-muted">{footer}</div>}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        data-testid={testId}
        className={cn(
          "group relative min-w-0 overflow-hidden rounded-xl border border-line/80 bg-panel px-3 py-2.5 text-left shadow-panel transition hover:border-accent/45",
          className,
        )}
      >
        <span aria-hidden="true" className={cn("pointer-events-none absolute -right-5 -top-6 h-16 w-16 rounded-full blur-xl transition group-hover:scale-125", palette.glow)} />
        <span className="relative block">{inner}</span>
      </button>
    );
  }
  return (
    <div
      data-testid={testId}
      className={cn("relative min-w-0 overflow-hidden rounded-xl border border-line/80 bg-panel px-3 py-2.5 shadow-panel", className)}
    >
      <span aria-hidden="true" className={cn("pointer-events-none absolute -right-5 -top-6 h-16 w-16 rounded-full blur-xl", palette.glow)} />
      <div className="relative">{inner}</div>
    </div>
  );
}

export interface ProgressBarProps {
  value: number;
  tone?: MetricTone;
  size?: "xs" | "sm" | "md";
  className?: string;
  label?: string;
}

export function ProgressBar({ value, tone = "accent", size = "xs", className, label }: ProgressBarProps) {
  const pct = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  const h = size === "xs" ? "h-1" : size === "sm" ? "h-1.5" : "h-2";
  const palette = METRIC_ACCENT_CLASS[tone];
  return (
    <div
      role="progressbar"
      aria-valuenow={Math.round(pct)}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
      className={cn("w-full overflow-hidden rounded-full bg-ink/[0.08]", h, className)}
    >
      <div className={cn("h-full rounded-full transition-[width] duration-300", palette.bar)} style={{ width: `${pct}%` }} />
    </div>
  );
}

export interface TabButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  active: boolean;
  icon?: ReactNode;
  trailing?: ReactNode;
  children: ReactNode;
}

export function TabButton({ active, icon, trailing, children, className, type = "button", ...rest }: TabButtonProps) {
  return (
    <button
      type={type}
      role="tab"
      aria-selected={active}
      className={cn(
        "relative inline-flex h-7 shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-[11.5px] font-medium transition",
        active
          ? "bg-ink text-panel shadow-[0_6px_14px_-10px_rgba(24,33,30,0.8)]"
          : "text-ink-soft hover:bg-ink/[0.06] hover:text-ink",
        className,
      )}
      {...rest}
    >
      {icon && <span className={cn("inline-flex h-3.5 w-3.5 items-center justify-center", active ? "opacity-100" : "opacity-70")}>{icon}</span>}
      {children}
      {trailing}
    </button>
  );
}
