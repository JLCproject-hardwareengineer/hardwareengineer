"""Python client for the official Run API Gateway bridge.

It talks to the Bridge Server (Node.js, from easyeda-api-skill) on 127.0.0.1:49620-49629, not to EDA directly.
The EDA extension (eext-run-api-gateway) is the other end of that server. Nothing here invents a protocol:
handshake identity, message shapes and endpoints all come from bridge-server.mjs.
"""

from __future__ import annotations

import concurrent.futures
import inspect
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from websockets.sync.client import connect as ws_connect

from ..errors import (
    BridgeExecutionError,
    BridgeProtocolError,
    BridgeTimeout,
    BridgeUnavailable,
)
from ..i18n import tr
from . import protocol as P

DEFAULT_TIMEOUT = 20.0
WRITE_TIMEOUT = 45.0
SCAN_TIMEOUT = 0.8
_NO_WINDOW_MARKERS = ("No EDA window connected", "no longer connected", "not found in connected clients",
                      "is not in connected state", "disconnected")
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_WS_KWARGS = set(inspect.signature(ws_connect).parameters)


@dataclass
class BridgeEndpoint:
    host: str
    port: int
    window_id: str | None
    active: bool = False
    eda_connected: bool = False
    health: dict[str, Any] = field(default_factory=dict)
    api_version: str | None = None
    project_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"host": self.host, "port": self.port, "windowId": self.window_id, "active": self.active,
                "edaConnected": self.eda_connected, "apiVersion": self.api_version,
                "projectName": self.project_name}


@dataclass
class StepResult:
    index: int
    ok: bool
    result: Any = None
    error: dict[str, Any] | None = None


@dataclass
class ExecuteManyResult:
    ok: bool
    completed: list[StepResult] = field(default_factory=list)
    failed: StepResult | None = None
    rolled_back: list[dict[str, Any]] = field(default_factory=list)
    rollback_errors: list[dict[str, Any]] = field(default_factory=list)
    irreversible: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "completed": [s.index for s in self.completed],
                "failed": self.failed.index if self.failed else None,
                "rolledBack": self.rolled_back, "rollbackErrors": self.rollback_errors,
                "irreversible": self.irreversible}


@dataclass
class PreflightResult:
    ok: bool
    project: dict[str, Any] | None = None
    api_version: str | None = None
    api_version_supported: bool | None = None
    write_allowed: bool = False
    editor_version: str | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "project": self.project, "apiVersion": self.api_version,
                "apiVersionSupported": self.api_version_supported, "writeAllowed": self.write_allowed,
                "editorVersion": self.editor_version, "checks": self.checks, "warnings": self.warnings,
                "error": self.error}


def _http_json(host: str, port: int, path: str, *, method: str = "GET", body: dict[str, Any] | None = None,
               timeout: float = SCAN_TIMEOUT) -> dict[str, Any] | None:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(f"http://{host}:{port}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            value = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None
    return value if isinstance(value, dict) else None


def _normalize_result(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {"value": value}


class BridgeClient:
    def __init__(self, host: str = P.HOST, ports: range | None = None, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.host = host
        self.ports = ports or range(P.PORT_START, P.PORT_END + 1)
        self.timeout = timeout

    # discovery -----------------------------------------------------------------------------------------

    def scan_bridges(self) -> list[dict[str, Any]]:
        def probe(port: int) -> dict[str, Any] | None:
            health = _http_json(self.host, port, P.PATH_HEALTH, timeout=SCAN_TIMEOUT)
            if health and health.get("service") == P.SERVICE_ID:
                return {"port": port, "health": health}
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.ports) or 1) as pool:
            found = [item for item in pool.map(probe, self.ports) if item]
        return sorted(found, key=lambda item: item["port"])

    def discover(self) -> list[BridgeEndpoint]:
        endpoints: list[BridgeEndpoint] = []
        for bridge in self.scan_bridges():
            port = bridge["port"]
            listing = _http_json(self.host, port, P.PATH_WINDOWS, timeout=SCAN_TIMEOUT) or {}
            for window in listing.get("windows", []):
                if not window.get("connected"):
                    continue
                endpoints.append(BridgeEndpoint(
                    host=self.host, port=port, window_id=str(window.get("windowId")),
                    active=bool(window.get("active")), eda_connected=True, health=bridge["health"]))
        return sorted(endpoints, key=lambda e: (not e.active, e.port, e.window_id or ""))

    def status(self) -> dict[str, Any]:
        bridges = self.scan_bridges()
        endpoints = self.discover() if bridges else []
        if endpoints:
            key = "bridge.hint.connected"
        elif bridges:
            key = "bridge.hint.no_window"
        else:
            key = "bridge.hint.no_bridge"
        return {
            "available": bool(endpoints),
            "bridges": [{"port": b["port"], "health": b["health"]} for b in bridges],
            "endpoints": [e.to_dict() for e in endpoints],
            "hint": tr(key, host=self.host, port_start=P.PORT_START, port_end=P.PORT_END),
        }

    def _select(self, endpoint: BridgeEndpoint | None) -> BridgeEndpoint:
        if endpoint is not None:
            return endpoint
        endpoints = self.discover()
        if not endpoints:
            raise BridgeUnavailable("bridge_not_available", port_start=P.PORT_START, port_end=P.PORT_END)
        return endpoints[0]

    # execution -----------------------------------------------------------------------------------------

    def _recv(self, ws: Any, deadline: float) -> dict[str, Any]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BridgeTimeout("bridge_request_timeout", timeout=round(self.timeout, 1))
        try:
            raw = ws.recv(timeout=remaining)
        except TimeoutError as exc:
            raise BridgeTimeout("bridge_request_timeout", timeout=round(self.timeout, 1)) from exc
        try:
            return P.decode(raw)
        except ValueError as exc:
            raise BridgeProtocolError("bridge_bad_message", reason=str(exc)) from exc

    def execute(self, code: str, endpoint: BridgeEndpoint | None = None, *, timeout: float | None = None,
                write: bool = False) -> dict[str, Any]:
        target = self._select(endpoint)
        budget = timeout or (WRITE_TIMEOUT if write else self.timeout)
        deadline = time.monotonic() + budget
        url = f"ws://{target.host}:{target.port}{P.PATH_AGENT}"
        kwargs: dict[str, Any] = {"open_timeout": min(3.0, budget), "close_timeout": 1.0, "max_size": 16 * 1024 * 1024}
        if "proxy" in _WS_KWARGS:
            kwargs["proxy"] = None
        try:
            ws = ws_connect(url, **kwargs)
        except (OSError, TimeoutError) as exc:
            raise BridgeUnavailable("bridge_connect_failed", port=target.port, reason=str(exc)) from exc
        with ws:
            hello = self._recv(ws, deadline)
            if hello.get("type") != P.HANDSHAKE or hello.get("service") != P.SERVICE_ID:
                raise BridgeProtocolError("bridge_unexpected_service", service=str(hello.get("service")))
            request_id = P.new_request_id()
            ws.send(json.dumps(P.execute_message(code, request_id, target.window_id), ensure_ascii=False))
            while True:
                reply = self._recv(ws, deadline)
                if reply.get("id") != request_id:
                    continue
                if reply.get("type") == P.MESSAGE_RESULT:
                    return _normalize_result(reply.get("result"))
                if reply.get("type") == P.MESSAGE_ERROR:
                    message = str(reply.get("error") or "unknown")
                    if any(marker in message for marker in _NO_WINDOW_MARKERS):
                        raise BridgeUnavailable("bridge_eda_window_missing", reason=message)
                    raise BridgeExecutionError("bridge_eda_error", error=message)

    def execute_http(self, code: str, endpoint: BridgeEndpoint | None = None, *,
                     timeout: float | None = None) -> dict[str, Any]:
        target = self._select(endpoint)
        body: dict[str, Any] = {"code": code}
        if target.window_id:
            body["windowId"] = target.window_id
        reply = _http_json(target.host, target.port, P.PATH_EXECUTE, method="POST", body=body,
                           timeout=timeout or self.timeout)
        if reply is None:
            raise BridgeUnavailable("bridge_http_failed", port=target.port)
        if not reply.get("success"):
            message = str(reply.get("error") or "unknown")
            if any(marker in message for marker in _NO_WINDOW_MARKERS):
                raise BridgeUnavailable("bridge_eda_window_missing", reason=message)
            raise BridgeExecutionError("bridge_eda_error", error=message)
        return _normalize_result(reply.get("result"))

    def execute_many(self, codes: list[str], endpoint: BridgeEndpoint | None = None, *,
                     writes: list[bool] | None = None, undo: list[str | None] | None = None,
                     checks: list[Callable[[dict[str, Any]], bool] | None] | None = None) -> ExecuteManyResult:
        """Run steps strictly in order. A failed step stops the sequence and triggers undo of completed writes.

        A write step without an undo snippet is marked irreversible instead of being reported as rolled back.
        """
        writes = writes or [False] * len(codes)
        undo = undo or [None] * len(codes)
        checks = checks or [None] * len(codes)
        result = ExecuteManyResult(ok=True)
        for index, code in enumerate(codes):
            try:
                value = self.execute(code, endpoint, write=writes[index])
                check = checks[index]
                if check is not None and not check(value):
                    raise BridgeExecutionError("bridge_step_check_failed", step=index)
                result.completed.append(StepResult(index, True, value))
            except (BridgeUnavailable, BridgeProtocolError, BridgeTimeout, BridgeExecutionError) as exc:
                result.ok = False
                result.failed = StepResult(index, False, error=exc.to_dict())
                self._rollback(result, endpoint, writes, undo)
                break
        return result

    def _rollback(self, result: ExecuteManyResult, endpoint: BridgeEndpoint | None,
                  writes: list[bool], undo: list[str | None]) -> None:
        for step in reversed(result.completed):
            if not writes[step.index]:
                continue
            snippet = undo[step.index]
            if snippet is None:
                result.irreversible.append(step.index)
                continue
            try:
                self.execute(snippet, endpoint, write=True)
                result.rolled_back.append({"step": step.index, "ok": True})
            except (BridgeUnavailable, BridgeProtocolError, BridgeTimeout, BridgeExecutionError) as exc:
                result.rollback_errors.append({"step": step.index, "error": exc.to_dict()})

    def preflight(self, endpoint: BridgeEndpoint | None = None) -> PreflightResult:
        checks: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        try:
            project_reply = self.execute(P.PROJECT_CODE, endpoint)
        except (BridgeUnavailable, BridgeProtocolError, BridgeTimeout, BridgeExecutionError) as exc:
            return PreflightResult(ok=False, checks=[{"name": "dmt_Project.getCurrentProjectInfo", "ok": False}],
                                   error=exc.to_dict())
        project = project_reply.get("project")
        checks.append({"name": "dmt_Project.getCurrentProjectInfo", "ok": True, "project": project})
        if not project:
            warnings.append(tr("preflight.warning.no_project"))
        version_reply = self.execute(P.VERSION_CODE, endpoint)
        api_version = version_reply.get("apiVersion")
        editor_version = version_reply.get("editorVersion")
        if version_reply.get("apiSource") == "getApiVersion" and api_version:
            supported = P.version_at_least(api_version)
            checks.append({"name": "sys_Environment.getApiVersion", "ok": bool(supported), "value": api_version})
            if not supported:
                return PreflightResult(ok=False, project=project, api_version=api_version,
                                       api_version_supported=False, editor_version=editor_version,
                                       checks=checks, warnings=warnings,
                                       error=tr("preflight.error.version", found=api_version, required="3.2"))
        else:
            supported = None
            checks.append({"name": "sys_Environment.getApiVersion", "ok": None, "value": None})
            warnings.append(tr("preflight.warning.api_version_unverified", editor=str(editor_version or "?")))
        return PreflightResult(ok=True, project=project, api_version=api_version, api_version_supported=supported,
                               write_allowed=supported is True, editor_version=editor_version,
                               checks=checks, warnings=warnings)

    def ping(self, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
        target = self._select(endpoint)
        value = self.execute(P.PING_CODE, target)
        return {"ok": value.get("ok") is True, "endpoint": target.to_dict(), "result": value}
