import {
  CheckCircledIcon,
  CursorArrowIcon,
  GlobeIcon,
  LightningBoltIcon,
  LockClosedIcon,
} from "@radix-ui/react-icons";
import { Handle, Position, type Node } from "@xyflow/react";
import type { ReactNode } from "react";

import type { HardwareNodeType, WorkflowNodeData } from "@/api/types";
import { cn } from "@/lib/utils";
import type { NodeRuntimeState } from "../hardware/stateMachine";

export interface HardwareFlowNodeData extends WorkflowNodeData {
  runtimeState: NodeRuntimeState;
}

export type HardwareFlowNode = Node<HardwareFlowNodeData, HardwareNodeType>;

interface NodeChrome {
  label: string;
  icon: ReactNode;
  iconClass: string;
}

const NODE_CHROME: Record<HardwareNodeType, NodeChrome> = {
  skyvern_block: {
    label: "SKYVERN BLOCK",
    icon: <GlobeIcon className="h-[13px] w-[13px]" />,
    iconClass: "bg-[#E8F0EC] text-[#285347]",
  },
  api_or_cli: {
    label: "API / CLI",
    icon: <LightningBoltIcon className="h-[13px] w-[13px]" />,
    iconClass: "bg-[#E6EFF6] text-[#235D80]",
  },
  browser_use_atomic: {
    label: "BROWSER USE ATOMIC",
    icon: <CursorArrowIcon className="h-[13px] w-[13px]" />,
    iconClass: "bg-[#EEE9FA] text-[#5B3FB5]",
  },
  approval_gate: {
    label: "APPROVAL GATE",
    icon: <LockClosedIcon className="h-[13px] w-[13px]" />,
    iconClass: "bg-[#FBEFD9] text-[#A45B08]",
  },
};

const STATE_CARD: Record<NodeRuntimeState, string> = {
  done: "border-[#C9DCD3] bg-[#F8FBF9]",
  active: "border-[#2F8A6B] bg-white shadow-[0_0_0_3px_rgba(14,107,80,0.10),0_8px_20px_-10px_rgba(14,107,80,0.35)]",
  blocked: "border-[#D26452] bg-[#FFF9F7] shadow-[0_0_0_3px_rgba(200,67,47,0.10)]",
  idle: "border-line bg-white/70 opacity-[0.82]",
};

export function BaseHardwareNode({
  nodeType,
  data,
  selected,
}: {
  nodeType: HardwareNodeType;
  data: HardwareFlowNodeData;
  selected?: boolean;
}) {
  const chrome = NODE_CHROME[nodeType];
  const runtime = data.runtimeState ?? "idle";
  const isGate = nodeType === "approval_gate";
  const cardState =
    runtime === "active" && isGate
      ? "border-[#DE9B2F] bg-[#FFFDF7] shadow-[0_0_0_3px_rgba(217,119,6,0.13),0_8px_20px_-10px_rgba(180,100,8,0.32)]"
      : STATE_CARD[runtime];

  return (
    <div
      data-testid={`flow-node-${data.order}`}
      data-node-type={nodeType}
      data-node-status={runtime}
      className={cn(
        "relative flex h-[46px] w-[284px] items-center gap-2.5 rounded-xl border px-2.5 shadow-node transition-[border-color,box-shadow,background-color,opacity] duration-300",
        cardState,
        selected && "ring-2 ring-ink/20 ring-offset-2 ring-offset-[#F1EEE7]",
      )}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} className="!-top-[4px]" />

      <div
        className={cn(
          "flex h-[28px] w-[28px] shrink-0 items-center justify-center rounded-lg",
          chrome.iconClass,
          runtime === "idle" && "opacity-70",
        )}
      >
        {chrome.icon}
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="eyebrow text-[7.5px] leading-none text-muted/90">
            {String(data.order).padStart(2, "0")} · {chrome.label}
          </span>
          {runtime === "active" && (
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full px-1.5 py-[1px] text-[8px] font-semibold leading-[1.35]",
                isGate
                  ? "bg-[#FDF0D8] text-[#9A5608]"
                  : "bg-accent-soft text-accent-dark",
              )}
            >
              <span
                className={cn(
                  "h-1 w-1 animate-soft-pulse rounded-full",
                  isGate ? "bg-[#D97706]" : "bg-accent",
                )}
              />
              {isGate ? "等待审批" : "下一步"}
            </span>
          )}
          {runtime === "blocked" && (
            <span className="inline-flex items-center gap-1 rounded-full bg-[#FBE3DD] px-1.5 py-[1px] text-[8px] font-semibold leading-[1.35] text-[#A53322]">
              <span className="h-1 w-1 rounded-full bg-[#C8432F]" />
              阻塞
            </span>
          )}
        </div>
        <div
          className={cn(
            "mt-[3px] truncate text-[12px] font-semibold leading-[1.2] tracking-[-0.005em]",
            runtime === "idle" ? "text-ink-soft" : "text-ink",
          )}
        >
          {data.title}
        </div>
        <div className="mt-[2px] truncate text-[9.5px] leading-[1.25] text-muted">{data.subtitle}</div>
      </div>

      <div className="flex h-[20px] w-[20px] shrink-0 items-center justify-center">
        {runtime === "done" && <CheckCircledIcon className="h-[14px] w-[14px] text-accent" />}
        {runtime === "active" && (
          <span
            className={cn(
              "relative flex h-[9px] w-[9px] items-center justify-center",
              isGate ? "text-[#D97706]" : "text-accent",
            )}
          >
            <span
              className={cn(
                "absolute h-[9px] w-[9px] animate-soft-pulse rounded-full opacity-30",
                isGate ? "bg-[#D97706]" : "bg-accent",
              )}
            />
            <span
              className={cn(
                "relative h-[5px] w-[5px] rounded-full",
                isGate ? "bg-[#D97706]" : "bg-accent",
              )}
            />
          </span>
        )}
        {runtime === "blocked" && (
          <span className="flex h-[14px] w-[14px] items-center justify-center rounded-full bg-[#FBE3DD] text-[9px] font-bold text-[#C8432F]">
            !
          </span>
        )}
        {runtime === "idle" && <span className="h-[5px] w-[5px] rounded-full border border-[#B9B4A7]" />}
      </div>

      <Handle type="source" position={Position.Bottom} isConnectable={false} className="!-bottom-[4px]" />
    </div>
  );
}
