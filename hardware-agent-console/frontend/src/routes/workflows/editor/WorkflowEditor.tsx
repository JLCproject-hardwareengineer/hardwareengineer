import { useHardwareEventStream } from "@/api/sse";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { Workspace } from "./Workspace";
import { AgentConfigDialog } from "./panels/AgentConfigDialog";
import { ApprovalGateDialog } from "./panels/ApprovalGateDialog";
import { ExternalHandoffDialog } from "./panels/ExternalHandoffDialog";
import { GenerationDialog } from "./panels/GenerationDialog";

/**
 * Hardware workflow editor entry. Mirrors Skyvern's WorkflowEditor/Workspace
 * split while swapping in the hardware-specific panels and state machine.
 */
export function WorkflowEditor() {
  const runId = useHardwareRunStore((state) => state.runId);
  useHardwareEventStream(runId);

  return (
    <>
      <Workspace />
      <ApprovalGateDialog />
      <ExternalHandoffDialog />
      <AgentConfigDialog />
      <GenerationDialog />
    </>
  );
}
