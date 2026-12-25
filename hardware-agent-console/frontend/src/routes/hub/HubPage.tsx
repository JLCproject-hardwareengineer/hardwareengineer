import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { fmtNum, wbApi } from "@/routes/workbench/wbApi";
import { ChipBrowser } from "./ChipBrowser";
import { CliView } from "./CliView";
import { CuiFlow } from "./CuiFlow";
import { EncyclopediaView } from "./EncyclopediaView";
import { OrderScreen } from "./OrderScreen";
import { LabPage } from "@/routes/lab/LabPage";
import type { CartLine, HubMode, HubTab } from "./types";

const MODES: { id: HubMode; label: string }[] = [
  { id: "GUI", label: "GUI 模式" },
  { id: "CUI", label: "CUI 模式" },
  { id: "CLI", label: "CLI 模式" },
];

const TABS: { id: HubTab; label: string }[] = [
  { id: "flow", label: "生成流程" },
  { id: "chips", label: "芯片库" },
  { id: "encyclopedia", label: "硬件百科" },
  { id: "order", label: "下单界面" },
  { id: "lab", label: "AI 实验室" },
];

export function HubPage() {
  const [mode, setMode] = useState<HubMode>("GUI");
  const [tab, setTab] = useState<HubTab>("chips");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [total, setTotal] = useState<number>(0);

  useEffect(() => {
    wbApi.catalogStats().then((s) => setTotal(s.total)).catch(() => undefined);
  }, []);

  const addCodes = useCallback((codes: string[]) => {
    setCart((prev) => {
      const next = [...prev];
      codes.forEach((code) => {
        const c = code.trim().toUpperCase();
        if (!/^C\d+$/.test(c)) return;
        if (!next.some((l) => l.code === c)) next.push({ code: c, qty: 1 });
      });
      return next;
    });
  }, []);

  const addOne = useCallback((code: string) => addCodes([code]), [addCodes]);

  const removeCode = useCallback((code: string) => {
    setCart((prev) => prev.filter((l) => l.code !== code));
  }, []);

  const setQty = useCallback((code: string, qty: number) => {
    setCart((prev) => prev.map((l) => (l.code === code ? { ...l, qty } : l)));
  }, []);

  const goOrder = useCallback(() => setTab("order"), []);

  return (
    <div className="flex h-screen min-h-0 flex-col overflow-hidden bg-[#0b0e0c] font-mono text-[#dfe9e3]">
      {/* Top bar: brand + mode switch + catalog count */}
      <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-[#1d2a23] bg-[#0d130f] px-4 md:px-7">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-[#c9f25c] text-[13px] font-bold text-[#0b0e0c]">
            ◈
          </span>
          <span className="truncate text-[12px] font-semibold tracking-[0.12em] text-[#f0f6f1]">HARDWARE ENGINEER</span>
          <span className="hidden text-[10.5px] text-[#5f6f67] sm:inline">/ 嘉立创真实元件 · 下单 · 硬件百科</span>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          <span className="hidden font-mono text-[10px] text-[#8a9a91] md:inline" data-testid="hub-total">
            元件库 <span className="text-[#c9f25c]">{fmtNum(total)}</span>
          </span>
          <div className="flex items-center gap-0.5 rounded-md border border-[#2b3a31] bg-[#101814] p-0.5" data-testid="hub-modes">
            {MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                data-testid={`hub-mode-${m.id}`}
                data-active={mode === m.id}
                className={`rounded px-2.5 py-1 text-[10.5px] transition ${
                  mode === m.id ? "bg-[#c9f25c] font-semibold text-[#0b0e0c]" : "text-[#8a9a91] hover:text-[#eef4ef]"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
          <Link to="/wb" className="hidden rounded px-1.5 py-1 text-[10px] text-[#8a9a91] hover:text-[#c9f25c] sm:inline">
            /wb
          </Link>
          <Link to="/lab" className="hidden rounded px-1.5 py-1 text-[10px] text-[#8a9a91] hover:text-[#c9f25c] md:inline">
            /lab
          </Link>
        </div>
      </header>

      {/* Navigation tabs */}
      <nav className="flex h-10 shrink-0 items-center gap-1 border-b border-[#1d2a23] bg-[#0d130f] px-4 md:px-7" aria-label="hub tabs">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            data-testid={`hub-tab-${t.id}`}
            className={`relative flex h-full items-center gap-1.5 px-3 text-[11.5px] transition ${
              tab === t.id ? "text-[#c9f25c]" : "text-[#8a9a91] hover:text-[#eef4ef]"
            }`}
          >
            {t.label}
            {t.id === "order" && cart.length > 0 && (
              <span className="rounded-full bg-[#c9f25c] px-1.5 text-[9px] font-semibold text-[#0b0e0c]" data-testid="hub-cart-badge">
                {cart.length}
              </span>
            )}
            {tab === t.id && <span className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-[#c9f25c]" />}
          </button>
        ))}
        <div className="ml-auto flex items-center gap-2 text-[9.5px] tracking-[0.08em] text-[#5f6f67]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#7ce8b4]" />
          LIVE JLC API
        </div>
      </nav>

      {/* Main content */}
      <main className="min-h-0 flex-1 overflow-hidden" data-testid="hub-view" data-mode={mode} data-tab={tab}>
        {mode === "CLI" ? (
          <CliView onAddCodes={addCodes} onGoOrder={goOrder} />
        ) : tab === "flow" ? (
          <CuiFlow onCodes={addCodes} onGoOrder={goOrder} />
        ) : tab === "chips" ? (
          <ChipBrowser cart={cart} onAdd={addOne} />
        ) : tab === "encyclopedia" ? (
          <EncyclopediaView onAdd={addOne} />
        ) : tab === "lab" ? (
          <LabPage embedded />
        ) : (
          <OrderScreen cart={cart} setQty={setQty} remove={removeCode} addCodes={addCodes} />
        )}
      </main>

      <footer className="flex h-7 shrink-0 items-center justify-between border-t border-[#1d2a23] bg-[#0d130f] px-4 text-[9.5px] text-[#5f6f67] md:px-7">
        <span>真实嘉立创接口 · 729 万元件可查 · 生成后下单 · 硬件百科</span>
        <span>最终下单须人工在 jlc.com 完成</span>
      </footer>
    </div>
  );
}
