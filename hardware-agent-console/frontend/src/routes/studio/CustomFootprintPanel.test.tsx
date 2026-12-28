import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CustomFootprintPanel } from "./CustomFootprintPanel";
import type { StudioProject } from "./studioApi";

interface CallRecord {
  url: string;
  method: string;
  body?: Record<string, unknown>;
}

let calls: CallRecord[] = [];
const customFp = {
  name: "CUSTOM_QFN8",
  source: "custom",
  pads: [
    { num: "1", label: "VCC", x: -1, y: -1, w: 0.4, h: 0.8, shape: "rect", layer: "top", drill: 0 },
    { num: "2", label: "GND", x: -1, y: 1, w: 0.4, h: 0.8, shape: "rect", layer: "top", drill: 0 },
  ],
};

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
      if (url.endsWith("/api/studio/footprints") && method === "GET") {
        return jsonRes({
          custom: [{ name: "SAVED_DIP4", pad_count: 4, width_mm: 8, height_mm: 4, updated_at: "now", description: "", footprint: { ...customFp, name: "SAVED_DIP4" } }],
          templates: {
            parametric: [
              { kind: "qfp", title: "QFP / LQFP 四边引脚", params: { pins: 48, pitch: 0.5, body: 7 }, notes: "四边引脚" },
              { kind: "dip", title: "DIP 直插", params: { pins: 8, pitch: 2.54 }, notes: "通孔" },
            ],
            builtin: ["r0603", "c0805"],
          },
          shapes: ["rect", "oval"],
          layers: ["top", "bottom", "multi"],
        });
      }
      if (url.endsWith("/api/studio/footprints/template") && method === "POST") {
        return jsonRes({ ok: true, saved: false, footprint: { ...customFp }, kicad: "(footprint ...)" });
      }
      if (url.endsWith("/api/studio/footprints") && method === "POST") {
        return jsonRes({ ok: true, name: body?.name, pad_count: 2, footprint: body?.footprint });
      }
      if (url.includes("/footprint") && url.includes("/projects/") && method === "POST") {
        return jsonRes({
          ...(mockProject() as object),
          revision: 2,
          drc: { violation_count: 0 },
          footprint_result: { footprint: "CUSTOM_QFN8", mapped: 2, dropped: [], changed: true },
        });
      }
      if (url.includes("/pin-map") && method === "POST") {
        return jsonRes({
          ...(mockProject() as object),
          revision: 3,
          pin_map_result: { imported: 2, skipped: 0, mode: "move", changed: true },
        });
      }
      return jsonRes({ detail: `unmocked ${method} ${url}` }, 404);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function mockProject(): StudioProject {
  return {
    id: "p1",
    revision: 1,
    design: { components: [{ ref: "U1", value: "QFN", package: "QFN" }, { ref: "R1", value: "10k", package: "0603" }] },
    drc: { violation_count: 0 },
  } as unknown as StudioProject;
}

describe("CustomFootprintPanel", () => {
  it("loads library, previews templates, saves and applies footprint when unlocked", async () => {
    const onApplied = vi.fn();
    render(<CustomFootprintPanel project={mockProject()} gateBlocked={false} onApplied={onApplied} />);

    expect(await screen.findByText("SAVED_DIP4")).toBeInTheDocument();
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "生成预览" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("/api/studio/footprints/template") && c.method === "POST" && c.body?.kind === "qfp")).toBe(true);
    });
    expect(await screen.findByDisplayValue("CUSTOM_QFN8")).toBeInTheDocument();

    // local pad edit updates model without network call
    const beforeCount = calls.length;
    const numInput = screen.getByLabelText("焊盘 1 引脚名");
    await user.clear(numInput);
    await user.type(numInput, "VDD");
    expect(calls.length).toBe(beforeCount);
    expect(screen.getByLabelText("焊盘 1 引脚名")).toHaveValue("VDD");

    await user.click(screen.getByRole("button", { name: "保存到库" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/studio/footprints") && c.method === "POST")).toBe(true));

    await waitFor(() => expect(screen.getByLabelText("目标元件位号")).toHaveValue("U1"));
    await user.click(screen.getByRole("button", { name: "应用到当前工程" }));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    const applyCall = calls.find((c) => c.url === "/api/studio/projects/p1/footprint");
    expect(applyCall?.body?.ref).toBe("U1");
  });

  it("imports batch pin-map CSV and disables gated actions when gateBlocked", async () => {
    const onApplied = vi.fn();
    const { rerender } = render(<CustomFootprintPanel project={mockProject()} gateBlocked={false} onApplied={onApplied} />);
    const user = userEvent.setup();

    const csv = screen.getByLabelText("批量引脚映射 CSV");
    await user.clear(csv);
    await user.type(csv, "ref,pad,net,label{enter}U1,1,VDD,VDD{enter}U1,2,GND,GND");
    await user.click(screen.getByRole("button", { name: "批量导入引脚映射" }));
    await waitFor(() => expect(onApplied).toHaveBeenCalledTimes(1));
    const pinCall = calls.find((c) => c.url === "/api/studio/projects/p1/pin-map");
    expect(pinCall?.body?.mode).toBe("move");
    expect(String(pinCall?.body?.items)).toContain("U1,1,VDD");

    rerender(<CustomFootprintPanel project={mockProject()} gateBlocked onApplied={onApplied} />);
    expect(screen.getByRole("button", { name: "生成预览" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "保存到库" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "应用到当前工程" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "批量导入引脚映射" })).toBeDisabled();
  });
});
