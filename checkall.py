"""One command that checks everything: environment, model, bridge, project, schematic and PCB.

The individual commands stay available; this module only orchestrates them and returns a stable list of task rows so
the CLI, the terminal dashboard and tests share one source of truth.  Nothing here writes to the project.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .audit.service import run_loaded_audit
from .bridge.gateway import BridgeClient
from .errors import HwAuditError
from .i18n import tr
from .modelconfig import describe_active, merged_environment, status_rows
from .workspace import detect_project

Task = dict[str, Any]


def _task(task_id: str, title: dict[str, str], status: str, detail: str = "",
          data: Any = None) -> Task:
    return {"id": task_id, "title": title, "status": status, "detail": detail, "data": data}


def _module_available(name: str) -> tuple[bool, str]:
    try:
        __import__(name)
    except Exception as exc:  # noqa: BLE001 - a check must never explode
        return False, str(exc)[:120]
    try:
        from importlib import metadata

        return True, metadata.version(name)
    except Exception:  # noqa: BLE001 - bundled builds may omit package metadata
        return True, "installed"


def _circuit_lint(project_path: Path) -> Task:
    design = project_path / "design.json"
    if not design.is_file():
        return _task("circuit", tr("check.circuit"), "skip", "no design.json in the project")
    try:
        data = json.loads(design.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return _task("circuit", tr("check.circuit"), "fail", f"design.json unreadable: {exc}")
    if not isinstance(data, dict) or data.get("schema") != "hw-audit.circuit/v1":
        return _task("circuit", tr("check.circuit"), "skip", "design.json is not a generated hw-audit circuit")
    parts = data.get("parts") or []
    refs = [str(part.get("designator")) for part in parts if isinstance(part, dict)]
    duplicates = sorted({ref for ref in refs if refs.count(ref) > 1})
    nets: dict[str, list[str]] = {}
    for part in parts:
        for pin, net in (part.get("pins") or {}).items():
            nets.setdefault(str(net), []).append(f"{part.get('designator')}.{pin}")
    floating = [net for net, users in nets.items() if net not in ("NC", "DNC") and len(users) < 2]
    issues: list[str] = []
    if duplicates:
        issues.append("duplicate designators: " + ", ".join(duplicates))
    if floating:
        issues.append("single-pin nets: " + ", ".join(sorted(floating)))
    if not data.get("tracks"):
        issues.append("PCB has no tracks (unrouted reference)")
    status = "fail" if duplicates else ("warn" if floating or not data.get("tracks") else "ok")
    return _task("circuit", tr("check.circuit"), status,
                 "; ".join(issues) or f"{len(parts)} parts, {len(nets)} nets, {len(data.get('tracks') or [])} tracks",
                 {"parts": len(parts), "nets": len(nets), "tracks": len(data.get("tracks") or [])})


def run_check(workspace: str | Path = ".", *, project: str | None = None, bom: str | None = None,
              source: str = "auto", bridge: BridgeClient | None = None, llm: Any = None,
              include_drc: bool = False, lang: str = "en",
              progress: Callable[[str, str], None] | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    client = bridge or BridgeClient()
    tasks: list[Task] = []
    report: dict[str, Any] | None = None
    loaded: Any = None

    def emit(task_id: str, status: str) -> None:
        if progress:
            try:
                progress(task_id, status)
            except Exception:  # noqa: BLE001 - progress is cosmetic
                pass

    emit("python", "pending")
    tasks.append(_task("python", tr("check.python"), "ok" if sys.version_info >= (3, 11) else "fail",
                       sys.version.split()[0]))
    emit("python", tasks[-1]["status"])

    emit("deps", "pending")
    missing: list[str] = []
    versions: dict[str, str] = {}
    for module in ("openai", "jsonschema", "websockets", "httpx", "pypdf"):
        available, detail = _module_available(module)
        if available:
            versions[module] = detail
        else:
            missing.append(module)
    tasks.append(_task("deps", tr("check.dependencies"), "fail" if missing else "ok",
                       "missing: " + ", ".join(missing) if missing else ", ".join(
                           f"{key}={value}" for key, value in versions.items())))
    emit("deps", tasks[-1]["status"])

    emit("project", "pending")
    project_path = Path(project).expanduser().resolve() if project else detect_project(root)
    if project_path is None:
        tasks.append(_task("project", tr("check.project"), "fail",
                           f"no .eprj3/.epro2 project found in {root}"))
    else:
        tasks.append(_task("project", tr("check.project"), "ok", str(project_path),
                           {"path": str(project_path)}))
    emit("project", tasks[-1]["status"])

    model_active = describe_active(root)
    rows = status_rows(root, env=merged_environment(root))
    configured = [row["id"] for row in rows if row["configured"]]
    tasks.append(_task("model", tr("check.model"), "ok" if configured else "warn",
                       (f"active={model_active.get('active') or '-'} configured={', '.join(configured)}"
                        if configured else "no AI model configured; run `hw-audit model setup`"),
                       {"active": model_active, "configured": configured}))
    emit("model", tasks[-1]["status"])

    emit("bridge", "pending")
    try:
        status = client.status()
    except Exception as exc:  # noqa: BLE001
        status = {"available": False, "hint": str(exc)[:160]}
    tasks.append(_task("bridge", tr("check.bridge"), "ok" if status.get("available") else "warn",
                       "live bridge detected" if status.get("available") else
                       "no live bridge; file channel is available", status))
    emit("bridge", tasks[-1]["status"])

    knowledge_db = root / ".hw-audit" / "knowledge.sqlite3"
    tasks.append(_task("knowledge", tr("check.knowledge"), "ok" if knowledge_db.is_file() else "skip",
                       "knowledge index ready" if knowledge_db.is_file() else
                       "not initialized; `hw-audit knowledge init`"))

    if project_path is not None:
        emit("scan", "pending")
        try:
            scan_report, scan_loaded = run_loaded_audit(
                mode="scan", project=str(project_path), bom=bom, source=source, bridge=client,
                llm=llm, lang=lang)
            scan_summary = scan_report["summary"]
            scan_status = ("fail" if scan_summary["errors"] else
                           "warn" if (scan_summary["warnings"] or scan_summary["infos"]) else "ok")
            tasks.append(_task("scan", tr("check.scan"), scan_status,
                               f"{scan_summary['errors']} error(s), "
                               f"{scan_summary['warnings']} warning(s)", scan_summary))
            loaded = scan_loaded
        except HwAuditError as exc:
            tasks.append(_task("scan", tr("check.scan"), "fail", exc.message.get(lang) or str(exc)))
        emit("scan", tasks[-1]["status"])

        emit("crosscheck", "pending")
        try:
            report, loaded = run_loaded_audit(
                mode="crosscheck", project=str(project_path), bom=bom, source=source, bridge=client,
                llm=llm, lang=lang)
            summary = report["summary"]
            status = ("fail" if summary["errors"] else
                      "warn" if (summary["warnings"] or summary["infos"]) else "ok")
            tasks.append(_task("crosscheck", tr("check.crosscheck"), status,
                               f"{summary['errors']} error(s), "
                               f"{summary['warnings']} warning(s), "
                               f"source={report['source']['used']}", summary))
        except HwAuditError as exc:
            tasks.append(_task("crosscheck", tr("check.crosscheck"), "fail", exc.message.get(lang) or str(exc)))
        emit("crosscheck", tasks[-1]["status"])

        tasks.append(_circuit_lint(project_path))

        if include_drc:
            emit("drc", "pending")
            try:
                from .actions import drc as drc_action

                drc = drc_action.inspect_drc(client)
                tasks.append(_task("drc", tr("check.drc"), "ok" if drc.get("ok") else "warn",
                                   f"state={drc.get('state')} violations={drc.get('totalCount', 0)}", drc))
            except HwAuditError as exc:
                tasks.append(_task("drc", tr("check.drc"), "skip", exc.message.get(lang) or str(exc)))
            emit("drc", tasks[-1]["status"])

    counts = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
    for task in tasks:
        counts[task["status"]] = counts.get(task["status"], 0) + 1
    overall = "fail" if counts["fail"] else ("warn" if counts["warn"] else "ok")
    findings = report.get("findings") if report else []
    return {
        "schema": "hw-audit.check/v1",
        "tool": {"name": "hw-audit", "version": __version__},
        "workspace": str(root),
        "project": str(project_path) if project_path else None,
        "overall": overall,
        "counts": counts,
        "tasks": tasks,
        "report": report,
        "findings": findings,
        "fixable": [finding for finding in (findings or []) if finding.get("repair_options")],
        "exitCode": 1 if counts["fail"] else 0,
        "next": _next_steps(project_path, counts, findings),
    }


def _next_steps(project: Path | None, counts: dict[str, int], findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    if project is None:
        steps.append({"zh": "把 .eprj3 工程文件夹或 .epro2 文件拖进终端，或运行 hw-audit shell 后 /open <路径>。",
                      "en": "Drag an .eprj3 folder or .epro2 file into the terminal, or run `hw-audit shell` and `/open <path>`."})
    if counts.get("warn", 0):
        steps.append({"zh": "查看警告并决定是否修复；写操作默认 dry-run。",
                      "en": "Review warnings; writes are dry-run by default."})
    if findings:
        steps.append({"zh": "运行 hw-audit fix --all 预览修复，再加 --confirm 执行；或使用 shell 的 /fix。",
                      "en": "Run `hw-audit fix --all` to preview repairs, then add `--confirm`; or use `/fix` in the shell."})
    steps.append({"zh": "运行 hw-audit led \"5V 红色 LED 10mA\" 生成一个 LED 工程。",
                  "en": "Run `hw-audit led \"5V red LED 10mA\"` to generate an LED project."})
    return steps


def render_check(payload: dict[str, Any], lang: str = "en") -> str:
    """Plain text (the CLI wraps it with the pretty renderer)."""
    code = "zh" if str(lang).lower().startswith("zh") else "en"
    lines = [f"check-all  overall={payload['overall']}  "
             f"ok={payload['counts'].get('ok', 0)} warn={payload['counts'].get('warn', 0)} "
             f"fail={payload['counts'].get('fail', 0)} skip={payload['counts'].get('skip', 0)}"]
    for task in payload["tasks"]:
        lines.append(f"  [{task['status']:<4}] {task['title'][code]}: {task['detail']}")
    return "\n".join(lines)


__all__ = ["render_check", "run_check"]
