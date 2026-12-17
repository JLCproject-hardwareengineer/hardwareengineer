import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#EFECE4",
        panel: "#FBFAF7",
        surface: "#FFFFFF",
        ink: {
          DEFAULT: "#18211E",
          soft: "#3E4A45",
        },
        muted: "#6C7772",
        line: "#D9D4C8",
        accent: {
          DEFAULT: "#0E6B50",
          dark: "#0A523E",
          soft: "#E1F0E9",
        },
        signal: "#C9F25C",
      },
      fontFamily: {
        sans: [
          "Inter",
          "PingFang SC",
          "Microsoft YaHei",
          "Noto Sans SC",
          "system-ui",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "SFMono-Regular",
          "Cascadia Code",
          "Consolas",
          "monospace",
        ],
      },
      boxShadow: {
        panel: "0 1px 2px rgba(24,33,30,0.04), 0 10px 28px -18px rgba(24,33,30,0.18)",
        node: "0 1px 2px rgba(24,33,30,0.06), 0 6px 16px -8px rgba(24,33,30,0.16)",
        nodeActive: "0 0 0 4px rgba(14,107,80,0.10), 0 8px 22px -10px rgba(14,107,80,0.35)",
        float: "0 18px 50px -18px rgba(24,33,30,0.35)",
      },
      keyframes: {
        "scan-line": {
          "0%": { transform: "translateX(-10%)", opacity: "0" },
          "12%": { opacity: "0.85" },
          "88%": { opacity: "0.85" },
          "100%": { transform: "translateX(1500%)", opacity: "0" },
        },
        "soft-pulse": {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.45", transform: "scale(0.82)" },
        },
        "cursor-drift": {
          "0%, 100%": { transform: "translate(0px, 0px)" },
          "30%": { transform: "translate(-22px, 12px)" },
          "62%": { transform: "translate(14px, 24px)" },
          "82%": { transform: "translate(-8px, -6px)" },
        },
        "bar-grow": {
          "0%": { transform: "scaleX(0.2)" },
          "50%": { transform: "scaleX(0.85)" },
          "100%": { transform: "scaleX(0.45)" },
        },
      },
      animation: {
        "scan-line": "scan-line 3.4s cubic-bezier(0.45,0,0.55,1) infinite",
        "soft-pulse": "soft-pulse 1.8s ease-in-out infinite",
        "cursor-drift": "cursor-drift 5.2s ease-in-out infinite",
        "bar-grow": "bar-grow 1.8s ease-in-out infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
