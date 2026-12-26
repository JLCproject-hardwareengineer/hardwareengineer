"""Tests for advanced hardware generation (RP2040 + 12 peripherals + pin_map + SA placement),
extended pin/footprint editing, and autorouter post-optimization / diff-pair reporting."""

from __future__ import annotations

import os
from typing import Any

import pytest
from fastapi.testclient import TestClient

import studio_server
from app.studio import autorouter, design, drc, exporters, pin_edit, prompt_parser
from app.workbench import agent_config


def _pad_net_map(d: dict[str, Any], ref: str) -> dict[str, str | None]:
    comp = next(c for c in d["components"] if c["ref"] == ref)
    out: dict[str, str | None] = {}
    for net in d["nets"]:
        for p in net.get("pins") or []:
            if p["ref"] == ref:
                out[str(p["pad"])] = net["name"]
    for p in comp["footprint"].get("pads") or []:
        out.setdefault(str(p["num"]), None)
    return out


def _by_role(d: dict[str, Any], role: str) -> list[dict[str, Any]]:
    return [c for c in d["components"] if c.get("role") == role]


def _check_no_overlaps_and_labels(d: dict[str, Any]) -> None:
    comps = [c for c in d["components"] if c.get("role") != "hole"]
    for c in comps:
        fp_nums = {str(p["num"]) for p in c["footprint"].get("pads") or []}
        assert len(c["pads_world"]) == len(fp_nums), c["ref"]
        labels = c.get("pin_labels") or {}
        for num in fp_nums:
            assert str(labels.get(num) or "").strip(), (c["ref"], num)
    for i, a in enumerate(comps):
        ca = a["courtyard_world"]
        for b in comps[i + 1:]:
            cb = b["courtyard_world"]
            overlap = (
                ca["x0"] < cb["x1"] - 0.05 and ca["x1"] > cb["x0"] + 0.05
                and ca["y0"] < cb["y1"] - 0.05 and ca["y1"] > cb["y0"] + 0.05
            )
            assert not overlap, f"courtyard overlap {a['ref']} / {b['ref']}"


# ---------------------------------------------------------------------------
# RP2040 datasheet pinout / power / USB / QSPI
# ---------------------------------------------------------------------------


def test_rp2040_power_domains_usb_series_resistors_and_qspi_flash() -> None:
    s = prompt_parser.parse_prompt_local("RP2040 开发板 带 OLED 和 4个测试点，四层板")
    assert s["mcu"] == "mcu_rp2040"
    assert s["features"]["flash"] is True
    assert s["min_clearance_mm"] <= 0.1 and s["grid_mm"] == 0.2
    d = design.build_design(s)

    mcu = next(c for c in d["components"] if c.get("role") == "mcu_rp2040")
    assert mcu.get("part_code") == "C2040"
    mcu_net = _pad_net_map(d, mcu["ref"])
    # IOVDD pads + VREG_IN + USB_VDD on +3V3
    for pad in ("1", "10", "22", "33", "42", "49", "43", "44", "48"):
        assert mcu_net.get(pad) == "+3V3", (pad, mcu_net.get(pad))
    # VREG_VOUT (45) + DVDD (23, 50) on isolated CORE_DVDD, never tied to +3V3
    for pad in ("23", "45", "50"):
        assert mcu_net.get(pad) == "CORE_DVDD", (pad, mcu_net.get(pad))
    assert mcu_net.get("57") == "GND" and mcu_net.get("19") == "GND"  # EP + TESTEN
    core_net = next(n for n in d["nets"] if n["name"] == "CORE_DVDD")
    core_pads = {(p["ref"], str(p["pad"])) for p in core_net["pins"]}
    assert not any(r == mcu["ref"] and p in ("1", "44") for r, p in core_pads)
    # Two 1uF caps on CORE_DVDD and two on +3V3
    core_caps = [c for c in _by_role(d, "cap_1u") if _pad_net_map(d, c["ref"]).get("1") == "CORE_DVDD"]
    assert len(core_caps) >= 2

    # Native USB 27R series resistors (C25190 real 27 ohm) between connector and MCU
    assert any(r.get("part_code") == "C25190" and r.get("role") == "res_27r" for r in d["components"])
    r_dp = next(r for r in _by_role(d, "res_27r") if _pad_net_map(d, r["ref"]).get("1") == "USB_DP")
    assert _pad_net_map(d, r_dp["ref"])["2"] == "USB_DP_MCU"
    assert mcu_net.get("47") == "USB_DP_MCU" and mcu_net.get("46") == "USB_DM_MCU"

    # QSPI flash on official W25Q64 (C179171) and dedicated QSPI pads 51..56
    fl = _by_role(d, "flash_w25q64")[0]
    assert fl.get("part_code") == "C179171"
    fl_net = _pad_net_map(d, fl["ref"])
    assert fl_net == {
        "1": "QSPI_SS", "2": "QSPI_SD1", "3": "QSPI_SD2", "4": "GND",
        "5": "QSPI_SD0", "6": "QSPI_SCLK", "7": "QSPI_SD3", "8": "+3V3",
    }
    assert mcu_net.get("56") == "QSPI_SS" and mcu_net.get("52") == "QSPI_SCLK"
    # BOOTSEL button between QSPI_SS and GND
    assert any(
        {p["net"] for p in btn["pins"] if p.get("net")} == {"QSPI_SS", "GND"}
        for btn in _by_role(d, "button_tact")
    )
    # SWD debug pins 24 (SWCLK) / 25 (SWDIO)
    assert mcu_net.get("24") == "SWCLK" and mcu_net.get("25") in ("SWDIO", "SWD")
    assert d["pin_conflicts"] == []
    _check_no_overlaps_and_labels(d)
    pl = d["placement"]
    assert pl.get("hpwl_after_mm") <= pl.get("hpwl_before_mm") + 1e-6


# ---------------------------------------------------------------------------
# 12 extended peripherals + test points + BOM/CPL consistency
# ---------------------------------------------------------------------------


def test_all_twelve_extra_peripherals_verified_pins_and_test_points() -> None:
    s = prompt_parser.parse_prompt_local(
        "STM32F103 全功能工业扩展板 140x100mm 四层板，CAN总线、RS485、以太网 W5500、"
        "TP4056 锂电充电、DRV8833 电机驱动、INA219、OLED、TF卡、MPU6050、GPS、DC输入、8个测试点"
    )
    assert s["min_clearance_mm"] == 0.15 and s["power_width_mm"] == 0.25
    d = design.build_design(s)
    assert d["pin_conflicts"] == []
    _check_no_overlaps_and_labels(d)

    # CAN: SN65HVD230 C12084 pin functions
    can = _by_role(d, "can_transceiver")[0]
    assert can.get("part_code") == "C12084"
    cn = _pad_net_map(d, can["ref"])
    assert (cn["1"], cn["2"], cn["3"], cn["4"], cn["6"], cn["7"]) == (
        "CAN_TX", "GND", "+3V3", "CAN_RX", "CAN_L", "CAN_H",
    )
    assert any(_pad_net_map(d, r["ref"]) in ({"1": "CAN_H", "2": "CAN_L"}, {"1": "CAN_L", "2": "CAN_H"}) for r in _by_role(d, "res_120r"))

    # RS485: SP3485 C8963
    rs = _by_role(d, "rs485_transceiver")[0]
    assert rs.get("part_code") == "C8963"
    rn = _pad_net_map(d, rs["ref"])
    assert (rn["1"], rn["4"], rn["5"], rn["6"], rn["7"], rn["8"]) == (
        "RS485_RX", "RS485_TX", "GND", "RS485_A", "RS485_B", "+3V3",
    )

    # W5500: C32843 48 pads, 3V3 group, RSVD 23 -> GND, EXRES1 12.4k, 25MHz crystal
    eth = _by_role(d, "eth_w5500")[0]
    assert eth.get("part_code") == "C32843" and len(eth["footprint"]["pads"]) == 48
    en = _pad_net_map(d, eth["ref"])
    for p in ("4", "8", "11", "15", "17", "21", "28"):
        assert en[p] == "+3V3"
    for p in ("3", "9", "14", "16", "19", "29", "48", "23"):
        assert en[p] == "GND"
    assert (en["1"], en["2"], en["5"], en["6"], en["32"]) == ("ETH_TXN", "ETH_TXP", "ETH_RXN", "ETH_RXP", "ETH_CS")
    assert _by_role(d, "crystal_25m")

    # TP4056 charger + DRV8833 motor driver + INA219 shunt
    chg = _by_role(d, "charger_tp4056")[0]
    chn = _pad_net_map(d, chg["ref"])
    assert chn["4"] == "+5V" and chn["5"] == "BAT+" and chn["2"] == "CHRG_PROG" and chn["9"] == "GND"
    mot = _by_role(d, "motor_drv8833")[0]
    mn = _pad_net_map(d, mot["ref"])
    assert mn["12"] == "+5V" and mn["11"] == "MOTOR_VCP" and mn["13"] == "GND"
    assert mn["2"] == "MOTOR_A1" and mn["4"] == "MOTOR_A2" and mn["5"] == "MOTOR_B2" and mn["7"] == "MOTOR_B1"
    ina = _by_role(d, "ina219")[0]
    inn = _pad_net_map(d, ina["ref"])
    assert inn["1"] == "+5V" and inn["2"] == "+5V_SENSE" and inn["5"] == "I2C_SCL" and inn["6"] == "I2C_SDA"
    assert any(_pad_net_map(d, r["ref"]) in ({"1": "+5V", "2": "+5V_SENSE"}, {"1": "+5V_SENSE", "2": "+5V"}) for r in _by_role(d, "res_0r1"))

    # SD socket SPI pinout + OLED 1x4 header + test points
    sd = _by_role(d, "sd_socket")[0]
    sn = _pad_net_map(d, sd["ref"])
    assert (sn["2"], sn["3"], sn["4"], sn["5"], sn["7"]) == ("SD_CS", "SPI_MOSI", "+3V3", "SPI_SCK", "SPI_MISO")
    oled = next(c for c in _by_role(d, "header_1x4") if "OLED" in str(c.get("value") or ""))
    on = _pad_net_map(d, oled["ref"])
    assert [on["1"], on["2"], on["3"], on["4"]] == ["GND", "+3V3", "I2C_SCL", "I2C_SDA"]

    tps = _by_role(d, "test_point")
    assert len(tps) == 8 and all(c.get("bom_excluded") for c in tps)
    cpl_refs = [line.split(",")[0] for line in exporters.cpl_csv(d).strip().splitlines()[1:]]
    assert all(tp["ref"] not in cpl_refs for tp in tps)

    # Synthetic module connectors never fake C codes; real chips keep real C codes.
    for c in d["components"]:
        code = c.get("part_code")
        if code and str(code).startswith("C"):
            assert code[1:].isdigit(), code
    assert d["placement"]["hpwl_after_mm"] <= d["placement"]["hpwl_before_mm"] + 1e-6


def test_pin_map_override_and_single_owner_conflict_guard() -> None:
    s = prompt_parser.parse_prompt_local("STM32F103 开发板 带 AHT20 传感器 I2C_SDA=PB5")
    d = design.build_design(s)
    assign = {a["net"]: a for a in d["pin_assignment"] if a["net"] == "I2C_SDA"}
    assert assign["I2C_SDA"]["source"] == "user_spec"
    assert assign["I2C_SDA"]["pad"] == "41"  # PB5 on LQFP-48 pin 41

    # Two nets targeting the same physical MCU pad never end up parallel on it.
    s2 = prompt_parser.parse_prompt_local("STM32F103 开发板 带 AHT20 传感器 和 TF卡")
    s2["pin_map"] = {"I2C_SDA": "PB5", "SD_CS": "PB5"}
    d2 = design.build_design(s2)
    assert d2["pin_conflicts"] and d2["pin_conflicts"][0]["net"] == "SD_CS"
    owner_pads: dict[str, str] = {}
    mcu_ref = next(c["ref"] for c in d2["components"] if c.get("role") == "mcu_stm32")
    for n in d2["nets"]:
        for p in n["pins"]:
            if p["ref"] == mcu_ref:
                assert p["pad"] not in owner_pads or owner_pads[p["pad"]] == n["name"], (p["pad"], owner_pads.get(p["pad"]), n["name"])
                owner_pads[p["pad"]] = n["name"]


# ---------------------------------------------------------------------------
# Extended pin / footprint editing (unit level)
# ---------------------------------------------------------------------------


def test_pin_edit_geometry_crud_rename_move_and_reset() -> None:
    s = prompt_parser.parse_prompt_local("STM32F103 开发板 USB")
    d = design.build_design(s)
    t = pin_edit.pin_table(d)
    mcu = next(c for c in t["components"] if c["ref"] == "U1")
    assert "x" in mcu["pads"][0] and "w" in mcu["pads"][0] and mcu["pads"][0]["label"]
    assert mcu["original_available"] is True

    res = pin_edit.apply_pin_edits(d, s, [
        {"op": "update_pad", "ref": "U1", "pad": "1", "x": 3.25, "y": -1.5, "w": 0.4, "h": 1.8, "label": "VDD_EDIT"},
        {"op": "update_pad", "ref": "U1", "pad": "2", "new_num": "P2X"},
        {"op": "add_pad", "ref": "R1", "pad": "3", "x": 0, "y": 3, "net": "GND"},
        {"op": "remove_pad", "ref": "R1", "pad": "3"},
        {"op": "move_comp", "ref": "R1", "x": 55.0, "y": 40.0, "rotation": 90},
    ])
    assert res["changed"] and res["geometry_changed"] and len(res["applied"]) == 5

    u1 = next(c for c in d["components"] if c["ref"] == "U1")
    pads_by_num = {str(p["num"]): p for p in u1["footprint"]["pads"]}
    assert pads_by_num["1"]["x"] == 3.25 and pads_by_num["1"]["w"] == 0.4
    assert "P2X" in pads_by_num and "2" not in pads_by_num
    assert u1["pin_labels"]["P2X"]
    pw = {str(p["num"]): p for p in u1["pads_world"]}
    assert pw["1"]["w"] == 0.4
    # Netlist must not reference non-existent pads.
    for n in d["nets"]:
        for p in n["pins"]:
            if p["ref"] == "U1":
                assert str(p["pad"]) in pads_by_num
    r1 = next(c for c in d["components"] if c["ref"] == "R1")
    assert abs(r1["x"] - 55.0) < 1e-6 and r1["rotation"] == 90

    # Restore original footprint resets rename + geometry
    res2 = pin_edit.apply_pin_edits(d, s, [{"op": "reset_footprint", "ref": "U1"}])
    assert res2["geometry_changed"]
    u1b = next(c for c in d["components"] if c["ref"] == "U1")
    assert "2" in {str(p["num"]) for p in u1b["footprint"]["pads"]}
    assert "P2X" not in {str(p["num"]) for p in u1b["footprint"]["pads"]}

    # Geometry + net edit combined in one batch works too
    res3 = pin_edit.apply_pin_edits(d, s, [
        {"op": "set", "ref": "R1", "pad": "1", "net": "GND"},
        {"op": "update_pad", "ref": "R1", "pad": "1", "shape": "oval", "w": 1.1},
    ])
    assert res3["changed"] and len(res3["applied"]) == 2
    assert drc.run_drc(d, None, s)["checked"]["pads"] > 0


# ---------------------------------------------------------------------------
# Autorouter diff-pair summary / via_cost / post_optimize switch
# ---------------------------------------------------------------------------


def test_autorouter_via_cost_diff_pair_report_and_post_opt_switch() -> None:
    s = prompt_parser.parse_prompt_local("60x45mm 双层 STM32F103 USB-C 开发板，2 颗 LED，快速布线")
    s["route_strategy"] = "fast"
    s["via_cost"] = 18.0
    s["post_optimize"] = False
    s["chamfer"] = False
    d = design.build_design(s)
    r = autorouter.route_board(d, s)
    su = r["summary"]
    assert su["via_cost"] == 18.0
    assert su["post_opt_runs"] == 0 and su["post_opt_accepted"] == 0
    pairs = {p["pair"]: p for p in su["diff_pairs"]}
    assert "USB_DP/USB_DM" in pairs
    assert pairs["USB_DP/USB_DM"]["skew_mm"] >= 0
    assert isinstance(su["diff_pair_skew_max_mm"], float)
    dres = drc.run_drc(d, r, s, limit=0)
    assert sum(v for k, v in dres["counts_by_rule"].items() if k != "unrouted_connection") == 0


# ---------------------------------------------------------------------------
# API level: 403 gate, pins geometry table, reroute=False DRC/3D refresh
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def adv_client(tmp_path_factory: pytest.TempPathFactory):
    old = {k: os.environ.get(k) for k in ("WB_DATA_DIR", "STUDIO_DATA_DIR", "AI_AGENT_API_KEY", "OPENAI_API_KEY")}
    wb_dir = tmp_path_factory.mktemp("adv_wb_data")
    data_dir = tmp_path_factory.mktemp("adv_studio_data")
    os.environ["WB_DATA_DIR"] = str(wb_dir)
    os.environ["STUDIO_DATA_DIR"] = str(data_dir)
    for k in ("AI_AGENT_API_KEY", "OPENAI_API_KEY"):
        os.environ.pop(k, None)
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": "sk-test-adv-pin-key", "model": "deepseek-chat", "use_shared": True}})
    with TestClient(studio_server.app) as c:
        yield c
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def test_pin_edit_api_geometry_reroute_false_and_key_gate(adv_client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    # 403 gate on pin edit POST when no API key is configured
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    c_no_key = TestClient(studio_server.app)
    gated = c_no_key.post("/api/studio/projects/20990101-000000-abcd/pins", json={"edits": [{"op": "set", "ref": "U1", "pad": "1", "net": "GND"}]})
    assert gated.status_code == 403 and gated.json()["detail"]["code"] == "api_key_required"
    monkeypatch.undo()  # restore WB_DATA_DIR of adv_client fixture

    created = adv_client.post(
        "/api/studio/projects",
        json={"prompt": "50x40mm STM32F103 最小系统板 快速布线", "strategy": "fast"},
    )
    assert created.status_code == 200, created.text
    proj = created.json()
    pid = proj["id"]
    try:
        pins_res = adv_client.get(f"/api/studio/projects/{pid}/pins")
        assert pins_res.status_code == 200
        u1 = next(comp for comp in pins_res.json()["components"] if comp["ref"] == "U1")
        assert all("x" in p and "w" in p and "label" in p for p in u1["pads"])

        # reroute=False: geometry edit updates pads_world and re-runs DRC + scene, warns traces stale
        pad1 = u1["pads"][0]
        before_rev = proj["revision"]
        r1 = adv_client.post(
            f"/api/studio/projects/{pid}/pins",
            json={
                "edits": [{"op": "update_pad", "ref": "U1", "pad": pad1["num"], "x": float(pad1["x"]) + 0.05, "label": "VBAT_PIN"}],
                "reroute": False,
            },
        )
        assert r1.status_code == 200, r1.text
        body1 = r1.json()
        assert body1["pin_edit_result"]["geometry_changed"] is True
        assert body1["revision"] == before_rev + 1
        assert any("未重新布线" in w for w in body1["pin_edit_result"]["warnings"])
        assert body1["drc"]["counts_by_rule"].get("unrouted_connection", 0) == body1["summary"]["unrouted_connections"]
        scene_u1 = next(c for c in body1["scene"]["components"] if c["ref"] == "U1")
        assert scene_u1 is not None

        # reroute=True: swap two connected pins on U1 -> auto reroutes and bumps revision again
        u1_after = next(comp for comp in adv_client.get(f"/api/studio/projects/{pid}/pins").json()["components"] if comp["ref"] == "U1")
        connected = [p for p in u1_after["pads"] if p["net"]]
        r2 = adv_client.post(
            f"/api/studio/projects/{pid}/pins",
            json={
                "edits": [
                    {"op": "reset_footprint", "ref": "U1"},
                    {"op": "swap", "ref": "U1", "a": connected[0]["num"], "b": connected[1]["num"]},
                ],
                "reroute": True, "strategy": "fast", "chamfer": False,
            },
        )
        assert r2.status_code == 200, r2.text
        body2 = r2.json()
        assert body2["revision"] == body1["revision"] + 1
        assert body2["summary"]["drc_geometry_violations"] == 0
    finally:
        adv_client.delete(f"/api/studio/projects/{pid}")
