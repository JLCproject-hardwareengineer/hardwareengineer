# Circuit engines and taxonomy

## Labels

- **Analog**: continuous quantities — amplification, filtering, oscillation, references, power conversion, sensor
  front ends.
- **Digital**: 0/1 — gates, counters, state machines, memory, protocols, clocks.
- **Mixed-signal**: the bridge — ADC/DAC, comparators, PLL, PWM, analog front end + digital control.

## Implemented engines

| ID | Class | Status | Circuit | Key parts |
| --- | --- | --- | --- | --- |
| `analog.led` | analog | ready | LED indicator / series / parallel arrays | resistor, LED, 2-pin header |
| `analog.rc_lowpass` | analog | ready | single-pole RC low-pass, 1 kΩ / 100 nF | R, C, 2× header |
| `analog.ldo` | analog | ready | 5 V → 3.3 V AMS1117 | AMS1117 SOT-223, 2× 10 µF, 2× header |
| `digital.and` | digital | ready | 74LVC1G08 AND gate with LED | SOT-23-5 gate, R, LED, 2× header |
| `mixed.comparator` | mixed | ready | LM393 comparator, 10k/10k reference, pull-up, LED | SOIC-8 LM393, 5× R, LED, header |
| `analog.opamp_noninv` | analog | experimental | LM358 non-inverting amplifier, G=11 | SOIC-8 LM358, 10k/100k/10k, 100 nF, LED |
| `analog.ne555_astable` | analog | experimental | NE555 astable oscillator | SOIC-8 NE555, 10k/100k/330Ω, 10 µF/10 nF, LED |
| `digital.shift_register` | digital | experimental | 74HC595 8-bit SIPO, 4 LEDs | DIP-16 74HC595, 4× 330Ω, 4× LED, 3× header |

`ready` engines are verified through the real JLCEDA `importChanges` → auto-route → DRC → BOM/Gerber/PnP/STEP/OBJ/3D
pipeline. `experimental` engines pass this project's `crosscheck` and the official EasyEDA format validator, but
their real netlist/DRC needs engineering review; the agent reports them honestly.

Each engine emits a deterministic `hw-audit.circuit/v1` design and a real `.eprj3` folder project:
schematic symbols/devices/wires/power flags, PCB footprints/pads/nets, BOM, `design.json`.

## Selection

```powershell
hw-audit engine list
hw-audit engine generate "5V RC low-pass filter" --build
hw-audit engine generate "LM393 comparator" --engine mixed.comparator --build --purchase
hw-audit engine generate "3.3V LDO" --ai --build
```

- Explicit `--engine` wins.
- `--ai` asks the configured model to choose from a closed enum; invalid/unavailable falls back to keyword scoring.
- Keyword routing is bilingual and deterministic.
- The model never writes component/net records and never executes code.

## Taxonomy

`hw-audit taxonomy` prints the shared vocabulary:

- signal: analog / digital / mixed
- function: amplification, oscillation, filtering, power conversion, interface drive, memory/logic
- integration: SSI, MSI, LSI, VLSI, ULSI, SoC, SiP, Chiplet
- process: bipolar, CMOS, BiCMOS, thick-film, thin-film, SiGe, GaAs, GaN
- application: consumer, industrial, automotive, medical, military/aerospace
- chips: CPU/GPU/MCU/DSP/NPU/FPGA/ASIC; SRAM/DRAM/Flash/EEPROM/HBM; op-amp/ADC-DAC/LDO/DC-DC/PMIC;
  RFIC/PA/LNA/SAW-BAW/Wi-Fi/Bluetooth/5G; CIS/CCD/MEMS; LED/display/silicon photonics; USB/PCIe/HDMI/clock;
  SoC/SiP/Chiplet/MCM.

The taxonomy is complete as a vocabulary. **Only the five engines above are implemented**; the registry reports
status explicitly and does not fabricate an engine for every leaf.

## Real EDA pipeline

```powershell
hw-audit jlc build <project> --purchase
```

`importChanges` synchronizes the schematic into the PCB, the official auto-router routes the nets, PCB DRC runs,
and BOM/Gerber/PnP/STEP/OBJ/3D preview/order URL are exported. Verified on all five engines: DRC passed and the
STEP/OBJ/3D preview/order URL were produced; auto-router results are reported (LED already routed, RC/LDO/comparator
3/3 or 7/7, digital gate 5/6 with DRC still passing).

## Limitations

- No SPICE simulation, EM/thermal/DFM sign-off, or high-speed stack-up synthesis yet.
- Generated passive/IC values are reference values; verify datasheets, derating and layout.
- Complex ICs should be built through the official library/API rather than hand-authored symbols.
