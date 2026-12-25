import { Link } from "react-router-dom";

import { fmtBytes, fmtNum } from "../wbApi";
import type { ScreenProps } from "../wbTypes";
import { CARD, Section, ScreenShell, WbBadge, WbButton, WbError, WbSpinner, useLoad } from "../ui";
import { wbApi } from "../wbApi";

const QUICK: { label: string; hint: string; run: (nav: ScreenProps["navigate"]) => void }[] = [
  { label: "/catalog STM32F103C8T6", hint: "检索立创元件库", run: (nav) => nav("catalog", { q: "STM32F103C8T6" }) },
  { label: "/part C8734", hint: "查看料号详情", run: (nav) => nav("part", { code: "C8734" }) },
  { label: "/sim", hint: "电路仿真引擎（工作点 / 瞬态 / 交流）", run: (nav) => nav("sim") },
  { label: "/providers", hint: "配置 AI 服务商 Key", run: (nav) => nav("providers") },
  { label: "/tools", hint: "浏览全部工具", run: (nav) => nav("tools") },
  { label: "/reason …", hint: "推理与证据检索", run: (nav) => nav("reason") },
  { label: "/flow …", hint: "分步 PCB 流程（需先配置 API Key）", run: (nav) => nav("flow") },
  { label: "/legacy --help", hint: "原命令行程序桥接", run: (nav) => nav("legacy", { args: "--help" }) },
  { label: "/help", hint: "命令与界面说明", run: (nav) => nav("help") },
];

export function HomeScreen({ navigate }: ScreenProps) {
  const { data, error, loading, reload } = useLoad(() => wbApi.overview(), []);

  return (
    <ScreenShell
      eyebrow="WORKBENCH · HOME"
      title="HardwareEngineer Workbench"
      subtitle="立创元件库 · AI Agent · 分步 PCB 流程 · 工具集 · 原命令行桥接 · MCP"
      actions={
        <>
          <WbButton onClick={reload}>刷新</WbButton>
          <Link
            to="/studio"
            className="inline-flex h-7 items-center rounded-md border border-[#2b3a31] bg-[#131c18] px-2.5 font-mono text-[11px] text-[#b9c7bf] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
          >
            旧版 Studio ↗
          </Link>
        </>
      }
    >
      {loading && !data && <WbSpinner label="读取工作台状态…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {data && (
        <div className="flex flex-col gap-4">
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
            <Section
              title="立创元件库"
              extra={<WbBadge tone="lime">lcscat/1</WbBadge>}
            >
              <div className="font-mono text-2xl font-semibold text-[#e8efe9]">{fmtNum(data.catalog.total)}</div>
              <div className="mt-0.5 text-[11px] text-[#8a9a91]">已收录元件</div>
              <div className="mt-3 grid grid-cols-2 gap-2 font-mono text-[11px] text-[#9fb0a6]">
                <div>分片 <span className="text-[#e8efe9]">{data.catalog.shard_count}</span></div>
                <div>最大分片 <span className="text-[#e8efe9]">{fmtBytes(data.catalog.largest_shard_bytes)}</span></div>
                <div>磁盘 <span className="text-[#e8efe9]">{fmtBytes(data.catalog.disk_bytes)}</span></div>
                <div>内存预算 <span className="text-[#e8efe9]">{fmtBytes(data.catalog.memory_budget_bytes)}</span></div>
                <div>当前 RSS <span className="text-[#7ce8b4]">{fmtBytes(data.catalog.rss_bytes)}</span></div>
              </div>
              <div className="mt-3">
                <WbButton onClick={() => navigate("catalog")}>打开检索 →</WbButton>
              </div>
            </Section>

            <Section
              title="AI 推理"
              extra={<WbBadge tone={data.providers.has_key ? "ok" : "warn"}>{data.providers.has_key ? "已配置" : "未配置 Key"}</WbBadge>}
            >
              <div className="font-mono text-lg font-semibold text-[#e8efe9]">{data.providers.default}</div>
              <div className="mt-0.5 truncate font-mono text-[11px] text-[#8a9a91]">{data.providers.model || "—"}</div>
              <div className="mt-3 font-mono text-[11px] text-[#9fb0a6]">
                已配置 <span className="text-[#e8efe9]">{data.providers.configured}</span> / {data.providers.total} 个服务商
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <WbButton onClick={() => navigate("providers")}>服务商 →</WbButton>
                <WbButton onClick={() => navigate("reason")}>推理 →</WbButton>
              </div>
            </Section>

            <Section title="工具与流程" extra={<WbBadge>{data.tools} 个工具</WbBadge>}>
              <div className="flex flex-wrap gap-1.5">
                {data.tool_groups.map((g) => (
                  <button
                    key={g.id}
                    type="button"
                    onClick={() => navigate("tools", { group: g.id })}
                    className="rounded border border-[#2b3a31] bg-[#17211c] px-1.5 py-0.5 font-mono text-[10px] text-[#9fb0a6] hover:border-[#3f7a5f] hover:text-[#e8efe9]"
                  >
                    {g.title} <span className="text-[#7ce8b4]">{g.count}</span>
                  </button>
                ))}
              </div>
              <div className="mt-3 font-mono text-[11px] text-[#9fb0a6]">
                原命令行命令 <span className="text-[#e8efe9]">{data.legacy.commands}</span> 条 ·{" "}
                <span className={data.legacy.available ? "text-[#7ce8b4]" : "text-[#f5c26b]"}>
                  {data.legacy.available ? "桥接可用" : "桥接不可用"}
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <WbButton onClick={() => navigate("tools")}>工具列表 →</WbButton>
                <WbButton onClick={() => navigate("sim")}>电路仿真 →</WbButton>
                <WbButton onClick={() => navigate("legacy")}>命令行桥接 →</WbButton>
              </div>
            </Section>

            <Section
              title="建板门禁"
              extra={
                <WbBadge tone={data.board_creation?.api_key_configured ?? data.providers.has_key ? "ok" : "warn"}>
                  {data.board_creation?.api_key_configured ?? data.providers.has_key ? "可创建电路板" : "需要 API Key"}
                </WbBadge>
              }
            >
              <div className="font-mono text-sm font-semibold text-[#e8efe9]">
                {data.board_creation?.api_key_configured ?? data.providers.has_key ? "API Key 已配置" : "尚未配置 API Key"}
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-[#8a9a91]">
                全部项目实例与示例已删除。仅当已配置任意 AI 服务商 API Key 时，才允许创建新的电路板（Studio 工程、Workbench 流程、PCB 工具、AI Lab 提示词建板）。
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <WbButton onClick={() => navigate("providers")}>配置 API Key →</WbButton>
                <WbButton onClick={() => navigate("flow")}>新建流程 →</WbButton>
              </div>
            </Section>
          </div>

          <Section title="快捷命令" extra={<span className="font-mono text-[10px] text-[#5f6f67]">也可在底部命令行直接输入</span>}>
            <div className="grid gap-2 md:grid-cols-3">
              {QUICK.map((q) => (
                <button
                  key={q.label}
                  type="button"
                  onClick={() => q.run(navigate)}
                  className={`${CARD} flex items-center justify-between gap-2 px-3 py-2 text-left transition-colors hover:border-[#3f7a5f]`}
                >
                  <span className="truncate font-mono text-xs text-[#c9f25c]">{q.label}</span>
                  <span className="shrink-0 text-[11px] text-[#8a9a91]">{q.hint}</span>
                </button>
              ))}
            </div>
          </Section>
        </div>
      )}
    </ScreenShell>
  );
}
