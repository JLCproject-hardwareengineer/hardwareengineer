"""``hw-audit`` command line interface.

The CLI is a thin, testable shell over the same services the terminal workbench, the audit engine and the agent use:

* ``led``        – generate a complete EasyEDA Pro LED circuit project.
* ``model``      – configure the AI model framework (providers, models, routes).
* ``check``      – run every environment/project/audit task in one pass.
* ``fix``        – plan or apply safe batch repairs (dry-run by default).
* ``studio`` / ``shell`` – terminal workbench and interactive shell.
* ``bridge``     – discover / ping / preflight the Run API Gateway.
* ``catalog``    – search the library and copy a device (confirm-gated).
* ``scan``       – schematic structure audit (read-only).
* ``crosscheck`` – schematic ↔ PCB ↔ BOM ↔ variant audit (read-only).
* ``draw``       – declarative schematic drawing (dry-run by default).
* ``route``      – PCB auto-routing (analysis-only preview by default; irreversible).
* ``repair``     – apply a finding repair (dry-run by default, verify + rollback).
* ``panel``      – write a self-contained HTML report; optional EDA iframe.
* ``tools``      – list or run a registered tool.
* ``calc``       – run an electronics calculator or parse a value.
* ``doctor``     – report environment / bridge / locale health.

Exit codes are stable: ``0`` success, ``1`` audit threshold reached, ``2`` usage/config/audit error,
``3`` bridge unavailable or model test failed, ``4`` repair error, ``5`` action (draw/route) error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__, ui
from .actions import draw as draw_action
from .actions import drc as drc_action
from .actions import panel as panel_action
from .actions import route as route_action
from .agent import calc as calc_module
from .agent.router import chat as agent_chat
from .audit.live import probe_capabilities
from .audit.report import exit_code_for, persist_report, report_dir_for
from .audit.service import LoadedSnapshot, load_snapshot, run_loaded_audit
from .bridge.gateway import BridgeClient
from .catalog import copy_cbb, search as catalog_search
from .checkall import run_check
from .circuits import led as led_circuit
from .errors import HwAuditError
from .fixall import render_plan as render_fix_plan
from .fixall import run as run_fixall
from .graph import build_graph
from .i18n import localize, normalize_lang, t, tr
from .llm.client import LLMClient
from .modelconfig import (
    describe_active,
    environment_lines,
    load_state,
    merged_environment,
    model_catalog,
    remove_provider,
    save_provider,
    set_active,
    status_rows,
    test_provider,
)
from .repair.backends import FileRepairBackend, LiveDrcBackend, LiveRepairBackend
from .repair.executor import apply_repairs
from .repair.plans import plans_for_finding
from .tools import ToolContext, registry, run_tool
from .workspace import detect_project, resolve_in

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2
EXIT_BRIDGE = 3
EXIT_REPAIR = 4
EXIT_ACTION = 5


# ---------------------------------------------------------------------------------------------------------------
# output helpers
# ---------------------------------------------------------------------------------------------------------------
def _dump(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _emit(args: argparse.Namespace, payload: Any, text: str | None = None) -> None:
    if getattr(args, "json", False) or text is None:
        _dump(payload)
    else:
        print(text)


def _fail(args: argparse.Namespace, exc: HwAuditError) -> int:
    payload = exc.to_dict()
    if getattr(args, "json", False):
        _dump({"error": payload, "exitCode": exc.exit_code})
    else:
        sys.stderr.write(t(exc.key, getattr(args, "lang", "en"), **exc.params) + "\n")
        sys.stderr.write(f"[{payload['code']}]\n")
    return int(exc.exit_code)


def _lang(args: argparse.Namespace) -> str:
    return normalize_lang(getattr(args, "lang", None))


def _client(args: argparse.Namespace) -> BridgeClient:
    return BridgeClient(timeout=float(getattr(args, "timeout", 20.0)))


def _llm(args: argparse.Namespace) -> LLMClient:
    workspace = getattr(args, "workspace", None) or "."
    return LLMClient(env=merged_environment(workspace))


def _is_json(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False))


def _journal(args: argparse.Namespace, workspace: Path | None = None) -> Path:
    value = getattr(args, "journal", None)
    if value:
        return Path(value).expanduser()
    root = workspace or Path.cwd()
    return root / ".hw-audit" / "journal.jsonl"


# ---------------------------------------------------------------------------------------------------------------
# bridge
# ---------------------------------------------------------------------------------------------------------------
def cmd_bridge(args: argparse.Namespace) -> int:
    client = _client(args)
    try:
        if args.bridge_command == "status":
            value = client.status()
            lines = [t("bridge.connected" if value["available"] else "bridge.not_available", _lang(args)),
                     t("bridge.hint.connected" if value["endpoints"] else "bridge.hint.no_bridge",
                       _lang(args), host=client.host, port_start=min(client.ports), port_end=max(client.ports))]
            for endpoint in value.get("endpoints") or []:
                lines.append(f"  {endpoint['host']}:{endpoint['port']} window={endpoint.get('windowId') or '-'}")
            _emit(args, value, "\n".join(lines))
            return EXIT_OK
        if args.bridge_command == "ping":
            value = client.ping()
            _emit(args, value, t("bridge.ping_ok" if value.get("ok") else "bridge.ping_failed", _lang(args)))
            return EXIT_OK
        if args.bridge_command == "preflight":
            value = client.preflight().to_dict()
            _emit(args, value, json.dumps(value, ensure_ascii=False, indent=2))
            return EXIT_OK if value.get("ok") else EXIT_BRIDGE
        if args.bridge_command == "capabilities":
            value = probe_capabilities(client)
            _emit(args, value, json.dumps(value, ensure_ascii=False, indent=2))
            return EXIT_OK
        raise ValueError(f"unknown bridge command {args.bridge_command}")
    except HwAuditError as exc:
        return _fail(args, exc)


# ---------------------------------------------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------------------------------------------
def cmd_catalog(args: argparse.Namespace) -> int:
    if args.catalog_command == "search":
        client = _client(args)
        value = catalog_search(client, None, keyword=args.keyword or "", package=args.package or "",
                               in_stock=bool(args.in_stock), page=args.page, per_page=args.per_page)
        if getattr(args, "json", False):
            _dump(value)
        else:
            print(value.get("message", {}).get(_lang(args)) if isinstance(value.get("message"), dict)
                  else value.get("message", ""))
            for item in value.get("items") or []:
                print(f"  {item.get('lcsc') or '-':<12} {item.get('mpn') or '-':<28} "
                      f"{item.get('package') or '-':<12} {item.get('source')}")
        return EXIT_OK if value.get("status") == "ok" else EXIT_FINDINGS

    if args.catalog_command == "copy-cbb":
        plan = {
            "deviceUuid": args.device_uuid,
            "libraryUuid": args.library_uuid,
            "targetLibraryUuid": args.target_library_uuid,
            "newName": args.name or None,
            "classification": args.classification or None,
            "conflictPolicy": "fail",
        }
        if not args.confirm:
            _emit(args, {"ok": True, "mode": "dry_run", "plan": plan,
                         "message": tr("tools.confirmation_required")},
                  tr("tools.confirmation_required")[_lang(args)])
            return EXIT_OK
        value = copy_cbb(_client(args), None, device_uuid=args.device_uuid, library_uuid=args.library_uuid,
                         target_library_uuid=args.target_library_uuid, new_name=args.name or "",
                         target_classification=args.classification)
        _emit(args, value, (value.get("message") or {}).get(_lang(args)) if isinstance(value.get("message"), dict)
              else str(value.get("message") or ""))
        return EXIT_OK if value.get("ok") else EXIT_ERROR
    raise ValueError(f"unknown catalog command {args.catalog_command}")


# ---------------------------------------------------------------------------------------------------------------
# audit
# ---------------------------------------------------------------------------------------------------------------
def _project_arg(args: argparse.Namespace) -> str | None:
    value = getattr(args, "project", None)
    return str(Path(value).expanduser()) if value not in (None, "") else None


def _render_audit_report(report: dict[str, Any], lang: str) -> None:
    from .i18n import localize as _loc

    summary = report.get("summary") or {}
    source = report.get("source") or {}
    print()
    print(ui.section(f"Audit · {report.get('mode', '?')} · source={source.get('used', '?')}"))
    print(ui.kv("project", (report.get("project") or {}).get("path") or "-", key_width=10))
    findings = report.get("findings") or []
    if findings:
        print(ui.table(
            ["SEV", "RULE", "LOCATION", "TITLE"],
            [[finding.get("severity", ""), finding.get("rule", ""), _finding_where(finding),
              _loc(finding.get("title"), lang)] for finding in findings[:80]],
            aligns=["left", "left", "left", "left"], styles=[None, "info", "muted", None]))
    else:
        print(ui.ok("no findings — project is consistent with the configured checks"))
    print()
    print(ui.kv("errors", summary.get("errors", 0), key_width=8) + "  " +
          ui.kv("warnings", summary.get("warnings", 0), key_width=10) + "  " +
          ui.kv("infos", summary.get("infos", 0), key_width=7) + "  " +
          ui.kv("findings", summary.get("findings", 0), key_width=10))
    for layer in report.get("layers") or []:
        status = {"verified": "ok", "partial": "warn", "not_verified": "skip"}.get(layer.get("status"), "skip")
        print(ui.task_row(f"layer {layer.get('id')}", status,
                          f"{layer.get('checked', 0)} checked · {_loc(layer.get('message'), lang)}"))


def cmd_audit(args: argparse.Namespace, mode: str) -> int:
    lang = _lang(args)
    try:
        report, loaded = run_loaded_audit(
            mode=mode, project=_project_arg(args), bom=getattr(args, "bom", None), source=args.source,
            bridge=_client(args), explain=bool(getattr(args, "explain", False)),
            llm=_llm(args) if getattr(args, "explain", False) else None, lang=lang)
    except HwAuditError as exc:
        return _fail(args, exc)

    out = getattr(args, "out", None)
    if out:
        target = Path(out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    saved: dict[str, str] | None = None
    if not getattr(args, "no_persist", False):
        directory = (Path(args.report_dir).expanduser() if getattr(args, "report_dir", None)
                     else report_dir_for(loaded.project_path))
        saved = persist_report(report, directory)
    if getattr(args, "json", False):
        _dump(report)
    else:
        _render_audit_report(report, lang)
        if out:
            print(t("report.written", lang=lang, path=out))
        if saved:
            print(t("report.saved", lang=lang, path=saved["report"]))
            print(t("report.latest", lang=lang, path=saved["latest"]))
    return exit_code_for(report, args.fail_on)


# ---------------------------------------------------------------------------------------------------------------
# draw / route / panel
# ---------------------------------------------------------------------------------------------------------------
def cmd_draw(args: argparse.Namespace) -> int:
    try:
        plan = draw_action.load_plan(args.plan)
        result = draw_action.apply_plan(plan, _client(args), confirm=bool(args.confirm),
                                        journal_path=_journal(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    _emit(args, result, _localized(result, _lang(args)))
    return EXIT_OK if result.get("ok") else EXIT_ACTION


def cmd_route(args: argparse.Namespace) -> int:
    nets = [item.strip() for item in (args.nets or "").split(",") if item.strip()] or None
    layers = [int(item) for item in (args.layers or "").split(",") if item.strip()] or None
    try:
        result = route_action.route(_client(args), nets=nets, layers=layers, confirm=bool(args.confirm),
                                    journal_path=_journal(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    _emit(args, result, _localized(result, _lang(args)))
    return EXIT_OK if result.get("ok") else EXIT_ACTION


def cmd_panel(args: argparse.Namespace) -> int:
    lang = _lang(args)
    try:
        report, loaded = run_loaded_audit(mode=args.mode, project=_project_arg(args), bom=args.bom,
                                          source=args.source, bridge=_client(args), lang=lang)
        if args.eda_html:
            if not args.confirm:
                payload = {"ok": True, "mode": "dry_run", "html": args.eda_html,
                           "message": tr("tools.confirmation_required")}
                _emit(args, payload, tr("tools.confirmation_required")[lang])
                return EXIT_OK
            client = _client(args)
            value = panel_action.open_eda_panel(client, None, html_name=args.eda_html, title="HW-Audit")
        else:
            value = panel_action.write_panel(report, args.out, lang, open_browser=bool(args.open))
    except HwAuditError as exc:
        return _fail(args, exc)
    _emit(args, value, _localized(value, lang))
    return EXIT_OK if value.get("ok") else EXIT_ACTION


def _localized(value: dict[str, Any], lang: str = "en") -> str:
    message = value.get("message")
    if isinstance(message, dict):
        return str(message.get(lang) or message.get("en") or message.get("zh") or "")
    return str(message or "")


# ---------------------------------------------------------------------------------------------------------------
# repair
# ---------------------------------------------------------------------------------------------------------------
def cmd_repair(args: argparse.Namespace) -> int:
    lang = _lang(args)
    project_path = _project_arg(args)
    bom_path = getattr(args, "bom", None)
    loaded: LoadedSnapshot | None = None
    finding: dict[str, Any] | None = None
    used = "file"
    try:
        if getattr(args, "report", None):
            data = json.loads(Path(args.report).expanduser().read_text(encoding="utf-8-sig"))
            finding = next((item for item in data.get("findings") or [] if item.get("id") == args.finding), None)
            if finding is None:
                from .errors import FindingNotFoundError

                raise FindingNotFoundError("error.finding_not_found", id=args.finding)
            evidence_sources = (finding.get("evidence") or {}).get("source") or {}
            used = "live" if any(value == "live" for value in evidence_sources.values()
                                 if isinstance(value, str)) else "file"
            if project_path:
                # Load the project only to validate file-channel repairs and to re-run the audit afterwards.
                report, loaded = run_loaded_audit(mode=args.mode, project=project_path, bom=bom_path,
                                                  source="file", bridge=_client(args), lang=lang)
        else:
            report, loaded = run_loaded_audit(mode=args.mode, project=project_path, bom=bom_path,
                                              source=args.source, bridge=_client(args), lang=lang)
            used = loaded.used
            finding = next((item for item in report.get("findings") or [] if item.get("id") == args.finding), None)
            if finding is None:
                from .errors import FindingNotFoundError

                raise FindingNotFoundError("error.finding_not_found", id=args.finding)

        channel = args.channel or ("live" if used == "live" else "file")
        actions = plans_for_finding(finding, args.option, channel)
        confirm = bool(args.confirm) and not bool(getattr(args, "dry_run", False))
        backend = None
        if confirm:
            if channel == "live":
                backend = LiveRepairBackend(_client(args), None)
            else:
                if not project_path:
                    from .errors import ProjectNotFoundError

                    raise ProjectNotFoundError("project_none_detected", path=str(Path.cwd()))
                backend = FileRepairBackend(project_path, bom_path,
                                            backup_dir=Path(project_path) / ".hw-audit" / "backups")

        def revalidate() -> tuple[bool, dict[str, Any]]:
            fresh, _ = run_loaded_audit(mode=args.mode, project=project_path if channel == "file" else None,
                                        bom=bom_path if channel == "file" else None,
                                        source="live" if channel == "live" else "file",
                                        bridge=_client(args), lang=lang)
            remaining = [item for item in fresh.get("findings") or [] if item.get("id") == args.finding]
            return not remaining, {"findingRemoved": not remaining,
                                   "remaining": len(fresh.get("findings") or []),
                                   "source": fresh["source"]["used"]}

        result = apply_repairs(actions, backend, confirm=confirm,
                               journal_path=_journal(args, Path(loaded.project_path) if loaded and loaded.project_path
                                                     else (Path(project_path) if project_path else None)),
                               revalidate=revalidate if confirm else None)
    except HwAuditError as exc:
        return _fail(args, exc)
    payload = result.to_dict()
    payload["findingId"] = args.finding
    payload["channel"] = channel
    if getattr(args, "report", None):
        payload["report"] = str(Path(args.report).expanduser())
    if getattr(args, "dry_run", False):
        payload["dryRunRequested"] = True
    _emit(args, payload, _localized(payload, _lang(args)))
    return EXIT_OK if payload.get("ok") else EXIT_REPAIR


# ---------------------------------------------------------------------------------------------------------------
# DRC
# ---------------------------------------------------------------------------------------------------------------
def _drc_text(payload: dict[str, Any], lang: str) -> str:
    drc = payload.get("drc") or {}
    lines = [t("drc.title", lang=lang),
             t("drc.state", lang=lang, state=drc.get("state") or "-", total=drc.get("totalCount") or 0,
               failed=drc.get("failedItems") if drc.get("failedItems") is not None else "-")]
    if drc.get("verdict") == "incomplete":
        lines.append(t("drc.incomplete", lang=lang))
    if drc.get("error"):
        lines.append(t("drc.error", lang=lang, reason=drc.get("error")))
    if drc.get("truncated"):
        lines.append(t("drc.truncated", lang=lang))
    for violation in drc.get("violations") or []:
        lines.append(f"  - {violation.get('rule_name') or violation.get('error_type') or 'DRC'}"
                     f" {violation.get('obj1') or '-'} / {violation.get('obj2') or '-'}"
                     f"  {violation.get('explanation') or ''}".rstrip())
    if not drc.get("violations") and drc.get("ok"):
        lines.append(t("drc.no_violations", lang=lang))
    plan = payload.get("plan")
    if plan:
        summary = plan.get("summary") or {}
        lines.append(t("drc.plan", lang=lang, planned=summary.get("planned", 0),
                       manual=summary.get("manualReview", 0)))
        for action in plan.get("actions") or []:
            lines.append(f"  -> {localize(action.get('description'), lang)}")
        for item in plan.get("manualReview") or []:
            lines.append(f"  ! {item.get('globalIndex') or '-'}: {localize(item.get('reason'), lang)}")
    repair = payload.get("repair")
    if repair:
        lines.append(t("drc.repair", lang=lang, mode=repair.get("mode"),
                       applied=len(repair.get("applied") or []),
                       rolled_back=len(repair.get("rolledBack") or [])))
    return "\n".join(lines)


def cmd_drc(args: argparse.Namespace) -> int:
    from .errors import ActionError

    lang = _lang(args)
    try:
        client = _client(args)
        probe = probe_capabilities(client)
        checks = probe.get("checks") if isinstance(probe, dict) else {}
        checks = checks if isinstance(checks, dict) else {}
        if not checks.get("pcb_Drc.checkDetailed"):
            raise ActionError("action.unsupported", methods="pcb_Drc.checkDetailed")
        drc = drc_action.inspect_drc(client)
        payload: dict[str, Any] = {"ok": drc["ok"], "drc": drc}
        exit_code = EXIT_OK if drc["ok"] else EXIT_FINDINGS
        if getattr(args, "repair", False):
            rules = drc_action.read_rule_config(client) if checks.get("pcb_Drc.getCurrentRuleConfiguration") else {}
            extracted = drc_action.extract_track_minima(rules)
            ids = drc_action.collect_line_ids(drc["violations"])
            lines = drc_action.read_lines(client, ids) if ids else {}
            plan = drc_action.build_drc_plan(drc["violations"], lines, extracted["minima"], extracted["verified"])
            payload["rules"] = extracted
            payload["plan"] = drc_action.plan_to_dict(plan)
            confirm = bool(args.confirm) and not bool(args.dry_run)
            if confirm:
                missing = [name for name in ("pcb_PrimitiveLine.get", "pcb_PrimitiveLine.modify")
                           if not checks.get(name)]
                if missing:
                    raise ActionError("action.unsupported", methods=", ".join(missing))
                backend = LiveDrcBackend(client)
                targets = {action.target.get("global_index") for action in plan["actions"]}

                def revalidate() -> tuple[bool, dict[str, Any]]:
                    fresh = drc_action.inspect_drc(client)
                    if fresh["verdict"] == "incomplete":
                        return False, {"incomplete": True, "state": fresh["state"],
                                       "remaining": len(fresh["violations"])}
                    remaining = {violation.get("global_index") for violation in fresh["violations"]} & targets
                    return not remaining, {"targetRemoved": not remaining, "state": fresh["verdict"],
                                           "remaining": len(fresh["violations"])}

                result = apply_repairs(plan["actions"], backend, confirm=True,
                                       journal_path=_journal(args), revalidate=revalidate)
                payload["repair"] = result.to_dict()
                payload["ok"] = bool(result.ok)
                exit_code = EXIT_OK if result.ok else EXIT_REPAIR
            else:
                result = apply_repairs(plan["actions"], None, confirm=False)  # type: ignore[arg-type]
                payload["repair"] = result.to_dict()
        _emit(args, payload, _drc_text(payload, lang))
        return exit_code
    except HwAuditError as exc:
        return _fail(args, exc)


# ---------------------------------------------------------------------------------------------------------------
# IDE / tools / calc / doctor / chat
# ---------------------------------------------------------------------------------------------------------------
def cmd_ide(args: argparse.Namespace) -> int:
    from .ide.server import serve

    serve(args.workspace, host=args.host, port=args.port, token=args.token, open_browser=bool(args.open))
    return EXIT_OK


def cmd_tools(args: argparse.Namespace) -> int:
    if args.tools_command == "list":
        payload = {"tools": [tool.to_dict() for tool in registry()]}
        if getattr(args, "json", False):
            _dump(payload)
        else:
            for tool in payload["tools"]:
                title = tool["title"].get(_lang(args), tool["name"])
                print(f"{tool['name']:<24} {tool['risk']:<6} {title}")
        return EXIT_OK
    workspace = Path(getattr(args, 'workspace', '.')).expanduser().resolve()
    ctx = ToolContext(workspace=workspace, project=args.project, bom=args.bom, source=args.source,
                      bridge=_client(args), llm=_llm(args) if args.explain else None)
    try:
        payload = run_tool(args.name, args.args or {}, ctx, confirm=bool(args.confirm))
    except HwAuditError as exc:
        return _fail(args, exc)
    _emit(args, payload, _localized(payload, _lang(args)) or json.dumps(payload, ensure_ascii=False, indent=2))
    return EXIT_OK if payload.get("ok") or payload.get("status") == "pending_confirmation" else EXIT_ERROR


def cmd_calc(args: argparse.Namespace) -> int:
    if args.calc_command == "parse":
        try:
            value = calc_module.parse_value(args.text, args.kind)
        except ValueError as exc:
            payload = {"ok": False, "error": str(exc)}
            _emit(args, payload, str(exc))
            return EXIT_ERROR
        payload = {"ok": True, "text": args.text, "kind": args.kind, "value": value}
        _emit(args, payload, f"{args.text} = {value:g}")
        return EXIT_OK
    fn = getattr(calc_module, args.name, None)
    if not callable(fn) or args.name.startswith("_"):
        sys.stderr.write(f"unknown calculator: {args.name}\n")
        return EXIT_ERROR
    try:
        value = fn(**(args.args or {}))
    except (TypeError, ValueError) as exc:
        sys.stderr.write(f"{args.name}: {exc}\n")
        return EXIT_ERROR
    _emit(args, {"ok": True, "name": args.name, "result": value},
          json.dumps(value, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool | None, detail: Any) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add("python", sys.version_info >= (3, 11), sys.version.split()[0])
    from importlib import metadata

    for module in ("openai", "jsonschema", "websockets", "httpx", "pypdf"):
        try:
            add(module, True, metadata.version(module))
        except Exception:  # noqa: BLE001 - PyInstaller one-file builds may omit package metadata
            try:
                __import__(module)
                add(module, True, "bundled (package metadata unavailable)")
            except Exception as exc:  # noqa: BLE001
                add(module, False, str(exc)[:160])
    workspace = Path(getattr(args, 'workspace', '.')).expanduser().resolve()
    project = detect_project(workspace)
    add("workspace", workspace.is_dir(), str(workspace))
    add("project", project is not None, str(project) if project else f"none detected in {workspace}")
    try:
        status = _client(args).status()
        add("bridge", True if status.get("available") else None, status.get("hint"))
    except HwAuditError as exc:
        add("bridge", None, exc.to_dict())
    from .i18n import catalog_keys

    en, zh = catalog_keys("en"), catalog_keys("zh")
    add("locales", en == zh, {"en": len(en), "zh": len(zh), "missing_zh": sorted(en - zh)[:20],
                              "missing_en": sorted(zh - en)[:20]})
    from .native import info as native_info

    native = native_info()
    add("native", True, {"available": native["available"], "note": "C accelerator optional; Python fallback works"})
    from .modelconfig import describe_active as _describe_active

    active = _describe_active(workspace)
    add("model", True if active.get("configured") else None,
        f"{active.get('active') or '-'} / {active.get('model') or 'not configured'}")
    from .knowledge.db import connect, stats

    db_path = workspace / ".hw-audit" / "knowledge.sqlite3"
    if db_path.is_file():
        knowledge_conn = connect(db_path)
        try:
            add("knowledge", True, stats(knowledge_conn))
        finally:
            knowledge_conn.close()
    else:
        add("knowledge", None, f"not initialized: {db_path}")
    payload = {"ok": all(item["ok"] is not False for item in checks), "checks": checks}
    if getattr(args, "json", False):
        _dump(payload)
    else:
        for item in checks:
            mark = "ok" if item["ok"] else ("warn" if item["ok"] is None else "FAIL")
            print(f"[{mark:>4}] {item['name']}: {item['detail']}")
    return EXIT_OK if payload["ok"] else EXIT_ERROR


def cmd_chat(args: argparse.Namespace) -> int:
    workspace = Path(getattr(args, 'workspace', '.')).expanduser().resolve()
    ctx = ToolContext(workspace=workspace, project=args.project, bom=args.bom, source=args.source,
                      bridge=_client(args), llm=_llm(args))
    result = agent_chat(args.message, ctx, lang=_lang(args))
    if getattr(args, "json", False):
        _dump(result)
    else:
        print(result["reply"][_lang(args)])
        for step in result.get("steps") or []:
            print(f"  - {step.get('tool')}: {step.get('status')}")
    return EXIT_OK


# ---------------------------------------------------------------------------------------------------------------
# knowledge / design / troubleshoot / agent
# ---------------------------------------------------------------------------------------------------------------
def _knowledge_db(args: argparse.Namespace) -> Path:
    value = getattr(args, "db", None)
    if value:
        return Path(value).expanduser()
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    return workspace / ".hw-audit" / "knowledge.sqlite3"


def cmd_knowledge(args: argparse.Namespace) -> int:
    from .knowledge.db import connect, search_components, search_knowledge, stats
    from .knowledge.importers import (
        import_bom_components,
        import_components_csv,
        import_components_jsonl,
        import_documents,
        import_openlib_manifest,
        seed_knowledge,
    )

    lang = _lang(args)
    command = args.knowledge_command
    conn = connect(_knowledge_db(args))
    try:
        if command == "init" or command == "seed":
            result = seed_knowledge(conn)
            payload = {"ok": True, "seed": result, "stats": stats(conn)}
        elif command == "stats":
            payload = {"ok": True, "stats": stats(conn)}
        elif command == "search":
            query = args.query
            limit = max(1, min(int(args.limit), 100))
            payload = {"ok": True, "query": query, "limit": limit,
                       "components": search_components(conn, query, limit=limit) if args.kind in ("all", "components")
                       else [],
                       "knowledge": search_knowledge(conn, query, limit=limit) if args.kind in ("all", "knowledge")
                       else []}
        elif command == "import":
            target = Path(args.path).expanduser()
            if args.kind == "components":
                if target.suffix.lower() in (".json", ".jsonl"):
                    result = import_components_jsonl(conn, target, source_name=args.source or "jsonl")
                else:
                    result = import_components_csv(conn, target, source_name=args.source or "csv")
            elif args.kind == "bom":
                result = import_bom_components(conn, target, source_name=args.source)
            elif args.kind == "openlib":
                result = import_openlib_manifest(conn, target, source=args.source or "openlib")
            else:
                result = import_documents(conn, target, source=args.source or "local", kind=args.doc_kind,
                                          license=args.license, url=args.url)
            payload = {"ok": True, "import": result, "stats": stats(conn)}
        elif command == "sync":
            from .knowledge.sync import sync_from_bridge

            ids = [value.strip() for value in (args.lcsc or []) if value.strip()]
            if args.bom:
                from .eprj.bom import read_bom

                bom = read_bom(Path(args.bom).expanduser())
                for row in bom.rows:
                    value = (row.fields.get("lcsc") or "").strip()
                    if value and value not in ids:
                        ids.append(value)
            result = sync_from_bridge(conn, _client(args), queries=args.query or [], lcsc_ids=ids,
                                      per_page=args.per_page)
            payload = {"ok": bool(result.get("ok")), "sync": result, "stats": stats(conn)}
        else:
            raise ValueError(f"unknown knowledge command {command}")
    finally:
        conn.close()
    if getattr(args, "json", False):
        _dump(payload)
    elif command == "stats":
        for key, value in payload["stats"].items():
            print(f"{key}: {value}")
    elif command == "search":
        for item in payload.get("components") or []:
            print(f"  {item.get('lcsc') or '-':<10} {item.get('mpn') or '-':<30} "
                  f"{item.get('package') or '-':<14} {item.get('category') or '-':<12} {item.get('source')}")
        for item in payload.get("knowledge") or []:
            print(f"  [{item.get('title')}] {item.get('heading')}: {str(item.get('snippet'))[:160]}")
    else:
        _dump(payload)
    return EXIT_OK


def cmd_design(args: argparse.Namespace) -> int:
    from .design.generator import generate, render_design

    text = (args.text or " ".join(args.parts or [])).strip()
    if not text:
        sys.stderr.write("design: provide a one-sentence requirement\n")
        return EXIT_ERROR
    lang = _lang(args)
    plan = generate(text, db_path=getattr(args, "db", None),
                    workspace=Path(getattr(args, "workspace", ".")).expanduser().resolve())
    if getattr(args, "out", None):
        target = Path(args.out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if getattr(args, "json", False):
        _dump(plan)
    else:
        print(render_design(plan, lang))
        if getattr(args, "out", None):
            print(f"\nDesign plan written: {args.out}")
    return EXIT_OK


def cmd_troubleshoot(args: argparse.Namespace) -> int:
    from .audit.troubleshoot import troubleshoot

    lang = _lang(args)
    try:
        report, loaded = run_loaded_audit(mode="crosscheck", project=_project_arg(args), bom=args.bom,
                                          source=args.source, bridge=_client(args), lang=lang)
        drc = None
        if args.drc:
            try:
                from .actions import drc as drc_action

                drc = drc_action.inspect_drc(_client(args))
            except HwAuditError as exc:
                drc = {"ok": False, "verdict": "unavailable", "error": exc.to_dict()}
        value = troubleshoot(loaded, lang=lang, limit=args.limit,
                             knowledge_db=Path(args.db).expanduser() if args.db else None, drc=drc)
    except HwAuditError as exc:
        return _fail(args, exc)
    if args.out:
        target = Path(args.out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if getattr(args, "json", False):
        _dump(value)
    else:
        summary = value["summary"]
        print(f"Troubleshooting / 排查: {summary['errors']} error(s), {summary['warnings']} warning(s), "
              f"{summary['infos']} info")
        for item in value["findings"]:
            finding = item["finding"]
            print(f"\n[{finding['severity']}] {finding['rule']} {finding['id']}")
            print("  " + localize(finding.get("title"), lang))
            for cause in item["likelyCauses"][:2]:
                print(f"  cause: {cause}")
            for action in item["nextActions"][:2]:
                print(f"  check: {action}")
            for citation in item["citations"][:2]:
                print(f"  cite: {citation.get('title')} / {citation.get('heading')}")
        if args.out:
            print(f"\nTroubleshooting report written: {args.out}")
    return EXIT_FINDINGS if value["summary"]["errors"] else EXIT_OK


def cmd_kernel(args: argparse.Namespace) -> int:
    from .agent.kernel import AgentKernel
    from .agent.memory import AgentMemory

    lang = _lang(args)
    workspace = Path(getattr(args, 'workspace', '.')).expanduser().resolve()
    ctx = ToolContext(workspace=workspace, project=args.project, bom=args.bom, source=args.source,
                      bridge=_client(args), llm=None if args.offline else _llm(args))
    kernel = AgentKernel(ctx, max_steps=args.max_steps)
    memory = AgentMemory(workspace, args.session) if args.session else None

    def ask(message: str) -> dict[str, Any]:
        history = memory.history() if memory else None
        if memory:
            memory.append("user", message)
        result = kernel.run(message, history=history, lang=lang)
        if memory:
            memory.append("assistant", result["reply"][lang])
        return result

    if args.message:
        result = ask(args.message)
        if getattr(args, "json", False):
            _dump(result)
        else:
            print(result["reply"][lang])
            for step in result.get("steps") or []:
                print(f"  - {step.get('tool')}: {step.get('status')}")
            for pending in result.get("pending") or []:
                print(f"  ! pending confirmation: {pending.get('tool')}")
        return EXIT_OK

    print(t("agent.byline", lang=lang) + ". " + t("agent.help", lang=lang))
    while True:
        try:
            message = input("hw-audit> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return EXIT_OK
        if not message:
            continue
        if message in ("/exit", "/quit", "exit", "quit"):
            return EXIT_OK
        if message == "/help":
            print(t("agent.help", lang=lang))
            continue
        if message.startswith("/lang "):
            value = message.split(maxsplit=1)[1].strip()
            if value in ("zh", "en", "auto"):
                lang = normalize_lang(value)
                print(f"lang={lang}")
            continue
        result = ask(message)
        print(result["reply"][lang])
        for step in result.get("steps") or []:
            print(f"  - {step.get('tool')}: {step.get('status')}")
        for pending in result.get("pending") or []:
            print(f"  ! pending confirmation: {pending.get('tool')}")


# ---------------------------------------------------------------------------------------------------------------
# model framework / LED / check / fix / terminal workbench
# ---------------------------------------------------------------------------------------------------------------
_DEFAULT_MODELS = {
    "deepseek": "deepseek-chat", "kimi": "kimi-k2.5", "glm": "glm-4.6",
    "minimax": "MiniMax-M2", "mimo": "mimo-v2-flash", "doubao": "doubao-seed-1.6",
    "qwen": "qwen3-coder-plus", "mistral": "mistral-small-latest", "xai": "grok-4",
    "openai": "gpt-5.1", "gemini": "gemini-2.5-pro", "cohere": "command-a-03-2025",
    "stepfun": "step-2-16k", "baichuan": "Baichuan4", "hunyuan": "hunyuan-turbos-latest",
    "ernie": "ernie-4.5-8k-preview", "spark": "4.0Ultra", "yi": "yi-large",
    "ollama": "qwen2.5-coder:7b", "custom": "custom-model",
    "together": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "fireworks": "accounts/fireworks/models/llama-v3p3-70b-instruct",
    "groq": "llama-3.3-70b-versatile",
    "cerebras": "llama-3.3-70b",
    "sambanova": "Meta-Llama-3.3-70B-Instruct",
    "nebius": "meta-llama/Llama-3.3-70B-Instruct",
    "novita": "meta-llama/llama-3.3-70b-instruct",
    "hyperbolic": "meta-llama/Llama-3.3-70B-Instruct",
    "siliconflow": "deepseek-ai/DeepSeek-V3",
}


def _provider_names() -> list[str]:
    from .llm.providers import PROVIDERS

    return list(PROVIDERS)


def _model_text(rows: list[dict[str, Any]], lang: str) -> str:
    rendered = []
    for row in rows:
        mark = "●" if row.get("active") else " "
        key = "set" if row.get("keyConfigured") else "-"
        rendered.append([mark, row["id"], row.get("model") or "-", key,
                         row.get("source") or "-", row.get("structuredMode") or "-"])
    return ui.table(["", "PROVIDER", "MODEL", "KEY", "SOURCE", "SCHEMA"], rendered,
                    aligns=["left", "left", "left", "left", "left", "left"],
                    styles=[None, "info", None, "muted", "muted", "muted"])


def cmd_model(args: argparse.Namespace) -> int:
    lang = _lang(args)
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    command = args.model_command
    if command == "status":
        rows = status_rows(workspace)
        import shutil

        from .agents import load as load_agents

        integrations = []
        from .agentapi import load as load_agent_apis

        apis = load_agent_apis(workspace)["agents"]
        for name, spec in load_agents(workspace)["agents"].items():
            command = spec.get("command") or []
            api = apis.get(name) or {}
            integrations.append({"id": name, "kind": "code-agent", "enabled": bool(spec.get("enabled")),
                                 "installed": bool(command and shutil.which(command[0])),
                                 "command": command, "apiConfigured": bool(api),
                                 "apiModel": api.get("model"), "apiBaseUrl": api.get("baseUrl")})
        if _is_json(args):
            _dump({"ok": True, "active": describe_active(workspace), "providers": rows,
                   "integrations": integrations})
        else:
            print(ui.section("AI model framework"))
            print(_model_text(rows, lang))
            active = describe_active(workspace)
            print()
            print(ui.kv("active", active.get("active") or "none", key_width=10) +
                  "  " + ui.kv("model", active.get("model") or "-", key_width=8))
            print(ui.hint("configure with API key only: hardwareengineer model setup --provider <id> --api-key <key>"))
            print(ui.section(f"Popular · AI providers + code-agent integrations · {len(integrations)}"))
            for item in integrations:
                print(f"  {ui.pad(item['id'], 18)} {'enabled' if item['enabled'] else 'available':<10} "
                      f"{'installed' if item['installed'] else 'missing':<9} {' '.join(item['command'])}")
        return EXIT_OK
    if command == "remove":
        provider = args.provider or ""
        try:
            remove_provider(provider, workspace)
        except Exception as exc:  # noqa: BLE001
            ui.error(str(exc))
            return EXIT_ERROR
        print(ui.ok(f"removed stored profile: {provider}"))
        return EXIT_OK
    if command == "test":
        provider = args.provider
        ui.info("probing the configured route (single small JSON completion)…")
        result = test_provider(provider, workspace, timeout=float(args.timeout))
        if _is_json(args):
            _dump(result)
        else:
            if result.get("ok"):
                print(ui.ok(f"{result.get('provider')} replied in {result.get('elapsedSeconds')} s: "
                            f"{result.get('reply') or 'ok'}"))
            else:
                print(ui.error(f"{result.get('status')}: {result.get('reason') or result.get('provider') or ''}"))
                for attempt in (result.get("attempts") or [])[-4:]:
                    print(ui.style(f"  {attempt.get('provider')}: {attempt.get('error_code')} "
                                   f"{attempt.get('message')}", "muted"))
        return EXIT_OK if result.get("ok") else EXIT_BRIDGE
    if command == "env":
        lines = environment_lines(workspace, shell=args.shell, include_secrets=bool(args.show_secret))
        if _is_json(args):
            _dump({"ok": True, "lines": lines})
        else:
            print(ui.section("Environment export (keys redacted unless --show-secret)"))
            print("\n".join(lines))
        return EXIT_OK
    if command == "setup":
        providers = _provider_names()
        provider = (args.provider or "deepseek").strip().lower()
        existing = load_state(workspace)
        if not provider:
            if not sys.stdin.isatty():
                ui.error("non-interactive setup needs --provider and --api-key")
                return EXIT_ERROR
            print(ui.section("AI model setup · API key only"))
            for index, name in enumerate(providers, start=1):
                spec = existing.profiles[name]
                print(f"  {index:>2}. {ui.pad(name, 10)} "
                      f"{ui.style('configured' if spec.api_key and spec.model else 'not configured',
                                  'ok' if spec.api_key and spec.model else 'muted')}")
            choice = "1"
            try:
                choice = input(ui.style("provider number or id [1] › ", "accent")).strip() or "1"
            except (EOFError, KeyboardInterrupt):
                choice = "1"
            if choice.isdigit() and 1 <= int(choice) <= len(providers):
                provider = providers[int(choice) - 1]
            else:
                provider = choice.lower()
        if provider not in providers:
            ui.error(f"unknown provider {provider!r}; choose from {', '.join(providers)}")
            return EXIT_ERROR
        spec = existing.profiles.get(provider)
        from .llm.providers import PROVIDERS

        # No model picker: the provider's curated default is selected automatically.  The user only supplies a key.
        model = _DEFAULT_MODELS.get(provider, "")
        if not model:
            ui.error(f"no built-in default model for {provider}")
            return EXIT_ERROR
        default_base = (spec.base_url if spec else "") or PROVIDERS[provider].default_base_url
        base = (args.base_url or "").strip()
        base = base or default_base
        key = args.api_key or ""
        if not key and sys.stdin.isatty():
            import getpass

            try:
                key = getpass.getpass(ui.style("API key (blank keeps env/current) › ", "accent")).strip()
            except (EOFError, KeyboardInterrupt):
                key = ""
        if not key and not (spec and spec.api_key) and not os.environ.get(f"{PROVIDERS[provider].env_prefix}_API_KEY"):
            ui.warn("no API key supplied; the profile is saved but the provider will stay unconfigured")
        try:
            state = save_provider(provider, model=model, api_key=key, base_url=base,
                                  structured_mode=args.structured or "", timeout_seconds=args.timeout,
                                  workspace=workspace, active=not args.no_activate,
                                  persist_key=not args.no_save_key)
        except (ValueError, OSError) as exc:
            ui.error(str(exc))
            return EXIT_ERROR
        print(ui.ok(f"saved {provider}: {model}"))
        print(ui.kv("config", state.config_path, key_width=10))
        if key and not args.no_save_key:
            print(ui.kv("secret", state.secrets_path, key_width=10))
        if not args.no_test:
            ui.info("testing the route…")
            restore = None
            if args.no_save_key and key:
                env_name = f"{PROVIDERS[provider].env_prefix}_API_KEY"
                restore = os.environ.get(env_name)
                os.environ[env_name] = key
            try:
                result = test_provider(provider, workspace, timeout=args.timeout)
            finally:
                if args.no_save_key and key:
                    env_name = f"{PROVIDERS[provider].env_prefix}_API_KEY"
                    if restore is None:
                        os.environ.pop(env_name, None)
                    else:
                        os.environ[env_name] = restore
            print(ui.ok(f"test ok: {result.get('provider')} · {result.get('elapsedSeconds')} s")
                  if result.get("ok") else ui.warn(f"test not available: {result.get('status')}"))
        return EXIT_OK
    ui.error(f"unknown model command {command}")
    return EXIT_ERROR


def _render_check(payload: dict[str, Any], lang: str) -> None:
    print()
    print(ui.section("check-all"))
    for task in payload["tasks"]:
        print(ui.task_row(task["title"].get(lang) or task["title"].get("en") or task["id"],
                          task["status"], task["detail"]))
    counts = payload.get("counts") or {}
    print()
    print(ui.kv("overall", payload.get("overall", "-"), key_width=10) + "  " +
          ui.kv("pass", counts.get("ok", 0), key_width=6) + "  " +
          ui.kv("warn", counts.get("warn", 0), key_width=6) + "  " +
          ui.kv("fail", counts.get("fail", 0), key_width=6))
    report = payload.get("report") or {}
    findings = report.get("findings") or []
    if findings:
        print()
        print(ui.table(["SEV", "RULE", "LOCATION", "ID"],
                       [[finding.get("severity"), finding.get("rule"),
                         _finding_where(finding), finding.get("id")] for finding in findings[:20]],
                       styles=[None, "info", "muted", "muted"]))
    for step in payload.get("next") or []:
        print(ui.hint(step.get(lang) or step.get("en")))


def _finding_where(finding: dict[str, Any]) -> str:
    ev = finding.get("evidence") or {}
    bits = [str(ev[key]) for key in ("designator", "pin", "field", "net") if ev.get(key) not in (None, "")]
    return " ".join(bits) or "-"


def _persist_check(payload: dict[str, Any], project: str | None) -> None:
    if payload.get("report"):
        try:
            persist_report(payload["report"], report_dir_for(project))
        except OSError:
            pass


def cmd_check(args: argparse.Namespace) -> int:
    lang = _lang(args)
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    project = _project_arg(args) or (str(detect_project(workspace)) if detect_project(workspace) else None)
    try:
        payload = run_check(workspace, project=project, bom=getattr(args, "bom", None),
                            source=args.source, bridge=_client(args), lang=lang,
                            include_drc=bool(getattr(args, "drc", False)))
    except HwAuditError as exc:
        return _fail(args, exc)
    _persist_check(payload, project)
    if _is_json(args):
        _dump(payload)
    else:
        _render_check(payload, lang)
        if getattr(args, "fix", False) and payload.get("findings"):
            print()
            fix_payload = run_fixall(project or workspace, getattr(args, "bom", None),
                                     source=args.source, confirm=bool(getattr(args, "confirm", False)))
            print(render_fix_plan(fix_payload, lang))
    return EXIT_FINDINGS if payload.get("overall") == "fail" else EXIT_OK


def cmd_fix(args: argparse.Namespace) -> int:
    lang = _lang(args)
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    project = _project_arg(args) or (str(detect_project(workspace)) if detect_project(workspace) else None)
    if not project:
        ui.error("no project detected; pass a project folder or run inside one")
        return EXIT_ERROR
    confirm = bool(args.confirm) and not bool(args.dry_run)
    try:
        payload = run_fixall(project, args.bom, source=args.source, confirm=confirm,
                             journal=args.journal, max_findings=args.max_findings)
    except HwAuditError as exc:
        return _fail(args, exc)
    if _is_json(args):
        _dump(payload)
    else:
        print()
        print(ui.section("fix-all · " + ("WRITE + verify + rollback" if confirm else "dry-run")))
        print(render_fix_plan(payload, lang))
        if confirm:
            applied = payload.get("applied") or {}
            print()
            print(ui.kv("applied", len(applied.get("applied") or []), key_width=10) +
                  "  " + ui.kv("rolled back", len(applied.get("rolledBack") or []), key_width=12))
    return EXIT_OK if payload.get("ok") else EXIT_REPAIR


def cmd_led(args: argparse.Namespace) -> int:
    lang = _lang(args)
    text = (getattr(args, "text", None) or " ".join(getattr(args, "parts", []) or [])).strip()
    target = Path(args.out).expanduser() if args.out else Path("projects")
    if args.here:
        target = Path.cwd()
    llm = _llm(args) if getattr(args, "ai", False) else None
    try:
        result = led_circuit.make_led(
            text, target, supply=args.supply, color=args.color, current=args.current,
            count=args.count, topology=args.topology, package=args.package, title=args.title,
            overwrite=bool(args.overwrite), open_after=bool(args.open), llm=llm)
    except FileExistsError as exc:
        ui.error(f"{exc}; use --overwrite to replace it")
        return EXIT_ERROR
    except (ValueError, OSError) as exc:
        ui.error(str(exc))
        return EXIT_ERROR
    check_payload = None
    if getattr(args, "check", False) and result.get("ok"):
        check_payload = run_check(Path.cwd(), project=result["project"]["project"],
                                  bom=result["project"].get("bom"), source="file",
                                  bridge=_client(args), lang=lang)
        result["check"] = check_payload
        _persist_check(check_payload, result["project"]["project"])
    if _is_json(args):
        _dump(result)
        return EXIT_OK if result.get("ok") else EXIT_ERROR
    if not result.get("ok"):
        ui.error((result.get("message") or {}).get(lang) or "generation failed")
        return EXIT_ERROR
    spec = result["spec"]
    calc = result["calculation"]
    project = result["project"]
    print()
    print(ui.banner(compact=True, subtitle="LED circuit · EasyEDA Pro project"))
    print()
    print(ui.box("Electrical design", result["ascii"].splitlines(), color="accent", max_width=min(ui.term_width(), 100)))
    print(ui.table(["PARAM", "VALUE"], [
        ["supply", f"{spec['supplyV']:g} V"],
        ["colour", f"{spec['colorZh']} (Vf {spec['forwardV']:g} V)"],
        ["topology", calc["topology"]],
        ["LEDs", calc["count"]],
        ["target current", f"{spec['currentMA']:g} mA"],
        ["actual current", f"{calc['actualCurrentMA']:g} mA"],
        ["resistor", f"{calc['resistanceLabel']} (E24)"],
        ["resistor power", f"{calc['resistorPowerW'] * 1000:.1f} mW / {calc['resistorRatingW'] or 'TBD'} W"],
        ["LED power", f"{calc['ledPowerW'] * 1000:.1f} mW"],
    ], aligns=["left", "left"], styles=["muted", "ink"], show_header=False))
    print()
    print(ui.section("Project"))
    print(ui.kv("folder", project["project"], key_width=10))
    print(ui.kv("open", project["index"], key_width=10))
    print(ui.kv("bom", project.get("bom") or "-", key_width=10))
    print(ui.kv("parts", project["parts"], key_width=10) + "  " +
          ui.kv("nets", project["nets"], key_width=6) + "  " +
          ui.kv("tracks", project["tracks"], key_width=8))
    for warning in result.get("warnings") or []:
        print(ui.warn(warning.get(lang) or warning.get("en")))
    for assumption in result.get("assumptions") or []:
        print(ui.hint(assumption))
    if result.get("open"):
        opened = result["open"]
        print(ui.ok(f"opened via {opened.get('method')}: {opened.get('path')}")
              if opened.get("ok") else ui.warn(f"could not open the client: {opened.get('reason')}"))
    print(ui.hint("verify LED Vf, footprint polarity, BOM MPN/LCSC and run ERC/DRC in EasyEDA Pro"))
    if check_payload is not None:
        _render_check(check_payload, lang)
    return EXIT_OK


def cmd_inspect(args: argparse.Namespace) -> int:
    lang = _lang(args)
    path = Path(args.path).expanduser().resolve()
    project = path.parent if path.is_file() and path.suffix.lower() == ".eprj3" else path
    if not project.exists():
        ui.error(f"path not found: {project}")
        return EXIT_ERROR
    try:
        loaded = load_snapshot(project=str(project), bom=args.bom, source=args.source, bridge=_client(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    snapshot = loaded.snapshot
    sch = snapshot.schematic
    pcb = snapshot.pcb
    payload = {
        "ok": True, "path": str(project), "format": snapshot.project.get("format"),
        "name": snapshot.project.get("name"), "source": loaded.used,
        "components": len(sch.components) if sch else 0,
        "nets": len(sch.nets) if sch else 0,
        "pads": len(pcb.pads()) if pcb else 0,
        "bom": bool(snapshot.bom),
        "issues": [issue.to_dict() for issue in (sch.issues if sch else []) + (pcb.issues if pcb else [])],
    }
    if _is_json(args):
        _dump(payload)
    else:
        print()
        print(ui.section(f"Project · {payload['name'] or project.name}"))
        print(ui.kv("path", project, key_width=10))
        print(ui.kv("format", payload["format"], key_width=10) + "  " +
              ui.kv("source", payload["source"], key_width=8))
        print(ui.kv("components", payload["components"], key_width=12) + "  " +
              ui.kv("nets", payload["nets"], key_width=6) + "  " +
              ui.kv("pads", payload["pads"], key_width=8) + "  " +
              ui.kv("bom", payload["bom"], key_width=6))
        if payload["issues"]:
            print(ui.warn(f"{len(payload['issues'])} parse issue(s); run check for details"))
        else:
            print(ui.ok("parsed without structural issues"))
        if args.check:
            check_payload = run_check(Path.cwd(), project=str(project), bom=args.bom,
                                      source=args.source, bridge=_client(args), lang=lang)
            _persist_check(check_payload, str(project))
            _render_check(check_payload, lang)
        else:
            print(ui.hint("run /audit or add --check for the full task dashboard"))
    return EXIT_OK


def cmd_graph(args: argparse.Namespace) -> int:
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    project = _project_arg(args) or (str(detect_project(workspace)) if detect_project(workspace) else None)
    try:
        loaded = load_snapshot(project=project, bom=args.bom, source=args.source, bridge=_client(args))
        payload = build_graph(loaded.snapshot)
    except HwAuditError as exc:
        return _fail(args, exc)
    if args.out:
        target = Path(args.out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if _is_json(args):
        _dump(payload)
        return EXIT_OK
    print(ui.section(f"Net graph · {len(payload['nodes'])} nodes · {len(payload['edges'])} edges"))
    for edge in payload["edges"][:200]:
        print(f"  {ui.style(edge['from'], 'info')} ── {ui.style(edge['to'], 'accent')} "
              f"{ui.style('pin ' + str(edge.get('pin') or ''), 'muted')}")
    if args.out:
        print(ui.ok(f"graph written: {args.out}"))
    return EXIT_OK


def _netlist_payload(loaded: LoadedSnapshot) -> dict[str, Any]:
    snapshot = loaded.snapshot
    sch = snapshot.schematic
    components = []
    nets: dict[str, list[str]] = {}
    if sch:
        for designator, comp in sorted(sch.components.items()):
            components.append({"designator": designator, "value": comp.value, "footprint": comp.footprint,
                               "mpn": comp.mpn, "lcsc": comp.lcsc, "sheet": comp.sheet,
                               "pins": {pin.number: pin.net for pin in comp.pins}})
            for pin in comp.pins:
                if pin.net:
                    nets.setdefault(pin.net, []).append(f"{designator}.{pin.number}")
    return {"schema": "hw-audit.netlist/v1", "project": snapshot.project.get("name"),
            "source": loaded.used, "components": components, "nets": {key: sorted(value) for key, value in nets.items()}}


def cmd_netlist(args: argparse.Namespace) -> int:
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    project = _project_arg(args) or (str(detect_project(workspace)) if detect_project(workspace) else None)
    if not project:
        ui.error("no project detected")
        return EXIT_ERROR
    try:
        loaded = load_snapshot(project=project, bom=args.bom, source=args.source, bridge=_client(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    payload = _netlist_payload(loaded)
    out = Path(args.out).expanduser() if args.out else Path("netlist.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if _is_json(args):
        _dump(payload)
    else:
        print(ui.section(f"Netlist · {len(payload['components'])} components · {len(payload['nets'])} nets"))
        for net, members in sorted(payload["nets"].items()):
            print(f"  {ui.style(ui.pad(net, 18), 'accent')} {', '.join(members)}")
        print(ui.ok(f"written: {out}"))
    return EXIT_OK


def cmd_bom(args: argparse.Namespace) -> int:
    import csv
    import io

    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    project = _project_arg(args) or (str(detect_project(workspace)) if detect_project(workspace) else None)
    if not project:
        ui.error("no project detected")
        return EXIT_ERROR
    try:
        loaded = load_snapshot(project=project, bom=args.bom, source=args.source, bridge=_client(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    out = Path(args.out).expanduser() if args.out else Path("bom-export.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Designator", "Value", "Footprint", "MPN", "LCSC", "Quantity", "DNP"])
    rows: list[list[Any]] = []
    bom = loaded.snapshot.bom
    if bom:
        for row in bom.rows:
            fields = row.fields
            writer.writerow([",".join(row.designators), fields.get("value", ""), fields.get("footprint", ""),
                             fields.get("mpn", ""), fields.get("lcsc", ""), len(row.designators),
                             "DNP" if row.dnp else ""])
            rows.append([",".join(row.designators), fields.get("value", ""), fields.get("footprint", ""),
                         fields.get("mpn", ""), fields.get("lcsc", ""), len(row.designators)])
    else:
        sch = loaded.snapshot.schematic
        for designator, comp in sorted((sch.components if sch else {}).items()):
            writer.writerow([designator, comp.value or "", comp.footprint or "", comp.mpn or "",
                             comp.lcsc or "", 1, ""])
            rows.append([designator, comp.value or "", comp.footprint or "", comp.mpn or "",
                         comp.lcsc or "", 1])
    out.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    if _is_json(args):
        _dump({"ok": True, "out": str(out), "rows": len(rows), "source": loaded.used})
    else:
        print(ui.section(f"BOM export · {len(rows)} line(s) · source={loaded.used}"))
        print(ui.table(["DESIGNATOR", "VALUE", "FOOTPRINT", "MPN", "LCSC", "QTY"], rows,
                       aligns=["left", "left", "left", "left", "left", "right"]))
        print(ui.ok(f"written: {out}"))
    return EXIT_OK


def cmd_studio(args: argparse.Namespace) -> int:
    from .shell import dashboard

    workspace = getattr(args, "workspace_opt", None) or args.workspace
    return dashboard(workspace, lang=_lang(args), interactive=None)


def cmd_splash(args: argparse.Namespace) -> int:
    from .chip_art import splash

    splash()
    return EXIT_OK


def cmd_agents(args: argparse.Namespace) -> int:
    from .agents import bind, load, unbind

    command = args.agents_command
    if command == "list":
        value = {"ok": True, **load(getattr(args, 'workspace', '.'))}
    elif command == "bind":
        try:
            value = bind(args.name, command=args.command or args.name, color=args.color or "",
                         models=args.models or "", workspace=getattr(args, 'workspace', '.'))
        except ValueError as exc:
            ui.error(str(exc))
            return EXIT_ERROR
    else:
        value = unbind(args.name, workspace=getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Code-agent bindings"))
        for name, spec in (value.get("agents") or {}).items():
            print(f"  {ui.pad(name, 12)} {spec.get('color') or '-':<10} "
                  f"{'enabled' if spec.get('enabled') else 'off'}  {' '.join(spec.get('command') or [])}"
                  f"  models={','.join(spec.get('models') or []) or '-'}")
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_history(args: argparse.Namespace) -> int:
    from .history import import_chat, list_history, show_history

    command = args.history_command
    if command == "import":
        value = import_chat(args.path, agent=args.agent, workspace=getattr(args, 'workspace', '.'))
    elif command == "list":
        value = {"ok": True, "history": list_history(workspace=getattr(args, 'workspace', '.'))}
    else:
        value = show_history(args.path, limit=args.limit)
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_ERROR


def cmd_commands(args: argparse.Namespace) -> int:
    parser = build_parser()
    entries = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                entries.append({"command": name, "help": child.description or child.prog})
    if _is_json(args):
        _dump({"ok": True, "count": len(entries), "commands": entries})
    else:
        print(ui.section(f"HardwareEngineer commands · {len(entries)}"))
        for entry in entries:
            print(f"  {ui.pad(entry['command'], 16)} {entry['help']}")
    return EXIT_OK


def cmd_project(args: argparse.Namespace) -> int:
    from .files import create_project

    value = create_project(args.path, name=args.name)
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_ERROR


def cmd_start(args: argparse.Namespace) -> int:
    from .harness import SERVICE
    from .shell import Shell

    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    SERVICE.start(str(workspace))
    return Shell(workspace, lang=_lang(args), project=getattr(args, "project", None),
                 bom=getattr(args, "bom", None), source=getattr(args, "source", "auto")).run()


def cmd_shell(args: argparse.Namespace) -> int:
    from .shell import Shell

    shell = Shell(args.workspace, lang=_lang(args), project=args.project, bom=args.bom, source=args.source)
    return shell.run()


def _drag(path_text: str) -> int:
    """Entry point when Windows drops a file/folder onto the executable."""
    path = Path(path_text.strip().strip('"')).expanduser()
    if not path.exists():
        print(ui.banner(compact=True))
        ui.error(f"dropped path not found: {path}")
        if sys.stdin.isatty():
            input(ui.style("press Enter to exit…", "muted"))
        return EXIT_ERROR
    if path.is_file() and path.suffix.lower() not in (".eprj3", ".epro2"):
        print(ui.banner(compact=True))
        ui.warn("this file is not an .eprj3 folder index or .epro2 project archive")
        if path.suffix.lower() in (".csv", ".txt", ".json", ".md"):
            ui.info(f"reading {path.name}; launch `hw-audit shell` to browse workspace files")
        if sys.stdin.isatty():
            input(ui.style("press Enter to exit…", "muted"))
        return EXIT_ERROR
    project = path.parent if path.is_file() and path.suffix.lower() == ".eprj3" else path
    if project.is_dir() and detect_project(project) is None:
        print(ui.banner(compact=True))
        ui.warn(f"no .eprj3/.epro2 project in {project}; opening the terminal workbench instead")
        from .shell import Shell

        return Shell(project, lang="auto").run()
    print(ui.banner(subtitle="dropped project · check-all"))
    payload = run_check(Path.cwd(), project=str(project), lang=normalize_lang(None),
                        include_drc=False)
    _persist_check(payload, str(project))
    _render_check(payload, normalize_lang(None))
    code = EXIT_FINDINGS if payload.get("overall") == "fail" else EXIT_OK
    if sys.stdin.isatty():
        try:
            input(ui.style("press Enter to exit…", "muted"))
        except (EOFError, KeyboardInterrupt):
            pass
    return code


# ---------------------------------------------------------------------------------------------------------------
# JLC / MCP / OpenCode / circuit engines
# ---------------------------------------------------------------------------------------------------------------
def _jlc(args: argparse.Namespace):
    from .jlc import JlcClient

    return JlcClient(timeout=float(getattr(args, "timeout", 120.0)))


def _render_jlc_build(payload: dict[str, Any]) -> None:
    artifacts = payload.get("artifacts") or {}
    print()
    print(ui.section(f"JLCEDA build · {payload.get('elapsedSeconds', 0)} s · "
                     f"{'OK' if payload.get('ok') else 'ISSUES'}"))
    print(ui.kv("project", payload.get("project"), key_width=10))
    print(ui.kv("session", payload.get("session"), key_width=10))
    for key, label in (("bom", "BOM"), ("netlist", "netlist"), ("schematic_png", "schematic PNG"),
                       ("gerber", "Gerber"), ("pick_and_place", "pick & place"),
                       ("step", "STEP 3D"), ("obj", "OBJ 3D"), ("preview_3d", "3D preview")):
        if artifacts.get(key):
            print(ui.kv(label, artifacts[key], key_width=14))
    if artifacts.get("order_url"):
        print(ui.kv("purchase", artifacts["order_url"], key_width=14))
    sch = artifacts.get("drc_schematic") or []
    pcb = artifacts.get("drc_pcb") or {}
    print()
    print(ui.task_row("schematic DRC", "ok" if not sch else "warn", f"{len(sch)} item(s)"))
    print(ui.task_row("PCB DRC", "ok" if pcb.get("state") == "passed" else "warn",
                      f"{pcb.get('state')} · {pcb.get('totalCount', 0)} violation(s)"))
    routing = artifacts.get("routing") or {}
    if routing:
        print(ui.task_row("auto-route", "ok" if routing.get("success") else "warn",
                          f"{routing.get('successNetsCount', 0)}/{routing.get('totalNetsCount', 0)} nets"))
    for error in artifacts.get("errors") or []:
        print(ui.warn(error))


def cmd_jlc(args: argparse.Namespace) -> int:
    from .jlc import JlcError, search_docs, sync_docs, project_index

    command = args.jlc_command
    try:
        if command == "doctor":
            client = _jlc(args)
            value = {"binary": str(client.binary), "version": client.version(), "doctor": client.doctor(),
                     "mode": client.mode(), "sessions": client.sessions()}
            if _is_json(args):
                _dump(value)
            else:
                print(ui.section("嘉立创 EDA / EasyEDA Pro integration"))
                print(ui.kv("binary", value["binary"], key_width=10))
                print(ui.kv("version", value["version"], key_width=10))
                print(ui.kv("endpoint", value["doctor"].get("endpoint") or "-", key_width=10))
                print(ui.kv("connected", value["doctor"].get("connected"), key_width=10))
                print(ui.kv("mode", value["mode"], key_width=10))
                print(ui.kv("sessions", len(value["sessions"]), key_width=10))
                for session in value["sessions"][:8]:
                    print(ui.style(f"  {session.get('sessionId')}  {session.get('status')}  "
                                   f"{session.get('path') or '-'}", "muted"))
            return EXIT_OK
        if command == "sessions":
            value = _jlc(args).sessions()
            if _is_json(args):
                _dump({"ok": True, "sessions": value})
            else:
                print(ui.table(["SESSION", "STATUS", "HEADLESS", "PATH"],
                               [[item.get("sessionId"), item.get("status"), item.get("headless"),
                                 item.get("path")] for item in value]))
            return EXIT_OK
        if command == "close":
            if not args.session:
                ui.error("--session is required")
                return EXIT_ERROR
            value = _jlc(args).close(args.session, destroy=bool(args.destroy))
            _emit(args, value, _localized(value, _lang(args)) or "session closed")
            return EXIT_OK
        if command == "open":
            session = _jlc(args).open_project(args.project, headless=not bool(args.visible))
            payload = {"ok": True, "session": session, "project": args.project}
            if _is_json(args):
                _dump(payload)
            else:
                print(ui.ok(f"opened {args.project}"))
                print(ui.kv("session", session, key_width=10))
                print(ui.hint("use `hw-audit jlc build` to import, check, export and generate 3D"))
            if args.close:
                _jlc(args).close(session, destroy=True)
            return EXIT_OK
        if command == "build":
            payload = _jlc(args).build(args.project, headless=not bool(args.visible),
                                       keep=bool(args.keep), out_dir=args.out,
                                       purchase=bool(args.purchase),
                                       route=not bool(getattr(args, "no_route", False)))
            if _is_json(args):
                _dump(payload)
            else:
                _render_jlc_build(payload)
            return EXIT_OK if payload.get("ok") else EXIT_FINDINGS
        if command in ("3d", "preview"):
            payload = _jlc(args).build(args.project, headless=True, keep=False, out_dir=args.out)
            if _is_json(args):
                _dump(payload)
                return EXIT_OK if payload.get("ok") else EXIT_FINDINGS
            _render_jlc_build(payload)
            image = (payload.get("artifacts") or {}).get("preview_3d")
            if image and Path(image).is_file():
                print(ui.ok(f"3D preview: {image}"))
                if args.open:
                    try:
                        os.startfile(image)  # type: ignore[attr-defined]
                    except Exception:  # noqa: BLE001
                        pass
            return EXIT_OK if payload.get("ok") else EXIT_FINDINGS
        if command == "purchase":
            root = project_index(args.project).parent
            order_file = root / ".hw-audit" / "jlc" / "order-url.txt"
            url = order_file.read_text(encoding="utf-8").strip() if order_file.is_file() else ""
            if not url:
                payload = _jlc(args).build(args.project, headless=True, keep=False, out_dir=args.out)
                url = (payload.get("artifacts") or {}).get("order_url") or ""
            if not url:
                ui.error("no component order URL; the project needs a BOM/order check in JLCEDA")
                return EXIT_ERROR
            print(ui.ok(f"component order / 元件购买: {url}"))
            if not args.no_open:
                import webbrowser

                webbrowser.open(url)
            return EXIT_OK
        if command == "library-search":
            from .jlc_library import library_search

            client = JlcClient(timeout=180)
            session = client.open_bare(headless=True)
            try:
                value = library_search(client, session, args.query or None, lcsc=args.lcsc, limit=args.limit)
            finally:
                client.close(session, destroy=True)
            if _is_json(args):
                _dump({"ok": True, "query": args.query, "lcsc": args.lcsc, "devices": value})
            else:
                print(ui.section("嘉立创 library search"))
                print(ui.table(["NAME", "LCSC", "FOOTPRINT", "SYMBOL"],
                               [[item.get("name"), item.get("supplierId"),
                                 (item.get("footprint") or {}).get("name") or item.get("footprintName") or "",
                                 item.get("symbolUuid")] for item in value],
                               aligns=["left", "left", "left", "left"]))
            return EXIT_OK
        if command == "library-project":
            from .jlc_library import create_library_led_project

            try:
                value = create_library_led_project(friendly_name=args.name, headless=bool(args.headless),
                                                   route=not bool(args.no_route))
            except Exception as exc:  # noqa: BLE001
                ui.error(f"library project failed: {exc}")
                return EXIT_BRIDGE
            if _is_json(args):
                _dump(value)
            else:
                print(ui.section("嘉立创 library project"))
                print(ui.kv("project", value.get("project_name"), key_width=10))
                print(ui.kv("path", value.get("project_path"), key_width=10))
                print(ui.kv("session", value.get("session"), key_width=10))
                for item in value.get("components") or []:
                    print(f"  {ui.pad(item['designator'], 5)} {ui.pad(item['lcsc'], 10)} {item.get('mpn')}")
                pcb = value.get("pcb_result") or {}
                print(ui.kv("import", pcb.get("imported"), key_width=10))
                print(ui.kv("outline", "ok" if not (pcb.get("outline") or {}).get("error") else "error",
                            key_width=10))
                print(ui.kv("route", pcb.get("routing"), key_width=10))
                print(ui.kv("DRC", (pcb.get("drc") or {}).get("state"), key_width=10))
                print(ui.hint("the visible session is left open; continue wiring in 嘉立创 EDA"))
            return EXIT_OK if value.get("ok") else EXIT_FINDINGS
        if command == "docs":
            if args.jlc_docs_command == "sync":
                if args.full:
                    ui.warn("--full queries every type through the client and can take several minutes; "
                            "surfaces alone already cache all type names")
                value = sync_docs(args.workspace, full=bool(args.full), limit=args.limit, client=_jlc(args))
                if _is_json(args):
                    _dump(value)
                else:
                    print(ui.ok(f"API types: {value['apiTypes']} · format types: {value['formatTypes']} · "
                                f"details cached: {value['details']}"))
                    print(ui.kv("cache", value["directory"], key_width=8))
                    if value.get("truncated"):
                        print(ui.hint("surface names are complete; use `--limit N` to cache more type details, "
                                      "or `jlc docs show <Type>` on demand"))
                    for error in value.get("errors") or []:
                        print(ui.warn(error))
                return EXIT_OK
            if args.jlc_docs_command == "search":
                value = search_docs(args.query, args.workspace, limit=args.limit, client=_jlc(args))
                if _is_json(args):
                    _dump(value)
                else:
                    print(ui.section(f"JLC docs · {args.query}"))
                    for item in value.get("results") or []:
                        print(f"  {ui.style(item.get('kind'), 'accent'):<8} {item.get('name'):<34} "
                              f"{ui.style(item.get('comment') or '', 'muted')}")
                return EXIT_OK
            if args.jlc_docs_command == "show":
                client = _jlc(args)
                value = client.doc_api(class_name=args.name) if args.kind == "api" else client.doc_format(
                    class_name=args.name)
                if _is_json(args):
                    _dump(value)
                else:
                    print(json.dumps(value, ensure_ascii=False, indent=2))
                return EXIT_OK
            if args.jlc_docs_command == "open":
                import webbrowser

                webbrowser.open("https://prodocs.lceda.cn/api/reference/pro-api.html")
                return EXIT_OK
        if command == "sources":
            sources = [
                {"name": "EasyEDA Pro docs", "url": "https://prodocs.lceda.cn/"},
                {"name": "Editor API reference", "url": "https://prodocs.lceda.cn/api/reference/pro-api.html"},
                {"name": "Official eprj3 format", "url": "https://github.com/easyeda/easyeda-eprj3-format"},
                {"name": "Format skill", "url": "https://github.com/easyeda/easyeda-format-skill"},
                {"name": "eprj3 authoring skill", "url": "https://github.com/easyeda/easyeda-eprj3-skill"},
                {"name": "Open-source hardware search", "url": "https://github.com/search?q=easyeda+OR+lceda+OR+jlcpcb&type=repositories"},
            ]
            if _is_json(args):
                _dump({"ok": True, "sources": sources})
            else:
                print(ui.section("JLC / EasyEDA sources"))
                for item in sources:
                    print(f"  {ui.pad(item['name'], 28)} {item['url']}")
                print(ui.hint("use `hw-audit jlc github <query>` for a live all-time GitHub search"))
            return EXIT_OK
        if command == "github":
            import urllib.parse
            import urllib.request

            query = args.query
            params = urllib.parse.urlencode({"q": query, "sort": args.sort, "order": "desc",
                                             "per_page": max(1, min(args.limit, 100))})
            request = urllib.request.Request(f"https://api.github.com/search/repositories?{params}",
                                             headers={"Accept": "application/vnd.github+json",
                                                      "User-Agent": "hw-audit/1.0"})
            token = os.environ.get("GITHUB_TOKEN")
            if token:
                request.add_header("Authorization", f"Bearer {token}")
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = json.loads(response.read().decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                ui.error(f"GitHub search failed: {exc}")
                return EXIT_BRIDGE
            items = [{"name": item.get("full_name"), "url": item.get("html_url"),
                      "description": item.get("description"), "stars": item.get("stargazers_count"),
                      "updated": item.get("updated_at")} for item in (data.get("items") or [])]
            if _is_json(args):
                _dump({"ok": True, "query": query, "total": data.get("total_count"), "items": items})
            else:
                print(ui.section(f"GitHub · {query} · {data.get('total_count', 0)} results"))
                print(ui.table(["REPO", "STARS", "UPDATED", "DESCRIPTION"],
                               [[item["name"], item["stars"], item["updated"], item["description"] or ""]
                                for item in items]))
            return EXIT_OK
        if command == "api":
            if not args.confirm:
                ui.warn("arbitrary API calls are write-capable; add --confirm")
                return EXIT_OK
            client = _jlc(args)
            session = args.session or next((item.get("sessionId") for item in client.sessions()
                                            if item.get("status") == "alive"), "")
            if not session:
                ui.error("no live session; run `hw-audit jlc open <project>` first")
                return EXIT_BRIDGE
            value = client.call(session, args.class_name, args.method, args.args or [])
            if _is_json(args):
                _dump({"ok": True, "value": value})
            else:
                print(json.dumps(value, ensure_ascii=False, indent=2))
            return EXIT_OK
        if command == "cli":
            import subprocess

            client = _jlc(args)
            command_args = [str(client.binary), *list(args.cli_args or [])]
            completed = subprocess.run(command_args, cwd=str(Path.cwd()), capture_output=True, text=True,
                                       encoding="utf-8", errors="replace")
            sys.stdout.write(completed.stdout or "")
            sys.stderr.write(completed.stderr or "")
            return int(completed.returncode)
        if command == "mcp":
            import subprocess

            client = _jlc(args)
            return int(subprocess.call([str(client.binary), "--mcp", "stdio"]))
    except JlcError as exc:
        if _is_json(args):
            _dump({"ok": False, "error": exc.to_dict()})
        else:
            ui.error(f"{exc.code}: {exc.message}")
        return EXIT_BRIDGE
    except (ValueError, OSError) as exc:
        ui.error(str(exc))
        return EXIT_ERROR
    ui.error(f"unknown jlc command {command}")
    return EXIT_ERROR


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp import McpServer, serve

    if getattr(args, "list_tools", False):
        server = McpServer(args.workspace, lang=_lang(args), project=args.project, bom=args.bom,
                           source=args.source)
        tools = server._tool_list()
        from .mcp_registry import load as load_mcp_servers

        external = load_mcp_servers(getattr(args, 'workspace', '.')).get("servers") or {}
        if _is_json(args):
            _dump({"ok": True, "count": len(tools), "tools": tools,
                   "external_servers": [{"name": name, **spec} for name, spec in external.items()]})
        else:
            print(ui.section(f"MCP tools · {len(tools)}"))
            for item in tools:
                print(f"  {ui.pad(item['name'], 34)} {item.get('description') or ''}")
            if external:
                print(ui.section(f"External MCP servers · {len(external)}"))
                for name, spec in external.items():
                    print(f"  {ui.pad(name, 20)} {' '.join(spec.get('command') or [])}")
        return EXIT_OK
    if getattr(args, "self_test", False):
        server = McpServer(args.workspace, lang=_lang(args), project=args.project, bom=args.bom,
                           source=args.source)
        payload = server.self_test()
        if _is_json(args):
            _dump(payload)
        else:
            print(ui.section(f"MCP self-test · {payload['total']} tools"))
            print(ui.kv("counts", json.dumps(payload["counts"], ensure_ascii=False), key_width=8))
            for row in payload["tools"]:
                print(ui.task_row(row["tool"], "ok" if row["status"] in ("ok", "pending_confirmation")
                                  else "warn", row["status"]))
        return EXIT_OK if payload["ok"] else EXIT_FINDINGS
    return serve(args.workspace, lang=_lang(args), project=args.project, bom=args.bom, source=args.source)


def cmd_engine(args: argparse.Namespace) -> int:
    from .circuits.engines import generate_from_request, list_engines

    if args.engine_command == "list":
        engines = list_engines()
        from .hdl import list_tools as list_hdl_tools

        for item in list_hdl_tools():
            engines.append({"id": f"hdl.{item['id']}", "category": "hdl",
                            "title": {"en": item["name"], "zh": item["name"]},
                            "description": {"en": ", ".join(item["capabilities"]),
                                            "zh": ", ".join(item["capabilities"])},
                            "installed": item["installed"]})
        if _is_json(args):
            _dump({"ok": True, "engines": engines})
        else:
            print(ui.section("Circuit engines"))
            print(ui.table(["ID", "CLASS", "TITLE", "DESCRIPTION"],
                           [[item["id"], item["category"], item["title"].get(_lang(args)) or item["title"].get("en"),
                             item["description"].get(_lang(args)) or item["description"].get("en")]
                            for item in engines],
                           aligns=["left", "left", "left", "left"],
                           styles=["accent", "muted", "ink", "muted"]))
        return EXIT_OK
    if args.engine_command == "generate":
        text = (args.text or " ".join(args.parts or [])).strip()
        if not text:
            ui.error("provide a circuit request, e.g. `engine generate \"5V RC low-pass\"`")
            return EXIT_ERROR
        llm = _llm(args) if args.ai else None
        try:
            result = generate_from_request(text, workspace=args.workspace, engine=args.engine,
                                           out=args.out, overwrite=bool(args.overwrite), llm=llm,
                                           open_after=bool(args.open))
        except (ValueError, OSError) as exc:
            ui.error(str(exc))
            return EXIT_ERROR
        if args.build:
            from .jlc import JlcClient

            payload = JlcClient(timeout=180).build((result.get("project") or {}).get("project") or args.out,
                                                   headless=True, keep=False, purchase=bool(args.purchase))
            result["jlc"] = payload
            if _is_json(args):
                _dump(result)
            else:
                print()
                print(ui.section(f"Circuit engine · {result.get('engine')}"))
                print(ui.kv("selection", (result.get("selection") or {}).get("method"), key_width=10))
                print(ui.kv("project", (result.get("project") or {}).get("project"), key_width=10))
                _render_jlc_build(payload)
            return EXIT_OK if payload.get("ok") else EXIT_FINDINGS
        if _is_json(args):
            _dump(result)
        else:
            print()
            print(ui.section(f"Circuit engine · {result.get('engine')}"))
            print(ui.kv("selection", (result.get("selection") or {}).get("method"), key_width=10))
            print(ui.kv("project", (result.get("project") or {}).get("project"), key_width=10))
            print(ui.kv("schematic", (result.get("project") or {}).get("schematic"), key_width=10))
            if result.get("analysis"):
                print(ui.kv("analysis", json.dumps(result["analysis"], ensure_ascii=False), key_width=10))
            print(ui.hint("next: `hw-audit jlc build <project>` for real DRC/3D/BOM/order"))
        return EXIT_OK
    ui.error(f"unknown engine command {args.engine_command}")
    return EXIT_ERROR


def cmd_repair(args: argparse.Namespace) -> int:

    lang = _lang(args)

    project_path = _project_arg(args)

    bom_path = getattr(args, "bom", None)

    loaded: LoadedSnapshot | None = None

    finding: dict[str, Any] | None = None

    used = "file"

    try:

        if getattr(args, "report", None):

            data = json.loads(Path(args.report).expanduser().read_text(encoding="utf-8-sig"))

            finding = next((item for item in data.get("findings") or [] if item.get("id") == args.finding), None)

            if finding is None:

                from .errors import FindingNotFoundError



                raise FindingNotFoundError("error.finding_not_found", id=args.finding)

            evidence_sources = (finding.get("evidence") or {}).get("source") or {}

            used = "live" if any(value == "live" for value in evidence_sources.values()

                                 if isinstance(value, str)) else "file"

            if project_path:

                # Load the project only to validate file-channel repairs and to re-run the audit afterwards.

                report, loaded = run_loaded_audit(mode=args.mode, project=project_path, bom=bom_path,

                                                  source="file", bridge=_client(args), lang=lang)

        else:

            report, loaded = run_loaded_audit(mode=args.mode, project=project_path, bom=bom_path,

                                              source=args.source, bridge=_client(args), lang=lang)

            used = loaded.used

            finding = next((item for item in report.get("findings") or [] if item.get("id") == args.finding), None)

            if finding is None:

                from .errors import FindingNotFoundError



                raise FindingNotFoundError("error.finding_not_found", id=args.finding)



        channel = args.channel or ("live" if used == "live" else "file")

        actions = plans_for_finding(finding, args.option, channel)

        confirm = bool(args.confirm) and not bool(getattr(args, "dry_run", False))

        backend = None

        if confirm:

            if channel == "live":

                backend = LiveRepairBackend(_client(args), None)

            else:

                if not project_path:

                    from .errors import ProjectNotFoundError



                    raise ProjectNotFoundError("project_none_detected", path=str(Path.cwd()))

                backend = FileRepairBackend(project_path, bom_path,

                                            backup_dir=Path(project_path) / ".hw-audit" / "backups")



        def revalidate() -> tuple[bool, dict[str, Any]]:

            fresh, _ = run_loaded_audit(mode=args.mode, project=project_path if channel == "file" else None,

                                        bom=bom_path if channel == "file" else None,

                                        source="live" if channel == "live" else "file",

                                        bridge=_client(args), lang=lang)

            remaining = [item for item in fresh.get("findings") or [] if item.get("id") == args.finding]

            return not remaining, {"findingRemoved": not remaining,

                                   "remaining": len(fresh.get("findings") or []),

                                   "source": fresh["source"]["used"]}



        result = apply_repairs(actions, backend, confirm=confirm,

                               journal_path=_journal(args, Path(loaded.project_path) if loaded and loaded.project_path

                                                     else (Path(project_path) if project_path else None)),

                               revalidate=revalidate if confirm else None)

    except HwAuditError as exc:

        return _fail(args, exc)

    payload = result.to_dict()

    payload["findingId"] = args.finding

    payload["channel"] = channel

    if getattr(args, "report", None):

        payload["report"] = str(Path(args.report).expanduser())

    if getattr(args, "dry_run", False):

        payload["dryRunRequested"] = True

    _emit(args, payload, _localized(payload, _lang(args)))

    return EXIT_OK if payload.get("ok") else EXIT_REPAIR





# ---------------------------------------------------------------------------------------------------------------

# DRC

# ---------------------------------------------------------------------------------------------------------------


def cmd_monitor(args: argparse.Namespace) -> int:
    import time

    from .trace import path_for

    path = path_for(getattr(args, 'workspace', '.'))
    print(ui.section(f"Live tool-call panel · {path}"))
    offset = 0
    shown = 0
    while True:
        if path.is_file():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                handle.seek(offset)
                for line in handle:
                    offset = handle.tell()
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    shown += 1
                    print("\n" + ui.style(f"[{row.get('ts')}] {row.get('tool')}", "accent"))
                    print("  args:", json.dumps(row.get("args") or {}, ensure_ascii=False))
                    if row.get("result"):
                        print("  result:", row.get("result"))
                    if args.limit and shown >= args.limit:
                        return EXIT_OK
        if not args.follow:
            return EXIT_OK
        time.sleep(args.interval)


def cmd_trace(args: argparse.Namespace) -> int:
    from .trace import path_for, tail

    rows = tail(args.workspace, limit=args.limit, follow=args.follow)
    if _is_json(args):
        _dump({"ok": True, "path": str(path_for(getattr(args, 'workspace', '.'))), "calls": rows})
    else:
        print(ui.section(f"Transparent tool trace · {path_for(getattr(args, 'workspace', '.'))}"))
        for row in rows:
            print(f"  {row.get('ts')} {ui.pad(row.get('tool', ''), 34)} "
                  f"{'ok' if row.get('ok') else 'error'}  {json.dumps(row.get('args') or {}, ensure_ascii=False)[:120]}")
    return EXIT_OK


def cmd_platform(args: argparse.Namespace) -> int:
    import shutil
    import webbrowser

    platform = args.platform
    if args.platform_command == "status":
        token_env = "GH_TOKEN" if platform == "github" else "GITCODE_TOKEN"
        value = {"ok": True, "platform": platform, "tokenConfigured": bool(os.environ.get(token_env)),
                 "git": shutil.which("git"), "cli": shutil.which("gh") if platform == "github" else None,
                 "tokenEnv": token_env}
    else:
        if platform == "github" and shutil.which("gh"):
            value = {"ok": True, "platform": platform, "action": "run", "command": "gh auth login"}
            if not args.no_open:
                webbrowser.open("https://github.com/login/device")
        else:
            url = "https://github.com/login" if platform == "github" else "https://gitcode.com/login"
            if not args.no_open:
                webbrowser.open(url)
            value = {"ok": True, "platform": platform, "url": url,
                     "tokenEnv": "GH_TOKEN" if platform == "github" else "GITCODE_TOKEN",
                     "message": "Set the token environment variable, then use repo connect/upload."}
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_ERROR


def cmd_repo(args: argparse.Namespace) -> int:
    from .gitrepo import commit, connect, status, upload

    command = args.repo_command
    if command == "status":
        value = status(args.path)
    elif command == "connect":
        if not args.url:
            ui.error("--url is required")
            return EXIT_ERROR
        value = connect(args.path, args.url, remote=args.remote)
    elif command == "commit":
        value = commit(args.path, args.message or "HardwareEngineer update")
    else:
        value = upload(args.path, args.message or "HardwareEngineer update", remote=args.remote,
                       branch=args.branch, confirm=bool(args.confirm))
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_diy_mcp(args: argparse.Namespace) -> int:
    import shlex

    from .mcp_bridge import call_server
    from .mcp_registry import add, load, remove

    command = args.diy_command
    if command == "list":
        value = {"ok": True, **load(getattr(args, 'workspace', '.'))}
    elif command == "add":
        if not args.name or not args.command:
            ui.error("--name and --command are required")
            return EXIT_ERROR
        value = add(args.name, shlex.split(args.command), workspace=getattr(args, 'workspace', '.'))
    elif command == "remove":
        value = remove(args.name or "", workspace=getattr(args, 'workspace', '.'))
    else:
        value = {"ok": True, "result": call_server(args.workspace, args.name or "", args.tool or "",
                                                    json.loads(args.args or "{}"))}
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_tui(args: argparse.Namespace) -> int:
    from .tui import run_tui

    return run_tui(args.workspace, lang=_lang(args))


def cmd_menu(args: argparse.Namespace) -> int:
    from .menu import run_menu

    return run_menu(args.workspace, lang=_lang(args))


def cmd_free(args: argparse.Namespace) -> int:
    from .modelconfig import model_catalog

    items = model_catalog(free_only=True)
    if _is_json(args):
        _dump({"ok": True, "count": len(items), "models": items})
    else:
        print(ui.section(f"Free-tier models · {len(items)}"))
        for item in items:
            print(f"  {ui.pad(item['provider'], 12)} {ui.pad(item['model'], 38)} {item['note']}")
        print(ui.hint("Free tiers still require the provider's own API key and are rate-limited."))
    return EXIT_OK


EASYBOARD_SUBCOMMANDS = {"doctor", "window", "parts", "common", "fab", "pins", "sim", "circuit",
                          "calc", "datasheet", "boards", "inspect", "release", "showcase", "summary",
                          "selftest", "golden", "evidence", "lint", "verify-netlist", "reroute"}


def cmd_jlc_plugin(args: argparse.Namespace) -> int:
    from . import jlc_plugin

    if args.plugin_command == "export":
        value = jlc_plugin.export(args.out or ".")
    elif args.plugin_command == "open":
        value = jlc_plugin.reveal()
    elif args.plugin_command == "install":
        value = jlc_plugin.install()
    else:
        value = jlc_plugin.status()
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_lcsc(args: argparse.Namespace) -> int:
    from . import lcsc_db

    if args.lcsc_command == "search":
        value = lcsc_db.search(args.keyword or "", category=args.category or "", limit=args.limit)
    elif args.lcsc_command == "get":
        value = lcsc_db.get_by_code(args.code or "")
    else:
        value = lcsc_db.status()
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_evolve(args: argparse.Namespace) -> int:
    from . import evolution

    gens = args.generations or 20
    result = evolution.evolve(evolution.init_population(10, seed=42),
                               generations=gens, seed=42)
    _dump(result)
    return EXIT_OK


def cmd_blind_box(args: argparse.Namespace) -> int:
    from . import blind_box

    seed = args.seed or 42
    value = blind_box.blind_box(seed)
    _dump(value)
    return EXIT_OK


def cmd_design_factory(args: argparse.Namespace) -> int:
    """Autonomous design factory: mutate -> design -> red-blue review -> ERC -> repeat."""
    from . import circuit_pack, redblue

    prompt = args.prompt or "LM2596 12V to 5V buck with LED indicator"
    rounds = args.rounds or 5
    results = []

    for i in range(1, rounds + 1):
        # Mutate: pick a circuit, optionally escalate complexity
        from .circuit_pack import NAMES

        if i == 1:
            name = "lm2596_adj_buck"
        elif i == 2:
            name = "buck"
        elif i == 3:
            name = "buck_dual_output"
        elif i == 4:
            name = "synchronous_buck"
        elif i == 5:
            name = "isolated_power_supply"
        else:
            name = NAMES[i % len(NAMES)]

        netlist = circuit_pack.make(name)
        from .redblue import run_redblue
        review = run_redblue(netlist, netlist.get("modules"), max_rounds=3)

        results.append({
            "round": i,
            "circuit": name,
            "ok": review["ok"],
            "converged": review["converged"],
            "ercErrors": len(review["rounds"][0]["erc"]["errors"]) if review["rounds"] else -1,
            "redAttacks": len(review["rounds"][0]["redAttacks"]) if review["rounds"] else -1,
            "components": len(netlist.get("modules") or {}),
            "nets": len((netlist.get("netlist") or {}).get("connections") or []),
        })

    _dump({"ok": True, "rounds": rounds, "results": results,
           "message": "design factory completed; all rounds processed"})
    return EXIT_OK


def cmd_jlc_auto(args: argparse.Namespace) -> int:
    """Auto-launch EDA, start daemon, check health, create project if connected."""
    import json as _json
    import os
    import subprocess
    import sys
    import time

    # Find easyeda binary
    easyeda = None
    for candidate in [Path(sys.executable).parent / "_internal" / "easyeda.exe",
                      Path(sys.executable).parent / "easyeda.exe",
                      Path(__file__).resolve().parents[1] / "easyeda-agent-main" / "bin" / "easyeda.exe"]:
        if candidate.is_file():
            easyeda = str(candidate)
            break
    if not easyeda:
        _dump({"ok": False, "error": "easyeda backend not found"})
        return EXIT_FINDINGS

    # Start daemon
    daemon_proc = subprocess.Popen([easyeda, "daemon", "start"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)

    # Check health
    try:
        health = subprocess.run([easyeda, "health"], capture_output=True, text=True, timeout=15)
        health_text = health.stdout.strip()
        start = health_text.find("{")
        health_data = _json.loads(health_text[start:]) if start >= 0 else {}
    except Exception as exc:
        _dump({"ok": False, "error": f"health check failed: {exc}"})
        return EXIT_FINDINGS

    windows = ((health_data.get("found") or {}).get("raw") or {}).get("windows") or []
    port = (health_data.get("found") or {}).get("port")

    result = {"ok": bool(windows), "daemon": health_data.get("status"), "port": port,
              "windows": len(windows), "project": args.project or "auto"}

    if windows:
        # Try to create/open project
        try:
            create = subprocess.run([easyeda, "project", "create",
                                   "--name", args.project or "HardwareEngineer Auto",
                                   "--uuid", args.uuid or ""],
                                  capture_output=True, text=True, timeout=30)
            result["projectCreate"] = {"ok": create.returncode == 0,
                                       "stdout": create.stdout[:500]}
        except Exception as exc:
            result["projectCreate"] = {"ok": False, "error": str(exc)}
    else:
        result["blocked"] = "no EDA window; import connector .eext and enable external interaction"

    _dump(result)
    return EXIT_OK if result.get("ok") else EXIT_FINDINGS


def cmd_reason(args: argparse.Namespace) -> int:
    from . import reasoning

    value = reasoning.reason(args.prompt, out=args.out)
    _dump(value)
    return EXIT_OK


def cmd_orchestrate(args: argparse.Namespace) -> int:
    from . import orchestrator
    import json as _json

    command = args.orchestrate_command
    if command == "init":
        value = orchestrator.init(args.prompt, getattr(args, 'workspace', '.'))
    elif command == "status":
        value = orchestrator.status(getattr(args, 'workspace', '.'))
    elif command == "advance":
        value = orchestrator.advance(args.lock, _json.loads(Path(args.evidence).read_text(encoding="utf-8-sig")), getattr(args, 'workspace', '.'))
    elif command == "review":
        value = orchestrator.review(_json.loads(Path(args.input).read_text(encoding="utf-8-sig")), getattr(args, 'workspace', '.'))
    else:
        value = orchestrator.change_request(args.lock, args.reason, args.rewind_to, getattr(args, 'workspace', '.'))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_design_gate(args: argparse.Namespace) -> int:
    from . import design_gate

    if args.template:
        value = design_gate.template()
        if args.out:
            Path(args.out).expanduser().resolve().write_text(
                __import__("json").dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            value = {"ok": True, "template": str(Path(args.out).expanduser().resolve())}
        _dump(value)
        return EXIT_OK
    if not args.record:
        _dump({"ok": False, "error": "--record or --template is required"})
        return EXIT_FINDINGS
    value = design_gate.evaluate(design_gate.load(args.record))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_staged_flow(args: argparse.Namespace) -> int:
    from . import staged_flow

    value = staged_flow.run(args.prompt, out=args.out, evidence=args.evidence)
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_project_flow(args: argparse.Namespace) -> int:
    from . import project_flow

    value = project_flow.run(args.prompt, out=args.out)
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_circuit_apis(args: argparse.Namespace) -> int:
    from . import circuit_apis

    value = circuit_apis.status()
    _dump(value) if _is_json(args) else print(json.dumps(value, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_circuit_pack(args: argparse.Namespace) -> int:
    from . import circuit_pack
    from .schematic_svg import render

    if args.pack_command == "list":
        _dump({"ok": True, "count": len(circuit_pack.NAMES), "circuits": circuit_pack.NAMES})
        return EXIT_OK
    if args.pack_command == "all":
        target = Path(args.out).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        made = []
        for name in circuit_pack.NAMES:
            value = circuit_pack.make(name)
            svg = render(value, target / f"{name}.svg")
            made.append({"name": name, "schematic": str(svg),
                         "components": len(value.get("modules") or {}),
                         "nets": len((value.get("netlist") or {}).get("connections") or [])})
        if _is_json(args):
            _dump({"ok": True, "count": len(made), "schematics": made, "out": str(target)})
        else:
            print(f"rendered {len(made)} circuit schematics into {target}")
            for row in made:
                print(f"  {row['name']:<22} {row['components']:>2} parts  {row['nets']:>2} nets")
        return EXIT_OK
    value = circuit_pack.make(args.name)
    target = Path(args.out).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    svg = render(value, target / f"{args.name}.svg")
    _dump({"ok": True, "name": args.name, "schematic": str(svg),
           "components": len(value.get("modules") or {}),
           "nets": len((value.get("netlist") or {}).get("connections") or [])})
    return EXIT_OK


def cmd_circuit_think(args: argparse.Namespace) -> int:
    from . import circuit_think

    _dump(circuit_think.design_memo(args.prompt))
    return EXIT_OK


def cmd_circuit_compose(args: argparse.Namespace) -> int:
    from . import circuit_compose

    if args.compose_command == "blocks":
        _dump({"ok": True, "blocks": circuit_compose.block_specs()})
        return EXIT_OK
    if args.compose_command == "presets":
        _dump({"ok": True, "presets": list(circuit_compose.PRESETS)})
        return EXIT_OK
    blocks = args.blocks.split(",") if args.blocks else circuit_compose.PRESETS[args.preset]
    _dump(circuit_compose.render_composed(blocks, args.out, title=args.preset or "custom"))
    return EXIT_OK


def cmd_circuit_train(args: argparse.Namespace) -> int:
    from . import circuit_train

    if args.train_command == "corpora":
        _dump(circuit_train.catalog())
        return EXIT_OK
    if args.train_command == "download":
        _dump(circuit_train.download_notes(args.corpus))
        return EXIT_OK
    if args.train_command == "export":
        value = circuit_train.export_pairs(args.out)
        if args.composed:
            value2 = circuit_train.export_composed_pairs(args.out)
            value = {**value, "composed": value2}
        _dump(value)
        return EXIT_OK
    if args.train_command == "script":
        _dump(circuit_train.train_script(args.out))
        return EXIT_OK
    _dump(circuit_train.catalog())
    return EXIT_OK


def cmd_blockdsl(args: argparse.Namespace) -> int:
    from . import blockdsl
    from .schematic_svg import render

    if args.block_command == "schema":
        _dump(blockdsl.schema())
        return EXIT_OK
    if args.block_command == "compose":
        value = blockdsl.synthesize("", selection=args.selection)
    elif getattr(args, "free", False):
        value = blockdsl.free_selection(args.prompt or "")
    else:
        value = blockdsl.synthesize(args.prompt or "")
    target = Path(args.out).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    svg = render(value, target / "schematic.svg")
    if args.netlist:
        (target / "netlist.json").write_text(__import__("json").dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _dump({"ok": True, "schematic": str(svg), "components": len(value.get("modules") or {}),
           "nets": len((value.get("netlist") or {}).get("connections") or []),
           "blocks": [item.get("type") for item in value.get("selection") or []]})
    return EXIT_OK


def cmd_hardwareboard_auto(args: argparse.Namespace) -> int:
    from . import hardwareboard_auto

    value = hardwareboard_auto.run(args.prompt, project=args.project, spec=args.spec,
                                   execute=args.execute, out=args.out)
    _dump(value) if _is_json(args) else print(value.get("status") or value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_hardwareboard_engine(args: argparse.Namespace) -> int:
    from . import hardwareboard_engine

    raw = list(args.args)
    if raw and raw[0] in ("build", "plan"):
        _dump({"ok": False, "error": "build/plan modes are removed; use hardwareboard-auto --execute"})
        return EXIT_FINDINGS
    as_json = "--json" in raw or _is_json(args)
    raw = [item for item in raw if item not in ("--json", "--no-color")]
    value = hardwareboard_engine.run(raw)
    if as_json:
        _dump(value)
    else:
        if value.get("stdout"):
            print(value["stdout"], end="")
        if value.get("stderr"):
            print(value["stderr"], file=__import__("sys").stderr, end="")
        if not value.get("ok") and value.get("error"):
            print(value["error"], file=__import__("sys").stderr)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_hardwareboard(args: argparse.Namespace) -> int:
    raw = [item for item in args.args if item not in ("--json", "--no-color")]
    as_json = "--json" in args.args or _is_json(args)
    if raw and raw[0] in ("build", "plan"):
        _dump({"ok": False, "error": "build/plan modes are removed; use hardwareboard-auto --execute"})
        return EXIT_FINDINGS
    if raw and raw[0] in EASYBOARD_SUBCOMMANDS:
        return cmd_hardwareboard_engine(args)
    from . import hardwareboard_go

    value = hardwareboard_go.run(raw, as_json=as_json)
    if as_json:
        _dump(value)
    else:
        if value.get("stdout"):
            print(value["stdout"])
        if value.get("stderr"):
            print(value["stderr"], file=__import__("sys").stderr)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_corpus(args: argparse.Namespace) -> int:
    from . import github_corpus

    if args.corpus_command == "search":
        value = github_corpus.search(args.query, limit=args.limit)
    elif args.corpus_command == "collect":
        value = github_corpus.collect(args.query, limit=args.limit, max_mb=args.max_mb, workspace=getattr(args, 'workspace', '.'))
    else:
        value = github_corpus.report(getattr(args, 'workspace', '.'))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_easyeda_go(args: argparse.Namespace) -> int:
    from . import easyeda_go

    if not args.args:
        value = easyeda_go.status()
    else:
        value = easyeda_go.run(args.args, cwd=getattr(args, 'workspace', '.'))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_design_rules(args: argparse.Namespace) -> int:
    from . import design_rules

    if args.official is not None:
        design_rules.save({"officialLibraryOnly": args.official}, getattr(args, 'workspace', '.'))
    if args.flow:
        design_rules.save({"layout": {"signalFlow": args.flow}}, getattr(args, 'workspace', '.'))
    if args.vertical:
        design_rules.save({"layout": {"vertical": args.vertical}}, getattr(args, 'workspace', '.'))
    _dump({"ok": True, "rules": design_rules.load(getattr(args, 'workspace', '.')),
           "path": str(design_rules.path(getattr(args, 'workspace', '.')))})
    return EXIT_OK


def cmd_schematic(args: argparse.Namespace) -> int:
    from .circuitagent import synthesize

    output = Path(args.out)
    if output.suffix.lower() == ".svg":
        netlist_path = output.with_name("netlist.json")
    else:
        netlist_path = output / "netlist.json"
    value = synthesize(args.prompt, out=netlist_path, write_netlist=args.netlist)
    _dump({"ok": bool(value.get("ok")), "netlist": value.get("output"),
           "schematic": value.get("schematic"), "components": len(value.get("modules") or {}),
           "nets": len((value.get("netlist") or {}).get("connections") or [])})
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_provider(args: argparse.Namespace) -> int:
    from . import custom_providers

    if args.provider_command == "list":
        value = custom_providers.list_all(getattr(args, 'workspace', '.'))
    elif args.provider_command == "remove":
        value = custom_providers.remove(args.id, getattr(args, 'workspace', '.'))
    else:
        value = custom_providers.add(args.id, name=args.name or args.id, base_url=args.base_url,
                                     models=args.model or [], workspace=getattr(args, 'workspace', '.'))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_models_lock(args: argparse.Namespace) -> int:
    from . import model_lock

    if args.unfreeze:
        value = model_lock.unfreeze(getattr(args, 'workspace', '.'))
    elif args.verify:
        value = model_lock.verify(getattr(args, 'workspace', '.'))
    else:
        value = model_lock.freeze(getattr(args, 'workspace', '.'))
    _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_extensions(args: argparse.Namespace) -> int:
    from .extensions import mcp_servers, skills

    _dump({"ok": True, "skills": skills(getattr(args, 'workspace', '.')), "mcp": mcp_servers(getattr(args, 'workspace', '.'))})
    return EXIT_OK


def cmd_datasheet(args: argparse.Namespace) -> int:
    from .extensions import datasheet

    value = datasheet(args.pdf, workspace=args.workspace, max_pages=args.max_pages)
    _dump(value)
    return EXIT_OK


def cmd_audit(args: argparse.Namespace) -> int:
    from .extensions import audit, audit_read

    if args.read:
        _dump(audit_read(workspace=args.workspace, limit=args.limit))
    else:
        _dump(audit(args.action, args.detail, workspace=getattr(args, 'workspace', '.')))
    return EXIT_OK


def cmd_pipeline(args: argparse.Namespace) -> int:
    from . import pipeline

    collected = []

    def on_step(step):
        collected.append(step)
        if not _is_json(args):
            print(f"  [{step['stage']:<10}] {step['status']:<5} {step.get('detail')}", flush=True)

    value = pipeline.run(args.prompt, out=args.out, on_step=on_step)
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Pipeline result"))
        for path_value in value.get("outputs", {}).values():
            if path_value:
                print(f"  {path_value}")
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_cad3d(args: argparse.Namespace) -> int:
    from .cad3d import enclosure

    value = enclosure(length=args.length, width=args.width, height=args.height,
                      wall=args.wall, floor=args.floor, standoff=args.standoff,
                      hole=args.hole, usb=not args.no_usb, out=args.out)
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("3D enclosure · five-stage agent workflow"))
        for step in value.get("steps", []):
            print(f"  [{step['stage']:<8}] {step['status']:<5} {step.get('detail')}")
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_jlc_openapi(args: argparse.Namespace) -> int:
    from . import jlc_openapi

    if not args.args:
        value = jlc_openapi.status()
    else:
        value = jlc_openapi.call(args.args, cwd=getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_jlc_auth(args: argparse.Namespace) -> int:
    from . import jlc_auth

    if args.auth_command == "status":
        value = jlc_auth.status()
    elif args.auth_command == "clear":
        value = jlc_auth.clear()
    else:
        access = args.access_key
        secret = args.secret_key
        if not access:
            import getpass

            access = getpass.getpass("JLC AccessKey: ").strip()
        if not secret:
            import getpass

            secret = getpass.getpass("JLC SecretKey: ").strip()
        if not access or not secret:
            ui.error("AccessKey and SecretKey are required")
            return EXIT_ERROR
        value = jlc_auth.save(access, secret)
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_ERROR


def cmd_jlc_open(args: argparse.Namespace) -> int:
    from . import jlc_auth
    from .jlc import find_binary

    auth = jlc_auth.status()
    local = find_binary() is not None
    value = {"ok": True, "credentials": auth, "localEasyEDA": local,
             "business": {
                 "pcb": {"path": "local JLCEDA CLI", "available": local},
                 "3d": {"path": "local JLCEDA 3D export/preview", "available": local},
                 "smt": {"path": "JLC Open Platform API", "available": False,
                         "blocker": "official endpoint list + signature spec + account permission required"},
                 "cnc": {"path": "JLC Open Platform API", "available": False,
                         "blocker": "official endpoint list + signature spec + account permission required"},
                 "3d_print": {"path": "JLC Open Platform API", "available": False,
                              "blocker": "official endpoint list + signature spec + account permission required"},
             }}
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK


def cmd_circuitagent(args: argparse.Namespace) -> int:
    from . import circuitagent

    command = args.ca_command
    if command == "blocks":
        value = {"ok": True, "blocks": circuitagent.blocks()}
    elif command == "synth":
        value = circuitagent.synthesize(args.prompt or "", out=args.out)
    elif command == "search":
        value = circuitagent.search(args.query or args.prompt or "", limit=args.limit)
    elif command == "impedance":
        value = circuitagent.impedance(mode=args.mode, target_z=args.target_z,
                                       dielectric_h_mm=args.h_mm, dielectric_er=args.er,
                                       trace_thickness_mm=args.t_mm, trace_gap_mm=args.gap_mm)
    elif command == "bom":
        value = circuitagent.bom(args.query or [])
    else:
        value = {"ok": True, "forma": circuitagent.forma_available()}
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_forma(args: argparse.Namespace) -> int:
    from . import circuitagent

    value = circuitagent.forma([args.forma_command, *args.args], cwd=getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(value)
    else:
        if value.get("stdout"):
            print(value["stdout"])
        if value.get("stderr"):
            print(value["stderr"])
        if not value.get("ok"):
            print(value.get("error") or f"forma exit {value.get('exitCode')}")
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_model_browser(args: argparse.Namespace) -> int:
    from .model_browser import _rows

    if getattr(args, "list", False):
        rows = _rows()
        _dump({"ok": True, "count": len(rows), "sample": rows[:20]})
        return EXIT_OK
    from .model_browser import run

    return run()


def cmd_models_all(args: argparse.Namespace) -> int:
    from .model_snapshot import providers as snapshot_providers

    query = (args.query or "").lower()
    rows = []
    for provider, data in snapshot_providers().items():
        for model_id, model in (data.get("models") or {}).items():
            name = model.get("name") if isinstance(model, dict) else model_id
            if query and query not in provider.lower() and query not in str(model_id).lower() and query not in str(name).lower():
                continue
            shown = provider.replace("opencode", "hardwareengineer")
            rows.append({"provider": shown, "model": model_id, "name": name})
    if _is_json(args):
        _dump({"ok": True, "count": len(rows), "models": rows})
    else:
        print(ui.section(f"Model catalog · {len(rows)}"))
        for row in rows[:args.limit]:
            print(f"  {ui.pad(row['provider'], 22)} {ui.pad(row['model'], 48)} {row['name']}")
        if len(rows) > args.limit:
            print(ui.hint(f"showing {args.limit} of {len(rows)}; use --limit or --json"))
    return EXIT_OK


def cmd_superagent(args: argparse.Namespace) -> int:
    from . import superagent

    command = args.super_command
    if command == "plan":
        value = superagent.plan(args.query or "", budget=args.budget)
    elif command == "bench":
        value = superagent.benchmark()
    elif command == "search":
        value = {"ok": True, "results": superagent.search(args.query or "")}
    else:
        value = superagent.status()
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_agentapi(args: argparse.Namespace) -> int:
    from . import agentapi

    command = args.agentapi_command
    if command == "list":
        profiles = agentapi.load(getattr(args, 'workspace', '.'))["agents"]
        value = {"ok": True, "count": len(profiles), "agents": profiles}
    elif command == "setup":
        if not args.name or not args.base_url or not args.model:
            ui.error("--name, --base-url and --model are required")
            return EXIT_ERROR
        value = agentapi.setup(args.name, base_url=args.base_url, api_key=args.api_key or "",
                               model=args.model, workspace=getattr(args, 'workspace', '.'))
    elif command == "remove":
        value = agentapi.remove(args.name or "", workspace=getattr(args, 'workspace', '.'))
    else:
        value = agentapi.call(args.name or "", args.prompt or "ping", workspace=getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_codeagents(args: argparse.Namespace) -> int:
    import shutil
    import subprocess

    from .agents import load

    agents = load(getattr(args, 'workspace', '.'))["agents"]
    name = getattr(args, "name", None)
    if name:
        spec = agents.get(name)
        if spec is None:
            ui.error(f"unknown code agent {name!r}; run `codeagent` to list")
            return EXIT_ERROR
        command = spec.get("command") or []
        executable = shutil.which(command[0]) if command else None
        value = {"ok": bool(executable), "agent": name, "command": command,
                 "installed": bool(executable), "enabled": bool(spec.get("enabled")),
                 "login": None}
        if getattr(args, "login", False):
            if not executable:
                value["login"] = {"ok": False, "error": "CLI not installed; install it from the vendor"}
            else:
                try:
                    completed = subprocess.run([executable, "login"], cwd=args.workspace,
                                               capture_output=True, text=True, timeout=180)
                    value["login"] = {"ok": completed.returncode == 0,
                                      "stdout": (completed.stdout or "")[-2000:],
                                      "stderr": (completed.stderr or "")[-2000:]}
                except (OSError, subprocess.TimeoutExpired) as exc:
                    value["login"] = {"ok": False, "error": str(exc)}
        if _is_json(args):
            _dump(value)
        else:
            _dump(value)
        return EXIT_OK if value["ok"] or not getattr(args, "login", False) else EXIT_FINDINGS
    if _is_json(args):
        _dump({"ok": True, "count": len(agents), "agents": agents})
    else:
        print(ui.section(f"Code-agent bindings · {len(agents)}"))
        for name, spec in agents.items():
            print(f"  {ui.pad(name, 18)} {'enabled' if spec.get('enabled') else 'available':<10} "
                  f"{' '.join(spec.get('command') or [])}")
    return EXIT_OK


def cmd_models(args: argparse.Namespace) -> int:
    from .model_discovery import discover, load_cache
    from .modelconfig import load_state, model_catalog

    refreshed = None
    if getattr(args, "refresh", False):
        state = load_state(getattr(args, 'workspace', '.'))
        providers = [args.provider] if args.provider else list(state.profiles)
        refreshed = [discover(provider, getattr(args, 'workspace', '.')) for provider in providers if provider]
    items = model_catalog()
    seen = {(item["provider"], item["model"]) for item in items}
    for provider, models in load_cache(getattr(args, 'workspace', '.')).items():
        for model in models:
            if (provider, model) not in seen:
                items.append({"provider": provider, "model": model, "free": False, "note": "discovered"})
                seen.add((provider, model))
    if _is_json(args):
        _dump({"ok": True, "count": len(items), "models": items, "refresh": refreshed})
    else:
        print(ui.section(f"All API-key models · {len(items)}"))
        for item in items:
            print(f"  {ui.pad(item['provider'], 12)} {ui.pad(item['model'], 42)} {item['note']}")
        if refreshed:
            for value in refreshed:
                print(ui.ok(f"discovered {value.get('count', 0)} models from {value.get('provider')}")
                      if value.get("ok") else ui.warn(f"{value.get('provider')}: {value.get('error')}"))
    return EXIT_OK


def cmd_mcp_manager(args: argparse.Namespace) -> int:
    from .mcp import McpServer
    from .mcp_registry import load, load_policy, set_server_enabled, set_tool_enabled

    for tool in args.enable or []:
        set_tool_enabled(tool, True, getattr(args, 'workspace', '.'))
    for tool in args.disable or []:
        set_tool_enabled(tool, False, getattr(args, 'workspace', '.'))
    for name in args.server_enable or []:
        set_server_enabled(name, True, getattr(args, 'workspace', '.'))
    for name in args.server_disable or []:
        set_server_enabled(name, False, getattr(args, 'workspace', '.'))
    server = McpServer(getattr(args, 'workspace', '.'))
    tools = server._tool_list()
    disabled = set(load_policy(getattr(args, 'workspace', '.'))["disabled_tools"])
    for item in tools:
        item["enabled"] = item["name"] not in disabled
    external = load(getattr(args, 'workspace', '.'))["servers"]
    if _is_json(args):
        _dump({"ok": True, "tools": tools, "disabled": sorted(disabled), "servers": external})
    else:
        print(ui.section(f"MCP manager · {len(tools)} tools"))
        for item in tools:
            print(f"  {'ON ' if item['enabled'] else 'OFF'} {ui.pad(item['name'], 36)} {item.get('description') or ''}")
        if external:
            print(ui.section("External MCP servers"))
            for name, spec in external.items():
                print(f"  {'ON ' if spec.get('enabled', True) else 'OFF'} {name} {' '.join(spec.get('command') or [])}")
    return EXIT_OK


def cmd_easyeda(args: argparse.Namespace) -> int:
    from . import easyeda

    command = args.easyeda_command
    if command == "status":
        value = easyeda.status()
    elif command == "docs":
        value = {"ok": True, "query": args.query or "", "results": easyeda.search_docs(args.query or "", limit=args.limit)}
    elif command == "reference":
        value = easyeda.copy_reference(args.out or "easyeda-reference-4layer")
    elif command == "skill":
        value = {"ok": True, "root": str(easyeda.skill_root()), "reference": easyeda.reference_info()}
    elif command == "bridge":
        try:
            easyeda.serve()
            return EXIT_OK
        except Exception as exc:  # noqa: BLE001
            value = {"ok": False, "error": str(exc)}
    else:
        code = args.code or ""
        if args.file:
            code = Path(args.file).read_text(encoding="utf-8")
        if not code:
            ui.error("--code or --file is required")
            return EXIT_ERROR
        if not args.confirm:
            value = {"ok": False, "status": "pending_confirmation",
                     "message": "EasyEDA JS execution can modify projects; add --confirm"}
        else:
            value = easyeda.execute(code, timeout=args.timeout)
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_hdl(args: argparse.Namespace) -> int:
    from .hdl import list_tools, plan, run

    command = args.hdl_command
    if command == "list":
        value = {"ok": True, "tools": list_tools()}
    elif command == "plan":
        value = plan(args.query or "")
    else:
        value = run(args.tool or "", (args.args or "").split(), workspace=args.workspace,
                    confirm=bool(args.confirm))
    if _is_json(args):
        _dump(value)
    else:
        if command == "list":
            print(ui.section("Python HDL / HLS tools"))
            print(ui.table(["TOOL", "CATEGORY", "INSTALLED", "MODE", "PACKAGE"],
                           [[item["name"], item["categoryLabel"],
                             "yes" if item["installed"] else "no", item["mode"], item["package"]]
                            for item in value["tools"]], aligns=["left", "left", "left", "left", "left"]))
        elif command == "plan":
            print(ui.section(f"HDL plan · {value['request']}"))
            for item in value["tools"]:
                print(f"  {ui.pad(item['name'], 24)} {item['categoryLabel']:<18} "
                      f"{'installed' if item['installed'] else item['install']}")
        else:
            _dump(value)
    return EXIT_OK if value.get("ok", True) else EXIT_FINDINGS


def cmd_intake(args: argparse.Namespace) -> int:
    from .intake import run_intake, spec_text

    value = run_intake(args.text or "", args.workspace, interactive=not args.defaults)
    if args.wish:
        from .wish import run_wish
        value["wish"] = run_wish(spec_text(value), args.workspace, build=bool(args.build), mode="wish")
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Hardware intake"))
        print(spec_text(value))
        print(ui.kv("saved", value["path"], key_width=8))
    return EXIT_OK


def cmd_mcp_servers(args: argparse.Namespace) -> int:
    import shlex

    from .mcp_registry import add, load, remove

    command = args.servers_command
    try:
        if command == "list":
            value = {"ok": True, **load(getattr(args, 'workspace', '.'))}
        elif command == "add":
            if not args.name or not args.command:
                ui.error("--name and --command are required")
                return EXIT_ERROR
            value = add(args.name, shlex.split(args.command), workspace=getattr(args, 'workspace', '.'))
        elif command in ("enable", "disable"):
            from .mcp_registry import set_server_enabled

            value = set_server_enabled(args.name or "", command == "enable", workspace=getattr(args, 'workspace', '.'))
        else:
            value = remove(args.name or "", workspace=getattr(args, 'workspace', '.'))
    except ValueError as exc:
        ui.error(str(exc))
        return EXIT_ERROR
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK


def cmd_autorepair(args: argparse.Namespace) -> int:
    from .harness import loop_wish

    text = (args.text or " ".join(args.parts or [])).strip()
    if not text and not args.file:
        ui.error("give a circuit request or --file")
        return EXIT_ERROR
    source = text
    if args.file:
        from .wish import read_request_file
        source = read_request_file(args.file)
    value = loop_wish(source, args.workspace, build=bool(args.build), rounds=args.rounds)
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Auto-repair chain"))
        for attempt in value["attempts"]:
            print(ui.task_row(attempt["strategy"], "ok" if attempt["ok"] else "warn",
                              "passed" if attempt["ok"] else (attempt.get("error") or "retry")))
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_wish(args: argparse.Namespace) -> int:
    from .wish import run_wish

    text = (args.text or " ".join(args.parts or [])).strip()
    if not text and not args.file:
        ui.error("say what you wish to build, or pass --file <spec.pdf|md|json|csv>")
        return EXIT_ERROR
    if args.team or args.flow or getattr(args, "repair", False):
        from .harness import loop_wish
        from .team import run_team

        if getattr(args, "repair", False):
            value = loop_wish(text, args.workspace, build=True, rounds=3)
        else:
            value = run_team(text, args.workspace, flow=bool(args.flow), visible=bool(args.visible))
        if _is_json(args):
            _dump(value)
        else:
            print(ui.section("HardwareEngineer parallel team"))
            for agent in value["agents"]:
                print(ui.task_row(agent.get("agent", "?"), "ok" if agent.get("ok") else "warn",
                                  agent.get("engine") or agent.get("binary") or "ready"))
            if value.get("flow"):
                pcb = value["flow"].get("pcb_result") or {}
                print(ui.kv("JLC DRC", (pcb.get("drc") or {}).get("state"), key_width=10))
                print(ui.kv("order URL", value["flow"].get("order_url"), key_width=10))
        return EXIT_OK if value.get("ok") else EXIT_FINDINGS
    llm = _llm(args) if args.ai else None
    try:
        report = run_wish(text, workspace=args.workspace, file=args.file, engine=args.engine,
                          build=args.build, purchase=args.purchase, research_enabled=args.research,
                          mode=args.mode or "wish", out=args.out, overwrite=args.overwrite,
                          open_after=bool(args.open), library=bool(args.library),
                          agent_mode=args.agent_mode or os.environ.get("HW_AUDIT_AGENT_MODE"), llm=llm)
    except (ValueError, OSError) as exc:
        ui.error(str(exc))
        return EXIT_ERROR
    if _is_json(args):
        _dump(report)
    else:
        print()
        print(ui.section("HardwareEngineer wish"))
        print(ui.kv("request", report["request"][:180], key_width=10))
        print(ui.kv("mode", report.get("mode"), key_width=10))
        print(ui.kv("engine", f"{report.get('engine')} ({report.get('selection', {}).get('method')})", key_width=10))
        print(ui.kv("project", report.get("project", {}).get("project"), key_width=10))
        print(ui.kv("report", report.get("report_path") or "-", key_width=10))
        print()
        for stage in report.get("stages") or []:
            state = stage.get("status")
            print(ui.task_row(str(stage.get("stage")), "ok" if state in ("ok", "analytic_only", "skipped")
                              else "warn", str(stage.get("drc") or stage.get("engine") or stage.get("error") or "")))
        sim = report.get("simulation") or {}
        print()
        print(ui.kv("simulation", sim.get("kind"), key_width=10))
        for check in sim.get("checks") or []:
            print(f"  {ui.pad(str(check.get('check')), 18)} {check.get('status')}  "
                  f"{check.get('value_hz') or check.get('gain') or check.get('frequency_hz') or ''}")
        artifacts = report.get("artifacts_summary") or {}
        if artifacts:
            print()
            for key, value in artifacts.items():
                print(ui.kv(key, value, key_width=10))
        for warning in report.get("warnings") or []:
            print(ui.warn(warning))
        print()
        print(ui.hint("next: " + " · ".join(report.get("next") or [])))
    return EXIT_OK if report.get("ok") else EXIT_FINDINGS


def cmd_settings(args: argparse.Namespace) -> int:
    from . import settings

    if args.settings_command == "panel":
        values = settings.load(getattr(args, 'workspace', '.'))
        if _is_json(args):
            _dump({"ok": True, "settings": values})
            return EXIT_OK
        if not sys.stdin.isatty():
            if _is_json(args):
                _dump({"ok": True, "settings": values})
            else:
                print(ui.section("Settings panel"))
                print(ui.table(["KEY", "VALUE"], [[k, json.dumps(v, ensure_ascii=False)]
                                                  for k, v in values.items()],
                               aligns=["left", "left"]))
            return EXIT_OK
        print(ui.section("HardwareEngineer settings panel"))
        for key, value in values.items():
            print(f"  {ui.pad(key, 22)} {json.dumps(value, ensure_ascii=False)}")
        print(ui.hint("type key=value to change, save to persist, import <file> for chat history, quit"))
        changed: dict[str, Any] = {}
        while True:
            try:
                line = input(ui.style("settings› ", "accent")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line or line in ("quit", "q", "exit"):
                break
            if line in ("save", "s"):
                settings.save(args.workspace, changed)
                print(ui.ok(f"saved {len(changed)} settings"))
                changed = {}
                continue
            if line.startswith("import "):
                from .history import import_chat
                result = import_chat(line[7:].strip(), workspace=getattr(args, 'workspace', '.'))
                print(ui.ok(f"imported {result.get('messages')} messages") if result.get("ok")
                      else ui.error(str(result)))
                continue
            if "=" in line:
                key, _, raw = line.partition("=")
                try:
                    values = settings.set_value(args.workspace, key.strip(), raw.strip())
                except (ValueError, KeyError) as exc:
                    print(ui.error(str(exc)))
                    continue
                changed[key.strip()] = values["settings"].get(key.strip())
                print(ui.ok(f"{key.strip()} = {values['settings'].get(key.strip())}"))
                continue
            print(ui.warn("use key=value, save, import <file>, quit"))
        return EXIT_OK
    if args.settings_command == "modes":
        payload = {"ok": True, "modes": settings.modes()}
        if _is_json(args):
            _dump(payload)
        else:
            print(ui.section("HardwareEngineer modes"))
            for item in payload["modes"]:
                print(f"  {ui.pad(item['id'], 14)} {json.dumps(item['values'], ensure_ascii=False)}")
        return EXIT_OK
    if args.settings_command == "get":
        payload = settings.load(getattr(args, 'workspace', '.'))
        key = args.key or getattr(args, "key_opt", None)
        if key:
            if key not in payload:
                ui.error(f"unknown setting {key!r}")
                return EXIT_ERROR
            payload = {"ok": True, "key": key, "value": payload[key]}
        if _is_json(args):
            _dump(payload)
        else:
            for key, value in payload.items():
                if key in ("workspace",):
                    continue
                print(f"  {ui.pad(key, 18)} {value}")
        return EXIT_OK
    if args.settings_command == "set":
        try:
            payload = settings.set_value(args.workspace, args.key, args.value)
        except (ValueError, OSError) as exc:
            ui.error(str(exc))
            return EXIT_ERROR
        if _is_json(args):
            _dump(payload)
        else:
            print(ui.ok(f"{args.key} = {payload['value']}"))
        return EXIT_OK
    if args.settings_command == "reset":
        path = settings.path_for(getattr(args, 'workspace', '.'))
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            ui.error(str(exc))
            return EXIT_ERROR
        if _is_json(args):
            _dump({"ok": True, "reset": str(path)})
        else:
            print(ui.ok(f"reset {path}"))
        return EXIT_OK
    ui.error(f"unknown settings command {args.settings_command}")
    return EXIT_ERROR


def cmd_research(args: argparse.Namespace) -> int:
    from .research import research

    try:
        payload = research(args.query, args.workspace, limit=args.limit, fetch=bool(args.fetch),
                           include_docs=not args.no_docs, include_github=not args.no_github)
    except Exception as exc:  # noqa: BLE001
        ui.error(f"research failed: {exc}")
        return EXIT_BRIDGE
    if _is_json(args):
        _dump(payload)
    else:
        print(ui.section(f"Research · {args.query}"))
        print(ui.kv("local docs", len(payload.get("local_docs") or []), key_width=12))
        print(ui.kv("web", len(payload.get("web") or []), key_width=12))
        print(ui.kv("github", len(payload.get("github") or []), key_width=12))
        for item in (payload.get("web") or [])[: args.limit]:
            print(f"  {ui.style(item['title'], 'accent')}\n    {item['url']}\n    {item.get('snippet', '')[:220]}")
        for item in (payload.get("local_docs") or [])[:5]:
            print(f"  {ui.style(str(item.get('name')), 'muted')} · {item.get('comment') or ''}")
        for page in payload.get("pages") or []:
            if page.get("ok") == "true":
                print(ui.kv("fetched", page["url"], key_width=12))
                print(page["text"][:1000])
        if payload.get("web_error"):
            print(ui.warn(payload["web_error"]))
    return EXIT_OK


def cmd_modes(args: argparse.Namespace) -> int:
    from .modes import MODE_SPECS

    payload = {"ok": True, "modes": [{"mode": key, **value} for key, value in MODE_SPECS.items()]}
    if _is_json(args):
        _dump(payload)
    else:
        print(ui.section("HardwareEngineer agent modes"))
        print(ui.table(["MODE", "AGENT", "ENGINES", "TOOLS"],
                       [[key, value["agent"], str(len(value["engines"])), ", ".join(value["tools"])]
                        for key, value in MODE_SPECS.items()],
                       aligns=["left", "left", "left", "left"]))
        print(ui.hint("launch: hardwareengineer agent --mode code"))
    return EXIT_OK


def cmd_publish(args: argparse.Namespace) -> int:
    from .publish import build_release

    if not args.confirm:
        ui.warn("publish writes a release package; pass --confirm to continue")
        return EXIT_OK
    try:
        value = build_release(args.project, workspace=args.workspace, license_id=args.license, title=args.title)
    except Exception as exc:  # noqa: BLE001
        ui.error(f"publish package failed: {exc}")
        return EXIT_ERROR
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Open-source release package"))
        print(ui.kv("package", value["package"], key_width=10))
        print(ui.kv("zip", value["zip"], key_width=10))
        print(ui.kv("license", value["license"], key_width=10))
        print(ui.kv("upload", value["upload"]["status"], key_width=10))
        print(ui.kv("url", value["url"], key_width=10))
        if value["missing"]:
            print(ui.warn("missing: " + ", ".join(value["missing"])))
        print(ui.hint("the JLC open-source platform page is opened for explicit human approval; no API upload is faked"))
    if args.open:
        import webbrowser

        webbrowser.open(value["url"])
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_ecosystem(args: argparse.Namespace) -> int:
    from .ecosystem import permission_checklist, status

    value = status()
    if args.permissions:
        value["permissions"] = permission_checklist()
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("嘉立创 ecosystem capabilities"))
        print(ui.table(["CAPABILITY", "STATUS", "ENV", "NOTE"],
                       [[row["name"], row["status"], ", ".join(row.get("env") or []), row.get("note") or ""]
                        for row in value["capabilities"]], aligns=["left", "left", "left", "left"]))
        if args.permissions:
            print(ui.section("Human approval / permissions"))
            for item in value["permissions"]["human_approval_required"]:
                print("  • " + item)
    return EXIT_OK


def cmd_mcp_bridge(args: argparse.Namespace) -> int:
    from .mcp_bridge import McpBridgeError, call_server, list_server, server_config

    try:
        if args.bridge_command == "list":
            if args.server:
                value = list_server(args.workspace, args.server)
            else:
                value = {"ok": True, "servers": sorted(server_config(getattr(args, 'workspace', '.')).keys())}
        elif args.bridge_command == "call":
            if not args.server or not args.tool:
                ui.error("--server and --tool are required")
                return EXIT_ERROR
            value = {"ok": True, "result": call_server(args.workspace, args.server, args.tool,
                                                       json.loads(args.args or "{}"))}
        else:
            value = {"ok": False, "error": f"unknown bridge command {args.bridge_command}"}
    except (McpBridgeError, ValueError, KeyError) as exc:
        ui.error(str(exc))
        return EXIT_BRIDGE
    if _is_json(args):
        _dump(value)
    else:
        _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_BRIDGE


def cmd_files(args: argparse.Namespace) -> int:
    from .files import choose_folder, create_project, scan_folder, upload_resources

    command = args.files_command
    path = args.path or ""
    try:
        if command == "select":
            selected = choose_folder(args.initial or path or ".")
            value = {"ok": bool(selected), "selected": selected}
        elif command == "scan":
            value = scan_folder(path or ".")
        elif command == "create":
            value = create_project(path or ".", name=args.name)
        elif command == "upload":
            value = upload_resources(path or ".", workspace=getattr(args, 'workspace', '.'))
        elif command == "wizard":
            selected = choose_folder(args.initial or path or ".")
            if not selected:
                value = {"ok": False, "status": "cancelled"}
            else:
                value = create_project(selected, name=args.name)
        else:
            value = {"ok": False, "error": f"unknown files command {command}"}
    except Exception as exc:  # noqa: BLE001
        ui.error(str(exc))
        return EXIT_ERROR
    if _is_json(args):
        _dump(value)
    else:
        if command == "scan":
            print(ui.section(f"Folder · {value.get('root')}"))
            print(ui.kv("files", value.get("file_count"), key_width=8))
            print(ui.kv("dirs", value.get("dir_count"), key_width=8))
            print(ui.kv("bytes", value.get("bytes"), key_width=8))
            print(ui.kv("kinds", value.get("kinds"), key_width=8))
        else:
            _dump(value)
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_dispatch(args: argparse.Namespace) -> int:
    from .harness import dispatch

    text = (args.text or " ".join(args.parts or [])).strip()
    value = dispatch(text, getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Task decomposition / dispatch"))
        for task in value["plan"]["tasks"]:
            print(f"  {ui.pad(task['id'], 4)} {ui.pad(task['agent'], 12)} {task['title']}  "
                  f"← {', '.join(task['depends_on']) or '-'}")
        print(ui.kv("agents", len(value.get("agents") or []), key_width=8))
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_loop(args: argparse.Namespace) -> int:
    from .harness import loop_wish

    text = (args.text or " ".join(args.parts or [])).strip()
    value = loop_wish(text, args.workspace, build=bool(args.build), rounds=args.rounds)
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("Auto-loop test / failover"))
        for attempt in value["attempts"]:
            print(ui.task_row(attempt["strategy"], "ok" if attempt["ok"] else "warn",
                              "passed" if attempt["ok"] else (attempt.get("error") or "retry")))
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_service(args: argparse.Namespace) -> int:
    import time

    from .harness import SERVICE

    if args.service_command == "status":
        _dump(SERVICE.status)
        return EXIT_OK
    info = SERVICE.start(getattr(args, 'workspace', '.'))
    if _is_json(args):
        _dump(info)
    else:
        _dump(info)
        print(ui.hint("Ctrl+C to stop the embedded local service"))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        SERVICE.stop()
        return EXIT_OK


def cmd_team(args: argparse.Namespace) -> int:
    from .team import run_team

    text = (args.text or " ".join(args.parts or [])).strip()
    if not text and not args.flow:
        ui.error("give the team a request or pass --flow")
        return EXIT_ERROR
    modes = [item.strip() for item in (args.modes or "").split(",") if item.strip()] or None
    value = run_team(text, args.workspace, modes=modes, flow=bool(args.flow), visible=bool(args.visible))
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("HardwareEngineer multi-agent team"))
        for agent in value["agents"]:
            print(ui.task_row(agent.get("agent", "?"), "ok" if agent.get("ok") else "warn",
                              agent.get("engine") or agent.get("binary") or "ready"))
        if value.get("flow"):
            pcb = value["flow"].get("pcb_result") or {}
            print(ui.kv("JLC DRC", (pcb.get("drc") or {}).get("state"), key_width=10))
            print(ui.kv("order URL", value["flow"].get("order_url"), key_width=10))
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_flow(args: argparse.Namespace) -> int:
    from .jlc_library import create_library_led_project

    value = create_library_led_project(friendly_name=args.name, headless=bool(args.headless),
                                       route=not bool(args.no_route))
    if _is_json(args):
        _dump(value)
    else:
        print(ui.section("HardwareEngineer full JLC flow"))
        print(ui.kv("project", value.get("project_name"), key_width=10))
        print(ui.kv("path", value.get("project_path"), key_width=10))
        print(ui.kv("components", len(value.get("components") or []), key_width=10))
        pcb = value.get("pcb_result") or {}
        print(ui.kv("PCB import", pcb.get("imported"), key_width=10))
        print(ui.kv("route", pcb.get("routing"), key_width=10))
        print(ui.kv("DRC", (pcb.get("drc") or {}).get("state"), key_width=10))
        print(ui.kv("artifacts", (pcb.get("artifacts")), key_width=10))
        print(ui.kv("order URL", value.get("order_url"), key_width=10))
        print(ui.hint("the 3D preview/editor is left open in 嘉立创 EDA"))
    return EXIT_OK if value.get("ok") else EXIT_FINDINGS


def cmd_docs(args: argparse.Namespace) -> int:
    from .jlc import docs_stats, search_docs, sync_docs

    command = getattr(args, "docs_command", "stats") or "stats"
    if command == "sync":
        value = sync_docs(args.workspace, full=bool(args.full), limit=args.limit)
    elif command == "stats":
        value = {"ok": True, **docs_stats(getattr(args, 'workspace', '.'))}
    elif command == "library":
        value = {"ok": True, **search_docs(args.query or "library", args.workspace, limit=args.limit,
                                            library_only=True)}
    elif command == "search":
        value = {"ok": True, **search_docs(args.query or "", args.workspace, limit=args.limit,
                                           library_only=bool(args.library))}
    elif command in ("index", "all"):
        from .jlc import docs_read_root

        root = docs_read_root(getattr(args, 'workspace', '.'))
        rows = []
        for kind, filename in (("api", "api_surface.json"), ("format", "format_surface.json")):
            try:
                surface = json.loads((root / filename).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                surface = {}
            for item in surface.get("types") or []:
                if isinstance(item, dict):
                    rows.append({"kind": kind, "name": item.get("name"), "comment": item.get("comment")})
        listing = sorted(rows, key=lambda item: (item["kind"], item["name"] or ""))[:args.limit]
        value = {"ok": True, "total": len(rows), "types": listing}
    elif command == "show":
        from .jlc import docs_read_root

        root = docs_read_root(getattr(args, 'workspace', '.'))
        matches = list(root.rglob(f"{args.query}.json"))
        value = {"ok": bool(matches), "name": args.query,
                 "document": json.loads(matches[0].read_text(encoding="utf-8-sig")) if matches else None,
                 "path": str(matches[0]) if matches else None}
    else:
        value = {"ok": False, "error": f"unknown docs command {command}"}
    if _is_json(args):
        _dump(value)
    else:
        if command == "stats":
            print(ui.section("嘉立创 documentation"))
            print(ui.kv("root", value.get("root"), key_width=12))
            print(ui.kv("API types", value.get("api_types"), key_width=12))
            print(ui.kv("format types", value.get("format_types"), key_width=12))
            print(ui.kv("API details", value.get("api_details_cached"), key_width=12))
            print(ui.kv("format details", value.get("format_details_cached"), key_width=12))
            print(ui.kv("bundled", value.get("bundled"), key_width=12))
        elif command in ("index", "all"):
            print(ui.section(f"All JLC documentation · {value.get('total')} types"))
            print(ui.table(["KIND", "NAME", "COMMENT"],
                           [[item.get("kind"), item.get("name"), item.get("comment") or ""]
                            for item in value.get("types") or []],
                           aligns=["left", "left", "left"]))
        elif command in ("library", "search"):
            print(ui.section(f"docs · {value.get('query')}"))
            print(ui.table(["KIND", "NAME", "COMMENT"],
                           [[item.get("kind"), item.get("name"), item.get("comment") or ""]
                            for item in value.get("results") or []],
                           aligns=["left", "left", "left"]))
        elif command == "show":
            _dump(value)
        else:
            print(ui.ok("docs synced") if value.get("ok") else ui.error(str(value)))
    return EXIT_OK if value.get("ok", True) else EXIT_ERROR


def cmd_taxonomy(args: argparse.Namespace) -> int:
    from .taxonomy import search, summary

    payload = summary()
    if args.query:
        payload["matches"] = search(args.query)
    if _is_json(args):
        _dump(payload)
        return EXIT_OK
    print(ui.section("Circuit & chip taxonomy"))
    for group in ("signal", "function", "integration", "process", "application"):
        print()
        print(ui.style(group, "accent", bold=True))
        value = payload[group]
        if isinstance(value, dict):
            for key, text in value.items():
                print(f"  {ui.pad(key, 20)} {text}")
        else:
            print("  " + " · ".join(str(item) for item in value))
    print()
    print(ui.style("chips", "accent", bold=True))
    for group, values in payload["chips"].items():
        print(f"  {ui.pad(group, 20)} {', '.join(values)}")
    print()
    print(ui.hint(payload["principle"]["en"]))
    print(ui.hint("engines: " + ", ".join(f"{key}={value}" for key, value in payload["engines"].items())))
    if payload.get("matches"):
        print()
        print(ui.section(f"Search · {args.query}"))
        for item in payload["matches"][:40]:
            print(f"  {item['group']}/{item['key']}: {item['value']}")
    return EXIT_OK


def cmd_agent(args: argparse.Namespace) -> int:
    from .opencode import build_config, launch, write_config

    workspace = Path(getattr(args, 'workspace', '.')).expanduser().resolve()
    agent_mode = args.mode or os.environ.get("HW_AUDIT_AGENT_MODE")
    info = write_config(workspace, lang=_lang(args), mode=agent_mode)
    if args.config:
        if _is_json(args):
            _dump({"ok": True, "config": build_config(workspace, lang=_lang(args), mode=agent_mode), "paths": info})
        else:
            print(ui.section("HardwareEngineer · hidden agent runtime"))
            print(ui.kv("config", info["config"], key_width=10))
            print(ui.kv("agent", info.get("agent") or "hardwareengineer", key_width=10))
            print(ui.kv("mcp", ", ".join(info["mcp"]), key_width=10))
            print(ui.kv("model", info.get("model") or "not configured", key_width=10))
            print(ui.hint("configure a provider with `hardwareengineer model setup --api-key ...`"))
        return EXIT_OK
    message = getattr(args, "run", None) or " ".join(getattr(args, "message", []) or [])
    if not message:
        ui.info("agent runs hidden; one-shot: hardwareengineer chat \"...\"; console: hardwareengineer start")
        return EXIT_OK
    value = launch(workspace, message=message, model=None, auto=bool(args.auto),
                   pure=bool(args.pure), allow_npx=False, mode=agent_mode)
    if _is_json(args):
        _dump(value)
    elif not value.get("ok"):
        ui.error(str(value.get("error") or f"agent runtime exited {value.get('exitCode')}"))
    return EXIT_OK if value.get("ok") else EXIT_BRIDGE


# ---------------------------------------------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------------------------------------------
def _add_common(parser: argparse.ArgumentParser, *, project: bool = False, bom: bool = False) -> None:
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--format", choices=["text", "json"], default=None,
                        help="output format (alias for --json)")
    parser.add_argument("--lang", choices=["en", "zh", "ja", "ko", "auto"], default=os.environ.get("HW_AUDIT_LANG", "en"))
    parser.add_argument("--timeout", type=float, default=20.0, help="bridge request timeout in seconds")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    if project:
        parser.add_argument("project", nargs="?", help="project folder / .eprj3 archive (default: live/auto)")
    if bom:
        parser.add_argument("--bom", help="BOM CSV path")


def _add_audit_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    parser.add_argument("--fail-on", choices=["error", "warning", "info", "none"], default="error")
    parser.add_argument("--out", help="also write the JSON report to this path")
    parser.add_argument("--report-dir", help="directory for timestamped reports and latest.json")
    parser.add_argument("--no-persist", action="store_true", help="do not write the default report files")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hardwareengineer", description="HardwareEngineer autonomous hardware agent.")
    parser.add_argument("--no-color", action="store_true", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=False)

    bridge = sub.add_parser("bridge", help="Bridge Server discovery and health")
    bridge_sub = bridge.add_subparsers(dest="bridge_command", required=True)
    for name in ("status", "ping", "preflight", "capabilities"):
        node = bridge_sub.add_parser(name)
        _add_common(node)
    bridge.set_defaults(func=cmd_bridge)

    catalog = sub.add_parser("catalog", help="Library search and device copy")
    catalog_sub = catalog.add_subparsers(dest="catalog_command", required=True)
    search = catalog_sub.add_parser("search")
    _add_common(search)
    search.add_argument("keyword", nargs="?", default="")
    search.add_argument("--package", default="")
    search.add_argument("--in-stock", action="store_true")
    search.add_argument("--page", type=int, default=1)
    search.add_argument("--per-page", type=int, default=50)
    copy = catalog_sub.add_parser("copy-cbb")
    _add_common(copy)
    copy.add_argument("--device-uuid", required=True)
    copy.add_argument("--library-uuid", required=True)
    copy.add_argument("--target-library-uuid", required=True)
    copy.add_argument("--name", default="")
    copy.add_argument("--classification", action="append", default=[])
    copy.add_argument("--confirm", action="store_true", help="actually perform the copy")
    catalog.set_defaults(func=cmd_catalog)

    for name, mode, help_text in (("scan", "scan", "Schematic structure audit"),
                                  ("crosscheck", "crosscheck", "Schematic/PCB/BOM/variant cross-check")):
        node = sub.add_parser(name, help=help_text)
        _add_common(node, project=True, bom=True)
        _add_audit_common(node)
        node.add_argument("--explain", action="store_true", help="attach LLM explanations when configured")
        node.set_defaults(func=lambda args, _mode=mode: cmd_audit(args, _mode))

    draw = sub.add_parser("draw", help="Draw a declarative schematic plan")
    _add_common(draw)
    draw.add_argument("plan", help="plan JSON file")
    draw.add_argument("--confirm", action="store_true")
    draw.add_argument("--journal", help="transaction journal path")
    draw.set_defaults(func=cmd_draw)

    route = sub.add_parser("route", help="PCB auto-routing")
    _add_common(route)
    route.add_argument("--nets", help="comma-separated net names (default: all)")
    route.add_argument("--layers", help="comma-separated layer numbers")
    route.add_argument("--confirm", action="store_true", help="run the irreversible router")
    route.add_argument("--journal", help="transaction journal path")
    route.set_defaults(func=cmd_route)

    drc = sub.add_parser("drc", help="Inspect DRC and conservatively repair track widths (live)")
    _add_common(drc)
    drc.add_argument("--repair", action="store_true", help="plan conservative repairs for width violations")
    drc.add_argument("--confirm", action="store_true", help="write and verify the planned repairs")
    drc.add_argument("--dry-run", action="store_true", help="explicitly force a dry run (the default)")
    drc.add_argument("--journal", help="transaction journal path")
    drc.set_defaults(func=cmd_drc)

    repair = sub.add_parser("repair", help="Apply a repair for one finding")
    _add_common(repair, project=True, bom=True)
    repair.add_argument("--finding", required=True, help="finding id from a report")
    repair.add_argument("--option", help="repair direction id")
    repair.add_argument("--channel", choices=["file", "live"])
    repair.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    repair.add_argument("--mode", choices=["scan", "crosscheck"], default="crosscheck")
    repair.add_argument("--journal", help="transaction journal path")
    repair.add_argument("--report", help="use a finding from this JSON report instead of re-running the audit")
    repair.add_argument("--dry-run", action="store_true", help="explicitly force a dry run (the default)")
    repair.add_argument("--confirm", action="store_true", help="actually write and verify the repair")
    repair.set_defaults(func=cmd_repair)

    panel = sub.add_parser("panel", help="Write a self-contained HTML audit panel")
    _add_common(panel, project=True, bom=True)
    panel.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    panel.add_argument("--mode", choices=["scan", "crosscheck"], default="crosscheck")
    panel.add_argument("--out", default="hw-audit-panel.html")
    panel.add_argument("--open", action="store_true", help="open the local HTML in a browser")
    panel.add_argument("--eda-html", help="extension-served HTML name to open inside the EDA client")
    panel.add_argument("--confirm", action="store_true", help="confirm opening the EDA iframe")
    panel.set_defaults(func=cmd_panel)

    led = sub.add_parser("led", help="Generate an EasyEDA Pro LED circuit project (schematic + PCB + BOM)")
    _add_common(led)
    led.add_argument("parts", nargs="*", help="request text, e.g. 5V 红色 LED 10mA 3个 并联")
    led.add_argument("--text", help="request text (alternative to the positional argument)")
    led.add_argument("--supply", type=float, help="supply voltage in V (default 5)")
    led.add_argument("--color", choices=sorted(led_circuit.COLORS), help="LED colour")
    led.add_argument("--current", type=float, help="target current in A (e.g. 0.01)")
    led.add_argument("--count", type=int, help="number of LEDs")
    led.add_argument("--topology", choices=list(led_circuit.TOPOLOGIES), help="auto / simple / series / parallel")
    led.add_argument("--package", choices=["0402", "0603", "0805", "1206"], help="LED and resistor package")
    led.add_argument("--title", help="project title")
    led.add_argument("--out", default="projects", help="parent output directory (default: projects)")
    led.add_argument("--here", action="store_true", help="write into the current directory")
    led.add_argument("--overwrite", action="store_true", help="replace an existing generated project")
    led.add_argument("--open", action="store_true", help="open the generated project in EasyEDA Pro / JLCEDA")
    led.add_argument("--check", action="store_true", help="run check-all on the generated project")
    led.add_argument("--ai", action="store_true", help="use the configured agent model to extract parameters")
    led.set_defaults(func=cmd_led)

    model = sub.add_parser("model", help="Set an API key; no model picker")
    model_sub = model.add_subparsers(dest="model_command", required=True)
    status = model_sub.add_parser("status")
    _add_common(status)
    status.add_argument("--workspace", default=".")
    setup = model_sub.add_parser("setup")
    _add_common(setup)
    setup.add_argument("--workspace", default=".")
    setup.add_argument("--provider", default="deepseek")
    setup.add_argument("--api-key", help="API key (avoid shell history; blank prompts)")
    setup.add_argument("--base-url")
    setup.add_argument("--structured", choices=["json_object", "json_schema"])
    setup.add_argument("--no-activate", action="store_true")
    setup.add_argument("--no-save-key", action="store_true", help="do not persist the key on disk")
    setup.add_argument("--no-test", action="store_true")
    remove = model_sub.add_parser("remove")
    _add_common(remove)
    remove.add_argument("provider")
    remove.add_argument("--workspace", default=".")
    test = model_sub.add_parser("test")
    _add_common(test)
    test.add_argument("provider", nargs="?")
    test.add_argument("--workspace", default=".")
    env = model_sub.add_parser("env")
    _add_common(env)
    env.add_argument("--workspace", default=".")
    env.add_argument("--shell", default="powershell")
    env.add_argument("--show-secret", action="store_true")
    model.set_defaults(func=cmd_model)

    check = sub.add_parser("check", help="Check everything: environment, model, bridge, project, audit, circuit")
    _add_common(check, project=True)
    check.add_argument("--bom")
    check.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    check.add_argument("--workspace", default=".")
    check.add_argument("--drc", action="store_true", help="also query live DRC")
    check.add_argument("--fix", action="store_true", help="show a batch repair plan when findings exist")
    check.add_argument("--confirm", action="store_true", help="with --fix, execute the plan")
    check.set_defaults(func=cmd_check)

    fix = sub.add_parser("fix", help="Plan or apply all safe automatic repairs (dry-run by default)")
    _add_common(fix, project=True, bom=True)
    fix.add_argument("--source", choices=["auto", "file", "live"], default="file")
    fix.add_argument("--workspace", default=".")
    fix.add_argument("--confirm", action="store_true")
    fix.add_argument("--dry-run", action="store_true", help="explicitly force a dry run (the default)")
    fix.add_argument("--journal", help="transaction journal path")
    fix.add_argument("--max-findings", type=int, default=100)
    fix.set_defaults(func=cmd_fix)

    inspect = sub.add_parser("inspect", help="Inspect a dragged project and optionally run check-all")
    _add_common(inspect)
    inspect.add_argument("path")
    inspect.add_argument("--bom")
    inspect.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    inspect.add_argument("--check", action="store_true")
    inspect.set_defaults(func=cmd_inspect)

    graph = sub.add_parser("graph", help="Render the component/net graph in the terminal")
    _add_common(graph, project=True)
    graph.add_argument("--bom")
    graph.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    graph.add_argument("--workspace", default=".")
    graph.add_argument("--out", help="write graph JSON")
    graph.set_defaults(func=cmd_graph)

    netlist = sub.add_parser("netlist", help="Export the schematic netlist")
    _add_common(netlist, project=True)
    netlist.add_argument("--bom")
    netlist.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    netlist.add_argument("--workspace", default=".")
    netlist.add_argument("--out", default="netlist.json")
    netlist.set_defaults(func=cmd_netlist)

    bom = sub.add_parser("bom", help="Export a normalized BOM CSV")
    _add_common(bom, project=True, bom=True)
    bom.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    bom.add_argument("--workspace", default=".")
    bom.add_argument("--out", default="bom-export.csv")
    bom.set_defaults(func=cmd_bom)

    studio = sub.add_parser("studio", help="Full-screen terminal workbench (no web IDE)")
    _add_common(studio)
    studio.add_argument("workspace", nargs="?", default=".")
    studio.add_argument("--workspace", dest="workspace_opt", default=None, help="workspace override")
    studio.set_defaults(func=cmd_studio)

    shell = sub.add_parser("shell", help="Interactive terminal shell with all IDE features")
    _add_common(shell)
    shell.add_argument("workspace", nargs="?", default=".")
    shell.add_argument("--project")
    shell.add_argument("--bom")
    shell.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    shell.set_defaults(func=cmd_shell)

    jlc = sub.add_parser("jlc", help="嘉立创 EDA / EasyEDA Pro CLI: open, build, DRC, 3D, docs, raw API")
    jlc_sub = jlc.add_subparsers(dest="jlc_command", required=True)
    for name in ("doctor", "sessions"):
        node = jlc_sub.add_parser(name)
        _add_common(node)
    close = jlc_sub.add_parser("close")
    _add_common(close)
    close.add_argument("--session", required=True)
    close.add_argument("--destroy", action="store_true")
    jopen = jlc_sub.add_parser("open")
    _add_common(jopen)
    jopen.add_argument("project")
    jopen.add_argument("--visible", action="store_true", help="show the editor window")
    jopen.add_argument("--close", action="store_true")
    jbuild = jlc_sub.add_parser("build")
    _add_common(jbuild)
    jbuild.add_argument("project")
    jbuild.add_argument("--visible", action="store_true")
    jbuild.add_argument("--keep", action="store_true", help="keep the editor session open")
    jbuild.add_argument("--purchase", action="store_true", help="open the component order URL")
    jbuild.add_argument("--out", help="artifact directory (default: <project>/.hw-audit/jlc)")
    jbuild.add_argument("--no-route", action="store_true", help="skip the official auto-router")
    j3d = jlc_sub.add_parser("3d")
    _add_common(j3d)
    j3d.add_argument("project")
    j3d.add_argument("--open", action="store_true", help="open the 3D preview PNG")
    j3d.add_argument("--out")
    jpurchase = jlc_sub.add_parser("purchase")
    _add_common(jpurchase)
    jpurchase.add_argument("project")
    jpurchase.add_argument("--out")
    jpurchase.add_argument("--no-open", action="store_true")
    jsources = jlc_sub.add_parser("sources")
    _add_common(jsources)
    jlibrary_search = jlc_sub.add_parser("library-search")
    _add_common(jlibrary_search)
    jlibrary_search.add_argument("query", nargs="?")
    jlibrary_search.add_argument("--lcsc")
    jlibrary_search.add_argument("--limit", type=int, default=10)
    jlibrary_project = jlc_sub.add_parser("library-project")
    _add_common(jlibrary_project)
    jlibrary_project.add_argument("--name")
    jlibrary_project.add_argument("--headless", action="store_true", help="hidden editor; default visible")
    jlibrary_project.add_argument("--no-route", action="store_true")
    jgithub = jlc_sub.add_parser("github")
    _add_common(jgithub)
    jgithub.add_argument("query")
    jgithub.add_argument("--sort", choices=["updated", "stars", "forks"], default="updated")
    jgithub.add_argument("--limit", type=int, default=20)
    jdocs = jlc_sub.add_parser("docs")
    _add_common(jdocs)
    jdocs_sub = jdocs.add_subparsers(dest="jlc_docs_command", required=True)
    jsync = jdocs_sub.add_parser("sync")
    _add_common(jsync)
    jsync.add_argument("--workspace", default=".")
    jsync.add_argument("--full", action="store_true", help="cache every class/type detail (slow)")
    jsync.add_argument("--limit", type=int)
    jsearch = jdocs_sub.add_parser("search")
    _add_common(jsearch)
    jsearch.add_argument("query")
    jsearch.add_argument("--workspace", default=".")
    jsearch.add_argument("--limit", type=int, default=20)
    jshow = jdocs_sub.add_parser("show")
    _add_common(jshow)
    jshow.add_argument("name")
    jshow.add_argument("--kind", choices=["api", "format"], default="api")
    jopen_docs = jdocs_sub.add_parser("open")
    _add_common(jopen_docs)
    japi = jlc_sub.add_parser("api")
    _add_common(japi)
    japi.add_argument("--session")
    japi.add_argument("--class-name", dest="class_name", required=True)
    japi.add_argument("--method", required=True)
    japi.add_argument("--args", type=json.loads, default=[])
    japi.add_argument("--confirm", action="store_true")
    jcli = jlc_sub.add_parser("cli")
    _add_common(jcli)
    jcli.add_argument("cli_args", nargs=argparse.REMAINDER)
    jmcp = jlc_sub.add_parser("mcp")
    _add_common(jmcp)
    jlc.set_defaults(func=cmd_jlc)

    mcp = sub.add_parser("mcp", help="Run the hw-audit MCP stdio server (for AI agents)")
    _add_common(mcp)
    mcp.add_argument("--workspace", default=".")
    mcp.add_argument("--project")
    mcp.add_argument("--bom")
    mcp.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    mcp.add_argument("--self-test", action="store_true", help="call every exposed tool once and report status")
    mcp.add_argument("--list", dest="list_tools", action="store_true", help="list every MCP tool")
    mcp.set_defaults(func=cmd_mcp)

    wish = sub.add_parser("wish", help="Wish one sentence (or upload a spec) -> research -> circuit -> JLC build")
    _add_common(wish)
    wish.add_argument("parts", nargs="*", help="what you wish to build")
    wish.add_argument("--text", help="request text (alternative to positional)")
    wish.add_argument("--file", help="uploaded spec: pdf/docx/md/txt/json/csv/tsv")
    wish.add_argument("--engine")
    wish.add_argument("--mode", choices=["wish", "fast", "balanced", "deep", "manufacture", "offline", "debug"])
    wish.add_argument("--build", action=argparse.BooleanOptionalAction, default=None,
                      help="run the real JLCEDA import/route/DRC/export pipeline")
    wish.add_argument("--purchase", action=argparse.BooleanOptionalAction, default=None,
                      help="open the component order URL when a build produces one")
    wish.add_argument("--research", action=argparse.BooleanOptionalAction, default=None,
                      help="web/docs research fallback for unknown parts/APIs")
    wish.add_argument("--out", default=None, help="parent directory for the generated project")
    wish.add_argument("--overwrite", action=argparse.BooleanOptionalAction, default=None)
    wish.add_argument("--open", action="store_true", help="open the generated project in JLCEDA")
    wish.add_argument("--library", action="store_true",
                      help="create a real JLC project from 嘉立创 library parts and open the editor")
    wish.add_argument("--flow", action="store_true",
                      help="run the JLC closed loop (project/LCSC/draw/3D/route/DRC/order)")
    wish.add_argument("--repair", action="store_true", help="auto-loop/repair chain")
    wish.add_argument("--team", action="store_true", help="run parallel research/code/pcb/supply agents first")
    wish.add_argument("--visible", action="store_true")
    wish.add_argument("--agent-mode", choices=["orchestrator", "code", "pcb", "mechanical", "manufacture",
                                              "supply", "verify", "research", "simulation", "emc", "thermal", "loop", "multi", "super", "open"], default=None,
                      help="restrict the deterministic engine/tools to one HardwareEngineer mode")
    wish.add_argument("--ai", action="store_true", help="use the configured model to choose the engine")
    wish.add_argument("--workspace", default=".")
    wish.set_defaults(func=cmd_wish)

    settings_parser = sub.add_parser("settings", help="HardwareEngineer settings and operating modes")
    settings_sub = settings_parser.add_subparsers(dest="settings_command", required=True)
    sget = settings_sub.add_parser("get")
    _add_common(sget)
    sget.add_argument("key", nargs="?")
    sget.add_argument("--key", dest="key_opt")
    sget.add_argument("--workspace", default=".")
    sset = settings_sub.add_parser("set")
    _add_common(sset)
    sset.add_argument("key")
    sset.add_argument("value")
    sset.add_argument("--workspace", default=".")
    smodes = settings_sub.add_parser("modes")
    _add_common(smodes)
    smodes.add_argument("--workspace", default=".")
    sreset = settings_sub.add_parser("reset")
    _add_common(sreset)
    sreset.add_argument("--workspace", default=".")
    spanel = settings_sub.add_parser("panel")
    _add_common(spanel)
    spanel.add_argument("--workspace", default=".")
    settings_parser.set_defaults(func=cmd_settings)

    research_parser = sub.add_parser("research", help="Search JLC docs, the web and GitHub for unknown hardware")
    _add_common(research_parser)
    research_parser.add_argument("query")
    research_parser.add_argument("--limit", type=int, default=5)
    research_parser.add_argument("--fetch", action="store_true", help="fetch the top result pages")
    research_parser.add_argument("--no-docs", action="store_true")
    research_parser.add_argument("--no-github", action="store_true")
    research_parser.add_argument("--workspace", default=".")
    research_parser.set_defaults(func=cmd_research)

    engine = sub.add_parser("engine", help="Analog / digital / mixed-signal circuit engines")
    engine_sub = engine.add_subparsers(dest="engine_command", required=True)
    elist = engine_sub.add_parser("list")
    _add_common(elist)
    egen = engine_sub.add_parser("generate")
    _add_common(egen)
    egen.add_argument("parts", nargs="*")
    egen.add_argument("--text")
    egen.add_argument("--engine")
    egen.add_argument("--out", default="projects")
    egen.add_argument("--workspace", default=".")
    egen.add_argument("--overwrite", action="store_true")
    egen.add_argument("--ai", action="store_true")
    egen.add_argument("--open", action="store_true")
    egen.add_argument("--build", action="store_true", help="run the real JLCEDA build pipeline")
    egen.add_argument("--purchase", action="store_true")
    engine.set_defaults(func=cmd_engine)

    eco_parser = sub.add_parser("ecosystem", help="嘉立创 API/ecosystem capability and permission status")
    _add_common(eco_parser)
    eco_parser.add_argument("--permissions", action="store_true")
    eco_parser.set_defaults(func=cmd_ecosystem)

    bridge_parser = sub.add_parser("mcp-bridge", help="Connect an external stdio MCP server (CAD/CAM/slicer)")
    _add_common(bridge_parser)
    bridge_parser.add_argument("bridge_command", choices=["list", "call"])
    bridge_parser.add_argument("--server")
    bridge_parser.add_argument("--tool")
    bridge_parser.add_argument("--args", default="{}")
    bridge_parser.add_argument("--workspace", default=".")
    bridge_parser.set_defaults(func=cmd_mcp_bridge)

    splash_parser = sub.add_parser("splash", help="Full-screen chip background")
    _add_common(splash_parser)
    splash_parser.set_defaults(func=cmd_splash)

    files_parser = sub.add_parser("files", help="/files: pick folder, scan, create project, upload resources")
    _add_common(files_parser)
    files_parser.add_argument("files_command", nargs="?", default="wizard",
                              choices=["select", "scan", "create", "upload", "wizard"])
    files_parser.add_argument("path", nargs="?")
    files_parser.add_argument("--initial")
    files_parser.add_argument("--name")
    files_parser.add_argument("--workspace", default=".")
    files_parser.set_defaults(func=cmd_files)

    autorepair_parser = sub.add_parser("autorepair", help="Auto-repair chain: retry another design if a method fails")
    _add_common(autorepair_parser)
    autorepair_parser.add_argument("parts", nargs="*")
    autorepair_parser.add_argument("--text")
    autorepair_parser.add_argument("--file")
    autorepair_parser.add_argument("--rounds", type=int, default=3)
    autorepair_parser.add_argument("--build", action="store_true")
    autorepair_parser.add_argument("--workspace", default=".")
    autorepair_parser.set_defaults(func=cmd_autorepair)

    dispatch_parser = sub.add_parser("dispatch", help="DSH-inspired task decomposition + parallel agents")
    _add_common(dispatch_parser)
    dispatch_parser.add_argument("parts", nargs="*")
    dispatch_parser.add_argument("--text")
    dispatch_parser.add_argument("--workspace", default=".")
    dispatch_parser.set_defaults(func=cmd_dispatch)

    loop_parser = sub.add_parser("loop", help="Auto-loop/failover: try another engine when one fails")
    _add_common(loop_parser)
    loop_parser.add_argument("parts", nargs="*")
    loop_parser.add_argument("--text")
    loop_parser.add_argument("--rounds", type=int, default=2)
    loop_parser.add_argument("--build", action="store_true")
    loop_parser.add_argument("--workspace", default=".")
    loop_parser.set_defaults(func=cmd_loop)

    service_parser = sub.add_parser("service", help="Embedded local background service")
    _add_common(service_parser)
    service_parser.add_argument("service_command", nargs="?", default="status", choices=["start", "status"])
    service_parser.add_argument("--workspace", default=".")
    service_parser.set_defaults(func=cmd_service)

    team_parser = sub.add_parser("team", help="Run parallel HardwareEngineer agents and optionally the JLC flow")
    _add_common(team_parser)
    team_parser.add_argument("parts", nargs="*")
    team_parser.add_argument("--text")
    team_parser.add_argument("--modes", help="comma-separated: orchestrator,research,code,pcb,supply")
    team_parser.add_argument("--flow", action="store_true")
    team_parser.add_argument("--visible", action="store_true")
    team_parser.add_argument("--workspace", default=".")
    team_parser.set_defaults(func=cmd_team)

    flow_parser = sub.add_parser("flow", help="One-call JLC flow: project, LCSC parts, draw, 3D, route, order")
    _add_common(flow_parser)
    flow_parser.add_argument("--name")
    flow_parser.add_argument("--headless", action="store_true")
    flow_parser.add_argument("--no-route", action="store_true")
    flow_parser.set_defaults(func=cmd_flow)

    docs_parser = sub.add_parser("docs", help="JLC documentation area: API, format, library docs")
    _add_common(docs_parser)
    docs_parser.add_argument("docs_command", nargs="?", default="stats",
                             choices=["stats", "search", "library", "show", "sync", "index", "all"])
    docs_parser.add_argument("query", nargs="?")
    docs_parser.add_argument("--limit", type=int, default=30)
    docs_parser.add_argument("--library", action="store_true")
    docs_parser.add_argument("--full", action="store_true")
    docs_parser.add_argument("--workspace", default=".")
    docs_parser.set_defaults(func=cmd_docs)

    publish_parser = sub.add_parser("publish", help="Build an open-source release package and open JLC OSHWHub")
    _add_common(publish_parser)
    publish_parser.add_argument("project")
    publish_parser.add_argument("--license", default="CERN-OHL-S-2.0")
    publish_parser.add_argument("--title")
    publish_parser.add_argument("--workspace", default=".")
    publish_parser.add_argument("--open", action="store_true")
    publish_parser.add_argument("--confirm", action="store_true")
    publish_parser.set_defaults(func=cmd_publish)

    modes_parser = sub.add_parser("modes", help="HardwareEngineer multi-agent modes")
    _add_common(modes_parser)
    modes_parser.set_defaults(func=cmd_modes)

    taxonomy = sub.add_parser("taxonomy", help="Circuit/chip taxonomy and engine coverage")
    _add_common(taxonomy)
    taxonomy.add_argument("--query", help="search the taxonomy")
    taxonomy.set_defaults(func=cmd_taxonomy)

    monitor_parser = sub.add_parser("monitor", help="Live side panel for every tool call")
    _add_common(monitor_parser)
    monitor_parser.add_argument("--follow", action=argparse.BooleanOptionalAction, default=True)
    monitor_parser.add_argument("--interval", type=float, default=0.7)
    monitor_parser.add_argument("--limit", type=int, default=0)
    monitor_parser.add_argument("--workspace", default=".")
    monitor_parser.set_defaults(func=cmd_monitor)

    trace_parser = sub.add_parser("trace", help="Show every MCP tool call (transparent trace)")
    _add_common(trace_parser)
    trace_parser.add_argument("--limit", type=int, default=50)
    trace_parser.add_argument("--follow", action="store_true")
    trace_parser.add_argument("--workspace", default=".")
    trace_parser.set_defaults(func=cmd_trace)

    for name in ("github", "gitcode"):
        platform_parser = sub.add_parser(name, help=f"Login/status for {name}")
        _add_common(platform_parser)
        platform_parser.add_argument("platform_command", nargs="?", default="login", choices=["login", "status"])
        platform_parser.add_argument("--no-open", action="store_true")
        platform_parser.set_defaults(func=cmd_platform, platform=name)

    repo_parser = sub.add_parser("repo", help="GitHub / GitCode git connection and upload")
    _add_common(repo_parser)
    repo_parser.add_argument("repo_command", choices=["status", "connect", "commit", "upload"])
    repo_parser.add_argument("path", nargs="?", default=".")
    repo_parser.add_argument("--url")
    repo_parser.add_argument("--remote", default="origin")
    repo_parser.add_argument("--branch", default="main")
    repo_parser.add_argument("--message")
    repo_parser.add_argument("--confirm", action="store_true")
    repo_parser.set_defaults(func=cmd_repo)

    diy_parser = sub.add_parser("diy-mcp", help="Add/list/call a custom MCP server")
    _add_common(diy_parser)
    diy_parser.add_argument("diy_command", nargs="?", default="list",
                            choices=["list", "add", "remove", "call"])
    diy_parser.add_argument("name", nargs="?")
    diy_parser.add_argument("--command")
    diy_parser.add_argument("--tool")
    diy_parser.add_argument("--args", default="{}")
    diy_parser.add_argument("--workspace", default=".")
    diy_parser.set_defaults(func=cmd_diy_mcp)



    plugin_parser = sub.add_parser("jlc-plugin", help="Bundled EasyEDA Pro connector extension")
    _add_common(plugin_parser)
    plugin_sub = plugin_parser.add_subparsers(dest="plugin_command", required=True)
    p_status = plugin_sub.add_parser("status")
    _add_common(p_status)
    p_open = plugin_sub.add_parser("open")
    _add_common(p_open)
    p_export = plugin_sub.add_parser("export")
    _add_common(p_export)
    p_export.add_argument("--out", required=True)
    p_install = plugin_sub.add_parser("install")
    _add_common(p_install)
    plugin_parser.set_defaults(func=cmd_jlc_plugin)

    board_parser = sub.add_parser("hardwareboard", help="Run the HardwareBoard hardware engine")
    _add_common(board_parser)
    board_parser.add_argument("args", nargs=argparse.REMAINDER)
    board_parser.set_defaults(func=cmd_hardwareboard)

    lcsc_parser = sub.add_parser("lcsc", help="Search LCSC component database")
    _add_common(lcsc_parser)
    lcsc_sub = lcsc_parser.add_subparsers(dest="lcsc_command", required=True)
    lcsc_search = lcsc_sub.add_parser("search")
    _add_common(lcsc_search)
    lcsc_search.add_argument("keyword", nargs="?")
    lcsc_search.add_argument("--category")
    lcsc_search.add_argument("--limit", type=int, default=50)
    lcsc_get = lcsc_sub.add_parser("get")
    _add_common(lcsc_get)
    lcsc_get.add_argument("code")
    lcsc_status = lcsc_sub.add_parser("status")
    _add_common(lcsc_status)
    lcsc_parser.set_defaults(func=cmd_lcsc)

    evo_parser = sub.add_parser("evolve", help="Evolutionary hardware agent optimization")
    _add_common(evo_parser)
    evo_parser.add_argument("--generations", type=int, default=20)
    evo_parser.set_defaults(func=cmd_evolve)

    bb_parser = sub.add_parser("blind-box", help="Random hardware blind box circuit generator")
    _add_common(bb_parser)
    bb_parser.add_argument("--seed", type=int, default=42)
    bb_parser.set_defaults(func=cmd_blind_box)

    factory_parser = sub.add_parser("design-factory", help="Autonomous design factory: mutate+review+ERC")
    _add_common(factory_parser)
    factory_parser.add_argument("prompt", nargs="?")
    factory_parser.add_argument("--rounds", type=int, default=5)
    factory_parser.set_defaults(func=cmd_design_factory)

    jlc_auto_parser = sub.add_parser("jlc-auto", help="Auto-launch EDA, start daemon, create project")
    _add_common(jlc_auto_parser)
    jlc_auto_parser.add_argument("--project", default="HardwareEngineer Auto")
    jlc_auto_parser.add_argument("--uuid", default="")
    jlc_auto_parser.set_defaults(func=cmd_jlc_auto)

    reason_parser = sub.add_parser("reason", help="Analyze requirements before generating any circuit")
    _add_common(reason_parser)
    reason_parser.add_argument("prompt")
    reason_parser.add_argument("--out", default="build/reason")
    reason_parser.set_defaults(func=cmd_reason)

    orch_parser = sub.add_parser("orchestrate", help="Multi-agent PCB DAG, locks and drawing review")
    _add_common(orch_parser)
    orch_sub = orch_parser.add_subparsers(dest="orchestrate_command", required=True)
    o_init = orch_sub.add_parser("init")
    _add_common(o_init)
    o_init.add_argument("prompt")
    o_status = orch_sub.add_parser("status")
    _add_common(o_status)
    o_adv = orch_sub.add_parser("advance")
    _add_common(o_adv)
    o_adv.add_argument("lock")
    o_adv.add_argument("--evidence", required=True)
    o_rev = orch_sub.add_parser("review")
    _add_common(o_rev)
    o_rev.add_argument("--input", required=True)
    o_chg = orch_sub.add_parser("change")
    _add_common(o_chg)
    o_chg.add_argument("--lock", required=True)
    o_chg.add_argument("--reason", required=True)
    o_chg.add_argument("--rewind-to", required=True)
    orch_parser.set_defaults(func=cmd_orchestrate)

    gate_parser = sub.add_parser("design-gate", help="Validate design evidence before claiming correctness")
    _add_common(gate_parser)
    gate_parser.add_argument("--record")
    gate_parser.add_argument("--template", action="store_true")
    gate_parser.add_argument("--out")
    gate_parser.set_defaults(func=cmd_design_gate)

    staged_parser = sub.add_parser("staged-flow", help="Find parts -> place -> verify -> connect, in strict order")
    _add_common(staged_parser)
    staged_parser.add_argument("prompt")
    staged_parser.add_argument("--out", default="build/staged-flow")
    staged_parser.add_argument("--evidence")
    staged_parser.set_defaults(func=cmd_staged_flow)

    flow_parser = sub.add_parser("project-flow", help="Blocks -> SVG -> API/plugin/JLC CLI project flow")
    _add_common(flow_parser)
    flow_parser.add_argument("prompt")
    flow_parser.add_argument("--out", default="build/project-flow")
    flow_parser.set_defaults(func=cmd_project_flow)

    apis_parser = sub.add_parser("circuit-apis", help="Free/public circuit engines and APIs")
    _add_common(apis_parser)
    apis_parser.set_defaults(func=cmd_circuit_apis)

    pack_parser = sub.add_parser("circuit-pack", help="100 free deterministic circuit generators")
    _add_common(pack_parser)
    pack_sub = pack_parser.add_subparsers(dest="pack_command", required=True)
    pack_list = pack_sub.add_parser("list")
    _add_common(pack_list)
    pack_all = pack_sub.add_parser("all", help="Render every circuit to SVG in one directory")
    _add_common(pack_all)
    pack_all.add_argument("--out", default="build/circuit-pack-all")
    pack_make = pack_sub.add_parser("make")
    _add_common(pack_make)
    pack_make.add_argument("name")
    pack_make.add_argument("--out", default="build/circuit-pack")
    pack_parser.set_defaults(func=cmd_circuit_pack)

    think_parser = sub.add_parser("circuit-think", help="Logic-first design memo before generation")
    _add_common(think_parser)
    think_parser.add_argument("prompt")
    think_parser.set_defaults(func=cmd_circuit_think)

    compose_parser = sub.add_parser("circuit-compose", help="Compose complex boards via real CircuitAgent API")
    _add_common(compose_parser)
    compose_sub = compose_parser.add_subparsers(dest="compose_command", required=True)
    compose_blocks = compose_sub.add_parser("blocks")
    _add_common(compose_blocks)
    compose_presets = compose_sub.add_parser("presets")
    _add_common(compose_presets)
    compose_make = compose_sub.add_parser("make")
    _add_common(compose_make)
    compose_make.add_argument("--blocks", help="comma-separated block keys")
    compose_make.add_argument("--preset", help="named preset")
    compose_make.add_argument("--out", default="build/circuit-compose")
    compose_parser.set_defaults(func=cmd_circuit_compose)

    train_parser = sub.add_parser("circuit-train", help="Corpora, exports and LoRA training script")
    _add_common(train_parser)
    train_sub = train_parser.add_subparsers(dest="train_command", required=True)
    train_corpora = train_sub.add_parser("corpora")
    _add_common(train_corpora)
    train_download = train_sub.add_parser("download")
    _add_common(train_download)
    train_download.add_argument("corpus")
    train_export = train_sub.add_parser("export")
    _add_common(train_export)
    train_export.add_argument("--composed", action="store_true")
    train_export.add_argument("--out", default="build/circuit-train")
    train_script = train_sub.add_parser("script")
    _add_common(train_script)
    train_script.add_argument("--out", default="build/circuit-train/train_circuit_lora.py")
    train_parser.set_defaults(func=cmd_circuit_train)

    block_parser = sub.add_parser("blockdsl", help="LLM selects blocks; deterministic netlist and one schematic")
    _add_common(block_parser)
    block_sub = block_parser.add_subparsers(dest="block_command", required=True)
    b_schema = block_sub.add_parser("schema")
    _add_common(b_schema)
    b_prompt = block_sub.add_parser("prompt")
    _add_common(b_prompt)
    b_prompt.add_argument("prompt")
    b_prompt.add_argument("--out", default="build/blockdsl")
    b_prompt.add_argument("--netlist", action="store_true")
    b_prompt.add_argument("--free", action="store_true", help="LLM selects blocks; no free-form wiring")
    b_compose = block_sub.add_parser("compose")
    _add_common(b_compose)
    b_compose.add_argument("--selection", required=True)
    b_compose.add_argument("--out", default="build/blockdsl")
    b_compose.add_argument("--netlist", action="store_true")
    block_parser.set_defaults(func=cmd_blockdsl)

    auto_parser = sub.add_parser("hardwareboard-auto", help="Prompt -> plan -> plugin/EDA preflight -> build")
    _add_common(auto_parser)
    auto_parser.add_argument("prompt")
    auto_parser.add_argument("--project")
    auto_parser.add_argument("--spec")
    auto_parser.add_argument("--execute", action="store_true")
    auto_parser.add_argument("--out", default="build/hardwareboard-auto")
    auto_parser.set_defaults(func=cmd_hardwareboard_auto)

    board_engine_parser = sub.add_parser("hardwareboard-engine", help="Run the HardwareBoard/EasyBoard hardware engine")
    _add_common(board_engine_parser)
    board_engine_parser.add_argument("args", nargs=argparse.REMAINDER)
    board_engine_parser.set_defaults(func=cmd_hardwareboard_engine)

    corpus_parser = sub.add_parser("corpus", help="License-aware GitHub hardware corpus collector")
    _add_common(corpus_parser)
    corpus_sub = corpus_parser.add_subparsers(dest="corpus_command", required=True)
    c_search = corpus_sub.add_parser("search")
    _add_common(c_search)
    c_search.add_argument("query")
    c_search.add_argument("--limit", type=int, default=10)
    c_collect = corpus_sub.add_parser("collect")
    _add_common(c_collect)
    c_collect.add_argument("query")
    c_collect.add_argument("--limit", type=int, default=5)
    c_collect.add_argument("--max-mb", type=int, default=100)
    c_collect.add_argument("--workspace", default=".")
    c_report = corpus_sub.add_parser("report")
    _add_common(c_report)
    c_report.add_argument("--workspace", default=".")
    corpus_parser.set_defaults(func=cmd_corpus)

    go_parser = sub.add_parser("easyeda-go", help="Run the Go easyeda-agent backend (EDA actions)")
    _add_common(go_parser)
    go_parser.add_argument("args", nargs=argparse.REMAINDER)
    go_parser.add_argument("--workspace", default=".")
    go_parser.set_defaults(func=cmd_easyeda_go)

    rules_parser = sub.add_parser("design-rules", help="Show or set official-library and layout rules")
    _add_common(rules_parser)
    rules_parser.add_argument("--workspace", default=".")
    rules_parser.add_argument("--official", type=lambda value: str(value).lower() in ("1", "true", "yes", "on"))
    rules_parser.add_argument("--flow", choices=["left-to-right", "right-to-left"])
    rules_parser.add_argument("--vertical", choices=["top-to-bottom", "bottom-to-top"])
    rules_parser.set_defaults(func=cmd_design_rules)

    schematic_parser = sub.add_parser("schematic", help="Generate a connected schematic SVG from a prompt")
    _add_common(schematic_parser)
    schematic_parser.add_argument("prompt")
    schematic_parser.add_argument("--out", default="build/schematic")
    schematic_parser.add_argument("--netlist", action="store_true", help="also write netlist.json")
    schematic_parser.set_defaults(func=cmd_schematic)

    provider_parser = sub.add_parser("provider", help="Add custom OpenAI-compatible model providers")
    _add_common(provider_parser)
    provider_sub = provider_parser.add_subparsers(dest="provider_command", required=True)
    p_add = provider_sub.add_parser("add")
    _add_common(p_add)
    p_add.add_argument("id")
    p_add.add_argument("--name")
    p_add.add_argument("--base-url", required=True)
    p_add.add_argument("--model", action="append", default=[])
    p_add.add_argument("--workspace", default=".")
    p_list = provider_sub.add_parser("list")
    _add_common(p_list)
    p_list.add_argument("--workspace", default=".")
    p_remove = provider_sub.add_parser("remove")
    _add_common(p_remove)
    p_remove.add_argument("id")
    p_remove.add_argument("--workspace", default=".")
    provider_parser.set_defaults(func=cmd_provider)

    lock_parser = sub.add_parser("models-lock", help="Freeze or verify the model list")
    _add_common(lock_parser)
    lock_parser.add_argument("--workspace", default=".")
    lock_parser.add_argument("--verify", action="store_true")
    lock_parser.add_argument("--unfreeze", action="store_true")
    lock_parser.set_defaults(func=cmd_models_lock)

    ext_parser = sub.add_parser("extensions", help="List local skills and custom MCP servers")
    _add_common(ext_parser)
    ext_parser.add_argument("--workspace", default=".")
    ext_parser.set_defaults(func=cmd_extensions)

    ds_parser = sub.add_parser("datasheet", help="Extract PDF datasheet evidence into .hw-audit")
    _add_common(ds_parser)
    ds_parser.add_argument("pdf")
    ds_parser.add_argument("--workspace", default=".")
    ds_parser.add_argument("--max-pages", type=int, default=20)
    ds_parser.set_defaults(func=cmd_datasheet)

    audit_parser = sub.add_parser("audit", help="Append or read the local audit log")
    _add_common(audit_parser)
    audit_parser.add_argument("action", nargs="?")
    audit_parser.add_argument("--detail")
    audit_parser.add_argument("--read", action="store_true")
    audit_parser.add_argument("--limit", type=int, default=50)
    audit_parser.add_argument("--workspace", default=".")
    audit_parser.set_defaults(func=cmd_audit)

    pipeline_parser = sub.add_parser("pipeline", help="Run a staged CircuitLM-style agent pipeline")
    _add_common(pipeline_parser)
    pipeline_parser.add_argument("prompt")
    pipeline_parser.add_argument("--out", default="build/pipeline")
    pipeline_parser.set_defaults(func=cmd_pipeline)

    cad3d_parser = sub.add_parser("cad3d", help="Generate a parametric 3D enclosure with OpenSCAD")
    _add_common(cad3d_parser)
    cad3d_parser.add_argument("--length", type=float, default=60)
    cad3d_parser.add_argument("--width", type=float, default=50)
    cad3d_parser.add_argument("--height", type=float, default=22)
    cad3d_parser.add_argument("--wall", type=float, default=2.0)
    cad3d_parser.add_argument("--floor", type=float, default=2.0)
    cad3d_parser.add_argument("--standoff", type=float, default=5.0)
    cad3d_parser.add_argument("--hole", type=float, default=2.7)
    cad3d_parser.add_argument("--out", default="build/cad")
    cad3d_parser.add_argument("--no-usb", action="store_true")
    cad3d_parser.set_defaults(func=cmd_cad3d)

    jlc_openapi_parser = sub.add_parser("jlc-openapi", help="Call the JLC Open Platform API CLI")
    _add_common(jlc_openapi_parser)
    jlc_openapi_parser.add_argument("args", nargs=argparse.REMAINDER)
    jlc_openapi_parser.add_argument("--workspace", default=".")
    jlc_openapi_parser.set_defaults(func=cmd_jlc_openapi)

    jlc_auth_parser = sub.add_parser("jlc-auth", help="Store JLC Open Platform keys in the OS vault")
    _add_common(jlc_auth_parser)
    jlc_auth_parser.add_argument("auth_command", nargs="?", default="status", choices=["status", "set", "clear"])
    jlc_auth_parser.add_argument("--access-key")
    jlc_auth_parser.add_argument("--secret-key")
    jlc_auth_parser.set_defaults(func=cmd_jlc_auth)

    jlc_open_parser = sub.add_parser("jlc-open", help="JLC Open Platform capability status")
    _add_common(jlc_open_parser)
    jlc_open_parser.set_defaults(func=cmd_jlc_open)

    ca_parser = sub.add_parser("circuitagent", help="CircuitAgent Community Edition blocks/synthesis")
    _add_common(ca_parser)
    ca_parser.add_argument("ca_command", nargs="?", default="blocks",
                           choices=["blocks", "synth", "search", "impedance", "bom", "status"])
    ca_parser.add_argument("prompt", nargs="?")
    ca_parser.add_argument("query", nargs="*")
    ca_parser.add_argument("--out")
    ca_parser.add_argument("--limit", type=int, default=5)
    ca_parser.add_argument("--mode", default="differential")
    ca_parser.add_argument("--target-z", type=float, default=90.0)
    ca_parser.add_argument("--h-mm", type=float, default=0.1)
    ca_parser.add_argument("--er", type=float, default=4.2)
    ca_parser.add_argument("--t-mm", type=float, default=0.035)
    ca_parser.add_argument("--gap-mm", type=float, default=0.15)
    ca_parser.set_defaults(func=cmd_circuitagent)

    forma_parser = sub.add_parser("forma", help="Forma Core generation/validation")
    _add_common(forma_parser)
    forma_parser.add_argument("forma_command", nargs="?", default="workflows")
    forma_parser.add_argument("args", nargs=argparse.REMAINDER)
    forma_parser.add_argument("--workspace", default=".")
    forma_parser.set_defaults(func=cmd_forma)

    browser_parser = sub.add_parser("model-browser", help="Open the full model list in a Python window")
    _add_common(browser_parser)
    browser_parser.add_argument("--list", action="store_true")
    browser_parser.set_defaults(func=cmd_model_browser)

    models_all_parser = sub.add_parser("models-all", help="List the full model catalog")
    _add_common(models_all_parser)
    models_all_parser.add_argument("query", nargs="?")
    models_all_parser.add_argument("--limit", type=int, default=200)
    models_all_parser.set_defaults(func=cmd_models_all)

    super_parser = sub.add_parser("superagent", help="DSH superagent-inspired compact planning and token budget")
    _add_common(super_parser)
    super_parser.add_argument("super_command", nargs="?", default="status",
                              choices=["status", "plan", "bench", "search"])
    super_parser.add_argument("query", nargs="?")
    super_parser.add_argument("--budget", type=int, default=1200)
    super_parser.set_defaults(func=cmd_superagent)

    agentapi_parser = sub.add_parser("agentapi", help="BYO API-key profiles for code agents")
    _add_common(agentapi_parser)
    agentapi_parser.add_argument("agentapi_command", nargs="?", default="list",
                                 choices=["list", "setup", "remove", "call", "test"])
    agentapi_parser.add_argument("name", nargs="?")
    agentapi_parser.add_argument("--base-url")
    agentapi_parser.add_argument("--api-key")
    agentapi_parser.add_argument("--model")
    agentapi_parser.add_argument("--prompt")
    agentapi_parser.add_argument("--workspace", default=".")
    agentapi_parser.set_defaults(func=cmd_agentapi)



    manager_parser = sub.add_parser("mcp-manager", help="Show all MCP tools/servers and toggle them")
    _add_common(manager_parser)
    manager_parser.add_argument("--enable", action="append")
    manager_parser.add_argument("--disable", action="append")
    manager_parser.add_argument("--server-enable", action="append")
    manager_parser.add_argument("--server-disable", action="append")
    manager_parser.add_argument("--workspace", default=".")
    manager_parser.set_defaults(func=cmd_mcp_manager)

    easyeda_parser = sub.add_parser("easyeda", help="EasyEDA Pro API skill, bridge and reference board")
    _add_common(easyeda_parser)
    easyeda_parser.add_argument("easyeda_command", nargs="?", default="status",
                                choices=["status", "docs", "reference", "skill", "bridge", "api"])
    easyeda_parser.add_argument("query", nargs="?")
    easyeda_parser.add_argument("--code")
    easyeda_parser.add_argument("--file")
    easyeda_parser.add_argument("--out")
    easyeda_parser.add_argument("--limit", type=int, default=20)
    easyeda_parser.add_argument("--confirm", action="store_true")
    easyeda_parser.set_defaults(func=cmd_easyeda)

    hdl_parser = sub.add_parser("hdl", help="Python HDL/HLS/build/verification adapters")
    _add_common(hdl_parser)
    hdl_parser.add_argument("hdl_command", nargs="?", default="list", choices=["list", "plan", "run"])
    hdl_parser.add_argument("query", nargs="?")
    hdl_parser.add_argument("--tool")
    hdl_parser.add_argument("--args", default="")
    hdl_parser.add_argument("--workspace", default=".")
    hdl_parser.add_argument("--confirm", action="store_true")
    hdl_parser.set_defaults(func=cmd_hdl)

    intake_parser = sub.add_parser("intake", help="Detailed hardware intake interview before generation")
    _add_common(intake_parser)
    intake_parser.add_argument("parts", nargs="*")
    intake_parser.add_argument("--text")
    intake_parser.add_argument("--defaults", action="store_true")
    intake_parser.add_argument("--wish", action="store_true")
    intake_parser.add_argument("--build", action="store_true")
    intake_parser.add_argument("--workspace", default=".")
    intake_parser.set_defaults(func=cmd_intake)

    servers_parser = sub.add_parser("mcp-servers", help="Show/add/remove external MCP servers")
    _add_common(servers_parser)
    servers_parser.add_argument("servers_command", nargs="?", default="list", choices=["list", "add", "remove", "enable", "disable"])
    servers_parser.add_argument("name", nargs="?")
    servers_parser.add_argument("--command")
    servers_parser.add_argument("--workspace", default=".")
    servers_parser.set_defaults(func=cmd_mcp_servers)

    agents_parser = sub.add_parser("agents", help="Bind external code agents")
    _add_common(agents_parser)
    agents_parser.add_argument("agents_command", nargs="?", default="list", choices=["list", "bind", "unbind"])
    agents_parser.add_argument("name", nargs="?")
    agents_parser.add_argument("--command")
    agents_parser.add_argument("--color")
    agents_parser.add_argument("--models", help="comma-separated model ids")
    agents_parser.add_argument("--workspace", default=".")
    agents_parser.set_defaults(func=cmd_agents)

    history_parser = sub.add_parser("history", help="Import/list agent chat history")
    _add_common(history_parser)
    history_parser.add_argument("history_command", choices=["import", "list", "show"])
    history_parser.add_argument("path", nargs="?")
    history_parser.add_argument("--agent", choices=["auto", "piagent", "freebuff"], default="auto")
    history_parser.add_argument("--limit", type=int, default=50)
    history_parser.add_argument("--workspace", default=".")
    history_parser.set_defaults(func=cmd_history)

    commands_parser = sub.add_parser("commands", help="List every HardwareEngineer command")
    _add_common(commands_parser)
    commands_parser.set_defaults(func=cmd_commands)

    project_parser = sub.add_parser("project", help="Create a HardwareEngineer project scaffold")
    _add_common(project_parser)
    project_parser.add_argument("path", nargs="?", default=".")
    project_parser.add_argument("--name")
    project_parser.set_defaults(func=cmd_project)

    start = sub.add_parser("start", help="Start the fast HardwareEngineer terminal console")
    _add_common(start)
    start.add_argument("--workspace", default=".")
    start.add_argument("--project")
    start.add_argument("--bom")
    start.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    start.set_defaults(func=cmd_start)

    agent = sub.add_parser("agent", help="Run one hidden agent command (no agent UI)")
    _add_common(agent)
    agent.add_argument("workspace", nargs="?", default=".")
    agent.add_argument("--config", action="store_true", help="write and print the hidden runtime config")
    agent.add_argument("--run", help="run one message in the background runtime")
    agent.add_argument("--auto", action="store_true")
    agent.add_argument("--pure", action="store_true")
    agent.add_argument("--mode", choices=["orchestrator", "code", "pcb", "mechanical", "manufacture",
                                          "supply", "verify", "research", "simulation", "emc", "thermal", "loop", "multi", "super", "open"],
                       default=None, help="HardwareEngineer agent mode")
    agent.set_defaults(func=cmd_agent)

    chat = sub.add_parser("chat", help="One hidden agent request")
    _add_common(chat)
    chat.add_argument("message", nargs="+")
    chat.add_argument("--workspace", default=".")
    chat.add_argument("--mode", choices=["orchestrator", "code", "pcb", "mechanical", "manufacture",
                                         "supply", "verify", "research", "simulation", "emc", "thermal", "loop", "multi", "super", "open"],
                      default=None)
    chat.set_defaults(func=cmd_agent)

    tools = sub.add_parser("tools", help="List or run registered tools")
    tools_sub = tools.add_subparsers(dest="tools_command", required=True)
    tools_list = tools_sub.add_parser("list")
    _add_common(tools_list)
    tools_run = tools_sub.add_parser("run")
    _add_common(tools_run)
    tools_run.add_argument("name")
    tools_run.add_argument("--args", type=json.loads, default={})
    tools_run.add_argument("--workspace", default=".")
    tools_run.add_argument("--project")
    tools_run.add_argument("--bom")
    tools_run.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    tools_run.add_argument("--explain", action="store_true")
    tools_run.add_argument("--confirm", action="store_true")
    tools.set_defaults(func=cmd_tools)

    calc = sub.add_parser("calc", help="Electronics calculators and value parsing")
    calc_sub = calc.add_subparsers(dest="calc_command", required=True)
    calc_run = calc_sub.add_parser("run")
    _add_common(calc_run)
    calc_run.add_argument("name")
    calc_run.add_argument("--args", type=json.loads, default={})
    calc_parse = calc_sub.add_parser("parse")
    _add_common(calc_parse)
    calc_parse.add_argument("text")
    calc_parse.add_argument("--kind", default="resistance")
    calc.set_defaults(func=cmd_calc)

    doctor = sub.add_parser("doctor", help="Environment / bridge / locale health")
    _add_common(doctor)
    doctor.add_argument("workspace", nargs="?", default=".")
    doctor.set_defaults(func=cmd_doctor)

    chat = sub.add_parser("ask", help="Ask the offline/LLM agent one question")
    _add_common(chat)
    chat.add_argument("message")
    chat.add_argument("--workspace", default=".")
    chat.add_argument("--project")
    chat.add_argument("--bom")
    chat.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    chat.set_defaults(func=cmd_chat)

    knowledge = sub.add_parser("knowledge", help="Component/knowledge index (SQLite FTS5)")
    knowledge_sub = knowledge.add_subparsers(dest="knowledge_command", required=True)
    for name in ("init", "stats", "seed"):
        node = knowledge_sub.add_parser(name)
        _add_common(node)
        node.add_argument("--db")
        node.add_argument("--workspace", default=".")
    search = knowledge_sub.add_parser("search")
    _add_common(search)
    search.add_argument("query")
    search.add_argument("--kind", choices=["all", "components", "knowledge"], default="all")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--db")
    search.add_argument("--workspace", default=".")
    imp = knowledge_sub.add_parser("import")
    _add_common(imp)
    imp.add_argument("path")
    imp.add_argument("--kind", choices=["components", "docs", "bom", "openlib"], default="docs")
    imp.add_argument("--source")
    imp.add_argument("--doc-kind", default="note")
    imp.add_argument("--license")
    imp.add_argument("--url")
    imp.add_argument("--db")
    imp.add_argument("--workspace", default=".")
    sync = knowledge_sub.add_parser("sync")
    _add_common(sync)
    sync.add_argument("--query", action="append", default=[])
    sync.add_argument("--lcsc", action="append", default=[])
    sync.add_argument("--bom")
    sync.add_argument("--per-page", type=int, default=30)
    sync.add_argument("--db")
    sync.add_argument("--workspace", default=".")
    knowledge.set_defaults(func=cmd_knowledge)

    design = sub.add_parser("design", help="Generate a block-level design plan from one sentence")
    _add_common(design)
    design.add_argument("parts", nargs="*", help="requirement text")
    design.add_argument("--text", help="requirement text (alternative to the positional argument)")
    design.add_argument("--out", help="write the design plan JSON here")
    design.add_argument("--db")
    design.add_argument("--workspace", default=".")
    design.set_defaults(func=cmd_design)

    troubleshoot = sub.add_parser("troubleshoot", help="Rank findings and attach engineering guidance")
    _add_common(troubleshoot, project=True, bom=True)
    troubleshoot.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    troubleshoot.add_argument("--limit", type=int, default=12)
    troubleshoot.add_argument("--drc", action="store_true", help="also run live DRC when available")
    troubleshoot.add_argument("--out", help="write the troubleshooting JSON here")
    troubleshoot.add_argument("--db")
    troubleshoot.set_defaults(func=cmd_troubleshoot)

    agent = sub.add_parser("kernel", help="Run the guarded deterministic agent kernel")
    _add_common(agent)
    agent.add_argument("message", nargs="?", help="one-shot message; omit for interactive mode")
    agent.add_argument("--workspace", default=".")
    agent.add_argument("--project")
    agent.add_argument("--bom")
    agent.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    agent.add_argument("--session", help="persist this session under .hw-audit/agent-sessions")
    agent.add_argument("--offline", action="store_true", help="use only the deterministic router")
    agent.add_argument("--max-steps", type=int, default=0, help="0 = unlimited")
    agent.set_defaults(func=cmd_kernel)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    from .modes import MODE_SPECS

    stem = Path(sys.argv[0]).stem.lower()
    for key, spec in MODE_SPECS.items():
        if stem == spec["id"]:
            os.environ["HW_AUDIT_AGENT_MODE"] = key
            break
    # Windows drag & drop (and a shell-quoted path pasted at the prompt) arrives as one bare argument.
    if len(raw) == 1 and not raw[0].startswith("-") and Path(raw[0]).expanduser().exists():
        try:
            return _drag(raw[0])
        except KeyboardInterrupt:
            return 130
    parser = build_parser()
    args = parser.parse_args(raw)
    if getattr(args, "format", None) == "json":
        args.json = True
    if getattr(args, "no_color", False) or getattr(args, "json", False):
        ui.set_color(False)
    if getattr(args, "func", None) is None:
        if sys.stdin.isatty() and sys.stdout.isatty():
            from .opencode import find_opencode, launch

            workspace = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()
            if find_opencode(workspace) is not None:
                value = launch(workspace, allow_npx=False, mode=os.environ.get("HW_AUDIT_AGENT_MODE"))
                if value.get("ok"):
                    return EXIT_OK
            from .shell import Shell

            return Shell(".", lang=_lang(args), project=getattr(args, "project", None),
                         bom=getattr(args, "bom", None), source=getattr(args, "source", "auto")).run()
        from .shell import dashboard

        return dashboard(".")
    try:
        return int(args.func(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return EXIT_ERROR
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())








