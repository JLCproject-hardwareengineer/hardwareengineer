import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WorkbenchPage } from "./WorkbenchPage";
import type { Flow } from "./wbTypes";

type Handler = (url: string, init?: RequestInit) => unknown | Promise<unknown>;
interface Route {
  method: string;
  re: RegExp;
  handler: Handler;
}

let routes: Route[] = [];

function jsonResponse(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  } as unknown as Response;
}

function sseResponse(chunks: string[]): Response {
  let i = 0;
  const enc = new TextEncoder();
  return {
    ok: true,
    status: 200,
    body: {
      getReader: () => ({
        read: async () => {
          if (i < chunks.length) {
            const value = enc.encode(chunks[i]);
            i += 1;
            return { value, done: false };
          }
          return { value: undefined, done: true };
        },
      }),
    },
  } as unknown as Response;
}

const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = String(input);
  const method = (init?.method || "GET").toUpperCase();
  const hit = routes.find((r) => r.method === method && r.re.test(url));
  if (!hit) return jsonResponse({ detail: `no mock for ${method} ${url}` }, 404);
  const out = await hit.handler(url, init);
  if (out && typeof out === "object" && (out as { __raw?: boolean }).__raw) return out as Response;
  return jsonResponse(out);
});

const OVERVIEW = {
  catalog: {
    total: 737760,
    shard_count: 1,
    largest_shard_bytes: 15952998,
    disk_bytes: 15952998,
    memory_budget_bytes: 104857600,
    rss_bytes: 57905152,
  },
  providers: {
    default: "deepseek",
    model: "deepseek-chat",
    has_key: false,
    key_source: "",
    base_url: "https://api.deepseek.com/v1",
    configured: 0,
    total: 76,
  },
  tools: 64,
  tool_groups: [
    { id: "catalog", title: "立创元件库", count: 6 },
    { id: "calc", title: "电子计算", count: 24 },
  ],
  legacy: { available: true, commands: 105, command_names: [] },
  board_creation: { requires_api_key: true, api_key_configured: false },
};

const PART = {
  code: "C8734",
  mpn: "STM32F103C8T6",
  brand: "STMicroelectronics",
  category: "单片机",
  package: "LQFP-48",
  description: "ARM Cortex-M3 MCU, 64KB Flash",
  stock: 12345,
  price: 1.2,
  official: true,
  in_stock: true,
  source: "jlc",
  flags: 3,
};

function makeFlow(): Flow {
  const defs: [string, string, string][] = [
    ["spec", "需求解析", "自然语言 → 结构化硬件规格"],
    ["research", "资料研究", "联网检索数据手册与参考设计"],
    ["design", "原理图与 BOM", "生成网表、封装、布局与物料清单"],
    ["route", "自动布线", "双层 A* 迷宫布线"],
    ["drc", "设计规则检查", "间距 / 线宽 / 过孔 / 连通性"],
    ["bom", "立创元件匹配", "BOM 行匹配立创料号、库存与价格"],
    ["export", "导出制造文件", "Gerber / STL / BOM / CPL / 网表"],
    ["done", "完成", "项目已保存"],
  ];
  return {
    id: "f1",
    prompt: "测试板",
    title: "",
    strategy: "balanced",
    chamfer: true,
    status: "running",
    current_step: 0,
    total_steps: 8,
    project_id: null,
    created_at: "2026-01-01T00:00:00",
    updated_at: "2026-01-01T00:00:00",
    steps: defs.map(([id, title, subtitle], index) => ({
      id,
      index,
      title,
      subtitle,
      status: "pending",
      result: null,
      error: "",
      ms: 0,
    })),
  };
}

const SPEC_RESULT = {
  title: "测试板",
  mcu: "mcu_stm32",
  layers: 2,
  width_mm: 50,
  height_mm: 35,
  color: "blue",
  surface_finish: "HASL",
  features: { usb_c: true, swd: true },
  notes: ["识别到 USB-C 供电"],
  warnings: [],
  route_strategy: "balanced",
  chamfer: true,
};

const RESEARCH_RESULT = {
  queries: ["测试板 参考设计"],
  citations: [{ title: "STM32 参考", url: "https://example.com/ref", snippet: "snippet", source: "bing" }],
  key_parts: [],
  errors: [],
};

const PROVIDERS = {
  default: "deepseek",
  count: 2,
  configured: [],
  featured: ["deepseek"],
  providers: [
    {
      id: "deepseek",
      name: "DeepSeek",
      name_zh: "深度求索",
      featured: true,
      base_url: "https://api.deepseek.com/v1",
      default_base_url: "https://api.deepseek.com/v1",
      models: ["deepseek-chat", "deepseek-reasoner"],
      model: "deepseek-chat",
      env: ["DEEPSEEK_API_KEY"],
      key_hint: "sk-",
      docs: "https://platform.deepseek.com",
      notes: "",
      has_key: false,
      key_source: "",
      key_masked: "",
    },
    {
      id: "mimo",
      name: "Mimo",
      name_zh: "小米 Mimo",
      featured: true,
      base_url: "https://api.mimo.example/v1",
      default_base_url: "https://api.mimo.example/v1",
      models: ["mimo-7b"],
      model: "mimo-7b",
      env: ["MIMO_API_KEY"],
      key_hint: "",
      docs: "",
      notes: "",
      has_key: false,
      key_source: "",
      key_masked: "",
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter>
      <WorkbenchPage />
    </MemoryRouter>,
  );
}

describe("WorkbenchPage", () => {
  beforeEach(() => {
    routes = [];
    fetchMock.mockClear();
    vi.stubGlobal("fetch", fetchMock);
    routes.push({ method: "GET", re: /\/api\/wb\/overview$/, handler: () => OVERVIEW });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the home screen only, with catalog / provider / tool stats", async () => {
    renderPage();
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "home");
    expect(await screen.findByText("HardwareEngineer Workbench")).toBeInTheDocument();
    expect(await screen.findByText("737,760")).toBeInTheDocument();
    expect(screen.getByText("deepseek-chat")).toBeInTheDocument();
    expect(screen.getByText("64 个工具")).toBeInTheDocument();
    expect(screen.getByText("需要 API Key")).toBeInTheDocument();
    expect(screen.getByText("尚未配置 API Key")).toBeInTheDocument();
    expect(screen.getByText("全部项目实例与示例已删除。仅当已配置任意 AI 服务商 API Key 时，才允许创建新的电路板（Studio 工程、Workbench 流程、PCB 工具、AI Lab 提示词建板）。")).toBeInTheDocument();
    // Only one screen is mounted at a time.
    expect(screen.queryByText("AI Agent")).not.toBeInTheDocument();
  });

  it("navigates via the single command line: /catalog then opens a part screen", async () => {
    routes.push({
      method: "GET",
      re: /\/api\/wb\/catalog\/search\?/,
      handler: () => ({
        query: "STM32",
        total: 1,
        returned: 1,
        offset: 0,
        limit: 25,
        sort: "relevance",
        scanned_blocks: 3,
        took_ms: 42,
        items: [PART],
      }),
    });
    routes.push({ method: "GET", re: /\/api\/wb\/catalog\/categories/, handler: () => ({ categories: [{ name: "单片机", count: 500 }] }) });
    routes.push({ method: "GET", re: /\/api\/wb\/catalog\/part\/C8734$/, handler: () => PART });

    const user = userEvent.setup();
    renderPage();
    const input = await screen.findByLabelText("command line");
    await user.type(input, "/catalog STM32{Enter}");

    expect(await screen.findByText("结果 · 1 条")).toBeInTheDocument();
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "catalog");
    expect(screen.getByText("STM32F103C8T6")).toBeInTheDocument();

    await user.click(screen.getByText("C8734"));
    expect(await screen.findByText("核心参数")).toBeInTheDocument();
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "part");
    expect((await screen.findAllByText("ARM Cortex-M3 MCU, 64KB Flash")).length).toBeGreaterThan(0);
    // the catalog result table is gone: each interface is its own screen
    expect(screen.queryByText("结果 · 1 条")).not.toBeInTheDocument();
  });

  it("runs the flow wizard one step per screen and jumps to the next step", async () => {
    let flowState = makeFlow();
    routes.push({
      method: "POST",
      re: /\/api\/wb\/flows$/,
      handler: () => {
        flowState = makeFlow();
        return flowState;
      },
    });
    routes.push({ method: "GET", re: /\/api\/wb\/flows\/f1$/, handler: () => flowState });
    routes.push({
      method: "POST",
      re: /\/api\/wb\/flows\/f1\/next$/,
      handler: () => {
        const idx = flowState.current_step;
        if (idx < flowState.steps.length) {
          const result = idx === 0 ? SPEC_RESULT : RESEARCH_RESULT;
          flowState = {
            ...flowState,
            current_step: idx + 1,
            status: idx + 1 >= flowState.steps.length ? "done" : "running",
            steps: flowState.steps.map((s, i) => (i === idx ? { ...s, status: "done", result, ms: 120 } : s)),
          };
        }
        return flowState;
      },
    });

    const user = userEvent.setup();
    renderPage();
    const input = await screen.findByLabelText("command line");
    await user.type(input, "/flow 测试板{Enter}");

    expect(await screen.findByText("STEP 1 / 8")).toBeInTheDocument();
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "flow");
    expect(await screen.findByText("需求解析")).toBeInTheDocument();
    // step 1 result is shown, step 2 is not yet rendered
    expect(await screen.findByText(/识别到 USB-C 供电/)).toBeInTheDocument();
    expect(screen.queryByText("STEP 2 / 8")).not.toBeInTheDocument();
    expect(screen.queryByText("资料研究")).not.toBeInTheDocument();

    // stop the auto-advance timer so the test drives the jump explicitly
    await user.click(screen.getByLabelText(/自动跳转/));
    await user.click(screen.getByText("立即继续 →"));

    expect(await screen.findByText("STEP 2 / 8")).toBeInTheDocument();
    expect(await screen.findByText("资料研究")).toBeInTheDocument();
    expect(screen.getByText("测试板 参考设计")).toBeInTheDocument();
    expect(screen.queryByText(/识别到 USB-C 供电/)).not.toBeInTheDocument();
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "flow");
  });

  it("switches to pure CLI single-line mode and back with /gui", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByText("CLI 模式"));
    expect(screen.queryByTestId("wb-screen")).not.toBeInTheDocument();
    expect(screen.getByTestId("cli-log")).toBeInTheDocument();

    const input = screen.getByLabelText("command line");
    await user.type(input, "/overview{Enter}");
    expect(await screen.findByText(/737,760 条/)).toBeInTheDocument();
    expect(screen.getByText("› /overview")).toBeInTheDocument();

    await user.type(input, "/gui{Enter}");
    expect(await screen.findByTestId("wb-screen")).toBeInTheDocument();
    expect(screen.queryByTestId("cli-log")).not.toBeInTheDocument();
  });

  it("streams an agent turn over SSE and renders the persisted answer", async () => {
    const events = [
      { type: "stage", stage: "plan", status: "start", label: "规划任务" },
      { type: "tool", tool: "calc_led_resistor", ok: true, ms: 3, summary: {} },
      { type: "answer", content: "串联 300 Ω 电阻即可" },
      { type: "done", ms: 50, session_id: "s1" },
      { type: "result", session_id: "s1", turn: { id: "t1", content: "串联 300 Ω 电阻即可" } },
    ];
    routes.push({ method: "GET", re: /\/api\/wb\/agent\/sessions$/, handler: () => ({ sessions: [] }) });
    routes.push({
      method: "POST",
      re: /\/api\/wb\/agent\/stream$/,
      handler: () => ({ __raw: true, ...sseResponse(events.map((e) => `data: ${JSON.stringify(e)}\n\n`)) }),
    });
    routes.push({
      method: "GET",
      re: /\/api\/wb\/agent\/sessions\/s1$/,
      handler: () => ({
        id: "s1",
        title: "LED",
        created_at: "2026-01-01T00:00:00",
        updated_at: "2026-01-01T00:00:00",
        messages: [
          { role: "user", content: "LED 限流电阻怎么算" },
          {
            role: "assistant",
            content: "串联 300 Ω 电阻即可",
            intent_label: "电子计算",
            confidence: 0.9,
            source: "local",
            tool_calls: [{ tool: "calc_led_resistor", ok: true, ms: 3, summary: {} }],
            suggested_tools: ["calc_led_resistor"],
          },
        ],
      }),
    });

    const user = userEvent.setup();
    renderPage();
    const input = await screen.findByLabelText("command line");
    await user.type(input, "/agent LED 限流电阻怎么算{Enter}");

    expect(await screen.findByTestId("wb-screen")).toHaveAttribute("data-screen", "agent");
    expect(await screen.findByText("串联 300 Ω 电阻即可")).toBeInTheDocument();
    expect(screen.getAllByText(/calc_led_resistor/).length).toBeGreaterThan(0);
    expect(screen.getByText("电子计算")).toBeInTheDocument();
  });

  it("saves a provider API key from the providers screen", async () => {
    let saved: Record<string, unknown> | null = null;
    routes.push({ method: "GET", re: /\/api\/wb\/providers$/, handler: () => PROVIDERS });
    routes.push({
      method: "POST",
      re: /\/api\/wb\/providers\/deepseek$/,
      handler: (_url, init) => {
        saved = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
        return PROVIDERS.providers[0];
      },
    });

    const user = userEvent.setup();
    renderPage();
    await user.type(await screen.findByLabelText("command line"), "/providers{Enter}");

    expect(await screen.findByText("深度求索")).toBeInTheDocument();
    expect(screen.getByText("小米 Mimo")).toBeInTheDocument();
    expect(screen.getAllByText(/未配置 Key/).length).toBeGreaterThan(0);

    const deepseekCard = screen.getByText("深度求索").closest("div.rounded-lg") as HTMLElement;
    await user.click(within(deepseekCard).getByText("设置"));
    await user.type(screen.getByPlaceholderText("sk-…"), "sk-test-123");
    await user.click(screen.getByText("保存配置"));

    await waitFor(() => expect(saved).not.toBeNull());
    expect(saved).toMatchObject({ api_key: "sk-test-123" });
  });

  it("removes example screens and reports that project instances were deleted", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.type(await screen.findByLabelText("command line"), "/examples{Enter}");

    expect(await screen.findByTestId("wb-notice")).toHaveTextContent("项目实例已全部删除");
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "home");
    expect(screen.queryByText("温湿度采集节点")).not.toBeInTheDocument();
  });

  it("shows a global lock banner when no API key is configured and links to key setup", async () => {
    routes.push({
      method: "GET",
      re: /\/api\/wb\/health$/,
      handler: () => ({
        ok: true,
        board_creation: { requires_api_key: true, api_key_configured: false },
        api_gate: { configured: false, sources: [], message: "未配置" },
      }),
    });
    renderPage();
    const banner = await screen.findByTestId("wb-gate-banner");
    expect(banner).toHaveTextContent("未配置 API Key：Agent / 流程 / 工具 / 仿真 / 推理 / 命令行桥接 / 建板都会被强制拒绝");
    expect(within(banner).getByRole("link", { name: /去配置 API Key/ })).toHaveAttribute("href", "/lab?tab=keys");

    // Sim screen shows an inline lock notice and disables the run button when the gate is closed.
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("command line"), "/sim{Enter}");
    expect(await screen.findByTestId("wb-gate-notice")).toHaveTextContent("电路仿真（工作点 / 瞬态 / 直流扫描 / 交流 / 蒙特卡洛 / 傅里叶 / SVG）已被锁定");
    expect(screen.getAllByRole("button", { name: /需先配置 API Key/ }).length).toBeGreaterThan(0);
  });

  it("hides the lock banner once an API key is configured", async () => {
    routes.push({
      method: "GET",
      re: /\/api\/wb\/health$/,
      handler: () => ({
        ok: true,
        board_creation: { requires_api_key: true, api_key_configured: true },
        api_gate: { configured: true, sources: ["shared_custom"], message: "已配置" },
      }),
    });
    renderPage();
    await screen.findByText("HardwareEngineer Workbench");
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.queryByTestId("wb-gate-banner")).not.toBeInTheDocument();
  });
});
