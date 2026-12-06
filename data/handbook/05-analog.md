# Analog and Sensors / 模拟与传感器

Analog performance is limited by the whole signal chain: source impedance, reference, ADC, layout, and return path.
Check each block, then verify at the system level.

## ADC inputs / ADC 输入

- The ADC samples a small capacitor. The source must settle within the sampling time.
- Estimate the required source impedance from the datasheet's sampling capacitor and acquisition time. A high source
  impedance needs a buffer or a longer sampling time.
- Add an RC filter close to the ADC input to limit noise and charge injection. Choose R low enough for settling.
- Check the input range and absolute maximum ratings. Protect inputs that can be exposed to the outside world.
- Use a reference with the required initial accuracy and temperature drift. A ratiometric measurement can cancel
  reference drift when the sensor and ADC share the same supply.

## Voltage references and noise / 基准与噪声

- Separate the reference from noisy digital supplies. Use a quiet ground return and a local bypass.
- Check the reference output current capability and load regulation.
- For low-frequency measurements, average in firmware and use a stable reference; for high-speed measurements, pay
  attention to clock jitter and input bandwidth.
- Do not assume a "quiet" rail is quiet. Measure it with a scope and a spectrum analyzer if possible.

## Op-amps and filters / 运放与滤波器

- Check input common-mode range, output swing, gain-bandwidth, slew rate, and capacitive load stability.
- For a non-inverting amplifier, the feedback network sets gain and also adds noise gain.
- Keep feedback traces short and away from output loads. Guard high-impedance nodes.
- For active filters, verify component tolerance and the effect on cutoff frequency and Q.
- Use a rail-to-rail op-amp only when its input/output range matches the signal; "rail-to-rail" has caveats.

## Current sensing / 电流检测

- Use a Kelvin connection at the shunt to avoid trace resistance errors.
- Choose a shunt value that gives enough signal at the minimum current without excessive loss at the maximum.
- Use a differential amplifier or a dedicated current-sense amplifier with the correct common-mode range.
- Filter the output, but keep the filter time constant compatible with the control loop.
- Verify the measurement at zero current and at full load; offset and gain errors matter.

## Temperature and bridge sensors / 温度与桥式传感器

- For an NTC, account for self-heating and the beta tolerance. A series resistor linearizes the response only over a
  limited range.
- For a Wheatstone bridge, check excitation, common-mode voltage, and the amplifier's input range.
- Mount temperature sensors where they see the real thermal environment, not next to a hot regulator.
- For humidity sensors, follow the manufacturer's handling and rehydration instructions; contamination changes the
  reading.

## Layout for analog / 模拟布局

- Keep analog traces short and away from switching nodes, clocks, and high-current loops.
- Use a continuous ground plane under analog signals. Do not route analog signals across a digital return discontinuity.
- Place bypass capacitors with a short loop to the ground plane.
- Guard high-impedance nodes with ground; clean flux residue can create leakage paths.
- Separate analog and digital grounds only when the datasheet or the system requires it, and join them at a defined
  point.

## Verification / 验证

- Measure offset, gain, noise, and drift over temperature, not just at room temperature.
- Inject known signals at the connector and measure at the ADC, including the effect of cables and protection.
- Check the sensor's datasheet for the required startup time and configuration sequence.
- Compare the measured value against an independent reference instrument.

## Analog review checklist / 模拟检查表

- [ ] Source impedance and ADC sampling time are compatible.
- [ ] Reference accuracy, drift, and load regulation are adequate.
- [ ] Inputs are protected against overvoltage and ESD.
- [ ] Analog return path is continuous and quiet.
- [ ] Shunt/Kelvin connections and amplifier common-mode range are verified.
- [ ] The design is tested over temperature and with real cables/sensors.
