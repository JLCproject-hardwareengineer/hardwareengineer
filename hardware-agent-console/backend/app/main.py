"""FastAPI entrypoint for the JLC Hardware Development Agent Console."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import agent_ai
from .engine import (
    InvalidTransitionError,
    RunNotFoundError,
    engine,
    health_payload,
)
from .models import (
    AgentConfigPublic,
    AgentConfigUpdate,
    MessageRequest,
    ResumeRequest,
    RunEvent,
    RunRequest,
)
from .outputs import read_output

app = FastAPI(
    title="JLC Hardware Agent Console API",
    version="2.0.0",
    description=(
        "Skyvern-backed hardware workflow control plane: user-request-driven AI Agent steps "
        "for PCB generation, SMT assembly generation and 3D print modeling, with human approval gates."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
    "Content-Type": "text/event-stream; charset=utf-8",
}


@app.get("/api/health")
def health() -> dict:
    return health_payload()


# ---------------------------------------------------------------------------
# AI Agent configuration
# ---------------------------------------------------------------------------


@app.get("/api/hardware/agent", response_model=AgentConfigPublic)
def get_agent_config() -> AgentConfigPublic:
    """Public AI Agent configuration (never returns the API key)."""
    return agent_ai.get_public_config()


@app.post("/api/hardware/agent/config", response_model=AgentConfigPublic)
def update_agent_config(update: AgentConfigUpdate) -> AgentConfigPublic:
    """Persist AI Agent API settings in backend/.env and apply immediately."""
    try:
        return agent_ai.save_config(update)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/hardware/agent/test")
async def test_agent_config() -> dict:
    """Send a tiny chat completion to verify the configured endpoint/key/model."""
    return await agent_ai.test_agent_connection()


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


@app.post("/api/hardware/run", response_model=RunEvent)
async def create_run(request: RunRequest) -> RunEvent:
    """Start a hardware workflow run.

    When a prompt is supplied, exactly one step (the first) is executed by the
    AI Agent; without a prompt the run waits for the user's first request. The
    engine never advances on its own.
    """
    return await engine.create_run(request)


@app.post("/api/hardware/message", response_model=RunEvent)
async def send_message(request: MessageRequest) -> RunEvent:
    """Advance the workflow by exactly one step on behalf of a user request."""
    try:
        return await engine.send_message(request)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/hardware/resume", response_model=RunEvent)
async def resume_run(request: ResumeRequest) -> RunEvent:
    """Apply a human decision at a gate. Invalid transitions are rejected."""
    try:
        return await engine.resume(request)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/hardware/events")
async def hardware_events(
    run_id: str = Query(..., min_length=4),
    once: bool = Query(False, description="Test helper: close after the current snapshot."),
) -> StreamingResponse:
    """SSE stream of the golden-source run snapshot ({stage,status,artifacts,next_action})."""
    try:
        engine.get(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc

    return StreamingResponse(
        engine.stream(run_id, once=once),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


# ---------------------------------------------------------------------------
# Generated engineering files
# ---------------------------------------------------------------------------


@app.get("/api/hardware/runs/{run_id}/outputs/{file_name}")
def download_output(run_id: str, file_name: str) -> Response:
    """Download or preview a generated file unlocked by completed user-driven steps."""
    try:
        record = engine.get(run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc
    spec = read_output(record.scenario, record.completed, file_name)
    if spec is None:
        raise HTTPException(status_code=404, detail="生成文件不存在，或对应步骤尚未完成")
    return Response(
        content=spec["content"],
        media_type=spec["media_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "no-store",
        },
    )


# Serve the built SPA when frontend/dist exists (production / local preview).
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="console")
