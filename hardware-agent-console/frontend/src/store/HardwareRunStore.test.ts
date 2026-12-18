import { afterEach, describe, expect, it, vi } from "vitest";

import type { AgentTurn, RunEvent } from "@/api/types";
import { makeRunEvent } from "@/test/fixtures";
import { resetHardwareRunStoreForTests, useHardwareRunStore } from "./HardwareRunStore";

function jsonResponse(event: RunEvent, status = 200): Response {
  return new Response(JSON.stringify(event), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeTurn(turnId: string, stepOrder: number, reply = "AI 已完成当前步骤"): AgentTurn {
  return {
    turn_id: turnId,
    reply,
    summary: "步骤摘要",
    highlights: ["要点 1"],
    risks: ["风险 1"],
    suggestions: [],
    source: "live_ai",
    provider: "openai",
    model: "mock-model",
    latency_ms: 120,
    step_id: `step_${stepOrder}`,
    step_order: stepOrder,
    step_title: "当前步骤",
    user_message: "用户请求",
    tokens: 128,
    error: null,
    at: "2026-12-17T12:53:00Z",
  };
}

function awaitingEvent(revision: number, completed: number, turn?: AgentTurn): RunEvent {
  const base = makeRunEvent("handoff");
  return {
    ...base,
    revision,
    gate: null,
    next_action: { type: "await_user_request", label: "等待你的请求" },
    progress: {
      completed,
      total: 8,
      step_title: null,
      awaiting_step: "下一步标题",
    },
    active_atomic: { ...base.active_atomic, label: "等待你的请求：下一步「下一步标题」" },
    agent: {
      configured: true,
      mode: "live",
      provider: "openai",
      base_url: "http://127.0.0.1:8788/v1",
      model: "mock-model",
      turns: turn ? 1 : 0,
      last_turn: turn ?? null,
      history: turn ? [turn] : [],
    },
    suggestions: turn ? ["继续第 2 步：下一步标题"] : [],
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  resetHardwareRunStoreForTests();
});

describe("request-driven run store", () => {
  it("does not auto-start a run on load", () => {
    const state = useHardwareRunStore.getState();
    expect(state.runId).toBeNull();
    expect(state.messages).toHaveLength(0);
    expect(state.status).toBeNull();
  });

  it("creates the run on the first user request and executes exactly one step", async () => {
    const firstEvent = awaitingEvent(2, 1, makeTurn("turn_1", 1, "第 1 步完成"));
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(firstEvent));
    vi.stubGlobal("fetch", fetchMock);

    await useHardwareRunStore.getState().sendUserRequest({ prompt: "先生成第 1 步" });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/hardware/run");
    const body = JSON.parse(String(init.body)) as { prompt: string; scenario: string };
    expect(body.prompt).toBe("先生成第 1 步");
    expect(body.scenario).toBe("pcb_prototype");

    const state = useHardwareRunStore.getState();
    expect(state.runId).toBe(firstEvent.run_id);
    expect(state.progress?.completed).toBe(1);
    expect(state.messages.map((message) => message.role)).toEqual(["user", "assistant"]);
    expect(state.messages[1]).toMatchObject({
      body: "第 1 步完成",
      source: "live_ai",
      highlights: ["要点 1"],
      risks: ["风险 1"],
    });
    expect(state.suggestions).toEqual(["继续第 2 步：下一步标题"]);
  });

  it("advances exactly one step per later request via /api/hardware/message without duplication", async () => {
    const first = awaitingEvent(2, 1, makeTurn("turn_1", 1, "第 1 步完成"));
    const second = awaitingEvent(3, 2, makeTurn("turn_2", 2, "第 2 步完成"));
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(first))
      .mockResolvedValueOnce(jsonResponse(second));
    vi.stubGlobal("fetch", fetchMock);

    await useHardwareRunStore.getState().sendUserRequest({ prompt: "第一步" });
    await useHardwareRunStore.getState().sendUserRequest({ prompt: "继续第 2 步" });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [url, init] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(url).toBe("/api/hardware/message");
    expect(JSON.parse(String(init.body))).toMatchObject({
      run_id: first.run_id,
      message: "继续第 2 步",
    });

    let state = useHardwareRunStore.getState();
    expect(state.progress?.completed).toBe(2);
    expect(state.messages.filter((message) => message.role === "assistant")).toHaveLength(2);

    // Re-applying a stale revision must not duplicate the AI turn message.
    useHardwareRunStore.getState().applyRunEvent(second);
    state = useHardwareRunStore.getState();
    expect(state.messages.filter((message) => message.role === "assistant")).toHaveLength(2);
  });

  it("stops accepting step requests once the approval gate is reached", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const gated = makeRunEvent("handoff");
    useHardwareRunStore.getState().applyRunEvent(gated);

    await useHardwareRunStore.getState().sendUserRequest({ prompt: "再来一步" });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useHardwareRunStore.getState().error).toContain("审批门");
  });

  it("switching scenario clears the run and waits for a new request", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(awaitingEvent(2, 1, makeTurn("turn_1", 1))));
    vi.stubGlobal("fetch", fetchMock);
    await useHardwareRunStore.getState().sendUserRequest({ prompt: "第一步" });
    expect(useHardwareRunStore.getState().runId).not.toBeNull();

    useHardwareRunStore.getState().selectScenario("print_modeling");
    const state = useHardwareRunStore.getState();
    expect(state.scenario).toBe("print_modeling");
    expect(state.runId).toBeNull();
    expect(state.messages).toHaveLength(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
