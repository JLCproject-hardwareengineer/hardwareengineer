"""Local, token-protected IDE server.

The server binds to 127.0.0.1 only, serves the static workbench, and exposes a small JSON API over the same Python
services as the CLI. Every ``/api`` request needs the per-process token (from the page's meta tag and the
``X-HW-Audit-Token`` header); absolute paths and path traversal are refused; audits stay read-only and repairs remain
confirm-gated with a journal.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import secrets
import threading
import time
import traceback
import webbrowser
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import __version__
from ..actions import drc as drc_action
from ..agent.kernel import AgentKernel
from ..audit.service import LoadedSnapshot, load_snapshot, run_loaded_audit
from ..audit.troubleshoot import troubleshoot
from ..bridge.gateway import BridgeClient
from ..catalog import search as catalog_search
from ..design.generator import generate as generate_design
from ..errors import FindingNotFoundError, HwAuditError, ProjectNotFoundError
from ..graph import build_graph
from ..i18n import normalize_lang, tr
from ..knowledge.db import connect as knowledge_connect
from ..knowledge.db import search_components, search_knowledge, stats as knowledge_stats
from ..knowledge.importers import seed_knowledge
from ..llm.client import LLMClient
from ..llm.providers import provider_status
from ..repair.backends import FileRepairBackend, LiveDrcBackend, LiveRepairBackend
from ..repair.executor import apply_repairs
from ..repair.plans import plans_for_finding
from ..tools import ToolContext, registry, run_tool
from ..workspace import detect_project, is_binary, relative_label, resolve_in, tree_entries

STATIC_DIR = Path(__file__).with_name("static")
MAX_BODY_BYTES = 12 * 1024 * 1024
MAX_TEXT_BYTES = 4 * 1024 * 1024
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


@dataclass
class IdeState:
    workspace: Path
    token: str
    bridge: BridgeClient = field(default_factory=BridgeClient)
    llm: LLMClient = field(default_factory=LLMClient)
    lock: threading.RLock = field(default_factory=threading.RLock)
    latest_report: dict[str, Any] | None = None
    latest_loaded: LoadedSnapshot | None = None
    latest_mode: str = "crosscheck"
    logs: list[dict[str, Any]] = field(default_factory=list)
    log_seq: int = 0

    @property
    def journal_path(self) -> Path:
        return self.workspace / ".hw-audit" / "journal.jsonl"

    @property
    def backup_dir(self) -> Path:
        return self.workspace / ".hw-audit" / "backups"

    def log(self, level: str, text: dict[str, str]) -> None:
        self.log_seq += 1
        self.logs.append({"seq": self.log_seq, "time": time.strftime("%H:%M:%S"), "level": level, "text": text})
        if len(self.logs) > 400:
            del self.logs[: len(self.logs) - 400]


def _project_path(state: IdeState, value: str | None) -> Path | None:
    if value not in (None, ""):
        return resolve_in(state.workspace, value)
    return detect_project(state.workspace)


def _relative(state: IdeState, path: Path | None) -> str | None:
    return relative_label(state.workspace, path) if path is not None else None


def _project_name(path: Path | None) -> str | None:
    if path is None:
        return None
    return path.stem if path.is_file() else path.name


def _detect_newline(path: Path) -> str:
    try:
        raw = path.read_bytes()[:8192]
    except OSError:
        return "\n"
    return "\r\n" if b"\r\n" in raw else "\n"


class IdeHandler(BaseHTTPRequestHandler):
    server_version = f"hw-audit/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # -- plumbing -------------------------------------------------------------------------------------------------
    @property
    def state(self) -> IdeState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003 - stdlib signature
        return

    def _security_headers(self, *, html_page: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if html_page:
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
                             "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    def _send(self, status: int, body: bytes, content_type: str, *, html_page: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._security_headers(html_page=html_page)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, CONTENT_TYPES[".json"])

    def _error(self, status: int, code: str, key: str, **params: Any) -> None:
        self._json(status, {"error": {"code": code, "key": key, "message": tr(key, **params)}})

    def _auth(self) -> bool:
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlparse(origin)
            host = self.headers.get("Host") or ""
            if parsed.netloc != host:
                self._error(HTTPStatus.FORBIDDEN, "origin_forbidden", "error.origin_forbidden")
                return False
        supplied = self.headers.get("X-HW-Audit-Token") or ""
        if not secrets.compare_digest(supplied, self.state.token):
            self._error(HTTPStatus.UNAUTHORIZED, "unauthorized", "error.unauthorized")
            return False
        return True

    def _body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "bad_length", "error.bad_request", reason="invalid Content-Length")
            return None
        if length < 0 or length > MAX_BODY_BYTES:
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body_too_large", "error.body_too_large",
                        limit=MAX_BODY_BYTES)
            return None
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, "bad_json", "error.bad_request", reason=str(exc)[:160])
            return None
        if not isinstance(value, dict):
            self._error(HTTPStatus.BAD_REQUEST, "bad_json", "error.bad_request", reason="body must be an object")
            return None
        return value

    def _handle(self, action: Any) -> None:
        try:
            action()
        except HwAuditError as exc:
            payload = exc.to_dict()
            status = HTTPStatus.NOT_FOUND if isinstance(exc, (ProjectNotFoundError, FindingNotFoundError)) else (
                HTTPStatus.BAD_GATEWAY if exc.exit_code == 3 else HTTPStatus.BAD_REQUEST)
            self._json(status, {"error": payload})
            self.state.log("error", payload["message"])
        except (FileNotFoundError, NotADirectoryError) as exc:
            self._error(HTTPStatus.NOT_FOUND, "file_missing", "error.file_missing", path=str(exc)[:200])
        except Exception as exc:  # noqa: BLE001 - never leak a traceback to the browser
            traceback.print_exc()
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "internal", "error.internal", reason=str(exc)[:200])

    # -- HTTP verbs -----------------------------------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - stdlib signature
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            if not self._auth():
                return
            self._handle(lambda: self._api_get(parsed.path, parse_qs(parsed.query)))
            return
        self._static(parsed.path)

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        if not self._auth():
            return
        self._handle(lambda: self._api_put(parsed.path))

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        if not self._auth():
            return
        self._handle(lambda: self._api_post(parsed.path))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._error(HTTPStatus.METHOD_NOT_ALLOWED, "method_not_allowed", "error.method_not_allowed")

    # -- static ---------------------------------------------------------------------------------------------------
    def _static(self, path: str) -> None:
        name = "index.html" if path in ("", "/", "/index.html") else path.lstrip("/")
        if name not in ("index.html", "app.css", "app.js"):
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        target = STATIC_DIR / name
        if not target.is_file():
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        raw = target.read_bytes()
        if name == "index.html":
            raw = raw.replace(b"__TOKEN__", self.state.token.encode("utf-8"))
        content_type = CONTENT_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        self._send(HTTPStatus.OK, raw, content_type, html_page=name == "index.html")

    # -- API: GET -------------------------------------------------------------------------------------------------
    def _api_get(self, path: str, query: dict[str, list[str]]) -> None:
        state = self.state
        if path == "/api/status":
            project = detect_project(state.workspace)
            bridge = state.bridge.status()
            providers = provider_status()
            payload = {
                "version": __version__,
                "workspace": str(state.workspace),
                "project": {"detected": project is not None, "name": _project_name(project),
                            "path": _relative(state, project)},
                "bridge": bridge,
                "llm": {"configured": any(row.get("configured") for row in providers), "providers": providers},
                "audit": {"readOnly": True, "sources": ["auto", "file", "live"], "modes": ["scan", "crosscheck"]},
            }
            self._json(HTTPStatus.OK, payload)
            return
        if path == "/api/tree":
            rel = (query.get("path") or [""])[0]
            entries = tree_entries(state.workspace, rel)
            self._json(HTTPStatus.OK, {"entries": entries})
            return
        if path == "/api/file":
            rel = (query.get("path") or [""])[0]
            target = resolve_in(state.workspace, rel)
            if not target.is_file():
                self._error(HTTPStatus.NOT_FOUND, "file_missing", "error.file_missing", path=rel)
                return
            size = target.stat().st_size
            if size > MAX_TEXT_BYTES:
                self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "file_too_large", "error.file_too_large",
                            path=rel, limit=MAX_TEXT_BYTES)
                return
            raw = target.read_bytes()
            binary = is_binary(raw)
            self._json(HTTPStatus.OK, {"path": rel, "size": size, "binary": binary,
                                       "text": "" if binary else raw.decode("utf-8-sig", errors="replace"),
                                       "sha256": hashlib.sha256(raw).hexdigest()})
            return
        if path == "/api/report/latest":
            self._json(HTTPStatus.OK, {"report": state.latest_report, "mode": state.latest_mode,
                                       "source": state.latest_loaded.used if state.latest_loaded else None})
            return
        if path == "/api/graph":
            rel = (query.get("project") or [""])[0]
            source = (query.get("source") or ["auto"])[0]
            project = _project_path(state, rel)
            loaded = load_snapshot(project=project, source=source, bridge=state.bridge)
            graph = build_graph(loaded.snapshot)
            graph["source"] = {"requested": loaded.requested, "used": loaded.used,
                               "fallbackReason": loaded.fallback_reason}
            self._json(HTTPStatus.OK, graph)
            return
        if path == "/api/tools":
            self._json(HTTPStatus.OK, {"tools": [tool.to_dict() for tool in registry()]})
            return
        if path == "/api/knowledge/stats":
            conn = knowledge_connect(workspace=state.workspace)
            try:
                if not knowledge_stats(conn)["documents"]:
                    seed_knowledge(conn)
                self._json(HTTPStatus.OK, knowledge_stats(conn))
            finally:
                conn.close()
            return
        if path == "/api/knowledge/search":
            search_query = (query.get("q") or [""])[0]
            kind = (query.get("kind") or ["all"])[0]
            limit = max(1, min(int((query.get("limit") or ["10"])[0]), 100))
            conn = knowledge_connect(workspace=state.workspace)
            try:
                if not knowledge_stats(conn)["documents"]:
                    seed_knowledge(conn)
                payload: dict[str, Any] = {"query": search_query, "kind": kind}
                if kind in ("all", "components"):
                    payload["components"] = search_components(conn, search_query, limit=limit)
                if kind in ("all", "knowledge"):
                    payload["knowledge"] = search_knowledge(conn, search_query, limit=limit)
                payload["stats"] = knowledge_stats(conn)
                self._json(HTTPStatus.OK, payload)
            finally:
                conn.close()
            return
        if path == "/api/bridge/status":
            value = state.bridge.status()
            state.log("info" if value.get("available") else "warn", value.get("hint") or tr("bridge.not_available"))
            self._json(HTTPStatus.OK, value)
            return
        if path == "/api/logs":
            self._json(HTTPStatus.OK, {"entries": state.logs[-250:]})
            return
        self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")

    # -- API: PUT -------------------------------------------------------------------------------------------------
    def _api_put(self, path: str) -> None:
        if path != "/api/file":
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        body = self._body()
        if body is None:
            return
        rel = str(body.get("path") or "")
        text = body.get("text")
        if not rel or not isinstance(text, str):
            self._error(HTTPStatus.BAD_REQUEST, "bad_request", "error.bad_request", reason="path and text are required")
            return
        encoded = text.encode("utf-8")
        if len(encoded) > MAX_TEXT_BYTES:
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "file_too_large", "error.file_too_large",
                        path=rel, limit=MAX_TEXT_BYTES)
            return
        target = resolve_in(self.state.workspace, rel)
        if target.is_dir():
            self._error(HTTPStatus.BAD_REQUEST, "is_directory", "error.is_directory", path=rel)
            return
        expected = body.get("expectedSha256")
        if expected:
            if not target.exists():
                self._error(HTTPStatus.CONFLICT, "conflict", "error.file_conflict", path=rel)
                return
            current = hashlib.sha256(target.read_bytes()).hexdigest()
            if current != expected:
                self._error(HTTPStatus.CONFLICT, "conflict", "error.file_conflict", path=rel)
                return
        newline = _detect_newline(target) if target.exists() else "\n"
        payload = text if "\r\n" in text or newline == "\n" else text.replace("\n", "\r\n")
        backup = ""
        if target.exists():
            digest = hashlib.sha256(target.read_bytes()).hexdigest()[:8]
            backup_path = self.state.backup_dir / f"{target.name}.{time.strftime('%Y%m%d-%H%M%S')}.{digest}.bak"
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_bytes(target.read_bytes())
            backup = str(backup_path.relative_to(self.state.workspace)).replace("\\", "/")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp-hwaudit")
        tmp.write_text(payload, encoding="utf-8", newline="")
        tmp.replace(target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        self.state.log("info", tr("ide.file_saved", path=rel, backup=backup or "-"))
        self._json(HTTPStatus.OK, {"path": rel, "sha256": digest, "backup": backup})

    # -- API: POST ------------------------------------------------------------------------------------------------
    def _api_post(self, path: str) -> None:
        handlers = {
            "/api/audit": self._audit,
            "/api/tools/run": self._tools_run,
            "/api/agent/chat": self._chat,
            "/api/design": self._design,
            "/api/troubleshoot": self._troubleshoot,
            "/api/drc": self._drc,
            "/api/repair/plan": self._repair_plan,
            "/api/repair/apply": self._repair_apply,
            "/api/bridge/ping": self._bridge_ping,
            "/api/catalog/search": self._catalog,
        }
        handler = handlers.get(path)
        if handler is None:
            self._error(HTTPStatus.NOT_FOUND, "not_found", "error.not_found")
            return
        body = self._body()
        if body is None:
            return
        handler(body)

    def _ctx(self, *, project: str | None = None) -> ToolContext:
        return ToolContext(workspace=self.state.workspace, project=project, source="auto",
                           bridge=self.state.bridge, llm=self.state.llm)

    def _audit(self, body: dict[str, Any]) -> None:
        mode = str(body.get("mode") or "crosscheck")
        source = str(body.get("source") or "auto")
        lang = str(body.get("lang") or "en")
        rel = body.get("project")
        project = _project_path(self.state, str(rel) if rel not in (None, "") else None)
        bom = body.get("bom")
        bom_path = resolve_in(self.state.workspace, str(bom)) if bom not in (None, "") else None
        report, loaded = run_loaded_audit(mode=mode, project=project, bom=bom_path, source=source,
                                          bridge=self.state.bridge, explain=bool(body.get("explain")),
                                          llm=self.state.llm, lang=lang)
        with self.state.lock:
            self.state.latest_report = report
            self.state.latest_loaded = loaded
            self.state.latest_mode = mode
        self.state.log("info" if report["summary"]["errors"] == 0 else "warn",
                       tr("ide.audit_done", mode=mode, source=loaded.used, findings=report["summary"]["findings"]))
        self._json(HTTPStatus.OK, {"report": report, "source": {"requested": loaded.requested,
                                                               "used": loaded.used,
                                                               "fallbackReason": loaded.fallback_reason}})

    def _tools_run(self, body: dict[str, Any]) -> None:
        name = str(body.get("name") or "")
        args = body.get("args") if isinstance(body.get("args"), dict) else {}
        confirm = bool(body.get("confirm"))
        project = _relative(self.state, detect_project(self.state.workspace))
        result = run_tool(name, dict(args), self._ctx(project=project), confirm=confirm)
        level = "info" if result.get("ok") else ("warn" if result.get("status") == "pending_confirmation" else "error")
        self.state.log(level, result.get("message") or tr("ide.tool_ran", name=name, status=result.get("status")))
        self._json(HTTPStatus.OK, result)

    def _chat(self, body: dict[str, Any]) -> None:
        message = str(body.get("message") or "").strip()
        if not message:
            self._error(HTTPStatus.BAD_REQUEST, "bad_request", "error.bad_request", reason="message is required")
            return
        lang = str(body.get("lang") or "en")
        rel = body.get("project")
        project = _relative(self.state, _project_path(self.state, str(rel) if rel not in (None, "") else None))
        history = body.get("history") if isinstance(body.get("history"), list) else None
        ctx = self._ctx(project=project)
        ctx.source = str(body.get("source") or "auto")
        with self.state.lock:
            report = self.state.latest_report
        result = AgentKernel(ctx).run(message, history=history, lang=lang, report=report)
        self.state.log("info", tr("ide.chat_done", lang=normalize_lang(lang)))
        self._json(HTTPStatus.OK, result)

    def _design(self, body: dict[str, Any]) -> None:
        text = str(body.get("text") or "").strip()
        if not text:
            self._error(HTTPStatus.BAD_REQUEST, "bad_request", "error.bad_request",
                        reason="text is required")
            return
        plan = generate_design(text, workspace=self.state.workspace)
        summary = plan.get("summary") or {}
        self.state.log("info", tr("ide.design_done", blocks=summary.get("blocks", 0),
                                  candidates=summary.get("bomCandidates", 0)))
        self._json(HTTPStatus.OK, plan)

    def _troubleshoot(self, body: dict[str, Any]) -> None:
        rel = body.get("project")
        project = _project_path(self.state, str(rel) if rel not in (None, "") else None)
        bom = body.get("bom")
        bom_path = resolve_in(self.state.workspace, str(bom)) if bom not in (None, "") else None
        source = str(body.get("source") or "auto")
        lang = str(body.get("lang") or "en")
        report, loaded = run_loaded_audit(mode="crosscheck", project=project, bom=bom_path, source=source,
                                          bridge=self.state.bridge, lang=lang)
        with self.state.lock:
            self.state.latest_report = report
            self.state.latest_loaded = loaded
            self.state.latest_mode = "crosscheck"
        drc = None
        if body.get("drc"):
            try:
                drc = drc_action.inspect_drc(self.state.bridge)
            except HwAuditError as exc:
                drc = {"ok": False, "verdict": "unavailable", "error": exc.to_dict()}
        value = troubleshoot(loaded, lang=lang, limit=int(body.get("limit") or 12),
                             knowledge_db=self.state.workspace, drc=drc)
        self.state.log("info" if not value["summary"]["errors"] else "warn",
                       tr("ide.troubleshoot_done", errors=value["summary"]["errors"],
                          warnings=value["summary"]["warnings"]))
        self._json(HTTPStatus.OK, value)

    def _drc(self, body: dict[str, Any]) -> None:
        from ..audit.live import probe_capabilities

        probe = probe_capabilities(self.state.bridge)
        checks = probe.get("checks") or {}
        if not checks.get("pcb_Drc.checkDetailed"):
            raise HwAuditError("action.unsupported", methods="pcb_Drc.checkDetailed")
        result = drc_action.inspect_drc(self.state.bridge)
        payload: dict[str, Any] = {"ok": result["ok"], "drc": result}
        if body.get("repair"):
            rules = drc_action.read_rule_config(self.state.bridge) if checks.get(
                "pcb_Drc.getCurrentRuleConfiguration") else {}
            extracted = drc_action.extract_track_minima(rules)
            ids = drc_action.collect_line_ids(result["violations"])
            lines = drc_action.read_lines(self.state.bridge, ids) if ids else {}
            plan = drc_action.build_drc_plan(result["violations"], lines, extracted["minima"],
                                             extracted["verified"])
            payload["rules"] = extracted
            payload["plan"] = drc_action.plan_to_dict(plan)
            confirm = bool(body.get("confirm"))
            if confirm:
                missing = [name for name in ("pcb_PrimitiveLine.get", "pcb_PrimitiveLine.modify")
                           if not checks.get(name)]
                if missing:
                    raise HwAuditError("action.unsupported", methods=", ".join(missing))
                targets = {action.target.get("global_index") for action in plan["actions"]}

                def revalidate() -> tuple[bool, dict[str, Any]]:
                    fresh = drc_action.inspect_drc(self.state.bridge)
                    if fresh["verdict"] == "incomplete":
                        return False, {"incomplete": True, "state": fresh["state"],
                                       "remaining": len(fresh["violations"])}
                    remaining = {item.get("global_index") for item in fresh["violations"]} & targets
                    return not remaining, {"targetRemoved": not remaining, "state": fresh["verdict"],
                                           "remaining": len(fresh["violations"])}

                applied = apply_repairs(plan["actions"], LiveDrcBackend(self.state.bridge), confirm=True,
                                        journal_path=self.state.journal_path, revalidate=revalidate)
                payload["repair"] = applied.to_dict()
                payload["ok"] = applied.ok
            else:
                dry = apply_repairs(plan["actions"], None, confirm=False)  # type: ignore[arg-type]
                payload["repair"] = dry.to_dict()
        self.state.log("info" if payload.get("ok") else "warn",
                       tr("ide.drc_done", verdict=result.get("verdict")))
        self._json(HTTPStatus.OK, payload)

    def _finding(self, finding_id: str) -> dict[str, Any]:
        with self.state.lock:
            report = self.state.latest_report
        if not report:
            raise FindingNotFoundError("error.finding_not_found", id=finding_id)
        for finding in report.get("findings") or []:
            if finding.get("id") == finding_id:
                return finding
        raise FindingNotFoundError("error.finding_not_found", id=finding_id)

    def _repair_channel(self, body: dict[str, Any]) -> str:
        requested = body.get("channel")
        if requested in ("file", "live"):
            return str(requested)
        loaded = self.state.latest_loaded
        return "live" if loaded is not None and loaded.used == "live" else "file"

    def _repair_plan(self, body: dict[str, Any]) -> None:
        finding_id = str(body.get("findingId") or "")
        finding = self._finding(finding_id)
        channel = self._repair_channel(body)
        option = body.get("option")
        actions = plans_for_finding(finding, str(option) if option not in (None, "") else None, channel)
        self.state.log("info", tr("ide.repair_planned", id=finding_id, count=len(actions)))
        self._json(HTTPStatus.OK, {"findingId": finding_id, "channel": channel,
                                   "actions": [action.to_dict() for action in actions]})

    def _backend(self, channel: str) -> Any:
        if channel == "live":
            return LiveRepairBackend(self.state.bridge, None)
        loaded = self.state.latest_loaded
        project = loaded.project_path if loaded and loaded.project_path else None
        if not project:
            project_path = detect_project(self.state.workspace)
            project = str(project_path) if project_path else None
        if not project:
            raise ProjectNotFoundError("project_none_detected", path=str(self.state.workspace))
        bom = loaded.bom_path if loaded else None
        return FileRepairBackend(project, bom, backup_dir=self.state.backup_dir)

    def _repair_apply(self, body: dict[str, Any]) -> None:
        finding_id = str(body.get("findingId") or "")
        finding = self._finding(finding_id)
        channel = self._repair_channel(body)
        option = body.get("option")
        actions = plans_for_finding(finding, str(option) if option not in (None, "") else None, channel)
        confirm = bool(body.get("confirm"))
        backend = self._backend(channel) if confirm else None

        def revalidate() -> tuple[bool, dict[str, Any]]:
            loaded = self.state.latest_loaded
            if loaded is None:
                return False, {"reason": "no snapshot to revalidate"}
            if loaded.used == "live":
                project, source, bom = None, "live", None
            else:
                project = loaded.project_path
                source = "file"
                bom = loaded.bom_path
            report, fresh = run_loaded_audit(mode=self.state.latest_mode, project=project, bom=bom,
                                              source=source, bridge=self.state.bridge)
            remaining = [item for item in report.get("findings") or [] if item.get("id") == finding_id]
            if not remaining:
                with self.state.lock:
                    self.state.latest_report = report
                    self.state.latest_loaded = fresh
            return not remaining, {"findingRemoved": not remaining,
                                   "remaining": len(report.get("findings") or []),
                                   "source": fresh.used}

        with self.state.lock:
            if not confirm:
                result = apply_repairs(actions, backend, confirm=False, journal_path=self.state.journal_path)
            else:
                if backend is None:
                    raise HwAuditError("repair.rejected")
                result = apply_repairs(actions, backend, confirm=True, journal_path=self.state.journal_path,
                                       revalidate=revalidate)
        payload = result.to_dict()
        payload["findingId"] = finding_id
        payload["channel"] = channel
        self.state.log("info" if payload.get("ok") else "error",
                       payload.get("message") or tr("repair.result.failed"))
        self._json(HTTPStatus.OK, payload)

    def _bridge_ping(self, body: dict[str, Any]) -> None:
        try:
            value = self.state.bridge.ping()
        except HwAuditError as exc:
            payload = exc.to_dict()
            self.state.log("warn", payload["message"])
            self._json(HTTPStatus.OK, {"ok": False, "endpoint": None, "message": payload["message"],
                                       "error": payload})
            return
        self.state.log("info", tr("bridge.ping_ok"))
        self._json(HTTPStatus.OK, {"ok": bool(value.get("ok")), "endpoint": value.get("endpoint"),
                                   "result": value.get("result"), "message": tr("bridge.ping_ok")})

    def _catalog(self, body: dict[str, Any]) -> None:
        client = None
        try:
            if self.state.bridge.status().get("available"):
                client = self.state.bridge
        except HwAuditError:
            client = None
        value = catalog_search(client, None, keyword=str(body.get("keyword") or ""),
                               package=str(body.get("package") or ""), in_stock=bool(body.get("inStock")))
        self.state.log("info" if value.get("status") == "ok" else "warn", value.get("message") or tr("catalog.no_result",
                                                                                                    keyword="*"))
        self._json(HTTPStatus.OK, value)


class IdeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], state: IdeState) -> None:
        self.state = state
        super().__init__(address, IdeHandler)


def create_server(workspace: str | Path = ".", *, host: str = "127.0.0.1", port: int = 0,
                  token: str | None = None, bridge: BridgeClient | None = None,
                  llm: LLMClient | None = None) -> IdeServer:
    root = Path(workspace).expanduser().resolve()
    if not root.is_dir():
        raise ProjectNotFoundError("project_path_missing", path=str(workspace))
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise HwAuditError("error.host_forbidden", host=host)
    state = IdeState(workspace=root, token=token or secrets.token_urlsafe(24),
                     bridge=bridge or BridgeClient(), llm=llm or LLMClient())
    return IdeServer((host, port), state)


def serve(workspace: str | Path = ".", *, host: str = "127.0.0.1", port: int = 0,
          token: str | None = None, open_browser: bool = False) -> IdeServer:
    server = create_server(workspace, host=host, port=port, token=token)
    bound_host, bound_port = server.server_address[:2]
    display_host = "127.0.0.1" if bound_host in ("0.0.0.0", "::") else str(bound_host)
    url = f"http://{display_host}:{bound_port}/"
    print(f"hw-audit IDE: {url}")
    print(f"workspace: {server.state.workspace}")
    print(f"token: {server.state.token}")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return server
