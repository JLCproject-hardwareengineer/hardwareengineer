# 嘉立创 EDA / EasyEDA Pro integration

hw-audit wraps the **installed desktop client's own CLI**, not a guessed API. Current verified client:
`JLCEDA Pro 4.1.123.e61f456f`, executable
`C:\Users\appler\AppData\Local\Programs\lceda-pro\lceda-pro.exe`.

## Discovery

The client is located through `JLCEDA_PRO_CLI`, `EASYEDA_PRO_CLI`, `LCEDA_PRO_CLI`, `PATH`, then standard
`Program Files` / `%LOCALAPPDATA%\Programs` locations.

```powershell
hw-audit jlc doctor
hw-audit jlc sessions
```

The CLI exposes: `open`, `session`, `mode`, `invoke`, `functions`, `doc`, `format validate`, `--mcp stdio|http`.

## Build pipeline

```powershell
hw-audit jlc build .\MyProject --purchase
hw-audit jlc build .\MyProject --no-route --keep --visible
hw-audit jlc 3d .\MyProject --open
```

Sequence (verified against a generated LED and LDO project):

1. `open --path <index>.eprj3 --headless true` → session id.
2. Open the first schematic page; export BOM CSV, JLCEDA netlist, schematic PNG; get `getComponentsOrderUrl()`.
3. Open PCB; `pcb_Document.importChanges(schUuid, true)`.
4. `pcb_Document.autoRouting({layers:[1,2]})` (disable with `--no-route`).
5. `pcb_Drc.checkDetailed({includeGroups:true})` and schematic `sch_Drc.check(false,false,true)`.
6. Export Gerber, pick-and-place, STEP, OBJ; screenshot the PCB canvas.
7. `openPcb3DPreview` + `getCurrentRenderedAreaImage` → real 3D preview PNG.
8. Write `.hw-audit/jlc/build.json`, `order-url.txt`; close the session unless `--keep`.

Artifacts:

```text
.hw-audit/jlc/
  bom.csv
  netlist.net
  schematic.png
  pcb.png
  gerber.zip
  pick-and-place.csv
  board.step
  board.obj
  preview-3d.png
  order-url.txt
  build.json
```

## Library project (real LCSC parts)

```powershell
hw-audit jlc library-search --lcsc C2286
hw-audit jlc library-search "0603 330 ohm"
hw-audit jlc library-project                  # visible editor
hw-audit jlc library-project --headless       # hidden, still writes project
```

`library-project` opens a bare editor, creates a personal project, places real 嘉立创 library devices
(`C23138` 330 Ω 0603 resistor and `C2286` KT-0603R red LED), draws the series LED circuit with net labels, imports the
schematic into the PCB, creates a board outline, auto-layouts, auto-routes and runs DRC. The visible session stays open
for further work. Verified: PCB import `true`, board outline created, DRC `passed`; auto-router reported 1/3 nets in
the current client but DRC passed (remaining connections are short direct nets).

## Raw API

Use `invoke` through the wrapper:

```powershell
hw-audit jlc open .\Board
hw-audit jlc api --session <sid> --class-name DMT_Project --method getCurrentProjectInfo --confirm
hw-audit jlc api --session <sid> --class-name PCB_Drc --method checkDetailed --args '[{"includeGroups":true}]' --confirm
```

`--class-name` is the documented class; the wrapper resolves it through the CLI's own `callConventions`
(`DMT_Project` → `dmt_Project`, `PCB_Drc` → `pcb_Drc`) and runs `await eda.<prop>.<method>(...args)`.
`--confirm` is mandatory because arbitrary API calls can write.

## Raw CLI

```powershell
hw-audit jlc cli -- --help
hw-audit jlc cli -- doc api --class-name SCH_Drc --method-name check
hw-audit jlc cli -- format validate .\sch\Schematic1\P1.esch2
```

The upstream CLI is the source of truth for commands, options and API signatures.

## Documentation cache

```powershell
hw-audit jlc docs sync                    # cache all 728 API + 199 format type names/comments
hw-audit jlc docs sync --full --limit 50  # also fetch selected type details
hw-audit jlc docs search "createBoard"
hw-audit jlc docs show DMT_Board --kind api
hw-audit jlc docs show TPcbPad --kind format
```

Surfaces are cached under `.hw-audit/jlc-docs/`. `--full` is intentionally opt-in: each detail call starts client
work and can take minutes/hang on some builds; `show` is the reliable on-demand path.

## MCP

```powershell
hw-audit jlc mcp                      # stdio MCP: all CLI commands as tools
```

OpenCode config uses `["<lceda-pro>", "--mcp", "stdio"]` automatically via `hw-audit opencode`.

## Purchase

```powershell
hw-audit jlc purchase .\MyProject
```

Reads `order-url.txt` from a prior build, or runs a build to obtain `getComponentsOrderUrl()`, then opens the
嘉立创 BOM order page. It does **not** complete payment or invent supplier parts; BOM MPN/LCSC must be selected first.

## Failure model

- Missing client → `JlcError("cli_not_found")`, exit 3, with install hint.
- `ok:false` envelope → parsed `error.code/message`, never silently treated as success.
- Session/project not ready → waits for `DMT_Project` data; reports a timeout instead of a false success.
- DRC `INCOMPLETE_RESULT` / failed state is reported as failed, not passed.
- A headless save returns `true` before disk is necessarily updated; artifacts are verified on disk.
