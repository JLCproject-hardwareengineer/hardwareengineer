"""OpenCode-style agent runtime for the Workbench.

The agent is intentionally *template-free*: it has no built-in project presets,
prompts or example projects.  A turn is:

    plan (local, instant) → execute planned tools → evidence-backed reasoning
    (web search + LLM when configured) → answer

Every stage emits an event so the GUI/CLI can render it as a live timeline.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from . import catalog as cat
from . import flow as flow_mod
from . import reasoning, store
from . import tools as tools_mod

Emit = Callable[[dict[str, Any]], None]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime())


def _emit(emit: Emit | None, event: dict[str, Any]) -> None:
    if emit is not None:
        try:
            emit(event)
        except Exception:  # noqa: BLE001
            pass


def create_session(title: str = "新会话") -> dict[str, Any]:
    now = _now()
    session = {"id": store.new_id("ses"), "title": title, "created_at": now, "updated_at": now,
               "messages": [], "turns": []}
    return store.save_session(session)


def list_sessions(limit: int = 30) -> list[dict[str, Any]]:
    return store.list_sessions(limit)


def get_session(sid: str) -> dict[str, Any] | None:
    return store.get_session(sid)


def delete_session(sid: str) -> bool:
    return store.delete_session(sid)


_NETLIST_DIRECTIVES = (".tran", ".dc", ".ac", ".op", ".title", ".end", ".model", ".print", ".plot")


def extract_netlist(text: str) -> str:
    """Pull SPICE-style lines out of free text (separated by ; or newlines)."""
    segs = [s.strip() for s in re.split(r"[;\n]+", text or "") if s.strip()]
    keep: list[str] = []
    for seg in segs:
        if seg.startswith(".") and seg.lower().split()[0] in _NETLIST_DIRECTIVES:
            keep.append(seg)
            continue
        cand = ""
        for i, ch in enumerate(seg):
            if not ("A" <= ch <= "Z"):
                continue
            if i > 0 and (seg[i - 1].isascii() and seg[i - 1].isalnum()):
                continue
            m = re.match(r"((?:[RCLVIDQMXYEG][A-Za-z0-9_]*)\s+\S+\s+\S+.*)$", seg[i:])
            if m and not re.search(r"[\u4e00-\u9fff]", m.group(1)):
                cand = m.group(1).strip()
                break
        if cand and (re.search(r"\d", cand[1:]) or len(cand.split()) >= 5):
            keep.append(cand)
    return "\n".join(keep)


def _tool_args(name: str, text: str, analysis: dict[str, Any]) -> dict[str, Any] | None:
    parts = analysis.get("parts") or []
    kws = " ".join(analysis.get("keywords") or [])
    if name == "pcb_full_flow":
        return {"prompt": text, "strategy": "balanced", "chamfer": True}
    if name == "pcb_parse_prompt":
        return {"prompt": text}
    if name == "catalog_search":
        q = parts[0] if parts else kws
        return {"query": q or text, "limit": 5}
    if name == "catalog_compare" and len(parts) >= 2:
        return {"codes": parts[:6]}
    if name == "catalog_get" and parts:
        return {"code": parts[0]}
    if name == "web_search":
        return {"query": text[:120], "limit": 5}
    if name == "datasheet_lookup":
        return {"part": parts[0] if parts else text[:60]}
    if name.startswith("calc_"):
        return reasoning._guess_calc_args(name, text, analysis)
    if name == "research_hardware":
        return {"query": text[:120]}
    if name == "sim_run":
        netlist = extract_netlist(text)
        if netlist:
            return {"netlist": netlist, "analysis": "auto"}
        return None
    if name == "sim_help":
        return {}
    return None


def _save_agent_project(prompt: str, pipe: dict[str, Any]) -> dict[str, Any]:
    """Persist a board design produced by the agent as a normal project (with exported files)."""
    pid = store.new_id("prj")
    spec, design, routing, drc_res = pipe["spec"], pipe["design"], pipe["routing"], pipe["drc"]
    files_dir = cat.data_dir() / "projects" / pid / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    exporters = flow_mod._studio()[4]
    artifacts: list[dict[str, Any]] = []
    try:
        payloads: list[tuple[str, bytes]] = [
            ("bom.csv", exporters.bom_csv(design).encode("utf-8")),
            ("cpl.csv", exporters.cpl_csv(design).encode("utf-8")),
            ("netlist.csv", exporters.netlist_csv(design, routing).encode("utf-8")),
            ("manifest.json", exporters.manifest_json(pid, prompt, spec, design, routing, drc_res, pipe.get("scene")).encode("utf-8")),
            ("gerber.zip", exporters.gerber_zip(pid, prompt, spec, design, routing)),
            ("model.stl", exporters.stl_bytes(design, routing, spec)),
        ]
        for name, data in payloads:
            (files_dir / name).write_bytes(data)
            artifacts.append({"name": name, "bytes": len(data)})
    except Exception:  # noqa: BLE001 - exports are best effort for chat-created projects
        pass
    proj = {
        "id": pid, "prompt": prompt, "source": "agent", "revision": 1,
        "spec": spec, "design": design, "routing": routing, "drc": drc_res, "scene": pipe.get("scene"),
        "summary": pipe["summary"], "artifacts": artifacts, "location": f"projects/{pid}",
    }
    return store.save_project(proj)


def run_turn(session_id: str | None, text: str, *, provider: str | None = None, model: str | None = None,
             use_web: bool = True, use_llm: bool = True, emit: Emit | None = None) -> dict[str, Any]:
    """Execute one agent turn.  Returns {session, turn}."""
    text = (text or "").strip()
    if not text:
        raise ValueError("message is required")
    session = store.get_session(session_id) if session_id else None
    if session is None:
        session = create_session(text[:36])
    started = time.perf_counter()
    user_msg = {"role": "user", "content": text, "ts": _now()}
    session["messages"].append(user_msg)
    _emit(emit, {"type": "user", "content": text, "ts": user_msg["ts"]})

    # ---- 1. plan (local, instant) ----------------------------------------
    t = time.perf_counter()
    _emit(emit, {"type": "stage", "stage": "plan", "status": "start", "label": "规划任务"})
    plan = reasoning.plan(text)
    analysis = plan["analysis"]
    _emit(emit, {"type": "stage", "stage": "plan", "status": "done", "label": "规划任务",
                 "detail": f"{plan['intent_label']} · 计划 {len(plan['steps'])} 个工具",
                 "ms": round((time.perf_counter() - t) * 1000, 1), "data": plan})

    # ---- 2. execute planned tools ---------------------------------------
    tool_calls: list[dict[str, Any]] = []
    board_pipe: dict[str, Any] | None = None
    board_project: dict[str, Any] | None = None
    for step in plan["steps"][:3]:
        name = step["tool"]
        args = _tool_args(name, text, analysis)
        if args is None:
            continue
        _emit(emit, {"type": "stage", "stage": "tool", "status": "start", "label": name, "detail": json.dumps(args, ensure_ascii=False)[:200]})
        t_tool = time.perf_counter()
        if name == "pcb_full_flow":
            try:
                board_pipe = flow_mod.run_pipeline(text, strategy="balanced", chamfer=True)
                board_project = _save_agent_project(text, board_pipe)
                entry = {"tool": name, "args": args, "ok": True, "ms": round((time.perf_counter() - t_tool) * 1000, 1),
                         "summary": {"summary": board_pipe["summary"], "project_id": board_project["id"]}}
                tool_calls.append(entry)
                _emit(emit, {"type": "tool", "tool": name, "ok": True, "ms": entry["ms"], "summary": entry["summary"],
                             "status": "done", "label": name})
                _emit(emit, {"type": "project", "project_id": board_project["id"], "summary": board_project["summary"]})
            except Exception as exc:  # noqa: BLE001
                entry = {"tool": name, "args": args, "ok": False, "ms": round((time.perf_counter() - t_tool) * 1000, 1),
                         "summary": {"error": f"{type(exc).__name__}: {exc}"[:300]}}
                tool_calls.append(entry)
                _emit(emit, {"type": "tool", "tool": name, "ok": False, "ms": entry["ms"], "summary": entry["summary"],
                             "status": "error", "label": name})
            continue
        res = tools_mod.run_tool(name, args)
        entry = {"tool": name, "args": args, "ok": res["ok"], "ms": res["ms"],
                 "summary": _summarize_tool_result(name, res)}
        tool_calls.append(entry)
        _emit(emit, {"type": "tool", "tool": name, "ok": res["ok"], "ms": res["ms"], "summary": entry["summary"],
                     "status": "done" if res["ok"] else "error", "label": name})

    # ---- 3. evidence-backed reasoning ------------------------------------
    _emit(emit, {"type": "stage", "stage": "reason", "status": "start", "label": "证据推理"})
    reasoned = reasoning.reason(text, use_web=use_web, use_llm=use_llm, provider=provider, model=model)
    _emit(emit, {"type": "stage", "stage": "reason", "status": "done", "label": "证据推理",
                 "detail": f"来源 {reasoned['source']} · 置信度 {reasoned['answer']['confidence']} · 证据 {len(reasoned['evidence']['web'])} 条",
                 "ms": reasoned["timings_ms"].get("total", 0), "data": reasoned})

    # ---- 4. compose answer ----------------------------------------------
    answer = reasoned["answer"]
    lines: list[str] = []
    if answer.get("summary"):
        lines.append(answer["summary"])
    if board_pipe and board_project:
        s = board_project["summary"]
        lines.append(
            f"\n已生成工程「{s.get('title')}」：{s.get('size')} · {s.get('layers')} 层 · {s.get('components')} 个元件 · "
            f"{s.get('nets')} 个网络 · 布通 {s.get('routed')}/{s.get('total_connections')} · DRC {'通过' if s.get('drc_clean') else '有 ' + str(s.get('drc_violations')) + ' 项待处理'}。"
        )
    for call in tool_calls:
        if str(call.get("tool", "")).startswith("sim_") and call.get("ok") and call.get("tool") == "sim_run":
            lines.append("\n" + _sim_sentence(call.get("summary") or {}))
    if answer.get("constraints"):
        lines.append("\n约束：\n" + "\n".join(f"- {c}" for c in answer["constraints"][:6]))
    if answer.get("risks"):
        lines.append("\n风险与说明：\n" + "\n".join(f"- {r}" for r in answer["risks"][:5]))
    if answer.get("next_actions"):
        lines.append("\n下一步：\n" + "\n".join(f"- {a}" for a in answer["next_actions"][:5]))
    content = "\n".join(lines).strip()

    # ---- 4.5 3D preview images visible directly inside Agent chat -----------------
    images: list[dict[str, Any]] = []
    image_error = ""
    wants_3d = any(k in text.lower() for k in ("3d", "三维", "立体", "预览图", "外观图"))
    if board_project is not None or wants_3d:
        try:
            from . import board_sim
            src_design = src_routing = src_spec = None
            pid_tag = "preview"
            if board_project is not None and isinstance(board_project.get("design"), dict):
                src_design = board_project.get("design")
                src_routing = board_project.get("routing") or {}
                src_spec = board_project.get("spec") or {}
                pid_tag = str(board_project.get("id") or "preview")
            else:
                for row in store.list_projects()[:8]:
                    pj = store.get_project(str(row.get("id")))
                    if pj and isinstance(pj.get("design"), dict):
                        src_design, src_routing, src_spec = pj["design"], pj.get("routing") or {}, pj.get("spec") or {}
                        pid_tag = str(pj.get("id"))
                        break
            if src_design is None:
                # Fallback to newest Studio run JSON on disk
                try:
                    from app.studio import jlc_library
                    rdir = jlc_library.data_dir() / "runs"
                    files = sorted(rdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                    if files:
                        rd = json.loads(files[0].read_text(encoding="utf-8"))
                        src_design, src_routing, src_spec = rd.get("design"), rd.get("routing") or {}, rd.get("spec") or {}
                        pid_tag = str(rd.get("id") or files[0].stem)
                except Exception:  # noqa: BLE001
                    pass
            if src_design is not None:
                safe_tag = re.sub(r"[^A-Za-z0-9_-]", "_", pid_tag)[:48]
                out_dir = cat.data_dir().parent / "lab_runs" / f"agent_{safe_tag}"
                out_dir.mkdir(parents=True, exist_ok=True)
                png_path = out_dir / "board_3d_preview.png"
                board_sim.render_board_3d_png(src_design, src_routing, src_spec, png_path, title="Agent 整板 3D 预览图")
                images.append({
                    "kind": "board_3d", "label": "整板 3D 预览图（点击可放大）",
                    "url": f"/api/lab/artifacts/agent_{safe_tag}/board_3d_preview.png",
                    "source": "local_zbuffer_3d",
                })
                content += "\n\n已为你生成整板 3D 预览图（见下方图片）。如需嘉立创官方软件内的 2D/3D 原图，可打开「AI 实验室」勾选嘉立创 CLI 出图。"
        except Exception as exc:  # noqa: BLE001
            image_error = f"{type(exc).__name__}: {str(exc)[:200]}"

    assistant_msg = {
        "role": "assistant", "content": content, "ts": _now(),
        "intent": reasoned["intent"], "intent_label": reasoned["intent_label"],
        "confidence": answer["confidence"], "source": reasoned["source"],
        "citations": reasoned["evidence"]["web"][:6],
        "tool_calls": tool_calls,
        "project_id": board_project["id"] if board_project else None,
        "suggested_tools": answer.get("suggested_tools") or [],
        "timings_ms": reasoned["timings_ms"],
        "images": images,
    }
    if image_error:
        assistant_msg["image_error"] = image_error
    session["messages"].append(assistant_msg)
    turn = {
        "id": store.new_id("turn"), "ts": _now(), "prompt": text, "content": content,
        "plan": plan, "tool_calls": tool_calls, "reasoning": reasoned,
        "project_id": board_project["id"] if board_project else None,
        "images": images,
        "ms": round((time.perf_counter() - started) * 1000, 1),
    }
    session.setdefault("turns", []).append(turn)
    session["title"] = session.get("title") or text[:36]
    session["provider"] = provider or ""
    session["model"] = model or ""
    store.save_session(session)
    _emit(emit, {"type": "answer", "content": content, "message": assistant_msg, "images": images})
    _emit(emit, {"type": "done", "ms": turn["ms"], "session_id": session["id"]})
    return {"session": session, "turn": turn}


def _summarize_tool_result(name: str, res: dict[str, Any]) -> dict[str, Any]:
    """Compact, UI-friendly summary of a tool result (keeps payloads small)."""
    if not res.get("ok"):
        return {"error": res.get("error", "failed")[:300]}
    r = res.get("result")
    if name == "catalog_search":
        return {"total": r.get("total"), "took_ms": r.get("took_ms"),
                "items": [{k: it.get(k) for k in ("code", "mpn", "brand", "package", "stock", "price")} for it in (r.get("items") or [])[:5]]}
    if name == "pcb_full_flow":
        return {"summary": r.get("summary"), "drc": {k: (r.get("drc") or {}).get(k) for k in ("clean", "violation_count")}}
    if name == "web_search":
        return {"results": [{k: x.get(k) for k in ("title", "url", "source")} for x in (r.get("results") or [])[:4]]}
    if name == "datasheet_lookup":
        return {"links": [{k: x.get(k) for k in ("title", "url")} for x in (r.get("links") or [])[:3]]}
    if name.startswith("calc_"):
        return {"result": r}
    if name.startswith("sim_"):
        return _sim_summary(r)
    return {"result": r if isinstance(r, (dict, list)) else str(r)[:400]}


def _sim_summary(r: dict[str, Any]) -> dict[str, Any]:
    """Compact simulation result for chat/UI: operating point, waveforms metrics, AC/DC metrics."""
    if not isinstance(r, dict):
        return {"result": str(r)[:300]}
    out: dict[str, Any] = {}
    if r.get("title"):
        out["title"] = r["title"]
    if r.get("analysis"):
        out["analysis"] = r["analysis"]
    op = r.get("op") or {}
    if op.get("nodes"):
        out["nodes"] = {k: round(float(v), 4) for k, v in list(op["nodes"].items())[:10]}
    if op.get("devices"):
        out["devices"] = [
            {k: (round(v, 5) if isinstance(v, float) else v) for k, v in d.items()
             if k in ("name", "type", "region", "voltage", "current", "on", "vbe", "vce", "ic", "ib", "beta", "vgs", "vds", "id", "vout", "vdiff")}
            for d in op["devices"][:8]
        ]
    tr = r.get("tran") or {}
    if tr.get("metrics"):
        out["tran"] = {
            k: {kk: (round(vv, 6) if isinstance(vv, (int, float)) else vv)
                for kk, vv in v.items() if kk in ("min", "max", "pp", "rms", "frequency_hz", "rise_time_s")}
            for k, v in list(tr["metrics"].items())[:8]
        }
        out["points"] = len(tr.get("t") or [])
    ac = r.get("ac") or {}
    if ac.get("metrics"):
        out["ac"] = {
            k: {kk: (round(vv, 4) if isinstance(vv, (int, float)) else vv)
                for kk, vv in v.items() if kk in ("peak_db", "cutoff_low_hz", "cutoff_high_hz", "bandwidth_hz")}
            for k, v in list(ac["metrics"].items())[:8]
        }
    dc = r.get("dc") or {}
    if dc.get("metrics"):
        out["dc"] = {
            k: {kk: (round(vv, 4) if isinstance(vv, (int, float)) else vv)
                for kk, vv in v.items() if kk in ("min", "max", "start", "end", "midpoint_at")}
            for k, v in list(dc["metrics"].items())[:8]
        }
    if r.get("warnings"):
        out["warnings"] = list(r["warnings"])[:4]
    if r.get("errors"):
        out["errors"] = list(r["errors"])[:4]
    return out


def _sim_sentence(summary: dict[str, Any]) -> str:
    """One-line Chinese summary of a simulation tool result for the chat answer."""
    analysis = summary.get("analysis") or ""
    names = {"op": "直流工作点", "tran": "瞬态", "dc": "直流扫描", "ac": "交流频率响应"}
    head = f"已运行电路仿真（{names.get(analysis, analysis or '自动')}）"
    bits: list[str] = []
    if summary.get("nodes"):
        bits.append("节点电压：" + "，".join(f"{k}={v:.4g} V" for k, v in list(summary["nodes"].items())[:6]))
    if summary.get("tran"):
        bits.append("瞬态：" + "；".join(
            f"{k} 峰峰 {v.get('pp', 0):.4g} V / 最大 {v.get('max', 0):.4g} V" for k, v in list(summary["tran"].items())[:4]
        ) + f"（{summary.get('points', 0)} 点）")
    if summary.get("ac"):
        rows = [
            f"{k} 增益 {v.get('peak_db', 0):.2f} dB，上限截止 {v.get('cutoff_high_hz', 0):.4g} Hz"
            for k, v in summary["ac"].items()
            if v.get("cutoff_high_hz") or v.get("cutoff_low_hz") or v.get("bandwidth_hz")
        ]
        if rows:
            bits.append("频响：" + "；".join(rows[:4]))
    if summary.get("dc"):
        bits.append("直流扫描：" + "；".join(
            f"{k} {v.get('start', 0):.4g}→{v.get('end', 0):.4g} V" for k, v in list(summary["dc"].items())[:4]
        ))
    if summary.get("errors"):
        bits.append("错误：" + "；".join(str(e) for e in summary["errors"][:3]))
    return head + ("：" + "；".join(bits) if bits else "") + "。"
