import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import {
  labApi,
  isApiKeyGateError,
  type AgentConfigResponse,
  type BoardItem,
  type ExperimentResult,
  type ImageItem,
  type MultiAgentRun,
  type OverviewResponse,
} from "./labApi";

const CARD = "rounded-xl border border-[#1f2d25] bg-[#0f1612]";
const INPUT = "rounded-lg border border-[#28382e] bg-[#0a0f0c] px-3 py-2 text-xs text-[#e8efe9] outline-none focus:border-[#c9f25c]";
const BTN = "rounded-lg bg-[#c9f25c] px-3.5 py-2 text-xs font-semibold text-[#0b0e0c] transition hover:bg-[#d8ff70] disabled:cursor-not-allowed disabled:opacity-40";
const BTN_GHOST = "rounded-lg border border-[#2d3f34] bg-[#141e18] px-3 py-1.5 text-xs text-[#dfe9e3] transition hover:border-[#c9f25c] hover:text-[#c9f25c] disabled:opacity-40";

type LabTab = "sim" | "multi" | "keys" | "explore" | "hdl";

const TABS: { id: LabTab; label: string; badge?: string }[] = [
  { id: "sim", label: "整板实验仿真 + 3D / 嘉立创", badge: "14 项" },
  { id: "multi", label: "多智能体协作 DAG", badge: "11 Agent" },
  { id: "keys", label: "API Key 配置（共用/独立）" },
  { id: "explore", label: "进化+RL 探索与因果回滚" },
  { id: "hdl", label: "HDL/MAGE · 专家技能 · HIL" },
];

interface WfSeries { name: string; x: number[]; y: number[] }
interface WaveformShape {
  title?: string;
  x_label?: string;
  y_label?: string;
  series?: WfSeries[];
  ref_line?: { name: string; y: number };
}

function shortJson(v: unknown, limit = 4000): string {
  const s = JSON.stringify(v, null, 2);
  return s.length > limit ? s.slice(0, limit) + "\n…（已截断，可点击下载完整 JSON 产物）" : s;
}

function VerdictBadge({ v }: { v: string }) {
  const map: Record<string, string> = {
    pass: "border-[#2c5a45] bg-[#10281f] text-[#7ce8b4]",
    warn: "border-[#6b5522] bg-[#231d0d] text-[#f3d48a]",
    fail: "border-[#6b2d2a] bg-[#271211] text-[#ff8b82]",
    error: "border-[#6b2d2a] bg-[#271211] text-[#ff8b82]",
    info: "border-[#2d3f34] bg-[#141e18] text-[#b9c7bf]",
    done: "border-[#2c5a45] bg-[#10281f] text-[#7ce8b4]",
    running: "border-[#6b5522] bg-[#231d0d] text-[#f3d48a]",
    pending: "border-[#2d3f34] bg-[#141e18] text-[#8a9a91]",
  };
  return <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${map[v] || map.info}`}>{v}</span>;
}

function WaveformChart({ wf }: { wf: WaveformShape }) {
  const series = (wf.series || []).filter((s) => (s.x || []).length > 1 && (s.y || []).length > 1);
  if (!series.length) return null;
  const W = 640;
  const H = 190;
  const padL = 56;
  const padR = 16;
  const padT = 16;
  const padB = 30;
  const allX = series.flatMap((s) => s.x);
  const allY = series.flatMap((s) => s.y);
  if (wf.ref_line) allY.push(wf.ref_line.y);
  let minX = Math.min(...allX);
  let maxX = Math.max(...allX);
  let minY = Math.min(...allY);
  let maxY = Math.max(...allY);
  if (maxX === minX) maxX = minX + 1;
  if (maxY === minY) maxY = minY + 1;
  const mY = (maxY - minY) * 0.08;
  minY -= mY;
  maxY += mY;
  const sx = (x: number) => padL + ((x - minX) / (maxX - minX)) * (W - padL - padR);
  const sy = (y: number) => padT + (1 - (y - minY) / (maxY - minY)) * (H - padT - padB);
  const colors = ["#c9f25c", "#7ce8b4", "#7cc4ff", "#ff8b82"];
  return (
    <div className="mt-3 rounded-lg border border-[#1d2a23] bg-[#0b110e] p-2.5">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-[#9fb0a6]">
        <span className="text-[#dfe9e3]">{wf.title || "仿真波形"}</span>
        <span>{wf.x_label || "X"} / {wf.y_label || "Y"}</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
        {[0, 0.25, 0.5, 0.75, 1].map((f) => {
          const yy = padT + f * (H - padT - padB);
          const val = maxY - f * (maxY - minY);
          return (
            <g key={f}>
              <line x1={padL} x2={W - padR} y1={yy} y2={yy} stroke="#1b2820" strokeWidth="1" />
              <text x={4} y={yy + 3} fill="#6f8077" fontSize="9" fontFamily="monospace">{val.toFixed(3)}</text>
            </g>
          );
        })}
        {wf.ref_line && (
          <line x1={padL} x2={W - padR} y1={sy(wf.ref_line.y)} y2={sy(wf.ref_line.y)} stroke="#ff8b82" strokeDasharray="4 3" strokeWidth="1" />
        )}
        {series.map((s, i) => (
          <polyline
            key={s.name}
            fill="none"
            stroke={colors[i % colors.length]}
            strokeWidth="1.8"
            points={s.x.map((x, idx) => `${sx(x).toFixed(1)},${sy(s.y[idx]).toFixed(1)}`).join(" ")}
          />
        ))}
        <text x={padL} y={H - 8} fill="#6f8077" fontSize="9" fontFamily="monospace">{minX.toFixed(2)}</text>
        <text x={W - padR - 56} y={H - 8} fill="#6f8077" fontSize="9" fontFamily="monospace">{maxX.toFixed(2)}</text>
      </svg>
      <div className="flex flex-wrap gap-3 font-mono text-[10px]">
        {series.map((s, i) => (
          <span key={s.name} style={{ color: colors[i % colors.length] }}>— {s.name}</span>
        ))}
        {wf.ref_line && <span className="text-[#ff8b82]">--- {wf.ref_line.name}</span>}
      </div>
    </div>
  );
}

function Lightbox({ img, onClose }: { img: ImageItem | null; onClose: () => void }) {
  if (!img) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4" onClick={onClose}>
      <div className="max-h-full max-w-6xl overflow-auto rounded-xl border border-[#2d3f34] bg-[#0b110e] p-3" onClick={(e) => e.stopPropagation()}>
        <div className="mb-2 flex items-center justify-between font-mono text-xs text-[#c9f25c]">
          <span>{img.label || "预览图"}</span>
          <div className="flex gap-3">
            <a href={img.url} target="_blank" rel="noreferrer" className="hover:underline">新窗口打开 ↗</a>
            <button type="button" onClick={onClose} className="text-[#ff8b82]">关闭 ✕</button>
          </div>
        </div>
        <img src={img.url} alt={img.label || "preview"} className="max-h-[80vh] w-auto object-contain" />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main Lab Page
// ---------------------------------------------------------------------------

export function LabPage({ embedded = false }: { embedded?: boolean }) {
  const [tab, setTab] = useState<LabTab>(() => {
    const q = new URLSearchParams(window.location.search).get("tab");
    return q === "sim" || q === "multi" || q === "keys" || q === "explore" || q === "hdl" ? q : "sim";
  });
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [boards, setBoards] = useState<BoardItem[]>([]);
  const [projectId, setProjectId] = useState("");
  const [cfg, setCfg] = useState<AgentConfigResponse | null>(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [lightbox, setLightbox] = useState<ImageItem | null>(null);

  const loadMeta = useCallback(() => {
    labApi.get<OverviewResponse>("/overview").then((o) => {
      setOverview(o);
    }).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
    labApi.get<{ items: BoardItem[] }>("/projects").then((r) => {
      setBoards(r.items || []);
      setProjectId((prev) => prev || r.items?.[0]?.id || "");
    }).catch(() => undefined);
    labApi.get<AgentConfigResponse>("/agents/config").then(setCfg).catch(() => undefined);
  }, []);

  useEffect(() => {
    loadMeta();
  }, [loadMeta]);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const pid = q.get("project");
    if (pid) setProjectId(pid.startsWith("studio:") || pid.startsWith("wb:") ? pid : `studio:${pid}`);
  }, []);

  const gateConfigured = !!overview?.api_gate?.configured;

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(""), 5000);
  }, []);

  return (
    <div className={`bg-[#0b0e0c] font-mono text-[#dfe9e3] ${embedded ? "h-full overflow-y-auto" : "min-h-screen"}`} data-testid="lab-page">
      {/* Header */}
      {!embedded && (
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-[#1d2a23] bg-[#0d130f]/95 px-5 py-3 backdrop-blur">
          <div className="flex items-center gap-3">
            <Link to="/" className="text-xs text-[#8a9a91] hover:text-[#c9f25c]">← Hub 工作台</Link>
            <span className="text-sm font-bold tracking-wide text-[#eef4ef]">AI 硬件实验室 · 仿真 / 多智能体 / 嘉立创原生工程</span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[10px]">
            <Link to="/wb" className="rounded border border-[#2d3f34] px-2.5 py-1 text-[#c9f25c] hover:bg-[#141e18]">Workbench Agent（可直接看 3D）</Link>
            <Link to="/studio" className="rounded border border-[#2d3f34] px-2.5 py-1 text-[#8a9a91] hover:text-[#c9f25c]">PCB Studio</Link>
          </div>
        </header>
      )}

      <div className="mx-auto max-w-[1440px] px-4 py-4 md:px-6">
        {/* API Key Gate Banner */}
        <section
          data-testid="api-gate-banner"
          className={`mb-4 rounded-xl border p-4 ${
            gateConfigured ? "border-[#28503c] bg-[#0f2018]" : "border-[#7a3b32] bg-[#211311]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-xs font-semibold">
                <span className={`inline-block h-2.5 w-2.5 rounded-full ${gateConfigured ? "bg-[#7ce8b4]" : "bg-[#ff8b82]"}`} />
                <span className={gateConfigured ? "text-[#7ce8b4]" : "text-[#ff8b82]"}>
                  {gateConfigured ? "API Key 已就绪 · 全部功能已解锁（建板 / 仿真 / 多智能体 / 探索 / RTL / HIL / 技能）" : "门禁未通过：未配置 API Key，所有生成 / 仿真 / 多智能体 / 探索 / RTL / HIL / 技能功能均被强制拒绝（403 api_key_required）"}
                </span>
                {gateConfigured && overview?.api_gate.key_masked && (
                  <span className="rounded bg-[#173528] px-2 py-0.5 text-[10px] text-[#9fe8c4]">默认 Key {overview.api_gate.key_masked}</span>
                )}
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-[#9fb0a6]">{overview?.capabilities_note?.explanation || overview?.api_gate?.message}</p>
              {gateConfigured && (
                <p className="mt-1 font-mono text-[10px] text-[#6f8077]">Key 来源：{(overview?.api_gate.sources || []).join(", ")} · 支持每个 Agent 共用同一 Key 或单独配置独立 Key</p>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => setTab("keys")} className={gateConfigured ? BTN_GHOST : BTN}>
                {gateConfigured ? "管理各 Agent 独立 Key" : "立即配置 API Key"}
              </button>
            </div>
          </div>
          {!gateConfigured && <InlineSharedKeyQuickSave providers={cfg?.providers_available || []} onSaved={() => { loadMeta(); notify("API Key 已保存，Agent 功能已解锁"); }} />}
        </section>

        {error && (
          <div className="mb-4 flex items-start justify-between gap-3 rounded-lg border border-[#6b2d2a] bg-[#271211] p-3 text-xs text-[#ff8b82]">
            <span className="whitespace-pre-wrap">{error}</span>
            <button type="button" onClick={() => setError("")} className="text-[#ff8b82]">✕</button>
          </div>
        )}
        {toast && <div className="mb-4 rounded-lg border border-[#2c5a45] bg-[#10281f] px-3 py-2 text-xs text-[#7ce8b4]">{toast}</div>}

        {/* Tabs */}
        <nav className="mb-4 flex flex-wrap gap-1.5 border-b border-[#1d2a23] pb-2.5">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              data-testid={`lab-tab-${t.id}`}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs transition ${
                tab === t.id ? "bg-[#c9f25c] font-semibold text-[#0b0e0c]" : "bg-[#111a14] text-[#9fb0a6] hover:text-[#e8efe9]"
              }`}
            >
              <span>{t.label}</span>
              {t.badge && <span className={`rounded px-1 text-[9px] ${tab === t.id ? "bg-[#0b0e0c]/15" : "bg-[#1f2d25] text-[#c9f25c]"}`}>{t.badge}</span>}
            </button>
          ))}
        </nav>

        {tab === "sim" && (
          <SimTab
            boards={boards} projectId={projectId} setProjectId={setProjectId}
            gateConfigured={gateConfigured} onGoKeys={() => setTab("keys")}
            jlcInfo={overview?.jlc_official_cli} onOpenLightbox={setLightbox} notify={notify}
          />
        )}
        {tab === "multi" && (
          <MultiAgentTab
            boards={boards} projectId={projectId} setProjectId={setProjectId}
            gateConfigured={gateConfigured} onGoKeys={() => setTab("keys")} onOpenLightbox={setLightbox} notify={notify}
          />
        )}
        {tab === "keys" && (
          <KeysTab onChanged={loadMeta} notify={notify} />
        )}
        {tab === "explore" && (
          <ExploreTab boards={boards} projectId={projectId} setProjectId={setProjectId} gateConfigured={gateConfigured} onGoKeys={() => setTab("keys")} onOpenLightbox={setLightbox} notify={notify} />
        )}
        {tab === "hdl" && (
          <HdlTab
            boards={boards} projectId={projectId} setProjectId={setProjectId}
            gateConfigured={gateConfigured} overview={overview} onGoKeys={() => setTab("keys")} notify={notify}
          />
        )}
      </div>
      <Lightbox img={lightbox} onClose={() => setLightbox(null)} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Shared quick-save key component (gate banner)
// ---------------------------------------------------------------------------

function InlineSharedKeyQuickSave({ providers, onSaved }: { providers: AgentConfigResponse["providers_available"]; onSaved: () => void }) {
  const [provider, setProvider] = useState("deepseek");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const selected = useMemo(() => providers.find((p) => p.id === provider), [providers, provider]);

  const save = async () => {
    if (!apiKey.trim()) return;
    setBusy(true);
    setErr("");
    try {
      await labApi.put("/agents/config", {
        shared: { provider, api_key: apiKey.trim(), model: model || undefined, base_url: baseUrl || undefined, use_shared: true },
        also_save_provider_key: true,
      });
      setApiKey("");
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-3 border-t border-[#4a2520] pt-3">
      <div className="grid grid-cols-1 gap-2 md:grid-cols-12">
        <select value={provider} onChange={(e) => { setProvider(e.target.value); const p = providers.find((x) => x.id === e.target.value); setModel(p?.model || ""); setBaseUrl(p?.base_url || ""); }} className={`${INPUT} md:col-span-2`}>
          {(providers.length ? providers : [{ id: "deepseek", name: "DeepSeek", name_zh: "DeepSeek", model: "deepseek-chat", base_url: "https://api.deepseek.com", has_key: false, key_masked: "", models: [] } as AgentConfigResponse["providers_available"][number]]).map((p) => (
            <option key={p.id} value={p.id}>{p.name_zh || p.name || p.id}{p.has_key ? "（已存 Key）" : ""}</option>
          ))}
        </select>
        <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="输入 API Key（sk-...）" className={`${INPUT} md:col-span-5`} />
        <input value={model || selected?.model || ""} onChange={(e) => setModel(e.target.value)} placeholder="模型名（如 deepseek-chat）" className={`${INPUT} md:col-span-2`} />
        <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder={selected?.base_url || "Base URL（默认官方）"} className={`${INPUT} md:col-span-2`} />
        <button type="button" disabled={busy || !apiKey.trim()} onClick={() => void save()} className={`${BTN} md:col-span-1`}>{busy ? "…" : "保存"}</button>
      </div>
      {err && <p className="mt-2 text-xs text-[#ff8b82]">{err}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tab 1: Board experiments + 3D + JLC native
// ---------------------------------------------------------------------------

function SimTab({
  boards, projectId, setProjectId, gateConfigured, onGoKeys, jlcInfo, onOpenLightbox, notify,
}: {
  boards: BoardItem[];
  projectId: string;
  setProjectId: (s: string) => void;
  gateConfigured: boolean;
  onGoKeys: () => void;
  jlcInfo?: OverviewResponse["jlc_official_cli"];
  onOpenLightbox: (im: ImageItem) => void;
  notify: (m: string) => void;
}) {
  const [prompt, setPrompt] = useState("");
  const [openJlc, setOpenJlc] = useState(true);
  const [wantRay, setWantRay] = useState(true);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [images, setImages] = useState<ImageItem[]>([]);
  const [jlcJob, setJlcJob] = useState<{ status: string; result?: Record<string, unknown>; error?: string } | null>(null);
  const [jlcJobId, setJlcJobId] = useState("");
  const [openJlcErr, setOpenJlcErr] = useState("");
  const [showCat, setShowCat] = useState(false);

  const promptText = prompt.trim();
  const gateBlocked = !gateConfigured;
  const noInput = !promptText && !projectId;

  const run = async () => {
    if (gateBlocked) {
      notify("未配置 API Key：整板仿真与 3D 渲染已被锁定（403 api_key_required）");
      return;
    }
    if (noInput) {
      notify("请先在 Studio 创建工程，或输入新板需求");
      return;
    }
    setBusy(true);
    setErrorClear();
    try {
      const res = await labApi.post<Record<string, unknown>>("/simulate", {
        project_id: promptText ? "" : projectId, prompt: promptText || undefined,
        open_jlc: openJlc, want_raytracer: wantRay, headless: true, project_name: "HW_Sim_Board",
      });
      setResult(res);
      setImages((res.images as ImageItem[]) || []);
      if (res.jlc_job_id) {
        setJlcJobId(String(res.jlc_job_id));
        setJlcJob({ status: "running" });
      }
      notify(`完成 ${res.experiment_count} 项电路实验仿真（耗时 ${res.elapsed_ms}ms），3D 预览已生成`);
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  function setErrorClear() {
    /* local callback placeholder kept simple */
  }

  useEffect(() => {
    if (!jlcJobId || jlcJob?.status === "done" || jlcJob?.status === "error") return;
    const timer = window.setInterval(() => {
      labApi.get<{ status: string; result?: Record<string, unknown>; error?: string }>(`/jobs/${jlcJobId}`)
        .then((j) => {
          setJlcJob(j);
          if (j.status === "done" && j.result) {
            const r = j.result;
            const imgs: ImageItem[] = [];
            for (const item of (r.jlc_images as ImageItem[] | undefined) || []) {
              if (item.url) imgs.push({ ...item, label: `${item.label || "嘉立创图"}（官方引擎）` });
            }
            const loc = (r.local_3d_image || {}) as { url?: string };
            if (loc.url) imgs.push({ url: loc.url, label: "本地 3D 预览（JLC 工程目录内）" });
            setImages((prev) => {
              const keep = prev.filter((p) => p.kind === "local_3d" || p.kind === "sim_report");
              return [...keep, ...imgs];
            });
            notify(`嘉立创官方 CLI 出图完成（${imgs.length} 张官方图已追加显示）`);
          }
        })
        .catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [jlcJobId, jlcJob?.status, notify]);

  const results = (result?.results as ExperimentResult[] | undefined) || [];
  const summary = (result?.summary as Record<string, number> | undefined) || {};
  const valSummary = ((jlcJob?.result?.validation || {}) as { summary?: Record<string, number> }).summary;

  return (
    <div className="space-y-4">
      <div className={`${CARD} p-4`}>
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <label className="mb-1 block text-[11px] text-[#9fb0a6]">选择已做好的板子（Studio 工程 / Workbench 工程）</label>
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${INPUT} w-full`} disabled={boards.length === 0}>
              {boards.length === 0 && <option value="">暂无板子（项目实例已全部删除，请在 Studio 新建工程或输入新板需求）</option>}
              {boards.map((b) => (
                <option key={b.id} value={b.id}>{b.title} — {b.subtitle}</option>
              ))}
            </select>
          </div>
          <div className="lg:col-span-4">
            <label className="mb-1 block text-[11px] text-[#9fb0a6]">
              或直接输入新板需求生成后仿真（留空则用上方的板{!gateConfigured ? "；仿真与新板生成均需先配置 API Key" : ""}）
            </label>
            <input value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="例如：60x45mm 双层 STM32F103 开发板 带 USB-C 与 I2C 传感器" className={`${INPUT} w-full`} />
          </div>
          <div className="flex flex-col justify-end gap-1.5 lg:col-span-3">
            <label className="flex items-center gap-2 text-xs text-[#dfe9e3]">
              <input type="checkbox" checked={openJlc} onChange={(e) => setOpenJlc(e.target.checked)} className="accent-[#c9f25c]" />
              同时调用嘉立创官方 CLI 建工程并出 2D/3D 图
            </label>
            <label className="flex items-center gap-2 text-xs text-[#9fb0a6]">
              <input type="checkbox" checked={wantRay} onChange={(e) => setWantRay(e.target.checked)} className="accent-[#c9f25c]" />
              追加官方 RayTracer 光追 3D 图
            </label>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button type="button" disabled={busy || gateBlocked || noInput} onClick={() => void run()} className={BTN} data-testid="run-sim-btn">
            {busy ? "仿真与 3D 渲染中…" : gateBlocked ? "🔒 需先配置 API Key 才能运行仿真" : "运行整板全部电路实验 + 生成 3D 预览"}
          </button>
          {gateBlocked && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置 API Key →</button>}
          <button type="button" onClick={() => setShowCat((s) => !s)} className={BTN_GHOST}>{showCat ? "收起实验目录" : "查看 14 项实验目录"}</button>
          <span className="text-[11px] text-[#8a9a91]">
            嘉立创官方 CLI：{jlcInfo?.available ? `已连接 ${jlcInfo.version || "lceda-pro"} · ${jlcInfo.mode || "HALF_OFFLINE"}` : "未检测到（将仅输出本地 3D 与实验报告）"}
          </span>
        </div>
        {showCat && (
          <div className="mt-3 rounded-lg border border-[#1d2a23] bg-[#0b110e] p-3 text-[11px] leading-relaxed text-[#9fb0a6]">
            power_rail_dc（电源直流工作点）· ldo_load_step（60→320mA 负载阶跃瞬态）· pdn_ac_impedance（10kHz–100MHz PDN 阻抗谱）· power_sequencing（5V/3.3V 上电时序）· power_ripple_fft（100kHz 纹波 π 滤波与 THD）· i2c_pullup_edge（I2C 上拉 RC 上升时间 vs 300ns）· mc_tolerance（80 次 5% 容差蒙特卡洛）· trace_delay_skew（FR4 走线延迟与 USB/I2C 差分对偏斜）· led_drive（LED 限流与功耗）· usb_cc_detect（USB-C CC 检测窗口）· xtal_load_cap（晶振负载电容匹配）· decoupling_coverage（去耦覆盖）· trace_thermal_drop（IPC-2221 温升与压降）· erc_and_drc（真实 DRC 与未布线严格判定）。
          </div>
        )}
      </div>

      {/* Image gallery */}
      {images.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {images.map((im) => (
            <div key={im.url} className={`${CARD} overflow-hidden`}>
              <div className="flex items-center justify-between border-b border-[#1d2a23] px-3 py-2 text-xs">
                <span className="text-[#c9f25c]">{im.label || "预览图"}</span>
                <a href={im.url} target="_blank" rel="noreferrer" className="text-[10px] text-[#8a9a91] hover:text-[#c9f25c]">原图 ↗</a>
              </div>
              <button type="button" onClick={() => onOpenLightbox(im)} className="block w-full cursor-zoom-in bg-[#080c0a]">
                <img src={im.url} alt={im.label || "preview"} className="max-h-[440px] w-full object-contain" />
              </button>
            </div>
          ))}
        </div>
      )}

      {jlcJobId && (
        <div className={`${CARD} p-3.5 text-xs`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[#dfe9e3]">嘉立创官方 CLI 建项与渲染任务（{jlcJobId}）</span>
            <VerdictBadge v={jlcJob?.status === "done" ? (jlcJob.result?.ok ? "pass" : "warn") : jlcJob?.status || "running"} />
          </div>
          {jlcJob?.status === "running" && <p className="mt-1 text-[#9fb0a6]">正在调用 lceda-pro open → format validate → 官方 2D/3D/光追渲染 → 关闭会话，一般需要 90~120 秒，完成后图片会自动出现在上方画廊。</p>}
          {valSummary && <p className="mt-1 text-[#7ce8b4]">官方 format validate：error={valSummary.error} · warning={valSummary.warning}</p>}
          {jlcJob?.error && <p className="mt-1 text-[#ff8b82]">{jlcJob.error}</p>}
        </div>
      )}

      {result && (
        <div className="space-y-3">
          <div className={`${CARD} flex flex-wrap items-center justify-between gap-3 p-4`}>
            <div>
              <div className="text-sm font-semibold text-[#eef4ef]">电路实验结果 · {(result.board as { title?: string })?.title || ""}</div>
              <div className="mt-0.5 text-[11px] text-[#8a9a91]">全部使用自研 NumPy MNA 电路引擎 + 板上真实 BOM 参数与布线长度求解，未使用任何假数据。</div>
            </div>
            <div className="flex gap-2 font-mono text-xs">
              <span className="rounded bg-[#10281f] px-2.5 py-1 text-[#7ce8b4]">PASS {summary.pass || 0}</span>
              <span className="rounded bg-[#231d0d] px-2.5 py-1 text-[#f3d48a]">WARN {summary.warn || 0}</span>
              <span className="rounded bg-[#271211] px-2.5 py-1 text-[#ff8b82]">FAIL {summary.fail || 0}</span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            {results.map((r) => (
              <ExperimentCard key={r.id} exp={r} />
            ))}
          </div>
        </div>
      )}
      {openJlcErr && <p className="text-xs text-[#ff8b82]">{openJlcErr}</p>}
      <OpenJlcWindowCard projectId={projectId} gateConfigured={gateConfigured} notify={notify} setErr={setOpenJlcErr} />
    </div>
  );
}

function ExperimentCard({ exp }: { exp: ExperimentResult }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`${CARD} p-4`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-xs font-semibold text-[#e8efe9]">{exp.name}</div>
          <div className="mt-0.5 font-mono text-[10px] text-[#6f8077]">{exp.id} · {exp.category} · {exp.ms}ms</div>
        </div>
        <VerdictBadge v={exp.verdict} />
      </div>
      <p className="mt-2 text-xs leading-relaxed text-[#c7d4cc]">{exp.summary}</p>
      {exp.metrics && (
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {Object.entries(exp.metrics).slice(0, 8).map(([k, v]) => (
            <span key={k} className="rounded bg-[#152019] px-2 py-0.5 font-mono text-[10px] text-[#9fe8c4]">{k}={String(v)}</span>
          ))}
        </div>
      )}
      {exp.waveform && <WaveformChart wf={exp.waveform as unknown as WaveformShape} />}
      <button type="button" onClick={() => setOpen((o) => !o)} className="mt-2 font-mono text-[10px] text-[#8a9a91] hover:text-[#c9f25c]">
        {open ? "收起建模假设与网表 ▲" : "展开建模假设与 SPICE 网表 ▼"}
      </button>
      {open && (
        <div className="mt-2 rounded-lg bg-[#0a0f0c] p-2.5 text-[11px] text-[#9fb0a6]">
          {exp.assumptions?.map((a, i) => <div key={i}>· {a}</div>)}
          {(exp as unknown as { netlist?: string }).netlist && (
            <pre className="mt-2 overflow-x-auto rounded bg-[#060907] p-2 text-[10px] text-[#7ce8b4]">{(exp as unknown as { netlist?: string }).netlist}</pre>
          )}
        </div>
      )}
    </div>
  );
}

function OpenJlcWindowCard({ projectId, gateConfigured, notify, setErr }: { projectId: string; gateConfigured: boolean; notify: (m: string) => void; setErr: (s: string) => void }) {
  const [busy, setBusy] = useState(false);
  const open = async () => {
    setBusy(true);
    setErr("");
    try {
      const res = await labApi.post<Record<string, unknown>>("/jlc/open-gui", { project_id: projectId, project_name: "HW_User_Gui" });
      if (res.ok) notify("已在桌面打开嘉立创EDA专业版窗口并切换到 3D 预览标签，窗口会保持打开供你继续编辑");
      else setErr(shortJson(res, 500));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={`${CARD} flex flex-wrap items-center justify-between gap-3 p-3.5`}>
      <div className="text-xs text-[#9fb0a6]">想把板子直接放在你自己的嘉立创EDA专业版桌面窗口里看？会保持窗口打开，不关闭你的工程。</div>
      <button type="button" disabled={busy || !gateConfigured} onClick={() => void open()} className={BTN_GHOST}>{busy ? "正在打开嘉立创窗口…" : !gateConfigured ? "🔒 需先配置 API Key" : "在桌面嘉立创软件中打开并切到 3D 预览"}</button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tab 2: Multi-agent DAG
// ---------------------------------------------------------------------------

function MultiAgentTab({
  boards, projectId, setProjectId, gateConfigured, onGoKeys, onOpenLightbox, notify,
}: {
  boards: BoardItem[];
  projectId: string;
  setProjectId: (s: string) => void;
  gateConfigured: boolean;
  onGoKeys: () => void;
  onOpenLightbox: (im: ImageItem) => void;
  notify: (m: string) => void;
}) {
  const [goal, setGoal] = useState("完成这块板子的布局布线进化探索、整板仿真、STM32 外设初始化与 HIL 验证，并生成一个带异步复位和使能的 8 位 PWM 模块 Verilog，最后桥接嘉立创原生工程做格式校验。");
  const [rtlSpec, setRtlSpec] = useState("8 位 PWM 发生器，clk 上升沿计数，en 使能，duty 占空比 0~255，异步低有效复位 rst_n，输出 pwm_out 与当前计数 cnt");
  const [plannerMode, setPlannerMode] = useState("auto");
  const [runJlc, setRunJlc] = useState(false);
  const [hilFault, setHilFault] = useState("i2c_nack");
  const [runId, setRunId] = useState("");
  const [run, setRun] = useState<MultiAgentRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [gateErr, setGateErr] = useState(false);

  useEffect(() => {
    if (!runId) return;
    const status = run?.status;
    if (status && status !== "running" && status !== "queued" && status !== "cancelling") return;
    const timer = window.setInterval(() => {
      labApi.get<MultiAgentRun>(`/multi-agent/runs/${runId}`).then(setRun).catch(() => undefined);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [runId, run?.status]);

  const start = async () => {
    setGateErr(false);
    setBusy(true);
    try {
      const res = await labApi.post<{ run_id: string }>("/multi-agent/run", {
        goal, project_id: projectId, planner_mode: plannerMode,
        options: { run_jlc: runJlc, rtl_spec: rtlSpec, hil_fault: hilFault, hil_backend: "simulated" },
      });
      setRunId(res.run_id);
      setRun(null);
      notify(`多智能体已启动（run_id=${res.run_id}），11 个角色按 DAG 并行协作`);
    } catch (e) {
      if (isApiKeyGateError(e)) setGateErr(true);
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    if (!runId) return;
    await labApi.post(`/multi-agent/runs/${runId}/cancel`).catch(() => undefined);
    notify("已发送取消请求（正在执行的单个工具完成后停止后续节点）");
  };

  const layers = useMemo(() => {
    if (!run?.tasks) return [];
    const tasks = run.tasks;
    const byId = new Map(tasks.map((t) => [t.id, t]));
    const depth = (id: string, seen = new Set<string>()): number => {
      const t = byId.get(id);
      if (!t || !t.deps.length || seen.has(id)) return 0;
      const ns = new Set(seen);
      ns.add(id);
      return 1 + Math.max(...t.deps.map((d) => depth(d, ns)));
    };
    const groups = new Map<number, MultiAgentRun["tasks"]>();
    for (const t of tasks) {
      const d = depth(t.id);
      groups.set(d, [...(groups.get(d) || []), t]);
    }
    return [...groups.entries()].sort((a, b) => a[0] - b[0]).map(([, list]) => list);
  }, [run?.tasks]);

  return (
    <div className="space-y-4">
      <div className={`${CARD} p-4`}>
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <label className="mb-1 block text-[11px] text-[#9fb0a6]">目标板子（所有 PCB Agent 共享同一黄金网表/布局输入）</label>
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${INPUT} w-full`}>
              {boards.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
            </select>
          </div>
          <div className="lg:col-span-4">
            <label className="mb-1 block text-[11px] text-[#9fb0a6]">RTL 子任务规格（交给 rtl_generator / rtl_verifier Agent）</label>
            <input value={rtlSpec} onChange={(e) => setRtlSpec(e.target.value)} className={`${INPUT} w-full`} />
          </div>
          <div className="grid grid-cols-2 gap-2 lg:col-span-4">
            <div>
              <label className="mb-1 block text-[11px] text-[#9fb0a6]">高层规划模式</label>
              <select value={plannerMode} onChange={(e) => setPlannerMode(e.target.value)} className={`${INPUT} w-full`}>
                <option value="auto">LLM architect 动态规划（失败回退）</option>
                <option value="deterministic">确定性分层任务图</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-[#9fb0a6]">HIL 故障注入场景</label>
              <select value={hilFault} onChange={(e) => setHilFault(e.target.value)} className={`${INPUT} w-full`}>
                <option value="i2c_nack">I2C NACK 无应答</option>
                <option value="uart_corrupt">UART 数据位翻转干扰</option>
                <option value="wrong_device_id">传感器 ID 错误</option>
                <option value="stuck_gpio_low">GPIO 卡低故障</option>
                <option value="supply_droop">电源跌落 450mV</option>
              </select>
            </div>
          </div>
        </div>
        <label className="mt-3 block text-[11px] text-[#9fb0a6]">总目标（高层 architect Agent 据此做架构决策与预算分配）</label>
        <textarea value={goal} onChange={(e) => setGoal(e.target.value)} rows={3} className={`${INPUT} mt-1 w-full`} />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={!gateConfigured || busy} onClick={() => void start()} className={BTN} data-testid="run-ma-btn">
              {busy ? "启动中…" : gateConfigured ? "启动分层多智能体协作" : "🔒 需先配置 API Key"}
            </button>
            {run && (run.status === "running" || run.status === "queued" || run.status === "cancelling") && (
              <button type="button" onClick={() => void cancel()} className="rounded-lg bg-[#5c2320] px-3 py-2 text-xs font-semibold text-[#ffb4ad]">取消运行</button>
            )}
            <label className="flex items-center gap-2 text-xs text-[#9fb0a6]">
              <input type="checkbox" checked={runJlc} onChange={(e) => setRunJlc(e.target.checked)} className="accent-[#c9f25c]" />
              额外执行嘉立创无头 GUI 官方出图（+约 100s）
            </label>
          </div>
          {!gateConfigured && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置共用或独立 API Key →</button>}
          {gateErr && <span className="text-xs text-[#ff8b82]">API Key 门禁拦截：请先配置 Key</span>}
        </div>
      </div>

      {run && (
        <>
          <div className={`${CARD} p-4`}>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <span className="text-[#c9f25c]">Run {run.id}</span>
                <VerdictBadge v={run.status === "done" ? "done" : run.status === "running" ? "running" : "warn"} />
                <span className="text-[#8a9a91]">状态 {run.status} · 总 tokens {run.total_tokens} · 耗时 {run.elapsed_ms ? `${(run.elapsed_ms / 1000).toFixed(1)}s` : "运行中"}</span>
              </div>
              {run.planner && (
                <span className="text-[11px] text-[#9fb0a6]">规划器：<span className="text-[#7ce8b4]">{run.planner.planner_source}</span></span>
              )}
            </div>
            {run.planner?.architecture_decision && <p className="mt-2 text-xs text-[#c7d4cc]">{run.planner.architecture_decision}</p>}
            {run.planner?.planner_error && <p className="mt-1 text-[11px] text-[#f3d48a]">已记录规划回退原因：{run.planner.planner_error}</p>}
          </div>

          {/* DAG layered visualization */}
          <div className="space-y-3">
            {layers.map((layer, idx) => (
              <div key={idx} className="rounded-xl border border-[#1b2820] bg-[#0c120f] p-3">
                <div className="mb-2 font-mono text-[10px] text-[#6f8077]">DAG 执行层 {idx + 1}（层内并行执行，前置依赖全部完成才进入下一层）</div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {layer.map((t) => <AgentCard key={t.id} t={t} onOpenLightbox={onOpenLightbox} />)}
                </div>
              </div>
            ))}
          </div>

          {run.cross_layer_report && (
            <div className={`${CARD} p-4`}>
              <div className="mb-2 text-xs font-semibold text-[#c9f25c]">跨层协同与系统级闭环报告</div>
              <pre className="max-h-[360px] overflow-auto rounded-lg bg-[#080d0a] p-3 text-[11px] text-[#c7d4cc]">{shortJson(run.cross_layer_report, 8000)}</pre>
            </div>
          )}

          {run.events?.length > 0 && (
            <details className={`${CARD} p-3`}>
              <summary className="cursor-pointer text-xs text-[#8a9a91]">查看 Agent 实时事件流（最近 {run.events.length} 条）</summary>
              <div className="mt-2 max-h-60 overflow-auto rounded bg-[#080d0a] p-2 font-mono text-[10px] text-[#9fb0a6]">
                {run.events.slice(-80).reverse().map((ev, i) => (
                  <div key={i}><span className="text-[#5f6f67]">[{ev.ts}]</span> <span className="text-[#7ce8b4]">{ev.kind}</span> {ev.message}</div>
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function AgentCard({ t, onOpenLightbox }: { t: MultiAgentRun["tasks"][number]; onOpenLightbox: (im: ImageItem) => void }) {
  const [showDetail, setShowDetail] = useState(false);
  const ks = t.llm_config?.key_source || "";
  const isIndep = ks === "agent_custom" || ks === "shared_custom_fallback";
  const imgs = (t.artifacts || []).filter((a) => a.url.endsWith(".png"));
  return (
    <div className={`rounded-xl border p-3.5 ${t.status === "running" ? "border-[#c9f25c]/60 bg-[#121d14]" : "border-[#223129] bg-[#0f1612]"}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-xs font-semibold text-[#e8efe9]">{t.label || t.role}</div>
          <div className="mt-0.5 font-mono text-[10px] text-[#6f8077]">{t.id} · {t.role} · 模型 {t.llm_config?.model || "-"}</div>
        </div>
        <VerdictBadge v={t.status} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
        <span className={`rounded px-1.5 py-0.5 ${isIndep ? "bg-[#2a1f3d] text-[#d6b8ff]" : "bg-[#173528] text-[#7ce8b4]"}`}>
          Key: {isIndep ? `独立 (${ks})` : `共用 (${ks || "-"})`}
        </span>
        <span className="rounded bg-[#152019] px-1.5 py-0.5 text-[#b9c7bf]">tokens {t.tokens_used}/{t.budget_tokens}</span>
        <span className="rounded bg-[#152019] px-1.5 py-0.5 text-[#b9c7bf]">{t.elapsed_ms}ms</span>
      </div>
      {t.error && <div className="mt-2 rounded bg-[#271211] p-2 text-[11px] text-[#ff8b82]">{t.error}</div>}
      {t.summary && (
        <pre className="mt-2 max-h-40 overflow-auto rounded bg-[#080d0a] p-2 text-[10px] leading-relaxed text-[#c7d4cc]">{shortJson(t.summary, 1800)}</pre>
      )}
      {t.artifacts?.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {t.artifacts.map((a) => (
            a.url.endsWith(".png") ? (
              <button key={a.url} type="button" onClick={() => onOpenLightbox({ url: a.url, label: a.label })} className="rounded border border-[#2c5a45] bg-[#10281f] px-2 py-1 text-[10px] text-[#7ce8b4] hover:border-[#c9f25c]">查看 {a.label}</button>
            ) : (
              <a key={a.url} href={a.url} target="_blank" rel="noreferrer" className="rounded border border-[#2d3f34] bg-[#141e18] px-2 py-1 text-[10px] text-[#b9c7bf] hover:border-[#c9f25c]">{a.label} ↗</a>
            )
          ))}
        </div>
      )}
      {imgs.length > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-1.5">
          {imgs.map((im) => (
            <img key={im.url} src={im.url} alt={im.label} onClick={() => onOpenLightbox({ url: im.url, label: im.label })} className="h-24 w-full cursor-zoom-in rounded border border-[#1f2d25] object-cover" />
          ))}
        </div>
      )}
      <button type="button" onClick={() => setShowDetail((s) => !s)} className="mt-2 font-mono text-[10px] text-[#6f8077] hover:text-[#c9f25c]">{showDetail ? "隐藏调试详情" : "调试详情"}</button>
      {showDetail && <pre className="mt-1 overflow-auto rounded bg-[#060907] p-2 text-[9px] text-[#8a9a91]">{shortJson(t, 5000)}</pre>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tab 3: Shared & per-agent API keys
// ---------------------------------------------------------------------------

function KeysTab({ onChanged, notify }: { onChanged: () => void; notify: (m: string) => void }) {
  const [cfg, setCfg] = useState<AgentConfigResponse | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    labApi.get<AgentConfigResponse>("/agents/config").then(setCfg).catch((e: unknown) => notify(e instanceof Error ? e.message : String(e)));
  }, [notify]);

  useEffect(() => { load(); }, [load]);

  if (!cfg) return <div className={`${CARD} p-6 text-xs text-[#9fb0a6]`}>加载 API Key 配置中…</div>;

  const savePatch = async (patch: Record<string, unknown>, msg: string) => {
    setBusy(true);
    try {
      await labApi.put("/agents/config", patch);
      load();
      onChanged();
      notify(msg);
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className={`${CARD} p-4`}>
        <div className="mb-2 text-sm font-semibold text-[#eef4ef]">模式 A：所有 Agent 共用一个 API Key</div>
        <p className="mb-3 text-xs text-[#8a9a91]">下方为默认共享配置；各 Agent 勾选「共用」时优先使用共享 Key（或共享所选厂商已存的 Key），未单独设置的 Agent 都走这里。</p>
        <SharedEditor providers={cfg.providers_available} shared={cfg.shared} busy={busy} onSave={(shared) => void savePatch({ shared }, "共享 Key 配置已保存")} />
      </div>

      <div className={`${CARD} p-4`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-sm font-semibold text-[#eef4ef]">模式 B：给每个 Agent 单独设置不同的 API Key / 模型 / Base URL</div>
            <p className="mt-1 text-xs text-[#8a9a91]">取消勾选「共用 Key」后可为该角色单独填入 API Key、厂商、模型和 Base URL（例如给 RTL 生成用 DeepSeek 独立 Key、给架构规划用另一家模型兼容 Key）。API Key 输入框留空表示保持已保存的 Key 不变，填入新 Key 则覆盖保存；后端返回与持久化时永不回显明文 Key。</p>
          </div>
          <button
            type="button"
            onClick={() => {
              const agents: Record<string, { use_shared: boolean }> = {};
              for (const r of cfg.roles) agents[r.id] = { use_shared: true };
              void savePatch({ agents }, "已将全部 Agent 切换为共用共享 Key 模式");
            }}
            className={BTN_GHOST}
          >一键全部设为共用</button>
        </div>
        <div className="mt-4 space-y-3">
          {cfg.roles.map((r) => (
            <AgentKeyRow key={r.id} role={r.id} label={r.label} providers={cfg.providers_available} entry={cfg.agents[r.id] || { use_shared: true, has_key: false, key_masked: "" }} busy={busy} onSave={(patch) => void savePatch({ agents: { [r.id]: patch } }, `${labelShort(r.label)} 配置已保存`)} />
          ))}
        </div>
      </div>
    </div>
  );
}

function labelShort(s: string) {
  return s.length > 18 ? s.slice(0, 18) : s;
}

function SharedEditor({
  providers, shared, busy, onSave,
}: {
  providers: AgentConfigResponse["providers_available"];
  shared: AgentConfigResponse["shared"];
  busy: boolean;
  onSave: (patch: Record<string, unknown>) => void;
}) {
  const [provider, setProvider] = useState(shared.provider || "deepseek");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(shared.model || "");
  const [baseUrl, setBaseUrl] = useState(shared.base_url || "");
  const sel = providers.find((p) => p.id === provider);

  useEffect(() => {
    setProvider(shared.provider || "deepseek");
    setModel(shared.model || "");
    setBaseUrl(shared.base_url || "");
  }, [shared]);

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
        <div>
          <label className="mb-1 block text-[10px] text-[#8a9a91]">厂商 Provider</label>
          <select value={provider} onChange={(e) => { setProvider(e.target.value); const p = providers.find((x) => x.id === e.target.value); setModel(p?.model || ""); setBaseUrl(p?.base_url || ""); }} className={`${INPUT} w-full`}>
            {providers.map((p) => <option key={p.id} value={p.id}>{p.name_zh || p.name}（{p.id}）</option>)}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-[10px] text-[#8a9a91]">API Key（{shared.has_key ? `已存 ${shared.key_masked}` : "未存自定义 Key"}）</label>
          <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="留空则保持已存 Key 或使用厂商 Key" className={`${INPUT} w-full`} />
        </div>
        <div>
          <label className="mb-1 block text-[10px] text-[#8a9a91]">模型 Model</label>
          <input value={model} onChange={(e) => setModel(e.target.value)} placeholder={sel?.model || "deepseek-chat"} className={`${INPUT} w-full`} />
        </div>
        <div>
          <label className="mb-1 block text-[10px] text-[#8a9a91]">Base URL（可选覆盖）</label>
          <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder={sel?.base_url || "https://api.deepseek.com"} className={`${INPUT} w-full`} />
        </div>
      </div>
      <button type="button" disabled={busy} onClick={() => onSave({ provider, api_key: apiKey || undefined, model: model || undefined, base_url: baseUrl || undefined })} className={BTN}>保存共享 Key 配置</button>
    </div>
  );
}

function AgentKeyRow({
  role, label, providers, entry, busy, onSave,
}: {
  role: string;
  label: string;
  providers: AgentConfigResponse["providers_available"];
  entry: AgentConfigResponse["agents"][string];
  busy: boolean;
  onSave: (patch: Record<string, unknown>) => void;
}) {
  const [useShared, setUseShared] = useState(entry.use_shared !== false);
  const [provider, setProvider] = useState(entry.provider || "");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(entry.model || "");
  const [baseUrl, setBaseUrl] = useState(entry.base_url || "");
  const [testing, setTesting] = useState(false);
  const [testMsg, setTestMsg] = useState("");

  useEffect(() => {
    setUseShared(entry.use_shared !== false);
    setProvider(entry.provider || "");
    setModel(entry.model || "");
    setBaseUrl(entry.base_url || "");
  }, [role, entry]);

  const testKey = async () => {
    setTesting(true);
    setTestMsg("");
    try {
      const r = await labApi.post<{ ok: boolean; content?: string; error?: string; model?: string; key_source?: string }>("/agents/test-key", { role });
      setTestMsg(r.ok ? `✓ 连通成功（${r.model}，${r.key_source}）：${(r.content || "").slice(0, 30)}` : `✗ ${r.error}`);
    } catch (e) {
      setTestMsg(`✗ ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="rounded-lg border border-[#1d2a23] bg-[#0b120e] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <span className="text-xs font-semibold text-[#e8efe9]">{label}</span>
          <span className="font-mono text-[10px] text-[#6f8077]">{role}</span>
        </div>
        <label className="flex items-center gap-1.5 text-[11px] text-[#c9f25c]">
          <input type="checkbox" checked={useShared} onChange={(e) => setUseShared(e.target.checked)} className="accent-[#c9f25c]" />
          共用共享 Key（取消勾选则独立配置）
        </label>
      </div>
      <div className={`mt-2.5 grid grid-cols-1 gap-2 md:grid-cols-12 ${useShared ? "opacity-50" : ""}`}>
        <select value={provider} onChange={(e) => { setProvider(e.target.value); const p = providers.find((x) => x.id === e.target.value); if (p) setModel(p.model); }} className={`${INPUT} md:col-span-2`} disabled={useShared}>
          <option value="">（默认/共享厂商）</option>
          {providers.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
        </select>
        <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} disabled={useShared} placeholder={entry.has_key ? `已存 ${entry.key_masked}（留空保持不变）` : "填入该 Agent 独立的 API Key"} className={`${INPUT} md:col-span-4`} />
        <input value={model} onChange={(e) => setModel(e.target.value)} disabled={useShared} placeholder={entry.model || "独立模型名（可选）"} className={`${INPUT} md:col-span-3`} />
        <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} disabled={useShared} placeholder={entry.base_url || "Base URL（可选）"} className={`${INPUT} md:col-span-3`} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy} onClick={() => onSave({ use_shared: useShared, provider: provider || undefined, api_key: apiKey || undefined, model: model || undefined, base_url: baseUrl || undefined })} className={BTN_GHOST}>保存此 Agent 配置</button>
        <button type="button" disabled={testing} onClick={() => void testKey()} className="text-[11px] text-[#7ce8b4] hover:underline">{testing ? "测试中…" : "测试此 Agent 的 Key 连通性"}</button>
        {entry.has_key && !useShared && <span className="text-[10px] text-[#d6b8ff]">当前独立 Key：{entry.key_masked}</span>}
        {testMsg && <span className={`text-[11px] ${testMsg.startsWith("✓") ? "text-[#7ce8b4]" : "text-[#ff8b82]"}`}>{testMsg}</span>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tab 4: Exploration & causal rollback
// ---------------------------------------------------------------------------

function ExploreTab({
  boards, projectId, setProjectId, gateConfigured, onGoKeys, onOpenLightbox, notify,
}: {
  boards: BoardItem[];
  projectId: string;
  setProjectId: (s: string) => void;
  gateConfigured: boolean;
  onGoKeys: () => void;
  onOpenLightbox: (im: ImageItem) => void;
  notify: (m: string) => void;
}) {
  const [generations, setGenerations] = useState(4);
  const [population, setPopulation] = useState(8);
  const [exBusy, setExBusy] = useState(false);
  const [exRes, setExRes] = useState<Record<string, unknown> | null>(null);
  const [exJobId, setExJobId] = useState("");

  const [fault, setFault] = useState(true);
  const [tol, setTol] = useState(6);
  const [orbBusy, setOrbBusy] = useState(false);
  const [orb, setOrb] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    if (!exJobId) return;
    const timer = window.setInterval(() => {
      labApi.get<{ status: string; result?: Record<string, unknown> }>(`/jobs/${exJobId}`).then((j) => {
        if (j.status === "done") {
          setExRes(j.result || null);
          setExJobId("");
          setExBusy(false);
          notify("进化+强化学习设计空间探索完成");
        } else if (j.status === "error") {
          setExJobId("");
          setExBusy(false);
          notify("探索任务失败，请查看后台日志");
        }
      }).catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [exJobId, notify]);

  const runExplore = async () => {
    if (!gateConfigured) {
      notify("未配置 API Key：EA + RL 探索已被锁定（403 api_key_required）");
      onGoKeys();
      return;
    }
    setExBusy(true);
    setExRes(null);
    try {
      const res = await labApi.post<{ job_id?: string } & Record<string, unknown>>("/explore", {
        project_id: projectId, generations, population, route_top_k: 1, eval_mode: "hybrid", wait: false,
      });
      if (res.job_id) setExJobId(res.job_id);
      else {
        setExRes(res);
        setExBusy(false);
      }
    } catch (e) {
      setExBusy(false);
      notify(e instanceof Error ? e.message : String(e));
    }
  };

  const runOrch = async () => {
    if (!gateConfigured) {
      notify("未配置 API Key：编排与因果回滚已被锁定（403 api_key_required）");
      onGoKeys();
      return;
    }
    setOrbBusy(true);
    setOrb(null);
    try {
      const res = await labApi.post<Record<string, unknown>>("/orchestrate", {
        project_id: projectId, force_bad_placement: fault, tolerance_unrouted: tol, max_rollbacks: 4, wait: true,
      });
      setOrb(res);
      notify(`因果回滚编排完成：跨节点回滚 ${res.cross_node_rollbacks} 次（回滚到 placement ${res.placement_rollback_count} 次）`);
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setOrbBusy(false);
    }
  };

  const hist = (exRes?.history as { generation: number; best_fitness: number; mean_fitness: number }[] | undefined) || [];
  const rbs = (orb?.rollback_events as Record<string, unknown>[] | undefined) || [];

  return (
    <div className="space-y-5">
      <div className={`${CARD} p-4`}>
        <div className="mb-2 text-sm font-semibold text-[#eef4ef]">设计空间探索：进化算法 (EA) + 强化学习 (UCB1 自适应算子选择)</div>
        <p className="mb-3 text-xs text-[#8a9a91]">基因型编码布局间距缩放、板框缩放、旋转概率与局部抖动；UCB1 强化学习 bandit 根据历史算子带来的适应度改进自动选择变异策略。冠军方案用真实 A* 布线验证并输出 3D 预览。</p>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[260px]">
            <label className="mb-1 block text-[11px] text-[#8a9a91]">基线板</label>
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${INPUT} w-full`}>
              {boards.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
            </select>
          </div>
          <div><label className="mb-1 block text-[11px] text-[#8a9a91]">进化代数</label><input type="number" min={1} max={20} value={generations} onChange={(e) => setGenerations(Number(e.target.value))} className={`${INPUT} w-24`} /></div>
          <div><label className="mb-1 block text-[11px] text-[#8a9a91]">种群大小</label><input type="number" min={4} max={30} value={population} onChange={(e) => setPopulation(Number(e.target.value))} className={`${INPUT} w-24`} /></div>
          <button type="button" disabled={exBusy || !gateConfigured} onClick={() => void runExplore()} className={BTN}>{!gateConfigured ? "🔒 需先配置 API Key" : exBusy ? "进化与真实布线评估中…" : "运行 EA + RL 探索"}</button>
        </div>

        {hist.length > 0 && (
          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className={`${CARD} p-3 lg:col-span-1`}>
              <div className="mb-1 font-mono text-[11px] text-[#c9f25c]">每代最优/平均适应度收敛曲线（越低越好）</div>
              <ConvergenceSvg history={hist} />
              <div className="mt-2 text-[11px] text-[#9fb0a6]">基线适应度 {(exRes?.baseline as { fitness?: number })?.fitness} → 最优评分 {String(exRes?.best_score)}</div>
            </div>
            <div className={`${CARD} p-3 lg:col-span-1`}>
              <div className="mb-2 font-mono text-[11px] text-[#c9f25c]">RL 学习到的变异算子收益统计</div>
              <table className="w-full text-left text-[11px]">
                <thead className="text-[#6f8077]"><tr><th className="pb-1">算子</th><th>调用次数</th><th>平均奖励</th></tr></thead>
                <tbody className="font-mono">
                  {((exRes?.rl_operators_final as { operator: string; pulls: number; mean_reward: number }[]) || []).map((op) => (
                    <tr key={op.operator} className="border-t border-[#17231c]"><td className="py-1 text-[#dfe9e3]">{op.operator}</td><td>{op.pulls}</td><td className={op.mean_reward >= 0 ? "text-[#7ce8b4]" : "text-[#ff8b82]"}>{op.mean_reward}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            {((exRes?.images as ImageItem[]) || []).map((im) => (
              <div key={im.url} className={`${CARD} overflow-hidden`}>
                <button type="button" onClick={() => onOpenLightbox(im)} className="block w-full"><img src={im.url} alt={im.label} className="h-full max-h-56 w-full object-contain" /></button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Cross-stage causal rollback */}
      <div className={`${CARD} p-4`}>
        <div className="mb-1 text-sm font-semibold text-[#eef4ef]">跨阶段编排与因果回滚：布线失败 → 定位更早的布局决策 → 回滚重跑而非盲目重试</div>
        <p className="mb-3 text-xs text-[#8a9a91]">执行持久化检查点 DAG（spec → design → placement → routing → drc）。开启「故障注入」会把元件向板心压缩制造真实拥塞；引擎根据未布线端点聚集度、庭院重叠和多次布线 pass 失败证据归因到 placement 节点，读取磁盘检查点做力导向布局修复后仅重跑下游。</p>
        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-xs text-[#dfe9e3]">
            <input type="checkbox" checked={fault} onChange={(e) => setFault(e.target.checked)} className="accent-[#c9f25c]" />
            注入上游布局压缩故障（推荐开启以观察完整因果回滚）
          </label>
          <label className="text-xs text-[#9fb0a6]">目标未布通阈值 ≤ <input type="number" value={tol} onChange={(e) => setTol(Number(e.target.value))} className={`${INPUT} ml-1 w-20`} /></label>
          <button type="button" disabled={orbBusy || !gateConfigured} onClick={() => void runOrch()} className={BTN} data-testid="run-orch-btn">{!gateConfigured ? "🔒 需先配置 API Key" : orbBusy ? "编排与回滚执行中（约 10~25s）…" : "执行检查点 DAG 编排与因果回滚"}</button>
        </div>

        {orb && (
          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <MetricBox label="初始（故障布局）未布通" value={String((orb.initial_routing as { unrouted?: number })?.unrouted ?? "?")} tone="bad" />
              <MetricBox label="回滚修复后最优未布通" value={String((orb.final as { unrouted?: number })?.unrouted ?? "?")} tone="good" />
              <MetricBox label="跨阶段回滚次数（回到 placement）" value={`${String(orb.cross_node_rollbacks)}（${String(orb.placement_rollback_count)}）`} tone="good" />
              <MetricBox label="停止原因 / 保留最优检查点" value={`${String(orb.stop_reason)}`} />
            </div>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-[#9fb0a6]">
              {["spec", "design", "placement", "routing", "drc", "report"].map((n, i) => (
                <span key={n} className="flex items-center gap-2">
                  <span className={`rounded border px-2 py-1 ${n === "placement" ? "border-[#c9f25c] text-[#c9f25c]" : "border-[#2d3f34]"}`}>{n}</span>
                  {i < 5 && <span>→</span>}
                </span>
              ))}
              <span className="ml-2 text-[#7ce8b4]">回滚箭头：routing ✗ → rollback_to placement ✓ → 重新执行 placement/routing/drc</span>
            </div>
            {rbs.map((rb, i) => {
              const mb = rb.metrics_before as Record<string, number>;
              const ma = rb.metrics_after as Record<string, number>;
              const diag = rb.diagnosis as { reason?: string };
              return (
                <div key={i} className="rounded-lg border border-[#28382e] bg-[#0b120e] p-3 text-xs">
                  <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span className="text-[#ff8b82]">routing 失败</span>
                    <span className="text-[#c9f25c]">── 因果回滚到 [{String(rb.rollback_to_node)}] 检查点 ──→</span>
                    <span className="text-[#7ce8b4]">重跑节点：{(rb.reexecuted_nodes as string[])?.join(" → ")}</span>
                    <span className="ml-auto rounded bg-[#152019] px-2 py-0.5 text-[#9fe8c4]">未布通 {mb?.unrouted_connections} → {ma?.unrouted_connections}（改善 {String(rb.improved_unrouted)}）</span>
                  </div>
                  <p className="mt-2 leading-relaxed text-[#c7d4cc]">归因依据：{diag?.reason}</p>
                  <p className="mt-1 text-[11px] text-[#8a9a91]">上游修复动作：{(rb.repair_actions as string[])?.join("；")} · 盲目重试：false</p>
                </div>
              );
            })}
            {((orb.images as ImageItem[]) || []).map((im) => im.url && (
              <div key={im.url} className="max-w-lg overflow-hidden rounded-xl border border-[#1f2d25]">
                <button type="button" onClick={() => onOpenLightbox(im)} className="block w-full"><img src={im.url} alt={im.label} className="w-full" /></button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function MetricBox({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-lg border border-[#1f2d25] bg-[#0b120e] p-3">
      <div className="text-[10px] text-[#8a9a91]">{label}</div>
      <div className={`mt-1 text-lg font-bold ${tone === "good" ? "text-[#7ce8b4]" : tone === "bad" ? "text-[#ff8b82]" : "text-[#e8efe9]"}`}>{value}</div>
    </div>
  );
}

function ConvergenceSvg({ history }: { history: { generation: number; best_fitness: number; mean_fitness: number }[] }) {
  const W = 420;
  const H = 200;
  const vals = history.flatMap((h) => [h.best_fitness, h.mean_fitness]);
  const minY = Math.min(...vals) * 0.98;
  const maxY = Math.max(...vals) * 1.02;
  const sx = (i: number) => 40 + (i / Math.max(1, history.length - 1)) * (W - 70);
  const sy = (v: number) => 14 + (1 - (v - minY) / (maxY - minY || 1)) * (H - 44);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
      <polyline fill="none" stroke="#7ce8b4" strokeWidth="2" points={history.map((h, i) => `${sx(i)},${sy(h.best_fitness)}`).join(" ")} />
      <polyline fill="none" stroke="#8a9a91" strokeDasharray="3 3" strokeWidth="1.5" points={history.map((h, i) => `${sx(i)},${sy(h.mean_fitness)}`).join(" ")} />
      {history.map((h, i) => (
        <g key={h.generation}>
          <circle cx={sx(i)} cy={sy(h.best_fitness)} r="3.5" fill="#c9f25c" />
          <text x={sx(i) - 8} y={H - 10} fill="#8a9a91" fontSize="10" fontFamily="monospace">G{h.generation}</text>
        </g>
      ))}
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Tab 5: HDL / MAGE + Expert skills + HIL
// ---------------------------------------------------------------------------

function HdlTab({
  boards, projectId, setProjectId, gateConfigured, overview, onGoKeys, notify,
}: {
  boards: BoardItem[];
  projectId: string;
  setProjectId: (s: string) => void;
  gateConfigured: boolean;
  overview: OverviewResponse | null;
  onGoKeys: () => void;
  notify: (m: string) => void;
}) {
  return (
    <div className="space-y-5">
      <RtlCard gateConfigured={gateConfigured} onGoKeys={onGoKeys} notify={notify} />
      <MageFrameworkCard gateConfigured={gateConfigured} onGoKeys={onGoKeys} notify={notify} />
      <SkillsCard boards={boards} projectId={projectId} setProjectId={setProjectId} gateConfigured={gateConfigured} onGoKeys={onGoKeys} notify={notify} />
      <HilCard overview={overview} gateConfigured={gateConfigured} onGoKeys={onGoKeys} notify={notify} />
    </div>
  );
}

function RtlCard({ gateConfigured, onGoKeys, notify }: { gateConfigured: boolean; onGoKeys: () => void; notify: (m: string) => void }) {
  const [spec, setSpec] = useState("8 位带异步低有效复位 rst_n 和使能 en 的模数计数器，最大计数值由 max_count 输入指定，输出 count");
  const [template, setTemplate] = useState("counter");
  const [useLlm, setUseLlm] = useState(true);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Record<string, unknown> | null>(null);
  const [code, setCode] = useState("");
  const [verMode, setVerMode] = useState<Record<string, unknown> | null>(null);

  const run = async () => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/rtl/generate", { spec, template: template || null, use_llm: useLlm, n_vectors: 300, max_repairs: 2 });
      setRes(r);
      setCode(String(r.verilog || ""));
      notify(r.passed ? "RTL 已通过全部随机向量验证（0 mismatch）" : "RTL 验证未通过，详情见下方失配报告");
    } catch (e) {
      if (isApiKeyGateError(e)) notify("未配置 API Key：LLM 生成已拦截。你也可以关闭“使用 LLM”直接体验本地模板生成与真实仿真验证。");
      else notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const verifyLocal = async (inject: boolean) => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/rtl/verify", { verilog: code, template: template || "counter", inject_bug: inject, n_vectors: 300 });
      setVerMode(r);
      if (inject) setCode(String(r.verilog || ""));
      notify(inject ? "已向测试 RTL 注入人为缺陷，验证器检出结果见报告" : "本地 RTL 仿真验证完成");
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const ver = ((res?.verification || verMode?.verification || {}) as Record<string, unknown>);

  return (
    <div className={`${CARD} p-4`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold text-[#eef4ef]">HDL 代码生成与多智能体验证（内置 MAGE 风格工作流 + 自研 Python RTL 仿真器）</div>
        <span className="text-[11px] text-[#8a9a91]">外部仿真器 iverilog：{overviewTextIverilog()}</span>
      </div>
      <p className="mt-1 text-xs text-[#8a9a91]">每次生成都在真实 Verilog 仿真器上跑 300 组随机+边界+中途复位向量，与独立 Python 黄金模型逐周期比对输出；失配会反馈给修复 Agent 重生成，绝不假报通过。</p>
      <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <textarea value={spec} onChange={(e) => setSpec(e.target.value)} rows={2} className={`${INPUT} w-full`} />
        </div>
        <div className="flex flex-wrap items-center gap-3 lg:col-span-6">
          <select value={template} onChange={(e) => setTemplate(e.target.value)} className={INPUT}>
            <option value="counter">counter 计数器（兼作独立黄金参照）</option>
            <option value="pwm">pwm PWM 模块</option>
            <option value="alu">alu 算术逻辑单元</option>
            <option value="shifter">shifter 移位寄存器</option>
            <option value="fsm">fsm 状态机</option>
          </select>
          <label className="flex items-center gap-1.5 text-xs text-[#dfe9e3]">
            <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} className="accent-[#c9f25c]" />
            使用 LLM 多智能体生成
          </label>
          <button type="button" disabled={busy || !gateConfigured} onClick={() => void run()} className={BTN}>{!gateConfigured ? "🔒 需先配置 API Key" : busy ? "生成/仿真验证中…" : "生成并仿真验证"}</button>
          {!gateConfigured && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置 Key</button>}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" disabled={busy || !gateConfigured} onClick={() => void verifyLocal(false)} className={BTN_GHOST}>仿真验证当前代码</button>
        <button type="button" disabled={busy || !gateConfigured} onClick={() => void verifyLocal(true)} className={BTN_GHOST}>注入一个 RTL 缺陷并测试验证器能否抓出</button>
        {code && (
          <button type="button" onClick={() => { const blob = new Blob([code], { type: "text/plain" }); const u = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = u; a.download = "rtl_design.v"; a.click(); URL.revokeObjectURL(u); }} className="text-xs text-[#c9f25c] hover:underline">下载 .v 文件</button>
        )}
      </div>

      {Object.keys(ver).length > 0 && (
        <div className={`mt-3 rounded-lg border p-3 text-xs ${ver.passed ? "border-[#2c5a45] bg-[#0e2118]" : "border-[#6b2d2a] bg-[#211211]"}`}>
          <div className="font-mono">
            判定：<span className={ver.passed ? "text-[#7ce8b4]" : "text-[#ff8b82]"}>{ver.passed ? "VERIFIED PASS" : "NOT VERIFIED / FAIL"}</span> · 向量 {String(ver.vectors_run)} · 输出检查 {String(ver.total_output_checks)} 项 · 失配 <b>{String(ver.mismatch_count)}</b> 处 · 引擎 {String(ver.engine)}
          </div>
          {Boolean(ver.sim_error || ver.parse_error || ver.reference_error) && <div className="mt-1 text-[#ff8b82]">{String(ver.sim_error || ver.parse_error || ver.reference_error)}</div>}
          {((ver.mismatches as Record<string, unknown>[]) || []).length > 0 && (
            <pre className="mt-2 max-h-40 overflow-auto rounded bg-[#080d0a] p-2 text-[10px] text-[#ffb4ad]">{shortJson((ver.mismatches as Record<string, unknown>[]).slice(0, 6), 2500)}</pre>
          )}
        </div>
      )}
      {Boolean(res?.rtl_source) && <p className="mt-2 font-mono text-[10px] text-[#9fb0a6]">来源标记 rtl_source={String(res?.rtl_source)} · LLM 尝试轮数 {((res?.attempts_log as unknown[]) || []).length}</p>}
      {code && <pre className="mt-3 max-h-96 overflow-auto rounded-xl border border-[#1d2a23] bg-[#070b08] p-3 font-mono text-xs leading-relaxed text-[#a8f0c6]">{code}</pre>}
    </div>
  );
}

function overviewTextIverilog() {
  return "自动检测中（未安装时自动用内置 Python RTL 仿真器）";
}

function MageFrameworkCard({ gateConfigured, onGoKeys, notify }: { gateConfigured: boolean; onGoKeys: () => void; notify: (m: string) => void }) {
  const [repoUrl, setRepoUrl] = useState("https://github.com/stable-lab/MAGE.git");
  const [fetchRes, setFetchRes] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [scriptPath, setScriptPath] = useState("");
  const [allowExec, setAllowExec] = useState(false);
  const [runRes, setRunRes] = useState<Record<string, unknown> | null>(null);

  const fetchRepo = async () => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/frameworks/fetch", { repo_url: repoUrl });
      setFetchRes(r);
      const scripts = ((r.inspection as { python_scripts_sample?: string[] })?.python_scripts_sample || []);
      if (scripts.length) setScriptPath((prev) => prev || scripts[0]);
      notify(r.ok ? `仓库拉取完成（${r.method}），仅下载源码未执行任何第三方代码` : `拉取失败：${r.error}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const runRepo = async () => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/frameworks/run", { repo_url: repoUrl, script_path: scriptPath, allow_execute: allowExec, args: [] });
      setRunRes(r);
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const insp = (fetchRes?.inspection || {}) as { entries?: string[]; has_pyproject?: boolean; has_requirements?: boolean; python_scripts_sample?: string[]; readme_excerpt?: string; readme_command_hints?: string[] };

  return (
    <div className={`${CARD} p-4`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold text-[#eef4ef]">GitHub 外部 HDL 框架对接：Margo → 经核实为 <span className="text-[#c9f25c]">stable-lab/MAGE</span></div>
        <a href="https://github.com/stable-lab/MAGE" target="_blank" rel="noreferrer" className="text-xs text-[#7ce8b4] hover:underline">github.com/stable-lab/MAGE ↗</a>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-[#8a9a91]">GitHub 上没有名为 Margo 的 HDL 框架，经官方 API 检索确认你说的是 MAGE（Multi-Agent Engine for Automated RTL Code Generation，多智能体自然语言生成 RTL）。这里支持直接拉取 MAGE 或任意公开 GitHub 仓库。安全红线：拉取时不运行第三方代码、不自动 pip 安装依赖；执行必须显式勾选 allow_execute，且只有目录内真实产生 .v/.sv 文件才报告生成了 HDL。</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input value={repoUrl} onChange={(e) => setRepoUrl(e.target.value)} className={`${INPUT} min-w-[320px] flex-1`} />
        <button type="button" disabled={busy || !gateConfigured} onClick={() => void fetchRepo()} className={BTN}>{!gateConfigured ? "🔒 需先配置 API Key" : busy ? "处理中…" : "拉取/克隆 GitHub 仓库（不执行）"}</button>
        {!gateConfigured && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置 Key</button>}
      </div>
      {fetchRes && (
        <div className="mt-3 rounded-lg border border-[#1d2a23] bg-[#0a110d] p-3 text-xs">
          {fetchRes.ok ? (
            <>
              <div className="font-mono text-[#7ce8b4]">本地目录：{String(fetchRes.local_dir)} · 方式 {String(fetchRes.method)} · pyproject={String(insp.has_pyproject)} requirements={String(insp.has_requirements)}</div>
              {insp.readme_command_hints?.length ? <p className="mt-1 text-[11px] text-[#f3d48a]">README 命令线索（未执行）：{insp.readme_command_hints.join(" | ")}</p> : null}
              {insp.python_scripts_sample?.length ? (
                <details className="mt-2">
                  <summary className="cursor-pointer text-[11px] text-[#9fb0a6]">查看仓库内 Python 脚本（{insp.python_scripts_sample.length} 个样本，点击填入下方 script_path）</summary>
                  <div className="mt-1 flex flex-wrap gap-1.5">
                    {insp.python_scripts_sample.map((s) => <button key={s} type="button" onClick={() => setScriptPath(s)} className="rounded bg-[#152019] px-1.5 py-0.5 font-mono text-[10px] text-[#c9f25c]">{s}</button>)}
                  </div>
                </details>
              ) : null}
            </>
          ) : <p className="text-[#ff8b82]">{String(fetchRes.error)}</p>}
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-[#1d2a23] pt-3">
        <input value={scriptPath} onChange={(e) => setScriptPath(e.target.value)} placeholder="script_path 例如 src/xxx.py" className={`${INPUT} min-w-[240px] flex-1`} />
        <label className="flex items-center gap-2 text-xs text-[#f3d48a]">
          <input type="checkbox" checked={allowExec} onChange={(e) => setAllowExec(e.target.checked)} className="accent-[#f3d48a]" />
          我确认允许在本机执行该外部仓库脚本（allow_execute=true）
        </label>
        <button type="button" disabled={busy || !gateConfigured} onClick={() => void runRepo()} className={BTN_GHOST}>尝试运行外部脚本</button>
      </div>
      {runRes && (
        <div className="mt-3 rounded-lg border border-[#2d3f34] bg-[#0a110d] p-3 text-xs">
          <div className="font-mono text-[#9fb0a6]">executed={String(runRes.executed)} · exit_code={String(runRes.exit_code)} · 新产生/修改 HDL 文件：{(runRes.new_or_modified_hdl_files as string[])?.join(", ") || "无"}</div>
          {Boolean(runRes.stdout) && <pre className="mt-2 max-h-48 overflow-auto rounded bg-[#050806] p-2 text-[10px] text-[#7ce8b4]">{String(runRes.stdout)}</pre>}
          {Boolean(runRes.stderr || runRes.error) && <pre className="mt-2 max-h-48 overflow-auto rounded bg-[#150b0b] p-2 text-[10px] text-[#ff8b82]">{String(runRes.stderr || runRes.error)}</pre>}
        </div>
      )}
    </div>
  );
}

function SkillsCard({ boards, projectId, setProjectId, gateConfigured, onGoKeys, notify }: { boards: BoardItem[]; projectId: string; setProjectId: (s: string) => void; gateConfigured: boolean; onGoKeys: () => void; notify: (m: string) => void }) {
  const [res, setRes] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/skills/run", { project_id: projectId });
      setRes(r);
      notify("时序约束专家与外设初始化专家已输出结构化报告与 C 代码");
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const timing = (res?.timing || {}) as Record<string, unknown>;
  const periph = (res?.peripheral || {}) as Record<string, unknown>;
  const tChecks = (timing.checks || []) as { name: string; metric: string; passed: boolean; limit: string; note?: string }[];
  const pinMap = (periph.pin_map || []) as { peripheral: string; net: string; mcu_ref: string; mcu_pad_num: string }[];

  return (
    <div className={`${CARD} p-4`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-[#eef4ef]">结构化专家技能 Agent：时序约束 & 外设初始化（软硬件解耦）</div>
          <p className="mt-1 text-xs text-[#8a9a91]">从黄金网表真实提取外设网络与 MCU 焊盘号生成 STM32 HAL / AVR 寄存器 C 初始化代码；未明确的 pinmux 一律写入 unresolved 绝不瞎猜引脚。</p>
        </div>
        <div className="flex items-center gap-2">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={INPUT}>
            {boards.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
          </select>
          <button type="button" disabled={busy || !gateConfigured} onClick={() => void run()} className={BTN}>{!gateConfigured ? "🔒 需先配置 API Key" : busy ? "分析中…" : "运行专家技能分析"}</button>
          {!gateConfigured && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置 Key</button>}
        </div>
      </div>
      {res && (
        <div className="mt-4 space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {tChecks.map((c) => (
              <div key={c.name} className="rounded-lg border border-[#1d2a23] bg-[#0b120e] p-3 text-xs">
                <div className="flex items-center justify-between"><span className="font-semibold text-[#e8efe9]">{c.name}</span><VerdictBadge v={c.passed ? "pass" : "warn"} /></div>
                <p className="mt-1.5 text-[#c7d4cc]">{c.metric}</p>
                <p className="mt-1 text-[10px] text-[#6f8077]">限值：{c.limit}{c.note ? ` · ${c.note}` : ""}</p>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div>
              <div className="mb-1 flex items-center justify-between text-xs text-[#c9f25c]"><span>SDC 时序约束</span></div>
              <pre className="max-h-72 overflow-auto rounded-lg bg-[#070b08] p-3 text-[11px] text-[#a8f0c6]">{String(timing.sdc_text || "")}</pre>
              <div className="mt-2 text-xs font-semibold text-[#c9f25c]">外设引脚映射（{String(periph.target_family || "")}）</div>
              <div className="mt-1 max-h-52 overflow-auto rounded border border-[#1d2a23]">
                <table className="w-full text-left font-mono text-[10px]">
                  <thead className="bg-[#141e18] text-[#8a9a91]"><tr><th className="p-1.5">外设</th><th>网络</th><th>MCU 焊盘</th></tr></thead>
                  <tbody>{pinMap.map((r, i) => <tr key={i} className="border-t border-[#17231c]"><td className="p-1.5">{r.peripheral}</td><td>{r.net}</td><td>{r.mcu_ref}.{r.mcu_pad_num}</td></tr>)}</tbody>
                </table>
              </div>
            </div>
            <div>
              <div className="mb-1 flex items-center justify-between text-xs text-[#c9f25c]">
                <span>外设初始化 C 代码</span>
                <button type="button" onClick={() => { void navigator.clipboard?.writeText(String(periph.c_code || "")); notify("已复制 C 代码到剪贴板"); }} className="text-[10px] text-[#7ce8b4] hover:underline">复制</button>
              </div>
              <pre className="max-h-80 overflow-auto rounded-lg bg-[#070b08] p-3 font-mono text-[10px] leading-relaxed text-[#a8f0c6]">{String(periph.c_code || "")}</pre>
              {((periph.unresolved as string[]) || []).length > 0 && (
                <div className="mt-2 rounded border border-[#6b5522] bg-[#231d0d] p-2 text-[11px] text-[#f3d48a]">未决 pinmux（烧录前必须人工核对）：{(periph.unresolved as string[]).slice(0, 4).map((u, i) => <div key={i}>· {u}</div>)}</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function HilCard({ overview, gateConfigured, onGoKeys, notify }: { overview: OverviewResponse | null; gateConfigured: boolean; onGoKeys: () => void; notify: (m: string) => void }) {
  const [backend, setBackend] = useState("simulated");
  const [port, setPort] = useState("");
  const [fault, setFault] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Record<string, unknown> | null>(null);
  const [fw, setFw] = useState("");

  const run = async () => {
    setBusy(true);
    try {
      const r = await labApi.post<Record<string, unknown>>("/hil/run", { backend, port, fault });
      setRes(r);
      notify(r.backend_mode === "physical" ? "物理 HIL 测试完成" : "已在软件模拟硬件后端完成 HIL 流程（结果已如实标注 simulated）");
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const loadFw = async () => {
    const r = await labApi.get<{ content: string }>("/hil/firmware");
    setFw(r.content);
  };

  const tests = (res?.tests || []) as { id: string; name: string; passed: boolean; measured: unknown }[];
  const summary = (res?.summary || {}) as Record<string, number>;

  return (
    <div className={`${CARD} p-4`}>
      <div className="text-sm font-semibold text-[#eef4ef]">真实硬件在环（HIL）验证与软硬件解耦（HAL 抽象层）</div>
      <p className="mt-1 text-xs text-[#8a9a91]">编译好的测试逻辑只依赖统一 HAL 接口：可跑在模拟硬件后端（支持故障注入以验证韧性），也可通过串口连到烧录了桥接固件的真实开发板。未连接物理硬件时绝不声称物理 HIL 通过。</p>
      {overview && !overview.pyserial_available && (
        <p className="mt-2 rounded bg-[#231d0d] px-2.5 py-1.5 text-[11px] text-[#f3d48a]">提示：当前后端 .venv 未安装 pyserial（因此物理 COM 串口暂不可枚举），软件模拟 HIL 可直接运行。要连接真板：pip install pyserial，然后把下方桥接固件烧录到 Arduino/STM32 开发板。</p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <select value={backend} onChange={(e) => setBackend(e.target.value)} className={INPUT}>
          <option value="simulated">软件模拟硬件后端（Simulated HIL，离线可用）</option>
          <option value="auto">自动尝试串口物理板，失败则回退模拟</option>
          <option value="serial">指定物理串口（SerialHardwareBackend）</option>
        </select>
        <input value={port} onChange={(e) => setPort(e.target.value)} placeholder="COM 端口（如 COM3）" className={`${INPUT} w-32`} />
        <select value={fault} onChange={(e) => setFault(e.target.value)} className={INPUT}>
          <option value="">无故障注入（正常工况）</option>
          <option value="i2c_nack">I2C NACK 总线无应答</option>
          <option value="uart_corrupt">UART 数据干扰位翻转</option>
          <option value="wrong_device_id">传感器 WHO_AM_I 错误</option>
          <option value="stuck_gpio_low">GPIO 卡低故障</option>
          <option value="supply_droop">电源跌落（Brownout 风险）</option>
        </select>
        <button type="button" disabled={busy || !gateConfigured} onClick={() => void run()} className={BTN}>{!gateConfigured ? "🔒 需先配置 API Key" : busy ? "HIL 执行中…" : "运行 HIL 验证套件"}</button>
        {!gateConfigured && <button type="button" onClick={onGoKeys} className="text-xs text-[#f3d48a] underline">去配置 Key</button>}
        <button type="button" onClick={() => void loadFw()} className={BTN_GHOST}>{fw ? "隐藏桥接固件" : "查看可烧录到真板的 HIL 固件"}</button>
      </div>
      {fw && <pre className="mt-3 max-h-64 overflow-auto rounded-lg bg-[#070b08] p-3 font-mono text-[10px] text-[#a8f0c6]">{fw}</pre>}
      {res && (
        <div className="mt-4 space-y-3">
          <div className={`rounded-lg border p-3 text-xs ${res.physical_connected ? "border-[#2c5a45] bg-[#0e2118] text-[#7ce8b4]" : "border-[#6b5522] bg-[#231d0d] text-[#f3d48a]"}`}>
            <div className="font-semibold">{res.physical_connected ? "真实物理硬件在环 (Physical HIL)" : "软件模拟硬件环境 (Simulated HIL)"} · backend_mode={String(res.backend_mode)} · physical_connected={String(res.physical_connected)}</div>
            <p className="mt-1">{String(res.honesty_note)}</p>
            {res.fallback_reason ? <p className="mt-1 text-[11px] opacity-80">{String(res.fallback_reason)}</p> : null}
            <p className="mt-1 font-mono">结果：通过 {summary.passed}/{summary.total} · 判定 {String(res.verdict)}</p>
          </div>
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-3">
            {tests.map((t) => (
              <div key={t.id} className="rounded-lg border border-[#1d2a23] bg-[#0b120e] p-3 text-xs">
                <div className="flex items-center justify-between"><span className="font-semibold text-[#e8efe9]">{t.name}</span><VerdictBadge v={t.passed ? "pass" : "fail"} /></div>
                <pre className="mt-2 overflow-auto rounded bg-[#070b08] p-2 text-[10px] text-[#9fb0a6]">{shortJson(t.measured, 1200)}</pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
