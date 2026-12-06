"""Protocol constants and message helpers, mirroring the official Bridge Server (easyeda-api-skill/scripts/bridge-server.mjs).

Agent-side WebSocket messages:
  -> {"type": "execute", "id": ..., "code": ..., "windowId": optional}
  <- {"type": "handshake", "service": "easyeda-bridge", ...}   (sent by the server right after connect)
  <- {"type": "result", "id": ..., "result": ...} | {"type": "error", "id": ..., "error": ...}
  -> {"type": "ping", "id": ...}   <- {"type": "pong", "id": ...}
HTTP endpoints: GET /health, GET /eda-windows, POST /eda-windows/select, POST /execute {code, windowId?}.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

HOST = "127.0.0.1"
PORT_START = 49620
PORT_END = 49629
SERVICE_ID = "easyeda-bridge"
HANDSHAKE = "handshake"
MESSAGE_RESULT = "result"
MESSAGE_ERROR = "error"
PATH_AGENT = "/agent"
PATH_HEALTH = "/health"
PATH_WINDOWS = "/eda-windows"
PATH_EXECUTE = "/execute"
MIN_API_VERSION = (3, 2, 0)
PING_CODE = "return { ok: true };"
PROJECT_CODE = (
    "const info = await eda.dmt_Project.getCurrentProjectInfo();"
    "return { project: info ? { uuid: info.uuid ?? null, name: info.friendlyName ?? info.name ?? null } : null };"
)
VERSION_CODE = (
    "let apiVersion = null; let apiSource = null; let editorVersion = null;"
    "if (typeof eda.sys_Environment?.getApiVersion === 'function') {"
    "  apiVersion = String(await eda.sys_Environment.getApiVersion()); apiSource = 'getApiVersion';"
    "}"
    "if (typeof eda.sys_Environment?.getEditorCurrentVersion === 'function') {"
    "  editorVersion = String(eda.sys_Environment.getEditorCurrentVersion(true));"
    "}"
    "return { apiVersion, apiSource, editorVersion };"
)
_VERSION = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


def new_request_id() -> str:
    return uuid.uuid4().hex


def execute_message(code: str, request_id: str, window_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"type": "execute", "id": request_id, "code": code}
    if window_id:
        msg["windowId"] = window_id
    return msg


def ping_message(request_id: str) -> dict[str, Any]:
    return {"type": "ping", "id": request_id}


def decode(raw: str | bytes) -> dict[str, Any]:
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    value = json.loads(text)
    if not isinstance(value, dict) or "type" not in value:
        raise ValueError("message is not an object with a type field")
    return value


def parse_version(text: str | None) -> tuple[int, int, int] | None:
    if not text:
        return None
    match = _VERSION.search(str(text))
    if not match:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def version_at_least(text: str | None, minimum: tuple[int, int, int] = MIN_API_VERSION) -> bool | None:
    parsed = parse_version(text)
    return None if parsed is None else parsed >= minimum
