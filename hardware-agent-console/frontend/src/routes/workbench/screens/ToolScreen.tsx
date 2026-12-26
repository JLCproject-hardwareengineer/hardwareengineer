import { useEffect, useMemo, useState } from "react";

import { wbApi } from "../wbApi";
import type { ScreenProps, ToolInfo } from "../wbTypes";
import { CARD, INPUT, JsonBlock, ScreenShell, WbBadge, WbButton, WbError, WbGateNotice, WbSpinner, errText, useLoad } from "../ui";

interface PropDef {
  type?: string;
  description?: string;
  enum?: unknown[];
  default?: unknown;
  items?: unknown;
}

function propDefs(tool: ToolInfo | undefined): [string, PropDef][] {
  const props = (tool?.schema?.properties || {}) as Record<string, PropDef>;
  return Object.entries(props);
}

function requiredList(tool: ToolInfo | undefined): string[] {
  const req = tool?.schema?.required;
  return Array.isArray(req) ? (req as string[]) : [];
}

export function ToolScreen({ params, navigate, notify, gateLocked }: ScreenProps) {
  const name = params.name ?? "";
  const { data, error, loading, reload } = useLoad(() => wbApi.tools(), []);
  const tool = useMemo(() => (data?.tools || []).find((t) => t.name === name), [data, name]);

  const [values, setValues] = useState<Record<string, string>>({});
  const [rawMode, setRawMode] = useState(false);
  const [rawText, setRawText] = useState("{}");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; tool: string; result: unknown; error: string; ms: number } | null>(null);
  const [runError, setRunError] = useState("");
  const [initialized, setInitialized] = useState(false);

  useEffect(() => {
    if (!tool || initialized) return;
    const init: Record<string, string> = {};
    for (const [k, def] of propDefs(tool)) {
      if (def.default !== undefined) init[k] = String(def.default);
    }
    const raw = (params.args || "").trim();
    if (raw) {
      try {
        const parsed = JSON.parse(raw) as Record<string, unknown>;
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          for (const [k, v] of Object.entries(parsed)) {
            init[k] = typeof v === "string" ? v : JSON.stringify(v);
          }
        }
        setRawText(JSON.stringify(parsed, null, 2));
      } catch {
        setRawMode(true);
        setRawText(raw);
      }
    }
    setValues(init);
    setInitialized(true);
  }, [tool, initialized, params.args]);

  const buildArgs = (): Record<string, unknown> | null => {
    if (rawMode) {
      try {
        const parsed = JSON.parse(rawText || "{}") as unknown;
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          setRunError("参数必须是 JSON 对象");
          return null;
        }
        return parsed as Record<string, unknown>;
      } catch (e) {
        setRunError(`JSON 解析失败：${errText(e)}`);
        return null;
      }
    }
    const args: Record<string, unknown> = {};
    for (const [k, def] of propDefs(tool)) {
      const raw = (values[k] ?? "").trim();
      if (!raw) continue;
      const t = def.type || "string";
      try {
        if (t === "number" || t === "integer") args[k] = Number(raw);
        else if (t === "boolean") args[k] = raw === "true" || raw === "1";
        else if (t === "array" || t === "object") args[k] = JSON.parse(raw);
        else args[k] = raw;
      } catch {
        args[k] = raw;
      }
    }
    return args;
  };

  const run = async () => {
    setRunError("");
    if (gateLocked) {
      setRunError("未配置 API Key：工具执行已被锁定（403 api_key_required）");
      return;
    }
    const args = buildArgs();
    if (!args) return;
    setRunning(true);
    try {
      const res = await wbApi.runTool(name, args);
      setResult(res);
      notify(`${name} ${res.ok ? "执行成功" : "执行失败"} · ${res.ms} ms`, res.ok ? "ok" : "err");
    } catch (e) {
      setRunError(errText(e));
    } finally {
      setRunning(false);
    }
  };

  if (loading && !data) {
    return (
      <ScreenShell eyebrow="TOOLS · RUN" title={name || "工具"}>
        <WbSpinner label="读取工具定义…" />
      </ScreenShell>
    );
  }
  if (error) {
    return (
      <ScreenShell eyebrow="TOOLS · RUN" title={name || "工具"}>
        <WbError error={error} onRetry={reload} />
      </ScreenShell>
    );
  }
  if (!tool) {
    return (
      <ScreenShell eyebrow="TOOLS · RUN" title="未找到工具" subtitle={name}>
        <WbError error={`工具 ${name} 不存在`} />
        <div className="mt-3">
          <WbButton onClick={() => navigate("tools")}>← 返回工具列表</WbButton>
        </div>
      </ScreenShell>
    );
  }

  const defs = propDefs(tool);
  const required = requiredList(tool);

  return (
    <ScreenShell
      eyebrow={`TOOLS · ${tool.group_title || tool.group}`}
      title={tool.title}
      subtitle={`${tool.name} · ${tool.description}`}
      actions={
        <>
          <WbButton onClick={() => navigate("tools", { group: tool.group })}>← 返回工具列表</WbButton>
          <WbButton onClick={() => setRawMode((v) => !v)}>{rawMode ? "表单模式" : "原始 JSON"}</WbButton>
        </>
      }
    >
      <div className="flex max-w-[960px] flex-col gap-3">
        {gateLocked && (
          <WbGateNotice hint="所有工具（计算 / PCB / BOM / 仿真 / 研究 / AI / 系统）在配置 API Key 前都会被强制拒绝（403 api_key_required）。" />
        )}
        <div className={`${CARD} p-3.5`}>
          <div className="mb-3 flex items-center gap-2">
            <WbBadge tone="lime">{tool.name}</WbBadge>
            <WbBadge>{tool.group_title || tool.group}</WbBadge>
          </div>
          {rawMode ? (
            <textarea
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
              rows={8}
              spellCheck={false}
              className="w-full rounded-md border border-[#2b3a31] bg-[#0f1613] p-2.5 font-mono text-xs leading-relaxed text-[#e8efe9] outline-none focus:border-[#3f7a5f]"
              aria-label="raw json args"
            />
          ) : defs.length === 0 ? (
            <div className="text-xs text-[#8a9a91]">该工具无需参数，直接运行即可。</div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {defs.map(([k, def]) => {
                const t = def.type || "string";
                const isReq = required.includes(k);
                const common = `${INPUT} w-full`;
                return (
                  <div key={k} className="flex flex-col gap-1">
                    <label className="flex items-center gap-1.5 font-mono text-[11px] text-[#b9c7bf]" htmlFor={`arg-${k}`}>
                      {k}
                      {isReq && <span className="text-[#ff8b82]">*</span>}
                      <span className="text-[#5f6f67]">{t}</span>
                    </label>
                    {Array.isArray(def.enum) ? (
                      <select
                        id={`arg-${k}`}
                        className={common}
                        value={values[k] ?? ""}
                        onChange={(e) => setValues({ ...values, [k]: e.target.value })}
                      >
                        <option value="">—</option>
                        {def.enum.map((v, i) => (
                          <option key={i} value={String(v)}>
                            {String(v)}
                          </option>
                        ))}
                      </select>
                    ) : t === "boolean" ? (
                      <select
                        id={`arg-${k}`}
                        className={common}
                        value={values[k] ?? ""}
                        onChange={(e) => setValues({ ...values, [k]: e.target.value })}
                      >
                        <option value="">—</option>
                        <option value="true">true</option>
                        <option value="false">false</option>
                      </select>
                    ) : t === "object" || t === "array" ? (
                      <textarea
                        id={`arg-${k}`}
                        rows={3}
                        className="w-full rounded-md border border-[#2b3a31] bg-[#0f1613] p-2 font-mono text-xs text-[#e8efe9] outline-none focus:border-[#3f7a5f]"
                        value={values[k] ?? ""}
                        onChange={(e) => setValues({ ...values, [k]: e.target.value })}
                        placeholder={t === "array" ? "[]" : "{}"}
                      />
                    ) : (
                      <input
                        id={`arg-${k}`}
                        className={common}
                        type={t === "number" || t === "integer" ? "number" : "text"}
                        value={values[k] ?? ""}
                        onChange={(e) => setValues({ ...values, [k]: e.target.value })}
                        placeholder={def.description || ""}
                      />
                    )}
                    {def.description && <div className="text-[10px] leading-snug text-[#5f6f67]">{def.description}</div>}
                  </div>
                );
              })}
            </div>
          )}
          <div className="mt-3 flex items-center gap-2">
            <WbButton variant="primary" onClick={() => void run()} disabled={running || gateLocked}>
              {gateLocked ? "🔒 需先配置 API Key" : running ? "运行中…" : "运行工具"}
            </WbButton>
            {runError && <span className="font-mono text-[11px] text-[#ff8b82]">{runError}</span>}
          </div>
        </div>

        {result && (
          <div className={`${CARD} p-3.5`}>
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <WbBadge tone={result.ok ? "ok" : "err"}>{result.ok ? "成功" : "失败"}</WbBadge>
              <WbBadge>{result.ms} ms</WbBadge>
              <span className="font-mono text-[10px] text-[#5f6f67]">{result.tool}</span>
            </div>
            {result.error ? <WbError error={result.error} /> : null}
            <div className="mt-2">
              <JsonBlock value={result.result} maxH="460px" />
            </div>
          </div>
        )}
      </div>
    </ScreenShell>
  );
}
