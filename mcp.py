"""Minimal Model Context Protocol (MCP) stdio server for hw-audit.

The server deliberately exposes the same guarded tool registry the CLI uses, plus a small set of 嘉立创 EDA
integration tools.  Write tools require an explicit ``confirm: true`` argument.  Protocol messages are
newline-delimited JSON-RPC 2.0 on stdin/stdout; logs go to stderr only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .bridge.gateway import BridgeClient
from .i18n import normalize_lang
from .tools import READ, WRITE, ToolContext, registry, run_tool

PROTOCOL = "2024-11-05"
SERVER_NAME = "hardwareengineer"
TOOL_PREFIX = "hw_audit_"


def _log(message: str) -> None:
    sys.stderr.write(f"[hardwareengineer mcp] {message}\n")
    sys.stderr.flush()


def _tool_name(name: str) -> str:
    aliases = {"project.check": "check", "project.netlist": "netlist",
               "design.led": "led", "fix.all": "fix"}
    return TOOL_PREFIX + aliases.get(name, name).replace(".", "_").replace("-", "_")


class McpServer:
    def __init__(self, workspace: str | Path = ".", *, lang: str = "auto", project: str | None = None,
                 bom: str | None = None, source: str = "auto") -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.lang = normalize_lang(lang)
        self.project = project
        self.bom = bom
        self.source = source
        self.tools: dict[str, tuple[str, dict[str, Any], str]] = {}
        self._build_tools()

    def _build_tools(self) -> None:
        for spec in registry():
            schema = dict(spec.parameters)
            properties = dict(schema.get("properties") or {})
            required = list(schema.get("required") or [])
            if spec.risk == WRITE:
                properties["confirm"] = {"type": "boolean", "default": False,
                                         "description": "Required to actually perform the write"}
            schema["properties"] = properties
            schema["required"] = required
            self.tools[_tool_name(spec.name)] = (spec.name, schema, spec.risk)
        self.tools.update(_integration_tools())
        from .circuit_pack import NAMES as _circuit_names

        self.tools["circuit_pack"] = ("__circuit_pack",
                                      _schema({"name": {"type": "string"},
                                               "out": {"type": "string"}}, ["name"]), WRITE)
        self.tools["circuit_pack_all"] = ("__circuit_pack_all",
                                          _schema({"out": {"type": "string"}}, []), WRITE)
        self.tools["orchestrate"] = ("__orchestrate",
                                      _schema({"action": {"type": "string"},
                                               "prompt": {"type": "string"},
                                               "lock": {"type": "string"},
                                               "evidence": {"type": "object"},
                                               "review": {"type": "object"},
                                               "rewindTo": {"type": "string"},
                                               "reason": {"type": "string"}}, ["action"]), WRITE)
        self.tools["design_gate"] = ("__design_gate",
                                     _schema({"record": {"type": "object"},
                                              "template": {"type": "boolean"}}, []), READ)
        self.tools["staged_flow"] = ("__staged_flow",
                                     _schema({"prompt": {"type": "string"},
                                              "out": {"type": "string"}}, ["prompt"]), WRITE)
        self.tools["project_flow"] = ("__project_flow",
                                      _schema({"prompt": {"type": "string"},
                                               "out": {"type": "string"}}, ["prompt"]), WRITE)
        self.tools["circuit_free_apis"] = ("__circuit_free_apis",
                                           _schema({}, []), READ)
        self.tools["circuitagent"] = ("__circuitagent",
                                      _schema({"prompt": {"type": "string"},
                                               "out": {"type": "string"}}, ["prompt"]), WRITE)
        self.tools["circuit_think"] = ("__circuit_think",
                                       _schema({"prompt": {"type": "string"}}, ["prompt"]), READ)
        self.tools["circuit_compose"] = ("__circuit_compose",
                                         _schema({"blocks": {"type": "string"},
                                                  "preset": {"type": "string"},
                                                  "out": {"type": "string"}}, []), WRITE)
        self.tools["circuit_train_corpora"] = ("__circuit_train_corpora",
                                               _schema({}, []), READ)

    # ---------------------------------------------------------------------------------------------------------
    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            return self._result(request_id, {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": "Use JLC projects, circuit engines and the guarded repair tools. "
                                "Write tools require confirm=true. Always answer in the user's language.",
            })
        if method in ("notifications/initialized", "initialized"):
            return None
        if method == "ping":
            return self._result(request_id, {})
        if method == "tools/list":
            return self._result(request_id, {"tools": self._tool_list()})
        if method == "tools/call":
            params = message.get("params") or {}
            name = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
            if name not in self.tools:
                return self._error(request_id, -32601, f"unknown tool: {name}")
            try:
                text, is_error = self._call(name, dict(arguments))
            except Exception as exc:  # noqa: BLE001 - report, never crash the server
                text, is_error = json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                                            ensure_ascii=False), True
            try:
                from .trace import record

                record(self.workspace, name, arguments, ok=not is_error, result=text)
            except Exception:  # noqa: BLE001 - trace never blocks a tool
                pass
            return self._result(request_id, {"content": [{"type": "text", "text": text}], "isError": is_error})
        if method in ("resources/list", "prompts/list"):
            return self._result(request_id, {"resources": []} if method == "resources/list" else {"prompts": []})
        return self._error(request_id, -32601, f"method not found: {method}")

    def _tool_list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        integration_desc = {
            "__jlc_status": "Probe the installed 嘉立创 EDA CLI, version, bridge mode and sessions.",
            "__jlc_docs_search": "Search the cached/live 嘉立创 EDA API and file-format reference.",
            "__jlc_docs_sync": "Cache all or part of the 嘉立创 EDA API/format reference for offline use.",
            "__jlc_build": "Open a project in 嘉立创 EDA, import schematic changes, run DRC, export BOM/Gerber/"
                           "PnP/STEP/OBJ/3D preview and return the component order URL.",
            "__jlc_open": "Open an .eprj3/.epro2 project in a visible or headless editor session.",
            "__jlc_api_call": "Invoke any eda.* API method in a live session with JSON arguments.",
            "__jlc_cli": "Pass a raw command to the official 嘉立创 EDA CLI.",
            "__jlc_3d": "Build a project and return the real 3D preview/STEP/OBJ artifacts.",
            "__jlc_purchase": "Build a project, get the 嘉立创 component order URL and optionally open it.",
            "__jlc_library_search": "Search the real 嘉立创 device library by keyword or LCSC id.",
            "__jlc_library_project": "Create a real 嘉立创 project from library parts (LED + resistor), place, wire, "
                                     "import to PCB, auto-layout/route and DRC, then leave the editor open.",
            "__jlc_full_flow": "One-call closed loop: open JLC, search/place LCSC parts, draw, import PCB, 3D preview, "
                               "route, DRC, export Gerber/STEP/OBJ and return the component order URL.",
            "__ecosystem_status": "Report which 嘉立创 ecosystem APIs/capabilities are actually wired, need credentials, "
                                  "or require an external MCP server.",
            "__mode_list": "List the 12 HardwareEngineer agent modes and their engines/tools.",
            "__docs_stats": "Report the bundled JLC documentation counts and cache location.",
            "__docs_library": "Search JLC library/device/EDA documentation by keyword.",
            "__team_preflight": "Run the 12 HardwareEngineer agents in parallel for research/code/PCB/supply checks.",
            "__model_status": "Return the API-key model status; there is no model picker.",
            "__files_select": "Open the native folder picker and return the selected path.",
            "__files_scan": "Scan a folder for project markers and supported hardware resources.",
            "__files_create": "Create a HardwareEngineer project scaffold in a folder.",
            "__files_upload": "Copy a file/folder into .hw-audit/uploads with a SHA-256 manifest.",
            "__dispatch_run": "Decompose a request into dependency tasks and run the 12 agents in parallel.",
            "__loop_run": "Auto-loop/failover: try alternative engines until one produces a valid result.",
            "__blockdsl": "Select verified circuit blocks, then deterministically compose one netlist/schematic.",
            "__hardwareboard_auto": "Prompt -> plan -> plugin/EDA preflight -> optional accurate build.",
            "__jlc_plugin": "Inspect/export/install the bundled EasyEDA Pro connector .eext plugin.",
            "__hardwareboard": "Run the HardwareBoard engine: parts, circuits, calc, datasheet, plan, build, release.",
            "__hardware_corpus": "Search/collect license-filtered GitHub hardware layouts and report layout statistics.",
            "__easyeda_go": "Call the Go easyeda-agent backend for real EDA typed actions.",
            "__schematic_render": "Generate a connected schematic SVG from a hardware prompt.",
            "__extensions_list": "List local skills and custom MCP servers.",
            "__datasheet_extract": "Extract PDF datasheet evidence into .hw-audit/datasheets.",
            "__audit_log": "Append or read the local audit log.",
            "__jlc_openapi_status": "Report the JLC Open Platform CLI credentials and configuration.",
            "__jlc_openapi_list": "Search the 111 JLC Open Platform API endpoints.",
            "__jlc_openapi_call": "Call one JLC Open Platform API endpoint through jlc-openapi-cli.",
            "__models_all": "Return a page of the full hardware model catalog.",
            "__cad3d_enclosure": "Generate a parametric 3D STEP/STL enclosure with OpenSCAD.",
            "__pipeline_run": "Run a staged CircuitLM-style pipeline: netlist, 3D enclosure, validation.",
            "__circuitagent_synthesize": "Synthesize a CircuitAgent netlist from a hardware prompt.",
            "__circuitagent_blocks": "List CircuitAgent reusable circuit blocks.",
            "__circuitagent_search": "Search LCSC parts through CircuitAgent.",
            "__circuitagent_impedance": "Calculate differential/single-ended trace impedance.",
            "__circuitagent_bom": "Estimate JLCPCB BOM/feeder cost through CircuitAgent.",
            "__superagent_plan": "Build a compact DSH-superagent-style plan and token estimate.",
            "__superagent_bench": "Compare compact and naive planning-context token estimates.",
            "__agent_api_call": "Call a configured code-agent OpenAI-compatible API profile.",
            "__diy_mcp_call": "Call a tool on a user-defined external MCP server.",
            "__easyeda_skill_search": "Search the bundled EasyEDA Pro API skill docs.",
            "__easyeda_bridge_status": "Check the Python EasyEDA WebSocket/HTTP bridge and EDA connection.",
            "__easyeda_api_call": "Execute JavaScript in EasyEDA through the local bridge (confirm required).",
            "__easyeda_reference": "Copy the bundled 4-layer EasyEDA reference project.",
            "__git_status": "Show local git status/remotes for GitHub or GitCode upload.",
            "__git_upload": "Commit and push the project to GitHub/GitCode with explicit confirmation.",
            "__hdl_list": "List Python HDL/HLS/build/verification adapters and whether each is installed.",
            "__hdl_plan": "Map a hardware request to suitable Python HDL/HLS tools.",
            "__hdl_run": "Run an installed HDL tool's CLI with explicit arguments and confirmation.",
            "__service_status": "Report the embedded local background service.",
            "__mcp_bridge_list": "List an external stdio MCP server and its tools from .hw-audit/mcp-servers.json.",
            "__mcp_bridge_call": "Call a tool on an external stdio MCP server (CAD/CAM/slicer/supply).",
            "__publish_package": "Build a validated open-source release package (schematic/BOM/Gerber/3D/license/"
                                 "decision log) and open the JLC OSHWHub page for human-approved upload.",
            "__wish_run": "One-sentence/uploaded-file wish: research when needed, choose an engine, generate the "
                          "EasyEDA project, run analytic checks and optionally the real JLC import/route/DRC/export flow.",
            "__research_web": "Search local JLC docs, the web and GitHub for an unknown part/topology/API.",
            "__circuit_engines": "List the analog/digital/mixed-signal circuit engines and their capabilities.",
            "__circuit_taxonomy": "Read/search the analog/digital/mixed-signal and chip taxonomy.",
            "__circuit_generate": "Generate a deterministic circuit project with the chosen engine; writes require "
                                  "confirm=true.",
            "__circuit_think": "Produce the logic-first design memo (requirements, topology, calculations, "
                               "verification) that gates any circuit generation.",
            "__circuit_compose": "Compose a complex system schematic by calling the real CircuitAgent block API "
                                 "and merging blocks into one netlist.",
            "__circuit_train_corpora": "List the public circuit training corpora (spice-datasets, AMS-Net, "
                                       "CircuitFormer, AnalogRetriever) with download endpoints.",
        }
        for name, (internal, schema, risk) in sorted(self.tools.items()):
            if internal.startswith("__"):
                description = integration_desc.get(internal, internal)
            else:
                spec = next((tool for tool in registry() if tool.name == internal), None)
                description = (spec.description.get("en") if spec else "") or internal
            out.append({"name": name, "description": description, "inputSchema": schema,
                        "annotations": {"readOnlyHint": risk == READ}})
        return out

    def self_test(self) -> dict[str, Any]:
        """Call every exposed tool once with safe arguments; writes stay pending, reads report their status."""
        rows: list[dict[str, Any]] = []
        for name, (internal, _schema, risk) in sorted(self.tools.items()):
            args: dict[str, Any] = {}
            if internal == "__jlc_docs_search":
                args = {"query": "Drc"}
            elif internal == "__jlc_library_search":
                args = {"lcsc": "C2286"}
            elif internal == "__research_web":
                args = {"query": "EasyEDA Pro PCB DRC"}
            elif internal == "__circuit_taxonomy":
                args = {"query": "LDO"}
            elif internal == "__wish_run":
                args = {"text": "wish self-test", "build": False, "research": False}
            required = list(_schema.get("required") or [])
            if risk == READ and any(key not in args for key in required):
                rows.append({"tool": name, "risk": risk, "status": "needs_args", "error": None,
                             "message": "required arguments: " + ", ".join(required)})
                continue
            try:
                text, is_error = self._call(name, dict(args))
                try:
                    payload = json.loads(text)
                except ValueError:
                    payload = {"raw": text[:300]}
                status = "pending_confirmation" if payload.get("status") == "pending_confirmation" else (
                    "ok" if not is_error else "error")
                if is_error and "missing" in str(payload.get("error") or "").lower():
                    status = "needs_args"
                rows.append({"tool": name, "risk": risk, "status": status,
                             "error": payload.get("error"), "message": payload.get("message")})
            except Exception as exc:  # noqa: BLE001
                rows.append({"tool": name, "risk": risk, "status": "error", "error": str(exc)[:300]})
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        return {"ok": counts.get("error", 0) == 0, "schema": "hw-audit.mcp-self-test/v1",
                "total": len(rows), "counts": counts, "tools": rows}

    def _call(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        internal, _schema, risk = self.tools[name]
        if internal.startswith("__"):
            return self._call_integration(internal[2:], args)
        confirm = bool(args.pop("confirm", False))
        ctx = self._context()
        result = run_tool(internal, args, ctx, confirm=confirm)
        ok = bool(result.get("ok") or result.get("status") == "pending_confirmation")
        return json.dumps(result, ensure_ascii=False, default=str), not ok

    def _context(self) -> ToolContext:
        return ToolContext(workspace=self.workspace, project=self.project, bom=self.bom, source=self.source,
                           bridge=BridgeClient(timeout=20.0), llm=None)

    # ---------------------------------------------------------------------------------------------------------
    def _call_integration(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        from .jlc import JlcClient, JlcError, search_docs, sync_docs

        try:
            if name == "orchestrate":
                from . import orchestrator

                action = str(args.get("action") or "status")
                if action == "init":
                    value = orchestrator.init(str(args.get("prompt") or ""))
                elif action == "advance":
                    value = orchestrator.advance(str(args.get("lock") or ""), args.get("evidence") or {})
                elif action == "review":
                    value = orchestrator.review(args.get("review") or {})
                elif action == "change":
                    value = orchestrator.change_request(str(args.get("lock") or ""),
                                                        str(args.get("reason") or ""),
                                                        str(args.get("rewindTo") or "REQ_LOCK"))
                else:
                    value = orchestrator.status()
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "design_gate":
                from .design_gate import evaluate, template

                value = template() if args.get("template") else evaluate(args.get("record") or {})
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "staged_flow":
                from .staged_flow import run

                value = run(str(args.get("prompt") or ""),
                            out=str(args.get("out") or "build/staged-flow"),
                            evidence=args.get("evidence"))
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "project_flow":
                from .project_flow import run

                value = run(str(args.get("prompt") or ""),
                            out=str(args.get("out") or "build/project-flow"))
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "circuit_free_apis":
                from . import circuit_apis

                return json.dumps(circuit_apis.status(), ensure_ascii=False), False
            if name == "circuitagent":
                from .blockdsl import free_selection
                from .schematic_svg import render

                value = free_selection(str(args.get("prompt") or ""))
                target = Path(args.get("out") or "build/circuitagent")
                target.mkdir(parents=True, exist_ok=True)
                svg = render(value, target / "circuitagent.svg")
                return json.dumps({"ok": True, "schematic": str(svg),
                                   "components": len(value.get("modules") or {}),
                                   "nets": len((value.get("netlist") or {}).get("connections") or [])},
                                  ensure_ascii=False), False
            if name == "circuit_pack":
                from .circuit_pack import make
                from .schematic_svg import render

                key = str(args.get("name") or "led")
                value = make(key)
                target = Path(args.get("out") or "build/circuit-pack")
                target.mkdir(parents=True, exist_ok=True)
                svg = render(value, target / f"{key}.svg")
                return json.dumps({"ok": True, "name": key, "schematic": str(svg),
                                   "components": len(value.get("modules") or {}),
                                   "nets": len((value.get("netlist") or {}).get("connections") or [])},
                                  ensure_ascii=False), False
            if name == "circuit_pack_all":
                from . import circuit_pack
                from .schematic_svg import render

                target = Path(args.get("out") or "build/circuit-pack-all")
                target.mkdir(parents=True, exist_ok=True)
                made = []
                for key in circuit_pack.NAMES:
                    value = circuit_pack.make(key)
                    svg = render(value, target / f"{key}.svg")
                    made.append({"name": key, "schematic": str(svg),
                                 "components": len(value.get("modules") or {}),
                                 "nets": len((value.get("netlist") or {}).get("connections") or [])})
                return json.dumps({"ok": True, "count": len(made), "schematics": made,
                                   "out": str(target)}, ensure_ascii=False), False
            if name == "circuit_think":
                from . import circuit_think

                return json.dumps(circuit_think.design_memo(str(args.get("prompt") or "")),
                                  ensure_ascii=False), False
            if name == "circuit_compose":
                from . import circuit_compose

                blocks = [b for b in str(args.get("blocks") or "").split(",") if b]
                if not blocks:
                    blocks = circuit_compose.PRESETS.get(str(args.get("preset") or ""), [])
                if not blocks:
                    blocks = circuit_compose.PRESETS["full_board"]
                return json.dumps(circuit_compose.render_composed(blocks, args.get("out") or "build/circuit-compose"),
                                  ensure_ascii=False), False
            if name == "circuit_train_corpora":
                from . import circuit_train

                return json.dumps(circuit_train.catalog(), ensure_ascii=False), False
            if name == "jlc_status":
                client = JlcClient()
                value = {"ok": True, "binary": str(client.binary), "version": client.version(),
                         "doctor": client.doctor(), "mode": client.mode(),
                         "sessions": client.sessions()}
                return json.dumps(value, ensure_ascii=False), False
            if name == "jlc_docs_search":
                return json.dumps(search_docs(str(args.get("query") or ""), self.workspace,
                                              limit=int(args.get("limit") or 20)), ensure_ascii=False), False
            if name == "jlc_docs_sync":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to write the docs cache"}, ensure_ascii=False), True
                return json.dumps(sync_docs(self.workspace, full=bool(args.get("full")),
                                            limit=args.get("limit")), ensure_ascii=False), False
            if name == "jlc_build":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to open the client and export"}, ensure_ascii=False), True
                project = args.get("project") or self.project
                if not project:
                    raise ValueError("project is required")
                result = JlcClient().build(project, headless=bool(args.get("headless", True)),
                                           keep=bool(args.get("keep")), purchase=bool(args.get("purchase")),
                                           route=not bool(args.get("no_route")))
                return json.dumps(result, ensure_ascii=False, default=str), not result.get("ok", False)
            if name == "jlc_open":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation"}, ensure_ascii=False), True
                project = args.get("project") or self.project
                if not project:
                    raise ValueError("project is required")
                session = JlcClient().open_project(project, headless=bool(args.get("headless", True)))
                return json.dumps({"ok": True, "session": session}, ensure_ascii=False), False
            if name == "jlc_api_call":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "arbitrary API calls require confirm=true"}, ensure_ascii=False), True
                session = str(args.get("session") or "")
                if not session:
                    raise ValueError("session is required")
                value = JlcClient().call(session, str(args.get("class") or ""),
                                         str(args.get("method") or ""), args.get("args") or [])
                return json.dumps({"ok": True, "value": value}, ensure_ascii=False, default=str), False
            if name == "jlc_cli":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "raw CLI calls require confirm=true"}, ensure_ascii=False), True
                raw = [str(item) for item in (args.get("args") or [])]
                if not raw:
                    raise ValueError("args is required")
                value = JlcClient().run(raw)
                return json.dumps({"ok": True, "value": value}, ensure_ascii=False, default=str), False
            if name == "jlc_3d":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to build and render 3D"}, ensure_ascii=False), True
                project = args.get("project") or self.project
                if not project:
                    raise ValueError("project is required")
                result = JlcClient(timeout=240).build(project, headless=True, keep=False, purchase=False,
                                                      route=True)
                artifacts = result.get("artifacts") or {}
                value = {"ok": result.get("ok"), "project": project,
                         "preview_3d": artifacts.get("preview_3d"), "step": artifacts.get("step"),
                         "obj": artifacts.get("obj"), "drc": (artifacts.get("drc_pcb") or {}).get("state"),
                         "errors": artifacts.get("errors") or []}
                if args.get("open") and value.get("preview_3d"):
                    import webbrowser

                    webbrowser.open(Path(value["preview_3d"]).as_uri())
                return json.dumps(value, ensure_ascii=False, default=str), not value["ok"]
            if name == "jlc_purchase":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to build and get an order URL"}, ensure_ascii=False), True
                project = args.get("project") or self.project
                if not project:
                    raise ValueError("project is required")
                result = JlcClient(timeout=240).build(project, headless=True, keep=False,
                                                      purchase=not bool(args.get("no_open")), route=True)
                artifacts = result.get("artifacts") or {}
                return json.dumps({"ok": result.get("ok"), "project": project,
                                   "order_url": artifacts.get("order_url"),
                                   "drc": (artifacts.get("drc_pcb") or {}).get("state"),
                                   "errors": artifacts.get("errors") or []},
                                  ensure_ascii=False, default=str), not result.get("ok")
            if name == "jlc_library_search":
                from .jlc_library import library_search

                client = JlcClient(timeout=180)
                session = client.open_bare(headless=True)
                try:
                    values = library_search(client, session, args.get("query"), lcsc=args.get("lcsc"),
                                            limit=int(args.get("limit") or 10))
                finally:
                    client.close(session, destroy=True)
                return json.dumps({"ok": True, "devices": values}, ensure_ascii=False, default=str), False
            if name == "jlc_library_project":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to create a project in 嘉立创 EDA"}, ensure_ascii=False), True
                from .jlc_library import create_library_led_project

                value = create_library_led_project(friendly_name=args.get("name"),
                                                   headless=bool(args.get("headless", True)),
                                                   route=not bool(args.get("no_route")))
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "jlc_full_flow":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to run the full JLC closed loop"}, ensure_ascii=False), True
                from .jlc_library import create_library_led_project

                value = create_library_led_project(friendly_name=args.get("name"),
                                                   headless=bool(args.get("headless", False)),
                                                   route=not bool(args.get("no_route")))
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "mode_list":
                from .modes import list_modes

                return json.dumps({"ok": True, "modes": list_modes()}, ensure_ascii=False, default=str), False
            if name == "team_preflight":
                from .team import run_team

                value = run_team(str(args.get("request")), self.workspace, flow=False)
                return json.dumps(value, ensure_ascii=False, default=str), False
            if name == "files_select":
                from .files import choose_folder

                selected = choose_folder(args.get("initial"))
                return json.dumps({"ok": bool(selected), "selected": selected}, ensure_ascii=False), False
            if name == "files_scan":
                from .files import scan_folder

                return json.dumps(scan_folder(str(args.get("path"))), ensure_ascii=False), False
            if name == "files_create":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to create the project scaffold"}, ensure_ascii=False), True
                from .files import create_project

                return json.dumps(create_project(str(args.get("path")), name=args.get("name")),
                                  ensure_ascii=False), False
            if name == "files_upload":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to upload resources"}, ensure_ascii=False), True
                from .files import upload_resources

                return json.dumps(upload_resources(str(args.get("path")),
                                                   workspace=args.get("workspace") or self.workspace),
                                  ensure_ascii=False), False
            if name == "dispatch_run":
                from .harness import dispatch

                value = dispatch(str(args.get("request")), self.workspace)
                return json.dumps(value, ensure_ascii=False, default=str), False
            if name == "loop_run":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to run the auto-loop"}, ensure_ascii=False), True
                from .harness import loop_wish

                value = loop_wish(str(args.get("request")), self.workspace,
                                  build=bool(args.get("build")), rounds=int(args.get("rounds") or 2))
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "blockdsl":
                from .blockdsl import synthesize
                from .schematic_svg import render

                value = synthesize(str(args.get("prompt") or "")) if not args.get("selection") else synthesize("", selection=None) if False else None
                if value is None:
                    from .blockdsl import compose

                    value = compose(args.get("selection") or {})
                target = Path(args.get("out") or "build/blockdsl")
                target.mkdir(parents=True, exist_ok=True)
                svg = render(value, target / "schematic.svg")
                return json.dumps({"ok": True, "schematic": str(svg),
                                   "components": len(value.get("modules") or {}),
                                   "nets": len((value.get("netlist") or {}).get("connections") or [])},
                                  ensure_ascii=False), False
            if name == "hardwareboard_auto":
                from .hardwareboard_auto import run

                value = run(str(args.get("prompt") or ""), project=args.get("project"),
                            spec=args.get("spec"), execute=bool(args.get("execute")))
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "jlc_plugin":
                from . import jlc_plugin

                action = str(args.get("action") or "status")
                if action == "export":
                    value = jlc_plugin.export(str(args.get("out") or "."))
                elif action == "install":
                    value = jlc_plugin.install()
                else:
                    value = jlc_plugin.status()
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "hardwareboard":
                raw = [str(item) for item in (args.get("args") or [])]
                easy = {"doctor", "window", "parts", "common", "fab", "pins", "sim", "circuit", "calc",
                        "datasheet", "boards", "inspect", "release", "showcase", "summary", "selftest",
                        "golden", "evidence", "build", "plan", "lint", "verify-netlist", "reroute"}
                if raw and raw[0] in ("build", "plan"):
                    return json.dumps({"ok": False, "error": "build/plan modes are removed; use hardwareboard_auto"}, ensure_ascii=False), True
                if raw and raw[0] in easy:
                    from .hardwareboard_engine import run

                    value = run(raw)
                else:
                    from .hardwareboard_go import run

                    value = run(raw, as_json=True)
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "hardware_corpus":
                from . import github_corpus

                action = str(args.get("action") or "report")
                if action == "search":
                    value = github_corpus.search(str(args.get("query") or "kicad hardware"),
                                                 limit=int(args.get("limit") or 10))
                elif action == "collect":
                    value = github_corpus.collect(str(args.get("query") or "kicad hardware"),
                                                  limit=int(args.get("limit") or 5),
                                                  max_mb=int(args.get("max_mb") or 100))
                else:
                    value = github_corpus.report()
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "easyeda_go":
                from .easyeda_go import run

                value = run([str(item) for item in (args.get("args") or [])])
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "schematic_render":
                from .circuitagent import synthesize

                value = synthesize(str(args.get("prompt") or ""), out=Path(args.get("out") or "build/schematic") / "netlist.json")
                return json.dumps({"ok": value.get("ok"), "netlist": value.get("output"),
                                   "schematic": value.get("schematic"),
                                   "components": len(value.get("modules") or {})}, ensure_ascii=False), not value.get("ok")
            if name == "extensions_list":
                from .extensions import mcp_servers, skills

                value = {"ok": True, "skills": skills(), "mcp": mcp_servers()}
            elif name == "datasheet_extract":
                from .extensions import datasheet

                value = datasheet(str(args.get("pdf") or ""), max_pages=int(args.get("max_pages") or 20))
            elif name == "audit_log":
                from .extensions import audit, audit_read

                value = audit_read() if args.get("read") else audit(str(args.get("action") or ""),
                                                                     args.get("detail"))
            if name == "jlc_openapi_status":
                from .jlc_openapi import status

                value = status()
            elif name == "jlc_openapi_list":
                from .jlc_openapi import call

                search = str(args.get("search") or "")
                value = call(["list"] + (["--search", search] if search else []) + ["--json"])
            elif name == "jlc_openapi_call":
                from .jlc_openapi import call

                value = call([str(args.get("endpoint") or ""), *[str(item) for item in (args.get("args") or [])]])
            elif name == "models_all":
                from .model_snapshot import providers as snapshot

                query = str(args.get("query") or "").lower()
                limit = int(args.get("limit") or 100)
                rows = [{"provider": provider, "model": model_id,
                         "name": model.get("name") if isinstance(model, dict) else model_id}
                        for provider, data in snapshot().items()
                        for model_id, model in (data.get("models") or {}).items()
                        if not query or query in provider.lower() or query in model_id.lower()]
                value = {"ok": True, "count": len(rows), "models": rows[:limit]}
            if name == "cad3d_enclosure":
                from .cad3d import enclosure

                value = enclosure(length=float(args.get("length") or 60), width=float(args.get("width") or 50),
                                  height=float(args.get("height") or 22), out=args.get("out") or "build/cad")
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "pipeline_run":
                from .pipeline import run

                value = run(str(args.get("prompt") or ""), out=args.get("out") or "build/pipeline")
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name.startswith("circuitagent_"):
                from . import circuitagent

                if name == "circuitagent_synthesize":
                    value = circuitagent.synthesize(str(args.get("prompt") or ""), out=args.get("out"))
                elif name == "circuitagent_blocks":
                    value = {"ok": True, "blocks": circuitagent.blocks()}
                elif name == "circuitagent_search":
                    value = circuitagent.search(str(args.get("query") or ""), limit=int(args.get("limit") or 5))
                elif name == "circuitagent_impedance":
                    value = circuitagent.impedance(mode=args.get("mode") or "differential",
                                                   target_z=args.get("target_z") or 90.0)
                else:
                    value = circuitagent.bom(args.get("queries") or [])
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok", True)
            if name == "superagent_plan":
                from .superagent import plan

                return json.dumps(plan(str(args.get("request") or "")), ensure_ascii=False), False
            if name == "superagent_bench":
                from .superagent import benchmark

                return json.dumps(benchmark(), ensure_ascii=False), False
            if name == "agent_api_call":
                from .agentapi import call

                value = call(str(args.get("name") or ""), str(args.get("prompt") or ""), workspace=self.workspace)
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "diy_mcp_call":
                from .mcp_bridge import call_server

                value = call_server(self.workspace, str(args.get("server") or ""), str(args.get("tool") or ""),
                                    args.get("args") or {})
                return json.dumps({"ok": True, "result": value}, ensure_ascii=False, default=str), False
            if name == "easyeda_skill_search":
                from .easyeda import search_docs

                return json.dumps({"ok": True, "results": search_docs(str(args.get("query") or ""))},
                                  ensure_ascii=False), False
            if name == "easyeda_bridge_status":
                from .easyeda import status

                return json.dumps(status(), ensure_ascii=False), False
            if name == "easyeda_api_call":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation"}, ensure_ascii=False), True
                from .easyeda import execute

                value = execute(str(args.get("code") or ""))
                return json.dumps(value, ensure_ascii=False), not value.get("success")
            if name == "easyeda_reference":
                from .easyeda import copy_reference

                value = copy_reference(str(args.get("destination") or "easyeda-reference-4layer"))
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "git_status":
                from .gitrepo import status

                return json.dumps(status(args.get("path") or self.workspace), ensure_ascii=False), False
            if name == "git_upload":
                from .gitrepo import upload

                value = upload(args.get("path") or self.workspace, str(args.get("message") or "HardwareEngineer update"),
                               remote=str(args.get("remote") or "origin"),
                               branch=str(args.get("branch") or "main"), confirm=bool(args.get("confirm")))
                return json.dumps(value, ensure_ascii=False), not value.get("ok")
            if name == "hdl_list":
                from .hdl import list_tools

                return json.dumps({"ok": True, "tools": list_tools()}, ensure_ascii=False, default=str), False
            if name == "hdl_plan":
                from .hdl import plan

                return json.dumps(plan(str(args.get("request"))), ensure_ascii=False, default=str), False
            if name == "hdl_run":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation"}, ensure_ascii=False), True
                from .hdl import run

                value = run(str(args.get("tool")), str(args.get("args") or "").split(), workspace=self.workspace,
                            confirm=True)
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "service_status":
                from .harness import SERVICE

                return json.dumps({"ok": True, **SERVICE.status}, ensure_ascii=False), False
            if name == "model_status":
                from .cli import describe_active, status_rows

                return json.dumps({"ok": True, "active": describe_active(self.workspace),
                                   "providers": status_rows(self.workspace)}, ensure_ascii=False,
                                  default=str), False
            if name == "docs_stats":
                from .jlc import docs_stats

                return json.dumps({"ok": True, **docs_stats(self.workspace)}, ensure_ascii=False), False
            if name == "docs_library":
                from .jlc import search_docs

                value = search_docs(str(args.get("query")), self.workspace,
                                    limit=int(args.get("limit") or 20), library_only=True)
                return json.dumps({"ok": True, **value}, ensure_ascii=False), False
            if name == "ecosystem_status":
                from .ecosystem import status

                return json.dumps({"ok": True, **status()}, ensure_ascii=False, default=str), False
            if name == "mcp_bridge_list":
                from .mcp_bridge import list_server

                value = list_server(self.workspace, str(args.get("server")))
                return json.dumps(value, ensure_ascii=False, default=str), False
            if name == "mcp_bridge_call":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to call the external MCP tool"}, ensure_ascii=False), True
                from .mcp_bridge import call_server

                value = call_server(self.workspace, str(args.get("server")), str(args.get("tool")),
                                    dict(args.get("arguments") or {}))
                return json.dumps({"ok": True, "result": value}, ensure_ascii=False, default=str), False
            if name == "publish_package":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to build the open-source release package"},
                                      ensure_ascii=False), True
                from .publish import build_release

                value = build_release(args.get("project"), workspace=self.workspace,
                                      license_id=str(args.get("license") or "CERN-OHL-S-2.0"),
                                      title=args.get("title"))
                if args.get("open"):
                    import webbrowser

                    webbrowser.open(value["url"])
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "wish_run":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to generate/write the wish project"}, ensure_ascii=False), True
                from .wish import run_wish

                value = run_wish(str(args.get("text") or ""), self.workspace,
                                 file=args.get("file"), engine=args.get("engine"), mode=args.get("mode") or "wish",
                                 build=args.get("build"), purchase=args.get("purchase"),
                                 research_enabled=args.get("research"), out=args.get("out"),
                                 overwrite=args.get("overwrite"), library=bool(args.get("library")),
                                 agent_mode=args.get("agent_mode"), llm=None)
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "research_web":
                from .research import research

                value = research(str(args.get("query") or ""), self.workspace,
                                 limit=int(args.get("limit") or 5), fetch=bool(args.get("fetch")))
                return json.dumps(value, ensure_ascii=False, default=str), not value.get("ok")
            if name == "circuit_engines":
                from .circuits.engines import list_engines

                return json.dumps({"ok": True, "engines": list_engines()}, ensure_ascii=False), False
            if name == "circuit_taxonomy":
                from .taxonomy import search, summary

                value = summary()
                if args.get("query"):
                    value["matches"] = search(str(args["query"]))
                return json.dumps(value, ensure_ascii=False), False
            if name == "circuit_generate":
                if not args.get("confirm"):
                    return json.dumps({"ok": False, "status": "pending_confirmation",
                                       "message": "set confirm=true to write a project"}, ensure_ascii=False), True
                from .circuits.engines import generate_from_request

                result = generate_from_request(str(args.get("text") or ""), self.workspace,
                                               engine=args.get("engine"), out=args.get("out") or "projects",
                                               overwrite=bool(args.get("overwrite")))
                return json.dumps(result, ensure_ascii=False, default=str), not result.get("ok", False)
            return json.dumps({"ok": False, "error": f"unknown integration tool: {name}"}, ensure_ascii=False), True
        except (JlcError, ValueError, OSError) as exc:
            return json.dumps({"ok": False, "error": str(exc)[:400]}, ensure_ascii=False), True

    @staticmethod
    def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


def _integration_tools() -> dict[str, tuple[str, dict[str, Any], str]]:
    read = READ
    write = WRITE
    return {
        "jlc_status": ("__jlc_status", _schema({}), read),
        "jlc_docs_search": ("__jlc_docs_search", _schema({"query": {"type": "string"},
                                                          "limit": {"type": "integer"}}, ["query"]), read),
        "jlc_docs_sync": ("__jlc_docs_sync", _schema({"full": {"type": "boolean"},
                                                       "limit": {"type": "integer"},
                                                       "confirm": {"type": "boolean"}}, ["confirm"]), write),
        "jlc_build": ("__jlc_build", _schema({"project": {"type": "string"},
                                              "headless": {"type": "boolean"},
                                              "keep": {"type": "boolean"},
                                              "purchase": {"type": "boolean"},
                                              "no_route": {"type": "boolean"},
                                              "confirm": {"type": "boolean"}}, ["confirm"]), write),
        "jlc_open": ("__jlc_open", _schema({"project": {"type": "string"},
                                            "headless": {"type": "boolean"},
                                            "confirm": {"type": "boolean"}}, ["confirm"]), write),
        "jlc_api_call": ("__jlc_api_call", _schema({"session": {"type": "string"},
                                                    "class": {"type": "string"},
                                                    "method": {"type": "string"},
                                                    "args": {"type": "array"},
                                                    "confirm": {"type": "boolean"}},
                                                   ["session", "class", "method", "confirm"]), write),
        "jlc_cli": ("__jlc_cli", _schema({"args": {"type": "array", "items": {"type": "string"}},
                                           "confirm": {"type": "boolean"}}, ["args", "confirm"]), write),
        "jlc_3d": ("__jlc_3d", _schema({"project": {"type": "string"}, "open": {"type": "boolean"},
                                         "confirm": {"type": "boolean"}}, ["confirm"]), write),
        "jlc_purchase": ("__jlc_purchase", _schema({"project": {"type": "string"},
                                                     "no_open": {"type": "boolean"},
                                                     "confirm": {"type": "boolean"}}, ["confirm"]), write),
        "jlc_library_search": ("__jlc_library_search", _schema({"query": {"type": "string"},
                                                               "lcsc": {"type": "string"},
                                                               "limit": {"type": "integer"}}), read),
        "jlc_library_project": ("__jlc_library_project", _schema({"name": {"type": "string"},
                                                                  "headless": {"type": "boolean"},
                                                                  "no_route": {"type": "boolean"},
                                                                  "confirm": {"type": "boolean"}},
                                                                 ["confirm"]), write),
        "jlc_full_flow": ("__jlc_full_flow", _schema({"name": {"type": "string"},
                                                       "headless": {"type": "boolean"},
                                                       "no_route": {"type": "boolean"},
                                                       "confirm": {"type": "boolean"}},
                                                      ["confirm"]), write),
        "ecosystem_status": ("__ecosystem_status", _schema({}, []), read),
        "mode_list": ("__mode_list", _schema({}, []), read),
        "docs_stats": ("__docs_stats", _schema({}, []), read),
        "docs_library": ("__docs_library", _schema({"query": {"type": "string"},
                                                     "limit": {"type": "integer"}}, ["query"]), read),
        "team_preflight": ("__team_preflight", _schema({"request": {"type": "string"}}, ["request"]), read),
        "model_status": ("__model_status", _schema({}, []), read),
        "files_select": ("__files_select", _schema({"initial": {"type": "string"}}, []), write),
        "files_scan": ("__files_scan", _schema({"path": {"type": "string"}}, ["path"]), read),
        "files_create": ("__files_create", _schema({"path": {"type": "string"},
                                                     "name": {"type": "string"},
                                                     "confirm": {"type": "boolean"}},
                                                    ["path", "confirm"]), write),
        "files_upload": ("__files_upload", _schema({"path": {"type": "string"},
                                                     "workspace": {"type": "string"},
                                                     "confirm": {"type": "boolean"}},
                                                    ["path", "confirm"]), write),
        "dispatch_run": ("__dispatch_run", _schema({"request": {"type": "string"}}, ["request"]), read),
        "loop_run": ("__loop_run", _schema({"request": {"type": "string"},
                                             "build": {"type": "boolean"},
                                             "rounds": {"type": "integer"},
                                             "confirm": {"type": "boolean"}},
                                            ["request", "confirm"]), write),
        "blockdsl": ("__blockdsl", _schema({"prompt": {"type": "string"},
                                            "selection": {"type": "object"}}, []), write),
        "hardwareboard_auto": ("__hardwareboard_auto", _schema({"prompt": {"type": "string"},
                                                                  "project": {"type": "string"},
                                                                  "spec": {"type": "string"},
                                                                  "execute": {"type": "boolean"}}, ["prompt"]), write),
        "jlc_plugin": ("__jlc_plugin", _schema({"action": {"type": "string"},
                                                  "out": {"type": "string"}}, ["action"]), read),
        "hardwareboard": ("__hardwareboard", _schema({"args": {"type": "array"}}, ["args"]), write),
        "hardware_corpus": ("__hardware_corpus", _schema({"action": {"type": "string"},
                                                            "query": {"type": "string"},
                                                            "limit": {"type": "integer"},
                                                            "max_mb": {"type": "integer"}}, ["action"]), read),
        "easyeda_go": ("__easyeda_go", _schema({"args": {"type": "array"}}, ["args"]), read),
        "schematic_render": ("__schematic_render", _schema({"prompt": {"type": "string"},
                                                              "out": {"type": "string"}}, ["prompt"]), write),
        "extensions_list": ("__extensions_list", _schema({}, []), read),
        "datasheet_extract": ("__datasheet_extract", _schema({"pdf": {"type": "string"},
                                                               "max_pages": {"type": "integer"}}, ["pdf"]), read),
        "audit_log": ("__audit_log", _schema({"action": {"type": "string"},
                                               "detail": {"type": "string"},
                                               "read": {"type": "boolean"}}, []), write),
        "jlc_openapi_status": ("__jlc_openapi_status", _schema({}, []), read),
        "jlc_openapi_list": ("__jlc_openapi_list", _schema({"search": {"type": "string"}}, []), read),
        "jlc_openapi_call": ("__jlc_openapi_call", _schema({"endpoint": {"type": "string"},
                                                             "args": {"type": "array"}}, ["endpoint"]), read),
        "models_all": ("__models_all", _schema({"query": {"type": "string"},
                                                 "limit": {"type": "integer"}}, []), read),
        "cad3d_enclosure": ("__cad3d_enclosure", _schema({"length": {"type": "number"},
                                                          "width": {"type": "number"},
                                                          "height": {"type": "number"},
                                                          "out": {"type": "string"}}, []), write),
        "pipeline_run": ("__pipeline_run", _schema({"prompt": {"type": "string"},
                                                      "out": {"type": "string"}}, ["prompt"]), write),
        "circuitagent_synthesize": ("__circuitagent_synthesize", _schema({"prompt": {"type": "string"},
                                                                            "out": {"type": "string"}}, ["prompt"]), write),
        "circuitagent_blocks": ("__circuitagent_blocks", _schema({}, []), read),
        "circuitagent_search": ("__circuitagent_search", _schema({"query": {"type": "string"},
                                                                   "limit": {"type": "integer"}}, ["query"]), read),
        "circuitagent_impedance": ("__circuitagent_impedance", _schema({"mode": {"type": "string"},
                                                                         "target_z": {"type": "number"}}, []), read),
        "circuitagent_bom": ("__circuitagent_bom", _schema({"queries": {"type": "array"}}, ["queries"]), read),
        "superagent_plan": ("__superagent_plan", _schema({"request": {"type": "string"}}, ["request"]), read),
        "superagent_bench": ("__superagent_bench", _schema({}, []), read),
        "agent_api_call": ("__agent_api_call", _schema({"name": {"type": "string"}, "prompt": {"type": "string"}},
                                                         ["name", "prompt"]), read),
        "diy_mcp_call": ("__diy_mcp_call", _schema({"server": {"type": "string"}, "tool": {"type": "string"},
                                                      "args": {"type": "object"}}, ["server", "tool"]), write),
        "easyeda_skill_search": ("__easyeda_skill_search", _schema({"query": {"type": "string"}}, ["query"]), read),
        "easyeda_bridge_status": ("__easyeda_bridge_status", _schema({}, []), read),
        "easyeda_api_call": ("__easyeda_api_call", _schema({"code": {"type": "string"},
                                                               "confirm": {"type": "boolean"}}, ["code", "confirm"]), write),
        "easyeda_reference": ("__easyeda_reference", _schema({"destination": {"type": "string"}},
                                                               ["destination"]), write),
        "git_status": ("__git_status", _schema({"path": {"type": "string"}}, []), read),
        "git_upload": ("__git_upload", _schema({"path": {"type": "string"}, "message": {"type": "string"},
                                                  "remote": {"type": "string"}, "branch": {"type": "string"},
                                                  "confirm": {"type": "boolean"}}, ["path", "confirm"]), write),
        "hdl_list": ("__hdl_list", _schema({}, []), read),
        "hdl_plan": ("__hdl_plan", _schema({"request": {"type": "string"}}, ["request"]), read),
        "hdl_run": ("__hdl_run", _schema({"tool": {"type": "string"}, "args": {"type": "string"},
                                           "confirm": {"type": "boolean"}}, ["tool", "confirm"]), write),
        "service_status": ("__service_status", _schema({}, []), read),
        "mcp_bridge_list": ("__mcp_bridge_list", _schema({"server": {"type": "string"}}, ["server"]), read),
        "mcp_bridge_call": ("__mcp_bridge_call", _schema({"server": {"type": "string"},
                                                          "tool": {"type": "string"},
                                                          "arguments": {"type": "object"},
                                                          "confirm": {"type": "boolean"}},
                                                         ["server", "tool", "confirm"]), write),
        "publish_package": ("__publish_package", _schema({"project": {"type": "string"},
                                                           "license": {"type": "string"},
                                                           "title": {"type": "string"},
                                                           "open": {"type": "boolean"},
                                                           "confirm": {"type": "boolean"}},
                                                          ["project", "confirm"]), write),
        "wish_run": ("__wish_run", _schema({"text": {"type": "string"}, "file": {"type": "string"},
                                             "engine": {"type": "string"}, "mode": {"type": "string"},
                                             "build": {"type": "boolean"}, "purchase": {"type": "boolean"},
                                             "research": {"type": "boolean"}, "library": {"type": "boolean"},
                                             "agent_mode": {"type": "string"}, "out": {"type": "string"},
                                             "overwrite": {"type": "boolean"}, "confirm": {"type": "boolean"}},
                                            ["confirm"]), write),
        "research_web": ("__research_web", _schema({"query": {"type": "string"},
                                                     "limit": {"type": "integer"},
                                                     "fetch": {"type": "boolean"}}, ["query"]), read),
        "circuit_engines": ("__circuit_engines", _schema({}), read),
        "circuit_taxonomy": ("__circuit_taxonomy", _schema({"query": {"type": "string"}}), read),
        "circuit_generate": ("__circuit_generate", _schema({"text": {"type": "string"},
                                                            "engine": {"type": "string"},
                                                            "out": {"type": "string"},
                                                            "overwrite": {"type": "boolean"},
                                                            "confirm": {"type": "boolean"}},
                                                           ["text", "confirm"]), write),
    }


def serve(workspace: str | Path = ".", *, lang: str = "auto", project: str | None = None,
          bom: str | None = None, source: str = "auto") -> int:
    server = McpServer(workspace, lang=lang, project=project, bom=bom, source=source)
    _log(f"ready workspace={server.workspace} tools={len(server.tools)}")
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _log("invalid JSON ignored")
            continue
        if not isinstance(message, dict):
            continue
        response = server.handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


__all__ = ["McpServer", "serve"]

