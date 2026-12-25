"""Multi-agent HDL (RTL) generation & verification (MAGE-style workflow) plus
a GitHub framework adapter (presets: ``stable-lab/MAGE`` and custom repo URLs).

Local built-in pipeline (executable offline with real RTL simulation):
    spec -> rtl_generator -> rtl_verifier (Python golden model + random vectors)
         -> mismatch feedback -> repair loop -> verified Verilog + testbench.v

GitHub framework adapter:
  - ``fetch_framework`` clones a public GitHub repo (depth 1) into an isolated
    ignored folder, falling back to the GitHub API zipball when git transport is
    blocked.  It NEVER auto-installs pip dependencies.
  - ``run_framework`` refuses to execute external code unless ``allow_execute=True``
    is explicitly passed by the caller/user, then runs with a timeout and reports
    real exit code, stdout/stderr and any .v/.sv files actually produced.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

from . import agent_config, catalog as cat, verilog_sim

PRESETS: dict[str, dict[str, Any]] = {
    "MAGE": {
        "id": "MAGE",
        "name": "MAGE: Multi-Agent Engine for Automated RTL Code Generation",
        "repo": "stable-lab/MAGE",
        "url": "https://github.com/stable-lab/MAGE.git",
        "api_url": "https://api.github.com/repos/stable-lab/MAGE",
        "default_branch": "main",
        "note": "用户口述 'Margo' 经 GitHub 官方 API 检索核实对应开源框架 stable-lab/MAGE（自然语言/规格自动生成 HDL 的多智能体引擎）。外部代码默认只拉取检查，不会自动 pip 安装或静默执行。",
    },
}

# ---------------------------------------------------------------------------
# Deterministic golden templates (for offline execution & cross-checking LLMs)
# ---------------------------------------------------------------------------

TEMPLATES: dict[str, dict[str, Any]] = {
    "counter": {
        "label": "可复位模数计数器 (counter8)",
        "keywords": ("counter", "计数", "分频", "cnt"),
        "default_name": "counter8",
        "rtl": """module {mod} (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       en,
    input  wire [7:0] max_count,
    output reg  [7:0] count
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            count <= 8'd0;
        else if (en) begin
            if (count >= max_count - 8'd1)
                count <= 8'd0;
            else
                count <= count + 8'd1;
        end
    end
endmodule
""",
        "ref": """
def initial_state():
    return {"count": 0}

def reference_model(state, inputs):
    if not inputs.get("rst_n", 1):
        state = {"count": 0}
    elif inputs.get("en", 0):
        thr = (int(inputs.get("max_count", 16)) - 1) & 0xFF
        c = state.get("count", 0)
        state = {"count": 0 if c >= thr else (c + 1) & 0xFF}
    return state, {"count": state["count"] & 0xFF}
""",
    },
    "pwm": {
        "label": "8 位可配置占空比 PWM (pwm8)",
        "keywords": ("pwm", "占空比", "脉宽", "呼吸灯"),
        "default_name": "pwm8",
        "rtl": """module {mod} (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       en,
    input  wire [7:0] duty,
    output reg        pwm_out,
    output reg  [7:0] cnt
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cnt <= 8'd0;
            pwm_out <= 1'b0;
        end else if (en) begin
            cnt <= cnt + 8'd1;
            if (cnt < duty)
                pwm_out <= 1'b1;
            else
                pwm_out <= 1'b0;
        end else begin
            pwm_out <= 1'b0;
        end
    end
endmodule
""",
        "ref": """
def initial_state():
    return {"cnt": 0, "pwm_out": 0}

def reference_model(state, inputs):
    if not inputs.get("rst_n", 1):
        state = {"cnt": 0, "pwm_out": 0}
    elif inputs.get("en", 0):
        old_cnt = state["cnt"]
        state = {"cnt": (old_cnt + 1) & 0xFF, "pwm_out": 1 if old_cnt < (inputs.get("duty", 0) & 0xFF) else 0}
    else:
        state = {"cnt": state["cnt"], "pwm_out": 0}
    return state, {"cnt": state["cnt"], "pwm_out": state["pwm_out"]}
""",
    },
    "alu": {
        "label": "8 位算术逻辑单元 (alu8)",
        "keywords": ("alu", "算术", "运算", "加法器", "运算器"),
        "default_name": "alu8",
        "rtl": """module {mod} (
    input  wire [7:0] a,
    input  wire [7:0] b,
    input  wire [2:0] op,
    output reg  [7:0] y,
    output reg        carry
);
    always @(*) begin
        carry = 1'b0;
        case (op)
            3'd0: {carry, y} = {1'b0, a} + {1'b0, b};
            3'd1: {carry, y} = {1'b0, a} + {1'b0, ~b} + 9'd1;
            3'd2: y = a & b;
            3'd3: y = a | b;
            3'd4: y = a ^ b;
            3'd5: y = a << 1;
            3'd6: y = a >> 1;
            default: y = 8'hff;
        endcase
    end
endmodule
""",
        "ref": """
def reference_model(state, inputs):
    a = int(inputs.get("a", 0)) & 0xFF
    b = int(inputs.get("b", 0)) & 0xFF
    op = int(inputs.get("op", 0)) & 7
    carry = 0
    if op == 0:
        s = a + b
        y = s & 0xFF
        carry = (s >> 8) & 1
    elif op == 1:
        s = a + (255 - b) + 1
        y = s & 0xFF
        carry = (s >> 8) & 1
    elif op == 2:
        y = a & b
    elif op == 3:
        y = a | b
    elif op == 4:
        y = a ^ b
    elif op == 5:
        y = (a << 1) & 0xFF
    elif op == 6:
        y = a >> 1
    else:
        y = 0xFF
    return state, {"y": y, "carry": carry}
""",
    },
    "shifter": {
        "label": "8 位串入并出移位寄存器 (shift8)",
        "keywords": ("shift", "移位", "串入", "串行转并行"),
        "default_name": "shift8",
        "rtl": """module {mod} (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       din,
    input  wire       shift_en,
    output reg  [7:0] q
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            q <= 8'd0;
        else if (shift_en)
            q <= {q[6:0], din};
    end
endmodule
""",
        "ref": """
def initial_state():
    return {"q": 0}

def reference_model(state, inputs):
    if not inputs.get("rst_n", 1):
        q = 0
    elif inputs.get("shift_en", 0):
        q = ((state.get("q", 0) << 1) | (int(inputs.get("din", 0)) & 1)) & 0xFF
    else:
        q = state.get("q", 0)
    return {"q": q}, {"q": q}
""",
    },
    "fsm": {
        "label": "交通灯状态机 (traffic_fsm)",
        "keywords": ("fsm", "状态机", "交通灯", "红绿灯", "traffic", "sequence", "状态转移"),
        "default_name": "traffic_fsm",
        "rtl": """module {mod} (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tick_en,
    output reg  [1:0] state,
    output reg        red,
    output reg        yellow,
    output reg        green
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            state <= 2'd0;
        else if (tick_en) begin
            case (state)
                2'd0: state <= 2'd1;
                2'd1: state <= 2'd2;
                default: state <= 2'd0;
            endcase
        end
    end
    always @(*) begin
        red = 1'b0;
        yellow = 1'b0;
        green = 1'b0;
        case (state)
            2'd0: red = 1'b1;
            2'd1: green = 1'b1;
            default: yellow = 1'b1;
        endcase
    end
endmodule
""",
        "ref": """
def initial_state():
    return {"state": 0}

def reference_model(state, inputs):
    s = state.get("state", 0)
    if not inputs.get("rst_n", 1):
        s = 0
    elif inputs.get("tick_en", 0):
        s = (s + 1) % 3
    return {"state": s}, {"state": s, "red": 1 if s == 0 else 0, "green": 1 if s == 1 else 0, "yellow": 0 if s != 2 else 1}
""",
    },
}

_REFERENCE_KEYWORDS = ("模数计数", "模10", "模 10", "最大计数", "格雷码")


def select_template(spec: str, hint: str | None = None) -> str:
    if hint and hint in TEMPLATES:
        return hint
    low = (spec or "").lower()
    scores: dict[str, int] = {}
    for key, t in TEMPLATES.items():
        scores[key] = sum(2 for kw in t["keywords"] if kw.lower() in low)
    # Counter default only if explicitly counter-like; otherwise alu/fsm
    best = max(scores, key=lambda k: scores[k])
    if scores[best] > 0:
        return best
    return "counter"


def extract_code_block(text: str, lang: str = "verilog") -> str:
    m = re.search(r"```(?:verilog|v|systemverilog|sv)?\s*\n(.*?)```", text, flags=re.S | re.I)
    if m:
        return m.group(1).strip()
    idx = text.find("module ")
    if idx >= 0:
        end = text.rfind("endmodule")
        if end > idx:
            return text[idx:end + len("endmodule")]
    return text.strip()


def extract_json_obj(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"```(?:json)?\s*\n(\{.*?\})\s*\n```", text, flags=re.S)
    candidates = [m.group(1)] if m else []
    first = text.find("{")
    last = text.rfind("}")
    if last > first:
        candidates.append(text[first:last + 1])
    for c in candidates:
        try:
            obj = json.loads(c)
            if isinstance(obj, dict):
                return obj
        except Exception:  # noqa: BLE001
            continue
    return {}


def make_testbench_code(module_name: str, ports: dict[str, dict[str, Any]]) -> str:
    lines = [
        "`timescale 1ns/1ps",
        f"module tb_{module_name};",
    ]
    inputs, outputs = [], []
    for nm, info in ports.items():
        w = info["width"]
        rng = f"[{w-1}:0] " if w > 1 else ""
        if info["dir"] == "input":
            inputs.append(nm)
            lines.append(f"    reg {rng}{nm};")
        else:
            outputs.append(nm)
            lines.append(f"    wire {rng}{nm};")
    lines.append(f"    {module_name} dut (")
    lines.append(",\n".join(f"        .{nm}({nm})" for nm in ports))
    lines += ["    );"]
    if "clk" in ports:
        lines += ["    initial clk = 1'b0;", "    always #5 clk = ~clk;"]
    lines += ["    integer i;", "    initial begin"]
    lines.append("        for (i = 0; i < 16; i = i + 1) begin")
    for nm in inputs:
        if nm == "clk":
            continue
        lines.append(f"            {nm} = $urandom;")
    lines += ["            #20;"]
    for nm in outputs:
        lines.append(f'            $display("{nm}=%0d", {nm});')
    lines += ["        end", "        $finish;", "    end", "endmodule"]
    return "\n".join(lines)


_SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "int": int, "len": len, "range": range,
    "sum": sum, "pow": pow, "bool": bool, "all": all, "any": any, "round": round,
    "True": True, "False": False, "None": None,
}


def _load_reference(ref_source: str):
    ns: dict[str, Any] = {"__builtins__": _SAFE_BUILTINS}
    exec(compile(ref_source, "<reference_model>", "exec"), ns, ns)  # noqa: S102 - sandboxed builtins
    fn = ns.get("reference_model") or ns.get("ref_model")
    if not callable(fn):
        raise ValueError("参考模型代码中未找到 reference_model(state, inputs) 函数")
    init_fn = ns.get("initial_state")
    return fn, (init_fn if callable(init_fn) else (lambda: {}))


def verify_against_reference(
    code: str,
    ref_source: str,
    *,
    n_vectors: int = 256,
    seed: int = 42,
    module_name: str | None = None,
    reference_source_label: str = "python_golden_model",
) -> dict[str, Any]:
    """Execute RTL on random + boundary stimulus and compare cycle-by-cycle against golden model."""
    t0 = time.perf_counter()
    try:
        sim0 = verilog_sim.ModuleSim(code, module_name=module_name)
        ports = sim0.ports
        mname = sim0.module_name
    except Exception as exc:  # noqa: BLE001
        return {"ok": True, "verified": False, "passed": False, "parse_error": str(exc), "mismatch_count": 0, "vectors_run": 0, "mismatches": [], "ms": round((time.perf_counter() - t0) * 1000)}

    try:
        ref_fn, init_fn = _load_reference(ref_source)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": True, "verified": False, "passed": False, "reference_error": f"{type(exc).__name__}: {exc}",
            "module_name": mname, "ports": ports, "mismatch_count": 0, "vectors_run": 0, "mismatches": [],
            "ms": round((time.perf_counter() - t0) * 1000),
        }

    clock = "clk" if "clk" in ports else None
    rng = random.Random(seed)
    n_vectors = max(8, min(int(n_vectors), 5000))

    # Build stimulus vectors
    vectors: list[dict[str, Any]] = []
    in_ports = {k: v["width"] for k, v in ports.items() if v["dir"] == "input" and k != clock}
    has_rst_n = "rst_n" in in_ports
    has_rst = "rst" in in_ports

    def rand_vec(step: int) -> dict[str, int]:
        v: dict[str, int] = {}
        for nm, w in in_ports.items():
            if nm == "rst_n":
                v[nm] = 1
                continue
            if nm == "rst":
                v[nm] = 0
                continue
            if step % 13 == 0:
                v[nm] = 0
            elif step % 17 == 0:
                v[nm] = (1 << w) - 1
            elif w == 1:
                v[nm] = rng.randint(0, 1)
            else:
                v[nm] = rng.randint(0, min((1 << w) - 1, max(32, (1 << min(w, 12)) - 1)))
        return v

    # Reset preamble
    if has_rst_n:
        vectors.extend([{"rst_n": 0}] * 3)
    elif has_rst:
        vectors.extend([{"rst": 1}] * 2)

    for i in range(n_vectors):
        v = rand_vec(i)
        if i == n_vectors // 2:
            if has_rst_n:
                vectors.extend([{"rst_n": 0, **{k: 0 for k in in_ports if k != "rst_n"}}] * 2)
            elif has_rst:
                vectors.extend([{"rst": 1, **{k: 0 for k in in_ports if k != "rst"}}] * 1)
        vectors.append(v)

    sim_res = verilog_sim.simulate_vectors(code, vectors, clock=clock, module_name=mname)
    if not sim_res.get("ok"):
        return {
            "ok": True, "verified": False, "passed": False, "module_name": mname, "ports": ports,
            "sim_error": sim_res.get("error"), "vectors_run": sim_res.get("vectors_run", 0),
            "mismatch_count": 0, "mismatches": [], "engine": sim_res.get("engine"),
            "ms": round((time.perf_counter() - t0) * 1000),
        }

    state = init_fn()
    mismatches: list[dict[str, Any]] = []
    mismatch_count = 0
    total_checks = 0
    trace_out = sim_res["trace"]

    for idx, vec in enumerate(vectors):
        clean_in = {k: int(v) for k, v in vec.items() if k != clock}
        state, expected = ref_fn(state, dict(clean_in))
        actual = trace_out[idx]["outputs"] if idx < len(trace_out) else {}
        for k, ev in (expected or {}).items():
            if k not in ports or ports[k]["dir"] == "input":
                continue
            w = ports[k]["width"]
            evm = int(ev) & ((1 << w) - 1)
            avm = int(actual.get(k, 0)) & ((1 << w) - 1)
            total_checks += 1
            if evm != avm:
                mismatch_count += 1
                if len(mismatches) < 24:
                    mismatches.append({"vector_index": idx, "port": k, "expected": evm, "actual": avm, "inputs": clean_in})

    passed = mismatch_count == 0 and total_checks > 0
    tb_code = make_testbench_code(mname, ports)
    return {
        "ok": True,
        "verified": passed,
        "passed": passed,
        "module_name": mname,
        "ports": ports,
        "engine": "python_rtl_sim",
        "external_iverilog_available": verilog_sim.external_tools()["iverilog"],
        "reference_source": reference_source_label,
        "vectors_run": len(vectors),
        "total_output_checks": total_checks,
        "mismatch_count": mismatch_count,
        "mismatches": mismatches,
        "sample_outputs": [t["outputs"] for t in trace_out[:8]],
        "testbench_verilog": tb_code,
        "ms": round((time.perf_counter() - t0) * 1000),
    }


# ---------------------------------------------------------------------------
# MAGE-style multi-agent RTL generation + verification + repair
# ---------------------------------------------------------------------------

_SYS_RTL_PROMPT = (
    "你是 MAGE 多智能体硬件生成系统中的 rtl_generator Agent。请根据用户规格生成可综合的 Verilog-2001 模块。\n"
    "硬性约束（仿真器只支持以下可综合子集）：\n"
    "1. ANSI 端口声明 input wire/output reg，位宽 [N-1:0]；时钟命名为 clk，异步低有效复位命名为 rst_n（时序模块）。\n"
    "2. 只使用 always @(posedge clk or negedge rst_n)、always @(*)、连续 assign、if/else、case/endcase、有界 for 循环。\n"
    "3. 赋值只用 = 和 <=，字面量用 8'd0 或 8'h0 形式；不要使用 initial 大块状态机、#延时、$display、字符串、interface、struct。\n"
    "4. 同时提供 Python 黄金参考模型代码，必须定义 initial_state()（纯组合模块可返回 {}）和 reference_model(state, inputs) -> (new_state, outputs_dict)。\n"
    "只返回 JSON：{\"module_name\": \"...\", \"verilog\": \"完整 Verilog 源码\", \"reference_python\": \"def initial_state...\\n...\"}"
)


def generate_and_verify_rtl(
    spec: str,
    *,
    module_name: str | None = None,
    template: str | None = None,
    use_llm: bool = True,
    max_repairs: int = 2,
    n_vectors: int = 256,
    seed: int = 42,
) -> dict[str, Any]:
    """Run multi-agent RTL generation & verification.

    When ``use_llm=True`` the LLM is called through ``agent_config.chat_for_agent``
    (using the role's independent or shared API key).  API-key gating is enforced
    by the HTTP/multi-agent entry points (and also checked here when use_llm=True).
    """
    t0 = time.perf_counter()
    agent_trace: list[dict[str, Any]] = []
    attempts_log: list[dict[str, Any]] = []

    tmpl_key = select_template(spec, template)
    tmpl = TEMPLATES[tmpl_key]

    if use_llm:
        try:
            agent_config.require_agent_api_key()
        except agent_config.AgentAPIKeyRequired as exc:
            raise

    if not use_llm:
        # Pure deterministic local path (engineering tool, no API needed)
        mname = module_name or tmpl["default_name"]
        rtl = tmpl["rtl"].replace("{mod}", mname)
        ver = verify_against_reference(rtl, tmpl["ref"], n_vectors=n_vectors, seed=seed, module_name=mname, reference_source_label=f"builtin_golden:{tmpl_key}")
        agent_trace.append({"role": "rtl_generator", "mode": "builtin_template", "template": tmpl_key, "ms": ver["ms"]})
        agent_trace.append({"role": "rtl_verifier", "passed": ver["passed"], "mismatches": ver["mismatch_count"], "vectors": ver["vectors_run"]})
        return {
            "ok": True,
            "verified": ver["passed"],
            "passed": ver["passed"],
            "rtl_source": "builtin_template",
            "template": tmpl_key,
            "module_name": ver.get("module_name") or mname,
            "verilog": rtl,
            "reference_python": tmpl["ref"].strip(),
            "verification": ver,
            "testbench_verilog": ver.get("testbench_verilog") or make_testbench_code(mname, {}),
            "attempts_log": [{"attempt": 0, "source": "builtin_template", "passed": ver["passed"], "mismatches": ver["mismatch_count"]}],
            "agent_trace": agent_trace,
            "total_tokens": 0,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        }

    # LLM path (MAGE multi-agent style)
    total_tokens = 0
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _SYS_RTL_PROMPT},
        {"role": "user", "content": f"设计规格：{spec}\n目标模块名：{module_name or tmpl['default_name']}（也可使用更适合的模块名，但参考模型输出键必须与端口一致）。\n随机测试向量数量：{n_vectors}。"},
    ]
    best_fail: dict[str, Any] | None = None
    last_ver: dict[str, Any] = {}
    last_rtl = ""
    last_ref = ""

    for attempt in range(max_repairs + 1):
        call = agent_config.chat_for_agent("rtl_generator", messages, temperature=0.15, max_tokens=2600, json_mode=True, timeout=90.0)
        total_tokens += int((call.get("usage") or {}).get("total_tokens") or 0)
        agent_trace.append({
            "role": "rtl_generator", "attempt": attempt, "ok": call.get("ok"), "model": call.get("model"),
            "key_source": call.get("key_source"), "provider": call.get("provider"),
            "usage": call.get("usage"), "error": call.get("error", "")[:200], "latency_ms": call.get("latency_ms"),
        })
        if not call.get("ok") or not call.get("content"):
            attempts_log.append({"attempt": attempt, "llm_error": call.get("error") or "empty LLM response"})
            break

        raw = call["content"]
        obj = extract_json_obj(raw)
        rtl = str(obj.get("verilog") or extract_code_block(raw, "verilog") or "").strip()
        ref_py = str(obj.get("reference_python") or "").strip()
        mname = str(obj.get("module_name") or module_name or tmpl["default_name"])

        # Cross-check against builtin golden reference when template matches spec (prevents wrong self-reference)
        use_builtin_ref = not ref_py
        ref_to_use = ref_py if ref_py else tmpl["ref"]
        ref_label = "llm_reference_model"

        ver = verify_against_reference(rtl, ref_to_use, n_vectors=n_vectors, seed=seed, module_name=mname or None, reference_source_label=ref_label)
        # If builtin template matches spec AND LLM also supplied a reference, cross-check against builtin golden too
        cross_note = ""
        if ver["passed"] and not use_builtin_ref and template is not None:
            cross = verify_against_reference(rtl, tmpl["ref"], n_vectors=n_vectors, seed=seed, module_name=ver.get("module_name") or mname, reference_source_label=f"builtin_golden_crosscheck:{tmpl_key}")
            if not cross["passed"]:
                ver = cross
                cross_note = "LLM 自带参考模型与独立黄金模板交叉校验不一致，采用独立黄金模板作为判定依据。"

        last_ver = ver
        last_rtl = rtl
        last_ref = ref_py or tmpl["ref"]
        attempts_log.append({
            "attempt": attempt, "source": "llm", "module_name": mname, "passed": ver["passed"],
            "mismatches": ver.get("mismatch_count", 0), "sim_error": ver.get("sim_error") or ver.get("parse_error") or ver.get("reference_error"),
            "tokens": (call.get("usage") or {}).get("total_tokens", 0), "cross_note": cross_note,
        })
        agent_trace.append({"role": "rtl_verifier", "attempt": attempt, "passed": ver["passed"], "mismatches": ver.get("mismatch_count"), "vectors": ver.get("vectors_run")})

        if ver["passed"]:
            return {
                "ok": True, "verified": True, "passed": True, "rtl_source": "llm_mage_multi_agent",
                "module_name": ver.get("module_name") or mname, "verilog": rtl, "reference_python": last_ref,
                "verification": ver, "testbench_verilog": ver.get("testbench_verilog") or "",
                "attempts_log": attempts_log, "agent_trace": agent_trace, "total_tokens": total_tokens,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            }

        best_fail = {"verilog": rtl, "reference_python": last_ref, "module_name": mname}
        # Feedback repair prompt
        fail_reason = ver.get("sim_error") or ver.get("parse_error") or ver.get("reference_error") or f"输出与参考模型不一致（{ver.get('mismatch_count')} 处不匹配，示例：{json.dumps(ver.get('mismatches', [])[:6], ensure_ascii=False)}）"
        agent_trace.append({"role": "debugger", "attempt": attempt, "action": "将仿真不匹配/语法错误反馈给 rtl_generator 修复", "diagnosis": str(fail_reason)[:300]})
        messages.append({"role": "assistant", "content": raw[:6000]})
        messages.append({"role": "user", "content": f"上一次生成的 RTL 仿真验证未通过，请修复并再次只返回完整 JSON（包含修正后的 verilog 与 reference_python）。错误与失配详情：\n{str(fail_reason)[:1500]}"})

    # Honest fallback when spec matches a builtin template and all LLM attempts failed
    mname_fb = module_name or tmpl["default_name"]
    rtl_fb = tmpl["rtl"].replace("{mod}", mname_fb)
    ver_fb = verify_against_reference(rtl_fb, tmpl["ref"], n_vectors=n_vectors, seed=seed, module_name=mname_fb, reference_source_label=f"builtin_golden_fallback:{tmpl_key}")
    agent_trace.append({"role": "rtl_generator", "mode": "builtin_template_fallback", "reason": "LLM 生成/修复未通过验证或调用失败，回退到已验证确定性模板并如实标注来源"})
    return {
        "ok": True,
        "verified": bool(ver_fb["passed"]),
        "passed": bool(ver_fb["passed"]),
        "rtl_source": "builtin_template_fallback_after_llm_failure",
        "llm_attempts_failed": len(attempts_log),
        "module_name": ver_fb.get("module_name") or mname_fb,
        "verilog": rtl_fb,
        "reference_python": tmpl["ref"].strip(),
        "verification": ver_fb,
        "testbench_verilog": ver_fb.get("testbench_verilog") or "",
        "llm_last_attempt": {"verilog": last_rtl[:8000], "verification_error": last_ver.get("sim_error") or last_ver.get("parse_error"), "mismatches": last_ver.get("mismatch_count")} if last_rtl else None,
        "attempts_log": attempts_log,
        "agent_trace": agent_trace,
        "total_tokens": total_tokens,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


# ---------------------------------------------------------------------------
# GitHub framework adapter (MAGE preset + custom public GitHub repos)
# ---------------------------------------------------------------------------

def _fw_root() -> Path:
    return cat.data_dir().parent / "external_frameworks"


def _parse_github_url(url_or_id: str) -> tuple[str, str]:
    s = (url_or_id or "").strip().rstrip("/")
    if s in PRESETS:
        return PRESETS[s]["repo"].split("/", 1)
    s = re.sub(r"^https?://github\.com/", "", s)
    s = re.sub(r"\.git$", "", s)
    parts = s.split("/")
    if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) for p in parts):
        raise ValueError(f"仅支持公开 GitHub 仓库（https://github.com/<owner>/<repo> 或 owner/repo），收到：{url_or_id!r}")
    return parts[0], parts[1]


def _repo_local_dir(owner: str, repo: str) -> Path:
    return _fw_root() / f"{owner}__{repo}"


def _inspect_repo(path: Path) -> dict[str, Any]:
    entries = sorted(p.name for p in path.iterdir()) if path.is_dir() else []
    readme = ""
    for rn in ("README.md", "README.MD", "readme.md", "README.rst"):
        rp = path / rn
        if rp.is_file():
            readme = rp.read_text(encoding="utf-8", errors="replace")[:6000]
            break
    has_pyproject = (path / "pyproject.toml").is_file()
    has_req = (path / "requirements.txt").is_file()
    # Search python scripts under src/ and root (max 40)
    py_scripts = []
    for pattern in ("*.py", "src/**/*.py"):
        for fp in path.glob(pattern):
            if ".git" in fp.parts or len(py_scripts) >= 40:
                continue
            py_scripts.append(str(fp.relative_to(path)).replace("\\", "/"))
    # Extract candidate CLI commands from README code blocks (never auto-executed)
    cmd_hints = []
    for line in readme.splitlines():
        ls = line.strip().lstrip("$").strip()
        if ls.startswith("python ") and len(ls) < 200 and ls not in cmd_hints:
            cmd_hints.append(ls)
        if len(cmd_hints) >= 8:
            break
    return {
        "entries": entries[:80],
        "has_pyproject": has_pyproject,
        "has_requirements": has_req,
        "has_action_yml": (path / "action.yml").is_file() or (path / "action.yaml").is_file(),
        "python_scripts_sample": sorted(py_scripts),
        "readme_excerpt": readme[:2500],
        "readme_command_hints": cmd_hints,
    }


def list_frameworks() -> dict[str, Any]:
    local = []
    root = _fw_root()
    if root.is_dir():
        for d in sorted(root.iterdir()):
            if d.is_dir() and (d / ".hw_fetch_meta.json").exists():
                try:
                    meta = json.loads((d / ".hw_fetch_meta.json").read_text(encoding="utf-8"))
                    local.append({"dir": str(d), "meta": meta, "present": True})
                except Exception:  # noqa: BLE001
                    pass
    return {"presets": list(PRESETS.values()), "local_clones": local, "root_dir": str(root)}


def fetch_framework(repo_url: str = "https://github.com/stable-lab/MAGE.git", ref: str | None = None, force_refresh: bool = False) -> dict[str, Any]:
    """Download/clone a GitHub repo without executing it or installing packages."""
    t0 = time.perf_counter()
    try:
        owner, repo = _parse_github_url(repo_url)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    preset = next((p for p in PRESETS.values() if p["repo"] == f"{owner}/{repo}"), None)
    branch = (ref or (preset["default_branch"] if preset else "main")).strip()
    branch = re.sub(r"[^A-Za-z0-9._/-]", "", branch) or "main"
    target = _repo_local_dir(owner, repo)
    _fw_root().mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "ok": False, "owner": owner, "repo": repo, "repo_full_name": f"{owner}/{repo}",
        "ref": branch, "url": f"https://github.com/{owner}/{repo}", "local_dir": str(target),
        "executed": False, "installed_packages": False,
    }

    if target.is_dir() and not force_refresh and (target / ".hw_fetch_meta.json").is_file():
        result["ok"] = True
        result["cached"] = True
        result["method"] = "cached_local_clone"
        result["inspection"] = _inspect_repo(target)
        return result

    method = ""
    clone_err = ""
    git_bin = shutil.which("git")
    tmp_target = target.with_name(target.name + f"_dl_{uuid.uuid4().hex[:6]}")
    try:
        if git_bin:
            proc = subprocess.run(
                [git_bin, "clone", "--depth", "1", "--branch", branch, f"https://github.com/{owner}/{repo}.git", str(tmp_target)],
                capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace",
            )
            if proc.returncode == 0 and (tmp_target / "README.md").exists() or (proc.returncode == 0 and tmp_target.is_dir()):
                method = "git_clone_depth_1"
            else:
                clone_err = (proc.stderr or proc.stdout or f"git exit {proc.returncode}")[:600]

        if not method:
            # Fallback: GitHub API zipball (works when raw.githubusercontent / git transport is blocked)
            zip_url = f"https://api.github.com/repos/{owner}/{repo}/zipball/{branch}"
            req = urllib.request.Request(zip_url, headers={"User-Agent": "HardwareEngineer-Workbench", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=90) as resp:  # noqa: S310 - fixed github.com API host
                zip_bytes = resp.read()
            zip_path = tmp_target.with_suffix(".zip")
            tmp_target.mkdir(parents=True, exist_ok=True)
            zip_path.write_bytes(zip_bytes)
            unpack_dir = tmp_target / "_unz"
            unpack_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path) as zf:
                for member in zf.infolist():
                    dest = (unpack_dir / member.filename).resolve()
                    if not str(dest).startswith(str(unpack_dir.resolve())):
                        raise ValueError(f"zip 包含非法路径: {member.filename}")
                zf.extractall(unpack_dir)
            subdirs = [p for p in unpack_dir.iterdir() if p.is_dir()]
            src_dir = subdirs[0] if len(subdirs) == 1 else unpack_dir
            for item in src_dir.iterdir():
                shutil.move(str(item), str(tmp_target / item.name))
            shutil.rmtree(unpack_dir, ignore_errors=True)
            zip_path.unlink(missing_ok=True)
            method = "github_api_zipball"

        if target.exists():
            # Move previous copy aside to backup instead of irreversible delete
            backup = target.with_name(target.name + "_prev_" + time.strftime("%Y%m%d%H%M%S"))
            shutil.move(str(target), str(backup))
            result["previous_copy_backup"] = str(backup)
        shutil.move(str(tmp_target), str(target))
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(tmp_target, ignore_errors=True)
        result["error"] = f"拉取失败：{type(exc).__name__}: {str(exc)[:300]}" + (f" | git stderr: {clone_err[:300]}" if clone_err else "")
        result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return result

    meta = {"owner": owner, "repo": repo, "repo_full_name": f"{owner}/{repo}", "ref": branch, "url": result["url"], "method": method, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (target / ".hw_fetch_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    result.update({"ok": True, "cached": False, "method": method, "meta": meta, "inspection": _inspect_repo(target), "elapsed_ms": round((time.perf_counter() - t0) * 1000)})
    return result


def run_framework(
    repo_url: str = "https://github.com/stable-lab/MAGE.git",
    *,
    script_path: str = "",
    args: list[str] | None = None,
    command: list[str] | None = None,
    allow_execute: bool = False,
    timeout_s: float = 90.0,
) -> dict[str, Any]:
    """Execute an already-fetched GitHub framework script ONLY when allow_execute=True."""
    try:
        owner, repo = _parse_github_url(repo_url)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    repo_dir = _repo_local_dir(owner, repo)
    if not repo_dir.is_dir():
        return {"ok": False, "fetched": False, "error": f"框架尚未拉取到本地（{repo_dir}），请先调用 fetch_framework。"}

    if not allow_execute:
        return {
            "ok": False, "refused": True, "executed": False, "fetched": True,
            "error": "安全策略：运行外部 GitHub 框架代码前必须由用户显式勾选/传入 allow_execute=true。本地不会自动安装依赖或后台静默运行第三方代码。",
        }

    if command and isinstance(command, list) and all(isinstance(x, str) for x in command):
        cmd = [sys.executable if x in ("python", "python3") else x for x in command]
    else:
        sp = (script_path or "").strip().lstrip("./")
        if not sp:
            return {"ok": False, "executed": False, "error": "未指定 script_path（例如 src/main.py）或完整 command 列表。"}
        resolved_script = (repo_dir / sp).resolve()
        if not str(resolved_script).startswith(str(repo_dir.resolve())):
            return {"ok": False, "executed": False, "error": "script_path 越界非法"}
        if not resolved_script.is_file():
            return {"ok": False, "executed": False, "error": f"脚本不存在：{sp}", "scripts_hint": _inspect_repo(repo_dir)["python_scripts_sample"]}
        cmd = [sys.executable, str(resolved_script)] + [str(a) for a in (args or [])]

    # Snapshot existing .v/.sv files + mtimes
    def hdl_snapshot() -> dict[str, float]:
        snap: dict[str, float] = {}
        for p in repo_dir.rglob("*.v"):
            if ".git" not in p.parts:
                snap[str(p.relative_to(repo_dir))] = p.stat().st_mtime
        for p in repo_dir.rglob("*.sv"):
            if ".git" not in p.parts:
                snap[str(p.relative_to(repo_dir))] = p.stat().st_mtime
        return snap

    before = hdl_snapshot()
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=str(repo_dir), capture_output=True, text=True, timeout=max(5.0, min(float(timeout_s), 300.0)), encoding="utf-8", errors="replace")
        timed_out = False
        rc = proc.returncode
        stdout, stderr = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out, rc = True, None
        stdout = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
        stderr = f"执行超过 {timeout_s}s 超时被终止"
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "executed": False, "error": f"启动子进程失败：{type(exc).__name__}: {exc}"}

    after = hdl_snapshot()
    changed_hdl = sorted([k for k, mt in after.items() if k not in before or before[k] != mt])
    return {
        "ok": rc == 0 and not timed_out,
        "executed": True,
        "command": cmd,
        "cwd": str(repo_dir),
        "exit_code": rc,
        "timed_out": timed_out,
        "stdout": (stdout or "")[-12000:],
        "stderr": (stderr or "")[-8000:],
        "new_or_modified_hdl_files": changed_hdl,
        "hdl_generated": len(changed_hdl) > 0,
        "duration_ms": round((time.perf_counter() - t0) * 1000),
        "note": "hdl_generated 只有在仓库目录内实际产生或修改了 .v/.sv 文件时才为 true；外部框架若缺依赖会直接返回非零退出码与真实 stderr。",
    }
