# Design Intent and Verification / 设计意图与验证

A hardware design starts with constraints, not with a part number. Write down what the product must do, where it
will operate, how it is powered, how it is manufactured, and how it will be tested. Every later choice should trace
back to one of those constraints.

## Requirement capture / 需求捕获

Capture at least these categories:

- **Function**: inputs, outputs, interfaces, sample rates, accuracy, timing.
- **Power**: input voltage range, source type (USB, battery, PoE, industrial supply), maximum current, efficiency,
  standby power, isolation.
- **Environment**: temperature range, humidity, vibration, altitude, ingress protection, EMI/EMC.
- **Mechanical**: envelope, connector locations, mounting holes, enclosure material, cable bend radius.
- **Manufacturing**: assembly house, reflow profile, panel size, test strategy, expected volume.
- **Compliance**: safety, EMC, wireless certification, RoHS/REACH, industry standards.
- **Lifecycle**: expected product life, second-source requirements, obsolescence risk.

If a requirement is unknown, mark it as an assumption. Do not silently invent a value. A useful design review
question is: "What would make this design fail in the field?" The answer belongs in the verification plan.

## Block diagram and power tree / 框图与电源树

Draw the block diagram before the schematic. Each block should have a name, an interface, a power rail, and an owner.
Draw the power tree separately: source → protection → conversion → rails → loads. Label every rail with voltage,
maximum current, ripple target, and sequencing requirement.

Define net classes early: power, high-current, differential, sensitive analog, RF, and ordinary digital. The net class
determines trace width, clearance, and routing rules. It is much cheaper to set these rules before layout than to
fix them afterwards.

## Traceability / 可追溯性

Keep a simple matrix:

| Requirement | Block | Net / signal | Component | Test |
|---|---|---|---|---|
| 5 V input, 2 A | Power input | VBUS | Fuse, TVS, buck | Load test at 2 A |
| USB 2.0 device | USB | D+/D- | Connector, ESD | Eye diagram / enumeration |
| IMU at 1 kHz | Sensor | SPI/I2C | IMU | Data-rate test |

If a component changes, the matrix shows which requirements and tests must be re-checked.

## Verification layers / 验证层次

1. **Rule check**: schematic ERC, PCB DRC, unconnected pins, power-pin conflicts, net-name mismatches.
2. **Design review**: boot straps, pull-ups, decoupling, polarity, thermal, creepage, test access.
3. **Bring-up**: current-limited supply, rail sequencing, clock, reset, debug access, firmware download.
4. **Functional test**: every interface, worst-case load, temperature, supply margin, EMC pre-scan.
5. **Manufacturing test**: opens/shorts, programming, calibration, self-test, serialization.

No single layer proves the design. A clean DRC only means the layout matches the rules that were configured; it does
not prove the rules were correct. Record which checks were actually run and which were skipped.

## Design-intent audit / 设计意图审计

An automated audit compares artifacts that should agree:

- Schematic pin nets vs PCB pad nets.
- Schematic values/footprints/MPNs vs BOM rows.
- Variant DNP settings vs BOM population columns.
- Rule configuration vs actual track widths and clearances.

Every finding should carry evidence: designator, pin, net, BOM row, variant, source artifact, and the raw values on
both sides. A finding without evidence is a guess. A repair should be reversible, verified by read-back, and recorded
in a journal.

## Practical checklist / 实用检查表

- [ ] Every rail has a source, a load budget, and a test point.
- [ ] Every connector has pin 1, polarity, and ESD protection.
- [ ] Every MCU has decoupling, reset, boot straps, and debug access.
- [ ] Every differential pair has a reference plane and matched length.
- [ ] Every battery has protection, charging control, and thermal monitoring.
- [ ] Every BOM line has a verified MPN, footprint, and lifecycle status.
- [ ] Every requirement has at least one test.
