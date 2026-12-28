import { useCallback, useEffect, useMemo, useState } from "react";

import { cn } from "@/lib/utils";

import {
  studioApi,
  type CustomFootprint,
  type CustomPad,
  type CustomFootprintSummary,
  type FootprintTemplateDef,
  type StudioProject,
} from "./studioApi";
import { Badge, SectionLabel } from "./ui";

export interface CustomFootprintPanelProps {
  project: StudioProject | null;
  gateBlocked: boolean;
  routeStrategy?: string;
  routeChamfer?: boolean;
  onApplied: (proj: StudioProject) => void;
}

interface LocalDfm {
  bboxW: number;
  bboxH: number;
  overlaps: number;
  minGap: number | null;
  minRing: number | null;
  warnings: string[];
}

function computeLocalDfm(pads: CustomPad[]): LocalDfm {
  if (!pads.length) return { bboxW: 0, bboxH: 0, overlaps: 0, minGap: null, minRing: null, warnings: ["封装至少需要一个焊盘"] };
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  let minRing = Infinity;
  for (const p of pads) {
    x0 = Math.min(x0, p.x - p.w / 2);
    x1 = Math.max(x1, p.x + p.w / 2);
    y0 = Math.min(y0, p.y - p.h / 2);
    y1 = Math.max(y1, p.y + p.h / 2);
    const drill = Number(p.drill || 0);
    if (drill > 0) {
      minRing = Math.min(minRing, (Math.min(p.w, p.h) - drill) / 2);
      if (drill >= Math.min(p.w, p.h)) minRing = -1;
    }
  }
  let overlaps = 0;
  let minGap = Infinity;
  for (let i = 0; i < pads.length; i++) {
    for (let j = i + 1; j < pads.length; j++) {
      const a = pads[i], b = pads[j];
      const dx = Math.abs(a.x - b.x) - (a.w + b.w) / 2;
      const dy = Math.abs(a.y - b.y) - (a.h + b.h) / 2;
      const gap = Math.max(dx, dy);
      minGap = Math.min(minGap, gap);
      if (dx < 0 && dy < 0) overlaps += 1;
    }
  }
  const warnings: string[] = [];
  if (overlaps > 0) warnings.push(`${overlaps} 对焊盘存在重叠`);
  if (minRing !== Infinity && minRing < 0.15) warnings.push(`最小金属环宽度 ${minRing.toFixed(3)} mm 偏小（建议 ≥ 0.15 mm）`);
  if (minGap < 0.1 && overlaps === 0) warnings.push(`最小焊盘间距 ${minGap.toFixed(3)} mm 偏小（建议 ≥ 0.1 mm）`);
  return {
    bboxW: +(x1 - x0).toFixed(3),
    bboxH: +(y1 - y0).toFixed(3),
    overlaps,
    minGap: Number.isFinite(minGap) ? +minGap.toFixed(3) : null,
    minRing: minRing !== Infinity ? +minRing.toFixed(3) : null,
    warnings,
  };
}

function downloadText(filename: string, content: string, mime = "text/plain;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function FootprintSvg({ footprint, selected, onSelect }: { footprint: CustomFootprint; selected: string | null; onSelect: (num: string) => void }) {
  const pads = footprint.pads || [];
  const dfm = useMemo(() => computeLocalDfm(pads), [pads]);
  const margin = Math.max(2, Math.max(dfm.bboxW, dfm.bboxH) * 0.15);
  const halfW = Math.max(dfm.bboxW / 2, 3) + margin;
  const halfH = Math.max(dfm.bboxH / 2, 3) + margin;
  const bodyW = Number(footprint.body?.w || 0);
  const bodyD = Number(footprint.body?.d || 0);
  const bodyCx = Number(footprint.body?.cx || 0);
  const bodyCy = Number(footprint.body?.cy || 0);
  const labelSize = Math.max(0.6, Math.min(1.6, Math.max(dfm.bboxW, dfm.bboxH) / 28));

  return (
    <svg
      viewBox={`${-halfW} ${-halfH} ${halfW * 2} ${halfH * 2}`}
      className="h-72 w-full rounded-xl border border-line/80 bg-[#111a16]"
      data-testid="custom-footprint-svg"
      aria-label="自定义封装预览"
    >
      {/* grid */}
      <g stroke="#1f2d26" strokeWidth={Math.max(0.05, halfW / 180)}>
        {Array.from({ length: 21 }, (_, i) => (i - 10) * (halfW / 10)).map((v) => (
          <g key={v}>
            <line x1={v} y1={-halfH} x2={v} y2={halfH} />
            <line x1={-halfW} y1={(iOf(v, halfW, halfH))} x2={halfW} y2={(iOf(v, halfW, halfH))} />
          </g>
        ))}
      </g>
      {bodyW > 0 && bodyD > 0 && (
        <rect
          x={bodyCx - bodyW / 2}
          y={bodyCy - bodyD / 2}
          width={bodyW}
          height={bodyD}
          rx={Math.min(bodyW, bodyD) * 0.06}
          fill={footprint.body?.color || "#374151"}
          fillOpacity={0.45}
          stroke="#94a3b8"
          strokeOpacity={0.6}
          strokeDasharray="0.5 0.4"
        />
      )}
      <line x1={-halfW * 0.2} y1={0} x2={halfW * 0.2} y2={0} stroke="#3f5247" strokeWidth={halfW / 160} />
      <line x1={0} y1={-halfH * 0.2} x2={0} y2={halfH * 0.2} stroke="#3f5247" strokeWidth={halfH / 160} />
      {pads.map((p, idx) => {
        const isSel = selected === p.num;
        const isFirst = String(p.num) === "1" || idx === 0;
        const fill = p.drill ? "#eab308" : p.layer === "bottom" ? "#60a5fa" : "#34d399";
        const rx = p.shape === "oval" || p.shape === "ellipse" ? Math.min(p.w, p.h) / 2 : p.shape === "roundrect" ? Math.min(p.w, p.h) * 0.25 : 0;
        const common = {
          fill,
          fillOpacity: isSel ? 1 : 0.86,
          stroke: isSel ? "#ffffff" : isFirst ? "#f87171" : "#0b1310",
          strokeWidth: (isSel ? 3.2 : isFirst ? 2.2 : 1.2) * (labelSize / 1.2),
        };
        return (
          <g key={`${p.num}-${idx}`} onClick={() => onSelect(p.num)} className="cursor-pointer">
            {p.shape === "oval" || p.shape === "ellipse" || p.shape === "circle" ? (
              <ellipse cx={p.x} cy={p.y} rx={p.w / 2} ry={p.h / 2} {...common} />
            ) : (
              <rect x={p.x - p.w / 2} y={p.y - p.h / 2} width={p.w} height={p.h} rx={rx} {...common} />
            )}
            {Number(p.drill) > 0 && (
              <circle cx={p.x} cy={p.y} r={Number(p.drill) / 2} fill="#0b1310" stroke="#cbd5e1" strokeWidth={halfW / 260} />
            )}
            <text x={p.x} y={p.y - p.h / 2 - labelSize * 0.5} textAnchor="middle" fontSize={labelSize} fill={isSel ? "#ffffff" : "#cbd5e1"} fontFamily="monospace">
              {p.num}{p.label ? ` ${p.label}` : ""}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function iOf(v: number, halfW: number, halfH: number) {
  return (v / halfW) * halfH;
}

const DEFAULT_FP: CustomFootprint = {
  name: "MY_0603_CUSTOM",
  source: "custom",
  body: { type: "chip", w: 1.6, d: 0.8, h: 0.45, color: "#374151", cx: 0, cy: 0 },
  pads: [
    { num: "1", label: "IN", x: -0.85, y: 0, w: 0.95, h: 1.0, shape: "rect", layer: "top", drill: 0 },
    { num: "2", label: "OUT", x: 0.85, y: 0, w: 0.95, h: 1.0, shape: "rect", layer: "top", drill: 0 },
  ],
};

export function CustomFootprintPanel({ project, gateBlocked, routeStrategy, routeChamfer, onApplied }: CustomFootprintPanelProps) {
  const [footprint, setFootprint] = useState<CustomFootprint>(DEFAULT_FP);
  const [nameInput, setNameInput] = useState(DEFAULT_FP.name);
  const [description, setDescription] = useState("");
  const [customList, setCustomList] = useState<CustomFootprintSummary[]>([]);
  const [templates, setTemplates] = useState<FootprintTemplateDef[]>([]);
  const [builtinTemplates, setBuiltinTemplates] = useState<string[]>([]);
  const [templateKind, setTemplateKind] = useState("qfp");
  const [paramsText, setParamsText] = useState(JSON.stringify({ pins: 48, pitch: 0.5, body: 7.0, lead_w: 0.3, lead_l: 1.4, ep: false, ep_size: 3.5 }, null, 2));
  const [selectedPad, setSelectedPad] = useState<string | null>(null);
  const [applyRef, setApplyRef] = useState("");
  const [applyByName, setApplyByName] = useState(false);
  const [reroute, setReroute] = useState(true);
  const [pinMapCsv, setPinMapCsv] = useState("ref,pad,net,label");
  const [pinMapMode, setPinMapMode] = useState<"move" | "strict">("move");
  const [pinMapReroute, setPinMapReroute] = useState(true);
  const [importFormat, setImportFormat] = useState<"kicad" | "json">("kicad");
  const [importText, setImportText] = useState("");
  const [importName, setImportName] = useState("");
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState<{ tone: "ok" | "err" | "info"; text: string } | null>(null);
  const [lastApplyInfo, setLastApplyInfo] = useState<string>("");

  const refreshIndex = useCallback(async () => {
    try {
      const idx = await studioApi.listFootprints();
      setCustomList(idx.custom || []);
      setTemplates(idx.templates?.parametric || []);
      setBuiltinTemplates(idx.templates?.builtin || []);
      return idx.templates?.parametric || [];
    } catch {
      return [];
    }
  }, []);

  useEffect(() => {
    void refreshIndex().then((defs) => {
      if (defs.length && !defs.some((d) => d.kind === templateKind)) setTemplateKind(defs[0].kind);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshIndex]);

  useEffect(() => {
    const comps = (project?.design?.components || []) as { ref?: string; mpn?: string }[];
    if (comps.length && !comps.some((c) => c.ref === applyRef)) {
      const mcu = comps.find((c) => !/^([RC]|LED)/i.test(String(c.ref))) || comps[0];
      setApplyRef(String(mcu.ref || ""));
    }
  }, [project, applyRef]);

  const components = useMemo(() => ((project?.design?.components || []) as { ref: string; value?: string; mpn?: string; package?: string }[]), [project]);
  const dfm = useMemo(() => computeLocalDfm(footprint.pads || []), [footprint.pads]);

  const updatePadField = (idx: number, key: keyof CustomPad, raw: string) => {
    setFootprint((prev) => {
      const pads = prev.pads.map((p, i) => {
        if (i !== idx) return p;
        if (key === "num" || key === "label" || key === "shape" || key === "layer") {
          const next = { ...p, [key]: raw };
          if (key === "shape" && raw === "circle") {
            next.h = p.w;
          }
          return next;
        }
        const n = Number(raw);
        const next = { ...p, [key]: Number.isFinite(n) ? n : 0 };
        if (key === "w" && p.shape === "circle") next.h = next.w;
        if (key === "drill" && next.drill && next.drill > 0) next.layer = "multi";
        if (key === "drill" && (!next.drill || next.drill === 0) && next.layer === "multi") next.layer = "top";
        return next;
      });
      return { ...prev, pads };
    });
  };

  const addPad = () => {
    setFootprint((prev) => {
      const nextNum = String(prev.pads.reduce((acc, p) => Math.max(acc, Number(p.num) || 0), 0) + 1);
      const next = { num: nextNum, label: "", x: 0, y: 0, w: 1, h: 1, shape: "rect", layer: "top", drill: 0 };
      return { ...prev, pads: [...prev.pads, next] };
    });
  };

  const removePad = (idx: number) => {
    setFootprint((prev) => ({ ...prev, pads: prev.pads.filter((_, i) => i !== idx) }));
  };

  const loadTemplateKind = (kind: string) => {
    setTemplateKind(kind);
    const def = templates.find((t) => t.kind === kind);
    if (def) setParamsText(JSON.stringify(def.params, null, 2));
  };

  const runGuarded = async (label: string, fn: () => Promise<void>) => {
    if (gateBlocked) {
      setMessage({ tone: "err", text: "未配置 API Key：封装生成 / 保存 / 导入 / 应用到工程已被锁定（403 api_key_required）。" });
      return;
    }
    setBusy(label);
    setMessage(null);
    try {
      await fn();
    } catch (e) {
      setMessage({ tone: "err", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy("");
    }
  };

  const genTemplate = () =>
    runGuarded("template", async () => {
      const params = JSON.parse(paramsText || "{}") as Record<string, unknown>;
      const fpName = nameInput.trim() || undefined;
      const res = await studioApi.footprintFromTemplate(templateKind, params, fpName, false);
      setFootprint(res.footprint);
      setNameInput(res.footprint.name);
      setMessage({ tone: "ok", text: `已按参数模板生成 ${res.footprint.name}（${res.footprint.pads.length} 个焊盘），可直接编辑焊盘或保存。` });
    });

  const saveToLibrary = () =>
    runGuarded("save", async () => {
      const nm = nameInput.trim();
      if (!nm) throw new Error("请填写封装名称");
      const res = await studioApi.saveFootprint(nm, { ...footprint, name: nm }, description, true);
      setFootprint(res.footprint);
      await refreshIndex();
      setMessage({ tone: "ok", text: `封装「${res.name}」已保存到自定义封装库（${res.pad_count} 个焊盘）。` });
    });

  const exportAs = (format: "kicad" | "json") =>
    runGuarded(`export-${format}`, async () => {
      const res = await studioApi.exportFootprint({ format, footprint: { ...footprint, name: nameInput.trim() || footprint.name } });
      downloadText(res.filename, res.content, format === "json" ? "application/json" : "text/plain;charset=utf-8");
      setMessage({ tone: "ok", text: `已导出 ${res.filename}` });
    });

  const importFile = (save: boolean) =>
    runGuarded(`import-${save ? "save" : "preview"}`, async () => {
      const res = await studioApi.importFootprint({
        format: importFormat,
        text: importText,
        name: importName.trim() || null,
        save,
        overwrite: true,
      });
      setFootprint(res.footprint);
      setNameInput(res.footprint.name);
      if (save) await refreshIndex();
      setMessage({ tone: "ok", text: `${save ? "导入并保存" : "解析"}成功：${res.name}（${res.pad_count} 焊盘）` });
    });

  const applyToProject = () =>
    runGuarded("apply", async () => {
      if (!project) throw new Error("请先生成一个 PCB 工程再应用自定义封装");
      if (!applyRef) throw new Error("请选择要替换封装的元件位号");
      const body: Record<string, unknown> = {
        ref: applyRef,
        reroute,
        strategy: routeStrategy || null,
        chamfer: routeChamfer ?? null,
      };
      if (applyByName) {
        body.name = nameInput.trim() || footprint.name;
      } else {
        body.footprint = { ...footprint, name: nameInput.trim() || footprint.name };
      }
      const out = await studioApi.applyFootprint(project.id, body as never);
      const fr = (out.footprint_result || {}) as Record<string, unknown>;
      setLastApplyInfo(
        `${applyRef} → ${String(fr.footprint || footprint.name)}：保留网络映射 ${String(fr.mapped ?? "?")} 个焊盘，丢失连接 ${Array.isArray(fr.dropped) ? fr.dropped.length : 0} 个${out.drc && typeof out.drc.violation_count === "number" ? `，DRC 违规 ${out.drc.violation_count}` : ""}`,
      );
      onApplied(out);
      setMessage({ tone: "ok", text: "自定义封装已应用到当前工程，网络映射、几何、DRC 与 3D 已更新。" });
    });

  const importPinMap = () =>
    runGuarded("pinmap", async () => {
      if (!project) throw new Error("请先生成一个 PCB 工程再导入引脚映射");
      const items: string | Record<string, unknown>[] = pinMapCsv.trim().startsWith("[") ? JSON.parse(pinMapCsv) : pinMapCsv;
      const out = await studioApi.importPinMap(project.id, {
        items,
        mode: pinMapMode,
        reroute: pinMapReroute,
        strategy: routeStrategy || null,
        chamfer: routeChamfer ?? null,
      });
      const pr = (out.pin_map_result || {}) as Record<string, unknown>;
      setLastApplyInfo(`批量引脚映射：导入 ${String(pr.imported ?? 0)} 项，跳过 ${String(pr.skipped ?? 0)} 项（${String(pr.mode || pinMapMode)} 模式）`);
      onApplied(out);
      setMessage({ tone: "ok", text: "批量引脚映射已导入（支持网络改接、新建网络与自定义引脚名）。" });
    });

  const btnCls = "inline-flex h-8 items-center justify-center rounded-lg border border-line bg-surface px-3 text-xs font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark disabled:cursor-not-allowed disabled:opacity-45";
  const primaryCls = "inline-flex h-8 items-center justify-center rounded-lg bg-accent px-3.5 text-xs font-semibold text-panel transition hover:brightness-95 disabled:cursor-not-allowed disabled:opacity-45";
  const inputCls = "h-8 w-full rounded-lg border border-line bg-surface px-2 font-mono text-xs text-ink outline-none focus:border-accent/60";

  return (
    <div className="flex flex-col gap-3" data-testid="custom-footprint-panel">
      {gateBlocked && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          🔒 未配置 API Key：模板参数化生成、封装保存 / 删除、KiCad 导入导出与「应用到工程」已被锁定；你仍可离线浏览模板参数、编辑焊盘表格并实时预览封装几何与 DFM 检查。
        </div>
      )}
      {message && (
        <div
          className={cn(
            "rounded-xl border px-3 py-2 text-xs",
            message.tone === "ok" && "border-emerald-300 bg-emerald-50 text-emerald-800",
            message.tone === "err" && "border-red-300 bg-red-50 text-red-700",
            message.tone === "info" && "border-line bg-surface text-ink-soft",
          )}
          data-testid="footprint-message"
        >
          {message.text}
        </div>
      )}

      <div className="grid gap-3 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
        {/* Left: library + templates */}
        <div className="flex flex-col gap-3">
          <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
            <SectionLabel>参数化封装模板（12 种）</SectionLabel>
            <div className="mt-2 grid grid-cols-[minmax(0,1fr)_auto] gap-2">
              <select aria-label="参数模板类型" className={inputCls} value={templateKind} onChange={(e) => loadTemplateKind(e.target.value)}>
                {templates.map((t) => (
                  <option key={t.kind} value={t.kind}>{t.title} ({t.kind})</option>
                ))}
                {builtinTemplates.map((b) => (
                  <option key={b} value={b}>{b}（内置）</option>
                ))}
              </select>
              <button type="button" className={btnCls} disabled={gateBlocked || !!busy} onClick={() => void genTemplate()}>
                {busy === "template" ? "生成中…" : "生成预览"}
              </button>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-muted">
              {templates.find((t) => t.kind === templateKind)?.notes || "内置参数化模板：按下方 JSON 参数生成标准封装。"}
            </p>
            <textarea
              aria-label="模板参数 JSON"
              className="mt-2 h-36 w-full rounded-lg border border-line bg-surface p-2 font-mono text-[11px] text-ink outline-none focus:border-accent/60"
              value={paramsText}
              onChange={(e) => setParamsText(e.target.value)}
            />
          </section>

          <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
            <div className="flex items-center justify-between">
              <SectionLabel>自定义封装库（{customList.length}）</SectionLabel>
              <button type="button" className="text-[11px] text-accent-dark underline" onClick={() => void refreshIndex()}>刷新</button>
            </div>
            {customList.length === 0 ? (
              <p className="mt-2 text-xs text-muted">尚未保存自定义封装。编辑右侧焊盘后点击「保存到库」。</p>
            ) : (
              <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto">
                {customList.map((item) => (
                  <li key={item.name} className="flex items-center gap-2 rounded-lg border border-line/70 bg-paper/60 px-2 py-1.5 text-xs">
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-left font-mono text-ink hover:text-accent-dark"
                      onClick={() => {
                        const fp = item.footprint;
                        setFootprint(fp);
                        setNameInput(fp.name);
                        setDescription(item.description || "");
                        setMessage({ tone: "info", text: `已载入封装「${fp.name}」` });
                      }}
                    >
                      <span className="font-semibold">{item.name}</span>
                      <span className="ml-2 text-muted">{item.pad_count} 脚 · {item.width_mm}×{item.height_mm}mm</span>
                    </button>
                    <button
                      type="button"
                      disabled={gateBlocked || !!busy}
                      className="rounded border border-line px-1.5 py-0.5 text-[10px] text-muted hover:border-red-300 hover:text-red-600 disabled:opacity-40"
                      onClick={() =>
                        void runGuarded("delete", async () => {
                          await studioApi.deleteFootprint(item.name);
                          await refreshIndex();
                          setMessage({ tone: "ok", text: `已删除封装 ${item.name}` });
                        })
                      }
                    >
                      删
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
            <SectionLabel>KiCad / JSON 导入导出</SectionLabel>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <select aria-label="导入格式" className={cn(inputCls, "w-28")} value={importFormat} onChange={(e) => setImportFormat(e.target.value as "kicad" | "json")}>
                <option value="kicad">.kicad_mod</option>
                <option value="json">JSON</option>
              </select>
              <input aria-label="导入封装名称" className={cn(inputCls, "min-w-0 flex-1")} placeholder="可选：重命名封装" value={importName} onChange={(e) => setImportName(e.target.value)} />
            </div>
            <textarea
              aria-label="KiCad 或 JSON 封装文本"
              placeholder={'(footprint "MyFP" (pad "1" smd rect (at 0 0) (size 1.2 1.2) (layers "F.Cu" "F.Paste" "F.Mask")))'}
              className="mt-2 h-28 w-full rounded-lg border border-line bg-surface p-2 font-mono text-[10.5px] text-ink outline-none focus:border-accent/60"
              value={importText}
              onChange={(e) => setImportText(e.target.value)}
            />
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" className={btnCls} disabled={gateBlocked || !!busy || !importText.trim()} onClick={() => void importFile(false)}>解析预览</button>
              <button type="button" className={btnCls} disabled={gateBlocked || !!busy || !importText.trim()} onClick={() => void importFile(true)}>导入并保存</button>
              <span className="mx-1 h-6 w-px bg-line" />
              <button type="button" className={btnCls} disabled={gateBlocked || !!busy} onClick={() => void exportAs("kicad")}>导出 KiCad</button>
              <button type="button" className={btnCls} disabled={gateBlocked || !!busy} onClick={() => void exportAs("json")}>导出 JSON</button>
            </div>
          </section>
        </div>

        {/* Right: editor + SVG preview */}
        <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
          <div className="flex flex-wrap items-end gap-2">
            <label className="flex flex-col gap-1 text-[11px] text-muted">
              封装名称
              <input aria-label="封装名称" className={cn(inputCls, "w-56")} value={nameInput} onChange={(e) => setNameInput(e.target.value)} />
            </label>
            <label className="flex min-w-[160px] flex-1 flex-col gap-1 text-[11px] text-muted">
              描述（可选）
              <input aria-label="封装描述" className={cn(inputCls, "font-sans")} value={description} onChange={(e) => setDescription(e.target.value)} />
            </label>
            <button type="button" className={primaryCls} disabled={gateBlocked || !!busy} onClick={() => void saveToLibrary()}>
              {busy === "save" ? "保存中…" : "保存到库"}
            </button>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
            <Badge tone={footprint.pads.length > 0 ? "ok" : "err"}>{footprint.pads.length} 焊盘</Badge>
            <Badge tone="info">{dfm.bboxW} × {dfm.bboxH} mm</Badge>
            <Badge tone={dfm.overlaps > 0 ? "err" : "ok"}>重叠 {dfm.overlaps}</Badge>
            {dfm.minRing !== null && <Badge tone={dfm.minRing >= 0.15 ? "ok" : "warn"}>最小金属环 {dfm.minRing} mm</Badge>}
            {dfm.minGap !== null && <Badge tone={dfm.minGap >= 0.1 ? "ok" : "warn"}>最小间距 {dfm.minGap} mm</Badge>}
            {dfm.warnings.map((w) => <span key={w} className="text-amber-700">{w}</span>)}
          </div>

          <div className="mt-2.5">
            <FootprintSvg footprint={footprint} selected={selectedPad} onSelect={setSelectedPad} />
          </div>

          <div className="mt-3 max-h-[380px] overflow-auto rounded-xl border border-line/70">
            <table className="w-full min-w-[860px] border-collapse text-left font-mono text-[11px]">
              <thead className="sticky top-0 bg-paper text-muted">
                <tr className="border-b border-line">
                  <th className="px-2 py-1.5">脚号</th>
                  <th className="px-2 py-1.5">引脚名 label</th>
                  <th className="px-2 py-1.5">X mm</th>
                  <th className="px-2 py-1.5">Y mm</th>
                  <th className="px-2 py-1.5">W mm</th>
                  <th className="px-2 py-1.5">H mm</th>
                  <th className="px-2 py-1.5">形状</th>
                  <th className="px-2 py-1.5">层</th>
                  <th className="px-2 py-1.5">钻孔 mm</th>
                  <th className="px-2 py-1.5">操作</th>
                </tr>
              </thead>
              <tbody>
                {footprint.pads.map((p, idx) => (
                  <tr
                    key={idx}
                    className={cn("border-b border-line/50", selectedPad === p.num ? "bg-accent-soft/50" : "bg-surface")}
                    onClick={() => setSelectedPad(p.num)}
                  >
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} 编号`} className={cn(inputCls, "w-16")} value={p.num} onChange={(e) => updatePadField(idx, "num", e.target.value)} /></td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} 引脚名`} className={cn(inputCls, "w-24")} placeholder="例如 SCK" value={p.label || ""} onChange={(e) => updatePadField(idx, "label", e.target.value)} /></td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} X`} type="number" step="0.05" className={cn(inputCls, "w-20")} value={p.x} onChange={(e) => updatePadField(idx, "x", e.target.value)} /></td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} Y`} type="number" step="0.05" className={cn(inputCls, "w-20")} value={p.y} onChange={(e) => updatePadField(idx, "y", e.target.value)} /></td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} 宽`} type="number" step="0.05" className={cn(inputCls, "w-20")} value={p.w} onChange={(e) => updatePadField(idx, "w", e.target.value)} /></td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} 高`} type="number" step="0.05" className={cn(inputCls, "w-20")} value={p.h} onChange={(e) => updatePadField(idx, "h", e.target.value)} /></td>
                    <td className="px-1.5 py-1">
                      <select aria-label={`焊盘 ${p.num} 形状`} className={cn(inputCls, "w-24")} value={p.shape} onChange={(e) => updatePadField(idx, "shape", e.target.value)}>
                        {["rect", "oval", "ellipse", "roundrect", "circle"].map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    </td>
                    <td className="px-1.5 py-1">
                      <select aria-label={`焊盘 ${p.num} 层`} className={cn(inputCls, "w-24")} value={p.layer} onChange={(e) => updatePadField(idx, "layer", e.target.value)}>
                        {["top", "bottom", "multi"].map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    </td>
                    <td className="px-1.5 py-1"><input aria-label={`焊盘 ${p.num} 钻孔`} type="number" step="0.1" className={cn(inputCls, "w-20")} value={p.drill ?? 0} onChange={(e) => updatePadField(idx, "drill", e.target.value)} /></td>
                    <td className="px-1.5 py-1">
                      <button type="button" className="rounded border border-line px-2 py-1 text-[10px] text-red-600 hover:bg-red-50" onClick={(e) => { e.stopPropagation(); removePad(idx); }}>删除</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" className={btnCls} onClick={addPad}>+ 添加焊盘</button>
            <span className="text-[11px] text-muted">提示：焊盘填写「引脚名 label」（如 SCK / CS / VCC）后，替换封装时除了按脚号匹配，还会按引脚名自动匹配原网络，减少丢网。</span>
          </div>
        </section>
      </div>

      {/* Apply to board + pin map */}
      <div className="grid gap-3 lg:grid-cols-2">
        <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
          <SectionLabel>应用封装到当前工程</SectionLabel>
          {!project ? (
            <p className="mt-2 text-xs text-muted">当前还没有生成 PCB 工程。生成工程后，可将这里编辑的封装直接替换到任意元件并自动重映射网络。</p>
          ) : (
            <>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs text-muted">
                  目标元件位号（{components.length} 个元件）
                  <select aria-label="目标元件位号" className={inputCls} value={applyRef} onChange={(e) => setApplyRef(e.target.value)}>
                    {components.map((c) => (
                      <option key={c.ref} value={c.ref}>{c.ref} · {c.value || c.mpn || c.package || ""}</option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1 text-xs text-muted">
                  封装来源
                  <select aria-label="封装来源" className={cn(inputCls, "font-sans")} value={applyByName ? "saved" : "inline"} onChange={(e) => setApplyByName(e.target.value === "saved")}>
                    <option value="inline">使用右侧当前编辑器中的封装</option>
                    <option value="saved">按名称使用库中已保存封装（{nameInput}）</option>
                  </select>
                </label>
              </div>
              <label className="mt-2.5 flex items-center gap-2 text-xs text-ink-soft">
                <input type="checkbox" checked={reroute} onChange={(e) => setReroute(e.target.checked)} />
                应用后自动重新布线（reroute）并更新 DRC / 3D 模型
              </label>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <button type="button" className={primaryCls} disabled={gateBlocked || !!busy || !applyRef} onClick={() => void applyToProject()}>
                  {busy === "apply" ? "应用中…" : "应用到当前工程"}
                </button>
                <span className="text-[11px] text-muted">网络映射顺序：先按焊盘号匹配 → 再按 label / 原引脚名匹配。</span>
              </div>
            </>
          )}
          {lastApplyInfo && <p className="mt-2 rounded-lg bg-paper px-2.5 py-1.5 text-xs text-ink-soft" data-testid="last-apply-info">{lastApplyInfo}</p>}
        </section>

        <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
          <SectionLabel>批量引脚映射导入（改网络 + 改引脚名）</SectionLabel>
          <textarea
            aria-label="批量引脚映射 CSV"
            className="mt-2 h-28 w-full rounded-lg border border-line bg-surface p-2 font-mono text-[11px] text-ink outline-none focus:border-accent/60"
            placeholder={"ref,pad,net,label\nU1,1,SPI_SCK,SCK\nU1,2,SPI_MOSI,MOSI\nU1,3,,CS_LABEL_ONLY"}
            value={pinMapCsv}
            onChange={(e) => setPinMapCsv(e.target.value)}
          />
          <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-ink-soft">
            <select aria-label="引脚映射模式" className={cn(inputCls, "w-44 font-sans")} value={pinMapMode} onChange={(e) => setPinMapMode(e.target.value as "move" | "strict")}>
              <option value="move">move：直接改接到新网络</option>
              <option value="strict">strict：焊盘已有网络时跳过</option>
            </select>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={pinMapReroute} onChange={(e) => setPinMapReroute(e.target.checked)} />
              导入后重新布线
            </label>
            <button type="button" className={primaryCls} disabled={gateBlocked || !!busy || !project} onClick={() => void importPinMap()}>
              {busy === "pinmap" ? "导入中…" : "批量导入引脚映射"}
            </button>
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-muted">
            CSV 列：<code className="font-mono">ref, pad, net, label</code>（net 留空则只修改引脚名 label；也支持 JSON 对象数组 <code className="font-mono">[{`{"ref":"U1","pad":"1","net":"VCC"}`}]</code>）。修改后网表、走线、DRC 与 3D 同步重建。
          </p>
        </section>
      </div>
    </div>
  );
}

export default CustomFootprintPanel;
