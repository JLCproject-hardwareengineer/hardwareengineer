import { useQuery } from "@tanstack/react-query";

import { queryClient, runSnapshotKey, workflowPresetKey } from "@/api/QueryClient";
import { fetchWorkflowPreset } from "@/api/hardware";
import type { RunEvent, ScenarioId, WorkflowPreset } from "@/api/types";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { SCENARIO_MAP } from "../scenarios";
import { deriveHardwareGuards, type HardwareGuards } from "./stateMachine";

export function useWorkflowPresetQuery(scenario: ScenarioId) {
  return useQuery<WorkflowPreset>({
    queryKey: workflowPresetKey(scenario),
    staleTime: Infinity,
    queryFn: async () => {
      const preset = (await fetchWorkflowPreset(SCENARIO_MAP[scenario].file)) as WorkflowPreset;
      if (!preset || !Array.isArray(preset.nodes) || !Array.isArray(preset.edges)) {
        throw new Error("工作流模板 JSON 缺少 nodes / edges");
      }
      return preset;
    },
  });
}

/**
 * Run snapshot is pushed by SSE into react-query's cache; this hook reads the
 * active run without re-fetching. Returns null while a run is starting.
 */
export function useRunSnapshotQuery(): RunEvent | null {
  const runId = useHardwareRunStore((state) => state.runId);
  const cached = runId ? queryClient.getQueryData<RunEvent>(runSnapshotKey(runId)) : undefined;

  const query = useQuery<RunEvent>({
    queryKey: runSnapshotKey(runId),
    enabled: runId !== null,
    initialData: cached,
    initialDataUpdatedAt: cached ? Date.now() : undefined,
    staleTime: Infinity,
    gcTime: 30 * 60 * 1000,
    retry: false,
    queryFn: () => {
      const data = runId ? queryClient.getQueryData<RunEvent>(runSnapshotKey(runId)) : undefined;
      if (!data) {
        throw new Error("运行快照不在缓存中，等待 SSE 推送");
      }
      return data;
    },
  });

  return query.data ?? null;
}

export function useHardwareGuards(): { snapshot: RunEvent | null; guards: HardwareGuards } {
  const snapshot = useRunSnapshotQuery();
  const gerberResolutions = useHardwareRunStore((state) => state.gerberResolutions);
  const bomDecisions = useHardwareRunStore((state) => state.bomDecisions);
  return {
    snapshot,
    guards: deriveHardwareGuards(snapshot, gerberResolutions, bomDecisions),
  };
}
