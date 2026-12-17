import { fetchEventSource } from "@microsoft/fetch-event-source";
import { useEffect } from "react";

import { API_BASE } from "./client";
import { assertRunEvent } from "./contracts";
import { useHardwareRunStore } from "@/store/HardwareRunStore";

/**
 * Consume GET /api/hardware/events with @microsoft/fetch-event-source.
 * Every event is validated before it reaches zustand / react-query.
 */
export function useHardwareEventStream(runId: string | null): void {
  useEffect(() => {
    if (!runId) {
      return;
    }

    const controller = new AbortController();
    const store = () => useHardwareRunStore.getState();
    store().setStreamState("connecting");

    const url = `${API_BASE}/api/hardware/events?run_id=${encodeURIComponent(runId)}`;

    void fetchEventSource(url, {
      method: "GET",
      headers: { Accept: "text/event-stream" },
      signal: controller.signal,
      openWhenHidden: true,
      async onopen(response) {
        const contentType = response.headers.get("content-type") ?? "";
        if (!response.ok || !contentType.includes("text/event-stream")) {
          throw new Error(`SSE 连接失败（HTTP ${response.status}）`);
        }
        if (!controller.signal.aborted) {
          store().setStreamState("connected");
        }
      },
      onmessage(message) {
        if (!message.data) {
          return;
        }
        try {
          const event = assertRunEvent(JSON.parse(message.data) as unknown);
          const current = store();
          // Ignore events from a run the console no longer displays.
          if (current.runId !== event.run_id) {
            return;
          }
          current.applyRunEvent(event);
        } catch (error) {
          console.error("[hardware-sse] 忽略非法事件", error);
        }
      },
      onerror(error) {
        if (controller.signal.aborted) {
          throw error;
        }
        store().setStreamState("reconnecting");
        // Returning normally lets fetch-event-source retry with its default backoff.
        return;
      },
      onclose() {
        if (!controller.signal.aborted) {
          store().setStreamState("reconnecting");
        }
      },
    }).catch((error: unknown) => {
      if (controller.signal.aborted) {
        return;
      }
      store().setStreamState("error");
      console.error("[hardware-sse] 连接终止", error);
    });

    return () => {
      controller.abort();
    };
  }, [runId]);
}
