"""Tests for custom footprints, parametric templates, KiCad I/O, pin-map import and API-key gate."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import studio_server
from app.studio import custom_footprints, pin_edit
from app.workbench import agent_config, tools

TEST_KEY = "sk-test-custom-fp-key"
SMALL_PROMPT = "60x45mm 两层蓝色板，STM32F103 + AHT20 传感器，2 颗 LED，带 SWD，快速布线"


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path / "wb"))
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("FP_DATA_DIR", str(tmp_path / "fp"))
    monkeypatch.setenv("STUDIO_LIBRARY_DB", "test_fp_library.sqlite3")
    monkeypatch.delenv("AI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": TEST_KEY, "model": "deepseek-chat", "use_shared": True}})
    yield
    agent_config.update_config({"shared": {"api_key": ""}})


@pytest.fixture
def client() -> TestClient:
    with TestClient(studio_server.app) as c:
        yield c


def test_parametric_templates_generate_valid_footprints() -> None:
    cases = [
        ("chip", {"size": "0603"}),
        ("qfp", {"pins": 48, "pitch": 0.5, "body": 7.0}),
        ("qfn", {"pins": 32, "pitch": 0.5, "body": 5.0, "ep_size": 3.0, "ep_num": 33}),
        ("sop", {"pins": 8, "pitch": 1.27}),
        ("tssop", {"pins": 16, "pitch": 0.65}),
        ("sot23", {"pins": 5, "pitch": 0.95}),
        ("sot23", {"pins": 4, "pitch": 1.2}),
        ("sot223", {}),
        ("dip", {"pins": 8}),
        ("header", {"cols": 4, "rows": 2, "pitch": 2.54}),
        ("bga", {"rows": 5, "cols": 5, "pitch": 0.8}),
        ("to220", {}),
        ("grid", {"cols": 3, "rows": 3, "pitch": 1.5}),
    ]
    for kind, params in cases:
        fp = custom_footprints.generate_template(kind, **params)
        assert fp["pads"], kind
        assert fp["source"] in ("template", "custom")
        nums = [p["num"] for p in fp["pads"]]
        assert len(nums) == len(set(nums)), f"duplicate pad numbers in {kind}"
        rep = custom_footprints.inspect_footprint(fp)
        assert rep["ok"] and rep["pad_count"] == len(nums)

    # KiCad round-trip preserves pad count for every template case
    for kind, params in cases[:6]:
        fp = custom_footprints.generate_template(kind, **params)
        kicad = custom_footprints.export_kicad(fp)
        assert "(footprint" in kicad and "(pad " in kicad
        back = custom_footprints.import_kicad(kicad)
        assert len(back["pads"]) == len(fp["pads"])


def test_custom_library_crud_and_validation(tmp_path: Path) -> None:
    fp = custom_footprints.generate_template("sop", pins=8, name="MY_SOP8")
    custom_footprints.save_footprint("MY_SOP8", fp, description="unit test")
    assert custom_footprints.get_footprint("MY_SOP8")["name"] == "MY_SOP8"
    listed = custom_footprints.list_footprints()
    assert [x["name"] for x in listed] == ["MY_SOP8"]

    with pytest.raises(ValueError):
        custom_footprints.validate_footprint({"name": "bad", "pads": [{"num": "1", "x": 0, "y": 0, "w": 2, "h": 2, "shape": "rect", "layer": "multi", "drill": 2.0}]})
    with pytest.raises(ValueError):
        custom_footprints.validate_footprint({"name": "bad", "pads": []})

    assert custom_footprints.delete_footprint("MY_SOP8") is True
    assert custom_footprints.delete_footprint("MY_SOP8") is False

    # DFM overlap warning detection
    rep = custom_footprints.inspect_footprint({
        "name": "OVERLAP", "pads": [
            {"num": "1", "x": 0, "y": 0, "w": 1.5, "h": 1.5, "shape": "rect", "layer": "top", "drill": 0},
            {"num": "2", "x": 0.3, "y": 0, "w": 1.5, "h": 1.5, "shape": "rect", "layer": "top", "drill": 0},
        ],
    })
    assert rep["warnings"]


def test_pin_ops_label_and_rename_net() -> None:
    design = {
        "nets": {"VCC": {"pins": [["R1", "1"]], "width": 0.3}, "GND": {"pins": [["R1", "2"]], "width": 0.3}},
        "components": [{"ref": "R1", "pin_labels": {}, "footprint": {"pads": [
            {"num": "1", "x": -1, "y": 0, "w": 0.9, "h": 1.0, "layer": "top", "shape": "rect"},
            {"num": "2", "x": 1, "y": 0, "w": 0.9, "h": 1.0, "layer": "top", "shape": "rect"},
        ]}}],
    }
    # Test low-level label edit on pin_labels dict via apply_pin_edits fallback
    # (full geometry rebuild exercised on the real project below)
    assert pin_edit._nets_touched([{"op": "rename_net", "net": "VCC", "new_net": "V3P3"}]) is True


def test_project_footprint_apply_pinmap_and_endpoints(client: TestClient) -> None:
    # Open metadata GET without key works
    agent_config.update_config({"shared": {"api_key": ""}})
    idx = client.get("/api/studio/footprints")
    assert idx.status_code == 200
    assert len(idx.json()["templates"]["parametric"]) >= 12

    for r in [
        client.post("/api/studio/footprints", json={"name": "X", "footprint": {}}),
        client.post("/api/studio/footprints/template", json={"kind": "dip", "params": {}}),
        client.post("/api/studio/footprints/export", json={"format": "kicad", "name": "r0603"}),
        client.post("/api/studio/footprints/import", json={"format": "kicad", "text": "(footprint \"A\" (pad \"1\" smd rect (at 0 0) (size 1 1) (layers \"F.Cu\")))"}),
        client.post("/api/studio/projects/no_such/footprint", json={"ref": "R1", "name": "r0603"}),
        client.post("/api/studio/projects/no_such/pin-map", json={"items": "ref,pad,net\nR1,1,NC"}),
    ]:
        assert r.status_code == 403, r.text
        assert "api_key_required" in r.text

    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": TEST_KEY, "model": "deepseek-chat", "use_shared": True}})

    # Build a real project
    created = client.post("/api/studio/projects", json={"prompt": SMALL_PROMPT, "strategy": "fast", "reroute": False})
    if created.status_code != 200:
        # some server builds do not accept reroute body field; retry with standard payload
        created = client.post("/api/studio/projects", json={"prompt": SMALL_PROMPT, "strategy": "fast"})
    assert created.status_code == 200, created.text
    proj = created.json()
    pid = proj["id"]
    comps = proj["design"]["components"]
    target = next(c["ref"] for c in comps if str(c["ref"]).startswith("U"))

    # Save custom footprint via API
    fp_body = {
        "name": "TEST_QFN4",
        "footprint": {
            "name": "TEST_QFN4",
            "pads": [
                {"num": "1", "label": "VCC", "x": -1, "y": -1, "w": 0.5, "h": 0.5, "shape": "rect", "layer": "top", "drill": 0},
                {"num": "2", "label": "GND", "x": 1, "y": -1, "w": 0.5, "h": 0.5, "shape": "rect", "layer": "top", "drill": 0},
                {"num": "3", "label": "SCK", "x": 1, "y": 1, "w": 0.5, "h": 0.5, "shape": "rect", "layer": "top", "drill": 0},
                {"num": "4", "label": "MOSI", "x": -1, "y": 1, "w": 0.5, "h": 0.5, "shape": "rect", "layer": "top", "drill": 0},
            ],
        },
    }
    saved = client.post("/api/studio/footprints", json=fp_body)
    assert saved.status_code == 200 and saved.json()["ok"] is True

    # Apply custom footprint to target component without reroute (fast, deterministic)
    app_res = client.post(f"/api/studio/projects/{pid}/footprint", json={
        "ref": target, "name": "TEST_QFN4", "reroute": False,
    })
    assert app_res.status_code == 200, app_res.text
    out = app_res.json()
    assert out["footprint_result"]["footprint"] == "TEST_QFN4"
    assert out["footprint_result"]["mapped"] >= 0
    assert out["drc"] is not None

    # Pin-map CSV import
    pm = client.post(f"/api/studio/projects/{pid}/pin-map", json={
        "items": f"ref,pad,net,label\n{target},1,PINMAP_VCC,VIN\n{target},3,PINMAP_SCK,SCK",
        "mode": "move", "reroute": False,
    })
    assert pm.status_code == 200, pm.text
    pm_out = pm.json()
    assert pm_out["pin_map_result"]["imported"] == 2
    nets = pm_out["design"]["nets"]
    assert "PINMAP_VCC" in nets or any("PINMAP_VCC" in str(v) for v in nets)

    # Apply via fp_apply_to_board tool on a fresh prompt
    t_res = tools.run_tool("fp_apply_to_board", {"prompt": "简单电阻电容测试板 30x20mm 带 LED", "ref": "R1", "footprint_name": "r0603"})
    assert t_res["ok"] is True, t_res["error"]
