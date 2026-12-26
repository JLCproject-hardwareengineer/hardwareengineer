import { useCallback, useEffect, useState } from "react";

import { cn } from "@/lib/utils";

import {
  CLI_MODE_LABELS,
  fmtBytes,
  studioApi,
  type CliConfigView,
  type CliRunResult,
  type CliStatus,
  type PackageInfo,
  type ProjectCommands,
  type StudioProject,
} from "./studioApi";
import { Badge, CopyButton, Spinner } from "./ui";

const ACTION_RUN_ORDER = ["login", "create_project", "upload", "bom", "quote", "all"];

export function CliPanel({ project }: { project: StudioProject | null }) {
  const [status, setStatus] = useState<CliStatus | null>(null);
  const [cfg, setCfg] = useState<CliConfigView | null>(null);
  const [commands, setCommands] = useState<ProjectCommands | null>(null);
  const [pkg, setPkg] = useState<PackageInfo | null>(project?.package ?? null);
  const [actionRes, setActionRes] = useState<{ action: string; res: CliRunResult } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  const [exe, setExe] = useState("");
  const [appId, setAppId] = useState("");
  const [appKey, setAppKey] = useState("");
  const [timeoutS, setTimeoutS] = useState("120");
  const [loadedConfig, setLoadedConfig] = useState(false);

  const pid = project?.id ?? null;

  const loadStatus = useCallback(async () => {
    try {
      const st = await studioApi.cliStatus();
      setStatus(st);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  const loadCommands = useCallback(async (projectId: string) => {
    try {
      const cmds = await studioApi.projectCommands(projectId);
      setCommands(cmds);
      setStatus(cmds.cli_status);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void loadStatus();
    studioApi
      .cliGetConfig()
      .then((c) => {
        setCfg(c);
        setStatus(c.status);
        if (!loadedConfig) {
          setExe(c.executable || "");
          setAppId(c.app_id || "");
          setTimeoutS(String(c.timeout_s || 120));
          setLoadedConfig(true);
        }
      })
      .catch(() => undefined);
  }, [loadStatus, loadedConfig]);

  useEffect(() => {
    setPkg(project?.package ?? null);
    setActionRes(null);
    setError("");
    if (pid) void loadCommands(pid);
    else setCommands(null);
  }, [pid, project?.package, loadCommands]);

  const saveConfig = async () => {
    if (busy) return;
    setBusy("save");
    setError("");
    try {
      const body: { executable?: string; app_id?: string; app_key?: string; timeout_s?: number } = {
        executable: exe.trim(),
        app_id: appId.trim(),
        timeout_s: Math.max(5, Math.min(600, Number(timeoutS) || 120)),
      };
      if (appKey.trim()) body.app_key = appKey.trim();
      const c = await studioApi.cliSetConfig(body);
      setCfg(c);
      setStatus(c.status);
      setAppKey("");
      if (pid) await loadCommands(pid);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const clearConfig = async () => {
    if (busy) return;
    setBusy("save");
    setError("");
    try {
      const c = await studioApi.cliSetConfig({ executable: "", app_id: "", app_key: "", templates: {} });
      setCfg(c);
      setStatus(c.status);
      setExe("");
      setAppId("");
      setAppKey("");
      if (pid) await loadCommands(pid);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const makePackage = async () => {
    if (!pid || busy) return;
    setBusy("package");
    setError("");
    try {
      const p = await studioApi.makePackage(pid);
      setPkg(p);
      await loadCommands(pid);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const runAction = async (action: string) => {
    if (!pid || busy) return;
    setBusy(`run:${action}`);
    setError("");
    setActionRes(null);
    try {
      const res = await studioApi.runCli(pid, action);
      setActionRes({ action, res });
      if (res.cli_status) setStatus(res.cli_status);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const modeInfo = status ? CLI_MODE_LABELS[status.mode] || { label: status.mode, tone: "idle" as const } : null;
  const pkgFiles = pkg?.files || [];
  const importSteps = pkg?.import_steps || commands?.import_steps || [];
  const cmds = commands?.commands || pkg?.commands || [];

  return (
    <div className="scroll-slim min-h-0 flex-1 overflow-auto p-3.5">
      {error && <div className="mb-3 rounded-xl border border-red-300 bg-red-50 px-3 py-2 text-[11.5px] text-red-700">{error}</div>}

      {/* status */}
      <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-[12.5px] font-semibold text-ink">嘉立创 CLI 桥接状态</span>
            {modeInfo && <Badge tone={modeInfo.tone}>{modeInfo.label}</Badge>}
            {status?.authenticated && <Badge tone="ok">凭据已就绪</Badge>}
          </div>
          <button type="button" onClick={() => void loadStatus()} className="inline-flex h-6 items-center rounded-md border border-line bg-surface px-2 text-[10px] text-ink-soft transition hover:border-accent/50 hover:text-accent-dark">
            刷新状态
          </button>
        </div>
        {status ? (
          <>
            <div className="mt-2 grid gap-2 text-[11px] sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-lg border border-line/70 bg-paper/40 px-2.5 py-1.5">
                <div className="text-[9.5px] text-muted">可执行文件</div>
                <div className="mt-0.5 break-all font-mono text-[10px] text-ink">{status.binary || "未检测到"}</div>
                <div className="mt-0.5 text-[9.5px] text-muted">来源：{status.binary_origin}</div>
              </div>
              <div className="rounded-lg border border-line/70 bg-paper/40 px-2.5 py-1.5">
                <div className="text-[9.5px] text-muted">API 凭据</div>
                <div className="mt-0.5 font-mono text-[10px] text-ink">
                  APP_ID {status.credentials.app_id_set ? "已设置" : "未设置"} · APP_KEY {status.credentials.app_key_set ? "已设置" : "未设置"}
                </div>
                <div className="mt-0.5 text-[9.5px] text-muted">来源：{status.credentials.source}</div>
              </div>
              <div className="rounded-lg border border-line/70 bg-paper/40 px-2.5 py-1.5 sm:col-span-2">
                <div className="text-[9.5px] text-muted">配置文件</div>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <code className="min-w-0 flex-1 break-all font-mono text-[10px] text-ink">{status.config_path}</code>
                  <CopyButton text={status.config_path} label="复制路径" />
                </div>
              </div>
            </div>
            <p className="mt-2 text-[10.5px] leading-relaxed text-muted">{status.note}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] text-muted">探测候选：</span>
              {status.candidates.map((c) => (
                <Badge key={c.name} tone={c.found ? "ok" : "idle"} title={c.path || "未找到"}>
                  {c.name}
                  {c.found ? ` · ${c.path.split(/[\\/]/).slice(-1)[0]}` : ""}
                </Badge>
              ))}
            </div>
          </>
        ) : (
          <div className="mt-2 flex items-center gap-2 text-[11px] text-muted">
            <Spinner /> 正在读取状态…
          </div>
        )}
      </section>

      <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
        {/* config */}
        <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
          <div className="eyebrow text-muted">CLI 配置</div>
          <div className="mt-2 space-y-2">
            <label className="block">
              <span className="text-[10.5px] text-muted">可执行文件路径或命令名（JLC_CLI_BIN 优先）</span>
              <input
                value={exe}
                onChange={(e) => setExe(e.target.value)}
                placeholder="例如 jlc-cli / C:\Tools\jlc-cli\jlc-cli.exe"
                className="mt-1 h-8 w-full rounded-lg border border-line bg-surface px-2.5 font-mono text-[11px] text-ink outline-none placeholder:text-muted/70 focus:border-accent/60"
              />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="text-[10.5px] text-muted">App ID（JLC_APP_ID）</span>
                <input
                  value={appId}
                  onChange={(e) => setAppId(e.target.value)}
                  placeholder="嘉立创开放平台 App ID"
                  className="mt-1 h-8 w-full rounded-lg border border-line bg-surface px-2.5 font-mono text-[11px] text-ink outline-none placeholder:text-muted/70 focus:border-accent/60"
                />
              </label>
              <label className="block">
                <span className="text-[10.5px] text-muted">App Key（JLC_APP_KEY）</span>
                <input
                  type="password"
                  autoComplete="off"
                  value={appKey}
                  onChange={(e) => setAppKey(e.target.value)}
                  placeholder={cfg?.app_key_set ? "已设置（留空保持不变）" : "嘉立创开放平台 App Key"}
                  className="mt-1 h-8 w-full rounded-lg border border-line bg-surface px-2.5 font-mono text-[11px] text-ink outline-none placeholder:text-muted/70 focus:border-accent/60"
                />
              </label>
            </div>
            <label className="block">
              <span className="text-[10.5px] text-muted">命令超时（秒）</span>
              <input
                value={timeoutS}
                onChange={(e) => setTimeoutS(e.target.value)}
                inputMode="numeric"
                className="mt-1 h-8 w-24 rounded-lg border border-line bg-surface px-2.5 font-mono text-[11px] text-ink outline-none focus:border-accent/60"
              />
            </label>
          </div>
          <div className="mt-2.5 flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void saveConfig()}
              disabled={busy === "save"}
              className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-medium text-panel transition hover:bg-ink-soft disabled:opacity-50"
            >
              {busy === "save" ? <Spinner /> : null}
              保存配置
            </button>
            <button
              type="button"
              onClick={() => void clearConfig()}
              disabled={busy === "save"}
              className="inline-flex h-7 items-center rounded-lg border border-line bg-surface px-2.5 text-[11px] text-ink-soft transition hover:border-accent/50 disabled:opacity-50"
            >
              清空配置
            </button>
          </div>
          <p className="mt-2 text-[10px] leading-relaxed text-muted">
            环境变量 <code className="font-mono">JLC_CLI_BIN</code> / <code className="font-mono">JLC_APP_ID</code> / <code className="font-mono">JLC_APP_KEY</code> 优先于本表单；未配置凭据或 CLI 时不会实际执行命令，只生成可复制的命令与工程包。自动探测到的嘉立创EDA专业版客户端不会被无凭据调用。
          </p>
        </section>

        {/* commands */}
        <section className="rounded-xl border border-line/80 bg-surface/80 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[12.5px] font-semibold text-ink">嘉立创建工程命令（{cmds.length || 5}）</div>
              <div className="mt-0.5 text-[10.5px] text-muted">命令行与本地工程包联动：在嘉立创里面建工程、上传制造文件、同步 BOM、获取报价</div>
            </div>
            {pid && (
              <button
                type="button"
                onClick={() => void makePackage()}
                disabled={busy === "package"}
                className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-ink px-3 text-[11px] font-medium text-panel transition hover:bg-ink-soft disabled:opacity-50"
              >
                {busy === "package" ? <Spinner /> : null}
                {pkg ? "重新生成嘉立创工程包" : "生成嘉立创工程包"}
              </button>
            )}
          </div>

          {!pid ? (
            <div className="mt-2 rounded-lg border border-dashed border-line bg-paper/40 px-3 py-4 text-center text-[11px] text-muted">
              先生成一块 PCB 板（左侧输入指令并运行），这里会自动给出针对该工程的 嘉立创 CLI 命令、安装介质与本地工程包。
            </div>
          ) : (
            <div className="scroll-slim mt-2 max-h-[318px] space-y-1.5 overflow-auto pr-1">
              {(cmds.length
                ? cmds
                : ACTION_RUN_ORDER.filter((a) => a !== "all").map((a) => ({ id: a, label: a, argv: [], command: "生成中…", requires_credentials: true, optional: a === "quote" }))
              ).map((c) => (
                <li key={c.id} className="rounded-lg border border-line/70 bg-paper/35 p-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <Badge tone={c.id === "create_project" ? "accent" : "idle"}>{c.id}</Badge>
                      <span className="text-[11px] font-medium text-ink">{c.label}</span>
                    </div>
                    <CopyButton text={c.command} />
                  </div>
                  <pre className="scroll-slim mt-1.5 overflow-x-auto whitespace-pre-wrap break-all rounded-md bg-[#151b18] px-2 py-1.5 font-mono text-[10px] leading-relaxed text-[#d8e4dc]">
                    {c.command}
                  </pre>
                </li>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* package */}
      {pid && (
        <section className="mt-3 rounded-xl border border-line/80 bg-surface/80 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[12.5px] font-semibold text-ink">本地工程包（可导入嘉立创EDA专业版）</div>
              <div className="mt-0.5 text-[10.5px] text-muted">
                jlc_project.json · BOM / CPL / Netlist · gerber.zip · board_3d.stl · jlc_create_project.bat / .sh
              </div>
            </div>
            {pkg && (
              <div className="flex items-center gap-1.5">
                <CopyButton text={pkg.dir} label="复制目录路径" />
              </div>
            )}
          </div>

          {!pkg ? (
            <div className="mt-2 rounded-lg border border-dashed border-line bg-paper/40 px-3 py-3 text-[11px] leading-relaxed text-muted">
              尚未生成工程包。点击上方「生成嘉立创工程包」，会在本地写出：工程清单 jlc_project.json（含全部立创 C 号料号）、BOM.csv、CPL.csv、Netlist.csv、gerber.zip、board_3d.stl、schematic.json、design.json，以及一键建工程脚本 <code className="font-mono">jlc_create_project.bat / .sh</code> 和导入说明 README.txt。
            </div>
          ) : (
            <div className="mt-2.5 grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <div>
                <div className="eyebrow mb-1.5 text-muted">工程包目录</div>
                <code className="block break-all rounded-lg border border-line/70 bg-paper/50 px-2.5 py-1.5 font-mono text-[10px] text-ink">{pkg.dir}</code>
                <div className="eyebrow mb-1.5 mt-3 text-muted">文件（{pkgFiles.length}）</div>
                <ul className="scroll-slim max-h-[230px] space-y-1 overflow-auto pr-1">
                  {pkgFiles.map((f) => {
                    const isScript = f.name.endsWith(".bat") || f.name.endsWith(".sh");
                    return (
                      <li key={f.name} className="flex items-center justify-between gap-2 rounded-lg border border-line/60 bg-surface px-2 py-1">
                        <span className="flex min-w-0 items-center gap-1.5">
                          <Badge tone={isScript ? "accent" : "idle"}>{f.name.split(".").pop()}</Badge>
                          <span className="truncate font-mono text-[10.5px] text-ink">{f.name}</span>
                        </span>
                        <span className="flex shrink-0 items-center gap-1.5">
                          <span className="font-mono text-[9.5px] text-muted">{fmtBytes(f.size)}</span>
                          <a
                            href={studioApi.packageFileUrl(pid, f.name)}
                            className="inline-flex h-6 items-center rounded-md border border-line bg-surface px-1.5 text-[10px] font-medium text-ink-soft transition hover:border-accent/50 hover:text-accent-dark"
                          >
                            下载
                          </a>
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </div>
              <div>
                <div className="eyebrow mb-1.5 text-muted">在嘉立创里面建工程 · 导入步骤</div>
                <ol className="space-y-1.5 text-[11px] leading-relaxed text-ink-soft">
                  {importSteps.map((s, i) => (
                    <li key={i} className="flex gap-2">
                      <span className="mt-[1px] flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[9px] font-semibold text-panel">{i + 1}</span>
                      <span>{s}</span>
                    </li>
                  ))}
                </ol>
                <div className="mt-2.5 rounded-lg border border-line/70 bg-paper/45 px-2.5 py-2 text-[10.5px] leading-relaxed text-muted">
                  料号已带立创商城 C 号（如 <code className="font-mono">C8734</code>），在嘉立创EDA专业版中可直接按料号搜索调用官方封装；工程清单里的 <code className="font-mono">parts</code> 字段列出了本板全部 C 号、型号、封装与来源。
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {/* actions */}
      {pid && (
        <section className="mt-3 rounded-xl border border-line/80 bg-surface/80 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[12.5px] font-semibold text-ink">通过 CLI 执行（在嘉立创建工程 / 上传 / 同步 BOM / 报价）</div>
              <div className="mt-0.5 text-[10.5px] text-muted">
                仅在检测到 CLI 且配置了凭据时才会真正执行子进程，并如实回显退出码 / stdout / stderr；否则只返回可复制命令。
              </div>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {ACTION_RUN_ORDER.map((a) => {
              const label = a === "all" ? "全部执行" : (status?.actions.find((x) => x.id === a)?.label || a);
              const isBusy = busy === `run:${a}`;
              return (
                <button
                  key={a}
                  type="button"
                  onClick={() => void runAction(a)}
                  disabled={busy !== null}
                  className={cn(
                    "inline-flex h-7 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium transition disabled:opacity-50",
                    a === "create_project" || a === "all"
                      ? "border-ink bg-ink text-panel hover:bg-ink-soft"
                      : "border-line bg-surface text-ink-soft hover:border-accent/50 hover:text-accent-dark",
                  )}
                >
                  {isBusy && <Spinner />}
                  {label}
                </button>
              );
            })}
          </div>

          {actionRes && (
            <div className="mt-2.5">
              {actionRes.res.executed ? (
                <div className="rounded-lg border border-line bg-paper/40 p-2.5">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <Badge tone={actionRes.res.ok ? "ok" : "err"}>{actionRes.res.ok ? "执行成功" : "执行失败"}</Badge>
                    <span className="font-mono text-[10px] text-ink-soft">action = {actionRes.res.action}</span>
                    <span className="break-all font-mono text-[10px] text-muted">{actionRes.res.binary}</span>
                  </div>
                  {(actionRes.res.results || []).map((r, i) => (
                    <div key={i} className="mt-2 rounded-lg border border-line/70 bg-surface p-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[10px] text-ink">$ {r.command}</span>
                        <Badge tone={r.ok ? "ok" : "err"}>exit {r.exit_code}</Badge>
                      </div>
                      {r.stdout && (
                        <pre className="scroll-slim mt-1.5 max-h-[160px] overflow-auto whitespace-pre-wrap break-all rounded-md bg-[#151b18] px-2 py-1.5 font-mono text-[10px] leading-relaxed text-[#d8e4dc]">{r.stdout}</pre>
                      )}
                      {r.stderr && (
                        <pre className="scroll-slim mt-1 max-h-[100px] overflow-auto whitespace-pre-wrap break-all rounded-md bg-[#2a1714] px-2 py-1.5 font-mono text-[10px] leading-relaxed text-[#f3c9c2]">{r.stderr}</pre>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-[11px] leading-relaxed text-amber-900">
                  <div className="font-medium">未实际执行：{actionRes.res.reason || "缺少 CLI 或凭据"}</div>
                  {!!(actionRes.res.commands && actionRes.res.commands.length) && (
                    <ul className="mt-1.5 space-y-1.5">
                      {actionRes.res.commands.map((c) => (
                        <li key={c.id} className="rounded-md border border-amber-200 bg-surface/70 p-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[10.5px] font-medium text-amber-900">{c.label}</span>
                            <CopyButton text={c.command} />
                          </div>
                          <pre className="scroll-slim mt-1 overflow-x-auto whitespace-pre-wrap break-all font-mono text-[10px] text-ink-soft">{c.command}</pre>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="mt-1.5 text-[10.5px]">
                    把命令复制到已安装嘉立创 CLI 并配置好凭据的终端执行，或在上方「CLI 配置」填入可执行文件与凭据后重试。
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      <div className="mt-3 rounded-xl border border-line/70 bg-paper/50 px-3 py-2 text-[10.5px] leading-relaxed text-muted">
        <b className="font-medium text-ink-soft">来源声明：</b>
        {status?.attribution || "嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com"}。本工作台不捆绑嘉立创 CLI 与 API 凭据，不提供付款 / 自动下单能力；工程包与命令仅供在嘉立创EDA及官方工具中建工程、核对与后续人工确认。
      </div>
    </div>
  );
}
