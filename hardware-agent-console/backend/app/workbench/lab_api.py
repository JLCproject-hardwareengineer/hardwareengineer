"""FastAPI router for the AI Lab (/api/lab/*).

Covers:
- Whole-board 14-experiment circuit simulation + local 3D & report PNGs
- Native EasyEDA/JLC Pro .eprj3 project creation via official `lceda-pro` CLI,
  official format validation, official 2D/3D/RayTrace PNG rendering, and
  opening a visible JLC window with 3D preview left open for the user
- EA + UCB1 RL design-space exploration and causal rollback DAG orchestration
- Strict API-key gate: multi-agent runs, legacy workbench Agent turns and LLM
  HDL generation refuse to run (HTTP 403 code=api_key_required) until an API
  key is configured. Per-agent or shared API keys supported.
- Pure local engineering tools (solver simulation, RTL simulator on supplied
  code, EA/rollback algorithms, HIL verification logic) do not call an LLM and
  remain usable without a key — explicitly labelled in UI and responses.
"""

from __future__ import annotations

import json
import re
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.studio import jlc_cli, jlc_library, jlc_native

from . import (
    agent_config, board_sim, catalog as cat, expert_skills, explorer, flow as flow_mod,
    hil, hdl_mage, multi_agent, providers, store, verilog_sim,
)

router = APIRouter(prefix="/api/lab", tags=["ai-lab"])

LAB_ROOT = cat.data_dir().parent / "lab_runs"
LAB_ROOT.mkdir(parents=True, exist_ok=True)

_SAFE_SEG = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.RLock()


# ---------------------------------------------------------------------------
# Board source resolution
# ---------------------------------------------------------------------------

def _studio_runs_dir() -> Path:
    d = jlc_library.data_dir() / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_boards() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    # Studio runs
    runs = sorted(_studio_runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for fp in runs[:30]:
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            s = d.get("summary") or {}
            spec0 = d.get("spec") or {}
            rsum = (d.get("routing") or {}).get("summary") or {}
            size_txt = s.get("size") or f"{spec0.get('width_mm', '?')}×{spec0.get('height_mm', '?')}mm"
            unr_txt = s.get("unrouted") if s.get("unrouted") is not None else rsum.get("unrouted_connections", "?")
            items.append({
                "id": f"studio:{d.get('id') or fp.stem}", "raw_id": d.get("id") or fp.stem,
                "title": s.get("title") or (d.get("prompt") or fp.stem)[:60], "source": "studio",
                "subtitle": f"Studio · {size_txt} · 未布通 {unr_txt}",
                "components": s.get("components") or len((d.get("design") or {}).get("components") or []),
                "updated_at": d.get("updated_at") or time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(fp.stat().st_mtime)),
            })
        except Exception:  # noqa: BLE001
            continue
    # Workbench projects
    for p in store.list_projects()[:30]:
        items.append({
            "id": f"wb:{p['id']}", "raw_id": p["id"],
            "title": p.get("title") or p["id"], "source": "workbench",
            "subtitle": f"Workbench · {p.get('size') or ''} · 未布通/已布 {p.get('routed')}",
            "components": p.get("components"), "updated_at": p.get("updated_at"),
        })
    # Example projects were removed: users must configure an API key and create their own boards.
    return items


def load_board(project_id: str) -> dict[str, Any]:
    pid = (project_id or "").strip()
    if not pid:
        raise HTTPException(status_code=400, detail="缺少 project_id")
    if pid.startswith("studio:"):
        pid = pid.split(":", 1)[1]
        fp = _studio_runs_dir() / f"{pid}.json"
        if fp.is_file():
            d = json.loads(fp.read_text(encoding="utf-8"))
            return {"id": f"studio:{pid}", "title": (d.get("summary") or {}).get("title") or pid, "source": "studio", "spec": d["spec"], "design": d["design"], "routing": d.get("routing") or {}}
    elif pid.startswith("wb:"):
        pid = pid.split(":", 1)[1]
        d = store.get_project(pid)
        if d:
            return {"id": f"wb:{pid}", "title": (d.get("summary") or {}).get("title") or pid, "source": "workbench", "spec": d["spec"], "design": d["design"], "routing": d.get("routing") or {}}
    elif pid.startswith("example:"):
        raise HTTPException(status_code=404, detail="项目实例已全部删除，请先配置 API Key 并创建你自己的板子")
    # Fallback: try workbench project by raw id, then studio run id
    d = store.get_project(pid)
    if d and "design" in d:
        return {"id": f"wb:{pid}", "title": (d.get("summary") or {}).get("title") or pid, "source": "workbench", "spec": d["spec"], "design": d["design"], "routing": d.get("routing") or {}}
    fp = _studio_runs_dir() / f"{pid}.json"
    if re.fullmatch(r"[A-Za-z0-9_-]+", pid) and fp.is_file():
        d = json.loads(fp.read_text(encoding="utf-8"))
        return {"id": f"studio:{pid}", "title": (d.get("summary") or {}).get("title") or pid, "source": "studio", "spec": d["spec"], "design": d["design"], "routing": d.get("routing") or {}}
    raise HTTPException(status_code=404, detail=f"未找到板子工程 project_id={project_id}")


def _resolve_input_board(project_id: str = "", prompt: str = "") -> dict[str, Any]:
    if project_id:
        return load_board(project_id)
    if prompt and prompt.strip():
        # Creating a new board from a prompt requires a configured API key.
        _require_gate()
        pipe = flow_mod.run_pipeline(prompt.strip(), strategy="balanced", chamfer=True)
        return {"id": "prompt_generated", "title": (pipe.get("spec") or {}).get("title") or prompt[:40], "source": "prompt_pipeline", "spec": pipe["spec"], "design": pipe["design"], "routing": pipe["routing"]}
    raise HTTPException(status_code=400, detail="请提供 project_id（选择已有板子）或 prompt（生成新板子，需要先配置 API Key）")


def _url_for_path(p: str | Path) -> str | None:
    try:
        rel = Path(p).resolve().relative_to(LAB_ROOT.resolve())
        return f"/api/lab/artifacts/{rel.as_posix()}"
    except Exception:  # noqa: BLE001
        return None


def _attach_urls(obj: Any) -> Any:
    """Recursively attach served URLs to dicts containing a file path inside LAB_ROOT."""
    if isinstance(obj, dict):
        out = {k: _attach_urls(v) for k, v in obj.items()}
        p = obj.get("path")
        if isinstance(p, str):
            u = _url_for_path(p)
            if u:
                out["url"] = u
        return out
    if isinstance(obj, list):
        return [_attach_urls(x) for x in obj]
    return obj


def _new_run_dir(prefix: str = "run") -> tuple[str, Path]:
    rid = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}"
    d = LAB_ROOT / rid
    d.mkdir(parents=True, exist_ok=True)
    return rid, d


def _start_job(kind: str, fn, kwargs: dict[str, Any]) -> str:
    jid = f"job_{kind}_{uuid.uuid4().hex[:8]}"
    job = {"job_id": jid, "kind": kind, "status": "running", "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "result": None, "error": None}
    with _JOBS_LOCK:
        _JOBS[jid] = job

    def runner() -> None:
        try:
            res = fn(**kwargs)
            with _JOBS_LOCK:
                job["result"] = _attach_urls(res)
                job["status"] = "done" if res.get("ok", True) else "error"
        except Exception as exc:  # noqa: BLE001
            with _JOBS_LOCK:
                job["status"] = "error"
                job["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
                job["traceback_tail"] = traceback.format_exc()[-1500:]

    threading.Thread(target=runner, daemon=True).start()
    return jid


def _require_gate() -> None:
    try:
        agent_config.require_agent_api_key()
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc


# ---------------------------------------------------------------------------
# Overview & projects
# ---------------------------------------------------------------------------

@router.get("/overview")
def lab_overview() -> dict[str, Any]:
    try:
        cli_info = jlc_native.cli_info()
    except Exception as exc:  # noqa: BLE001
        cli_info = {"available": False, "note": str(exc)}
    try:
        legacy_status = jlc_cli.cli_status()
    except Exception:  # noqa: BLE001
        legacy_status = {}
    sp = hil.list_serial_ports()
    return {
        "ok": True,
        "api_gate": agent_config.global_api_key_status(),
        "agent_roles": [{"id": k, "label": v, "capability": multi_agent.ROLE_CAPABILITIES.get(k, "")} for k, v in agent_config.AGENT_ROLES.items()],
        "jlc_official_cli": cli_info,
        "jlc_legacy_cli": {"available": bool(legacy_status.get("available")), "binary": legacy_status.get("binary")},
        "experiments_catalog": board_sim.EXPERIMENT_CATALOG,
        "frameworks": hdl_mage.PRESETS,
        "verilog_external_tools": verilog_sim.external_tools(),
        "hil_serial_ports": sp.get("ports", []),
        "pyserial_available": sp.get("pyserial_available", False),
        "capabilities_note": {
            "agent_requires_api_key": True,
            "pure_solver_tools_require_key": True,
            "explanation": "未配置 API Key 时，本系统所有功能（AI Agent、多智能体、整板仿真、3D 渲染、嘉立创出图、EA/RL 探索、RTL 生成/验证、HIL、技能、提示词建板）都会被强制拒绝（403 api_key_required）。只有 API Key 配置、健康检查、只读列表与既有产物下载保持开放；配置任意一个 Key 后全部解锁。",
        },
    }


@router.get("/projects")
def lab_projects() -> dict[str, Any]:
    return {"items": list_boards()}


# ---------------------------------------------------------------------------
# Simulation & 3D + JLC native CLI
# ---------------------------------------------------------------------------

class SimulateBody(BaseModel):
    project_id: str = ""
    prompt: str = ""
    experiments: list[str] | None = None
    open_jlc: bool = False
    want_raytracer: bool = True
    headless: bool = True
    project_name: str = "HW_Lab_Board"


@router.post("/simulate")
def lab_simulate(body: SimulateBody) -> dict[str, Any]:
    _require_gate()
    t0 = time.perf_counter()
    b = _resolve_input_board(body.project_id, body.prompt)
    rid, run_dir = _new_run_dir("sim")
    d, r, s = b["design"], b.get("routing") or {}, b["spec"]
    exp = board_sim.run_board_experiments(d, r, s, experiments=body.experiments)
    png3d = run_dir / "board_3d_preview.png"
    png_rep = run_dir / "sim_report.png"
    board_sim.render_board_3d_png(d, r, s, png3d, title=f"{b['title']} · 整板 3D 预览", subtitle=f"未布通 {exp['summary']} 见右侧实验面板 · 本地 Z-Buffer 渲染")
    board_sim.render_sim_report_png(exp, png_rep)
    images = [
        {"kind": "local_3d", "label": "整板 3D 预览图（本地渲染，立即可看）", "url": f"/api/lab/artifacts/{rid}/{png3d.name}"},
        {"kind": "sim_report", "label": "电路实验汇总报告图", "url": f"/api/lab/artifacts/{rid}/{png_rep.name}"},
    ]
    jlc_job_id = None
    native_build = None
    if body.open_jlc:
        # Build native .eprj3 immediately on disk and kick off official JLC render in background
        jdir = run_dir / "jlc_official"
        native_build = jlc_native.build_eprj3(d, r, s, jdir / "native_jlc", project_name=body.project_name)
        jlc_job_id = _start_job("jlc_render", jlc_native.create_and_render, {
            "design": d, "routing": r, "spec": s, "run_dir": jdir,
            "project_name": body.project_name, "headless": bool(body.headless),
            "export_jlc_images": True, "want_raytracer": bool(body.want_raytracer),
        })
    out = {
        "ok": True, "run_id": rid, "board": {"id": b["id"], "title": b["title"], "source": b["source"], "components": len(d.get("components") or [])},
        "experiment_count": exp["experiment_count"], "summary": exp["summary"], "results": exp["results"],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        "images": images, "native_project": native_build, "jlc_job_id": jlc_job_id,
        "jlc_note": "已立即生成原生 .eprj3 工程，并在后台启动嘉立创官方 CLI 出图（约 90~120s），完成后自动追加官方 2D/3D/光追图。" if jlc_job_id else None,
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }
    (run_dir / "result.json").write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
    return out


class JlcBuildBody(BaseModel):
    project_id: str = ""
    prompt: str = ""
    project_name: str = "HW_JLC_Native"
    headless: bool = True
    want_raytracer: bool = True
    wait: bool = False


@router.post("/jlc/build")
def lab_jlc_build(body: JlcBuildBody) -> dict[str, Any]:
    _require_gate()
    b = _resolve_input_board(body.project_id, body.prompt)
    rid, run_dir = _new_run_dir("jlc")
    kwargs = dict(design=b["design"], routing=b.get("routing") or {}, spec=b["spec"], run_dir=run_dir,
                  project_name=body.project_name, headless=body.headless, export_jlc_images=True,
                  want_raytracer=body.want_raytracer, keep_window_open=not body.headless)
    if body.wait:
        res = jlc_native.create_and_render(**kwargs)
        res = _attach_urls(res)
        if res.get("local_3d_image", {}) and res["local_3d_image"].get("url"):
            res["jlc_images"] = list(res.get("jlc_images") or []) + [{"kind": "local_3d", "label": "本地 Z-Buffer 3D 预览", "url": res["local_3d_image"]["url"]}]
        (run_dir / "jlc_result.json").write_text(json.dumps(res, ensure_ascii=False, default=str), encoding="utf-8")
        return {"ok": res.get("ok", False), "run_id": rid, "result": res}

    jid = _start_job("jlc_build", jlc_native.create_and_render, kwargs)
    return {"ok": True, "job_id": jid, "run_id": rid, "status": "running", "note": "嘉立创官方 CLI 正在后台建项并导出官方 2D/3D 图，请轮询 GET /api/lab/jobs/{job_id}。"}


@router.post("/jlc/open-gui")
def lab_jlc_open_gui(body: JlcBuildBody) -> dict[str, Any]:
    """Open a visible JLC Pro editor window on this project, switch to 3D preview and leave it open for the user."""
    _require_gate()
    b = _resolve_input_board(body.project_id, body.prompt)
    rid, run_dir = _new_run_dir("jlc_gui")
    res = jlc_native.open_gui_with_3d(b["design"], b.get("routing") or {}, b["spec"], run_dir=run_dir, project_name=body.project_name)
    res["project_dir_url_note"] = "窗口已保留在桌面，可直接在嘉立创EDA专业版中继续编辑。"
    return _attach_urls(res)


@router.get("/jobs/{job_id}")
def lab_job_status(job_id: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            return dict(job)
    ej = explorer.get_job(job_id)
    if ej is not None:
        return ej
    raise HTTPException(status_code=404, detail=f"任务不存在：{job_id}")


@router.get("/artifacts/{run_id}/{filename:path}")
def lab_artifact(run_id: str, filename: str) -> FileResponse:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id or ""):
        raise HTTPException(status_code=400, detail="非法 run_id")
    base = (LAB_ROOT / run_id).resolve()
    target = (base / filename).resolve()
    if not str(target).startswith(str(base)) or target == base or not target.is_file():
        raise HTTPException(status_code=404, detail="产物文件不存在或路径非法")
    return FileResponse(str(target))


# ---------------------------------------------------------------------------
# Exploration (EA + RL) & causal rollback orchestration
# ---------------------------------------------------------------------------

class ExploreBody(BaseModel):
    project_id: str = ""
    prompt: str = ""
    generations: int = 5
    population: int = 10
    seed: int = 42
    eval_mode: str = "hybrid"
    route_top_k: int = 1
    wait: bool = False


@router.post("/explore")
def lab_explore(body: ExploreBody) -> dict[str, Any]:
    _require_gate()
    b = _resolve_input_board(body.project_id, body.prompt)
    rid, run_dir = _new_run_dir("explore")

    def _go() -> dict[str, Any]:
        res = explorer.explore_design_space(
            base_design=b["design"], base_spec=b["spec"], generations=body.generations,
            population=body.population, seed=body.seed, eval_mode=body.eval_mode, route_top_k=body.route_top_k,
        )
        png = run_dir / "explored_3d.png"
        board_sim.render_board_3d_png(res["design"], res["routing"], res["spec"], png, title="EA+RL 探索最优布局布线 · 3D")
        out = {k: v for k, v in res.items() if k not in ("design", "routing")}
        out["images"] = [{"kind": "explored_3d", "label": "探索冠军方案 3D 预览图", "url": f"/api/lab/artifacts/{rid}/{png.name}"}]
        out["run_id"] = rid
        (run_dir / "explore_result.json").write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
        return out

    if body.wait:
        return _go()
    jid = _start_job("explore", lambda: _go(), {})
    return {"ok": True, "job_id": jid, "run_id": rid, "status": "running"}


class OrchestrateBody(BaseModel):
    project_id: str = ""
    prompt: str = ""
    force_bad_placement: bool = True
    tolerance_unrouted: int = 6
    max_rollbacks: int = 4
    route_strategy: str = "fast"
    route_orders: list[int] | None = [0]
    wait: bool = True


@router.post("/orchestrate")
def lab_orchestrate(body: OrchestrateBody) -> dict[str, Any]:
    _require_gate()
    b = _resolve_input_board(body.project_id, body.prompt)
    rid, run_dir = _new_run_dir("orch")

    def _go() -> dict[str, Any]:
        res = explorer.orchestrate_board(
            base_design=b["design"], base_spec=b["spec"], force_bad_placement=body.force_bad_placement,
            route_strategy=body.route_strategy, route_orders=body.route_orders,
            tolerance_unrouted=body.tolerance_unrouted, max_rollbacks=body.max_rollbacks, run_dir=run_dir,
        )
        rdir = Path(res["run_dir"])
        # Move/symlink artifacts under LAB_ROOT: orchestrate already uses cat.data_dir()/lab_runs/<run_id> by default
        png = rdir / "orchestrated_3d.png"
        board_sim.render_board_3d_png(res["design"], res["routing"], res["spec"], png, title="因果回滚编排最终结果 · 3D")
        out = {k: v for k, v in res.items() if k not in ("design", "routing")}
        out["images"] = [{"kind": "orchestrated_3d", "label": "回滚优化后整板 3D 预览图", "url": _url_for_path(png)}]
        (rdir / "public_result.json").write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
        return out

    if body.wait:
        return _go()
    jid = _start_job("orchestrate", _go, {})
    return {"ok": True, "job_id": jid, "status": "running"}


# ---------------------------------------------------------------------------
# Agent API key configuration (shared or per-agent)
# ---------------------------------------------------------------------------

@router.get("/agents/config")
def lab_agents_config() -> dict[str, Any]:
    prov = providers.list_providers()
    return {
        **agent_config.public_config(),
        "providers_available": [
            {"id": p.get("id"), "name": p.get("name") or p.get("id"), "name_zh": p.get("name_zh") or p.get("name"),
             "model": p.get("model"), "models": p.get("models") or [], "base_url": p.get("base_url"),
             "has_key": p.get("has_key"), "key_masked": p.get("key_masked")}
            for p in (prov.get("providers") or []) if isinstance(p, dict)
        ],
        "default_provider": prov.get("default"),
        "providers_configured": prov.get("configured") or [],
    }


@router.put("/agents/config")
@router.post("/agents/config")
def lab_agents_update_config(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    # If user saves shared API key for providers too, sync into provider store when requested
    shared = body.get("shared") if isinstance(body, dict) else None
    out = agent_config.update_config(body if isinstance(body, dict) else {})
    if isinstance(shared, dict) and shared.get("api_key") and shared.get("provider") and body.get("also_save_provider_key"):
        pid = str(shared["provider"]).strip().lower()
        try:
            providers.set_provider(pid, api_key=str(shared["api_key"]), model=shared.get("model") or None, base_url=shared.get("base_url") or None)
            out["provider_key_synced"] = pid
        except Exception as exc:  # noqa: BLE001
            out["provider_key_sync_warning"] = str(exc)
    return out


class TestKeyBody(BaseModel):
    role: str = "architect"


@router.post("/agents/test-key")
def lab_agents_test_key(body: TestKeyBody) -> dict[str, Any]:
    return agent_config.chat_for_agent(body.role, [{"role": "user", "content": "只回复两个字：正常"}], max_tokens=12, temperature=0.0, timeout=30.0)


# ---------------------------------------------------------------------------
# Multi-agent orchestration (API-key gated)
# ---------------------------------------------------------------------------

class MultiAgentBody(BaseModel):
    goal: str = ""
    project_id: str = ""
    prompt: str = ""
    planner_mode: str = "auto"
    options: dict[str, Any] = Field(default_factory=dict)
    sync_wait: bool = False


@router.post("/multi-agent/run")
def lab_multi_agent_run(body: MultiAgentBody) -> dict[str, Any]:
    _require_gate()
    base_d = base_s = base_r = None
    if body.project_id:
        b = load_board(body.project_id)
        base_d, base_s, base_r = b["design"], b["spec"], b.get("routing")
    if body.sync_wait:
        res = multi_agent.run_multi_agent(
            body.goal or body.prompt or "端到端硬件生成", base_design=base_d, base_spec=base_s, base_routing=base_r,
            prompt_for_new_board=body.prompt or None, options=body.options, planner_mode=body.planner_mode,
        )
        return {"ok": res.get("status") == "done", "result": res}
    return multi_agent.start_run_async(
        body.goal or body.prompt or "端到端硬件生成", base_design=base_d, base_spec=base_s, base_routing=base_r,
        prompt_for_new_board=body.prompt or None, options=body.options, planner_mode=body.planner_mode,
    )


@router.get("/multi-agent/runs")
def lab_multi_agent_runs(limit: int = Query(15, ge=1, le=100)) -> dict[str, Any]:
    return {"items": multi_agent.list_runs(limit=limit)}


@router.get("/multi-agent/runs/{run_id}")
def lab_multi_agent_get(run_id: str) -> dict[str, Any]:
    r = multi_agent.get_run(run_id)
    if not r:
        raise HTTPException(status_code=404, detail="多智能体运行记录不存在")
    return r


@router.post("/multi-agent/runs/{run_id}/cancel")
def lab_multi_agent_cancel(run_id: str) -> dict[str, Any]:
    return multi_agent.cancel_run(run_id)


# ---------------------------------------------------------------------------
# HDL / RTL generation & verification + GitHub MAGE framework
# ---------------------------------------------------------------------------

class RtlVerifyBody(BaseModel):
    verilog: str = ""
    template: str = "counter"
    module_name: str = ""
    n_vectors: int = 300
    seed: int = 42
    inject_bug: bool = False


@router.post("/rtl/verify")
def lab_rtl_verify(body: RtlVerifyBody) -> dict[str, Any]:
    _require_gate()
    tkey = body.template if body.template in hdl_mage.TEMPLATES else "counter"
    tmpl = hdl_mage.TEMPLATES[tkey]
    code = body.verilog.strip()
    if not code:
        mname = body.module_name or tmpl["default_name"]
        code = tmpl["rtl"].replace("{mod}", mname)
    if body.inject_bug:
        # Deterministic mutation to demonstrate verifier catching real RTL bugs
        if "count <= count + 8'd1;" in code:
            code = code.replace("count <= count + 8'd1;", "count <= count + 8'd3;")
        elif "cnt <= cnt + 8'd1;" in code:
            code = code.replace("cnt <= cnt + 8'd1;", "cnt <= cnt + 8'd5;")
        elif "{q[6:0], din}" in code:
            code = code.replace("{q[6:0], din}", "{q[6:0], 1'b0}")
        else:
            code = code.replace("+", "-", 1) if "+" in code else code.replace("==", "!=")
    ver = hdl_mage.verify_against_reference(code, tmpl["ref"], n_vectors=body.n_vectors, seed=body.seed, module_name=body.module_name or None, reference_source_label=f"builtin_golden:{tkey}")
    return {"ok": True, "verilog": code, "verification": ver, "template_used_for_golden": tkey}


class RtlGenerateBody(BaseModel):
    spec: str
    module_name: str = ""
    template: str | None = None
    use_llm: bool = True
    n_vectors: int = 300
    max_repairs: int = 2
    seed: int = 42


@router.post("/rtl/generate")
def lab_rtl_generate(body: RtlGenerateBody) -> dict[str, Any]:
    _require_gate()
    return hdl_mage.generate_and_verify_rtl(
        body.spec, module_name=body.module_name or None, template=body.template,
        use_llm=body.use_llm, max_repairs=body.max_repairs, n_vectors=body.n_vectors, seed=body.seed,
    )


@router.get("/frameworks")
def lab_frameworks() -> dict[str, Any]:
    return {**hdl_mage.list_frameworks(), "external_tools": verilog_sim.external_tools()}


class FetchFwBody(BaseModel):
    repo_url: str = "https://github.com/stable-lab/MAGE.git"
    ref: str = ""
    force_refresh: bool = False


@router.post("/frameworks/fetch")
def lab_fetch_fw(body: FetchFwBody) -> dict[str, Any]:
    _require_gate()
    return hdl_mage.fetch_framework(body.repo_url, ref=body.ref or None, force_refresh=body.force_refresh)


class RunFwBody(BaseModel):
    repo_url: str = "https://github.com/stable-lab/MAGE.git"
    script_path: str = ""
    args: list[str] = Field(default_factory=list)
    allow_execute: bool = False
    timeout_s: float = 90.0


@router.post("/frameworks/run")
def lab_run_fw(body: RunFwBody) -> dict[str, Any]:
    _require_gate()
    return hdl_mage.run_framework(body.repo_url, script_path=body.script_path, args=body.args, allow_execute=body.allow_execute, timeout_s=body.timeout_s)


# ---------------------------------------------------------------------------
# HIL & Expert skills
# ---------------------------------------------------------------------------

class HilBody(BaseModel):
    backend: str = "simulated"
    port: str = ""
    baud: int = 115200
    fault: str = ""


@router.post("/hil/run")
def lab_hil_run(body: HilBody) -> dict[str, Any]:
    _require_gate()
    return hil.run_hil_suite(backend=body.backend, port=body.port, baud=body.baud, fault=body.fault)


@router.get("/hil/firmware")
def lab_hil_firmware() -> dict[str, Any]:
    return {"filename": "hil_bridge.ino", "content": hil.HIL_BRIDGE_FIRMWARE, "pyserial_available": hil.pyserial_available(), "serial_ports": hil.list_serial_ports()}


class SkillsBody(BaseModel):
    project_id: str = ""
    prompt: str = ""
    clock_mhz: float | None = None
    target: str = "auto"
    uart_baud: int = 115200


@router.post("/skills/run")
def lab_skills_run(body: SkillsBody) -> dict[str, Any]:
    _require_gate()
    b = _resolve_input_board(body.project_id, body.prompt)
    t = expert_skills.timing_constraints(b["design"], b.get("routing"), b["spec"], clock_mhz=body.clock_mhz)
    pi = expert_skills.peripheral_init(b["design"], b["spec"], b.get("routing"), target=body.target, uart_baud=body.uart_baud)
    return {"ok": True, "board_title": b["title"], "timing": t, "peripheral": pi}
