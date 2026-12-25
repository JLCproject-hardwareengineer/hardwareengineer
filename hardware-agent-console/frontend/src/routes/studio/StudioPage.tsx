import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/lib/utils";

import { Board2DView } from "./Board2DView";
import { Board3DView } from "./Board3DView";
import { BomPanel } from "./BomPanel";
import { CliPanel } from "./CliPanel";
import { DownloadsPanel } from "./DownloadsPanel";
import { DrcPanel } from "./DrcPanel";
import { LibraryPanel } from "./LibraryPanel";
import { PinEditorPanel } from "./PinEditorPanel";
import { PipelinePanel } from "./PipelinePanel";
import { VideoPanel } from "./VideoPanel";
import { DEFAULT_PROMPT_OPTIONS, PromptPanel, type PromptOptions } from "./PromptPanel";
import {
  CLI_MODE_LABELS,
  STUDIO_API,
  STRATEGY_LABELS,
  studioApi,
  type CreateProjectBody,
  type ProjectListItem,
  type StudioHealth,
  type StudioProject,
} from "./studioApi";
import { Badge, EmptyState, Spinner } from "./ui";

type TabId = "pcb" | "model3d" | "pcb3d" | "video" | "pins" | "drc" | "bom" | "library" | "cli" | "export";

const TABS: { id: TabId; label: string }[] = [
  { id: "pcb", label: "PCB 模型" },
  { id: "model3d", label: "3D 模型" },
  { id: "pcb3d", label: "PCB 3D 预览" },
  { id: "video", label: "PCB 视频" },
  { id: "pins", label: "引脚编辑" },
  { id: "drc", label: "DRC" },
  { id: "bom", label: "BOM" },
  { id: "library", label: "元件库" },
  { id: "cli", label: "嘉立创 CLI" },
  { id: "export", label: "导出下载" },
];

const DEFAULT_PROMPT =
  "做一个 85x60mm 四层黑色沉金 STM32F103 开发板，带 AHT20 温湿度传感器、4 颗 LED、蜂鸣器、USB-C 接口、SWD 调试口和 2 组 GPIO 排针";

const FALLBACK_PRESETS = [
  { label: "STM32 四层黑金开发板", prompt: DEFAULT_PROMPT },
  { label: "ATmega328 最小系统", prompt: "ATmega328P 最小系统板，双层绿色板，60x45mm，带 3 颗 LED、晶振、按键、排针，USB-C 供电，EEPROM 存储" },
  { label: "温湿度采集板", prompt: "60x45mm 两层蓝色板，STM32F103 + AHT20 传感器 + BH1750 光照传感器，2 颗 LED，带 SWD，快速布线" },
];

function toNumber(raw: string): number | undefined {
  const s = raw.trim();
  if (!s) return undefined;
  const v = Number(s);
  if (!Number.isFinite(v) || v <= 0) return undefined;
  return v;
}

function BrandMark() {
  return (
    <div className="flex h-[32px] w-[32px] shrink-0 items-center justify-center rounded-[10px] bg-ink text-signal shadow-[0_6px_14px_-8px_rgba(24,33,30,0.7)]">
      <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="4" y="4" width="16" height="16" rx="2.5" />
        <rect x="8.2" y="8.2" width="7.6" height="7.6" rx="1" />
        <path d="M9 2.5V4M15 2.5V4M9 20v1.5M15 20v1.5M2.5 9H4M2.5 15H4M20 9h1.5M20 15h1.5" />
        <circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none" />
      </svg>
    </div>
  );
}

export function StudioPage() {
  const [health, setHealth] = useState<StudioHealth | null>(null);
  const [healthError, setHealthError] = useState("");
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT);
  const [options, setOptions] = useState<PromptOptions>(DEFAULT_PROMPT_OPTIONS);
  const [project, setProject] = useState<StudioProject | null>(null);
  const [busy, setBusy] = useState<null | "generate" | "reroute" | "drc" | "open">(null);
  const [runStart, setRunStart] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<TabId>("pcb");
  const [history, setHistory] = useState<ProjectListItem[]>([]);
  const [routeStrategy, setRouteStrategy] = useState("balanced");
  const [routeChamfer, setRouteChamfer] = useState(true);
  const projectRef = useRef<StudioProject | null>(null);
  projectRef.current = project;

  const refreshHealth = useCallback(async () => {
    try {
      const h = await studioApi.health();
      setHealth(h);
      setHealthError("");
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  const refreshHistory = useCallback(async () => {
    try {
      const res = await studioApi.listProjects();
      setHistory(res.items || []);
    } catch {
      /* history is auxiliary */
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    void refreshHistory();
  }, [refreshHealth, refreshHistory]);

  // sync the routing controls with the current project
  useEffect(() => {
    if (!project) return;
    setRouteStrategy(project.summary.strategy || "balanced");
    setRouteChamfer(Boolean(project.summary.chamfer));
  }, [project?.id, project?.summary.strategy, project?.summary.chamfer]);

  const handleGenerate = useCallback(async () => {
    if (busy) return;
    if (health?.board_creation && !health.board_creation.api_key_configured) {
      setError("创建电路板前必须配置 AI API Key（服务商或 AI Lab）");
      return;
    }
    const text = prompt.trim();
    if (text.length < 4) {
      setError("请输入至少 4 个字符的板子需求描述");
      return;
    }
    setBusy("generate");
    setRunStart(Date.now());
    setError("");
    try {
      const body: CreateProjectBody = { prompt: text, chamfer: options.chamfer };
      if (options.useAi && health?.ai.configured) body.use_ai = true;
      if (options.strategy) body.strategy = options.strategy;
      if (options.layers) body.layers = options.layers;
      const sw = toNumber(options.signalWidth);
      if (sw) body.signal_width_mm = sw;
      const pw = toNumber(options.powerWidth);
      if (pw) body.power_width_mm = pw;
      const cl = toNumber(options.clearance);
      if (cl) body.min_clearance_mm = cl;
      const proj = await studioApi.createProject(body);
      setProject(proj);
      setTab("pcb");
      void refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
      setRunStart(null);
    }
  }, [busy, prompt, options, health, refreshHistory]);

  const handleOpen = useCallback(
    async (id: string) => {
      if (busy) return;
      if (projectRef.current?.id === id) {
        setTab("pcb");
        return;
      }
      setBusy("open");
      setError("");
      try {
        const proj = await studioApi.getProject(id);
        setProject(proj);
        setTab("pcb");
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(null);
      }
    },
    [busy],
  );

  const handleDelete = useCallback(
    async (id: string) => {
      try {
        await studioApi.deleteProject(id);
        if (projectRef.current?.id === id) setProject(null);
        void refreshHistory();
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [refreshHistory],
  );

  const handleReroute = useCallback(async () => {
    const cur = projectRef.current;
    if (!cur || busy) return;
    setBusy("reroute");
    setError("");
    const patch: Record<string, unknown> = { strategy: routeStrategy, chamfer: routeChamfer };
    try {
      const proj = await studioApi.reroute(cur.id, patch);
      setProject(proj);
      void refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }, [busy, routeStrategy, routeChamfer, refreshHistory]);

  const handleRunDrc = useCallback(async () => {
    const cur = projectRef.current;
    if (!cur || busy) return;
    setBusy("drc");
    setError("");
    try {
      const res = await studioApi.runDrc(cur.id);
      setProject((prev) => (prev && prev.id === cur.id ? { ...prev, drc: res.drc, summary: res.summary } : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }, [busy]);

  const presets = health?.presets?.length ? health.presets : FALLBACK_PRESETS;
  const cliInfo = health ? CLI_MODE_LABELS[health.cli.mode] || { label: health.cli.mode, tone: "idle" as const } : null;
  const gateBlocked = Boolean(health?.board_creation && !health.board_creation.api_key_configured);

  const renderNoProject = (title: string, hint: string) => (
    <EmptyState
      title={title}
      hint={hint}
      action={
        <button type="button" onClick={() => void handleGenerate()} disabled={busy !== null || gateBlocked} className="mt-1 inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-medium text-panel transition hover:bg-ink-soft disabled:cursor-not-allowed disabled:opacity-50">
          {busy === "generate" ? <Spinner /> : null}
          {busy === "generate" ? "正在生成…" : gateBlocked ? "需先配置 API Key" : "用左侧当前指令生成"}
        </button>
      }
    />
  );

  return (
    <div className="flex h-screen flex-col gap-2.5 overflow-hidden bg-paper p-2.5 text-ink">
      {/* top bar */}
      <header className="flex h-[54px] shrink-0 items-center justify-between gap-3 rounded-2xl border border-line/90 bg-panel px-3.5 shadow-panel">
        <div className="flex min-w-0 items-center gap-3">
          <BrandMark />
          <div className="min-w-0">
            <h1 className="truncate text-[14.5px] font-semibold leading-[1.25] tracking-[-0.015em] text-ink">
              Hardware Agent Studio · PCB 板级设计工作台
            </h1>
            <div className="mt-[2px] flex items-center gap-1.5">
              <span className="eyebrow text-[7.5px] leading-none text-muted">PROMPT → SCHEMATIC → AUTO-ROUTE → DRC → PCB / 3D / VIDEO</span>
              <span className="h-[3px] w-[3px] rounded-full bg-muted/50" />
              <span className="eyebrow text-[7.5px] leading-none text-accent-dark">JLC / LCEDA LIBRARY · CLI BRIDGE</span>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <span className="hidden h-7 items-center gap-1.5 rounded-lg border border-line bg-white/75 px-2.5 text-[10.5px] text-ink-soft xl:inline-flex" title="本地镜像的嘉立创元件库元件数量">
            <span className="text-[9px] font-semibold tracking-[0.08em] text-muted">元件库</span>
            <b className="font-mono text-[11px] text-ink">{health ? health.library.total : "…"}</b>
            <span className="text-muted">· 官方封装 {health ? health.library.official_footprints : "…"}</span>
          </span>
          {cliInfo && (
            <span className="hidden h-7 items-center lg:inline-flex" title={health?.cli.note}>
              <Badge tone={cliInfo.tone}>嘉立创 CLI · {cliInfo.label}</Badge>
            </span>
          )}
          <span className="hidden h-7 items-center md:inline-flex">
            <Badge tone={health?.ai.configured ? "ok" : "idle"}>AI {health?.ai.configured ? health.ai.model || "已配置" : "本地规则模式"}</Badge>
          </span>
          <Link
            to="/"
            className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-white px-2.5 text-[11px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark"
            title="返回嘉立创硬件开发 Agent Console（PCB / SMT / 3D 建模工作流）"
          >
            ← 开发工作流
          </Link>
        </div>
      </header>

      {gateBlocked && (
        <div data-testid="studio-gate-banner" className="flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900">
          <span className="min-w-0 break-words">
            🔒 创建电路板前必须配置 AI API Key：新建工程、重新布线、引脚编辑都会被拒绝（403 api_key_required）。全部项目实例与示例已删除。
          </span>
          <Link
            to="/lab?tab=keys"
            className="shrink-0 rounded-md border border-amber-400 bg-white px-2.5 py-1 text-[10.5px] font-semibold text-amber-900 hover:border-amber-500"
          >
            去配置 API Key →
          </Link>
        </div>
      )}

      {error && (
        <div className="flex shrink-0 items-center justify-between gap-3 rounded-xl border border-red-300 bg-red-50 px-3 py-1.5 text-[11.5px] text-red-700">
          <span className="min-w-0 break-words">操作未完成：{error}</span>
          <button type="button" onClick={() => setError("")} className="shrink-0 rounded-md px-1.5 py-0.5 text-[10.5px] font-medium underline decoration-dotted hover:bg-red-100">
            关闭
          </button>
        </div>
      )}

      <div className="flex min-h-0 flex-1 gap-2.5">
        {/* left column */}
        <aside className="scroll-slim flex w-[330px] shrink-0 flex-col gap-2.5 overflow-y-auto pr-0.5 xl:w-[360px]">
          <PromptPanel
            prompt={prompt}
            onPrompt={setPrompt}
            options={options}
            onOptions={(patch) => setOptions((prev) => ({ ...prev, ...patch }))}
            presets={presets}
            busy={busy === "generate"}
            aiConfigured={Boolean(health?.ai.configured)}
            gateBlocked={gateBlocked}
            onSubmit={() => void handleGenerate()}
          />
          <PipelinePanel
            project={project}
            running={busy === "generate"}
            runStart={runStart}
            history={history}
            onOpen={(id) => void handleOpen(id)}
            onDelete={(id) => void handleDelete(id)}
            loadingProject={busy === "open"}
          />
        </aside>

        {/* main */}
        <main className="panel min-h-0 flex-1">
          <div className="flex min-h-[42px] shrink-0 flex-wrap items-center justify-between gap-1.5 border-b border-line/80 px-2.5 py-1">
            <div className="flex flex-wrap items-center gap-0.5" role="tablist" aria-label="Studio 视图">
              {TABS.map((t) => {
                const active = tab === t.id;
                return (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={active}
                    type="button"
                    onClick={() => setTab(t.id)}
                    className={cn(
                      "relative inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-[11.5px] font-medium transition",
                      active ? "bg-ink text-panel shadow-[0_6px_14px_-10px_rgba(24,33,30,0.8)]" : "text-ink-soft hover:bg-ink/[0.06]",
                    )}
                  >
                    {t.label}
                    {t.id === "drc" && project && (
                      <span
                        className={cn("h-1.5 w-1.5 rounded-full", project.summary.drc_geometry_violations === 0 && project.summary.unrouted_connections === 0 ? "bg-emerald-400" : project.summary.drc_geometry_violations > 0 ? "bg-red-400" : "bg-amber-400")}
                      />
                    )}
                    {t.id === "model3d" && project && <span className="font-mono text-[8.5px] opacity-70">STL</span>}
                    {t.id === "pcb3d" && project && <span className="font-mono text-[8.5px] opacity-70">预览</span>}
                  </button>
                );
              })}
            </div>
            <div className="flex min-w-0 items-center gap-1.5 pr-1">
              {project ? (
                <>
                  <span className="hidden max-w-[200px] truncate text-[11.5px] font-semibold text-ink sm:inline" title={project.summary.title}>
                    {project.summary.title}
                  </span>
                  <Badge tone="idle">r{project.revision}</Badge>
                  <Badge tone="accent">{project.summary.board.width_mm}×{project.summary.board.height_mm} mm · {project.summary.board.layers} 层</Badge>
                  <span className="hidden font-mono text-[9.5px] text-muted 2xl:inline">{project.id}</span>
                </>
              ) : (
                <span className="text-[10.5px] text-muted">未选择工程</span>
              )}
            </div>
          </div>

          {healthError && (
            <div className="m-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-amber-900">
              <div className="font-semibold">无法连接 Studio 后端</div>
              <div className="mt-0.5">{healthError}</div>
              <div className="mt-1">
                请先启动后端：<code className="font-mono">cd backend &amp;&amp; python -m uvicorn studio_server:app --host 127.0.0.1 --port 8010</code>
                （或运行项目根目录的 <code className="font-mono">start-studio.bat</code>）。
              </div>
              <button type="button" onClick={() => void refreshHealth()} className="mt-1.5 h-6 rounded-md border border-amber-400 bg-white px-2 text-[10.5px] font-medium text-amber-900">
                重试连接
              </button>
            </div>
          )}

          {/* ---- PCB 模型（2D 板级设计，非 3D） ---- */}
          {tab === "pcb" && (
            project ? (
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line/60 px-3 py-1.5">
                  <span className="eyebrow text-[8px] text-muted">PCB 模型 · 板级设计数据</span>
                  <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-white/80 px-2 text-[10.5px] text-muted">
                    <span>策略</span>
                    <select value={routeStrategy} onChange={(e) => setRouteStrategy(e.target.value)} className="bg-transparent text-[10.5px] font-medium text-ink outline-none" aria-label="重新布线策略">
                      <option value="fast">快速（单轮）</option>
                      <option value="balanced">均衡（推荐）</option>
                      <option value="quality">质量优先</option>
                      <option value="dense">高密过孔</option>
                    </select>
                  </label>
                  <button
                    type="button"
                    onClick={() => setRouteChamfer(!routeChamfer)}
                    className={cn(
                      "inline-flex h-7 items-center gap-1.5 rounded-lg border px-2 text-[10.5px] font-medium transition",
                      routeChamfer ? "border-accent/40 bg-accent-soft text-accent-dark" : "border-line bg-white/80 text-muted",
                    )}
                    title="45° 倒角（经 DRC 验证通过才保留）"
                  >
                    <span className={cn("h-1.5 w-1.5 rounded-full", routeChamfer ? "bg-accent" : "bg-line")} />
                    45° 倒角
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleReroute()}
                    disabled={busy !== null}
                    className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-2.5 text-[10.5px] font-semibold text-panel transition hover:bg-ink-soft disabled:opacity-50"
                  >
                    {busy === "reroute" ? <Spinner /> : (
                      <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6" />
                      </svg>
                    )}
                    {busy === "reroute" ? "重新布线中…" : "重新布线"}
                  </button>
                  <span className="text-[10px] text-muted">
                    {STRATEGY_LABELS[project.summary.strategy] || project.summary.strategy} · 布通 {project.summary.routed_connections}/{project.summary.total_connections} · {project.summary.vias} 过孔 · 线长 {project.summary.wire_length_mm} mm
                    {routeStrategy !== project.summary.strategy || routeChamfer !== project.summary.chamfer ? <b className="ml-1 text-amber-700">（参数已修改，点击「重新布线」生效）</b> : null}
                  </span>
                </div>
                <Board2DView project={project} />
              </div>
            ) : (
              renderNoProject("还没有 PCB 模型", "这是与 3D 模型分开的板级设计模型：2D 显示板框、元件轮廓、焊盘、顶/底层走线、过孔与飞线，支持图层切换、网络高亮与重新布线。制造文件（Gerber / 钻孔 / 网表）在「导出下载」中。")
            )
          )}

          {/* ---- 3D 模型（独立网格 STL/OBJ，非 PCB 设计） ---- */}
          {tab === "model3d" && (
            project ? (
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line/60 px-3 py-1.5 text-[10.5px] text-muted">
                  <span className="eyebrow text-[8px] text-muted">3D 模型 · 独立网格文件</span>
                  <span>元件 <b className="font-mono text-ink">{project.summary.components}</b></span>
                  <span>过孔 <b className="font-mono text-ink">{project.summary.vias}</b></span>
                  <span>板体 <b className="font-mono text-ink">{project.summary.board.width_mm}×{project.summary.board.height_mm}×{project.summary.board.thickness_mm} mm</b></span>
                  <span className="ml-auto flex items-center gap-1.5">
                    <a href={`${STUDIO_API}/projects/${project.id}/download/model.stl`} className="inline-flex h-6 items-center rounded-md border border-line bg-white px-2 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
                      下载 STL
                    </a>
                    <a href={`${STUDIO_API}/projects/${project.id}/download/model.obj`} className="inline-flex h-6 items-center rounded-md border border-line bg-white px-2 text-[10.5px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
                      下载 OBJ
                    </a>
                  </span>
                </div>
                <Board3DView scene={project.scene} />
              </div>
            ) : busy === "generate" ? (
              <EmptyState
                icon={<Spinner className="h-5 w-5 text-accent" />}
                title="正在生成独立 3D 模型"
                hint="解析需求 → 网表/BOM/布局 → 自动布线 → DRC → 3D 网格。均衡 / 质量优先策略需要数秒，请稍候…"
              />
            ) : (
              renderNoProject("还没有独立 3D 模型", "这里是由设计数据实时生成的独立 3D 网格（STL / OBJ，毫米单位），可用于切片 3D 打印或导入机械 CAD；与「PCB 模型」分开。想在浏览器内查看可旋转预览，请切到「PCB 3D 预览」。")
            )
          )}

          {/* ---- PCB 3D 预览模式（仅预览，不导出模型） ---- */}
          {tab === "pcb3d" && (
            project ? (
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line/60 bg-accent-soft/40 px-3 py-1.5 text-[10.5px] text-ink-soft">
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-accent/40 bg-white px-2 py-0.5 font-medium text-accent-dark">
                    <span className="h-1.5 w-1.5 rounded-full bg-accent" />PCB 3D 预览模式
                  </span>
                  <span>只读可视化 · 可旋转 / 切视角 / 切图层 · 不修改 PCB 模型</span>
                  <button type="button" onClick={() => setTab("model3d")} className="ml-auto text-[10.5px] font-medium text-accent-dark underline decoration-dotted hover:no-underline">
                    去导出 3D 模型 →
                  </button>
                </div>
                <Board3DView scene={project.scene} />
              </div>
            ) : (
              renderNoProject("还没有可预览的 PCB 3D 场景", "生成 PCB 后，这里以只读预览模式展示板子在三维空间中的样子：旋转、切换轴测/俯视/侧视/底视、开关元件/走线/焊盘/过孔/位号图层。此模式仅用于预览，导出网格请到「3D 模型」。")
            )
          )}

          {/* ---- PCB 视频 ---- */}
          {tab === "video" && (
            project ? (
              <VideoPanel project={project} />
            ) : (
              renderNoProject("还没有可生成视频的 PCB", "生成 PCB 后，这里把当前工程的真实板框、焊盘、走线、过孔与元件逐帧绘制并本地编码为 MP4：装配演示 / 3D 环绕 / 布线巡检三种风格可选。")
            )
          )}

          {/* ---- Pin editor ---- */}
          {tab === "pins" && (
            project ? (
              <PinEditorPanel
                project={project}
                busy={busy !== null}
                routeStrategy={routeStrategy}
                routeChamfer={routeChamfer}
                onApplied={(proj) => {
                  setProject(proj);
                  void refreshHistory();
                }}
                onOpenLayout={() => setTab("pcb")}
              />
            ) : (
              renderNoProject("还没有可编辑的引脚表", "生成 PCB 后，这里列出每个元件的全部焊盘、引脚名与所属网络：可逐脚改网络、新建自定义网络、在同元件内交换两脚网络，应用后自动重建网表并重新自动布线。")
            )
          )}

          {/* ---- DRC ---- */}
          {tab === "drc" && (
            project ? (
              <DrcPanel project={project} busy={busy !== null} onRerun={() => void handleRunDrc()} />
            ) : (
              renderNoProject("还没有 DRC 报告", "生成 PCB 后，这里显示几何 DRC（线宽 / 间距 / 板边 / 过孔 / 重叠）与连通性结果，并给出违规坐标与未布通清单。")
            )
          )}

          {/* ---- BOM ---- */}
          {tab === "bom" && (project ? <BomPanel project={project} /> : renderNoProject("还没有 BOM 清单", "生成 PCB 后，这里按料号与值合并列出 BOM：位号、型号、封装、立创料号、封装来源、单价、库存风险与参考总价。"))}

          {/* ---- Library (kept mounted to preserve search state) ---- */}
          <div className={cn("min-h-0 flex-1", tab === "library" ? "flex flex-col" : "hidden")}>
            <LibraryPanel />
          </div>

          {/* ---- CLI (kept mounted to preserve form state) ---- */}
          <div className={cn("min-h-0 flex-1", tab === "cli" ? "flex flex-col" : "hidden")}>
            <CliPanel project={project} />
          </div>

          {/* ---- Export ---- */}
          {tab === "export" && (project ? <DownloadsPanel project={project} onOpenCli={() => setTab("cli")} /> : renderNoProject("还没有可下载的产物", "生成 PCB 后，这里汇总 STL / OBJ / 3D 场景 JSON / Gerber+钻孔+BOM+CPL 压缩包 / BOM.csv / CPL.csv / Netlist.csv / 原理图与设计数据下载。"))}
        </main>
      </div>

      <footer className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-0.5 rounded-xl border border-line/70 bg-panel/70 px-3 py-1.5 text-[10px] leading-relaxed text-muted">
        <span>
          <b className="font-medium text-ink-soft">元件库来源声明：</b>
          {health?.attribution || "嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com"}
        </span>
        <span className="hidden xl:inline">PCB / 3D 模型 / 视频均由本地设计数据实时生成 · 无模板 · 预览非官方 3D 模型文件</span>
        <span className="ml-auto">不提供付款 / 自动下单能力 · 制造与贴片参数请人工确认</span>
      </footer>
    </div>
  );
}
