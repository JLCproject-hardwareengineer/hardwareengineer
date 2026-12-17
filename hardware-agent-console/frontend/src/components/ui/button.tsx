import { Slot } from "@radix-ui/react-slot";
import { forwardRef, type ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

type ButtonVariant = "primary" | "secondary" | "outline" | "ghost" | "danger" | "amber";
type ButtonSize = "xs" | "sm" | "md" | "icon";

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-ink text-white hover:bg-ink-soft active:bg-ink disabled:bg-[#B9BFBB] disabled:text-white/85",
  secondary:
    "border border-line bg-white text-ink hover:border-[#BDB7A8] hover:bg-[#F7F4ED] disabled:bg-[#F1EEE7] disabled:text-muted/55",
  outline:
    "border border-ink/15 bg-transparent text-ink hover:border-ink/35 hover:bg-white/70 disabled:border-line disabled:text-muted/50",
  ghost: "text-ink-soft hover:bg-ink/[0.06] hover:text-ink disabled:text-muted/45",
  danger:
    "border border-[#C8432F]/25 bg-[#FCEBE7] text-[#A53322] hover:bg-[#F9DDD6] disabled:border-line disabled:bg-[#F4F1EA] disabled:text-muted/50",
  amber:
    "bg-[#D97706] text-white hover:bg-[#B45309] disabled:bg-[#E5D8C2] disabled:text-white/80",
};

const SIZES: Record<ButtonSize, string> = {
  xs: "h-6 gap-1 rounded-md px-2 text-[10.5px]",
  sm: "h-8 gap-1.5 rounded-lg px-3 text-[11.5px]",
  md: "h-9 gap-2 rounded-lg px-4 text-xs",
  icon: "h-8 w-8 rounded-lg",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant = "primary", size = "md", asChild = false, type = "button", ...props },
  ref,
) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      ref={ref}
      type={asChild ? undefined : type}
      className={cn(
        "inline-flex shrink-0 select-none items-center justify-center whitespace-nowrap font-medium transition-colors duration-150",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/45 focus-visible:ring-offset-2 focus-visible:ring-offset-panel",
        "disabled:cursor-not-allowed",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...props}
    />
  );
});

export { VARIANTS as buttonVariants };
