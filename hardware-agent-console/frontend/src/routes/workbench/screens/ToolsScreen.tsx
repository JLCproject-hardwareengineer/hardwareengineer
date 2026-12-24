import { useState } from "react";

import { wbApi } from "../wbApi";
import type { ScreenProps } from "../wbTypes";
import { CARD, INPUT, ScreenShell, WbBadge, WbButton, WbEmpty, WbError, WbSpinner, useLoad } from "../ui";

export function ToolsScreen({ params, navigate }: ScreenProps) {
  const [group, setGroup] = useState(params.group ?? "");
  const [filter, setFilter] = useState("");
  const { data, error, loading, reload } = useLoad(() => wbApi.tools(), []);

  const groups = data?.groups || [];
  const tools = (data?.tools || []).filter((t) => {
    if (group && t.group !== group) return false;
    const q = filter.trim().toLowerCase();
    if (!q) return true;
    return `${t.name} ${t.title} ${t.description}`.toLowerCase().includes(q);
  });

  return (
    <ScreenShell
      eyebrow="TOOLS · 工具注册表"
      title="工具集"
      subtitle={data ? `共 ${data.count} 个工具 · ${groups.length} 个分组 · 可通过 MCP / API / 命令行调用` : "加载中…"}
      actions={
        <>
          <input
            className={`${INPUT} w-[180px]`}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="筛选工具名/说明"
            aria-label="filter tools"
          />
          <WbButton onClick={reload}>刷新</WbButton>
        </>
      }
    >
      {loading && !data && <WbSpinner label="读取工具列表…" />}
      {error && <WbError error={error} onRetry={reload} />}
      {data && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setGroup("")}
              className={`rounded border px-2 py-0.5 font-mono text-[11px] ${
                group === ""
                  ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                  : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:border-[#3f7a5f]"
              }`}
            >
              全部 <span className="text-[#c9f25c]">{data.count}</span>
            </button>
            {groups.map((g) => (
              <button
                key={g.id}
                type="button"
                onClick={() => setGroup(g.id)}
                className={`rounded border px-2 py-0.5 font-mono text-[11px] ${
                  group === g.id
                    ? "border-[#7ce8b4] bg-[#10281f] text-[#7ce8b4]"
                    : "border-[#2b3a31] bg-[#17211c] text-[#9fb0a6] hover:border-[#3f7a5f]"
                }`}
              >
                {g.title} <span className="text-[#c9f25c]">{g.count}</span>
              </button>
            ))}
          </div>

          {tools.length === 0 ? (
            <WbEmpty title="没有匹配的工具" />
          ) : (
            <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
              {tools.map((t) => (
                <button
                  key={t.name}
                  type="button"
                  onClick={() => navigate("tool", { name: t.name })}
                  className={`${CARD} flex flex-col gap-1.5 p-3 text-left transition-colors hover:border-[#3f7a5f]`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-xs text-[#7ce8b4]">{t.name}</span>
                    <WbBadge>{t.group_title || t.group}</WbBadge>
                  </div>
                  <div className="text-xs font-medium text-[#e8efe9]">{t.title}</div>
                  <div className="line-clamp-2 text-[11px] leading-relaxed text-[#8a9a91]">{t.description}</div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </ScreenShell>
  );
}
