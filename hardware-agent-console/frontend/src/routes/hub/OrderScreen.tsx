import { useState } from "react";

import { fmtNum, wbApi, type JlcQuote } from "@/routes/workbench/wbApi";
import type { CartLine } from "./types";

export function OrderScreen({
  cart,
  setQty,
  remove,
  addCodes,
}: {
  cart: CartLine[];
  setQty: (code: string, qty: number) => void;
  remove: (code: string) => void;
  addCodes: (codes: string[]) => void;
}) {
  const [input, setInput] = useState("");
  const [quote, setQuote] = useState<JlcQuote | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const fetchQuote = async () => {
    const codes = cart.map((c) => c.code).filter((c) => /^C\d+$/.test(c));
    if (!codes.length) {
      setError("下单清单为空，请先添加立创料号");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const quantities: Record<string, number> = {};
      cart.forEach((c) => {
        quantities[c.code] = Math.max(1, c.qty);
      });
      setQuote(await wbApi.jlcQuote(codes, quantities));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const addManual = () => {
    const codes = input
      .trim()
      .split(/[\s,，;；]+/)
      .map((c) => c.trim().toUpperCase())
      .filter((c) => /^C\d+$/.test(c));
    if (codes.length) {
      addCodes(codes);
      setInput("");
      setError("");
    } else {
      setError("请输入合法的立创料号，例如 C8734 C10000");
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="hub-order">
      <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-[#1d2a23] px-4 py-3 md:px-7">
        <div className="flex min-w-[260px] flex-1 items-center gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") addManual();
            }}
            placeholder="手动添加立创料号，如 C8734 C10000（空格/逗号分隔）"
            aria-label="手动添加料号"
            data-testid="hub-order-input"
            className="h-10 min-w-0 flex-1 rounded-md border border-[#26362d] bg-[#0a0f0c] px-3 font-mono text-[13px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54] focus:border-[#c9f25c]"
          />
          <button
            type="button"
            onClick={addManual}
            data-testid="hub-order-add"
            className="h-10 rounded-md border border-[#3f7a5f] bg-[#131c18] px-3 text-[11.5px] text-[#c9f25c] hover:bg-[#17211c]"
          >
            + 添加
          </button>
        </div>
        <button
          type="button"
          onClick={() => void fetchQuote()}
          disabled={loading || !cart.length}
          data-testid="hub-order-quote"
          className="h-10 rounded-md bg-[#c9f25c] px-4 text-[12px] font-semibold text-[#0b0e0c] hover:bg-[#d7fa72] disabled:opacity-40"
        >
          {loading ? "实时查询嘉立创…" : "接入嘉立创实时报价 →"}
        </button>
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-7">
        <div className="mx-auto max-w-[1100px]">
          {error && <div className="mb-3 rounded border border-[#7a3529] bg-[#241310] px-3 py-2 text-[11.5px] text-[#ff8b82]">✗ {error}</div>}

          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-[13px] font-semibold text-[#eef4ef]">BOM 下单清单 · {cart.length} 项</h2>
            <span className="font-mono text-[10px] text-[#5f6f67]">数据源：嘉立创官方实时接口</span>
          </div>

          {!cart.length ? (
            <div className="rounded-lg border border-dashed border-[#2b3a31] px-6 py-14 text-center text-[12px] text-[#8a9a91]">
              下单清单为空。可在「芯片库」挑选、在「硬件百科」点击示例器件，或在上方输入立创料号。
            </div>
          ) : (
            <div className="overflow-hidden rounded-lg border border-[#223129]" data-testid="hub-order-table">
              <table className="w-full border-collapse text-left font-mono text-[11.5px]">
                <thead className="bg-[#131c18] text-[10px] text-[#8a9a91]">
                  <tr>
                    <th className="px-3 py-2">立创料号</th>
                    <th className="px-3 py-2">实时库存</th>
                    <th className="px-3 py-2">实时单价</th>
                    <th className="px-3 py-2">数量</th>
                    <th className="px-3 py-2">小计</th>
                    <th className="px-3 py-2">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {cart.map((c) => {
                    const line = quote?.lines.find((l) => l.code === c.code);
                    return (
                      <tr key={c.code} className="border-t border-[#1d2a23] text-[#dfe9e3]">
                        <td className="px-3 py-2">
                          <div className="font-semibold text-[#c9f25c]">{c.code}</div>
                          {(line?.mpn || line?.brand) && (
                            <div className="text-[10px] text-[#8a9a91]">{line.mpn} · {line.brand} · {line.package}</div>
                          )}
                        </td>
                        <td className="px-3 py-2 text-[#7ce8b4]">{line ? fmtNum(line.stock) : "—"}</td>
                        <td className="px-3 py-2">{line ? `¥${line.price}` : "—"}</td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={1}
                            max={9999}
                            value={c.qty}
                            onChange={(e) => setQty(c.code, Math.max(1, Number(e.target.value) || 1))}
                            aria-label={`${c.code} 数量`}
                            className="h-7 w-16 rounded border border-[#2b3a31] bg-[#0a0f0c] px-2 text-[11.5px] text-[#eef4ef] outline-none focus:border-[#c9f25c]"
                          />
                        </td>
                        <td className="px-3 py-2 text-[#c9f25c]">{line ? `¥${line.line_cost}` : "—"}</td>
                        <td className="px-3 py-2">
                          <button type="button" onClick={() => remove(c.code)} className="text-[#ff8b82] hover:underline">
                            移除
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {quote && (
            <div className="mt-5 rounded-lg border border-[#3f7a5f] bg-[#101c15] p-4" data-testid="hub-order-quote">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-[10px] text-[#8a9a91]">
                    实时报价 · {quote.source} · {quote.fetched_at}
                  </div>
                  <div className="mt-1 font-mono text-[20px] font-semibold text-[#c9f25c]">
                    ¥ {quote.total_cost}
                    <span className="ml-2 text-[11px] font-normal text-[#8a9a91]">{quote.line_count} 项 · {quote.currency}</span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <a
                    href={quote.parts_url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded border border-[#3f7a5f] px-3 py-2 text-[11px] text-[#b9c7bf] hover:text-[#eef4ef]"
                  >
                    立创元件库 ↗
                  </a>
                  <a
                    href={quote.order_url}
                    target="_blank"
                    rel="noreferrer"
                    data-testid="hub-order-link"
                    className="rounded bg-[#c9f25c] px-4 py-2 text-[12px] font-semibold text-[#0b0e0c] hover:bg-[#d7fa72]"
                  >
                    前往嘉立创下单 ↗
                  </a>
                </div>
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-[#8a9a91]">{quote.notice}</p>
              {quote.errors.length > 0 && (
                <div className="mt-2 text-[10.5px] text-[#f5c26b]">部分料号未获取实时价：{quote.errors.join("；")}</div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
