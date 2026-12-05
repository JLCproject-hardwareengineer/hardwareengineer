# CLI reference (HardwareEngineer 3.1)

All commands accept `--json`, `--lang zh|en|auto` and `--no-color`. Writes default to dry-run.

## Wish workflow (the main one-sentence entry)

```bash
hw-audit wish "5 V to 3.3 V LDO for a sensor board, 300 mA" --build
hw-audit wish --file spec.pdf --mode wish
hw-audit wish "NE555 1 Hz blinker" --mode deep --purchase
hw-audit settings modes
hw-audit settings set auto_build true
hw-audit research "EasyEDA PCB_Drc checkDetailed"
```

`wish` runs engine selection, optional research, deterministic generation, analytic checks and optionally the real
JLCEDA import/route/DRC/3D/order-URL flow. PDF/DOCX/MD/TXT/JSON/CSV/TSV uploads are supported; images need OCR and are
rejected.

## OpenCode UI (main input box)

```bash
hw-audit opencode                 # real OpenCode TUI
hw-audit opencode --config        # write .opencode/opencode.json + AGENTS.md
hw-audit opencode --mcp-list      # verify both MCP servers connect
hw-audit opencode --run "make a 5V LED" --model provider/model
```

## Circuit engines

```bash
hw-audit taxonomy [--query LDO]
hw-audit engine list
hw-audit engine generate "5V RC low-pass filter" --build
hw-audit engine generate "LM393 comparator" --engine mixed.comparator --build --purchase
```

Implemented ready: `analog.led`, `analog.rc_lowpass`, `analog.ldo`, `digital.and`, `mixed.comparator`.
Experimental: `analog.opamp_noninv`, `analog.ne555_astable`, `digital.shift_register`.

## JLCEDA / EasyEDA Pro

```bash
hw-audit jlc doctor
hw-audit jlc sessions
hw-audit jlc open <project> [--visible] [--close]
hw-audit jlc build <project> [--visible] [--keep] [--no-route] [--purchase]
hw-audit jlc 3d <project> [--open]
hw-audit jlc purchase <project> [--no-open]
hw-audit jlc library-search --lcsc C2286
hw-audit jlc library-project [--headless] [--no-route]
hw-audit jlc docs sync [--full] [--limit N]
hw-audit jlc docs search <query>
hw-audit jlc docs show <Type> [--kind api|format]
hw-audit jlc api --session <sid> --class-name DMT_Project --method getCurrentProjectInfo --confirm
hw-audit jlc cli -- <raw CLI args>
hw-audit jlc mcp
hw-audit jlc sources
hw-audit jlc github <query> [--sort updated|stars|forks]
```

## MCP

```bash
hw-audit mcp --workspace .
```

Exposes `circuit_*`, `jlc_*` and the guarded hw-audit tool registry over stdio MCP.

## Terminal

| Command | Notes |
| --- | --- |
| `hw-audit` | Opens the dashboard in a TTY; prints help when redirected. |
| `hw-audit studio [workspace]` | Tabs: Overview, Findings, Files, Models, Help. Keys: 1–5 tabs, r check, a audit, f fix, l LED, m model, o open, q quit. |
| `hw-audit shell [workspace]` | REPL with `/open`, `/files`, `/cat`, `/edit`, `/audit`, `/check`, `/findings`, `/fix`, `/repair`, `/led`, `/design`, `/graph`, `/knowledge`, `/troubleshoot`, `/chat`, `/model`, `/bridge`, `/doctor`, `/netlist`, `/bom`, `/run`, `/clear`, `/quit`. |

A dragged path (single argument that exists) runs `check-all` and waits for Enter on Windows. A folder without a
project opens the shell in that folder.

## Generation

```bash
hw-audit led "5V 红色 LED 10mA 1个"
hw-audit led "12V 3 red LEDs 10mA series" --out projects --open --check
hw-audit led --supply 3.3 --color green --current 0.005 --count 2 --topology parallel --json
```

Options: `--supply`, `--color` (`red`, `orange`, `yellow`, `green`, `blue`, `white`, `warm_white`, `ir`, `uv`),
`--current` (A), `--count`, `--topology` (`auto`, `simple`, `series`, `parallel`), `--package`
(`0402`/`0603`/`0805`/`1206`), `--title`, `--out`, `--here`, `--overwrite`, `--open`, `--check`, `--ai`.

Output: `<out>/<NAME>/` with `<NAME>.eprj3`, `sch/Schematic1/P1.esch2`, `sch/Schematic1/Schematic1.ecfg`,
`.evar`, `pcb/PCB1.epcb2`, `bom.csv`, `design.json`, `README.md`.

## Model framework

```bash
hardwareengineer model status
hardwareengineer model setup --provider deepseek --api-key sk-...
hardwareengineer model status
hw-audit model test [provider]
hw-audit model env --shell powershell [--show-secret]
hw-audit model remove deepseek
```

Configuration lives at `<workspace>/.hw-audit/models.json`; secrets at `<workspace>/.hw-audit/secrets.json`.
Environment variables win. Supported tasks: `explain`, `plan_generation`, `repair_ranking`, `agent_step`.

## Audit / repair

```bash
hw-audit check ./Board --bom ./Board/bom.csv --source file
hw-audit check ./Board --json
hw-audit fix ./Board --bom ./Board/bom.csv            # plan
hw-audit fix ./Board --bom ./Board/bom.csv --confirm  # write + verify + rollback
hw-audit scan ./Board --source file --fail-on error
hw-audit crosscheck ./Board --source file --bom ./Board/bom.csv --explain
hw-audit repair ./Board --finding <id> --option pcb_to_schematic --confirm
```

`fix` trusts the schematic and repairs PCB pad nets, NC-connected pads and BOM fields from it. Other rules are
reported as manual review. It never invents a repair direction for ambiguous evidence.

## Files / import

```bash
hw-audit inspect "C:\work\MyBoard.epro2" --check
hw-audit graph ./Board --out graph.json
hw-audit netlist ./Board --out netlist.json
hw-audit bom ./Board --out bom.csv
hw-audit knowledge init
hw-audit knowledge search "decoupling 100nF"
```

## Bridge / actions

```bash
hw-audit bridge status
hw-audit bridge preflight
hw-audit drc --repair            # dry-run
hw-audit drc --repair --confirm  # write + verify + DRC re-run
hw-audit draw plan.json --confirm
hw-audit route --nets VCC,GND --confirm   # irreversible
```

See README for exit codes and the read-only/action-plane split.

