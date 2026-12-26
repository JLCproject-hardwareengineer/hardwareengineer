import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { CommandLine } from "./CommandLine";
import { runCliLine, type CliCtx, type LineKind } from "./cliMode";
import { AgentScreen } from "./screens/AgentScreen";
import { CatalogScreen } from "./screens/CatalogScreen";
import { FlowScreen } from "./screens/FlowScreen";
import { HelpScreen } from "./screens/HelpScreen";
import { HomeScreen } from "./screens/HomeScreen";
import { LegacyScreen } from "./screens/LegacyScreen";
import { PartScreen } from "./screens/PartScreen";
import { ProvidersScreen } from "./screens/ProvidersScreen";
import { ReasonScreen } from "./screens/ReasonScreen";
import { SimScreen } from "./screens/SimScreen";
import { ToolScreen } from "./screens/ToolScreen";
import { ToolsScreen } from "./screens/ToolsScreen";
import { wbApi } from "./wbApi";
import type { ScreenId, ScreenParams, ScreenProps } from "./wbTypes";

interface NavState {
  screen: ScreenId;
  params: ScreenParams;
  key: number;
}

interface LogLine {
  text: string;
  kind: LineKind;
}

const NAV_ITEMS: { id: ScreenId; label: string }[] = [
  { id: "home", label: "首页" },
  { id: "agent", label: "Agent" },
  { id: "flow", label: "流程" },
  { id: "catalog", label: "元件库" },
  { id: "sim", label: "仿真" },
  { id: "providers", label: "服务商" },
  { id: "tools", label: "工具" },
  { id: "legacy", label: "桥接" },
  { id: "reason", label: "推理" },
];

const LINE_CLASS: Record<LineKind, string> = {
  info: "text-[#dfe9e3]",
  ok: "text-[#7ce8b4]",
  err: "text-[#ff8b82]",
  dim: "text-[#8a9a91]",
  cmd: "text-[#c9f25c]",
};

function renderScreen(props: ScreenProps, screen: ScreenId) {
  switch (screen) {
    case "home":
      return <HomeScreen {...props} />;
    case "agent":
      return <AgentScreen {...props} />;
    case "flow":
      return <FlowScreen {...props} />;
    case "catalog":
      return <CatalogScreen {...props} />;
    case "part":
      return <PartScreen {...props} />;
    case "providers":
      return <ProvidersScreen {...props} />;
    case "tools":
      return <ToolsScreen {...props} />;
    case "tool":
      return <ToolScreen {...props} />;
    case "legacy":
      return <LegacyScreen {...props} />;
    case "reason":
      return <ReasonScreen {...props} />;
    case "sim":
      return <SimScreen {...props} />;
    case "help":
      return <HelpScreen {...props} />;
    default:
      return <HomeScreen {...props} />;
  }
}

export function WorkbenchPage() {
  const [nav, setNav] = useState<NavState>({ screen: "home", params: {}, key: 0 });
  const [cliMode, setCliMode] = useState(false);
  const [log, setLog] = useState<LogLine[]>([]);
  const [notice, setNotice] = useState<LogLine | null>(null);
  const [busy, setBusy] = useState(false);
  const [cliBusy, setCliBusy] = useState(false);
  const [gateConfigured, setGateConfigured] = useState<boolean | null>(null);
  const nonceRef = useRef(0);
  const noticeTimer = useRef<number | null>(null);
  const cliLogRef = useRef<HTMLDivElement | null>(null);
  const aliveRef = useRef(true);

  // Strict API-key gate: read health on mount and whenever the screen changes (e.g. after saving a key).
  useEffect(() => {
    let alive = true;
    wbApi
      .health()
      .then((h) => {
        if (!alive) return;
        const bc = (h as { board_creation?: { api_key_configured?: boolean } }).board_creation;
        const gate = (h as { api_gate?: { configured?: boolean } }).api_gate;
        const configured =
          typeof gate?.configured === "boolean"
            ? gate.configured
            : typeof bc?.api_key_configured === "boolean"
              ? bc.api_key_configured
              : null;
        setGateConfigured(configured);
      })
      .catch(() => {
        /* health unreachable: keep gate state unknown instead of blocking the UI */
      });
    return () => {
      alive = false;
    };
  }, [nav.key, nav.screen]);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
      if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    };
  }, []);

  useEffect(() => {
    if (cliMode && cliLogRef.current) {
      cliLogRef.current.scrollTop = cliLogRef.current.scrollHeight;
    }
  }, [cliMode, log, cliBusy]);

  const push = useCallback((text: string, kind: LineKind = "info") => {
    if (!aliveRef.current) return;
    setLog((prev) => [...prev.slice(-399), { text, kind }]);
  }, []);

  const notify = useCallback(
    (text: string, kind: LineKind = "info") => {
      push(text, kind);
      setNotice({ text, kind });
      if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
      noticeTimer.current = window.setTimeout(() => {
        if (aliveRef.current) setNotice(null);
      }, 4000);
    },
    [push],
  );

  const navigate = useCallback((screen: ScreenId, params: ScreenParams = {}) => {
    nonceRef.current += 1;
    setNav({ screen, params: { ...params, nonce: String(nonceRef.current) }, key: nonceRef.current });
  }, []);

  const handleCommand = useCallback(
    async (line: string) => {
      const raw = line.trim();
      if (!raw) return;
      if (!raw.startsWith("/")) {
        navigate("agent", { q: raw });
        return;
      }
      const sp = raw.indexOf(" ");
      const cmd = (sp < 0 ? raw : raw.slice(0, sp)).toLowerCase();
      const arg = sp < 0 ? "" : raw.slice(sp + 1).trim();
      switch (cmd) {
        case "/home":
        case "/overview":
          navigate("home");
          break;
        case "/agent":
          if (arg) navigate("agent", { q: arg });
          else navigate("agent");
          break;
        case "/flow":
          if (!arg) {
            navigate("flow");
            break;
          }
          setBusy(true);
          try {
            const f = await wbApi.createFlow(arg, "balanced");
            notify(`已创建流程 ${f.id}（${f.total_steps} 步），进入步骤 1`, "ok");
            navigate("flow", { flow_id: f.id });
          } catch (e) {
            notify(e instanceof Error ? e.message : String(e), "err");
          } finally {
            if (aliveRef.current) setBusy(false);
          }
          break;
        case "/catalog":
          navigate("catalog", arg ? { q: arg } : {});
          break;
        case "/part":
          if (!arg) notify("用法: /part C8734", "err");
          else navigate("part", { code: arg.toUpperCase() });
          break;
        case "/providers":
          navigate("providers");
          break;
        case "/tools":
          navigate("tools", arg ? { group: arg } : {});
          break;
        case "/tool": {
          const sp2 = arg.indexOf(" ");
          const name = sp2 < 0 ? arg : arg.slice(0, sp2);
          const rest = sp2 < 0 ? "" : arg.slice(sp2 + 1).trim();
          if (!name) notify("用法: /tool calc_ohm {\"voltage\":5,\"current\":0.02}", "err");
          else navigate("tool", { name, args: rest || undefined });
          break;
        }
        case "/sim":
          navigate("sim", arg ? { q: arg } : {});
          break;
        case "/legacy":
          navigate("legacy", arg ? { args: arg } : {});
          break;
        case "/examples":
        case "/example":
          notify("项目实例已全部删除；创建电路板需要先在「服务商」或 AI Lab 中配置 API Key", "err");
          break;
        case "/reason":
        case "/ask":
          navigate("reason", arg ? { q: arg } : {});
          break;
        case "/help":
        case "/?":
          navigate("help");
          break;
        case "/cli":
          setCliMode(true);
          break;
        case "/clear":
          setLog([]);
          setNotice(null);
          break;
        default:
          notify(`未知命令 ${cmd}，输入 /help 查看全部命令`, "err");
      }
    },
    [navigate, notify],
  );

  const handleCliCommand = useCallback(
    async (line: string) => {
      push(line, "cmd");
      const ctx: CliCtx = {
        print: (text, kind = "info") => push(text, kind),
        busy: (on) => {
          if (aliveRef.current) setCliBusy(on);
        },
        exit: () => {
          if (aliveRef.current) {
            setCliMode(false);
            setCliBusy(false);
          }
        },
        clear: () => setLog([]),
      };
      await runCliLine(line, ctx);
    },
    [push],
  );

  if (cliMode) {
    return (
      <div className="flex h-screen flex-col overflow-hidden bg-[#0c110f] font-mono text-[13px] text-[#dfe9e3]">
        <div ref={cliLogRef} className="scroll-slim min-h-0 flex-1 overflow-y-auto px-4 py-3 md:px-7" data-testid="cli-log">
          {log.length === 0 && (
            <div className="text-[#5f6f67]">
              HardwareEngineer Workbench · 纯命令行模式 · 输入 /help 查看命令，/gui 返回图形界面
            </div>
          )}
          {log.map((l, i) => (
            <div key={i} className={`whitespace-pre-wrap break-words leading-relaxed ${LINE_CLASS[l.kind]}`}>
              {l.kind === "cmd" ? `› ${l.text}` : l.text}
            </div>
          ))}
          {cliBusy && <div className="text-[#c9f25c]">…</div>}
        </div>
        <CommandLine
          onSubmit={(line) => void handleCliCommand(line)}
          busy={cliBusy}
          focusKey={`cli-${nav.key}`}
          placeholder="输入命令，/help 查看帮助，/gui 返回图形界面"
          compact
        />
      </div>
    );
  }

  const screenProps: ScreenProps = { params: nav.params, navigate, notify, gateLocked: gateConfigured === false };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#0c110f] text-[#e8efe9]">
      <header className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-[#1d2a23] bg-[#0d1310] px-4 md:px-7">
        <button type="button" className="flex min-w-0 items-center gap-2" onClick={() => navigate("home")} title="返回首页">
          <span className="h-2 w-2 shrink-0 rounded-full bg-[#c9f25c]" />
          <span className="truncate font-mono text-[11px] font-semibold tracking-[0.14em] text-[#e8efe9]">
            HARDWAREENGINEER
          </span>
          <span className="hidden font-mono text-[10px] tracking-[0.14em] text-[#5f6f67] sm:inline">WORKBENCH</span>
        </button>
        <nav className="hidden items-center gap-0.5 lg:flex" aria-label="workbench screens">
          {NAV_ITEMS.map((it) => (
            <button
              key={it.id}
              type="button"
              onClick={() => navigate(it.id)}
              className={`rounded px-2 py-1 font-mono text-[11px] transition-colors ${
                nav.screen === it.id
                  ? "bg-[#17211c] text-[#c9f25c]"
                  : "text-[#8a9a91] hover:bg-[#131c18] hover:text-[#e8efe9]"
              }`}
            >
              {it.label}
            </button>
          ))}
        </nav>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => navigate("help")}
            className="rounded px-2 py-1 font-mono text-[11px] text-[#8a9a91] hover:text-[#e8efe9]"
          >
            /help
          </button>
          <Link
            to="/"
            className="hidden rounded px-2 py-1 font-mono text-[11px] text-[#8a9a91] hover:text-[#c9f25c] md:inline"
          >
            OpenCode
          </Link>
          <Link
            to="/studio"
            className="hidden rounded px-2 py-1 font-mono text-[11px] text-[#8a9a91] hover:text-[#e8efe9] md:inline"
          >
            Studio ↗
          </Link>
          <button
            type="button"
            onClick={() => setCliMode(true)}
            className="rounded border border-[#2b3a31] bg-[#131c18] px-2 py-1 font-mono text-[11px] text-[#b9c7bf] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
            title="切换到纯命令行单行模式"
          >
            CLI 模式
          </button>
        </div>
      </header>

      {gateConfigured === false && (
        <div
          data-testid="wb-gate-banner"
          className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#5a4a26] bg-[#2a2114] px-4 py-1.5 font-mono text-[11px] text-[#f5c26b] md:px-7"
        >
          <span>🔒 未配置 API Key：Agent / 流程 / 工具 / 仿真 / 推理 / 命令行桥接 / 建板都会被强制拒绝（403 api_key_required）</span>
          <Link to="/lab?tab=keys" className="shrink-0 underline hover:text-[#ffe1a6]">
            去配置 API Key →
          </Link>
        </div>
      )}

      <main className="min-h-0 flex-1 overflow-hidden" data-testid="wb-screen" data-screen={nav.screen}>
        {renderScreen(screenProps, nav.screen)}
      </main>

      {notice && (
        <div
          className={`shrink-0 border-t border-[#1d2a23] bg-[#0d1310] px-4 py-1.5 font-mono text-[11px] md:px-7 ${LINE_CLASS[notice.kind]}`}
          data-testid="wb-notice"
        >
          {notice.kind === "err" ? "✗ " : notice.kind === "ok" ? "✓ " : "· "}
          {notice.text}
        </div>
      )}

      <CommandLine
        onSubmit={(line) => void handleCommand(line)}
        busy={busy}
        focusKey={nav.key}
        placeholder="输入命令（/help）或直接向 Agent 描述需求…"
      />
    </div>
  );
}
