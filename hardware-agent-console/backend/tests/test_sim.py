"""Tests for the SPICE-like circuit simulation engine (app.workbench.sim)."""

from __future__ import annotations

import math

import pytest

from app.workbench import reasoning, sim, tools


@pytest.fixture(autouse=True)
def _sim_api_key(tmp_path, monkeypatch):
    """Strict gate: tools and /api/wb/sim/* require a configured API key."""
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    from app.workbench import agent_config
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": "sk-test-sim-key", "model": "deepseek-chat", "use_shared": True}})


def _sim(netlist: str, analysis: str | None = None, options: dict | None = None) -> dict:
    res = sim.simulate(netlist, analysis, options or {})
    assert res["ok"], res.get("errors")
    return res


def test_parse_value_suffixes():
    assert sim.parse_value("4k7") == pytest.approx(4700)
    assert sim.parse_value("100nF") == pytest.approx(100e-9)
    assert sim.parse_value("1M") == pytest.approx(1e6)
    assert sim.parse_value("1m") == pytest.approx(1e-3)
    assert sim.parse_value("2.2u") == pytest.approx(2.2e-6)
    assert sim.parse_value("1meg") == pytest.approx(1e6)
    assert sim.parse_value("10") == pytest.approx(10)
    assert sim.parse_value("1R5") == pytest.approx(1.5)
    with pytest.raises(ValueError):
        sim.parse_value("abc")


def test_parse_netlist_reports_errors_and_warnings():
    net = sim.parse_netlist("R1 in 0 1k\nC1 out 0 100n\n.bogus 1 2\nD1 a\n")
    assert net.nodes == ["in", "out"]
    assert len(net.elements) == 2
    assert any("第 4 行" in e for e in net.errors)
    assert any(".bogus" in w for w in net.warnings)
    empty = sim.parse_netlist("")
    assert empty.errors


def test_operating_point_voltage_divider():
    res = _sim("V1 in 0 10\nR1 in out 1k\nR2 out 0 1k\n.op")
    assert res["analysis"] == "op"
    assert res["op"]["nodes"]["out"] == pytest.approx(5.0, abs=1e-6)
    assert res["op"]["nodes"]["in"] == pytest.approx(10.0)
    # 10V across 2k -> 5mA; source branch current is negative when sourcing
    assert res["op"]["branches"]["I(V1)"] == pytest.approx(-0.005, rel=1e-3)


def test_led_series_resistor():
    res = _sim("V1 in 0 5\nR1 in a 150\nD1 a 0 LED\n.op")
    led = next(d for d in res["op"]["devices"] if d["name"] == "D1")
    assert 1.85 < led["voltage"] < 2.05
    assert 0.018 < led["current"] < 0.022
    assert led["on"] is True
    # KVL: 5 = I*150 + Vled
    assert led["current"] * 150 + led["voltage"] == pytest.approx(5.0, rel=1e-3)


def test_rc_low_pass_ac_cutoff():
    res = _sim("V1 in 0 AC 1\nR1 in out 1k\nC1 out 0 100n\n.ac dec 20 1 1meg")
    m = res["ac"]["metrics"]["out"]
    expected = 1.0 / (2 * math.pi * 1000 * 100e-9)
    assert m["cutoff_high_hz"] == pytest.approx(expected, rel=0.02)
    assert m["bandwidth_hz"] == pytest.approx(expected, rel=0.02)
    assert m["peak_db"] == pytest.approx(0.0, abs=0.05)
    assert -50 < m["phase_at_cutoff_deg"] < -40
    assert len(res["ac"]["freq"]) == len(res["ac"]["signals"]["out"]["mag_db"])


def test_rc_transient_charge():
    res = _sim("V1 in 0 PULSE(0 5 0 1n 1n 1m 2m)\nR1 in out 1k\nC1 out 0 100n\n.tran 10u 0.5m")
    tr = res["tran"]
    assert len(tr["t"]) == len(tr["signals"]["out"]) == len(tr["signals"]["in"])
    # at t = tau = 100us the capacitor is at 5*(1-1/e) = 3.16V
    idx = min(range(len(tr["t"])), key=lambda i: abs(tr["t"][i] - 1e-4))
    assert tr["signals"]["out"][idx] == pytest.approx(5 * (1 - math.exp(-1)), rel=0.02)
    m = tr["metrics"]["out"]
    assert m["max"] == pytest.approx(5.0, rel=0.01)
    assert m["min"] == pytest.approx(0.0, abs=1e-6)
    assert m["rise_time_s"] > 0


def test_transient_respects_max_record_option():
    res = _sim("V1 in 0 SIN(0 5 1k)\nR1 in out 1k\nC1 out 0 100n\n.tran 10u 5m", options={"max_record": 80})
    tr = res["tran"]
    assert len(tr["t"]) <= 85
    assert len(tr["signals"]["out"]) == len(tr["t"])
    assert tr["metrics"]["out"]["frequency_hz"] == pytest.approx(1000, rel=0.05)


def test_bjt_common_emitter_operating_point_and_transient():
    op_net = (
        "VCC vcc 0 12\nR1 vcc b 47k\nR2 b 0 10k\nRC vcc c 4.7k\nRE e 0 1k\nQ1 c b e NPN\n.op"
    )
    res = _sim(op_net)
    q = next(d for d in res["op"]["devices"] if d["name"] == "Q1")
    assert q["region"] == "放大"
    assert q["vbe"] == pytest.approx(0.66, abs=0.04)
    assert q["beta"] == pytest.approx(100, rel=0.05)
    assert q["ic"] == pytest.approx(q["ib"] * 100, rel=0.05)

    amp = (
        "VCC vcc 0 12\nV1 in 0 SIN(0 10m 1k)\nC1 in b 10u\nR1 vcc b 47k\nR2 b 0 10k\n"
        "RC vcc c 4.7k\nRE e 0 1k\nCE e 0 100u\nQ1 c b e NPN\n.tran 20u 4m"
    )
    tr = _sim(amp)["tran"]["metrics"]["c"]
    assert tr["max"] - tr["min"] > 2.0  # clearly amplified collector swing


def test_pnp_and_pmos_devices():
    pnp = _sim("VCC vcc 0 5\nR1 vcc b 20k\nR2 b 0 47k\nRE vcc e 1k\nRC c 0 1k\nQ1 c b e PNP\n.op")
    q = next(d for d in pnp["op"]["devices"] if d["name"] == "Q1")
    assert q["region"] == "放大"
    assert q["ic"] < 0  # PNP collector current flows out of the collector terminal
    assert q["vbe"] == pytest.approx(0.65, abs=0.05)

    pmos = _sim("VDD vdd 0 5\nV1 g 0 0\nRD d 0 100\nM1 d g vdd PMOS\n.op")
    m = next(d for d in pmos["op"]["devices"] if d["name"] == "M1")
    assert m["region"] in ("线性区", "饱和区")
    assert m["id"] == pytest.approx(-0.048, rel=0.1)


def test_bridge_rectifier_and_zener():
    bridge = (
        "V1 a b SIN(0 12 50)\nD1 a p D\nD2 b p D\nD3 n a D\nD4 n b D\nRL p n 1k\n.tran 100u 20m"
    )
    res = _sim(bridge)
    tr = res["tran"]
    p, n = tr["signals"]["p"], tr["signals"]["n"]
    vout = [a - b for a, b in zip(p, n)]
    assert max(vout) == pytest.approx(12 - 2 * 0.7, abs=0.5)
    assert min(vout) == pytest.approx(0.0, abs=0.05)

    zener = _sim("V1 in 0 12\nR1 in out 1k\nD1 0 out ZENER5V1\n.op")
    assert zener["op"]["nodes"]["out"] == pytest.approx(5.1, abs=0.25)


def test_dc_sweep_and_mos_inverter():
    led = _sim("V1 in 0 0\nR1 in out 1k\nD1 out 0 LED\n.dc V1 0 5 0.1")
    dc = led["dc"]
    assert dc["source"] == "V1"
    assert len(dc["sweep"]) == 51
    assert dc["metrics"]["out"]["start"] == pytest.approx(0.0, abs=1e-6)
    assert dc["metrics"]["out"]["end"] > 1.5
    assert "midpoint_at" in dc["metrics"]["out"]

    inv = _sim("VDD vdd 0 5\nV1 in 0 0\nRD vdd out 1k\nM1 out in 0 NMOS\n.dc V1 0 5 0.1")
    m = inv["dc"]["metrics"]["out"]
    assert m["start"] == pytest.approx(5.0, abs=0.05)
    assert m["end"] < 0.1
    assert 1.5 < m["midpoint_at"] < 3.0


def test_opamp_inverting_amplifier_ac_and_transient():
    ac = _sim("V1 in 0 AC 1\nR1 in inv 1k\nR2 inv out 10k\nX1 out 0 inv OPAMP\n.ac dec 10 1 100k")
    m = ac["ac"]["metrics"]["out"]
    assert m["peak_db"] == pytest.approx(20.0, abs=0.1)  # gain magnitude 10
    assert abs(abs(ac["ac"]["signals"]["out"]["phase_deg"][-1]) - 180.0) < 10  # inverting

    tr = _sim("V1 in 0 SIN(0 0.2 1k)\nR1 in inv 1k\nR2 inv out 10k\nX1 out 0 inv OPAMP\n.tran 20u 2m")
    mo = tr["tran"]["metrics"]["out"]
    assert mo["max"] == pytest.approx(2.0, rel=0.05)
    assert mo["min"] == pytest.approx(-2.0, rel=0.05)


def test_ac_without_excitation_adds_warning_and_works():
    res = _sim("V1 in 0 DC 5\nR1 in out 1k\nC1 out 0 100n", "ac")
    assert res["warnings"]
    assert res["ac"]["metrics"]["out"]["cutoff_high_hz"] == pytest.approx(1591.5, rel=0.03)


def test_user_errors_are_reported_not_raised():
    bad = sim.simulate("V1 in 0 DC abc\nR1 in 0 1k\n.tran 1u 1m")
    assert bad["ok"] is False
    assert bad["errors"]
    empty = sim.simulate("")
    assert empty["ok"] is False
    dangling = sim.simulate("R1 in 0\n.tran 1u 1m")
    assert dangling["ok"] is False and dangling["errors"]
    bad_dc = sim.simulate("V1 in 0 5\nR1 in 0 1k\n.dc VX 0 5 1")
    assert bad_dc["ok"] is False and "VX" in bad_dc["errors"][0]


def test_simulation_tools_and_help_registered():
    names = {t["name"] for t in tools.list_tools("sim")}
    assert {"sim_run", "sim_op", "sim_tran", "sim_dc", "sim_ac", "sim_parse_netlist", "sim_help",
            "sim_monte_carlo", "sim_fourier", "sim_svg"} <= names
    run = tools.run_tool("sim_run", {"netlist": "V1 in 0 5\nR1 in a 150\nD1 a 0 LED\n.op"})
    assert run["ok"] is True
    assert run["result"]["op"]["nodes"]["a"] == pytest.approx(1.96, abs=0.05)
    tran = tools.run_tool("sim_tran", {"netlist": "V1 in 0 SIN(0 5 1k)\nR1 in out 1k\nC1 out 0 100n\n", "tstop": 0.002})
    assert tran["ok"] is True
    assert len(tran["result"]["tran"]["t"]) <= 210
    parsed = tools.run_tool("sim_parse_netlist", {"netlist": "V1 in 0 5\nR1 in 0 1k"})
    assert parsed["ok"] is True and parsed["result"]["nodes"] == ["in"]
    help_res = tools.run_tool("sim_help", {})
    assert help_res["ok"] is True and help_res["result"]["elements"]
    failed = tools.run_tool("sim_op", {"netlist": "R1 in 0"})
    assert failed["ok"] is False


def test_simulation_api_endpoint():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.workbench import api

    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)

    r = client.post("/api/wb/sim/run", json={
        "netlist": "V1 in 0 AC 1\nR1 in out 1k\nC1 out 0 100n\n.ac dec 20 1 1meg",
        "analysis": "auto",
        "options": {},
    })
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["ac"]["metrics"]["out"]["cutoff_high_hz"] == pytest.approx(1591.5, rel=0.03)

    r2 = client.post("/api/wb/sim/run", json={"netlist": "V1 in 0 DC abc\nR1 in 0 1k\n.tran 1u 1m", "analysis": "auto"})
    assert r2.status_code == 200
    assert r2.json()["ok"] is False
    assert client.get("/api/wb/sim/help").json()["directives"]


def test_reasoning_routes_simulation_intent():
    analysis = reasoning.analyze_local("帮我仿真这个 RC 低通滤波器的频率响应")
    assert analysis["intent"] == "simulation"
    assert reasoning.suggest_tools(analysis) == ["sim_run", "sim_help"]


def test_agent_extracts_netlist_from_prose_and_summarizes():
    from app.workbench import agent

    text = "帮我仿真这个 RC 低通滤波器的频率响应：V1 in 0 AC 1; R1 in out 1k; C1 out 0 100n; .ac dec 10 1 100k"
    net = agent.extract_netlist(text)
    assert net.splitlines()[0] == "V1 in 0 AC 1"
    assert ".ac dec 10 1 100k" in net
    assert agent.extract_netlist("帮我做个 12V 转 5V 的降压电路") == ""
    assert agent.extract_netlist("RC low pass filter\nR1 in out 1k\nC1 out 0 100n\n.tran 1u 1m") == (
        "R1 in out 1k\nC1 out 0 100n\n.tran 1u 1m"
    )
    args = agent._tool_args("sim_run", text, {"parts": [], "keywords": []})
    assert args and args["netlist"] == net
    assert agent._tool_args("sim_run", "帮我做个降压电路", {"parts": [], "keywords": []}) is None
    run = tools.run_tool("sim_run", args)
    assert run["ok"] is True
    sentence = agent._sim_sentence(agent._sim_summary(run["result"]))
    assert "已运行电路仿真" in sentence and "1591" in sentence


def test_monte_carlo_is_seeded_and_reports_statistics():
    net = "V1 in 0 10\nR1 in out 1k\nR2 out 0 1k\n.op"
    a = sim.monte_carlo(net, runs=40, tolerance=0.05, seed=7, watch="out")
    b = sim.monte_carlo(net, runs=40, tolerance=0.05, seed=7, watch="out")
    assert a["ok"] is True
    assert a["samples"] == b["samples"]  # deterministic RNG
    assert a["successful"] == 40 and len(a["histogram"]["edges"]) == 13
    assert a["stats"]["mean"] == pytest.approx(5.0, rel=0.05)
    assert a["stats"]["std"] > 0
    assert "蒙特卡洛" in a["summary"]
    bad = sim.monte_carlo("R1 in 0", runs=5)
    assert bad["ok"] is False and bad["errors"]


def test_fourier_reports_fundamental_and_thd():
    res = _sim("V1 in 0 SIN(0 1 1k)\nR1 in out 1k\n.tran 20u 5m")
    f = sim.fourier_from_tran(res["tran"], node="out", harmonics=6)
    assert f["ok"] is True
    assert f["fundamental_hz"] == pytest.approx(1000, rel=0.01)
    assert f["fundamental_amplitude"] == pytest.approx(1.0, rel=0.02)
    assert f["thd_percent"] < 1.0
    assert len(f["harmonics"]) == 6
    short = _sim("V1 in 0 SIN(0 1 1k)\nR1 in out 1k\n.tran 20u 2m")
    fs = sim.fourier_from_tran(short["tran"], node="out", harmonics=5)
    assert fs["ok"] is True
    assert fs["fundamental_hz"] == pytest.approx(1000, rel=0.02)
    assert fs["fundamental_amplitude"] == pytest.approx(1.0, rel=0.02)
    bad = sim.fourier_from_tran({"t": [0, 1], "signals": {}})
    assert bad["ok"] is False


def test_handwritten_svg_schematic():
    out = sim.schematic_svg("V1 in 0 5\nR1 in out 1k\nC1 out 0 100n\n.op")
    assert out["ok"] is True
    assert out["svg"].startswith("<svg ") and "</svg>" in out["svg"]
    assert "R1" in out["svg"] and "C1" in out["svg"] and "GND" in out["svg"]
    assert out["elements"] == 3 and out["width"] > 0 and out["height"] > 0
    bad = sim.schematic_svg("R1 in 0")
    assert bad["ok"] is False


def test_new_simulation_tools_and_api_endpoints():
    mc = tools.run_tool("sim_monte_carlo", {"netlist": "V1 in 0 10\nR1 in out 1k\nR2 out 0 1k\n.op", "runs": 12})
    assert mc["ok"] is True and mc["result"]["successful"] == 12
    ft = tools.run_tool("sim_fourier", {"netlist": "V1 in 0 SIN(0 1 1k)\nR1 in out 1k\n.tran 20u 2m", "harmonics": 4})
    assert ft["ok"] is True and len(ft["result"]["harmonics"]) == 4
    sv = tools.run_tool("sim_svg", {"netlist": "V1 in 0 5\nR1 in out 1k\n.op"})
    assert sv["ok"] is True and sv["result"]["svg"].startswith("<svg")

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.workbench import api
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    net = "V1 in 0 5\nR1 in out 1k\nC1 out 0 100n\n.op"
    r = client.post("/api/wb/sim/monte-carlo", json={"netlist": net, "runs": 8, "watch": "out"})
    assert r.status_code == 200 and r.json()["ok"] is True
    r = client.post("/api/wb/sim/fourier", json={"netlist": "V1 in 0 SIN(0 1 1k)\nR1 in out 1k\n.tran 20u 2m"})
    assert r.status_code == 200 and r.json()["ok"] is True
    r = client.post("/api/wb/sim/svg", json={"netlist": net})
    assert r.status_code == 200 and r.json()["ok"] is True


def test_sim_api_requires_api_key_without_key(tmp_path, monkeypatch):
    empty = tmp_path / "no_key"
    empty.mkdir()
    monkeypatch.setenv("WB_DATA_DIR", str(empty))

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.workbench import api

    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    net = "V1 in 0 5\nR1 in out 1k\nC1 out 0 100n\n.op"
    for path, body in (
        ("/api/wb/sim/run", {"netlist": net, "analysis": "auto"}),
        ("/api/wb/sim/monte-carlo", {"netlist": net, "runs": 4}),
        ("/api/wb/sim/fourier", {"netlist": "V1 in 0 SIN(0 1 1k)\nR1 in out 1k\n.tran 20u 2m"}),
        ("/api/wb/sim/svg", {"netlist": net}),
        ("/api/wb/tools/sim_run/run", {"args": {"netlist": net}}),
    ):
        res = client.post(path, json=body)
        assert res.status_code == 403, (path, res.status_code, res.text)
        assert res.json()["detail"]["code"] == "api_key_required"

    direct = tools.run_tool("sim_run", {"netlist": net})
    assert direct["ok"] is False and direct["code"] == "api_key_required"
    # read-only help stays available
    assert client.get("/api/wb/sim/help").status_code == 200
