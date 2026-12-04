"""PCB auto-routing through the official ``pcb_Document.autoRouting`` API.

Dry-run is an analysis of the nets that would be routed (pad counts, ignored nets, constraints) plus an explicit
note that it is *not* a simulated routing result, because the official API has no preview mode. With confirmation
the call runs, its real result is returned, and DRC is checked afterwards. The router has no rollback, so the result
says so and recommends working on a copy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..errors import ActionError
from ..i18n import tr
from ..audit.live import snapshot_live
from . import common

ROUTE_CODE = """
const result = await eda.pcb_Document.autoRouting(%(props)s);
return { result };
"""


def analyze(client: BridgeClient, endpoint: BridgeEndpoint | None = None, *,
            nets: list[str] | None = None, layers: list[int] | None = None) -> dict[str, Any]:
    probe = common.probe(client, endpoint)
    checks = probe.get("checks") or {}
    if not checks.get("pcb_Document.autoRouting"):
        raise ActionError("action.unsupported", methods="pcb_Document.autoRouting")
    snapshot, warnings = snapshot_live(client, endpoint, include_bom=False)
    all_nets = sorted(snapshot.pcb.nets) if snapshot.pcb is not None else sorted(common.net_names(client, endpoint))
    pads: dict[str, int] = {}
    if snapshot.pcb is not None:
        for pad in snapshot.pcb.pads():
            if pad.net:
                pads[pad.net] = pads.get(pad.net, 0) + 1
    if nets:
        selected = list(dict.fromkeys(str(net) for net in nets if net))
        unknown = [net for net in selected if net not in all_nets]
        selected = [net for net in selected if net in all_nets]
    else:
        selected, unknown = list(all_nets), []
    ignored = [net for net in all_nets if net not in selected]
    risk = []
    for net in selected:
        if pads.get(net, 0) <= 1:
            risk.append({"net": net, "reason": tr("route.risk_single_pad")})
    if not selected:
        raise ActionError("route.no_nets")
    return {
        "nets": selected,
        "ignored": ignored,
        "unknown": unknown,
        "allNets": all_nets,
        "layers": layers or [],
        "layersUnverified": bool(layers),
        "pads": {net: pads.get(net, 0) for net in selected},
        "risks": risk,
        "warnings": warnings,
        "note": tr("route.preview_note"),
    }


def route(client: BridgeClient, endpoint: BridgeEndpoint | None = None, *, nets: list[str] | None = None,
          layers: list[int] | None = None, confirm: bool = False, journal_path: Path | None = None) -> dict[str, Any]:
    preview = analyze(client, endpoint, nets=nets, layers=layers)
    result: dict[str, Any] = {"preview": preview, "routing": None, "drc": None,
                              "journal": str(journal_path) if journal_path else None,
                              "irreversible": True}
    if not confirm:
        result.update({"ok": True, "mode": "dry_run", "message": tr("route.dry_run")})
        return result

    props: dict[str, Any] = {}
    if preview["ignored"]:
        props["ignoreNets"] = preview["ignored"]
    if layers:
        props["layers"] = layers
    code = ROUTE_CODE % {"props": json.dumps(props, ensure_ascii=False) if props else ""}
    common.journal(journal_path, "route_begin", nets=preview["nets"], layers=layers or [])
    try:
        reply = client.execute(code, endpoint, write=True, timeout=960)
    except Exception as exc:  # noqa: BLE001 - the caller needs the failure, not a crash
        result.update({"ok": False, "mode": "failed", "message": tr("route.failed", reason=str(exc)[:300])})
        common.journal(journal_path, "route_failed", reason=str(exc)[:300])
        return result
    routing = reply.get("result") if isinstance(reply.get("result"), dict) else reply
    result["routing"] = routing
    total = routing.get("totalNetsCount")
    success = routing.get("successNetsCount")
    result["successRate"] = (success / total) if isinstance(total, (int, float)) and total else None
    try:
        from ..audit.live import live_drc

        result["drc"] = live_drc(client, endpoint)
    except Exception as exc:  # noqa: BLE001 - DRC status is additional evidence, not the routing result
        result["drc"] = {"error": str(exc)[:200]}
    ok = bool(routing.get("success"))
    result.update({"ok": ok, "mode": "applied" if ok else "failed",
                   "message": tr("route.done", success=success, total=total) if ok
                   else tr("route.incomplete", failed=", ".join(routing.get("failedNets") or []) or "-")})
    common.journal(journal_path, "route_committed" if ok else "route_incomplete", routing=routing)
    return result
