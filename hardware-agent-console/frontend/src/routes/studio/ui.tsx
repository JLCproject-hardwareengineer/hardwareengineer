import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

// ---------------------------------------------------------------------------
// Copy to clipboard (with execCommand fallback for non-secure contexts)
// ---------------------------------------------------------------------------

export function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    return navigator.clipboard
      .writeText(text)
      .then(() => true)
      .catch(() => legacyCopy(text));
  }
  return Promise.resolve(legacyCopy(text));
}

function legacyCopy(text: string): boolean {
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "false");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function CopyButton({ text, label = "复制", className }: { text: string; label?: string; className?: string }) {
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  const timer = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    };
  }, []);

  const onClick = useCallback(async () => {
    const ok = await copyText(text);
    setState(ok ? "ok" : "fail");
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 1500);
  }, [text]);

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark",
        state === "ok" && "border-accent/60 bg-accent-soft text-accent-dark",
        state === "fail" && "border-red-300 bg-red-50 text-red-700",
        className,
      )}
    >
      {state === "ok" ? "已复制" : state === "fail" ? "复制失败" : label}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Badge / pill
// ---------------------------------------------------------------------------

export type Tone = "ok" | "warn" | "err" | "idle" | "info" | "accent";

const TONE_CLASS: Record<Tone, string> = {
  ok: "border-emerald-300/70 bg-emerald-50 text-emerald-800",
  warn: "border-amber-300/80 bg-amber-50 text-amber-800",
  err: "border-red-300/80 bg-red-50 text-red-700",
  idle: "border-line bg-surface/70 text-muted",
  info: "border-sky-300/70 bg-sky-50 text-sky-800",
  accent: "border-accent/30 bg-accent-soft text-accent-dark",
};

export function Badge({
  tone = "idle",
  children,
  className,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex h-[19px] shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-1.5 font-mono text-[9px] font-medium leading-none",
        TONE_CLASS[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block h-3 w-3 shrink-0 animate-spin rounded-full border-[1.5px] border-current border-r-transparent",
        className,
      )}
    />
  );
}

export function EmptyState({
  icon,
  title,
  hint,
  action,
}: {
  icon?: ReactNode;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex h-full min-h-[220px] flex-col items-center justify-center gap-2 px-6 py-10 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-line bg-surface text-muted shadow-[0_6px_16px_-12px_rgba(24,33,30,0.4)]">
        {icon ?? (
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <rect x="4" y="4" width="16" height="16" rx="2.5" />
            <path d="M9 9h6v6H9zM9 2.5v1.5M15 2.5v1.5M9 20v1.5M15 20v1.5M2.5 9H4M2.5 15H4M20 9h1.5M20 15h1.5" />
          </svg>
        )}
      </div>
      <div className="text-[13px] font-semibold text-ink">{title}</div>
      {hint && <div className="max-w-[360px] text-[11px] leading-relaxed text-muted">{hint}</div>}
      {action}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Modal (light-weight dialog, closes on Esc / backdrop)
// ---------------------------------------------------------------------------

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  width = "max-w-4xl",
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  width?: string;
}) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#131A17]/40 p-4 backdrop-blur-[3px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        className={cn("flex max-h-[88vh] w-full flex-col overflow-hidden rounded-2xl border border-line bg-panel shadow-float", width)}
      >
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-line/80 px-4 py-3">
          <div className="min-w-0">
            <div className="truncate text-[13.5px] font-semibold text-ink">{title}</div>
            {subtitle && <div className="mt-0.5 truncate font-mono text-[10px] text-muted">{subtitle}</div>}
          </div>
          <button
            type="button"
            aria-label="关闭"
            onClick={onClose}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-ink/[0.06] hover:text-ink"
          >
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
        <div className="scroll-slim min-h-0 flex-1 overflow-auto">{children}</div>
      </div>
    </div>
  );
}

export function SectionLabel({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <div className="eyebrow text-muted">{children}</div>
      {right}
    </div>
  );
}

export function StatTile({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: Tone }) {
  return (
    <div className="min-w-0 rounded-xl border border-line/80 bg-surface/80 px-3 py-2">
      <div className="eyebrow text-[8px] text-muted">{label}</div>
      <div
        className={cn(
          "tabular mt-1 truncate text-[15px] font-semibold leading-tight text-ink",
          tone === "ok" && "text-emerald-700",
          tone === "warn" && "text-amber-700",
          tone === "err" && "text-red-700",
        )}
      >
        {value}
      </div>
      {sub && <div className="mt-0.5 truncate text-[10px] text-muted">{sub}</div>}
    </div>
  );
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("font-mono text-[10.5px] leading-relaxed text-ink-soft", className)}>{children}</span>;
}
