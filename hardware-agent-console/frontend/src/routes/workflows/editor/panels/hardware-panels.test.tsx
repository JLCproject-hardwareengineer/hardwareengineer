import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { queryClient } from "@/api/QueryClient";
import { resetHardwareRunStoreForTests, useHardwareRunStore } from "@/store/HardwareRunStore";
import { makeRunEvent, seedRun } from "@/test/fixtures";
import type { RunEvent } from "@/api/types";
import { GerberCheckTable } from "./GerberCheckTable";
import { BomMatchTable } from "./BomMatchTable";
import { OrderSnapshotCard } from "./OrderSnapshotCard";
import { ApprovalGateDialog } from "./ApprovalGateDialog";

function renderWithQuery(ui: ReactElement) {
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

function jsonResponse(event: RunEvent): Response {
  return new Response(JSON.stringify(event), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  // Unmount first so resetting the shared store and clearing react-query cache
  // never triggers state updates on still-mounted components outside act().
  cleanup();
  resetHardwareRunStoreForTests();
  vi.unstubAllGlobals();
});

describe("GerberCheckTable", () => {
  it("keeps 提交订单 disabled until every mismatch row is resolved", async () => {
    const user = userEvent.setup();
    seedRun(makeRunEvent("handoff"));
    renderWithQuery(<GerberCheckTable />);

    const submit = screen.getByRole("button", { name: "提交订单" });
    expect(submit).toBeDisabled();
    expect(screen.getByTestId("gerber-diff-badge")).toHaveTextContent("2 项差异");
    expect(screen.getByTestId("gerber-progress")).toHaveTextContent("0/2");
    expect(screen.getByTestId("gerber-row-layers")).toHaveAttribute("data-mismatch", "true");
    expect(screen.getByTestId("gerber-row-quantity")).toHaveAttribute("data-mismatch", "true");
    expect(screen.getByTestId("gerber-row-thickness")).toHaveAttribute("data-mismatch", "false");

    await user.click(screen.getByRole("button", { name: "对层数使用解析值" }));
    expect(submit).toBeDisabled();
    expect(screen.getByTestId("gerber-progress")).toHaveTextContent("1/2");

    await user.click(screen.getByRole("button", { name: "对数量使用解析值" }));
    expect(submit).toBeEnabled();
    expect(screen.getByTestId("gerber-progress")).toHaveTextContent("2/2");

    await user.click(screen.getByRole("button", { name: "对层数中止流程" }));
    expect(submit).toBeDisabled();
    expect(screen.getByText("已选择中止流程，提交订单保持禁用")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "对层数使用解析值" }));
    expect(submit).toBeEnabled();
  });

  it("stays disabled while blocked even when all mismatches chose the parsed value", () => {
    seedRun(makeRunEvent("blocked"), {
      gerber: { layers: "parsed", quantity: "parsed" },
    });
    renderWithQuery(<GerberCheckTable />);
    const submit = screen.getByRole("button", { name: "提交订单" });
    expect(submit).toBeDisabled();
    expect(submit).toHaveAttribute("title", "流程处于阻塞状态，请先请求人工接管");
  });
});

describe("BomMatchTable", () => {
  it("renders green/yellow/red rows and enables 继续下单 only after every row is confirmed", async () => {
    const user = userEvent.setup();
    seedRun(makeRunEvent("handoff"));
    renderWithQuery(<BomMatchTable />);

    const continueButton = screen.getByRole("button", { name: "继续下单" });
    expect(continueButton).toBeDisabled();
    expect(screen.getByTestId("bom-confirmed-count")).toHaveTextContent("已确认 2/4");

    const row1 = screen.getByTestId("bom-row-1");
    const row3 = screen.getByTestId("bom-row-3");
    const row4 = screen.getByTestId("bom-row-4");
    expect(row1).toHaveAttribute("data-match-status", "exact");
    expect(row1).toHaveAttribute("data-confirmed", "true");
    expect(row3).toHaveAttribute("data-match-status", "partial");
    expect(row3).toHaveAttribute("data-confirmed", "false");
    expect(row4).toHaveAttribute("data-match-status", "none");
    expect(row4).toHaveAttribute("data-confirmed", "false");
    expect(within(row1).getByText("完全匹配")).toBeInTheDocument();
    expect(within(row3).getByText("部分匹配")).toBeInTheDocument();
    expect(within(row4).getByText("无匹配")).toBeInTheDocument();

    // Every row renders the three required actions.
    for (const row of [row1, row3, row4]) {
      expect(within(row).getByRole("button", { name: "接受替代料" })).toBeInTheDocument();
      expect(within(row).getByRole("button", { name: "人工指定型号" })).toBeInTheDocument();
      expect(within(row).getByRole("button", { name: "跳过该行" })).toBeInTheDocument();
    }
    expect(within(row1).getByRole("button", { name: "接受替代料" })).toBeDisabled();
    expect(within(row3).getByRole("button", { name: "接受替代料" })).toBeEnabled();
    expect(within(row4).getByRole("button", { name: "接受替代料" })).toBeDisabled();

    // Accept the partial alternative: still one pending row.
    await user.click(within(row3).getByRole("button", { name: "接受替代料" }));
    expect(row3).toHaveAttribute("data-confirmed", "true");
    expect(screen.getByTestId("bom-resolution-3")).toHaveTextContent("已确认 · 替代料");
    expect(continueButton).toBeDisabled();
    expect(screen.getByTestId("bom-confirmed-count")).toHaveTextContent("已确认 3/4");

    // Manually assign the unmatched row.
    await user.click(within(row4).getByRole("button", { name: "人工指定型号" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const input = screen.getByLabelText("指定 MPN / 立创商城编号");
    await user.clear(input);
    await user.type(input, "TS-1187A-B-A-B");
    await user.click(screen.getByRole("button", { name: "确认指定型号" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(row4).toHaveAttribute("data-confirmed", "true");
    expect(screen.getByTestId("bom-resolution-4")).toHaveTextContent("已确认 · 人工指定");
    expect(screen.getByTestId("bom-confirmed-count")).toHaveTextContent("已确认 4/4");
    expect(continueButton).toBeEnabled();
  });

  it("treats 跳过该行 as an explicit confirmation and keeps the red match state", async () => {
    const user = userEvent.setup();
    seedRun(makeRunEvent("handoff"));
    renderWithQuery(<BomMatchTable />);

    const continueButton = screen.getByRole("button", { name: "继续下单" });
    const row3 = screen.getByTestId("bom-row-3");
    const row4 = screen.getByTestId("bom-row-4");

    await user.click(within(row3).getByRole("button", { name: "接受替代料" }));
    await user.click(within(row4).getByRole("button", { name: "跳过该行" }));

    expect(row4).toHaveAttribute("data-match-status", "none");
    expect(row4).toHaveAttribute("data-confirmed", "true");
    expect(screen.getByTestId("bom-resolution-4")).toHaveTextContent("已确认 · 跳过");
    expect(within(row4).getByText("无匹配")).toBeInTheDocument();
    expect(continueButton).toBeEnabled();
  });

  it("stays disabled while blocked even when all rows are confirmed", () => {
    seedRun(makeRunEvent("blocked"), {
      bom: {
        3: { method: "accepted", mpn: "ESP32-S3-WROOM-1-N8R2", confirmed: true },
        4: { method: "skipped", mpn: null, confirmed: true },
      },
    });
    renderWithQuery(<BomMatchTable />);
    const continueButton = screen.getByRole("button", { name: "继续下单" });
    expect(continueButton).toBeDisabled();
    expect(continueButton).toHaveAttribute("title", "流程处于阻塞状态，请先请求人工接管");
  });
});

describe("OrderSnapshotCard", () => {
  it("is read-only, has zero buttons, no payment wording and only a JLC external link", () => {
    seedRun(makeRunEvent("handoff"));
    renderWithQuery(<OrderSnapshotCard />);

    const card = screen.getByTestId("order-snapshot-card");
    expect(card).toHaveAttribute("data-readonly", "true");
    expect(within(card).getByTestId("order-no")).toHaveTextContent("SMT-20261217-0842");
    expect(within(card).getByTestId("order-total")).toHaveTextContent("¥295.20");
    expect(card).toHaveTextContent("SMT 单面贴片");
    expect(card).toHaveTextContent("SMT 贴片加工费");
    expect(card).toHaveTextContent("无铅钢网");

    // No interactive buttons, inputs, selects, switches or checkboxes exist in the card.
    expect(within(card).queryAllByRole("button")).toHaveLength(0);
    expect(
      card.querySelectorAll('input, select, textarea, button, [role="switch"], [role="checkbox"], [role="combobox"]'),
    ).toHaveLength(0);

    const links = within(card).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAccessibleName("打开嘉立创页面人工确认");
    expect(links[0]).toHaveAttribute("href", "https://www.jlc.com/");
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");

    const text = card.textContent ?? "";
    expect(text).not.toMatch(/付款|支付|充值/);
    expect(text).not.toContain("嘉立创帮我选型");
    expect(text).toContain("人工选型 · 只读");

    const mode = within(card).getByTestId("selection-mode");
    expect(mode).toHaveAttribute("data-readonly", "true");
    expect(mode.tagName).toBe("SPAN");
  });
});

describe("handoff approval gate + resume state machine", () => {
  it("does not call resume on render; confirming the gate calls approve once and unlocks done", async () => {
    const user = userEvent.setup();
    const done: RunEvent = { ...makeRunEvent("done"), revision: 2 };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(done));
    vi.stubGlobal("fetch", fetchMock);

    seedRun(makeRunEvent("handoff"));
    useHardwareRunStore.setState({ approvalDialogOpen: true });
    renderWithQuery(<ApprovalGateDialog />);

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "费用确认审批门" })).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    const confirm = screen.getByTestId("approval-confirm");
    expect(confirm).toHaveTextContent("确认并继续工作流");
    await user.click(confirm);

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/hardware/resume");
    expect(JSON.parse(String(init.body))).toEqual({
      run_id: "run_test_smt",
      gate_id: "gate_fee_confirm",
      decision: "approve",
    });
    await waitFor(() => expect(useHardwareRunStore.getState().status).toBe("done"));
    expect(useHardwareRunStore.getState().approvalDialogOpen).toBe(false);
  });

  it("turns the gate confirmation into decision=abort when a Gerber row chose 中止流程", async () => {
    const user = userEvent.setup();
    const blocked: RunEvent = { ...makeRunEvent("blocked"), revision: 2 };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(blocked));
    vi.stubGlobal("fetch", fetchMock);

    seedRun(makeRunEvent("handoff"), {
      gerber: { layers: "parsed", quantity: "abort" },
    });
    useHardwareRunStore.setState({ approvalDialogOpen: true });
    renderWithQuery(<ApprovalGateDialog />);

    const confirm = screen.getByTestId("approval-confirm");
    expect(confirm).toHaveTextContent("确认中止并结束流程");
    expect(screen.getAllByText(/decision=abort/).length).toBeGreaterThan(0);
    expect(fetchMock).not.toHaveBeenCalled();

    await user.click(confirm);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toEqual({
      run_id: "run_test_smt",
      gate_id: "gate_fee_confirm",
      decision: "abort",
    });
    await waitFor(() => expect(useHardwareRunStore.getState().status).toBe("blocked"));
    expect(useHardwareRunStore.getState().blocker?.code).toBe("OPERATOR_ABORTED");
  });

  it("only allows requestManualTakeover while blocked and resumes takeover once", async () => {
    const handoffAfterTakeover: RunEvent = { ...makeRunEvent("handoff"), revision: 2 };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(handoffAfterTakeover));
    vi.stubGlobal("fetch", fetchMock);

    seedRun(makeRunEvent("handoff"));
    await expect(useHardwareRunStore.getState().requestManualTakeover()).resolves.toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useHardwareRunStore.getState().status).toBe("handoff");

    seedRun(makeRunEvent("blocked"));
    const ok = await useHardwareRunStore.getState().requestManualTakeover();
    expect(ok).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/hardware/resume");
    expect(JSON.parse(String(init.body))).toEqual({
      run_id: "run_test_smt",
      gate_id: "gate_manual_takeover",
      decision: "takeover",
    });
    expect(useHardwareRunStore.getState().status).toBe("handoff");
    expect(useHardwareRunStore.getState().gate?.id).toBe("gate_fee_confirm");
  });
});
