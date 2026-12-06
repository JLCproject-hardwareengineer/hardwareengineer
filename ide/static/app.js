(() => {
  "use strict";

  const I18N = {
    zh: {
      subtitle: "硬件设计意图审计 IDE", projectLabel: "项目", noProject: "未检测到项目",
      sourceLabel: "数据源", sourceAuto: "自动", sourceFile: "文件", sourceLive: "实时桥接",
      scan: "扫描", scanTip: "运行设计意图扫描", crosscheck: "交叉校验",
      crosscheckTip: "运行跨层交叉校验（Ctrl+Enter）", explain: "用 LLM 解释",
      save: "保存", saveTip: "保存当前文件（Ctrl+S）", bridge: "桥接", llm: "LLM",
      bridgeOnline: "桥接在线", bridgeOffline: "桥接不可用",
      llmConfigured: "已配置：{names}", llmNone: "未配置 LLM 提供方（设置 API 密钥环境变量后重启）",
      langTip: "切换语言 / Switch language",
      tabFiles: "文件", tabTools: "工具", refresh: "刷新",
      treeLoading: "加载中…", treeEmpty: "（空目录）", treeError: "无法读取该目录",
      sectionTools: "工具目录", toolsEmpty: "暂无可用工具", toolsError: "无法加载工具列表",
      riskRead: "只读", riskWrite: "写入", writeWarn: "写入工具：执行前需要确认",
      runTool: "运行", none: "（无）", arrayHint: "多个值用逗号分隔", jsonHint: "JSON 值",
      invalidJson: "字段 {name} 不是合法 JSON",
      sectionBridge: "桥接", bridgePing: "连通性测试", bridgeStatus: "状态",
      bridgeAvailable: "桥接可用", bridgeUnavailable: "桥接不可用", bridgeEndpoints: "端点",
      sectionCatalog: "元件目录搜索", catKeyword: "关键词", catKeywordPh: "例如 10k",
      catPackage: "封装", catPackagePh: "例如 0603", catInStock: "仅显示有库存", catSearch: "搜索",
      catSearching: "搜索中…", catEmpty: "无结果", catUnavailable: "元件目录不可用",
      colLcsc: "LCSC", colMpn: "MPN", colPackage: "封装", colStock: "库存", colDesc: "描述",
      tabEditor: "编辑器", tabGraph: "网络图", tabReport: "报告", tabDesign: "设计与知识",
      designTitle: "一句话硬件设计", designPlaceholder: "例如：做一个 ESP32-S3 的 USB-C 飞控，5V 输入，带 IMU、气压计、CAN 和 4 路电机输出",
      designHint: "块级方案，不是完成原理图；请核对数据手册", troubleshootHint: "合并扫描/交叉校验，并附知识引用",
      designGenerate: "生成方案", designBusy: "生成中…", designEmpty: "尚无方案或搜索结果。", designDone: "方案已生成",
      designSummary: "块 {blocks} · 候选 {candidates} · 待补 {unresolved}",
      designCandidates: "候选", designUnresolved: "待补项", designRisks: "风险", designCitations: "知识引用",
      knowledgeTitle: "知识库搜索", knowledgePlaceholder: "搜索元件、手册、设计规则…", knowledgeSearch: "搜索",
      knowledgeComponents: "元件", knowledgeDocs: "知识条目",
      troubleshootTitle: "硬件排查", troubleshootRun: "运行排查", troubleshootBusy: "排查中…",
      troubleshootSummary: "错误 {errors} · 警告 {warnings} · 提示 {infos}",
      troubleshootCauses: "可能原因", troubleshootActions: "下一步检查",
      designError: "设计生成失败", searchError: "知识搜索失败", troubleshootError: "排查失败",
      editorEmpty: "从“文件”标签打开一个文件", codeLabel: "文件内容",
      binaryNotice: "二进制文件（{size} 字节），无法在此编辑：{name}",
      unsaved: "未保存的修改", closeTab: "关闭 {name}",
      savedToast: "已保存 {name}", savedLog: "已保存 {path}，备份：{backup}",
      conflictTitle: "保存冲突",
      conflictBody: "{name} 自打开后在磁盘上被修改。可以从磁盘重新加载（放弃你的修改），或覆盖磁盘上的文件。",
      reloadDisk: "从磁盘重新加载", overwrite: "覆盖", cancel: "取消",
      reloadedToast: "已从磁盘重新加载 {name}",
      discardTitle: "放弃未保存的修改？", discardBody: "{name} 有未保存的修改。", discard: "放弃",
      graphReload: "重新加载", graphReset: "重置视图", graphHint: "滚轮缩放 · 拖动平移 · 点击节点筛选报告",
      legendComponents: "元件", legendNets: "网络", graphLoading: "正在加载网络图…", graphEmpty: "暂无网络图数据",
      reportEmpty: "暂无报告。请运行“扫描”或“交叉校验”。",
      metaMode: "模式", metaGenerated: "生成时间", metaProject: "项目", metaSource: "数据源",
      cardErrors: "错误", cardWarnings: "警告", cardInfos: "提示", cardFindings: "发现项",
      layersHeading: "检查层", layerVerified: "已验证", layerPartial: "部分验证", layerNotVerified: "未验证",
      checked: "已检查", reportWarnings: "报告告警",
      sevAll: "全部", sevError: "错误", sevWarning: "警告", sevInfo: "提示", sevFilter: "严重程度筛选",
      searchFindings: "搜索 ID、规则、标题、位号、网络…", focusLabel: "聚焦：{label}", clearFocus: "清除聚焦",
      colId: "ID", colRule: "规则", colSeverity: "严重程度", colTitle: "标题",
      colDesignator: "位号", colPin: "引脚", colNets: "网络", noFindings: "没有符合筛选条件的发现项",
      evidenceEmpty: "选择一个发现项以查看证据", evidenceHeading: "证据", repairOptions: "修复选项",
      explanation: "解释", repairPlanBtn: "修复计划（试运行）", planning: "正在生成计划…",
      noActions: "该计划没有动作", reversible: "可逆", irreversible: "不可逆", planActions: "计划动作",
      repairAck: "我了解这会写入项目文件", repairApply: "应用修复", applying: "正在应用…",
      repairOk: "修复已应用", repairFailed: "修复失败", repairApplied: "已应用",
      repairRolledBack: "已回滚", repairValidation: "验证",
      agentTitle: "智能体", chatEmpty: "向智能体提问，例如：“为什么 R5 未通过上拉检查？”",
      chatPlaceholder: "输入消息（Enter 发送，Shift+Enter 换行）", send: "发送", thinking: "思考中…",
      noReply: "（无回复）", roleUser: "你", roleAgent: "智能体", stepsLabel: "步骤（{n}）",
      step_done: "完成", step_error: "错误", step_pending: "待确认",
      pendingTitle: "待审批操作", approve: "批准", reject: "拒绝",
      llmOk: "LLM", llmOffline: "离线路由", llmUnavailable: "LLM 不可用",
      consoleTitle: "控制台", consoleClear: "清空", consoleCollapse: "收起", consoleExpand: "展开",
      lvlInfo: "信息", lvlWarn: "警告", lvlError: "错误", logEmpty: "暂无日志",
      logsFailed: "无法获取服务器日志", errorPrefix: "错误：", networkError: "无法连接本地服务器",
      httpError: "请求失败（HTTP {status}）", unexpected: "发生未知错误",
      confirmTitle: "确认执行", confirmApply: "应用（确认）", toolResult: "工具 {name}：{status}",
      toolCancelled: "已取消工具 {name}", auditRunning: "正在运行 {mode}…",
      auditDone: "审计完成：{errors} 个错误，{warnings} 个警告", connected: "已连接工作区 {workspace}",
    },
    en: {
      subtitle: "Hardware design-intent audit IDE", projectLabel: "Project", noProject: "No project detected",
      sourceLabel: "Source", sourceAuto: "Auto", sourceFile: "File", sourceLive: "Live bridge",
      scan: "Scan", scanTip: "Run design-intent scan", crosscheck: "Crosscheck",
      crosscheckTip: "Run cross-layer crosscheck (Ctrl+Enter)", explain: "Explain with LLM",
      save: "Save", saveTip: "Save current file (Ctrl+S)", bridge: "Bridge", llm: "LLM",
      bridgeOnline: "Bridge available", bridgeOffline: "Bridge unavailable",
      llmConfigured: "Configured: {names}", llmNone: "No LLM provider configured (set an API key environment variable, then restart)",
      langTip: "Switch language / 切换语言",
      tabFiles: "Files", tabTools: "Tools", refresh: "Refresh",
      treeLoading: "Loading…", treeEmpty: "(empty folder)", treeError: "Cannot read this folder",
      sectionTools: "Tool catalog", toolsEmpty: "No tools available", toolsError: "Cannot load tools",
      riskRead: "read", riskWrite: "write", writeWarn: "Write tool: confirmation is required before it runs",
      runTool: "Run", none: "(none)", arrayHint: "Comma-separated values", jsonHint: "JSON value",
      invalidJson: "Field {name} is not valid JSON",
      sectionBridge: "Bridge", bridgePing: "Ping", bridgeStatus: "Status",
      bridgeAvailable: "Bridge available", bridgeUnavailable: "Bridge unavailable", bridgeEndpoints: "Endpoints",
      sectionCatalog: "Parts catalog", catKeyword: "Keyword", catKeywordPh: "e.g. 10k",
      catPackage: "Package", catPackagePh: "e.g. 0603", catInStock: "In stock only", catSearch: "Search",
      catSearching: "Searching…", catEmpty: "No results", catUnavailable: "Parts catalog unavailable",
      colLcsc: "LCSC", colMpn: "MPN", colPackage: "Package", colStock: "Stock", colDesc: "Description",
      tabEditor: "Editor", tabGraph: "Graph", tabReport: "Report", tabDesign: "Design & Knowledge",
      designTitle: "One-sentence hardware design", designPlaceholder: "e.g. ESP32-S3 USB-C flight controller, 5V input, IMU, barometer, CAN and 4 motor outputs",
      designHint: "Block-level plan, not a finished schematic; verify datasheets", troubleshootHint: "Merges scan/crosscheck and cites engineering guidance",
      designGenerate: "Generate plan", designBusy: "Generating…", designEmpty: "No plan or search results yet.", designDone: "Plan generated",
      designSummary: "Blocks {blocks} · Candidates {candidates} · Unresolved {unresolved}",
      designCandidates: "Candidates", designUnresolved: "Unresolved", designRisks: "Risks", designCitations: "Citations",
      knowledgeTitle: "Knowledge search", knowledgePlaceholder: "Search parts, handbook, design rules…", knowledgeSearch: "Search",
      knowledgeComponents: "Components", knowledgeDocs: "Knowledge",
      troubleshootTitle: "Hardware troubleshooting", troubleshootRun: "Run troubleshooting", troubleshootBusy: "Troubleshooting…",
      troubleshootSummary: "Errors {errors} · Warnings {warnings} · Info {infos}",
      troubleshootCauses: "Likely causes", troubleshootActions: "Next checks",
      designError: "Design generation failed", searchError: "Knowledge search failed", troubleshootError: "Troubleshooting failed",
      editorEmpty: "Open a file from the Files tab", codeLabel: "File contents",
      binaryNotice: "Binary file ({size} bytes), cannot be edited here: {name}",
      unsaved: "Unsaved changes", closeTab: "Close {name}",
      savedToast: "Saved {name}", savedLog: "Saved {path}, backup: {backup}",
      conflictTitle: "Save conflict",
      conflictBody: "{name} changed on disk since it was opened. Reload from disk (discarding your edits) or overwrite the file on disk.",
      reloadDisk: "Reload from disk", overwrite: "Overwrite", cancel: "Cancel",
      reloadedToast: "Reloaded {name} from disk",
      discardTitle: "Discard unsaved changes?", discardBody: "{name} has unsaved changes.", discard: "Discard",
      graphReload: "Reload", graphReset: "Reset view", graphHint: "Wheel: zoom · Drag: pan · Click a node to filter findings",
      legendComponents: "Components", legendNets: "Nets", graphLoading: "Loading graph…", graphEmpty: "No graph data yet",
      reportEmpty: "No report yet. Run Scan or Crosscheck.",
      metaMode: "Mode", metaGenerated: "Generated", metaProject: "Project", metaSource: "Source",
      cardErrors: "Errors", cardWarnings: "Warnings", cardInfos: "Info", cardFindings: "Findings",
      layersHeading: "Layers", layerVerified: "verified", layerPartial: "partial", layerNotVerified: "not verified",
      checked: "checked", reportWarnings: "Report warnings",
      sevAll: "All", sevError: "Error", sevWarning: "Warning", sevInfo: "Info", sevFilter: "Severity filter",
      searchFindings: "Search id, rule, title, designator, net…", focusLabel: "Focus: {label}", clearFocus: "Clear focus",
      colId: "ID", colRule: "Rule", colSeverity: "Severity", colTitle: "Title",
      colDesignator: "Designator", colPin: "Pin", colNets: "Nets", noFindings: "No findings match the filter",
      evidenceEmpty: "Select a finding to inspect its evidence", evidenceHeading: "Evidence", repairOptions: "Repair options",
      explanation: "Explanation", repairPlanBtn: "Repair plan (dry-run)", planning: "Planning…",
      noActions: "This plan has no actions", reversible: "reversible", irreversible: "irreversible", planActions: "Plan actions",
      repairAck: "I understand this writes to the project", repairApply: "Apply repair", applying: "Applying…",
      repairOk: "Repair applied", repairFailed: "Repair failed", repairApplied: "Applied",
      repairRolledBack: "Rolled back", repairValidation: "Validation",
      agentTitle: "Agent", chatEmpty: "Ask the agent, e.g. “Why does R5 fail the pull-up check?”",
      chatPlaceholder: "Message (Enter to send, Shift+Enter for a new line)", send: "Send", thinking: "Thinking…",
      noReply: "(no reply)", roleUser: "You", roleAgent: "Agent", stepsLabel: "Steps ({n})",
      step_done: "done", step_error: "error", step_pending: "pending",
      pendingTitle: "Pending approval", approve: "Approve", reject: "Reject",
      llmOk: "LLM", llmOffline: "Offline router", llmUnavailable: "LLM unavailable",
      consoleTitle: "Console", consoleClear: "Clear", consoleCollapse: "Collapse", consoleExpand: "Expand",
      lvlInfo: "info", lvlWarn: "warn", lvlError: "error", logEmpty: "No log entries yet",
      logsFailed: "Cannot fetch server logs", errorPrefix: "Error: ", networkError: "Cannot reach the local server",
      httpError: "Request failed (HTTP {status})", unexpected: "Unexpected error",
      confirmTitle: "Confirm action", confirmApply: "Apply (confirm)", toolResult: "Tool {name}: {status}",
      toolCancelled: "Cancelled tool {name}", auditRunning: "Running {mode}…",
      auditDone: "Audit finished: {errors} errors, {warnings} warnings", connected: "Connected to workspace {workspace}",
    },
  };

  const TOKEN = document.querySelector('meta[name="hw-audit-token"]').content;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const SVG_TAGS = new Set(["svg", "g", "rect", "line", "text", "title"]);
  const LANG_KEY = "hwaudit.lang";
  const LOG_LIMIT = 500;
  const NODE_W = 170, NODE_H = 22, ROW = 28, GAP = 240, PAD = 12;
  const SEV_KEYS = { error: "sevError", warning: "sevWarning", info: "sevInfo" };
  const LAYER_KEYS = { verified: "layerVerified", partial: "layerPartial", not_verified: "layerNotVerified" };
  const LLM_KEYS = { ok: "llmOk", offline: "llmOffline" };
  const CARDS = [["cardErrors", "errors"], ["cardWarnings", "warnings"], ["cardInfos", "infos"], ["cardFindings", "findings"]];

  const state = {
    lang: resolveLang(),
    status: null,
    files: { cache: {}, open: new Set() },
    editor: { tabs: [], active: null, saving: false },
    graph: { key: null, data: null, loading: false, seq: 0, view: null, base: null, selected: null },
    report: { data: null, filter: "all", focus: null, selected: null, plans: {} },
    tools: { list: null, selected: null, values: {} },
    bridge: { last: null },
    catalog: { result: null },
    design: { plan: null, knowledge: null, troubleshoot: null, busy: false },
    chat: { messages: [], busy: false, llm: null },
    logs: { entries: [], seen: new Set(), collapsed: false, failing: false },
  };
  let gutterLines = 0;

  const $ = (id) => document.getElementById(id);
  const qsa = (selector) => document.querySelectorAll(selector);

  function resolveLang() {
    let saved = null;
    try { saved = localStorage.getItem(LANG_KEY); } catch { /* storage unavailable */ }
    if (saved === "zh" || saved === "en") return saved;
    return (navigator.language || "").startsWith("zh") ? "zh" : "en";
  }

  function setLang(lang) {
    state.lang = lang;
    try { localStorage.setItem(LANG_KEY, lang); } catch { /* storage unavailable */ }
    applyLanguage();
  }

  function applyLanguage() {
    document.documentElement.lang = state.lang;
    for (const node of qsa("[data-i18n]")) node.textContent = t(node.dataset.i18n);
    for (const node of qsa("[data-i18n-title]")) node.title = t(node.dataset.i18nTitle);
    for (const node of qsa("[data-i18n-aria]")) node.setAttribute("aria-label", t(node.dataset.i18nAria));
    for (const node of qsa("[data-i18n-placeholder]")) node.placeholder = t(node.dataset.i18nPlaceholder);
    renderAll();
  }

  function fill(text, vars) {
    return vars ? text.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : text;
  }

  function t(key, vars) {
    return fill(I18N[state.lang][key] ?? I18N.en[key] ?? key, vars);
  }

  function locOf(key, vars) {
    return { zh: fill(I18N.zh[key] ?? key, vars), en: fill(I18N.en[key] ?? key, vars) };
  }

  function tr(value) {
    if (value === null || value === undefined) return "";
    if (typeof value !== "object") return String(value);
    const hit = value[state.lang] || value.en || value.zh;
    if (typeof hit === "string" && hit) return hit;
    return Object.values(value).find((v) => typeof v === "string" && v) || "";
  }

  function isLoc(value) {
    return value !== null && typeof value === "object" && ("zh" in value || "en" in value);
  }

  function show(value) {
    if (value === null || value === undefined) return "—";
    if (typeof value === "object") return isLoc(value) ? tr(value) : JSON.stringify(value);
    return String(value);
  }

  function typeOf(prop) {
    return [].concat(prop.type ?? "string")[0];
  }

  function el(tag, props, kids) {
    const node = SVG_TAGS.has(tag) ? document.createElementNS(SVG_NS, tag) : document.createElement(tag);
    for (const [k, v] of Object.entries(props ?? {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (k === "style") Object.assign(node.style, v);
      else if (k === "value") node.value = v;
      else node.setAttribute(k, v === true ? "" : String(v));
    }
    return append(node, kids);
  }

  function append(node, kids) {
    for (const kid of [kids].flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      node.append(kid instanceof Node ? kid : String(kid));
    }
    return node;
  }

  function setChildren(node, kids) {
    node.replaceChildren();
    return append(node, kids);
  }

  class ApiError extends Error {
    constructor(status, code, loc) {
      super(code);
      this.status = status;
      this.code = code;
      this.loc = loc;
    }
  }

  async function api(method, path, body) {
    const init = { method, credentials: "omit", headers: { "X-HW-Audit-Token": TOKEN } };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch {
      throw new ApiError(0, "network", locOf("networkError"));
    }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const err = data?.error ?? {};
      const msg = err.message ?? locOf("httpError", { status: res.status });
      throw new ApiError(res.status, err.code ?? "http", typeof msg === "string" ? { zh: msg, en: msg } : msg);
    }
    return data ?? {};
  }

  function guard(promise) {
    promise.catch(fail);
  }

  function toast(text, level = "info") {
    const box = $("toasts");
    const node = el("div", { class: `toast ${level}`, role: level === "error" ? "alert" : "status" }, tr(text));
    box.append(node);
    while (box.children.length > 4) box.firstElementChild.remove();
    setTimeout(() => node.remove(), 5000);
  }

  function log(level, text, pre = false) {
    const logs = state.logs;
    logs.entries.push({ time: new Date().toTimeString().slice(0, 8), level, text, pre });
    if (logs.entries.length > LOG_LIMIT) logs.entries.splice(0, logs.entries.length - LOG_LIMIT);
    renderConsole();
  }

  function errorText(err) {
    const isApi = err instanceof ApiError;
    const loc = isApi ? err.loc : locOf("unexpected");
    const tag = ` [${isApi ? err.code : "internal"}]`;
    return { zh: I18N.zh.errorPrefix + loc.zh + tag, en: I18N.en.errorPrefix + loc.en + tag };
  }

  function fail(err) {
    if (!(err instanceof ApiError)) console.error(err);
    const text = errorText(err);
    toast(text, "error");
    log("error", text);
  }

  function ask(title, body, actions) {
    return new Promise((resolve) => {
      const dlg = el("dialog", { class: "dialog" }, [
        el("h2", {}, title),
        body,
        el("form", { method: "dialog", class: "dialog-actions" }, actions.map(([value, label, kind]) =>
          el("button", { type: "submit", value, class: kind ? `btn ${kind}` : "btn" }, label))),
      ]);
      dlg.addEventListener("close", () => {
        resolve(dlg.returnValue || null);
        dlg.remove();
      });
      document.body.append(dlg);
      dlg.showModal();
    });
  }

  async function loadStatus() {
    try {
      state.status = await api("GET", "/api/status");
      log("info", locOf("connected", { workspace: state.status.workspace ?? "-" }));
    } catch (err) {
      fail(err);
    }
    renderTopbar();
  }

  function projectPath() {
    const project = state.status?.project;
    return project?.detected && project.path ? project.path : null;
  }

  function renderTopbar() {
    const s = state.status;
    const project = s?.project;
    setChildren($("projectLabel"), project?.detected
      ? [el("span", { class: "muted" }, `${t("projectLabel")}: `), el("strong", {}, project.name || project.path || "")]
      : el("span", { class: "muted" }, t("noProject")));
    const bridge = s?.bridge;
    const llm = s?.llm;
    const names = (llm?.providers ?? []).filter((p) => p.configured).map((p) => tr(p.name) || p.id).join(", ");
    setPill("bridgePill", !!bridge?.available, bridge?.available ? t("bridgeOnline") : (tr(bridge?.hint) || t("bridgeOffline")));
    setPill("llmPill", !!llm?.configured, llm?.configured ? t("llmConfigured", { names: names || "-" }) : t("llmNone"));
  }

  function setPill(id, on, title) {
    $(id).classList.toggle("on", on);
    $(id).title = title;
  }

  async function loadDir(path) {
    try {
      state.files.cache[path] = (await api("GET", `/api/tree?path=${encodeURIComponent(path)}`)).entries ?? [];
    } catch (err) {
      state.files.cache[path] = null;
      fail(err);
    }
    renderTree();
  }

  async function toggleDir(path) {
    const files = state.files;
    if (files.open.delete(path)) return renderTree();
    files.open.add(path);
    renderTree();
    if (files.cache[path] == null) await loadDir(path);
  }

  function refreshTree() {
    state.files.cache = {};
    return Promise.all(["", ...state.files.open].map(loadDir));
  }

  function renderTree() {
    setChildren($("fileTree"), el("ul", { class: "tree" }, treeItems("", 0)));
  }

  function treeItems(path, depth) {
    const entries = state.files.cache[path];
    if (entries === undefined) return treeNote(t("treeLoading"));
    if (entries === null) return treeNote(t("treeError"), "err-text");
    if (!entries.length) return treeNote(t("treeEmpty"));
    return entries.map((entry) => {
      const isDir = entry.type === "dir";
      const open = isDir && state.files.open.has(entry.path);
      const row = el("button", {
        type: "button",
        class: "tree-row",
        title: entry.path,
        style: { paddingLeft: `${6 + depth * 14}px` },
        "aria-expanded": isDir ? String(open) : null,
        onclick: () => guard(isDir ? toggleDir(entry.path) : openFile(entry.path)),
      }, [
        el("span", { class: "caret", "aria-hidden": "true" }, isDir ? (open ? "▾" : "▸") : ""),
        el("span", { class: "name" }, entry.name),
        isDir ? null : el("span", { class: "size" }, fmtSize(entry.size)),
      ]);
      return el("li", {}, [row, open ? el("ul", { class: "tree" }, treeItems(entry.path, depth + 1)) : null]);
    });
  }

  function treeNote(text, cls) {
    return [el("li", { class: `tree-note ${cls ?? ""}` }, text)];
  }

  function fmtSize(bytes) {
    if (typeof bytes !== "number") return "";
    if (bytes < 1024) return `${bytes} B`;
    return bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  }

  function activeTab() {
    return state.editor.tabs.find((tab) => tab.path === state.editor.active) ?? null;
  }

  async function openFile(path) {
    const ed = state.editor;
    if (!ed.tabs.some((tab) => tab.path === path)) {
      const f = await api("GET", `/api/file?path=${encodeURIComponent(path)}`);
      const text = f.binary ? "" : (f.text ?? "");
      ed.tabs.push({
        path,
        name: path.split(/[\\/]/).pop(),
        binary: !!f.binary,
        size: f.size ?? 0,
        sha256: f.sha256 ?? null,
        text,
        savedText: text,
      });
    }
    ed.active = path;
    showTab("center", "editor");
    renderEditor();
  }

  function renderEditor() {
    const tab = activeTab();
    renderEditorTabs();
    $("editorEmpty").hidden = !!tab;
    $("editorBinary").hidden = !tab?.binary;
    $("editorWrap").hidden = !tab || tab.binary;
    if (tab?.binary) $("editorBinary").textContent = t("binaryNotice", { size: tab.size, name: tab.name });
    if (tab && !tab.binary) {
      const ta = $("code");
      if (ta.value !== tab.text) ta.value = tab.text;
      updateGutter(tab.text);
    }
    $("saveBtn").disabled = !tab || tab.binary || state.editor.saving;
  }

  function renderEditorTabs() {
    const ed = state.editor;
    const active = activeTab();
    setChildren($("editorTabs"), ed.tabs.map((tab) => {
      const on = tab === active;
      const label = t("closeTab", { name: tab.name });
      return el("div", { class: `etab${on ? " on" : ""}` }, [
        el("button", {
          type: "button",
          class: "etab-main",
          title: tab.path,
          "aria-pressed": String(on),
          onclick: () => {
            ed.active = tab.path;
            renderEditor();
          },
        }, [
          tab.name,
          el("span", { class: "dirty", title: t("unsaved"), hidden: tab.text === tab.savedText }, "•"),
        ]),
        el("button", { type: "button", class: "etab-close", title: label, "aria-label": label, onclick: () => guard(closeTab(tab.path)) }, "×"),
      ]);
    }));
  }

  async function closeTab(path) {
    const ed = state.editor;
    const tab = ed.tabs.find((x) => x.path === path);
    if (!tab) return;
    if (tab.text !== tab.savedText) {
      const choice = await ask(t("discardTitle"), el("p", {}, t("discardBody", { name: tab.name })), [
        ["cancel", t("cancel")],
        ["discard", t("discard"), "danger"],
      ]);
      if (choice !== "discard") return;
    }
    ed.tabs = ed.tabs.filter((x) => x !== tab);
    if (ed.active === path) ed.active = ed.tabs.length ? ed.tabs[ed.tabs.length - 1].path : null;
    renderEditor();
  }

  async function saveActive() {
    const ed = state.editor;
    const tab = activeTab();
    if (!tab || tab.binary || ed.saving) return;
    ed.saving = true;
    renderEditor();
    try {
      markSaved(tab, await api("PUT", "/api/file", { path: tab.path, text: tab.text, expectedSha256: tab.sha256 }));
    } catch (err) {
      if (err.status === 409) await resolveConflict(tab);
      else fail(err);
    } finally {
      ed.saving = false;
      renderEditor();
    }
  }

  function markSaved(tab, res) {
    tab.savedText = tab.text;
    tab.sha256 = res.sha256 ?? null;
    toast(locOf("savedToast", { name: tab.name }));
    log("info", locOf("savedLog", { path: tab.path, backup: res.backup ?? "-" }));
  }

  async function resolveConflict(tab) {
    const choice = await ask(t("conflictTitle"), el("p", {}, t("conflictBody", { name: tab.name })), [
      ["cancel", t("cancel")],
      ["reload", t("reloadDisk")],
      ["overwrite", t("overwrite"), "danger"],
    ]);
    if (choice === "reload") {
      const f = await api("GET", `/api/file?path=${encodeURIComponent(tab.path)}`);
      tab.text = f.text ?? "";
      tab.savedText = tab.text;
      tab.sha256 = f.sha256 ?? null;
      toast(locOf("reloadedToast", { name: tab.name }));
    } else if (choice === "overwrite") {
      markSaved(tab, await api("PUT", "/api/file", { path: tab.path, text: tab.text, expectedSha256: null }));
    }
  }

  function updateGutter(text) {
    const count = text.split("\n").length;
    if (count === gutterLines) return;
    gutterLines = count;
    $("gutter").textContent = Array.from({ length: count }, (_, i) => i + 1).join("\n");
  }

  async function loadTools() {
    try {
      state.tools.list = (await api("GET", "/api/tools")).tools ?? [];
    } catch (err) {
      state.tools.list = null;
      fail(err);
    }
    renderTools();
  }

  function renderTools() {
    const tools = state.tools.list;
    const groups = new Map();
    for (const tool of tools ?? []) {
      const key = tr(tool.group) || "—";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(tool);
    }
    const nodes = [];
    for (const [group, items] of groups) nodes.push(el("h3", { class: "group-title" }, group), items.map(toolButton));
    setChildren($("toolList"), tools === null ? el("p", { class: "err-text" }, t("toolsError"))
      : tools.length ? nodes : el("p", { class: "muted" }, t("toolsEmpty")));
    renderToolForm();
  }

  function toolButton(tool) {
    const on = state.tools.selected === tool.name;
    const write = tool.risk === "write";
    return el("button", {
      type: "button",
      class: `tool-item${on ? " on" : ""}`,
      "aria-pressed": String(on),
      title: tr(tool.description),
      onclick: () => {
        state.tools.selected = tool.name;
        renderTools();
      },
    }, [
      el("span", { class: "tool-title" }, tr(tool.title) || tool.name),
      el("span", { class: "tool-meta" }, [
        el("code", {}, tool.name),
        el("span", { class: `risk risk-${write ? "write" : "read"}` }, t(write ? "riskWrite" : "riskRead")),
      ]),
    ]);
  }

  function renderToolForm() {
    const tool = state.tools.list?.find((x) => x.name === state.tools.selected);
    if (!tool) return setChildren($("toolForm"), null);
    const schema = tool.parameters ?? {};
    const required = new Set(schema.required ?? []);
    if (!state.tools.values[tool.name]) state.tools.values[tool.name] = {};
    const saved = state.tools.values[tool.name];
    const fields = Object.entries(schema.properties ?? {}).map(([key, prop]) => fieldNode(key, prop, required.has(key), saved));
    return setChildren($("toolForm"), el("form", {
      class: "tool-form",
      onsubmit: (e) => {
        e.preventDefault();
        guard(runSelectedTool(tool));
      },
    }, [
      el("h3", {}, tr(tool.title) || tool.name),
      el("p", { class: "muted" }, tr(tool.description)),
      tool.risk === "write" ? el("p", { class: "warn" }, t("writeWarn")) : null,
      fields,
      el("button", { type: "submit", class: "btn primary" }, t("runTool")),
    ]));
  }

  function fieldNode(key, prop, required, saved) {
    const type = typeOf(prop);
    const raw = key in saved ? saved[key] : initialValue(prop);
    const label = `${key}${required ? " *" : ""}`;
    if (type === "boolean") {
      return el("label", { class: "check" }, [
        el("input", { type: "checkbox", checked: raw === true, onchange: (e) => { saved[key] = e.target.checked; } }),
        el("span", {}, label),
      ]);
    }
    const onInput = (e) => {
      saved[key] = e.target.value;
    };
    let input;
    if (Array.isArray(prop.enum)) {
      input = el("select", { onchange: onInput }, [
        el("option", { value: "" }, t("none")),
        prop.enum.map((v) => el("option", { value: String(v), selected: String(v) === String(raw) }, String(v))),
      ]);
    } else if (type === "number" || type === "integer") {
      input = el("input", { type: "number", step: type === "integer" ? "1" : "any", min: prop.minimum, max: prop.maximum, value: raw, oninput: onInput });
    } else if (type === "string" || type === "array") {
      input = el("input", { type: "text", value: raw, placeholder: type === "array" ? t("arrayHint") : "", oninput: onInput });
    } else {
      input = el("textarea", { rows: "3", value: raw, placeholder: t("jsonHint"), oninput: onInput });
    }
    input.required = required;
    return el("label", { class: "field" }, [
      el("span", { class: "field-name" }, label),
      input,
      prop.description ? el("span", { class: "hint" }, tr(prop.description)) : null,
    ]);
  }

  function initialValue(prop) {
    const type = typeOf(prop);
    const d = prop.default;
    if (type === "boolean") return d === true;
    if (d === undefined || d === null) return "";
    if (type === "array") return Array.isArray(d) ? d.join(", ") : String(d);
    if (type === "string" || type === "number" || type === "integer" || Array.isArray(prop.enum)) return String(d);
    return JSON.stringify(d);
  }

  function buildArgs(tool, saved) {
    const schema = tool.parameters ?? {};
    const required = new Set(schema.required ?? []);
    const args = {};
    for (const [key, prop] of Object.entries(schema.properties ?? {})) {
      const value = coerce(key, prop, key in saved ? saved[key] : initialValue(prop), required.has(key));
      if (value !== undefined) args[key] = value;
    }
    return args;
  }

  function coerce(key, prop, raw, required) {
    const type = typeOf(prop);
    if (type === "boolean") return raw === true;
    if (Array.isArray(prop.enum)) return prop.enum.find((v) => String(v) === String(raw));
    const text = String(raw ?? "").trim();
    if (type === "array") {
      const items = text.split(",").map((s) => s.trim()).filter(Boolean);
      return items.length || required ? items : undefined;
    }
    if (text === "") return undefined;
    if (type === "number" || type === "integer") return Number(text);
    if (type === "string") return text;
    try {
      return JSON.parse(text);
    } catch {
      throw new ApiError(0, "invalid_input", locOf("invalidJson", { name: key }));
    }
  }

  async function runSelectedTool(tool) {
    const args = buildArgs(tool, state.tools.values[tool.name] ?? {});
    await invokeTool(tool.name, args, false);
  }

  async function invokeTool(name, args, confirmed) {
    const res = await api("POST", "/api/tools/run", { name, args, confirm: confirmed });
    if (res.status === "pending_confirmation" && !confirmed) {
      const choice = await ask(t("confirmTitle"), [
        el("p", {}, tr(res.description) || tr(res.message)),
        el("pre", { class: "json-pre" }, JSON.stringify(args, null, 2)),
      ], [
        ["cancel", t("cancel")],
        ["apply", t("confirmApply"), "primary"],
      ]);
      if (choice !== "apply") {
        log("info", locOf("toolCancelled", { name }));
        return res;
      }
      return invokeTool(name, args, true);
    }
    const level = !res.ok || res.status === "error" ? "error" : res.status === "pending_confirmation" ? "warn" : "info";
    const summary = locOf("toolResult", { name, status: res.status ?? "-" });
    log(level, summary);
    if (res.message) log(level, res.message);
    if (res.result !== undefined && res.result !== null) log("info", JSON.stringify(res.result, null, 2), true);
    toast(res.message ?? summary, level === "error" ? "error" : "info");
    return res;
  }

  async function bridgePing() {
    const res = await api("POST", "/api/bridge/ping");
    state.bridge.last = { type: "ping", res };
    renderBridge();
    log(res.ok ? "info" : "warn", res.message ?? locOf(res.ok ? "bridgeAvailable" : "bridgeUnavailable"));
  }

  async function bridgeStatus() {
    const res = await api("GET", "/api/bridge/status");
    state.bridge.last = { type: "status", res };
    if (state.status) state.status.bridge = res;
    renderTopbar();
    renderBridge();
  }

  function renderBridge() {
    const last = state.bridge.last;
    if (!last) return setChildren($("bridgeOut"), null);
    if (last.type === "ping") {
      return setChildren($("bridgeOut"), [
        el("p", { class: last.res.ok ? "ok-text" : "err-text" }, tr(last.res.message)),
        last.res.endpoint ? el("pre", { class: "json-pre" }, JSON.stringify(last.res.endpoint, null, 2)) : null,
      ]);
    }
    const s = last.res;
    return setChildren($("bridgeOut"), [
      el("p", { class: s.available ? "ok-text" : "err-text" }, t(s.available ? "bridgeAvailable" : "bridgeUnavailable")),
      s.available ? null : el("p", { class: "muted" }, tr(s.hint)),
      el("h4", {}, t("bridgeEndpoints")),
      el("pre", { class: "json-pre" }, JSON.stringify(s.endpoints ?? [], null, 2)),
    ]);
  }

  async function searchCatalog() {
    state.catalog.result = "loading";
    renderCatalog();
    try {
      state.catalog.result = await api("POST", "/api/catalog/search", {
        keyword: $("catKeyword").value.trim(),
        package: $("catPackage").value.trim(),
        inStock: $("catInStock").checked,
      });
    } catch (err) {
      state.catalog.result = null;
      fail(err);
    }
    renderCatalog();
  }

  function renderCatalog() {
    const r = state.catalog.result;
    const box = $("catalogOut");
    if (r === null) return setChildren(box, null);
    if (r === "loading") return setChildren(box, el("p", { class: "muted" }, t("catSearching")));
    if (r.status !== "ok") return setChildren(box, el("p", { class: "err-text" }, tr(r.message) || t("catUnavailable")));
    const items = r.items ?? [];
    return setChildren(box, [
      r.message ? el("p", { class: "muted" }, tr(r.message)) : null,
      items.length ? el("div", { class: "table-scroll" }, el("table", { class: "mini" }, [
        el("thead", {}, el("tr", {}, ["colLcsc", "colMpn", "colPackage", "colStock", "colDesc"].map((k) => el("th", {}, t(k))))),
        el("tbody", {}, items.map((it) => el("tr", {}, [
          el("td", {}, it.lcsc),
          el("td", {}, it.mpn),
          el("td", {}, it.package),
          el("td", {}, it.stock === null || it.stock === undefined ? "—" : String(it.stock)),
          el("td", {}, tr(it.description)),
        ]))),
      ])) : el("p", { class: "muted" }, t("catEmpty")),
    ]);
  }

  // ── tabs ───────────────────────────────────────────────────────────────
  function showTab(group, name) {
    state.activeTab = { ...(state.activeTab ?? {}), [group]: name };
    for (const panel of qsa(`[data-group="${group}"][data-tab]`)) {
      if (panel.classList.contains("panel")) panel.hidden = panel.dataset.tab !== name;
    }
    for (const tab of qsa(`.tab[data-group="${group}"]`)) {
      tab.setAttribute("aria-selected", String(tab.dataset.tab === name));
    }
    if (group === "center" && name === "graph") loadGraph();
    if (group === "center" && name === "report") renderReport();
  }

  // ── audit + report ─────────────────────────────────────────────────────
  async function runAudit(mode) {
    const source = $("sourceSelect").value;
    const explain = $("explainChk").checked;
    log("info", locOf("auditRunning", { mode }));
    try {
      const res = await api("POST", "/api/audit", {
        mode, project: projectPath(), source, bom: null, explain,
      });
      state.report.data = res.report ?? null;
      state.report.selected = null;
      state.report.focus = null;
      state.report.plans = {};
      const s = state.report.data?.summary ?? {};
      log("info", locOf("auditDone", { errors: s.errors ?? 0, warnings: s.warnings ?? 0 }));
      showTab("center", "report");
      renderReport();
      if (state.report.data?.findings?.length) {
        const first = state.report.data.findings[0];
        state.report.selected = first.id;
        renderReport();
      }
    } catch (err) {
      fail(err);
    }
  }

  async function loadLatestReport() {
    try {
      const res = await api("GET", "/api/report/latest");
      if (res.report) state.report.data = res.report;
    } catch (err) {
      fail(err);
    }
    renderReport();
  }

  function srcLabel(src) {
    if (!src) return "—";
    return `${src.used ?? "?"}${src.fallback_reason ? ` (${tr(src.fallback_reason)})` : ""}`;
  }

  function renderReport() {
    const rep = state.report.data;
    $("reportEmpty").hidden = !!rep;
    $("reportContent").hidden = !rep;
    if (!rep) return;
    setChildren($("reportMeta"), [
      el("span", {}, `${t("metaMode")}: ${rep.mode ?? "—"}`),
      el("span", {}, `${t("metaGenerated")}: ${rep.generated_at ?? "—"}`),
      el("span", {}, `${t("metaProject")}: ${rep.project?.name ?? "—"}`),
      el("span", {}, `${t("metaSource")}: ${srcLabel(rep.source)}`),
    ]);
    const s = rep.summary ?? {};
    setChildren($("reportSummary"), CARDS.map(([label, key], index) =>
      el("div", { class: `card card-${["error", "warning", "info", "info"][index]}` }, [
        el("div", { class: "card-num" }, String(s[key] ?? 0)),
        el("div", { class: "card-label" }, t(label)),
      ])));
    setChildren($("reportLayers"), (rep.layers ?? []).map((layer) =>
      el("div", { class: `layer st-${layer.status}` }, [
        el("div", { class: "layer-head" }, [
          el("strong", {}, layer.id),
          el("span", { class: "chip-status" }, t(LAYER_KEYS[layer.status] ?? "layerNotVerified")),
          el("span", { class: "muted" }, `${t("checked")}: ${layer.checked ?? 0}`),
        ]),
        el("p", { class: "muted" }, tr(layer.message)),
      ])));
    setChildren($("reportWarnings"), (rep.warnings ?? []).map((w) =>
      el("p", { class: "warn" }, tr(w.message))));
    for (const chip of qsa("#sevChips .chip")) {
      chip.setAttribute("aria-pressed", String(chip.dataset.filter === state.report.filter));
    }
    renderFocus();
    renderFindings();
  }

  function focusValue() {
    return state.report.focus;
  }

  function renderFocus() {
    const focus = focusValue();
    if (!focus) return setChildren($("focusChip"), null);
    setChildren($("focusChip"), el("span", { class: "chip on" }, [
      t("focusLabel", { label: focus.label }),
      el("button", { type: "button", class: "chip-x", title: t("clearFocus"), "aria-label": t("clearFocus"),
        onclick: () => { state.report.focus = null; state.graph.selected = null; renderReport(); renderGraph(); } }, "×"),
    ]));
  }

  function matchesFocus(finding) {
    const focus = focusValue();
    if (!focus) return true;
    const ev = finding.evidence ?? {};
    const values = [ev.designator, ev.net, ev.schematic_net, ev.pcb_net].filter(Boolean).map(String);
    return values.includes(String(focus.label));
  }

  function matchesSearch(finding, needle) {
    if (!needle) return true;
    const ev = finding.evidence ?? {};
    const hay = [finding.id, finding.rule, tr(finding.title), ev.designator, ev.net, ev.schematic_net,
      ev.pcb_net, ev.field, ev.pin, ev.variant].filter(Boolean).join(" ").toLowerCase();
    return hay.includes(needle);
  }

  function visibleFindings() {
    const needle = $("findingSearch").value.trim().toLowerCase();
    return (state.report.data?.findings ?? []).filter((f) =>
      (state.report.filter === "all" || f.severity === state.report.filter) &&
      matchesFocus(f) && matchesSearch(f, needle));
  }

  function renderFindings() {
    const rows = visibleFindings();
    setChildren($("findingRows"), rows.length ? rows.map((f) => {
      const ev = f.evidence ?? {};
      const nets = [ev.schematic_net, ev.pcb_net].filter(Boolean).join(" / ") || ev.net || "—";
      const on = state.report.selected === f.id;
      return el("tr", { class: on ? "selected" : null, tabindex: "0", onclick: () => selectFinding(f.id),
        onkeydown: (e) => { if (e.key === "Enter") selectFinding(f.id); } }, [
        el("td", { class: "mono" }, f.id.slice(0, 10)),
        el("td", {}, f.rule),
        el("td", {}, el("span", { class: `sev sev-${f.severity}` }, t(SEV_KEYS[f.severity] ?? "sevInfo"))),
        el("td", {}, tr(f.title)),
        el("td", {}, ev.designator ?? "—"),
        el("td", {}, ev.pin ?? "—"),
        el("td", {}, nets),
      ]);
    }) : el("tr", {}, el("td", { colspan: "7", class: "muted" }, t("noFindings"))));
    renderEvidence();
  }

  function selectFinding(id) {
    state.report.selected = id;
    renderFindings();
  }

  function selectedFinding() {
    return (state.report.data?.findings ?? []).find((f) => f.id === state.report.selected) ?? null;
  }

  function kvLines(value, depth, out) {
    if (value === null || value === undefined) return out;
    if (Array.isArray(value)) {
      out.push(el("div", { class: "kv-line", style: { paddingLeft: `${depth * 12}px` } }, JSON.stringify(value)));
      return out;
    }
    if (typeof value === "object") {
      for (const [k, v] of Object.entries(value)) {
        if (v !== null && typeof v === "object") {
          out.push(el("div", { class: "kv-line", style: { paddingLeft: `${depth * 12}px` } }, el("span", { class: "k" }, `${k}:`)));
          kvLines(v, depth + 1, out);
        } else {
          out.push(el("div", { class: "kv-line", style: { paddingLeft: `${depth * 12}px` } }, [
            el("span", { class: "k" }, `${k}: `), show(v),
          ]));
        }
      }
    }
    return out;
  }

  function renderEvidence() {
    const f = selectedFinding();
    const box = $("evidence");
    if (!f) return setChildren(box, el("p", { class: "muted" }, t("evidenceEmpty")));
    const ev = f.evidence ?? {};
    const plan = state.report.plans[f.id];
    const nodes = [
      el("h3", {}, t("evidenceHeading")),
      el("div", {}, kvLines(ev, 0, [])),
    ];
    if ((f.repair_options ?? []).length) {
      nodes.push(el("h4", {}, t("repairOptions")),
        el("ul", { class: "plan-list" }, f.repair_options.map((opt) => el("li", {}, tr(opt.label)))));
    }
    if (f.explanation) {
      nodes.push(el("h4", {}, t("explanation")),
        el("p", {}, tr(f.explanation.summary)),
        el("ul", { class: "plan-list" }, (f.explanation.likely_causes ?? []).map((c) => el("li", {}, c))));
    }
    nodes.push(el("button", { type: "button", class: "btn", disabled: plan === "loading",
      onclick: () => guard(planRepair(f.id)) }, plan === "loading" ? t("planning") : t("repairPlanBtn")));
    if (plan && plan !== "loading") nodes.push(planNode(f, plan));
    setChildren(box, nodes);
  }

  function planNode(finding, plan) {
    const actions = plan.actions ?? [];
    const applied = state.report.applied?.[finding.id];
    if (!actions.length) return el("p", { class: "muted" }, t("noActions"));
    const ack = el("input", { type: "checkbox" });
    const applyBtn = el("button", { type: "button", class: "btn danger", disabled: true, onclick: () =>
      guard(applyRepair(finding.id, ack, applyBtn)) }, t("repairApply"));
    ack.addEventListener("change", () => { applyBtn.disabled = !ack.checked; });
    return el("div", { class: "plan" }, [
      el("h4", {}, t("planActions")),
      el("ul", { class: "plan-list" }, actions.map((a) => el("li", {}, [
        el("div", {}, tr(a.description) || a.kind),
        el("div", { class: "muted" }, `${show(a.target?.designator)} · ${a.kind} · ${a.reversible ? t("reversible") : t("irreversible")}`),
        a.executable === false && a.reason ? el("div", { class: "warn" }, tr(a.reason)) : null,
      ]))),
      el("label", { class: "check" }, [ack, el("span", {}, t("repairAck"))]),
      el("div", { class: "row" }, applyBtn),
      applied ? el("div", { class: `repair-result ${applied.ok ? "ok" : "bad"}` }, [
        el("div", {}, tr(applied.message)),
        el("div", {}, `${t("repairApplied")}: ${(applied.applied ?? []).length}`),
        applied.rolledBack?.length ? el("div", {}, `${t("repairRolledBack")}: ${applied.rolledBack.length}`) : null,
        applied.validation ? el("div", {}, `${t("repairValidation")}: ${tr(applied.validation)}`) : null,
      ]) : null,
    ]);
  }

  async function planRepair(findingId) {
    state.report.plans[findingId] = "loading";
    renderEvidence();
    try {
      state.report.plans[findingId] = await api("POST", "/api/repair/plan", { findingId });
    } catch (err) {
      state.report.plans[findingId] = { actions: [] };
      fail(err);
    }
    renderEvidence();
  }

  async function applyRepair(findingId, ack, button) {
    if (!ack.checked) return;
    button.disabled = true;
    button.textContent = t("applying");
    try {
      state.report.applied = { ...(state.report.applied ?? {}), [findingId]: await api("POST", "/api/repair/apply",
        { findingId, confirm: true }) };
      toast(locOf(state.report.applied[findingId].ok ? "repairOk" : "repairFailed"));
    } catch (err) {
      state.report.applied = { ...(state.report.applied ?? {}), [findingId]: { ok: false, message: errorText(err), applied: [], rolledBack: [] } };
      fail(err);
    }
    renderEvidence();
  }

  // ── graph ──────────────────────────────────────────────────────────────
  async function loadGraph() {
    const g = state.graph;
    const source = $("sourceSelect").value;
    const project = projectPath();
    const key = `${source}|${project ?? ""}`;
    if (!g.loading && g.key === key && g.data) return renderGraph();
    g.loading = true;
    g.key = key;
    g.seq += 1;
    const seq = g.seq;
    $("graphMsg").textContent = t("graphLoading");
    $("graphMsg").hidden = false;
    try {
      const res = await api("GET", `/api/graph?project=${encodeURIComponent(project ?? "")}&source=${encodeURIComponent(source)}`);
      if (seq !== g.seq) return;
      g.data = res;
      g.selected = null;
      g.view = null;
    } catch (err) {
      fail(err);
      g.data = null;
    }
    g.loading = false;
    renderGraph();
  }

  function graphGeometry(data) {
    const comps = data.nodes.filter((n) => n.kind === "component");
    const nets = data.nodes.filter((n) => n.kind === "net");
    const pos = new Map();
    const leftX = PAD + 40;
    const rightX = PAD + GAP + 60;
    comps.forEach((n, i) => pos.set(n.id, { x: leftX, y: PAD + 40 + i * ROW, kind: "component" }));
    nets.forEach((n, i) => pos.set(n.id, { x: rightX, y: PAD + 40 + i * ROW, kind: "net" }));
    const width = rightX + NODE_W + PAD + 40;
    const height = Math.max(240, PAD * 2 + 60 + Math.max(comps.length, nets.length) * ROW);
    return { pos, width, height };
  }

  function renderGraph() {
    const data = state.graph.data;
    const svg = $("graphSvg");
    setChildren(svg, null);
    if (!data) {
      $("graphMsg").hidden = false;
      $("graphMsg").textContent = t("graphEmpty");
      svg.removeAttribute("viewBox");
      return;
    }
    const { pos, width, height } = graphGeometry(data);
    if (!state.graph.base || state.graph.base.w !== width || state.graph.base.h !== height) {
      state.graph.base = { x: 0, y: 0, w: width, h: height };
      state.graph.view = { ...state.graph.base };
    }
    if (!state.graph.view) state.graph.view = { ...state.graph.base };
    $("graphMsg").hidden = data.nodes.length > 0;
    $("graphMsg").textContent = t("graphEmpty");
    const view = state.graph.view;
    svg.setAttribute("viewBox", `${view.x} ${view.y} ${view.w} ${view.h}`);
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "100%");
    const edges = el("g", {}, data.edges.map((e) => {
      const a = pos.get(e.from), b = pos.get(e.to);
      if (!a || !b) return null;
      return el("g", {}, [
        el("line", { class: "edge", x1: a.x + NODE_W, y1: a.y + NODE_H / 2, x2: b.x, y2: b.y + NODE_H / 2 }),
        e.pin ? el("text", { class: "edge-label", x: (a.x + NODE_W + b.x) / 2,
          y: (a.y + b.y) / 2 + NODE_H / 2 - 3 }, e.pin) : null,
      ]);
    }));
    const nodes = el("g", {}, data.nodes.map((n) => {
      const p = pos.get(n.id);
      if (!p) return null;
      const selected = state.graph.selected === n.label || state.report.focus?.label === n.label;
      return el("g", { class: `node ${p.kind}${selected ? " selected" : ""}`, tabindex: "0", role: "button",
        onclick: () => focusNode(n), onkeydown: (e) => { if (e.key === "Enter") focusNode(n); } }, [
        el("title", {}, n.value ? `${n.label} — ${n.value}` : n.label),
        el("rect", { x: p.x, y: p.y, width: NODE_W, height: NODE_H, rx: "4" }),
        el("text", { x: p.x + 8, y: p.y + 15 }, n.label.length > 22 ? `${n.label.slice(0, 21)}…` : n.label),
      ]);
    }));
    append(svg, [edges, nodes]);
  }

  function focusNode(node) {
    state.graph.selected = node.label;
    state.report.focus = { label: node.label, kind: node.kind };
    showTab("center", "report");
    renderReport();
    renderGraph();
  }

  function zoomGraph(factor, cx, cy) {
    const base = state.graph.base;
    if (!base) return;
    const view = { ...(state.graph.view ?? base) };
    const px = view.x + (cx ?? 0.5) * view.w;
    const py = view.y + (cy ?? 0.5) * view.h;
    const w = Math.min(base.w * 3, Math.max(base.w * 0.2, view.w * factor));
    const h = w * (base.h / base.w);
    state.graph.view = { x: px - (px - view.x) * (w / view.w), y: py - (py - view.y) * (h / view.h), w, h };
    renderGraph();
  }

  function resetGraph() {
    state.graph.view = state.graph.base ? { ...state.graph.base } : null;
    renderGraph();
  }

  // ── chat ───────────────────────────────────────────────────────────────
  function renderChat() {
    const box = $("chatLog");
    const msgs = state.chat.messages;
    const nodes = msgs.length ? msgs.map(messageNode) : [el("p", { class: "muted" }, t("chatEmpty"))];
    if (state.chat.busy) nodes.push(el("div", { class: "msg assistant thinking" }, t("thinking")));
    setChildren(box, nodes);
    box.scrollTop = box.scrollHeight;
    const badge = $("llmBadge");
    if (state.chat.llm) {
      badge.hidden = false;
      badge.className = `badge llm-${state.chat.llm}`;
      badge.textContent = t(LLM_KEYS[state.chat.llm] ?? "llmUnavailable");
    } else {
      badge.hidden = true;
    }
  }

  function messageNode(msg) {
    if (msg.role === "user") return el("div", { class: "msg user" }, msg.content);
    const nodes = [el("div", {}, tr(msg.content) || t("noReply"))];
    if (msg.steps?.length) {
      nodes.push(el("details", { class: "steps" }, [
        el("summary", {}, t("stepsLabel", { n: msg.steps.length })),
        el("ol", {}, msg.steps.map((s) => el("li", {}, [
          el("span", { class: `step-status st-${s.status ?? "done"}` }, t(`step_${s.status ?? "done"}`)),
          ` ${s.tool} — `, tr(s.summary),
        ]))),
      ]));
    }
    if (msg.pending?.length) {
      nodes.push(...msg.pending.map((p, index) => el("div", { class: "approval" }, [
        el("div", {}, tr(p.description)),
        el("pre", { class: "json-pre" }, JSON.stringify(p.args ?? {}, null, 2)),
        el("div", { class: "row" }, [
          el("button", { type: "button", class: "btn danger", onclick: () => guard(approve(msg, index, p)) }, t("approve")),
          el("button", { type: "button", class: "btn ghost", onclick: () => reject(msg, index) }, t("reject")),
        ]),
      ])));
    }
    return el("div", { class: "msg assistant" }, nodes);
  }

  async function sendChat() {
    const input = $("chatInput");
    const text = input.value.trim();
    if (!text || state.chat.busy) return;
    input.value = "";
    state.chat.messages.push({ role: "user", content: text });
    state.chat.busy = true;
    renderChat();
    const history = state.chat.messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .slice(-12)
      .map((m) => ({ role: m.role, content: typeof m.content === "string" ? m.content : tr(m.content) }));
    try {
      const res = await api("POST", "/api/agent/chat", {
        message: text, history, lang: state.lang, project: projectPath(), source: $("sourceSelect").value,
      });
      state.chat.messages.push({ role: "assistant", content: res.reply ?? "", steps: res.steps ?? [],
        pending: res.pending ?? [] });
      state.chat.llm = res.llm ?? "offline";
      if (res.provider) log("info", `LLM provider: ${res.provider}`);
      if (res.reply) log("info", res.reply);
    } catch (err) {
      state.chat.messages.push({ role: "assistant", content: errorText(err), error: true });
      fail(err);
    }
    state.chat.busy = false;
    renderChat();
  }

  async function approve(msg, index, pending) {
    try {
      const res = await api("POST", "/api/tools/run", { name: pending.tool, args: pending.args ?? {}, confirm: true });
      log(res.ok ? "info" : "error", res.message ?? res.status ?? "");
      toast(res.message ?? locOf("toolResult", { name: pending.tool, status: res.status ?? "-" }),
        res.ok ? "info" : "error");
    } catch (err) {
      fail(err);
    }
    reject(msg, index);
  }

  function reject(msg, index) {
    msg.pending.splice(index, 1);
    renderChat();
  }

  // ── design / knowledge / troubleshooting ───────────────────────────────
  function renderDesign() {
    const out = $("designOut");
    if (!out) return;
    const plan = state.design.plan;
    if (!plan) {
      setChildren(out, [el("p", { class: "empty" }, t("designEmpty"))]);
    } else {
      const summary = plan.summary ?? {};
      const kids = [
        el("div", { class: "meta" }, t("designSummary", {
          blocks: summary.blocks ?? 0, candidates: summary.bomCandidates ?? 0, unresolved: summary.unresolved ?? 0,
        })),
        el("div", { class: "design-blocks" }, (plan.blocks ?? []).map((block) => el("div", { class: "design-block" }, [
          el("h3", {}, `${tr(block.title)} · ${block.id}`),
          el("p", { class: "muted" }, tr(block.role)),
          ...((block.candidates ?? []).slice(0, 3).map((candidate) => el("div", { class: "mono" },
            `${candidate.lcsc || "—"}  ${candidate.mpn || "—"}  ${candidate.package || "—"}  score ${candidate.score ?? "—"}  ${candidate.source || ""}`))),
          ...((block.candidates ?? []).length ? [] : [el("div", { class: "muted" }, t("designEmpty"))]),
        ]))),
      ];
      if ((plan.unresolved ?? []).length) {
        kids.push(el("h3", {}, t("designUnresolved")));
        kids.push(el("div", { class: "design-blocks" }, plan.unresolved.map((item) => el("div", { class: "design-block" }, [
          el("div", { class: "mono" }, `${item.block || "—"}  →  ${item.suggestedQuery || "—"}`),
          el("div", { class: "muted" }, tr(item.reason)),
        ]))));
      }
      if ((plan.risks ?? []).length) {
        kids.push(el("h3", {}, t("designRisks")));
        kids.push(el("ul", { class: "design-list" }, plan.risks.map((risk) => el("li", {}, tr(risk)))));
      }
      if ((plan.citations ?? []).length) {
        kids.push(el("h3", {}, t("designCitations")));
        kids.push(el("ul", { class: "design-list" }, plan.citations.slice(0, 6).map((citation) =>
          el("li", {}, `${citation.title || ""} / ${citation.heading || ""} (${citation.source || ""})`))));
      }
      setChildren(out, kids);
    }
    const knowledgeOut = $("knowledgeOut");
    const knowledge = state.design.knowledge;
    if (knowledgeOut) {
      if (!knowledge) {
        setChildren(knowledgeOut, [el("p", { class: "empty" }, t("designEmpty"))]);
      } else {
        const kids = [];
        if ((knowledge.components ?? []).length) {
          kids.push(el("h3", {}, t("knowledgeComponents")));
          kids.push(el("div", { class: "design-blocks" }, knowledge.components.slice(0, 10).map((item) =>
            el("div", { class: "design-block" }, [
              el("div", { class: "mono" }, `${item.lcsc || "—"}  ${item.mpn || "—"}  ${item.package || "—"}`),
              el("div", { class: "muted" }, `${item.category || ""} ${item.description || ""} ${item.source || ""}`),
            ]))));
        }
        if ((knowledge.knowledge ?? []).length) {
          kids.push(el("h3", {}, t("knowledgeDocs")));
          kids.push(el("ul", { class: "design-list" }, knowledge.knowledge.slice(0, 8).map((item) =>
            el("li", {}, `${item.title || ""} / ${item.heading || ""}: ${item.snippet || ""}`))));
        }
        setChildren(knowledgeOut, kids.length ? kids : [el("p", { class: "empty" }, t("designEmpty"))]);
      }
    }
    const troubleshootOut = $("troubleshootOut");
    const value = state.design.troubleshoot;
    if (troubleshootOut) {
      if (!value) {
        setChildren(troubleshootOut, [el("p", { class: "empty" }, t("designEmpty"))]);
      } else {
        const summary = value.summary ?? {};
        const kids = [el("div", { class: "meta" }, t("troubleshootSummary", {
          errors: summary.errors ?? 0, warnings: summary.warnings ?? 0, infos: summary.infos ?? 0,
        }))];
        kids.push(el("div", { class: "design-blocks" }, (value.findings ?? []).slice(0, 12).map((item) => {
          const finding = item.finding ?? {};
          const causes = (item.likelyCauses ?? []).slice(0, 2).map((cause) => el("div", { class: "muted" }, `• ${cause}`));
          const actions = (item.nextActions ?? []).slice(0, 2).map((action) => el("div", { class: "muted" }, `→ ${action}`));
          const cites = (item.citations ?? []).slice(0, 2).map((citation) =>
            el("div", { class: "muted" }, `cite: ${citation.title || ""} / ${citation.heading || ""}`));
          return el("div", { class: "design-block" }, [
            el("h3", {}, `[${finding.severity || ""}] ${finding.rule || ""} ${finding.id || ""}`),
            el("p", {}, tr(finding.title)),
            ...causes, ...actions, ...cites,
          ]);
        })));
        setChildren(troubleshootOut, kids);
      }
    }
  }

  async function generateDesign() {
    const text = $("designInput").value.trim();
    if (!text) return;
    const button = $("designBtn");
    button.disabled = true;
    button.textContent = t("designBusy");
    try {
      state.design.plan = await api("POST", "/api/design", { text });
      state.design.knowledge = null;
      state.design.troubleshoot = null;
      showTab("center", "design");
      renderDesign();
      toast(locOf("designDone"));
    } finally {
      button.disabled = false;
      button.textContent = t("designGenerate");
    }
  }

  async function searchKnowledge() {
    const query = $("knowledgeQuery").value.trim();
    if (!query) return;
    state.design.knowledge = await api("GET",
      `/api/knowledge/search?q=${encodeURIComponent(query)}&kind=all&limit=10`);
    showTab("center", "design");
    renderDesign();
  }

  async function runTroubleshoot() {
    const button = $("troubleshootBtn");
    button.disabled = true;
    button.textContent = t("troubleshootBusy");
    try {
      state.design.troubleshoot = await api("POST", "/api/troubleshoot", {
        source: $("sourceSelect").value,
        limit: 12,
        lang: state.lang,
      });
      showTab("center", "design");
      renderDesign();
    } finally {
      button.disabled = false;
      button.textContent = t("troubleshootRun");
    }
  }

  // ── console ────────────────────────────────────────────────────────────
  function renderConsole() {
    const entries = state.logs.entries;
    $("consolePanel").classList.toggle("collapsed", state.logs.collapsed);
    $("consoleToggleBtn").textContent = t(state.logs.collapsed ? "consoleExpand" : "consoleCollapse");
    $("consoleToggleBtn").setAttribute("aria-expanded", String(!state.logs.collapsed));
    setChildren($("consoleLog"), entries.length ? entries.map((entry) => el("div", { class: `log-line lvl-${entry.level}` }, [
      el("span", { class: "log-time" }, entry.time),
      el("span", { class: "log-level" }, t(`lvl${entry.level[0].toUpperCase()}${entry.level.slice(1)}`)),
      entry.pre ? el("pre", { class: "log-pre" }, tr(entry.text)) : el("span", { class: "log-text" }, tr(entry.text)),
    ])) : el("div", { class: "muted" }, t("logEmpty")));
  }

  async function pollLogs() {
    if (document.hidden) return;
    try {
      const res = await api("GET", "/api/logs");
      for (const entry of res.entries ?? []) {
        const key = `${entry.time}|${tr(entry.text)}`;
        if (state.logs.seen.has(key)) continue;
        state.logs.seen.add(key);
        state.logs.entries.push({ time: entry.time, level: entry.level, text: entry.text, pre: false });
      }
      if (state.logs.entries.length > LOG_LIMIT) state.logs.entries.splice(0, state.logs.entries.length - LOG_LIMIT);
      state.logs.failing = false;
      renderConsole();
    } catch {
      if (!state.logs.failing) {
        state.logs.failing = true;
        log("warn", locOf("logsFailed"));
      }
    }
  }

  // ── render + events ────────────────────────────────────────────────────
  function renderAll() {
    renderTopbar();
    renderTree();
    renderEditor();
    renderTools();
    renderBridge();
    renderCatalog();
    renderReport();
    renderGraph();
    renderDesign();
    renderChat();
    renderConsole();
  }

  function wire() {
    qsa(".tab[data-group]").forEach((tab) => tab.addEventListener("click", () => showTab(tab.dataset.group, tab.dataset.tab)));
    $("langBtn").addEventListener("click", () => setLang(state.lang === "zh" ? "en" : "zh"));
    $("saveBtn").addEventListener("click", () => guard(saveActive()));
    $("refreshTreeBtn").addEventListener("click", () => guard(refreshTree()));
    $("scanBtn").addEventListener("click", () => guard(runAudit("scan")));
    $("crosscheckBtn").addEventListener("click", () => guard(runAudit("crosscheck")));
    $("graphReloadBtn").addEventListener("click", () => { state.graph.key = null; return guard(loadGraph()); });
    $("graphResetBtn").addEventListener("click", resetGraph);
    $("bridgePingBtn").addEventListener("click", () => guard(bridgePing()));
    $("bridgeStatusBtn").addEventListener("click", () => guard(bridgeStatus()));
    $("catalogForm").addEventListener("submit", (e) => { e.preventDefault(); guard(searchCatalog()); });
    $("designBtn").addEventListener("click", () => guard(generateDesign()));
    $("knowledgeForm").addEventListener("submit", (e) => { e.preventDefault(); guard(searchKnowledge()); });
    $("troubleshootBtn").addEventListener("click", () => guard(runTroubleshoot()));
    $("chatSend").addEventListener("click", () => guard(sendChat()));
    $("chatInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); guard(sendChat()); }
    });
    $("consoleClearBtn").addEventListener("click", () => { state.logs.entries = []; state.logs.seen.clear(); renderConsole(); });
    $("consoleToggleBtn").addEventListener("click", () => { state.logs.collapsed = !state.logs.collapsed; renderConsole(); });
    $("code").addEventListener("input", (e) => {
      const tab = activeTab();
      if (!tab) return;
      tab.text = e.target.value;
      updateGutter(tab.text);
      renderEditorTabs();
      $("saveBtn").disabled = tab.binary || state.editor.saving;
    });
    $("code").addEventListener("scroll", () => { $("gutter").scrollTop = $("code").scrollTop; });
    $("findingSearch").addEventListener("input", renderFindings);
    qsa("#sevChips .chip").forEach((chip) => chip.addEventListener("click", () => {
      state.report.filter = chip.dataset.filter;
      renderReport();
    }));
    $("sourceSelect").addEventListener("change", () => { state.graph.key = null; });
    const svg = $("graphSvg");
    svg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const rect = svg.getBoundingClientRect();
      zoomGraph(e.deltaY < 0 ? 0.85 : 1.15, (e.clientX - rect.left) / rect.width, (e.clientY - rect.top) / rect.height);
    }, { passive: false });
    let drag = null;
    svg.addEventListener("pointerdown", (e) => {
      if (!state.graph.view) return;
      drag = { x: e.clientX, y: e.clientY, view: { ...state.graph.view } };
      svg.setPointerCapture(e.pointerId);
    });
    svg.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const rect = svg.getBoundingClientRect();
      state.graph.view = { ...drag.view,
        x: drag.view.x - ((e.clientX - drag.x) / rect.width) * drag.view.w,
        y: drag.view.y - ((e.clientY - drag.y) / rect.height) * drag.view.h };
      renderGraph();
    });
    const endDrag = () => { drag = null; };
    svg.addEventListener("pointerup", endDrag);
    svg.addEventListener("pointercancel", endDrag);
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); guard(saveActive()); }
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); guard(runAudit("crosscheck")); }
      if (e.key === "Escape") {
        const dlg = document.querySelector("dialog.dialog[open]");
        if (dlg) dlg.close("cancel");
      }
    });
  }

  async function init() {
    applyLanguage();
    wire();
    await loadStatus();
    await Promise.all([refreshTree().catch(fail), loadTools(), loadLatestReport()]);
    pollLogs();
    setInterval(pollLogs, 5000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) pollLogs(); });
  }

  guard(init());
})();
