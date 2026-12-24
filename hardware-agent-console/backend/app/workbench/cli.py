"""Unified terminal UI (OpenCode-style) for the HardwareEngineer Workbench.

The terminal UI mirrors the GUI: **one screen at a time**.  While idle it shows
only a single command line row; when a command or flow step completes the
screen switches to the result view, and after the step is done it jumps to the
next screen.

Run::

    python -m app.workbench.cli              # interactive TUI
    python -m app.workbench.cli overview     # one-shot commands
    python -m app.workbench.cli flow "..."   # step-by-step flow screens
    python -m app.workbench.cli examples build
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from typing import Any

W = 86


def _enable_ansi() -> None:
    if os.name == "nt":
        try:
            os.system("")
        except Exception:  # noqa: BLE001
            pass


def _tty() -> bool:
    return bool(getattr(sys.stdout, "isatty", lambda: False)())


class C:
    RESET = "\x1b[0m"
    BOLD = "\x1b[1m"
    DIM = "\x1b[2m"
    GREEN = "\x1b[38;5;114m"
    AMBER = "\x1b[38;5;215m"
    CYAN = "\x1b[38;5;80m"
    RED = "\x1b[38;5;203m"
    GREY = "\x1b[38;5;245m"
    WHITE = "\x1b[97m"


def _c(text: str, color: str) -> str:
    return f"{color}{text}{C.RESET}" if _tty() else text


def clear() -> None:
    if _tty():
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()


def hr(ch: str = "─") -> str:
    return _c(ch * W, C.GREY)


def header(title: str, subtitle: str = "", step: str = "") -> str:
    left = f"  HARDWAREENGINEER  ·  {title}"
    right = f"{step}  " if step else ""
    pad = max(1, W - len(left) - len(right))
    lines = [_c("╭" + "─" * W + "╮", C.GREY), _c("│", C.GREY) + _c(left, C.BOLD + C.WHITE) + " " * pad + _c(right, C.AMBER) + _c("│", C.GREY)]
    if subtitle:
        sub = f"  {subtitle}"
        lines.append(_c("│", C.GREY) + _c(sub[:W - 2].ljust(W), C.GREY) + _c("│", C.GREY))
    lines.append(_c("╰" + "─" * W + "╯", C.GREY))
    return "\n".join(lines)


def _table(rows: list[list[str]], headers: list[str], widths: list[int]) -> str:
    out = []
    head = "  " + "  ".join(h.ljust(w) for h, w in zip(headers, widths))
    out.append(_c(head, C.GREY))
    out.append(_c("  " + "  ".join("─" * w for w in widths), C.GREY))
    for row in rows:
        cells = []
        for val, w in zip(row, widths):
            s = str(val)
            cells.append(s if len(s) <= w else s[: w - 1] + "…")
            cells[-1] = cells[-1].ljust(w)
        out.append("  " + "  ".join(cells))
    return "\n".join(out)


def wait_enter(prompt: str = "按 Enter 继续 · 输入 q 返回命令行") -> str:
    if not _tty():
        return ""
    try:
        return input(_c(f"\n  {prompt} › ", C.AMBER)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return "q"


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------


def screen_home() -> str:
    from . import catalog, examples, legacy_cli, providers
    from . import tools as tools_mod

    st = catalog.get_store().stats()
    prov = providers.active_status()
    legacy = legacy_cli.status()
    lines = [header("WORKBENCH", "统一命令行 + 图形界面 · OpenCode 风格 · 一次只显示一个界面")]
    lines.append("")
    lines.append(f"  {_c('立创元件库', C.GREEN)}   {st['total']:,} 个元件 · {st['shard_count']} 个分片 · 最大分片 {st['largest_shard_bytes'] / 1048576:.1f} MB · 内存预算 {st['memory_budget_bytes'] // 1048576} MB")
    lines.append(f"  {_c('AI 模型', C.GREEN)}     {prov['configured']}/{prov['total']} 已配置密钥 · 默认 {prov['default']} / {prov['model']} {'（已就绪）' if prov['has_key'] else '（未配置 Key，使用本地推理）'}")
    lines.append(f"  {_c('工具', C.GREEN)}        {len(tools_mod.TOOLS)} 个工具 · {len(tools_mod.groups_summary())} 个分组 · MCP stdio 服务可用")
    lines.append(f"  {_c('旧版 CLI', C.GREEN)}    {legacy['commands']} 个命令已桥接" if legacy["available"] else f"  {_c('旧版 CLI', C.GREEN)}    未找到")
    lines.append(f"  {_c('示例项目', C.GREEN)}    {len(examples.list_examples())} 个（独立于 Agent，不含模板）")
    lines.append("")
    lines.append(hr())
    lines.append(_c("  常用命令", C.BOLD))
    lines.append("  /flow <需求>      分步流程：每个步骤一个独立界面，完成后跳到下一屏")
    lines.append("  /ask <问题>       让 Agent 规划、调用工具并给出带证据的回答")
    lines.append("  /catalog <关键词> 搜索立创元件库（分片存储，内存占用 < 100MB）")
    lines.append("  /providers        查看 14+ 模型厂商，配置 API Key 与默认模型")
    lines.append("  /tools            查看全部工具，/tool <名称> {json} 直接运行")
    lines.append("  /examples         查看三个示例项目")
    lines.append("  /sim <网表>       电路仿真（工作点 / 瞬态 / 直流扫描 / 交流小信号）")
    lines.append("  /mc <网表>        蒙特卡洛容差分析（种子随机数、统计与直方图）")
    lines.append("  /fourier <网表>   傅里叶 / THD / 信噪比分析")
    lines.append("  /svg <网表>       手写 SVG 原理图导出")
    lines.append("  /legacy <命令>    调用旧版 hw_audit 命令行（如 /legacy engine list）")
    lines.append("  /help  /clear  /quit")
    lines.append("")
    lines.append(_c("  提示：空闲时只显示一行命令输入；命令完成后切换到结果界面，Enter 返回。", C.GREY))
    return "\n".join(lines)


def screen_catalog_search(query: str, category: str = "", in_stock: bool = False, limit: int = 12) -> str:
    from . import catalog

    store = catalog.get_store()
    res = store.search(query, category=category, in_stock=True if in_stock else None, limit=limit)
    lines = [header("元件库搜索", f"关键词：{query or '（全部）'}" + (f" · 分类：{category}" if category else "") + (" · 仅现货" if in_stock else ""),
                   f"{res['total']:,} 条 · {res['took_ms']} ms")]
    lines.append("")
    rows = [[it["code"], it["mpn"], it["brand"], it["package"], f"{it['stock']:,}", f"¥{it['price']}"] for it in res["items"]]
    lines.append(_table(rows, ["料号", "型号", "品牌", "封装", "库存", "参考价"], [10, 22, 16, 12, 10, 8]))
    lines.append("")
    lines.append(_c(f"  扫描 {res['scanned_blocks']} 个数据块 · 仅缓存解压后的数据块（内存预算 100MB）", C.GREY))
    return "\n".join(lines)


def screen_catalog_part(code: str) -> str:
    from . import catalog

    rec = catalog.get_store().get(code)
    if not rec:
        return header("元件详情", code) + "\n\n  未找到该料号。"
    lines = [header("元件详情", f"{rec['code']} · {rec['mpn']}")]
    lines.append("")
    for k, label in (("code", "立创料号"), ("mpn", "型号"), ("brand", "品牌"), ("category", "分类"), ("package", "封装"),
                     ("description", "描述"), ("stock", "库存"), ("price", "参考价"), ("jlc_class", "JLC 类型"),
                     ("official", "官方封装"), ("source", "数据来源")):
        lines.append(f"  {label:<8} {rec.get(k)}")
    return "\n".join(lines)


def screen_catalog_stats() -> str:
    from . import catalog

    st = catalog.get_store().stats()
    mem = catalog.get_store().memory_report()
    lines = [header("元件库统计", f"格式 {st['format']} · 生成于 {st['generated_at']}")]
    lines.append("")
    lines.append(f"  元件总数        {st['total']:,}")
    lines.append(f"  分片数量        {st['shard_count']}（每个分片 ≤ 100 MiB）")
    lines.append(f"  最大分片        {st['largest_shard_bytes'] / 1048576:.2f} MB")
    lines.append(f"  磁盘占用        {st['disk_bytes'] / 1048576:.2f} MB")
    lines.append(f"  每块记录数      {st['block_records']}")
    lines.append(f"  内存预算        {st['memory_budget_bytes'] // 1048576} MB")
    lines.append(f"  块缓存          {mem['cache_bytes'] / 1048576:.2f} / {mem['cache_max_bytes'] / 1048576:.0f} MB（{mem['cache_blocks']} 块）")
    lines.append(f"  进程 RSS        {mem['rss_bytes'] / 1048576:.1f} MB")
    lines.append("")
    lines.append(_c("  分片：", C.BOLD))
    for s in st["shards"][:12]:
        lines.append(f"    {s['file']}  {s['bytes'] / 1048576:6.2f} MB  {s['count']:,} 个元件  {s['first_code']} → {s['last_code']}")
    lines.append("")
    lines.append(_c("  热门分类：", C.BOLD))
    for c in catalog.get_store().categories(12):
        lines.append(f"    {c['count']:>8,}  {c['name']}")
    return "\n".join(lines)


def screen_providers() -> str:
    from . import providers

    data = providers.list_providers()
    lines = [header("模型厂商", f"{len(data['providers'])} 家 · 已配置 {len(data['configured'])} 家 · 默认 {data['default']}")]
    lines.append("")
    rows = []
    for p in data["providers"]:
        mark = "●" if p["id"] == data["default"] else ("✓" if p["has_key"] else "○")
        rows.append([mark, p["id"], p["name_zh"], p["model"], p["key_masked"] or "—"])
    lines.append(_table(rows, ["", "ID", "名称", "默认模型", "密钥"], [1, 13, 20, 30, 14]))
    lines.append("")
    lines.append(_c("  ● 默认  ✓ 已配置  ○ 未配置 · 设置：/provider set <id> <api_key> [model]", C.GREY))
    return "\n".join(lines)


def screen_tools(group: str = "") -> str:
    from . import tools as tools_mod

    rows = tools_mod.list_tools(group or None)
    lines = [header("工具", f"{len(rows)} 个工具" + (f" · 分组 {group}" if group else ""))]
    lines.append("")
    cur = ""
    for t in rows:
        if t["group"] != cur:
            cur = t["group"]
            lines.append("")
            lines.append(_c(f"  [{t['group_title']}]", C.BOLD + C.AMBER))
        lines.append(f"    {t['name']:<28} {t['title']:<14} {t['description'][:60]}")
    lines.append("")
    lines.append(_c("  运行：/tool <名称> {json 参数}   查看参数：/toolinfo <名称>", C.GREY))
    return "\n".join(lines)


def screen_examples() -> str:
    from . import examples

    items = examples.list_examples()
    lines = [header("示例项目", f"{len(items)} 个 · 由 CLI/流程生成，独立存放，Agent 内无项目模板")]
    lines.append("")
    if not items:
        lines.append("  暂无示例。运行 `python -m app.workbench.cli examples build` 生成三个示例项目。")
        return "\n".join(lines)
    for i, ex in enumerate(items, 1):
        s = ex.get("summary") or {}
        lines.append(f"  {i}. {_c(ex['title'], C.BOLD)}  {_c(ex['id'], C.GREY)}")
        lines.append(f"     {s.get('size', '')} · {s.get('layers', '')} 层 · {s.get('components', '')} 元件 · {s.get('nets', '')} 网络 · 布通 {s.get('routed', '')}/{s.get('total_connections', '')} · DRC {'通过' if s.get('drc_clean') else '待处理'}")
        lines.append(f"     {ex['prompt'][:90]}")
        lines.append("")
    lines.append(_c("  查看详情：/example <id>", C.GREY))
    return "\n".join(lines)


def screen_example(eid: str) -> str:
    from . import examples

    ex = examples.get_example(eid)
    if not ex:
        return header("示例项目", eid) + "\n\n  未找到该示例。"
    s = ex.get("summary") or {}
    lines = [header("示例项目", ex["title"], ex["id"])]
    lines.append("")
    lines.append(f"  需求        {ex['prompt']}")
    lines.append(f"  生成方式    {ex.get('created_via')}")
    lines.append(f"  板子        {s.get('size')} · {s.get('layers')} 层 · {s.get('solder_mask_color')} · {s.get('surface_finish')}")
    lines.append(f"  设计        {s.get('components')} 个元件 · {s.get('nets')} 个网络 · BOM {s.get('bom_lines')} 行 · 参考成本 ¥{s.get('total_cost')}")
    lines.append(f"  布线        布通 {s.get('routed')}/{s.get('total_connections')} · 过孔 {s.get('vias')} · 线长 {s.get('wire_length_mm')} mm · 策略 {s.get('strategy')}")
    lines.append(f"  DRC         {'通过' if s.get('drc_clean') else '有 ' + str(s.get('drc_violations')) + ' 项'}")
    lines.append("")
    lines.append(_c("  步骤：", C.BOLD) + " → ".join(f"{st['title']}({st['ms']}ms)" for st in ex.get("steps") or []))
    lines.append("")
    lines.append(_c("  导出文件：", C.BOLD))
    for a in ex.get("artifacts") or []:
        lines.append(f"    {a['name']:<14} {a['bytes']:>10,} bytes")
    lines.append("")
    lines.append(_c("  BOM（前 10 行）：", C.BOLD))
    for r in (ex.get("bom_rows") or [])[:10]:
        lines.append(f"    {str(r.get('refs'))[:16]:<16} {str(r.get('comment'))[:18]:<18} {str(r.get('footprint'))[:12]:<12} x{r.get('quantity')}  {r.get('lcsc') or '—':<10} ¥{r.get('unit_price')}")
    return "\n".join(lines)


def screen_legacy(args: str) -> str:
    from . import legacy_cli

    res = legacy_cli.run(args, timeout=40)
    lines = [header("旧版命令行", f"$ hw-audit {args}", f"exit {res['exit_code']} · {res['ms']} ms")]
    lines.append("")
    out = (res.get("stdout") or "").rstrip()
    err = (res.get("stderr") or "").rstrip()
    lines.append(out[:6000] if out else _c("  (无输出)", C.GREY))
    if err:
        lines.append("")
        lines.append(_c(err[:1500], C.RED))
    return "\n".join(lines)


def screen_agent(session_id: str | None, text: str) -> tuple[str, dict[str, Any]]:
    from . import agent

    stages: list[str] = []

    def emit(ev: dict[str, Any]) -> None:
        if ev.get("type") == "stage" and ev.get("status") == "start":
            stages.append(f"  {_c('▸', C.AMBER)} {ev.get('label')}")
        elif ev.get("type") == "tool":
            mark = "✓" if ev.get("ok") else "✗"
            stages.append(f"  {_c(mark, C.GREEN if ev.get('ok') else C.RED)} 工具 {ev.get('tool')}  {ev.get('ms')} ms")

    res = agent.run_turn(session_id, text, emit=emit)
    turn = res["turn"]
    r = turn["reasoning"]
    lines = [header("Agent", text[:70], f"{r['intent_label']} · 置信度 {r['answer']['confidence']} · {turn['ms']} ms")]
    lines.append("")
    lines.append(_c("  执行轨迹", C.BOLD))
    lines.extend(stages or ["  （无）"])
    lines.append("")
    lines.append(_c("  回答", C.BOLD))
    for ln in (turn["content"] or "").splitlines():
        lines.append("  " + ln)
    cites = (r.get("evidence") or {}).get("web") or []
    if cites:
        lines.append("")
        lines.append(_c("  引用来源", C.BOLD))
        for i, c in enumerate(cites[:5], 1):
            lines.append(f"    [W{i}] {c.get('title', '')[:56]}  {c.get('url', '')[:60]}")
    lines.append("")
    lines.append(_c(f"  会话 {res['session']['id']} · 来源 {r['source']} · 耗时 {r['timings_ms']}", C.GREY))
    return "\n".join(lines), res


def _render_step(flow: dict[str, Any], step: dict[str, Any]) -> str:
    idx = step["index"]
    lines = [header(step["title"], step["subtitle"], f"STEP {idx + 1}/{flow['total_steps']}")]
    lines.append("")
    rail = []
    for s in flow["steps"]:
        if s["status"] == "done":
            rail.append(_c("● " + s["title"], C.GREEN))
        elif s["index"] == idx:
            rail.append(_c("◉ " + s["title"], C.AMBER + C.BOLD))
        else:
            rail.append(_c("○ " + s["title"], C.GREY))
    lines.append("  " + _c("  →  ", C.GREY).join(rail))
    lines.append("")
    lines.append(f"  需求：{flow['prompt']}")
    lines.append("")
    if step["status"] == "pending":
        lines.append(_c("  ○ 等待执行…", C.GREY))
        return "\n".join(lines)
    if step["status"] == "error":
        lines.append(_c(f"  ✗ 失败：{step.get('error')}", C.RED))
        return "\n".join(lines)
    r = step.get("result") or {}
    sid = step["id"]
    if sid == "spec":
        lines.append(f"  标题    {r.get('title')}")
        lines.append(f"  主控    {r.get('mcu')} · {r.get('layers')} 层 · {r.get('width_mm')}×{r.get('height_mm')} mm · {r.get('color')} · {r.get('surface_finish')}")
        for n in r.get("notes") or []:
            lines.append(f"    · {n}")
        for w in r.get("warnings") or []:
            lines.append(_c(f"    ! {w}", C.AMBER))
    elif sid == "research":
        lines.append(f"  检索词：{' / '.join(r.get('queries') or [])}")
        lines.append("")
        for i, c in enumerate(r.get("citations") or [], 1):
            lines.append(f"    [W{i}] {c.get('title', '')[:60]}")
            lines.append(_c(f"        {c.get('url', '')[:80]}", C.GREY))
        if r.get("key_parts"):
            lines.append("")
            lines.append("  立创库存参考：")
            for p in r["key_parts"]:
                lines.append(f"    {p.get('code')} {p.get('mpn')} {p.get('package')} 库存 {p.get('stock')} ¥{p.get('price')}")
    elif sid == "design":
        lines.append(f"  元件 {len(r.get('components') or [])} 个 · 网络 {len(r.get('nets') or [])} 个 · BOM {(r.get('bom') or {}).get('line_count')} 行 · 参考成本 ¥{(r.get('bom') or {}).get('total_cost')}")
        lines.append("")
        rows = [[c.get("ref", ""), c.get("name", ""), c.get("value", ""), c.get("package", "")] for c in (r.get("components") or [])[:18]]
        lines.append(_table(rows, ["位号", "名称", "值/型号", "封装"], [8, 22, 24, 16]))
        if len(r.get("components") or []) > 18:
            lines.append(_c(f"  … 其余 {len(r['components']) - 18} 个元件", C.GREY))
    elif sid == "route":
        lines.append(f"  布通 {r.get('routed_connections')}/{r.get('total_connections')} 连接 · 未布通 {r.get('unrouted_connections')} · 过孔 {r.get('via_count')} · 线长 {r.get('wire_length_mm')} mm")
        lines.append(f"  策略 {r.get('strategy')} · {r.get('passes')} 轮择优 · 倒角 {'开' if r.get('chamfer') else '关'} · 耗时 {r.get('elapsed_ms')} ms")
    elif sid == "drc":
        ok = r.get("clean")
        lines.append(_c(f"  {'✓ DRC 通过 · 0 违规' if ok else '✗ 存在 ' + str(r.get('violation_count')) + ' 项待处理'}", C.GREEN if ok else C.AMBER))
        for rule, cnt in (r.get("counts_by_rule") or {}).items():
            lines.append(f"    {rule}: {cnt}")
        for v in (r.get("violations") or [])[:8]:
            lines.append(_c(f"    · {str(v)[:110]}", C.GREY))
    elif sid == "bom":
        lines.append(f"  BOM {r.get('line_count')} 行 · 已匹配立创料号 {r.get('matched')} 行 · 估算成本 ¥{r.get('estimated_cost')}")
        lines.append("")
        rows = [[str(x.get("refs"))[:14], str(x.get("comment"))[:18], str(x.get("footprint"))[:12], f"x{x.get('quantity')}", x.get("lcsc") or "—", str(x.get("stock") or 0), f"¥{x.get('unit_price')}"] for x in (r.get("rows") or [])[:18]]
        lines.append(_table(rows, ["位号", "型号", "封装", "数量", "立创料号", "库存", "单价"], [14, 18, 12, 4, 11, 9, 8]))
    elif sid == "export":
        lines.append(f"  共 {len(r.get('files') or [])} 个文件 · {r.get('total_bytes', 0) / 1024:.1f} KB")
        for f in r.get("files") or []:
            lines.append(f"    {f['name']:<14} {f['bytes']:>10,} bytes")
    elif sid == "done":
        lines.append(_c(f"  ✓ 完成：{r.get('title')}（项目 {r.get('project_id')}）", C.GREEN + C.BOLD))
        for a in r.get("next_actions") or []:
            lines.append(f"    · {a}")
    lines.append("")
    lines.append(_c(f"  本步耗时 {step.get('ms', 0)} ms", C.GREY))
    return "\n".join(lines)


def run_flow_screens(prompt: str, *, all_steps: bool = False, strategy: str = "balanced") -> dict[str, Any]:
    from . import flow as flow_mod

    fl = flow_mod.create_flow(prompt, strategy=strategy)
    while fl.get("status") == "running" and int(fl.get("current_step") or 0) < len(fl["steps"]):
        idx = int(fl["current_step"])
        step = fl["steps"][idx]
        if _tty():
            clear()
            print(_render_step(fl, step))
            print(_c("\n  ⏳ 正在执行本步骤…", C.AMBER))
            time.sleep(0.05)
        fl = flow_mod.advance_flow(fl["id"])
        step = fl["steps"][idx]
        if _tty():
            clear()
            print(_render_step(fl, step))
            if step["status"] == "error":
                wait_enter("按 Enter 返回命令行")
                break
            if not all_steps and idx + 1 < len(fl["steps"]):
                ans = wait_enter(f"下一步：{fl['steps'][idx + 1]['title']} · 按 Enter 跳到下一屏")
                if ans == "q":
                    break
        else:
            print(_render_step(fl, step))
            print()
    return fl


# ---------------------------------------------------------------------------
# Command handling
# ---------------------------------------------------------------------------


def _sparkline(values: list[float], width: int = 56) -> str:
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / float(width)
        vals = [values[min(len(values) - 1, int(i * step))] for i in range(width)]
    else:
        vals = list(values)
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-12:
        return "▄" * len(vals)
    blocks = "▁▂▃▄▅▆▇█"
    return "".join(blocks[int((v - lo) / (hi - lo) * 7.999)] for v in vals)


def _sim_rest_to_netlist(rest: str) -> tuple[str, str]:
    """Parse ``/sim [op|tran|dc|ac|auto] <netlist>`` where ';' separates lines."""
    rest = rest.strip()
    analysis = "auto"
    first, _, tail = rest.partition(" ")
    if first.lower() in ("auto", "op", "tran", "dc", "ac"):
        analysis = first.lower()
        rest = tail.strip()
    netlist = rest.replace("\\n", "\n").replace(";", "\n")
    return analysis, netlist


def screen_sim(rest: str) -> str:
    from . import sim as sim_engine

    analysis, netlist = _sim_rest_to_netlist(rest)
    if not netlist.strip() or netlist.strip().lower() in ("help", "-h", "--help"):
        lines = [header("电路仿真", "SPICE 风格仿真引擎 · 工作点 / 瞬态 / 直流扫描 / 交流小信号")]
        lines.append("")
        lines.append("  " + _c("用法", C.BOLD) + "  /sim [auto|op|tran|dc|ac] <网表，用 ; 分隔各行>")
        lines.append("")
        lines.append("  " + _c("元件", C.BOLD))
        for it in sim_engine.netlist_help()["elements"]:
            lines.append(f"    {it['syntax']:<42s} {it['desc']}")
        lines.append("  " + _c("指令", C.BOLD))
        for it in sim_engine.netlist_help()["directives"]:
            lines.append(f"    {it['syntax']:<42s} {it['desc']}")
        lines.append("")
        lines.append("  " + _c("示例", C.BOLD))
        lines.append("    /sim V1 in 0 5; R1 in a 150; D1 a 0 LED; .op")
        lines.append("    /sim V1 in 0 AC 1; R1 in out 1k; C1 out 0 100n; .ac dec 20 1 1meg")
        lines.append("    /sim V1 in 0 PULSE(0 5 0 1n 1n 1m 2m); R1 in out 1k; C1 out 0 100n; .tran 10u 1m")
        return "\n".join(lines)
    res = sim_engine.simulate(netlist, analysis, {"max_record": 360})
    if not res.get("ok"):
        lines = [header("电路仿真", "网表解析或求解失败")]
        lines.append("")
        for err in res.get("errors") or ["未知错误"]:
            lines.append("  " + _c("✗ " + str(err), C.RED))
        for w in res.get("warnings") or []:
            lines.append("  " + _c("! " + str(w), C.YELLOW))
        return "\n".join(lines)
    parsed = res["parsed"]
    kind = res["analysis"]
    lines = [header("电路仿真", f"{parsed['title']} · {kind.upper()} 分析 · {res['elapsed_ms']} ms")]
    lines.append("")
    lines.append("  " + _c(res.get("summary") or "", C.BOLD))
    for w in res.get("warnings") or []:
        lines.append("  " + _c("! " + str(w), C.YELLOW))
    lines.append("")
    if kind == "op":
        rep = res["op"]
        lines.append("  " + _c("节点电压", C.BOLD))
        for name, val in rep["nodes"].items():
            lines.append(f"    {name:<10s} {val:>12.6g} V")
        lines.append("")
        lines.append("  " + _c("器件工作点", C.BOLD))
        rows = []
        for d in rep["devices"]:
            extras = []
            for key in ("voltage", "current", "vbe", "vce", "ic", "ib", "beta", "vgs", "vds", "id", "gm", "region", "vout", "power_w"):
                if key in d and d[key] not in (None, ""):
                    extras.append(f"{key}={d[key]}")
            rows.append([d["name"], d["type"], " ".join(extras)])
        lines.append(_table(rows, ["器件", "类型", "参数"], [8, 16, 72]))
    elif kind == "tran":
        tr = res["tran"]
        lines.append("  " + _c(f"波形（{len(tr['t'])} 点，步长 {sim_engine._fmt_eng(tr['step_size_s'], 's')}，BE 步数 {tr['be_steps']}）", C.BOLD))
        shown = 0
        for name in tr["signal_names"]:
            m = tr["metrics"].get(name) or {}
            if not m:
                continue
            freq = f"  f≈{sim_engine._fmt_eng(m['frequency_hz'], 'Hz')}" if m.get("frequency_hz") else ""
            lines.append(f"    {name:<8s} {m['min']:>10.4g} V ~ {m['max']:>10.4g} V  rms={m['rms']:.4g}V{freq}")
            if shown < 3:
                lines.append("      " + _c(_sparkline(tr["signals"][name]), C.CYAN))
                shown += 1
        lines.append("")
        lines.append("  " + _c(f"t = 0 ~ {sim_engine._fmt_eng(tr['tstop_s'], 's')}", C.GREY))
    elif kind == "dc":
        dc = res["dc"]
        lines.append("  " + _c(f"扫描 {dc['source']}（{dc['points']} 点）", C.BOLD))
        shown = 0
        for name in dc["signal_names"]:
            m = dc["metrics"].get(name) or {}
            if not m:
                continue
            mid = f"  中点@{m['midpoint_at']:g}" if "midpoint_at" in m else ""
            lines.append(f"    {name:<8s} {m['start']:>10.4g} V → {m['end']:>10.4g} V  [{m['min']:g}, {m['max']:g}]{mid}")
            if shown < 3:
                lines.append("      " + _c(_sparkline(dc["signals"][name]), C.CYAN))
                shown += 1
    elif kind == "ac":
        ac = res["ac"]
        lines.append("  " + _c(f"频率 {sim_engine._fmt_eng(ac['freq'][0], 'Hz')} ~ {sim_engine._fmt_eng(ac['freq'][-1], 'Hz')}（{ac['points']} 点）", C.BOLD))
        shown = 0
        for name in ac["signal_names"]:
            m = ac["metrics"].get(name) or {}
            if not m:
                continue
            bits = [f"峰值 {m['peak_db']:.2f} dB @ {sim_engine._fmt_eng(m['peak_freq_hz'], 'Hz')}"]
            if m.get("cutoff_low_hz"):
                bits.append(f"下限 {sim_engine._fmt_eng(m['cutoff_low_hz'], 'Hz')}")
            if m.get("cutoff_high_hz"):
                bits.append(f"上限 {sim_engine._fmt_eng(m['cutoff_high_hz'], 'Hz')}")
            if m.get("bandwidth_hz"):
                bits.append(f"带宽 {sim_engine._fmt_eng(m['bandwidth_hz'], 'Hz')}")
            lines.append(f"    {name:<8s} " + " · ".join(bits))
            if shown < 3:
                lines.append("      " + _c(_sparkline(ac["signals"][name]["mag_db"]), C.CYAN) + "  " + _c("(幅度 dB)", C.GREY))
                shown += 1
    return "\n".join(lines)


HELP = """  命令（TUI 内以 / 开头；命令行参数形式相同，去掉 /）
  /flow <需求>            分步 PCB 流程（每个步骤独立界面）
  /ask <问题>             Agent 规划 + 工具 + 证据推理
  /reason <问题>          仅运行快速推理管线
  /catalog <关键词> [-c 分类] [-s 仅现货]   搜索立创元件库
  /part <C号>             查看元件详情
  /catalog-stats          元件库分片/内存统计
  /providers              模型厂商列表
  /provider set <id> <key> [model]         配置密钥
  /provider default <id> [model]           设为默认
  /provider test <id>     测试连通性
  /tools [分组]           工具列表
  /toolinfo <名称>        工具参数 Schema
  /tool <名称> {json}     运行工具
  /examples               示例项目列表
  /example <id>           示例详情
  /sim [op|tran|dc|ac] <网表，; 分隔>   电路仿真
  /mc [runs=N tol=0.05 seed=42 watch=out] <网表>   蒙特卡洛容差分析
  /fourier [node=out n=10 f0=1000] <网表>   傅里叶/THD 分析
  /svg <网表>             生成 SVG 原理图（命令行模式直接输出 SVG）
  /legacy <命令>          运行旧版 hw_audit 命令
  /help  /clear  /quit"""


def _cli_kv(rest: str, keys: tuple[str, ...]) -> tuple[dict[str, str], str]:
    found: dict[str, str] = {}
    remain: list[str] = []
    for tok in (rest or "").split():
        for key in keys:
            if tok.lower().startswith(key + "="):
                found[key] = tok.split("=", 1)[1]
                break
        else:
            remain.append(tok)
    return found, " ".join(remain)


def screen_monte_carlo(rest: str) -> str:
    from . import sim as sim_engine

    kv, remain = _cli_kv(rest, ("runs", "tol", "seed", "watch", "dist"))
    _analysis, netlist = _sim_rest_to_netlist(remain)
    if not netlist.strip():
        return header("蒙特卡洛分析", "用法：/mc [runs=100 tol=0.05 seed=42 watch=out dist=uniform] <网表>")
    res = sim_engine.monte_carlo(
        netlist, runs=int(kv.get("runs", 100)),
        tolerance=float(kv.get("tol", 0.05)), seed=int(kv.get("seed", 20261218)),
        watch=str(kv.get("watch") or ""), distribution=str(kv.get("dist") or "uniform"),
        options={"max_record": 150},
    )
    if not res.get("ok"):
        return header("蒙特卡洛分析", "分析失败") + "\n\n  " + _c("; ".join(res.get("errors") or ["未知错误"]), C.RED)
    s = res["stats"]
    lines = [header("蒙特卡洛容差分析", f"{res['watch']} · {res['successful']}/{res['runs']} 次成功 · {res['elapsed_ms']} ms")]
    lines.append("")
    lines.append("  " + _c(str(res.get("summary") or ""), C.BOLD))
    lines.append("")
    rows = [[k, f"{v:.6g}" if isinstance(v, (int, float)) else str(v)] for k, v in s.items()]
    lines.append(_table(rows, ["统计量", "数值"], [14, 22]))
    lines.append("")
    lines.append("  " + _c("样本分布", C.BOLD))
    lines.append("    " + _sparkline(res["histogram"]["counts"]))
    lines.append("  " + _c(f"种子 {res['seed']} · 分布 {res['distribution']} · 容差 ±{res['tolerance'] * 100:g}%", C.GREY))
    return "\n".join(lines)


def screen_fourier(rest: str) -> str:
    from . import sim as sim_engine

    kv, remain = _cli_kv(rest, ("node", "n", "f0"))
    _analysis, netlist = _sim_rest_to_netlist(remain)
    if not netlist.strip():
        return header("傅里叶分析", "用法：/fourier [node=out n=10 f0=0] <网表>（自动先做瞬态仿真）")
    res = sim_engine.simulate(netlist, "tran", {"max_record": 600})
    if not res.get("ok"):
        return header("傅里叶分析", "瞬态仿真失败") + "\n\n  " + _c("; ".join(res.get("errors") or []), C.RED)
    out = sim_engine.fourier_from_tran(res["tran"], node=str(kv.get("node") or ""),
                                       harmonics=int(kv.get("n") or 10), fundamental_hz=float(kv.get("f0") or 0))
    if not out.get("ok"):
        return header("傅里叶分析", "分析失败") + "\n\n  " + _c("; ".join(out.get("errors") or []), C.RED)
    lines = [header("傅里叶 / 失真分析", f"节点 {out['node']} · {out['samples']} 点")]
    lines.append("")
    lines.append("  " + _c(str(out["summary"]), C.BOLD))
    lines.append("")
    rows = [[str(h["n"]), f"{h['freq_hz']:.4g}", f"{h['amplitude']:.6g}", f"{h['db_rel']:.2f}"] for h in out["harmonics"]]
    lines.append(_table(rows, ["谐波", "频率 Hz", "幅度 V", "相对 dB"], [8, 14, 14, 12]))
    return "\n".join(lines)


def _svg_netlist(rest: str) -> str:
    from . import sim as sim_engine

    _analysis, netlist = _sim_rest_to_netlist(rest)
    result = sim_engine.schematic_svg(netlist)
    if not result.get("ok"):
        raise ValueError("; ".join(result.get("errors") or ["SVG 生成失败"]))
    return str(result["svg"])


def screen_svg(rest: str) -> str:
    try:
        svg = _svg_netlist(rest)
    except ValueError as exc:
        return header("SVG 原理图", "生成失败") + "\n\n  " + _c(str(exc), C.RED)
    lines = [header("SVG 原理图", f"{len(svg):,} 字符 · 手写渲染，无绘图库")]
    lines.append("")
    lines.append("  命令行模式可直接输出 SVG：")
    lines.append("    python -m app.workbench.cli svg \"V1 in 0 5; R1 in out 1k; .op\" > circuit.svg")
    lines.append("")
    lines.extend("  " + ln for ln in svg.splitlines()[:10])
    lines.append("  " + _c("…", C.GREY))
    return "\n".join(lines)


def handle_command(line: str, state: dict[str, Any]) -> tuple[str | None, bool]:
    """Handle one command line.  Returns (screen_text | None, keep_running)."""
    from . import catalog, examples, legacy_cli, providers
    from . import tools as tools_mod

    raw = line.strip()
    if not raw:
        return None, True
    if raw.startswith("/"):
        raw = raw[1:]
    cmd, _, rest = raw.partition(" ")
    rest = rest.strip()
    cmd = cmd.lower()

    if cmd in ("quit", "exit", "q"):
        return None, False
    if cmd == "help":
        return header("帮助", "命令一览") + "\n" + HELP, True
    if cmd in ("home", "start"):
        return screen_home(), True
    if cmd == "flow":
        if not rest:
            return header("分步流程") + "\n\n  用法：/flow <需求描述>", True
        fl = run_flow_screens(rest, all_steps=not _tty(), strategy=state.get("strategy", "balanced"))
        state["last_flow"] = fl["id"]
        return None, True
    if cmd == "ask":
        if not rest:
            return header("Agent") + "\n\n  用法：/ask <问题>", True
        text, res = screen_agent(state.get("session_id"), rest)
        state["session_id"] = res["session"]["id"]
        return text, True
    if cmd == "reason":
        from . import reasoning
        res = reasoning.reason(rest, use_web=True, use_llm=True)
        a = res["answer"]
        lines = [header("快速推理", rest[:70], f"{res['intent_label']} · 置信度 {a['confidence']} · {res['source']}"), ""]
        lines.append("  " + a["summary"])
        for key, label in (("constraints", "约束"), ("risks", "风险"), ("next_actions", "下一步")):
            if a.get(key):
                lines.append("")
                lines.append(_c(f"  {label}", C.BOLD))
                for x in a[key][:6]:
                    lines.append(f"    · {x}")
        cites = (res.get("evidence") or {}).get("web") or []
        if cites:
            lines.append("")
            lines.append(_c("  引用", C.BOLD))
            for i, c in enumerate(cites[:5], 1):
                lines.append(f"    [W{i}] {c.get('title', '')[:60]}  {c.get('url', '')[:60]}")
        lines.append("")
        lines.append(_c(f"  耗时 {res['timings_ms']}", C.GREY))
        return "\n".join(lines), True
    if cmd == "catalog":
        cat_name = ""
        in_stock = False
        parts = rest.split()
        q_parts = []
        i = 0
        while i < len(parts):
            if parts[i] in ("-c", "--category") and i + 1 < len(parts):
                cat_name = parts[i + 1]; i += 2
            elif parts[i] in ("-s", "--stock"):
                in_stock = True; i += 1
            else:
                q_parts.append(parts[i]); i += 1
        return screen_catalog_search(" ".join(q_parts), category=cat_name, in_stock=in_stock), True
    if cmd == "part":
        return screen_catalog_part(rest.upper()), True
    if cmd in ("catalog-stats", "catalog_stats", "stats"):
        return screen_catalog_stats(), True
    if cmd == "providers":
        return screen_providers(), True
    if cmd == "provider":
        parts = rest.split()
        if not parts:
            return screen_providers(), True
        sub = parts[0].lower()
        if sub == "set" and len(parts) >= 3:
            pid, key = parts[1], parts[2]
            model = parts[3] if len(parts) > 3 else None
            try:
                providers.set_provider(pid, api_key=key, model=model, make_default=bool(model))
                return header("模型厂商", f"{pid} 已保存密钥") + "\n\n  " + screen_providers().split("\n", 1)[1], True
            except KeyError as exc:
                return header("模型厂商", str(exc)) + "\n\n  未知厂商 ID。", True
        if sub == "default" and len(parts) >= 2:
            try:
                providers.set_default(parts[1], parts[2] if len(parts) > 2 else None)
                return screen_providers(), True
            except KeyError as exc:
                return header("模型厂商", str(exc)) + "\n\n  未知厂商 ID。", True
        if sub == "test" and len(parts) >= 2:
            res = providers.test_provider(parts[1], parts[2] if len(parts) > 2 else None)
            body = header("连通性测试", f"{parts[1]} · {'成功' if res.get('ok') else '失败'} · {res.get('latency_ms')} ms")
            body += "\n\n  " + (f"回复：{res.get('content')}" if res.get("ok") else f"错误：{res.get('error')}")
            return body, True
        if sub in ("list", "ls"):
            return screen_providers(), True
        return header("模型厂商") + "\n\n  用法：/provider set <id> <api_key> [model] | default <id> [model] | test <id>", True
    if cmd == "tools":
        return screen_tools(rest), True
    if cmd == "toolinfo":
        spec = tools_mod.TOOLS.get(rest)
        if not spec:
            return header("工具", rest) + "\n\n  未找到该工具。", True
        return header("工具详情", f"{spec['name']} · {spec['title']}") + "\n\n  " + spec["description"] + "\n\n  " + _c(json.dumps(spec["schema"], ensure_ascii=False, indent=2), C.GREY), True
    if cmd == "tool":
        name, _, arg_text = rest.partition(" ")
        if not name:
            return screen_tools(), True
        try:
            args = json.loads(arg_text) if arg_text.strip() else {}
        except Exception as exc:  # noqa: BLE001
            return header("工具", name) + f"\n\n  参数 JSON 解析失败：{exc}", True
        res = tools_mod.run_tool(name, args)
        body = json.dumps(res.get("result") if res.get("ok") else {"error": res.get("error")}, ensure_ascii=False, indent=2)
        return header("工具", f"{name} · {'成功' if res.get('ok') else '失败'} · {res.get('ms')} ms") + "\n\n  " + body[:5000], True
    if cmd == "sim":
        return screen_sim(rest), True
    if cmd == "mc":
        return screen_monte_carlo(rest), True
    if cmd == "fourier":
        return screen_fourier(rest), True
    if cmd == "svg":
        return screen_svg(rest), True
    if cmd == "examples":
        return screen_examples(), True
    if cmd == "example":
        return screen_example(rest), True
    if cmd == "legacy":
        if not rest:
            return header("旧版命令行", "用法：/legacy <命令>，例如 /legacy engine list") + "\n\n  " + "\n  ".join(
                f"{c['name']:<18} {c['description'][:60]}" for c in legacy_cli.list_commands()["commands"][:30]), True
        return screen_legacy(rest), True
    if cmd == "clear":
        clear()
        return None, True
    return header("未知命令", cmd) + "\n\n  /help 查看全部命令。", True


def tui() -> int:
    _enable_ansi()
    state: dict[str, Any] = {}
    clear()
    # Idle: only a single command line row.
    while True:
        try:
            if _tty():
                sys.stdout.write("\n" + _c("  › ", C.AMBER + C.BOLD))
                sys.stdout.flush()
            line = input()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line.strip():
            continue
        text, keep = handle_command(line, state)
        if not keep:
            break
        if text is not None:
            if _tty():
                clear()
            print(text)
            if _tty():
                ans = wait_enter()
                clear()
                if ans == "q":
                    continue


def main(argv: list[str] | None = None) -> int:
    _enable_ansi()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("tui", "start"):
        return tui()
    cmd = args[0].lower()
    rest = " ".join(args[1:])
    if cmd == "overview":
        print(screen_home())
        return 0
    if cmd == "catalog":
        sub = args[1] if len(args) > 1 else "stats"
        if sub == "download":
            from . import catalog_download
            words = args[2:]
            url = ""
            if "--url" in words:
                i = words.index("--url")
                if i + 1 < len(words):
                    url = words[i + 1]
                    words = words[:i] + words[i + 2:]
            mode = "studio" if "--studio" in words else ("all" if "--all" in words else "core")
            try:
                res = catalog_download.download_sync(mode=mode, base_url=url, include_studio="--studio" in words and mode != "studio")
            except Exception as exc:  # noqa: BLE001
                print(f"下载失败：{type(exc).__name__}: {exc}")
                return 1
            print(res.get("message") or res.get("error") or res.get("status"))
            return 0 if res.get("status") == "done" else 1
        if sub == "stats":
            print(screen_catalog_stats()); return 0
        if sub == "get" and len(args) > 2:
            print(screen_catalog_part(args[2])); return 0
        if sub == "search":
            print(screen_catalog_search(" ".join(args[2:]))); return 0
        print(screen_catalog_stats()); return 0
    if cmd == "providers":
        print(screen_providers()); return 0
    if cmd == "provider":
        text, _ = handle_command("provider " + rest, {})
        print(text); return 0
    if cmd == "tools":
        print(screen_tools(args[1] if len(args) > 1 else "")); return 0
    if cmd == "tool":
        text, _ = handle_command("tool " + rest, {}); print(text); return 0
    if cmd == "reason":
        text, _ = handle_command("reason " + rest, {}); print(text); return 0
    if cmd == "ask":
        text, _ = handle_command("ask " + rest, {}); print(text); return 0
    if cmd == "flow":
        strategy = "balanced"
        words = args[1:]
        if "--strategy" in words:
            i = words.index("--strategy")
            if i + 1 < len(words):
                strategy = words[i + 1]
                words = words[:i] + words[i + 2:]
        prompt = " ".join(w for w in words if w != "--all")
        if not prompt:
            print("usage: flow <prompt> [--strategy fast|balanced|quality|dense] [--all]"); return 2
        fl = run_flow_screens(prompt, all_steps=("--all" in args) or not _tty(), strategy=strategy)
        return 0 if fl.get("status") == "done" else 1
    if cmd == "examples":
        sub = args[1] if len(args) > 1 else "list"
        if sub == "build":
            from . import examples
            res = examples.build_examples(force="--force" in args, progress=lambda m: print(m, flush=True))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if not res["errors"] else 1
        if sub == "show" and len(args) > 2:
            print(screen_example(args[2])); return 0
        print(screen_examples()); return 0
    if cmd == "sim":
        print(screen_sim(rest)); return 0
    if cmd == "mc":
        print(screen_monte_carlo(rest)); return 0
    if cmd == "fourier":
        print(screen_fourier(rest)); return 0
    if cmd == "svg":
        try:
            print(_svg_netlist(rest))
        except ValueError as exc:
            print(str(exc)); return 1
        return 0
    if cmd == "legacy":
        print(screen_legacy(rest)); return 0
    if cmd == "mcp":
        from . import mcp_server
        return mcp_server.main()
    if cmd == "help" or cmd == "--help" or cmd == "-h":
        print(screen_home()); print(); print(HELP); return 0
    # fall through: treat as a TUI command
    text, _ = handle_command(rest if cmd else "", {})
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
