"""Backend tests: request-driven engine, AI Agent API integration, generation files."""

from __future__ import annotations

import asyncio
import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import agent_ai
from app.engine import engine
from app.main import app
from app.models import MessageRequest, RunEvent
from app.outputs import build_enclosure_stl
from app.samples import (
    GATE_FEE,
    SCENARIO_META,
    SCENARIO_STEPS,
    STEP_ENGINES,
    build_artifacts,
)

ALLOWED_STATUSES = {"done", "blocked", "handoff"}
ENV_KEYS = (
    "AI_AGENT_API_KEY",
    "OPENAI_API_KEY",
    "AI_AGENT_BASE_URL",
    "AI_AGENT_MODEL",
    "AI_AGENT_PROVIDER",
    "AI_AGENT_JSON_MODE",
    "AI_AGENT_ENV_FILE",
    "AI_AGENT_TIMEOUT",
    "AI_AGENT_MAX_TOKENS",
    "SKYVERN_VNC_URL",
)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = PROJECT_ROOT / "frontend" / "public" / "workflows"
PRESET_FILES = {
    "pcb_prototype": "pcb-prototype.json",
    "smt_assembly": "smt-assembly.json",
    "bom_sourcing": "bom-sourcing.json",
    "fa_market": "fa-market.json",
    "part_search": "part-search.json",
    "print_modeling": "print-modeling.json",
}
client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_AGENT_ENV_FILE", str(Path(__file__).parent / ".env.test-none"))
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    engine.clear()
    yield
    engine.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _run(scenario: str = "smt_assembly", prompt: str | None = "开始") -> dict[str, Any]:
    payload: dict[str, Any] = {"scenario": scenario, "files": []}
    if prompt is not None:
        payload["prompt"] = prompt
    response = client.post("/api/hardware/run", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _message(run_id: str, text: str = "继续下一步"):
    return client.post("/api/hardware/message", json={"run_id": run_id, "message": text})


def _to_gate(scenario: str, prompt: str = "开始") -> dict[str, Any]:
    event = _run(scenario, prompt)
    total = len(SCENARIO_STEPS[scenario])
    while event["progress"]["completed"] < total:
        response = _message(event["run_id"], f"继续第 {event['progress']['completed'] + 1} 步")
        assert response.status_code == 200, response.text
        event = response.json()
        assert event["status"] in ALLOWED_STATUSES
    return event


def _resume(run_id: str, gate_id: str, decision: str):
    return client.post(
        "/api/hardware/resume",
        json={"run_id": run_id, "gate_id": gate_id, "decision": decision},
    )


def _stl_edges(content: str) -> Counter[tuple[tuple[str, str, str], tuple[str, str, str]]]:
    vertices: list[tuple[str, str, str]] = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("vertex "):
            parts = stripped.split()
            vertices.append((parts[1], parts[2], parts[3]))
    assert len(vertices) % 3 == 0
    edges: Counter[tuple[tuple[str, str, str], tuple[str, str, str]]] = Counter()
    for index in range(0, len(vertices), 3):
        tri = vertices[index : index + 3]
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edges[tuple(sorted((a, b)))] += 1
    return edges


# ---------------------------------------------------------------------------
# Contract + presets
# ---------------------------------------------------------------------------


def test_health_reports_contract_and_ai_mode():
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["allowed_run_statuses"] == ["done", "blocked", "handoff"]
    assert body["interaction_model"] == "user_request_driven_step"
    assert body["ai_agent"] == {
        "configured": False,
        "mode": "local",
        "provider": "local-engine",
        "model": "local-hardware-generator",
    }
    assert set(body["scenarios"]) == set(SCENARIO_STEPS)


def test_run_event_rejects_unknown_status():
    with pytest.raises(Exception):
        RunEvent.model_validate(
            {
                "run_id": "run_x",
                "scenario": "smt_assembly",
                "workflow_id": "wf",
                "workflow_name": "SMT",
                "stage": "s",
                "status": "auto_running",
                "artifacts": build_artifacts("smt_assembly", 0).model_dump(),
                "next_action": {"type": "await_user_request", "label": "x"},
                "active_atomic": {"label": "x", "fields": []},
                "created_at": "2026-12-17T00:00:00Z",
            }
        )


def test_all_six_presets_align_with_backend_steps_and_engines():
    for scenario, steps in SCENARIO_STEPS.items():
        preset = json.loads((WORKFLOWS_DIR / PRESET_FILES[scenario]).read_text("utf-8"))
        nodes = preset["nodes"]
        gate_index = next(i for i, node in enumerate(nodes) if node["type"] == "approval_gate")
        assert gate_index == len(steps), f"{scenario}: gate must follow all pre-gate steps"
        assert len(nodes) == len(steps) + 2
        assert [node["data"]["title"] for node in nodes[:gate_index]] == [title for _, title in steps]
        assert [node["type"] for node in nodes[:gate_index]] == STEP_ENGINES[scenario]
        assert nodes[gate_index + 1]["type"] == "skyvern_block"
        assert [node["data"]["order"] for node in nodes] == list(range(1, len(nodes) + 1))
        assert preset["edges"] and len(preset["edges"]) == len(nodes) - 1
        for index, edge in enumerate(preset["edges"]):
            assert edge["source"] == nodes[index]["id"]
            assert edge["target"] == nodes[index + 1]["id"]
        # nodes are laid out top-to-bottom without overlap
        for index in range(1, len(nodes)):
            assert nodes[index]["position"]["y"] > nodes[index - 1]["position"]["y"]
        assert SCENARIO_META[scenario]["workflow_id"] == preset["id"]


# ---------------------------------------------------------------------------
# Request-driven progression
# ---------------------------------------------------------------------------


def test_run_without_prompt_waits_and_never_auto_advances():
    event = _run("pcb_prototype", None)
    assert event["status"] == "handoff"
    assert event["gate"] is None
    assert event["next_action"]["type"] == "await_user_request"
    assert event["progress"] == {
        "completed": 0,
        "total": 9,
        "step_title": None,
        "awaiting_step": "解析 PCB 需求",
    }
    assert event["agent"]["turns"] == 0
    assert event["artifacts"]["gerber_check"]["fields"] == []
    assert event["artifacts"]["bom_matches"] == []
    assert event["artifacts"]["order_snapshot"]["order_no"] == "待生成"
    assert event["artifacts"]["generation"]["sections"] == []
    assert event["artifacts"]["outputs"] == []
    assert [r["status"] for r in event["stage_reports"]] == ["pending"] * 9
    assert event["suggestions"][0] == "开始第 1 步：解析 PCB 需求"

    # Nothing moves until the user sends a request; SSE once only echoes snapshot.
    sse = client.get("/api/hardware/events", params={"run_id": event["run_id"], "once": "true"})
    assert sse.status_code == 200
    assert sse.headers["content-type"].startswith("text/event-stream")
    assert sse.text.startswith("id: 1\nevent: stage\ndata: ")
    first_payload = json.loads(sse.text.split("data: ", 1)[1].splitlines()[0])
    assert first_payload["progress"]["completed"] == 0

    # One user message executes exactly one step.
    step1 = _message(event["run_id"], "我要做 4 层 STM32 开发板").json()
    assert step1["revision"] == 2
    assert step1["progress"]["completed"] == 1
    assert step1["status"] == "handoff" and step1["gate"] is None
    assert step1["next_action"]["type"] == "await_user_request"
    assert step1["agent"]["turns"] == 1
    turn = step1["agent"]["last_turn"]
    assert turn["step_order"] == 1 and turn["step_title"] == "解析 PCB 需求"
    assert turn["source"] == "local_engine"
    assert "我要做 4 层 STM32 开发板" in turn["reply"]
    assert "不会自动推进" in turn["reply"]
    assert step1["suggestions"][0] == "继续第 2 步：生成原理图与网表"
    assert [r["status"] for r in step1["stage_reports"]][:2] == ["done", "pending"]
    assert step1["active_atomic"]["label"].startswith("等待你的请求")

    # Another single message only reaches step 2.
    step2 = _message(event["run_id"]).json()
    assert step2["progress"]["completed"] == 2
    assert step2["stage"] == "generate_schematic"


def test_run_with_prompt_executes_only_the_first_step():
    event = _run("smt_assembly", "按 5 片 PCBA 做 SMT 贴片")
    assert event["revision"] == 2
    assert event["progress"]["completed"] == 1
    assert len(event["stage_reports"]) == 8
    assert [r["status"] for r in event["stage_reports"]].count("done") == 1
    assert event["agent"]["history"][0]["user_message"] == "按 5 片 PCBA 做 SMT 贴片"
    assert event["artifacts"]["generation"]["kind"] == "smt"
    assert len(event["artifacts"]["generation"]["sections"]) == 1
    assert event["artifacts"]["outputs"] == []


def test_sse_broadcasts_user_driven_steps_to_subscribers():
    created = _run("pcb_prototype", None)

    async def scenario() -> tuple[str, str]:
        gen = engine.stream(created["run_id"])
        first = await gen.__anext__()
        task = asyncio.create_task(
            engine.send_message(MessageRequest(run_id=created["run_id"], message="开始生成"))
        )
        second = await asyncio.wait_for(gen.__anext__(), timeout=3)
        await task
        await gen.aclose()
        return first, second

    first, second = asyncio.run(scenario())
    assert "id: 1\n" in first
    assert "id: 2\n" in second
    payload = json.loads(second.split("data: ", 1)[1].splitlines()[0])
    assert payload["progress"]["completed"] == 1
    assert payload["agent"]["last_turn"]["user_message"] == "开始生成"


# ---------------------------------------------------------------------------
# PCB generation flow
# ---------------------------------------------------------------------------


def test_pcb_generation_flow_progressive_artifacts_and_outputs():
    event = _run("pcb_prototype", "设计一块 4 层 STM32 开发板")
    run_id = event["run_id"]
    assert event["artifacts"]["generation"]["kind"] == "pcb"
    assert [o["name"] for o in event["artifacts"]["outputs"]] == ["pcb_requirements.json"]

    # step 2: netlist
    event = _message(run_id, "继续：生成原理图与网表").json()
    assert event["artifacts"]["gerber_check"]["fields"] == []
    assert event["artifacts"]["bom_matches"] == []
    assert {o["name"] for o in event["artifacts"]["outputs"]} == {"pcb_requirements.json", "netlist.net"}

    # step 3: footprints + BOM (5 rows, 2 need manual confirmation)
    event = _message(run_id, "继续：生成封装与 BOM").json()
    rows = event["artifacts"]["bom_matches"]
    assert [r["row_index"] for r in rows] == [1, 2, 3, 4, 5]
    assert [r["match_status"] for r in rows] == ["exact", "exact", "partial", "none", "exact"]
    assert "bom.csv" in {o["name"] for o in event["artifacts"]["outputs"]}
    assert event["artifacts"]["order_snapshot"]["order_no"] == "待生成"

    # steps 4-7: layout, routing, DRC, Gerber export
    for _ in range(4):
        event = _message(run_id, "继续").json()
    assert event["progress"]["completed"] == 7
    names = {o["name"] for o in event["artifacts"]["outputs"]}
    assert {"placement.csv", "routing_report.txt", "drc_report.txt", "gerber_manifest.json"} <= names
    assert event["artifacts"]["gerber_check"]["fields"] == []

    # step 8: parse Gerber -> 2 mismatches (layers, copper), submit stays guarded
    event = _message(run_id, "继续：解析 Gerber 参数").json()
    fields = event["artifacts"]["gerber_check"]["fields"]
    assert [f["label"] for f in fields] == ["层数", "尺寸", "板厚", "铜厚", "阻焊颜色", "数量"]
    assert {f["key"] for f in fields if f["mismatch"]} == {"layers", "copper"}
    assert event["artifacts"]["order_snapshot"]["order_no"] == "待生成"
    assert any("2 项差异" in risk for risk in event["agent"]["last_turn"]["risks"])

    # step 9: process + quote -> approval gate (final step, no auto-approval)
    event = _message(run_id, "继续：选择打样工艺").json()
    assert event["status"] == "handoff"
    assert event["stage"] == "approval_gate"
    assert event["gate"] == {
        "id": "gate_fee_confirm",
        "title": "费用确认审批门",
        "description": GATE_FEE.description,
    }
    assert event["next_action"]["type"] == "approval"
    assert event["next_action"]["gate_id"] == "gate_fee_confirm"
    assert event["progress"] == {"completed": 9, "total": 9, "step_title": None, "awaiting_step": None}
    assert event["suggestions"] == []
    assert all(report["status"] == "done" for report in event["stage_reports"])
    order = event["artifacts"]["order_snapshot"]
    assert order["order_no"] == "PCB-20261217-0417"
    assert order["total"] == pytest.approx(180.0)
    assert order["read_only"] is True and len(order["cart"]) == 4
    generation = event["artifacts"]["generation"]
    assert generation["completed_steps"] == 9 and generation["total_steps"] == 9
    assert [s["key"] for s in generation["sections"]][-3:] == [
        "pcb_gerber",
        "pcb_parse_check",
        "pcb_process_quote",
    ]
    output_names = {o["name"] for o in event["artifacts"]["outputs"]}
    assert {
        "pcb_requirements.json",
        "netlist.net",
        "bom.csv",
        "placement.csv",
        "routing_report.txt",
        "drc_report.txt",
        "gerber_manifest.json",
    } == output_names
    assert all(o["size_bytes"] > 0 for o in event["artifacts"]["outputs"])

    # Message cannot bypass the approval gate.
    blocked_message = _message(run_id, "继续下一步")
    assert blocked_message.status_code == 409
    assert "审批门" in blocked_message.json()["detail"]

    # Approve unlocks done + external handoff only.
    approved = _resume(run_id, "gate_fee_confirm", "approve").json()
    assert approved["status"] == "done"
    assert approved["gate"] is None
    assert approved["next_action"]["type"] == "external_handoff"
    assert approved["next_action"]["url"] == "https://www.jlc.com/"
    assert approved["stage"] == "fee_confirmation"
    assert _message(run_id, "还有吗？").status_code == 409
    assert _resume(run_id, "gate_fee_confirm", "approve").status_code == 409


def test_output_download_endpoint_returns_generated_files():
    event = _run("pcb_prototype", "生成 PCB")
    run_id = event["run_id"]
    req = client.get(f"/api/hardware/runs/{run_id}/outputs/pcb_requirements.json")
    assert req.status_code == 200
    assert req.headers["content-disposition"].startswith("attachment;")
    body = req.json()
    assert body["layers"] == 4 and body["board_mm"] == {"width": 80.0, "height": 50.0}

    # Not yet generated files and unknown runs are 404.
    assert client.get(f"/api/hardware/runs/{run_id}/outputs/enclosure.stl").status_code == 404
    assert client.get("/api/hardware/runs/run_missing/outputs/a.txt").status_code == 404

    for _ in range(8):
        _message(run_id, "继续")
    placement = client.get(f"/api/hardware/runs/{run_id}/outputs/placement.csv")
    assert placement.status_code == 200
    assert len(placement.text.strip().splitlines()) == 29
    netlist = client.get(f"/api/hardware/runs/{run_id}/outputs/netlist.net").text
    assert "(export (version D)" in netlist and "(nets 15)" in netlist
    drc = client.get(f"/api/hardware/runs/{run_id}/outputs/drc_report.txt").text
    assert "DRC errors          : 0" in drc


# ---------------------------------------------------------------------------
# Abort / reject / takeover + invalid transitions
# ---------------------------------------------------------------------------


def test_abort_and_takeover_round_trip():
    event = _to_gate("pcb_prototype")
    run_id = event["run_id"]
    assert _resume(run_id, "gate_wrong", "approve").status_code == 409
    assert _resume(run_id, "gate_fee_confirm", "takeover").status_code == 409

    aborted = _resume(run_id, "gate_fee_confirm", "abort").json()
    assert aborted["status"] == "blocked"
    assert aborted["gate"]["id"] == "gate_manual_takeover"
    assert aborted["blocker"]["code"] == "OPERATOR_ABORTED"
    assert aborted["next_action"]["type"] == "manual_takeover"
    assert _message(run_id, "再来").status_code == 409
    assert _resume(run_id, "gate_fee_confirm", "approve").status_code == 409

    # takeover only at the manual gate
    assert _resume(run_id, "gate_fee_confirm", "takeover").status_code == 409
    taken = _resume(run_id, "gate_manual_takeover", "takeover").json()
    assert taken["status"] == "handoff"
    assert taken["gate"]["id"] == "gate_fee_confirm"
    assert taken["blocker"] is None
    assert taken["next_action"]["type"] == "approval"
    assert taken["progress"]["completed"] == 9

    # reject -> blocked again, takeover -> handoff, approve -> done
    rejected = _resume(run_id, "gate_fee_confirm", "reject").json()
    assert rejected["status"] == "blocked"
    assert rejected["blocker"]["code"] == "APPROVAL_REJECTED"
    assert _resume(run_id, "gate_manual_takeover", "takeover").json()["status"] == "handoff"
    final = _resume(run_id, "gate_fee_confirm", "approve").json()
    assert final["status"] == "done"
    assert final["artifacts"]["order_snapshot"]["order_no"] == "PCB-20261217-0417"


def test_unknown_run_ids_are_404():
    assert _message("run_missing", "x").status_code == 404
    assert _resume("run_missing", "gate_fee_confirm", "approve").status_code == 404
    assert client.get("/api/hardware/events", params={"run_id": "run_missing", "once": "true"}).status_code == 404


# ---------------------------------------------------------------------------
# SMT assembly generation flow
# ---------------------------------------------------------------------------


def test_smt_assembly_generation_flow():
    event = _run("smt_assembly", "按 5 片 PCBA 打样生成 SMT 贴片方案")
    run_id = event["run_id"]
    assert event["artifacts"]["generation"]["kind"] == "smt"
    assert [s["key"] for s in event["artifacts"]["generation"]["sections"]] == ["smt_requirements"]

    # step 2 parse files
    event = _message(run_id, "上传并解析 Gerber/BOM/坐标").json()
    assert "file_parse_report.json" in {o["name"] for o in event["artifacts"]["outputs"]}
    assert event["artifacts"]["gerber_check"]["fields"] == []

    # step 3 check params -> 2 mismatches
    event = _message(run_id, "核对 PCB 与工艺参数").json()
    fields = event["artifacts"]["gerber_check"]["fields"]
    assert {f["key"] for f in fields if f["mismatch"]} == {"layers", "quantity"}
    assert event["artifacts"]["bom_matches"] == []

    # step 4 browser_use atomic match table
    event = _message(run_id, "提取 BOM 匹配表").json()
    rows = event["artifacts"]["bom_matches"]
    assert [r["match_status"] for r in rows] == ["exact", "exact", "partial", "none"]
    assert rows[2]["matched_mpn"] == "ESP32-S3-WROOM-1-N8R2"
    assert rows[3]["matched_mpn"] is None
    assert event["active_atomic"]["label"] == "提取完成：mpn, package, unit_price"
    assert "bom_match_table.csv" in {o["name"] for o in event["artifacts"]["outputs"]}
    assert any("2 行需人工" in risk for risk in event["agent"]["last_turn"]["risks"])

    # steps 5-7
    for _ in range(3):
        event = _message(run_id, "继续").json()
        assert event["status"] == "handoff" and event["gate"] is None
    # step 8 -> approval gate
    event = _message(run_id, "生成回流曲线与费用").json()
    assert event["gate"]["id"] == "gate_fee_confirm"
    assert event["artifacts"]["order_snapshot"]["order_no"] == "SMT-20261217-0842"
    assert event["artifacts"]["order_snapshot"]["total"] == pytest.approx(295.20)
    sections = event["artifacts"]["generation"]["sections"]
    assert [s["key"] for s in sections] == [
        "smt_requirements",
        "smt_files",
        "smt_param_check",
        "smt_bom_match",
        "smt_centroid",
        "smt_program",
        "smt_stencil",
        "smt_reflow_quote",
    ]
    outputs = {o["name"] for o in event["artifacts"]["outputs"]}
    assert {
        "file_parse_report.json",
        "bom_match_table.csv",
        "placement_centroid.csv",
        "feeder_setup.csv",
        "smt_program.json",
        "stencil_spec.json",
        "reflow_profile.csv",
    } <= outputs
    program = client.get(f"/api/hardware/runs/{run_id}/outputs/smt_program.json").json()
    assert program["placement_points"] == 28 and program["feeder_count"] == 12
    centroid = client.get(f"/api/hardware/runs/{run_id}/outputs/placement_centroid.csv").text
    centroid_lines = centroid.strip().splitlines()
    assert len(centroid_lines) == 29
    assert "polarized" in centroid_lines[0]
    reflow = client.get(f"/api/hardware/runs/{run_id}/outputs/reflow_profile.csv").text.strip().splitlines()
    assert len(reflow) == 9


# ---------------------------------------------------------------------------
# 3D print modeling generation flow
# ---------------------------------------------------------------------------


def test_3d_modeling_generation_flow_and_real_stl():
    event = _run("print_modeling", "生成 PETG 外壳 3D 模型")
    run_id = event["run_id"]
    assert event["artifacts"]["generation"]["kind"] == "model3d"

    event = _message(run_id, "提取板框与限高").json()
    assert event["artifacts"]["generation"]["sections"][-1]["key"] == "print_constraints"
    assert "board_constraints.json" in {o["name"] for o in event["artifacts"]["outputs"]}

    event = _message(run_id, "生成外壳结构").json()
    assert "enclosure_features.json" in {o["name"] for o in event["artifacts"]["outputs"]}

    event = _message(run_id, "生成 3D 模型 STL").json()
    outputs = {o["name"]: o for o in event["artifacts"]["outputs"]}
    assert "enclosure.stl" in outputs and outputs["enclosure.stl"]["size_bytes"] > 3000
    stl_resp = client.get(f"/api/hardware/runs/{run_id}/outputs/enclosure.stl")
    assert stl_resp.status_code == 200
    assert stl_resp.headers["content-type"].startswith("model/stl")
    stl = stl_resp.text
    solid_name = stl.splitlines()[0].split(" ", 1)[1]
    assert stl.startswith("solid jlc_enclosure") and stl.strip().endswith(f"endsolid {solid_name}")
    assert stl.count("facet normal") == 28
    assert stl.count("outer loop") == 28
    edges = _stl_edges(stl)
    assert len(edges) == 42  # closed manifold: 28 triangles * 3 / 2
    assert set(edges.values()) == {2}, "STL must be watertight (every edge shared by 2 triangles)"
    assert event["artifacts"]["gerber_check"]["fields"] == []

    # step 5: model params -> 2 mismatches (wall_thickness, infill) + print BOM
    event = _message(run_id, "提取模型打印参数").json()
    fields = event["artifacts"]["gerber_check"]["fields"]
    assert [f["label"] for f in fields] == ["外形尺寸", "壁厚", "层高", "材料", "填充率", "装配公差"]
    assert {f["key"] for f in fields if f["mismatch"]} == {"wall_thickness", "infill"}
    rows = event["artifacts"]["bom_matches"]
    assert [r["match_status"] for r in rows] == ["exact", "exact", "partial", "none"]
    assert "model_params.json" in {o["name"] for o in event["artifacts"]["outputs"]}
    assert any("壁厚 1.8 mm" in risk for risk in event["agent"]["last_turn"]["risks"])
    assert event["artifacts"]["order_snapshot"]["order_no"] == "待生成"

    for _ in range(2):
        event = _message(run_id, "继续").json()
    assert event["gate"] is None and event["progress"]["completed"] == 7
    assert "slice_estimate.json" in {o["name"] for o in event["artifacts"]["outputs"]}

    event = _message(run_id, "选择打印工艺与后处理").json()
    assert event["gate"]["id"] == "gate_fee_confirm"
    assert event["artifacts"]["order_snapshot"]["order_no"] == "3DP-20261217-0625"
    assert event["artifacts"]["order_snapshot"]["total"] == pytest.approx(200.50)
    assert event["artifacts"]["order_snapshot"]["params"]["材料"] == "PETG"
    assert [s["key"] for s in event["artifacts"]["generation"]["sections"]][-3:] == [
        "print_check",
        "print_slice",
        "print_quote",
    ]


def test_stl_builder_rejects_impossible_wall():
    with pytest.raises(ValueError):
        build_enclosure_stl(wall=30.0)
    assert build_enclosure_stl().count("facet normal") == 28


# ---------------------------------------------------------------------------
# Other scenarios still work request-driven
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scenario", ["bom_sourcing", "fa_market", "part_search"])
def test_other_scenarios_progress_step_by_step_to_gate(scenario: str):
    event = _run(scenario, "开始处理")
    total = len(SCENARIO_STEPS[scenario])
    assert event["progress"]["completed"] == 1
    while event["progress"]["completed"] < total:
        response = _message(event["run_id"], "继续")
        assert response.status_code == 200
        event = response.json()
    assert event["status"] == "handoff" and event["gate"]["id"] == "gate_fee_confirm"
    assert event["artifacts"]["order_snapshot"]["cart"]
    assert len(event["artifacts"]["generation"]["sections"]) == total
    assert len(event["artifacts"]["outputs"]) == 1
    assert event["artifacts"]["bom_matches"]
    assert event["artifacts"]["gerber_check"]["fields"]


# ---------------------------------------------------------------------------
# AI Agent API integration
# ---------------------------------------------------------------------------


class _MockAIHandler(BaseHTTPRequestHandler):
    requests: list[dict[str, Any]] = []
    reply_payload: dict[str, Any] = {}
    status_code: int = 200

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = {}
        type(self).requests.append(
            {"path": self.path, "auth": self.headers.get("Authorization", ""), "body": body}
        )
        if type(self).status_code != 200:
            payload = {"error": {"message": "mock upstream failure"}}
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(type(self).status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
            return
        content = type(self).reply_payload.get("content", "{}")
        payload = {
            "id": "chatcmpl-mock",
            "model": type(self).reply_payload.get("model", "mock-hw-agent"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 23, "total_tokens": 123},
        }
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


@pytest.fixture
def mock_ai():
    _MockAIHandler.requests = []
    _MockAIHandler.status_code = 200
    _MockAIHandler.reply_payload = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockAIHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    yield f"http://127.0.0.1:{port}/v1"
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def _configure_live(monkeypatch: pytest.MonkeyPatch, base_url: str, model: str = "mock-hw-agent") -> None:
    monkeypatch.setenv("AI_AGENT_API_KEY", "test-key-123456")
    monkeypatch.setenv("AI_AGENT_BASE_URL", base_url)
    monkeypatch.setenv("AI_AGENT_MODEL", model)
    monkeypatch.setenv("AI_AGENT_TIMEOUT", "4")


def test_live_ai_agent_api_is_called_and_reply_is_used(monkeypatch: pytest.MonkeyPatch, mock_ai: str):
    context_reply = {
        "reply": "AI 已审阅本步输出：层数/尺寸/工艺参数与期望一致，下一请求可继续。",
        "summary": "AI 审阅摘要",
        "highlights": ["AI 高亮：4 层 FR-4 TG150", "AI 高亮：沉金 2U"],
        "risks": ["AI 风险：请人工复核阻抗"],
        "suggestions": ["AI 建议：继续生成网表"],
    }
    _MockAIHandler.reply_payload = {"content": json.dumps(context_reply, ensure_ascii=False), "model": "mock-hw-agent"}
    _configure_live(monkeypatch, mock_ai)

    event = _run("pcb_prototype", "设计一块 4 层 STM32 开发板")
    assert event["status"] == "handoff"
    assert event["agent"]["mode"] == "live"
    assert event["agent"]["configured"] is True
    assert event["agent"]["provider"] == "openai-compatible"
    assert event["agent"]["model"] == "mock-hw-agent"
    turn = event["agent"]["last_turn"]
    assert turn["source"] == "live_ai"
    assert turn["reply"] == context_reply["reply"]
    assert turn["summary"] == "AI 审阅摘要"
    assert turn["highlights"] == context_reply["highlights"]
    assert turn["risks"][0] == "AI 风险：请人工复核阻抗"
    assert turn["tokens"] == 123
    assert turn["model"] == "mock-hw-agent"
    assert turn["error"] is None
    assert event["next_action"]["type"] == "await_user_request"
    assert event["progress"]["completed"] == 1

    assert len(_MockAIHandler.requests) == 1
    request = _MockAIHandler.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["auth"] == "Bearer test-key-123456"
    body = request["body"]
    assert body["model"] == "mock-hw-agent"
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["role"] == "system"
    assert "嘉立创硬件开发 Agent Console" in body["messages"][0]["content"]
    sent_context = json.loads(body["messages"][1]["content"])
    assert sent_context["step"]["title"] == "解析 PCB 需求"
    assert sent_context["user_request"] == "设计一块 4 层 STM32 开发板"
    assert sent_context["step_output"]["key"] == "pcb_requirements"
    assert any("never auto-submit" in rule for rule in sent_context["safety_rules"])

    second = _message(event["run_id"], "继续：生成原理图与网表").json()
    assert second["progress"]["completed"] == 2
    assert len(_MockAIHandler.requests) == 2
    sent_context = json.loads(_MockAIHandler.requests[1]["body"]["messages"][1]["content"])
    assert sent_context["step"]["title"] == "生成原理图与网表"
    assert sent_context["previous_turns"][0]["title"] == "解析 PCB 需求"


def test_live_ai_non_json_content_falls_back_to_plain_reply(monkeypatch: pytest.MonkeyPatch, mock_ai: str):
    _MockAIHandler.reply_payload = {"content": "这是纯文本模型回复，不是 JSON。", "model": "mock-text"}
    _configure_live(monkeypatch, mock_ai)
    event = _run("smt_assembly", "开始")
    turn = event["agent"]["last_turn"]
    assert turn["source"] == "live_ai"
    assert turn["reply"] == "这是纯文本模型回复，不是 JSON。"
    assert turn["risks"]


def test_live_ai_retries_without_response_format_when_provider_rejects_it(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict[str, Any]] = []

    class RejectJsonMode(_MockAIHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            calls.append(body)
            if "response_format" in body:
                payload = {"error": {"message": "response_format is not supported"}}
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)
                return
            content = json.dumps(
                {"reply": "重试成功", "summary": "ok", "highlights": [], "risks": [], "suggestions": []},
                ensure_ascii=False,
            )
            payload = {"model": "retry-model", "choices": [{"message": {"content": content}}], "usage": {"total_tokens": 9}}
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), RejectJsonMode)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        _configure_live(monkeypatch, f"http://127.0.0.1:{server.server_address[1]}/v1")
        event = _run("smt_assembly", "开始")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert event["agent"]["last_turn"]["source"] == "live_ai"
    assert event["agent"]["last_turn"]["reply"] == "重试成功"
    assert "response_format" in calls[0] and "response_format" not in calls[1]


def test_live_ai_failure_falls_back_to_local_engine_truthfully(monkeypatch: pytest.MonkeyPatch):
    _configure_live(monkeypatch, "http://127.0.0.1:9/v1")
    monkeypatch.setenv("AI_AGENT_TIMEOUT", "1.5")
    event = _run("print_modeling", "生成外壳")
    turn = event["agent"]["last_turn"]
    assert event["progress"]["completed"] == 1
    assert event["agent"]["mode"] == "live" and event["agent"]["configured"] is True
    assert turn["source"] == "local_engine"
    assert turn["error"]
    assert "回退本地引擎" in turn["reply"]
    assert any("AI Agent API 调用失败" in risk for risk in turn["risks"])
    assert event["artifacts"]["generation"]["sections"][-1]["key"] == "print_requirements"


def test_agent_config_api_masks_key_persists_and_clears(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mock_ai: str
):
    env_file = tmp_path / ".env"
    monkeypatch.setenv("AI_AGENT_ENV_FILE", str(env_file))

    initial = client.get("/api/hardware/agent").json()
    assert initial["configured"] is False and initial["mode"] == "local"
    assert initial["api_key_hint"] == ""
    assert env_file.exists() is False

    bad = client.post("/api/hardware/agent/config", json={"base_url": "ftp://nope"})
    assert bad.status_code == 400

    saved_resp = client.post(
        "/api/hardware/agent/config",
        json={"base_url": mock_ai, "model": "mock-hw-agent", "api_key": "sk-super-secret-9876", "json_mode": False},
    )
    assert saved_resp.status_code == 200, saved_resp.text
    saved = saved_resp.json()
    assert saved["configured"] is True and saved["mode"] == "live"
    assert saved["api_key_hint"] == "••••9876"
    assert "sk-super-secret-9876" not in json.dumps(saved)
    assert saved["model"] == "mock-hw-agent"
    assert saved["json_mode"] is False
    file_text = env_file.read_text("utf-8")
    assert "AI_AGENT_API_KEY=sk-super-secret-9876" in file_text
    assert f"AI_AGENT_BASE_URL={mock_ai}" in file_text

    # Test connection actually calls the endpoint without response_format.
    _MockAIHandler.reply_payload = {"content": '{"ok": true}', "model": "mock-hw-agent"}
    tested = client.post("/api/hardware/agent/test").json()
    assert tested["ok"] is True and tested["mode"] == "live" and tested["model"] == "mock-hw-agent"
    assert _MockAIHandler.requests[-1]["auth"] == "Bearer sk-super-secret-9876"
    assert "response_format" not in _MockAIHandler.requests[-1]["body"]

    # An unrelated .env line survives a save.
    env_file.write_text(env_file.read_text("utf-8") + "OTHER_FLAG=keep\n", encoding="utf-8")
    client.post("/api/hardware/agent/config", json={"model": "mock-hw-agent-v2"})
    assert "OTHER_FLAG=keep" in env_file.read_text("utf-8")
    assert client.get("/api/hardware/agent").json()["model"] == "mock-hw-agent-v2"

    cleared = client.post("/api/hardware/agent/config", json={"clear_key": True}).json()
    assert cleared["configured"] is False and cleared["mode"] == "local"
    assert "AI_AGENT_API_KEY" not in env_file.read_text("utf-8")
    assert client.post("/api/hardware/agent/test").json()["ok"] is False


def test_parse_agent_json_handles_fences_and_plain_text():
    fenced = '```json\n{"reply": "R", "summary": "S", "highlights": ["a", 2], "risks": "r1", "suggestions": ["next"]}\n```'
    parsed = agent_ai.parse_agent_json(fenced)
    assert parsed["reply"] == "R" and parsed["summary"] == "S"
    assert parsed["highlights"] == ["a", "2"]
    assert parsed["risks"] == ["r1"] and parsed["suggestions"] == ["next"]

    plain = agent_ai.parse_agent_json("just text")
    assert plain["reply"] == "just text" and plain["highlights"] == []

    noisy = agent_ai.parse_agent_json('prefix {"reply":"x","highlights":[]} suffix')
    assert noisy["reply"] == "x"
