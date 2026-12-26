import { useEffect, useState } from "react";

import { studioApi, type LibraryPartDetail } from "./studioApi";
import { Badge, Spinner } from "./ui";

interface Props {
  part: LibraryPartDetail;
  onUpdated: (part: LibraryPartDetail) => void;
}

interface Row {
  number: string;
  name: string;
}

export function LibraryPinEditor({ part, onUpdated }: Props) {
  const pins = part.symbol?.pins || [];
  const edited = Boolean(part.symbol?.edited);
  const [editing, setEditing] = useState(false);
  const [rows, setRows] = useState<Row[]>(() => pins.map((p) => ({ number: p.number, name: p.name })));
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  useEffect(() => {
    setRows((part.symbol?.pins || []).map((p) => ({ number: p.number, name: p.name })));
    setEditing(false);
    setError("");
  }, [part.code, pins.length]);

  useEffect(() => {
    if (!info) return undefined;
    const t = window.setTimeout(() => setInfo(""), 3200);
    return () => window.clearTimeout(t);
  }, [info]);

  const padNums = new Set((part.footprint?.pads || []).map((p) => String(p.num)));

  const beginEdit = () => {
    setRows(pins.map((p) => ({ number: p.number, name: p.name })));
    setError("");
    setEditing(true);
  };

  const save = async () => {
    if (saving) return;
    const cleaned = rows.map((r) => ({ number: r.number.trim(), name: r.name.trim() }));
    if (!cleaned.length) {
      setError("引脚列表不能为空");
      return;
    }
    for (const r of cleaned) {
      if (!r.number || !r.name) {
        setError("每一行都必须同时填写引脚编号与引脚名称");
        return;
      }
    }
    setSaving(true);
    setError("");
    try {
      const updated = await studioApi.updateLibraryPins(part.code, { pins: cleaned });
      onUpdated(updated);
      setEditing(false);
      setInfo(`已保存 ${cleaned.length} 个引脚的映射；新生成的板子将按新引脚映射连接网络。`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const reset = async () => {
    if (resetting) return;
    setResetting(true);
    setError("");
    try {
      const updated = await studioApi.updateLibraryPins(part.code, { reset: true });
      onUpdated(updated);
      setEditing(false);
      setInfo("已恢复为官方原始引脚映射。");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setResetting(false);
    }
  };

  return (
    <div className="rounded-xl border border-line/80 bg-surface">
      <div className="flex items-center justify-between gap-2 border-b border-line/70 px-2.5 py-1.5">
        <span className="flex items-center gap-1.5">
          <span className="eyebrow text-muted">引脚映射 · PIN MAP</span>
          <Badge tone="idle">{pins.length} 脚</Badge>
          {edited && <Badge tone="warn">已修改</Badge>}
        </span>
        <span className="flex items-center gap-1.5">
          {edited && !editing && (
            <button
              type="button"
              onClick={() => void reset()}
              disabled={resetting}
              className="inline-flex h-6 items-center gap-1 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-amber-400 hover:text-amber-800 disabled:opacity-45"
            >
              {resetting ? <Spinner /> : null}
              恢复官方
            </button>
          )}
          {editing ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setEditing(false);
                  setError("");
                  setRows(pins.map((p) => ({ number: p.number, name: p.name })));
                }}
                disabled={saving}
                className="h-6 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 disabled:opacity-45"
              >
                取消
              </button>
              <button
                type="button"
                onClick={() => void save()}
                disabled={saving}
                className="inline-flex h-6 items-center gap-1 rounded-md bg-ink px-2 text-[10px] font-semibold text-panel transition hover:bg-ink-soft disabled:opacity-45"
              >
                {saving ? <Spinner /> : null}
                保存引脚
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={beginEdit}
              disabled={!pins.length}
              title={pins.length ? "修改引脚编号与名称（例如把焊盘 1 映射为 VCC）" : "该元件没有可编辑的引脚表"}
              className="h-6 rounded-md border border-line bg-surface px-2 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:opacity-40"
            >
              {pins.length ? "编辑引脚" : "无引脚表"}
            </button>
          )}
        </span>
      </div>

      {error && <div className="border-b border-line/70 bg-red-50 px-2.5 py-1.5 text-[10.5px] leading-relaxed text-red-700">{error}</div>}
      {info && <div className="border-b border-line/70 bg-emerald-50/70 px-2.5 py-1.5 text-[10.5px] leading-relaxed text-emerald-900">{info}</div>}

      {pins.length === 0 ? (
        <div className="px-2.5 py-3 text-[10.5px] text-muted">该元件暂无官方原理图引脚表（可从 JLCPCB 同步带官方符号的元件）。</div>
      ) : editing ? (
        <div className="scroll-slim max-h-[220px] overflow-auto p-2">
          <div className="mb-1 grid grid-cols-[64px_minmax(0,1fr)_22px] gap-1.5 px-1 text-[9.5px] text-muted">
            <span>焊盘编号</span>
            <span>引脚名称（大写的电源/信号名可被设计流程识别）</span>
            <span />
          </div>
          <div className="space-y-1">
            {rows.map((r, i) => {
              const bad = r.number.trim() !== "" && !padNums.has(r.number.trim());
              return (
                <div key={i} className="grid grid-cols-[64px_minmax(0,1fr)_22px] items-center gap-1.5">
                  <input
                    value={r.number}
                    onChange={(e) => setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, number: e.target.value } : x)))}
                    aria-label={`第 ${i + 1} 脚编号`}
                    className={`h-6 rounded-md border bg-surface px-1.5 font-mono text-[10px] outline-none focus:border-accent/60 ${bad ? "border-red-400 text-red-700" : "border-line text-ink"}`}
                  />
                  <input
                    value={r.name}
                    onChange={(e) => setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, name: e.target.value } : x)))}
                    aria-label={`第 ${i + 1} 脚名称`}
                    className="h-6 rounded-md border border-line bg-surface px-1.5 text-[10px] text-ink outline-none focus:border-accent/60"
                  />
                  <button
                    type="button"
                    onClick={() => setRows((prev) => prev.filter((_, idx) => idx !== i))}
                    aria-label={`删除第 ${i + 1} 脚`}
                    className="h-6 rounded-md text-[11px] text-muted transition hover:bg-red-50 hover:text-red-600"
                  >
                    ×
                  </button>
                </div>
              );
            })}
          </div>
          <div className="mt-1.5 flex items-center justify-between px-1 text-[9.5px] text-muted">
            <span>编号必须是封装中存在的焊盘（{padNums.size} 个可选）；红色表示该焊盘不存在。</span>
            <button
              type="button"
              onClick={() => setRows((prev) => [...prev, { number: "", name: "" }])}
              className="shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 font-medium text-ink-soft hover:border-accent/50"
            >
              + 添加一行
            </button>
          </div>
        </div>
      ) : (
        <div className="scroll-slim max-h-[150px] overflow-auto p-2">
          <div className="flex flex-wrap gap-1">
            {pins.slice(0, 80).map((p, i) => (
              <span key={`${p.number}-${i}`} className="inline-flex items-center gap-1 rounded-md border border-line bg-paper/60 px-1.5 py-0.5 text-[9.5px]">
                <b className="font-mono text-ink">{p.number}</b>
                <span className="max-w-[110px] truncate text-ink-soft" title={p.name}>{p.name}</span>
              </span>
            ))}
            {pins.length > 80 && <span className="px-1 py-0.5 text-[9.5px] text-muted">… 共 {pins.length} 脚</span>}
          </div>
        </div>
      )}
    </div>
  );
}
