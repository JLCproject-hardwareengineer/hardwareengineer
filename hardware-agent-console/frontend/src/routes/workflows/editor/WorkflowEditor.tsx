import { useHardwareEventStream } from "@/api/sse";
import { useHardwareRunStore } from "@/store/HardwareRunStore";
import { Workspace } from "./Workspace";
import { ApprovalGateDialog } from "./panels/ApprovalGateDialog";
import { ExternalHandoffDialog } from "./panels/ExternalHandoffDialog";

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
    </>
  );
}
