import { useEffect, useRef, useState } from "react";

import { wbApi } from "@/routes/workbench/wbApi";

type Line = { text: string; kind: "cmd" | "out" | "ok" | "err" };

export function CliView({
  onAddCodes,
  onGoOrder,
}: {
  onAddCodes: (codes: string[]) => void;
  onGoOrder: () => void;
}) {
  const [lines, setLines] = useState<Line[]>([
    { text: "HardwareEngineer CLI · 输入 /help 查看命令，/gui 返回图形界面", kind: "out" },
  ]);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const logRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [lines, busy]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const push = (text: string, kind: Line["kind"] = "out") => setLines((p) => [...p.slice(-300), { text, kind }]);

  const run = async (raw: string) => {
    const line = raw.trim();
    if (!line || busy) return;
    push(line, "cmd");
    setValue("");
    const [cmd, ...rest] = line.split(/\s+/);
    const arg = rest.join(" ");
    setBusy(true);
    try {
      switch (cmd.toLowerCase()) {
        case "/help":
          push(
            "命令：/search <关键词> · /part <C料号> · /quote <C料号...> · /cart · /order · /clear · /gui",
            "ok",
          );
          break;
        case "/search": {
          const r = await wbApi.catalogSearch({ q: arg, limit: 8 });
          push(`命中 ${r.total}，返回 ${r.returned} (${r.took_ms}ms)`, "ok");
          r.items.forEach((p) => push(`${p.code}  ${p.mpn}  ${p.brand}  ${p.package}  stock=${p.stock}  ¥${p.price}`));
          break;
        }
        case "/part": {
          const r = await wbApi.jlcPart(arg.toUpperCase());
          if (r.ok && r.part) {
            push(`LIVE ${r.part.code}  ${r.part.mpn}  ${r.part.brand}  stock=${r.part.stock}  ¥${r.part.price}  ${r.part.url}`, "ok");
          } else {
            push(`✗ ${r.error || "未找到"}`, "err");
          }
          break;
        }
        case "/quote": {
          const codes = arg.split(/[\s,，]+/).filter((c) => /^C\d+$/i.test(c)).map((c) => c.toUpperCase());
          if (!codes.length) push("用法: /quote C8734 C10000", "err");
          else {
            const q = await wbApi.jlcQuote(codes);
            push(`嘉立创实时报价 ${q.line_count} 项 · 合计 ¥${q.total_cost} · ${q.order_url}`, "ok");
            q.lines.forEach((l) => push(`${l.code}  stock=${l.stock}  ¥${l.price}  qty=${l.qty}  ¥${l.line_cost}`));
            onAddCodes(q.lines.map((l) => l.code));
          }
          break;
        }
        case "/cart":
          push("下单清单在「下单界面」标签查看；可用 /quote 添加料号", "ok");
          break;
        case "/order":
          onGoOrder();
          push("已切换到下单界面", "ok");
          break;
        case "/clear":
          setLines([]);
          break;
        case "/gui":
          push("使用顶部模式按钮切换到 GUI / CUI", "ok");
          break;
        default:
          push(`未知命令 ${cmd}，输入 /help 查看帮助`, "err");
      }
    } catch (e) {
      push(`✗ ${e instanceof Error ? e.message : String(e)}`, "err");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-[#0b0e0c] font-mono" data-testid="hub-cli">
      <div ref={logRef} className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-4 text-[12.5px] leading-[1.7] md:px-7">
        {lines.map((l, i) => (
          <div
            key={i}
            className={`whitespace-pre-wrap break-words ${
              l.kind === "cmd" ? "text-[#c9f25c]" : l.kind === "ok" ? "text-[#7ce8b4]" : l.kind === "err" ? "text-[#ff8b82]" : "text-[#dfe9e3]"
            }`}
          >
            {l.kind === "cmd" ? `› ${l.text}` : l.text}
          </div>
        ))}
        {busy && <div className="text-[#c9f25c]">…</div>}
      </div>
      <div className="shrink-0 border-t border-[#1d2a23] bg-[#0d130f] px-4 py-3 md:px-7">
        <div className="flex items-center gap-2.5">
          <span className="text-[15px] font-semibold text-[#c9f25c]">›</span>
          <input
            ref={inputRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void run(value);
            }}
            placeholder="/search STM32F103C8T6 · /part C8734 · /quote C8734 C10000 · /help"
            aria-label="CLI 命令"
            data-testid="hub-cli-input"
            className="h-8 min-w-0 flex-1 bg-transparent font-mono text-[13px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54]"
          />
        </div>
      </div>
    </div>
  );
}
