import { BrowserStream } from "./panels/BrowserStream";
import { BomMatchTable } from "./panels/BomMatchTable";
import { GerberCheckTable } from "./panels/GerberCheckTable";
import { OrderSnapshotCard } from "./panels/OrderSnapshotCard";
import { TaskChat } from "./panels/TaskChat";
import { WorkflowCanvas } from "./panels/WorkflowCanvas";

/**
 * Dashboard workspace layout adapted from Skyvern's Workspace:
 * left task chat · center flow canvas · right browser stream
 * bottom hardware-only gate panels.
 */
export function Workspace() {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2.5">
      <main className="grid min-h-0 flex-1 grid-cols-[286px_minmax(0,1fr)_384px] gap-2.5">
        <TaskChat />
        <WorkflowCanvas />
        <BrowserStream />
      </main>

      <section
        aria-label="硬件专用面板"
        className="grid h-[340px] shrink-0 grid-cols-[382px_minmax(0,1fr)_332px] gap-2.5"
      >
        <GerberCheckTable />
        <BomMatchTable />
        <OrderSnapshotCard />
      </section>
    </div>
  );
}
