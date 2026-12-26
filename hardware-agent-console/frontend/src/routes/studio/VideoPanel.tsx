import { useCallback, useEffect, useState } from "react";

import { cn } from "@/lib/utils";

import {
  STUDIO_API,
  fmtBytes,
  studioApi,
  type StudioProject,
  type VideoItem,
  type VideoResult,
} from "./studioApi";
import { Spinner } from "./ui";

type StyleId = "assembly" | "orbit" | "inspect";

const STYLES: { id: StyleId; label: string; subtitle: string; icon: string; hint: string }[] = [
  {
    id: "assembly",
    label: "装配演示",
    subtitle: "ASSEMBLY",
    icon: "M4 7h16M4 12h10M4 17h6",
    hint: "基板 → 焊盘 → 走线 → 元件逐步呈现，完整展示这块 PCB 的构建过程",
  },
  {
    id: "orbit",
    label: "3D 环绕",
    subtitle: "ORBIT",
    icon: "M12 3 3 7.5v9L12 21l9-4.5v-9L12 3Zm0 0v9m0 0 9-4.5M12 12 3 7.5",
    hint: "倾斜视角的板体缓慢旋转，查看元件高度与铜层分布（伪 3D 预览，非导出模型）",
  },
  {
    id: "inspect",
    label: "布线巡检",
    subtitle: "INSPECT",
    icon: "M4 16c4 0 4-8 8-8s4 8 8 8M4 8h4m8 8h4",
    hint: "逐网络高亮走线，快速检查每个网络的布线路径与连通关系",
  },
];

export function VideoPanel({ project }: { project: StudioProject }) {
  const [style, setStyle] = useState<StyleId>("assembly");
  const [seconds, setSeconds] = useState(6);
  const [fps, setFps] = useState(15);
  const [busy, setBusy] = useState<StyleId | null>(null);
  const [result, setResult] = useState<VideoResult | null>(null);
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const res = await studioApi.listVideos(project.id);
      setVideos(res.items);
    } catch {
      setVideos([]);
    }
  }, [project.id]);

  useEffect(() => {
    setResult(null);
    setError("");
    void refresh();
  }, [project.id, refresh]);

  const generate = useCallback(
    async (which: StyleId) => {
      setBusy(which);
      setError("");
      try {
        const r = await studioApi.renderVideo(project.id, { style: which, seconds, fps });
        setResult(r);
        setStyle(which);
        await refresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(null);
      }
    },
    [project.id, seconds, fps, refresh],
  );

  const activeResult = result && videos.some((v) => v.style === result.style) ? result : null;
  const playSrc = activeResult ? activeResult.download : videos.find((v) => v.style === style)?.download;

  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-[12.5px] font-semibold text-ink">PCB 视频 · 由当前工程真实数据本地渲染</div>
          <div className="mt-0.5 text-[11px] text-muted">
            工程 {project.id} · 板框 {project.summary.board.width_mm}×{project.summary.board.height_mm} mm · 不使用任何外部 3D 模型或在线渲染服务
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10.5px] text-muted">
            时长
            <select
              value={seconds}
              onChange={(e) => setSeconds(Number(e.target.value))}
              className="bg-transparent font-medium text-ink outline-none"
              aria-label="视频时长"
            >
              {[3, 6, 10, 15].map((v) => <option key={v} value={v}>{v} 秒</option>)}
            </select>
          </label>
          <label className="flex h-7 items-center gap-1 rounded-lg border border-line bg-surface/80 px-2 text-[10.5px] text-muted">
            帧率
            <select
              value={fps}
              onChange={(e) => setFps(Number(e.target.value))}
              className="bg-transparent font-medium text-ink outline-none"
              aria-label="视频帧率"
            >
              {[10, 15, 24, 30].map((v) => <option key={v} value={v}>{v} fps</option>)}
            </select>
          </label>
        </div>
      </div>

      {error && (
        <div className="mt-2 rounded-lg border border-red-300 bg-red-50 px-3 py-1.5 text-[11px] text-red-700">
          生成失败：{error}
        </div>
      )}

      <div className="mt-3 grid gap-2.5 lg:grid-cols-3">
        {STYLES.map((s) => {
          const ready = videos.find((v) => v.style === s.id);
          const active = style === s.id;
          return (
            <button
              key={s.id}
              type="button"
              onClick={() => setStyle(s.id)}
              className={cn(
                "group rounded-xl border p-3 text-left transition",
                active ? "border-accent/50 bg-accent-soft" : "border-line/80 bg-surface/85 hover:border-accent/40 hover:bg-surface",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-paper/70 text-ink-soft">
                  <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                    <path d={s.icon} />
                  </svg>
                </span>
                {ready ? <span className="font-mono text-[9px] text-emerald-700">已生成</span> : <span className="font-mono text-[9px] text-muted">未生成</span>}
              </div>
              <div className="mt-2 flex items-baseline gap-1.5">
                <span className="text-[12px] font-semibold text-ink">{s.label}</span>
                <span className="eyebrow text-[8px] text-muted">{s.subtitle}</span>
              </div>
              <div className="mt-1 text-[10.5px] leading-relaxed text-muted">{s.hint}</div>
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-line/80 bg-surface/75 px-3 py-2">
        <button
          type="button"
          onClick={() => void generate(style)}
          disabled={busy !== null}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-semibold text-panel transition hover:bg-ink-soft disabled:opacity-50"
        >
          {busy === style ? <Spinner /> : (
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="currentColor"><path d="M8 5v14l11-7z" /></svg>
          )}
          {busy === style ? "正在渲染…" : `生成${STYLES.find((s) => s.id === style)?.label}视频`}
        </button>
        <span className="text-[10.5px] text-muted">
          {seconds} 秒 · {fps} fps · 逐帧绘制 + 本地编码 · 无模板 / 无外部素材
        </span>
        {activeResult && (
          <span className="ml-auto font-mono text-[9.5px] text-muted">
            {fmtBytes(activeResult.bytes)} · {activeResult.frames} 帧 · {activeResult.seconds}s
          </span>
        )}
      </div>

      <div className="mt-3 grid gap-2.5 lg:grid-cols-[1fr_240px]">
        <div className="overflow-hidden rounded-xl border border-line/80 bg-[#0e1214]">
          <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5">
            <span className="text-[10.5px] font-medium text-white/80">视频预览</span>
            {playSrc && (
              <a
                href={playSrc}
                download
                className="inline-flex h-6 items-center rounded-md border border-white/20 px-2 text-[10px] font-medium text-white/80 hover:bg-surface/10"
              >
                下载 MP4
              </a>
            )}
          </div>
          {playSrc ? (
            <video
              key={playSrc}
              controls
              autoPlay={false}
              loop
              muted
              className="block aspect-video w-full bg-black"
              src={playSrc}
            />
          ) : (
            <div className="flex aspect-video w-full flex-col items-center justify-center gap-1.5 text-white/50">
              <svg viewBox="0 0 24 24" className="h-9 w-9" fill="none" stroke="currentColor" strokeWidth="1.2">
                <rect x="3" y="5" width="18" height="14" rx="2" />
                <path d="M10 9l5 3-5 3V9Z" />
              </svg>
              <span className="text-[11px]">选择风格并点击「生成视频」</span>
            </div>
          )}
        </div>
        <div className="rounded-xl border border-line/80 bg-surface/75 p-3">
          <div className="eyebrow text-muted">视频来源</div>
          <ul className="mt-2 space-y-1.5 text-[10.5px] leading-relaxed text-ink-soft">
            <li>· 板框 / 厚度 / 阻焊颜色</li>
            <li>· 焊盘 / 过孔 / 安装孔</li>
            <li>· 顶底层走线与网络</li>
            <li>· 元件本体与位号</li>
          </ul>
          <div className="mt-3 border-t border-line/70 pt-2 text-[10px] leading-relaxed text-muted">
            全部帧由本地设计数据逐帧绘制，经 ffmpeg 编码为 MP4。3D 环绕为伪 3D 预览，非官方 3D 模型文件。
          </div>
          <div className="mt-2 text-[9.5px] text-muted">
            直接打开：<code className="font-mono">{STUDIO_API}/projects/{project.id}/download/video-{style}</code>
          </div>
        </div>
      </div>
    </div>
  );
}
