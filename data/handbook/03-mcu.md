# MCU and Digital Core / 单片机与数字核心

The microcontroller section is where "it should work" most often fails. Check power, reset, boot straps, clock,
debug access, and every pin's default state.

## Power and decoupling / 供电与去耦

- Decouple every supply pin, including VDDA and USB VBUS, with a short return path.
- Check the datasheet for the required bulk capacitance and the maximum allowed ripple.
- Separate analog and digital supplies when the MCU provides separate pins; follow the recommended filter.
- Verify the supply ramp rate and brown-out threshold. A slow ramp can leave the device in an undefined state.
- Do not leave a supply pin unconnected because "the internal regulator handles it"; read the pin description.

## Reset and boot / 复位与启动

- Provide a reset supervisor or RC network as recommended, plus a test point and a manual reset button if serviceable.
- Check boot-strap pins at reset. A pin that floats or is loaded by an external circuit can select the wrong boot mode.
- Add pulldowns/pullups with values that satisfy the datasheet and still allow the intended debug tool to drive the pin.
- Document the programming connector pinout and the required jumper states.

## Clock / 时钟

- Verify crystal load capacitance: `CL = (C1 × C2) / (C1 + C2) + Cstray`. Use the crystal datasheet's `CL`, not a rule
  of thumb.
- Keep crystal traces short, guard them with ground, and avoid routing other signals underneath.
- Check the startup time and the oscillator failure behavior.
- For modules with internal oscillators, verify the required external components and the antenna/RF keepout.

## Debug and test access / 调试与测试

- Bring out SWD/JTAG, UART console, reset, boot mode, and a ground pin on a labeled connector or test pads.
- Add test points for every rail and for critical clocks.
- Make the programming header accessible after assembly; do not place it under a shield or a tall connector.
- If the product is potted or enclosed, provide a factory test fixture and a self-test mode.

## GPIO and interfaces / GPIO 与接口

- Check absolute maximum ratings and 5 V tolerance before connecting an external signal.
- Add series resistors on long or exposed signals to limit edge rate and fault current.
- Use external pullups/pulldowns when the internal ones are too weak or too strong for the bus.
- Check the default state of every pin at reset; a pin that briefly drives an output can damage an external device.
- For open-drain buses, verify the pull-up voltage is present before the bus is driven.

## USB and RF modules / USB 与射频模块

- Follow the module datasheet's keepout, ground, and antenna clearance exactly.
- Route USB differential pairs with a continuous reference plane and matched length; keep them away from switching
  supplies and crystals.
- Place ESD protection at the connector, not at the MCU.
- Check the module's peak current during transmit and size the regulator and bulk capacitance accordingly.

## Firmware boundary / 固件边界

Hardware must define safe defaults: pull-downs on enables, pull-ups on active-low faults, and a watchdog that is
enabled by default. Firmware should be able to identify the board revision and read a unique ID. If a pin is shared
between boot and runtime, document the conflict and test both modes.

## MCU review checklist / 单片机检查表

- [ ] Every supply pin decoupled and connected.
- [ ] Reset, boot, and debug pins have defined states.
- [ ] Clock circuit matches the crystal/module datasheet.
- [ ] Every external connector has ESD and current limiting.
- [ ] RF keepout and antenna clearance verified.
- [ ] Reset/default states cannot energize a load unintentionally.
- [ ] Firmware can read board revision and unique ID.
