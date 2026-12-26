import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StudioPage } from "./StudioPage";

const ATTRIBUTION = "嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com";

const HEALTH = {
  ok: true,
  app: "Hardware Agent Studio",
  version: "1.0.0",
  steps: ["parse", "design", "route", "drc", "scene"],
  strategies: [{ id: "fast", label: "快速", hint: "" }],
  presets: [{ label: "STM32 四层黑金开发板", prompt: "做一个四层 STM32 开发板" }],
  library: { total: 41, official_footprints: 16, in_stock: 41, db_path: "/tmp/jlc.sqlite3", attribution: ATTRIBUTION },
  cli: { mode: "command_only", detected: false, authenticated: false, binary: "", note: "未检测到 CLI" },
  ai: { configured: false, model: null },
  board_creation: { requires_api_key: true, api_key_configured: true },
  attribution: ATTRIBUTION,
  license_notice: "使用官方库时请声明出处为嘉立创EDA/EasyEDA官方库",
};

const STATS = {
  total: 41,
  in_stock: 41,
  base_library: 20,
  extended_library: 21,
  official_footprints: 16,
  synthesized_footprints: 25,
  categories: [{ category: "单片机", count: 3 }],
  seed_count: 41,
  last_sync: null,
  db_path: "/tmp/jlc.sqlite3",
  db_bytes: 204800,
  attribution: ATTRIBUTION,
  license_notice: "【强制要求/Requirement】必须显著声明出处为“嘉立创EDA/EasyEDA官方库”。",
};

const PART_SUMMARY = {
  code: "C8734",
  mpn: "STM32F103C8T6",
  brand: "STMicroelectronics",
  category: "单片机",
  package: "LQFP-48",
  description: "ARM Cortex-M3 MCU",
  stock: 10000,
  jlc_class: "base",
  price: 1.2,
  footprint_source: "jlc_library",
  footprint_name: "LQFP-48",
  pad_count: 48,
  body_type: "qfp",
  has_symbol: true,
  has_footprint_svg: false,
  has_3d: true,
  source: "seed",
  source_label: "嘉立创EDA/EasyEDA官方库 + JLCPCB SMT 库",
  synced_at: "2025-01-01T00:00:00Z",
  pins: 48,
};

const PART_DETAIL = {
  ...PART_SUMMARY,
  lcsc_url: "https://www.lcsc.com/product-detail/C8734.html",
  datasheet: "https://example.com/stm32.pdf",
  attributes: [{ name: "EEPROM", value: "-" }],
  footprint: {
    name: "LQFP-48",
    pads: [{ num: "1", x: -2.75, y: 4.25, w: 0.27, h: 1.5, shape: "oval", layer: "top" }],
    body: { type: "qfp", cx: 0, cy: 0, w: 7, d: 7, h: 1.4 },
  },
  symbol: { svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="none" stroke="#000"/></svg>', pins: [{ number: "1", name: "VBAT" }] },
  footprint_svg: "",
  model_3d: { uuid: "abc123", name: "LQFP-48" },
  license: "版权归属嘉立创EDA所有",
  attribution: ATTRIBUTION,
};

const SUMMARY = {
  title: "STM32 四层开发板",
  prompt: "做一个四层 STM32 开发板",
  mcu: "mcu_stm32",
  board: {
    width_mm: 85,
    height_mm: 60,
    requested_width_mm: 85,
    requested_height_mm: 60,
    layers: 4,
    thickness_mm: 1.6,
    copper_oz: 1,
    solder_mask_color: "black",
    solder_mask_hex: "#14181a",
    surface_finish: "沉金",
  },
  components: 38,
  nets: 29,
  bom_lines: 22,
  bom_cost: 12.34,
  routed_connections: 98,
  total_connections: 105,
  routed_pct: 93.3,
  unrouted_connections: 7,
  vias: 64,
  wire_length_mm: 1500.5,
  traces: 140,
  strategy: "fast",
  chamfer: true,
  route_elapsed_ms: 1900,
  drc_clean: false,
  drc_violations: 7,
  drc_geometry_violations: 0,
  parse_source: "local_rules",
  parse_model: null,
  timings: { parse_ms: 5, design_ms: 300, route_ms: 1900, drc_ms: 150, scene_ms: 8, total_ms: 2363 },
};

function makeProject() {
  return {
    id: "20250101-120000-abcd",
    prompt: "做一个四层 STM32 开发板",
    created_at: "2025-01-01T12:00:00",
    updated_at: "2025-01-01T12:00:00",
    revision: 1,
    spec: { ...SUMMARY, min_clearance_mm: 0.2, chamfer: true, route_strategy: "balanced", notes: [], prompt: "做一个四层 STM32 开发板" },
    design: {
      components: [
        {
          ref: "U1",
          role: "mcu_stm32",
          value: "STM32F103C8T6",
          mpn: "STM32F103C8T6",
          package: "LQFP-48",
          x: 30,
          y: 25,
          pins: [{ num: "1", net: "+3V3" }],
          pads_world: [{ num: "1", x: 27.5, y: 29, w: 0.27, h: 1.5, shape: "oval", layer: "top" }],
          courtyard_world: { x0: 24, y0: 19, x1: 36, y1: 31 },
          body_world: { type: "qfp", x: 30, y: 25, w: 7, d: 7, h: 1.4, color: "#1b1d1f" },
          size: { w: 12, h: 12 },
        },
      ],
      nets: [{ name: "+3V3", class: "power", width: 0.3, pins: [{ ref: "U1", pad: "1" }], id: 1, color: "#d97706", pad_count: 1 }],
      bom: {
        rows: [
          {
            part_code: "C8734",
            mpn: "STM32F103C8T6",
            value: "STM32F103C8T6",
            brand: "STMicroelectronics",
            package: "LQFP-48",
            footprint: "LQFP-48",
            qty: 1,
            refs: ["U1"],
            unit_price: 1.2,
            stock: 10000,
            jlc_class: "base",
            footprint_source: "jlc_library",
            lcsc_url: "https://www.lcsc.com/product-detail/C8734.html",
            datasheet: "",
            display_role: "MCU 主控",
            extended_price: 1.2,
            shortage: false,
          },
        ],
        component_count: 1,
        line_count: 1,
        total_cost: 12.34,
        currency: "CNY",
        price_note: "单价取自嘉立创 SMT 元件库参考价",
      },
      placement: { board_w: 85, board_h: 60, adjustments: [] },
      warnings: [],
    },
    routing: {
      traces: [{ net: "+3V3", net_id: 1, net_class: "power", layer: "top", width: 0.3, points: [[27.5, 29], [30, 29]], length_mm: 2.5, chamfered: true }],
      vias: [{ x: 30, y: 29, net: "+3V3", net_id: 1, diameter: 0.6, drill: 0.3 }],
      unrouted: [],
      net_stats: {},
      summary: { routed_connections: 98, total_connections: 105, unrouted_connections: 7, vias: 64, wire_length_mm: 1500.5, traces: 140, strategy: "fast", chamfer: true, elapsed_ms: 1900 },
    },
    drc: {
      clean: false,
      violation_count: 7,
      shown: 7,
      violations: [{ rule: "unrouted_connection", message: "IO_PB1 仍有未布通引脚：U1.19", nets: ["IO_PB1"] }],
      counts_by_rule: { unrouted_connection: 7 },
      unrouted: [{ net: "IO_PB1", net_id: 11, pins: ["U1.19"], reason: "no path" }],
      rules: { min_track_mm: 0.15, min_clearance_mm: 0.2, edge_clearance_mm: 0.5, min_via_diameter_mm: 0.4, min_via_drill_mm: 0.2, min_via_annular_ring_mm: 0.1 },
      checked: { pads: 167, trace_segments: 140, vias: 64, nets: 29 },
    },
    scene: {
      board: { width_mm: 85, height_mm: 60, thickness_mm: 1.6, layers: 4, solder_mask_color: "黑色", solder_mask_hex: "#14181a", surface_finish: "沉金", finish_hex: "#d4af37", copper_oz: 1, title: "STM32 四层开发板", units: "mm" },
      components: [{ ref: "U1", role: "mcu_stm32", body: { type: "qfp", x: 30, y: 25, w: 7, d: 7, h: 1.4, color: "#1b1d1f" }, pads: [] }],
      holes: [],
      traces: [{ net: "+3V3", layer: "top", width: 0.3, points: [[27.5, 29], [30, 29]] }],
      vias: [{ x: 30, y: 29, net: "+3V3", diameter: 0.6, drill: 0.3 }],
      routing_summary: {},
      stats: { board_volume_mm3: 8160, components: 1, holes: 0, pads: 0, traces: 1, vias: 1, unrouted: 0, triangle_estimate: 44 },
      attribution: { library: "嘉立创EDA / EasyEDA 官方元件库", note: "" },
    },
    log: [
      { step: "parse", label: "解析自然语言指令 → 硬件规格", status: "done", ms: 5, detail: "本地规则解析 · 标题「STM32 四层开发板」" },
      { step: "design", label: "生成原理图网表 / BOM / 自动布局", status: "done", ms: 300, detail: "38 个元件 · 29 个网络" },
      { step: "route", label: "自动布线（双层 A* 迷宫 + 多轮重启择优）", status: "done", ms: 1900, detail: "布通 98/105 连接" },
      { step: "drc", label: "设计规则检查（几何 + 连通性）", status: "warn", ms: 150, detail: "7 项待处理（几何违规 0 · 未布通 7）" },
      { step: "scene", label: "生成 PCB 板 3D 模型场景", status: "done", ms: 8, detail: "85×60×1.6 mm" },
    ],
    timings: { parse_ms: 5, design_ms: 300, route_ms: 1900, drc_ms: 150, scene_ms: 8, total_ms: 2363 },
    summary: SUMMARY,
    package: null,
    artifacts: [
      { id: "model.stl", label: "3D 模型 · STL", href: "/api/studio/projects/20250101-120000-abcd/download/model.stl", hint: "毫米单位三角网格" },
      { id: "gerber.zip", label: "制造文件包 · Gerber + 钻孔 + BOM + CPL", href: "/api/studio/projects/20250101-120000-abcd/download/gerber.zip", hint: "嘉立创下单用" },
    ],
  };
}

type Handler = (url: URL, init?: RequestInit) => unknown | undefined;

function stubFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const url = new URL(raw, "http://localhost");
    const result = handler(url, init);
    if (result === undefined) {
      return new Response(JSON.stringify({ detail: `未 mock 的请求：${url.pathname}` }), { status: 404, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify(result), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function baseHandler(extra?: Handler): Handler {
  return (url, init) => {
    const hit = extra?.(url, init);
    if (hit !== undefined) return hit;
    if (url.pathname === "/api/studio/health") return HEALTH;
    if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) return { items: [], total: 0 };
    if (url.pathname === "/api/studio/library/stats") return STATS;
    if (url.pathname === "/api/studio/library/sync-log") return { items: [], attribution: ATTRIBUTION };
    if (url.pathname === "/api/studio/library/parts") return { items: [PART_SUMMARY], total: 1, page: 1, page_size: 12, pages: 1, attribution: ATTRIBUTION };
    if (url.pathname === "/api/studio/library/parts/C8734") return PART_DETAIL;
    if (url.pathname === "/api/studio/library/presets") {
      return {
        presets: [
          { id: "mcu", label: "MCU / 主控", keywords: ["STM32F103"], keyword_count: 1 },
          { id: "power", label: "电源 / LDO / DC-DC / 充电", keywords: ["AMS1117"], keyword_count: 1 },
        ],
        default_ids: ["mcu"],
        total_keywords: 2,
        attribution: ATTRIBUTION,
        rate_limit_note: "仅调用官方 API",
      };
    }
    if (url.pathname.endsWith("/videos")) return { items: [], styles: ["assembly", "orbit", "inspect"] };
    if (url.pathname === "/api/studio/library/jobs") return { items: [], attribution: ATTRIBUTION };
    if (url.pathname === "/api/studio/library/catalog-status") {
      return {
        remote_total: 7342063, local_total: 50, official_footprints: 25, coverage: 0.0000068,
        api_window: 100000, cursor: { keyword_index: 0, page: 3 },
        last_enumeration: { added: 1000, pages: 10 },
        note: "仅通过官方公开接口按页拉取并限速，不做整站爬取。", attribution: ATTRIBUTION,
      };
    }
    if (url.pathname === "/api/studio/cli/status") {
      return { binary: "", binary_origin: "none", detected: false, candidates: [], credentials: { app_id_set: false, app_key_set: false, source: "none" }, authenticated: false, mode: "command_only", note: "未检测到 CLI", config_path: "/tmp/cli_config.json", templates: {}, actions: [{ id: "create_project", label: "在嘉立创创建工程" }], attribution: ATTRIBUTION };
    }
    if (url.pathname === "/api/studio/cli/config") {
      return { executable: "", app_id: "", app_key_set: false, timeout_s: 120, templates: {}, config_path: "/tmp/cli_config.json", status: { binary: "", binary_origin: "none", detected: false, candidates: [], credentials: { app_id_set: false, app_key_set: false, source: "none" }, authenticated: false, mode: "command_only", note: "未检测到 CLI", config_path: "/tmp/cli_config.json", templates: {}, actions: [{ id: "create_project", label: "在嘉立创创建工程" }], attribution: ATTRIBUTION } };
    }
    return undefined;
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/studio"]}>
      <StudioPage />
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("StudioPage", () => {
  it("renders prompt composer, pipeline placeholder and backend status", async () => {
    stubFetch(baseHandler());
    renderPage();
    expect(screen.getByText("Hardware Agent Studio · PCB 板级设计工作台")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /生成 PCB \+ 自动布线/ })).toBeInTheDocument();
    expect(screen.getByText("还没有 PCB 模型")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    expect(screen.getAllByText(/嘉立创EDA\/EasyEDA官方库/).length).toBeGreaterThan(0);
    // preset chip fills the prompt textarea
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "STM32 四层黑金开发板" }));
    expect((screen.getByPlaceholderText(/描述你的板子/) as HTMLTextAreaElement).value).toContain("STM32");
  });

  it("generates a project from a prompt and renders 2D/DRC/BOM/export views", async () => {
    const project = makeProject();
    const calls: { path: string; method: string; body?: unknown }[] = [];
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects" && init?.method === "POST") {
          calls.push({ path: url.pathname, method: "POST", body: init.body ? JSON.parse(String(init.body)) : undefined });
          return project;
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /生成 PCB \+ 自动布线/ }));

    // default view is the PCB model (2D board design), generated from the prompt
    await waitFor(() => expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument());
    // jsdom has no WebGL: switching to the independent 3D model viewer degrades gracefully
    await user.click(screen.getByRole("tab", { name: /^3D 模型/ }));
    await waitFor(() => expect(screen.getByText("3D 视图不可用")).toBeInTheDocument());
    expect(calls).toHaveLength(1);
    expect((calls[0].body as { prompt: string }).prompt).toContain("STM32F103");
    expect((calls[0].body as { chamfer: boolean }).chamfer).toBe(true);
    expect(screen.getAllByText("STM32 四层开发板").length).toBeGreaterThan(0);
    expect(screen.getByText("r1")).toBeInTheDocument();
    expect(screen.getByText("解析自然语言指令 → 硬件规格")).toBeInTheDocument();
    expect(screen.getByText("自动布线（双层 A* 迷宫 + 多轮重启择优）")).toBeInTheDocument();
    expect(screen.getAllByText(/布通 93.3%/).length).toBeGreaterThan(0);

    // PCB model (2D routing) view
    await user.click(screen.getByRole("tab", { name: /PCB 模型/ }));
    expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument();
    expect(screen.getByText(/顶层走线 1 段/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /重新布线/ })).toBeInTheDocument();

    // PCB 3D preview mode (read-only) + PCB video tab are present
    expect(screen.getByRole("tab", { name: /PCB 3D 预览/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /PCB 视频/ })).toBeInTheDocument();

    // DRC view
    await user.click(screen.getByRole("tab", { name: /^DRC/ }));
    expect(screen.getByText("几何通过 · 仍有未布通")).toBeInTheDocument();
    expect(screen.getByText(/IO_PB1 仍有未布通引脚/)).toBeInTheDocument();

    // BOM view
    await user.click(screen.getByRole("tab", { name: "BOM" }));
    expect(screen.getAllByText("STM32F103C8T6").length).toBeGreaterThan(0);
    expect(screen.getAllByText("C8734").length).toBeGreaterThan(0);
    expect(screen.getByText("¥12.34")).toBeInTheDocument();

    // Export view
    await user.click(screen.getByRole("tab", { name: "导出下载" }));
    expect(screen.getByText("3D 模型 · STL")).toBeInTheDocument();
    expect(screen.getByText("制造文件包 · Gerber + 钻孔 + BOM + CPL")).toBeInTheDocument();
  });

  it("browses the local JLC library mirror and opens a part detail", async () => {
    stubFetch(baseHandler());
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());

    await user.click(screen.getByRole("tab", { name: "元件库" }));
    await waitFor(() => expect(screen.getByText("STM32F103C8T6")).toBeInTheDocument());
    expect(screen.getByText("嘉立创EDA/EasyEDA官方库 · 本地镜像")).toBeInTheDocument();
    expect(screen.getByText(/共/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /STM32F103C8T6/ }));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("原理图符号 · SYMBOL")).toBeInTheDocument();
    expect(within(dialog).getByText("封装焊盘预览 · FOOTPRINT")).toBeInTheDocument();
    expect(within(dialog).getByAltText("STM32F103C8T6 原理图符号")).toBeInTheDocument();
    expect(within(dialog).getByText("版权归属嘉立创EDA所有")).toBeInTheDocument();
    expect(within(dialog).getByText("打开立创商城页面 ↗")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "关闭" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows CLI bridge status, config form and honest command-only result", async () => {
    const project = makeProject();
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects/20250101-120000-abcd/commands") {
          return {
            project_id: project.id,
            commands: [{ id: "create_project", label: "在嘉立创创建工程", argv: ["jlc-cli", "project", "create"], command: "jlc-cli project create --name demo", requires_credentials: true, optional: false }],
            cli_status: { binary: "", binary_origin: "none", detected: false, candidates: [], credentials: { app_id_set: false, app_key_set: false, source: "none" }, authenticated: false, mode: "command_only", note: "未检测到 CLI", config_path: "/tmp/cli_config.json", templates: {}, actions: [{ id: "create_project", label: "在嘉立创创建工程" }], attribution: ATTRIBUTION },
            package_dir: "/tmp/pkg",
            has_package: false,
            import_steps: ["打开嘉立创EDA专业版", "导入 schematic.json / Netlist.csv"],
          };
        }
        if (url.pathname === "/api/studio/projects/20250101-120000-abcd/cli/create_project" && init?.method === "POST") {
          return { executed: false, ok: false, action: "create_project", reason: "未检测到嘉立创 CLI 可执行文件", commands: [{ id: "create_project", label: "在嘉立创创建工程", argv: [], command: "jlc-cli project create --name demo", requires_credentials: true, optional: false }] };
        }
        if (url.pathname === "/api/studio/projects/20250101-120000-abcd" && (!init?.method || init.method === "GET")) {
          return project;
        }
        if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) {
          return { items: [{ id: project.id, created_at: project.created_at, updated_at: project.updated_at, prompt: project.prompt, revision: 1, summary: project.summary, has_package: false }], total: 1 };
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());

    // open the saved project from the history list
    await user.click(screen.getByRole("button", { name: /STM32 四层开发板/ }));
    await waitFor(() => expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /^3D 模型/ }));
    await waitFor(() => expect(screen.getByText("3D 视图不可用")).toBeInTheDocument());

    await user.click(screen.getByRole("tab", { name: "嘉立创 CLI" }));
    expect(screen.getByText("嘉立创 CLI 桥接状态")).toBeInTheDocument();
    expect(screen.getAllByText("仅命令模式").length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getByText("jlc-cli project create --name demo")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /在嘉立创创建工程$/ }));
    await waitFor(() => expect(screen.getByText(/未实际执行：未检测到嘉立创 CLI 可执行文件/)).toBeInTheDocument());
  });

  it("edits a library part pin map from the detail modal", async () => {
    const putCalls: { code: string; body: unknown }[] = [];
    const updatedDetail = {
      ...PART_DETAIL,
      symbol: {
        ...PART_DETAIL.symbol,
        pins: [{ number: "1", name: "VCC_EDITED" }],
        edited: true,
        original_pins: [{ number: "1", name: "VBAT" }],
      },
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/library/parts/C8734/pins" && init?.method === "PUT") {
          putCalls.push({ code: "C8734", body: init.body ? JSON.parse(String(init.body)) : undefined });
          return updatedDetail;
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "元件库" }));
    await waitFor(() => expect(screen.getByText("STM32F103C8T6")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /STM32F103C8T6/ }));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("引脚映射 · PIN MAP")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "编辑引脚" }));
    const nameInput = within(dialog).getByLabelText("第 1 脚名称");
    await user.clear(nameInput);
    await user.type(nameInput, "VCC_EDITED");
    await user.click(within(dialog).getByRole("button", { name: "保存引脚" }));
    await waitFor(() => expect(putCalls).toHaveLength(1));
    expect(putCalls[0].body).toEqual({ pins: [{ number: "1", name: "VCC_EDITED" }] });
    await waitFor(() => expect(within(dialog).getAllByText("已修改").length).toBeGreaterThan(0));
    expect(within(dialog).getByRole("button", { name: "恢复官方" })).toBeInTheDocument();
  });

  it("starts a bulk preset sync job and shows progress/summary", async () => {
    const posted: { body?: unknown }[] = [];
    const doneJob = {
      id: "20250101-120000-abcdef", kind: "batch", status: "done",
      params: { pages: 1 }, keywords: ["STM32F103"], total_steps: 2, done_steps: 2, progress: 1,
      added: 5, updated: 1, failed: 0, skipped: 2, total_in_db: 46, current: "",
      items: [{ code: "C990100", mpn: "NEW-IC", package: "0603", status: "added", keyword: "STM32F103" }],
      message: "完成 2/2 个关键词页", cancel_requested: false,
      started_at: "2025-01-01T12:00:00Z", finished_at: "2025-01-01T12:01:00Z",
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/library/sync-batch" && init?.method === "POST") {
          posted.push({ body: init.body ? JSON.parse(String(init.body)) : undefined });
          return { ok: true, job: doneJob, keyword_count: 1, unknown_presets: [] };
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "元件库" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /MCU \/ 主控/ })).toBeInTheDocument());
    expect(screen.getByText(/批量增量同步 · 按品类把官方库越扩越大/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /开始批量同步/ }));
    await waitFor(() => expect(posted).toHaveLength(1));
    const body = posted[0].body as { preset_ids: string[]; pages: number; max_parts: number; fetch_detail: boolean };
    expect(body.preset_ids).toEqual(["mcu"]);
    expect(body.fetch_detail).toBe(true);
    await waitFor(() => expect(screen.getByText("已完成")).toBeInTheDocument());
    expect(screen.getByText("新增 +5")).toBeInTheDocument();
    expect(screen.getByText("本地库 46")).toBeInTheDocument();
    expect(screen.getByText(/完成 2\/2 个关键词页/)).toBeInTheDocument();
  });

  it("edits project pins (change net / swap pads) and re-routes", async () => {
    const project = makeProject();
    const pinsPayload = {
      project_id: project.id,
      revision: 1,
      attribution: ATTRIBUTION,
      components: [
        {
          ref: "U1",
          role: "mcu_stm32",
          display_role: "MCU 主控",
          value: "STM32F103C8T6",
          mpn: "STM32F103C8T6",
          package: "LQFP-48",
          part_code: "C8734",
          footprint_name: "LQFP-48",
          pin_count: 3,
          connected_count: 2,
          pads: [
            { num: "1", name: "VBAT", net: "+3V3" },
            { num: "2", name: "PC13", net: "IO_PC13" },
            { num: "3", name: "NC", net: null },
          ],
        },
      ],
      nets: [
        { name: "+3V3", class: "power", width: 0.3, color: "#d97706", pad_count: 5 },
        { name: "IO_PC13", class: "signal", width: 0.2, color: "#c8432f", pad_count: 2 },
        { name: "GND", class: "power", width: 0.3, color: "#2f6b5e", pad_count: 6 },
      ],
    };
    const pinCalls: { body: { edits: { op: string; ref: string; pad?: string; net?: string | null; a?: string; b?: string }[] } }[] = [];
    const applied = {
      ...project,
      revision: 2,
      pin_edit_result: { applied: ["U1.1：+3V3 → GND"], warnings: [], changed: true, nets: 3 },
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) {
          return { items: [{ id: project.id, created_at: project.created_at, updated_at: project.updated_at, prompt: project.prompt, revision: 1, summary: project.summary, has_package: false }], total: 1 };
        }
        if (url.pathname === `/api/studio/projects/${project.id}` && (!init?.method || init.method === "GET")) return project;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && (!init?.method || init.method === "GET")) return pinsPayload;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && init?.method === "POST") {
          pinCalls.push({ body: init.body ? JSON.parse(String(init.body)) : { edits: [] } });
          return applied;
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /STM32 四层开发板/ }));
    await waitFor(() => expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /^3D 模型/ }));
    await waitFor(() => expect(screen.getByText("3D 视图不可用")).toBeInTheDocument());

    await user.click(screen.getByRole("tab", { name: "引脚编辑" }));
    await waitFor(() => expect(screen.getByLabelText("U1 焊盘 1 网络")).toBeInTheDocument());
    expect(screen.getByText("引脚编辑 · PIN EDITOR")).toBeInTheDocument();

    // swap two pads -> staged swap chip, then clear
    await user.click(screen.getAllByRole("button", { name: "⇄ 交换" })[0]);
    expect(screen.getByText(/已选择交换源/)).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: /⇄ 交换/ })[1]);
    expect(screen.getByText(/U1\.1 ⇄ U1\.2（交换网络）/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "清空修改" }));
    expect(screen.queryByText(/U1\.1 ⇄ U1\.2（交换网络）/)).not.toBeInTheDocument();

    // change pad 1 from +3V3 to GND -> staged set edit -> apply -> POST -> rerouted project shown
    await user.selectOptions(screen.getByLabelText("U1 焊盘 1 网络"), "GND");
    expect(screen.getByText("U1.1 → GND")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /应用并重新布线/ }));
    await waitFor(() => expect(pinCalls).toHaveLength(1));
    expect(pinCalls[0].body.edits).toEqual([{ op: "set", ref: "U1", pad: "1", net: "GND" }]);
    await waitFor(() => expect(screen.getByText(/已应用 1 处引脚修改并重新布线/)).toBeInTheDocument());
    expect(screen.getByText("r2")).toBeInTheDocument();
  });

  it("paginates the pin editor by component type with page controls", async () => {
    const project = makeProject();
    const mk = (ref: string, role: string, display_role: string, value: string, net: string | null) => ({
      ref, role, display_role, value, mpn: value, package: "0603", part_code: null,
      footprint_name: "0603", pin_count: 2, connected_count: net ? 1 : 0,
      pads: [
        { num: "1", name: "A", net },
        { num: "2", name: "B", net: null },
      ],
    });
    // U1 is last in ref order (like the real backend), so the editor must auto-open its page.
    const comps = [
      ...Array.from({ length: 6 }, (_, i) => mk(`C${i + 1}`, "cap_100n", "电容", "100nF", "GND")),
      ...Array.from({ length: 4 }, (_, i) => mk(`R${i + 1}`, "res_10k", "电阻", "10k", "+3V3")),
      mk("LED1", "led_red", "LED", "RED", "LED_STAT"),
      mk("U1", "mcu_stm32", "MCU 主控", "STM32F103C8T6", "GND"),
    ];
    const pinsPayload = {
      project_id: project.id,
      revision: 1,
      attribution: ATTRIBUTION,
      components: comps,
      nets: [
        { name: "GND", class: "power", width: 0.3, color: "#2f6b5e", pad_count: 6 },
        { name: "+3V3", class: "power", width: 0.3, color: "#d97706", pad_count: 4 },
        { name: "LED_STAT", class: "signal", width: 0.2, color: "#c8432f", pad_count: 2 },
      ],
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) {
          return { items: [{ id: project.id, created_at: project.created_at, updated_at: project.updated_at, prompt: project.prompt, revision: 1, summary: project.summary, has_package: false }], total: 1 };
        }
        if (url.pathname === `/api/studio/projects/${project.id}` && (!init?.method || init.method === "GET")) return project;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && (!init?.method || init.method === "GET")) return pinsPayload;
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /STM32 四层开发板/ }));
    await waitFor(() => expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: /^3D 模型/ }));
    await waitFor(() => expect(screen.getByText("3D 视图不可用")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "引脚编辑" }));

    // type tabs: MCU moved to front, counts per type
    const typeGroup = await screen.findByRole("group", { name: "按元件类型分页" });
    const chips = within(typeGroup).getAllByRole("button");
    expect(chips.map((b) => b.textContent?.replace(/\s+/g, ""))).toEqual([
      "全部12", "MCU主控1", "电容6", "电阻4", "LED1",
    ]);
    expect(screen.getByText("4 类 · 12 个元件")).toBeInTheDocument();

    // default selection is U1 (last in ref order) -> auto-opened on page 2 of 2
    await waitFor(() => expect(screen.getByLabelText("U1 焊盘 1 网络")).toBeInTheDocument());
    expect(screen.getByText("第 2/2 页 · 12 个")).toBeInTheDocument();

    // switch to 电容 type: filtered page, auto-selects first cap
    await user.click(within(typeGroup).getByRole("button", { name: /^电容/ }));
    expect(screen.getByText("第 1/1 页 · 6 个")).toBeInTheDocument();
    expect(screen.getByText("类型：电容")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("C1 焊盘 1 网络")).toBeInTheDocument());
    expect(screen.queryByTestId("pin-comp-U1")).not.toBeInTheDocument();
    expect(screen.getByTestId("pin-comp-C6")).toBeInTheDocument();

    // 电阻 type -> 4 items, R1 selected
    await user.click(within(typeGroup).getByRole("button", { name: /^电阻/ }));
    expect(screen.getByText("第 1/1 页 · 4 个")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("R1 焊盘 1 网络")).toBeInTheDocument());

    // back to 全部: page 1, then next page shows U1
    await user.click(within(typeGroup).getByRole("button", { name: /^全部/ }));
    expect(screen.getByText("第 1/2 页 · 12 个")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "下一页" }));
    expect(screen.getByText("第 2/2 页 · 12 个")).toBeInTheDocument();
    expect(screen.getByTestId("pin-comp-U1")).toBeInTheDocument();
    // flipping pages moves the right pane to the first component on the new page
    await waitFor(() => expect(screen.getByLabelText("R3 焊盘 1 网络")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "下一页" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "上一页" }));
    expect(screen.getByTestId("pin-comp-C1")).toBeInTheDocument();

    // page size 6 -> 2 pages
    await user.selectOptions(screen.getByLabelText("每页元件数"), "6");
    expect(screen.getByText("第 1/2 页 · 12 个")).toBeInTheDocument();
    expect(screen.queryByTestId("pin-comp-R2")).not.toBeInTheDocument();

    // search within the active type, and reset link clears type + search
    await user.click(within(typeGroup).getByRole("button", { name: /^电容/ }));
    await user.type(screen.getByLabelText("筛选元件"), "C3");
    expect(screen.getByText("第 1/1 页 · 1 个")).toBeInTheDocument();
    expect(screen.getByTestId("pin-comp-C3")).toBeInTheDocument();
    expect(screen.queryByTestId("pin-comp-C1")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重置筛选" }));
    expect(screen.getByText("第 1/2 页 · 12 个")).toBeInTheDocument();
    expect(screen.getByText("全部类型")).toBeInTheDocument();
  });

  it("blocks board creation without an API key and links to key settings", async () => {
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/health") {
          return { ...HEALTH, board_creation: { requires_api_key: true, api_key_configured: false } };
        }
        if (url.pathname === "/api/studio/projects" && init?.method === "POST") {
          return { detail: { code: "api_key_required", message: "创建电路板前必须配置 AI 服务商 API Key" } };
        }
        return undefined;
      }),
    );
    renderPage();
    await waitFor(() => expect(screen.getByTestId("studio-gate-banner")).toBeInTheDocument());
    expect(screen.getByTestId("studio-gate-banner")).toHaveTextContent("未配置 AI API Key：解析需求、新建工程、重新布线、DRC、引脚编辑、下载导出、工程打包、视频渲染、库同步都会被强制拒绝");
    expect(screen.getByRole("link", { name: /去配置 API Key/ })).toHaveAttribute("href", "/lab?tab=keys");
    const submit = screen.getByRole("button", { name: /创建电路板需先配置 API Key/ });
    expect(submit).toBeDisabled();
    expect(screen.getByRole("button", { name: "需先配置 API Key" })).toBeDisabled();
    expect(screen.queryByText("无模板")).not.toBeInTheDocument();
  });

  it("starts a full-catalog enumeration job from the library panel", async () => {
    const posts: { body?: unknown }[] = [];
    const enumJob = {
      id: "20250101-130000-fedcba", kind: "enumerate", status: "done",
      params: { pages: 50, page_size: 100 }, keywords: [""], total_steps: 50, done_steps: 50, progress: 1,
      added: 1000, updated: 0, failed: 0, skipped: 12, total_in_db: 1050, current: "",
      items: [{ code: "C990001", mpn: "ENUM-1", package: "0603", status: "added", keyword: "" }],
      message: "已枚举 50/50 页 · 新增 +1000 · 跳过 12 · 本地库 1050",
      cancel_requested: false, started_at: "2025-01-01T13:00:00Z", finished_at: "2025-01-01T13:10:00Z",
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/library/enumerate" && init?.method === "POST") {
          posts.push({ body: init.body ? JSON.parse(String(init.body)) : undefined });
          return { ok: true, job: enumJob, keyword_count: 1, scope: "catalog" };
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "元件库" }));
    await waitFor(() => expect(screen.getByText("全库枚举 · 官方接口分页持续补全")).toBeInTheDocument());
    expect(screen.getByText("7,342,063")).toBeInTheDocument();
    expect(screen.getByText("100,000")).toBeInTheDocument();
    expect(screen.getByText(/游标：关键词 0 · 第 3 页/)).toBeInTheDocument();
    expect(screen.getByText(/不做整站爬取/)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("本次枚举页数"), "50");
    await user.click(screen.getByRole("button", { name: /开始枚举（50 页 × 100 条）/ }));
    await waitFor(() => expect(posts).toHaveLength(1));
    const body = posts[0].body as { scope: string; pages: number; page_size: number; fetch_detail: boolean; delay_s: number; reset_cursor: boolean };
    expect(body).toMatchObject({ scope: "catalog", pages: 50, page_size: 100, fetch_detail: false, delay_s: 0.45, reset_cursor: false });
    await waitFor(() => expect(screen.getByText(/已枚举 50\/50 页 · 新增 \+1000/)).toBeInTheDocument());
    expect(screen.getAllByText(/本地库 1050/).length).toBeGreaterThan(0);
  });

  it("appends quick peripheral keywords to the prompt without duplicates", async () => {
    stubFetch(baseHandler());
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    const textarea = screen.getByPlaceholderText(/描述你的板子/) as HTMLTextAreaElement;
    const before = textarea.value;
    const chip = screen.getByRole("button", { name: "+ CAN 总线" });
    expect(chip).toHaveAttribute("aria-pressed", "false");
    await user.click(chip);
    expect(textarea.value).toBe(`${before}，CAN 总线`);
    expect(chip).toHaveAttribute("aria-pressed", "true");
    await user.click(chip);
    expect(textarea.value.split("CAN 总线").length - 1).toBe(1);
  });

  it("edits pad geometry, adds / removes pads and resets the footprint from the pin editor", async () => {
    const project = makeProject();
    const pinsPayload = {
      project_id: project.id,
      revision: 1,
      attribution: ATTRIBUTION,
      components: [
        {
          ref: "U1",
          role: "mcu_stm32",
          display_role: "MCU 主控",
          value: "STM32F103C8T6",
          mpn: "STM32F103C8T6",
          package: "LQFP-48",
          part_code: "C8734",
          footprint_name: "LQFP-48",
          footprint_source: "jlc_library",
          footprint_modified: false,
          x: 30,
          y: 25,
          rotation: 0,
          body: { type: "qfp", cx: 0, cy: 0, w: 7, d: 7, h: 1.4, color: "#1b1d1f" },
          courtyard_local: { x0: -5, y0: -5, x1: 5, y1: 5 },
          original_available: true,
          pin_count: 3,
          connected_count: 2,
          pads: [
            { num: "1", name: "VBAT", label: "VBAT", net: "+3V3", x: -4.5, y: 0, w: 0.6, h: 1.4, shape: "rect", layer: "top", drill: 0, plated: false },
            { num: "2", name: "PC13", label: "PC13", net: "IO_PC13", x: -2, y: 0, w: 0.6, h: 1.4, shape: "rect", layer: "top", drill: 0, plated: false },
            { num: "3", name: "NC", label: "NC", net: null, x: 0.5, y: 0, w: 0.6, h: 1.4, shape: "rect", layer: "top", drill: 0, plated: false },
          ],
        },
      ],
      nets: [
        { name: "+3V3", class: "power", width: 0.3, color: "#d97706", pad_count: 5 },
        { name: "IO_PC13", class: "signal", width: 0.2, color: "#c8432f", pad_count: 2 },
      ],
    };
    const pinCalls: { edits: { op: string; ref: string; pad?: string; net?: string | null; w?: number; x?: number; y?: number }[] }[] = [];
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) {
          return { items: [{ id: project.id, created_at: project.created_at, updated_at: project.updated_at, prompt: project.prompt, revision: 1, summary: project.summary, has_package: false }], total: 1 };
        }
        if (url.pathname === `/api/studio/projects/${project.id}` && (!init?.method || init.method === "GET")) return project;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && (!init?.method || init.method === "GET")) return pinsPayload;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && init?.method === "POST") {
          const body = init.body ? JSON.parse(String(init.body)) : { edits: [] };
          pinCalls.push(body);
          return {
            ...project,
            revision: 2,
            pin_edit_result: { applied: body.edits.map((e: { op: string; ref: string; pad?: string }) => `${e.op} ${e.ref}.${e.pad || ""}`), warnings: [], changed: true, nets: 2, geometry_changed: true },
          };
        }
        return undefined;
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /STM32 四层开发板/ }));
    await waitFor(() => expect(screen.getByTestId("board-2d-svg")).toBeInTheDocument());
    await user.click(screen.getByRole("tab", { name: "引脚编辑" }));
    await waitFor(() => expect(screen.getByTestId("footprint-canvas")).toBeInTheDocument());

    // select pad 1 from the table, change its width and stage the update_pad edit
    const clickTableRow = async (padName: string) => {
      const cell = screen.getAllByText(padName).find((el) => el.closest("table"));
      expect(cell).toBeTruthy();
      await user.click(cell as HTMLElement);
    };
    await clickTableRow("VBAT");
    const widthInput = await screen.findByLabelText("焊盘宽度");
    await user.clear(widthInput);
    await user.type(widthInput, "1.2");
    await user.click(screen.getByRole("button", { name: "暂存焊盘修改" }));
    expect(screen.getByText(/^U1\.1 焊盘修改（尺寸 1\.2×/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /应用并重新布线/ }));
    await waitFor(() => expect(pinCalls).toHaveLength(1));
    expect(pinCalls[0].edits).toEqual([{ op: "update_pad", ref: "U1", pad: "1", w: 1.2 }]);
    await waitFor(() => expect(screen.getByText(/已应用 1 处引脚修改并重新布线/)).toBeInTheDocument());

    // after the reload: stage add_pad then remove_pad, then reset_footprint replaces footprint ops
    await waitFor(() => expect(screen.getByLabelText("U1 焊盘 1 网络")).toBeInTheDocument());
    const newPadInput = screen.getByLabelText("新增焊盘编号");
    await user.clear(newPadInput);
    await user.type(newPadInput, "4");
    await user.click(screen.getByRole("button", { name: "＋ 新增焊盘" }));
    expect(screen.getByText(/^U1 新增焊盘 4$/)).toBeInTheDocument();
    await clickTableRow("NC");
    await user.click(screen.getByRole("button", { name: "删除焊盘" }));
    expect(screen.getByRole("button", { name: "确认删除焊盘？" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "确认删除焊盘？" }));
    expect(screen.getByText(/^U1 删除焊盘 3$/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "恢复原始封装" }));
    await user.click(screen.getByRole("button", { name: "确认恢复原始封装？" }));
    expect(screen.getByText(/^U1 恢复原始封装$/)).toBeInTheDocument();
    expect(screen.queryByText(/^U1 新增焊盘 4$/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /应用并重新布线/ }));
    await waitFor(() => expect(pinCalls).toHaveLength(2));
    expect(pinCalls[1].edits).toEqual([{ op: "reset_footprint", ref: "U1" }]);
  });

  it("opens the pin editor from the 2D board view and toggles pin numbers", async () => {
    const project = makeProject();
    const pinsPayload = {
      project_id: project.id,
      revision: 1,
      attribution: ATTRIBUTION,
      components: [
        {
          ref: "U1",
          role: "mcu_stm32",
          display_role: "MCU 主控",
          value: "STM32F103C8T6",
          mpn: "STM32F103C8T6",
          package: "LQFP-48",
          part_code: "C8734",
          footprint_name: "LQFP-48",
          pin_count: 1,
          connected_count: 1,
          pads: [{ num: "1", name: "VBAT", label: "VBAT", net: "+3V3", x: 0, y: 0, w: 1, h: 1, shape: "rect", layer: "top", drill: 0 }],
        },
      ],
      nets: [{ name: "+3V3", class: "power", width: 0.3, color: "#d97706", pad_count: 1 }],
    };
    stubFetch(
      baseHandler((url, init) => {
        if (url.pathname === "/api/studio/projects" && (!init?.method || init.method === "GET")) {
          return { items: [{ id: project.id, created_at: project.created_at, updated_at: project.updated_at, prompt: project.prompt, revision: 1, summary: project.summary, has_package: false }], total: 1 };
        }
        if (url.pathname === `/api/studio/projects/${project.id}` && (!init?.method || init.method === "GET")) return project;
        if (url.pathname === `/api/studio/projects/${project.id}/pins` && (!init?.method || init.method === "GET")) return pinsPayload;
        return undefined;
      }),
    );
    const user = userEvent.setup();
    const { container } = renderPage();
    await waitFor(() => expect(screen.getByText(/官方封装 16/)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /STM32 四层开发板/ }));
    const svg = await screen.findByTestId("board-2d-svg");
    expect(svg.querySelector('[data-layer="pads"] text')).toBeNull();
    await user.click(screen.getByRole("button", { name: "引脚号" }));
    expect(svg.querySelector('[data-layer="pads"] text')?.textContent).toBe("1");

    // click the component body in the 2D view -> jumps to the pin editor with U1 selected
    const comps = container.querySelector('[data-layer="components"]');
    const bodyRect = comps ? comps.querySelectorAll("rect")[1] : null;
    expect(bodyRect).not.toBeNull();
    fireEvent.click(bodyRect as Element);
    await waitFor(() => expect(screen.getByLabelText("U1 焊盘 1 网络")).toBeInTheDocument());
    expect(screen.getByRole("tab", { name: "引脚编辑" })).toHaveAttribute("aria-selected", "true");
  });
});
