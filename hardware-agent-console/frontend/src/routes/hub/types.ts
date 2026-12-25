export type HubMode = "CUI" | "GUI" | "CLI";
export type HubTab = "flow" | "chips" | "encyclopedia" | "order" | "lab";

export interface CartLine {
  code: string;
  qty: number;
}

export interface FlowContext {
  prompt: string;
  flowId: string;
  netlist: string;
}

export interface StepOutput {
  lines: string[];
  codes?: string[];
  patch?: Partial<FlowContext>;
}

export interface FeatureStep {
  id: string;
  title: string;
  tag: string;
  hint: string;
  placeholder: string;
  example?: string;
  multiline?: boolean;
  run: (input: string, ctx: FlowContext) => Promise<StepOutput>;
}
