# Testing, Safety and Bring-up / 测试、安全与上电调试

A design is not finished when it powers up. It is finished when it has been tested against its requirements, its
failure modes, and its manufacturing process.

## Safe bring-up / 安全上电

1. Inspect the bare board for shorts, especially on power rails.
2. Populate the power section first, or use a current-limited supply set below the expected idle current.
3. Verify each rail unloaded, then add loads one at a time.
4. Check polarity, ripple, thermal rise, and reset/boot signals.
5. Do not populate expensive or sensitive parts until the rails and reset are correct.
6. Record measurements and test conditions.

A current-limited supply and a thermal camera (or a finger test with caution) catch many assembly defects before they
become expensive. Never work on a live high-voltage board without the proper isolation and safety procedure.

## Test access / 测试点

- Provide test points for every rail, ground, reset, boot, and critical clock.
- Bring out debug interfaces (SWD/JTAG, UART) and a way to recover a bricked device.
- Label test points on the silkscreen and in the test procedure.
- Place test points where a probe can reach them after assembly; avoid tall components and shields.
- Add a factory self-test mode that exercises interfaces and reports pass/fail.

## Functional test / 功能测试

Test at the boundaries, not just at nominal:

- Minimum and maximum input voltage.
- Maximum load and transient load.
- Temperature extremes (or a justified subset).
- Interface timing and error handling.
- Sensor accuracy against a reference.
- Power consumption in every mode.
- Recovery from brown-out, reset, and communication faults.

For each test, define the pass criterion and the measurement method. "Looks good" is not a criterion.

## EMC and signal integrity / EMC 与信号完整性

- Pre-scan radiated and conducted emissions early; fixing a layout after certification is expensive.
- Check cables and connectors as antennas; common-mode chokes and proper grounding help.
- Verify ESD at every user-accessible connector.
- Test with the final enclosure and cable set; they change the result.
- Keep a spectrum analyzer or a near-field probe on the bench for troubleshooting.

## Safety / 安全

- Determine the applicable safety standard and the required creepage/clearance, insulation, and fusing.
- Keep high-voltage and mains sections physically separated and clearly marked.
- Use fuses, PTCs, or current limiting appropriate to the fault current.
- For battery systems, provide overcharge, overdischarge, overcurrent, short-circuit, and thermal protection.
- Provide a discharge path for large capacitors and label the hazard.
- Consider single-fault conditions: what happens if a component fails short or open?

## Environmental and compliance / 环境与合规

- Verify RoHS/REACH and conflict-minerals requirements with the BOM.
- For wireless products, check the module certification and the antenna/keepout rules.
- For medical, automotive, or industrial products, follow the relevant standards and validation plan.
- Keep the declaration of conformity and test reports with the release package.

## Failure analysis / 失效分析

When a board fails, preserve the evidence:

- Record the test conditions and the exact failure symptom.
- Check for shorts, missing parts, wrong polarity, and solder defects first.
- Measure the supply current and rail voltages before replacing parts.
- Use a thermal camera, scope, and X-ray/CT if available.
- Compare a failing board with a known-good board.
- Feed the root cause back into the design rules, BOM, or test plan.

## Release checklist / 发布检查表

- [ ] Bring-up and functional test results recorded.
- [ ] ESD/EMC pre-scan and safety review completed.
- [ ] Manufacturing test and fixture validated.
- [ ] BOM lifecycle and second sources checked.
- [ ] Release files, revision, and test reports archived.
- [ ] Known limitations and unverified items documented.
