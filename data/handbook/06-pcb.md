# PCB Layout and Design Rules / PCB 布局与设计规则

A schematic defines intent; the PCB defines whether the intent survives physics. Set the stackup and rules before
routing, and verify the rules themselves.

## Stackup and impedance / 叠层与阻抗

- Choose the layer count from the routing density, impedance requirements, and EMC needs, not from habit.
- Keep a continuous reference plane adjacent to every high-speed signal layer.
- For controlled impedance, get the actual stackup and dielectric constants from the fabricator. Do not trust a
  generic calculator without the real stackup.
- Keep the return path continuous. A signal that changes reference layers needs a return via or a stitching capacitor.
- Avoid routing high-speed signals across plane splits or under connectors with discontinuous ground.

## Trace width and current / 线宽与载流

- Use a verified IPC-2221/IPC-2152 calculator or the fabricator's guidance for current, copper weight, temperature
  rise, and layer.
- Remember that vias, connectors, and fuses may be the real current limit, not the trace.
- Add thermal relief or direct copper for high-current pads; check solderability and assembly.
- For power planes, check the plane's current density and the return path, not just the trace width.

## Clearance and creepage / 间距与爬电

- Clearance is the shortest air path; creepage is the path along an insulating surface. They are different rules.
- For mains, battery, or high-voltage circuits, use the applicable safety standard (for example IEC 62368 or
  IEC 61010) and the pollution degree/material group assumptions.
- Do not assume a generic 0.2 mm clearance is safe for a high-voltage design. Calculate it.
- Keep slots and cutouts in mind: a slot can increase creepage but may weaken the board or create an antenna.

## Vias and thermal / 过孔与散热

- Check via current rating and use multiple vias for high-current or thermal paths.
- Place thermal vias under exposed pads and connect them to a copper area; follow the datasheet's via pattern.
- Avoid placing vias in the middle of a fine-pitch pad. Use via-in-pad only when the assembly process supports it.
- For hot components, provide copper area and airflow; verify the thermal rise in the enclosure.

## Placement and decoupling / 布局与去耦

- Place decoupling capacitors between the power pin and the ground plane with the smallest possible loop.
- Place connectors at the board edge with strain relief and ESD protection nearby.
- Keep crystals, oscillators, and switching regulators away from sensitive analog and RF circuits.
- Follow the module's keepout and antenna clearance exactly. Copper, batteries, and enclosures detune antennas.
- Group interfaces by function and keep return paths short.

## Differential pairs and high speed / 差分对与高速信号

- Route pairs with constant spacing and a continuous reference plane.
- Match length within the interface requirement; do not add unnecessary serpentine.
- Minimize vias and layer changes. If unavoidable, add ground return vias.
- Keep other signals away from the pair; crosstalk and reference-plane noise reduce margin.
- Verify the impedance with a field solver and the fabricator's stackup.

## DFM and assembly / 可制造性与装配

- Use the fabricator's minimum trace/space, drill, annular ring, and solder-mask rules.
- Add fiducials for assembly, especially for fine-pitch parts.
- Provide pin-1 and polarity markings on silkscreen and in the assembly drawing.
- Check the courtyard and placement collision for every component.
- Panelize with proper spacing and breakaway tabs; consider depaneling stress.
- Verify the BOM, CPL, Gerber, drill, and assembly drawing all refer to the same revision.

## DRC / 设计规则检查

DRC is only as good as the rules. For each rule, know why it exists:

- **Track width**: current, impedance, or manufacturability.
- **Clearance**: voltage, contamination, or process.
- **Isolated copper**: potential shorts, antenna effects, or assembly issues.
- **Unconnected pins**: intentional no-connect vs missed connection.
- **Silkscreen over pad**: assembly readability and solderability.

Run DRC after every significant change. An incomplete DRC result is not a pass. If the tool cannot check a rule,
record it as unverified and review it manually.

## Review checklist / 检查表

- [ ] Stackup and impedance verified with the fabricator.
- [ ] Every high-speed signal has a continuous reference plane.
- [ ] Current-carrying traces and vias are sized and verified.
- [ ] Clearance/creepage match the applicable safety standard.
- [ ] Thermal paths and via patterns follow the datasheet.
- [ ] Antenna/RF keepout is respected.
- [ ] DRC rules are intentional and the result is complete.
- [ ] BOM/CPL/Gerber/drawing revisions match.
