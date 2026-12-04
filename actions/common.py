"""Shared plumbing for the live action plane (draw / route / panel).

Actions run only after an explicit confirmation. Every action first probes the real client API, refuses to run when a
required method is missing, and records a JSONL journal entry. Nothing here guesses an EDA method name: the exact
names come from the official EasyEDA Pro API reference.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..audit.live import probe_capabilities
from ..bridge.gateway import BridgeClient, BridgeEndpoint
<<<<<<< HEAD
from ..errors import ActionError, HwAuditError
=======
from ..errors import ActionError
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
from ..i18n import tr

SCHEMATIC_STATE_CODE = """
const comps = await eda.sch_PrimitiveComponent.getAll();
const components = comps.map(c => ({
  id: c.getState_PrimitiveId(),
  designator: typeof c.getState_Designator === 'function' ? (c.getState_Designator() || null) : null,
  x: typeof c.getState_X === 'function' ? c.getState_X() : null,
  y: typeof c.getState_Y === 'function' ? c.getState_Y() : null,
  rotation: typeof c.getState_Rotation === 'function' ? c.getState_Rotation() : null,
  mirror: typeof c.getState_Mirror === 'function' ? c.getState_Mirror() : null,
  net: typeof c.getState_Net === 'function' ? (c.getState_Net() || null) : null,
  componentType: typeof c.getState_ComponentType === 'function' ? c.getState_ComponentType() : null,
}));
const wires = (await eda.sch_PrimitiveWire.getAll()).map(w => ({
  id: w.getState_PrimitiveId(),
  net: typeof w.getState_Net === 'function' ? (w.getState_Net() || null) : null,
  line: typeof w.getState_Line === 'function' ? w.getState_Line() : null,
}));
return { components, wires };
"""

NET_NAMES_CODE = """
const names = await eda.pcb_Net.getAllNetsName();
return { nets: Array.isArray(names) ? names : [] };
"""


def probe(client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    try:
        return probe_capabilities(client, endpoint)
<<<<<<< HEAD
    except HwAuditError:
        # Bridge/protocol failures keep their own exit code (3) instead of becoming a generic action error.
        raise
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    except Exception as exc:  # noqa: BLE001
        raise ActionError("action.capability_failed", reason=str(exc)[:200]) from exc


def ensure(checks: dict[str, bool], required: dict[str, str]) -> None:
    """Raise when a required capability is missing. ``required`` maps API name → action description."""
    missing = [name for name in required if not checks.get(name)]
    if missing:
        raise ActionError("action.unsupported", methods=", ".join(missing))


def execute(client: BridgeClient, code: str, endpoint: BridgeEndpoint | None = None, *,
            write: bool = False, timeout: float | None = None) -> dict[str, Any]:
    return client.execute(code, endpoint, write=write, timeout=timeout)


def schematic_state(client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    reply = execute(client, SCHEMATIC_STATE_CODE, endpoint, timeout=30)
    components = reply.get("components") if isinstance(reply.get("components"), list) else []
    wires = reply.get("wires") if isinstance(reply.get("wires"), list) else []
    return {"components": components, "wires": wires}


def net_names(client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> list[str]:
    reply = execute(client, NET_NAMES_CODE, endpoint, timeout=30)
    return [str(value) for value in reply.get("nets") or [] if value]


def points(line: Any) -> list[tuple[float, float]]:
    if not isinstance(line, list):
        return []
    out: list[tuple[float, float]] = []
    if line and isinstance(line[0], (list, tuple)):
        for item in line:
            if len(item) >= 2:
                out.append((float(item[0]), float(item[1])))
    else:
        for index in range(0, len(line) - 1, 2):
            out.append((float(line[index]), float(line[index + 1])))
    return out


def same_points(left: Any, right: Any, tolerance: float = 1e-6) -> bool:
    a, b = points(left), points(right)
    if len(a) != len(b):
        return False
    return all(abs(x1 - x2) <= tolerance and abs(y1 - y2) <= tolerance for (x1, y1), (x2, y2) in zip(a, b))


def same_position(x1: Any, y1: Any, x2: Any, y2: Any, tolerance: float = 1e-6) -> bool:
    try:
        return abs(float(x1) - float(x2)) <= tolerance and abs(float(y1) - float(y2)) <= tolerance
    except (TypeError, ValueError):
        return False


def journal(path: Path | None, event: str, **data: Any) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **data}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


def result(mode: str, *, ok: bool, message_key: str, **params: Any) -> dict[str, Any]:
    return {"ok": ok, "mode": mode, "message": tr(message_key, **params)}
