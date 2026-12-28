"""Hardware Agent Studio — standalone FastAPI service (PCB Studio).

Run:
    uvicorn studio_server:app --host 127.0.0.1 --port 8010

What it provides (all under ``/api/studio``):
- prompt -> spec parsing (local rules, optional live AI refinement)
- prompt -> netlist/BOM/placement -> auto-routing -> DRC -> 3D scene
- 3D model / Gerber / BOM / CPL / netlist / design downloads
- re-routing with strategy & design-rule overrides
- local 嘉立创EDA/EasyEDA component library mirror (search / detail / stats /
  sync / export / sync log)
- 嘉立创 CLI bridge: status, config, generated commands, local project
  package (嘉立创EDA专业版 importable), optional real CLI execution

When ``frontend/dist`` exists it is served at ``/studio`` so a single port
runs the whole Studio UI + API.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import agent_ai
from app.studio import autorouter, custom_footprints, design as design_mod, drc, exporters, jlc_cli, jlc_library, model3d, pcb_video, pin_edit, prompt_parser
from app.workbench import agent_config

APP_VERSION = "1.0.0"
STEPS = ("parse", "design", "route", "drc", "scene")
STRATEGIES = ("fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid")
CLI_ACTIONS = ("login", "create_project", "upload", "bom", "quote", "all")
STUDIO_PRESETS: list[dict[str, str]] = [
    {"label": "STM32 四层黑金开发板", "prompt": "做一个 85x60mm 四层黑色沉金 STM32F103 开发板，带 AHT20 温湿度传感器、4 颗 LED、蜂鸣器、USB-C 接口、SWD 调试口和 2 组 GPIO 排针"},
    {"label": "ATmega328 最小系统", "prompt": "ATmega328P 最小系统板，双层绿色板，60x45mm，带 3 颗 LED、晶振、按键、排针，USB-C 供电，EEPROM 存储"},
    {"label": "温湿度采集板", "prompt": "60x45mm 两层蓝色板，STM32F103 + AHT20 传感器 + BH1750 光照传感器，2 颗 LED，带 SWD，快速布线"},
    {"label": "WS2812 灯效控制板", "prompt": "WS2812 灯效控制板，4 层紫色板，70x50mm，STM32F103，6 颗 RGB 灯珠，蜂鸣器，按键，双排针，沉金"},
    {"label": "带存储的扩展板", "prompt": "带 Flash 和 EEPROM 存储的 STM32 扩展板，80x55mm，2 层红色板，4 颗 LED，2 个按键，2 组排针，USB-C，质量优先布线"},
    {"label": "全功能 STM32 综合板", "prompt": "做一个全功能复杂 STM32F103 开发板，110x75mm，四层黑色沉金，USB 转串口 CH340C，AHT20 和 BH1750 双传感器，OLED 显示接口，SPI Flash，EEPROM，4 个按键，6 颗 WS2812，蜂鸣器，3 组 GPIO 排针，UART 排针，极致布线"},
    {"label": "ESP32-C3 物联网网关", "prompt": "全功能 ESP32-C3 物联网网关，120x75mm，Wi-Fi 蓝牙，USB 转串口 CH340C，AHT20 和 BH1750 双传感器，OLED 显示接口，Flash，EEPROM，WS2812 彩灯，蜂鸣器，4 个按键，2 组排针，复杂布线"},
    {"label": "六层全功能工业控制板", "prompt": "全功能复杂 STM32F103 开发板，120x80mm，六层板，USB 转串口 CH340C，AHT20 和 BH1750 双传感器，OLED 显示接口，SPI Flash，EEPROM，6 颗 LED，4 个按键，WS2812，蜂鸣器，4 组 GPIO 排针，UART 排针，曼哈顿布线"},
    {"label": "八层全功能旗舰网关", "prompt": "全功能 ESP32-C3 八层旗舰开发板，140x90mm，八层板，Wi-Fi 蓝牙，USB 转串口 CP2102，AHT20 和 BH1750 双传感器，OLED 显示接口，Flash，EEPROM，6 颗 LED，4 个按键，8 颗 WS2812，蜂鸣器，4 组排针，UART 排针，进化布线"},
    {"label": "RP2040 全接口开发板", "prompt": "RP2040 开发板 100x70mm 四层黑色沉金，原生 USB，CAN 总线、RS485、OLED、TF卡、INA219 电流检测、8个测试点，质量优先布线"},
    {"label": "工业以太网 CAN 六层控制板", "prompt": "全功能复杂 STM32F103 工业控制板 130x90mm，六层板，CAN总线、RS485、以太网 W5500、TP4056 锂电充电、DRV8833 电机驱动、INA219、GPS、DC输入、12个测试点"},
]

# ---------------------------------------------------------------------------
# App / middleware
# ---------------------------------------------------------------------------

app = FastAPI(title="Hardware Agent Studio API", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# HardwareEngineer Workbench (unified CLI + GUI engine): /api/wb/*
try:  # pragma: no cover - optional module, studio keeps working without it
    from app.workbench.api import router as workbench_router

    app.include_router(workbench_router)
except Exception as _wb_exc:  # noqa: BLE001
    import logging as _logging

    _logging.getLogger(__name__).warning("workbench router unavailable: %s", _wb_exc)

# AI Lab: whole-board experiments, JLC native CLI, EA+RL, rollback DAG & multi-agent /api/lab/*
try:  # pragma: no cover - optional module, studio keeps working without it
    from app.workbench.lab_api import router as lab_router

    app.include_router(lab_router)
except Exception as _lab_exc:  # noqa: BLE001
    import logging as _logging

    _logging.getLogger(__name__).warning("lab router unavailable: %s", _lab_exc)


def _runs_dir() -> Path:
    d = jlc_library.data_dir() / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def _new_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def _require_board_creation_key() -> dict[str, Any]:
    """Strict API-key gate: without a configured model API key every generation/export/routing call is refused (HTTP 403 code=api_key_required)."""
    try:
        return agent_config.require_agent_api_key()
    except agent_config.AgentAPIKeyRequired as exc:
        raise HTTPException(status_code=403, detail=exc.detail) from exc


def _run_path(pid: str) -> Path:
    if not _RUN_ID_RE.match(pid or ""):
        raise HTTPException(status_code=400, detail="项目 ID 格式非法")
    return _runs_dir() / f"{pid}.json"


def _save_project(proj: dict[str, Any]) -> None:
    proj["updated_at"] = _now()
    path = _run_path(proj["id"])
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(proj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _load_project(pid: str) -> dict[str, Any]:
    path = _run_path(pid)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"项目不存在：{pid}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"项目文件损坏：{exc}") from exc


def _require_project(pid: str) -> dict[str, Any]:
    proj = _load_project(pid)
    if not proj.get("scene") or not proj.get("design"):
        proj["scene"] = model3d.build_scene(proj["design"], proj.get("routing"), proj["spec"])
    return proj


# ---------------------------------------------------------------------------
# Pipeline helpers (CPU bound -> called through asyncio.to_thread)
# ---------------------------------------------------------------------------


def _summary_of(spec: dict[str, Any], design: dict[str, Any], routing: dict[str, Any] | None, drc_res: dict[str, Any] | None, timings: dict[str, Any]) -> dict[str, Any]:
    rs = (routing or {}).get("summary") or {}
    placement = design.get("placement") or {}
    total = int(rs.get("total_connections") or 0)
    routed = int(rs.get("routed_connections") or 0)
    geo = 0
    if drc_res:
        geo = sum(v for k, v in (drc_res.get("counts_by_rule") or {}).items() if k != "unrouted_connection")
    return {
        "title": spec.get("title") or "PCB 工程",
        "prompt": spec.get("prompt") or "",
        "mcu": spec.get("mcu"),
        "board": {
            "width_mm": float(spec.get("actual_width_mm") or spec.get("width_mm") or 0),
            "height_mm": float(spec.get("actual_height_mm") or spec.get("height_mm") or 0),
            "requested_width_mm": float(spec.get("width_mm") or 0),
            "requested_height_mm": float(spec.get("height_mm") or 0),
            "layers": int(spec.get("layers") or 2),
            "thickness_mm": float(spec.get("thickness_mm") or 1.6),
            "copper_oz": float(spec.get("copper_oz") or 1.0),
            "solder_mask_color": spec.get("solder_mask_color") or "绿色",
            "solder_mask_hex": spec.get("solder_mask_hex") or "#1f6b43",
            "surface_finish": spec.get("surface_finish") or "HASL",
        },
        "components": len(design.get("components") or []),
        "nets": len(design.get("nets") or []),
        "bom_lines": (design.get("bom") or {}).get("line_count", 0),
        "bom_cost": (design.get("bom") or {}).get("total_cost", 0),
        "routed_connections": routed,
        "total_connections": total,
        "routed_pct": round(100.0 * routed / total, 1) if total else 0.0,
        "unrouted_connections": int(rs.get("unrouted_connections") or 0),
        "vias": int(rs.get("via_count") or 0),
        "wire_length_mm": float(rs.get("wire_length_mm") or 0),
        "traces": len((routing or {}).get("traces") or []),
        "strategy": rs.get("strategy") or spec.get("route_strategy") or "balanced",
        "algorithm": rs.get("algorithm") or "",
        "optimizer": rs.get("optimizer") or "none",
        "bends": int(rs.get("bends") or 0),
        "order_search_steps": int(rs.get("order_search_steps") or 0),
        "blocker_ripups": int(rs.get("blocker_ripups") or 0),
        "negotiation_rounds": int(rs.get("negotiation_rounds") or 0),
        "layer_lengths": rs.get("layer_lengths") or {},
        "inner_length_mm": float(rs.get("inner_length_mm") or 0),
        "stackup": rs.get("stackup") or design.get("stackup") or {},
        "chamfer": bool(rs.get("chamfer")),
        "route_elapsed_ms": int(rs.get("elapsed_ms") or timings.get("route_ms") or 0),
        "drc_clean": bool(drc_res and drc_res.get("clean")),
        "drc_violations": int((drc_res or {}).get("violation_count") or 0),
        "drc_geometry_violations": geo,
        "parse_source": spec.get("parse_source") or "local_rules",
        "parse_model": spec.get("parse_model"),
        "timings": timings,
        "hpwl_before_mm": float(placement.get("hpwl_before_mm") or 0.0),
        "hpwl_after_mm": float(placement.get("hpwl_after_mm") or 0.0),
        "placement_optimized": bool(placement.get("placement_optimized")),
        "pin_conflicts_count": len(design.get("pin_conflicts") or []),
        "post_opt_runs": int(rs.get("post_opt_runs") or 0),
        "post_opt_accepted": int(rs.get("post_opt_accepted") or 0),
        "via_cost": float(rs.get("via_cost") or 0.0),
        "diff_pairs": rs.get("diff_pairs") or [],
        "diff_pair_skew_max_mm": float(rs.get("diff_pair_skew_max_mm") or 0.0),
    }


def _parse_step(spec: dict[str, Any]) -> dict[str, Any]:
    src = "AI 增强（%s）" % (spec.get("parse_model") or spec.get("parse_source")) if spec.get("parse_source") == "live_ai" else "本地规则解析"
    feats = spec.get("features") or {}
    feat_keys = [k for k, v in feats.items() if v not in (0, False, None)]
    detail = f"{src} · 标题「{spec.get('title')}」· {spec.get('mcu')} · {spec.get('width_mm'):g}×{spec.get('height_mm'):g} mm · {spec.get('layers')} 层 · 策略 {spec.get('route_strategy')}"
    if feat_keys:
        detail += " · 特性 " + ",".join(feat_keys[:9])
    if spec.get("ai_error"):
        detail += f" · AI 提示：{spec['ai_error'][:80]}"
    return detail


def _run_full_pipeline(prompt: str, spec: dict[str, Any], parse_ms: int) -> dict[str, Any]:
    """Synchronous full pipeline: design -> route -> DRC -> 3D scene."""
    t_all = time.perf_counter()
    timings: dict[str, Any] = {"parse_ms": parse_ms}
    log: list[dict[str, Any]] = [{
        "step": "parse", "label": "解析自然语言指令 → 硬件规格",
        "status": "done", "ms": parse_ms, "detail": _parse_step(spec),
    }]

    t = time.perf_counter()
    try:
        design = design_mod.build_design(spec)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"原理图/布局生成失败：{type(exc).__name__}: {exc}") from exc
    timings["design_ms"] = _ms(t)
    bom = design.get("bom") or {}
    placement = design.get("placement") or {}
    adjustments = placement.get("adjustments") or []
    detail = f"{len(design['components'])} 个元件 · {len(design['nets'])} 个网络 · BOM {bom.get('line_count', 0)} 行 · 参考价 ¥{bom.get('total_cost', 0)}"
    if adjustments:
        detail += " · " + str(adjustments[0])[:80]
    log.append({"step": "design", "label": "生成原理图网表 / BOM / 自动布局", "status": "done", "ms": timings["design_ms"], "detail": detail})

    t = time.perf_counter()
    try:
        routing = autorouter.route_board(design, spec)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"自动布线失败：{type(exc).__name__}: {exc}") from exc
    timings["route_ms"] = _ms(t)
    rs = routing["summary"]
    log.append({
        "step": "route", "label": "自动布线（加权/转向 A* + 阻挡感知拆线重布 + 退火排序）", "status": "done", "ms": timings["route_ms"],
        "detail": f"{rs.get('layers', spec.get('layers', 2))} 层 · 布通 {rs['routed_connections']}/{rs['total_connections']} 连接 · {rs['via_count']} 过孔 · 线长 {rs['wire_length_mm']} mm（内层 {rs.get('inner_length_mm', 0)} mm）· 拐角 {rs.get('bends', 0)} · 策略 {rs['strategy']}（{rs.get('algorithm', '')}）· {rs['passes']} 轮" + (" · 倒角已启用" if rs.get("chamfer") else ""),
    })

    t = time.perf_counter()
    drc_res = drc.run_drc(design, routing, spec)
    timings["drc_ms"] = _ms(t)
    geo = sum(v for k, v in (drc_res.get("counts_by_rule") or {}).items() if k != "unrouted_connection")
    log.append({
        "step": "drc", "label": "设计规则检查（几何 + 连通性）", "status": "done" if drc_res["clean"] else "warn", "ms": timings["drc_ms"],
        "detail": (f"0 违规 · 几何全通过" if drc_res["clean"] else f"{drc_res['violation_count']} 项待处理（几何违规 {geo} · 未布通 {drc_res['counts_by_rule'].get('unrouted_connection', 0)}）"),
    })

    t = time.perf_counter()
    scene = model3d.build_scene(design, routing, spec)
    timings["scene_ms"] = _ms(t)
    st = scene["stats"]
    log.append({
        "step": "scene", "label": "生成 PCB 板 3D 模型场景", "status": "done", "ms": timings["scene_ms"],
        "detail": f"{scene['board']['width_mm']:g}×{scene['board']['height_mm']:g}×{scene['board']['thickness_mm']:g} mm · {st['components']} 个元件体 · {st['traces']} 段走线 · {st['vias']} 过孔 · {st['holes']} 个安装孔",
    })
    timings["total_ms"] = _ms(t_all)
    return {"design": design, "routing": routing, "drc": drc_res, "scene": scene, "log": log, "timings": timings}


def _run_reroute(proj: dict[str, Any], only_orders: list[int] | None = None) -> dict[str, Any]:
    """Re-run routing + DRC + scene with the (possibly updated) spec."""
    design = proj["design"]
    spec = proj["spec"]
    old_log = [e for e in proj.get("log") or [] if e.get("step") in ("parse", "design", "pin_edit")]
    timings = dict(proj.get("timings") or {})
    log = list(old_log)

    t = time.perf_counter()
    try:
        routing = autorouter.route_board(design, spec, only_orders=only_orders)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"自动布线失败：{type(exc).__name__}: {exc}") from exc
    timings["route_ms"] = _ms(t)
    rs = routing["summary"]
    log.append({
        "step": "route", "label": "自动布线（加权/转向 A* + 阻挡感知拆线重布 + 退火排序）", "status": "done", "ms": timings["route_ms"],
        "detail": f"{rs.get('layers', spec.get('layers', 2))} 层 · 布通 {rs['routed_connections']}/{rs['total_connections']} 连接 · {rs['via_count']} 过孔 · 线长 {rs['wire_length_mm']} mm（内层 {rs.get('inner_length_mm', 0)} mm）· 拐角 {rs.get('bends', 0)} · 策略 {rs['strategy']}（{rs.get('algorithm', '')}）· {rs['passes']} 轮" + (" · 倒角已启用" if rs.get("chamfer") else ""),
    })
    t = time.perf_counter()
    drc_res = drc.run_drc(design, routing, spec)
    timings["drc_ms"] = _ms(t)
    geo = sum(v for k, v in (drc_res.get("counts_by_rule") or {}).items() if k != "unrouted_connection")
    log.append({
        "step": "drc", "label": "设计规则检查（几何 + 连通性）", "status": "done" if drc_res["clean"] else "warn", "ms": timings["drc_ms"],
        "detail": (f"0 违规 · 几何全通过" if drc_res["clean"] else f"{drc_res['violation_count']} 项待处理（几何违规 {geo} · 未布通 {drc_res['counts_by_rule'].get('unrouted_connection', 0)}）"),
    })
    t = time.perf_counter()
    scene = model3d.build_scene(design, routing, spec)
    timings["scene_ms"] = _ms(t)
    log.append({
        "step": "scene", "label": "生成 PCB 板 3D 模型场景", "status": "done", "ms": timings["scene_ms"],
        "detail": f"{scene['board']['width_mm']:g}×{scene['board']['height_mm']:g}×{scene['board']['thickness_mm']:g} mm · {scene['stats']['components']} 个元件体 · {scene['stats']['traces']} 段走线 · {scene['stats']['vias']} 过孔",
    })
    timings["reroute_total_ms"] = timings["route_ms"] + timings["drc_ms"] + timings["scene_ms"]
    proj["routing"] = routing
    proj["drc"] = drc_res
    proj["scene"] = scene
    proj["log"] = log
    proj["timings"] = timings
    proj["summary"] = _summary_of(spec, design, routing, drc_res, timings)
    proj["revision"] = int(proj.get("revision") or 1) + 1
    return proj


def _apply_overrides(spec: dict[str, Any], *, strategy: str | None = None, chamfer: bool | None = None, layers: int | None = None,
                     signal_width_mm: float | None = None, power_width_mm: float | None = None, min_clearance_mm: float | None = None,
                     via_cost: float | None = None, post_optimize: bool | None = None) -> list[str]:
    applied: list[str] = []
    if strategy in STRATEGIES and strategy != spec.get("route_strategy"):
        spec["route_strategy"] = strategy
        applied.append(f"策略={strategy}")
    if chamfer is not None and bool(chamfer) != bool(spec.get("chamfer", True)):
        spec["chamfer"] = bool(chamfer)
        applied.append(f"倒角={'开' if chamfer else '关'}")
    if layers in (2, 4, 6, 8) and layers != spec.get("layers"):
        spec["layers"] = layers
        applied.append(f"层数={layers}")
    if via_cost is not None:
        vc = round(max(1.0, min(100.0, float(via_cost))), 2)
        if abs(vc - float(spec.get("via_cost") or 0.0)) > 1e-9 or spec.get("via_cost") is None:
            spec["via_cost"] = vc
            applied.append(f"过孔代价={vc:g}")
    if post_optimize is not None and bool(post_optimize) != bool(spec.get("post_optimize", True)):
        spec["post_optimize"] = bool(post_optimize)
        applied.append(f"后处理布线优化={'开' if post_optimize else '关'}")
    if signal_width_mm is not None:
        w = round(max(0.1, min(0.5, float(signal_width_mm))), 3)
        if abs(w - float(spec.get("signal_width_mm") or 0.2)) > 1e-9:
            spec["signal_width_mm"] = w
            spec["min_trace_mm"] = min(float(spec.get("min_trace_mm") or w), w)
            applied.append(f"信号线宽={w}mm")
    if power_width_mm is not None:
        w = round(max(0.2, min(1.0, float(power_width_mm))), 3)
        if abs(w - float(spec.get("power_width_mm") or 0.3)) > 1e-9:
            spec["power_width_mm"] = w
            applied.append(f"电源线宽={w}mm")
    if min_clearance_mm is not None:
        c = round(max(0.127, min(0.6, float(min_clearance_mm))), 3)
        if abs(c - float(spec.get("min_clearance_mm") or 0.2)) > 1e-9:
            spec["min_clearance_mm"] = c
            applied.append(f"间距={c}mm")
    return applied


def _artifacts(pid: str) -> list[dict[str, str]]:
    base = f"/api/studio/projects/{pid}/download/"
    return [
        {"id": "model.stl", "label": "3D 模型 · STL", "href": base + "model.stl", "hint": "毫米单位三角网格，可直接切片 3D 打印"},
        {"id": "model.obj", "label": "3D 模型 · OBJ", "href": base + "model.obj", "hint": "通用三维交换格式"},
        {"id": "scene.json", "label": "3D 场景 · JSON", "href": base + "scene.json", "hint": "板体/元件/走线/过孔描述"},
        {"id": "gerber.zip", "label": "制造文件包 · Gerber + 钻孔 + BOM + CPL", "href": base + "gerber.zip", "hint": "嘉立创下单用 RS-274X / Excellon"},
        {"id": "bom.csv", "label": "BOM 物料清单", "href": base + "bom.csv", "hint": "含立创商城 C 号料号与参考价"},
        {"id": "cpl.csv", "label": "CPL 贴片坐标", "href": base + "cpl.csv", "hint": "SMT 贴片机坐标"},
        {"id": "netlist.csv", "label": "网表 Netlist", "href": base + "netlist.csv", "hint": "网络连通性清单"},
        {"id": "schematic.json", "label": "原理图工程数据", "href": base + "schematic.json", "hint": "嘉立创EDA 导入 / 软件内使用"},
        {"id": "design.json", "label": "设计数据 · JSON", "href": base + "design.json", "hint": "完整元件/网络/封装/布局"},
        {"id": "traces.json", "label": "走线数据 · JSON", "href": base + "traces.json", "hint": "走线坐标 / 线宽 / 层 / 过孔"},
    ]


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class ParseBody(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    use_ai: bool = False


class ProjectCreate(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    use_ai: bool = False
    strategy: Literal["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"] | None = None
    chamfer: bool | None = None
    layers: int | None = None
    signal_width_mm: float | None = None
    power_width_mm: float | None = None
    min_clearance_mm: float | None = None
    pin_map: dict[str, str] | None = None
    placement_optimize: bool | None = None
    via_cost: float | None = None
    post_optimize: bool | None = None


class RerouteBody(BaseModel):
    strategy: Literal["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"] | None = None
    chamfer: bool | None = None
    layers: int | None = None
    signal_width_mm: float | None = None
    power_width_mm: float | None = None
    min_clearance_mm: float | None = None
    via_cost: float | None = None
    post_optimize: bool | None = None
    only_orders: list[int] | None = None


class VideoBody(BaseModel):
    style: Literal["assembly", "orbit", "inspect"] = "assembly"
    seconds: float = Field(default=6.0, ge=1.0, le=30.0)
    fps: int = Field(default=15, ge=5, le=30)


class LibrarySyncBody(BaseModel):
    keyword: str = Field(min_length=1, max_length=80)
    page: int = Field(default=1, ge=1, le=50)
    page_size: int = Field(default=12, ge=1, le=50)
    max_parts: int = Field(default=12, ge=1, le=50)
    library_type: Literal["base", "expand"] | None = None
    fetch_detail: bool = True


class LibraryBatchSyncBody(BaseModel):
    preset_ids: list[str] | None = None
    keywords: list[str] | None = None
    all_presets: bool = False
    pages: int = Field(default=1, ge=1, le=10)
    page_size: int = Field(default=20, ge=1, le=50)
    max_parts: int = Field(default=12, ge=1, le=30)
    library_type: Literal["base", "expand"] | None = None
    fetch_detail: bool = True
    force_refresh: bool = False
    delay_s: float = Field(default=0.2, ge=0.0, le=5.0)
    detail_delay_s: float = Field(default=0.25, ge=0.0, le=5.0)


class LibraryEnumerateBody(BaseModel):
    scope: Literal["catalog", "presets", "custom"] = "catalog"
    preset_ids: list[str] | None = None
    keywords: list[str] | None = None
    pages: int = Field(default=20, ge=1, le=1000)
    page_size: int = Field(default=100, ge=1, le=100)
    fetch_detail: bool = False
    detail_budget: int = Field(default=0, ge=0, le=500)
    delay_s: float = Field(default=0.45, ge=0.0, le=5.0)
    detail_delay_s: float = Field(default=0.3, ge=0.0, le=5.0)
    force_refresh: bool = False
    reset_cursor: bool = False


class LibraryPinsBody(BaseModel):
    pins: list[dict[str, str]] | None = None
    reset: bool = False


class PinEditItem(BaseModel):
    op: Literal["set", "swap", "disconnect", "connect", "update_pad", "add_pad", "remove_pad", "reset_footprint", "move_comp", "label_pin", "rename_net"] = "set"
    ref: str = Field(min_length=1, max_length=24)
    pad: str | None = None
    net: str | None = None
    new_net: str | None = None
    a: str | None = None
    b: str | None = None
    new_num: str | None = None
    label: str | None = None
    x: float | None = None
    y: float | None = None
    w: float | None = None
    h: float | None = None
    shape: str | None = None
    layer: str | None = None
    drill: float | None = None
    plated: bool | None = None
    rotation: float | None = None


class PinEditBody(BaseModel):
    edits: list[PinEditItem] = Field(default_factory=list, max_length=800)
    reroute: bool = True
    strategy: Literal["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"] | None = None
    chamfer: bool | None = None


class CliConfigBody(BaseModel):
    executable: str | None = None
    app_id: str | None = None
    app_key: str | None = None
    timeout_s: float | None = None
    templates: dict[str, list[str]] | None = None


# ---------------------------------------------------------------------------
# Meta
# ---------------------------------------------------------------------------


@app.get("/api/studio/health")
def studio_health() -> dict[str, Any]:
    stats = jlc_library.library_stats()
    status = jlc_cli.cli_status()
    return {
        "ok": True,
        "app": "Hardware Agent Studio",
        "version": APP_VERSION,
        "steps": list(STEPS),
        "strategies": [
            {"id": "fast", "label": "快速", "hint": "加权 A* 单轮布线，约 1–3 秒"},
            {"id": "balanced", "label": "均衡", "hint": "A* + 多起点重启 + 拆线重布，推荐"},
            {"id": "quality", "label": "质量优先", "hint": "阻挡感知拆线重布 + 退火排序，约 8–20 秒"},
            {"id": "dense", "label": "高密过孔", "hint": "3 态转向 A* + 低过孔代价，适合细间距器件"},
            {"id": "lowvia", "label": "少过孔", "hint": "转向/层偏好 A*，优先最少过孔，约 8–30 秒"},
            {"id": "length", "label": "最短线长", "hint": "线长优先退火排序，约 8–20 秒"},
            {"id": "extreme", "label": "极致", "hint": "3 态转向 A* + 阻挡感知重布 + 模拟退火排序，约 15–60 秒"},
            {"id": "power", "label": "电源优先", "hint": "电源网络先行 + 3 态转向 A* + 退火排序"},
            {"id": "manhattan", "label": "曼哈顿布线", "hint": "偶数层横走 / 奇数层竖走 + 3 态转向 A*"},
            {"id": "lowbend", "label": "最少拐角", "hint": "高转向罚分 3 态 A* + 退火排序"},
            {"id": "negotiated", "label": "协商拥塞", "hint": "历史拥塞惩罚协商 + 3 态转向 A* + 退火排序"},
            {"id": "evolution", "label": "遗传进化", "hint": "交叉/变异/精英保留的进化排序 + 3 态转向 A*"},
            {"id": "tabu", "label": "禁忌搜索", "hint": "禁忌表/特赦的禁忌搜索排序 + 3 态转向 A*"},
            {"id": "aco", "label": "蚁群算法", "hint": "蚁群信息素排序（ACO）+ 3 态转向 A*"},
            {"id": "rl", "label": "强化学习", "hint": "Q-Learning 强化学习排序 + 3 态转向 A*"},
            {"id": "ils", "label": "迭代局部搜索", "hint": "迭代局部搜索 ILS（局部改进+随机扰动）+ 3 态转向 A*"},
            {"id": "swarm", "label": "粒子群", "hint": "粒子群优化 PSO 权重排序 + 3 态转向 A*"},
            {"id": "beam", "label": "束搜索", "hint": "束搜索（Beam Search）排序 + 3 态转向 A*"},
            {"id": "hybrid", "label": "混合优化", "hint": "协商拥塞 + 遗传进化排序组合 + 3 态转向 A*"},
        ],
        "presets": STUDIO_PRESETS,
        "board_creation": {
            "requires_api_key": True,
            "api_key_configured": bool(agent_config.global_api_key_status().get("configured")),
            "message": "配置模型 API Key 后才能使用解析 / 建板 / 布线 / DRC / 引脚编辑 / 导出 / 打包 / 视频 / 库同步；未配置时全部返回 403 api_key_required。",
        },
        "api_gate": agent_config.global_api_key_status(),
        "video_styles": [
            {"id": "assembly", "label": "装配演示", "hint": "基板→焊盘→走线→元件逐步呈现"},
            {"id": "orbit", "label": "3D 环绕", "hint": "伪 3D 倾斜板缓慢旋转"},
            {"id": "inspect", "label": "布线巡检", "hint": "逐网络高亮走线"},
        ],
        "generation": {"template_free": True, "note": "所有板级设计均由自然语言指令从零生成，不使用任何预置 PCB 模板。"},
        "library": {
            "total": stats["total"],
            "official_footprints": stats["official_footprints"],
            "in_stock": stats["in_stock"],
            "db_path": stats["db_path"],
            "attribution": stats["attribution"],
        },
        "cli": {"mode": status["mode"], "detected": status["detected"], "authenticated": status["authenticated"], "binary": status["binary"], "note": status["note"]},
        "ai": {"configured": agent_ai.is_configured(), "model": agent_ai.get_model() if agent_ai.is_configured() else None},
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "license_notice": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }


@app.post("/api/studio/parse")
async def studio_parse(body: ParseBody) -> dict[str, Any]:
    _require_board_creation_key()
    t0 = time.perf_counter()
    prompt = body.prompt.strip()
    try:
        spec = await prompt_parser.parse_prompt(prompt, use_ai=body.use_ai)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"指令解析失败：{exc}") from exc
    return {"spec": spec, "parse_ms": _ms(t0), "parse_source": spec.get("parse_source")}


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


@app.get("/api/studio/projects")
def studio_projects() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for path in sorted(_runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.name.endswith(".tmp"):
            continue
        try:
            proj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        items.append({
            "id": proj.get("id"),
            "created_at": proj.get("created_at"),
            "updated_at": proj.get("updated_at"),
            "prompt": proj.get("prompt"),
            "revision": proj.get("revision", 1),
            "summary": proj.get("summary"),
            "has_package": bool(proj.get("package")),
        })
    return {"items": items[:60], "total": len(items)}


@app.post("/api/studio/projects")
async def studio_create_project(body: ProjectCreate) -> dict[str, Any]:
    _require_board_creation_key()
    prompt = body.prompt.strip()
    t0 = time.perf_counter()
    spec = await prompt_parser.parse_prompt(prompt, use_ai=body.use_ai)
    parse_ms = _ms(t0)
    overrides = _apply_overrides(
        spec, strategy=body.strategy, chamfer=body.chamfer, layers=body.layers,
        signal_width_mm=body.signal_width_mm, power_width_mm=body.power_width_mm, min_clearance_mm=body.min_clearance_mm,
        via_cost=body.via_cost, post_optimize=body.post_optimize,
    )
    if body.pin_map:
        merged_pm = dict(spec.get("pin_map") or {})
        for k, v in body.pin_map.items():
            if str(k).strip() and str(v).strip():
                merged_pm[str(k).strip()] = str(v).strip()
        spec["pin_map"] = merged_pm
        overrides.append(f"指定引脚映射 {len(body.pin_map)} 项")
    if body.placement_optimize is not None:
        spec["placement_optimize"] = bool(body.placement_optimize)
    if overrides:
        spec["notes"] = list(spec.get("notes") or []) + ["手动覆盖：" + " · ".join(overrides)]

    result = await asyncio.to_thread(_run_full_pipeline, prompt, spec, parse_ms)
    pid = _new_id()
    proj: dict[str, Any] = {
        "id": pid,
        "prompt": prompt,
        "created_at": _now(),
        "updated_at": _now(),
        "revision": 1,
        "spec": spec,
        "design": result["design"],
        "routing": result["routing"],
        "drc": result["drc"],
        "scene": result["scene"],
        "log": result["log"],
        "timings": result["timings"],
        "package": None,
        "last_cli": None,
    }
    proj["summary"] = _summary_of(spec, proj["design"], proj["routing"], proj["drc"], proj["timings"])
    proj["artifacts"] = _artifacts(pid)
    await asyncio.to_thread(_save_project, proj)
    return proj


@app.get("/api/studio/projects/{pid}")
def studio_get_project(pid: str) -> dict[str, Any]:
    proj = _require_project(pid)
    proj["artifacts"] = _artifacts(pid)
    return proj


@app.delete("/api/studio/projects/{pid}")
def studio_delete_project(pid: str) -> dict[str, Any]:
    _require_board_creation_key()
    path = _run_path(pid)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"项目不存在：{pid}")
    path.unlink()
    return {"ok": True, "deleted": pid}


@app.post("/api/studio/projects/{pid}/reroute")
async def studio_reroute(pid: str, body: RerouteBody) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    applied = _apply_overrides(
        proj["spec"], strategy=body.strategy, chamfer=body.chamfer, layers=body.layers,
        signal_width_mm=body.signal_width_mm, power_width_mm=body.power_width_mm, min_clearance_mm=body.min_clearance_mm,
        via_cost=body.via_cost, post_optimize=body.post_optimize,
    )
    if applied:
        proj["spec"]["notes"] = list(proj["spec"].get("notes") or []) + ["重新布线覆盖：" + " · ".join(applied)]
    only = body.only_orders if body.only_orders is not None else None
    await asyncio.to_thread(_run_reroute, proj, only)
    await asyncio.to_thread(_save_project, proj)
    proj["artifacts"] = _artifacts(pid)
    proj["applied"] = applied
    return proj


@app.get("/api/studio/projects/{pid}/pins")
def studio_project_pins(pid: str) -> dict[str, Any]:
    proj = _require_project(pid)
    table = pin_edit.pin_table(proj["design"])
    return {
        "project_id": pid,
        "revision": proj.get("revision"),
        "components": table["components"],
        "nets": table["nets"],
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }


@app.post("/api/studio/projects/{pid}/pins")
async def studio_project_edit_pins(pid: str, body: PinEditBody) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    edits = [e.model_dump(exclude_none=True) for e in body.edits]
    result = pin_edit.apply_pin_edits(proj["design"], proj["spec"], edits)
    if not result["changed"]:
        out = dict(proj)
        out["pin_edit_result"] = result
        return out

    proj.setdefault("spec", {})
    applied_spec = _apply_overrides(proj["spec"], strategy=body.strategy, chamfer=body.chamfer)
    detail = "；".join(result["applied"][:4]) + ("…" if len(result["applied"]) > 4 else "")
    if body.reroute:
        log = list(proj.get("log") or [])
        log.append({
            "step": "pin_edit", "label": "编辑引脚 / 封装 → 重建网表与几何",
            "status": "done", "ms": 0,
            "detail": f"应用 {len(result['applied'])} 处引脚修改：{detail} · 剩余 {result['nets']} 个网络",
        })
        proj["log"] = log
        await asyncio.to_thread(_run_reroute, proj, None)
    else:
        t0 = time.perf_counter()
        spec = proj["spec"]
        design = proj["design"]
        old_routing = proj.get("routing")
        drc_res = await asyncio.to_thread(drc.run_drc, design, old_routing, spec)
        scene = await asyncio.to_thread(model3d.build_scene, design, old_routing or {}, spec)
        timings = dict(proj.get("timings") or {})
        timings["pin_edit_drc_scene_ms"] = _ms(t0)
        stale_msg = "未重新布线：现有走线/过孔仍是旧连接（DRC 已按当前网表重新核算连通性），3D 场景已同步新焊盘位置，请重新布线更新铜皮"
        result["warnings"] = list(result.get("warnings") or []) + [stale_msg]
        log = list(proj.get("log") or [])
        log.append({
            "step": "pin_edit", "label": "编辑引脚 / 封装 → 重建网表 + 重新 DRC/3D（未重新布线）",
            "status": "warn", "ms": _ms(t0),
            "detail": f"应用 {len(result['applied'])} 处引脚修改：{detail} · 剩余 {result['nets']} 个网络 · DRC {drc_res['violation_count']} 项（含未布通）· 走线待重布",
        })
        proj["log"] = log
        proj["drc"] = drc_res
        proj["scene"] = scene
        proj["timings"] = timings
        proj["summary"] = _summary_of(spec, design, old_routing, drc_res, timings)
        proj["revision"] = int(proj.get("revision") or 1) + 1
    await asyncio.to_thread(_save_project, proj)
    proj["artifacts"] = _artifacts(pid)
    proj["pin_edit_result"] = result
    proj["applied_overrides"] = applied_spec
    return proj


@app.post("/api/studio/projects/{pid}/drc")
def studio_rerun_drc(pid: str) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    res = drc.run_drc(proj["design"], proj.get("routing"), proj["spec"])
    proj["drc"] = res
    proj["summary"] = _summary_of(proj["spec"], proj["design"], proj.get("routing"), res, proj.get("timings") or {})
    for entry in proj.get("log") or []:
        if entry.get("step") == "drc":
            geo = sum(v for k, v in (res.get("counts_by_rule") or {}).items() if k != "unrouted_connection")
            entry["status"] = "done" if res["clean"] else "warn"
            entry["detail"] = "0 违规 · 几何全通过" if res["clean"] else f"{res['violation_count']} 项待处理（几何违规 {geo} · 未布通 {res['counts_by_rule'].get('unrouted_connection', 0)}）"
    _save_project(proj)
    return {"drc": res, "summary": proj["summary"]}


# ---------------------------------------------------------------------------
# PCB video (rendered locally from the project's own scene data)
# ---------------------------------------------------------------------------


@app.post("/api/studio/projects/{pid}/video")
async def studio_render_video(pid: str, body: VideoBody) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _require_project(pid)
    try:
        info = await asyncio.to_thread(
            pcb_video.render_video, proj,
            style=body.style, seconds=body.seconds, fps=body.fps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"视频生成失败：{type(exc).__name__}: {exc}") from exc
    info["download"] = f"/api/studio/projects/{pid}/download/video-{body.style}"
    info["project_id"] = pid
    return info


@app.get("/api/studio/projects/{pid}/videos")
def studio_list_videos(pid: str) -> dict[str, Any]:
    _require_project(pid)
    vdir = Path(__file__).resolve().parent / "data" / "studio" / "videos"
    styles = ("assembly", "orbit", "inspect")
    items = []
    for style in styles:
        path = vdir / f"{pid}_{style}.mp4"
        if path.is_file():
            items.append({
                "style": style, "name": path.name, "bytes": path.stat().st_size,
                "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
                "download": f"/api/studio/projects/{pid}/download/video-{style}",
            })
    return {"items": items, "styles": list(styles)}


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------


def _download_payload(proj: dict[str, Any], kind: str) -> tuple[bytes, str, str]:
    """Return (content, media_type, filename)."""
    pid = proj["id"]
    prompt = proj["prompt"]
    spec = proj["spec"]
    design = proj["design"]
    routing = proj.get("routing") or {}
    title = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", str(spec.get("title") or "pcb"))[:32] or "pcb"
    if kind == "scene.json":
        scene = proj.get("scene") or model3d.build_scene(design, routing, spec)
        return json.dumps(scene, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", f"{pid}_scene.json"
    if kind == "model.stl":
        mesh = model3d.build_mesh(design, routing, spec)
        return model3d.to_stl_bytes(mesh), "model/stl", f"{pid}_{title}.stl"
    if kind == "model.obj":
        mesh = model3d.build_mesh(design, routing, spec)
        return model3d.to_obj_text(mesh).encode("utf-8"), "text/plain; charset=utf-8", f"{pid}_{title}.obj"
    if kind == "gerber.zip":
        return exporters.gerber_zip(pid, prompt, spec, design, routing), "application/zip", f"{pid}_{title}_gerber.zip"
    if kind == "bom.csv":
        return ("\ufeff" + exporters.bom_csv(design)).encode("utf-8"), "text/csv; charset=utf-8", f"{pid}_BOM.csv"
    if kind == "cpl.csv":
        return ("\ufeff" + exporters.cpl_csv(design)).encode("utf-8"), "text/csv; charset=utf-8", f"{pid}_CPL.csv"
    if kind == "netlist.csv":
        return ("\ufeff" + exporters.netlist_csv(design, routing)).encode("utf-8"), "text/csv; charset=utf-8", f"{pid}_Netlist.csv"
    if kind == "traces.json":
        return exporters.traces_json(routing).encode("utf-8"), "application/json; charset=utf-8", f"{pid}_traces.json"
    if kind == "design.json":
        return json.dumps(design, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", f"{pid}_design.json"
    if kind == "schematic.json":
        sch = {
            "project": spec.get("title"),
            "components": [
                {"ref": c["ref"], "value": c.get("value"), "mpn": c.get("mpn"), "lcsc": c.get("part_code"), "footprint": c.get("footprint_name")}
                for c in design.get("components") or [] if c.get("role") != "hole"
            ],
            "nets": [
                {"name": n["name"], "class": n.get("class"), "pins": [f"{p['ref']}.{p['pad']}" for p in n["pins"]]}
                for n in design.get("nets") or []
            ],
            "attribution": jlc_library.JLC_ATTRIBUTION,
        }
        return json.dumps(sch, ensure_ascii=False, indent=1).encode("utf-8"), "application/json; charset=utf-8", f"{pid}_schematic.json"
    if kind == "manifest.json":
        data = json.loads(exporters.manifest_json(pid, prompt, spec, design, routing, proj.get("drc"), proj.get("scene")))
        return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), "application/json; charset=utf-8", f"{pid}_manifest.json"
    if kind.startswith("video-"):
        style = kind.split("-", 1)[1]
        vdir = Path(__file__).resolve().parent / "data" / "studio" / "videos"
        vpath = vdir / f"{pid}_{style}.mp4"
        if not vpath.is_file():
            raise HTTPException(status_code=404, detail=f"尚未生成该视频：{style}")
        return vpath.read_bytes(), "video/mp4", f"{pid}_{style}.mp4"
    raise HTTPException(status_code=404, detail=f"未知下载类型：{kind}")


@app.get("/api/studio/projects/{pid}/download/{kind}")
def studio_download(pid: str, kind: str) -> Response:
    _require_board_creation_key()
    proj = _require_project(pid)
    content, media, filename = _download_payload(proj, kind)
    ascii_name = filename.encode("ascii", errors="ignore").decode("ascii") or f"{pid}.{kind.split('.')[-1]}"
    headers = {"Content-Disposition": f"attachment; filename=\"{ascii_name}\""}
    return Response(content=content, media_type=media, headers=headers)


# ---------------------------------------------------------------------------
# 嘉立创 CLI bridge + local project package
# ---------------------------------------------------------------------------


@app.get("/api/studio/cli/status")
def studio_cli_status() -> dict[str, Any]:
    return jlc_cli.cli_status()


@app.get("/api/studio/cli/config")
def studio_cli_get_config() -> dict[str, Any]:
    cfg = jlc_cli.load_config()
    return {
        "executable": cfg.get("executable", ""),
        "app_id": cfg.get("app_id", ""),
        "app_key_set": bool(cfg.get("app_key")),
        "timeout_s": cfg.get("timeout_s", 120),
        "templates": cfg.get("templates") or {},
        "config_path": str(jlc_cli.config_path()),
        "status": jlc_cli.cli_status(),
    }


@app.post("/api/studio/cli/config")
def studio_cli_set_config(body: CliConfigBody) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    for k in ("executable", "app_id", "app_key"):
        v = getattr(body, k)
        if v is not None:
            patch[k] = v.strip()
    if body.timeout_s is not None:
        patch["timeout_s"] = max(5.0, min(600.0, float(body.timeout_s)))
    if body.templates:
        cleaned = {k: [str(x) for x in v] for k, v in body.templates.items() if k in jlc_cli.DEFAULT_TEMPLATES and isinstance(v, list) and v}
        if cleaned:
            patch["templates"] = cleaned
    # An empty app_key means "clear"; keep previous value when the field is omitted (None).
    if "app_key" in patch and patch["app_key"] == "":
        pass
    jlc_cli.save_config(patch)
    return studio_cli_get_config()


@app.get("/api/studio/projects/{pid}/commands")
def studio_project_commands(pid: str) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    status = jlc_cli.cli_status()
    pkg = jlc_cli.package_dir(pid)
    binary = status["binary"] if status["detected"] else "jlc-cli"
    cmds = jlc_cli.build_commands(pid, proj["spec"], pkg_dir=pkg if pkg.exists() else None, binary=binary)
    return {
        "project_id": pid,
        "commands": cmds,
        "cli_status": status,
        "package_dir": str(pkg),
        "has_package": bool(proj.get("package")),
        "import_steps": (proj.get("package") or {}).get("import_steps") or [
            "打开嘉立创EDA专业版（https://lceda.cn/ 或客户端）",
            "新建工程或使用「文件 → 导入 → 嘉立创EDA(专业版)」导入 schematic.json / Netlist.csv",
            "在 PCB 中导入 Netlist.csv（或直接放置元件），元件料号已带立创商城 C 号，可直接搜索调用官方封装",
            "「文件 → 导入 → Gerber」导入 gerber.zip 可对照布线；BOM.csv 可直接用于嘉立创 SMT 贴片下单",
            "如需 CLI 自动化：安装/配置嘉立创 CLI 后运行 jlc_create_project.bat / .sh",
        ],
    }


@app.post("/api/studio/projects/{pid}/package")
def studio_make_package(pid: str) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    spec = proj["spec"]
    design = proj["design"]
    routing = proj.get("routing") or {}
    gz = exporters.gerber_zip(pid, proj["prompt"], spec, design, routing)
    mesh = model3d.build_mesh(design, routing, spec)
    stl = model3d.to_stl_bytes(mesh)
    res = jlc_cli.write_project_package(pid, proj["prompt"], spec, design, routing, gz, stl, proj.get("drc"))
    pkg_info = {**res, "created_at": _now()}
    proj["package"] = pkg_info
    _save_project(proj)
    return pkg_info


@app.get("/api/studio/projects/{pid}/package/file/{name}")
def studio_package_file(pid: str, name: str) -> FileResponse:
    _require_board_creation_key()
    proj = _load_project(pid)
    pkg = proj.get("package")
    if not pkg:
        raise HTTPException(status_code=404, detail="尚未生成工程包，请先点击「生成嘉立创工程包」")
    allowed = {str(f.get("name")): str(f.get("path")) for f in pkg.get("files") or []}
    if name not in allowed:
        raise HTTPException(status_code=404, detail=f"工程包中没有文件：{name}")
    p = Path(allowed[name])
    if not p.is_file():
        raise HTTPException(status_code=404, detail="工程包文件已被移动或删除，请重新生成工程包")
    return FileResponse(path=str(p), filename=name)


@app.post("/api/studio/projects/{pid}/cli/{action}")
def studio_run_cli(pid: str, action: str) -> dict[str, Any]:
    _require_board_creation_key()
    if action not in CLI_ACTIONS:
        raise HTTPException(status_code=400, detail=f"未知 CLI 动作：{action}（可选 {', '.join(CLI_ACTIONS)}）")
    proj = _load_project(pid)
    pkg = jlc_cli.package_dir(pid)
    pkg_dir = pkg if pkg.exists() else None
    res = jlc_cli.run_action(pid, proj["spec"], action, pkg_dir=pkg_dir)
    proj["last_cli"] = {"action": action, "at": _now(), "result": res}
    _save_project(proj)
    return res


# ---------------------------------------------------------------------------
# Library mirror (嘉立创EDA / EasyEDA official component library)
# ---------------------------------------------------------------------------


@app.get("/api/studio/library/stats")
def studio_library_stats() -> dict[str, Any]:
    return jlc_library.library_stats()


@app.get("/api/studio/library/parts")
def studio_library_parts(
    q: str = "",
    category: str = "",
    jlc_class: str = "",
    footprint_source: str = "",
    in_stock: bool = False,
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(24, ge=1, le=100),
    sort: str = "stock",
) -> dict[str, Any]:
    return jlc_library.list_parts(
        q=q, category=category, jlc_class=jlc_class, footprint_source=footprint_source,
        in_stock=in_stock, page=page, page_size=page_size, sort=sort,
    )


@app.get("/api/studio/library/parts/{code}")
def studio_library_part(code: str) -> dict[str, Any]:
    if not _CODE_RE.match(code or ""):
        raise HTTPException(status_code=400, detail="料号格式非法")
    part = jlc_library.get_part(code)
    if not part:
        raise HTTPException(status_code=404, detail=f"元件库中没有料号 {code}")
    return part


@app.post("/api/studio/library/sync")
async def studio_library_sync(body: LibrarySyncBody) -> dict[str, Any]:
    _require_board_creation_key()
    keyword = body.keyword.strip()
    try:
        res = await asyncio.to_thread(
            jlc_library.sync_keyword, keyword, page=body.page, page_size=body.page_size, max_parts=body.max_parts,
            library_type=body.library_type, fetch_detail=body.fetch_detail,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False, "keyword": keyword, "error": f"{type(exc).__name__}: {exc}"[:240],
            "added": 0, "updated": 0, "failed": 0, "items": [], "total_in_db": jlc_library.library_stats()["total"],
            "attribution": jlc_library.JLC_ATTRIBUTION,
        }
    return {"ok": True, **res}


@app.get("/api/studio/library/presets")
def studio_library_presets() -> dict[str, Any]:
    return jlc_library.list_sync_presets()


@app.post("/api/studio/library/sync-batch")
def studio_library_sync_batch(body: LibraryBatchSyncBody) -> dict[str, Any]:
    _require_board_creation_key()
    keywords, unknown = jlc_library.resolve_sync_keywords(
        body.preset_ids, body.keywords, all_presets=body.all_presets,
    )
    if not keywords:
        raise HTTPException(status_code=422, detail="没有可同步的关键词：请选择品类预设或输入关键词")
    if len(keywords) > 400:
        keywords = keywords[:400]
    params = {
        "pages": body.pages, "page_size": body.page_size, "max_parts": body.max_parts,
        "library_type": body.library_type, "fetch_detail": body.fetch_detail,
        "force_refresh": body.force_refresh, "delay_s": body.delay_s, "detail_delay_s": body.detail_delay_s,
    }
    job = jlc_library.create_job("batch", keywords, params)
    thread = threading.Thread(
        target=jlc_library.run_sync_job, args=(job["id"],), daemon=True, name=f"jlc-sync-{job['id']}",
    )
    thread.start()
    return {
        "ok": True, "job": jlc_library.get_job(job["id"]) or job, "unknown_presets": unknown,
        "keyword_count": len(keywords), "attribution": jlc_library.JLC_ATTRIBUTION,
    }


@app.get("/api/studio/library/catalog-status")
def studio_library_catalog_status() -> dict[str, Any]:
    return jlc_library.catalog_status()


@app.post("/api/studio/library/enumerate")
def studio_library_enumerate(body: LibraryEnumerateBody) -> dict[str, Any]:
    _require_board_creation_key()
    if body.scope == "catalog":
        keywords = [""]
    elif body.scope == "presets":
        keywords, _ = jlc_library.resolve_sync_keywords(body.preset_ids, None, all_presets=not body.preset_ids)
        if not keywords:
            raise HTTPException(status_code=422, detail="没有可枚举的品类预设")
    else:
        keywords = [k.strip() for k in (body.keywords or []) if k.strip()]
        if not keywords:
            raise HTTPException(status_code=422, detail="请至少输入一个关键词")
    keywords = keywords[:400]
    params = {
        "pages": body.pages, "page_size": body.page_size, "fetch_detail": body.fetch_detail,
        "detail_budget": body.detail_budget, "delay_s": body.delay_s,
        "detail_delay_s": body.detail_delay_s, "force_refresh": body.force_refresh,
        "reset_cursor": body.reset_cursor,
    }
    job = jlc_library.create_job("enumerate", keywords, params)
    # create_job derives total_steps from pages for the one-keyword catalog mode;
    # for multiple keywords it would be len(keywords)*pages, so correct it here.
    if len(keywords) > 1:
        jlc_library._update_job(job["id"], total_steps=body.pages)
    thread = threading.Thread(
        target=jlc_library.run_sync_job, args=(job["id"],), daemon=True, name=f"jlc-enum-{job['id']}",
    )
    thread.start()
    return {
        "ok": True, "job": jlc_library.get_job(job["id"]) or job,
        "keyword_count": len(keywords), "scope": body.scope,
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }


@app.get("/api/studio/library/jobs")
def studio_library_jobs(limit: int = Query(8, ge=1, le=30)) -> dict[str, Any]:
    return {"items": jlc_library.list_jobs(limit), "attribution": jlc_library.JLC_ATTRIBUTION}


@app.get("/api/studio/library/jobs/{job_id}")
def studio_library_job(job_id: str) -> dict[str, Any]:
    if not _CODE_RE.match(job_id or ""):
        raise HTTPException(status_code=400, detail="任务 ID 格式非法")
    job = jlc_library.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"同步任务不存在：{job_id}")
    return job


@app.post("/api/studio/library/jobs/{job_id}/cancel")
def studio_library_job_cancel(job_id: str) -> dict[str, Any]:
    _require_board_creation_key()
    if not _CODE_RE.match(job_id or ""):
        raise HTTPException(status_code=400, detail="任务 ID 格式非法")
    job = jlc_library.request_cancel_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"同步任务不存在：{job_id}")
    return {"ok": True, "job": job}


@app.put("/api/studio/library/parts/{code}/pins")
def studio_library_part_pins(code: str, body: LibraryPinsBody) -> dict[str, Any]:
    _require_board_creation_key()
    if not _CODE_RE.match(code or ""):
        raise HTTPException(status_code=400, detail="料号格式非法")
    try:
        part = jlc_library.update_part_pins(code, body.pins, reset=body.reset)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"元件库中没有料号 {code}")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return part


@app.get("/api/studio/library/export")
def studio_library_export(fmt: str = Query("json", pattern="^(json|csv)$")) -> Response:
    _require_board_creation_key()
    content, media = jlc_library.export_library(fmt)
    headers = {"Content-Disposition": f'attachment; filename="jlc_library_mirror.{fmt}"'}
    return Response(content=content, media_type=media, headers=headers)


@app.get("/api/studio/library/sync-log")
def studio_library_sync_log(limit: int = Query(12, ge=1, le=100)) -> dict[str, Any]:
    return {"items": jlc_library.recent_sync_log(limit), "attribution": jlc_library.JLC_ATTRIBUTION}


# ---------------------------------------------------------------------------
# Custom footprints & batch pin-map editing
# ---------------------------------------------------------------------------


class FootprintSaveBody(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    footprint: dict[str, Any]
    overwrite: bool = True
    description: str | None = None


class FootprintTemplateBody(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    name: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    save: bool = False
    overwrite: bool = True


class FootprintExportBody(BaseModel):
    format: Literal["kicad", "json"] = "kicad"
    name: str | None = None
    footprint: dict[str, Any] | None = None


class FootprintImportBody(BaseModel):
    format: Literal["kicad", "json"] = "kicad"
    text: str | None = None
    name: str | None = None
    footprint: dict[str, Any] | None = None
    save: bool = True
    overwrite: bool = True


class ApplyFootprintBody(BaseModel):
    ref: str = Field(min_length=1, max_length=24)
    name: str | None = None
    footprint: dict[str, Any] | None = None
    reroute: bool = True
    strategy: Literal["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"] | None = None
    chamfer: bool | None = None


class PinMapImportBody(BaseModel):
    items: Any
    mode: Literal["move", "strict"] = "move"
    reroute: bool = True
    strategy: Literal["fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid"] | None = None
    chamfer: bool | None = None


@app.get("/api/studio/footprints")
def studio_list_footprints() -> dict[str, Any]:
    """List saved custom footprints plus parametric and builtin template metadata (open read-only)."""
    return {
        "custom": custom_footprints.list_footprints(),
        "templates": custom_footprints.list_templates(),
        "shapes": ["rect", "oval", "ellipse", "roundrect", "circle"],
        "layers": ["top", "bottom", "multi"],
    }


@app.get("/api/studio/footprints/{name}")
def studio_get_footprint(name: str) -> dict[str, Any]:
    fp = custom_footprints.get_footprint(name)
    if fp is None:
        raise HTTPException(status_code=404, detail=f"自定义封装不存在：{name}")
    return {"name": name, "footprint": fp, "kicad": custom_footprints.export_kicad(fp)}


@app.post("/api/studio/footprints")
def studio_save_footprint(body: FootprintSaveBody) -> dict[str, Any]:
    _require_board_creation_key()
    try:
        fp = custom_footprints.save_footprint(body.name, body.footprint, overwrite=body.overwrite, description=body.description or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "name": fp["name"], "pad_count": len(fp["pads"]), "footprint": fp}


@app.put("/api/studio/footprints/{name}")
def studio_update_footprint(name: str, body: FootprintSaveBody) -> dict[str, Any]:
    _require_board_creation_key()
    try:
        fp = custom_footprints.save_footprint(name, body.footprint, overwrite=True, description=body.description or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "name": fp["name"], "pad_count": len(fp["pads"]), "footprint": fp}


@app.delete("/api/studio/footprints/{name}")
def studio_delete_footprint(name: str) -> dict[str, Any]:
    _require_board_creation_key()
    ok = custom_footprints.delete_footprint(name)
    if not ok:
        raise HTTPException(status_code=404, detail=f"自定义封装不存在：{name}")
    return {"ok": True, "deleted": name}


@app.post("/api/studio/footprints/template")
def studio_footprint_from_template(body: FootprintTemplateBody) -> dict[str, Any]:
    _require_board_creation_key()
    try:
        fp = custom_footprints.generate_template(body.kind, name=body.name, **(body.params or {}))
        if body.save:
            custom_footprints.save_footprint(fp["name"], fp, overwrite=body.overwrite)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "saved": bool(body.save), "footprint": fp, "kicad": custom_footprints.export_kicad(fp)}


@app.post("/api/studio/footprints/export")
def studio_export_footprint(body: FootprintExportBody) -> dict[str, Any]:
    _require_board_creation_key()
    fp = body.footprint
    if fp is None and body.name:
        fp = custom_footprints.get_footprint(body.name)
    if fp is None:
        raise HTTPException(status_code=404, detail="未找到要导出的封装，请提供 name 或 footprint")
    try:
        if body.format == "json":
            return {"format": "json", "filename": f"{fp.get('name', 'footprint')}.json", "content": json.dumps(custom_footprints.validate_footprint(fp), ensure_ascii=False, indent=2)}
        return {"format": "kicad", "filename": f"{fp.get('name', 'footprint')}.kicad_mod", "content": custom_footprints.export_kicad(fp)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/studio/footprints/import")
def studio_import_footprint(body: FootprintImportBody) -> dict[str, Any]:
    _require_board_creation_key()
    try:
        if body.footprint is not None:
            raw = body.footprint
            if body.name:
                raw = {**raw, "name": body.name}
            fp = custom_footprints.validate_footprint(raw)
        elif body.text is not None:
            if body.format == "json":
                fp = custom_footprints.validate_footprint(json.loads(body.text), name=body.name)
            else:
                fp = custom_footprints.import_kicad(body.text, name=body.name)
        else:
            raise ValueError("请提供 text（KiCad/JSON 文本）或 footprint 对象")
        if body.save:
            custom_footprints.save_footprint(fp["name"], fp, overwrite=body.overwrite)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"封装导入失败：{exc}") from exc
    return {"ok": True, "saved": bool(body.save), "name": fp["name"], "pad_count": len(fp["pads"]), "footprint": fp}


async def _commit_design_mutation(proj: dict[str, Any], result: dict[str, Any], *, label: str, reroute: bool, strategy: str | None = None, chamfer: bool | None = None) -> dict[str, Any]:
    if not result.get("changed"):
        out = dict(proj)
        out["pin_edit_result"] = result
        out["footprint_result"] = result.get("footprint_result")
        return out
    pid = proj["id"]
    _apply_overrides(proj.setdefault("spec", {}), strategy=strategy, chamfer=chamfer)
    detail = "；".join(result.get("applied") or result.get("warnings") or [])[:240]
    if reroute:
        log = list(proj.get("log") or [])
        log.append({
            "step": "pin_edit", "label": label, "status": "done", "ms": 0,
            "detail": f"{detail} · 剩余 {result.get('nets', 0)} 个网络",
        })
        proj["log"] = log
        await asyncio.to_thread(_run_reroute, proj, None)
    else:
        t0 = time.perf_counter()
        spec, design, old_routing = proj["spec"], proj["design"], proj.get("routing")
        drc_res = await asyncio.to_thread(drc.run_drc, design, old_routing, spec)
        scene = await asyncio.to_thread(model3d.build_scene, design, old_routing or {}, spec)
        timings = dict(proj.get("timings") or {})
        timings["pin_edit_drc_scene_ms"] = _ms(t0)
        result["warnings"] = list(result.get("warnings") or []) + ["未重新布线：现有走线/过孔仍是旧连接，请重新布线更新铜皮"]
        log = list(proj.get("log") or [])
        log.append({
            "step": "pin_edit", "label": label + "（未重新布线）", "status": "warn", "ms": _ms(t0),
            "detail": f"{detail} · DRC {drc_res['violation_count']} 项",
        })
        proj["log"] = log
        proj["drc"] = drc_res
        proj["scene"] = scene
        proj["timings"] = timings
        proj["summary"] = _summary_of(spec, design, old_routing, drc_res, timings)
        proj["revision"] = int(proj.get("revision") or 1) + 1
    await asyncio.to_thread(_save_project, proj)
    proj["artifacts"] = _artifacts(pid)
    proj["pin_edit_result"] = {k: v for k, v in result.items() if k != "footprint_result"}
    return proj


@app.post("/api/studio/projects/{pid}/footprint")
async def studio_project_apply_footprint(pid: str, body: ApplyFootprintBody) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    fp = body.footprint
    if fp is None and body.name:
        fp = custom_footprints.get_footprint(body.name)
    if fp is None:
        raise HTTPException(status_code=404, detail="未找到封装：请提供已保存的封装 name 或内联 footprint 对象")
    design = proj["design"]
    try:
        res = custom_footprints.apply_custom_footprint(design, body.ref, fp)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = dict(res)
    result["applied"] = res.get("warnings")[:1] or [f"{body.ref} 应用封装 {res['footprint']}"]
    result["footprint_result"] = res
    out = await _commit_design_mutation(proj, result, label="应用自定义封装 → 重建几何与网络映射", reroute=body.reroute, strategy=body.strategy, chamfer=body.chamfer)
    out["footprint_result"] = res
    return out


@app.post("/api/studio/projects/{pid}/pin-map")
async def studio_project_import_pin_map(pid: str, body: PinMapImportBody) -> dict[str, Any]:
    _require_board_creation_key()
    proj = _load_project(pid)
    try:
        result = custom_footprints.import_pin_map(proj["design"], proj["spec"], body.items, mode=body.mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    out = await _commit_design_mutation(proj, result, label="批量导入引脚映射表 → 更新网络与引脚名", reroute=body.reroute, strategy=body.strategy, chamfer=body.chamfer)
    out["pin_map_result"] = {k: result[k] for k in ("imported", "skipped", "mode", "changed", "warnings", "applied") if k in result}
    return out


# ---------------------------------------------------------------------------
# Static frontend (frontend/dist -> /studio)
# ---------------------------------------------------------------------------

_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if (_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_DIST / "assets")), name="studio-assets")


def _index_html() -> str:
    index = _DIST / "index.html"
    if index.is_file():
        return index.read_text(encoding="utf-8")
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>Hardware Agent Studio</title></head>"
        "<body style='font-family:monospace;padding:40px;background:#efece4;color:#1d1c19'>"
        "<h1>Hardware Agent Studio API 已运行</h1>"
        "<p>前端尚未构建：请在 frontend/ 下执行 <code>npm run build</code>，或用 Vite 开发服务访问 <code>/studio</code>。</p>"
        "<p>API 文档：<a href='/docs'>/docs</a> · 健康检查：<a href='/api/studio/health'>/api/studio/health</a></p>"
        "</body></html>"
    )


@app.get("/", include_in_schema=False)
@app.get("/workflows", include_in_schema=False)
@app.get("/workflows/{rest:path}", include_in_schema=False)
@app.get("/opencode", include_in_schema=False)
@app.get("/opencode/{rest:path}", include_in_schema=False)
def opencode_spa(rest: str = "") -> HTMLResponse:
    return HTMLResponse(_index_html())


@app.get("/studio", include_in_schema=False)
@app.get("/studio/{rest:path}", include_in_schema=False)
def studio_spa(rest: str = "") -> HTMLResponse:
    return HTMLResponse(_index_html())


@app.get("/wb", include_in_schema=False)
@app.get("/wb/{rest:path}", include_in_schema=False)
def workbench_spa(rest: str = "") -> HTMLResponse:
    return HTMLResponse(_index_html())


@app.get("/lab", include_in_schema=False)
@app.get("/lab/{rest:path}", include_in_schema=False)
def lab_spa(rest: str = "") -> HTMLResponse:
    return HTMLResponse(_index_html())


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    icon = _DIST / "favicon.ico"
    if icon.is_file():
        return FileResponse(icon)
    return Response(status_code=204)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("studio_server:app", host="127.0.0.1", port=8010, reload=False)
