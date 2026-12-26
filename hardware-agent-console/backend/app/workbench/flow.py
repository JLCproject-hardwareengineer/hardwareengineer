"""PCB pipeline wrapper and the step-by-step flow state machine.

A *flow* is a sequence of independent screens: 需求解析 → 资料研究 → 原理图/BOM →
自动布线 → DRC → 立创元件匹配 → 导出 → 完成.  Each call to :func:`advance_flow`
executes exactly one step; the GUI/CLI shows the step's screen and jumps to the
next screen when the step completes.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import catalog as cat
from . import store

STRATEGIES = ("fast", "balanced", "quality", "dense", "lowvia", "length", "extreme", "power", "manhattan", "lowbend", "negotiated", "evolution", "tabu", "aco", "rl", "ils", "swarm", "beam", "hybrid")

STEP_DEFS: list[dict[str, str]] = [
    {"id": "spec", "title": "需求解析", "subtitle": "自然语言 → 结构化硬件规格"},
    {"id": "research", "title": "资料研究", "subtitle": "联网检索数据手册与参考设计"},
    {"id": "design", "title": "原理图与 BOM", "subtitle": "生成网表、封装、布局与物料清单"},
    {"id": "route", "title": "自动布线", "subtitle": "2/4/6/8 层加权/转向 A* + 协商拥塞 + 退火/进化/禁忌/蚁群/强化学习/ILS/PSO/束搜索排序"},
    {"id": "drc", "title": "设计规则检查", "subtitle": "间距 / 线宽 / 过孔 / 连通性"},
    {"id": "bom", "title": "立创元件匹配", "subtitle": "BOM 行匹配立创料号、库存与价格"},
    {"id": "export", "title": "导出制造文件", "subtitle": "Gerber / STL / BOM / CPL / 网表"},
    {"id": "done", "title": "完成", "subtitle": "项目已保存，可继续编辑或导出"},
]


def _studio():
    from app.studio import autorouter, design, drc, exporters, model3d, prompt_parser
    return prompt_parser, design, autorouter, drc, exporters, model3d


def _apply_spec_options(spec: dict[str, Any], strategy: str | None, chamfer: bool | None) -> None:
    if strategy in STRATEGIES:
        spec["route_strategy"] = strategy
    if chamfer is not None:
        spec["chamfer"] = bool(chamfer)
    spec.setdefault("route_strategy", "balanced")
    spec.setdefault("chamfer", True)


def _summary(spec: dict[str, Any], design: dict[str, Any], routing: dict[str, Any] | None, drc_res: dict[str, Any] | None,
             timings: dict[str, Any]) -> dict[str, Any]:
    rs = (routing or {}).get("summary") or {}
    total = int(rs.get("total_connections") or 0)
    routed = int(rs.get("routed_connections") or 0)
    geo = 0
    if drc_res:
        geo = sum(v for k, v in (drc_res.get("counts_by_rule") or {}).items() if k != "unrouted_connection")
    bom = design.get("bom") or {}
    return {
        "title": spec.get("title") or "PCB 工程",
        "prompt": spec.get("prompt") or "",
        "mcu": spec.get("mcu"),
        "size": f"{float(spec.get('actual_width_mm') or spec.get('width_mm') or 0):g}×{float(spec.get('actual_height_mm') or spec.get('height_mm') or 0):g}mm",
        "width_mm": float(spec.get("actual_width_mm") or spec.get("width_mm") or 0),
        "height_mm": float(spec.get("actual_height_mm") or spec.get("height_mm") or 0),
        "layers": int(spec.get("layers") or 2),
        "thickness_mm": float(spec.get("thickness_mm") or 1.6),
        "solder_mask_color": spec.get("solder_mask_color") or "绿色",
        "solder_mask_hex": spec.get("solder_mask_hex") or "#1f6b43",
        "surface_finish": spec.get("surface_finish") or "HASL",
        "components": len(design.get("components") or []),
        "nets": len(design.get("nets") or []),
        "bom_lines": bom.get("line_count", 0),
        "total_cost": bom.get("total_cost", 0),
        "routed": routed,
        "total_connections": total,
        "routed_pct": round(100.0 * routed / total, 1) if total else 0.0,
        "unrouted": int(rs.get("unrouted_connections") or 0),
        "vias": int(rs.get("via_count") or 0),
        "wire_length_mm": float(rs.get("wire_length_mm") or 0),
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
        "drc_clean": bool(drc_res and drc_res.get("clean")),
        "drc_violations": int((drc_res or {}).get("violation_count") or 0),
        "drc_geometry_violations": geo,
        "timings": timings,
    }


def _compact_components(design: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in design.get("components") or []:
        out.append({
            "ref": c.get("ref"), "name": c.get("name") or c.get("value") or c.get("mpn") or "",
            "value": c.get("value") or "", "mpn": c.get("mpn") or "", "package": c.get("package") or "",
            "role": c.get("role") or c.get("kind") or "", "lcsc": c.get("lcsc") or c.get("supplier_code") or "",
        })
    return out


def run_pipeline(prompt: str, *, strategy: str = "balanced", chamfer: bool | None = True,
                 spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Synchronous full pipeline: parse → design → route → DRC → 3D scene.

    Board creation is strictly gated: an API key must be configured first.
    """
    from . import agent_config
    agent_config.require_agent_api_key()
    prompt_parser, design_mod, autorouter, drc_mod, _exporters, model3d = _studio()
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    t0 = time.perf_counter()
    timings: dict[str, Any] = {}
    if spec is None:
        t = time.perf_counter()
        spec = prompt_parser.parse_prompt_local(prompt)
        timings["parse_ms"] = round((time.perf_counter() - t) * 1000)
    _apply_spec_options(spec, strategy, chamfer)

    t = time.perf_counter()
    design = design_mod.build_design(spec)
    timings["design_ms"] = round((time.perf_counter() - t) * 1000)

    t = time.perf_counter()
    routing = autorouter.route_board(design, spec)
    timings["route_ms"] = round((time.perf_counter() - t) * 1000)

    t = time.perf_counter()
    drc_res = drc_mod.run_drc(design, routing, spec)
    timings["drc_ms"] = round((time.perf_counter() - t) * 1000)

    t = time.perf_counter()
    scene = model3d.build_scene(design, routing, spec)
    timings["scene_ms"] = round((time.perf_counter() - t) * 1000)
    timings["total_ms"] = round((time.perf_counter() - t0) * 1000)

    summary = _summary(spec, design, routing, drc_res, timings)
    rs = routing.get("summary") or {}
    return {
        "prompt": prompt,
        "spec": spec,
        "design": design,
        "routing": routing,
        "drc": drc_res,
        "scene": scene,
        "summary": summary,
        "components": _compact_components(design),
        "bom": design.get("bom") or {},
        "route": {k: rs.get(k) for k in ("routed_connections", "total_connections", "unrouted_connections", "via_count",
                                          "wire_length_mm", "strategy", "passes", "chamfer", "elapsed_ms",
                                          "algorithm", "optimizer", "bends", "order_search_steps", "blocker_ripups",
                                          "negotiation_rounds", "layers", "layer_lengths", "inner_length_mm", "stackup")},
        "drc_summary": {"clean": drc_res.get("clean"), "violation_count": drc_res.get("violation_count"),
                        "counts_by_rule": drc_res.get("counts_by_rule"), "checked": drc_res.get("checked"),
                        "violations": (drc_res.get("violations") or [])[:12]},
        "scene_summary": {"stats": (scene or {}).get("stats"), "board": (scene or {}).get("board")},
        "timings": timings,
    }


def create_flow(prompt: str, *, strategy: str = "balanced", chamfer: bool = True) -> dict[str, Any]:
    from . import agent_config
    agent_config.require_agent_api_key()
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())
    flow: dict[str, Any] = {
        "id": store.new_id("flow"),
        "prompt": prompt,
        "title": prompt[:40],
        "strategy": strategy if strategy in STRATEGIES else "balanced",
        "chamfer": bool(chamfer),
        "status": "running",
        "current_step": 0,
        "total_steps": len(STEP_DEFS),
        "project_id": None,
        "created_at": now,
        "updated_at": now,
        "steps": [
            {"id": d["id"], "index": i, "title": d["title"], "subtitle": d["subtitle"], "status": "pending",
             "result": None, "error": "", "ms": 0}
            for i, d in enumerate(STEP_DEFS)
        ],
    }
    return store.save_flow(flow)


def _project_dir(pid: str) -> Path:
    d = cat.data_dir() / "projects" / pid / "files"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_or_create_project(flow: dict[str, Any]) -> dict[str, Any]:
    pid = flow.get("project_id")
    proj = store.get_project(pid) if pid else None
    if proj is None:
        pid = store.new_id("prj")
        flow["project_id"] = pid
        proj = {"id": pid, "prompt": flow["prompt"], "source": "workbench_flow", "revision": 1, "spec": None}
    return proj


def advance_flow(fid: str) -> dict[str, Any]:
    """Execute the flow's current step and persist.  Returns the updated flow."""
    from . import agent_config
    agent_config.require_agent_api_key()
    flow = store.get_flow(fid)
    if not flow:
        raise KeyError("flow not found")
    idx = int(flow.get("current_step") or 0)
    steps = flow["steps"]
    if idx >= len(steps):
        flow["status"] = "done"
        return store.save_flow(flow)
    step = steps[idx]
    if step["status"] == "done":
        return flow
    step["status"] = "running"
    started = time.perf_counter()
    try:
        result = _run_step(flow, step)
        step["result"] = result
        step["status"] = "done"
        step["ms"] = round((time.perf_counter() - started) * 1000)
        flow["current_step"] = idx + 1
        flow["status"] = "done" if idx + 1 >= len(steps) else "running"
    except Exception as exc:  # noqa: BLE001
        step["status"] = "error"
        step["error"] = f"{type(exc).__name__}: {exc}"
        step["ms"] = round((time.perf_counter() - started) * 1000)
        flow["status"] = "error"
    return store.save_flow(flow)


def run_flow_all(fid: str) -> dict[str, Any]:
    flow = store.get_flow(fid)
    if not flow:
        raise KeyError("flow not found")
    while flow.get("status") == "running" and int(flow.get("current_step") or 0) < len(flow["steps"]):
        flow = advance_flow(fid)
    return flow


def _run_step(flow: dict[str, Any], step: dict[str, Any]) -> dict[str, Any]:
    prompt_parser, design_mod, autorouter, drc_mod, exporters, model3d = _studio()
    sid = step["id"]
    proj = _load_or_create_project(flow)
    if sid == "spec":
        spec = prompt_parser.parse_prompt_local(flow["prompt"])
        _apply_spec_options(spec, flow.get("strategy"), flow.get("chamfer"))
        proj["spec"] = spec
        proj["title"] = spec.get("title") or flow["prompt"][:40]
        store.save_project(proj)
        flow["title"] = proj["title"]
        return {
            "title": spec.get("title"),
            "mcu": spec.get("mcu"),
            "layers": spec.get("layers"), "width_mm": spec.get("width_mm"), "height_mm": spec.get("height_mm"),
            "color": spec.get("solder_mask_color"), "surface_finish": spec.get("surface_finish"),
            "features": spec.get("features") or {},
            "notes": (spec.get("notes") or [])[:14],
            "warnings": (spec.get("warnings") or [])[:8],
            "route_strategy": spec.get("route_strategy"), "chamfer": spec.get("chamfer"),
        }
    if sid == "research":
        from . import web_search
        spec = proj.get("spec") or {}
        queries = []
        title = str(spec.get("title") or flow["prompt"])[:60]
        queries.append(f"{title} 参考设计 数据手册")
        mcu = spec.get("mcu")
        if mcu == "mcu_stm32":
            queries.append("STM32F103C8T6 datasheet 最小系统")
        elif mcu == "mcu_atmega":
            queries.append("ATmega328P-AU datasheet 最小系统")
        elif mcu == "mcu_esp32c3":
            queries.append("ESP32-C3-MINI-1 datasheet 最小系统")
        citations: list[dict[str, Any]] = []
        errors: list[str] = []
        for q in queries[:2]:
            res = web_search.search(q, limit=5)
            citations.extend(res["results"][:4])
            errors.extend(res["errors"])
        store_ = cat.get_store()
        mcu_query = {
            "mcu_atmega": "ATmega328P",
            "mcu_esp32c3": "ESP32-C3",
        }.get(str(spec.get("mcu")), "STM32F103C8T6")
        hits = store_.search(mcu_query, limit=3, sort="stock")
        return {
            "queries": queries,
            "citations": citations[:6],
            "search_urls": [web_search.search_url(q) for q in queries],
            "errors": errors,
            "key_parts": [{k: h.get(k) for k in ("code", "mpn", "brand", "package", "stock", "price")} for h in hits["items"]],
        }
    if sid == "design":
        spec = proj.get("spec") or prompt_parser.parse_prompt_local(flow["prompt"])
        design = design_mod.build_design(spec)
        proj.update({"spec": spec, "design": design, "revision": 1})
        store.save_project(proj)
        bom = design.get("bom") or {}
        return {
            "components": _compact_components(design),
            "nets": [{"name": n.get("name"), "pins": len(n.get("pins") or [])} for n in design.get("nets") or []],
            "bom": bom,
            "warnings": (design.get("warnings") or [])[:10],
        }
    if sid == "route":
        spec = proj.get("spec")
        design = proj.get("design")
        if not spec or not design:
            raise RuntimeError("design step has not produced a design")
        routing = autorouter.route_board(design, spec)
        proj["routing"] = routing
        store.save_project(proj)
        rs = routing.get("summary") or {}
        return {k: rs.get(k) for k in ("routed_connections", "total_connections", "unrouted_connections", "via_count",
                                       "wire_length_mm", "strategy", "passes", "chamfer", "elapsed_ms",
                                       "algorithm", "optimizer", "bends", "order_search_steps", "blocker_ripups",
                                       "negotiation_rounds", "layers", "layer_lengths", "inner_length_mm", "stackup")}
    if sid == "drc":
        spec, design, routing = proj.get("spec"), proj.get("design"), proj.get("routing")
        res = drc_mod.run_drc(design, routing, spec)
        proj["drc"] = res
        proj["scene"] = model3d.build_scene(design, routing, spec)
        proj["summary"] = _summary(spec, design, routing, res, {"total_ms": sum(int(s.get("ms") or 0) for s in flow["steps"])})
        store.save_project(proj)
        return {
            "clean": res.get("clean"), "violation_count": res.get("violation_count"),
            "counts_by_rule": res.get("counts_by_rule"), "checked": res.get("checked"),
            "violations": (res.get("violations") or [])[:12], "rules": res.get("rules"),
        }
    if sid == "bom":
        design = proj.get("design") or {}
        rows = (design.get("bom") or {}).get("rows") or []
        store_ = cat.get_store()
        out_rows = []
        total = 0.0
        matched = 0
        fallback_searches = 0
        for row in rows[:60]:
            code = str(row.get("part_code") or row.get("lcsc") or row.get("supplier_code") or "").strip().upper()
            key = str(row.get("mpn") or row.get("value") or row.get("comment") or row.get("name") or "")
            rec = store_.get(code) if code.startswith("C") else None
            if rec is None and fallback_searches < 6 and key:
                fallback_searches += 1
                res = store_.search(key, in_stock=True, limit=2)
                rec = res["items"][0] if res["items"] else None
            qty = int(row.get("qty") or row.get("quantity") or 1)
            price = float((rec or {}).get("price") or row.get("unit_price") or 0)
            total += qty * price
            if rec:
                matched += 1
            refs = row.get("refs") or row.get("designators") or ""
            if isinstance(refs, list):
                refs = ", ".join(str(x) for x in refs)
            out_rows.append({
                "refs": refs, "comment": key, "footprint": row.get("package") or row.get("footprint") or "",
                "quantity": qty, "unit_price": round(price, 4),
                "lcsc": (rec or {}).get("code") or code, "stock": (rec or {}).get("stock") or row.get("stock") or 0,
                "match_mpn": (rec or {}).get("mpn") or row.get("mpn") or "", "verified": bool(rec),
            })
        return {"rows": out_rows, "line_count": len(out_rows), "matched": matched, "estimated_cost": round(total, 4)}
    if sid == "export":
        spec, design, routing = proj.get("spec"), proj.get("design"), proj.get("routing")
        out_dir = _project_dir(proj["id"])
        files: list[dict[str, Any]] = []
        scene = proj.get("scene") or model3d.build_scene(design, routing, spec)
        artifacts: list[tuple[str, bytes | str]] = [
            ("bom.csv", exporters.bom_csv(design)),
            ("cpl.csv", exporters.cpl_csv(design)),
            ("netlist.csv", exporters.netlist_csv(design, routing)),
            ("manifest.json", exporters.manifest_json(proj["id"], flow["prompt"], spec, design, routing, proj.get("drc"), scene)),
            ("design.json", json.dumps({"spec": spec, "design": design, "routing": routing}, ensure_ascii=False)),
            ("gerber.zip", exporters.gerber_zip(proj["id"], flow["prompt"], spec, design, routing)),
            ("model.stl", exporters.stl_bytes(design, routing, spec)),
            ("model.obj", exporters.obj_text(design, routing, spec)),
        ]
        for name, content in artifacts:
            data = content.encode("utf-8") if isinstance(content, str) else content
            (out_dir / name).write_bytes(data)
            files.append({"name": name, "bytes": len(data)})
        proj["artifacts"] = files
        proj["location"] = f"projects/{proj['id']}"
        store.save_project(proj)
        return {"files": files, "total_bytes": sum(f["bytes"] for f in files)}
    if sid == "done":
        summary = proj.get("summary") or {}
        return {
            "project_id": proj.get("id"), "title": summary.get("title") or proj.get("title"),
            "summary": summary, "artifacts": proj.get("artifacts") or [],
            "next_actions": ["查看导出文件", "在立创元件库中替换料号", "重新布线（quality 策略）", "新建项目"],
        }
    raise KeyError(f"unknown step: {sid}")
