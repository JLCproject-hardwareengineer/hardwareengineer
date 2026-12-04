"""Confirm-gated repair execution with per-step verification, automatic rollback and a JSONL transaction journal.

Flow: dry-run returns the plan only. With confirm=True each action is (1) precondition-checked against the value it
was planned from, (2) written, (3) read back and verified, and finally (4) validated by a caller-supplied
revalidation (normally: re-run the audit and confirm the finding is gone). Any failure rolls back the completed
steps in reverse order and reports rollback errors explicitly instead of hiding them.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..i18n import tr
from .backends import RepairBackend
from .plans import RepairAction


@dataclass
class ApplyResult:
    ok: bool
    mode: str
    plan: list[dict[str, Any]]
    applied: list[str] = field(default_factory=list)
    rolled_back: list[str] = field(default_factory=list)
    rollback_errors: list[dict[str, Any]] = field(default_factory=list)
    failed: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    journal: str | None = None
    message: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "mode": self.mode, "dryRun": self.mode == "dry_run", "plan": self.plan,
            "applied": self.applied, "rolledBack": self.rolled_back, "rollbackErrors": self.rollback_errors,
            "failed": self.failed, "validation": self.validation, "journal": self.journal,
            "message": self.message,
        }


class Journal:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **data: Any) -> None:
        if self.path is None:
            return
        line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **data}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


def _same(a: Any, b: Any) -> bool:
    norm = lambda v: None if v in (None, "") else str(v)  # noqa: E731
    return norm(a) == norm(b)


def _rollback(executed: list[tuple[RepairAction, Any]], backend: RepairBackend, journal: Journal,
              result: ApplyResult) -> None:
    for action, before in reversed(executed):
        try:
            backend.write(action, before)
            if not backend.verify(action, before):
                raise RuntimeError("rollback verification failed")
            result.rolled_back.append(action.id)
            journal.write("rollback", action=action.id, restored=before)
        except Exception as exc:  # noqa: BLE001 - surfaced to the caller, never swallowed
            result.rollback_errors.append({"action": action.id, "reason": str(exc)[:200]})
            journal.write("rollback_failed", action=action.id, reason=str(exc)[:200])


def apply_repairs(actions: list[RepairAction], backend: RepairBackend, *, confirm: bool = False,
                  journal_path: Path | None = None,
                  revalidate: Callable[[], tuple[bool, dict[str, Any]]] | None = None) -> ApplyResult:
    plan = [a.to_dict() for a in actions]
    journal = Journal(journal_path)
    result = ApplyResult(ok=True, mode="dry_run", plan=plan, journal=str(journal_path) if journal_path else None)
    if not confirm:
        result.message = tr("repair.result.dry_run")
        return result
    blocked = [a for a in actions if not a.executable]
    if blocked:
        result.ok, result.mode = False, "rejected"
        result.failed = {"actions": [a.id for a in blocked], "reason": blocked[0].reason}
        result.message = tr("repair.result.rejected")
        return result
    journal.write("begin", actions=[a.id for a in actions], channel=backend.channel)
    executed: list[tuple[RepairAction, Any]] = []
    for action in actions:
        try:
            before = backend.read(action)
        except Exception as exc:  # noqa: BLE001
            result.ok, result.mode = False, "failed"
            result.failed = {"action": action.id, "stage": "read", "reason": str(exc)[:200]}
            result.message = tr("repair.result.failed")
            journal.write("failed", **result.failed)
            return result
        if not _same(before, action.before):
            result.ok, result.mode = False, "rejected"
            result.failed = {"action": action.id, "stage": "precondition", "expected": action.before,
                             "found": before}
            result.message = tr("repair.result.precondition")
            journal.write("precondition_failed", **result.failed)
            return result
        journal.write("apply", action=action.id, before=before, after=action.after)
        executed.append((action, before))
        try:
            backend.write(action, action.after)
            if not backend.verify(action, action.after):
                raise RuntimeError("read-back does not match the requested value")
            result.applied.append(action.id)
        except Exception as exc:  # noqa: BLE001
            result.ok, result.mode = False, "failed"
            result.failed = {"action": action.id, "stage": "write", "reason": str(exc)[:200]}
            _rollback(executed, backend, journal, result)
            result.message = tr("repair.result.rolled_back" if not result.rollback_errors
                                else "repair.result.rollback_incomplete")
            journal.write("failed", **result.failed)
            return result
    if revalidate is not None:
        try:
            ok, detail = revalidate()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, {"error": str(exc)[:200]}
        result.validation = detail
        if not ok:
            result.ok, result.mode = False, "failed"
            result.failed = {"stage": "validation", "detail": detail}
            _rollback(executed, backend, journal, result)
            result.message = tr("repair.result.validation_failed")
            journal.write("validation_failed", detail=detail)
            return result
    result.mode = "applied"
    result.message = tr("repair.result.applied", count=len(result.applied))
    journal.write("committed", applied=result.applied)
    return result
