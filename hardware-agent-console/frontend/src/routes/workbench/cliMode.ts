import { fmtBytes, fmtNum, wbApi } from "./wbApi";
import type { ReasonResult } from "./wbTypes";

export type LineKind = "info" | "ok" | "err" | "dim" | "cmd";

export interface CliCtx {
  print: (text: string, kind?: LineKind) => void;
  busy: (on: boolean) => void;
  exit: () => void;
  clear: () => void;
}

function pad(s: string, n: number): string {
  const w = Array.from(s).length;
  return w >= n ? s : s + " ".repeat(n - w);
}

const CLI_HELP: [string, string][] = [
  ["/overview", "工作台状态总览"],
  ["/catalog <关键词>", "检索立创元件库"],
  ["/part <料号>", "查看元件详情，如 /part C8734"],
  ["/providers", "查看 AI 服务商与 Key 状态"],
  ["/tools [分组]", "列出工具"],
  ["/tool <名称> [JSON]", "运行工具"],
  ["/sim <网表>", "电路仿真（; 分隔各行，如 /sim V1 in 0 5; R1 in a 150; D1 a 0 LED; .op）"],
  ["/examples", "列出项目实例"],
  ["/example <ID>", "查看实例摘要与 BOM"],
  ["/legacy <参数>", "调用原命令行程序"],
  ["/reason <问题>", "推理与证据检索"],
  ["/flow <需求>", "分步执行 PCB 流程（每步一行）"],
  ["/agent <问题> · 直接输入文字", "询问 AI Agent"],
  ["/clear", "清空输出"],
  ["/gui · /cli", "返回图形界面"],
];

function printReason(ctx: CliCtx, r: ReasonResult): void {
  ctx.print(`意图: ${r.intent_label} (${r.intent}) · 来源: ${r.source}${r.cached ? " · 缓存" : ""}`, "dim");
  ctx.print(`置信度: ${Math.round((r.answer.confidence || 0) * 100)}%`, "dim");
  ctx.print("");
  ctx.print(r.answer.summary, "info");
  if (r.answer.requirements?.length) {
    ctx.print("");
    ctx.print("要点:", "ok");
    r.answer.requirements.forEach((x) => ctx.print(`  · ${x}`));
  }
  if (r.answer.risks?.length) {
    ctx.print("");
    ctx.print("风险:", "ok");
    r.answer.risks.forEach((x) => ctx.print(`  · ${x}`, "dim"));
  }
  if (r.answer.next_actions?.length) {
    ctx.print("");
    ctx.print("下一步:", "ok");
    r.answer.next_actions.forEach((x) => ctx.print(`  · ${x}`));
  }
  if (r.answer.suggested_tools?.length) {
    ctx.print("");
    ctx.print(`建议工具: ${r.answer.suggested_tools.join(", ")}`, "dim");
  }
  if (r.evidence?.catalog?.length) {
    ctx.print("");
    ctx.print(`立创元件证据 (${r.evidence.catalog.length}):`, "ok");
    r.evidence.catalog.forEach((p) =>
      ctx.print(`  ${pad(p.code, 10)} ${pad(p.mpn || "-", 22)} ${pad(p.package || "-", 14)} 库存 ${fmtNum(p.stock)}`),
    );
  }
  if (r.evidence?.web?.length) {
    ctx.print("");
    ctx.print(`联网证据 (${r.evidence.web.length}):`, "ok");
    r.evidence.web.forEach((c, i) => ctx.print(`  [${i + 1}] ${c.title || c.url}`, "dim"));
  }
  const timings = Object.entries(r.timings_ms || {})
    .map(([k, v]) => `${k}=${Math.round(Number(v))}ms`)
    .join(" ");
  if (timings) ctx.print(`\n耗时: ${timings}`, "dim");
}

export async function runCliLine(line: string, ctx: CliCtx): Promise<void> {
  const raw = line.trim();
  if (!raw) return;
  if (!raw.startsWith("/")) {
    // Plain text goes to the agent, same as in GUI mode.
    await runCliLine(`/agent ${raw}`, ctx);
    return;
  }
  const sp = raw.indexOf(" ");
  const cmd = (sp < 0 ? raw : raw.slice(0, sp)).toLowerCase();
  const arg = sp < 0 ? "" : raw.slice(sp + 1).trim();

  if (cmd === "/gui" || cmd === "/exit" || cmd === "/cli") {
    ctx.exit();
    return;
  }
  if (cmd === "/clear") {
    ctx.clear();
    return;
  }
  if (cmd === "/help" || cmd === "/?") {
    ctx.print("纯命令行模式 · 可用命令：", "ok");
    CLI_HELP.forEach(([c, d]) => ctx.print(`  ${pad(c, 34)} ${d}`));
    return;
  }

  ctx.busy(true);
  try {
    if (cmd === "/overview" || cmd === "/home") {
      const o = await wbApi.overview();
      ctx.print(`立创元件库  ${fmtNum(o.catalog.total)} 条 · ${o.catalog.shard_count} 分片 · 最大分片 ${fmtBytes(o.catalog.largest_shard_bytes)} · 磁盘 ${fmtBytes(o.catalog.disk_bytes)}`, "info");
      ctx.print(`内存预算    ${fmtBytes(o.catalog.memory_budget_bytes)} · 当前 RSS ${fmtBytes(o.catalog.rss_bytes)}`, "dim");
      ctx.print(`AI 服务商   默认 ${o.providers.default} (${o.providers.model || "-"}) · ${o.providers.has_key ? "已配置 Key" : "未配置 Key"} · 已配置 ${o.providers.configured}/${o.providers.total}`, "info");
      ctx.print(`工具        ${o.tools} 个 · ${o.tool_groups.map((g) => `${g.title}(${g.count})`).join(" ")}`, "dim");
      ctx.print(`原命令行    ${o.legacy.commands} 条命令 · ${o.legacy.available ? "桥接可用" : "桥接不可用"}`, "dim");
      ctx.print(`项目实例    ${o.examples} 个`, "dim");
      return;
    }

    if (cmd === "/catalog") {
      if (!arg) {
        ctx.print("用法: /catalog <关键词|分类>", "err");
        return;
      }
      ctx.print(`正在扫描分片: ${arg} …`, "dim");
      const res = await wbApi.catalogSearch({ q: arg, limit: 15 });
      ctx.print(`共 ${fmtNum(res.total)} 条 · 扫描 ${res.scanned_blocks} 块 · ${res.took_ms} ms`, "dim");
      res.items.forEach((p) =>
        ctx.print(
          `${pad(p.code, 9)} ${pad(p.mpn || "-", 22)} ${pad(p.brand || "-", 16)} ${pad(p.package || "-", 12)} 库存 ${pad(fmtNum(p.stock), 9)} ${p.price ? "¥" + p.price : "-"}  ${p.description.slice(0, 48)}`,
        ),
      );
      return;
    }

    if (cmd === "/part") {
      if (!arg) {
        ctx.print("用法: /part C8734", "err");
        return;
      }
      const p = await wbApi.catalogPart(arg.toUpperCase());
      ctx.print(`${p.code}  ${p.mpn || "-"}`, "ok");
      ctx.print(`  品牌    ${p.brand || "-"}`);
      ctx.print(`  分类    ${p.category || "-"}`);
      ctx.print(`  封装    ${p.package || "-"}`);
      ctx.print(`  库存    ${fmtNum(p.stock)}    单价 ${p.price ? "¥" + p.price : "-"}`);
      ctx.print(`  描述    ${p.description || "-"}`);
      ctx.print(`  官方库  ${p.official ? "是" : "否"}   有库存 ${p.in_stock ? "是" : "否"}   来源 ${p.source || "-"}`, "dim");
      return;
    }

    if (cmd === "/providers") {
      const r = await wbApi.providers();
      ctx.print(`默认: ${r.default} · 已配置 ${r.configured.length}/${r.count}`, "dim");
      r.providers.forEach((p) => {
        const mark = p.id === r.default ? "*" : " ";
        const key = p.has_key ? `已配置 ${p.key_masked}` : `未配置 (${p.env.join("/")})`;
        ctx.print(`${mark} ${pad(p.id, 14)} ${pad(p.name_zh || p.name, 16)} ${pad(p.model || "-", 28)} ${key}`, p.has_key ? "info" : "dim");
      });
      ctx.print("\n在图形界面输入 /providers 可设置 Key、切换模型与测试连通性", "dim");
      return;
    }

    if (cmd === "/tools") {
      const r = await wbApi.tools(arg || undefined);
      ctx.print(`共 ${r.tools.length} 个工具`, "dim");
      let last = "";
      r.tools.forEach((t) => {
        if (t.group !== last) {
          last = t.group;
          ctx.print(`\n[${t.group_title || t.group}]`, "ok");
        }
        ctx.print(`  ${pad(t.name, 28)} ${t.title} — ${t.description.slice(0, 60)}`);
      });
      return;
    }

    if (cmd === "/tool") {
      const sp2 = arg.indexOf(" ");
      const name = sp2 < 0 ? arg : arg.slice(0, sp2);
      const rawArgs = sp2 < 0 ? "{}" : arg.slice(sp2 + 1).trim() || "{}";
      if (!name) {
        ctx.print("用法: /tool calc_ohm {\"voltage\":5,\"current\":0.02}", "err");
        return;
      }
      let args: Record<string, unknown>;
      try {
        args = JSON.parse(rawArgs) as Record<string, unknown>;
      } catch {
        ctx.print("参数必须是 JSON 对象", "err");
        return;
      }
      const res = await wbApi.runTool(name, args);
      ctx.print(`${res.ok ? "✓" : "✗"} ${res.tool} · ${res.ms} ms`, res.ok ? "ok" : "err");
      ctx.print(JSON.stringify(res.ok ? res.result : res.error, null, 2), res.ok ? "info" : "err");
      return;
    }

    if (cmd === "/legacy") {
      if (!arg) {
        ctx.print("用法: /legacy <参数>，例如 /legacy engine list", "err");
        return;
      }
      const res = await wbApi.legacyRun(arg);
      ctx.print(`hw_audit ${res.args} → 退出码 ${res.exit_code} · ${res.ms} ms`, res.ok ? "dim" : "err");
      if (res.stdout) ctx.print(res.stdout, "info");
      if (res.stderr) ctx.print(res.stderr, "err");
      return;
    }

    if (cmd === "/sim") {
      if (!arg) {
        ctx.print("用法: /sim [op|tran|dc|ac] <网表，用 ; 分隔各行>", "err");
        ctx.print("示例: /sim V1 in 0 AC 1; R1 in out 1k; C1 out 0 100n; .ac dec 20 1 1meg", "dim");
        return;
      }
      let analysis = "auto";
      let body = arg;
      const m = /^(auto|op|tran|dc|ac)\s+(.+)$/i.exec(arg);
      if (m) {
        analysis = m[1].toLowerCase();
        body = m[2];
      }
      const res = await wbApi.simRun(body.replace(/;\s*/g, "\n"), analysis as "auto" | "op" | "tran" | "dc" | "ac", {
        max_record: 160,
      });
      if (!res.ok) {
        res.errors.forEach((e) => ctx.print("✗ " + e, "err"));
        return;
      }
      ctx.print(`${res.summary || "仿真完成"} · ${res.analysis.toUpperCase()} · ${res.elapsed_ms ?? 0} ms`, "ok");
      if (res.op) {
        Object.entries(res.op.nodes).forEach(([k, v]) => ctx.print(`  ${pad(k, 10)} ${v} V`));
      }
      if (res.tran) {
        res.tran.signal_names.forEach((n) => {
          const m2 = res.tran!.metrics[n];
          if (m2) ctx.print(`  ${pad(n, 10)} ${m2.min} ~ ${m2.max} V  rms=${m2.rms}`);
        });
      }
      if (res.dc) {
        res.dc.signal_names.forEach((n) => {
          const m2 = res.dc!.metrics[n];
          if (m2) ctx.print(`  ${pad(n, 10)} ${m2.start} → ${m2.end} V`);
        });
      }
      if (res.ac) {
        res.ac.signal_names.forEach((n) => {
          const m2 = res.ac!.metrics[n];
          if (m2) {
            const bits = [`峰值 ${m2.peak_db} dB @ ${m2.peak_freq_hz} Hz`];
            if (m2.cutoff_low_hz) bits.push(`下限 ${m2.cutoff_low_hz} Hz`);
            if (m2.cutoff_high_hz) bits.push(`上限 ${m2.cutoff_high_hz} Hz`);
            ctx.print(`  ${pad(n, 10)} ${bits.join(" · ")}`);
          }
        });
      }
      return;
    }

    if (cmd === "/examples") {
      const r = await wbApi.examples();
      if (!r.examples.length) {
        ctx.print("还没有项目实例", "dim");
        return;
      }
      r.examples.forEach((ex) => {
        const s = ex.summary || {};
        ctx.print(`${pad(ex.id, 24)} ${ex.title}`, "ok");
        ctx.print(
          `  ${s.size || "-"} · ${s.layers ?? "-"} 层 · ${s.components ?? "-"} 元件 · ${s.nets ?? "-"} 网络 · 布线 ${s.routed ?? 0}/${s.total_connections ?? 0} · DRC ${s.drc_clean ? "通过" : `${s.drc_violations ?? 0} 项`} · ¥${Number(s.total_cost ?? 0).toFixed(2)}`,
          "dim",
        );
      });
      return;
    }

    if (cmd === "/example") {
      if (!arg) {
        ctx.print("用法: /example ex_env_sensor_node", "err");
        return;
      }
      const d = await wbApi.example(arg);
      const s = d.summary || {};
      ctx.print(`${d.title}  [${d.id}]`, "ok");
      ctx.print(`  ${d.prompt}`, "dim");
      ctx.print(`  ${s.size || "-"} · ${s.layers ?? "-"} 层 · ${s.components ?? "-"} 元件 · ${s.nets ?? "-"} 网络 · 布线 ${s.routed ?? 0}/${s.total_connections ?? 0} · DRC ${s.drc_clean ? "通过" : `${s.drc_violations ?? 0} 项`} · 成本 ¥${Number(s.total_cost ?? 0).toFixed(2)}`);
      ctx.print(`  步骤: ${d.steps.map((x) => `${x.title}(${x.ms}ms)`).join(" → ")}`, "dim");
      ctx.print(`  BOM (${d.bom_rows.length} 行):`, "ok");
      d.bom_rows.slice(0, 20).forEach((b) =>
        ctx.print(`    ${pad(b.refs, 16)} ${pad(b.comment, 22)} ${pad(b.lcsc || "-", 9)} x${b.quantity} @${Number(b.unit_price || 0).toFixed(4)}`),
      );
      ctx.print(`  导出文件: ${d.artifacts.map((a) => `${a.name}(${fmtBytes(a.bytes)})`).join(" ")}`, "dim");
      return;
    }

    if (cmd === "/reason" || cmd === "/ask") {
      if (!arg) {
        ctx.print("用法: /reason <问题>", "err");
        return;
      }
      ctx.print(`推理中: ${arg} …`, "dim");
      const r = await wbApi.reason(arg, { use_web: true, use_llm: true, depth: "auto" });
      printReason(ctx, r);
      return;
    }

    if (cmd === "/flow") {
      if (!arg) {
        ctx.print("用法: /flow <需求描述>", "err");
        return;
      }
      const f = await wbApi.createFlow(arg, "balanced");
      ctx.print(`流程 ${f.id} 已创建 · ${f.total_steps} 步`, "ok");
      let cur = f;
      for (let i = 0; i < f.total_steps + 1; i += 1) {
        if (cur.status === "done" || cur.current_step >= cur.steps.length) break;
        const idx = cur.current_step;
        const title = cur.steps[idx]?.title || idx + 1;
        ctx.print(`▸ STEP ${idx + 1}/${cur.steps.length} ${title} …`, "dim");
        cur = await wbApi.nextFlow(f.id);
        const st = cur.steps[idx];
        if (st.status === "error") {
          ctx.print(`✗ STEP ${idx + 1}/${cur.steps.length} ${title} 失败: ${st.error}`, "err");
          return;
        }
        ctx.print(`✓ STEP ${idx + 1}/${cur.steps.length} ${title} (${st.ms} ms) → 进入下一步`, "ok");
      }
      const last = cur.steps[cur.steps.length - 1]?.result || {};
      const summary = (last.summary || {}) as Record<string, unknown>;
      ctx.print("");
      ctx.print(`流程完成 · 项目 ${String(cur.project_id || "—")}`, "ok");
      if (Object.keys(summary).length) {
        ctx.print(
          `  元件 ${summary.components ?? "-"} · 网络 ${summary.nets ?? "-"} · 布线 ${summary.routed ?? 0}/${summary.total_connections ?? 0} · DRC ${summary.drc_clean ? "通过" : `${summary.drc_violations ?? 0} 项`} · 成本 ¥${Number(summary.total_cost ?? 0).toFixed(2)}`,
          "dim",
        );
      }
      return;
    }

    if (cmd === "/agent" || cmd === "/chat") {
      if (!arg) {
        ctx.print("用法: /agent <问题>", "err");
        return;
      }
      ctx.print(`Agent 处理中: ${arg} …`, "dim");
      const res = await wbApi.agentMessage({ text: arg, use_web: true, use_llm: true });
      const turn = res.turn as Record<string, unknown>;
      const calls = (turn.tool_calls || []) as { tool: string; ok: boolean; ms: number }[];
      calls.forEach((c) => ctx.print(`  ${c.ok ? "✓" : "✗"} ${c.tool} (${c.ms} ms)`, c.ok ? "dim" : "err"));
      if (turn.project_id) ctx.print(`  ◆ 已创建项目 ${String(turn.project_id)}`, "ok");
      ctx.print("");
      ctx.print(String(turn.content || ""), "info");
      return;
    }

    ctx.print(`未知命令: ${cmd} · 输入 /help 查看可用命令`, "err");
  } catch (e) {
    ctx.print(errText(e), "err");
  } finally {
    ctx.busy(false);
  }
}

function errText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}
