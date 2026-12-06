# Power Architecture / 电源架构

Power problems are the most common cause of "the board works on the bench but fails in the field". Start with a
power budget and a protection strategy, then choose conversion stages.

## Power budget / 功率预算

For every rail, list each load with typical and maximum current. Add margin for transients. A practical starting
point is 30–50% headroom on the conversion stage and 2× headroom on connectors and fuses. Include quiescent current
for battery products; a 1 mA standby load drains a 1000 mAh battery in about six weeks.

Estimate conversion loss. An LDO dissipates `(Vin - Vout) × Iload`. A buck converter has switching and inductor
losses but much higher efficiency when the drop is large. Check the thermal rise, not just the datasheet efficiency
at one operating point.

## Protection / 保护

- **Fuse or PTC** on the input, sized above maximum operating current and below the wiring/connector rating.
- **Reverse-polarity protection**: ideal-diode controller, P-channel MOSFET, or a diode when loss is acceptable.
- **TVS** on external connectors and long cables; choose a standoff voltage above the maximum normal input.
- **Inrush limiting** for large bulk capacitance or hot-plug connectors.
- **ESD** at every user-accessible connector, close to the connector and with a short return path.
- **Overvoltage/undervoltage** monitoring when the load is expensive or safety-related.

Protection components must survive the fault energy. Check surge, clamp voltage, and coordination with the fuse.

## LDO vs switching regulator / 线性与开关稳压

Use an LDO when the input-to-output difference is small, the current is low, or noise matters. Use a buck when the
drop or current would make an LDO too hot. Use a boost when the output must be above the input, and a buck-boost
when the input can cross the output.

For switching regulators, follow the layout guidance: input capacitor loop as small as possible, feedback trace away
from the switch node, inductor and output capacitor close, and a solid ground return. A good schematic with a bad
layout can radiate and oscillate.

## Decoupling / 去耦

- Place a small ceramic capacitor (commonly 100 nF) near every power pin, with a short via to the ground plane.
- Add bulk capacitance per rail and per board area. Estimate `C = I × Δt / ΔV` for transient demands.
- Use multiple values only when each has a clear impedance role; paralleling random values can create anti-resonance.
- Check the capacitor voltage derating and DC-bias loss. A 10 µF 6.3 V X5R capacitor may lose most of its capacitance
  at 5 V.
- For analog and RF supplies, add ferrite beads or RC/LC filters and keep the quiet return separate until a defined
  star point.

## Grounding and return paths / 接地与回流

Current returns through the path of least impedance, not the path drawn on the schematic. At high frequency, the
return current flows under the signal trace. Do not split the ground plane under a signal unless the signal is
intentionally isolated. For mixed-signal boards, partition analog and digital regions and join them at one controlled
point; do not create long detours.

Use a ground plane on the layer adjacent to high-speed routing. Avoid slots and plane cuts that force return current
to detour. For connectors, provide multiple ground pins and stitch them to the plane.

## Battery systems / 电池系统

- Use a protection IC or protected pack for overcharge, overdischarge, overcurrent, and short circuit.
- Add a temperature sensor (NTC) and charge termination logic.
- Verify charging profile, input current limit, and thermal rise inside the enclosure.
- Provide a fuel gauge or voltage monitor with enough accuracy for the user experience.
- Consider shipping/storage mode and reverse-current blocking.
- Test with a real battery simulator and with a real cell at low and high temperature.

## Sequencing / 时序

Some devices require core before I/O, or a specific reset order. Check each datasheet. If sequencing is required,
use a power-good signal, a sequencer, or firmware-controlled enables with pull-downs so the default state is safe.
Document the sequence and verify it with an oscilloscope at bring-up.

## Bring-up / 上电调试

Start with a current-limited supply set below the expected idle current. Check each rail unloaded, then loaded. Verify
polarity, ripple, and thermal rise. Do not populate expensive or sensitive parts until the rails are correct. Record
the measured values; "it powers up" is not a measurement.
