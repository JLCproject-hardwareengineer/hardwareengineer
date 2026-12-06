# EasyEDA PCB preamble template

`pcb_preamble.json` is a 155-line record template for the PCB main document of an EasyEDA Pro folder project
(`.epcb2`): document head, canvas, layers/physics, design rules, preferences, empty net and board outline.

It was extracted from the MIT-licensed `easyeda-eprj3-skill` project (in this repository under
`board/tools/easyeda-eprj3/scripts/lib/pcb-preamble.js`, which in turn was generated from the official
`easyeda/easyeda-eprj3-format` example project). The template is used only to make generated LED projects open with
the normal EasyEDA Pro defaults; no vendor library data is bundled or redistributed.

Placeholders `__UUID__`, `__CLIENT__`, `__MS__`, `__TITLE__`, `__BOARD__` are filled by
`hw_audit/circuits/easyeda.py`. The board outline rectangle carries the generated board dimensions.

License: MIT (upstream format tooling). hw-audit itself is Apache-2.0.
