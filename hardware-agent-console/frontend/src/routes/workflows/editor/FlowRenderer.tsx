import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  ReactFlow,
  ReactFlowProvider,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useCallback, useEffect, useMemo } from "react";
import { ReloadIcon } from "@radix-ui/react-icons";

import { Button } from "@/components/ui/button";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import type { WorkflowPreset } from "@/api/types";
import { useRunSnapshotQuery, useWorkflowPresetQuery } from "./hardware/hooks";
import { deriveNodeStates, type NodeRuntimeState } from "./hardware/stateMachine";
import { nodeTypes, type HardwareFlowNode } from "./nodes";

function buildNodes(
  preset: WorkflowPreset,
  states: Record<string, NodeRuntimeState>,
  previous: HardwareFlowNode[] = [],
): HardwareFlowNode[] {
  const previousById = new Map(previous.map((node) => [node.id, node]));
  return preset.nodes.map((definition) => {
    const old = previousById.get(definition.id);
    return {
      id: definition.id,
      type: definition.type,
      position: old?.position ?? definition.position,
      data: {
        ...definition.data,
        runtimeState: states[definition.id] ?? "idle",
      },
      draggable: true,
      selectable: true,
      connectable: false,
      selected: old?.selected ?? false,
    };
  });
}

/** Re-fit once layout settles and whenever the gate banner changes canvas height. */
function FitViewOnLayout({ fitKey }: { fitKey: string }) {
  const { fitView } = useReactFlow<HardwareFlowNode>();
  const initialized = useNodesInitialized();

  useEffect(() => {
    if (!initialized) {
      return;
    }
    const timer = window.setTimeout(() => {
      void fitView({ padding: 0.025, maxZoom: 1, minZoom: 0.55, duration: 0 });
    }, 90);
    return () => window.clearTimeout(timer);
  }, [fitKey, initialized, fitView]);

  return null;
}

function PresetFlow({ preset }: { preset: WorkflowPreset }) {
  const snapshot = useRunSnapshotQuery();
  const nodeStates = useMemo(
    () => deriveNodeStates(preset.nodes, snapshot),
    [preset.nodes, snapshot],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState<HardwareFlowNode>(
    buildNodes(preset, nodeStates),
  );

  useEffect(() => {
    setNodes((previous) => buildNodes(preset, nodeStates, previous));
  }, [preset, nodeStates, setNodes]);

  const edges = useMemo<Edge[]>(() => {
    return preset.edges.map((edge) => {
      const sourceState = nodeStates[edge.source] ?? "idle";
      const targetState = nodeStates[edge.target] ?? "idle";
      let visual: "done" | "active" | "blocked" | "idle" = "idle";
      if (targetState === "done") {
        visual = "done";
      } else if (targetState === "blocked") {
        visual = "blocked";
      } else if (targetState === "active" && sourceState === "done") {
        visual = "active";
      }
      const color =
        visual === "blocked"
          ? "#C8432F"
          : visual === "active" || visual === "done"
            ? "#0E6B50"
            : "#B8B3A6";
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        type: "smoothstep",
        pathOptions: { borderRadius: 10 },
        animated: visual === "active",
        style: { stroke: color, strokeWidth: visual === "idle" ? 1.5 : 1.8 },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 10,
          height: 9,
          color,
        },
      };
    });
  }, [preset.edges, nodeStates]);

  const handleNodesChange = useCallback(
    (changes: Parameters<typeof onNodesChange>[0]) => onNodesChange(changes),
    [onNodesChange],
  );

  return (
    <div className="relative h-full w-full">
      <ReactFlowProvider>
        <ReactFlow<HardwareFlowNode>
          key={preset.id}
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={handleNodesChange}
          fitView
          fitViewOptions={{ padding: 0.025, maxZoom: 1, minZoom: 0.55 }}
          minZoom={0.55}
          maxZoom={1.3}
          nodesConnectable={false}
          elementsSelectable
          panOnScroll
          zoomOnScroll={false}
          zoomOnPinch
          zoomOnDoubleClick={false}
          proOptions={{ hideAttribution: true }}
          colorMode="light"
        >
          <Background variant={BackgroundVariant.Dots} gap={18} size={1.2} color="#CFC9BC" />
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
        <FitViewOnLayout fitKey={`${preset.id}:${snapshot?.status ?? "idle"}`} />
      </ReactFlowProvider>

      <div className="pointer-events-none absolute bottom-3 right-3 z-10 flex items-center gap-3 rounded-lg border border-line/80 bg-panel/95 px-2.5 py-1.5 text-[9.5px] font-medium text-muted shadow-sm backdrop-blur">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-accent" />
          已完成
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-[#D97706]" />
          当前
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-[#C8432F]" />
          阻塞
        </span>
      </div>
    </div>
  );
}

/**
 * Skyvern-style React Flow renderer. The preset JSON is the layout source;
 * runtime node colours are derived exclusively from the SSE snapshot status.
 */
export function FlowRenderer() {
  const scenario = useHardwareRunStore((state) => state.scenario);
  const { data: preset, isLoading, isError, error, refetch } = useWorkflowPresetQuery(scenario);

  if (isLoading) {
    return (
      <div className="flex h-full w-full items-center justify-center">
        <div className="flex items-center gap-2.5 rounded-xl border border-line bg-panel/90 px-4 py-2.5 text-xs text-muted shadow-sm">
          <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-line border-t-accent" />
          正在加载工作流模板…
        </div>
      </div>
    );
  }

  if (isError || !preset) {
    return (
      <div className="flex h-full w-full items-center justify-center p-6">
        <div className="max-w-[320px] rounded-xl border border-[#EFCBC3] bg-[#FFF8F6] p-4 text-center">
          <div className="text-xs font-semibold text-[#A53322]">工作流模板加载失败</div>
          <div className="mt-1.5 break-words text-[11px] leading-relaxed text-muted">
            {error instanceof Error ? error.message : "未知错误"}
          </div>
          <Button
            variant="secondary"
            size="sm"
            className="mt-3"
            onClick={() => void refetch()}
          >
            <ReloadIcon className="h-3 w-3" />
            重新加载
          </Button>
        </div>
      </div>
    );
  }

  return <PresetFlow key={preset.id} preset={preset} />;
}
