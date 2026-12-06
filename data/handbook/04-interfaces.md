# Interfaces and Signal Integrity / 接口与信号完整性

Most interface failures are not protocol bugs; they are electrical margin problems. Check levels, termination,
pull-ups, return paths, and protection.

## I2C / I²C

- Pull-ups are a trade-off: too weak gives slow edges, too strong wastes current and may exceed sink current.
- Estimate the rise time from `t_r ≈ 0.847 × R × C` for a simple RC bus. Keep it within the bus-speed requirement and
  verify with a scope.
- Include bus capacitance from traces, connectors, cables, and every device pin.
- Check the maximum sink current of every device at the chosen pull-up voltage.
- Use a level translator when devices run at different voltages; a simple series resistor is not a translator.
- Avoid long stubs and star wiring. Keep the bus compact and return ground alongside cables.
- If a device can hold SDA low, provide a bus-recovery method (clock pulses or a mux/switch).

## SPI

- Match the clock polarity/phase to the device. Verify the setup/hold margin at the target clock.
- Use a series resistor at the source for fast edges and long traces.
- Keep the clock return path continuous. Do not route SPI across a plane split.
- Use a dedicated chip-select per device; do not rely on a floating CS.
- For long cables, consider differential transceivers rather than raw CMOS.

## UART and RS-485/RS-232

- Verify idle levels and inversion. A UART that idles low will look like a break.
- Add series resistors and ESD protection at exposed connectors.
- For RS-485, use a transceiver with fail-safe biasing and termination at the bus ends. Stub length and data rate are
  related; keep stubs short.
- Provide a common ground or a galvanic isolation barrier. A "two-wire" RS-485 link still needs a reference path.
- For RS-232, respect the ±voltage levels and use a proper transceiver; do not connect TTL directly.

## CAN / CAN FD

- Terminate the bus at both ends with the specified resistance (commonly 120 Ω each). Do not add termination at every
  node.
- Use a split termination with a capacitor to ground when common-mode stability matters.
- Keep the CAN_H/CAN_L pair close, with a continuous return path, and avoid long stubs.
- Add common-mode chokes and TVS protection for harsh environments.
- Verify the transceiver's loop delay and the controller's sample point at the target bit rate.

## USB 2.0 / USB Type-C

- Route D+/D- as a 90 Ω differential pair with a continuous reference plane and matched length. Avoid vias where
  possible; if vias are required, add ground return vias nearby.
- Place ESD protection at the connector with a short ground return.
- For a Type-C sink, use two 5.1 kΩ CC pull-downs (one per CC pin) unless the controller integrates them. For a
  source, use the appropriate Rp value. Do not leave CC floating.
- Protect VBUS and check the connector current rating.
- For USB 2.0, keep the pair away from switching nodes, crystals, and other high-speed signals.
- Verify enumeration, suspend/resume, and hot-plug behavior, not just "it enumerates once".

## Ethernet

- Follow the magnetics and Bob Smith termination recommendation from the PHY vendor.
- Keep the differential pairs matched and referenced; maintain the required isolation gap.
- Use a proper chassis ground strategy; do not create a ground loop through the cable shield.
- Verify link-up, cable-length margin, and EMC with a pre-scan.

## Level shifting and protection / 电平转换与保护

- Use a dedicated level translator for bidirectional open-drain or push-pull buses.
- Check the translator's direction control, enable state, and maximum data rate.
- Add TVS/ESD diodes at connectors, not after long traces.
- Add series resistors for fault current limiting, but verify they do not ruin the edge rate.
- For isolated interfaces, check creepage/clearance and the isolation rating; keep the barrier free of copper.

## Interface review checklist / 接口检查表

- [ ] Every bus has the correct pull-ups/termination and is verified by calculation and scope.
- [ ] Every connector has ESD protection and a defined pinout.
- [ ] Differential pairs have a continuous reference plane and matched length.
- [ ] Voltage levels are compatible at both ends, including at reset.
- [ ] Cable lengths and stubs are within the interface specification.
- [ ] Bus recovery and fault states are defined.
