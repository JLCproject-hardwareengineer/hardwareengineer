# Wish workflow

```powershell
hw-audit wish "5 V to 3.3 V LDO for a sensor board, 300 mA" --build
hw-audit wish --file spec.pdf --mode wish
hw-audit wish "NE555 1 Hz LED blinker" --mode deep --purchase
hw-audit wish "LED from the real 嘉立创 library" --library
```

## Stages

| Stage | What actually happens |
| --- | --- |
| `engine_select` | keyword/LLM choice restricted to the engine enum |
| `research` | local JLC docs + Stack Exchange + GitHub when the request is unknown or asks for datasheets/reference designs |
| `generate` | deterministic `hw-audit.circuit/v1` + `.eprj3` schematic/PCB/BOM |
| `simulation` | **analytic only** (RC cutoff, LDO headroom, op-amp gain, 555 frequency, comparator threshold) — not SPICE |
| `jlc_build` | real client: open → BOM/netlist/PNG → `importChanges` → auto-route → DRC → Gerber/PnP/STEP/OBJ/3D/order URL |
| sourcing | reads the JLC BOM; TBD MPN/LCSC stays unresolved, no stock/price is invented |

`--library` uses a different path: it creates a real project in the personal 嘉立创 workspace, places LCSC library
parts (C23138 resistor + C2286 LED), wires them, imports the PCB, draws a board outline, auto-layouts/routes and runs
DRC, then leaves the editor open.

Result JSON is stored in `.hw-audit/wishes/<timestamp>.json`.

## File uploads

- `.pdf` via pypdf
- `.docx` via the OOXML document body
- `.md/.txt` plain text
- `.json` looks for `request` / `prompt` / `text` / `description`
- `.csv/.tsv` BOM-like files become a component-context request

Images are rejected because no OCR engine is bundled.

## Honest limits

`simulation` is analytic, not SPICE/EMC/thermal sign-off. Experimental engines (opamp/555/595) pass crosscheck and
format validation but their real JLC netlist/DRC needs review. No component stock, price or LCSC id is invented.
