# LED circuit generator

`hw-audit led` is a deterministic reference-circuit generator, not an AI layout engine. The model (when `--ai` is
used) only extracts parameters; the electrical calculation, schematic geometry, PCB placement and record emission are
deterministic Python.

## Request parsing

Bilingual keywords are parsed for:

- supply: `5V`, `3.3 V`, `12伏`;
- colour: red/red/orange/yellow/green/blue/white/warm white/IR/UV and Chinese equivalents;
- current: `10mA`, `0.02 A`, `20毫安`;
- count: `3个`, `6 pcs`, `2 red LEDs`, `LED x3`;
- topology: `串联`/`series`, `并联`/`parallel` (otherwise auto);
- package: `0402`, `0603`, `0805`, `1206`.

Explicit flags override the text. Missing values assume 5 V, red, 10 mA, one LED and are listed as assumptions.

## Electrical model

- `Vf` table by colour: red 1.8, orange/yellow 2.0, green 2.1, blue/white 3.0, IR 1.2, UV 3.4 V.
- Simple: `R = (Vs - Vf) / I`, rounded up to the next E24 value.
- Series: `R = (Vs - N*Vf) / I`; falls back to parallel if headroom is insufficient.
- Parallel: one resistor per LED, each `R = (Vs - Vf) / I`.
- Reports actual current, resistor power, selected standard rating (2x derating target), LED power, and warnings for
  low headroom, very low resistance or >12% current overshoot.

The result is a reference design. LED forward voltages vary by bin and temperature; always verify the datasheet and
measure the real board.

## Generated project

```
<out>/<NAME>/
  <NAME>.eprj3
  sch/Schematic1/P1.esch2
  sch/Schematic1/Schematic1.ecfg
  sch/Schematic1/Schematic1.evar
  pcb/PCB1.epcb2
  bom.csv
  design.json
  README.md
```

- Schematic: two-pin symbols (resistor/LED/header), power flags (VCC/GND), named wires, unique `ggeN` component IDs,
  embedded symbol/device documents.
- PCB: embedded footprint/device documents, pads, pad-net links, 2-layer 0.3 mm tracks, board outline derived from the
  parts, and a reviewed PCB preamble (layers, rules, preferences).
- BOM: `Designator,Value,Footprint,MPN,LCSC,Quantity`; MPN/LCSC are `TBD` because no supplier data is invented.
- `design.json`: schema `hw-audit.circuit/v1` with parts, nets, wires, tracks and board size, used by `check`.

## Verification

```bash
hw-audit check <project> --bom <project>/bom.csv --source file
node board/tools/easyeda-eprj3/scripts/validate.js --dir <project>
node board/tools/easyeda-eprj3/scripts/erc.js --dir <project> --json
node board/tools/easyeda-eprj3/scripts/netcheck.js --dir <project> --json
```

In this repository, the single/parallel/series variants pass `validate.js` with 0 errors; ERC reports 0 errors and 0
unconnected pins; netcheck reports `match: true`; and `crosscheck` reports 0 findings. These are structural/offline
checks. The real EasyEDA client's ERC/DRC still needs to be run after opening the project.

## Opening in JLCEDA

`--open` first looks for `EASYEDA_PRO_CLIENT`/`LCEDA_PRO_CLIENT`, then the standard Windows install locations and
`PATH`, and finally falls back to the Windows file association for `.eprj3`. If nothing is available it prints the
index path; open that folder in 嘉立创 EDA 专业版 manually.
