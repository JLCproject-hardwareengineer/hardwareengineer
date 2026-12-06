"""Tool registry shared by the CLI, the IDE and the agent router.

Every tool declares a JSON-Schema parameter object and a risk level. Read tools run immediately; write tools return
``pending_confirmation`` unless the caller passes ``confirm=True``. Handlers never prompt by themselves, so the same
code works from a terminal, the browser IDE and tests.

Audit tools delegate to :mod:`hw_audit.audit.service`, so an ``auto`` source can prefer a live snapshot and fall back
to disk with the fallback recorded in the report instead of pretending the data came from the live editor.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .agent import calc
from .audit.report import build_report, render_text
from .audit.service import load_snapshot, run_loaded_audit
from .bridge.gateway import BridgeClient
from .catalog import copy_cbb, search as search_catalog
from .errors import HwAuditError, ProjectNotFoundError
from .graph import build_graph
from .i18n import tr
from .workspace import detect_project as detect_workspace_project
from .workspace import resolve_in

READ = "read"
WRITE = "write"
MAX_WRITE_BYTES = 5 * 1024 * 1024
MAX_READ_BYTES = 10 * 1024 * 1024


@dataclass
class ToolContext:
    workspace: Path
    project: str | None = None
    bom: str | None = None
    source: str = "auto"
    bridge: BridgeClient = field(default_factory=BridgeClient)
    llm: Any = None

    def resolve(self, rel: str | Path | None = None) -> Path:
        return resolve_in(self.workspace, rel)

    def project_path(self) -> str:
        if self.project:
            return str(self.resolve(self.project))
        found = detect_workspace_project(self.workspace)
        if found is None:
            raise ProjectNotFoundError("project_none_detected", path=str(self.workspace))
        return str(found)

    def resolve_project(self, args: dict[str, Any]) -> str | None:
        value = args.get("project") or self.project
        if value in (None, ""):
            return None
        return str(self.resolve(value))

    def resolve_bom(self, args: dict[str, Any]) -> str | None:
        value = args.get("bom") or self.bom
        if value in (None, ""):
            return None
        return str(self.resolve(value))


@dataclass
class ToolSpec:
    name: str
    group: str
    risk: str
    title: dict[str, str]
    description: dict[str, str]
    parameters: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any], bool], dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "group": self.group, "risk": self.risk, "title": self.title,
                "description": self.description, "parameters": self.parameters}


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [],
            "additionalProperties": False}


def _ok(result: Any, key: str, **params: Any) -> dict[str, Any]:
    return {"ok": True, "status": "done", "result": result, "message": tr(key, **params), "description": None}


def _error(key: str, **params: Any) -> dict[str, Any]:
    return {"ok": False, "status": "error", "result": None, "message": tr(key, **params), "description": None}


def _audit(ctx: ToolContext, args: dict[str, Any], mode: str) -> dict[str, Any]:
    project = ctx.resolve_project(args)
    if project is None:
        # A live or auto audit does not need a project path; file mode will raise a clear error inside load_snapshot.
        project = ctx.project_path() if ctx.source == "file" else None
    report, _loaded = run_loaded_audit(
        mode=mode, project=project, bom=ctx.resolve_bom(args), source=ctx.source, bridge=ctx.bridge,
        llm=ctx.llm, lang=str(args.get("lang") or "en"))
    return report


def _tool_scan(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    return _ok(_audit(ctx, args, "scan"), "tools.scan_done")


def _tool_crosscheck(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    return _ok(_audit(ctx, args, "crosscheck"), "tools.crosscheck_done")


def _tool_graph(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    project = ctx.resolve_project(args)
    if project is None:
        project = ctx.project_path() if ctx.source == "file" else None
    loaded = load_snapshot(project=project, bom=ctx.resolve_bom(args), source=ctx.source, bridge=ctx.bridge)
    return _ok(build_graph(loaded.snapshot), "tools.graph_done")


def _tool_explain(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    finding = args.get("finding")
    if not isinstance(finding, dict):
        return _error("tools.bad_args")
    if ctx.llm is None:
        return _error("tools.llm_not_configured")
    try:
        configured = list(ctx.llm.configured_providers())
    except Exception:  # noqa: BLE001
        configured = []
    if not configured:
        return _error("tools.llm_not_configured")
    from .llm.prompts import EXPLAIN_BASE, build_system_prompt
    from .llm.schemas import EXPLAIN_SCHEMA

    result = ctx.llm.complete_json(
        "explain", system=build_system_prompt(EXPLAIN_BASE, EXPLAIN_SCHEMA, str(args.get("lang") or "en")),
        user=json.dumps(finding, ensure_ascii=False)[:12000], schema=EXPLAIN_SCHEMA,
        lang=str(args.get("lang") or "en"))
    return {"ok": result.status == "ok", "status": "done" if result.status == "ok" else "error",
            "result": result.to_dict(), "message": tr("tools.explain_done") if result.status == "ok"
            else tr("tools.llm_unavailable"), "description": None}


def _tool_calc(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    name = str(args.get("name") or "")
    fn = getattr(calc, name, None)
    if not callable(fn) or name.startswith("_"):
        return _error("tools.unknown_calculator", name=name)
    params = args.get("args") or {}
    if not isinstance(params, dict):
        return _error("tools.bad_args")
    try:
        return _ok(fn(**params), "tools.calc_done", name=name)
    except (TypeError, ValueError) as exc:
        return _error("tools.calc_failed", name=name, reason=str(exc)[:200])


def _tool_parse_value(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    kind = str(args.get("kind") or "resistance")
    try:
        return _ok({"value": calc.parse_value(str(args.get("text") or ""), kind)}, "tools.parse_done")
    except ValueError as exc:
        return _error("tools.calc_failed", name="parse_value", reason=str(exc)[:200])


def _tool_catalog_search(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    client = None
    try:
        if ctx.bridge.status().get("available"):
            client = ctx.bridge
    except HwAuditError:
        client = None
    value = search_catalog(client, None, keyword=str(args.get("keyword") or ""),
                           package=str(args.get("package") or ""), in_stock=bool(args.get("inStock")))
    return {"ok": value["status"] == "ok", "status": "done" if value["status"] == "ok" else "unavailable",
            "result": value, "message": value["message"], "description": None}


def _tool_knowledge_search(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .knowledge.db import connect, search_components, search_knowledge, stats
    from .knowledge.importers import seed_knowledge

    conn = connect(workspace=ctx.workspace)
    try:
        if not stats(conn)["documents"]:
            seed_knowledge(conn)
        query = str(args.get("query") or "").strip()
        kind = str(args.get("kind") or "all")
        limit = max(1, min(int(args.get("limit") or 8), 50))
        payload: dict[str, Any] = {"query": query, "kind": kind}
        if kind in ("components", "all"):
            payload["components"] = search_components(conn, query, limit=limit) if query else []
        if kind in ("knowledge", "all"):
            payload["knowledge"] = search_knowledge(conn, query, limit=limit) if query else []
        payload["stats"] = stats(conn)
        return _ok(payload, "tools.knowledge_done")
    finally:
        conn.close()


def _tool_design_plan(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .design.generator import generate

    text = str(args.get("text") or "").strip()
    if not text:
        return _error("tools.bad_args")
    plan = generate(text, workspace=ctx.workspace)
    return _ok(plan, "tools.design_done")


def _tool_troubleshoot(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .audit.troubleshoot import troubleshoot

    project = ctx.resolve_project(args)
    if project is None:
        project = ctx.project_path() if ctx.source == "file" else None
    loaded = load_snapshot(project=project, bom=ctx.resolve_bom(args), source=ctx.source, bridge=ctx.bridge)
    drc = None
    if args.get("drc"):
        try:
            from .actions import drc as drc_action

            drc = drc_action.inspect_drc(ctx.bridge)
        except HwAuditError as exc:
            drc = {"error": exc.to_dict(), "ok": False, "verdict": "unavailable"}
    value = troubleshoot(loaded, lang=str(args.get("lang") or "en"),
                         limit=max(1, min(int(args.get("limit") or 12), 100)), drc=drc)
    return _ok(value, "tools.troubleshoot_done")


def _tool_bridge_status(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    value = ctx.bridge.status()
    return {"ok": bool(value["available"]), "status": "done", "result": value, "message": value["hint"],
            "description": None}


def _tool_bridge_ping(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    try:
        value = ctx.bridge.ping()
    except HwAuditError as exc:
        return {"ok": False, "status": "error", "result": exc.to_dict(),
                "message": exc.to_dict()["message"], "description": None}
    return {"ok": bool(value["ok"]), "status": "done", "result": value, "message": tr("bridge.ping_ok"),
            "description": None}


def _tool_capabilities(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .audit.live import probe_capabilities

    try:
        return _ok(probe_capabilities(ctx.bridge), "tools.capabilities_done")
    except HwAuditError as exc:
        return {"ok": False, "status": "error", "result": exc.to_dict(), "message": exc.to_dict()["message"],
                "description": None}


def _tool_preflight(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    value = ctx.bridge.preflight().to_dict()
    return {"ok": bool(value["ok"]), "status": "done", "result": value,
            "message": tr("tools.preflight_done"), "description": None}


def _tool_read_file(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    path = ctx.resolve(str(args.get("path") or ""))
    if not path.is_file():
        return _error("error.file_missing", path=str(args.get("path")))
    if path.stat().st_size > MAX_READ_BYTES:
        return _error("error.file_too_large", path=str(args.get("path")), limit=MAX_READ_BYTES)
    raw = path.read_bytes()
    binary = b"\x00" in raw[:2048]
    text = "" if binary else raw.decode("utf-8-sig", errors="replace")
    return _ok({"path": str(args["path"]), "size": len(raw), "binary": binary, "text": text,
                "sha256": hashlib.sha256(raw).hexdigest()}, "tools.read_done")


def _tool_list_files(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    directory = ctx.resolve(str(args.get("path") or ""))
    if not directory.is_dir():
        return _error("error.not_found")
    entries = []
    for item in sorted(directory.iterdir(), key=lambda value: (value.is_file(), value.name.lower()))[:500]:
        entries.append({"name": item.name, "path": str(item.relative_to(ctx.workspace)),
                        "directory": item.is_dir(), "size": item.stat().st_size if item.is_file() else None})
    return _ok({"path": str(args.get("path") or "."), "entries": entries}, "tools.list_done")


def _tool_workspace_search(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    import re

    pattern = str(args.get("pattern") or "")
    if not pattern:
        return _error("tools.bad_args")
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        return _error("tools.calc_failed", name="search", reason=str(exc)[:160])
    matches: list[dict[str, Any]] = []
    suffixes = {".py", ".js", ".ts", ".json", ".md", ".txt", ".csv", ".esch2", ".epcb2", ".eprj3"}
    for path in ctx.workspace.rglob("*"):
        if len(matches) >= 200:
            break
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                matches.append({"path": str(path.relative_to(ctx.workspace)), "line": number,
                                "text": line.strip()[:240]})
                if len(matches) >= 200:
                    break
    return _ok({"pattern": pattern, "matches": matches}, "tools.search_done")


def _tool_check_all(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .checkall import run_check

    payload = run_check(ctx.workspace, project=ctx.project, bom=ctx.bom, source=ctx.source,
                        llm=ctx.llm, include_drc=bool(args.get("drc")))
    return _ok(payload, "tools.check_done")


def _tool_netlist(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    project = ctx.resolve_project(args) or ctx.project_path()
    loaded = load_snapshot(project=project, bom=ctx.resolve_bom(args), source=ctx.source, bridge=ctx.bridge)
    sch = loaded.snapshot.schematic
    nets: dict[str, list[str]] = {}
    components = []
    if sch:
        for designator, comp in sorted(sch.components.items()):
            components.append({"designator": designator, "value": comp.value, "footprint": comp.footprint,
                               "pins": {pin.number: pin.net for pin in comp.pins}})
            for pin in comp.pins:
                if pin.net:
                    nets.setdefault(pin.net, []).append(f"{designator}.{pin.number}")
    return _ok({"project": loaded.snapshot.project, "source": loaded.used, "components": components,
                "nets": {key: sorted(value) for key, value in nets.items()}}, "tools.netlist_done")


def _tool_model_status(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
    from .modelconfig import describe_active, merged_environment, status_rows

    env = merged_environment(ctx.workspace)
    return _ok({"active": describe_active(ctx.workspace),
                "providers": status_rows(ctx.workspace, env=env)}, "tools.model_done")


def _tool_design_led(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from .circuits import led as led_circuit

    text = str(args.get("text") or "").strip()
    target = ctx.resolve(str(args.get("out") or "projects"))
    try:
        result = led_circuit.make_led(text, target, supply=args.get("supply"), color=args.get("color"),
                                      current=args.get("current"), count=args.get("count"),
                                      topology=args.get("topology"), open_after=bool(args.get("open")),
                                      overwrite=bool(args.get("overwrite")))
    except (OSError, ValueError) as exc:
        return {"ok": False, "status": "error", "result": None, "message": str(exc)[:240], "description": None}
    if not result.get("ok"):
        return {"ok": False, "status": "error", "result": result,
                "message": (result.get("message") or {}).get(str(args.get("lang") or "en")) or "generation failed",
                "description": None}
    return {"ok": True, "status": "done", "result": result, "message": "LED project generated", "description": None}


def _tool_fix_all(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from .fixall import run as run_fixall

    project = ctx.resolve_project(args) or ctx.project_path()
    return run_fixall(project, ctx.resolve_bom(args), source=ctx.source, confirm=True,
                      max_findings=int(args.get("maxFindings") or 100))


def _write_tool(name: str, group: str, title_key: str, desc_key: str, parameters: dict[str, Any],
                handler: Callable[[ToolContext, dict[str, Any]], dict[str, Any]]) -> ToolSpec:
    def wrapped(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
        if not confirm:
            return {"ok": False, "status": "pending_confirmation", "result": None,
                    "message": tr("tools.confirmation_required"), "description": tr(desc_key, **args)}
        try:
            value = handler(ctx, args)
            if isinstance(value, dict) and value.get("ok") is False:
                return {"ok": False, "status": str(value.get("status") or "error"), "result": value,
                        "message": value.get("message") or tr("tools.write_failed"), "description": None}
            return _ok(value, "tools.write_done")
        except (HwAuditError, OSError, ValueError) as exc:
            detail = exc.to_dict()["message"] if isinstance(exc, HwAuditError) else str(exc)[:300]
            return {"ok": False, "status": "error", "result": None,
                    "message": tr("tools.write_failed", reason=detail), "description": None}

    return ToolSpec(name=name, group=group, risk=WRITE, title=tr(title_key), description=tr(desc_key),
                    parameters=parameters, handler=wrapped)


def _write_tool_literal(name: str, group: str, title: dict[str, str], description: dict[str, str],
                        parameters: dict[str, Any],
                        handler: Callable[[ToolContext, dict[str, Any]], dict[str, Any]]) -> ToolSpec:
    def wrapped(ctx: ToolContext, args: dict[str, Any], confirm: bool) -> dict[str, Any]:
        if not confirm:
            return {"ok": False, "status": "pending_confirmation", "result": None,
                    "message": tr("tools.confirmation_required"), "description": description}
        try:
            value = handler(ctx, args)
            if isinstance(value, dict) and value.get("ok") is False:
                return {"ok": False, "status": str(value.get("status") or "error"), "result": value,
                        "message": value.get("message") or description, "description": description}
            return {"ok": True, "status": "done", "result": value, "message": tr("tools.write_done"),
                    "description": description}
        except (HwAuditError, OSError, ValueError) as exc:
            detail = exc.to_dict()["message"] if isinstance(exc, HwAuditError) else str(exc)[:300]
            return {"ok": False, "status": "error", "result": None,
                    "message": tr("tools.write_failed", reason=detail), "description": description}

    return ToolSpec(name=name, group=group, risk=WRITE, title=title, description=description,
                    parameters=parameters, handler=wrapped)


def _tool_write_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    path = ctx.resolve(str(args["path"]))
    text = str(args.get("text") or "")
    if len(text.encode("utf-8")) > MAX_WRITE_BYTES:
        raise ValueError("file exceeds write limit")
    expected = args.get("expectedSha256")
    if expected is not None and path.exists():
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != expected:
            raise ValueError("conflict: file changed on disk")
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    if path.exists():
        backup_path = path.with_suffix(path.suffix + f".{time.strftime('%Y%m%d-%H%M%S')}.bak")
        path.replace(backup_path)
        backup = str(backup_path)
    path.write_text(text, encoding="utf-8", newline="")
    return {"path": str(args["path"]), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "backup": backup}


def _tool_export_report(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    report = _audit(ctx, args, str(args.get("mode") or "crosscheck"))
    rel = str(args.get("out") or "hw-audit-report.json")
    target = ctx.resolve(rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": rel, "findings": report["summary"]["findings"]}


def _tool_copy_cbb(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return copy_cbb(ctx.bridge, None, device_uuid=str(args["deviceUuid"]), library_uuid=str(args["libraryUuid"]),
                    target_library_uuid=str(args["targetLibraryUuid"]),
                    new_name=str(args.get("newName") or ""),
                    target_classification=args.get("classification"))


def _tool_run_code(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    code = str(args.get("code") or "")
    if not code.strip():
        raise ValueError("empty code")
    return ctx.bridge.execute(code, write=True)


CALCULATORS = ("ohm_law", "voltage_divider", "led_resistor", "ldo_dissipation", "buck_inductor",
               "buck_output_ripple", "capacitor_reactance", "rc_lowpass", "crystal_load_caps", "i2c_pullup",
               "trace_width_ipc2152", "microstrip_z0", "diff_microstrip_z", "resistor_e_series",
               "series_resistance", "parallel_resistance", "adc_resolution", "battery_life", "opamp_gain",
               "copper_weight", "unit_convert", "thermal_junction", "power_budget")


def build_registry() -> list[ToolSpec]:
    project_props = {"project": {"type": "string", "description": "Project path relative to the workspace"},
                     "bom": {"type": "string", "description": "BOM CSV path relative to the workspace"}}
    return [
        ToolSpec("audit.scan", "audit", READ, tr("tools.audit_scan.title"), tr("tools.audit_scan.desc"),
                 _schema({**project_props}), _tool_scan),
        ToolSpec("audit.crosscheck", "audit", READ, tr("tools.audit_crosscheck.title"),
                 tr("tools.audit_crosscheck.desc"), _schema({**project_props}), _tool_crosscheck),
        ToolSpec("audit.graph", "audit", READ, tr("tools.graph.title"), tr("tools.graph.desc"),
                 _schema({**project_props}), _tool_graph),
        ToolSpec("audit.explain", "audit", READ, tr("tools.explain.title"), tr("tools.explain.desc"),
                 _schema({"finding": {"type": "object"}, "lang": {"type": "string", "enum": ["zh", "en"]}},
                         ["finding"]), _tool_explain),
        ToolSpec("bom.parse", "bom", READ, tr("tools.bom_parse.title"), tr("tools.bom_parse.desc"),
                 _schema({"path": {"type": "string"}}, ["path"]),
                 lambda ctx, a, c: _ok(_parse_bom(ctx, a), "tools.bom_parse_done")),
        ToolSpec("calc.run", "calc", READ, tr("tools.calc.title"), tr("tools.calc.desc"),
                 _schema({"name": {"type": "string", "enum": list(CALCULATORS)},
                          "args": {"type": "object"}}, ["name"]), _tool_calc),
        ToolSpec("calc.parse_value", "calc", READ, tr("tools.parse_value.title"), tr("tools.parse_value.desc"),
                 _schema({"text": {"type": "string"},
                          "kind": {"type": "string", "enum": ["resistance", "capacitance", "inductance", "voltage",
                                                              "current", "frequency", "power", "length", "time"]}},
                         ["text"]), _tool_parse_value),
        ToolSpec("catalog.search", "catalog", READ, tr("tools.catalog_search.title"),
                 tr("tools.catalog_search.desc"),
                 _schema({"keyword": {"type": "string"}, "package": {"type": "string"},
                          "inStock": {"type": "boolean", "default": False}}), _tool_catalog_search),
        ToolSpec("knowledge.search", "knowledge", READ, tr("tools.knowledge_search.title"),
                 tr("tools.knowledge_search.desc"),
                 _schema({"query": {"type": "string"},
                          "kind": {"type": "string", "enum": ["all", "components", "knowledge"]},
                          "limit": {"type": "integer", "minimum": 1, "maximum": 50}}), _tool_knowledge_search),
        ToolSpec("design.plan", "design", READ, tr("tools.design_plan.title"), tr("tools.design_plan.desc"),
                 _schema({"text": {"type": "string"}}, ["text"]), _tool_design_plan),
        ToolSpec("troubleshoot.run", "audit", READ, tr("tools.troubleshoot.title"), tr("tools.troubleshoot.desc"),
                 _schema({"project": {"type": "string"}, "bom": {"type": "string"},
                          "source": {"type": "string", "enum": ["auto", "file", "live"]},
                          "drc": {"type": "boolean", "default": False},
                          "limit": {"type": "integer", "minimum": 1, "maximum": 100}}), _tool_troubleshoot),
        ToolSpec("bridge.status", "bridge", READ, tr("tools.bridge_status.title"), tr("tools.bridge_status.desc"),
                 _schema({}), _tool_bridge_status),
        ToolSpec("bridge.ping", "bridge", READ, tr("tools.bridge_ping.title"), tr("tools.bridge_ping.desc"),
                 _schema({}), _tool_bridge_ping),
        ToolSpec("bridge.capabilities", "bridge", READ, tr("tools.capabilities.title"),
                 tr("tools.capabilities.desc"), _schema({}), _tool_capabilities),
        ToolSpec("bridge.preflight", "bridge", READ, tr("tools.preflight.title"), tr("tools.preflight.desc"),
                 _schema({}), _tool_preflight),
        ToolSpec("workspace.read_file", "workspace", READ, tr("tools.read_file.title"), tr("tools.read_file.desc"),
                 _schema({"path": {"type": "string"}}, ["path"]), _tool_read_file),
        _write_tool("workspace.write_file", "workspace", "tools.write_file.title", "tools.write_file.desc",
                    _schema({"path": {"type": "string"}, "text": {"type": "string"},
                             "expectedSha256": {"type": ["string", "null"]}}, ["path", "text"]), _tool_write_file),
        _write_tool("report.export", "report", "tools.export.title", "tools.export.desc",
                    _schema({"mode": {"type": "string", "enum": ["scan", "crosscheck"]},
                             "out": {"type": "string"}, **project_props}), _tool_export_report),
        _write_tool("catalog.copy_cbb", "catalog", "tools.copy_cbb.title", "tools.copy_cbb.desc",
                    _schema({"deviceUuid": {"type": "string"}, "libraryUuid": {"type": "string"},
                             "targetLibraryUuid": {"type": "string"}, "newName": {"type": "string"},
                             "classification": {"type": "array", "items": {"type": "string"}}},
                            ["deviceUuid", "libraryUuid", "targetLibraryUuid"]), _tool_copy_cbb),
        _write_tool("eda.run_code", "eda", "tools.run_code.title", "tools.run_code.desc",
                    _schema({"code": {"type": "string"}}, ["code"]), _tool_run_code),
        ToolSpec("project.check", "project", READ,
                 {"zh": "检查全部任务", "en": "Check all tasks"},
                 {"zh": "运行环境、模型、桥接、工程、结构扫描、交叉核对与电路意图检查。",
                  "en": "Run environment, model, bridge, project, scan, crosscheck and circuit-intent checks."},
                 _schema({"drc": {"type": "boolean", "default": False}}), _tool_check_all),
        ToolSpec("project.netlist", "project", READ,
                 {"zh": "导出网表", "en": "Export netlist"},
                 {"zh": "从文件或实时快照生成规范化网表。", "en": "Build a normalized netlist from file or live data."},
                 _schema({**project_props}), _tool_netlist),
        ToolSpec("model.status", "model", READ,
                 {"zh": "模型框架状态", "en": "Model framework status"},
                 {"zh": "列出已配置的模型提供商、活动模型与路由。",
                  "en": "List configured providers, the active model and route overrides."},
                 _schema({}), _tool_model_status),
        ToolSpec("workspace.list_files", "workspace", READ,
                 {"zh": "浏览工作区文件", "en": "List workspace files"},
                 {"zh": "列出目录内容及大小。", "en": "List directory entries with sizes."},
                 _schema({"path": {"type": "string"}}), _tool_list_files),
        ToolSpec("workspace.search", "workspace", READ,
                 {"zh": "搜索工作区", "en": "Search workspace"},
                 {"zh": "在源码/文本/工程记录中按正则搜索。",
                  "en": "Regex-search source, text and project record files."},
                 _schema({"pattern": {"type": "string"}}, ["pattern"]), _tool_workspace_search),
        _write_tool_literal("design.led", "design",
                            {"zh": "生成 LED 电路工程", "en": "Generate LED circuit project"},
                            {"zh": "计算限流电阻并写出含原理图、PCB、BOM 的 EasyEDA Pro 工程。",
                             "en": "Calculate the series resistor and write an EasyEDA Pro project with schematic, PCB and BOM."},
                            _schema({"text": {"type": "string"}, "supply": {"type": "number"},
                                     "color": {"type": "string"}, "current": {"type": "number"},
                                     "count": {"type": "integer", "minimum": 1, "maximum": 6},
                                     "topology": {"type": "string"}, "out": {"type": "string"},
                                     "overwrite": {"type": "boolean", "default": False},
                                     "open": {"type": "boolean", "default": False},
                                     "lang": {"type": "string"}}, ["text"]), _tool_design_led),
        _write_tool_literal("fix.all", "repair",
                            {"zh": "批量自动修复", "en": "Batch auto-fix"},
                            {"zh": "按原理图意图修复 PCB 焊盘网络与 BOM 字段，带回读、回滚和复验。",
                             "en": "Repair pad nets and BOM fields from schematic intent with read-back, rollback and revalidation."},
                            _schema({"maxFindings": {"type": "integer", "minimum": 1, "maximum": 500},
                                     **project_props}), _tool_fix_all),
    ]


def _parse_bom(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from .eprj.bom import read_bom

    doc = read_bom(ctx.resolve(str(args["path"])))
    return {"source": doc.source, "rows": [{"line": r.line, "designators": r.designators, "fields": r.fields,
                                            "dnp": r.dnp} for r in doc.rows],
            "columns": doc.columns, "issues": [i.to_dict() for i in doc.issues]}


TOOL_CACHE: list[ToolSpec] | None = None


def registry() -> list[ToolSpec]:
    global TOOL_CACHE
    if TOOL_CACHE is None:
        TOOL_CACHE = build_registry()
    return TOOL_CACHE


def find_tool(name: str) -> ToolSpec | None:
    return next((tool for tool in registry() if tool.name == name), None)


def run_tool(name: str, args: dict[str, Any], ctx: ToolContext, *, confirm: bool = False) -> dict[str, Any]:
    tool = find_tool(name)
    if tool is None:
        return _error("tools.unknown_tool", name=name)
    missing = [key for key in tool.parameters.get("required", []) if key not in args]
    if missing:
        return _error("tools.missing_args", fields=", ".join(missing))
    return tool.handler(ctx, args, confirm)


def findings_by_id(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    findings = report.get("findings") or []
    return {f["id"]: f for f in findings}


def explain_report(report: dict[str, Any], ctx: ToolContext, lang: str = "en", limit: int = 8) -> dict[str, Any]:
    """Attach LLM explanations to the first findings; never blocks the report when the LLM is unavailable."""
    if ctx.llm is None:
        report["llm"] = {"status": "offline", "reason": tr("llm.not_configured")}
        return report
    from .llm.prompts import EXPLAIN_BASE, build_system_prompt
    from .llm.schemas import EXPLAIN_SCHEMA

    attached = 0
    providers: list[str] = []
    for finding in report.get("findings", [])[:limit]:
        result = ctx.llm.complete_json(
            "explain", system=build_system_prompt(EXPLAIN_BASE, EXPLAIN_SCHEMA, lang),
            user=json.dumps(finding, ensure_ascii=False)[:12000], schema=EXPLAIN_SCHEMA, lang=lang)
        finding["explanation"] = result.data if result.status == "ok" else None
        if result.status == "ok" and result.provider and result.provider not in providers:
            providers.append(result.provider)
        attached += 1 if result.status == "ok" else 0
    report["llm"] = {"status": "ok" if attached else "unavailable", "attached": attached,
                     "providers": providers}
    return report


def text_report(report: dict[str, Any], lang: str = "en") -> str:
    return render_text(report, lang)
