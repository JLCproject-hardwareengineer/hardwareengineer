import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { HubPage } from "./HubPage";
import { wbApi } from "@/routes/workbench/wbApi";

function renderPage() {
  return render(
    <MemoryRouter>
      <HubPage />
    </MemoryRouter>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("HubPage modes and tabs", () => {
  it("renders GUI/CUI/CLI modes and all four tabs", () => {
    vi.spyOn(wbApi, "catalogStats").mockResolvedValue({ total: 7295367 } as never);
    vi.spyOn(wbApi, "catalogSearch").mockResolvedValue({ total: 0, items: [] } as never);
    vi.spyOn(wbApi, "encyclopedia").mockResolvedValue({ total: 0, categories: [], items: [] } as never);
    renderPage();
    expect(screen.getByTestId("hub-mode-GUI")).toBeInTheDocument();
    expect(screen.getByTestId("hub-mode-CUI")).toBeInTheDocument();
    expect(screen.getByTestId("hub-mode-CLI")).toBeInTheDocument();
    expect(screen.getByTestId("hub-tab-flow")).toBeInTheDocument();
    expect(screen.getByTestId("hub-tab-chips")).toBeInTheDocument();
    expect(screen.getByTestId("hub-tab-encyclopedia")).toBeInTheDocument();
    expect(screen.getByTestId("hub-tab-order")).toBeInTheDocument();
  });

  it("switches to CUI flow with big boxed inputs", async () => {
    const user = userEvent.setup();
    vi.spyOn(wbApi, "catalogStats").mockResolvedValue({ total: 7295367 } as never);
    vi.spyOn(wbApi, "catalogSearch").mockResolvedValue({ total: 0, items: [] } as never);
    vi.spyOn(wbApi, "encyclopedia").mockResolvedValue({ total: 0, categories: [], items: [] } as never);
    renderPage();
    await user.click(screen.getByTestId("hub-mode-CUI"));
    await user.click(screen.getByTestId("hub-tab-flow"));
    expect(screen.getByTestId("hub-flow")).toBeInTheDocument();
    expect(screen.getByTestId("hub-box-reason")).toHaveAttribute("data-state", "active");
    const input = screen.getByTestId("hub-input-reason");
    expect(input.tagName).toBe("TEXTAREA");
  });

  it("queries the crystal catalog and adds a chip to order", async () => {
    const user = userEvent.setup();
    vi.spyOn(wbApi, "catalogStats").mockResolvedValue({ total: 7295367 } as never);
    vi.spyOn(wbApi, "catalogSearch").mockResolvedValue({
      total: 1,
      returned: 1,
      items: [{ code: "C8734", mpn: "STM32F103C8T6", brand: "ST", package: "LQFP-48", category: "MCU", description: "", stock: 100, price: 1.44 }],
    } as never);
    vi.spyOn(wbApi, "jlcPart").mockResolvedValue({
      ok: true,
      code: "C8734",
      part: { code: "C8734", mpn: "STM32F103C8T6", brand: "ST", category: "MCU", package: "LQFP-48", description: "", stock: 215940, price: 1.4406, library_type: "expand", url: "https://item.szlcsc.com/C8734.html" },
    } as never);
    vi.spyOn(wbApi, "encyclopedia").mockResolvedValue({ total: 0, categories: [], items: [] } as never);
    vi.spyOn(wbApi, "jlcQuote").mockResolvedValue({
      ok: true, source: "jlcpcb_live", fetched_at: "now", lines: [], line_count: 0,
      total_cost: 0, currency: "CNY", order_url: "https://www.jlc.com/bom/order",
      parts_url: "https://www.jlc.com/parts/search", errors: [], notice: "manual",
    } as never);

    renderPage();
    await user.type(screen.getByTestId("hub-chip-search"), "STM32F103C8T6");
    await waitFor(() => expect(screen.getByTestId("hub-chip-grid")).toHaveTextContent("C8734"));
    await user.click(screen.getByText("C8734"));
    await waitFor(() => expect(screen.getByTestId("hub-chip-add")).toBeInTheDocument());
    await user.click(screen.getByTestId("hub-chip-add"));
    expect(screen.getByTestId("hub-cart-badge")).toHaveTextContent("1");
  });

  it("renders encyclopedia entries with real catalog examples", async () => {
    vi.spyOn(wbApi, "catalogStats").mockResolvedValue({ total: 7295367 } as never);
    vi.spyOn(wbApi, "catalogSearch").mockResolvedValue({ total: 0, items: [] } as never);
    vi.spyOn(wbApi, "encyclopedia").mockResolvedValue({
      total: 1,
      categories: [{ name: "基础元件", count: 1 }],
      items: [{ id: "resistor", title: "电阻 Resistor", category: "基础元件", summary: "限流分压", key_params: ["阻值"], tips: ["功率留余量"], query: "电阻", tool: "calc_ohm", examples: [{ code: "C10000", mpn: "R", package: "0603", price: 0.01 }] }],
    } as never);
    renderPage();
    await userEvent.setup().click(screen.getByTestId("hub-tab-encyclopedia"));
    await waitFor(() => expect(screen.getByTestId("hub-ency-resistor")).toHaveTextContent("电阻 Resistor"));
    expect(screen.getByTestId("hub-ency-resistor")).toHaveTextContent("C10000");
  });
});
