<<<<<<< HEAD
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

Requires Python 3.11+. The project uses `openai`, `jsonschema`, `websockets` and `httpx`; no other runtime services.

### Quick start

```bash
# File channel: no EDA client needed
hw-audit scan ./MyProject --source file --lang zh
hw-audit crosscheck ./MyProject --source file --bom ./MyProject/bom.csv --json --out report.json

# Live channel through the Run API Gateway bridge
hw-audit bridge status
hw-audit bridge ping
hw-audit crosscheck --source live --lang en

# Local web IDE (token-protected, binds to 127.0.0.1)
hw-audit ide . --port 8765 --open
```

`scan` is the structural pass (isolated nets, floating pins, BOM completeness, rule/variant integrity).
`crosscheck` adds schematic ↔ PCB ↔ BOM ↔ variant comparison. `--source auto` prefers a live window and records an
explicit fallback reason when it uses files instead. `--fail-on error|warning|info|none` controls the CI exit code.

### Commands

| Command | Purpose |
| --- | --- |
| `hw-audit bridge status\|ping\|preflight\|capabilities` | Discover ports `49620`–`49629`, prove the round trip, check API version / write permission, probe official methods |
| `hw-audit scan [project]` | Structure audit (read-only) |
| `hw-audit crosscheck [project]` | Full design-intent audit (read-only) |
| `hw-audit repair <project> --finding ID [--option ID] [--channel file\|live]` | Suggest / preview / apply one repair |
| `hw-audit draw plan.json [--confirm]` | Declarative component / wire / net-flag placement |
| `hw-audit route [--nets ...] [--layers ...] [--confirm]` | Official `pcb_Document.autoRouting` (irreversible) |
| `hw-audit panel [project] --out panel.html [--open]` | Self-contained HTML report; optional EDA iframe |
| `hw-audit catalog search KEYWORD [--package ...] [--in-stock]` | Official `lib_Device.search`; offline reference set when no bridge |
| `hw-audit catalog copy-cbb --device-uuid ... --library-uuid ... --target-library-uuid ...` | Official `lib_Device.copy`, confirm-gated |
| `hw-audit tools list\|run` | Inspect or run the schema-validated tool registry |
| `hw-audit calc run NAME --args JSON` / `calc parse 4k7` | Electronics calculators and SI value parsing |
| `hw-audit doctor` | Python / dependency / project / bridge / locale health |
| `hw-audit chat "..."` | Offline intent router, optionally LLM-backed |
| `hw-audit ide [workspace]` | Local workbench (files, editor, audit, graph, findings, repair, chat, console) |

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

### Verified / unverified / limited

**Verified in this repository**

- `.eprj3` folder and zip parsing, JSON-line records, embedded symbol documents, wires/line groups, net flags,
  `PAD_NET` records, BOM CSV aliases, `.evar` and `.ecfg` reference integrity.
- Deterministic findings and IDs over a synthetic fixture that contains every defect class.
- CLI, local IDE API (token, origin, path containment), repair dry-run / apply / rollback and journal.
- Parser and CLI against the official `easyeda/easyeda-eprj3-format` example project: 12 components, 3 schematic
  sheets, 24 schematic pins matched to 24 PCB pad nets, 0 findings on the sample.

**Not verified here**

- A real EasyEDA Pro client + Run API Gateway session. Live snapshots, draw, route, library copy and live repair are
  implemented against the published official signatures but have not been executed against a running editor in this
  environment.
- Exact `.evar` DNP encoding: it is inferred from documented DNP/Fit-like keys and the layer degrades to `partial`
  when a BOM flag cannot be decided.
- Schematic rotation convention: `screen_ccw` (visual counter-clockwise on a Y-down canvas) is documented but cannot
  be distinguished with the official sample.
- Auto-routing quality or DRC correctness; `hw-audit` reports what the official API returns.

**Limits**

- The audit does not replace ERC/DRC and does not claim a precision/recall figure. It reports deterministic
  consistency checks, each traceable to evidence.
- Offline catalogue entries are labelled `builtin` demos, not live stock or price data.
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
  eprj/      .eprj3 records, project/source, schematic, PCB, rules, variants, BOM
  audit/     normalize, findings, scan, crosscheck, live snapshot, report, service
  bridge/    protocol constants and the WebSocket/HTTP gateway client
  repair/    plan builders, file/live/memory backends, confirm/verify/rollback executor
  actions/   capability probe, draw, route, panel
  agent/     intent router and electronics calculators
  llm/       provider table, routing/fallback, schemas and prompts
  ide/       token-protected HTTP API and static workbench
  tools.py   schema-validated tool registry
  cli.py     the `hw-audit` entry point
tests/       synthetic fixture, parser/audit, repair, actions, IDE, CLI, locale tests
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

# 文件通道：不需要 EDA 客户端
hw-audit scan ./MyProject --source file --lang zh
hw-audit crosscheck ./MyProject --source file --bom ./MyProject/bom.csv --json --out report.json

# 实时通道：通过 Run API Gateway 桥接
hw-audit bridge status
hw-audit bridge ping
hw-audit crosscheck --source live --lang zh

# 本地 Web IDE（带令牌，仅监听 127.0.0.1）
hw-audit ide . --port 8765 --open
```

`scan` 做结构扫描（孤立网络、悬空引脚、BOM 完整性、规则/变体引用）；`crosscheck` 在此基础上做原理图 ↔ PCB ↔
BOM ↔ 变体交叉核对。`--source auto` 优先实时窗口，回退到文件时会在报告中写明原因。`--fail-on
error|warning|info|none` 控制 CI 退出码。

### 命令一览

| 命令 | 用途 |
| --- | --- |
| `hw-audit bridge status\|ping\|preflight\|capabilities` | 探测 `49620`–`49629` 端口、验证往返通信、API 版本/写权限、官方方法能力 |
| `hw-audit scan [工程]` | 结构审计（只读） |
| `hw-audit crosscheck [工程]` | 完整设计意图审计（只读） |
| `hw-audit repair <工程> --finding ID [--option ID] [--channel file\|live]` | 单条问题的建议 / 预览 / 执行 |
| `hw-audit draw plan.json [--confirm]` | 按计划放置器件、走线、网络标志 |
| `hw-audit route [--nets ...] [--layers ...] [--confirm]` | 官方 `pcb_Document.autoRouting`（不可回滚） |
| `hw-audit panel [工程] --out panel.html [--open]` | 生成自包含 HTML 报告；可选打开 EDA iframe |
| `hw-audit catalog search 关键词 [--package ...] [--in-stock]` | 官方 `lib_Device.search`；无桥接时使用离线参考集 |
| `hw-audit catalog copy-cbb --device-uuid ... --library-uuid ... --target-library-uuid ...` | 官方 `lib_Device.copy`，需确认 |
| `hw-audit tools list\|run` | 查看或运行带 JSON Schema 校验的工具 |
| `hw-audit calc run NAME --args JSON` / `calc parse 4k7` | 电子计算器与 SI 数值解析 |
| `hw-audit doctor` | Python / 依赖 / 工程 / 桥接 / 语言包自检 |
| `hw-audit chat "..."` | 离线意图路由，可选大模型 |
| `hw-audit ide [工作区]` | 本地工作台（文件、编辑、审计、网络图、问题、修复、对话、控制台） |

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

### 已验证 / 未验证 / 受限

**本仓库已验证**

- `.eprj3` 文件夹与 zip 解析、JSON 行记录、内嵌符号文档、走线/lineGroup、网络标志、`PAD_NET`、BOM CSV 别名、
  `.evar` / `.ecfg` 引用完整性。
- 使用覆盖全部缺陷类型的合成夹具验证问题集合与 ID 的确定性。
- CLI、本地 IDE API（令牌、Origin、路径约束）、修复的 dry-run / 执行 / 回滚 / 日志。
- 对官方 `easyeda/easyeda-eprj3-format` 示例工程的解析与 CLI 验证：12 个元件、3 张原理图、24 个原理图引脚与 24 个
  PCB 焊盘网络对应、示例本身 0 问题。

**本环境未验证**

- 真实嘉立创 EDA 客户端 + Run API Gateway 会话。实时快照、绘制、布线、库复制、实时修复均按官方已公布签名实现，
  但未在本环境连接运行中的编辑器执行过。
- `.evar` 的 DNP 精确编码：根据文档中的 DNP/Fit 类键推断；无法判定 BOM 标记时该层降级为 `partial`。
- 原理图旋转约定：文档记录为 `screen_ccw`（Y 向下画布上的视觉逆时针），官方示例无法区分该约定。
- 自动布线质量或 DRC 正确性；`hw-audit` 只报告官方 API 的实际返回。

**边界**

- 不替代 ERC/DRC，不宣称 precision/recall 数值；只报告可追溯到证据的确定性一致性检查。
- 离线元件库是标记为 `builtin` 的演示参考集，不是实时库存或价格。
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
  eprj/      .eprj3 记录、工程/来源、原理图、PCB、规则、变体、BOM
  audit/     规范化、问题工厂、结构扫描、交叉核对、实时快照、报告、服务编排
  bridge/    协议常量与 WebSocket/HTTP 网关客户端
  repair/    修复计划、文件/实时/内存后端、确认/校验/回滚执行器
  actions/   能力探测、绘制、布线、面板
  agent/     意图路由与电子计算器
  llm/       提供商表、路由/回退、schema 与提示词
  ide/       令牌保护的 HTTP API 与静态工作台
  tools.py   带 schema 校验的工具注册表
  cli.py     `hw-audit` 入口
tests/       合成夹具、解析/审计、修复、动作、IDE、CLI、语言包测试
```

## License

Apache-2.0.
=======
# hardwareengineer
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
