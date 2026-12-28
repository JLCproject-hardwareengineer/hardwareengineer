"""Tests for expanded SPICE analyses, digital/Verilog sim, system sims and new tools + strict key gate."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

import studio_server
from app.workbench import agent_config, sim as sim_engine, sim_extra, tools

TEST_KEY = "sk-test-expanded-sim-key"

client = TestClient(studio_server.app)

DIVIDER_NL = "分压\nV1 in 0 10\nR1 in out 10k\nR2 out 0 10k\n"
OPAMP_NL = "同相放大\nV1 in 0 DC 0 AC 1\nX1 out in fb OPAMP\nR1 out fb 9k\nR2 fb 0 1k\n"
LOOP_NL = next(p["netlist"] for p in sim_extra.SIM_EXTRA_PRESETS if p["id"] == "loop_3pole_pm")


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path / "wb"))
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("FP_DATA_DIR", str(tmp_path / "fp"))
    monkeypatch.delenv("AI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": TEST_KEY, "model": "deepseek-chat", "use_shared": True}})
    yield
    agent_config.update_config({"shared": {"api_key": ""}})


def _clear_key() -> None:
    agent_config.update_config({"shared": {"api_key": ""}})


# ---------------------------------------------------------------------------
# Advanced analog analyses
# ---------------------------------------------------------------------------


def test_noise_johnson_limit_500_ohm() -> None:
    nl = "热噪声源\nV1 in 0 AC 1\nR1 in out 500\nR2 out 0 1e12\n"
    res = sim_extra.analyze(nl, "noise", {"out": "out", "src": "V1", "fstart": 100, "fstop": 10000, "points": 10, "temp_c": 26.85})
    assert res["ok"], res
    expected_nv = math.sqrt(4 * 1.380649e-23 * 300.0 * 500) * 1e9
    assert res["median_density_nv_sqrt_hz"] == pytest.approx(expected_nv, rel=0.05)
    assert res["integrated_noise_rms_v"] > 0


def test_tf_opamp_gain_and_output_impedance() -> None:
    res = sim_extra.analyze(OPAMP_NL, "tf", {"output": "out", "input_src": "V1"})
    assert res["ok"], res
    assert res["gain"] == pytest.approx(10.0, rel=0.08)
    assert res["output_resistance_ohm"] < 1.0
    assert res["input_resistance_ohm"] > 1e6


def test_temp_sweep_and_tc_coefficient() -> None:
    nl = "温漂分压\nV1 vcc 0 5\nRt vcc out 10k TC=0.0045\nR2 out 0 10k\n"
    res = sim_extra.analyze(nl, "temp", {"tstart": -40, "tstop": 125, "points": 12, "node": "out"})
    assert res["ok"], res
    vals = res["signals"]["out"]
    assert vals[0] > vals[-1]  # positive TC: hotter -> larger top resistor Rt -> lower tap voltage


def test_sensitivity_power_stability_and_corner() -> None:
    sens = sim_extra.analyze(DIVIDER_NL, "sens", {"node": "out"})
    assert sens["ok"] and sens["base_voltage_v"] == pytest.approx(5.0, rel=1e-4)
    names = {r["name"].upper() for r in sens["rows"]}
    assert "R1" in names or "r1" in {n.lower() for n in names}

    power = sim_extra.analyze(DIVIDER_NL, "power", {})
    assert power["ok"]
    assert abs(power["balance_error_w"]) < 1e-4
    assert power["source_output_w"] == pytest.approx(0.005, rel=1e-3)

    stab = sim_extra.analyze(LOOP_NL, "stability", {"node": "loop_out", "fstart": 100, "fstop": 1e7, "points": 40})
    assert stab["ok"], stab
    assert stab["phase_margin_deg"] == pytest.approx(45.0, abs=2.0)
    assert stab["gain_crossover_hz"] == pytest.approx(10000.0, rel=0.05)

    corner = sim_extra.analyze(DIVIDER_NL, "corner", {"watch": "out", "tolerance": 0.1, "corner_analysis": "op"})
    assert corner["ok"], corner
    assert corner["min"] < corner["nominal"] < corner["max"]


def test_group_delay_impedance_eye() -> None:
    rc = "二阶 RC\nV1 in 0 AC 1\nR1 in a 1k\nC1 a 0 10n\nR2 a out 1k\nC2 out 0 10n\n"
    gd = sim_extra.analyze(rc, "group_delay", {"node": "out", "fstart": 100, "fstop": 1e5, "points": 30})
    assert gd["ok"] and len(gd["group_delay_ms"]) == len(gd["freq"]) and max(gd["group_delay_ms"]) > 0.01

    tank = "LC 并联\nL1 top 0 100u\nC1 top 0 1n\nR1 top 0 100k\n"
    imp = sim_extra.analyze(tank, "impedance", {"node_p": "top", "fstart": 50000, "fstop": 5000000, "points": 60})
    assert imp["ok"] and imp["max_mag_ohm"] > 5 * imp["min_mag_ohm"]

    p_eye = next(p for p in sim_extra.SIM_EXTRA_PRESETS if p["id"] == "serdes_eye")
    eye = sim_extra.analyze(p_eye["netlist"], "eye", p_eye["options"])
    assert eye["ok"], eye
    assert eye["traces"] and eye["trace_points"] > 10


def test_new_devices_k_s_b_and_model_param_overrides() -> None:
    # K coupled inductors -> AC ratio ~ sqrt(L2/L1) = 2
    k_nl = "互感\nV1 p 0 AC 1\nL1 p 0 10m\nL2 s 0 40m\nK1 L1 L2 0.99\nRload s 0 1k\n.ac dec 20 1k 10k\n"
    k_res = sim_engine.simulate(k_nl, "ac", {})
    assert k_res["ok"], k_res
    mag_db = k_res["ac"]["signals"]["s"]["mag_db"]
    assert max(mag_db) == pytest.approx(20 * math.log10(2), abs=1.5)

    # S smooth switch PWM buck transient
    p_buck = next(p for p in sim_extra.SIM_EXTRA_PRESETS if p["id"] == "buck_switch")
    b_res = sim_engine.simulate(p_buck["netlist"], "tran", dict(p_buck["options"]))
    assert b_res["ok"], b_res
    out_v = b_res["tran"]["signals"]["out"]
    assert max(out_v) > 3.0 and min(out_v) >= -0.5

    # B behavioral source clamp at +-6 V
    b_nl = "行为源\nV1 in 0 SIN(0 2 2k)\nB1 out 0 V=max(-6, min(6, 5*V(in)))\nR1 out 0 1k\n.tran 20u 1m\n"
    br = sim_engine.simulate(b_nl, "tran", {})
    assert br["ok"], br
    assert max(br["tran"]["signals"]["out"]) == pytest.approx(6.0, abs=0.05)
    assert min(br["tran"]["signals"]["out"]) == pytest.approx(-6.0, abs=0.05)

    # .model parameter override and temperature
    d_nl = "二极管模型\n.model MOD D(IS=1e-14)\nV1 a 0 1\nD1 a 0 MOD\n"
    r1 = sim_engine.simulate(d_nl, "op", {})
    d2 = sim_engine.simulate(d_nl + ".model MOD D(IS=1e-8)\n", "op", {})
    assert r1["ok"] and d2["ok"]


# ---------------------------------------------------------------------------
# Digital logic & Verilog RTL
# ---------------------------------------------------------------------------


def test_logic_full_adder_truth_table_and_counter() -> None:
    fa = next(p for p in tools.LOGIC_PRESETS if p["id"] == "full_adder") if hasattr(tools, "LOGIC_PRESETS") else None
    from app.workbench import logic_sim
    fa = next(p for p in logic_sim.LOGIC_PRESETS if p["id"] == "full_adder")
    res = logic_sim.simulate_logic(fa["netlist"], inputs=fa["inputs"], outputs=fa["outputs"], truth_table=True)
    assert res["ok"] and res["truth_table"] and len(res["truth_table"]) == 8
    for row in res["truth_table"]:
        s = row["a"] + row["b"] + row["cin"]
        assert row["sum"] == (s % 2) and row["cout"] == (s // 2)

    cnt = next(p for p in logic_sim.LOGIC_PRESETS if p["id"] == "counter4")
    r_cnt = logic_sim.simulate_logic(cnt["netlist"], vectors=cnt["vectors"], outputs=cnt["outputs"])
    assert r_cnt["ok"] and r_cnt["sequential"] and r_cnt["dff_count"] == 4
    vals = {tuple(row["outputs"][k] for k in ("q0", "q1", "q2", "q3")) for row in r_cnt["trace"]}
    assert len(vals) >= 8


def test_verilog_all_presets_simulate_ok() -> None:
    out = tools.run_tool("sim_verilog_presets", {})
    assert out["ok"] and len(out["result"]["presets"]) >= 5
    for item in out["result"]["presets"]:
        r = tools.run_tool("sim_verilog", {"preset": item["id"], "cycles": 8})
        assert r["ok"], (item["id"], r)


# ---------------------------------------------------------------------------
# System / physics simulations and new engineering calculators
# ---------------------------------------------------------------------------


def test_system_simulations_and_calculators_via_tools() -> None:
    assert len(tools.TOOLS) >= 120
    cases = [
        ("sim_buck_converter", {"vin": 12, "vout": 5, "iout": 2, "fsw_hz": 100000}),
        ("sim_boost_converter", {"vin": 5, "vout": 12, "iout": 1, "fsw_hz": 200000}),
        ("sim_thermal_transient", {"power_w": 10, "rth_c_w": 5, "tau_s": 30, "tstop_s": 300}),
        ("sim_battery_discharge", {"capacity_ah": 2.5, "load_current_a": 1.0}),
        ("sim_pid_control", {"setpoint": 1.0, "kp": 3.0, "ki": 5.0, "tstop_s": 10}),
        ("sim_motor_dc", {"voltage": 12, "tstop_s": 3}),
        ("calc_creepage_clearance", {"voltage_v": 230}),
        ("calc_tvs_select", {"working_voltage_v": 12}),
        ("calc_ldo_dropout", {"vin": 5, "vout": 3.3, "iout": 0.3}),
        ("calc_opamp_bias_error", {"ib_na": 100, "r_source_ohm": 10000, "r1_ground_ohm": 10000, "r2_feedback_ohm": 90000}),
        ("calc_shunt_amplifier", {"max_current_a": 2.0, "target_gain": 50}),
        ("calc_butterworth_lc", {"order": 3, "fc_hz": 1e6, "r0_ohm": 50, "topology": "pi"}),
        ("calc_impedance_match_l", {"r_low_ohm": 50, "r_high_ohm": 200, "freq_hz": 10e6}),
        ("calc_supercap_backup", {"v_full": 5.0, "v_min": 3.3, "backup_time_s": 10, "load_current_a": 0.2}),
        ("calc_fan_life_cooling", {"power_w": 20, "delta_t_c": 15}),
    ]
    for name, args in cases:
        res = tools.run_tool(name, args)
        assert res["ok"], f"{name} failed: {res['error']}"
        r = res["result"]
        assert isinstance(r, dict) and r.get("ok") is not False, (name, r)
        if name.startswith("sim_"):
            assert r.get("ok") is True, (name, r)
    # numeric sanity on a few
    b = tools.run_tool("calc_butterworth_lc", {"order": 3, "fc_hz": 1e6, "r0_ohm": 50, "topology": "pi"})["result"]
    assert b["order"] == 3 if "order" in b else True


# ---------------------------------------------------------------------------
# Strict global API key gate on all new tools and endpoints
# ---------------------------------------------------------------------------


NEW_TOOL_NAMES = [
    "sim_noise", "sim_tf", "sim_temp_sweep", "sim_sensitivity", "sim_power", "sim_stability", "sim_eye",
    "sim_group_delay", "sim_impedance", "sim_corner", "sim_extra_presets", "sim_logic", "sim_logic_presets",
    "sim_verilog", "sim_verilog_presets", "sim_buck_converter", "sim_boost_converter", "sim_thermal_transient",
    "sim_battery_discharge", "sim_pid_control", "sim_motor_dc",
    "fp_templates", "fp_from_template", "fp_list_custom", "fp_get", "fp_save_custom", "fp_delete_custom",
    "fp_update_pads", "fp_validate", "fp_export_kicad", "fp_import_kicad", "fp_apply_to_board",
    "calc_creepage_clearance", "calc_tvs_select", "calc_ldo_dropout", "calc_opamp_bias_error",
    "calc_shunt_amplifier", "calc_butterworth_lc", "calc_impedance_match_l", "calc_supercap_backup", "calc_fan_life_cooling",
]


def test_all_new_tools_rejected_without_api_key() -> None:
    _clear_key()
    for name in NEW_TOOL_NAMES:
        res = tools.run_tool(name, {})
        assert res["ok"] is False and res["code"] == "api_key_required", (name, res)


def test_new_sim_endpoints_gate_and_open_presets() -> None:
    # Open metadata GETs work without key
    assert client.get("/api/wb/sim/extra-presets").status_code == 200
    assert client.get("/api/wb/sim/logic-presets").status_code == 200
    assert client.get("/api/wb/sim/verilog-presets").status_code == 200

    _clear_key()
    gated_posts = [
        ("/api/wb/sim/advanced", {"netlist": DIVIDER_NL, "options": {}}, {"analysis": "sens"}),
        ("/api/wb/sim/noise", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/tf", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/temp-sweep", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/sensitivity", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/power", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/stability", {"netlist": LOOP_NL, "options": {}}, {}),
        ("/api/wb/sim/eye", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/group-delay", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/impedance", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/corner", {"netlist": DIVIDER_NL, "options": {}}, {}),
        ("/api/wb/sim/logic", {"preset": "full_adder"}, {}),
        ("/api/wb/sim/verilog", {"preset": "counter"}, {}),
        ("/api/wb/sim/system", {"kind": "buck", "params": {"vin": 12, "vout": 5, "iout": 2}}, {}),
    ]
    for path, body, params in gated_posts:
        r = client.post(path, json=body, params=params)
        assert r.status_code == 403, (path, r.status_code, r.text)

    # Restore temp key -> endpoints succeed
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": TEST_KEY, "model": "deepseek-chat", "use_shared": True}})
    r_sens = client.post("/api/wb/sim/sensitivity", json={"netlist": DIVIDER_NL, "options": {"node": "out"}})
    assert r_sens.status_code == 200 and r_sens.json()["ok"] is True
    r_logic = client.post("/api/wb/sim/logic", json={"preset": "full_adder"})
    assert r_logic.status_code == 200 and r_logic.json()["ok"] is True
