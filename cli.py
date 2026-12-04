"""``hw-audit`` command line interface.

The CLI is a thin, testable shell over the same services the IDE and the agent use:

* ``bridge``    – discover / ping / preflight the Run API Gateway.
* ``catalog``   – search the library and copy a device (confirm-gated).
* ``scan``      – schematic structure audit (read-only).
* ``crosscheck``– schematic ↔ PCB ↔ BOM ↔ variant audit (read-only).
* ``draw``      – declarative schematic drawing (dry-run by default).
* ``route``     – PCB auto-routing (analysis-only preview by default; irreversible).
* ``repair``    – apply a finding repair (dry-run by default, verify + rollback).
* ``panel``     – write a self-contained HTML report; optional EDA iframe.
* ``ide``       – start the local, token-protected web IDE.
* ``tools``     – list or run a registered tool.
* ``calc``      – run an electronics calculator or parse a value.
* ``doctor``    – report environment / bridge / locale health.

Exit codes are stable: ``0`` success, ``1`` audit threshold reached, ``2`` usage/config/audit error,
``3`` bridge unavailable, ``4`` repair error, ``5`` action (draw/route) error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .actions import draw as draw_action
from .actions import panel as panel_action
from .actions import route as route_action
from .agent import calc as calc_module
from .agent.router import chat as agent_chat
from .audit.live import probe_capabilities
from .audit.report import exit_code_for, render_text
from .audit.service import LoadedSnapshot, run_loaded_audit
from .bridge.gateway import BridgeClient
from .catalog import copy_cbb, search as catalog_search
from .errors import HwAuditError
from .i18n import normalize_lang, t, tr
from .llm.client import LLMClient
from .repair.backends import FileRepairBackend, LiveRepairBackend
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


def cmd_audit(args: argparse.Namespace, mode: str) -> int:
    lang = _lang(args)
    try:
        report, loaded = run_loaded_audit(
            mode=mode, project=_project_arg(args), bom=getattr(args, "bom", None), source=args.source,
            bridge=_client(args), explain=bool(getattr(args, "explain", False)),
            llm=LLMClient() if getattr(args, "explain", False) else None, lang=lang)
    except HwAuditError as exc:
        return _fail(args, exc)

    out = getattr(args, "out", None)
    if out:
        target = Path(out).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if getattr(args, "json", False):
        _dump(report)
    else:
        print(render_text(report, lang), end="")
        if out:
            print(f"report written: {out}")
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
    try:
        report, loaded = run_loaded_audit(mode=args.mode, project=_project_arg(args), bom=args.bom,
                                          source=args.source, bridge=_client(args), lang=lang)
        finding = next((item for item in report.get("findings") or [] if item.get("id") == args.finding), None)
        if finding is None:
            from .errors import FindingNotFoundError

            raise FindingNotFoundError("error.finding_not_found", id=args.finding)
        channel = args.channel or ("live" if loaded.used == "live" else "file")
        actions = plans_for_finding(finding, args.option, channel)
        backend = None
        if args.confirm:
            if channel == "live":
                backend = LiveRepairBackend(_client(args), None)
            else:
                if not loaded.project_path:
                    from .errors import ProjectNotFoundError

                    raise ProjectNotFoundError("project_none_detected", path=str(Path.cwd()))
                backend = FileRepairBackend(loaded.project_path, loaded.bom_path,
                                            backup_dir=Path(loaded.project_path) / ".hw-audit" / "backups")

        def revalidate() -> tuple[bool, dict[str, Any]]:
            fresh, _ = run_loaded_audit(mode=args.mode, project=loaded.project_path, bom=loaded.bom_path,
                                        source="live" if loaded.used == "live" else "file",
                                        bridge=_client(args), lang=lang)
            remaining = [item for item in fresh.get("findings") or [] if item.get("id") == args.finding]
            return not remaining, {"findingRemoved": not remaining,
                                   "remaining": len(fresh.get("findings") or []),
                                   "source": fresh["source"]["used"]}

        result = apply_repairs(actions, backend, confirm=bool(args.confirm),
                               journal_path=_journal(args, Path(loaded.project_path) if loaded.project_path else None),
                               revalidate=revalidate if args.confirm else None)
    except HwAuditError as exc:
        return _fail(args, exc)
    payload = result.to_dict()
    payload["findingId"] = args.finding
    payload["channel"] = args.channel or ("live" if loaded.used == "live" else "file")
    _emit(args, payload, _localized(payload, _lang(args)))
    return EXIT_OK if payload.get("ok") else EXIT_REPAIR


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
    workspace = Path(args.workspace).expanduser().resolve()
    ctx = ToolContext(workspace=workspace, project=args.project, bom=args.bom, source=args.source,
                      bridge=_client(args), llm=LLMClient() if args.explain else None)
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

    for module in ("openai", "jsonschema", "websockets", "httpx"):
        try:
            add(module, True, metadata.version(module))
        except Exception as exc:  # noqa: BLE001
            add(module, False, str(exc)[:160])
    workspace = Path(args.workspace).expanduser().resolve()
    project = detect_project(workspace)
    add("workspace", workspace.is_dir(), str(workspace))
    add("project", project is not None, str(project) if project else f"none detected in {workspace}")
    try:
        status = _client(args).status()
        add("bridge", bool(status.get("available")), status.get("hint"))
    except HwAuditError as exc:
        add("bridge", False, exc.to_dict())
    from .i18n import catalog_keys

    en, zh = catalog_keys("en"), catalog_keys("zh")
    add("locales", en == zh, {"en": len(en), "zh": len(zh), "missing_zh": sorted(en - zh)[:20],
                              "missing_en": sorted(zh - en)[:20]})
    payload = {"ok": all(item["ok"] is not False for item in checks), "checks": checks}
    if getattr(args, "json", False):
        _dump(payload)
    else:
        for item in checks:
            mark = "ok" if item["ok"] else ("warn" if item["ok"] is None else "FAIL")
            print(f"[{mark:>4}] {item['name']}: {item['detail']}")
    return EXIT_OK if payload["ok"] else EXIT_ERROR


def cmd_chat(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).expanduser().resolve()
    ctx = ToolContext(workspace=workspace, project=args.project, bom=args.bom, source=args.source,
                      bridge=_client(args), llm=LLMClient())
    result = agent_chat(args.message, ctx, lang=_lang(args))
    if getattr(args, "json", False):
        _dump(result)
    else:
        print(result["reply"][_lang(args)])
        for step in result.get("steps") or []:
            print(f"  - {step.get('tool')}: {step.get('status')}")
    return EXIT_OK


# ---------------------------------------------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------------------------------------------
def _add_common(parser: argparse.ArgumentParser, *, project: bool = False, bom: bool = False) -> None:
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--lang", choices=["zh", "en", "auto"], default=os.environ.get("HW_AUDIT_LANG", "auto"))
    parser.add_argument("--timeout", type=float, default=20.0, help="bridge request timeout in seconds")
    if project:
        parser.add_argument("project", nargs="?", help="project folder / .eprj3 archive (default: live/auto)")
    if bom:
        parser.add_argument("--bom", help="BOM CSV path")


def _add_audit_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    parser.add_argument("--fail-on", choices=["error", "warning", "info", "none"], default="error")
    parser.add_argument("--out", help="also write the JSON report to this path")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hw-audit", description="Bilingual EasyEDA Pro design-intent agent.")
    parser.add_argument("--version", action="version", version=f"hw-audit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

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

    repair = sub.add_parser("repair", help="Apply a repair for one finding")
    _add_common(repair, project=True, bom=True)
    repair.add_argument("--finding", required=True, help="finding id from a report")
    repair.add_argument("--option", help="repair direction id")
    repair.add_argument("--channel", choices=["file", "live"])
    repair.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    repair.add_argument("--mode", choices=["scan", "crosscheck"], default="crosscheck")
    repair.add_argument("--journal", help="transaction journal path")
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

    ide = sub.add_parser("ide", help="Start the local web IDE")
    _add_common(ide)
    ide.add_argument("workspace", nargs="?", default=".")
    ide.add_argument("--host", default="127.0.0.1")
    ide.add_argument("--port", type=int, default=8765)
    ide.add_argument("--token", help="fixed access token (default: random per run)")
    ide.add_argument("--open", action="store_true", help="open the IDE in a browser")
    ide.set_defaults(func=cmd_ide)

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

    chat = sub.add_parser("chat", help="Ask the offline/LLM agent one question")
    _add_common(chat)
    chat.add_argument("message")
    chat.add_argument("--workspace", default=".")
    chat.add_argument("--project")
    chat.add_argument("--bom")
    chat.add_argument("--source", choices=["auto", "file", "live"], default="auto")
    chat.set_defaults(func=cmd_chat)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except HwAuditError as exc:
        return _fail(args, exc)
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return EXIT_ERROR
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
