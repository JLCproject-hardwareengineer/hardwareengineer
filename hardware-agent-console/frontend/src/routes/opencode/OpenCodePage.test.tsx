import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OpenCodePage } from "./OpenCodePage";
import { FEATURE_STEPS } from "./steps";
import { wbApi } from "@/routes/workbench/wbApi";

function renderPage() {
  return render(
    <MemoryRouter>
      <OpenCodePage />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("OpenCodePage sequential boxed inputs", () => {
  it("renders one boxed input per feature, first active and rest locked", () => {
    renderPage();
    expect(screen.getByTestId("oc-flow")).toBeInTheDocument();
    FEATURE_STEPS.forEach((s) => {
      expect(screen.getByTestId(`oc-box-${s.id}`)).toBeInTheDocument();
    });
    expect(screen.getByTestId(`oc-box-${FEATURE_STEPS[0].id}`)).toHaveAttribute("data-state", "active");
    expect(screen.getByTestId(`oc-box-${FEATURE_STEPS[1].id}`)).toHaveAttribute("data-state", "locked");
  });

  it("generates step 1 from real backend and advances to step 2", async () => {
    const user = userEvent.setup();
    vi.spyOn(wbApi, "reason").mockResolvedValue({
      query: "test",
      intent: "board_design",
      intent_label: "PCB / 电路板设计",
      analysis: { constraints: { board_mm: [40, 30] }, parts: ["STM32F103"], keywords: [], calculators: ["calc_led_resistor"] },
      answer: {
        summary: "ok",
        requirements: [],
        constraints: [],
        risks: [],
        next_actions: ["next one"],
        suggested_tools: [],
        citations: [],
        confidence: 0.9,
      },
      evidence: { web: [], catalog: [], calculators: [], errors: [] },
      source: "local",
      timings_ms: {},
    } as never);

    renderPage();
    await user.type(screen.getByTestId("oc-input-reason"), "做一个 40x30mm 双层板");
    await user.click(screen.getByTestId("oc-generate-reason"));

    await waitFor(() => {
      expect(screen.getByTestId("oc-box-reason")).toHaveAttribute("data-state", "done");
    });
    expect(screen.getByTestId("oc-output-reason")).toHaveTextContent(/board_mm\s+\[40, 30\]/);
    expect(screen.getByTestId("oc-box-catalog")).toHaveAttribute("data-state", "active");
  });

  it("shows a backend error inside the active box without advancing", async () => {
    const user = userEvent.setup();
    vi.spyOn(wbApi, "reason").mockRejectedValue(new Error("backend unavailable"));

    renderPage();
    await user.click(screen.getByTestId("oc-generate-reason"));

    await waitFor(() => {
      expect(screen.getByTestId("oc-error-reason")).toHaveTextContent("backend unavailable");
    });
    expect(screen.getByTestId("oc-box-reason")).toHaveAttribute("data-state", "active");
  });

  it("resets all boxes back to the first step", async () => {
    const user = userEvent.setup();
    vi.spyOn(wbApi, "reason").mockResolvedValue({
      query: "x",
      intent: "board_design",
      intent_label: "PCB",
      analysis: {},
      answer: { summary: "s", requirements: [], constraints: [], risks: [], next_actions: [], suggested_tools: [], citations: [], confidence: 1 },
      evidence: { web: [], catalog: [], calculators: [], errors: [] },
      source: "local",
      timings_ms: {},
    } as never);

    renderPage();
    await user.click(screen.getByTestId("oc-generate-reason"));
    await waitFor(() => expect(screen.getByTestId("oc-box-reason")).toHaveAttribute("data-state", "done"));
    await user.click(screen.getByTestId("oc-reset"));
    expect(screen.getByTestId("oc-box-reason")).toHaveAttribute("data-state", "active");
    expect(screen.getByTestId("oc-box-catalog")).toHaveAttribute("data-state", "locked");
  });
});
