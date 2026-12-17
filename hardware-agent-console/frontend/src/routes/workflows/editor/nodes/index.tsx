import type { NodeProps, NodeTypes } from "@xyflow/react";

import { BaseHardwareNode, type HardwareFlowNode } from "./BaseHardwareNode";

export function SkyvernBlockNode(props: NodeProps<HardwareFlowNode>) {
  return <BaseHardwareNode nodeType="skyvern_block" data={props.data} selected={props.selected} />;
}

export function ApiOrCliNode(props: NodeProps<HardwareFlowNode>) {
  return <BaseHardwareNode nodeType="api_or_cli" data={props.data} selected={props.selected} />;
}

export function BrowserUseAtomicNode(props: NodeProps<HardwareFlowNode>) {
  return (
    <BaseHardwareNode
      nodeType="browser_use_atomic"
      data={props.data}
      selected={props.selected}
    />
  );
}

export function ApprovalGateNode(props: NodeProps<HardwareFlowNode>) {
  return <BaseHardwareNode nodeType="approval_gate" data={props.data} selected={props.selected} />;
}

export const nodeTypes = {
  skyvern_block: SkyvernBlockNode,
  api_or_cli: ApiOrCliNode,
  browser_use_atomic: BrowserUseAtomicNode,
  approval_gate: ApprovalGateNode,
} satisfies NodeTypes;

export type { HardwareFlowNode };
