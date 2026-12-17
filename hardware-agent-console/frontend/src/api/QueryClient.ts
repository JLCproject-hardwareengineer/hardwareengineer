import { QueryClient } from "@tanstack/react-query";

/**
 * Mirrors Skyvern's QueryClient shape: cached run snapshots stay warm while
 * the user inspects the canvas / tables; transient failures retry sparingly.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,
      retry: (failureCount, error) => {
        const status = (error as { status?: number } | null)?.status;
        if (typeof status === "number" && status >= 400 && status < 500) {
          return false;
        }
        return failureCount < 2;
      },
    },
    mutations: {
      retry: false,
    },
  },
});

export const runSnapshotKey = (runId: string | null) =>
  ["hardware", "run", runId ?? "none"] as const;

export const workflowPresetKey = (scenario: string) =>
  ["workflows", "preset", scenario] as const;
