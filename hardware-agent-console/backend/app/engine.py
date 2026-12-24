"""Request-driven run engine + SSE fan-out.

Interaction model:
- ``POST /api/hardware/run`` creates a run and, when a prompt is supplied,
  executes exactly one step (the first one).
- ``POST /api/hardware/message`` executes exactly one additional step on behalf
  of the user's request. The engine never advances on its own.
- After the last pre-gate step the run pauses at the approval gate
  (``status="handoff"`` with a gate). ``resume`` applies the human decision:

    handoff --approve--> done
    handoff --reject---> blocked
    handoff --abort----> blocked
    blocked --takeover-> handoff (back at the approval gate)

``status`` remains contractually limited to ``done | blocked | handoff``.
Awaiting the next user request is represented by ``status="handoff"`` with
``gate=None`` and ``next_action.type="await_user_request"``.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from . import agent_ai
from .local_agent import (
    build_ai_context,
    local_step_result,
    next_step_suggestions,
)
from .models import (
    ActiveAtomic,
    AgentInfo,
    AgentTurn,
    Artifacts,
    Blocker,
    GateInfo,
    MessageRequest,
    NextAction,
    ResumeRequest,
    RunEvent,
    RunProgress,
    RunRequest,
    StageReport,
)
from .outputs import list_outputs
from .samples import (
    GATE_FEE,
    GATE_MANUAL,
    SCENARIO_META,
    SCENARIO_STEPS,
    active_atomic,
    awaiting_atomic,
    build_artifacts,
    step_atomic,
    step_engine,
)

SSE_KEEPALIVE_SECONDS = 15.0
SSE_EVENT_NAME = "stage"


class RunNotFoundError(LookupError):
    pass


class InvalidTransitionError(RuntimeError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _pending_reports(scenario: str, done_reports: list[StageReport]) -> list[StageReport]:
    steps = SCENARIO_STEPS[scenario]
    reports = [report.model_copy(deep=True) for report in done_reports]
    for index in range(len(done_reports), len(steps)):
        step_id, title = steps[index]
        reports.append(
            StageReport(
                step_id=step_id,
                order=index + 1,
                title=title,
                engine=step_engine(scenario, index),
                status="pending",
            )
        )
    return reports


class RunRecord:
    def __init__(self, run_id: str, scenario: str, created_at: str, vnc_url: str | None) -> None:
        self.run_id = run_id
        self.scenario = scenario
        self.created_at = created_at
        self.vnc_url = vnc_url
        self.completed = 0
        self.reports: list[StageReport] = []
        self.agent = AgentInfo(
            configured=agent_ai.is_configured(),
            mode="live" if agent_ai.is_configured() else "local",
            provider=agent_ai.get_provider() if agent_ai.is_configured() else "local-engine",
            base_url=agent_ai.get_base_url() if agent_ai.is_configured() else "",
            model=agent_ai.get_model() if agent_ai.is_configured() else "local-hardware-generator",
        )
        self.files: list[Any] = []
        self.lock = asyncio.Lock()
        self.subscribers: list[asyncio.Queue[RunEvent]] = []
        self.event: RunEvent = self._build_awaiting_event(revision=1, artifacts=build_artifacts(scenario, 0, created_at))

    def _build_awaiting_event(self, *, revision: int, artifacts: Artifacts) -> RunEvent:
        scenario = self.scenario
        meta = SCENARIO_META[scenario]
        steps = SCENARIO_STEPS[scenario]
        total = len(steps)
        completed = self.completed
        next_title = steps[completed][1] if completed < total else None
        if completed == 0:
            stage = "awaiting_request"
            stage_label = "等待你的请求 · 发送任务描述启动 AI Agent"
            next_label = f"发送请求，开始第 1 步：{next_title}"
            step_title = None
        else:
            stage = steps[completed - 1][0]
            stage_label = steps[completed - 1][1]
            next_label = f"发送请求，继续第 {completed + 1} 步：{next_title}"
            step_title = steps[completed - 1][1]
        if completed > 0 and step_engine(scenario, completed - 1) == "browser_use_atomic":
            active = step_atomic(scenario, steps[completed - 1][1], "browser_use_atomic")
        else:
            active = awaiting_atomic(scenario, next_title)
        return RunEvent(
            run_id=self.run_id,
            revision=revision,
            scenario=scenario,  # type: ignore[arg-type]
            workflow_id=meta["workflow_id"],
            workflow_name=meta["workflow_name"],
            stage=stage,
            stage_label=stage_label,
            status="handoff",
            artifacts=artifacts,
            next_action=NextAction(
                type="await_user_request",
                label=next_label,
                description="工作流由你的请求驱动：每发送一条请求，AI Agent 只执行下一步；不会自动推进。",
            ),
            gate=None,
            blocker=None,
            active_atomic=active,
            vnc_url=self.vnc_url,
            created_at=self.created_at,
            progress=RunProgress(
                completed=completed,
                total=total,
                step_title=step_title,
                awaiting_step=next_title,
            ),
            agent=self.agent.model_copy(deep=True),
            stage_reports=_pending_reports(scenario, self.reports),
            suggestions=next_step_suggestions(scenario, completed),
        )

    def _build_gate_event(self, *, revision: int, artifacts: Artifacts) -> RunEvent:
        scenario = self.scenario
        meta = SCENARIO_META[scenario]
        total = len(SCENARIO_STEPS[scenario])
        return RunEvent(
            run_id=self.run_id,
            revision=revision,
            scenario=scenario,  # type: ignore[arg-type]
            workflow_id=meta["workflow_id"],
            workflow_name=meta["workflow_name"],
            stage="approval_gate",
            stage_label=GATE_FEE.title,
            status="handoff",
            artifacts=artifacts,
            next_action=NextAction(
                type="approval",
                label="审阅费用确认审批门",
                description="全部前置步骤已由你的请求逐步推进完成；请人工审阅费用快照与检查项后确认。",
                gate_id=GATE_FEE.id,
            ),
            gate=GATE_FEE.model_copy(deep=True),
            blocker=None,
            active_atomic=active_atomic(scenario, "handoff"),
            vnc_url=self.vnc_url,
            created_at=self.created_at,
            progress=RunProgress(completed=total, total=total, step_title=None, awaiting_step=None),
            agent=self.agent.model_copy(deep=True),
            stage_reports=_pending_reports(scenario, self.reports),
            suggestions=[],
        )


class RunEngine:
    def __init__(self) -> None:
        self._runs: dict[str, RunRecord] = {}

    # ------------------------------------------------------------------ reads
    def get(self, run_id: str) -> RunRecord:
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise RunNotFoundError(run_id) from exc

    def snapshot(self, run_id: str) -> RunEvent:
        return self.get(run_id).event.model_copy(deep=True)

    # ----------------------------------------------------------------- writes
    async def create_run(self, request: RunRequest) -> RunEvent:
        scenario = request.scenario
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        created_at = _now_iso()
        vnc_url = os.getenv("SKYVERN_VNC_URL") or None
        record = RunRecord(run_id, scenario, created_at, vnc_url)
        record.files = list(request.files)
        self._runs[run_id] = record
        prompt = (request.prompt or "").strip()
        if not prompt:
            candidate = request.variables.get("prompt")
            if isinstance(candidate, str):
                prompt = candidate.strip()
        if prompt:
            async with record.lock:
                await self._process_step(record, prompt, list(request.files))
        return record.event.model_copy(deep=True)

    async def send_message(self, request: MessageRequest) -> RunEvent:
        record = self.get(request.run_id)
        async with record.lock:
            current = record.event
            if current.status == "blocked":
                raise InvalidTransitionError("流程处于 blocked 状态，请先请求人工接管。")
            if current.status == "done":
                raise InvalidTransitionError("流程已完成，没有后续步骤。")
            if current.gate is not None:
                raise InvalidTransitionError("流程已到达审批门，请先完成审批确认。")
            if current.next_action.type != "await_user_request":
                raise InvalidTransitionError("当前状态不接受新的步骤请求。")
            if record.completed >= len(SCENARIO_STEPS[record.scenario]):
                raise InvalidTransitionError("没有待执行的步骤。")
            message = request.message.strip()
            if not message:
                raise InvalidTransitionError("请求内容不能为空。")
            return await self._process_step(record, message, list(request.files))

    async def _process_step(self, record: RunRecord, user_message: str, files: list[Any]) -> RunEvent:
        scenario = record.scenario
        steps = SCENARIO_STEPS[scenario]
        total = len(steps)
        index = record.completed
        step_id, title = steps[index]
        order = index + 1
        engine_name = step_engine(scenario, index)
        at = _now_iso()

        artifacts = build_artifacts(scenario, order, at)
        artifacts.outputs = list_outputs(scenario, order)

        local = local_step_result(scenario, index, user_message)
        reply = local["reply"]
        summary = local["summary"]
        highlights = list(local["highlights"])
        risks = list(local["risks"])
        source = "local_engine"
        provider = "local-engine"
        model = "local-hardware-generator"
        latency_ms = 0
        tokens: int | None = None
        error_text: str | None = None

        live_result: dict[str, Any] | None = None
        configured = agent_ai.is_configured()
        if configured:
            provider = agent_ai.get_provider()
            model = agent_ai.get_model()
            context = build_ai_context(
                scenario,
                index,
                user_message,
                files,
                [turn.model_dump() for turn in record.agent.history],
                artifacts,
                {"engine": engine_name},
            )
            try:
                live_result = await agent_ai.request_ai_turn(context)
            except agent_ai.AgentAPIError as exc:
                error_text = str(exc)[:320]
                live_result = None
            except Exception as exc:  # defensive: never lose the step to an API bug
                error_text = f"{exc.__class__.__name__}: {exc}"[:320]
                live_result = None

        if live_result is not None:
            source = "live_ai"
            model = str(live_result.get("model") or model)
            reply = str(live_result.get("reply") or reply)
            summary = str(live_result.get("summary") or summary)
            live_highlights = list(live_result.get("highlights") or [])
            if live_highlights:
                highlights = live_highlights[:4]
            live_risks = list(live_result.get("risks") or [])
            merged_risks = list(live_risks)
            for risk in local["risks"]:
                if risk not in merged_risks:
                    merged_risks.append(risk)
            if not merged_risks:
                # A plain-text model reply carries no structured risk list; never let
                # the step look risk-free just because the parser fell back.
                merged_risks.append(
                    "AI 回复未包含结构化风险字段，本步风险仅按本地安全规则复核，请人工确认后再继续。"
                )
            risks = merged_risks[:4]
            latency_ms = int(live_result.get("latency_ms") or 0)
            tokens = live_result.get("tokens")
        elif configured and error_text:
            risks.append(f"AI Agent API 调用失败，本步已回退本地引擎生成：{error_text[:140]}")
            # keep the local reply truthful without burying the failure
            reply = f"（AI Agent API 调用失败，已回退本地引擎）{reply}"

        local_suggestions = next_step_suggestions(scenario, order) if order < total else []
        live_suggestions = list(live_result.get("suggestions") or []) if live_result else []
        suggestions = local_suggestions or live_suggestions

        revision = record.event.revision + 1
        turn = AgentTurn(
            turn_id=f"turn_{record.run_id}_{revision}",
            reply=reply,
            summary=summary,
            highlights=highlights,
            risks=risks,
            suggestions=live_suggestions or local_suggestions,
            source=source,  # type: ignore[arg-type]
            provider=provider,
            model=model,
            latency_ms=latency_ms,
            step_id=step_id,
            step_order=order,
            step_title=title,
            user_message=user_message[:500],
            tokens=tokens if isinstance(tokens, int) else None,
            error=error_text,
            at=at,
        )
        record.agent.turns += 1
        record.agent.last_turn = turn
        record.agent.history.append(turn)
        record.agent.configured = configured
        record.agent.mode = "live" if configured else "local"
        record.agent.provider = provider
        record.agent.model = model
        record.agent.base_url = agent_ai.get_base_url() if configured else ""

        record.reports.append(
            StageReport(
                step_id=step_id,
                order=order,
                title=title,
                engine=engine_name,
                status="done",
                request=user_message[:500],
                summary=summary,
                reply=reply,
                highlights=highlights,
                risks=risks,
                source=source,  # type: ignore[arg-type]
                at=at,
            )
        )
        record.completed = order
        record.files.extend(files)

        if order < total:
            updated = record._build_awaiting_event(revision=revision, artifacts=artifacts)
        else:
            updated = record._build_gate_event(revision=revision, artifacts=artifacts)
        record.event = updated
        self._broadcast(record, updated)
        return updated.model_copy(deep=True)

    async def resume(self, request: ResumeRequest) -> RunEvent:
        record = self.get(request.run_id)
        async with record.lock:
            current = record.event
            decision = request.decision
            total = len(SCENARIO_STEPS[record.scenario])
            full_progress = RunProgress(completed=total, total=total, step_title=None, awaiting_step=None)

            if decision == "takeover":
                if current.status != "blocked":
                    raise InvalidTransitionError(
                        "人工接管只能在 blocked 状态发起；当前状态为 " + current.status
                    )
                if current.gate is None or request.gate_id != current.gate.id:
                    raise InvalidTransitionError("gate_id 与当前阻塞门不匹配")
                updated = current.model_copy(deep=True)
                updated.revision += 1
                updated.status = "handoff"
                updated.stage = "approval_gate"
                updated.stage_label = GATE_FEE.title
                updated.gate = GATE_FEE.model_copy(deep=True)
                updated.blocker = None
                updated.progress = full_progress
                updated.next_action = NextAction(
                    type="approval",
                    label="审阅费用确认审批门",
                    description="人工接管已生效；工作流回到费用确认审批门，等待确认。",
                    gate_id=GATE_FEE.id,
                )
                updated.active_atomic = active_atomic(record.scenario, "handoff")
                updated.suggestions = []
                updated.stage_reports = _pending_reports(record.scenario, record.reports)
            else:
                if current.status != "handoff" or current.gate is None:
                    raise InvalidTransitionError(
                        "审批决定只能在 handoff 审批门状态发起；当前状态为 " + current.status
                    )
                if request.gate_id != current.gate.id:
                    raise InvalidTransitionError("gate_id 与当前审批门不匹配")
                updated = current.model_copy(deep=True)
                updated.revision += 1
                updated.progress = full_progress
                updated.suggestions = []

                if decision == "approve":
                    updated.status = "done"
                    updated.stage = "fee_confirmation"
                    updated.stage_label = "费用确认页 · 已解锁人工提交"
                    updated.gate = None
                    updated.blocker = None
                    updated.next_action = NextAction(
                        type="external_handoff",
                        label="打开嘉立创页面人工确认",
                        description="费用确认页已解锁；最终核对与提交必须在嘉立创页面由人工完成。",
                        url=updated.artifacts.order_snapshot.target_url,
                    )
                    updated.active_atomic = active_atomic(record.scenario, "done")
                elif decision == "abort":
                    updated.status = "blocked"
                    updated.stage = "operator_aborted"
                    updated.stage_label = "操作员选择中止流程"
                    updated.gate = GATE_MANUAL.model_copy(deep=True)
                    updated.blocker = Blocker(
                        code="OPERATOR_ABORTED",
                        title="操作员选择中止流程",
                        reason="你在参数差异处理中选择了中止流程，系统未向嘉立创提交订单。",
                    )
                    updated.next_action = NextAction(
                        type="manual_takeover",
                        label="请求人工接管",
                        description="确认新的参数处理方式后，可请求人工接管并重新进入审批门。",
                        gate_id=GATE_MANUAL.id,
                    )
                    updated.active_atomic = active_atomic(record.scenario, "blocked")
                else:  # reject
                    updated.status = "blocked"
                    updated.stage = "approval_rejected"
                    updated.stage_label = "审批未通过 · 等待人工接管"
                    updated.gate = GATE_MANUAL.model_copy(deep=True)
                    updated.blocker = Blocker(
                        code="APPROVAL_REJECTED",
                        title="审批未通过",
                        reason="人工审批未通过费用快照，需重新核对订单参数后再继续。",
                    )
                    updated.next_action = NextAction(
                        type="manual_takeover",
                        label="请求人工接管",
                        description="完成参数复核后，可请求人工接管并重新进入审批门。",
                        gate_id=GATE_MANUAL.id,
                    )
                    updated.active_atomic = active_atomic(record.scenario, "blocked")
                updated.stage_reports = _pending_reports(record.scenario, record.reports)

            record.event = updated
            self._broadcast(record, updated)
            return updated.model_copy(deep=True)

    def _broadcast(
        self,
        record: RunRecord,
        event: RunEvent,
        exclude: asyncio.Queue[RunEvent] | None = None,
    ) -> None:
        for queue in list(record.subscribers):
            if queue is exclude:
                continue
            queue.put_nowait(event.model_copy(deep=True))

    # -------------------------------------------------------------------- SSE
    async def stream(self, run_id: str, once: bool = False) -> AsyncIterator[str]:
        record = self.get(run_id)
        queue: asyncio.Queue[RunEvent] = asyncio.Queue()
        record.subscribers.append(queue)
        try:
            yield format_sse(record.event.model_copy(deep=True))
            if once:
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=SSE_KEEPALIVE_SECONDS)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield format_sse(event)
        finally:
            if queue in record.subscribers:
                record.subscribers.remove(queue)

    def clear(self) -> None:
        self._runs.clear()


def format_sse(event: RunEvent) -> str:
    payload = event.model_dump_json()
    return f"id: {event.revision}\nevent: {SSE_EVENT_NAME}\ndata: {payload}\n\n"


engine = RunEngine()


def health_payload() -> dict[str, Any]:
    public = agent_ai.get_public_config()
    return {
        "status": "ok",
        "service": "jlc-hardware-agent-console",
        "allowed_run_statuses": ["done", "blocked", "handoff"],
        "vnc_configured": bool(os.getenv("SKYVERN_VNC_URL")),
        "active_runs": len(engine._runs),  # noqa: SLF001 - diagnostic only
        "interaction_model": "user_request_driven_step",
        "ai_agent": {
            "configured": public.configured,
            "mode": public.mode,
            "provider": public.provider,
            "model": public.model,
        },
        "scenarios": list(SCENARIO_STEPS),
    }
