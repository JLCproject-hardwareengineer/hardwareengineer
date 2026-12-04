"""Snapshot acquisition and audit orchestration shared by the CLI, the IDE and the agent tools.

Source semantics:

* ``file``  – always parse the project on disk; never touches the EDA client.
* ``live``  – always read the open EDA window; raises a bridge error when unavailable.
* ``auto``  – prefer the live window, fall back to disk with an explicit fallback reason in the report.

The audit itself is strictly read-only. Reports carry the requested and actually-used source so a fallback is never
silent. When no BOM path is supplied for a folder project, a single unambiguous CSV is detected and that choice is
recorded as a warning plus provenance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..bridge.gateway import BridgeClient
from ..eprj.bom import find_bom
from ..errors import HwAuditError, ProjectNotFoundError
from ..i18n import normalize_lang, tr
from ..models import Snapshot
from .crosscheck import crosscheck
from .report import build_report
from .scan import scan
from .snapshot import build_file_snapshot

SOURCES = ("auto", "file", "live")
MODES = ("scan", "crosscheck")


@dataclass
class LoadedSnapshot:
    snapshot: Snapshot
    requested: str
    used: str
    warnings: list[dict[str, Any]] = field(default_factory=list)
    fallback_reason: dict[str, str] | None = None
    project_path: str | None = None
    bom_path: str | None = None
    auto_bom: bool = False


def normalize_source(value: str | None) -> str:
    text = (value or "auto").strip().lower()
    if text not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}")
    return text


def _live(client: BridgeClient) -> tuple[Snapshot, list[dict[str, Any]]]:
    from .live import snapshot_live

    return snapshot_live(client, include_bom=True)


def load_snapshot(*, project: str | Path | None, bom: str | Path | None = None,
                  source: str = "auto", bridge: BridgeClient | None = None) -> LoadedSnapshot:
    requested = normalize_source(source)
    client = bridge or BridgeClient()
    fallback: dict[str, str] | None = None

    if requested in ("auto", "live"):
        try:
            snapshot, warnings = _live(client)
            return LoadedSnapshot(snapshot=snapshot, requested=requested, used="live", warnings=warnings,
                                  project_path=None, bom_path=None)
        except HwAuditError as exc:
            if requested == "live":
                raise
            payload = exc.to_dict()
            message = payload.get("message") or {}
            fallback = {"key": exc.key, "code": exc.code, **(message if isinstance(message, dict) else
                                                                 {"en": str(message), "zh": str(message)})}

    if project in (None, ""):
        raise ProjectNotFoundError("project_none_detected", path=".")
    project_path = Path(project).expanduser()
    resolved_bom = Path(bom).expanduser() if bom not in (None, "") else find_bom(project_path)
    auto_bom = bom in (None, "") and resolved_bom is not None
    snapshot = build_file_snapshot(project_path, resolved_bom)
    warnings: list[dict[str, Any]] = []
    if auto_bom and resolved_bom is not None:
        warnings.append({"code": "BOM_AUTO_DETECTED",
                         "message": tr("warning.bom_auto_detected", path=resolved_bom.name)})
    return LoadedSnapshot(snapshot=snapshot, requested=requested, used="file", warnings=warnings,
                          fallback_reason=fallback, project_path=str(project_path),
                          bom_path=str(resolved_bom) if resolved_bom else None, auto_bom=auto_bom)


def audit_loaded(mode: str, loaded: LoadedSnapshot, *, explain: bool = False, llm: Any = None,
                 lang: str = "en") -> dict[str, Any]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    findings, layers, warnings = (scan if mode == "scan" else crosscheck)(loaded.snapshot)
    report = build_report(
        mode=mode,
        snapshot=loaded.snapshot,
        findings=findings,
        layers=layers,
        warnings=[*loaded.warnings, *warnings],
        requested=loaded.requested,
        used=loaded.used,
        fallback_reason=loaded.fallback_reason,
    )
    if loaded.bom_path:
        report["source"]["bom_path"] = loaded.bom_path
        report["source"]["bom_auto_detected"] = loaded.auto_bom
    if explain:
        explain_report(report, llm, lang)
    return report


def run_loaded_audit(*, mode: str, project: str | Path | None, bom: str | Path | None = None,
                     source: str = "auto", bridge: BridgeClient | None = None,
                     explain: bool = False, llm: Any = None, lang: str = "en") -> tuple[dict[str, Any],
                                                                                         LoadedSnapshot]:
    loaded = load_snapshot(project=project, bom=bom, source=source, bridge=bridge)
    return audit_loaded(mode, loaded, explain=explain, llm=llm, lang=lang), loaded


def run_audit(*, mode: str, project: str | Path | None, bom: str | Path | None = None,
              source: str = "auto", bridge: BridgeClient | None = None,
              explain: bool = False, llm: Any = None, lang: str = "en") -> tuple[dict[str, Any], Snapshot]:
    """Run one audit and return ``(report, snapshot)``. The snapshot is used by repair planning."""
    report, loaded = run_loaded_audit(mode=mode, project=project, bom=bom, source=source, bridge=bridge,
                                      explain=explain, llm=llm, lang=lang)
    return report, loaded.snapshot


def explain_report(report: dict[str, Any], llm: Any, lang: str = "en", limit: int = 8) -> dict[str, Any]:
    """Attach structured explanations to findings. Never blocks or fails the audit."""
    code = normalize_lang(lang)
    findings = report.get("findings") or []
    if llm is None:
        report["llm"] = {"status": "offline", "reason": tr("llm.not_configured")}
        return report
    try:
        configured = list(llm.configured_providers())
    except Exception:  # noqa: BLE001 - status must never break the audit
        configured = []
    if not configured:
        report["llm"] = {"status": "unavailable", "reason": tr("llm.not_configured"), "configured": []}
        return report

    from ..llm.prompts import EXPLAIN_BASE, build_system_prompt
    from ..llm.schemas import EXPLAIN_SCHEMA

    system = build_system_prompt(EXPLAIN_BASE, EXPLAIN_SCHEMA, code)
    attached = 0
    providers: list[str] = []
    for finding in findings[:limit]:
        result = llm.complete_json("explain", system=system,
                                   user=json.dumps(finding, ensure_ascii=False)[:12000],
                                   schema=EXPLAIN_SCHEMA, lang=code)
        if result.status == "ok" and result.data:
            finding["explanation"] = result.data
            attached += 1
            if result.provider and result.provider not in providers:
                providers.append(result.provider)
    report["llm"] = {"status": "ok" if attached else "unavailable", "attached": attached,
                     "providers": providers, "configured": configured}
    return report
