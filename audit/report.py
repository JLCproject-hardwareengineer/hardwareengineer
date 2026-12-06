"""Report assembly (JSON schema hw-audit.report/v1), CI exit codes and bilingual human-readable summaries."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import __version__
from ..i18n import localize, normalize_lang, t
from ..models import Finding, Snapshot
from .findings import SEVERITY_RANK, sorted_findings

REPORT_SCHEMA = "hw-audit.report/v1"
FAIL_LEVELS = ("error", "warning", "info", "none")


def report_dir_for(project_path: str | Path | None, base: str | Path | None = None) -> Path:
    """Default report directory: ``<project>/.hw-audit/reports`` (or the workspace when no project is known)."""
    root = Path(project_path) if project_path not in (None, "") else Path(base or Path.cwd())
    if root.is_file():
        root = root.parent
    return root / ".hw-audit" / "reports"


def persist_report(report: dict[str, Any], directory: str | Path) -> dict[str, str]:
    """Write a timestamped JSON report plus ``latest.json`` and return both paths.

    The timestamp appears only in the filename and in the report's ``generated_at`` metadata, never in finding IDs
    or ordering, so repeated audits remain comparable after stripping that metadata.
    """
    root = Path(directory).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = root / f"{stamp}.json"
    counter = 1
    while target.exists():
        target = root / f"{stamp}-{counter}.json"
        counter += 1
    _atomic_text(target, text)
    latest = root / "latest.json"
    _atomic_text(latest, text)
    return {"report": str(target), "latest": str(latest)}


def _atomic_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp-hwaudit")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def dedupe(findings: list[Finding]) -> list[Finding]:
    seen: set[str] = set()
    unique: list[Finding] = []
    for finding in sorted_findings(findings):
        if finding.id in seen:
            continue
        seen.add(finding.id)
        unique.append(finding)
    return unique


def build_report(*, mode: str, snapshot: Snapshot, findings: list[Finding], layers: list[dict[str, Any]],
                 warnings: list[dict[str, Any]], requested: str, used: str,
                 fallback_reason: dict[str, str] | None = None, llm: dict[str, Any] | None = None) -> dict[str, Any]:
    unique = dedupe(findings)
    counts = {"error": 0, "warning": 0, "info": 0}
    for finding in unique:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1
    project = snapshot.project
    return {
        "schema": REPORT_SCHEMA,
        "tool": {"name": "hw-audit", "version": __version__},
        "mode": mode,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {"name": project.get("name"), "path": project.get("path"), "format": project.get("format")},
        "source": {
            "requested": requested,
            "used": used,
            "fallback_reason": fallback_reason,
            "provenance": snapshot.provenance,
        },
        "summary": {"errors": counts["error"], "warnings": counts["warning"], "infos": counts["info"],
                    "findings": len(unique)},
        "layers": layers,
        "findings": [f.to_dict() for f in unique],
        "warnings": warnings,
        "llm": llm,
    }


def exit_code_for(report: dict[str, Any], fail_on: str = "error") -> int:
    if fail_on not in FAIL_LEVELS:
        raise ValueError(f"fail_on must be one of {FAIL_LEVELS}")
    summary = report["summary"]
    if fail_on == "none":
        return 0
    if summary["errors"] > 0:
        return 1
    if fail_on == "warning" and summary["warnings"] > 0:
        return 1
    if fail_on == "info" and (summary["warnings"] + summary["infos"]) > 0:
        return 1
    return 0


def canonical(report: dict[str, Any]) -> dict[str, Any]:
    """Report content that must be identical across repeated runs (timestamps removed)."""
    out = {k: v for k, v in report.items() if k not in ("generated_at", "llm")}
    out["source"] = {k: v for k, v in report["source"].items() if k != "fallback_reason"}
    out["source"]["provenance"] = {k: v for k, v in report["source"]["provenance"].items() if k != "bom_path"}
    return out


def render_text(report: dict[str, Any], lang: str | None = "en") -> str:
    code = normalize_lang(lang)
    lines: list[str] = []
    project = report["project"]
    source = report["source"]
    lines.append(t("report.title", lang=code))
    lines.append(t("report.project", lang=code, name=project.get("name"), path=project.get("path")))
    used = source.get("used")
    lines.append(t("report.source", lang=code, requested=source.get("requested"), used=used))
    if source.get("fallback_reason"):
        lines.append(t("report.fallback", lang=code, reason=localize(source["fallback_reason"], code)))
    summary = report["summary"]
    lines.append(t("report.summary", lang=code, errors=summary["errors"], warnings=summary["warnings"],
                   infos=summary["infos"]))
    lines.append("")
    lines.append(t("report.layers", lang=code))
    for layer in report.get("layers", []):
        lines.append(f"  - {layer['id']}: {t('status.' + layer['status'], lang=code)} "
                     f"({layer.get('checked', 0)}) {localize(layer.get('message'), code)}")
    lines.append("")
    if not report["findings"]:
        lines.append(t("report.no_findings", lang=code))
    for finding in sorted(report["findings"], key=lambda f: (SEVERITY_RANK.get(f["severity"], 9), f["rule"])):
        ev = finding["evidence"]
        lines.append(f"[{t('severity.' + finding['severity'], lang=code)}] {finding['rule']} "
                     f"({finding['id']})")
        lines.append(f"    {localize(finding['title'], code)}")
        details = {k: ev[k] for k in ("designator", "pin", "net", "schematic_net", "pcb_net", "field",
                                      "schematic_value", "bom_value", "bom_row", "variant", "sheet") if ev.get(k) not in (None, "")}
        if details:
            lines.append("    " + "  ".join(f"{t('evidence.' + k, lang=code)}={v}" for k, v in details.items()))
        for option in finding.get("repair_options", []):
            lines.append(f"    -> {localize(option.get('label'), code)}")
    if report.get("warnings"):
        lines.append("")
        for warning in report["warnings"]:
            lines.append(f"! {localize(warning.get('message'), code)}")
    return "\n".join(lines) + "\n"
