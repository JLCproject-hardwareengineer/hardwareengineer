import { useEffect, useMemo, useRef, useState } from "react";

import { wbApi } from "../wbApi";
import type { LegacyResult, ScreenProps } from "../wbTypes";
import { CARD, INPUT, ScreenShell, WbBadge, WbButton, WbError, WbGateNotice, WbSpinner, errText, useLoad } from "../ui";

export function LegacyScreen({ params, notify, gateLocked }: ScreenProps) {
  const { data, error, loading, reload } = useLoad(() => wbApi.legacyCommands(), []);
  const [filter, setFilter] = useState("");
  const [args, setArgs] = useState(params.args ?? "");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<LegacyResult | null>(null);
  const [runError, setRunError] = useState("");
  const autoRef = useRef(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const run = async (raw: string) => {
    const cmd = raw.trim();
    if (!cmd) return;
    if (gateLocked) {
      setRunError("未配置 API Key：命令行桥接已被锁定（403 api_key_required）");
      return;
    }
    setRunning(true);
    setRunError("");
    try {
      const res = await wbApi.legacyRun(cmd);
      setResult(res);
      notify(`legacy ${cmd} → 退出码 ${res.exit_code} · ${res.ms} ms`, res.ok ? "ok" : "err");
    } catch (e) {
      setRunError(errText(e));
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    if (autoRef.current) return;
    const initial = (params.args ?? "").trim();
    if (!initial) return;
    autoRef.current = true;
    setArgs(initial);
    void run(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.args]);

  const commands = data?.commands || [];
  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter((c) => `${c.name} ${c.description}`.toLowerCase().includes(q));
  }, [commands, filter]);

  return (
    <ScreenShell
      eyebrow="LEGACY CLI · 原命令行程序桥接"
      title="命令行桥接"
      subtitle={
        data
          ? `${data.available ? "桥接可用" : "桥接不可用"} · ${data.count} 条原命令 · 与图形界面共用同一后端`
          : "读取原命令行程序命令表…"
      }
      actions={<WbButton onClick={reload}>刷新命令表</WbButton>}
    >
      {loading && !data && <WbSpinner label="枚举原命令行命令…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {gateLocked && (
        <div className="mb-3">
          <WbGateNotice hint="旧版命令行桥接（hw_audit / 生成 / 导出）已被锁定：配置 API Key 后才能执行。" />
        </div>
      )}
      {data && (
        <div className="grid gap-3 lg:grid-cols-[320px_1fr]">
          <div className={`${CARD} flex min-h-0 flex-col p-3`}>
            <input
              className={`${INPUT} w-full`}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder={`筛选 ${commands.length} 条命令`}
              aria-label="filter legacy commands"
            />
            <div className="scroll-slim mt-2 max-h-[460px] overflow-y-auto pr-1">
              {filtered.map((c) => (
                <button
                  key={c.name}
                  type="button"
                  onClick={() => {
                    setArgs(c.subcommands && c.subcommands.length ? `${c.name} ${c.subcommands[0]} ` : `${c.name} `);
                    inputRef.current?.focus();
                  }}
                  className="block w-full border-b border-[#1a241f] px-1 py-1.5 text-left hover:bg-[#17211c]"
                >
                  <div className="font-mono text-[11px] text-[#7ce8b4]">{c.name}</div>
                  <div className="line-clamp-1 text-[10px] text-[#8a9a91]">{c.description}</div>
                  {c.subcommands && c.subcommands.length > 0 && (
                    <div className="mt-0.5 font-mono text-[9px] text-[#5f6f67]">{c.subcommands.join(" · ")}</div>
                  )}
                </button>
              ))}
              {filtered.length === 0 && <div className="py-4 text-center font-mono text-[11px] text-[#5f6f67]">没有匹配的命令</div>}
            </div>
          </div>

          <div className="flex min-w-0 flex-col gap-3">
            <div className={`${CARD} p-3`}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs text-[#c9f25c]">hw_audit</span>
                <input
                  ref={inputRef}
                  className={`${INPUT} min-w-[220px] flex-1`}
                  value={args}
                  onChange={(e) => setArgs(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void run(args);
                  }}
                  placeholder="参数，例如 engine list / calc run … / --help"
                  aria-label="legacy args"
                />
                <WbButton variant="primary" onClick={() => void run(args)} disabled={running || !args.trim() || gateLocked}>
                  {gateLocked ? "🔒 需先配置 API Key" : running ? "执行中…" : "运行"}
                </WbButton>
              </div>
              <div className="mt-2 font-mono text-[10px] leading-relaxed text-[#5f6f67]">
                等价于在原命令行程序目录执行 hw_audit &lt;参数&gt;；输出中的本机路径会被自动脱敏。提示：calc 需要子命令，例如 calc run …
              </div>
              {runError && <div className="mt-2"><WbError error={runError} /></div>}
            </div>

            {result && (
              <div className={`${CARD} p-3.5`}>
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <WbBadge tone={result.ok ? "ok" : "err"}>退出码 {result.exit_code}</WbBadge>
                  <WbBadge>{result.ms} ms</WbBadge>
                  <span className="truncate font-mono text-[10px] text-[#5f6f67]">hw_audit {result.args}</span>
                </div>
                <pre className="scroll-slim max-h-[380px] overflow-auto whitespace-pre-wrap break-words rounded-md border border-[#1f2b25] bg-[#0b100e] p-2.5 font-mono text-[11px] leading-relaxed text-[#c8d4cd]">
                  {result.stdout || "(无标准输出)"}
                </pre>
                {result.stderr && (
                  <>
                    <div className="mt-2 font-mono text-[10px] uppercase tracking-wider text-[#5f6f67]">STDERR</div>
                    <pre className="scroll-slim mt-1 max-h-[160px] overflow-auto whitespace-pre-wrap break-words rounded-md border border-[#5c2f2c] bg-[#1c1211] p-2.5 font-mono text-[11px] leading-relaxed text-[#ff8b82]">
                      {result.stderr}
                    </pre>
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </ScreenShell>
  );
}
