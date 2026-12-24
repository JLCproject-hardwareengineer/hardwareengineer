"""API contract for the hardware Agent Console.

The netlist for this UI is the run event: every surface (canvas, stream,
snapshot, tables, generation workbench) renders from the same artifacts object
carried by SSE.

Interaction model: one user request advances exactly one workflow step. The
engine never walks the workflow timeline on its own; each step is executed by
the configured AI Agent API (OpenAI-compatible chat completions) or by the
local deterministic generator when no API key is configured.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["done", "blocked", "handoff"]
ScenarioId = Literal[
    "pcb_prototype",
    "smt_assembly",
    "bom_sourcing",
    "fa_market",
    "part_search",
    "print_modeling",
]
ResumeDecision = Literal["approve", "reject", "takeover", "abort"]
MatchStatus = Literal["exact", "partial", "none"]
NextActionType = Literal[
    "approval",
    "manual_takeover",
    "external_handoff",
    "await_user_request",
]
AgentSource = Literal["live_ai", "local_engine"]
GenerationKind = Literal["pcb", "smt", "model3d", "bom", "fa", "part"]


class RunRequest(BaseModel):
    scenario: ScenarioId = "smt_assembly"
    variables: dict[str, Any] = Field(default_factory=dict)
    files: list[Any] = Field(default_factory=list)
    prompt: str | None = None


class MessageRequest(BaseModel):
    run_id: str
    message: str = Field(min_length=1, max_length=4000)
    files: list[Any] = Field(default_factory=list)


class ResumeRequest(BaseModel):
    run_id: str
    gate_id: str
    decision: ResumeDecision


class AgentConfigUpdate(BaseModel):
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    provider: str | None = None
    json_mode: bool | None = None
    clear_key: bool = False


class GerberField(BaseModel):
    key: str
    label: str
    expected: str
    parsed: str
    mismatch: bool = False
    note: str | None = None


class GerberCheckArtifact(BaseModel):
    file_name: str
    parsed_at: str
    fields: list[GerberField]


class BomMatchRow(BaseModel):
    row_index: int
    user_mpn: str
    matched_mpn: str | None = None
    match_status: MatchStatus
    unit_price: float | None = None
    quantity: int = 1
    package: str | None = None
    note: str | None = None


class CartItem(BaseModel):
    name: str
    spec: str | None = None
    qty: int
    unit_price: float
    subtotal: float


class OrderSnapshot(BaseModel):
    order_no: str
    snapshot_at: str
    read_only: bool = True
    selection_mode: str = "manual_confirmed"
    params: dict[str, str]
    cart: list[CartItem]
    subtotal: float
    engineering_fee: float
    total: float
    currency: str = "CNY"
    target_url: str = "https://www.jlc.com/"


class SectionItem(BaseModel):
    label: str
    value: str
    detail: str | None = None


class GenerationTable(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[str]]


class GenerationSection(BaseModel):
    key: str
    title: str
    summary: str
    items: list[SectionItem] = Field(default_factory=list)
    table: GenerationTable | None = None


class GenerationArtifact(BaseModel):
    kind: GenerationKind
    title: str
    subtitle: str
    generated_at: str
    completed_steps: int = 0
    total_steps: int = 0
    sections: list[GenerationSection] = Field(default_factory=list)


class GeneratedFile(BaseModel):
    name: str
    kind: str
    description: str
    step_order: int
    media_type: str = "text/plain; charset=utf-8"
    size_bytes: int = 0


class StageReport(BaseModel):
    step_id: str
    order: int
    title: str
    engine: str
    status: Literal["done", "pending"]
    request: str | None = None
    summary: str | None = None
    reply: str | None = None
    highlights: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    source: AgentSource | None = None
    at: str | None = None


class AgentTurn(BaseModel):
    turn_id: str
    reply: str
    summary: str = ""
    highlights: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    source: AgentSource
    provider: str = "local-engine"
    model: str | None = None
    latency_ms: int = 0
    step_id: str | None = None
    step_order: int | None = None
    step_title: str | None = None
    user_message: str = ""
    tokens: int | None = None
    error: str | None = None
    at: str


class AgentInfo(BaseModel):
    configured: bool = False
    mode: Literal["live", "local"] = "local"
    provider: str = "local-engine"
    base_url: str = ""
    model: str = "local-hardware-generator"
    turns: int = 0
    last_turn: AgentTurn | None = None
    history: list[AgentTurn] = Field(default_factory=list)


class AgentConfigPublic(BaseModel):
    configured: bool
    mode: Literal["live", "local"]
    provider: str
    base_url: str
    model: str
    api_key_hint: str = ""
    env_file: str = ""
    json_mode: bool = True


class Artifacts(BaseModel):
    gerber_check: GerberCheckArtifact
    bom_matches: list[BomMatchRow]
    order_snapshot: OrderSnapshot
    generation: GenerationArtifact | None = None
    outputs: list[GeneratedFile] = Field(default_factory=list)


class NextAction(BaseModel):
    type: NextActionType
    label: str
    description: str | None = None
    gate_id: str | None = None
    url: str | None = None


class GateInfo(BaseModel):
    id: str
    title: str
    description: str


class Blocker(BaseModel):
    code: str
    title: str
    reason: str


class ActiveAtomic(BaseModel):
    label: str
    fields: list[str]
    target_url: str | None = None
    source: str = "skyvern-browser-use"


class RunProgress(BaseModel):
    """How far the user-driven agent has advanced through the pre-gate steps."""

    completed: int = Field(default=0, ge=0)
    total: int = Field(default=0, ge=0)
    step_title: str | None = None
    awaiting_step: str | None = None


class RunEvent(BaseModel):
    """The single golden-source snapshot broadcast over SSE."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    revision: int = 1
    scenario: ScenarioId
    workflow_id: str
    workflow_name: str
    stage: str
    status: RunStatus
    artifacts: Artifacts
    next_action: NextAction
    gate: GateInfo | None = None
    blocker: Blocker | None = None
    active_atomic: ActiveAtomic
    vnc_url: str | None = None
    created_at: str
    progress: RunProgress | None = None
    stage_label: str | None = None
    agent: AgentInfo = Field(default_factory=AgentInfo)
    stage_reports: list[StageReport] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
