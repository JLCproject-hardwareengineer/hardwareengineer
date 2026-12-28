import { render as rtlRender, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

function render(ui: React.ReactElement, opts?: Parameters<typeof rtlRender>[1]) {
  return rtlRender(<MemoryRouter>{ui}</MemoryRouter>, opts);
}

import { SimExtraPanel } from "./SimExtraPanel";
import { SimDigitalPanel } from "./SimDigitalPanel";
import { SimSystemPanel } from "./SimSystemPanel";

let calls: { url: string; method: string; body?: Record<string, unknown> }[] = [];

function jsonRes(data: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, json: async () => data } as unknown as Response;
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : undefined;
      calls.push({ url, method, body });
      if (method === "GET" && url.includes("/sim/extra-presets")) {
        return jsonRes({ presets: [], analyses: [] });
      }
      if (method === "GET" && url.includes("/sim/logic-presets")) {
        return jsonRes({ presets: [], gates: ["and", "or", "xor", "dff"] });
      }
      if (method === "GET" && url.includes("/sim/verilog-presets")) {
        return jsonRes({ presets: [] });
      }
      if (method === "POST" && url.endsWith("/sim/noise")) {
        return jsonRes({
          ok: true,
          analysis: "noise",
          freq: [10, 100, 1000],
          noise_v_sqrt_hz: [1e-9, 1.2e-9, 1e-9],
          noise_density_nv_sqrt_hz: [1, 1.2, 1],
          density_nv_sqrt_hz: [1, 1.2, 1],
          integrated_noise_rms_v: 3.16e-7,
          median_density_nv_sqrt_hz: 1.0,
          input_referred_nv_sqrt_hz: 0.09,
          gain_db_at_fstart: 20.8,
          source_breakdown: [{ name: "R1", rms_v: 2e-7, share_pct: 40 }],
          summary: "噪声分析完成：积分噪声 316nV",
        });
      }
      if (method === "POST" && url.endsWith("/sim/stability")) {
        return jsonRes({
          ok: true,
          analysis: "stability",
          gain_crossover_hz: 10008,
          phase_margin_deg: 45.01,
          gain_margin_db: 9.04,
          summary: "相位裕度 45.01°",
        });
      }
      if (method === "POST" && url.endsWith("/sim/logic")) {
        return jsonRes({
          ok: true,
          sequential: false,
          gate_count: 5,
          dff_count: 0,
          converged: true,
          vectors_run: 8,
          summary: "全加器真值表验证通过",
          truth_table: [
            { a: 0, b: 0, cin: 0, sum: 0, cout: 0 },
            { a: 1, b: 0, cin: 1, sum: 0, cout: 1 },
          ],
          truth_table_columns: ["a", "b", "cin", "sum", "cout"],
          trace: [],
        });
      }
      if (method === "POST" && url.endsWith("/sim/verilog")) {
        return jsonRes({
          ok: true,
          engine: "python_rtl_sim",
          module: "counter4",
          ports: ["clk", "q"],
          vectors_run: 4,
          ms: 1.5,
          trace: [
            { step: 0, inputs: { clk: 1 }, outputs: { q: 1 } },
            { step: 1, inputs: { clk: 1 }, outputs: { q: 2 } },
          ],
        });
      }
      if (method === "POST" && url.endsWith("/sim/system")) {
        if (body?.kind === "thermal") {
          return jsonRes({
            ok: true,
            simulation: "thermal_rc",
            t: [0, 10, 30],
            temperatures: { stage_1: [25, 35, 70] },
            max_temperature_c: 70,
            t63_s: 30,
            summary: "热瞬态仿真完成",
          });
        }
        return jsonRes({ ok: true, efficiency_pct: 92.5, summary: "Buck 效率 92.5%" });
      }
      return jsonRes({ detail: `unmocked ${method} ${url}` }, 404);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Expanded simulation panels", () => {
  it("SimExtraPanel respects gateLocked and runs noise + stability analyses with plots/metrics", async () => {
    const notify = vi.fn();
    const { rerender } = render(<SimExtraPanel notify={notify} gateLocked />);
    expect(screen.getByRole("button", { name: /需先配置 API Key/ })).toBeDisabled();

    rerender(<MemoryRouter><SimExtraPanel notify={notify} gateLocked={false} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /运行分析/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/noise" && c.method === "POST")).toBe(true));
    expect(await screen.findByText("噪声分析完成：积分噪声 316nV")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "相位裕度 / 稳定性" }));
    await user.click(screen.getByRole("button", { name: /运行分析/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/stability")).toBe(true));
    expect(await screen.findByText("相位裕度 45.01°")).toBeInTheDocument();
  });

  it("SimDigitalPanel runs gate truth table and Verilog RTL presets", async () => {
    const notify = vi.fn();
    render(<SimDigitalPanel notify={notify} gateLocked={false} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: /运行逻辑仿真/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/logic")).toBe(true));
    expect(await screen.findByText("全加器真值表验证通过")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Verilog RTL 仿真" }));
    await user.click(screen.getByRole("button", { name: /运行 Verilog 仿真/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/verilog")).toBe(true));
    await waitFor(() => expect(screen.getByTestId("verilog-result")).toHaveTextContent("counter4"));
  });

  it("SimSystemPanel switches between thermal/buck and renders curves & loss data", async () => {
    const notify = vi.fn();
    render(<SimSystemPanel notify={notify} gateLocked={false} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Buck 降压电源" }));
    await user.click(screen.getByRole("button", { name: /运行Buck 降压电源/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/system" && c.body?.kind === "buck")).toBe(true));

    await user.click(screen.getByRole("button", { name: "热瞬态 / 多级 RC 热网络" }));
    await user.click(screen.getByRole("button", { name: /运行热瞬态/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/wb/sim/system" && c.body?.kind === "thermal")).toBe(true));
    expect(await screen.findByText("热瞬态仿真完成")).toBeInTheDocument();
  });
});
