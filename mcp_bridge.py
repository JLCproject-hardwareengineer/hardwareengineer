"""Small generic MCP stdio bridge for CAD/CAM/slicer/supply servers.

It exists so HardwareEngineer can attach an external MCP server without baking a specific CAD kernel into the EXE.
Tool results are returned verbatim; missing servers are reported, never faked.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

CONFIG_NAME = "mcp-servers.json"


class McpBridgeError(RuntimeError):
    pass


class McpBridge:
    def __init__(self, command: list[str], *, cwd: str | Path | None = None, env: dict[str, str] | None = None,
                 timeout: float = 60.0) -> None:
        self.command = command
        self.timeout = timeout
        self.proc = subprocess.Popen(command, cwd=str(cwd) if cwd else None,
                                     env={**os.environ, **(env or {})}, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self._next_id = 1

    def _send(self, payload: dict[str, Any]) -> None:
        if not self.proc.stdin:
            raise McpBridgeError("bridge stdin is closed")
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def _read(self) -> dict[str, Any]:
        if not self.proc.stdout:
            raise McpBridgeError("bridge stdout is closed")
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ""
            raise McpBridgeError(f"bridge closed: {err[:500]}")
        return json.loads(line)

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
        while True:
            message = self._read()
            if message.get("id") == request_id:
                if "error" in message:
                    raise McpBridgeError(str(message["error"]))
                return message.get("result") or {}

    def initialize(self) -> dict[str, Any]:
        result = self.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                             "clientInfo": {"name": "hardwareengineer", "version": "4.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.request("tools/list")
        return list(result.get("tools") or [])

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        return self.request("tools/call", {"name": name, "arguments": arguments or {}})

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        finally:
            self.proc.terminate()


def server_config(workspace: str | Path = ".", name: str | None = None) -> dict[str, Any]:
    path = Path(workspace).expanduser().resolve() / ".hw-audit" / CONFIG_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise McpBridgeError(f"no {path}; create {CONFIG_NAME} with {{'servers': {{'name': {{'command': [...]}}}}}}")
    servers = data.get("servers") or {}
    if name:
        if name not in servers:
            raise McpBridgeError(f"server {name!r} not in {path}")
        return servers[name]
    return servers


def list_server(workspace: str | Path, name: str) -> dict[str, Any]:
    cfg = server_config(workspace, name)
    bridge = McpBridge(list(cfg["command"]), cwd=workspace, env=cfg.get("env"))
    try:
        info = bridge.initialize()
        tools = bridge.list_tools()
        return {"ok": True, "server": name, "info": info, "tools": tools}
    finally:
        bridge.close()


def call_server(workspace: str | Path, name: str, tool: str, arguments: dict[str, Any]) -> Any:
    cfg = server_config(workspace, name)
    bridge = McpBridge(list(cfg["command"]), cwd=workspace, env=cfg.get("env"))
    try:
        bridge.initialize()
        return bridge.call_tool(tool, arguments)
    finally:
        bridge.close()


__all__ = ["CONFIG_NAME", "McpBridge", "McpBridgeError", "call_server", "list_server", "server_config"]
