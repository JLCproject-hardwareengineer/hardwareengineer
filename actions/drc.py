"""DRC inspection and conservative repair planning.

Only one class of DRC violation is repaired automatically: a track whose measured width is below the minimum in the
*currently active* rule configuration, where the rule shape and the primitive width can both be read back. Clearance,
isolated copper, unknown rule shapes, unknown targets and incomplete DRC results are returned as
``MANUAL_REVIEW_REQUIRED`` and are never written.

Every API name used here comes from the official EasyEDA Pro reference:
``pcb_Drc.checkDetailed``, ``pcb_Drc.getCurrentRuleConfiguration``, ``pcb_Drc.getCurrentRuleConfigurationName``,
``pcb_PrimitiveLine.get``, ``pcb_PrimitiveLine.modify`` and the documented ``getState_*`` getters.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..i18n import tr
from ..repair.plans import RepairAction

DRC_JS = """
let result;
try {
  const drc = await eda.pcb_Drc.checkDetailed({ includeGroups: true });
  const all = drc.violations || [];
  result = {
    state: drc.state ?? null, failedItems: drc.failedItems ?? null, totalCount: drc.totalCount ?? null,
    checkedAt: drc.checkedAt ?? null, groups: drc.groups || [], truncated: all.length > 500,
    violations: all.slice(0, 500).map(v => ({
      globalIndex: v.globalIndex ?? null, errorType: v.errorType ?? null, ruleName: v.ruleName ?? null,
      obj1: v.obj1 ?? null, obj1Type: v.obj1Type ?? null, obj2: v.obj2 ?? null, obj2Type: v.obj2Type ?? null,
      layerIds: v.layerIds || [], position: v.position ?? null, explanation: v.explanation ?? null,
      clearance: v.clearance ?? null, minDistance: v.minDistance ?? null,
    })),
  };
} catch (err) {
  const message = String(err && err.message ? err.message : err);
  result = { error: message, state: /INCOMPLETE/i.test(message) ? 'incomplete' : 'unknown',
             failedItems: null, totalCount: null, violations: [] };
}
return result;
"""

RULE_JS = """
let config = null, name = null, error = null;
try {
  if (eda.pcb_Drc && typeof eda.pcb_Drc.getCurrentRuleConfiguration === 'function') {
    config = await eda.pcb_Drc.getCurrentRuleConfiguration();
  }
} catch (err) { error = String(err && err.message ? err.message : err); }
try {
  if (eda.pcb_Drc && typeof eda.pcb_Drc.getCurrentRuleConfigurationName === 'function') {
    name = await eda.pcb_Drc.getCurrentRuleConfigurationName();
  }
} catch (err) { name = null; }
return { config: config ?? null, name: name ?? null, error: error };
"""

LINE_JS_TEMPLATE = """
const ids = {ids};
const out = {{}};
for (const id of ids) {{
  try {{
    const line = await eda.pcb_PrimitiveLine.get(id);
    out[id] = line ? {{
      id: typeof line.getState_PrimitiveId === 'function' ? line.getState_PrimitiveId() : id,
      width: typeof line.getState_LineWidth === 'function' ? line.getState_LineWidth() : null,
      startX: typeof line.getState_StartX === 'function' ? line.getState_StartX() : null,
      startY: typeof line.getState_StartY === 'function' ? line.getState_StartY() : null,
      endX: typeof line.getState_EndX === 'function' ? line.getState_EndX() : null,
      endY: typeof line.getState_EndY === 'function' ? line.getState_EndY() : null,
    }} : null;
  }} catch (err) {{
    out[id] = {{ error: String(err && err.message ? err.message : err) }};
  }}
}}
return {{ lines: out }};
"""

WIDTH_MARKERS = ("width", "线宽", "track width", "trace width", "minwidth", "min width", "线宽不足")
CLEARANCE_MARKERS = ("clearance", "spacing", "间距", "safe spacing", "creepage", "爬电")
COPPER_MARKERS = ("isolated", "孤铜", "copper", "铜皮", "铺铜")
LINE_TYPE_MARKERS = ("line", "track", "走线", "导线", "线段")


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(*values: Any) -> str:
    return " ".join(str(value) for value in values if value not in (None, "")).lower()


def normalize_drc(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize an ``IPCB_DrcResult`` reply without treating an incomplete result as a pass."""
    violations = [v for v in (raw.get("violations") or []) if isinstance(v, dict)]
    state = str(raw.get("state") or "unknown").lower()
    failed = raw.get("failedItems")
    try:
        failed_items = int(failed) if failed is not None else None
    except (TypeError, ValueError):
        failed_items = None
    incomplete = state == "incomplete" or bool(failed_items and failed_items > 0)
    if incomplete:
        verdict = "incomplete"
    elif state == "passed" and not violations:
        verdict = "passed"
    elif violations or state == "failed":
        verdict = "failed"
    else:
        verdict = "unknown"
    return {
        "state": state,
        "verdict": verdict,
        "ok": verdict == "passed",
        "failedItems": failed_items,
        "totalCount": raw.get("totalCount"),
        "checkedAt": raw.get("checkedAt"),
        "groups": raw.get("groups") or [],
        "truncated": bool(raw.get("truncated")),
        "error": raw.get("error"),
        "violations": [normalize_violation(v) for v in violations],
    }


def normalize_violation(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "global_index": str(v.get("globalIndex") if v.get("globalIndex") is not None else ""),
        "error_type": v.get("errorType"),
        "rule_name": v.get("ruleName"),
        "obj1": v.get("obj1"),
        "obj1_type": v.get("obj1Type"),
        "obj2": v.get("obj2"),
        "obj2_type": v.get("obj2Type"),
        "layer_ids": [value for value in (v.get("layerIds") or []) if value is not None],
        "position": v.get("position"),
        "explanation": v.get("explanation"),
        "clearance": v.get("clearance"),
        "min_distance": v.get("minDistance"),
    }


def inspect_drc(client: Any, endpoint: Any = None) -> dict[str, Any]:
    return normalize_drc(client.execute(DRC_JS, endpoint, timeout=60))


def read_rule_config(client: Any, endpoint: Any = None) -> dict[str, Any]:
    reply = client.execute(RULE_JS, endpoint, timeout=30)
    return reply if isinstance(reply, dict) else {}


def extract_track_minima(raw: dict[str, Any]) -> dict[str, Any]:
    """Find ``track.content[].stroMin`` in the live rule configuration by shape, not by a guessed schema.

    Returns the per-layer minimum, whether at least one track rule was found, and layers whose active rules disagree.
    A disagreement is not resolved by guessing; those layers become manual review.
    """
    config = raw.get("config") if isinstance(raw, dict) else None
    found: list[tuple[int, float]] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 8 or not isinstance(node, dict):
            return
        track = node.get("track")
        if isinstance(track, dict) and isinstance(track.get("content"), list):
            for item in track["content"]:
                if not isinstance(item, dict):
                    continue
                layer = _num(item.get("layerId"))
                minimum = _num(item.get("stroMin"))
                if layer is None or minimum is None or not float(layer).is_integer():
                    continue
                found.append((int(layer), minimum))
        for value in node.values():
            walk(value, depth + 1)

    walk(config)
    minima: dict[int, float] = {}
    ambiguous: set[int] = set()
    for layer, minimum in found:
        if layer in minima and abs(minima[layer] - minimum) > 1e-9:
            ambiguous.add(layer)
        minima[layer] = min(minima.get(layer, minimum), minimum)
    for layer in ambiguous:
        minima.pop(layer, None)
    return {
        "minima": minima,
        "verified": bool(found),
        "ambiguousLayers": sorted(ambiguous),
        "ruleConfiguration": raw.get("name"),
        "error": raw.get("error"),
    }


def collect_line_ids(violations: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for violation in violations:
        for obj, obj_type in ((violation.get("obj1"), violation.get("obj1_type")),
                              (violation.get("obj2"), violation.get("obj2_type"))):
            if not obj:
                continue
            if obj_type and not any(marker in str(obj_type).lower() for marker in LINE_TYPE_MARKERS):
                continue
            text = str(obj)
            if text not in ids:
                ids.append(text)
    return ids[:100]


def read_lines(client: Any, ids: list[str], endpoint: Any = None) -> dict[str, Any]:
    if not ids:
        return {}
    code = LINE_JS_TEMPLATE.format(ids=json.dumps(ids))
    reply = client.execute(code, endpoint, timeout=60)
    lines = reply.get("lines") if isinstance(reply, dict) else None
    return lines if isinstance(lines, dict) else {}


def _manual(violation: dict[str, Any], reason_key: str, **params: Any) -> dict[str, Any]:
    return {
        "globalIndex": violation.get("global_index"),
        "ruleName": violation.get("rule_name"),
        "errorType": violation.get("error_type"),
        "obj1": violation.get("obj1"),
        "obj2": violation.get("obj2"),
        "explanation": violation.get("explanation"),
        "reason": tr(reason_key, **params),
    }


def build_drc_plan(violations: list[dict[str, Any]], lines: dict[str, Any], minima: dict[int, float],
                   rules_verified: bool) -> dict[str, Any]:
    """Pure planner: only width violations with a measured line and an active per-layer minimum become actions."""
    actions: list[RepairAction] = []
    manual: list[dict[str, Any]] = []
    for violation in violations:
        text = _text(violation.get("error_type"), violation.get("rule_name"), violation.get("explanation"))
        if any(marker in text for marker in CLEARANCE_MARKERS):
            manual.append(_manual(violation, "drc.reason.clearance"))
            continue
        if any(marker in text for marker in COPPER_MARKERS):
            manual.append(_manual(violation, "drc.reason.copper"))
            continue
        if not any(marker in text for marker in WIDTH_MARKERS):
            manual.append(_manual(violation, "drc.reason.manual_rule"))
            continue
        if not rules_verified or not minima:
            manual.append(_manual(violation, "drc.reason.rule_unknown"))
            continue
        layer_ids = violation.get("layer_ids") or []
        layer = None
        if layer_ids:
            value = _num(layer_ids[0])
            if value is not None and float(value).is_integer():
                layer = int(value)
        if layer is None or layer not in minima:
            manual.append(_manual(violation, "drc.reason.layer_unknown", layer=layer))
            continue
        minimum = minima[layer]
        candidates: list[tuple[str, float]] = []
        for obj, obj_type in ((violation.get("obj1"), violation.get("obj1_type")),
                              (violation.get("obj2"), violation.get("obj2_type"))):
            if not obj:
                continue
            if obj_type and not any(marker in str(obj_type).lower() for marker in LINE_TYPE_MARKERS):
                continue
            info = lines.get(str(obj))
            if not isinstance(info, dict) or info.get("error"):
                continue
            width = _num(info.get("width"))
            if width is None:
                continue
            if width < minimum - 1e-9:
                candidates.append((str(obj), width))
        if not candidates:
            manual.append(_manual(violation, "drc.reason.not_reproducible", minimum=minimum))
            continue
        for obj, width in candidates:
            global_index = violation.get("global_index") or f"{violation.get('rule_name') or 'width'}:{obj}"
            actions.append(RepairAction(
                id=f"drc:{global_index}:{obj}",
                kind="set_line_width",
                target={"line_id": obj, "layer_id": layer, "global_index": global_index,
                        "rule_name": violation.get("rule_name")},
                before=width,
                after=minimum,
                evidence={
                    "global_index": violation.get("global_index"), "rule_name": violation.get("rule_name"),
                    "error_type": violation.get("error_type"), "explanation": violation.get("explanation"),
                    "line_id": obj, "layer_id": layer, "line_width": width, "min_width": minimum,
                    "position": violation.get("position"),
                },
                description=tr("repair.desc.set_line_width", line=obj, before=width, after=minimum),
                executable=True, reversible=True, channel="live", tags=["drc", "track_width"],
            ))
    return {
        "actions": actions,
        "manualReview": manual,
        "summary": {
            "violations": len(violations),
            "planned": len(actions),
            "manualReview": len(manual),
            "rulesVerified": rules_verified,
            "layersWithMinimum": sorted(minima),
        },
    }


def plan_to_dict(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "actions": [action.to_dict() for action in plan.get("actions") or []],
        "manualReview": plan.get("manualReview") or [],
        "summary": plan.get("summary") or {},
    }
