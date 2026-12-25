import type { ScreenProps } from "../wbTypes";
import { CARD, Section, ScreenShell, WbBadge, WbButton } from "../ui";

const COMMANDS: [string, string][] = [
  ["/home · /overview", "返回工作台首页（状态总览）"],
  ["/agent [问题]", "打开 AI Agent 并发送问题；直接输入不带 / 的文字也等价于发消息"],
  ["/flow [需求描述]", "新建 PCB 流程并进入分步界面（一步一屏，完成后自动跳转下一步）"],
  ["/catalog [关键词]", "检索立创元件库"],
  ["/part <料号>", "查看元件详情，例如 /part C8734"],
  ["/providers", "配置 AI 服务商与 API Key（76 家，14 家常用置顶，按国际/国内/聚合/云/本地分类）"],
  ["/tools [分组]", "浏览工具集（64 个工具，9 个分组）"],
  ["/tool <名称> [JSON 参数]", "直接运行某个工具，例如 /tool calc_ohm {\"voltage\":5,\"current\":0.02}"],
  ["/legacy <参数>", "调用原命令行程序，例如 /legacy engine list"],
  ["/reason <问题> · /ask <问题>", "推理与证据检索（本地分析 + 计算器 + 元件库 + 联网 + LLM）"],
  ["/cli", "切换到纯命令行单行模式（只显示命令行一行 + 文本输出）"],
  ["/clear", "清空终端输出记录"],
  ["/help", "打开本帮助界面"],
];

const SCREENS: [string, string][] = [
  ["首页", "工作台状态总览与快捷入口"],
  ["AI Agent", "无模板、工具驱动的对话式硬件助手，SSE 流式显示规划/工具/回答"],
  ["PCB 流程", "8 步流程，每一步单独一屏，执行完自动跳到下一步"],
  ["元件检索", "立创元件库分片检索，支持分类/库存/官方库筛选与排序"],
  ["元件详情", "单个料号的参数、库存、价格与后续动作"],
  ["AI 服务商", "管理 API Key、模型、Base URL、默认服务商与连通性测试"],
  ["工具集 / 工具运行", "按分组浏览工具，按 JSON Schema 自动生成表单并运行"],
  ["命令行桥接", "原 hw_audit 命令行程序 105 条命令的桥接执行"],
  ["推理面板", "带证据链与自检的硬件推理"],
  ["帮助", "本界面"],
];

export function HelpScreen({ navigate }: ScreenProps) {
  return (
    <ScreenShell
      eyebrow="HELP · 命令与界面"
      title="帮助"
      subtitle="OpenCode 风格：每个界面独立一屏，底部始终只有一行命令行；/cli 进入纯命令行模式"
      actions={<WbButton onClick={() => navigate("home")}>首页</WbButton>}
    >
      <div className="flex max-w-[980px] flex-col gap-3">
        <Section title="底部命令行">
          <div className="grid gap-1.5 md:grid-cols-2">
            {COMMANDS.map(([cmd, desc]) => (
              <div key={cmd} className={`${CARD} flex items-start gap-2 px-3 py-2`}>
                <code className="shrink-0 font-mono text-[11px] text-[#c9f25c]">{cmd}</code>
                <span className="text-[11px] leading-relaxed text-[#8a9a91]">{desc}</span>
              </div>
            ))}
          </div>
          <div className="mt-3 font-mono text-[10px] leading-relaxed text-[#5f6f67]">
            历史命令用 ↑ / ↓ 翻阅；在纯命令行模式下输入 /gui 返回图形界面。底部输入不带 / 的文字会直接发给 AI Agent。
          </div>
        </Section>

        <Section title="独立界面" extra={<WbBadge>{SCREENS.length} 个</WbBadge>}>
          <div className="grid gap-1.5 md:grid-cols-2">
            {SCREENS.map(([name, desc]) => (
              <div key={name} className="flex items-start gap-2 border-b border-[#1a241f] py-1.5">
                <span className="w-28 shrink-0 text-xs font-medium text-[#e8efe9]">{name}</span>
                <span className="text-[11px] leading-relaxed text-[#8a9a91]">{desc}</span>
              </div>
            ))}
          </div>
        </Section>

        <Section title="设计约定">
          <ul className="flex flex-col gap-1.5 text-xs leading-relaxed text-[#b9c7bf]">
            <li>· 全部项目实例与示例已删除；AI Agent 不含任何项目模板或预设板子。</li>
            <li>· 创建电路板（Studio 工程、Workbench 流程、PCB 工具、AI Lab 提示词建板）前必须先配置任意 AI 服务商 API Key，否则返回 403 api_key_required。</li>
            <li>· 立创元件库以 lcscat/1 分片格式存储，单个分片不超过 100MB，查询时只解压所需数据块，内存预算 100MB。</li>
            <li>· AI 服务商 Key 只保存在本机配置中，界面仅显示掩码；也可用环境变量提供。</li>
            <li>· 原命令行程序保持可独立运行，同时通过桥接融合进图形界面与 MCP。</li>
            <li>· 界面与接口输出中不显示本机绝对路径。</li>
          </ul>
        </Section>
      </div>
    </ScreenShell>
  );
}
