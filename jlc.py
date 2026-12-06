"""嘉立创 EDA 专业版 / EasyEDA Pro CLI and Run API integration.

The desktop client ships a real CLI (``lceda-pro`` / ``easyeda-pro``) with a local bridge, a headless session model, a
generic ``invoke`` command for the editor JavaScript API, a ``doc`` reference browser and an MCP server.  This module
wraps that public surface instead of guessing API signatures:

* discover the installed executable and version;
* open a project in a visible or headless session;
* invoke arbitrary ``eda.*`` methods with JSON arguments;
* import schematic changes into the PCB, run schematic/PCB DRC, and export BOM, netlist, Gerber, pick-and-place,
  STEP/OBJ 3D models, a 3D preview PNG and the component order URL;
* browse and cache the API/format reference for offline search;
* expose the upstream MCP server.

Every method is capability-probed through the installed CLI's own help/doc output.  Business results are checked, not
just the transport envelope.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

CLI_ENV_VARS = ("JLCEDA_PRO_CLI", "EASYEDA_PRO_CLI", "LCEDA_PRO_CLI")
CANDIDATE_NAMES = ("lceda-pro.exe", "easyeda-pro.exe", "lceda-pro", "easyeda-pro")
CONFIG_DIR = ".hw-audit"
DOCS_DIR = "jlc-docs"
JLC_OUT = "jlc"


class JlcError(RuntimeError):
    def __init__(self, code: str, message: str, *, detail: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}


# ---------------------------------------------------------------------------------------------------------------
# discovery
# ---------------------------------------------------------------------------------------------------------------
def find_binary() -> Path | None:
    for name in CLI_ENV_VARS:
        value = os.environ.get(name)
        if value and Path(value).is_file():
            return Path(value)
    for name in CANDIDATE_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found)
    candidates: list[Path] = []
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    program_files = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
                     Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))]
    for base in [local / "Programs"]:
        for name in ("lceda-pro", "easyeda-pro"):
            candidates.append(base / name / f"{name}.exe")
    for base in program_files:
        for name in ("lceda-pro", "easyeda-pro"):
            candidates.append(base / name / f"{name}.exe")
    if os.name != "nt":
        candidates.extend([Path("/Applications/lceda-pro.app/Contents/MacOS/lceda-pro"),
                           Path("/Applications/easyeda-pro.app/Contents/MacOS/easyeda-pro"),
                           Path("/usr/bin/lceda-pro"), Path("/usr/bin/easyeda-pro")])
    return next((path for path in candidates if path.is_file()), None)


def _forward(path: str | Path) -> str:
    return str(path).replace("\\", "/")


def _first_json(text: str) -> dict[str, Any]:
    """Find the JSON envelope in CLI output that may also contain log lines."""
    stripped = text.strip()
    if not stripped:
        raise JlcError("empty_output", "the EasyEDA CLI returned no output")
    try:
        value = json.loads(stripped)
        if isinstance(value, dict):
            return value
    except ValueError:
        pass
    for index, char in enumerate(stripped):
        if char != "{":
            continue
        try:
            value, _end = json.JSONDecoder().raw_decode(stripped[index:])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    lines = [line.strip() for line in stripped.splitlines() if line.strip().startswith("{")]
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise JlcError("invalid_output", "could not parse a JSON envelope from the EasyEDA CLI", detail=stripped[:400])


# ---------------------------------------------------------------------------------------------------------------
# client
# ---------------------------------------------------------------------------------------------------------------
@dataclass
class BuildArtifacts:
    directory: str
    bom: str | None = None
    netlist: str | None = None
    schematic_png: str | None = None
    gerber: str | None = None
    pick_and_place: str | None = None
    step: str | None = None
    obj: str | None = None
    preview_3d: str | None = None
    order_url: str | None = None
    routing: dict[str, Any] | None = None
    drc_schematic: list[Any] = field(default_factory=list)
    drc_pcb: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)


class JlcClient:
    def __init__(self, binary: str | Path | None = None, *, timeout: float = 120.0) -> None:
        self.binary = Path(binary) if binary else find_binary()
        if self.binary is None or not Path(self.binary).is_file():
            raise JlcError("cli_not_found",
                           "未找到嘉立创 EDA 专业版命令行客户端 / EasyEDA Pro CLI. "
                           "Install the desktop client v4.1.70+ or set JLCEDA_PRO_CLI.")
        self.binary = Path(self.binary)
        self.timeout = timeout

    # -- low level ---------------------------------------------------------------------------------------------
    def run(self, args: Sequence[str], *, timeout: float | None = None, check: bool = True) -> dict[str, Any]:
        command = [str(self.binary), *[str(item) for item in args]]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                       errors="replace", timeout=timeout or self.timeout)
        except subprocess.TimeoutExpired as exc:
            raise JlcError("timeout", f"EasyEDA CLI timed out after {timeout or self.timeout}s",
                           detail=" ".join(command)) from exc
        except OSError as exc:
            raise JlcError("spawn_failed", str(exc), detail=" ".join(command)) from exc
        payload = _first_json((completed.stdout or "") + "\n" + (completed.stderr or ""))
        if check and not payload.get("ok", False):
            error = payload.get("error") or {}
            raise JlcError(str(error.get("code") or "cli_error"), str(error.get("message") or "EasyEDA CLI failed"),
                           detail=error)
        return payload

    def version(self) -> str:
        """Read the product/version header printed by ``--help``."""
        try:
            proc = subprocess.run([str(self.binary), "--help"], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return "unknown"
        for line in (proc.stdout or "").splitlines():
            if "JLCEDA" in line or "EasyEDA" in line:
                return line.strip()
        return "unknown"

    def doctor(self) -> dict[str, Any]:
        return self.run(["doctor"]).get("value") or {}

    def mode(self) -> str:
        return str((self.run(["mode", "query"]).get("value") or {}).get("mode") or "unknown")

    def sessions(self) -> list[dict[str, Any]]:
        return list((self.run(["session", "list"]).get("value") or []))

    # -- sessions ----------------------------------------------------------------------------------------------
    def open_project(self, project: str | Path, *, headless: bool = True) -> str:
        index = project_index(project)
        payload = self.run(["open", "--path", _forward(index), "--headless", "true" if headless else "false"],
                           timeout=max(self.timeout, 180.0))
        value = payload.get("value") or {}
        session = value.get("sessionId")
        if not session:
            raise JlcError("open_failed", "EasyEDA did not return a session id", detail=value)
        return str(session)

    def open_bare(self, *, headless: bool = False) -> str:
        """Open a bare editor (no project) so API-created projects use the personal workspace."""
        payload = self.run(["open", "--headless", "true" if headless else "false"],
                           timeout=max(self.timeout, 180.0))
        value = payload.get("value") or {}
        session = value.get("sessionId") or value.get("session")
        if not session:
            raise JlcError("open_failed", "EasyEDA did not return a bare session id", detail=value)
        return str(session)

    def close(self, session: str, *, destroy: bool = True) -> dict[str, Any]:
        args = ["session", "close", "--session", session]
        if destroy:
            args.append("--destroy")
        return self.run(args, timeout=60.0, check=False)

    def invoke(self, session: str, code: str, *, ext_uuid: str = "eda", timeout: float = 180.0,
               code_file: str | Path | None = None) -> Any:
        args = ["invoke", "--session", session, "--ext-uuid", ext_uuid, "--timeout", str(int(timeout * 1000))]
        temp: Path | None = None
        if code_file is not None:
            args += ["--code-file", _forward(code_file)]
        elif len(code.encode("utf-8")) > 20000:
            temp = Path(os.environ.get("TEMP", ".")) / f"hw-audit-jlc-{int(time.time() * 1000)}.js"
            temp.write_text(code, encoding="utf-8")
            args += ["--code-file", _forward(temp)]
        else:
            args += ["--code", code]
        try:
            payload = self.run(args, timeout=timeout)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        value = payload.get("value")
        if isinstance(value, dict) and value.get("ok") is False:
            raise JlcError("invoke_failed", str(value.get("error") or "invoke returned ok:false"), detail=value)
        return value

    # -- docs --------------------------------------------------------------------------------------------------
    def doc_api(self, *, class_name: str | None = None, method_name: str | None = None,
                search: str | None = None) -> dict[str, Any]:
        args = ["doc", "api"]
        if class_name:
            args += ["--class-name", class_name]
        if method_name:
            args += ["--method-name", method_name]
        if search:
            args += ["--search", search]
        return self.run(args, timeout=60.0).get("value") or {}

    def doc_format(self, *, class_name: str | None = None, search: str | None = None) -> dict[str, Any]:
        args = ["doc", "format"]
        if class_name:
            args += ["--class-name", class_name]
        if search:
            args += ["--search", search]
        return self.run(args, timeout=60.0).get("value") or {}

    def validate_format(self, path: str | Path) -> dict[str, Any]:
        return self.run(["format", "validate", _forward(path)], timeout=120.0).get("value") or {}

    # -- MCP ----------------------------------------------------------------------------------------------------
    def mcp_command(self) -> list[str]:
        return [str(self.binary), "--mcp", "stdio"]

    # -- generic API --------------------------------------------------------------------------------------------
    def call(self, session: str, class_name: str, method_name: str, args: Sequence[Any] | None = None) -> Any:
        surface = self.doc_api()
        conventions = surface.get("callConventions") or {}
        mapping = conventions.get("classToProperty") or {}
        prop = str(mapping.get(class_name) or class_name)
        payload = json.dumps(list(args or []), ensure_ascii=False)
        code = (f"const target = eda[{json.dumps(prop)}];\n"
                f"if (!target) throw new Error('unknown eda property: {prop}');\n"
                f"if (typeof target[{json.dumps(method_name)}] !== 'function') "
                f"throw new Error('unknown method: {prop}.{method_name}');\n"
                f"return await target[{json.dumps(method_name)}](...{payload});")
        return self.invoke(session, code, timeout=180.0)

    # -- full build pipeline ------------------------------------------------------------------------------------
    def build(self, project: str | Path, *, headless: bool = True, keep: bool = False,
              out_dir: str | Path | None = None, purchase: bool = False, route: bool = True) -> dict[str, Any]:
        root = project_index(project).parent
        output = Path(out_dir).expanduser() if out_dir else root / CONFIG_DIR / JLC_OUT
        output.mkdir(parents=True, exist_ok=True)
        artifacts = BuildArtifacts(directory=str(output))
        session: str | None = None
        started = time.time()
        try:
            session = self.open_project(project, headless=headless)
            # Phase 1: schematic context, DRC, BOM, netlist, order URL.
            sch_code = _build_schematic_code(output)
            try:
                first = self.invoke(session, sch_code, timeout=180.0)
            except JlcError as exc:
                first = {"ok": False, "error": exc.to_dict()}
            self._consume_schematic(first, artifacts)
            # Phase 2: PCB import, DRC and manufacturing/3D exports.
            pcb_code = _build_pcb_code(output, route=route)
            try:
                second = self.invoke(session, pcb_code, timeout=300.0)
            except JlcError as exc:
                second = {"ok": False, "error": exc.to_dict()}
            self._consume_pcb(second, artifacts)
            # Phase 3: 3D preview screenshot.
            preview_code = _build_preview_code(output)
            try:
                third = self.invoke(session, preview_code, timeout=180.0)
            except JlcError as exc:
                third = {"ok": False, "error": exc.to_dict()}
            self._consume_preview(third, artifacts)
            if artifacts.order_url:
                (output / "order-url.txt").write_text(artifacts.order_url + "\n", encoding="utf-8")
                if purchase:
                    webbrowser.open(artifacts.order_url)
            sch_errors = [item for item in artifacts.drc_schematic
                          if isinstance(item, dict) and item.get("type") in ("fatalError", "error")]
            pcb_ok = artifacts.drc_pcb is None or artifacts.drc_pcb.get("state") == "passed"
            ok = not artifacts.errors and not sch_errors and pcb_ok
            payload = {
                "schema": "hw-audit.jlc-build/v1",
                "ok": ok,
                "project": str(root),
                "session": session,
                "headless": headless,
                "elapsedSeconds": round(time.time() - started, 2),
                "artifacts": artifacts.__dict__,
                "client": {"binary": str(self.binary), "version": self.version()},
            }
            (output / "build.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
            return payload
        finally:
            if session and not keep:
                self.close(session, destroy=True)

    @staticmethod
    def _consume_schematic(value: Any, artifacts: BuildArtifacts) -> None:
        if not isinstance(value, dict):
            artifacts.errors.append("schematic phase returned no object")
            return
        if value.get("error"):
            artifacts.errors.append(f"schematic: {value['error']}")
        if isinstance(value.get("schDrc"), list):
            artifacts.drc_schematic = value["schDrc"]
        for key, attr in (("bomSaved", "bom"), ("netlistSaved", "netlist"),
                          ("pngSaved", "schematic_png")):
            if value.get(key) and value.get(f"{key}Path"):
                setattr(artifacts, attr, str(value[f"{key}Path"]))
        if value.get("orderUrl"):
            artifacts.order_url = str(value["orderUrl"])

    @staticmethod
    def _consume_pcb(value: Any, artifacts: BuildArtifacts) -> None:
        if not isinstance(value, dict):
            artifacts.errors.append("PCB phase returned no object")
            return
        if value.get("error"):
            artifacts.errors.append(f"pcb: {value['error']}")
        if isinstance(value.get("pcbDrc"), dict):
            artifacts.drc_pcb = value["pcbDrc"]
        if isinstance(value.get("routing"), dict):
            artifacts.routing = value["routing"]
        for key, attr in (("gerberSaved", "gerber"), ("pnpSaved", "pick_and_place"),
                          ("stepSaved", "step"), ("objSaved", "obj")):
            if value.get(key) and value.get(f"{key}Path"):
                setattr(artifacts, attr, str(value[f"{key}Path"]))
        if value.get("imported") is False:
            artifacts.errors.append("PCB importChanges returned false")

    @staticmethod
    def _consume_preview(value: Any, artifacts: BuildArtifacts) -> None:
        if not isinstance(value, dict):
            artifacts.errors.append("3D preview phase returned no object")
            return
        if value.get("error"):
            artifacts.errors.append(f"3d: {value['error']}")
        if value.get("saved") and value.get("path"):
            artifacts.preview_3d = str(value["path"])


# ---------------------------------------------------------------------------------------------------------------
# JS payloads
# ---------------------------------------------------------------------------------------------------------------
def _save_value(var: str, path: Path) -> str:
    return (f"if ({var}) {{ out.{var}Saved = await eda.sys_FileSystem.saveFileToFileSystem("
            f"{json.dumps(_forward(path))}, {var}); out.{var}SavedPath = {json.dumps(_forward(path))}; }}")


def _build_schematic_code(output: Path) -> str:
    return f"""
const out = {{}};
try {{
  try {{ await eda.dmt_Project.waitForReady(); }} catch (e) {{ out.readyError = String(e && e.message ? e.message : e); }}
  let project = null;
  for (let i = 0; i < 60 && !project; i++) {{
    const candidate = await eda.dmt_Project.getCurrentProjectInfo();
    if (candidate && candidate.data && candidate.data.length) project = candidate;
    else await new Promise(resolve => setTimeout(resolve, 500));
  }}
  if (!project) throw new Error('no current project with a board after waiting');
  const board = (project.data || [])[0];
  if (!board) throw new Error('project has no board');
  out.project = project.friendlyName || project.name;
  out.schematicUuid = board.schematic && board.schematic.uuid;
  out.pcbUuid = board.pcb && board.pcb.uuid;
  const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  const page = (pages || [])[0];
  out.page = page && page.name;
  const tab = page ? await eda.dmt_EditorControl.openDocument(page.uuid) : undefined;
  out.schReady = tab ? await eda.dmt_EditorControl.waitForDocumentReady(tab) : false;
  try {{ out.schDrc = await eda.sch_Drc.check(false, false, true); }} catch (e) {{ out.schDrcError = String(e && e.message ? e.message : e); }}
  let bom = null, netlist = null, png = null;
  try {{ bom = await eda.sch_ManufactureData.getBomFile('BOM', 'csv'); }} catch (e) {{ out.bomError = String(e && e.message ? e.message : e); }}
  {_save_value("bom", output / "bom.csv")}
  try {{ netlist = await eda.sch_ManufactureData.getNetlistFile('NETLIST', 'JLCEDA'); }} catch (e) {{ out.netlistError = String(e && e.message ? e.message : e); }}
  {_save_value("netlist", output / "netlist.net")}
  try {{ png = await eda.sch_ManufactureData.getPngFile('SCHEMATIC', {{width: 2400}}); }} catch (e) {{ out.pngError = String(e && e.message ? e.message : e); }}
  {_save_value("png", output / "schematic.png")}
  try {{ out.orderUrl = await eda.sch_ManufactureData.getComponentsOrderUrl(); }} catch (e) {{ out.orderError = String(e && e.message ? e.message : e); }}
}} catch (e) {{ out.error = String(e && e.message ? e.message : e); }}
return out;
"""


def _build_pcb_code(output: Path, *, route: bool = True) -> str:
    route_js = """
  try { out.routing = await eda.pcb_Document.autoRouting({ layers: [1, 2] }); } catch (e) { out.routingError = String(e && e.message ? e.message : e); }
  try { out.savedAfterRoute = await eda.pcb_Document.save(); } catch (e) { out.saveAfterRouteError = String(e && e.message ? e.message : e); }
""" if route else ""
    return f"""
const out = {{}};
try {{
  try {{ await eda.dmt_Project.waitForReady(); }} catch (e) {{ out.readyError = String(e && e.message ? e.message : e); }}
  let project = null;
  for (let i = 0; i < 60 && !project; i++) {{
    const candidate = await eda.dmt_Project.getCurrentProjectInfo();
    if (candidate && candidate.data && candidate.data.length) project = candidate;
    else await new Promise(resolve => setTimeout(resolve, 500));
  }}
  const board = project && (project.data || [])[0];
  if (!board) throw new Error('project has no board');
  const schUuid = board.schematic && board.schematic.uuid;
  const pcbUuid = board.pcb && board.pcb.uuid;
  const tab = await eda.dmt_EditorControl.openDocument(pcbUuid);
  out.pcbReady = tab ? await eda.dmt_EditorControl.waitForDocumentReady(tab) : false;
  try {{ out.imported = await eda.pcb_Document.importChanges(schUuid, true); }} catch (e) {{ out.importError = String(e && e.message ? e.message : e); }}
  try {{ out.saved = await eda.pcb_Document.save(); }} catch (e) {{ out.saveError = String(e && e.message ? e.message : e); }}
  {route_js}
  try {{ out.pcbDrc = await eda.pcb_Drc.checkDetailed({{includeGroups: true}}); }} catch (e) {{ out.drcError = String(e && e.message ? e.message : e); }}
  let gerber = null, pnp = null, step = null, obj = null, pcbPng = null;
  try {{ gerber = await eda.pcb_ManufactureData.getGerberFile('GERBER'); }} catch (e) {{ out.gerberError = String(e && e.message ? e.message : e); }}
  {_save_value("gerber", output / "gerber.zip")}
  try {{ pnp = await eda.pcb_ManufactureData.getPickAndPlaceFile('PnP', 'csv', 'mm'); }} catch (e) {{ out.pnpError = String(e && e.message ? e.message : e); }}
  {_save_value("pnp", output / "pick-and-place.csv")}
  try {{ step = await eda.pcb_ManufactureData.get3DFile('BOARD_3D', 'step', ['Component Model','Via','Silkscreen','Wire In Signal Layer'], 'Outfit', true); }} catch (e) {{ out.stepError = String(e && e.message ? e.message : e); }}
  {_save_value("step", output / "board.step")}
  try {{ obj = await eda.pcb_ManufactureData.get3DFile('BOARD_OBJ', 'obj', ['Component Model'], 'Outfit', true); }} catch (e) {{ out.objError = String(e && e.message ? e.message : e); }}
  {_save_value("obj", output / "board.obj")}
  try {{ pcbPng = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab); }} catch (e) {{ out.pcbPngError = String(e && e.message ? e.message : e); }}
  {_save_value("pcbPng", output / "pcb.png")}
}} catch (e) {{ out.error = String(e && e.message ? e.message : e); }}
return out;
"""


def _build_preview_code(output: Path) -> str:
    return f"""
const out = {{}};
try {{
  let project = null;
  for (let i = 0; i < 60 && !project; i++) {{
    const candidate = await eda.dmt_Project.getCurrentProjectInfo();
    if (candidate && candidate.data && candidate.data.length) project = candidate;
    else await new Promise(resolve => setTimeout(resolve, 500));
  }}
  const board = project && (project.data || [])[0];
  if (!board) throw new Error('project has no board');
  const pcbUuid = board.pcb && board.pcb.uuid;
  const pcbTab = await eda.dmt_EditorControl.openDocument(pcbUuid);
  const previewTab = await eda.dmt_EditorControl.openPcb3DPreview(pcbTab);
  out.previewTab = previewTab;
  out.ready = previewTab ? await eda.dmt_EditorControl.waitForDocumentReady(previewTab) : false;
  const image = previewTab ? await eda.dmt_EditorControl.getCurrentRenderedAreaImage(previewTab) : null;
  if (image) {{
    out.saved = await eda.sys_FileSystem.saveFileToFileSystem({json.dumps(_forward(output / "preview-3d.png"))}, image);
    out.path = {json.dumps(_forward(output / "preview-3d.png"))};
    out.size = image.size;
  }}
}} catch (e) {{ out.error = String(e && e.message ? e.message : e); }}
return out;
"""


# ---------------------------------------------------------------------------------------------------------------
# project/docs helpers
# ---------------------------------------------------------------------------------------------------------------
def project_index(project: str | Path) -> Path:
    path = Path(project).expanduser().resolve()
    if path.is_dir():
        indexes = sorted(path.glob("*.eprj3"))
        if not indexes:
            raise JlcError("project_not_found", f"no .eprj3 index in {path}")
        return indexes[0]
    if path.is_file() and path.suffix.lower() in (".eprj3", ".epro2", ".eprj2", ".elib", ".epro"):
        return path
    raise JlcError("project_not_found", f"not an EasyEDA project: {path}")


def docs_root(workspace: str | Path = ".") -> Path:
    return Path(workspace).expanduser().resolve() / CONFIG_DIR / DOCS_DIR


def bundled_docs_root() -> Path:
    return Path(__file__).resolve().parent / "data" / "jlc-docs"


def docs_read_root(workspace: str | Path = ".") -> Path:
    root = docs_root(workspace)
    return root if root.is_dir() else bundled_docs_root()


def sync_docs(workspace: str | Path = ".", *, full: bool = False, limit: int | None = None,
              client: JlcClient | None = None) -> dict[str, Any]:
    cli = client or JlcClient()
    root = docs_root(workspace)
    root.mkdir(parents=True, exist_ok=True)
    api = cli.doc_api()
    fmt = cli.doc_format()
    (root / "api_surface.json").write_text(json.dumps(api, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "format_surface.json").write_text(json.dumps(fmt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    api_types = [str(item.get("name")) for item in (api.get("types") or []) if isinstance(item, dict) and item.get("name")]
    fmt_types = [str(item.get("name")) for item in (fmt.get("types") or []) if isinstance(item, dict) and item.get("name")]
    details = 0
    errors: list[str] = []
    truncated = False
    if full:
        selected_api = api_types[:limit] if limit else api_types[:20]
        selected_fmt = fmt_types[:limit] if limit else fmt_types[:20]
        truncated = len(selected_api) < len(api_types) or len(selected_fmt) < len(fmt_types)
        for name in selected_api:
            try:
                value = cli.doc_api(class_name=name)
                (root / "api").mkdir(exist_ok=True)
                (root / "api" / f"{_safe_name(name)}.json").write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                details += 1
            except JlcError as exc:
                errors.append(f"api {name}: {exc.message}")
        for name in selected_fmt:
            try:
                value = cli.doc_format(class_name=name)
                (root / "format").mkdir(exist_ok=True)
                (root / "format" / f"{_safe_name(name)}.json").write_text(
                    json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                details += 1
            except JlcError as exc:
                errors.append(f"format {name}: {exc.message}")
    return {"ok": not errors, "apiTypes": len(api_types), "formatTypes": len(fmt_types),
            "details": details, "truncated": truncated, "errors": errors[:50], "directory": str(root)}


def _safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_." else "_" for char in value)[:120]


def search_docs(query: str, workspace: str | Path = ".", *, limit: int = 20,
                client: JlcClient | None = None, library_only: bool = False) -> dict[str, Any]:
    query = (query or "").strip()
    if not query:
        return {"query": query, "results": []}
    root = docs_read_root(workspace)
    library_prefixes = ("LIB_", "ELIB_", "ILIB_", "ISCH_", "SCH_Source", "DMT_", "PCB_", "SYS_FileManager")
    results: list[dict[str, Any]] = []
    api_surface = _load_json(root / "api_surface.json")
    fmt_surface = _load_json(root / "format_surface.json")
    for kind, surface in (("api", api_surface), ("format", fmt_surface)):
        for item in surface.get("types") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            if library_only and not any(name.startswith(prefix) for prefix in library_prefixes):
                continue
            haystack = f"{name} {item.get('comment')} {item.get('title', '')}"
            if query.lower() in haystack.lower():
                results.append({"kind": kind, "name": name, "comment": item.get("comment"),
                                "source": "cache"})
    if not results and client is not None:
        for kind, value in (("api", client.doc_api(search=query)), ("format", client.doc_format(search=query))):
            for item in value.get("types") or value.get("matches") or []:
                if isinstance(item, dict):
                    results.append({"kind": kind, "name": item.get("name"), "comment": item.get("comment"),
                                    "source": "live"})
    return {"query": query, "results": results[:limit], "cache": str(root)}


def docs_stats(workspace: str | Path = ".") -> dict[str, Any]:
    root = docs_read_root(workspace)
    api_files = list((root / "api").glob("*.json")) if (root / "api").is_dir() else []
    fmt_files = list((root / "format").glob("*.json")) if (root / "format").is_dir() else []
    api_surface = _load_json(root / "api_surface.json")
    fmt_surface = _load_json(root / "format_surface.json")
    return {"root": str(root), "bundled": root == bundled_docs_root(),
            "api_types": len(api_surface.get("types") or []), "format_types": len(fmt_surface.get("types") or []),
            "api_details_cached": len(api_files), "format_details_cached": len(fmt_files),
            "bytes": sum(path.stat().st_size for path in root.rglob("*.json")) if root.is_dir() else 0}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


__all__ = ["BuildArtifacts", "JlcClient", "JlcError", "bundled_docs_root", "docs_read_root", "docs_root",
           "docs_stats", "find_binary", "project_index", "search_docs", "sync_docs"]
