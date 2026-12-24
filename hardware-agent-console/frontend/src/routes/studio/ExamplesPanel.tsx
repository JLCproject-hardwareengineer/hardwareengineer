import { useCallback, useEffect, useState } from "react";

import { studioApi, type StudioExample } from "./studioApi";
import { Spinner } from "./ui";

interface Props {
  onUsePrompt: (prompt: string) => void;
  onOpen: (id: string) => void;
  onRefreshHistory: () => void;
}

export function ExamplesPanel({ onUsePrompt, onOpen, onRefreshHistory }: Props) {
  const [items, setItems] = useState<StudioExample[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await studioApi.examples();
      setItems(res.items);
    } catch {
      /* examples are auxiliary */
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const openOrCreate = useCallback(
    async (ex: StudioExample) => {
      if (busy) return;
      setBusy(ex.id);
      setError("");
      try {
        if (ex.project_id) {
          onOpen(ex.project_id);
          return;
        }
        const res = await studioApi.materializeExample(ex.id);
        await load();
        onRefreshHistory();
        onOpen(res.project.id);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(null);
      }
    },
    [busy, load, onOpen, onRefreshHistory],
  );

  return (
    <div className="rounded-xl border border-line/80 bg-panel p-2.5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-[11.5px] font-semibold text-ink">三个项目实例 · 无模板生成</div>
          <div className="mt-0.5 text-[9.5px] leading-relaxed text-muted">仅用自然语言指令，从零生成完整 PCB</div>
        </div>
        <span className="eyebrow rounded-md border border-accent/30 bg-accent-soft px-1.5 py-0.5 text-[8px] text-accent-dark">TEMPLATE FREE</span>
      </div>
      {error && <div className="mt-1.5 text-[10px] text-red-600">{error}</div>}
      <div className="mt-2 space-y-1.5">
        {items.map((ex) => (
          <div key={ex.id} className="rounded-lg border border-line/70 bg-white/70 p-2">
            <div className="flex items-center justify-between gap-1.5">
              <div className="flex min-w-0 items-center gap-1.5">
                <span className="truncate text-[10.5px] font-semibold text-ink">{ex.title}</span>
                <span className="eyebrow shrink-0 rounded border border-line px-1 py-0.5 text-[7.5px] text-muted">{ex.badge}</span>
              </div>
              {ex.project_id && <span className="shrink-0 font-mono text-[8px] text-emerald-700">已生成</span>}
            </div>
            <div className="mt-1 flex flex-wrap gap-1">
              {ex.highlights.map((h) => (
                <span key={h} className="rounded bg-paper px-1 py-0.5 text-[8.5px] text-muted">{h}</span>
              ))}
            </div>
            <div className="mt-1.5 flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => onUsePrompt(ex.prompt)}
                className="inline-flex h-6 flex-1 items-center justify-center rounded-md border border-line bg-white text-[9.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark"
              >
                填入指令
              </button>
              <button
                type="button"
                onClick={() => void openOrCreate(ex)}
                disabled={busy !== null}
                className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-md bg-ink text-[9.5px] font-medium text-panel transition hover:bg-ink-soft disabled:opacity-50"
              >
                {busy === ex.id ? <Spinner /> : null}
                {busy === ex.id ? "生成中…" : ex.project_id ? "打开实例" : "生成实例"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
