"""Workbench tests: sharded catalog, providers, tools, reasoning, flows, API, MCP and legacy bridge."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.workbench import api as wb_api
from app.workbench import catalog, flow, import_jlcparts, legacy_cli, mcp_server, providers, reasoning, store, tools


# ---------------------------------------------------------------------------
# Sharded catalog
# ---------------------------------------------------------------------------


def _write_staging(db_path: Path, n: int = 900) -> None:
    conn = catalog.open_staging(db_path)
    rows = []
    for i in range(n):
        code = f"C{10000 + i}"
        if i % 3 == 0:
            rows.append((code, f"STM32F103C8T6-{i}", "STMicroelectronics", "单片机", "LQFP-48",
                         f"ARM Cortex-M3 MCU variant {i}", 1000 + i, "1.2500", "base", "jlc", "2026-01-01"))
        elif i % 3 == 1:
            rows.append((code, f"AMS1117-3.3-{i}", "AMS", "稳压器", "SOT-223",
                         f"LDO 3.3V 1A variant {i}", 5000 + i, "0.2002", "base", "jlc", "2026-01-01"))
        else:
            rows.append((code, f"GRM188R71H104KA93D-{i}", "Murata", "电容", "0603",
                         f"0.1uF 50V X7R variant {i}", 0 if i % 2 else 8000, "", "expand", "jlc", "2026-01-01"))
    conn.executemany(
        "INSERT INTO parts(code, mpn, brand, category, package, description, stock, price, jlc_class, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()


def test_catalog_build_and_query(tmp_path):
    staging = tmp_path / "staging.sqlite3"
    _write_staging(staging, 900)
    out = tmp_path / "cat"
    built = catalog.build_from_staging(staging, out, block_records=128)
    assert built["total"] == 900
    assert built["shard_count"] == 1
    assert built["max_shard_bytes"] <= catalog.MAX_SHARD_BYTES == 12 * 1024 * 1024

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format"] == "lcscat/1"
    assert manifest["total"] == 900
    assert manifest["shard_count"] == 1
    assert manifest["memory_budget_bytes"] == 100 * 1024 * 1024
    shard = out / manifest["shards"][0]["file"]
    assert shard.exists()
    assert shard.stat().st_size == manifest["shards"][0]["bytes"]
    assert shard.stat().st_size <= catalog.MAX_SHARD_BYTES

    st = catalog.CatalogStore(out)
    try:
        assert st.available
        rec = st.get("C10000")
        assert rec is not None
        assert rec["mpn"] == "STM32F103C8T6-0"
        assert rec["in_stock"] is True
        assert rec["flags"] & catalog.FLAG_IN_STOCK
        assert rec["flags"] & catalog.FLAG_BASE
        assert st.get("C999999") is None

        res = st.search("STM32F103C8T6", limit=10)
        assert res["total"] == 300
        assert len(res["items"]) == 10
        assert all("STM32F103C8T6" in it["mpn"] for it in res["items"])
        assert res["scanned_blocks"] > 0

        res2 = st.search("", category="电容", in_stock=True, sort="stock", limit=5)
        assert res2["total"] == 150
        assert all(it["category"] == "电容" and it["stock"] > 0 for it in res2["items"])

        res3 = st.search("LDO", in_stock=True, sort="price_asc", limit=3)
        assert res3["total"] == 300
        prices = [it["price"] for it in res3["items"]]
        assert prices == sorted(prices)

        stats = st.stats()
        assert stats["total"] == 900
        assert stats["shard_count"] == 1
        assert stats["largest_shard_bytes"] <= catalog.MAX_SHARD_BYTES
        # the decompressed block cache is never allowed above half the documented memory budget
        assert stats["cache"]["max_bytes"] <= stats["memory_budget_bytes"] // 2

        report = st.memory_report()
        assert "rss_bytes" in report

        ver = st.verify(sample=50)
        assert ver.get("ok") is True
    finally:
        st.close()



def test_catalog_store_refreshes_published_manifest(tmp_path):
    staging = tmp_path / "staging.sqlite3"
    out = tmp_path / "cat"
    _write_staging(staging, 100)
    catalog.build_from_staging(staging, out, block_records=32)
    st = catalog.CatalogStore(out)
    assert st.total == 100
    assert st.stats()["target_total"] == 7_742_265
    staging2 = tmp_path / "staging2.sqlite3"
    _write_staging(staging2, 200)
    catalog.build_from_staging(staging2, out, block_records=32)
    assert st.total == 100  # no refresh yet
    assert st.refresh_if_changed() is True
    assert st.total == 200
    assert st.stats()["total"] == 200
    assert st.verify()["ok"]
    assert st.refresh_if_changed() is False

def test_shard_writer_rotates_and_stays_under_cap(tmp_path):
    out = tmp_path / "cat"
    cap = 4096
    writer = catalog.CatalogShardWriter(out, max_shard_bytes=cap, block_records=4)
    for i in range(30):
        writer.add({
            "code": f"C{i:04d}",
            "mpn": f"WIDGET-{i}",
            "brand": "TestBrand",
            "category": "widgets",
            "package": "0603",
            "description": f"a widget used for rotation testing number {i}",
            "stock": 100 + i,
            "price": 0.1,
            "source": "test",
        })
    with pytest.raises(ValueError):
        writer.add({"code": "A0000", "mpn": "out-of-order"})
    shards = writer.close()
    assert len(shards) >= 2
    for sh in shards:
        assert (out / sh["file"]).stat().st_size <= cap
        assert sh["bytes"] <= cap
    assert sum(sh["count"] for sh in shards) == 30
    codes = [(sh["first_code"], sh["last_code"]) for sh in shards]
    assert codes == sorted(codes)

    catalog._write_manifest(out, writer, total=30, categories=[], sources=[])
    st = catalog.CatalogStore(out)
    try:
        assert st.total == 30
        rec = st.get("C0017")
        assert rec is not None and rec["mpn"] == "WIDGET-17"
        found = st.search("widget", limit=50)
        assert found["total"] == 30
        assert st.verify(sample=10).get("ok") is True
    finally:
        st.close()


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


def test_providers_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_PROVIDERS_FILE", str(tmp_path / "providers.json"))
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    for env_name in providers.PROVIDER_BY_ID["mimo"]["env"]:
        monkeypatch.delenv(env_name, raising=False)

    listing = providers.list_providers()
    assert listing["count"] >= 30
    featured = set(listing["featured"])
    assert {"deepseek", "mimo", "doubao", "glm", "kimi", "gemini", "openai", "claude",
            "grok", "qwen", "mistral", "huggingface", "minimax"} <= featured

    info = providers.set_provider("mimo", api_key="sk-secret-123456789", model="mimo-v2", make_default=True)
    assert info["has_key"] is True
    assert "sk-secret-123456789" not in json.dumps(info)
    assert info["key_masked"] and "123456789" not in info["key_masked"]
    assert info["model"] == "mimo-v2"
    assert providers.list_providers()["default"] == "mimo"

    resolved = providers.resolve("mimo")
    assert resolved["api_key"] == "sk-secret-123456789"
    assert resolved["model"] == "mimo-v2"

    # no key -> chat refuses before any HTTP call
    providers.remove_provider_key("mimo")
    assert providers.list_providers()["providers"]
    after = providers.get_provider("mimo")
    assert after["has_key"] is False
    chat_res = providers.chat([{"role": "user", "content": "ping"}], provider="mimo")
    assert chat_res["ok"] is False
    assert chat_res.get("missing_key") is True
    test_res = providers.test_provider("mimo")
    assert test_res["ok"] is False

    with pytest.raises(KeyError):
        providers.set_provider("no-such-provider", api_key="x")


def test_providers_global_catalog_coverage():
    ids = [p["id"] for p in providers.PROVIDERS]
    assert len(ids) == len(set(ids)) >= 70
    for spec in providers.PROVIDERS:
        assert spec["base_url"].startswith(("http://", "https://")), spec["id"]
        assert spec.get("models"), spec["id"]
        assert spec.get("category"), spec["id"]
    # Global, China, aggregator, local and cloud providers are all represented.
    cats = {p.get("category") for p in providers.PROVIDERS}
    assert {"国际", "国内", "聚合平台", "本地/自建", "云平台", "自定义"} <= cats
    for pid in ("openai", "claude", "gemini", "grok", "mistral", "cohere", "azure-openai", "vertex-ai",
                "openrouter", "perplexity", "meta-llama", "nvidia", "cloudflare", "databricks",
                "deepseek", "qwen", "kimi", "glm", "doubao", "minimax", "siliconflow", "modelscope",
                "ollama", "lmstudio", "vllm", "litellm", "custom"):
        assert pid in providers.PROVIDER_BY_ID
    # Azure OpenAI client gets the api-key header for its OpenAI-compatible v1 endpoint.
    cfg = {"base_url": "https://demo.openai.azure.com/openai/v1", "api_key": "az-key", "id": "azure-openai"}
    client = providers._client(cfg, timeout=5)
    assert client.default_headers.get("api-key") == "az-key"


# ---------------------------------------------------------------------------
# Tools & reasoning
# ---------------------------------------------------------------------------


def test_tools_registry_and_calculators():
    all_tools = tools.list_tools()
    names = [t["name"] for t in all_tools]
    assert len(all_tools) >= 55
    assert len(names) == len(set(names))
    assert all(t["schema"].get("type") == "object" for t in all_tools)

    groups = tools.groups_summary()
    assert len(groups) >= 8
    assert sum(g["count"] for g in groups) == len(all_tools)

    ohm = tools.run_tool("calc_ohm", {"voltage": 5, "current": 0.02})
    assert ohm["ok"] is True
    assert abs(ohm["result"]["resistance_ohm"] - 250) < 1e-6
    assert abs(ohm["result"]["power_W"] - 0.1) < 1e-6

    led = tools.run_tool("calc_led_resistor", {"vsupply": 5, "vf": 2, "current_mA": 20})
    assert led["ok"] is True
    assert abs(led["result"]["resistor_ohm"] - 150) < 1e-6
    assert abs(led["result"]["nearest_e24_ohm"] - 150) < 1e-6

    rc = tools.run_tool("calc_rc_filter", {"r": 1000, "c_value": "100nF"})
    assert rc["ok"] is True
    assert rc["result"]["fc_Hz"] == pytest.approx(1591.55, rel=1e-3)

    bad = tools.run_tool("calc_ohm", {})
    assert bad["ok"] is False and "at least two" in bad["error"]
    missing = tools.run_tool("no_such_tool", {})
    assert missing["ok"] is False and "unknown tool" in missing["error"]


def test_reasoning_offline_calculator_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    reasoning.clear_cache()
    query = "LED 限流电阻怎么算，5V 供电，LED 压降 2V，电流 20mA"
    first = reasoning.reason(query, use_web=False, use_llm=False)
    assert first["intent"] == "calculation"
    assert first["source"] == "local"
    assert first["answer"]["summary"]
    assert first["evidence"]["calculators"], "calculator fast path should produce evidence"
    assert first["answer"]["confidence"] <= 0.6
    assert first["timings_ms"].get("total") is not None
    assert not first.get("cached")

    second = reasoning.reason(query, use_web=False, use_llm=False)
    assert second.get("cached") is True
    assert second["answer"]["summary"] == first["answer"]["summary"]
    reasoning.clear_cache()


# ---------------------------------------------------------------------------
# Flow state machine (step-by-step execution)
# ---------------------------------------------------------------------------


def test_flow_state_machine(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    from app.workbench import agent_config
    agent_config.update_config({"shared": {"api_key": "sk-test-flow-key"}})

    def fake_step(_flow, step):
        if step["id"] == "drc":
            raise RuntimeError("boom")
        return {"step": step["id"]}

    monkeypatch.setattr(flow, "_run_step", fake_step)

    created = flow.create_flow("50x35mm 两层板测试", strategy="fast")
    assert created["total_steps"] == len(created["steps"]) == 8
    assert created["current_step"] == 0
    assert created["status"] == "running"
    assert all(s["status"] == "pending" for s in created["steps"])

    one = flow.advance_flow(created["id"])
    assert one["current_step"] == 1
    assert one["steps"][0]["status"] == "done"
    assert one["steps"][0]["result"] == {"step": "spec"}
    assert one["steps"][1]["status"] == "pending"

    failed = flow.run_flow_all(created["id"])
    assert failed["status"] == "error"
    drc_step = [s for s in failed["steps"] if s["id"] == "drc"][0]
    assert drc_step["status"] == "error"
    assert "boom" in drc_step["error"]

    # after fixing the failing step, one explicit retry resumes from the failed step
    monkeypatch.setattr(flow, "_run_step", lambda _f, step: {"step": step["id"]})
    retried = flow.advance_flow(created["id"])
    assert retried["status"] == "running"
    drc_retry = [s for s in retried["steps"] if s["id"] == "drc"][0]
    assert drc_retry["status"] == "done"
    assert retried["current_step"] == 5
    done = flow.run_flow_all(created["id"])
    assert done["status"] == "done"
    assert done["current_step"] == 8
    assert all(s["status"] == "done" for s in done["steps"])


# ---------------------------------------------------------------------------
# Store redaction & persistence
# ---------------------------------------------------------------------------


def test_store_redaction_and_project_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    text = r"saved to C:\Users\alice\proj\out.txt and /home/bob/x.txt and /tmp/y.bin"
    scrubbed = store.redact_paths(text)
    assert "alice" not in scrubbed and "bob" not in scrubbed and "/tmp/y.bin" not in scrubbed
    assert "<workspace>" in scrubbed

    payload = store.public({
        "path": r"C:\Users\alice\secret.json",
        "unix": "/Users/bob/private/file",
        "url": "https://example.com/product/C8734",
        "plain": "普通文本",
        "nested": [{"p": r"D:\work\board\gerber.zip"}],
    })
    assert payload["path"] == "<workspace>"
    assert payload["unix"] == "<workspace>"
    assert payload["url"] == "https://example.com/product/C8734"
    assert payload["plain"] == "普通文本"
    assert payload["nested"][0]["p"] == "<workspace>"

    saved = store.save_project({
        "id": "prj_test1",
        "prompt": "测试板",
        "title": "测试项目",
        "summary": {"components": 10, "nets": 5, "drc_clean": True},
    })
    assert saved["location"] == "projects/prj_test1"
    got = store.get_project("prj_test1")
    assert got is not None and got["title"] == "测试项目"
    listed = store.list_projects()
    assert any(p["id"] == "prj_test1" and p["title"] == "测试板" for p in listed)
    assert store.delete_project("prj_test1") is True
    assert store.get_project("prj_test1") is None


# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------


def test_mcp_server_is_template_free():
    init = mcp_server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["protocolVersion"]
    assert "tools" in init["result"]["capabilities"]

    listed = mcp_server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = [t["name"] for t in listed["result"]["tools"]]
    assert len(names) >= 55
    assert "calc_ohm" in names and "catalog_search" in names

    called = mcp_server.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "calc_ohm", "arguments": {"voltage": 3.3, "current": 0.01}},
    })
    assert called["result"]["isError"] is False
    payload = json.loads(called["result"]["content"][0]["text"])
    assert payload["resistance_ohm"] == pytest.approx(330.0)

    prompts = mcp_server.handle_request({"jsonrpc": "2.0", "id": 4, "method": "prompts/list"})
    assert prompts["result"] == {"prompts": []}
    resources = mcp_server.handle_request({"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
    assert resources["result"] == {"resources": []}

    unknown = mcp_server.handle_request({"jsonrpc": "2.0", "id": 6, "method": "nope/nope"})
    assert unknown["error"]["code"] == -32601


# ---------------------------------------------------------------------------
# HTTP API (workbench router)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(wb_api.router)
    return TestClient(app)


def test_api_health_tools_and_catalog(client: TestClient):
    health = client.get("/api/wb/health")
    assert health.status_code == 200
    body = health.json()
    assert body.get("ok") is True
    assert "C:\\\\Users" not in health.text and "/Users/" not in health.text

    tools_res = client.get("/api/wb/tools")
    assert tools_res.status_code == 200
    data = tools_res.json()
    assert data["count"] >= 55
    assert len(data["groups"]) >= 8
    assert len(data["tools"]) == data["count"]

    run = client.post("/api/wb/tools/calc_ohm/run", json={"args": {"voltage": 5, "current": 0.02}})
    assert run.status_code == 200
    run_body = run.json()
    assert run_body["ok"] is True
    assert run_body["result"]["resistance_ohm"] == pytest.approx(250.0)

    missing = client.post("/api/wb/tools/no_such_tool/run", json={"args": {}})
    assert missing.status_code == 404

    stats = client.get("/api/wb/catalog/stats")
    assert stats.status_code == 200
    st = stats.json()
    assert st["format"] == "lcscat/1"
    assert st["memory_budget_bytes"] == 100 * 1024 * 1024
    if st.get("available"):
        assert st["shard_count"] >= 1
        assert st["largest_shard_bytes"] <= catalog.MAX_SHARD_BYTES
        assert all(sh["bytes"] <= catalog.MAX_SHARD_BYTES for sh in st["shards"])
        assert st["cache"]["max_bytes"] <= st["memory_budget_bytes"] // 2
        part = client.get("/api/wb/catalog/part/C8734")
        assert part.status_code == 200
        assert part.json()["code"] == "C8734"
        search = client.get("/api/wb/catalog/search", params={"q": "STM32F103C8T6", "limit": 3})
        assert search.status_code == 200
        sr = search.json()
        assert sr["returned"] <= 3
        assert "C:\\\\Users" not in search.text and "/Users/" not in search.text


def test_api_providers_never_leak_raw_keys(client: TestClient):
    resp = client.get("/api/wb/providers")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 30
    assert len(data["providers"]) == data["count"]
    for p in data["providers"]:
        assert "api_key" not in p
        assert "key_masked" in p and "has_key" in p


def test_api_overview_and_mcp(client: TestClient):
    ov = client.get("/api/wb/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert data["tools"] >= 55
    assert data["providers"]["total"] >= 70
    assert "examples" not in data
    assert "C:\\\\Users" not in ov.text and "/Users/" not in ov.text

    # All project instances/examples were removed.
    assert client.get("/api/wb/examples").status_code == 404
    assert client.get("/api/wb/examples/ex_env_sensor_node").status_code == 404

    info = client.get("/api/wb/mcp/info")
    assert info.status_code == 200
    rpc = client.post("/api/wb/mcp/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})
    assert rpc.status_code == 200
    assert rpc.json()["result"] == {"prompts": []}

    sessions = client.get("/api/wb/agent/sessions")
    assert sessions.status_code == 200
    assert isinstance(sessions.json()["sessions"], list)


def test_board_creation_requires_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(wb_api.router)
    c = TestClient(app)

    flow_res = c.post("/api/wb/flows", json={"prompt": "40x30mm 双层板 STM32F103", "strategy": "fast"})
    assert flow_res.status_code == 403
    assert flow_res.json()["detail"]["code"] == "api_key_required"

    tool_res = c.post("/api/wb/tools/pcb_full_flow/run", json={"args": {"prompt": "40x30mm 双层板 STM32F103"}})
    assert tool_res.status_code == 403
    assert tool_res.json()["detail"]["code"] == "api_key_required"

    # Pure local calculator stays available without any key.
    calc_res = c.post("/api/wb/tools/calc_ohm/run", json={"args": {"voltage": 5, "current": 0.02}})
    assert calc_res.status_code == 200 and calc_res.json()["ok"] is True

    # After configuring a key in the temp data dir, board flow creation is allowed.
    from app.workbench import agent_config
    agent_config.update_config({"shared": {"api_key": "sk-test-gate-key"}})
    flow_ok = c.post("/api/wb/flows", json={"prompt": "40x30mm 双层板 STM32F103", "strategy": "fast"})
    assert flow_ok.status_code == 200 and flow_ok.json()["id"].startswith("flow_")


# ---------------------------------------------------------------------------
# Legacy CLI bridge
# ---------------------------------------------------------------------------


def test_legacy_bridge_lists_and_runs_commands():
    listing = legacy_cli.list_commands()
    if not listing.get("available"):
        pytest.skip("legacy hw_audit-cli directory not present")
    names = {c["name"] for c in listing["commands"]}
    assert listing["count"] >= 50
    assert "calc" in names and "engine" in names

    started = time.perf_counter()
    res = legacy_cli.run("engine list", timeout=40)
    assert res["ok"] is True, res
    assert res["exit_code"] == 0
    assert res["stdout"].strip()
    # output must be redacted: no absolute local paths leak through the bridge
    for chunk in (res["stdout"], res["stderr"]):
        assert "C:\\\\Users" not in chunk
        assert "/Users/" not in chunk and "/home/" not in chunk
    assert time.perf_counter() - started < 40


def test_pcb_routing_rip_up_and_drc_extras(tmp_path, monkeypatch):
    monkeypatch.setenv("WB_DATA_DIR", str(tmp_path))
    from app.workbench import agent_config
    agent_config.update_config({"shared": {"api_key": "sk-test-pcb-key"}})
    prompt = "做一个 40x30mm 双层板，STM32F103，两个 LED，SWD 接口"
    route = tools.run_tool("pcb_route", {"prompt": prompt, "strategy": "quality", "rip_up_passes": 2})
    assert route["ok"] is True
    rs = route["result"]["summary"]
    assert "rip_up_passes" in rs and rs["passes"] >= 1
    assert rs["routed_connections"] <= rs["total_connections"]

    drc = tools.run_tool("pcb_drc", {"prompt": prompt, "drc_options": {"check_dangling_traces": True, "max_vias_per_net": 40}})
    assert drc["ok"] is True
    assert drc["result"]["rules"]["drc_options"]["check_dangling_traces"] is True
    assert isinstance(drc["result"]["counts_by_rule"], dict)

    score = tools.run_tool("pcb_manufacturability", {"prompt": prompt})
    assert score["ok"] is True
    assert 0 <= score["result"]["score"] <= 100
    assert score["result"]["grade"] in ("A", "B", "C", "D")
    assert score["result"]["metrics"]["total_connections"] > 0
    assert score["result"]["recommendations"]


def test_jlcparts_cache_import_merges_only_new_codes(tmp_path: Path):
    assert import_jlcparts._first_price("1-199:0.0116,200-599:0.0092") == "0.0116"
    assert import_jlcparts._first_price("0.3418") == "0.3418"
    assert import_jlcparts._first_price("") == ""

    cache_path = tmp_path / "cache.sqlite3"
    c = sqlite3.connect(cache_path)
    c.execute("CREATE TABLE jlc_components (lcsc INTEGER PRIMARY KEY, present INTEGER, mfr TEXT, "
              "manufacturer TEXT, category TEXT, subcategory TEXT, package TEXT, description TEXT, "
              "stock INTEGER, price TEXT, library_type TEXT)")
    c.execute("CREATE TABLE lcsc_components (lcsc INTEGER PRIMARY KEY)")
    c.execute("INSERT INTO jlc_components VALUES (1002,1,'LM2596S','TI','Power','Regulators','TO-263','desc',500,'1-99:0.5,100-:0.4','base')")
    c.execute("INSERT INTO jlc_components VALUES (1003,1,'ABC','Brand','Resistors','','0603','',10,'0.01','expand')")
    c.execute("INSERT INTO lcsc_components VALUES (1004)")
    c.commit()
    c.close()

    staging_path = tmp_path / "staging.sqlite3"
    catalog.open_staging(staging_path)
    s = sqlite3.connect(staging_path)
    s.execute("INSERT INTO parts (code, mpn, source) VALUES ('C1002','EXISTING','jlc_api_enum')")
    s.commit()
    s.close()

    res = import_jlcparts.import_cache(cache_path, staging_path, chunk_size=1)
    assert res["before"] == 1
    assert res["added"] == 2
    assert res["total"] == 3
    s = sqlite3.connect(staging_path)
    assert s.execute("SELECT mpn FROM parts WHERE code='C1002'").fetchone()[0] == "EXISTING"
    assert s.execute("SELECT price FROM parts WHERE code='C1003'").fetchone()[0] == "0.01"
    assert s.execute("SELECT source FROM parts WHERE code='C1004'").fetchone()[0] == import_jlcparts.SOURCE
    s.close()
