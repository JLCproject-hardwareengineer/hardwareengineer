# hw-audit

**Bilingual (中文 / English) AI hardware-design agent and local IDE for EasyEDA Pro design-intent audits.**

`hw-audit` compares the schematic, PCB, BOM, assembly variants and design-rule configuration of a 嘉立创 EDA
专业版 / EasyEDA Pro project and reports every inconsistency with an evidence chain. The audit path is **read-only**.
Writes (repair, draw, route, library copy) live on a separate, confirm-gated action plane with validation and rollback.

> 中文说明见下方 [中文](#中文)。

---

## English

### What it checks

| Rule | Severity | Meaning |
| --- | --- | --- |
| `PIN_NET_MISMATCH` | error | Schematic pin net ≠ PCB pad net |
| `NC_BUT_CONNECTED` | error | Pin marked no-connect but its pad is on a net |
| `PIN_NOT_IN_PCB` | warning | Schematic pin has no matching PCB pad |
| `PAD_NOT_IN_SCHEMATIC` | warning | PCB pad has no matching schematic pin |
| `DESIGNATOR_ONLY_IN_SCHEMATIC` / `_PCB` | error | Component exists on only one side |
| `NET_ONLY_IN_SCHEMATIC` / `_PCB` | warning | Net has no counterpart on the other side |
| `BOM_DESIGNATOR_MISSING` / `_EXTRA` / `_DUPLICATE` | error | BOM designator set inconsistency |
| `BOM_FIELD_MISMATCH` / `_INCOMPLETE` | error / warning | Value, footprint, MPN or LCSC differs or is missing |
| `VARIANT_DNP_NOT_PROPAGATED` | error | Variant marks a part DNP but BOM does not |
| `VARIANT_REF_MISSING` | error | Variant references an unknown component |
| `ISOLATED_NET` | warning | Named net with a single member |
| `UNCONNECTED_PIN` | warning | Pin on no net and not marked NC |
| `DUPLICATE_DESIGNATOR`, `NET_NAME_CONFLICT` | error | Schematic structural defects |
| `RULES_EMPTY`, `RULE_STROKE_RANGE_INVALID`, `RULE_LAYER_ID_INVALID` | warning / error | `.ecfg` rule integrity |
| `PARSE_ISSUES` | info | Unreadable records, reported instead of silently ignored |

Every finding carries a stable ID derived from its identity fields, plus evidence: designator, pin, nets, sheet,
component IDs, pad primitive ID, BOM row, variant name, field and values, artifact list and data source.

### Install

```bash
python -m pip install -e .
# development extras (pytest)
python -m pip install -e ".[dev]"
```

Requires Python 3.11+. The project uses `openai`, `jsonschema`, `websockets`, `httpx` and `pypdf`; no other runtime
services. An optional C accelerator can be built with `python scripts/build_native.py`; without it the pure-Python
fallback is used. Prebuilt Windows executables are described under [Executables](#executables).

### Quick start

```bash
# File channel: no EDA client needed
hw-audit scan ./MyProject --source file --lang zh
hw-audit crosscheck ./MyProject --source file --bom ./MyProject/bom.csv --json --out report.json

# Released EasyEDA Pro container (.epro2 with a .epru document stream)
hw-audit crosscheck ./S3-PX4-FC-V016-R2.epro2 --bom ./S3-PX4-FC-V016-R2-BOM.csv --source file

# Knowledge, one-sentence design and troubleshooting
hw-audit knowledge init
hw-audit design "ESP32-S3 USB-C flight controller, 5V input, IMU, barometer, CAN, 4 motor outputs"
hw-audit troubleshoot ./MyProject --source file --limit 12

# Live channel through the Run API Gateway bridge
hw-audit bridge status
hw-audit bridge ping
hw-audit crosscheck --source live --lang en
hw-audit drc --repair            # conservative track-width plan (dry-run)
hw-audit drc --repair --confirm  # write + read-back + re-run DRC

# Local web IDE (token-protected, binds to 127.0.0.1)
hw-audit ide . --port 8765 --open
```

`scan` is the structural pass (isolated nets, floating pins, BOM completeness, rule/variant integrity).
`crosscheck` adds schematic ↔ PCB ↔ BOM ↔ variant comparison. `--source auto` prefers a live window and records an
explicit fallback reason when it uses files instead. `--fail-on error|warning|info|none` controls the CI exit code.

Every `scan`/`crosscheck` writes `.hw-audit/reports/<timestamp>.json` and updates `.hw-audit/reports/latest.json` by
default; `--out PATH` also writes a chosen file and `--no-persist` disables the default. Timestamps appear only in
filenames and `generated_at`, never in finding IDs or ordering.

### Commands

| Command | Purpose |
| --- | --- |
| `hw-audit bridge status\|ping\|preflight\|capabilities` | Discover ports `49620`–`49629`, prove the round trip, check API version / write permission, probe official methods |
| `hw-audit scan [project]` | Structure audit (read-only) |
| `hw-audit crosscheck [project]` | Full design-intent audit (read-only) |
| `hw-audit repair [project] --finding ID [--option ID] [--channel file\|live]` | Suggest / preview / apply one repair |
| `hw-audit repair --report latest.json --finding ID --dry-run` | Re-plan a finding from a saved report without re-auditing |
| `hw-audit draw plan.json [--confirm]` | Declarative component / wire / net-flag placement |
| `hw-audit route [--nets ...] [--layers ...] [--confirm]` | Official `pcb_Document.autoRouting` (irreversible) |
| `hw-audit drc [--repair] [--confirm]` | Official `pcb_Drc.checkDetailed`; conservative track-width repair only |
| `hw-audit panel [project] --out panel.html [--open]` | Self-contained HTML report; optional EDA iframe |
| `hw-audit catalog search KEYWORD [--package ...] [--in-stock]` | Official `lib_Device.search`; offline reference set when no bridge |
| `hw-audit catalog copy-cbb --device-uuid ... --library-uuid ... --target-library-uuid ...` | Official `lib_Device.copy`, confirm-gated |
| `hw-audit knowledge init\|stats\|seed` | Create/seed the local SQLite FTS5 component and engineering knowledge index |
| `hw-audit knowledge import PATH --kind components\|docs\|bom\|openlib` | Import CSV/JSONL parts, documents/PDFs, a BOM, or an open-library manifest |
| `hw-audit knowledge search QUERY [--kind all\|components\|knowledge]` | Search parts and the authored handbook with citations |
| `hw-audit knowledge sync --query Q --lcsc C... --bom BOM.csv` | Cache live library items through `lib_Device.search` / `getByLcscIds` |
| `hw-audit design "one sentence" [--out design.json]` | Block-level hardware plan with catalogue candidates, unresolved items, risks and citations |
| `hw-audit troubleshoot [project] [--drc] [--out triage.json]` | Merge scan/crosscheck/DRC findings, rank them and attach likely causes, next checks and citations |
| `hw-audit agent [message] [--session NAME] [--offline]` | Guarded agent kernel: one-shot or interactive, read tools automatic, writes pending approval |
| `hw-audit tools list\|run` | Inspect or run the schema-validated tool registry |
| `hw-audit calc run NAME --args JSON` / `calc parse 4k7` | Electronics calculators and SI value parsing |
| `hw-audit doctor` | Python / dependency / project / bridge / locale / native / knowledge health |
| `hw-audit chat "..."` | Offline intent router, optionally LLM-backed |
| `hw-audit ide [workspace]` | Local workbench (files, editor, audit, graph, findings, repair, design, knowledge, troubleshooting, chat, console) |

Exit codes: `0` success · `1` findings reached `--fail-on` · `2` usage/config/audit error · `3` bridge unavailable or
protocol failure · `4` repair error · `5` action (draw/route) error.

### Bridge setup

The bridge follows the official Run API Gateway protocol; `hw-audit` never talks to the EDA editor directly.

1. Install/run the Bridge Server from `easyeda-api-skill` (`scripts/bridge-server.mjs`).
2. In EasyEDA Pro enable the `eext-run-api-gateway` extension and tick **允许外部交互 / Allow external interaction**.
3. Verify with `hw-audit bridge preflight`; every method used by the action plane is also feature-probed at runtime
   with `typeof` checks, so a missing method becomes an explicit `action.unsupported` error, not a silent failure.

Protocol used: `GET /health` expecting `{service: "easyeda-bridge"}`, `GET /eda-windows`, `POST /execute`, and the
agent WebSocket `ws://127.0.0.1:<port>/agent` carrying `{type: "execute", id, code, windowId?}`.

### Action plane safety

Everything below defaults to **dry-run** and needs `--confirm`:

- **Repair** – `suggest → plan → confirm → write → read-back verify → revalidate finding`; a failed step restores the
  previous value. File repairs back up each touched file under `.hw-audit/backups/`; live repairs require pad
  primitive IDs. Every step is appended to `.hw-audit/journal.jsonl`.
- **Draw** – closed JSON Schema (`hw-audit.draw/v1`), duplicate/designator/position conflict preview, then create,
  read back and roll back by deleting this run's primitives on failure.
- **Route** – the official router has no rollback, so it is marked `irreversible`; dry-run is an analysis of selected
  nets and pad counts, explicitly **not** a simulated routing result.
- **Copy** – same-name conflicts are checked before the write; if the target cannot be verified the copy is blocked.
- **Panel** – local HTML is escaped and self-contained. Opening an EDA iframe requires a file actually served by the
  extension and an explicit confirmation.

The audit path never imports a write backend. Zip containers are treated as read-only for repairs.

### LLM providers

The audit works fully offline. When configured, an LLM only explains findings, ranks repair options and turns a
request into a schema-validated plan; it never emits free-form JavaScript that is executed.

| Provider ID | Environment prefix |
| --- | --- |
| `deepseek` | `HW_AUDIT_DEEPSEEK_*` |
| `kimi` | `HW_AUDIT_KIMI_*` |
| `glm` | `HW_AUDIT_GLM_*` |
| `minimax` | `HW_AUDIT_MINIMAX_*` |
| `mimo` | `HW_AUDIT_MIMO_*` |
| `doubao` | `HW_AUDIT_DOUBAO_*` |
| `qwen` | `HW_AUDIT_QWEN_*` |

Per provider: `_API_KEY`, `_MODEL`, optional `_BASE_URL`, `_STRUCTURED_MODE` (`json_object` or `json_schema`) and
`_TIMEOUT_SECONDS`. Route order can be overridden with `HW_AUDIT_LLM_ROUTE_EXPLAIN`,
`HW_AUDIT_LLM_ROUTE_PLAN_GENERATION`, `HW_AUDIT_LLM_ROUTE_REPAIR_RANKING`, `HW_AUDIT_LLM_ROUTE_AGENT_STEP`
(comma-separated provider IDs). Responses are schema-validated; on failure the next provider is tried and the audit
continues.

### Knowledge plane and one-sentence design

The local knowledge plane is ordinary SQLite with FTS5 (trigram tokenizer, so Chinese and English substring search
both work). It lives at `<workspace>/.hw-audit/knowledge.sqlite3`.

- `knowledge init` seeds the labelled built-in reference set, an authored engineering handbook, and a starter
  open-source-library manifest. No vendor database is bundled.
- `knowledge import` accepts component CSV/JSONL, a BOM CSV, Markdown/text/PDF documents, or an open-library manifest.
- `knowledge sync` caches real library items through the official `lib_Device.search` and the batch
  `lib_Device.getByLcscIds` API. This is the supported way to grow toward a full library; the project does not scrape
  or redistribute LCSC/JLCPCB data.
- `design "..."` parses a bilingual requirement, emits blocks, ranks candidates from the local index, and produces a
  valid `hw-audit.draw/v1` plan for the resolved LCSC items. Missing data becomes an explicit unresolved item with a
  suggested query; no LCSC id or part is invented.
- `troubleshoot` merges scan/crosscheck (and optional live DRC), ranks findings, and attaches likely causes, next
  checks and handbook citations. Causes are generic engineering guidance, not confirmed diagnoses.
- `agent` uses the guarded kernel: a strict JSON plan is validated, only registered tools run, read tools execute
  automatically, and write tools become pending approvals. Without an LLM it falls back to the deterministic router.

The C accelerator (`native/hw_audit_native.c`) provides normalized text, tokenization, FNV-1a and a disjoint-set
component count. Build it with `python scripts/build_native.py`; `hw_audit/native.py` falls back to Python when the
extension is absent.

### Troubleshooting and DRC

`drc` reads `pcb_Drc.checkDetailed({includeGroups:true})` and never treats `state:"incomplete"` or
`failedItems > 0` as a pass. `--repair` plans only one class of write:

- A violation whose rule name/explanation clearly identifies track width.
- A line primitive whose width is read back with the documented `pcb_PrimitiveLine.get` / `getState_LineWidth`.
- A per-layer minimum extracted by shape from `pcb_Drc.getCurrentRuleConfiguration()` (`track.content[].stroMin`).
- A measured width strictly below that minimum.

Clearance, isolated copper, ambiguous rule shapes, unknown layers, non-reproducible violations and incomplete DRC
results return `MANUAL_REVIEW_REQUIRED`. With `--confirm`, the write uses `pcb_PrimitiveLine.modify(id,{lineWidth})`,
re-reads the value, re-runs DRC and rolls back if the target violation remains or the new result is incomplete.

### Executables

`python scripts/build_exe.py` builds three one-file Windows executables with PyInstaller:

| Executable | What it is |
| --- | --- |
| `dist/hw-audit.exe` | Full CLI: audit, repair, DRC, knowledge, design, troubleshoot, IDE, agent |
| `dist/hw-audit-studio.exe` | Local web IDE launcher; prints the token and opens the browser |
| `dist/hw-audit-agent.exe` | Interactive agent console (all arguments go to `hw-audit agent`) |

The build bundles the locale catalogs, the static IDE, the handbook/seed data and the optional native `.pyd`. Run
`python scripts/build_native.py` before `scripts/build_exe.py` to include the C accelerator. The executables are
self-contained but still need network access only for live bridge/LLM/catalogue calls.

### Verified / unverified / limited

**Verified in this repository**

- `.eprj3` folder and zip parsing, JSON-line records, embedded symbol documents, wires/line groups, net flags,
  `PAD_NET` records, BOM CSV aliases, `.evar` and `.ecfg` reference integrity.
- `.epro2` / `.epru` containers: deterministic newest-board selection, SCH/SCH_PAGE/PCB relation filtering, embedded
  symbols/devices and net ports (`网络端口`) resolved geometrically.
- Deterministic findings and IDs over a synthetic fixture that contains every defect class.
- CLI, local IDE API (token, origin, path containment), repair dry-run / apply / rollback and journal.
- Report persistence (timestamped + `latest.json`), `repair --report`, DRC planning/rollback, mock Bridge WS tests
  (discovery, handshake, wrong service, timeout, invalid JSON, `execute_many` undo), knowledge FTS5 search, design
  planning, troubleshooting and the guarded agent kernel.
- The optional C accelerator and the pure-Python fallback (parity tested).
- Parser and CLI against the official `easyeda/easyeda-eprj3-format` example project: 12 components, 3 schematic
  sheets, 24 schematic pins matched to 24 PCB pad nets, 0 findings on the sample.
- Real baseline `hx23840/S3-PX4-FC` release `V016-R2` (`.epro2`, SHA-256
  `e1e5d51f13a05fec77db13b2955941dd7e5e2ccff9886b0dc5ca342fbf651f9a`): 81 components, 8 schematic pages, 81/81
  designators, 281 compared pins, 0 crosscheck findings. `scan` reports 10 unconnected-pin warnings and 1 parse-info
  finding (7 unparsed PCB lines); these are reported, not hidden. No manual ground-truth labeling was performed, so
  no precision/recall figure is claimed.

**Not verified here**

- A real EasyEDA Pro client + Run API Gateway session. Live snapshots, draw, route, library copy, DRC repair and live
  repair are implemented against the published official signatures but have not been executed against a running
  editor in this environment.
- Exact `.evar` DNP encoding: it is inferred from documented DNP/Fit-like keys and the layer degrades to `partial`
  when a BOM flag cannot be decided.
- Schematic rotation convention: `screen_ccw` (visual counter-clockwise on a Y-down canvas) is documented but cannot
  be distinguished with the official sample.
- Auto-routing quality or DRC correctness; `hw-audit` reports what the official API returns.

**Limits**

- The project does not bundle "all" of LCSC/JLCPCB, all open-source libraries, or an encyclopedia. The knowledge plane
  provides importers, a live sync path, a labelled starter set and an authored handbook; large datasets remain subject
  to the vendor's terms, licensing and availability. No vendor data is scraped or redistributed.
- Component candidates are catalogue matches with a heuristic score, not verified design choices. Verify datasheets,
  footprints, lifecycle, stock and second sources before fabrication.
- The one-sentence designer produces a block-level plan, not a finished schematic; connectivity, values, protection
  and ERC/DRC are deliberately not invented.
- The audit does not replace ERC/DRC and does not claim a precision/recall figure. It reports deterministic
  consistency checks, each traceable to evidence.
- Offline catalogue entries are labelled `builtin`/`seed`, not live stock or price data.
- One project per audit; ambiguous BOM candidates are refused rather than guessed.

### Development

```bash
python -m pytest -q
node --check hw_audit/ide/static/app.js
python scripts/e2e_verify.py
```

Optional official fixture (not committed): `python scripts/fetch_official_fixtures.py`. Tests that need it skip when it
is absent. `scripts/e2e_verify.sh` wraps the same checks for POSIX shells; `.github/workflows/ci.yml` shows a CI setup.

Project layout:

```
hw_audit/
  eprj/      .eprj3/.epro2 records, project/source, schematic, PCB, rules, variants, BOM
  audit/     normalize, findings, scan, crosscheck, live snapshot, report, troubleshooting, service
  bridge/    protocol constants and the WebSocket/HTTP gateway client
  repair/    plan builders, file/live/memory/DRC backends, confirm/verify/rollback executor
  actions/   capability probe, draw, route, panel, conservative DRC repair
  agent/     intent router, calculators, guarded kernel, session memory
  knowledge/ SQLite FTS5 component index, importers, live sync, search
  design/    bilingual requirement parser and block-level design planner
  llm/       provider table, routing/fallback, schemas and prompts
  ide/       token-protected HTTP API and static workbench
  data/      authored handbook, starter component seed, open-library manifest
  native/    optional C accelerator source
  tools.py   schema-validated tool registry
  cli.py     the `hw-audit` entry point
native/      C extension source
packaging/   PyInstaller entry points
scripts/     fixture fetch, native build, EXE build, e2e verification
tests/       synthetic fixture, parser/audit, repair, actions, IDE, CLI, knowledge/design, DRC, bridge, native
```

---

<a id="中文"></a>

## 中文

**面向嘉立创 EDA 专业版的双语 AI 硬件设计智能体与本地 IDE。**

`hw-audit` 逐项比对工程的原理图、PCB、BOM、装配变体与设计规则，输出带完整证据链的问题报告。审计面**严格只读**；
修复、绘制、布线、库复制属于独立的动作面，默认 dry-run，必须显式确认，并具备校验、回滚与事务日志。

### 检查规则

| 规则 | 级别 | 含义 |
| --- | --- | --- |
| `PIN_NET_MISMATCH` | 错误 | 原理图引脚网络与 PCB 焊盘网络不一致 |
| `NC_BUT_CONNECTED` | 错误 | 引脚标记为不连接，但焊盘仍接了网络 |
| `PIN_NOT_IN_PCB` | 警告 | 原理图引脚在 PCB 中无对应焊盘 |
| `PAD_NOT_IN_SCHEMATIC` | 警告 | PCB 焊盘在原理图中无对应引脚 |
| `DESIGNATOR_ONLY_IN_SCHEMATIC` / `_PCB` | 错误 | 位号只存在于一侧 |
| `NET_ONLY_IN_SCHEMATIC` / `_PCB` | 警告 | 网络在另一侧没有对应连接 |
| `BOM_DESIGNATOR_MISSING` / `_EXTRA` / `_DUPLICATE` | 错误 | BOM 位号集合不一致 |
| `BOM_FIELD_MISMATCH` / `_INCOMPLETE` | 错误 / 警告 | 数值、封装、MPN、LCSC 不一致或缺失 |
| `VARIANT_DNP_NOT_PROPAGATED` | 错误 | 变体标记不贴装，但 BOM 未同步 |
| `VARIANT_REF_MISSING` | 错误 | 变体引用了不存在的元件 |
| `ISOLATED_NET` | 警告 | 命名网络只有一个成员 |
| `UNCONNECTED_PIN` | 警告 | 引脚未接网络且未标记 NC |
| `DUPLICATE_DESIGNATOR`、`NET_NAME_CONFLICT` | 错误 | 原理图结构缺陷 |
| `RULES_EMPTY`、`RULE_STROKE_RANGE_INVALID`、`RULE_LAYER_ID_INVALID` | 警告 / 错误 | `.ecfg` 规则完整性 |
| `PARSE_ISSUES` | 提示 | 无法解析的记录，明确报告而不是静默忽略 |

每条问题都有稳定 ID 与证据链：位号、引脚、网络、原理图页、元件 ID、焊盘图元 ID、BOM 行、变体名、字段与值、
相关文件以及数据来源。

### 安装与快速开始

```bash
python -m pip install -e .
python -m pip install -e ".[dev]"   # 开发依赖
python scripts/build_native.py      # 可选：构建 C 加速器；失败时自动用 Python 回退

# 文件通道：不需要 EDA 客户端
hw-audit scan ./MyProject --source file --lang zh
hw-audit crosscheck ./MyProject --source file --bom ./MyProject/bom.csv --json --out report.json

# 发布版 .epro2（内部为 .epru 文档流）
hw-audit crosscheck ./S3-PX4-FC-V016-R2.epro2 --bom ./S3-PX4-FC-V016-R2-BOM.csv --source file

# 知识库、一句话设计与排查
hw-audit knowledge init
hw-audit design "做一个 ESP32-S3 的 USB-C 飞控，5V 输入，带 IMU、气压计、CAN 和 4 路电机输出"
hw-audit troubleshoot ./MyProject --source file --limit 12

# 实时通道：通过 Run API Gateway 桥接
hw-audit bridge status
hw-audit bridge ping
hw-audit crosscheck --source live --lang zh
hw-audit drc --repair            # 保守线宽修复计划（dry-run）
hw-audit drc --repair --confirm  # 写入 + 回读 + 复跑 DRC

# 本地 Web IDE（带令牌，仅监听 127.0.0.1）
hw-audit ide . --port 8765 --open
```

`scan` 做结构扫描（孤立网络、悬空引脚、BOM 完整性、规则/变体引用）；`crosscheck` 在此基础上做原理图 ↔ PCB ↔
BOM ↔ 变体交叉核对。`--source auto` 优先实时窗口，回退到文件时会在报告中写明原因。`--fail-on
error|warning|info|none` 控制 CI 退出码。

`scan`/`crosscheck` 默认写入 `.hw-audit/reports/<时间戳>.json` 并更新 `.hw-audit/reports/latest.json`；
`--out PATH` 额外写指定文件，`--no-persist` 关闭默认持久化。时间戳只出现在文件名与 `generated_at`，不影响 finding ID
或排序。

### 命令一览

| 命令 | 用途 |
| --- | --- |
| `hw-audit bridge status\|ping\|preflight\|capabilities` | 探测 `49620`–`49629`、验证往返通信、API 版本/写权限、官方方法能力 |
| `hw-audit scan [工程]` | 结构审计（只读） |
| `hw-audit crosscheck [工程]` | 完整设计意图审计（只读） |
| `hw-audit repair [工程] --finding ID [--option ID] [--channel file\|live]` | 单条问题的建议 / 预览 / 执行 |
| `hw-audit repair --report latest.json --finding ID --dry-run` | 直接从报告重新规划，不重跑审计 |
| `hw-audit draw plan.json [--confirm]` | 按计划放置器件、走线、网络标志 |
| `hw-audit route [--nets ...] [--layers ...] [--confirm]` | 官方 `pcb_Document.autoRouting`（不可回滚） |
| `hw-audit drc [--repair] [--confirm]` | 官方 `pcb_Drc.checkDetailed`；仅保守修复线宽 |
| `hw-audit panel [工程] --out panel.html [--open]` | 生成自包含 HTML 报告；可选打开 EDA iframe |
| `hw-audit catalog search 关键词 [--package ...] [--in-stock]` | 官方 `lib_Device.search`；无桥接时使用离线参考集 |
| `hw-audit catalog copy-cbb ...` | 官方 `lib_Device.copy`，需确认 |
| `hw-audit knowledge init\|stats\|seed` | 创建/填充本地 SQLite FTS5 元件与工程知识库 |
| `hw-audit knowledge import PATH --kind components\|docs\|bom\|openlib` | 导入 CSV/JSONL 元件、Markdown/PDF 文档、BOM 或开源库清单 |
| `hw-audit knowledge search QUERY` | 搜索元件与工程手册，返回引用 |
| `hw-audit knowledge sync --query Q --lcsc C... --bom BOM.csv` | 通过官方库 API 缓存实时元件 |
| `hw-audit design "一句话" [--out design.json]` | 块级硬件方案：候选、待补项、风险与知识引用 |
| `hw-audit troubleshoot [工程] [--drc] [--out triage.json]` | 合并扫描/交叉核对/DRC，排序并附可能原因、下一步与引用 |
| `hw-audit agent [消息] [--session NAME] [--offline]` | 受控 Agent 内核：只读工具自动执行，写入工具转待审批 |
| `hw-audit tools list\|run` | 查看或运行带 JSON Schema 校验的工具 |
| `hw-audit calc run NAME --args JSON` / `calc parse 4k7` | 电子计算器与 SI 数值解析 |
| `hw-audit doctor` | Python / 依赖 / 工程 / 桥接 / 语言包 / C 加速器 / 知识库自检 |
| `hw-audit chat "..."` | 离线意图路由，可选大模型 |
| `hw-audit ide [工作区]` | 本地工作台（文件、编辑、审计、网络图、问题、修复、设计、知识、排查、对话、控制台） |

退出码：`0` 成功 · `1` 达到 `--fail-on` 阈值 · `2` 用法/配置/审计错误 · `3` 桥接不可用或协议错误 · `4` 修复错误 ·
`5` 动作（绘制/布线）错误。

### 桥接配置

桥接遵循官方 Run API Gateway 协议，`hw-audit` 不直接连接 EDA 编辑器：

1. 安装并运行 `easyeda-api-skill` 中的 Bridge Server（`scripts/bridge-server.mjs`）。
2. 在嘉立创 EDA 专业版启用 `eext-run-api-gateway` 扩展，并勾选 **允许外部交互**。
3. 运行 `hw-audit bridge preflight` 验证。动作面使用的每个方法都会在运行时用 `typeof` 探测；缺少能力会返回明确的
   `action.unsupported`，而不是静默失败。

协议：`GET /health` 期望 `{service: "easyeda-bridge"}`、`GET /eda-windows`、`POST /execute`，以及 Agent
WebSocket `ws://127.0.0.1:<port>/agent`，消息为 `{type: "execute", id, code, windowId?}`。

### 动作面安全

以下操作默认都是 **dry-run**，必须加 `--confirm`：

- **修复**：建议 → 计划 → 确认 → 写入 → 回读校验 → 重新审计确认问题消失；任一步失败会恢复原值。文件修复会把
  被修改文件备份到 `.hw-audit/backups/`；实时修复需要焊盘图元 ID；全过程写入
  `.hw-audit/journal.jsonl`。
- **绘制**：使用闭合 JSON Schema（`hw-audit.draw/v1`），先预览重复位号/位置/走线冲突，再创建并回读；失败时删除
  本次创建的图元完成回滚。
- **布线**：官方路由器没有回滚能力，因此标记为 `irreversible`；dry-run 只是所选网络与焊盘数量的分析，明确**不是**
  模拟布线结果。
- **库复制**：写入前检查同名冲突；目标无法校验时直接阻止复制。
- **面板**：本地 HTML 全部转义且自包含；打开 EDA iframe 需要扩展实际提供的 HTML 文件名并显式确认。

审计路径不会导入任何写入后端；zip 容器在修复时按只读处理。

### 大模型提供商

未配置大模型时审计完全离线可用。配置后，大模型只负责解释问题、给修复选项排序、把自然语言需求转换为受 schema
约束的计划；它不会生成任意 JavaScript 并被执行。

| 提供商 ID | 环境变量前缀 |
| --- | --- |
| `deepseek` | `HW_AUDIT_DEEPSEEK_*` |
| `kimi` | `HW_AUDIT_KIMI_*` |
| `glm` | `HW_AUDIT_GLM_*` |
| `minimax` | `HW_AUDIT_MINIMAX_*` |
| `mimo` | `HW_AUDIT_MIMO_*` |
| `doubao` | `HW_AUDIT_DOUBAO_*` |
| `qwen` | `HW_AUDIT_QWEN_*` |

每个提供商支持 `_API_KEY`、`_MODEL`，可选 `_BASE_URL`、`_STRUCTURED_MODE`（`json_object` / `json_schema`）与
`_TIMEOUT_SECONDS`。可用 `HW_AUDIT_LLM_ROUTE_EXPLAIN`、`HW_AUDIT_LLM_ROUTE_PLAN_GENERATION`、
`HW_AUDIT_LLM_ROUTE_REPAIR_RANKING`、`HW_AUDIT_LLM_ROUTE_AGENT_STEP`（逗号分隔提供商 ID）覆盖路由顺序。响应经过
schema 校验；失败时自动尝试下一个提供商，绝不阻塞审计。

### 知识库与一句话设计

本地知识面是普通 SQLite + FTS5（trigram 分词，中英文子串都可搜），默认位于
`<工作区>/.hw-audit/knowledge.sqlite3`。

- `knowledge init` 填充带来源标记的内置参考集、作者编写的工程手册和开源库清单；不捆绑厂商数据库。
- `knowledge import` 支持元件 CSV/JSONL、BOM CSV、Markdown/文本/PDF 文档和开源库清单。
- `knowledge sync` 通过官方 `lib_Device.search` 与批量 `lib_Device.getByLcscIds` 缓存真实库数据。这是扩展到完整库的
  正规路径；程序不爬取、不重新分发 LCSC/嘉立创数据。
- `design "..."` 解析中英文需求，输出功能块、候选排序，并生成可交给 `draw` 的 `hw-audit.draw/v1` 计划。缺数据时
  生成明确的待补项与建议查询，不虚构 LCSC 编号或器件。
- `troubleshoot` 合并 scan/crosscheck（可选实时 DRC），排序问题并附上可能原因、下一步检查与手册引用。原因是通用
  工程建议，不是已确认的诊断。
- `agent` 使用受控内核：严格 JSON 计划、工具白名单、只读自动执行、写入转待审批；无大模型时回退到确定性路由。

C 加速器（`native/hw_audit_native.c`）提供文本规范化、分词、FNV-1a 和并查集连通分量计数。运行
`python scripts/build_native.py` 构建；`hw_audit/native.py` 在扩展缺失时自动回退到 Python。

### 排查与 DRC

`drc` 读取 `pcb_Drc.checkDetailed({includeGroups:true})`，绝不把 `state:"incomplete"` 或 `failedItems > 0` 当作通过。
`--repair` 只规划一类写入：

- 规则名/说明明确指向线宽；
- 用官方 `pcb_PrimitiveLine.get` / `getState_LineWidth` 回读线宽；
- 从 `pcb_Drc.getCurrentRuleConfiguration()` 的 `track.content[].stroMin` 按结构提取每层最小线宽；
- 实测线宽严格小于该最小值。

间距、孤铜、规则结构不明确、层不明确、无法复现的违规以及不完整 DRC 结果都会返回 `MANUAL_REVIEW_REQUIRED`。
`--confirm` 时用 `pcb_PrimitiveLine.modify(id,{lineWidth})` 写入、回读、复跑 DRC；目标违规仍在或新结果不完整时回滚。

### EXE 可执行文件

`python scripts/build_exe.py` 用 PyInstaller 生成三个单文件 Windows 程序：

| 程序 | 说明 |
| --- | --- |
| `dist/hw-audit.exe` | 完整 CLI：审计、修复、DRC、知识库、设计、排查、IDE、Agent |
| `dist/hw-audit-studio.exe` | 本地 Web IDE 启动器；打印令牌并打开浏览器 |
| `dist/hw-audit-agent.exe` | 交互式 Agent 控制台（参数全部转给 `hw-audit agent`） |

构建会打包语言包、静态 IDE、手册/种子数据与可选的原生 `.pyd`。先运行 `python scripts/build_native.py` 再运行
`scripts/build_exe.py` 即可包含 C 加速器。EXE 自包含，仅在实时桥接/大模型/元件库同步时需要网络。

### 已验证 / 未验证 / 受限

**本仓库已验证**

- `.eprj3` 文件夹与 zip 解析、JSON 行记录、内嵌符号文档、走线/lineGroup、网络标志、`PAD_NET`、BOM CSV 别名、
  `.evar` / `.ecfg` 引用完整性。
- `.epro2` / `.epru` 容器：按更新时间确定性选择最新板卡、按 board/schematic 关系筛选 SCH/SCH_PAGE/PCB、解析内嵌
  符号/器件，并用几何连通性识别网络端口（`网络端口`）。
- 使用覆盖全部缺陷类型的合成夹具验证问题集合与 ID 的确定性。
- CLI、本地 IDE API（令牌、Origin、路径约束）、修复的 dry-run / 执行 / 回滚 / 日志。
- 报告持久化（时间戳 + `latest.json`）、`repair --report`、DRC 规划/回滚、Mock Bridge WS 测试（发现、握手、错误
  服务、超时、非法 JSON、`execute_many` 回滚）、知识库 FTS5、设计规划、排查与受控 Agent 内核。
- 可选 C 加速器与纯 Python 回退（有对等性测试）。
- 对官方 `easyeda/easyeda-eprj3-format` 示例工程的解析与 CLI 验证：12 个元件、3 张原理图、24 个原理图引脚与 24 个
  PCB 焊盘网络对应、示例本身 0 问题。
- 真实基线 `hx23840/S3-PX4-FC` 发布版 `V016-R2`（`.epro2`，SHA-256
  `e1e5d51f13a05fec77db13b2955941dd7e5e2ccff9886b0dc5ca342fbf651f9a`）：81 个元件、8 张原理图页、81/81 位号、
  281 个逐引脚比对、crosscheck 0 问题。`scan` 报告 10 个未连接引脚警告和 1 条解析提示（7 行 PCB 无法解析），
  均明确报告而非隐藏。未做人工 ground truth 标注，因此不宣称 precision/recall。

**本环境未验证**

- 真实嘉立创 EDA 客户端 + Run API Gateway 会话。实时快照、绘制、布线、库复制、DRC 修复、实时修复均按官方已公布
  签名实现，但未在本环境连接运行中的编辑器执行过。
- `.evar` 的 DNP 精确编码：根据文档中的 DNP/Fit 类键推断；无法判定 BOM 标记时该层降级为 `partial`。
- 原理图旋转约定：文档记录为 `screen_ccw`（Y 向下画布上的视觉逆时针），官方示例无法区分该约定。
- 自动布线质量或 DRC 正确性；`hw-audit` 只报告官方 API 的实际返回。

**边界**

- 不捆绑“全部” LCSC/嘉立创、全部开源库或百科。知识面提供导入器、实时同步、带标记的起始集和作者编写的手册；
  大规模数据仍受厂商条款、许可证和可用性约束。程序不爬取、不重新分发厂商数据。
- 元件候选是带启发式评分的库匹配，不是已验证的设计选择；生产前必须核对数据手册、封装、生命周期、库存与替代料。
- 一句话设计输出块级方案，不是完成原理图；连线、取值、保护与 ERC/DRC 不会被虚构。
- 不替代 ERC/DRC，不宣称 precision/recall 数值；只报告可追溯到证据的确定性一致性检查。
- 离线元件条目标记为 `builtin`/`seed`，不是实时库存或价格。
- 每次审计一个工程；BOM 候选不唯一时拒绝猜测。

### 开发与测试

```bash
python -m pytest -q
node --check hw_audit/ide/static/app.js
python scripts/e2e_verify.py
```

可选的官方夹具（不提交到仓库）：`python scripts/fetch_official_fixtures.py`。缺失时相关测试自动跳过。
`scripts/e2e_verify.sh` 提供 POSIX 包装，`.github/workflows/ci.yml` 展示 CI 配置。

目录结构：

```
hw_audit/
  eprj/      .eprj3/.epro2 记录、工程/来源、原理图、PCB、规则、变体、BOM
  audit/     规范化、问题工厂、结构扫描、交叉核对、实时快照、报告、排查、服务编排
  bridge/    协议常量与 WebSocket/HTTP 网关客户端
  repair/    修复计划、文件/实时/内存/DRC 后端、确认/校验/回滚执行器
  actions/   能力探测、绘制、布线、面板、保守 DRC 修复
  agent/     意图路由、电子计算器、受控内核、会话记忆
  knowledge/ SQLite FTS5 元件索引、导入器、实时同步、搜索
  design/    中英文需求解析与块级设计规划
  llm/       提供商表、路由/回退、schema 与提示词
  ide/       令牌保护的 HTTP API 与静态工作台
  data/      作者编写的工程手册、起始元件种子、开源库清单
  native/    可选 C 加速器源码
  tools.py   带 schema 校验的工具注册表
  cli.py     `hw-audit` 入口
native/      C 扩展源码
packaging/   PyInstaller 入口
scripts/     官方夹具、原生构建、EXE 构建、端到端验证
tests/       合成夹具、解析/审计、修复、动作、IDE、CLI、知识/设计、DRC、Bridge、原生测试
```

## License

Apache-2.0.
