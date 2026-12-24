"""Minimal MCP (Model Context Protocol) server over stdio for the Workbench tools.

Run::

    python -m app.workbench.mcp_server

Implements the JSON-RPC 2.0 subset used by MCP clients: ``initialize``,
``notifications/initialized``, ``ping``, ``tools/list``, ``tools/call``,
``resources/list`` and ``prompts/list`` (always empty: the agent ships no
project templates).
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import tools as tools_mod

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "hardwareengineer-workbench", "version": "2.0.0"}


def _ok(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(req: dict[str, Any]) -> dict[str, Any]:
    """Handle one JSON-RPC request object and return the response object."""
    if not isinstance(req, dict):
        return _err(None, -32600, "invalid request")
    req_id = req.get("id")
    method = req.get("method") or ""
    params = req.get("params") or {}
    if method == "initialize":
        return _ok(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
        })
    if method in ("notifications/initialized", "initialized"):
        return _ok(req_id, {}) if req_id is not None else {}
    if method == "ping":
        return _ok(req_id, {})
    if method == "tools/list":
        return _ok(req_id, {"tools": [
            {"name": t["name"], "description": f"[{t['group']}] {t['title']} — {t['description']}", "inputSchema": t["schema"]}
            for t in tools_mod.list_tools()
        ]})
    if method == "tools/call":
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        res = tools_mod.run_tool(name, args if isinstance(args, dict) else {})
        payload = res.get("result") if res.get("ok") else {"error": res.get("error")}
        return _ok(req_id, {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": not res.get("ok"),
        })
    if method == "resources/list":
        return _ok(req_id, {"resources": []})
    if method == "prompts/list":
        # Intentionally empty: no project templates live inside the agent.
        return _ok(req_id, {"prompts": []})
    if req_id is None:
        return {}
    return _err(req_id, -32601, f"method not found: {method}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:  # noqa: BLE001
            resp = _err(None, -32700, "parse error")
        else:
            if isinstance(req, list):
                resp = [handle_request(r) for r in req]
            else:
                resp = handle_request(req)
        if resp == {} or resp == [{}]:
            continue
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
