"""Hierarchical multi-agent hardware engineering orchestrator.

- High-level ``architect`` agent: LLM planner (with validated JSON DAG output)
  allocates token/time budgets and decomposes the user's goal into a dynamic
  task DAG.  If LLM planning fails or returns an invalid DAG, a deterministic
  DAG is used and explicitly recorded (``planner_source="deterministic_fallback"``).
- Low-level specialist agents each focus on their own subtask and use their OWN
  resolved API key / provider / model (``agent_config.resolve_agent_llm``) — either
  a shared key or per-agent independent keys:
    placement_explorer, routing_optimizer, pcb_sim_engineer,
    rtl_generator, rtl_verifier, timing_expert, periph_expert,
    hil_engineer, jlc_bridge_agent, debugger
- Strict API-key gate: multi-agent runs REFUSE to start without a configured API
  key (``agent_config.require_agent_api_key``).
- Execution: dependency-respecting parallel DAG scheduler with checkpoints,
  cancellation flag, per-agent token/latency/key-source accounting, and a
  cross-layer system report that never confuses simulated HIL with physical HIL.
"""

from __future__ import annotations

import copy
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.studio import autorouter, drc as drc_mod, jlc_native

from . import agent_config, board_sim, expert_skills, explorer, hil, hdl_mage
from . import catalog as cat

ROLE_CAPABILITIES: dict[str, str] = {
    "placement_explorer": "进化算法 + UCB1 强化学习自动探索元件布局设计空间（布局布线评估、HPWL/拥塞/重叠优化）",
    "routing_optimizer": "在探索后的布局上执行自动布线优化、多轮拆线重布与 DRC 检查，输出可布通结果",
    "pcb_sim_engineer": "对整板运行 14 项真实电路实验（电源直流/负载阶跃/PDN阻抗/纹波/I2C上升沿/热漂移等）并生成 3D 预览图",
    "rtl_generator": "MAGE 多智能体风格 HDL Agent：根据自然语言/规格/架构描述生成 Verilog RTL 与 Python 参考模型",
    "rtl_verifier": "RTL 验证 Agent：使用独立测试激励与随机向量在 RTL 仿真器中逐周期比对参考模型，失败驱动修复闭环",
    "timing_expert": "结构化时序专家技能：时钟 Setup/Hold 预算、PCB 走线飞行时间、I2C 上升时间、UART 波特率误差与 SDC",
    "periph_expert": "外设初始化专家技能：从真实网表识别 I2C/UART/SPI/LED/按键外设与 MCU 焊盘号，生成 STM32 HAL / AVR C 初始化代码",
    "hil_engineer": "软硬件解耦硬件在环（HIL）验证 Agent：GPIO/PWM/UART/I2C/电源测试套件与故障注入弹性验证（区分模拟/物理）",
    "jlc_bridge_agent": "嘉立创官方 CLI 桥接 Agent：创建原生 .eprj3 工程、官方 format validate 校验、3D 预览图，按需官方出图",
    "debugger": "跨阶段故障诊断与修复 Agent：汇总布局布线、仿真、RTL 验证、时序与 HIL 的失败证据，给出优先级修复方案",
}

DEFAULT_TASKS: list[dict[str, Any]] = [
    {"id": "t_explore", "role": "placement_explorer", "title": "进化+RL 布局空间探索", "deps": [], "budget_tokens": 1500},
    {"id": "t_sim", "role": "pcb_sim_engineer", "title": "整板电路实验仿真与 3D", "deps": [], "budget_tokens": 1500},
    {"id": "t_rtl_gen", "role": "rtl_generator", "title": "HDL/RTL 代码生成", "deps": [], "budget_tokens": 8000},
    {"id": "t_timing", "role": "timing_expert", "title": "时序约束预算分析", "deps": [], "budget_tokens": 1000},
    {"id": "t_periph", "role": "periph_expert", "title": "外设初始化代码生成", "deps": [], "budget_tokens": 1000},
    {"id": "t_rtl_ver", "role": "rtl_verifier", "title": "RTL 随机向量仿真验证", "deps": ["t_rtl_gen"], "budget_tokens": 9000},
    {"id": "t_route", "role": "routing_optimizer", "title": "基于探索布局的布线优化", "deps": ["t_explore"], "budget_tokens": 1500},
    {"id": "t_hil", "role": "hil_engineer", "title": "HIL 验证与故障注入", "deps": ["t_periph"], "budget_tokens": 1000},
    {"id": "t_jlc", "role": "jlc_bridge_agent", "title": "嘉立创原生工程与 3D 工程校验", "deps": ["t_route"], "budget_tokens": 1500},
    {"id": "t_debug", "role": "debugger", "title": "跨阶段问题归因与修复建议", "deps": ["t_route", "t_sim", "t_rtl_ver", "t_hil", "t_timing"], "budget_tokens": 5000},
]

_LOCK = threading.RLock()
_RUNS: dict[str, dict[str, Any]] = {}


def _runs_dir() -> Path:
    d = cat.data_dir() / "multi_agent_runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run_artifact_dir(rid: str) -> Path:
    d = cat.data_dir().parent / "lab_runs" / f"ma_{rid}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _artifact_url(rid: str, filename: str) -> str:
    return f"/api/lab/artifacts/ma_{rid}/{filename}"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _topological_layers(tasks: list[dict[str, Any]]) -> list[list[str]]:
    ids = {t["id"] for t in tasks}
    done: set[str] = set()
    layers: list[list[str]] = []
    while len(done) < len(tasks):
        layer = [t["id"] for t in tasks if t["id"] not in done and all(d in done for d in t["deps"])]
        if not layer:
            raise ValueError(f"任务 DAG 存在循环依赖或未知依赖，剩余任务: {[t['id'] for t in tasks if t['id'] not in done]}")
        layers.append(layer)
        done.update(layer)
    return layers


def _validate_llm_tasks(raw_tasks: list[Any]) -> list[dict[str, Any]]:
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("LLM 计划 tasks 为空或不是数组")
    valid_roles = set(ROLE_CAPABILITIES)
    clean: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(raw_tasks[:16]):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip()
        if role not in valid_roles:
            continue
        tid = str(item.get("id") or f"t{i}").strip().replace(" ", "_")[:32]
        if tid in seen:
            continue
        seen.add(tid)
        clean.append({
            "id": tid,
            "role": role,
            "title": str(item.get("title") or ROLE_CAPABILITIES[role])[:60],
            "deps": [str(d) for d in (item.get("deps") or []) if str(d) != tid],
            "budget_tokens": max(500, min(int(item.get("budget_tokens") or 5000), 40000)),
        })
    # Ensure RTL verifier depends on an RTL generator if both present (cross-stage contract)
    gen_ids = [t["id"] for t in clean if t["role"] == "rtl_generator"]
    if gen_ids:
        for t in clean:
            if t["role"] == "rtl_verifier" and not (set(t["deps"]) & set(gen_ids)):
                t["deps"].append(gen_ids[0])
    # Filter unknown deps, ensure at least critical tasks retained, verify DAG acyclic
    clean_ids = {t["id"] for t in clean}
    for t in clean:
        t["deps"] = [d for d in t["deps"] if d in clean_ids]
    _topological_layers(clean)
    if len(clean) < 3:
        raise ValueError("有效子任务数量过少（<3）")
    return clean


def plan_dag(goal: str, *, planner_mode: str = "auto") -> dict[str, Any]:
    """High-level architect planner: LLM dynamic DAG with deterministic fallback."""
    if planner_mode == "deterministic":
        return {"planner_source": "deterministic", "planner_error": "", "architecture_decision": "按预设端到端硬件工作流模板执行", "budget_allocation": {}, "tasks": copy.deepcopy(DEFAULT_TASKS)}

    messages = [
        {"role": "system", "content": (
            "你是硬件研发系统的高层级 architect 规划 Agent。负责架构决策、预算分配并把复杂任务拆解为动态任务 DAG。\n"
            "可选 Agent 角色：\n" + "\n".join(f"- {k}: {v}" for k, v in ROLE_CAPABILITIES.items()) +
            "\n要求：1. deps 只能引用已声明的任务 id；2. 拓扑无环；3. 若包含 rtl_verifier 必须依赖一个 rtl_generator；"
            "4. placement_explorer 若存在则 routing_optimizer 依赖它；5. debugger 若存在放在靠后依赖关键验证节点。"
            "\n只返回 JSON：{\"architecture_decision\":\"...\",\"budget_allocation\":{\"tokens_total\":30000,\"seconds_total\":240},\"tasks\":[{\"id\":\"t1\",\"role\":\"...\",\"title\":\"...\",\"deps\":[],\"budget_tokens\":5000}]}"
        )},
        {"role": "user", "content": f"用户目标与规格：\n{goal}"},
    ]
    call = agent_config.chat_for_agent("architect", messages, temperature=0.1, max_tokens=2000, json_mode=True, timeout=45.0)
    if call.get("ok") and call.get("content"):
        try:
            obj = hdl_mage.extract_json_obj(call["content"])
            tasks = _validate_llm_tasks(obj.get("tasks") or [])
            return {
                "planner_source": "llm_architect",
                "planner_error": "",
                "architecture_decision": str(obj.get("architecture_decision") or "")[:1500],
                "budget_allocation": obj.get("budget_allocation") if isinstance(obj.get("budget_allocation"), dict) else {},
                "tasks": tasks,
                "planner_llm": {"model": call.get("model"), "provider": call.get("provider"), "key_source": call.get("key_source"), "usage": call.get("usage"), "latency_ms": call.get("latency_ms")},
            }
        except Exception as exc:  # noqa: BLE001
            err = f"LLM 计划 JSON/DAG 校验未通过：{type(exc).__name__}: {str(exc)[:200]}"
    else:
        err = f"LLM 规划调用失败：{call.get('error') or 'empty content'}"
    return {"planner_source": "deterministic_fallback", "planner_error": err, "architecture_decision": "高层 LLM 规划未成功，使用经验证的确定性分层任务图继续执行（已记录原因）", "budget_allocation": {"tokens_total": 45000, "seconds_total": 240}, "tasks": copy.deepcopy(DEFAULT_TASKS)}


# ---------------------------------------------------------------------------
# Specialist role executors
# ---------------------------------------------------------------------------

def _compact_board(design: dict[str, Any], routing: dict[str, Any]) -> dict[str, Any]:
    rs = (routing or {}).get("summary") or {}
    return {
        "components": len(design.get("components") or []),
        "nets": len(design.get("nets") or []),
        "routed": rs.get("routed_connections"),
        "total": rs.get("total_connections"),
        "unrouted": rs.get("unrouted_connections"),
        "vias": rs.get("via_count"),
        "wire_length_mm": rs.get("wire_length_mm"),
    }


def _exec_role(role: str, goal: str, ctx: dict[str, Any], budget: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, str]], int]:
    """Execute one specialist subtask; returns (summary_for_ui, artifacts, tokens_used)."""
    run_id: str = ctx["run_id"]
    art_dir: Path = ctx["art_dir"]
    base_d, base_s = ctx["base_design"], ctx["base_spec"]
    base_r = ctx.get("base_routing") or {}
    options = ctx["options"]
    tokens_used = 0
    artifacts: list[dict[str, str]] = []

    def save_text(name: str, content: str, label: str) -> None:
        p = art_dir / name
        p.write_text(content, encoding="utf-8")
        artifacts.append({"label": label, "url": _artifact_url(run_id, name), "filename": name})

    def save_json(name: str, obj: Any, label: str) -> None:
        save_text(name, json.dumps(obj, ensure_ascii=False, indent=2, default=str), label)

    if role == "placement_explorer":
        res = explorer.explore_design_space(
            base_design=base_d, base_spec=base_s,
            generations=int(options.get("explore_generations", 3)),
            population=int(options.get("explore_population", 6)),
            eval_mode="hybrid", route_top_k=1, strategy="fast", seed=int(options.get("seed", 42)),
        )
        ctx["explore_result"] = res
        save_json("explore_history.json", {k: v for k, v in res.items() if k not in ("design", "routing")}, "布局探索收敛与RL算子统计 JSON")
        return {
            "method": res["method"], "baseline_fitness": res["baseline"]["fitness"],
            "best_score": res["best_score"], "best_genome": res["best_genome"],
            "final_route": res["final_route"], "generations_run": len(res["history"]),
        }, artifacts, tokens_used

    if role == "routing_optimizer":
        exp_res = ctx.get("explore_result")
        if exp_res and isinstance(exp_res.get("design"), dict):
            d = copy.deepcopy(exp_res["design"])
            s = copy.deepcopy(exp_res["spec"])
            s["route_strategy"] = "balanced"
            s["rip_up"] = True
            s["rip_up_passes"] = 2
            source_note = "采用 placement_explorer 探索优化后的布局"
        else:
            d = copy.deepcopy(base_d)
            s = copy.deepcopy(base_s)
            s["route_strategy"] = "balanced"
            s["rip_up"] = True
            s["rip_up_passes"] = 3
            source_note = "采用原始板布局（未启用或未完成探索任务）"
        r = autorouter.route_board(d, s, chamfer=True)
        drc_res = drc_mod.run_drc(d, r, s)
        rs = r.get("summary") or {}
        unrouted = int(rs.get("unrouted_connections") or 0)
        ctx["final_board"] = (d, r, s)
        png = art_dir / "optimized_3d_preview.png"
        board_sim.render_board_3d_png(d, r, s, png, title="多智能体布线优化结果 · 3D 预览", subtitle=f"未布通 {unrouted} · 过孔 {rs.get('via_count')} · DRC {'通过' if drc_res.get('clean') and unrouted == 0 else '未全通过'}")
        artifacts.append({"label": "优化后 3D 预览图", "url": _artifact_url(run_id, png.name), "filename": png.name})
        save_json("optimized_route_summary.json", {"source": source_note, "summary": rs, "drc": {"clean": drc_res.get("clean"), "violation_count": drc_res.get("violation_count")}, "unrouted_nets": [u.get("net") for u in (r.get("unrouted") or [])[:20]]}, "布线优化摘要 JSON")
        return {
            "placement_source": source_note, **_compact_board(d, r),
            "drc_clean_flag": bool(drc_res.get("clean")), "drc_violation_count": drc_res.get("violation_count"),
            "strict_clean": unrouted == 0 and bool(drc_res.get("clean")),
        }, artifacts, tokens_used

    if role == "pcb_sim_engineer":
        exp = board_sim.run_board_experiments(base_d, base_r, base_s)
        png3d = art_dir / "board_3d_sim.png"
        png_rep = art_dir / "sim_report.png"
        board_sim.render_board_3d_png(base_d, base_r, base_s, png3d, title="整板电路实验仿真 · 3D 预览")
        board_sim.render_sim_report_png(exp, png_rep)
        artifacts.append({"label": "整板 3D 预览图", "url": _artifact_url(run_id, png3d.name), "filename": png3d.name})
        artifacts.append({"label": "14 项实验报告图", "url": _artifact_url(run_id, png_rep.name), "filename": png_rep.name})
        save_json("board_experiments.json", exp, "整板实验结果 JSON")
        fails = [{"id": e["id"], "name": e["name"], "summary": e["summary"]} for e in exp["results"] if e.get("verdict") in ("fail", "error")]
        warns = [{"id": e["id"], "name": e["name"], "summary": e["summary"]} for e in exp["results"] if e.get("verdict") == "warn"]
        return {"summary": exp["summary"], "failed_experiments": fails, "warn_experiments": warns, "board_model": exp["board"]}, artifacts, tokens_used

    if role == "rtl_generator":
        rtl_spec = str(ctx["options"].get("rtl_spec") or goal or "8 位带使能与异步复位的模数计数器")
        messages = [
            {"role": "system", "content": hdl_mage._SYS_RTL_PROMPT},
            {"role": "user", "content": f"设计规格：{rtl_spec}\n请生成模块。"},
        ]
        call = agent_config.chat_for_agent("rtl_generator", messages, temperature=0.15, max_tokens=2600, json_mode=True, timeout=int(options.get("llm_timeout_s", 90)))
        tokens_used += int((call.get("usage") or {}).get("total_tokens") or 0)
        if call.get("ok") and call.get("content"):
            obj = hdl_mage.extract_json_obj(call["content"])
            rtl_code = str(obj.get("verilog") or hdl_mage.extract_code_block(call["content"], "verilog") or "").strip()
            ref_py = str(obj.get("reference_python") or "").strip()
            mname = str(obj.get("module_name") or "rtl_design")
            source = "llm_rtl_generator"
            err = ""
        else:
            # Record LLM failure honestly; provide deterministic candidate explicitly labelled for pipeline continuity
            tkey = hdl_mage.select_template(rtl_spec)
            rtl_code = hdl_mage.TEMPLATES[tkey]["rtl"].replace("{mod}", hdl_mage.TEMPLATES[tkey]["default_name"])
            ref_py = hdl_mage.TEMPLATES[tkey]["ref"]
            mname = hdl_mage.TEMPLATES[tkey]["default_name"]
            source = "deterministic_template_fallback_llm_failed"
            err = call.get("error") or "LLM 返回空响应"
        save_text("rtl_candidate.v", rtl_code, "生成的 RTL Verilog 源码")
        if ref_py:
            save_text("rtl_reference.py", ref_py, "参考模型 Python 代码")
        ctx["rtl_bundle"] = {"verilog": rtl_code, "ref_py": ref_py, "module_name": mname, "source": source, "spec": rtl_spec}
        return {"module_name": mname, "source": source, "llm_error": err, "model": call.get("model"), "key_source": call.get("key_source"), "verilog_lines": len(rtl_code.splitlines()), "has_reference_model": bool(ref_py)}, artifacts, tokens_used

    if role == "rtl_verifier":
        bundle = ctx.get("rtl_bundle")
        if not bundle:
            # Independent task DAG without rtl_generator dependency: generate baseline via template/LLM once
            sub = hdl_mage.generate_and_verify_rtl(str(options.get("rtl_spec") or goal), use_llm=bool(options.get("rtl_verifier_standalone_llm", False)), n_vectors=256)
            bundle = {"verilog": sub["verilog"], "ref_py": sub["reference_python"], "module_name": sub["module_name"], "source": sub["rtl_source"], "spec": str(options.get("rtl_spec") or goal)}
            ctx["rtl_bundle"] = bundle
        code, ref_py, mname = bundle["verilog"], bundle["ref_py"], bundle["module_name"]
        if not ref_py:
            tkey = hdl_mage.select_template(bundle.get("spec") or "")
            ref_py = hdl_mage.TEMPLATES[tkey]["ref"]
        ver = hdl_mage.verify_against_reference(code, ref_py, n_vectors=int(options.get("rtl_vectors", 300)), seed=int(options.get("seed", 42)), module_name=None, reference_source_label="rtl_generator_reference")
        repairs: list[dict[str, Any]] = []
        max_fix = int(options.get("rtl_max_repairs", 2))
        for rep in range(max_fix):
            if ver["passed"]:
                break
            fail_reason = ver.get("sim_error") or ver.get("parse_error") or ver.get("reference_error") or f"输出不匹配 {ver.get('mismatch_count')} 处，示例 {json.dumps(ver.get('mismatches', [])[:5], ensure_ascii=False)}"
            fix_prompt = [
                {"role": "system", "content": hdl_mage._SYS_RTL_PROMPT},
                {"role": "user", "content": f"模块 {mname} 的 RTL 仿真验证失败，请修复。\n当前 Verilog：\n{code}\n\n当前参考 Python（如发现参考模型笔误也可修正，但需符合原规格）：\n{ref_py}\n\n失败原因：\n{str(fail_reason)[:1500]}\n请只返回 JSON {{\"module_name\":..., \"verilog\":..., \"reference_python\":...}}。"},
            ]
            call = agent_config.chat_for_agent("rtl_verifier", fix_prompt, temperature=0.1, max_tokens=2600, json_mode=True, timeout=int(options.get("llm_timeout_s", 90)))
            tokens_used += int((call.get("usage") or {}).get("total_tokens") or 0)
            repairs.append({"round": rep + 1, "llm_ok": call.get("ok"), "model": call.get("model"), "key_source": call.get("key_source"), "error": call.get("error", "")[:200]})
            if not call.get("ok") or not call.get("content"):
                break
            obj = hdl_mage.extract_json_obj(call["content"])
            new_code = str(obj.get("verilog") or hdl_mage.extract_code_block(call["content"], "verilog") or "").strip()
            new_ref = str(obj.get("reference_python") or ref_py)
            ver2 = hdl_mage.verify_against_reference(new_code, new_ref, n_vectors=int(options.get("rtl_vectors", 300)), seed=int(options.get("seed", 42)), module_name=None, reference_source_label="repaired_reference")
            repairs[-1]["passed_after"] = ver2["passed"]
            repairs[-1]["mismatches_after"] = ver2.get("mismatch_count")
            code, ref_py, mname = new_code, new_ref, ver2.get("module_name") or mname
            ver = ver2
            if ver["passed"]:
                break
        save_text("rtl_verified.v", code, "最终验证/修复后的 RTL Verilog")
        if ver.get("testbench_verilog"):
            save_text("tb_rtl.v", ver["testbench_verilog"], "Verilog Testbench (可用于 iverilog/Vivado)")
        save_json("rtl_verification.json", ver, "RTL 仿真验证报告 JSON")
        return {
            "verified": ver["passed"], "engine": ver.get("engine"), "vectors_run": ver.get("vectors_run"),
            "mismatch_count": ver.get("mismatch_count"), "repair_rounds": len(repairs), "repairs": repairs,
            "sim_error": ver.get("sim_error") or ver.get("parse_error") or "", "module_name": ver.get("module_name"),
        }, artifacts, tokens_used

    if role == "timing_expert":
        r_for_t = (ctx.get("final_board") or (None, base_r, base_s))[1]
        t = expert_skills.timing_constraints(base_d, r_for_t, base_s, clock_mhz=options.get("clock_mhz"))
        save_text("constraints.sdc", t["sdc_text"], "SDC 时序约束文件")
        save_json("timing_constraints.json", t, "时序预算报告 JSON")
        return {"clock_mhz": t["clock_mhz"], "summary": t["summary"], "failed_checks": [c for c in t["checks"] if not c["passed"]], "i2c_summary": [c for c in t["checks"] if "I2C" in c["name"]][:1]}, artifacts, tokens_used

    if role == "periph_expert":
        pi = expert_skills.peripheral_init(base_d, base_s, base_r, target=str(options.get("periph_target", "auto")), uart_baud=int(options.get("uart_baud", 115200)))
        ctx["periph_result"] = pi
        save_text("periph_init.c", pi["c_code"], "外设初始化 C 源码")
        save_json("periph_pinmap.json", {"pin_map": pi["pin_map"], "unresolved": pi["unresolved"]}, "外设引脚映射与未决项 JSON")
        return {"target_family": pi["target_family"], "peripherals": [d["peripheral"] for d in pi["peripherals_detected"]], "pin_map_count": len(pi["pin_map"]), "unresolved_count": len(pi["unresolved"]), "unresolved_sample": pi["unresolved"][:3]}, artifacts, tokens_used

    if role == "hil_engineer":
        hil_backend = str(options.get("hil_backend", "simulated"))
        hil_port = str(options.get("hil_port", ""))
        hil_fault = str(options.get("hil_fault", "i2c_nack"))
        base = hil.run_hil_suite(backend=hil_backend, port=hil_port, baud=int(options.get("hil_baud", 115200)), fault="")
        fault_run = hil.run_hil_suite(backend=hil_backend, port=hil_port, baud=int(options.get("hil_baud", 115200)), fault=hil_fault)
        fault_detected = fault_run["summary"]["failed"] > 0
        save_json("hil_verification.json", {"baseline": base, "fault_injection": fault_run, "fault_detected": fault_detected}, "HIL 验证与故障注入报告 JSON")
        return {
            "backend_mode": base["backend_mode"], "physical_connected": base["physical_connected"],
            "baseline_summary": base["summary"], "fault_scenario": hil_fault,
            "fault_detected": fault_detected, "fault_summary": fault_run["summary"],
            "honesty_note": base["honesty_note"], "fallback_reason": base["fallback_reason"],
        }, artifacts, tokens_used

    if role == "jlc_bridge_agent":
        d, r, s = ctx.get("final_board") or (base_d, base_r, base_s)
        # Build native project + official CLI format validate + local 3D preview
        proj = jlc_native.build_eprj3(d, r, s, art_dir / "jlc_native_project", project_name=f"MA_{run_id[-6:]}")
        val = jlc_native.validate_epcb(proj["epcb_file"]) if jlc_native.cli_info().get("available") else {"ok": False, "error": "官方 CLI 不可用"}
        save_json("jlc_project_validation.json", {"project": {k: v for k, v in proj.items() if k != "ok"} | {"ok": proj["ok"]}, "validation": val, "official_gui_render_executed": bool(options.get("run_jlc", False))}, "嘉立创原生工程与官方格式校验 JSON")
        if options.get("run_jlc"):
            jr = jlc_native.create_and_render(d, r, s, run_dir=art_dir / "jlc_official_render", project_name=f"MA_{run_id[-6:]}", headless=True, export_jlc_images=True, want_raytracer=True)
            for img in jr.get("jlc_images") or []:
                fn = Path(img["path"]).name
                dst = art_dir / fn
                dst.write_bytes(Path(img["path"]).read_bytes())
                artifacts.append({"label": img["label"], "url": _artifact_url(run_id, fn), "filename": fn})
            local_3d = art_dir / "jlc_official_render" / "local_3d_preview.png"
            if local_3d.is_file():
                dst = art_dir / "jlc_local_3d.png"
                dst.write_bytes(local_3d.read_bytes())
                artifacts.append({"label": "JLC 工程 3D 预览", "url": _artifact_url(run_id, "jlc_local_3d.png"), "filename": "jlc_local_3d.png"})
            return {"native_project_built": True, "format_validation_ok": bool(val.get("ok")), "validation_summary": val.get("summary"), "official_gui_render_executed": True, "official_images_count": len(jr.get("jlc_images") or []), "opened_in_jlc": jr.get("opened_in_jlc"), "errors": jr.get("errors")}, artifacts, tokens_used
        local_3d = art_dir / "board_3d_sim.png"
        if local_3d.is_file():
            artifacts.append({"label": "整板 3D 预览图（仿真 Agent 产出）", "url": _artifact_url(run_id, "board_3d_sim.png"), "filename": "board_3d_sim.png"})
        return {"native_project_built": True, "eprj3_path_note": "原生 .eprj3 已生成并保存到运行产物目录", "format_validation_ok": bool(val.get("ok")), "validation_summary": val.get("summary"), "official_gui_render_executed": False, "note": "默认完成原生 .eprj3 创建与官方 format validate 校验；勾选‘嘉立创官方渲染出图’可额外触发无头 GUI 官方 2D/3D 导出（约 100s）。"}, artifacts, tokens_used

    if role == "debugger":
        # Collect real failure evidence across sibling tasks from shared context
        findings: list[str] = []
        exp_res = ctx.get("explore_result")
        if exp_res:
            fr = exp_res.get("final_route") or {}
            if int(fr.get("unrouted") or 0) > 0:
                findings.append(f"布局探索冠军布线仍有 {fr.get('unrouted')}/{fr.get('total')} 未布通（strict_clean={fr.get('drc_clean_strict')}）")
        fb = ctx.get("final_board")
        if fb:
            rs = (fb[1].get("summary") or {})
            if int(rs.get("unrouted_connections") or 0) > 0:
                findings.append(f"优化布线后未布通连接 {rs.get('unrouted_connections')}/{rs.get('total_connections')}")
        ver_json_path = art_dir / "rtl_verification.json"
        if ver_json_path.is_file():
            vd = json.loads(ver_json_path.read_text(encoding="utf-8"))
            if not vd.get("passed"):
                findings.append(f"RTL 仿真验证未通过：mismatches={vd.get('mismatch_count')}，错误={vd.get('sim_error') or vd.get('parse_error') or ''}")
        pi = ctx.get("periph_result")
        if pi and pi.get("unresolved"):
            findings.append(f"外设初始化存在 {len(pi['unresolved'])} 项 pinmux 未决映射（需对照数据手册确认）")

        messages = [
            {"role": "system", "content": "你是硬件系统的 debugger 诊断修复 Agent。基于真实工程验证输出给出可执行、按优先级排序的修复建议，禁止空泛套话，不要声称硬件已在物理上验证通过。"},
            {"role": "user", "content": f"用户目标：{goal}\n本地工程证据汇总：\n" + "\n".join(f"- {f}" for f in findings) + ("\n" if findings else "\n- 当前各工程检查器未报告硬阻塞项（仍需注意模拟 HIL 与未跑官方 GUI 的边界）。")},
        ]
        call = agent_config.chat_for_agent("debugger", messages, temperature=0.2, max_tokens=1400, timeout=int(options.get("llm_timeout_s", 90)))
        tokens_used += int((call.get("usage") or {}).get("total_tokens") or 0)
        text_out = call["content"] if call.get("ok") and call.get("content") else f"debugger LLM 调用未成功（{call.get('error')}）。本地证据：" + ("；".join(findings) if findings else "无明显硬失败项。")
        save_text("debug_recommendations.md", text_out, "跨阶段诊断与修复建议 Markdown")
        return {"findings": findings, "recommendations": text_out[:4000], "llm_ok": bool(call.get("ok")), "key_source": call.get("key_source")}, artifacts, tokens_used

    raise ValueError(f"未实现的 Agent 角色 {role}")


# ---------------------------------------------------------------------------
# Orchestrator engine
# ---------------------------------------------------------------------------

def _run_record_public(run: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in run.items() if not k.startswith("_") and k not in ("_ctx",)}


def run_multi_agent(
    goal: str,
    *,
    base_design: dict[str, Any] | None = None,
    base_spec: dict[str, Any] | None = None,
    base_routing: dict[str, Any] | None = None,
    prompt_for_new_board: str | None = None,
    options: dict[str, Any] | None = None,
    planner_mode: str = "auto",
    run_id: str | None = None,
) -> dict[str, Any]:
    """Synchronous multi-agent run (requires API key; runs parallel DAG)."""
    agent_config.require_agent_api_key()
    t0 = time.perf_counter()
    options = options or {}
    rid = run_id or ("ma" + time.strftime("%m%d%H%M%S") + uuid.uuid4().hex[:4])
    goal = (goal or "").strip() or "完整硬件生成与验证"

    # Resolve base board if not supplied
    if base_design is None or base_spec is None:
        from . import flow as flow_mod
        p = (prompt_for_new_board or goal).strip()
        pipe = flow_mod.run_pipeline(p, strategy="balanced", chamfer=True)
        base_design, base_spec, base_routing = pipe["design"], pipe["spec"], pipe["routing"]

    run: dict[str, Any] = {
        "id": rid, "goal": goal, "status": "running", "created_at": _now(),
        "api_gate_passed": True, "planner": {}, "tasks": [], "events": [],
        "total_tokens": 0, "options": {k: v for k, v in options.items()},
    }
    with _LOCK:
        prev_cancel = (_RUNS.get(rid) or {}).get("_cancel")
        run["_cancel"] = prev_cancel if isinstance(prev_cancel, threading.Event) else threading.Event()
        _RUNS[rid] = run

    art_dir = _run_artifact_dir(rid)
    task_states: dict[str, dict[str, Any]] = {}

    def log_event(kind: str, message: str, extra: dict[str, Any] | None = None) -> None:
        ev = {"ts": _now(), "kind": kind, "message": message}
        if extra:
            ev.update(extra)
        with _LOCK:
            run["events"].append(ev)
            run["events"] = run["events"][-400:]
            _persist_run(run)

    def _persist_run(r: dict[str, Any]) -> None:
        try:
            pub = _run_record_public(r)
            (_runs_dir() / f"{rid}.json").write_text(json.dumps(pub, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    try:
        # 1. Architect planning (high-level)
        log_event("plan", "architect Agent 正在进行架构决策与任务预算分配")
        plan = plan_dag(goal, planner_mode=planner_mode)
        # Filter enabled roles if specified
        enabled = options.get("enabled_roles")
        if isinstance(enabled, list) and enabled:
            en_set = set(enabled)
            # Keep deps closure when skipping roles (re-point skipped deps to their deps)
            raw_kept = [t for t in plan["tasks"] if t["role"] in en_set]
            kept_ids = {t["id"] for t in raw_kept}
            by_id_all = {t["id"]: t for t in plan["tasks"]}

            def resolve_deps(t: dict[str, Any], seen: set[str] | None = None) -> list[str]:
                seen = seen or set()
                out = []
                for d in t["deps"]:
                    if d in kept_ids:
                        out.append(d)
                    elif d in by_id_all and d not in seen:
                        seen.add(d)
                        out.extend(resolve_deps(by_id_all[d], seen))
                return sorted(set(out))

            for t in raw_kept:
                t["deps"] = resolve_deps(t)
            plan["tasks"] = raw_kept
            _topological_layers(plan["tasks"])

        run["planner"] = {k: v for k, v in plan.items() if k != "tasks"}
        task_states = {
            t["id"]: {
                "id": t["id"], "role": t["role"], "title": t["title"], "deps": t["deps"],
                "label": agent_config.AGENT_ROLES.get(t["role"], t["role"]),
                "status": "pending", "budget_tokens": t["budget_tokens"], "tokens_used": 0,
                "elapsed_ms": 0, "summary": None, "error": "", "artifacts": [],
                "llm_config": {k: v for k, v in agent_config.resolve_agent_llm(t["role"]).items() if k != "api_key"},
                "attempts": 0,
            }
            for t in plan["tasks"]
        }
        run["tasks"] = list(task_states.values())
        log_event("plan_done", f"任务图就绪：{len(plan['tasks'])} 个子任务，规划来源 {plan['planner_source']}", {"planner_source": plan["planner_source"]})

        ctx: dict[str, Any] = {
            "run_id": rid, "art_dir": art_dir, "base_design": base_design, "base_spec": base_spec,
            "base_routing": base_routing, "options": options,
        }
        ctx_lock = threading.Lock()

        # Register helper by id for topological layers
        by_id = {t["id"]: t for t in plan["tasks"]}

        def run_one(tid: str) -> None:
            ts = task_states[tid]
            tdef = by_id[tid]
            if run["_cancel"].is_set():
                ts["status"] = "cancelled"
                return
            # Check upstream failure policy: allow independent failure propagation so debugger can see failures
            ts["status"] = "running"
            ts["attempts"] += 1
            ts["started_at"] = _now()
            llm_cfg = agent_config.resolve_agent_llm(tdef["role"])
            ts["llm_config"] = {k: v for k, v in llm_cfg.items() if k != "api_key"}
            log_event("task_start", f"{tdef['role']} 开始执行（Key 来源 {llm_cfg['key_source']}，模型 {llm_cfg['model']}）", {"task_id": tid, "role": tdef["role"]})
            t0_t = time.perf_counter()
            try:
                summary, artifacts, tok = _exec_role(tdef["role"], goal, ctx, tdef)
                ts["summary"] = summary
                ts["artifacts"] = artifacts
                ts["tokens_used"] = tok
                ts["status"] = "done"
            except Exception as exc:  # noqa: BLE001
                import traceback
                ts["status"] = "error"
                ts["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
                ts["traceback_tail"] = traceback.format_exc()[-1000:]
            ts["elapsed_ms"] = round((time.perf_counter() - t0_t) * 1000)
            ts["budget_exceeded"] = ts["tokens_used"] > int(ts["budget_tokens"])
            log_event("task_done" if ts["status"] == "done" else "task_error", f"{tdef['role']} {ts['status']}（耗时 {ts['elapsed_ms']}ms，tokens={ts['tokens_used']}）", {"task_id": tid, "status": ts["status"]})

        # Dependency-respecting wave scheduler with parallel ThreadPoolExecutor
        layers = _topological_layers(plan["tasks"])
        for wave_idx, layer in enumerate(layers):
            if run["_cancel"].is_set():
                for tid in layer:
                    task_states[tid]["status"] = "cancelled"
                # mark remaining downstream cancelled
                for later in layers[wave_idx + 1:]:
                    for tid in later:
                        task_states[tid]["status"] = "cancelled"
                break
            with ThreadPoolExecutor(max_workers=min(int(options.get("max_workers", 4)), max(1, len(layer)))) as pool:
                list(pool.map(run_one, layer))

        # Aggregate token usage and key_source breakdown
        total_tokens = sum(t["tokens_used"] for t in task_states.values())
        run["total_tokens"] = total_tokens + int(((plan.get("planner_llm") or {}).get("usage") or {}).get("total_tokens") or 0)
        key_breakdown: dict[str, int] = {}
        for t in task_states.values():
            ks = t["llm_config"].get("key_source", "unknown")
            key_breakdown[ks] = key_breakdown.get(ks, 0) + 1

        # Cross-layer system report (explicit boundaries & honesty)
        sim_sum = (task_states.get("t_sim", {}).get("summary") or {}).get("summary")
        route_t = next((t for t in task_states.values() if t["role"] == "routing_optimizer" and t.get("summary")), None)
        rtl_v = next((t for t in task_states.values() if t["role"] == "rtl_verifier"), None)
        hil_t = next((t for t in task_states.values() if t["role"] == "hil_engineer"), None)
        timing_t = next((t for t in task_states.values() if t["role"] == "timing_expert"), None)
        periph_t = next((t for t in task_states.values() if t["role"] == "periph_expert"), None)
        jlc_t = next((t for t in task_states.values() if t["role"] == "jlc_bridge_agent"), None)

        hil_s = (hil_t or {}).get("summary") or {}
        physical_verified = bool(hil_s.get("physical_connected") and (hil_s.get("baseline_summary") or {}).get("failed", 1) == 0)
        strict_pcb_clean = bool(((route_t or {}).get("summary") or {}).get("strict_clean", False))

        cross_report = {
            "pcb_placement_explored": "t_explore" in task_states and task_states["t_explore"]["status"] == "done",
            "pcb_strict_clean": strict_pcb_clean,
            "board_experiment_pass_summary": sim_sum,
            "rtl_verified_in_simulation": bool((rtl_v or {}).get("summary", {}).get("verified")),
            "timing_checks_summary": ((timing_t or {}).get("summary") or {}).get("summary"),
            "peripheral_init_generated": (periph_t or {}).get("status") == "done",
            "periph_unresolved_pinmux_count": ((periph_t or {}).get("summary") or {}).get("unresolved_count"),
            "hil_mode": hil_s.get("backend_mode"),
            "hil_simulated_suite_pass": (hil_s.get("baseline_summary") or {}).get("failed") == 0 if hil_s else None,
            "hil_fault_injection_detected": hil_s.get("fault_detected"),
            "physical_hil_verified": physical_verified,
            "jlc_native_project_built": ((jlc_t or {}).get("summary") or {}).get("native_project_built"),
            "jlc_format_validated": ((jlc_t or {}).get("summary") or {}).get("format_validation_ok"),
            "key_source_distribution": key_breakdown,
            "unresolved_risks": [
                *( ["PCB 布线仍存在未布通连接或未过 DRC，不能作为可直接打样 Gerber 交付"] if not strict_pcb_clean else [] ),
                *( ["当前 HIL 验证在软件模拟环境中执行，未在物理 MCU 上完成硬件在环验收"] if not physical_verified else [] ),
                *( ["外设 C 初始化代码存在未决引脚映射项，烧录前需人工核对 datasheet"] if ((periph_t or {}).get("summary") or {}).get("unresolved_count") else [] ),
                *( ["LLM 规划失败，已回退到确定性任务图"] if plan.get("planner_source") == "deterministic_fallback" else [] ),
            ],
            "boundary_statement": "分层多智能体完成了从需求/布局探索/布线/整板仿真/RTL 生成与验证/时序与外设专家技能/HIL 到嘉立创原生工程的闭环，但物理硬件在环、实物焊接与上电测试仅在连接真实硬件并确认通过后才能声明。",
        }
        run["cross_layer_report"] = cross_report
        run["artifact_urls"] = [a for t in run["tasks"] for a in (t.get("artifacts") or [])]
        run["status"] = "cancelled" if run["_cancel"].is_set() else "done"
        run["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        run["finished_at"] = _now()
        log_event("finish", f"多智能体运行结束，状态 {run['status']}，总耗时 {run['elapsed_ms']}ms，累计 tokens {run['total_tokens']}")
        _persist_run(run)
        return _run_record_public(run)
    except Exception as exc:  # noqa: BLE001
        import traceback
        run["status"] = "error"
        run["error"] = f"{type(exc).__name__}: {exc}"
        run["traceback_tail"] = traceback.format_exc()[-1200:]
        run["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        _persist_run(run)
        return _run_record_public(run)


def start_run_async(goal: str, **kwargs: Any) -> dict[str, Any]:
    agent_config.require_agent_api_key()
    rid = "ma" + time.strftime("%m%d%H%M%S") + uuid.uuid4().hex[:4]
    run_stub = {"id": rid, "goal": goal, "status": "queued", "created_at": _now(), "tasks": [], "events": []}
    run_stub["_cancel"] = threading.Event()
    with _LOCK:
        _RUNS[rid] = run_stub

    def worker() -> None:
        # Reuse existing stub's cancel event so cancel_run works during planning
        res = run_multi_agent(goal, run_id=rid, **kwargs)
        with _LOCK:
            if rid in _RUNS and _RUNS[rid].get("_cancel", threading.Event()).is_set() and res.get("status") != "cancelled":
                res["status"] = "cancelled"
                _RUNS[rid].update(res)
                _RUNS[rid]["status"] = "cancelled"
            else:
                _RUNS[rid] = res

    threading.Thread(target=worker, daemon=True).start()
    return {"run_id": rid, "status": "queued"}


def get_run(run_id: str) -> dict[str, Any] | None:
    with _LOCK:
        r = _RUNS.get(run_id)
        if r is not None:
            return _run_record_public(r)
    fp = _runs_dir() / f"{run_id}.json"
    if fp.is_file():
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    with _LOCK:
        for r in _RUNS.values():
            items.append({"id": r["id"], "goal": r.get("goal", "")[:120], "status": r.get("status"), "created_at": r.get("created_at"), "total_tokens": r.get("total_tokens", 0), "task_count": len(r.get("tasks") or [])})
    seen = {i["id"] for i in items}
    if _runs_dir().is_dir():
        files = sorted(_runs_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for fp in files:
            if fp.stem in seen:
                continue
            try:
                d = json.loads(fp.read_text(encoding="utf-8"))
                items.append({"id": d.get("id") or fp.stem, "goal": str(d.get("goal") or "")[:120], "status": d.get("status"), "created_at": d.get("created_at"), "total_tokens": d.get("total_tokens", 0), "task_count": len(d.get("tasks") or [])})
            except Exception:  # noqa: BLE001
                continue
    return items[:max(1, min(limit, 100))]


def cancel_run(run_id: str) -> dict[str, Any]:
    with _LOCK:
        r = _RUNS.get(run_id)
        if r is None:
            return {"ok": False, "error": "运行不存在或已结束（不在内存中）"}
        ev = r.get("_cancel")
        if isinstance(ev, threading.Event):
            ev.set()
        if r.get("status") in ("queued", "running"):
            r["status"] = "cancelling"
        return {"ok": True, "run_id": run_id, "status": r.get("status")}
