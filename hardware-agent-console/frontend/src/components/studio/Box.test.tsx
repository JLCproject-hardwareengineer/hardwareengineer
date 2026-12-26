import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Box, MetricCard, PanelBox, ProgressBar, TabButton } from "./Box";

afterEach(cleanup);

describe("typed Studio Box primitives", () => {
  it("renders Box variants and PanelBox header/footer/actions", () => {
    render(
      <PanelBox title="封装焊盘" eyebrow="PIN MAP" subtitle="48 pins" actions={<button type="button">同步</button>} footer={<span>底部说明</span>} tone="accent">
        <Box variant="subtle" padding="sm" radius="lg" data-testid="inner-box">
          内容区
        </Box>
      </PanelBox>,
    );
    expect(screen.getByText("封装焊盘")).toBeInTheDocument();
    expect(screen.getByText("PIN MAP")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "同步" })).toBeInTheDocument();
    expect(screen.getByTestId("inner-box")).toHaveTextContent("内容区");
    expect(screen.getByText("底部说明")).toBeInTheDocument();
  });

  it("renders generic MetricCard with unit, progress and click handler", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(
      <MetricCard
        label="布通率"
        value={98.6}
        unit="%"
        sub="未布通 3 条"
        progress={98.6}
        tone="accent"
        onClick={onClick}
        testId="mc-route"
      />,
    );
    const card = screen.getByTestId("mc-route");
    expect(card).toHaveTextContent("98.6");
    expect(card).toHaveTextContent("%");
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "99");
    await user.click(card);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("clamps ProgressBar to 0..100 and sets TabButton aria-selected", () => {
    render(
      <>
        <ProgressBar value={135} label="p1" />
        <TabButton active icon={<span>i</span>}>PCB 模型</TabButton>
      </>,
    );
    expect(screen.getByLabelText("p1")).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getByRole("tab", { name: /PCB 模型/ })).toHaveAttribute("aria-selected", "true");
  });
});
