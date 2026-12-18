import {
  CheckCircledIcon,
  CrossCircledIcon,
  ExclamationTriangleIcon,
  ReloadIcon,
} from "@radix-ui/react-icons";
import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { useHardwareRunStore } from "@/store/HardwareRunStore";

const DEFAULT_BASE_URL = "https://api.deepseek.com/v1";
const DEFAULT_MODEL = "deepseek-chat";

/**
 * AI Agent API configuration dialog. The API key is write-only from the
 * browser: the backend persists it in backend/.env and only returns a masked
 * hint (never the key itself).
 */
export function AgentConfigDialog() {
  const open = useHardwareRunStore((state) => state.agentConfigOpen);
  const config = useHardwareRunStore((state) => state.agentConfig);
  const saving = useHardwareRunStore((state) => state.agentConfigSaving);
  const testing = useHardwareRunStore((state) => state.agentTestRunning);
  const testResult = useHardwareRunStore((state) => state.agentTestResult);
  const error = useHardwareRunStore((state) => state.error);
  const setOpen = useHardwareRunStore((state) => state.setAgentConfigOpen);
  const saveAgentConfig = useHardwareRunStore((state) => state.saveAgentConfig);
  const testAgentConfig = useHardwareRunStore((state) => state.testAgentConfig);
  const loadAgentConfig = useHardwareRunStore((state) => state.loadAgentConfig);

  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [provider, setProvider] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [jsonMode, setJsonMode] = useState(true);

  useEffect(() => {
    if (!open) {
      setApiKey("");
      return;
    }
    void loadAgentConfig();
  }, [open, loadAgentConfig]);

  useEffect(() => {
    if (!open || !config) {
      return;
    }
    setBaseUrl(config.base_url || DEFAULT_BASE_URL);
    setModel(config.model || DEFAULT_MODEL);
    setProvider(config.provider === "local-engine" ? "openai" : config.provider);
    setJsonMode(config.json_mode);
  }, [open, config]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const update: Parameters<typeof saveAgentConfig>[0] = {
      base_url: baseUrl.trim() || DEFAULT_BASE_URL,
      model: model.trim() || DEFAULT_MODEL,
      provider: provider.trim() || "openai",
      json_mode: jsonMode,
    };
    if (apiKey.trim()) {
      update.api_key = apiKey.trim();
    }
    const ok = await saveAgentConfig(update);
    if (ok) {
      setApiKey("");
    }
  }

  async function handleClearKey() {
    const ok = await saveAgentConfig({ clear_key: true });
    if (ok) {
      setApiKey("");
    }
  }

  const live = config?.mode === "live";

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!saving && !testing) {
          setOpen(next);
        }
      }}
    >
      <DialogContent className="max-w-[600px] p-0" data-testid="agent-config-dialog">
        <div className="p-5 pb-4">
          <DialogHeader>
            <div className="flex flex-wrap items-center gap-2">
              <span className="eyebrow text-[8px] text-muted">AI AGENT API · OPENAI COMPATIBLE</span>
              <span
                className={cn(
                  "rounded-full border px-2 py-[2px] font-mono text-[8px] font-semibold",
                  live
                    ? "border-[#B9DACB] bg-[#E8F4EE] text-[#0A5A43]"
                    : "border-[#E9C483] bg-[#FEF4E2] text-[#8E4F0A]",
                )}
              >
                {live ? "LIVE · 每步调用 AI" : "LOCAL · 未配置 Key 时本地回退"}
              </span>
            </div>
            <DialogTitle>接入 AI Agent API</DialogTitle>
            <DialogDescription>
              每个工作流步骤在用户发送请求时调用一次 Chat Completions（OpenAI 兼容）。
              配置持久化到 <code className="rounded bg-ink/[0.06] px-1 font-mono text-[10px]">backend/.env</code>
              ，API Key 只写不读；未配置或调用失败时自动回退本地工程引擎并如实标注来源。
            </DialogDescription>
          </DialogHeader>

          <div className="mt-3 grid grid-cols-2 gap-2 text-[10px]">
            <div className="rounded-xl border border-line/80 bg-white px-3 py-2">
              <div className="eyebrow text-[7.5px] text-muted">当前模式</div>
              <div className="mt-1 flex items-center gap-1.5 font-medium text-ink">
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    live ? "bg-accent" : "bg-[#D97706]",
                  )}
                />
                {live ? "live · 调用真实 AI Agent API" : "local · 本地工程引擎"}
              </div>
            </div>
            <div className="rounded-xl border border-line/80 bg-white px-3 py-2">
              <div className="eyebrow text-[7.5px] text-muted">API KEY</div>
              <div className="mt-1 truncate font-mono text-[10.5px] font-semibold text-ink">
                {config?.api_key_hint || "未配置"}
              </div>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-3">
            <div className="grid grid-cols-2 gap-2.5">
              <label className="block">
                <span className="text-[10.5px] font-medium text-ink-soft">Base URL</span>
                <input
                  data-testid="agent-base-url"
                  value={baseUrl}
                  onChange={(event) => setBaseUrl(event.target.value)}
                  placeholder={DEFAULT_BASE_URL}
                  spellCheck={false}
                  className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2.5 font-mono text-[11px] text-ink placeholder:text-muted/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </label>
              <label className="block">
                <span className="text-[10.5px] font-medium text-ink-soft">模型 Model</span>
                <input
                  data-testid="agent-model"
                  value={model}
                  onChange={(event) => setModel(event.target.value)}
                  placeholder={DEFAULT_MODEL}
                  spellCheck={false}
                  className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2.5 font-mono text-[11px] text-ink placeholder:text-muted/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </label>
            </div>

            <div className="grid grid-cols-[1fr_1.4fr] gap-2.5">
              <label className="block">
                <span className="text-[10.5px] font-medium text-ink-soft">Provider 标记</span>
                <input
                  data-testid="agent-provider"
                  value={provider}
                  onChange={(event) => setProvider(event.target.value)}
                  placeholder="openai / deepseek / moonshot"
                  spellCheck={false}
                  className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2.5 font-mono text-[11px] text-ink placeholder:text-muted/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </label>
              <label className="block">
                <span className="text-[10.5px] font-medium text-ink-soft">
                  API Key（留空表示保持已保存的 Key）
                </span>
                <input
                  data-testid="agent-api-key"
                  type="password"
                  autoComplete="off"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder={config?.configured ? "已配置 · 输入新 Key 可覆盖" : "sk-..."}
                  className="mt-1 h-9 w-full rounded-lg border border-line bg-white px-2.5 font-mono text-[11px] text-ink placeholder:text-muted/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15"
                />
              </label>
            </div>

            <label className="flex items-center gap-2 text-[10.5px] text-ink-soft">
              <input
                type="checkbox"
                data-testid="agent-json-mode"
                checked={jsonMode}
                onChange={(event) => setJsonMode(event.target.checked)}
                className="h-3.5 w-3.5 accent-[#0E6B50]"
              />
              优先请求 <code className="font-mono text-[9.5px]">response_format=json_object</code>
              （服务端拒绝时自动去掉该字段重试一次）
            </label>

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-[#E7BDB4] bg-[#FFF4F1] px-3 py-2 text-[10.5px] leading-relaxed text-[#8E3A2C]"
              >
                <ExclamationTriangleIcon className="mt-[2px] h-3.5 w-3.5 shrink-0" />
                <span className="min-w-0 break-words">{error}</span>
              </div>
            )}

            {testResult && (
              <div
                data-testid="agent-test-result"
                data-ok={testResult.ok ? "true" : "false"}
                className={cn(
                  "flex items-start gap-2 rounded-xl border px-3 py-2 text-[10.5px] leading-relaxed",
                  testResult.ok
                    ? "border-[#BFDDD0] bg-[#F1F8F4] text-[#254C40]"
                    : "border-[#E7BDB4] bg-[#FFF4F1] text-[#8E2E22]",
                )}
              >
                {testResult.ok ? (
                  <CheckCircledIcon className="mt-[2px] h-3.5 w-3.5 shrink-0 text-accent" />
                ) : (
                  <CrossCircledIcon className="mt-[2px] h-3.5 w-3.5 shrink-0" />
                )}
                <div className="min-w-0">
                  <div className="font-semibold">
                    {testResult.ok
                      ? `连接成功 · ${testResult.provider ?? ""} / ${testResult.model ?? ""} · ${testResult.latency_ms ?? 0} ms`
                      : "连接失败"}
                  </div>
                  <div className="mt-[2px] break-words">
                    {testResult.ok
                      ? testResult.sample || "模型已返回内容。"
                      : testResult.detail || "请检查 Base URL、模型名与 API Key。"}
                  </div>
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line/80 bg-white px-3 py-2 font-mono text-[9px] text-muted">
              <span>POST /api/hardware/agent/config · 持久化 {config?.env_file || "backend/.env"}</span>
              <button
                type="button"
                data-testid="agent-clear-key"
                disabled={saving || !config?.configured}
                onClick={() => void handleClearKey()}
                className="rounded border border-line px-1.5 py-[2px] text-[9px] font-medium text-ink-soft transition hover:border-[#C8432F] hover:text-[#A53322] disabled:cursor-not-allowed disabled:opacity-45"
              >
                清除已保存 Key
              </button>
            </div>

            <DialogFooter className="!mt-3">
              <Button variant="secondary" size="sm" onClick={() => setOpen(false)} disabled={saving || testing}>
                关闭
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                data-testid="agent-test"
                disabled={saving || testing}
                onClick={() => void testAgentConfig()}
              >
                {testing ? (
                  <>
                    <ReloadIcon className="h-3 w-3 animate-spin" />
                    测试中…
                  </>
                ) : (
                  "测试连接"
                )}
              </Button>
              <Button type="submit" size="sm" data-testid="agent-save" disabled={saving || testing}>
                {saving ? (
                  <>
                    <ReloadIcon className="h-3 w-3 animate-spin" />
                    保存中…
                  </>
                ) : (
                  "保存配置"
                )}
              </Button>
            </DialogFooter>
          </form>
        </div>
      </DialogContent>
    </Dialog>
  );
}
