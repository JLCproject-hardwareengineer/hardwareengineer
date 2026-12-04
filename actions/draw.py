"""Declarative schematic drawing (`hw-audit draw`).

The plan is validated against a closed JSON Schema before anything touches the editor. A dry run resolves devices,
detects designator/position/wire duplicates and reports which operations are ready, already present, conflicting or
unsupported. Only ``confirm=True`` executes; execution is verified by reading the schematic back and is rolled back
(by deleting the primitives created in this run) when a later step or the read-back fails.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..errors import ActionError
from ..i18n import tr
from . import common

DRAW_SCHEMA_ID = "hw-audit.draw/v1"
IDENTIFICATIONS = ("Power", "Ground", "AnalogGround", "ProtectGround")

DEVICE_PROPERTIES: dict[str, Any] = {
    "libraryUuid": {"type": "string", "minLength": 1},
    "deviceUuid": {"type": "string", "minLength": 1},
    "lcsc": {"type": "string", "minLength": 1},
    "x": {"type": "number"},
    "y": {"type": "number"},
    "rotation": {"type": "number"},
    "mirror": {"type": "boolean"},
    "addIntoBom": {"type": "boolean"},
    "addIntoPcb": {"type": "boolean"},
    "subPartName": {"type": "string"},
    "designator": {"type": "string", "minLength": 1},
    "symbol": {
        "type": "object",
        "properties": {"uuid": {"type": "string"}, "libraryUuid": {"type": "string"}},
        "required": ["uuid"],
        "additionalProperties": False,
    },
}

DRAW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "schema": {"type": "string"},
        "name": {"type": "string"},
        "operations": {
            "type": "array",
            "minItems": 1,
            "maxItems": 200,
            "items": {
                "oneOf": [
                    {
                        "type": "object",
                        "properties": {"op": {"const": "place_component"}, **DEVICE_PROPERTIES},
                        "required": ["op", "x", "y"],
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "properties": {
                            "op": {"const": "place_wire"},
                            "net": {"type": "string"},
                            "line": {
                                "oneOf": [
                                    {"type": "array", "items": {"type": "number"}, "minItems": 4},
                                    {"type": "array", "minItems": 1,
                                     "items": {"type": "array", "items": {"type": "number"}, "minItems": 4}},
                                ]
                            },
                            "color": {"type": ["string", "null"]},
                            "lineWidth": {"type": ["number", "null"]},
                        },
                        "required": ["op", "line"],
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "properties": {
                            "op": {"const": "set_net_label"},
                            "net": {"type": "string", "minLength": 1},
                            "identification": {"type": "string", "enum": list(IDENTIFICATIONS)},
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "rotation": {"type": "number"},
                            "mirror": {"type": "boolean"},
                        },
                        "required": ["op", "net", "x", "y"],
                        "additionalProperties": False,
                    },
                ]
            },
        },
    },
    "required": ["operations"],
    "additionalProperties": False,
}

VALIDATOR = Draft202012Validator(DRAW_SCHEMA)

CREATE_COMPONENT = """
const component = %(component)s;
const comp = await eda.sch_PrimitiveComponent.create(
  component, %(x)s, %(y)s, %(sub_part)s, %(rotation)s, %(mirror)s, %(bom)s, %(pcb)s
);
if (!comp) return { ok: false, reason: 'create_returned_undefined' };
const id = comp.getState_PrimitiveId();
%(rename)s
const after = await eda.sch_PrimitiveComponent.get(id);
return {
  ok: true, id,
  designator: after && typeof after.getState_Designator === 'function' ? (after.getState_Designator() || null) : null,
  x: after && typeof after.getState_X === 'function' ? after.getState_X() : null,
  y: after && typeof after.getState_Y === 'function' ? after.getState_Y() : null,
  rotation: after && typeof after.getState_Rotation === 'function' ? after.getState_Rotation() : null,
};
"""

CREATE_WIRE = """
const wire = await eda.sch_PrimitiveWire.create(%(line)s, %(net)s, %(color)s, %(width)s);
if (!wire) return { ok: false, reason: 'create_returned_undefined' };
return { ok: true, id: wire.getState_PrimitiveId(),
         net: typeof wire.getState_Net === 'function' ? (wire.getState_Net() || null) : null,
         line: typeof wire.getState_Line === 'function' ? wire.getState_Line() : null };
"""

CREATE_FLAG = """
const flag = await eda.sch_PrimitiveComponent.createNetFlag(
  %(identification)s, %(net)s, %(x)s, %(y)s, %(rotation)s, %(mirror)s
);
if (!flag) return { ok: false, reason: 'create_returned_undefined' };
return { ok: true, id: flag.getState_PrimitiveId(),
         net: typeof flag.getState_Net === 'function' ? (flag.getState_Net() || null) : null };
"""

DELETE_CODE = """
const ids = %(ids)s;
const kind = %(kind)s;
const target = kind === 'wire' ? eda.sch_PrimitiveWire : eda.sch_PrimitiveComponent;
const ok = await target.delete(ids);
return { ok: !!ok, ids };
"""

RESOLVE_LCSC = """
const item = await eda.lib_Device.getByLcscIds(%(lcsc)s, %(library)s, false);
return { device: item ?? null };
"""

GET_DEVICE = """
const item = await eda.lib_Device.get(%(uuid)s, %(library)s);
return { device: item ?? null };
"""


def load_plan(path: str | Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ActionError("action.plan_unreadable", path=str(path), reason=str(exc)[:200]) from exc
    except json.JSONDecodeError as exc:
        raise ActionError("action.plan_invalid_json", path=str(path), reason=exc.msg) from exc
    if not isinstance(raw, dict):
        raise ActionError("action.plan_invalid", reason="root must be an object")
    errors = sorted(VALIDATOR.iter_errors(raw), key=lambda error: list(error.absolute_path))
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "<root>"
        raise ActionError("action.plan_invalid", reason=f"{location}: {first.message}")
    for index, operation in enumerate(raw["operations"], start=1):
        if operation["op"] == "place_component":
            if not (operation.get("deviceUuid") or operation.get("lcsc")):
                raise ActionError("action.plan_invalid",
                                  reason=f"operations[{index}]: deviceUuid or lcsc is required")
            if operation.get("deviceUuid") and not operation.get("libraryUuid"):
                raise ActionError("action.plan_invalid",
                                  reason=f"operations[{index}]: libraryUuid is required with deviceUuid")
    if raw.get("schema") not in (None, DRAW_SCHEMA_ID):
        raise ActionError("action.plan_version", schema=str(raw.get("schema")), expected=DRAW_SCHEMA_ID)
    return raw


def _component_object(device: dict[str, Any], operation: dict[str, Any]) -> dict[str, Any]:
    symbol = operation.get("symbol")
    if not isinstance(symbol, dict) and isinstance(device.get("symbol"), dict):
        symbol = device["symbol"]
    component: dict[str, Any] = {
        "libraryUuid": str(device.get("libraryUuid") or operation.get("libraryUuid")),
        "uuid": str(device.get("uuid") or operation.get("deviceUuid")),
    }
    if isinstance(symbol, dict) and symbol.get("uuid"):
        component["symbol"] = {"uuid": symbol["uuid"], **({"libraryUuid": symbol["libraryUuid"]}
                                                           if symbol.get("libraryUuid") else {})}
    return component


def _resolve_device(operation: dict[str, Any], client: BridgeClient, endpoint: BridgeEndpoint | None,
                    checks: dict[str, bool]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    warnings: list[dict[str, Any]] = []
    if operation.get("lcsc"):
        if not checks.get("lib_Device.getByLcscIds"):
            raise ActionError("action.unsupported", methods="lib_Device.getByLcscIds")
        reply = common.execute(client, RESOLVE_LCSC % {
            "lcsc": json.dumps(operation["lcsc"]),
            "library": json.dumps(operation["libraryUuid"]) if operation.get("libraryUuid") else "undefined",
        }, endpoint, timeout=30)
        if not isinstance(reply.get("device"), dict):
            raise ActionError("draw.device_not_found", lcsc=operation["lcsc"])
        return reply["device"], warnings
    if operation.get("deviceUuid"):
        if checks.get("lib_Device.get"):
            reply = common.execute(client, GET_DEVICE % {
                "uuid": json.dumps(operation["deviceUuid"]),
                "library": json.dumps(operation["libraryUuid"]),
            }, endpoint, timeout=30)
            device = reply.get("device")
            if not isinstance(device, dict):
                raise ActionError("draw.device_not_found", lcsc=operation["deviceUuid"])
            return device, warnings
        warnings.append({"code": "DEVICE_UNVERIFIED", "message": tr("draw.device_unverified")})
        return {"uuid": operation["deviceUuid"], "libraryUuid": operation["libraryUuid"]}, warnings
    raise ActionError("action.plan_invalid", reason="deviceUuid or lcsc is required")


def _existing_designator(state: dict[str, Any], designator: str) -> dict[str, Any] | None:
    for component in state.get("components") or []:
        if str(component.get("designator") or "").strip().lower() == designator.strip().lower():
            return component
    return None


def _wire_present(state: dict[str, Any], operation: dict[str, Any]) -> bool:
    target_net = (operation.get("net") or "").strip().lower()
    for wire in state.get("wires") or []:
        if (wire.get("net") or "").strip().lower() != target_net:
            continue
        if common.same_points(wire.get("line"), operation.get("line")):
            return True
    return False


def _flag_present(state: dict[str, Any], operation: dict[str, Any]) -> bool:
    net = operation["net"].strip().lower()
    for component in state.get("components") or []:
        if (component.get("net") or "").strip().lower() != net:
            continue
        if common.same_position(component.get("x"), component.get("y"), operation["x"], operation["y"]):
            return True
    return False


def preview(plan: dict[str, Any], client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    probe = common.probe(client, endpoint)
    checks = probe.get("checks") or {}
    state = common.schematic_state(client, endpoint)
    items: list[dict[str, Any]] = []
    for index, operation in enumerate(plan["operations"], start=1):
        op = operation["op"]
        item: dict[str, Any] = {"index": index, "op": op, "status": "ready", "warnings": []}
        try:
            if op == "place_component":
                designator = str(operation.get("designator") or "")
                if designator:
                    item["designator"] = designator
                    existing = _existing_designator(state, designator)
                    if existing is not None:
                        if common.same_position(existing.get("x"), existing.get("y"), operation["x"], operation["y"]):
                            item["status"] = "skip"
                            item["reason"] = tr("draw.already_present", designator=designator)
                            item["primitiveId"] = existing.get("id")
                            items.append(item)
                            continue
                        item["status"] = "conflict"
                        item["reason"] = tr("draw.designator_conflict", designator=designator)
                        items.append(item)
                        continue
                if not checks.get("sch_PrimitiveComponent.create"):
                    raise ActionError("action.unsupported", methods="sch_PrimitiveComponent.create")
                if designator and not checks.get("sch_PrimitiveComponent.modify"):
                    raise ActionError("action.unsupported", methods="sch_PrimitiveComponent.modify")
                device, warnings = _resolve_device(operation, client, endpoint, checks)
                item["warnings"].extend(warnings)
                item["device"] = {"uuid": (device or {}).get("uuid"), "libraryUuid": (device or {}).get("libraryUuid"),
                                  "name": (device or {}).get("name")}
                item["x"], item["y"] = operation["x"], operation["y"]
            elif op == "place_wire":
                if not checks.get("sch_PrimitiveWire.create"):
                    raise ActionError("action.unsupported", methods="sch_PrimitiveWire.create")
                if _wire_present(state, operation):
                    item["status"] = "skip"
                    item["reason"] = tr("draw.wire_present")
                else:
                    item["net"] = operation.get("net")
                    item["points"] = len(common.points(operation.get("line")))
            elif op == "set_net_label":
                if not checks.get("sch_PrimitiveComponent.createNetFlag"):
                    raise ActionError("action.unsupported", methods="sch_PrimitiveComponent.createNetFlag")
                if _flag_present(state, operation):
                    item["status"] = "skip"
                    item["reason"] = tr("draw.flag_present", net=operation["net"])
                else:
                    item["net"] = operation["net"]
                    item["identification"] = operation.get("identification") or "Power"
            else:  # pragma: no cover - guarded by the schema
                item["status"] = "unsupported"
                item["reason"] = tr("action.unsupported", methods=op)
        except ActionError as exc:
            payload = exc.to_dict()
            item["status"] = "unsupported"
            item["reason"] = payload["message"]
        items.append(item)
    return {"capabilities": checks, "items": items, "state": {"components": len(state.get("components") or []),
                                                              "wires": len(state.get("wires") or [])}}


def _rename_snippet(designator: str | None) -> str:
    if not designator:
        return ""
    return ("await eda.sch_PrimitiveComponent.modify(id, { designator: %s });"
            % json.dumps(designator))


def _execute_operation(operation: dict[str, Any], client: BridgeClient,
                       endpoint: BridgeEndpoint | None) -> dict[str, Any]:
    op = operation["op"]
    if op == "place_component":
        component = operation.get("_component") or {
            "libraryUuid": operation["libraryUuid"], "uuid": operation["deviceUuid"]}
        reply = common.execute(client, CREATE_COMPONENT % {
            "component": json.dumps(component, ensure_ascii=False),
            "x": float(operation["x"]), "y": float(operation["y"]),
            "sub_part": json.dumps(operation["subPartName"]) if operation.get("subPartName") else "undefined",
            "rotation": float(operation.get("rotation") or 0),
            "mirror": "true" if operation.get("mirror") else "false",
            "bom": "true" if operation.get("addIntoBom", True) else "false",
            "pcb": "true" if operation.get("addIntoPcb", True) else "false",
            "rename": _rename_snippet(operation.get("designator")),
        }, endpoint, write=True, timeout=60)
        reply["kind"] = "component"
        return reply
    if op == "place_wire":
        reply = common.execute(client, CREATE_WIRE % {
            "line": json.dumps(operation["line"], ensure_ascii=False),
            "net": json.dumps(operation["net"]) if operation.get("net") else "undefined",
            "color": json.dumps(operation["color"]) if operation.get("color") else "undefined",
            "width": float(operation["lineWidth"]) if operation.get("lineWidth") is not None else "undefined",
        }, endpoint, write=True, timeout=60)
        reply["kind"] = "wire"
        return reply
    if op == "set_net_label":
        reply = common.execute(client, CREATE_FLAG % {
            "identification": json.dumps(operation.get("identification") or "Power"),
            "net": json.dumps(operation["net"]),
            "x": float(operation["x"]), "y": float(operation["y"]),
            "rotation": float(operation.get("rotation") or 0),
            "mirror": "true" if operation.get("mirror") else "false",
        }, endpoint, write=True, timeout=60)
        reply["kind"] = "flag"
        return reply
    raise ActionError("action.unsupported", methods=op)


def _rollback(created: list[dict[str, Any]], client: BridgeClient, endpoint: BridgeEndpoint | None,
              journal_path: Path | None, result: dict[str, Any]) -> None:
    for item in reversed(created):
        primitive = item.get("id")
        if not primitive:
            continue
        try:
            reply = common.execute(client, DELETE_CODE % {
                "ids": json.dumps([primitive]), "kind": json.dumps(item.get("kind") or "component")},
                endpoint, write=True, timeout=30)
            if reply.get("ok"):
                result["rolledBack"].append({"index": item.get("index"), "primitiveId": primitive})
                common.journal(journal_path, "draw_rollback", index=item.get("index"), primitiveId=primitive)
            else:
                result["rollbackErrors"].append({"index": item.get("index"), "primitiveId": primitive,
                                                  "reason": "delete returned false"})
        except Exception as exc:  # noqa: BLE001 - surfaced explicitly
            result["rollbackErrors"].append({"index": item.get("index"), "primitiveId": primitive,
                                              "reason": str(exc)[:200]})


def _verify(plan: dict[str, Any], created: list[dict[str, Any]], client: BridgeClient,
            endpoint: BridgeEndpoint | None) -> tuple[bool, list[dict[str, Any]]]:
    state = common.schematic_state(client, endpoint)
    details: list[dict[str, Any]] = []
    ok = True
    for item in created:
        operation = plan["operations"][item["index"] - 1]
        entry = {"index": item["index"], "op": operation["op"], "ok": False}
        if operation["op"] == "place_component":
            existing = _existing_designator(state, str(operation.get("designator") or "")) if operation.get(
                "designator") else next((c for c in state["components"] if c.get("id") == item.get("id")), None)
            entry["ok"] = bool(existing) and (not operation.get("designator") or common.same_position(
                existing.get("x"), existing.get("y"), operation["x"], operation["y"]))
        elif operation["op"] == "place_wire":
            entry["ok"] = _wire_present(state, operation)
        elif operation["op"] == "set_net_label":
            entry["ok"] = _flag_present(state, operation)
        entry["primitiveId"] = item.get("id")
        ok = ok and entry["ok"]
        details.append(entry)
    return ok, details


def apply_plan(plan: dict[str, Any], client: BridgeClient, endpoint: BridgeEndpoint | None = None, *,
               confirm: bool = False, journal_path: Path | None = None) -> dict[str, Any]:
    journal = journal_path
    result: dict[str, Any] = {"plan": plan.get("name") or "draw", "journal": str(journal) if journal else None,
                              "preview": None, "created": [], "skipped": [], "verified": [],
                              "rolledBack": [], "rollbackErrors": []}
    if not confirm:
        result.update({"ok": True, "mode": "dry_run", "message": tr("draw.dry_run")})
        result["preview"] = preview(plan, client, endpoint)
        return result

    result["preview"] = preview(plan, client, endpoint)
    blocked = [item for item in result["preview"]["items"] if item["status"] in ("conflict", "unsupported")]
    if blocked:
        result.update({"ok": False, "mode": "rejected", "message": tr("draw.rejected")})
        return result

    ready = [item for item in result["preview"]["items"] if item["status"] == "ready"]
    result["skipped"] = [{"index": item["index"], "reason": item["reason"]}
                         for item in result["preview"]["items"] if item["status"] == "skip"]
    if not ready:
        result.update({"ok": True, "mode": "applied", "message": tr("draw.already_applied")})
        return result

    common.journal(journal, "draw_begin", plan=result["plan"], operations=[item["index"] for item in ready])
    created: list[dict[str, Any]] = []
    for item in ready:
        operation = plan["operations"][item["index"] - 1]
        if operation["op"] == "place_component" and item.get("device"):
            operation = {**operation, "_component": _component_object(item["device"], operation)}
        try:
            reply = _execute_operation(operation, client, endpoint)
        except Exception as exc:  # noqa: BLE001
            result.update({"ok": False, "mode": "failed", "message": tr("draw.failed", reason=str(exc)[:200])})
            _rollback(created, client, endpoint, journal, result)
            common.journal(journal, "draw_failed", index=item["index"], reason=str(exc)[:200])
            return result
        if not reply.get("ok"):
            result.update({"ok": False, "mode": "failed",
                           "message": tr("draw.failed", reason=str(reply.get("reason") or "unknown"))})
            _rollback(created, client, endpoint, journal, result)
            common.journal(journal, "draw_failed", index=item["index"], reason=str(reply.get("reason")))
            return result
        record = {"index": item["index"], "id": reply.get("id"), "kind": reply.get("kind")}
        created.append(record)
        result["created"].append(record)
        common.journal(journal, "draw_apply", index=item["index"], primitiveId=reply.get("id"),
                       kind=reply.get("kind"))

    ok, details = _verify(plan, created, client, endpoint)
    result["verified"] = details
    if not ok:
        result.update({"ok": False, "mode": "failed", "message": tr("draw.verification_failed")})
        _rollback(created, client, endpoint, journal, result)
        common.journal(journal, "draw_verification_failed", details=details)
        return result
    result.update({"ok": True, "mode": "applied", "message": tr("draw.applied", count=len(created))})
    common.journal(journal, "draw_committed", created=created)
    return result
