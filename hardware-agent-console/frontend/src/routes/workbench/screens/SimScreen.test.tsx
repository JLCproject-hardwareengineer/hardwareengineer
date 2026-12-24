import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SimScreen } from "./SimScreen";
import type { ScreenProps, SimResult } from "../wbTypes";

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

const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = String(input);
  const method = (init?.method || "GET").toUpperCase();
  const hit = routes.find((r) => r.method === method && r.re.test(url));
  if (!hit) return jsonResponse({ detail: `no mock for ${method} ${url}` }, 404);
  return jsonResponse(await hit.handler(url, init));
});

const TRAN_RESULT: SimResult = {
  ok: true,
  analysis: "tran",
  errors: [],
  warnings: [],
  summary: "瞬态仿真完成：10 步（1ms）",
  elapsed_ms: 3.2,
  parsed: {
    title: "RC 充电瞬态",
    nodes: ["in", "out"],
    elements: [
      { name: "V1", type: "电压源", nodes: ["in", "0"], wave: "PULSE" },
      { name: "R1", type: "电阻", nodes: ["in", "out"], value: 1000 },
      { name: "C1", type: "电容", nodes: ["out", "0"], value: 1e-7 },
    ],
    element_count: 3,
    analyses: ["tran"],
    warnings: [],
    errors: [],
  },
  tran: {
    t: [0, 0.0005, 0.001],
    signals: { in: [0, 5, 5], out: [0, 3.2, 4.9] },
    metrics: {
      in: { min: 0, max: 5, pp: 5, rms: 4.08, frequency_hz: 1000 },
      out: { min: 0, max: 4.9, pp: 4.9, rms: 3.5, rise_time_s: 0.0002 },
    },
    steps: 10,
    step_size_s: 0.0001,
    tstop_s: 0.001,
    be_steps: 1,
    warnings: [],
    signal_names: ["in", "out"],
  },
};

const AC_RESULT: SimResult = {
  ok: true,
  analysis: "ac",
  errors: [],
  warnings: [],
  summary: "交流小信号分析完成：峰值 0.00 dB @ 1Hz，上限截止 1.591kHz",
  elapsed_ms: 2.1,
  parsed: {
    title: "RC 低通滤波器",
    nodes: ["in", "out"],
    elements: [],
    element_count: 3,
    analyses: ["ac"],
    warnings: [],
    errors: [],
  },
  ac: {
    freq: [1, 100, 10000],
    signals: {
      in: { mag_db: [0, 0, 0], phase_deg: [0, 0, 0] },
      out: { mag_db: [0, -0.04, -30], phase_deg: [0, -5, -88] },
    },
    metrics: {
      in: { peak_db: 0, peak_freq_hz: 1 },
      out: {
        peak_db: 0,
        peak_freq_hz: 1,
        cutoff_high_hz: 1591.2,
        bandwidth_hz: 1591.2,
        phase_at_cutoff_deg: -44.9,
      },
    },
    points: 3,
    signal_names: ["in", "out"],
    warnings: [],
  },
};

const OP_RESULT: SimResult = {
  ok: true,
  analysis: "op",
  errors: [],
  warnings: [],
  summary: "工作点求解完成：2 个节点，in=5V，a=1.9615V",
  elapsed_ms: 0.6,
  parsed: {
    title: "LED 限流电路",
    nodes: ["in", "a"],
    elements: [],
    element_count: 3,
    analyses: ["op"],
    warnings: [],
    errors: [],
  },
  op: {
    nodes: { in: 5, a: 1.9615 },
    branches: { "I(V1)": -0.02026 },
    devices: [
      { name: "V1", type: "电压源", current: -0.02026, power_w: -0.1013 },
      { name: "D1", type: "LED", voltage: 1.9615, current: 0.02026, on: true },
    ],
  },
};

function makeProps(overrides: Partial<ScreenProps> = {}): ScreenProps {
  return {
    params: {},
    navigate: vi.fn(),
    notify: vi.fn(),
    ...overrides,
  };
}

function simBody(init?: RequestInit): { netlist: string; analysis: string; options: Record<string, unknown> } {
  return JSON.parse(String(init?.body || "{}")) as { netlist: string; analysis: string; options: Record<string, unknown> };
}

describe("SimScreen", () => {
  beforeEach(() => {
    routes = [];
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockClear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("auto-runs the default preset and renders waveform, metrics and parsed summary", async () => {
    routes.push({
      method: "POST",
      re: /\/api\/wb\/sim\/run$/,
      handler: (_url, init) => {
        const body = simBody(init);
        expect(body.analysis).toBe("auto");
        expect(body.netlist).toContain("C1 out 0 100n");
        return TRAN_RESULT;
      },
    });
    const props = makeProps();
    render(<SimScreen {...props} />);

    expect((await screen.findAllByText("瞬态仿真完成：10 步（1ms）")).length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: /图表/ })).toBeInTheDocument();
    expect(screen.getAllByText("RC 充电瞬态").length).toBeGreaterThan(0);
    expect(screen.getByText("解析摘要")).toBeInTheDocument();
    expect(screen.getAllByText("4.9 V").length).toBeGreaterThan(0);
    expect(screen.getByText("3.2 ms")).toBeInTheDocument();
    await waitFor(() => expect(props.notify).toHaveBeenCalledWith(expect.stringContaining("瞬态仿真完成"), "ok"));
  });

  it("runs an edited netlist with the selected analysis and shows the AC frequency response", async () => {
    let last: { netlist: string; analysis: string } | null = null;
    routes.push({
      method: "POST",
      re: /\/api\/wb\/sim\/run$/,
      handler: (_url, init) => {
        last = simBody(init);
        return AC_RESULT;
      },
    });
    const user = userEvent.setup();
    render(<SimScreen {...makeProps({ params: { preset: "divider" } })} />);

    // wait for initial auto run of the divider preset
    await waitFor(() => expect(last).not.toBeNull());
    expect(last!.analysis).toBe("auto");

    const textarea = screen.getByLabelText("网表");
    await user.clear(textarea);
    await user.type(textarea, "V1 in 0 AC 1{{enter}}R1 in out 1k{{enter}}C1 out 0 100n{{enter}}.ac dec 20 1 1meg");
    await user.click(screen.getByRole("button", { name: "交流" }));
    await user.click(screen.getAllByRole("button", { name: "运行" })[0]);

    await waitFor(() => expect(last!.analysis).toBe("ac"));
    expect(last!.netlist).toContain("R1 in out 1k");
    expect((await screen.findAllByText(/峰值 0.00 dB/)).length).toBeGreaterThan(0);
    expect(screen.getAllByText("1.591kHz").length).toBeGreaterThan(0);
    expect(screen.getByText("增益 (dB)")).toBeInTheDocument();
    expect(screen.getByText("相位 (°)")).toBeInTheDocument();
  });

  it("switches to an operating-point preset and renders node voltages and device table", async () => {
    let last: { netlist: string; analysis: string } | null = null;
    routes.push({
      method: "POST",
      re: /\/api\/wb\/sim\/run$/,
      handler: (_url, init) => {
        last = simBody(init);
        return OP_RESULT;
      },
    });
    const user = userEvent.setup();
    render(<SimScreen {...makeProps({ params: { q: "led" } })} />);

    expect((await screen.findAllByText(/工作点求解完成/)).length).toBeGreaterThan(0);
    expect(last!.netlist).toContain("D1 a 0 LED");
    expect(screen.getByText("节点电压")).toBeInTheDocument();
    expect(screen.getAllByText("1.9615").length).toBeGreaterThan(0);
    expect(screen.getByText("器件工作点")).toBeInTheDocument();
    expect(screen.getByText("LED")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "语法帮助" }));
    expect(screen.getByText("网表语法速查")).toBeInTheDocument();
  });

  it("shows backend simulation errors without crashing", async () => {
    routes.push({
      method: "POST",
      re: /\/api\/wb\/sim\/run$/,
      handler: () => ({
        ok: false,
        analysis: "auto",
        errors: ["第 2 行：R1 需要 节点1 节点2 数值"],
        warnings: [],
        elapsed_ms: 0.2,
      }),
    });
    render(<SimScreen {...makeProps({ params: { q: "R1 in" } })} />);
    expect((await screen.findAllByText("仿真失败")).length).toBeGreaterThan(0);
    expect(screen.getByText("第 2 行：R1 需要 节点1 节点2 数值")).toBeInTheDocument();
  });

  it("runs Monte Carlo, Fourier and SVG tools from the toolbar", async () => {
    routes.push({ method: "POST", re: /\/api\/wb\/sim\/run$/, handler: () => AC_RESULT });
    routes.push({
      method: "POST", re: /\/api\/wb\/sim\/monte-carlo$/, handler: () => ({
        ok: true, seed: 42, runs: 40, successful: 40, failed: 0, tolerance: 0.05,
        distribution: "uniform", watch: "out", measure: "节点 out 工作点电压 (V)",
        samples: [5, 5.1], stats: { mean: 5.01, std: 0.09, min: 4.8, max: 5.2, p5: 4.85, p50: 5.01, p95: 5.18, cv_pct: 1.8 },
        histogram: { edges: [4.8, 5, 5.2], counts: [10, 30] },
        summary: "蒙特卡洛 40 次（种子 42）：均值 5.01，标准差 0.09",
      }),
    });
    routes.push({
      method: "POST", re: /\/api\/wb\/sim\/fourier$/, handler: () => ({
        ok: true, node: "out", samples: 201, fundamental_hz: 1000, fundamental_amplitude: 1, dc_offset: 0,
        harmonics: [{ n: 1, freq_hz: 1000, amplitude: 1, db_rel: 0 }, { n: 2, freq_hz: 2000, amplitude: 0.01, db_rel: -40 }],
        thd_percent: 1, snr_db: 40, summary: "傅里叶分析：基波 1000 Hz，THD 1.000%",
      }),
    });
    routes.push({
      method: "POST", re: /\/api\/wb\/sim\/svg$/, handler: () => ({
        ok: true, svg: '<svg xmlns="http://www.w3.org/2000/svg" role="img"><title>测试电路</title></svg>',
        width: 320, height: 200, elements: 2, nodes: ["in", "out"], title: "测试电路",
      }),
    });
    const user = userEvent.setup();
    render(<SimScreen {...makeProps()} />);
    await screen.findByText("解析摘要");

    await user.click(screen.getByRole("button", { name: "蒙特卡洛" }));
    expect(await screen.findByText(/蒙特卡洛 40 次（种子 42）/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "傅里叶 / THD" }));
    expect(await screen.findByText(/傅里叶分析：基波 1000 Hz/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "SVG 原理图" }));
    expect(await screen.findByText("手写渲染 · 无绘图库")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "下载 SVG" })).toBeInTheDocument();
  });

});
