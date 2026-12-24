"""Fast reasoning pipeline (cache → local analysis → parallel evidence → LLM → self-check).

Design notes
------------
* **Faster**: L0 result cache (memory + disk), L1 deterministic local analysis
  in microseconds, evidence fetched in parallel with hard timeouts, a single
  low-temperature JSON completion with capped ``max_tokens``, and provider
  fallback when the first configured provider fails.
* **More precise**: the LLM only sees trimmed, citation-tagged evidence; its
  output is schema-checked, suggested tools are validated against the real
  registry, citations are restricted to retrieved URLs, and a confidence score
  is derived from evidence + validation instead of trusting the model.
* **Works offline**: with no API key or no network the pipeline still returns a
  useful deterministic analysis with explicit ``source: local``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import catalog as cat

RESULT_TTL_S = 3600
REASON_VERSION = "wb-5"
_MEM_CACHE: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_CACHE_LOCK = threading.Lock()

INTENT_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("simulation", "电路仿真", ("仿真", "模拟", "spice", "瞬态", "交流分析", "频率响应", "波特图", "bode", "示波", "波形", "simulate", "simulation", "工作点", ".tran", ".ac", ".dc")),
    ("board_design", "PCB / 电路板设计", ("pcb", "板", "board", "原理图", "布线", "layout", "schematic", "打样", "嘉立创", "stm32", "atmega", "单片机", "最小系统", "开发板")),
    ("component_select", "元器件选型", ("选型", "替代", "料号", "库存", "价格", "推荐", "lcsc", "立创", r"c\d{3,}", "replacement", "alternate", "in stock")),
    ("calculation", "电路计算", ("计算", "阻值", "电阻", "电容", "电感", "频率", "功耗", "温升", "占空比", "分压", "限流", "led", "calculate", "calc", "resistor", "divider", "ldo", "buck", "555", "怎么算", "多大")),
    ("troubleshoot", "调试与排障", ("不工作", "异常", "故障", "调试", "发热", "噪声", "复位", "无法", "debug", "troubleshoot", "not working", "error", "fail")),
    ("datasheet", "数据手册查询", ("datasheet", "数据手册", "手册", "引脚", "pinout", "寄存器", "时序", "pdf")),
    ("theory", "原理与学习", ("原理", "为什么", "区别", "怎么", "如何", "what is", "how does", "explain", "tutorial", "区别")),
    ("general", "通用硬件问题", ()),
]

CALC_TOOLS: list[tuple[str, tuple[str, ...]]] = [
    ("calc_led_resistor", ("led", "限流", "发光")),
    ("calc_voltage_divider", ("分压", "divider")),
    ("calc_rc_filter", ("rc", "低通", "滤波", "截止频率")),
    ("calc_lc_resonance", ("lc", "谐振", "电感", "电容")),
    ("calc_ldo_power", ("ldo", "线性稳压", "稳压", "压差")),
    ("calc_buck_duty", ("buck", "降压", "dcdc", "开关电源")),
    ("calc_555_astable", ("555", "多谐", "振荡")),
    ("calc_opamp_gain", ("运放", "opamp", "放大")),
    ("calc_trace_width", ("线宽", "载流", "走线", "trace")),
    ("calc_via_current", ("过孔", "via")),
    ("calc_thermal", ("散热", "温升", "热阻", "thermal")),
    ("calc_i2c_pullup", ("i2c", "i²c", "上拉")),
    ("calc_crystal_load_caps", ("晶振", "crystal", "负载电容")),
    ("calc_microstrip_impedance", ("阻抗", "微带", "50欧", "impedance")),
    ("calc_battery_life", ("电池", "续航", "battery")),
    ("calc_adc_resolution", ("adc", "分辨率", "采样")),
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _extract_json(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        pass
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(raw[start:end + 1])
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None
    return None


def analyze_local(query: str) -> dict[str, Any]:
    """Deterministic, instant analysis: intent, keywords, constraints, calculators, part tokens."""
    text = (query or "").strip()
    low = text.lower()
    intent, intent_label = "general", "通用硬件问题"
    best_hits = 0
    for name, label, keys in INTENT_RULES:
        if not keys:
            continue
        hits = sum(1 for k in keys if k in low)
        # first matching rule wins ties (INTENT_RULES is ordered by priority)
        if hits > best_hits:
            best_hits, intent, intent_label = hits, name, label
    constraints: dict[str, Any] = {}
    voltages = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*v(?:\b|[^a-z])", low) if float(v) <= 60]
    if voltages:
        constraints["voltages_v"] = sorted(set(voltages))[:6]
    currents = []
    for val, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(a|ma|ua|µa)\b", low):
        v = float(val)
        currents.append(v / 1000 if unit == "ma" else (v / 1e6 if unit in ("ua", "µa") else v))
    if currents:
        constraints["currents_a"] = sorted(set(round(c, 4) for c in currents))[:6]
    size = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*mm", low)
    if size:
        constraints["board_mm"] = [float(size.group(1)), float(size.group(2))]
    layers = re.search(r"(\d+)\s*层", text) or re.search(r"(\d+)\s*[- ]?layer", low)
    if layers:
        constraints["layers"] = int(layers.group(1))
    interfaces = [k for k in ("usb", "type-c", "swd", "uart", "i2c", "spi", "can", "rs485", "ethernet", "hdmi", "i2s", "pwm", "adc", "dac") if k in low]
    if interfaces:
        constraints["interfaces"] = interfaces[:10]
    parts = sorted(set(re.findall(r"\b(?:C\d{3,9}|[A-Z]{2,}[0-9][A-Z0-9\-]{3,})\b", text)))[:8]
    keywords = [w for w in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9\-\.]{1,}", low) if len(w) >= 2][:12]
    calcs = [name for name, keys in CALC_TOOLS if any(k in low for k in keys)]
    return {
        "intent": intent,
        "intent_label": intent_label,
        "constraints": constraints,
        "parts": parts,
        "keywords": keywords,
        "calculators": calcs[:6],
        "is_board_request": intent == "board_design" and bool(re.search(r"做|设计|画|生成|make|design|build|create|pcb|板", low)),
    }


def suggest_tools(analysis: dict[str, Any]) -> list[str]:
    """Deterministic tool plan for the agent (fast path, no LLM needed)."""
    intent = analysis.get("intent")
    plan: list[str] = []
    if intent == "board_design":
        plan = ["pcb_full_flow", "bom_match_lcsc", "web_search"]
    elif intent == "component_select":
        plan = ["catalog_search", "catalog_compare", "bom_match_lcsc"]
    elif intent == "calculation":
        plan = list(analysis.get("calculators") or []) or ["calc_ohm"]
    elif intent == "datasheet":
        plan = ["datasheet_lookup", "catalog_search", "web_search"]
    elif intent == "troubleshoot":
        plan = ["web_search", "catalog_search", "pcb_drc"]
    elif intent == "simulation":
        plan = ["sim_run", "sim_help"]
    elif intent == "theory":
        plan = ["web_search", "catalog_search"]
    else:
        plan = ["web_search", "catalog_search"]
    return plan[:5]


def _cache_path(key: str) -> Path:
    d = cat.data_dir() / "cache" / "reason"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.json"


def _cache_get(key: str) -> dict[str, Any] | None:
    now = time.time()
    with _CACHE_LOCK:
        hit = _MEM_CACHE.get(key)
        if hit and now - hit[0] < RESULT_TTL_S:
            _MEM_CACHE.move_to_end(key)
            res = dict(hit[1])
            res["cached"] = True
            return res
    path = _cache_path(key)
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if now - float(payload.get("stored_at") or 0) < RESULT_TTL_S:
                res = payload["result"]
                with _CACHE_LOCK:
                    _MEM_CACHE[key] = (now, res)
                    while len(_MEM_CACHE) > 128:
                        _MEM_CACHE.popitem(last=False)
                out = dict(res)
                out["cached"] = True
                return out
        except Exception:  # noqa: BLE001
            pass
    return None


def _cache_put(key: str, result: dict[str, Any]) -> None:
    now = time.time()
    with _CACHE_LOCK:
        _MEM_CACHE[key] = (now, result)
        _MEM_CACHE.move_to_end(key)
        while len(_MEM_CACHE) > 128:
            _MEM_CACHE.popitem(last=False)
    try:
        _cache_path(key).write_text(json.dumps({"stored_at": now, "result": result}, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def clear_cache() -> None:
    with _CACHE_LOCK:
        _MEM_CACHE.clear()


def _evidence(analysis: dict[str, Any], query: str, use_web: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Parallel evidence gathering: web citations + catalog hits."""
    from . import web_search

    citations: list[dict[str, Any]] = []
    catalog_hits: list[dict[str, Any]] = []
    errors: list[str] = []
    web_query = query.strip()
    if analysis.get("parts"):
        web_query = f"{analysis['parts'][0]} {query.strip()}"[:120]

    def _web():
        return web_search.search(web_query, limit=5)

    def _cat():
        store = cat.get_store()
        hits: list[dict[str, Any]] = []
        tokens = list(analysis.get("parts") or [])
        if not tokens and analysis.get("intent") in ("component_select", "board_design", "datasheet", "troubleshoot"):
            kw = " ".join([w for w in analysis.get("keywords") or [] if not w.isdigit()][:3])
            if kw:
                res = store.search(kw, limit=4, sort="relevance")
                hits.extend(res["items"])
        for tok in tokens[:3]:
            rec = store.get(tok) if re.fullmatch(r"C\d{3,9}", tok) else None
            if rec:
                hits.append(rec)
            else:
                res = store.search(tok, limit=3, sort="relevance")
                hits.extend(res["items"])
        seen, uniq = set(), []
        for h in hits:
            if h["code"] in seen:
                continue
            seen.add(h["code"])
            uniq.append({k: h.get(k) for k in ("code", "mpn", "brand", "category", "package", "stock", "price")})
        return uniq

    if use_web:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_web = pool.submit(_web)
            f_cat = pool.submit(_cat)
            try:
                web = f_web.result(timeout=12)
                citations = web.get("results") or []
                errors.extend(web.get("errors") or [])
            except Exception as exc:  # noqa: BLE001
                errors.append(f"web: {type(exc).__name__}")
            try:
                catalog_hits = f_cat.result(timeout=8)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"catalog: {type(exc).__name__}")
    else:
        try:
            catalog_hits = _cat()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"catalog: {type(exc).__name__}")
    return citations, catalog_hits, errors


def _llm_candidates(provider: str | None) -> list[dict[str, Any]]:
    from . import providers

    out: list[dict[str, Any]] = []
    if provider:
        try:
            cfg = providers.resolve(provider)
            if cfg["api_key"] or cfg["id"] == "ollama":
                out.append({"provider": cfg["id"], "model": cfg["model"]})
        except KeyError:
            pass
        return out
    listing = providers.list_providers()
    order = [listing["default"]] + [p for p in listing["configured"] if p != listing["default"]]
    for pid in order[:3]:
        try:
            cfg = providers.resolve(pid)
            if cfg["api_key"] or cfg["id"] == "ollama":
                out.append({"provider": cfg["id"], "model": cfg["model"]})
        except KeyError:
            continue
    return out


def _llm_synthesize(query: str, analysis: dict[str, Any], citations: list[dict[str, Any]],
                    catalog_hits: list[dict[str, Any]], provider: str | None, model: str | None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    from . import providers, tools as tools_mod

    candidates = _llm_candidates(provider)
    if model and candidates:
        candidates[0]["model"] = model
    if not candidates:
        return None, {"attempted": False, "error": "no configured provider", "tries": []}
    evidence_lines = []
    for i, c in enumerate(citations[:6], 1):
        evidence_lines.append(f"[W{i}] {c.get('title', '')} — {c.get('snippet', '')[:160]} ({c.get('url', '')})")
    for i, h in enumerate(catalog_hits[:5], 1):
        evidence_lines.append(f"[P{i}] {h.get('code')} {h.get('mpn')} {h.get('brand')} {h.get('package')} stock={h.get('stock')} price={h.get('price')}")
    tool_names = ", ".join(sorted(tools_mod.TOOLS.keys()))
    system = (
        "You are a precise senior hardware engineer. Answer in the user's language. "
        "Use ONLY the provided evidence for facts; if evidence is insufficient say so in risks. "
        "Return strict JSON with keys: summary (string), requirements (string[]), constraints (string[]), "
        "risks (string[]), next_actions (string[]), suggested_tools (string[]), citations (string[] of [W1]/[P1] tags), "
        "confidence (number 0..1). Keep it concise."
    )
    user = (
        f"Question: {query}\nIntent: {analysis.get('intent')} ({analysis.get('intent_label')})\n"
        f"Local constraints: {json.dumps(analysis.get('constraints'), ensure_ascii=False)}\n"
        f"Evidence:\n" + ("\n".join(evidence_lines) if evidence_lines else "(no external evidence)") +
        f"\nAvailable tool names (pick at most 4 from this list only): {tool_names}"
    )
    tries: list[dict[str, Any]] = []
    for cand in candidates[:2]:
        res = providers.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            provider=cand["provider"], model=cand["model"], temperature=0.1, max_tokens=700, json_mode=True, timeout=28.0,
        )
        tries.append({"provider": cand["provider"], "model": cand["model"], "ok": res.get("ok"),
                      "latency_ms": res.get("latency_ms"), "error": res.get("error", "")[:160], "usage": res.get("usage")})
        if res.get("ok"):
            parsed = _extract_json(res.get("content") or "")
            if parsed is not None:
                return parsed, {"attempted": True, "error": "", "tries": tries, "model": res.get("model"), "usage": res.get("usage"), "latency_ms": res.get("latency_ms")}
            tries[-1]["error"] = "invalid_json"
    return None, {"attempted": True, "error": "llm_failed", "tries": tries}


def _local_answer(query: str, analysis: dict[str, Any], citations: list[dict[str, Any]],
                  catalog_hits: list[dict[str, Any]], calc_results: list[dict[str, Any]]) -> dict[str, Any]:
    intent = analysis.get("intent_label")
    c = analysis.get("constraints") or {}
    parts = analysis.get("parts") or []
    bits = [f"意图判断：{intent}。"]
    if c:
        bits.append("提取到的约束：" + "，".join(f"{k}={v}" for k, v in c.items()) + "。")
    if calc_results:
        first = calc_results[0]
        bits.append(f"本地计算 {first.get('tool')}：" + json.dumps(first.get("result"), ensure_ascii=False)[:260] + "。")
    if catalog_hits:
        top = catalog_hits[0]
        bits.append(f"立创元件库最相关：{top.get('code')} {top.get('mpn')}（{top.get('brand')}，{top.get('package')}，库存 {top.get('stock')}，参考价 ¥{top.get('price')}）。")
    if citations:
        bits.append(f"已联网检索到 {len(citations)} 条参考结果，见证据列表。")
    else:
        bits.append("未获取到联网证据（可能离线或未启用联网）。")
    if not parts and intent == "元器件选型":
        bits.append("建议在元件库中按型号/封装/库存筛选并对比。")
    return {
        "summary": "".join(bits),
        "requirements": [],
        "constraints": [f"{k}: {v}" for k, v in c.items()],
        "risks": ["本地规则推理，未经大模型综合；配置 API Key 后可获得更完整的分析。"],
        "next_actions": ["配置模型 API Key 以启用深度推理"] if not citations else ["查看引用来源并核对数据手册"],
        "suggested_tools": suggest_tools(analysis),
        "citations": [],
        "confidence": 0.5 if citations else 0.35,
    }


def reason(query: str, *, use_web: bool = True, use_llm: bool = True, provider: str | None = None,
           model: str | None = None, depth: str = "auto") -> dict[str, Any]:
    """Run the reasoning pipeline and return a structured, evidence-backed result."""
    from . import tools as tools_mod

    started = time.perf_counter()
    query = (query or "").strip()
    if not query:
        raise ValueError("query is required")
    depth = depth if depth in ("fast", "auto", "deep") else "auto"
    timings: dict[str, float] = {}
    key = hashlib.sha1(f"{REASON_VERSION}|{_norm(query)}|{depth}|{int(use_web)}|{int(use_llm)}|{provider or ''}|{model or ''}".encode("utf-8")).hexdigest()

    cached = _cache_get(key)
    if cached is not None:
        cached["timings_ms"] = {"total": round((time.perf_counter() - started) * 1000, 1)}
        return cached

    t = time.perf_counter()
    analysis = analyze_local(query)
    timings["analyze"] = round((time.perf_counter() - t) * 1000, 2)

    # deterministic calculator fast path (instant, no network)
    calc_results: list[dict[str, Any]] = []
    if analysis["intent"] == "calculation" and analysis.get("calculators"):
        t = time.perf_counter()
        args = _guess_calc_args(analysis["calculators"][0], query, analysis)
        if args is not None:
            r = tools_mod.run_tool(analysis["calculators"][0], args)
            if r["ok"]:
                calc_results.append({"tool": r["tool"], "result": r["result"]})
        timings["calc"] = round((time.perf_counter() - t) * 1000, 2)

    t = time.perf_counter()
    want_web = use_web and depth != "fast" and not (analysis["intent"] == "calculation" and calc_results and depth != "deep")
    citations, catalog_hits, errors = _evidence(analysis, query, want_web)
    timings["evidence"] = round((time.perf_counter() - t) * 1000, 2)

    t = time.perf_counter()
    llm_meta: dict[str, Any] = {"attempted": False, "error": "", "tries": []}
    answer: dict[str, Any] | None = None
    if use_llm:
        answer, llm_meta = _llm_synthesize(query, analysis, citations, catalog_hits, provider, model)
    timings["llm"] = round((time.perf_counter() - t) * 1000, 2)

    source = "llm" if answer is not None else "local"
    if answer is None:
        answer = _local_answer(query, analysis, citations, catalog_hits, calc_results)

    # ---- self-check / validation -----------------------------------------
    t = time.perf_counter()
    checks: list[str] = []
    suggested = [str(x) for x in (answer.get("suggested_tools") or []) if str(x) in tools_mod.TOOLS][:5]
    if len(suggested) != len(answer.get("suggested_tools") or []):
        checks.append("removed unknown suggested tools")
    valid_urls = {c.get("url") for c in citations}
    cite_tags = [str(x) for x in (answer.get("citations") or [])][:8]
    valid_tags = {f"[W{i}]" for i in range(1, len(citations) + 1)} | {f"[P{i}]" for i in range(1, len(catalog_hits) + 1)}
    bad_tags = [t for t in cite_tags if t not in valid_tags]
    if bad_tags:
        cite_tags = [t for t in cite_tags if t in valid_tags]
        checks.append("dropped citations not present in evidence")
    try:
        confidence = float(answer.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = max(0.0, min(1.0, confidence))
    if source == "llm":
        confidence = round(min(0.97, confidence * 0.6 + (0.25 if citations else 0.05) + (0.1 if catalog_hits else 0.0) + 0.15), 2)
    else:
        confidence = round(min(0.6, confidence), 2)
    risks = [str(x) for x in (answer.get("risks") or [])][:6]
    if errors and source == "llm":
        risks.append("部分检索后端不可用：" + ", ".join(errors[:3]))
    timings["self_check"] = round((time.perf_counter() - t) * 1000, 2)
    timings["total"] = round((time.perf_counter() - started) * 1000, 1)

    result: dict[str, Any] = {
        "query": query,
        "intent": analysis["intent"],
        "intent_label": analysis["intent_label"],
        "analysis": analysis,
        "answer": {
            "summary": str(answer.get("summary") or ""),
            "requirements": [str(x) for x in (answer.get("requirements") or [])][:10],
            "constraints": [str(x) for x in (answer.get("constraints") or [])][:10],
            "risks": risks,
            "next_actions": [str(x) for x in (answer.get("next_actions") or [])][:8],
            "suggested_tools": suggested,
            "citations": cite_tags,
            "confidence": confidence,
        },
        "evidence": {
            "web": citations[:8],
            "catalog": catalog_hits[:6],
            "calculators": calc_results,
            "errors": errors,
        },
        "source": source,
        "llm": llm_meta,
        "checks": checks,
        "cached": False,
        "timings_ms": timings,
    }
    if source == "llm" or not use_llm or not llm_meta.get("attempted") or not llm_meta.get("error") == "llm_failed":
        _cache_put(key, result)
    return result


def _guess_calc_args(tool_name: str, query: str, analysis: dict[str, Any]) -> dict[str, Any] | None:
    """Best-effort argument extraction from free text for the deterministic calculator fast path."""
    low = query.lower()
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", low)]
    v = (analysis.get("constraints") or {}).get("voltages_v") or []

    def pct(pattern: str, default: float | None = None) -> float | None:
        m = re.search(pattern, low)
        return float(m.group(1)) if m else default

    try:
        if tool_name == "calc_led_resistor" and len(v) >= 2:
            return {"vsupply": max(v), "vf": min(v), "current_mA": pct(r"(\d+(?:\.\d+)?)\s*ma", 10.0)}
        if tool_name == "calc_voltage_divider" and len(v) >= 1:
            r = re.findall(r"(\d+(?:\.\d+)?)\s*(k|kΩ|Ω|ohm)", low)
            if len(r) >= 2:
                vals = [float(a) * (1000 if b.startswith("k") else 1) for a, b in r[:2]]
                return {"vin": v[0], "r1": vals[0], "r2": vals[1]}
        if tool_name == "calc_rc_filter":
            r = pct(r"(\d+(?:\.\d+)?)\s*(?:k|kΩ)?\s*(?:ohm|Ω|欧)")
            c = re.search(r"(\d+(?:\.\d+)?)\s*(nf|uf|µf|pf|μf)", low)
            if r and c:
                mult = {"pf": 1e-12, "nf": 1e-9, "uf": 1e-6, "µf": 1e-6, "μf": 1e-6}[c.group(2)]
                return {"r": r, "c": float(c.group(1)) * mult}
        if tool_name == "calc_555_astable":
            r = re.findall(r"(\d+(?:\.\d+)?)\s*(k|kΩ|Ω)?", low)
            c = re.search(r"(\d+(?:\.\d+)?)\s*(nf|uf|µf|pf|μf)", low)
            if len(r) >= 2 and c:
                mult = {"pf": 1e-12, "nf": 1e-9, "uf": 1e-6, "µf": 1e-6, "μf": 1e-6}[c.group(2)]
                r1 = float(r[0][0]) * (1000 if r[0][1] == "k" else 1)
                r2 = float(r[1][0]) * (1000 if r[1][1] == "k" else 1)
                return {"r1": r1, "r2": r2, "c_value": f"{float(c.group(1))}{c.group(2)}"}
        if tool_name == "calc_ldo_power" and len(v) >= 2:
            return {"vin": max(v), "vout": min(v), "iout": (analysis["constraints"].get("currents_a") or [0.1])[0]}
        if tool_name == "calc_buck_duty" and len(v) >= 2:
            return {"vin": max(v), "vout": min(v), "fsw_khz": pct(r"(\d+(?:\.\d+)?)\s*khz", 500.0),
                    "iout": (analysis["constraints"].get("currents_a") or [1.0])[0]}
        if tool_name == "calc_thermal" and nums:
            return {"power_w": nums[0], "theta_ja": pct(r"θja[^0-9]*(\d+(?:\.\d+)?)", 50.0)}
        if tool_name == "calc_trace_width" and nums:
            return {"current_a": nums[0], "delta_t_c": pct(r"(\d+(?:\.\d+)?)\s*°?c", 10.0), "copper_oz": pct(r"(\d+(?:\.\d+)?)\s*oz", 1.0)}
    except Exception:  # noqa: BLE001
        return None
    return None


def plan(query: str) -> dict[str, Any]:
    """Fast deterministic plan (no network) used by the agent before tool execution."""
    analysis = analyze_local(query)
    tools = suggest_tools(analysis)
    steps = []
    for name in tools:
        steps.append({"tool": name, "reason": f"{analysis['intent_label']} → {name}"})
    return {"intent": analysis["intent"], "intent_label": analysis["intent_label"], "analysis": analysis, "steps": steps}
