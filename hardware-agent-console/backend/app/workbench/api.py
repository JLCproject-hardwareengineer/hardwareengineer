"""FastAPI router for the HardwareEngineer Workbench (``/api/wb``)."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import agent, agent_config, catalog, encyclopedia, flow, jlc_live, legacy_cli, providers, reasoning, sim as sim_mod, store, web_search
from . import tools as tools_mod

router = APIRouter(prefix="/api/wb", tags=["workbench"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class CompareBody(BaseModel):
    codes: list[str] = Field(default_factory=list)


class QuoteBody(BaseModel):
    codes: list[str] = Field(default_factory=list)
    quantities: dict[str, int] = Field(default_factory=dict)


class ProviderBody(BaseModel):
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None
    make_default: bool = False


class TestBody(BaseModel):
    model: str | None = None


class ReasonBody(BaseModel):
    query: str
    use_web: bool = True
    use_llm: bool = True
    depth: str = "auto"
    provider: str | None = None
    model: str | None = None


class WebBody(BaseModel):
    query: str
    limit: int = 8


class ToolRunBody(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)


class MessageBody(BaseModel):
    session_id: str | None = None
    text: str
    provider: str | None = None
    model: str | None = None
    use_web: bool = True
    use_llm: bool = True


class SessionBody(BaseModel):
    title: str = "新会话"


class FlowBody(BaseModel):
    prompt: str
    strategy: str = "balanced"
    chamfer: bool = True


class CliBody(BaseModel):
    args: str


class SimBody(BaseModel):
    netlist: str
    analysis: str = "auto"
    options: dict[str, Any] = Field(default_factory=dict)
    timeout_s: float = 30.0


class SimMonteCarloBody(BaseModel):
    netlist: str
    analysis: str = "auto"
    runs: int = 100
    tolerance: float = 0.05
    seed: int = 20261218
    watch: str = ""
    distribution: str = "uniform"
    options: dict[str, Any] = Field(default_factory=dict)


class SimFourierBody(BaseModel):
    netlist: str
    node: str = ""
    harmonics: int = 10
    fundamental_hz: float = 0.0
    options: dict[str, Any] = Field(default_factory=dict)


class SimSvgBody(BaseModel):
    netlist: str
    width: int = 960


def _pub(obj: Any) -> Any:
    return store.public(obj)


def _require_gate() -> dict[str, Any]:
    """Strict API-key gate: every generation/tool/simulation endpoint is refused with 403 without a key."""
    try:
        return agent_config.require_agent_api_key()
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------


@router.get("/health")
def wb_health() -> dict[str, Any]:
    store_ = catalog.get_store()
    st = store_.stats()
    prov = providers.active_status()
    legacy = legacy_cli.status()
    gate = agent_config.global_api_key_status()
    return _pub({
        "ok": True,
        "name": "HardwareEngineer Workbench",
        "version": "2.0.0",
        "catalog": {"total": st["total"], "shards": st["shard_count"], "largest_shard_bytes": st["largest_shard_bytes"]},
        "providers": {"configured": prov["configured"], "total": prov["total"], "default": prov["default"], "has_key": prov["has_key"]},
        "tools": len(tools_mod.TOOLS),
        "legacy_cli": {"available": legacy["available"], "commands": legacy["commands"]},
        "board_creation": {"requires_api_key": True, "api_key_configured": bool(gate.get("configured")),
                           "message": "未配置 API Key 时所有生成 / 工具 / 仿真 / 导出都会被强制拒绝（403 api_key_required）"},
        "api_gate": gate,
    })


@router.get("/overview")
def wb_overview() -> dict[str, Any]:
    # Metadata endpoint stays open: call the handler directly (bypasses the tool-execution gate).
    return _pub(tools_mod.TOOLS["system_overview"]["handler"]({}))


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------


@router.get("/catalog/stats")
def wb_catalog_stats() -> dict[str, Any]:
    return catalog.get_store().stats()


class CatalogDownloadBody(BaseModel):
    mode: str = "core"
    base_url: str = ""
    include_studio: bool = False
    only_missing: bool = True


@router.get("/catalog/download/status")
def wb_catalog_download_status(url: str = Query("")) -> dict[str, Any]:
    from . import catalog_download
    return _pub(catalog_download.local_status(override_url=url))


@router.post("/catalog/download/start")
def wb_catalog_download_start(body: CatalogDownloadBody) -> dict[str, Any]:
    _require_gate()
    from . import catalog_download
    try:
        job = catalog_download.start_download(
            mode=body.mode if body.mode in ("core", "studio", "all") else "core",
            base_url=body.base_url,
            include_studio=body.include_studio,
            only_missing=body.only_missing,
        )
        return _pub({"ok": True, "job": job})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/catalog/download/cancel")
def wb_catalog_download_cancel() -> dict[str, Any]:
    from . import catalog_download
    return _pub({"ok": True, "job": catalog_download.cancel_download()})


@router.get("/catalog/search")
def wb_catalog_search(
    q: str = Query(""),
    category: str = Query(""),
    package: str = Query(""),
    in_stock: bool | None = Query(None),
    official: bool | None = Query(None),
    sort: str = Query("relevance", pattern="^(relevance|stock|price_asc|price_desc|code)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return catalog.get_store().search(q, category=category, package=package, in_stock=in_stock, official=official,
                                      sort=sort, limit=limit, offset=offset)


@router.get("/catalog/part/{code}")
def wb_catalog_part(code: str) -> dict[str, Any]:
    rec = catalog.get_store().get(code)
    if not rec:
        raise HTTPException(status_code=404, detail=f"part not found: {code}")
    return rec


@router.get("/catalog/categories")
def wb_catalog_categories(limit: int = Query(0, ge=0, le=2000)) -> dict[str, Any]:
    return {"categories": catalog.get_store().categories(limit)}


@router.get("/catalog/memory")
def wb_catalog_memory() -> dict[str, Any]:
    return catalog.get_store().memory_report()


@router.post("/catalog/compare")
def wb_catalog_compare(body: CompareBody) -> dict[str, Any]:
    _require_gate()
    return tools_mod.run_tool("catalog_compare", {"codes": body.codes[:8]})["result"]


# ---------------------------------------------------------------------------
# Real JLCPCB live lookup / order snapshot
# ---------------------------------------------------------------------------


@router.get("/jlc/part/{code}")
def wb_jlc_part(code: str) -> dict[str, Any]:
    return jlc_live.live_part(code)


@router.post("/jlc/quote")
def wb_jlc_quote(body: QuoteBody) -> dict[str, Any]:
    _require_gate()
    return jlc_live.live_quote(body.codes, body.quantities)


# ---------------------------------------------------------------------------
# Hardware encyclopedia (硬件百科)
# ---------------------------------------------------------------------------


@router.get("/encyclopedia")
def wb_encyclopedia(
    q: str = Query(""),
    category: str = Query(""),
    limit: int = Query(50, ge=1, le=100),
) -> dict[str, Any]:
    return encyclopedia.search(q, category, limit)


@router.get("/encyclopedia/{entry_id}")
def wb_encyclopedia_entry(entry_id: str) -> dict[str, Any]:
    entry = encyclopedia.get(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"encyclopedia entry not found: {entry_id}")
    return entry


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


@router.get("/providers")
def wb_providers() -> dict[str, Any]:
    return providers.list_providers()


@router.post("/providers/{pid}")
def wb_provider_set(pid: str, body: ProviderBody) -> dict[str, Any]:
    try:
        return providers.set_provider(pid, api_key=body.api_key, model=body.model, base_url=body.base_url,
                                      make_default=body.make_default)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/providers/{pid}/key")
def wb_provider_clear(pid: str) -> dict[str, Any]:
    try:
        return providers.remove_provider_key(pid)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/providers/{pid}/default")
def wb_provider_default(pid: str, body: TestBody) -> dict[str, Any]:
    try:
        return providers.set_default(pid, body.model)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/providers/{pid}/test")
def wb_provider_test(pid: str, body: TestBody) -> dict[str, Any]:
    if pid not in providers.PROVIDER_BY_ID:
        raise HTTPException(status_code=404, detail=f"unknown provider: {pid}")
    return providers.test_provider(pid, body.model)


# ---------------------------------------------------------------------------
# Reasoning / web
# ---------------------------------------------------------------------------


@router.post("/reason")
def wb_reason(body: ReasonBody) -> dict[str, Any]:
    _require_gate()
    try:
        return _pub(reasoning.reason(body.query, use_web=body.use_web, use_llm=body.use_llm, provider=body.provider,
                                     model=body.model, depth=body.depth))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/reason/clear-cache")
def wb_reason_clear() -> dict[str, Any]:
    reasoning.clear_cache()
    return {"ok": True}


@router.post("/web/search")
def wb_web_search(body: WebBody) -> dict[str, Any]:
    _require_gate()
    return web_search.search(body.query, limit=max(1, min(body.limit, 20)))


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@router.get("/tools")
def wb_tools(group: str | None = Query(None)) -> dict[str, Any]:
    return {"tools": tools_mod.list_tools(group), "groups": tools_mod.groups_summary(), "count": len(tools_mod.TOOLS),
            "requires_api_key": True}


@router.post("/tools/{name}/run")
def wb_tool_run(name: str, body: ToolRunBody) -> dict[str, Any]:
    if name not in tools_mod.TOOLS:
        raise HTTPException(status_code=404, detail=f"unknown tool: {name}")
    _require_gate()
    res = tools_mod.run_tool(name, body.args)
    return _pub(res)


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------


@router.get("/agent/sessions")
def wb_agent_sessions() -> dict[str, Any]:
    return {"sessions": agent.list_sessions()}


@router.post("/agent/sessions")
def wb_agent_session_create(body: SessionBody) -> dict[str, Any]:
    return agent.create_session(body.title or "新会话")


@router.get("/agent/sessions/{sid}")
def wb_agent_session_get(sid: str) -> dict[str, Any]:
    session = agent.get_session(sid)
    if not session:
        raise HTTPException(status_code=404, detail="session not found")
    return _pub(session)


@router.delete("/agent/sessions/{sid}")
def wb_agent_session_delete(sid: str) -> dict[str, Any]:
    return {"ok": agent.delete_session(sid)}


@router.post("/agent/message")
def wb_agent_message(body: MessageBody) -> dict[str, Any]:
    try:
        agent_config.require_agent_api_key()
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc
    try:
        res = agent.run_turn(body.session_id, body.text, provider=body.provider, model=body.model,
                             use_web=body.use_web, use_llm=body.use_llm)
        return _pub(res)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/agent/stream")
def wb_agent_stream(body: MessageBody) -> StreamingResponse:
    # Gate BEFORE StreamingResponse starts so callers get an HTTP 403 JSON detail (parseable by UI).
    try:
        agent_config.require_agent_api_key()
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc
    q: "queue.Queue[dict[str, Any]]" = queue.Queue()

    def emit(event: dict[str, Any]) -> None:
        q.put(event)

    def worker() -> None:
        try:
            res = agent.run_turn(body.session_id, body.text, provider=body.provider, model=body.model,
                                 use_web=body.use_web, use_llm=body.use_llm, emit=emit)
            q.put({"type": "result", "session_id": res["session"]["id"], "turn": store.public(res["turn"])})
        except Exception as exc:  # noqa: BLE001
            q.put({"type": "error", "error": f"{type(exc).__name__}: {exc}"})
        finally:
            q.put({"type": "__end__"})

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            try:
                event = q.get(timeout=30)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if event.get("type") == "__end__":
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# Flows
# ---------------------------------------------------------------------------


@router.get("/flows")
def wb_flows() -> dict[str, Any]:
    return {"flows": store.list_flows()}


@router.post("/flows")
def wb_flow_create(body: FlowBody) -> dict[str, Any]:
    try:
        return store.public(flow.create_flow(body.prompt, strategy=body.strategy, chamfer=body.chamfer))
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/flows/{fid}")
def wb_flow_get(fid: str) -> dict[str, Any]:
    fl = store.get_flow(fid)
    if not fl:
        raise HTTPException(status_code=404, detail="flow not found")
    return store.public(fl)


@router.post("/flows/{fid}/next")
def wb_flow_next(fid: str) -> dict[str, Any]:
    try:
        return store.public(flow.advance_flow(fid))
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/flows/{fid}/run")
def wb_flow_run(fid: str) -> dict[str, Any]:
    try:
        return store.public(flow.run_flow_all(fid))
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


@router.get("/projects")
def wb_projects() -> dict[str, Any]:
    return {"projects": store.list_projects()}


@router.get("/projects/{pid}")
def wb_project_get(pid: str) -> dict[str, Any]:
    proj = store.get_project(pid)
    if not proj:
        raise HTTPException(status_code=404, detail="project not found")
    return store.public(proj)


@router.delete("/projects/{pid}")
def wb_project_delete(pid: str) -> dict[str, Any]:
    return {"ok": store.delete_project(pid)}


# ---------------------------------------------------------------------------
# Legacy CLI & MCP
# ---------------------------------------------------------------------------


@router.get("/cli/commands")
def wb_cli_commands() -> dict[str, Any]:
    return legacy_cli.list_commands()


@router.get("/cli/status")
def wb_cli_status() -> dict[str, Any]:
    return legacy_cli.status()


@router.post("/cli/run")
def wb_cli_run(body: CliBody) -> dict[str, Any]:
    _require_gate()
    return legacy_cli.run(body.args, timeout=float(body.timeout_s or 30.0))


@router.get("/mcp/info")
def wb_mcp_info() -> dict[str, Any]:
    return {
        "server": "hardwareengineer-workbench",
        "transport": "stdio",
        "command": "python -m app.workbench.mcp_server",
        "protocol": "jsonrpc-2.0 (MCP 2024-11-05 compatible subset)",
        "tools": len(tools_mod.TOOLS),
        "groups": tools_mod.groups_summary(),
        "http_bridge": "/api/wb/mcp/rpc",
    }


@router.post("/mcp/rpc")
def wb_mcp_rpc(body: dict[str, Any]) -> dict[str, Any]:
    from . import mcp_server
    return mcp_server.handle_request(body)


# ---------------------------------------------------------------------------
# Circuit simulation
# ---------------------------------------------------------------------------


@router.get("/sim/help")
def wb_sim_help() -> dict[str, Any]:
    from . import logic_sim, sim_extra
    info = dict(sim_mod.netlist_help())
    info["extra_analyses"] = list(sim_extra.EXTRA_ANALYSES)
    info["extra_analysis_notes"] = {
        "noise": "options: out(输出节点), src(参考输入源), fstart, fstop, points, sweep('dec'/'lin'), temp_c",
        "tf": "options: output(输出节点), input_src(输入电压源名, 如 V1)",
        "temp": "options: tstart/temp_min(起始温度°C, 默认-40), tstop(终止温度°C, 默认125; 亦支持 start/stop), points, node",
        "sens": "options: node(观测节点), rel_step(相对步长, 默认0.005)",
        "power": "options: load_ref(负载器件名, 可选)",
        "stability": "options: node(环路观测节点), fstart, fstop, points, sweep, target_db",
        "eye": "options: node, bitrate(bps), threshold_v；网表需含瞬态激励(PULSE等)",
        "group_delay": "options: node, fstart, fstop, points, sweep",
        "impedance": "options: node_p(端口正节点), node_n(默认'0'), fstart, fstop, points, sweep",
        "corner": "options: watch(观测节点), corner_analysis('op'/'dc'/'ac'), tolerance(默认0.1), include_all, full_factorial",
    }
    info["logic_gates"] = list(logic_sim.GATE_TYPES) + ["dff(时钟上升沿触发, 可选同步复位与位宽)"]
    info["logic_presets"] = [{"id": p["id"], "title": p["title"]} for p in logic_sim.LOGIC_PRESETS]
    info["system_sim_kinds"] = ["buck", "boost", "thermal", "battery", "pid", "motor"]
    return info


@router.post("/sim/run")
def wb_sim_run(body: SimBody) -> dict[str, Any]:
    _require_gate()
    from . import sim_extra
    if body.analysis in sim_extra.EXTRA_ANALYSES:
        result = sim_extra.analyze(body.netlist, body.analysis, body.options)
    else:
        result = sim_mod.simulate(body.netlist, body.analysis, body.options)
    return store.public(result)


@router.post("/sim/monte-carlo")
def wb_sim_monte_carlo(body: SimMonteCarloBody) -> dict[str, Any]:
    _require_gate()
    result = sim_mod.monte_carlo(
        body.netlist, analysis=body.analysis, runs=body.runs, tolerance=body.tolerance,
        seed=body.seed, watch=body.watch, distribution=body.distribution, options=body.options,
    )
    return store.public(result)


@router.post("/sim/fourier")
def wb_sim_fourier(body: SimFourierBody) -> dict[str, Any]:
    _require_gate()
    run = sim_mod.simulate(body.netlist, "tran", body.options)
    if not run.get("ok"):
        return store.public(run)
    return store.public(sim_mod.fourier_from_tran(
        run["tran"], node=body.node, harmonics=body.harmonics, fundamental_hz=body.fundamental_hz,
    ))


@router.post("/sim/svg")
def wb_sim_svg(body: SimSvgBody) -> dict[str, Any]:
    _require_gate()
    return store.public(sim_mod.schematic_svg(body.netlist, width=body.width))


# ---------------------------------------------------------------------------
# Extended simulations: SPICE extra analyses, digital logic, Verilog RTL, system physics
# ---------------------------------------------------------------------------


class SimAdvancedBody(BaseModel):
    netlist: str
    options: dict[str, Any] = Field(default_factory=dict)


class LogicSimBody(BaseModel):
    netlist: str = ""
    preset: str | None = None
    vectors: list[dict[str, Any]] | None = None
    clock: str = "clk"
    inputs: list[str] | None = None
    outputs: list[str] | None = None
    truth_table: bool = True


class VerilogSimBody(BaseModel):
    code: str = ""
    preset: str | None = None
    vectors: list[dict[str, Any]] | None = None
    cycles: int = 24
    clock: str | None = "clk"
    module_name: str | None = None


class SystemSimBody(BaseModel):
    kind: Literal["buck", "boost", "thermal", "battery", "pid", "motor"]
    params: dict[str, Any] = Field(default_factory=dict)


def _run_extra_analysis(netlist: str, analysis: str, options: dict[str, Any]) -> dict[str, Any]:
    from . import sim_extra
    res = sim_extra.analyze(netlist, analysis, options)
    return store.public(res)


@router.get("/sim/extra-presets")
def wb_sim_extra_presets() -> dict[str, Any]:
    from . import sim_extra
    return {"presets": store.public(sim_extra.SIM_EXTRA_PRESETS), "analyses": list(sim_extra.EXTRA_ANALYSES)}


@router.post("/sim/advanced")
def wb_sim_advanced(body: SimAdvancedBody, analysis: str = Query(...)) -> dict[str, Any]:
    _require_gate()
    from . import sim_extra
    if analysis not in sim_extra.EXTRA_ANALYSES:
        raise HTTPException(status_code=400, detail=f"不支持的扩展分析类型：{analysis}")
    return _run_extra_analysis(body.netlist, analysis, body.options)


@router.post("/sim/noise")
def wb_sim_noise(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "noise", body.options)


@router.post("/sim/tf")
def wb_sim_tf(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "tf", body.options)


@router.post("/sim/temp-sweep")
def wb_sim_temp_sweep(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "temp", body.options)


@router.post("/sim/sensitivity")
def wb_sim_sensitivity(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "sens", body.options)


@router.post("/sim/power")
def wb_sim_power(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "power", body.options)


@router.post("/sim/stability")
def wb_sim_stability(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "stability", body.options)


@router.post("/sim/eye")
def wb_sim_eye(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "eye", body.options)


@router.post("/sim/group-delay")
def wb_sim_group_delay(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "group_delay", body.options)


@router.post("/sim/impedance")
def wb_sim_impedance(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "impedance", body.options)


@router.post("/sim/corner")
def wb_sim_corner(body: SimAdvancedBody) -> dict[str, Any]:
    _require_gate()
    return _run_extra_analysis(body.netlist, "corner", body.options)


@router.get("/sim/logic-presets")
def wb_sim_logic_presets() -> dict[str, Any]:
    from . import logic_sim
    return {"presets": logic_sim.LOGIC_PRESETS, "gates": list(logic_sim.GATE_TYPES)}


@router.post("/sim/logic")
def wb_sim_logic(body: LogicSimBody) -> dict[str, Any]:
    _require_gate()
    from . import logic_sim
    netlist = body.netlist
    vectors = body.vectors
    inputs, outputs = body.inputs, body.outputs
    if not netlist.strip() and body.preset:
        p = next((x for x in logic_sim.LOGIC_PRESETS if x.get("id") == body.preset), None)
        if not p:
            raise HTTPException(status_code=400, detail=f"未知数字逻辑示例：{body.preset}")
        netlist = p["netlist"]
        vectors = vectors if vectors is not None else p.get("vectors")
        inputs = inputs if inputs is not None else p.get("inputs")
        outputs = outputs if outputs is not None else p.get("outputs")
    if not netlist.strip():
        raise HTTPException(status_code=400, detail="请提供逻辑门网表 netlist 或 preset")
    return store.public(logic_sim.simulate_logic(netlist, vectors=vectors, clock=body.clock, inputs=inputs, outputs=outputs, truth_table=body.truth_table))


@router.get("/sim/verilog-presets")
def wb_sim_verilog_presets() -> dict[str, Any]:
    from . import hdl_mage
    items = [{"id": k, "label": v.get("label"), "module_name": v.get("default_name"), "code": v["rtl"].replace("{mod}", v["default_name"])} for k, v in hdl_mage.TEMPLATES.items()]
    return {"presets": items}


@router.post("/sim/verilog")
def wb_sim_verilog(body: VerilogSimBody) -> dict[str, Any]:
    _require_gate()
    from . import verilog_sim
    from .tools import _verilog_preset_vectors
    code = body.code.strip()
    module_name = body.module_name
    if not code and body.preset:
        from . import hdl_mage
        t = hdl_mage.TEMPLATES.get(body.preset)
        if not t:
            raise HTTPException(status_code=400, detail=f"未知 Verilog 模板：{body.preset}")
        module_name = module_name or t["default_name"]
        code = t["rtl"].replace("{mod}", module_name)
    if not code:
        raise HTTPException(status_code=400, detail="请提供 Verilog 代码 code 或模板 preset")
    vectors = body.vectors if body.vectors is not None else _verilog_preset_vectors(code, max(4, min(int(body.cycles), 500)))
    return store.public(verilog_sim.simulate_vectors(code, vectors, clock=body.clock, module_name=module_name))


@router.post("/sim/system")
def wb_sim_system(body: SystemSimBody) -> dict[str, Any]:
    _require_gate()
    from . import system_sim
    p = dict(body.params or {})
    try:
        if body.kind == "buck":
            res = system_sim.simulate_buck(**p)
        elif body.kind == "boost":
            res = system_sim.simulate_boost(**p)
        elif body.kind == "thermal":
            res = system_sim.thermal_transient(**p)
        elif body.kind == "battery":
            res = system_sim.battery_discharge(**p)
        elif body.kind == "pid":
            res = system_sim.pid_closed_loop(**p)
        else:
            res = system_sim.dc_motor_sim(**p)
    except TypeError as exc:
        raise HTTPException(status_code=422, detail=f"参数错误：{exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return store.public(res)
