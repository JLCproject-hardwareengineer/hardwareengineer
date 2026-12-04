"""Error types. Every user-facing error carries an i18n key so the CLI and IDE can render zh/en."""

from __future__ import annotations

from typing import Any


class HwAuditError(Exception):
    code = "error"
    exit_code = 2

    def __init__(self, key: str, **params: Any) -> None:
<<<<<<< HEAD
        # Bare keys (``file_missing``) are error-catalog entries; dotted keys (``action.unsupported``) are already
        # fully qualified. Normalising here keeps every call site short without duplicating the ``error.`` prefix.
        self.key = key if "." in key else f"error.{key}"
=======
        self.key = key
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
        self.params = params
        super().__init__(key)

    def to_dict(self) -> dict[str, Any]:
        from .i18n import tr

        return {"code": self.code, "key": self.key, "message": tr(self.key, **self.params)}


class ConfigError(HwAuditError):
    code = "config_error"


class ParseError(HwAuditError):
    code = "parse_error"


class PathForbiddenError(HwAuditError):
    code = "path_forbidden"


class ProjectNotFoundError(HwAuditError):
    code = "project_not_found"


class BridgeUnavailable(HwAuditError):
    code = "bridge_unavailable"
    exit_code = 3


class BridgeProtocolError(HwAuditError):
    code = "bridge_protocol_error"
    exit_code = 3


class BridgeTimeout(HwAuditError):
    code = "bridge_timeout"
    exit_code = 3


class BridgeExecutionError(HwAuditError):
    code = "bridge_execution_error"
    exit_code = 3


class PreflightError(HwAuditError):
    code = "preflight_failed"
    exit_code = 3


class RepairError(HwAuditError):
    code = "repair_error"
    exit_code = 4


class ActionError(HwAuditError):
    code = "action_error"
    exit_code = 5


class FindingNotFoundError(HwAuditError):
    code = "finding_not_found"
