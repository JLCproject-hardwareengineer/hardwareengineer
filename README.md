# hw-audit 1.0

**CLI-first bilingual AI hardware engineer for 嘉立创 EDA 专业版 / EasyEDA Pro.**
Audit design intent, generate a real LED circuit project, configure the agent model framework, check every task,
repair safely, and package the whole thing as a Windows EXE — no browser IDE required.

<img src="packaging/icon-preview.png" width="96" alt="hw-audit application icon">

```text
  ██╗  ██╗██╗    ██╗    ▄▄▄  ██╗   ██╗██████╗ ██╗████████╗
  ██║  ██║██║    ██║   ██▀▀█ ██║   ██║██╔══██╗██║╚══██╔══╝
  ███████║██║ █╗ ██║  ██▀▀▀█ ██║   ██║██║  ██║██║   ██║
  ██╔══██║██║███╗██║  ██▄▄▄█ ██║   ██║██║  ██║██║   ██║
  ██║  ██║╚███╔███╔╝  ╚════╝ ╚██████╔╝██████╔╝██║   ██║
```

## What is in 1.0

Detailed references: [CLI reference](docs/CLI.md) · [model framework](docs/MODELS.md) · [LED generator](docs/LED.md).

| Capability | Where |
| --- | --- |
| Terminal workbench and interactive shell (files, editor, audit, findings, repair, graph, design, knowledge, chat) | `hw-audit`, `hw-audit studio`, `hw-audit shell` |
| One-sentence **LED circuit** → real `.eprj3` folder with schematic, PCB, tracks and BOM | `hw-audit led "5V 红色 LED 10mA"` |
| AI **model framework** wizard for the seven documented providers, persisted profile + environment merge | `hw-audit model setup/list/test/use/env` |
| Drag a project file/folder into the EXE or terminal | drop it, or `hw-audit inspect <path>` |
| Check **everything** in one pass | `hw-audit check` |
| **Find errors and repair** with dry-run, confirmation, read-back, rollback and revalidation | `hw-audit fix --all` / `fix --confirm` |
| Read-only design-intent audit, stable finding IDs, evidence chains, CI exit codes | `scan`, `crosscheck` |
| Live Run API Gateway bridge, DRC, route/catalog actions | `bridge`, `drc`, `route`, `catalog` |
| EXE with application icon and Windows version resource | `dist/hw-audit.exe` |

The old web IDE is no longer the product surface. Its useful parts — file browser, editor, audit, findings, repair,
design, knowledge, troubleshooting, chat and console — are now terminal commands. The HTTP server code remains in the
package only for backward-compatible API tests; there is no `ide` command.

## Install and first run

```bash
python -m pip install -e .
python -m pip install -e ".[dev]"   # pytest
python scripts/build_native.py      # optional C accelerator
python scripts/build_exe.py         # optional: dist/hw-audit.exe with icon
```

Requires Python 3.11+. Runtime dependencies are `openai`, `jsonschema`, `websockets`, `httpx` and `pypdf`.
The audit and LED generation work offline; only live bridge, model calls and catalogue sync need a network/EDA client.

Start the terminal workbench:

```bash
hw-audit                    # dashboard when run in a TTY
hw-audit shell              # full interactive shell
hw-audit studio             # full-screen tabbed dashboard
```

## Generate an LED circuit

```bash
# Natural request: colour, supply, current, count, topology and package are parsed bilingually.
hw-audit led "5V 红色 LED 10mA 1个"
hw-audit led "5V 3个蓝色LED 20mA 并联 0603"
hw-audit led "12V 3 red LEDs 10mA series" --out ./projects --open

# Explicit parameters
hw-audit led --supply 3.3 --color green --current 0.005 --count 2 --topology parallel
```

The generator:

1. parses the request (optional `--ai` uses the configured agent model to extract parameters; calculation remains
   deterministic);
2. computes the E24 series resistor, actual current, resistor/LED dissipation and warns about low headroom;
3. selects series or per-LED parallel topology (with supply-headroom checks);
4. writes a valid EasyEDA Pro folder project:
   `.eprj3` index, `.esch2` schematic with symbols/devices/wires/power flags, `.epcb2` PCB with footprints/pads/
   tracks, `.ecfg`, `.evar`, `bom.csv`, `design.json` and a README;
5. optionally opens the project in EasyEDA Pro / LCEDA Pro (`--open`) and runs `check-all` (`--check`).

Example output:

```text
  VCC ──[ R1 330Ω ]──▶|── GND

  红色 LED · 9.697 mA · 5 V · Vf=1.8 V
  R=330Ω · P_R=31.0 mW · rating=0.0625 W
```

The generated folder has been checked with the repository's EasyEDA format validator (`validate.js`), ERC and
netcheck: 0 format errors, 0 unconnected pins, schematic/PCB net match. A checked example is committed at
[`examples/LED_5V_RED_1X_ONE`](examples/LED_5V_RED_1X_ONE). The BOM deliberately uses `TBD` for MPN/LCSC
until you choose a verified supplier part; the tool does not invent stock or prices.

Open it in JLCEDA:

```bash
hw-audit led "5V red LED 10mA" --open
# or double-click the generated <name>.eprj3 file / drag the folder into EasyEDA Pro
```

## Configure the AI model framework

The supported providers and environment prefixes are the same as the audit documentation:

| Provider | Prefix | Default base URL |
| --- | --- | --- |
| `deepseek` | `HW_AUDIT_DEEPSEEK_*` | `https://api.deepseek.com` |
| `kimi` | `HW_AUDIT_KIMI_*` | `https://api.moonshot.cn/v1` |
| `glm` | `HW_AUDIT_GLM_*` | `https://open.bigmodel.cn/api/paas/v4` |
| `minimax` | `HW_AUDIT_MINIMAX_*` | `https://api.minimaxi.com/v1` |
| `mimo` | `HW_AUDIT_MIMO_*` | `https://api.xiaomimimo.com/v1` |
| `doubao` | `HW_AUDIT_DOUBAO_*` | `https://ark.cn-beijing.volces.com/api/v3` |
| `qwen` | `HW_AUDIT_QWEN_*` | `https://dashscope.aliyuncs.com/compatible-mode/v1` |

Each provider supports `_API_KEY`, `_MODEL`, optional `_BASE_URL`, `_STRUCTURED_MODE` (`json_object` or
`json_schema`) and `_TIMEOUT_SECONDS`.

Interactive wizard:

```bash
hw-audit model setup
```

Non-interactive setup (useful in scripts; avoid putting a key in shell history):

```bash
hw-audit model setup --provider deepseek --model deepseek-chat --no-test
# the wizard prompts for the API key; or pass --api-key (not recommended in history)
hw-audit model setup --provider qwen --model qwen-plus --base-url https://dashscope.aliyuncs.com/compatible-mode/v1
```

Manage and test:

```bash
hw-audit model list
hw-audit model use kimi
hw-audit model test                # tiny schema-checked JSON completion through the route
hw-audit model env --shell powershell
```

Profiles are stored in `<workspace>/.hw-audit/models.json`; keys are stored separately in
`.hw-audit/secrets.json` (best-effort mode 0600) unless `--no-save-key` is used. Real environment variables win over
stored keys. Keys are never printed in listings or reports; `model env` redacts them unless `--show-secret`.

Routing tasks: `explain`, `plan_generation`, `repair_ranking`, `agent_step`. Override a chain with
`HW_AUDIT_LLM_ROUTE_<TASK>` or `model` config. The active profile is prepended to routes that have no explicit
override. An unconfigured model never blocks audit or LED generation.

The `led --ai` path uses the model only to extract parameters into a JSON schema; it never emits executable
JavaScript. All EDA writes remain deterministic.

## Drag in a PCB project

You can:

- drag a folder or `.eprj3` / `.epro2` file onto `hw-audit.exe` in Explorer (Windows passes it as one argument);
- paste a quoted path into the terminal shell;
- run `hw-audit inspect <path> --check`.

Supported inputs: `.eprj3` folder (or a zip of it), `.epro2` releases with `.epru` document streams, BOM CSV
(UTF-8/UTF-8-SIG, common delimiters and header aliases), `.evar` variants and `.ecfg` rules. The audit is read-only;
zip containers are always read-only.

## Check everything, then fix what is safe

```bash
hw-audit check ./MyProject --bom ./MyProject/bom.csv
hw-audit check ./MyProject --json
hw-audit fix ./MyProject --bom ./MyProject/bom.csv              # plan only
hw-audit fix ./MyProject --bom ./MyProject/bom.csv --confirm    # write + verify + rollback on failure
```

`check` runs:

1. Python and runtime dependencies;
2. project discovery (or reports that no project was found);
3. model framework status;
4. live bridge status;
5. knowledge index status;
6. schematic structure scan;
7. schematic ↔ PCB ↔ BOM ↔ variant crosscheck;
8. generated-circuit intent lint when `design.json` is present;
9. optional live DRC.

`fix` is deliberately directional: it treats the **schematic as intent** and only performs safe deterministic repairs
from it — PCB pad net changes, clearing a wrongly-connected NC pad, and BOM field updates from schematic values.
Ambiguous findings are reported as manual-review instead of guessed. Every batch goes through
`apply_repairs`: precondition check, write, read-back verify, re-audit, and rollback of all applied actions if a step
fails. Backups live under `.hw-audit/backups/`; the transaction log is `.hw-audit/journal.jsonl`.

## Terminal shell

Start with `hw-audit shell` in the workspace. Commands:

```text
/open <path>        /files [path]      /cat <file>       /edit <file>
/audit [scan|crosscheck]                /check             /findings
/fix [--confirm]    /repair <id>       /led <request>     /design <request>
/graph              /knowledge <q>     /troubleshoot      /chat <message>
/model ...          /bridge            /doctor            /netlist
/bom [path]         /run <args>        /clear  /quit
```

`/edit` is a small line editor (`replace N text`, `insert N text`, `delete N`, `append text`, `save`, `quit`). All
write actions keep their confirmation rules.

The full-screen dashboard (`hw-audit studio`) shows Overview / Findings / Files / Models / Help tabs and key bindings
for check, audit, fix, LED generation, model setup and opening a path.

## CLI reference

| Command | Purpose |
| --- | --- |
| `hw-audit` / `studio` / `shell` | Terminal workbench, dashboard, interactive shell |
| `hw-audit led "..."` | Generate a complete LED `.eprj3` project |
| `hw-audit model setup\|list\|use\|test\|env\|remove` | AI model framework |
| `hw-audit check [project]` | All tasks in one pass |
| `hw-audit fix [project] [--confirm]` | Safe batch repair |
| `hw-audit inspect <path> [--check]` | Inspect a dropped project |
| `hw-audit scan [project]` | Schematic structure audit (read-only) |
| `hw-audit crosscheck [project]` | Full design-intent cross-check |
| `hw-audit repair [project] --finding ID [--confirm]` | One finding, with explicit direction |
| `hw-audit graph [project] --out graph.json` | Component/net graph |
| `hw-audit netlist [project] --out netlist.json` | Normalized netlist |
| `hw-audit bom [project] --out bom.csv` | Normalized BOM export |
| `hw-audit bridge status\|ping\|preflight\|capabilities` | Run API Gateway discovery |
| `hw-audit drc [--repair] [--confirm]` | Official DRC; conservative width repair |
| `hw-audit draw plan.json [--confirm]` | Declarative schematic drawing |
| `hw-audit route [--confirm]` | Official auto-router (irreversible) |
| `hw-audit catalog search\|copy-cbb` | Library search / confirm-gated copy |
| `hw-audit knowledge init\|search\|import\|sync` | SQLite FTS5 component + handbook index |
| `hw-audit design "..."` | Block-level hardware plan |
| `hw-audit troubleshoot [project]` | Ranked findings with guidance |
| `hw-audit agent [message] [--session NAME]` | Guarded agent kernel |
| `hw-audit tools list\|run` | Schema-validated tool registry |
| `hw-audit calc run\|parse` | Electronics calculators / SI parsing |
| `hw-audit doctor` | Environment health |

Exit codes: `0` success · `1` findings threshold / check failure · `2` usage/config error · `3` bridge unavailable or
model test failed · `4` repair error · `5` action error.

All writable commands default to dry-run and require `--confirm`. `--json` is machine-readable and colour-free;
`--no-color` disables ANSI for text output. Output uses a dependency-free renderer with banners, boxes, severity
badges, task rows, tables and progress, and degrades to ASCII when the console cannot encode Unicode.

## Audit rules

| Rule | Severity | Meaning |
| --- | --- | --- |
| `PIN_NET_MISMATCH` | error | Schematic pin net ≠ PCB pad net |
| `NC_BUT_CONNECTED` | error | Pin marked no-connect but its pad is on a net |
| `PIN_NOT_IN_PCB` | warning | Schematic pin has no matching PCB pad |
| `PAD_NOT_IN_SCHEMATIC` | warning | PCB pad has no matching schematic pin |
| `DESIGNATOR_ONLY_IN_SCHEMATIC` / `_PCB` | error | Component exists on only one side |
| `NET_ONLY_IN_SCHEMATIC` / `_PCB` | warning | Net has no counterpart on the other side |
| `BOM_DESIGNATOR_MISSING` / `_EXTRA` / `_DUPLICATE` | error | BOM designator set inconsistency |
| `BOM_FIELD_MISMATCH` / `_INCOMPLETE` | error / warning | Value, footprint, MPN or LCSC differs/missing |
| `VARIANT_DNP_NOT_PROPAGATED` | error | Variant marks a part DNP but BOM does not |
| `VARIANT_REF_MISSING` | error | Variant references an unknown component |
| `ISOLATED_NET` | warning | Named net with a single member |
| `UNCONNECTED_PIN` | warning | Pin on no net and not marked NC |
| `DUPLICATE_DESIGNATOR`, `NET_NAME_CONFLICT` | error | Schematic structural defects |
| `RULES_EMPTY`, `RULE_STROKE_RANGE_INVALID`, `RULE_LAYER_ID_INVALID` | warning / error | `.ecfg` integrity |
| `PARSE_ISSUES` | info | Unreadable records, reported instead of silently ignored |

Every finding has a stable semantic ID and evidence: designator, pin, net, sheet, component IDs, pad primitive, BOM
row, variant, field, values, artifacts and source. Reports are written to `.hw-audit/reports/<timestamp>.json` and
`latest.json`; timestamps never affect IDs or ordering.

## Live bridge and safety

The bridge follows the official Run API Gateway protocol (`49620`–`49629`, `/health`, `/execute`, agent WebSocket at
`/agent`). It never talks to the editor directly.

1. Start the Bridge Server from `easyeda-api-skill`.
2. In EasyEDA Pro enable `eext-run-api-gateway` and tick **允许外部交互 / Allow external interaction**.
3. Run `hw-audit bridge preflight`.

Every action method is feature-probed; a missing method is an explicit `action.unsupported`, never a silent success.
Write actions are confirm-gated, read-back verified and journaled. Automatic routing is marked irreversible and
requires a copy of the board. Unknown EDA APIs are not invented and are reported as unverified.

## Executables and icon

```bash
python scripts/make_icon.py     # regenerate packaging/hw-audit.ico + version_info.txt
python scripts/build_exe.py     # dist/hw-audit.exe, dist/hw-audit-agent.exe
```

The one-file EXE bundles locales, static assets, the handbook/seed data, the EasyEDA PCB preamble template, and the
optional native `.pyd`. It is built with `--icon packaging/hw-audit.ico` and a Windows version resource. Smoke tests
cover `--version`, `model list --json`, `doctor --json`, agent help and a full LED generation. The EXE is
self-contained but still needs network only for live bridge/model/catalogue calls.

## Verified / unverified

**Verified in this repository**

- 250 tests: parsers, audit, repair (including the new file-backend batch path), CLI/exit codes, model config,
  LED generation, check/fix orchestration, locales, API and native fallback.
- LED project round-trip through `crosscheck` (0 findings) and, when Node is available, the EasyEDA format validator,
  ERC and netcheck (0 errors, 0 unconnected pins, net match).
- `.eprj3` folder/zip parsing and `.epro2`/`.epru` containers, synthetic and official fixtures.
- Generated LED project structure, deterministic naming, stable IDs, BOM.
- Windows PyInstaller build with icon/version resource and EXE smoke tests.

**Not verified here**

- A real EasyEDA Pro client session. The bridge, draw/route/catalogue/DRC repair and live snapshot paths are
  implemented against the published signatures but were not executed against a running editor in this environment.
- Actual ERC/DRC results inside the EasyEDA client for the generated LED board. The offline/Node checks are
  structural; you must open the project and run the client's ERC/DRC.
- Exact `.evar` DNP encoding beyond the documented heuristic.
- Auto-routing quality or DRC correctness.

**Limits**

- BOM MPN/LCSC for generated LEDs/resistors/headers are `TBD`; no vendor data is invented or redistributed.
- The generated circuit is a reference design; verify LED Vf, resistor power, footprint, polarity, connector pinout
  and supplier availability before fabrication.
- No bundled full LCSC/JLCPCB database. Use `knowledge sync` through the official library API.
- One project per audit; ambiguous BOM candidates are refused rather than guessed.

## Tests

```bash
python -m pytest -q
node board/tools/easyeda-eprj3/scripts/validate.js --dir <generated project>
node board/tools/easyeda-eprj3/scripts/erc.js --dir <generated project> --json
node board/tools/easyeda-eprj3/scripts/netcheck.js --dir <generated project> --json
```

Project layout: `hw_audit/circuits/` (LED engine + EasyEDA writer), `hw_audit/ui.py` (ANSI renderer),
`hw_audit/shell.py` (shell/dashboard), `hw_audit/checkall.py`, `hw_audit/fixall.py`,
`hw_audit/modelconfig.py`, `hw_audit/eprj/`, `hw_audit/audit/`, `hw_audit/repair/`, `hw_audit/agent/`,
`hw_audit/llm/`, `hw_audit/data/easyeda/pcb_preamble.json`.

## 中文快速开始

**CLI 优先的嘉立创 EDA 专业版硬件智能体，不再需要浏览器 IDE。**

```bash
pip install -e .
hw-audit                                  # 终端工作台
hw-audit shell                            # 完整交互式 shell
hw-audit led "5V 红色 LED 10mA 1个" --open  # 生成 LED 工程并在嘉立创 EDA 中打开
hw-audit model setup                      # 配置 AI 模型（DeepSeek/Kimi/GLM/MiniMax/MiMo/豆包/通义千问）
hw-audit check 工程目录 --bom 工程目录/bom.csv
hw-audit fix 工程目录 --confirm            # 安全批量修复：写入→回读→复验→失败回滚
```

- **LED 电路**：自动计算 E24 限流电阻、实际电流、功耗与裕量，生成含原理图、PCB、走线、BOM 的 `.eprj3` 工程。
- **拖入工程**：把 `.eprj3` 文件夹或 `.epro2` 文件拖到 `hw-audit.exe` 上，或把路径粘贴进终端。
- **检查一切**：`check` 一次跑环境、模型、桥接、工程发现、结构扫描、交叉核对、电路意图与可选 DRC。
- **模型框架**：`model setup` 交互配置；配置写入 `.hw-audit/models.json`，密钥单独存 `.hw-audit/secrets.json`；
  环境变量优先，列表不打印密钥。`led --ai` 只让模型抽取参数，不执行模型生成的代码。
- **界面与打包**：彩色横幅、表格、任务行、进度、badge；`scripts/build_exe.py` 生成带图标的
  `dist/hw-audit.exe`。
- **安全边界**：审计只读；修复/绘制/布线默认 dry-run，必须 `--confirm`；全程日志、备份、回读和回滚。
- **诚实限制**：未在真实嘉立创 EDA 客户端中验证实时桥接/绘制/DRC；生成工程的 BOM MPN/LCSC 为 `TBD`；
  生产前必须核对数据手册、封装、极性和库存。详见上方“Verified / unverified”。

## License

Apache-2.0. The EasyEDA PCB preamble template is derived from the MIT-licensed `easyeda-eprj3-skill` format tooling;
its provenance is documented in `hw_audit/data/easyeda/README.md`.
