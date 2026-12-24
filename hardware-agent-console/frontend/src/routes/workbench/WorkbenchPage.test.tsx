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
    total: 32,
  },
  tools: 55,
  tool_groups: [
    { id: "catalog", title: "立创元件库", count: 6 },
    { id: "calc", title: "电子计算", count: 24 },
  ],
  legacy: { available: true, commands: 105, command_names: [] },
  examples: 3,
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

const EXAMPLES = {
  examples: [
    {
      id: "ex_env_sensor_node",
      title: "温湿度采集节点",
      prompt: "50x35mm 两层蓝色板",
      created_at: "2026-01-01T00:00:00",
      created_via: "cli: wb examples build",
      location: "examples/ex_env_sensor_node",
      summary: {
        size: "58×41mm",
        layers: 2,
        components: 39,
        nets: 26,
        routed: 87,
        total_connections: 98,
        drc_clean: false,
        drc_violations: 11,
        total_cost: 3.44,
        bom_lines: 20,
      },
      artifacts: ["bom.csv", "manifest.json"],
      steps: 8,
    },
    {
      id: "ex_atmega328_minimal",
      title: "ATmega328P 最小系统板",
      prompt: "双层绿色板",
      created_at: "2026-01-01T00:00:00",
      created_via: "cli: wb examples build",
      location: "examples/ex_atmega328_minimal",
      summary: { layers: 2, components: 37, drc_clean: false, drc_violations: 4 },
      artifacts: ["bom.csv"],
      steps: 8,
    },
    {
      id: "ex_ws2812_controller",
      title: "WS2812 灯效控制板",
      prompt: "4 层紫色板",
      created_at: "2026-01-01T00:00:00",
      created_via: "cli: wb examples build",
      location: "examples/ex_ws2812_controller",
      summary: { layers: 4, components: 47, drc_clean: false, drc_violations: 10 },
      artifacts: ["bom.csv"],
      steps: 8,
    },
  ],
};

const EXAMPLE_DETAIL = {
  ...EXAMPLES.examples[0],
  tags: ["sensor", "2-layer"],
  project_id: "p1",
  spec: { title: "测试" },
  steps: [
    { id: "spec", title: "需求解析", status: "done", ms: 120 },
    { id: "export", title: "导出制造文件", status: "done", ms: 300 },
  ],
  components: [{ ref: "U1", name: "STM32F103C8T6", value: "STM32F103C8T6", package: "LQFP-48" }],
  bom_rows: [
    {
      refs: "U2",
      comment: "AMS1117-3.3",
      footprint: "SOT-223",
      quantity: 1,
      unit_price: 0.2002,
      lcsc: "C6186",
      stock: 626404,
      match_mpn: "AMS1117-3.3",
      verified: true,
    },
  ],
  route: { routed_connections: 87, total_connections: 98, unrouted_connections: 11, via_count: 30, wire_length_mm: 900 },
  drc: { clean: false, violation_count: 11, counts_by_rule: { unrouted_connection: 11 }, violations: [{ rule: "unrouted_connection", message: "IO_PB1 未布通" }] },
  research: { citations: [] },
  artifacts: [
    { name: "bom.csv", bytes: 6331, preview: "Item,Qty\n1,1" },
    { name: "gerber.zip", bytes: 102400 },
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
    expect(screen.getByText("55 个工具")).toBeInTheDocument();
    expect(screen.getByText("3 个实例")).toBeInTheDocument();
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

  it("lists the three example projects and opens one detail screen", async () => {
    routes.push({ method: "GET", re: /\/api\/wb\/examples$/, handler: () => EXAMPLES });
    routes.push({ method: "GET", re: /\/api\/wb\/examples\/ex_env_sensor_node$/, handler: () => EXAMPLE_DETAIL });

    const user = userEvent.setup();
    renderPage();
    await user.type(await screen.findByLabelText("command line"), "/examples{Enter}");

    expect(await screen.findByText("温湿度采集节点")).toBeInTheDocument();
    expect(screen.getByText("ATmega328P 最小系统板")).toBeInTheDocument();
    expect(screen.getByText("WS2812 灯效控制板")).toBeInTheDocument();

    await user.click(screen.getAllByText("查看详情 →")[0]);
    expect((await screen.findAllByText("AMS1117-3.3")).length).toBeGreaterThan(0);
    expect(screen.getByTestId("wb-screen")).toHaveAttribute("data-screen", "example");
    expect(screen.getByText(/如实说明/)).toBeInTheDocument();
    expect(screen.queryByText("ATmega328P 最小系统板")).not.toBeInTheDocument();
  });
});
