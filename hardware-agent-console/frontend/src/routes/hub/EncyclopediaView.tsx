import { useEffect, useState } from "react";

import { wbApi, type EncyclopediaEntry } from "@/routes/workbench/wbApi";
export function EncyclopediaView({ onAdd }: { onAdd: (code: string) => void }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [items, setItems] = useState<EncyclopediaEntry[]>([]);
  const [categories, setCategories] = useState<{ name: string; count: number }[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    wbApi
      .encyclopedia(q, cat, 50)
      .then((r) => {
        if (!alive) return;
        setItems(r.items);
        setCategories(r.categories);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [q, cat]);

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="hub-encyclopedia">
      <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-[#1d2a23] px-4 py-3 md:px-7">
        <div className="relative min-w-[240px] flex-1">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#c9f25c]">›</span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="硬件百科：搜索元件、电源、封装、阻抗、DRC…"
            aria-label="硬件百科搜索"
            data-testid="hub-ency-search"
            className="h-10 w-full rounded-md border border-[#26362d] bg-[#0a0f0c] pl-7 pr-3 font-mono text-[13px] text-[#eef4ef] outline-none placeholder:text-[#4d5c54] focus:border-[#c9f25c]"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setCat("")}
            className={`rounded px-2.5 py-1 text-[10.5px] ${cat === "" ? "bg-[#c9f25c] text-[#0b0e0c]" : "border border-[#2b3a31] text-[#8a9a91]"}`}
          >
            全部
          </button>
          {categories.map((c) => (
            <button
              key={c.name}
              type="button"
              onClick={() => setCat(c.name)}
              className={`rounded px-2.5 py-1 text-[10.5px] ${cat === c.name ? "bg-[#c9f25c] text-[#0b0e0c]" : "border border-[#2b3a31] text-[#8a9a91]"}`}
            >
              {c.name} <span className="opacity-70">{c.count}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-7">
        <div className="mx-auto grid max-w-[1200px] gap-3 md:grid-cols-2">
          {loading && <div className="col-span-full py-10 text-center font-mono text-[12px] text-[#c9f25c]">读取硬件百科…</div>}
          {!loading && !items.length && (
            <div className="col-span-full py-10 text-center font-mono text-[12px] text-[#8a9a91]">没有匹配的百科条目</div>
          )}
          {items.map((e) => (
            <article key={e.id} className="rounded-lg border border-[#223129] bg-[#0f1512] p-4" data-testid={`hub-ency-${e.id}`}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[13.5px] font-semibold text-[#eef4ef]">{e.title}</h3>
                <span className="rounded border border-[#2b3a31] px-2 py-0.5 text-[9.5px] text-[#c9f25c]">{e.category}</span>
              </div>
              <p className="mt-2 text-[11.5px] leading-relaxed text-[#9fb0a6]">{e.summary}</p>

              <div className="mt-3">
                <div className="text-[9.5px] font-semibold tracking-[0.08em] text-[#5f6f67]">关键参数</div>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {e.key_params.map((p) => (
                    <span key={p} className="rounded bg-[#17211c] px-2 py-0.5 font-mono text-[10px] text-[#b9c7bf]">
                      {p}
                    </span>
                  ))}
                </div>
              </div>

              <ul className="mt-3 space-y-1 text-[11px] leading-relaxed text-[#8a9a91]">
                {e.tips.map((t, i) => (
                  <li key={i} className="flex gap-1.5">
                    <span className="text-[#c9f25c]">·</span>
                    <span>{t}</span>
                  </li>
                ))}
              </ul>

              {e.examples.length > 0 && (
                <div className="mt-3 border-t border-[#1d2a23] pt-2.5">
                  <div className="text-[9.5px] font-semibold tracking-[0.08em] text-[#5f6f67]">立创库真实器件示例</div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {e.examples.map((ex) => (
                      <button
                        key={ex.code}
                        type="button"
                        onClick={() => onAdd(ex.code)}
                        className="inline-flex items-center gap-1.5 rounded border border-[#2b3a31] bg-[#131c18] px-2 py-1 font-mono text-[10px] text-[#c9f25c] hover:border-[#3f7a5f]"
                        title={`${ex.mpn} · ${ex.package} · ¥${ex.price}`}
                      >
                        {ex.code} <span className="text-[#7ce8b4]">+下单</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </article>
          ))}
        </div>
      </div>
    </div>
  );
}
