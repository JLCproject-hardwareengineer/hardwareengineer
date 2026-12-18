import { ArrowRightIcon, CubeIcon, ReaderIcon } from "@radix-ui/react-icons";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { outputDownloadUrl } from "@/api/hardware";
import type { GeneratedFile } from "@/api/types";
import { cn } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { useHardwareGuards } from "../hardware/hooks";

function formatBytes(size: number): string {
  if (!Number.isFinite(size) || size <= 0) {
    return "0 B";
  }
  if (size < 1024) {
    return `${size} B`;
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KB`;
  }
  return `${(size / (1024 * 1024)).toFixed(2)} MB`;
}

interface PreviewState {
  name: string;
  loading: boolean;
  text: string;
  error: string | null;
}

/**
 * Generation workbench dialog: renders the cumulative PCB / SMT / 3D-modeling
 * generation sections unlocked by user-driven steps plus every downloadable
 * engineering file (Gerber manifest, BOM, placement, STL, placement program…).
 */
export function GenerationDialog() {
  const open = useHardwareRunStore((state) => state.generationDialogOpen);
  const setOpen = useHardwareRunStore((state) => state.setGenerationDialogOpen);
  const runId = useHardwareRunStore((state) => state.runId);
  const { snapshot } = useHardwareGuards();

  const [preview, setPreview] = useState<PreviewState | null>(null);

  useEffect(() => {
    if (!open) {
      setPreview(null);
    }
  }, [open]);

  const generation = snapshot?.artifacts.generation ?? null;
  const outputs = snapshot?.artifacts.outputs ?? [];
  const sections = generation?.sections ?? [];

  async function openPreview(file: GeneratedFile) {
    if (!runId) {
      return;
    }
    setPreview({ name: file.name, loading: true, text: "", error: null });
    try {
      const response = await fetch(outputDownloadUrl(runId, file.name));
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const text = await response.text();
      setPreview({
        name: file.name,
        loading: false,
        text: text.length > 6000 ? `${text.slice(0, 6000)}\n…（已截断，下载查看完整内容）` : text,
        error: null,
      });
    } catch (error) {
      setPreview({
        name: file.name,
        loading: false,
        text: "",
        error: error instanceof Error ? error.message : "预览失败",
      });
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => setOpen(next)}
    >
      <DialogContent className="max-w-[1040px] p-0" data-testid="generation-dialog">
        <div className="border-b border-line/80 px-5 py-4">
          <DialogHeader>
            <div className="flex flex-wrap items-center gap-2">
              <span className="eyebrow text-[8px] text-muted">GENERATION WORKBENCH</span>
              {generation && (
                <span className="rounded-full border border-line bg-white px-2 py-[2px] font-mono text-[8px] font-semibold text-ink-soft">
                  {generation.kind} · {generation.completed_steps}/{generation.total_steps} STEPS
                </span>
              )}
              <span className="rounded-full border border-[#C9D8D0] bg-[#F4FAF7] px-2 py-[2px] font-mono text-[8px] font-semibold text-[#0A5A43]">
                {outputs.length} FILES
              </span>
            </div>
            <DialogTitle>{generation?.title ?? "生成产物工作台"}</DialogTitle>
            <DialogDescription>
              {generation?.subtitle ??
                "随着你逐条发送请求推进步骤，PCB / SMT 贴片 / 3D 建模的工程结果与可下载文件会逐步解锁。"}
              {generation?.generated_at ? ` · 更新于 ${generation.generated_at}` : ""}
            </DialogDescription>
          </DialogHeader>
        </div>

        <div className="grid max-h-[70vh] grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] gap-0 overflow-hidden">
          {/* Sections */}
          <div className="scroll-slim min-h-0 space-y-2.5 overflow-y-auto border-r border-line/70 p-4">
            {sections.length === 0 && (
              <div className="rounded-xl border border-dashed border-line bg-white/60 px-4 py-6 text-center text-[11px] leading-relaxed text-muted">
                还没有生成内容。在左侧输入请求并发送，Agent 执行第 1 步后会在这里逐步累积生成结果。
              </div>
            )}
            {sections.map((section, index) => (
              <article
                key={section.key}
                data-testid={`generation-section-${section.key}`}
                className="rounded-xl border border-line/85 bg-white px-3.5 py-3 shadow-[0_1px_1px_rgba(24,33,30,0.03)]"
              >
                <div className="flex items-start gap-2">
                  <span className="mt-[1px] flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-ink text-[9px] font-bold text-signal">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-[12px] font-semibold leading-[1.35] text-ink">{section.title}</div>
                    <div className="mt-[2px] text-[10.5px] leading-[1.55] text-muted">{section.summary}</div>
                  </div>
                </div>

                {section.items.length > 0 && (
                  <dl className="mt-2.5 grid grid-cols-2 gap-x-3 gap-y-1.5">
                    {section.items.map((item) => (
                      <div
                        key={`${section.key}-${item.label}`}
                        className="min-w-0 rounded-lg border border-line/60 bg-[#FCFBF8] px-2 py-1.5"
                      >
                        <dt className="eyebrow text-[7px] text-muted">{item.label}</dt>
                        <dd
                          className="mt-[2px] truncate font-mono text-[10.5px] font-semibold text-ink"
                          title={item.value}
                        >
                          {item.value}
                        </dd>
                        {item.detail && (
                          <div className="mt-[2px] truncate text-[9px] text-muted" title={item.detail}>
                            {item.detail}
                          </div>
                        )}
                      </div>
                    ))}
                  </dl>
                )}

                {section.table && (
                  <div className="mt-2.5 overflow-hidden rounded-lg border border-line/75">
                    <div className="flex items-center justify-between border-b border-line/70 bg-[#F7F4ED] px-2.5 py-1.5">
                      <span className="text-[10px] font-semibold text-ink-soft">{section.table.title}</span>
                      <span className="font-mono text-[8.5px] text-muted">
                        {section.table.rows.length} ROWS
                      </span>
                    </div>
                    <div className="scroll-slim max-h-[190px] overflow-auto">
                      <table className="w-full border-collapse text-left">
                        <thead className="sticky top-0 bg-[#FBF9F4]">
                          <tr>
                            {section.table.columns.map((column) => (
                              <th
                                key={column}
                                className="border-b border-line/70 px-2 py-1 text-[8.5px] font-semibold uppercase tracking-[0.04em] text-muted"
                              >
                                {column}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {section.table.rows.map((row, rowIndex) => (
                            <tr key={rowIndex} className="border-b border-line/45 last:border-b-0">
                              {row.map((cell, cellIndex) => (
                                <td
                                  key={cellIndex}
                                  className="max-w-[170px] truncate px-2 py-[5px] font-mono text-[9.5px] text-ink-soft"
                                  title={cell}
                                >
                                  {cell}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </article>
            ))}
          </div>

          {/* Outputs + preview */}
          <div className="scroll-slim min-h-0 overflow-y-auto p-4">
            <div className="mb-2 flex items-center gap-2">
              <CubeIcon className="h-3.5 w-3.5 text-accent-dark" />
              <span className="text-[11.5px] font-semibold text-ink">可下载工程文件</span>
              <span className="font-mono text-[9px] text-muted">{outputs.length} FILES</span>
            </div>

            {outputs.length === 0 && (
              <div className="rounded-xl border border-dashed border-line bg-white/60 px-3 py-5 text-center text-[10.5px] leading-relaxed text-muted">
                完成对应步骤后解锁可下载文件（Gerber 清单、网表、BOM、坐标、贴片程序、STL 等）。
              </div>
            )}

            <ul className="space-y-1.5">
              {outputs.map((file) => {
                const active = preview?.name === file.name;
                return (
                  <li
                    key={file.name}
                    data-testid={`output-file-${file.name}`}
                    className={cn(
                      "rounded-xl border bg-white px-2.5 py-2 transition",
                      active ? "border-accent bg-[#F4FAF7]" : "border-line/80",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-ink/[0.06] px-1.5 py-[1px] font-mono text-[8px] font-semibold uppercase text-ink-soft">
                        {file.kind}
                      </span>
                      <span className="min-w-0 flex-1 truncate font-mono text-[10.5px] font-semibold text-ink">
                        {file.name}
                      </span>
                      <span className="shrink-0 font-mono text-[8.5px] text-muted">
                        {formatBytes(file.size_bytes)}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2">
                      <span className="min-w-0 flex-1 truncate text-[9.5px] text-muted" title={file.description}>
                        第 {file.step_order} 步 · {file.description}
                      </span>
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          data-testid={`output-preview-${file.name}`}
                          disabled={!runId}
                          onClick={() => void openPreview(file)}
                          className="inline-flex h-[22px] items-center gap-1 rounded-md border border-line bg-white px-1.5 text-[9px] font-medium text-ink-soft transition hover:border-[#BDB6A7] hover:text-ink disabled:opacity-45"
                        >
                          <ReaderIcon className="h-2.5 w-2.5" />
                          预览
                        </button>
                        {runId && (
                          <a
                            data-testid={`output-download-${file.name}`}
                            href={outputDownloadUrl(runId, file.name)}
                            download={file.name}
                            className="inline-flex h-[22px] items-center gap-1 rounded-md border border-ink bg-ink px-1.5 text-[9px] font-semibold text-white transition hover:bg-ink-soft"
                          >
                            <ArrowRightIcon className="h-2.5 w-2.5 rotate-90" />
                            下载
                          </a>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>

            {preview && (
              <div className="mt-3 rounded-xl border border-line/85 bg-white" data-testid="output-preview-pane">
                <div className="flex items-center justify-between border-b border-line/70 px-2.5 py-1.5">
                  <span className="truncate font-mono text-[9.5px] font-semibold text-ink">
                    预览 · {preview.name}
                  </span>
                  <button
                    type="button"
                    aria-label="关闭预览"
                    onClick={() => setPreview(null)}
                    className="text-[9px] font-medium text-muted hover:text-ink"
                  >
                    关闭
                  </button>
                </div>
                <div className="scroll-slim max-h-[240px] overflow-auto p-2.5">
                  {preview.loading ? (
                    <div className="text-[10px] text-muted">正在读取生成文件…</div>
                  ) : preview.error ? (
                    <div className="text-[10px] text-[#A53322]">预览失败：{preview.error}</div>
                  ) : (
                    <pre className="whitespace-pre-wrap break-all font-mono text-[9.5px] leading-[1.55] text-ink-soft">
                      {preview.text}
                    </pre>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-line bg-[#F6F3EC] px-5 py-2.5">
          <span className="font-mono text-[8.5px] text-muted">
            GET /api/hardware/runs/:run_id/outputs/:file_name · 随步骤完成解锁
          </span>
          <Button variant="secondary" size="sm" onClick={() => setOpen(false)}>
            关闭
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
