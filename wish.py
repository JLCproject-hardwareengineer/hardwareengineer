"""Wish-style autonomous hardware workflow.

One sentence (or an uploaded file) -> research when needed -> deterministic circuit engine -> generated EasyEDA Pro
project -> analytic checks -> optional real JLCEDA import/route/DRC -> manufacturing artifacts, 3D preview and order URL.

The workflow is intentionally explicit about what actually ran.  It never claims SPICE/EMC/thermal sign-off; the
``simulation`` stage is an analytic sanity check, and supplier fields stay unresolved unless a real lookup supplied them.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from . import settings as settings_module
from .circuits.engines import ENGINES, generate_from_request, select_engine
from .jlc import JlcClient
from .research import research

MAX_UPLOAD_CHARS = 16000


def read_request_file(path: str | Path) -> dict[str, Any]:
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise ValueError(f"input file not found: {file}")
    suffix = file.suffix.lower()
    text = ""
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"PDF support requires pypdf: {exc}") from None
        reader = PdfReader(str(file))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    elif suffix == ".docx":
        text = _docx_text(file)
    elif suffix in (".json", ".jsonl"):
        raw = file.read_text(encoding="utf-8-sig", errors="replace")
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if isinstance(data, dict):
            text = str(data.get("request") or data.get("prompt") or data.get("text") or data.get("description")
                       or raw)
        else:
            text = raw
    elif suffix in (".csv", ".tsv"):
        raw = file.read_text(encoding="utf-8-sig", errors="replace")
        text = _csv_request(raw, suffix)
    else:
        text = file.read_text(encoding="utf-8-sig", errors="replace")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        raise ValueError(f"no readable text in {file.name}")
    return {"path": str(file), "name": file.name, "suffix": suffix or "(none)", "chars": len(text),
            "text": text[:MAX_UPLOAD_CHARS], "truncated": len(text) > MAX_UPLOAD_CHARS}


def _docx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
    except (KeyError, OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"cannot read .docx: {exc}") from None
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", " ", xml)


def _csv_request(raw: str, suffix: str) -> str:
    delimiter = "\t" if suffix == ".tsv" else ","
    rows = list(csv.reader(io.StringIO(raw), delimiter=delimiter))
    if not rows:
        return raw
    header = [cell.strip().lower() for cell in rows[0]]
    known = {"designator", "value", "footprint", "mpn", "lcsc", "quantity", "comment"}
    if not known.intersection(header):
        return raw
    lines = ["Design a hardware circuit around this uploaded BOM:"]
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        items = [f"{header[i] if i < len(header) else f'col{i}'}={cell}" for i, cell in enumerate(row) if cell.strip()]
        lines.append("- " + "; ".join(items))
    return "\n".join(lines)


def _needs_research(text: str, selection: dict[str, Any]) -> bool:
    lower = text.lower()
    markers = ("datasheet", "数据手册", "手册", "参考设计", "reference design", "example", "示例", "api",
               "不熟悉", "unknown", "help me choose", "选型", "替代", "replacement", "pinout", "引脚")
    return any(marker in lower for marker in markers) or selection.get("method") == "keywords" and \
        selection.get("scores") and max(selection["scores"].values() or [0]) == 0


def _analytic_simulation(engine: str, analysis: dict[str, Any], parts: list[Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    kind = str(analysis.get("type") or "")
    if kind == "rc_lowpass":
        checks.append({"check": "cutoff", "value_hz": analysis.get("cutoff_hz"),
                       "status": "pass" if analysis.get("cutoff_hz") else "unknown",
                       "note": "fc = 1/(2*pi*R*C); verify source/load impedance"})
    elif kind == "ldo":
        checks.append({"check": "headroom", "vin_v": analysis.get("vin"), "vout_v": analysis.get("vout"),
                       "dropout_v": analysis.get("dropout_v"),
                       "status": "pass" if (analysis.get("vin", 0) - analysis.get("vout", 0))
                       >= analysis.get("dropout_v", 0) else "warn",
                       "note": "thermal and stability need the real load/PCB"})
    elif kind == "non_inverting_opamp":
        checks.append({"check": "gain", "gain": analysis.get("gain"),
                       "status": "pass" if analysis.get("gain") else "unknown",
                       "note": "GBW, slew rate, input common-mode and output swing must be checked"})
    elif kind == "ne555_astable":
        checks.append({"check": "frequency", "frequency_hz": analysis.get("frequency_hz"),
                       "status": "pass" if analysis.get("frequency_hz") else "unknown",
                       "note": "tolerance dominates; verify capacitor leakage"})
    elif kind == "comparator":
        checks.append({"check": "threshold", "threshold_v": analysis.get("threshold_v"),
                       "status": "pass" if analysis.get("threshold_v") is not None else "unknown",
                       "note": "input common-mode and open-collector pull-up must be checked"})
    elif kind == "shift_register":
        checks.append({"check": "bit_count", "bits": analysis.get("bits"), "driven": analysis.get("driven"),
                       "status": "pass" if analysis.get("bits") else "unknown",
                       "note": "verify logic levels, OE/SRCLR and LED current"})
    else:
        checks.append({"check": "design_intent", "status": "not_run",
                       "note": "no analytic model for this engine; run ERC/DRC and bench verification"})
    return {"kind": "analytic_only", "status": "analytic_only", "checks": checks,
            "spice": "not_run", "emc": "not_run", "thermal": "not_run",
            "disclaimer": "Analytic calculations are not SPICE/EMC/thermal sign-off."}


def _sourcing(project: Path) -> dict[str, Any]:
    bom = project / ".hw-audit" / "jlc" / "bom.csv"
    if not bom.is_file():
        bom = project / "bom.csv"
    if not bom.is_file():
        return {"status": "no_bom", "path": None, "tbd": None, "resolved": None}
    try:
        rows = list(csv.DictReader(io.StringIO(bom.read_text(encoding="utf-8-sig", errors="replace"))))
    except OSError:
        return {"status": "unreadable", "path": str(bom), "tbd": None, "resolved": None}
    tbd = 0
    for row in rows:
        values = {str(k).lower(): str(v or "") for k, v in row.items()}
        mpn = (values.get("mpn") or values.get("manufacturer part number") or "").strip().upper()
        lcsc = (values.get("lcsc") or values.get("lcsc part") or "").strip()
        if not mpn or mpn == "TBD" or not lcsc or lcsc.upper() == "TBD":
            tbd += 1
    return {"status": "unresolved" if tbd else "resolved", "path": str(bom), "rows": len(rows),
            "tbd": tbd, "resolved": len(rows) - tbd,
            "note": "TBD rows need a real supplier/library selection; no stock or price was invented."}


def run_wish(request: str = "", workspace: str | Path = ".", *, file: str | Path | None = None,
             engine: str | None = None, build: bool | None = None, purchase: bool | None = None,
             research_enabled: bool | None = None, mode: str | None = None, out: str | None = None,
             overwrite: bool | None = None, open_after: bool = False, library: bool = False,
             agent_mode: str | None = None, llm: Any = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    cfg = settings_module.load(root, mode=mode)
    if build is not None:
        cfg["auto_build"] = bool(build)
    if purchase is not None:
        cfg["auto_purchase"] = bool(purchase)
    if research_enabled is not None:
        cfg["auto_research"] = bool(research_enabled)
    source: dict[str, Any] | None = None
    if file:
        source = read_request_file(file)
        request = (request + "\n\n" + source["text"]).strip() if request.strip() else source["text"]
    text = re.sub(r"\s+", " ", request).strip()
    if not text:
        raise ValueError("a wish request or --file is required")

    if library:
        from .jlc_library import create_library_led_project

        lib = create_library_led_project(headless=False, route=bool(cfg.get("route", True)))
        pcb = lib.get("pcb_result") or {}
        drc = (pcb.get("drc") or {}).get("state")
        report = {
            "schema": "hardwareengineer.wish/v1", "ok": drc == "passed", "request": text,
            "workspace": str(root), "mode": "jlc-library", "engine": "jlc.library.led",
            "selection": {"method": "jlc-library", "engine": "jlc.library.led"},
            "project": {"project": lib.get("project_path"), "schematic": lib.get("schematic"),
                        "pcb": lib.get("pcb")},
            "analysis": {"type": "jlc_library_led", "led": "C2286", "resistor": "C23138",
                         "series": "VCC -> R1 -> LED_A -> D1 -> GND"},
            "simulation": {"kind": "analytic_only", "status": "analytic_only", "spice": "not_run",
                           "checks": [{"check": "series_led", "status": "pass",
                                       "note": "330Ω at 5V is approximately 5mA for a red LED"}]},
            "research": None, "source_file": source,
            "stages": [{"stage": "jlc_library_project", "status": "ok", "session": lib.get("session"),
                        "components": len(lib.get("components") or [])},
                       {"stage": "jlc_pcb_import", "status": "ok" if pcb.get("imported") else "failed"},
                       {"stage": "jlc_route", "status": "ok" if (pcb.get("routing") or {}).get("success") else "failed"},
                       {"stage": "jlc_drc", "status": "ok" if drc == "passed" else "failed", "drc": drc}],
            "warnings": [] if drc == "passed" else ["JLC library project DRC did not pass; inspect the open editor"],
            "sourcing": {"status": "resolved", "components": lib.get("components")},
            "jlc": lib, "artifacts": {}, "artifacts_summary": {},
            "settings": {key: cfg.get(key) for key in settings_module.DEFAULTS},
            "next": ["continue in the open 嘉立创 EDA session", "run ERC/DRC and review the library footprints"],
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        return _persist(root, report)

    stages: list[dict[str, Any]] = []
    warnings: list[str] = []
    research_payload: dict[str, Any] | None = None
    try:
        from .team import run_team

        team_payload: dict[str, Any] | None = run_team(text, root, flow=False)
    except Exception as exc:  # noqa: BLE001
        team_payload = {"ok": False, "error": str(exc)[:300]}
    engine_id, selection = select_engine(text, engine, llm)
    from .modes import allowed_engines

    allowed = allowed_engines(agent_mode) if agent_mode else []
    if agent_mode and not allowed:
        raise ValueError(f"agent mode {agent_mode!r} has no deterministic circuit engine; use the orchestrator/"
                         f"code mode or connect a CAD/mechanical MCP server")
    if allowed and engine_id not in allowed:
        raise ValueError(f"engine {engine_id} is not allowed in agent mode {agent_mode!r}; "
                         f"allowed: {', '.join(allowed)}")
    scores = selection.get("scores") if isinstance(selection.get("scores"), dict) else {}
    no_match = (selection.get("method") == "keywords" and scores and max(scores.values()) <= 0 and not engine)
    if no_match:
        stages.append({"stage": "engine_select", "status": "no_match", "engine": None,
                       "method": selection.get("method")})
        research_payload = _safe_research(text, root, cfg)
        stages.append({"stage": "research", "status": "ok" if research_payload.get("ok") else "no_results",
                       "citations": len(research_payload.get("citations") or [])})
        report = {
            "schema": "hardwareengineer.wish/v1", "ok": False, "request": text, "workspace": str(root),
            "mode": cfg.get("mode"), "engine": None, "selection": selection,
            "research": research_payload, "source_file": source, "stages": stages,
            "warnings": ["no deterministic engine matched this wish; research was gathered, but no schematic was fabricated"],
            "sourcing": {"status": "not_run", "path": None, "tbd": None, "resolved": None},
            "project": {}, "analysis": {}, "simulation": {"kind": "not_run", "checks": [], "spice": "not_run"},
            "jlc": None, "artifacts": {}, "artifacts_summary": {},
            "next": ["choose an explicit --engine", "or add a new deterministic engine for this topology"],
            "settings": {key: cfg.get(key) for key in settings_module.DEFAULTS},
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        return _persist(root, report)
    if cfg.get("auto_research") and cfg.get("allow_network", True) and _needs_research(text, selection):
        stages.append({"stage": "research", "status": "running"})
        try:
            research_payload = research(text, root, limit=int(cfg.get("research_limit", 5)),
                                        fetch=False, include_docs=True, include_github=True)
            stages[-1] = {"stage": "research", "status": "ok" if research_payload.get("ok") else "no_results",
                          "citations": len(research_payload.get("citations") or [])}
        except Exception as exc:  # noqa: BLE001
            research_payload = {"ok": False, "error": str(exc)[:300], "citations": []}
            stages[-1] = {"stage": "research", "status": "error", "error": str(exc)[:300]}

    stages.append({"stage": "engine_select", "status": "ok", "engine": engine_id,
                   "method": selection.get("method"), "category": ENGINES[engine_id].category,
                   "engine_status": ENGINES[engine_id].status})
    if ENGINES[engine_id].status != "ready":
        warnings.append(f"engine {engine_id} is experimental: crosscheck/format validation pass, real JLC DRC "
                        f"is not verified")

    target_out = out or str(cfg.get("out") or "projects")
    result = generate_from_request(text, root, engine=engine_id, out=target_out,
                                   overwrite=bool(cfg.get("overwrite", True)) if overwrite is None else overwrite,
                                   llm=None, open_after=open_after)
    project = Path((result.get("project") or {}).get("project") or root / target_out)
    stages.append({"stage": "generate", "status": "ok", "project": str(project),
                   "schematic": (result.get("project") or {}).get("schematic")})
    analysis = result.get("analysis") or {}
    simulation = _analytic_simulation(engine_id, analysis, [])
    stages.append({"stage": "simulation", "status": "analytic_only", "checks": len(simulation["checks"])})

    jlc: dict[str, Any] | None = None
    if cfg.get("auto_build"):
        stages.append({"stage": "jlc_build", "status": "running"})
        try:
            jlc = JlcClient(timeout=240).build(project, headless=True, keep=bool(cfg.get("keep_session")),
                                               purchase=bool(cfg.get("auto_purchase")),
                                               route=bool(cfg.get("route", True)),
                                               out_dir=None)
            stages[-1] = {"stage": "jlc_build", "status": "ok" if jlc.get("ok") else "failed",
                          "drc": (jlc.get("artifacts") or {}).get("drc_pcb", {}).get("state"),
                          "route": (jlc.get("artifacts") or {}).get("routing", {}).get("successNetsCount"),
                          "artifacts": (jlc.get("artifacts") or {}).get("directory")}
            if not jlc.get("ok"):
                warnings.append("JLCEDA build/DRC did not pass; inspect .hw-audit/jlc/build.json")
        except Exception as exc:  # noqa: BLE001
            jlc = {"ok": False, "artifacts": {"errors": [str(exc)[:300]]}}
            stages[-1] = {"stage": "jlc_build", "status": "error", "error": str(exc)[:300]}
            warnings.append(f"JLCEDA build unavailable: {exc}")
    else:
        stages.append({"stage": "jlc_build", "status": "skipped"})

    sourcing = _sourcing(project)
    if sourcing.get("status") == "unresolved":
        warnings.append(f"{sourcing.get('tbd')} BOM row(s) still have TBD MPN/LCSC; real purchasing needs selection")

    artifacts = (jlc or {}).get("artifacts") or {}
    ok = bool(result.get("ok")) and (not cfg.get("auto_build") or bool((jlc or {}).get("ok")))
    report = {
        "schema": "hardwareengineer.wish/v1", "ok": ok, "request": text, "workspace": str(root),
        "mode": cfg.get("mode"), "engine": engine_id, "selection": selection,
        "project": (result.get("project") or {}),
        "analysis": analysis, "simulation": simulation, "research": research_payload,
        "source_file": source, "stages": stages, "warnings": warnings, "sourcing": sourcing,
        "team": team_payload,
        "jlc": jlc, "artifacts": artifacts,
        "artifacts_summary": {key: artifacts.get(key) for key in
                              ("bom", "netlist", "schematic_png", "gerber", "pick_and_place", "step", "obj",
                               "preview_3d", "order_url") if artifacts.get(key)},
        "settings": {key: cfg.get(key) for key in settings_module.DEFAULTS},
        "next": _next_actions(cfg, jlc, project),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    report_path = root / ".hw-audit" / "wishes" / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
                               encoding="utf-8")
        report["report_path"] = str(report_path)
    except OSError:
        report["report_path"] = None
    return report


def _safe_research(text: str, root: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    if not cfg.get("allow_network", True):
        return {"ok": False, "error": "network disabled by settings", "citations": []}
    try:
        return research(text, root, limit=int(cfg.get("research_limit", 5)), fetch=False,
                        include_docs=True, include_github=True)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300], "citations": []}


def _persist(root: Path, report: dict[str, Any]) -> dict[str, Any]:
    path = root / ".hw-audit" / "wishes" / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        report["report_path"] = str(path)
    except OSError:
        report["report_path"] = None
    return report


def _next_actions(cfg: dict[str, Any], jlc: dict[str, Any] | None, project: Path) -> list[str]:
    actions = []
    if not cfg.get("auto_build"):
        actions.append(f"hw-audit jlc build \"{project}\"")
    if jlc and (jlc.get("artifacts") or {}).get("preview_3d"):
        actions.append("open the 3D preview")
    if (jlc or {}).get("artifacts", {}).get("order_url"):
        actions.append("open the component order URL")
    actions.append("review datasheets, footprints, DRC/DFM and test the first prototype")
    return actions


__all__ = ["read_request_file", "run_wish"]
