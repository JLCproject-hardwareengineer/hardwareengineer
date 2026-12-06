# BOM and Manufacturing / BOM 与制造

The BOM is a contract between design, purchasing, and assembly. Treat every field as testable data.

## BOM fields / BOM 字段

At minimum, each line should identify:

- Designators (including ranges and variant-specific population).
- Quantity and unit of measure.
- Manufacturer part number (MPN) and manufacturer.
- Supplier part number (LCSC/JLCPCB or another distributor).
- Package/footprint with enough detail to verify the land pattern.
- Description/value with tolerances and ratings.
- DNP/variant status and alternates.

Keep the BOM and the schematic linked by designator. If the schematic has R1 and the BOM has R01, the mismatch is a
real defect, not a formatting preference. Normalize designators and field names explicitly.

## Basic vs extended parts / 基础库与扩展库

Assembly houses often distinguish basic (always stocked, no feeder charge) and extended (may incur setup/feeder
charges) parts. This is a cost and lead-time decision, not a quality ranking. Verify the current classification with
the assembly house; do not assume a part is basic because it was basic last year.

## DNP and variants / DNP 与变体

A variant is a set of population changes. The BOM must reflect the variant explicitly:

- Mark DNP parts and confirm they are excluded from the assembly program.
- Do not rely on a schematic-only DNP flag if the assembly house reads the BOM.
- Check that connectors, test points, and firmware options match the variant.
- Verify the variant BOM against the physical board and the test plan.

## Lifecycle and second source / 生命周期与替代料

- Check lifecycle status (active, NRND, obsolete) before release.
- Identify a second source for critical parts, but verify pinout, timing, and errata; "equivalent" is not a proof.
- Record the date and source of the lifecycle check.
- Avoid single-source connectors, crystals, and magnetics without a plan.
- Keep a last-time-buy and redesign trigger.

## Footprint verification / 封装验证

- Compare the datasheet land pattern with the footprint drawing, including pad size, pitch, and thermal pad.
- Check pin 1 and polarity. A mirrored footprint can pass DRC and still be wrong.
- Verify the courtyard and height for enclosure and assembly.
- Print the footprint at 1:1 and place the real part on it for critical fine-pitch devices.
- Check the paste layer and solder mask expansion with the assembly house.

## Manufacturing outputs / 制造文件

- Gerber/ODB++, drill file, and drill map.
- BOM and pick-and-place/CPL with correct rotation and side.
- Assembly drawing with polarity and pin 1.
- Fabrication notes: stackup, impedance, surface finish, copper weight, solder mask, silkscreen.
- Test specification and fixture description.
- Revision and date on every output. Freeze the release package.

## Incoming inspection and traceability / 来料与追溯

- Record lot/date codes for critical parts.
- Inspect first articles for solderability, placement, and polarity.
- Keep a serial number or unique ID on the board for traceability.
- Retain a golden sample and the release files.

## BOM review checklist / BOM 检查表

- [ ] Every schematic designator appears exactly once in the BOM (or is explicitly DNP).
- [ ] MPN, manufacturer, supplier part, package, and description are present.
- [ ] Footprint matches the datasheet land pattern and the physical part.
- [ ] Variant/DNP population matches the assembly program.
- [ ] Lifecycle status checked and second sources identified.
- [ ] BOM/CPL/Gerber/assembly drawing revisions match.
- [ ] First-article inspection and traceability plan exist.
