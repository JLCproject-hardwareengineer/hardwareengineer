"""Studio tests: library mirror, prompt -> PCB -> auto-route -> DRC -> 3D, exports, CLI bridge."""

from __future__ import annotations

import io
import json
import os
import struct
import sys
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import studio_server
from app.studio import jlc_cli, jlc_library

CLEAR_ENV = (
    "JLC_CLI_BIN", "STUDIO_JLC_CLI_BIN", "JLC_APP_ID", "JLC_APPID", "JLC_APP_KEY", "JLC_APPKEY",
    "AI_AGENT_API_KEY", "OPENAI_API_KEY", "AI_AGENT_BASE_URL", "AI_AGENT_MODEL",
)
SMALL_PROMPT = "60x45mm 两层蓝色板，STM32F103 + AHT20 传感器，2 颗 LED，带 SWD，快速布线"


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory):
    old = {k: os.environ.get(k) for k in (*CLEAR_ENV, "STUDIO_DATA_DIR", "STUDIO_LIBRARY_DB", "WB_DATA_DIR")}
    data_dir = tmp_path_factory.mktemp("studio_data")
    wb_dir = tmp_path_factory.mktemp("studio_wb_data")
    os.environ["STUDIO_DATA_DIR"] = str(data_dir)
    os.environ["STUDIO_LIBRARY_DB"] = "test_library.sqlite3"
    os.environ["WB_DATA_DIR"] = str(wb_dir)
    for k in CLEAR_ENV:
        os.environ.pop(k, None)
    jlc_library.init_db()
    # Board creation is gated on a configured API key; tests run in isolated temp dirs.
    from app.workbench import agent_config
    agent_config.update_config({"shared": {"provider": "deepseek", "api_key": "sk-test-studio-key", "model": "deepseek-chat", "use_shared": True}})
    with TestClient(studio_server.app) as c:
        yield c
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture(scope="module")
def project(client: TestClient) -> dict:
    res = client.post("/api/studio/projects", json={"prompt": SMALL_PROMPT, "strategy": "fast"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["id"]
    return data


# ---------------------------------------------------------------------------
# Library mirror
# ---------------------------------------------------------------------------


def test_health_and_library_seeded(client: TestClient) -> None:
    health = client.get("/api/studio/health").json()
    assert health["ok"] is True
    assert "嘉立创EDA" in health["attribution"]
    assert "examples" not in health
    assert health["board_creation"]["requires_api_key"] is True
    assert health["board_creation"]["api_key_configured"] is True
    assert health["library"]["total"] >= 41
    assert health["library"]["official_footprints"] >= 16

    stats = client.get("/api/studio/library/stats").json()
    assert stats["total"] >= 41
    assert stats["official_footprints"] >= 16
    assert stats["synthesized_footprints"] >= 20
    assert stats["categories"] and stats["categories"][0]["count"] >= 1
    assert "嘉立创EDA/EasyEDA官方库" in stats["license_notice"]

    listing = client.get("/api/studio/library/parts", params={"q": "STM32", "page_size": 10}).json()
    assert listing["total"] >= 1
    assert listing["attribution"] == health["attribution"]
    codes = [it["code"] for it in listing["items"]]
    assert any(c.startswith("C") for c in codes)

    base_only = client.get("/api/studio/library/parts", params={"jlc_class": "base", "page_size": 50}).json()
    assert all(it["jlc_class"] == "base" for it in base_only["items"])

    official = client.get("/api/studio/library/parts", params={"footprint_source": "jlc_library", "page_size": 50}).json()
    assert official["total"] >= 16
    assert all(it["footprint_source"] == "jlc_library" for it in official["items"])


def test_board_creation_gate_without_key(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    c = TestClient(studio_server.app)
    health = c.get("/api/studio/health").json()
    assert health["board_creation"]["requires_api_key"] is True
    assert health["board_creation"]["api_key_configured"] is False
    assert health["api_gate"]["configured"] is False
    assert c.get("/api/studio/examples").status_code == 404
    r = c.post("/api/studio/projects", json={"prompt": SMALL_PROMPT, "strategy": "fast"})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "api_key_required"
    # Strict gate: parse, library sync/export and project mutations are refused without a key too.
    for method, path, body in (
        ("post", "/api/studio/parse", {"prompt": SMALL_PROMPT}),
        ("post", "/api/studio/library/sync", {"keyword": "STM32"}),
        ("post", "/api/studio/library/sync-batch", {"keywords": ["STM32"]}),
        ("post", "/api/studio/library/enumerate", {"scope": "catalog"}),
    ):
        res = getattr(c, method)(path, json=body)
        assert res.status_code == 403, (path, res.status_code, res.text)
        assert res.json()["detail"]["code"] == "api_key_required"
    assert c.get("/api/studio/library/export").status_code == 403
    # Read-only metadata stays open so the UI can render the locked state and link to key config.
    assert c.get("/api/studio/library/stats").status_code == 200
    assert c.get("/api/studio/projects").status_code == 200


def test_library_part_detail(client: TestClient) -> None:
    part = client.get("/api/studio/library/parts/C8734").json()
    assert part["code"] == "C8734"
    assert part["mpn"] == "STM32F103C8T6"
    assert part["footprint"]["pads"]
    assert part["footprint"].get("body")
    assert part["attribution"]
    assert part["symbol"]["svg"]

    assert client.get("/api/studio/library/parts/C00000000").status_code == 404
    assert client.get("/api/studio/library/parts/bad code!").status_code in (400, 404)


def test_library_export_and_log(client: TestClient) -> None:
    js = client.get("/api/studio/library/export", params={"fmt": "json"})
    assert js.status_code == 200
    data = js.json()
    assert data["count"] >= 41 and data["parts"][0]["code"]
    assert "嘉立创EDA" in data["attribution"]

    csv_res = client.get("/api/studio/library/export", params={"fmt": "csv"})
    assert csv_res.status_code == 200
    lines = csv_res.text.strip().splitlines()
    assert lines[0].startswith("lcsc_code,mpn,brand")
    assert len(lines) == data["count"] + 1

    log = client.get("/api/studio/library/sync-log").json()
    assert isinstance(log["items"], list) and log["items"]

    assert client.get("/api/studio/library/export", params={"fmt": "xml"}).status_code == 422


def test_library_sync_endpoint_wiring(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []

    def fake_sync(keyword: str, **kwargs):
        calls.append({"keyword": keyword, **kwargs})
        return {
            "keyword": keyword, "remote_total": 5, "scanned": 4, "candidates": 2,
            "added": 1, "updated": 0, "failed": 0, "skipped": 1, "elapsed_ms": 12,
            "items": [{"code": "C990001", "status": "added"}], "total_in_db": 42,
            "attribution": jlc_library.JLC_ATTRIBUTION,
        }

    monkeypatch.setattr(jlc_library, "sync_keyword", fake_sync)
    res = client.post("/api/studio/library/sync", json={"keyword": "TPS62160", "page": 2, "page_size": 6, "library_type": "base"}).json()
    assert res["ok"] is True and res["added"] == 1 and res["keyword"] == "TPS62160"
    assert calls and calls[0]["page"] == 2 and calls[0]["library_type"] == "base"

    def boom(keyword: str, **kwargs):
        raise RuntimeError("remote down")

    monkeypatch.setattr(jlc_library, "sync_keyword", boom)
    bad = client.post("/api/studio/library/sync", json={"keyword": "X"}).json()
    assert bad["ok"] is False and "remote down" in bad["error"]


def test_sync_keyword_with_fake_fetchers(client: TestClient) -> None:
    items = [
        {"componentCode": "C990002", "componentModelEn": "FAKE-LDO", "componentBrandEn": "FakeInc",
         "componentSpecificationEn": "SOT-23-5", "firstSortName": "LDO", "stockCount": 500,
         "componentLibraryType": "extend", "initialPrice": 0.12, "erpComponentName": "Fake LDO"},
        {"componentCode": "C990003", "componentModelEn": "JLCPCB-ASSY", "componentBrandEn": "JLCPCB Assembly",
         "componentSpecificationEn": "0603", "stockCount": 99999, "componentLibraryType": "base"},
    ]

    def fake_search(keyword: str, **kwargs):
        return {"total": 2, "items": items}

    def fake_detail(code: str) -> dict:
        return {
            "symbol_svg": "<svg/>", "footprint_svg": "<svg/>",
            "component": {
                "title": "FAKE-LDO", "uuid": "u-fake",
                "dataStr": json.dumps({"head": {"c_para": {"package": "SOT-23-5"}}, "shape": []}),
                "packageDetail": {"title": "SOT-23-5", "dataStr": json.dumps({"head": {}, "shape": []})},
            },
        }

    res = jlc_library.sync_keyword("FAKE", fetcher_search=fake_search, fetcher_detail=fake_detail)
    assert res["added"] == 1 and res["skipped"] == 0
    assert res["total_in_db"] >= 42
    # JLCPCB Assembly house parts are filtered out.
    assert client.get("/api/studio/library/parts/C990003").status_code == 404
    stored = client.get("/api/studio/library/parts/C990002").json()
    assert stored["source"] == "jlc_remote_sync"
    assert stored["footprint_source"] == "synthesized"  # empty EasyEDA package -> synthesized footprint
    assert stored["attribution"] == jlc_library.JLC_ATTRIBUTION


def test_library_presets_and_pin_edit(client: TestClient) -> None:
    presets = client.get("/api/studio/library/presets").json()
    assert len(presets["presets"]) >= 8
    assert presets["total_keywords"] >= 60
    assert all(p["keywords"] for p in presets["presets"])
    assert "嘉立创EDA" in presets["attribution"]

    orig = client.get("/api/studio/library/parts/C8734").json()
    orig_pins = list(orig["symbol"]["pins"])
    assert len(orig_pins) >= 8
    edited = [{"number": p["number"], "name": "ED-" + p["name"][:40]} for p in orig_pins]
    saved = client.put("/api/studio/library/parts/C8734/pins", json={"pins": edited})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["symbol"]["edited"] is True
    assert body["symbol"]["pins"][0]["name"].startswith("ED-")
    assert len(body["symbol"]["original_pins"]) == len(orig_pins)
    # summary reflects the edit in listing
    listing = client.get("/api/studio/library/parts", params={"q": "C8734"}).json()
    assert listing["items"][0]["pins_edited"] is True

    bad = client.put("/api/studio/library/parts/C8734/pins", json={"pins": [{"number": "999", "name": "X"}]})
    assert bad.status_code == 422
    dup = client.put("/api/studio/library/parts/C8734/pins", json={"pins": [{"number": "1", "name": "A"}, {"number": "1", "name": "B"}]})
    assert dup.status_code == 422

    reset = client.put("/api/studio/library/parts/C8734/pins", json={"reset": True}).json()
    assert reset["symbol"]["edited"] is False
    assert reset["symbol"]["pins"] == orig_pins
    assert client.put("/api/studio/library/parts/C0000000/pins", json={"reset": True}).status_code == 404


def test_library_batch_sync_job(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, int]] = []

    def fake_sync(keyword: str, **kwargs):
        calls.append((keyword, int(kwargs.get("page") or 1)))
        return {
            "keyword": keyword, "remote_total": 3, "scanned": 2, "candidates": 1,
            "added": 1, "updated": 0, "failed": 0, "skipped": 0, "elapsed_ms": 5,
            "items": [{"code": f"C88{len(calls):04d}", "mpn": "FAKE", "package": "0603", "status": "added"}],
            "total_in_db": 99, "attribution": jlc_library.JLC_ATTRIBUTION,
        }

    monkeypatch.setattr(jlc_library, "sync_keyword", fake_sync)
    res = client.post(
        "/api/studio/library/sync-batch",
        json={"preset_ids": ["mcu"], "keywords": ["MY-CUSTOM-KW"], "pages": 2, "delay_s": 0, "detail_delay_s": 0, "max_parts": 4},
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    preset = next(p for p in jlc_library.SYNC_PRESETS if p["id"] == "mcu")
    expected_kw = len(preset["keywords"]) + 1
    assert payload["keyword_count"] == expected_kw
    job_id = payload["job"]["id"]
    job = None
    for _ in range(200):
        job = client.get(f"/api/studio/library/jobs/{job_id}").json()
        if job["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(0.03)
    assert job and job["status"] == "done", job
    assert job["done_steps"] == expected_kw * 2 == job["total_steps"]
    assert job["added"] == expected_kw * 2
    assert job["progress"] == 1.0
    assert ("MY-CUSTOM-KW", 2) in calls

    jobs = client.get("/api/studio/library/jobs").json()["items"]
    assert any(j["id"] == job_id for j in jobs)
    assert client.get("/api/studio/library/jobs/nope!!").status_code == 400
    assert client.get("/api/studio/library/jobs/20990101-000000-abcdef").status_code == 404

    # empty selection falls back to all presets (non-empty); unknown ids are reported
    res2 = client.post("/api/studio/library/sync-batch", json={"preset_ids": ["nope"], "keywords": ["ONLY-THIS"]}).json()
    assert res2["keyword_count"] == 1 and res2["unknown_presets"] == ["nope"]
    for _ in range(100):
        if client.get(f"/api/studio/library/jobs/{res2['job']['id']}").json()["status"] == "done":
            break
        time.sleep(0.03)


def test_sync_batch_with_fake_fetchers(client: TestClient) -> None:
    class FakeSearch:
        def __call__(self, keyword: str, **kwargs):
            if keyword == "BOOM":
                raise RuntimeError("remote down")
            return {"total": 1, "items": [{
                "componentCode": "C990010", "componentModelEn": "BATCH-IC", "componentBrandEn": "FakeInc",
                "componentSpecificationEn": "SOP-8", "firstSortName": "LDO", "stockCount": 100,
                "componentLibraryType": "expand", "initialPrice": 0.5, "erpComponentName": "Batch IC",
            }]}

    def fake_detail(code: str) -> dict:
        return {"symbol_svg": "<svg/>", "footprint_svg": "", "component": {"title": "BATCH-IC", "dataStr": json.dumps({"head": {}, "shape": []})}}

    res = jlc_library.sync_batch(
        ["BATCHKW", "BOOM"], pages=1, page_size=5, max_parts=2, fetch_detail=True,
        delay_s=0, detail_delay_s=0,
        fetcher_search=FakeSearch(), fetcher_detail=fake_detail,
    )
    assert res["keywords"] == 2 and res["done_steps"] == 2
    assert res["added"] == 1 and res["errors"] and res["errors"][0]["keyword"] == "BOOM"
    assert client.get("/api/studio/library/parts/C990010").status_code == 200


def _enum_item(code: str) -> dict:
    return {
        "componentCode": code,
        "componentModelEn": "ENUM-" + code,
        "componentBrandEn": "FakeBrand",
        "componentSpecificationEn": "0603",
        "firstSortName": "Resistors",
        "stockCount": 100,
        "componentLibraryType": "expand",
        "initialPrice": 0.1,
        "erpComponentName": "enumeration test part",
    }


def test_catalog_enumeration_resumes_and_skips(client: TestClient) -> None:
    def fake_search(keyword: str, *, page: int = 1, page_size: int = 20, library_type: str | None = None) -> dict:
        if page > 4:
            return {"total": 20, "items": []}
        return {"total": 20, "items": [_enum_item(f"C99{page:03d}{i:02d}") for i in range(page_size)]}

    first = jlc_library.enumerate_catalog(
        pages=1, page_size=5, keywords=[""], delay_s=0, detail_budget=0,
        reset_cursor=True, fetcher_search=fake_search, fetcher_detail=lambda code: {},
    )
    assert first["done_steps"] == 1 and first["added"] == 5 and first["remote_total"] == 20
    assert first["next_cursor"]["page"] == 2 and first["next_cursor"]["offset"] == 5
    assert first["next_cursor"]["page_size"] == 5
    codes1 = {it["code"] for it in first["items"]}
    assert all(code.startswith("C99001") for code in codes1)

    second = jlc_library.enumerate_catalog(
        pages=1, page_size=5, keywords=[""], delay_s=0, fetcher_search=fake_search,
    )
    assert second["next_cursor"]["page"] == 3 and second["added"] == 5
    codes2 = {it["code"] for it in second["items"]}
    assert not (codes1 & codes2)

    # rewind the cursor to page 1: those codes are already in the mirror
    again = jlc_library.enumerate_catalog(
        pages=1, page_size=5, keywords=[""], delay_s=0, reset_cursor=True, fetcher_search=fake_search,
    )
    assert again["added"] == 0 and again["skipped"] == 5
    assert again["next_cursor"]["page"] == 2

    status = jlc_library.catalog_status(fetcher_search=fake_search)
    assert status["remote_total"] == 20 and status["cursor"]["page"] == 2
    assert status["local_total"] >= 10 and status["api_window"] == 100_000
    assert "不做整站爬取" in status["note"]

    stopped = jlc_library.enumerate_catalog(
        pages=2, page_size=5, keywords=[""], delay_s=0, reset_cursor=True,
        fetcher_search=fake_search, cancel_check=lambda: True,
    )
    assert stopped["cancelled"] is True and stopped["done_steps"] == 0
    assert stopped["next_cursor"]["page"] == 1


def test_catalog_enumeration_endpoint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake_search(keyword: str, *, page: int = 1, page_size: int = 20, library_type: str | None = None) -> dict:
        calls.append(page)
        if page > 3:
            return {"total": 12, "items": []}
        return {"total": 12, "items": [_enum_item(f"C98{page:03d}{i:02d}") for i in range(page_size)]}

    monkeypatch.setattr(jlc_library, "search_jlc_remote", fake_search)
    res = client.post(
        "/api/studio/library/enumerate",
        json={"scope": "catalog", "pages": 3, "page_size": 5, "delay_s": 0, "reset_cursor": True, "fetch_detail": False},
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["scope"] == "catalog" and payload["keyword_count"] == 1
    job_id = payload["job"]["id"]
    job = None
    for _ in range(300):
        job = client.get(f"/api/studio/library/jobs/{job_id}").json()
        if job["status"] in ("done", "error", "cancelled"):
            break
        time.sleep(0.03)
    assert job and job["status"] == "done", job
    assert job["done_steps"] == 3 and job["added"] == 15
    assert "本地库" in job["message"] and "新增 +15" in job["message"]
    status = client.get("/api/studio/library/catalog-status").json()
    assert status["cursor"]["page"] == 4
    assert status["local_total"] >= 15
    assert client.post(
        "/api/studio/library/enumerate",
        json={"scope": "custom", "keywords": [], "pages": 1, "delay_s": 0},
    ).status_code == 422


# ---------------------------------------------------------------------------
# Parse + pipeline
# ---------------------------------------------------------------------------


def test_parse_endpoint(client: TestClient) -> None:
    prompt = "做一个 85x60mm 四层黑色沉金 STM32F103 开发板，带 AHT20 温湿度传感器、4 颗 LED、蜂鸣器、USB-C 接口、SWD 调试口"
    res = client.post("/api/studio/parse", json={"prompt": prompt}).json()
    spec = res["spec"]
    assert spec["layers"] == 4
    assert spec["width_mm"] == 85 and spec["height_mm"] == 60
    assert spec["solder_mask_color"] == "black"
    assert spec["surface_finish"] == "ENIG"
    assert spec["mcu"] == "mcu_stm32"
    assert spec["features"]["sensor"] == "sensor_aht20"
    assert spec["features"]["buzzer"] is True
    assert spec["features"]["leds"] == 4
    assert res["parse_source"] == "local_rules"
    assert client.post("/api/studio/parse", json={"prompt": "x"}).status_code == 422


def test_project_pipeline(project: dict) -> None:
    assert project["prompt"] == SMALL_PROMPT
    steps = [e["step"] for e in project["log"]]
    assert steps == ["parse", "design", "route", "drc", "scene"]
    assert all(e["status"] in ("done", "warn") for e in project["log"])
    assert all(isinstance(e["ms"], int) for e in project["log"])

    summary = project["summary"]
    assert summary["title"]
    assert summary["components"] > 10
    assert summary["nets"] > 5
    assert summary["bom_cost"] >= 0
    assert summary["routed_connections"] > 0
    assert summary["total_connections"] >= summary["routed_connections"]
    assert summary["traces"] > 0
    assert summary["strategy"] == "fast"
    assert summary["board"]["width_mm"] >= 60 and summary["board"]["height_mm"] >= 45
    assert project["timings"]["route_ms"] > 0 and project["timings"]["design_ms"] > 0

    design = project["design"]
    first = next(c for c in design["components"] if c.get("pads_world"))
    assert first["pads_world"][0]["x"] >= 0 and "courtyard_world" in first
    assert design["bom"]["rows"] and design["bom"]["rows"][0]["part_code"]

    routing = project["routing"]
    assert routing["traces"] and routing["traces"][0]["points"]
    assert routing["summary"]["routed_connections"] == summary["routed_connections"]

    drc_res = project["drc"]
    assert drc_res["rules"]["min_clearance_mm"] == pytest.approx(0.2)
    assert drc_res["counts_by_rule"].get("unrouted_connection", 0) == summary["unrouted_connections"]
    assert summary["drc_geometry_violations"] == 0
    assert set(drc_res["checked"]) == {"pads", "trace_segments", "vias", "nets", "layers"}

    scene = project["scene"]
    assert scene["board"]["width_mm"] == summary["board"]["width_mm"]
    assert len(scene["components"]) + len(scene["holes"]) == summary["components"]
    assert scene["holes"] and all(h["d"] > 0 for h in scene["holes"])
    assert scene["stats"]["traces"] == summary["traces"]
    assert "嘉立创EDA" in scene["attribution"]["library"]
    assert len(project["artifacts"]) >= 9


def test_downloads(client: TestClient, project: dict) -> None:
    pid = project["id"]

    stl = client.get(f"/api/studio/projects/{pid}/download/model.stl")
    assert stl.status_code == 200
    ntri = struct.unpack("<I", stl.content[80:84])[0]
    assert ntri > 100 and len(stl.content) == 84 + 50 * ntri

    obj = client.get(f"/api/studio/projects/{pid}/download/model.obj")
    assert obj.status_code == 200 and obj.text.startswith("# Hardware Agent Studio PCB 3D model")
    assert "\no pcb_board" in obj.text and "\nf 1 2 3" in obj.text

    zres = client.get(f"/api/studio/projects/{pid}/download/gerber.zip")
    assert zres.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(zres.content))
    names = zf.namelist()
    for suffix in (".GTL", ".GBL", ".GTS", ".GBS", ".GTO", ".GKO", ".DRL"):
        assert any(n.endswith(suffix) for n in names), suffix
    assert {"BOM.csv", "CPL.csv", "Netlist.csv", "Manifest.json", "README.txt"} <= set(names)
    gtl = zf.read(next(n for n in names if n.endswith(".GTL"))).decode("utf-8", "replace")
    assert "%FSLAX46Y46*%" in gtl and "%MOMM*%" in gtl and "D10*" in gtl
    drl = zf.read(next(n for n in names if n.endswith(".DRL"))).decode("utf-8", "replace")
    assert "M48" in drl and "M30" in drl
    readme = zf.read("README.txt").decode("utf-8", "replace")
    assert "嘉立创EDA" in readme

    bom = client.get(f"/api/studio/projects/{pid}/download/bom.csv").text
    assert bom.startswith("\ufeffItem,Qty,Designators")
    assert "JLCPCB Part #" in bom and "C8734" in bom

    cpl = client.get(f"/api/studio/projects/{pid}/download/cpl.csv").text
    assert cpl.startswith("\ufeffDesignator,Val,Package,Mid X,Mid Y,Rotation,Layer")
    assert "\nU1," in cpl

    netlist = client.get(f"/api/studio/projects/{pid}/download/netlist.csv").text
    assert netlist.startswith("\ufeffNet,Class,Width (mm),Pin Count")
    assert "GND" in netlist

    for kind, key in (("scene.json", "board"), ("design.json", "components"), ("schematic.json", "nets"), ("manifest.json", "library_attribution"), ("traces.json", "traces")):
        r = client.get(f"/api/studio/projects/{pid}/download/{kind}")
        assert r.status_code == 200, kind
        body = r.json()
        assert key in body, kind
    sch = client.get(f"/api/studio/projects/{pid}/download/schematic.json").json()
    assert "嘉立创EDA" in sch["attribution"]

    assert client.get(f"/api/studio/projects/{pid}/download/nope.bin").status_code == 404
    assert client.get("/api/studio/projects/zzzzzz/download/bom.csv").status_code == 404


def test_reroute_and_drc_endpoint(client: TestClient, project: dict) -> None:
    pid = project["id"]
    res = client.post(f"/api/studio/projects/{pid}/reroute", json={"strategy": "fast", "chamfer": False, "signal_width_mm": 0.22, "power_width_mm": 0.35})
    assert res.status_code == 200, res.text
    p2 = res.json()
    assert p2["revision"] == project["revision"] + 1
    assert p2["summary"]["chamfer"] is False
    assert p2["spec"]["signal_width_mm"] == pytest.approx(0.22)
    assert p2["spec"]["power_width_mm"] == pytest.approx(0.35)
    assert "重新布线覆盖" in " ".join(p2["spec"]["notes"])
    assert p2["summary"]["drc_geometry_violations"] == 0
    assert [e["step"] for e in p2["log"]] == ["parse", "design", "route", "drc", "scene"]
    # Re-routing must not mutate the component placement.
    assert [(c["ref"], c["x"], c["y"]) for c in p2["design"]["components"]] == [(c["ref"], c["x"], c["y"]) for c in project["design"]["components"]]

    drc_res = client.post(f"/api/studio/projects/{pid}/drc").json()
    assert "drc" in drc_res and "summary" in drc_res
    assert drc_res["summary"]["drc_geometry_violations"] == 0
    # restore default chamfer for later tests
    back = client.post(f"/api/studio/projects/{pid}/reroute", json={"chamfer": True}).json()
    assert back["summary"]["chamfer"] is True

    bad = client.post(f"/api/studio/projects/{pid}/reroute", json={"strategy": "warp"})
    assert bad.status_code == 422


def test_pin_edit_swap_set_disconnect_and_reroute(client: TestClient) -> None:
    created = client.post("/api/studio/projects", json={"prompt": SMALL_PROMPT, "strategy": "fast"})
    assert created.status_code == 200, created.text
    pid = created.json()["id"]
    pins = client.get(f"/api/studio/projects/{pid}/pins").json()
    assert pins["project_id"] == pid and len(pins["components"]) >= 5
    mcu = next(c for c in pins["components"] if c["ref"] == "U1")
    connected = [p for p in mcu["pads"] if p["net"]]
    assert len(connected) >= 4
    a, b = connected[0], connected[1]
    assert a["net"] != b["net"]

    before = client.get(f"/api/studio/projects/{pid}").json()
    res = client.post(
        f"/api/studio/projects/{pid}/pins",
        json={"edits": [{"op": "swap", "ref": "U1", "a": a["num"], "b": b["num"]}], "reroute": True, "strategy": "fast", "chamfer": False},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["pin_edit_result"]["changed"] is True
    assert len(data["pin_edit_result"]["applied"]) == 1
    assert data["revision"] == before["revision"] + 1
    steps = [e["step"] for e in data["log"]]
    assert "pin_edit" in steps and steps[-3:] == ["route", "drc", "scene"]
    assert data["summary"]["chamfer"] is False
    assert data["summary"]["drc_geometry_violations"] == 0
    assert data["summary"]["total_connections"] == before["summary"]["total_connections"]

    pins2 = client.get(f"/api/studio/projects/{pid}/pins").json()
    mcu2 = next(c for c in pins2["components"] if c["ref"] == "U1")
    nets_by_pad = {p["num"]: p["net"] for p in mcu2["pads"]}
    assert nets_by_pad[a["num"]] == b["net"]
    assert nets_by_pad[b["num"]] == a["net"]
    # swapped nets are reflected in the netlist and component pins
    net_names = {n["name"] for n in data["design"]["nets"]}
    assert a["net"] in net_names and b["net"] in net_names
    comp_u1 = next(c for c in data["design"]["components"] if c["ref"] == "U1")
    pin_map = {p["num"]: p["net"] for p in comp_u1["pins"]}
    assert pin_map[a["num"]] == b["net"]

    # set: move a connected pad to a brand-new net, creating it on the fly
    c = connected[2]
    new_net = "TEST_NEW_NET"
    res2 = client.post(
        f"/api/studio/projects/{pid}/pins",
        json={"edits": [{"op": "set", "ref": "U1", "pad": c["num"], "net": new_net}], "reroute": True, "strategy": "fast", "chamfer": True},
    ).json()
    assert res2["pin_edit_result"]["changed"] is True
    pins3 = client.get(f"/api/studio/projects/{pid}/pins").json()
    mcu3 = next(c for c in pins3["components"] if c["ref"] == "U1")
    assert {p["num"]: p["net"] for p in mcu3["pads"]}[c["num"]] == new_net
    # a new single-pad net is kept as a dangling net (router skips it, 0 connections)
    new_net_obj = next(n for n in res2["design"]["nets"] if n["name"] == new_net)
    assert new_net_obj["pad_count"] == 1
    assert res2["summary"]["drc_geometry_violations"] == 0

    # invalid edits are ignored with warnings (no reroute, no revision bump)
    bad = client.post(
        f"/api/studio/projects/{pid}/pins",
        json={"edits": [{"op": "set", "ref": "U1", "pad": "999", "net": "X"}, {"op": "swap", "ref": "ZZ9", "a": "1", "b": "2"}]},
    ).json()
    assert bad["pin_edit_result"]["changed"] is False
    assert len(bad["pin_edit_result"]["warnings"]) == 2
    assert bad["revision"] == res2["revision"]

    # disconnect: remove a pad from its net
    d = connected[3]
    res3 = client.post(
        f"/api/studio/projects/{pid}/pins",
        json={"edits": [{"op": "disconnect", "ref": "U1", "pad": d["num"]}], "reroute": True, "strategy": "fast", "chamfer": True},
    ).json()
    assert res3["pin_edit_result"]["changed"] is True
    pins4 = client.get(f"/api/studio/projects/{pid}/pins").json()
    mcu4 = next(c for c in pins4["components"] if c["ref"] == "U1")
    assert {p["num"]: p["net"] for p in mcu4["pads"]}[d["num"]] is None
    assert res3["summary"]["drc_geometry_violations"] == 0

    # restore: swap back, reconnect d to its original net
    restore = client.post(
        f"/api/studio/projects/{pid}/pins",
        json={"edits": [
            {"op": "swap", "ref": "U1", "a": a["num"], "b": b["num"]},
            {"op": "set", "ref": "U1", "pad": d["num"], "net": c["net"]},
            {"op": "set", "ref": "U1", "pad": c["num"], "net": c["net"]},
        ], "reroute": True, "strategy": "fast", "chamfer": True},
    ).json()
    assert restore["pin_edit_result"]["changed"] is True
    assert restore["summary"]["drc_geometry_violations"] == 0
    assert client.delete(f"/api/studio/projects/{pid}").json()["ok"] is True


def test_projects_list_and_delete(client: TestClient) -> None:
    created = client.post("/api/studio/projects", json={"prompt": "ATmega328P 最小系统板，60x45mm，2 颗 LED，快速布线", "strategy": "fast"}).json()
    pid = created["id"]
    assert created["spec"]["mcu"] == "mcu_atmega"
    listing = client.get("/api/studio/projects").json()
    assert any(it["id"] == pid for it in listing["items"])
    assert client.get(f"/api/studio/projects/{pid}").status_code == 200

    assert client.delete(f"/api/studio/projects/{pid}").json()["ok"] is True
    assert client.get(f"/api/studio/projects/{pid}").status_code == 404
    assert client.get("/api/studio/projects/..%2Fetc").status_code in (400, 404)


# ---------------------------------------------------------------------------
# 嘉立创 CLI bridge + project package
# ---------------------------------------------------------------------------


def test_cli_status_commands_and_package(client: TestClient, project: dict) -> None:
    pid = project["id"]
    status = client.get("/api/studio/cli/status").json()
    assert status["mode"] in ("command_only", "cli_no_credentials")
    assert status["authenticated"] is False
    assert "嘉立创EDA" in status["attribution"]
    assert [a["id"] for a in status["actions"]] == list(jlc_cli.ACTION_LABELS)

    cmds = client.get(f"/api/studio/projects/{pid}/commands").json()
    ids = [c["id"] for c in cmds["commands"]]
    assert ids == ["login", "create_project", "upload", "bom", "quote"]
    assert all(c["command"] for c in cmds["commands"])
    assert "import_steps" in cmds and len(cmds["import_steps"]) >= 4

    pkg = client.post(f"/api/studio/projects/{pid}/package").json()
    names = {f["name"] for f in pkg["files"]}
    expected = {
        "jlc_project.json", "BOM.csv", "CPL.csv", "Netlist.csv", "design.json", "schematic.json",
        "gerber.zip", "board_3d.stl", "jlc_create_project.bat", "jlc_create_project.sh", "commands.txt", "README.txt",
    }
    assert expected <= names, expected - names
    assert Path(pkg["dir"]).is_dir()
    assert Path(pkg["scripts"]["windows"]).is_file() and Path(pkg["scripts"]["unix"]).is_file()
    manifest = json.loads((Path(pkg["dir"]) / "jlc_project.json").read_text(encoding="utf-8"))
    assert manifest["project_id"] == pid
    assert manifest["board"]["layers"] == 2
    assert manifest["parts"] and any(p["lcsc"].startswith("C") for p in manifest["parts"])
    assert "嘉立创EDA" in manifest["attribution"]
    latest = client.get(f"/api/studio/projects/{pid}").json()
    assert manifest["routing"]["routed_connections"] == latest["summary"]["routed_connections"]
    assert manifest["routing"]["routed_connections"] == latest["routing"]["summary"]["routed_connections"]
    bat = (Path(pkg["dir"]) / "jlc_create_project.bat").read_text(encoding="utf-8", errors="replace")
    assert "@echo off" in bat and "project create" in bat
    readme = (Path(pkg["dir"]) / "README.txt").read_text(encoding="utf-8")
    assert "嘉立创EDA" in readme and "jlc_project.json" in readme

    cmds2 = client.get(f"/api/studio/projects/{pid}/commands").json()
    assert cmds2["has_package"] is True
    assert cmds2["import_steps"] == pkg["import_steps"]

    # Without CLI/credentials the action is NOT executed, only commands returned.
    run = client.post(f"/api/studio/projects/{pid}/cli/create_project").json()
    assert run["executed"] is False and run["ok"] is False
    assert run["commands"] and run["commands"][0]["id"] == "create_project"
    assert "binary" in run["cli_status"] and "mode" in run["cli_status"]

    bad = client.post(f"/api/studio/projects/{pid}/cli/format_disk")
    assert bad.status_code == 400


def test_cli_config_and_fake_execution(client: TestClient, project: dict) -> None:
    pid = project["id"]
    # Configure a real executable (the Python interpreter) with a trivial template.
    script = "import sys; print('FAKE-CLI', sys.argv[1:])"
    cfg = client.post("/api/studio/cli/config", json={
        "executable": sys.executable,
        "app_id": "test-app-id",
        "app_key": "test-app-key",
        "timeout_s": 30,
        "templates": {"create_project": ["-c", script, "--action", "create_project"]},
    }).json()
    assert cfg["executable"] == sys.executable
    assert cfg["app_id"] == "test-app-id" and cfg["app_key_set"] is True
    assert cfg["status"]["mode"] == "cli_ready"
    assert cfg["status"]["authenticated"] is True

    # Client-facing config never echoes the secret key.
    raw = client.get("/api/studio/cli/config").text
    assert "test-app-key" not in raw

    run = client.post(f"/api/studio/projects/{pid}/cli/create_project").json()
    assert run["executed"] is True and run["ok"] is True
    assert run["results"][0]["exit_code"] == 0
    assert "FAKE-CLI" in run["results"][0]["stdout"]
    assert run["results"][0]["argv"][0] == sys.executable

    # A failing command is reported honestly (non-zero exit code, stderr/stdout kept).
    client.post("/api/studio/cli/config", json={"templates": {"quote": ["-c", "import sys; print('boom'); sys.exit(3)"]}})
    fail = client.post(f"/api/studio/projects/{pid}/cli/quote").json()
    assert fail["executed"] is True and fail["ok"] is False
    assert fail["results"][0]["exit_code"] == 3
    assert "boom" in fail["results"][0]["stdout"]

    # Reset config so no credentials/binaries leak into other tests.
    reset = client.post("/api/studio/cli/config", json={"executable": "", "app_id": "", "app_key": "", "templates": {}}).json()
    assert reset["status"]["authenticated"] is False
    assert reset["status"]["mode"] in ("command_only", "cli_no_credentials")


# ---------------------------------------------------------------------------
# Routing optimization algorithms + richer board generation
# ---------------------------------------------------------------------------

RICH_ESP32_PROMPT = (
    "全功能 ESP32-C3 物联网网关，120x75mm，Wi-Fi 蓝牙，USB 转串口 CH340C，"
    "AHT20 和 BH1750 双传感器，OLED 显示接口，Flash，EEPROM，WS2812 彩灯，蜂鸣器，"
    "4 个按键，2 组排针，复杂布线"
)
RICH_STM32_PROMPT = (
    "全功能复杂 STM32F103 开发板，110x75mm，四层，CP2102 USB 转串口，6 颗 LED，4 个按键，"
    "AHT20 和 BH1750 传感器，OLED 显示接口，UART 排针，WS2812，蜂鸣器，Flash，EEPROM，极致布线"
)


def test_route_strategy_profiles_cover_all_algorithms() -> None:
    from app.studio import autorouter, prompt_parser

    assert tuple(autorouter.STRATEGY_PROFILES) == prompt_parser.ROUTE_STRATEGIES
    assert len(autorouter.STRATEGY_PROFILES) == 19
    required = {
        "via_cost", "turn_cost", "dir_bias", "heuristic", "restarts", "rip_up",
        "order_search", "optimizer", "negotiate", "prefer", "budget_ms", "key_mode", "label",
    }
    for name, prof in autorouter.STRATEGY_PROFILES.items():
        assert required <= set(prof), name
        assert prof["label"], name
    assert autorouter.STRATEGY_PROFILES["extreme"]["turn_cost"] > 0
    assert autorouter.STRATEGY_PROFILES["extreme"]["order_search"] >= 2
    assert autorouter.STRATEGY_PROFILES["lowvia"]["via_cost"] >= 20.0
    assert autorouter.STRATEGY_PROFILES["lowbend"]["turn_cost"] >= 5
    assert autorouter.STRATEGY_PROFILES["negotiated"]["negotiate"] >= 3
    assert autorouter.STRATEGY_PROFILES["evolution"]["optimizer"] == "evolution"
    assert autorouter.STRATEGY_PROFILES["tabu"]["optimizer"] == "tabu"
    assert autorouter.STRATEGY_PROFILES["manhattan"]["dir_bias"] >= 2
    assert autorouter.STRATEGY_PROFILES["power"]["prefer"] == "power"
    for name in ("aco", "rl", "ils", "swarm", "beam"):
        assert autorouter.STRATEGY_PROFILES[name]["optimizer"] == name
    assert autorouter.STRATEGY_PROFILES["hybrid"]["negotiate"] >= 3
    assert autorouter.STRATEGY_PROFILES["hybrid"]["optimizer"] == "evolution"
    assert autorouter._profile("does-not-exist") is autorouter.STRATEGY_PROFILES["balanced"]
    assert studio_server.STRATEGIES == prompt_parser.ROUTE_STRATEGIES
    for name in prompt_parser.ROUTE_STRATEGIES:
        assert studio_server.ProjectCreate(prompt="ab", strategy=name).strategy == name
        assert studio_server.RerouteBody(strategy=name).strategy == name


def test_rich_prompt_parses_new_mcu_and_peripherals(client: TestClient) -> None:
    res = client.post("/api/studio/parse", json={"prompt": RICH_ESP32_PROMPT}).json()
    spec = res["spec"]
    feats = spec["features"]
    assert spec["mcu"] == "mcu_esp32c3"
    assert spec["route_strategy"] == "extreme"
    assert feats["rich"] is True
    assert feats["usb_uart"] is True and feats["uart_chip"] == "ch340c"
    assert feats["uart_header"] is True and feats["display_header"] is True
    assert feats["sensors"] == ["sensor_aht20", "sensor_bh1750"]
    assert feats["buttons"] == 4 and feats["headers"] == 2
    assert feats["flash"] is True and feats["eeprom"] is True and feats["buzzer"] is True
    assert feats["rgb"] >= 1
    assert spec["width_mm"] == 120 and spec["height_mm"] == 75

    stm = client.post("/api/studio/parse", json={"prompt": RICH_STM32_PROMPT}).json()["spec"]
    sf = stm["features"]
    assert stm["mcu"] == "mcu_stm32" and stm["route_strategy"] == "extreme"
    assert sf["rich"] is True and sf["uart_chip"] == "cp2102" and sf["leds"] == 6
    assert sf["layers"] if "layers" in sf else True
    assert stm["layers"] == 4
    assert sf["sensors"] == ["sensor_aht20", "sensor_bh1750"]
    assert sf["display_header"] is True and sf["uart_header"] is True

    for word, strat in (("少过孔布线", "lowvia"), ("最短线长布线", "length"), ("极致布线", "extreme")):
        s = client.post("/api/studio/parse", json={"prompt": f"60x45mm STM32F103 最小系统板，2 颗 LED，{word}"}).json()["spec"]
        assert s["route_strategy"] == strat, word


def test_rich_design_builds_usb_uart_multi_sensor_and_headers() -> None:
    from app.studio import design, prompt_parser

    esp_spec = prompt_parser.parse_prompt_local(RICH_ESP32_PROMPT)
    esp_design = design.build_design(esp_spec)
    roles = [c["role"] for c in esp_design["components"]]
    nets = {n["name"] for n in esp_design["nets"]}
    assert "mcu_esp32c3" in roles and "usb_uart_ch340c" in roles
    assert roles.count("sensor_aht20") == 1 and roles.count("sensor_bh1750") == 1
    assert roles.count("header_1x6") >= 2  # UART header + I2C display header
    assert roles.count("button_tact") >= 4
    assert {"USB_DP", "USB_DM", "UART_TX", "UART_RX", "RESET_EN", "BOOT0"} <= nets
    assert all(c.get("part_code") or c.get("role") == "hole" for c in esp_design["components"])

    stm_spec = prompt_parser.parse_prompt_local(RICH_STM32_PROMPT)
    stm_design = design.build_design(stm_spec)
    stm_roles = [c["role"] for c in stm_design["components"]]
    assert "usb_uart_cp2102" in stm_roles
    assert stm_roles.count("sensor_aht20") == 1 and stm_roles.count("sensor_bh1750") == 1
    assert "header_1x6" in stm_roles
    # ESP32-C3 has no SWD/crystal; STM32 rich board keeps them.
    assert "crystal" in " ".join(stm_roles) or "xtal" in " ".join(stm_roles)
    assert len(stm_design["components"]) > 50 and len(stm_design["nets"]) > 25
    assert esp_design["bom"]["rows"] and esp_design["bom"]["total_cost"] > 0


def test_router_reports_optimizer_metadata_and_zero_geometry_drc() -> None:
    from app.studio import autorouter, design, drc, prompt_parser

    spec = prompt_parser.parse_prompt_local(SMALL_PROMPT)
    spec["route_strategy"] = "fast"
    spec["chamfer"] = True
    built = design.build_design(spec)
    routing = autorouter.route_board(built, spec)
    s = routing["summary"]
    for key in (
        "algorithm", "optimizer", "heuristic_weight", "turn_cost", "dir_bias", "bends",
        "order_search_steps", "blocker_ripups", "negotiation_rounds", "pass_details",
        "rip_up_passes", "passes", "routed_connections", "total_connections",
        "via_count", "wire_length_mm", "top_length_mm", "bottom_length_mm", "inner_length_mm",
        "layer_lengths", "stackup", "layers",
    ):
        assert key in s, key
    assert isinstance(s["algorithm"], str) and s["algorithm"]
    assert s["passes"] >= 1 and len(s["pass_details"]) >= 1
    assert s["bends"] >= 0
    assert s["routed_connections"] > 0
    assert routing["traces"] and routing["traces"][0]["points"]
    dres = drc.run_drc(built, routing, spec, limit=0)
    geo = sum(v for k, v in dres["counts_by_rule"].items() if k != "unrouted_connection")
    assert geo == 0, dres["counts_by_rule"]
    assert dres["counts_by_rule"].get("unrouted_connection", 0) == s["unrouted_connections"]
    assert dres["clean"] is (s["unrouted_connections"] == 0)


def test_studio_presets_include_rich_boards(client: TestClient) -> None:
    presets = client.get("/api/studio/health").json()["presets"]
    labels = [p["label"] for p in presets]
    assert "全功能 STM32 综合板" in labels
    assert "ESP32-C3 物联网网关" in labels
    assert len(presets) >= 7


def test_multilayer_boards_4_6_8_route_inner_layers_and_export_gerbers() -> None:
    from app.studio import autorouter, design, drc, exporters, layers, prompt_parser

    for want, prompt_word in ((4, "四层"), (6, "六层"), (8, "八层")):
        spec = prompt_parser.parse_prompt_local(f"60x45mm {prompt_word}板 STM32F103 + AHT20 传感器，2 颗 LED，快速布线")
        assert spec["layers"] == want
        built = design.build_design(spec)
        assert built["stackup"]["layers"] == want
        assert [row["name"] for row in built["stackup"]["stack"]] == layers.all_layer_names(want)
        total = sum(row["copper_mm"] + row["dielectric_below_mm"] for row in built["stackup"]["stack"])
        assert abs(total - float(spec["thickness_mm"])) < 0.02
        routing = autorouter.route_board(built, spec, only_orders=[0])
        summary = routing["summary"]
        assert summary["layers"] == want
        assert list(summary["layer_lengths"]) == layers.all_layer_names(want)
        assert summary["routed_connections"] > 0
        dres = drc.run_drc(built, routing, spec, limit=0)
        geo = sum(v for k, v in dres["counts_by_rule"].items() if k != "unrouted_connection")
        assert geo == 0, (want, dres["counts_by_rule"])
        # Through-hole pads exist on every copper layer in DRC.
        scn = drc._Scene(built, routing, spec)
        multi = next(p for p in scn.pads if len(p["layers"]) > 1)
        assert set(multi["layers"]) == set(layers.all_layer_names(want))
        # Gerber package contains one copper file per layer (GTL, G1..Gx, GBL).
        gz = exporters.gerber_zip("mltest01", spec["prompt"], spec, built, routing)
        names = zipfile.ZipFile(io.BytesIO(gz)).namelist()
        exts = {n.rsplit(".", 1)[-1] for n in names if n.endswith((".GTL", ".GBL") + tuple(f".G{i}" for i in range(1, 7)))}
        assert exts == {layers.gerber_extension(i, want) for i in range(want)}
        if want == 4:
            assert any("inner" in (tr.get("layer") or "") for tr in routing["traces"])
            inner_gerber = next(n for n in names if n.endswith(".G1"))
            text = zipfile.ZipFile(io.BytesIO(gz)).read(inner_gerber).decode("utf-8", "replace")
            assert "Copper,L2,In1" in text


def test_new_strategy_keywords_and_optimizer_helpers() -> None:
    from app.studio import autorouter, prompt_parser

    cases = {
        "60x45mm 四层板 STM32F103，电源优先布线": ("power", 4),
        "60x45mm 六层板 STM32F103，曼哈顿布线": ("manhattan", 6),
        "60x45mm 四层板 STM32F103，最少拐角布线": ("lowbend", 4),
        "60x45mm 四层板 STM32F103，协商拥塞布线": ("negotiated", 4),
        "60x45mm 四层板 STM32F103，遗传进化布线": ("evolution", 4),
        "60x45mm 八层板 STM32F103，禁忌搜索布线": ("tabu", 8),
    }
    for text, (strat, lay) in cases.items():
        spec = prompt_parser.parse_prompt_local(text)
        assert spec["route_strategy"] == strat, text
        assert spec["layers"] == lay, text
    # Seeded mutation/crossover helpers are deterministic.
    spec = prompt_parser.parse_prompt_local(SMALL_PROMPT)
    from app.studio import design
    built = design.build_design(spec)
    order = list(built["nets"])
    rng1 = autorouter.random.Random(7)
    rng2 = autorouter.random.Random(7)
    m1 = [str(x["name"]) for x in autorouter._mutate_order(order, rng1, 0, {"GND"})]
    m2 = [str(x["name"]) for x in autorouter._mutate_order(order, rng2, 0, {"GND"})]
    assert m1 == m2
    assert set(m1) == {str(x["name"]) for x in order}
    assert autorouter._score_key({"unrouted_connections": 0, "bends": 3, "via_count": 2, "wire_length_mm": 10.0}, "bend")[1] == 3


def test_health_strategies_and_parse_6_8_layer_prompts(client: TestClient) -> None:
    health = client.get("/api/studio/health").json()
    ids = [s["id"] for s in health["strategies"]]
    assert len(ids) == 19 and len(set(ids)) == 19
    assert {"aco", "rl", "ils", "swarm", "beam", "hybrid"} <= set(ids)
    assert {"power", "manhattan", "lowbend", "negotiated", "evolution", "tabu"} <= set(ids)
    labels = [p["label"] for p in health["presets"]]
    assert "六层全功能工业控制板" in labels and "八层全功能旗舰网关" in labels
    for word, want, strat in (("六层", 6, "manhattan"), ("八层", 8, "evolution")):
        prompt = f"60x45mm {word}板 STM32F103 + AHT20 传感器，2 颗 LED，{strat}布线"
        spec = client.post("/api/studio/parse", json={"prompt": prompt}).json()["spec"]
        assert spec["layers"] == want
        assert spec["route_strategy"] == strat


def test_new_optimizers_route_with_zero_geometry_drc_and_determinism() -> None:
    from app.studio import autorouter, design, drc, prompt_parser

    spec = prompt_parser.parse_prompt_local("60x45mm STM32F103 + AHT20 传感器，2 颗 LED，快速布线")
    built = design.build_design(spec)
    expected_opt = {"aco": "aco", "rl": "rl", "ils": "ils", "swarm": "swarm", "beam": "beam", "hybrid": "evolution"}
    for strat, opt in expected_opt.items():
        s = dict(
            spec, route_strategy=strat, restarts=0, rip_up_passes=0, negotiate_rounds=0,
            order_search_steps=1, chamfer=False,
        )
        r = autorouter.route_board(built, s)
        su = r["summary"]
        assert su["strategy"] == strat and su["optimizer"] == opt, (strat, su["optimizer"])
        assert su["order_search_steps"] > 0 and su["passes"] >= 2
        assert su["routed_connections"] > 0
        dres = drc.run_drc(built, r, s, limit=0)
        geo = sum(v for k, v in dres["counts_by_rule"].items() if k != "unrouted_connection")
        assert geo == 0, (strat, dres["counts_by_rule"])

    # Deterministic: identical seed/config produces identical output.
    s = dict(spec, route_strategy="aco", restarts=0, rip_up_passes=0, order_search_steps=1, chamfer=False)
    r1 = autorouter.route_board(built, s)["summary"]
    r2 = autorouter.route_board(built, s)["summary"]
    assert (r1["routed_connections"], r1["via_count"], r1["wire_length_mm"]) == (
        r2["routed_connections"], r2["via_count"], r2["wire_length_mm"]
    )


def test_new_strategy_keywords_and_recommendation() -> None:
    from app.studio import prompt_parser

    for word, want in (
        ("蚁群布线", "aco"), ("强化学习布线", "rl"), ("迭代局部搜索布线", "ils"),
        ("粒子群布线", "swarm"), ("束搜索布线", "beam"), ("混合策略布线", "hybrid"),
    ):
        spec = prompt_parser.parse_prompt_local(f"60x45mm 四层板 STM32F103，{word}")
        assert spec["route_strategy"] == want, word
    rec, reason = prompt_parser.recommend_strategy({"layers": 8, "features": {"rich": True, "usb_uart": True}})
    assert rec in prompt_parser.ROUTE_STRATEGIES and reason
    auto = prompt_parser.parse_prompt_local("80x60mm 八层板 全功能 自动策略")
    assert auto["route_strategy"] == auto["recommended_strategy"] and auto["route_strategy"] != "balanced"


def test_ai_spec_enrichment_applies_fields_and_protects_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from app import agent_ai
    from app.studio import prompt_parser as pp

    monkeypatch.setenv("AI_SPEC_CACHE", "0")
    pp.clear_ai_spec_cache()
    monkeypatch.setattr(agent_ai, "is_configured", lambda: True)

    async def fake_chat(messages, *, max_tokens=None, temperature=0.2):
        payload = {
            "title": "AI 智能网关板", "mcu": "mcu_esp32c3", "layers": 8, "width_mm": 150,
            "route_strategy": "aco", "solder_mask_color": "blue",
            "features": {"leds": 9, "flash": True}, "notes": ["AI 解析完成"],
        }
        return "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```", {}, "mock-ai-1"

    monkeypatch.setattr(agent_ai, "_chat_completion", fake_chat)
    draft = pp.parse_prompt_local("100x80mm 四层板 STM32F103 4颗LED，红色阻焊")
    out = asyncio.run(pp.enrich_spec_with_ai(dict(draft)))
    assert out["parse_source"] == "live_ai" and out["parse_model"] == "mock-ai-1"
    assert out["title"] == "AI 智能网关板"
    assert out["route_strategy"] == "aco"
    assert out["features"]["flash"] is True
    # Explicit user constraints win over AI suggestions.
    assert out["layers"] == 4 and out["width_mm"] == 100.0
    assert out["mcu"] == "mcu_stm32" and out["features"]["leds"] == 4
    assert out["solder_mask_color"] == "red"
    assert out["ai_conflicts"] and len(out["ai_meta"]["conflicts"]) >= 4
    assert out["ai_error"] is None


def test_ai_spec_enrichment_repair_retry_cache_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from app import agent_ai
    from app.studio import prompt_parser as pp

    monkeypatch.setattr(agent_ai, "is_configured", lambda: True)
    monkeypatch.setenv("AI_SPEC_CACHE", "0")
    pp.clear_ai_spec_cache()

    calls: list[int] = []

    async def broken_then_fixed(messages, *, max_tokens=None, temperature=0.2):
        calls.append(1)
        if len(calls) == 1:
            return "抱歉，我不能输出 JSON", {}, "mock-ai"
        return '{"title": "修复后的板子", "notes": ["已修复"]}', {}, "mock-ai"

    monkeypatch.setattr(agent_ai, "_chat_completion", broken_then_fixed)
    out = asyncio.run(pp.enrich_spec_with_ai(dict(pp.parse_prompt_local("简单开发板"))))
    assert out["title"] == "修复后的板子" and out["ai_meta"]["attempts"] == 2

    # Cache hit avoids a second network call.
    monkeypatch.setenv("AI_SPEC_CACHE", "1")
    pp.clear_ai_spec_cache()
    calls.clear()

    async def cached_chat(messages, *, max_tokens=None, temperature=0.2):
        calls.append(1)
        return '{"title": "缓存板"}', {}, "mock-cache"

    monkeypatch.setattr(agent_ai, "_chat_completion", cached_chat)
    spec_a = asyncio.run(pp.enrich_spec_with_ai(dict(pp.parse_prompt_local("缓存测试板甲"))))
    spec_b = asyncio.run(pp.enrich_spec_with_ai(dict(pp.parse_prompt_local("缓存测试板甲"))))
    assert spec_a["title"] == "缓存板" and spec_b["title"] == "缓存板"
    assert len(calls) == 1 and spec_b["ai_meta"]["cached"] is True
    pp.clear_ai_spec_cache()

    # Provider failure falls back to local rules honestly.
    async def boom(messages, *, max_tokens=None, temperature=0.2):
        raise RuntimeError("network down")

    monkeypatch.setattr(agent_ai, "_chat_completion", boom)
    out_fail = asyncio.run(pp.enrich_spec_with_ai(dict(pp.parse_prompt_local("容错测试板"))))
    assert out_fail["parse_source"] == "local_rules" and out_fail["ai_error"]


def test_ai_spec_self_consistency_and_json_extract() -> None:
    import asyncio

    from app import agent_ai
    from app.studio import prompt_parser as pp

    obj = agent_ai.extract_json_object('说明文字 {"title": "尾逗号", "leds": 3,} 结尾')
    assert obj == {"title": "尾逗号", "leds": 3}
    assert agent_ai.extract_json_object("not json") is None

    votes = [
        {"title": "A板", "layers": 4, "features": {"leds": 4, "flash": True}},
        {"title": "B板", "layers": 2, "features": {"leds": 4, "flash": False}},
        {"title": "A板", "layers": 4, "features": {"leds": 2, "flash": True}},
    ]
    voted = pp._vote_dicts(votes)
    assert voted["title"] == "A板" and voted["layers"] == 4
    assert voted["features"]["flash"] is True and voted["features"]["leds"] == 4

    saved_key = agent_ai._api_key
    monkeypatch_key = "sk-test-self-consistency"
    import os as _os

    old_env = {k: _os.environ.get(k) for k in ("AI_AGENT_API_KEY", "AI_SPEC_SAMPLES", "AI_SPEC_CACHE")}
    _os.environ["AI_AGENT_API_KEY"] = monkeypatch_key
    _os.environ["AI_SPEC_SAMPLES"] = "3"
    _os.environ["AI_SPEC_CACHE"] = "0"
    seq = [votes[1], votes[2], votes[0]]
    idx = {"i": 0}

    async def fake(messages, *, max_tokens=None, temperature=0.2):
        payload = seq[idx["i"]]
        idx["i"] += 1
        return json.dumps(payload), {}, "vote-model"

    orig_cfg, orig_chat = agent_ai.is_configured, agent_ai._chat_completion
    agent_ai.is_configured = lambda: True
    agent_ai._chat_completion = fake
    try:
        out = asyncio.run(pp.enrich_spec_with_ai(dict(pp.parse_prompt_local("自一致性测试开发板"))))
        assert out["title"] == "A板" and out["ai_meta"]["samples"] == 3
    finally:
        agent_ai.is_configured = orig_cfg
        agent_ai._chat_completion = orig_chat
        for k, v in old_env.items():
            if v is None:
                _os.environ.pop(k, None)
            else:
                _os.environ[k] = v
