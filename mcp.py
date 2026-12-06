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
SERVER_NAME = "hw-audit"
TOOL_PREFIX = "hw_audit_"


def _log(message: str) -> None:
    sys.stderr.write(f"[hw-audit mcp] {message}\n")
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
                text, is_error = self._call(name, arguments)
            except Exception as exc:  # noqa: BLE001 - report, never crash the server
                text, is_error = json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                                            ensure_ascii=False), True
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
            "__circuit_engines": "List the analog/digital/mixed-signal circuit engines and their capabilities.",
            "__circuit_taxonomy": "Read/search the analog/digital/mixed-signal and chip taxonomy.",
            "__circuit_generate": "Generate a deterministic circuit project with the chosen engine; writes require "
                                  "confirm=true.",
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
