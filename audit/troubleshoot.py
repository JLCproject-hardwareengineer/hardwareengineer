"""Evidence-first troubleshooting: merge scan/crosscheck/DRC findings, rank them and attach knowledge citations.

The playbook gives generic, standards-based likely causes and next checks. It never claims that a cause is confirmed;
the finding evidence remains the source of truth.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..knowledge.db import connect, search_knowledge, stats
from ..knowledge.importers import seed_knowledge
from .findings import SEVERITY_RANK
from .normalize import natural_key
from .service import LoadedSnapshot, audit_loaded

RULE_PLAYBOOK: dict[str, dict[str, list[str]]] = {
    "PIN_NET_MISMATCH": {
        "causes": ["A net was renamed on only one side (schematic or PCB).",
                   "The PCB was updated from an older schematic revision.",
                   "The symbol pin mapping or footprint pad mapping is wrong.",
                   "The nets have different names but identical member pins (compare members before repairing)."],
        "actions": ["Compare the complete member set of both nets, not only the names.",
                    "Check the last ECO/sync direction and the file revision.",
                    "Inspect the symbol pin map and footprint pad numbering.",
                    "Decide which artifact is authoritative before applying a repair."],
    },
    "NC_BUT_CONNECTED": {
        "causes": ["The pin is intentionally used as a test point or alternate function.",
                   "A no-connect flag is stale after a schematic change.",
                   "The footprint maps a different pad to this pin."],
        "actions": ["Confirm the design intent and the datasheet pin function.",
                    "Check whether the connection is a test point or a real net.",
                    "Remove the NC flag or clear the pad net only after confirmation."],
    },
    "PIN_NOT_IN_PCB": {
        "causes": ["The footprint has fewer pads than the symbol has pins.",
                   "The PCB was not updated after a symbol change.",
                   "A pin is a mechanical or shield pin not present in the footprint."],
        "actions": ["Compare the symbol pin table with the footprint pad table.",
                    "Check the ECO/sync log and the footprint version.",
                    "Decide whether the pin should be connected, NC, or removed."],
    },
    "PAD_NOT_IN_SCHEMATIC": {
        "causes": ["The footprint has extra pads (thermal, shield, mechanical).",
                   "The symbol is missing a pin that the footprint exposes.",
                   "The PCB was updated from a different schematic."],
        "actions": ["Verify the footprint datasheet and the exposed pad function.",
                    "Check whether the extra pad should be grounded or left floating.",
                    "Update the symbol or footprint so both sides agree."],
    },
    "DESIGNATOR_ONLY_IN_SCHEMATIC": {
        "causes": ["The component was not transferred to the PCB.",
                   "The designator was renamed after the PCB update.",
                   "The component is excluded from the PCB by design."],
        "actions": ["Check the transfer/ECO log and the component's PCB flag.",
                    "Verify the designator history.", "Confirm the component should exist on the PCB."],
    },
    "DESIGNATOR_ONLY_IN_PCB": {
        "causes": ["The component was deleted from the schematic without updating the PCB.",
                   "The designator was renamed on the PCB.",
                   "The PCB contains a mechanical or test-only part."],
        "actions": ["Check the schematic revision and the ECO log.",
                    "Confirm whether the part is mechanical/test-only.",
                    "Remove or re-link the part only after review."],
    },
    "BOM_FIELD_MISMATCH": {
        "causes": ["The BOM was exported from an older revision.",
                   "The Comment/Value column was mapped to the wrong semantic field.",
                   "A substitute MPN or footprint was entered manually.",
                   "The schematic and BOM use different normalization (case, units, suffixes)."],
        "actions": ["Compare the raw values and the column mapping.",
                    "Regenerate the BOM from the current schematic.",
                    "Verify the MPN/LCSC/footprint against the datasheet.",
                    "Choose which side is authoritative before editing."],
    },
    "BOM_FIELD_INCOMPLETE": {
        "causes": ["The export dropped an optional column.",
                   "The row was added manually without all fields.",
                   "The part has no MPN/LCSC data in the library."],
        "actions": ["Check the export template and column mapping.",
                    "Fill the missing field from the datasheet or supplier.",
                    "Do not invent an MPN or LCSC id."],
    },
    "BOM_DESIGNATOR_MISSING": {
        "causes": ["The BOM export range excludes the part.",
                   "The designator was renamed and the BOM is stale.",
                   "The part is DNP and omitted from the variant BOM."],
        "actions": ["Compare the designator list with the schematic.",
                    "Check the variant and DNP settings.",
                    "Regenerate the BOM from the current design."],
    },
    "BOM_DESIGNATOR_EXTRA": {
        "causes": ["The BOM contains a removed or renamed part.",
                   "A variant BOM is merged with the base BOM.",
                   "A manual row was added."],
        "actions": ["Compare with the schematic designator list.",
                    "Check the variant/BOM merge step.", "Remove or re-link the row after review."],
    },
    "BOM_DUPLICATE_DESIGNATOR": {
        "causes": ["A designator range overlaps another row.",
                   "The BOM merge duplicated a line.",
                   "A multi-unit part is listed more than once."],
        "actions": ["Expand all designator ranges and compare.",
                    "Check the merge/export process.", "Keep one row per physical component."],
    },
    "VARIANT_DNP_NOT_PROPAGATED": {
        "causes": ["The variant BOM column is missing or not exported.",
                   "The DNP flag was changed on only one side.",
                   "The assembly house reads a different BOM revision."],
        "actions": ["Compare the variant definition and the BOM population column.",
                    "Regenerate the variant BOM.", "Verify the assembly program excludes DNP parts."],
    },
    "ISOLATED_NET": {
        "causes": ["A net label or wire stub connects to only one pin.",
                   "A missing wire or junction breaks the intended net.",
                   "The pin is a test point or intentional single-pin net."],
        "actions": ["Check the wire geometry and junctions.",
                    "Confirm whether the pin should be connected or marked NC.",
                    "Verify the net name is not a leftover label."],
    },
    "UNCONNECTED_PIN": {
        "causes": ["The pin is intentionally unused but not marked no-connect.",
                   "A wire, junction, or net label is missing.",
                   "The symbol pin number does not match the footprint."],
        "actions": ["Check the datasheet for the pin's required state.",
                    "Add an NC flag or connect the pin as intended.",
                    "Verify the symbol/footprint pin mapping."],
    },
    "DUPLICATE_DESIGNATOR": {
        "causes": ["Copy/paste created a second component with the same designator.",
                   "A multi-unit part was placed as separate components.",
                   "The designator was edited manually."],
        "actions": ["Annotate the schematic and re-check the PCB.",
                    "Use the correct multi-unit symbol if applicable.",
                    "Verify the BOM after annotation."],
    },
    "NET_NAME_CONFLICT": {
        "causes": ["Two different net labels are attached to the same electrical net.",
                   "A global and a local label collide.",
                   "A stale label remains after rewiring."],
        "actions": ["Trace the net and remove the unintended label.",
                    "Check global vs local net scope.", "Re-run connectivity after the fix."],
    },
    "RULES_EMPTY": {
        "causes": ["The rule file was not exported or is in an unsupported container.",
                   "The project uses only live rules, not a file-side rule document.",
                   "The rules are stored in a format this version does not parse."],
        "actions": ["Export the project rules or use live DRC.",
                    "Check the project format and version.",
                    "Do not assume default rules are safe for the design."],
    },
    "PARSE_ISSUES": {
        "causes": ["The file contains a newer/unknown record type.",
                   "A line is truncated or corrupted.",
                   "The container format is not the one expected."],
        "actions": ["Check the source file and the editor version.",
                    "Re-export or re-download the project.",
                    "Treat unparsed lines as unverified, not as absent."],
    },
    "MANUAL_REVIEW_REQUIRED": {
        "causes": ["The rule shape, target primitive, or design intent could not be verified.",
                   "The repair would change geometry without a documented inverse."],
        "actions": ["Inspect the object in the editor.",
                    "Confirm the intended rule and the safe value.",
                    "Apply the change manually or extend the verified repair backend."],
    },
}

DEFAULT_PLAYBOOK = {
    "causes": ["The finding is evidence of a mismatch or missing data; the root cause is not confirmed."],
    "actions": ["Read the evidence fields and compare both artifacts.",
                "Check the revision/ECO history and the source of each artifact.",
                "Do not apply a write until the intended direction is confirmed."],
}

RULE_PRIORITY = {
    "PIN_NET_MISMATCH": 0, "NC_BUT_CONNECTED": 1, "PIN_NOT_IN_PCB": 2, "PAD_NOT_IN_SCHEMATIC": 3,
    "BOM_FIELD_MISMATCH": 4, "VARIANT_DNP_NOT_PROPAGATED": 5, "BOM_DESIGNATOR_MISSING": 6,
    "BOM_DESIGNATOR_EXTRA": 7, "DUPLICATE_DESIGNATOR": 8, "NET_NAME_CONFLICT": 9, "ISOLATED_NET": 10,
    "UNCONNECTED_PIN": 11, "RULES_EMPTY": 12, "PARSE_ISSUES": 13,
}

RULE_QUERIES = {
    "PIN_NET_MISMATCH": "schematic PCB net mismatch net label",
    "NC_BUT_CONNECTED": "no-connect NC pin test point",
    "PIN_NOT_IN_PCB": "symbol pin footprint pad mapping",
    "PAD_NOT_IN_SCHEMATIC": "footprint pad symbol pin mapping",
    "DESIGNATOR_ONLY_IN_SCHEMATIC": "annotate transfer PCB designator",
    "DESIGNATOR_ONLY_IN_PCB": "annotate transfer schematic designator",
    "BOM_FIELD_MISMATCH": "BOM MPN footprint lifecycle",
    "BOM_FIELD_INCOMPLETE": "BOM fields MPN LCSC",
    "BOM_DESIGNATOR_MISSING": "BOM designator variant DNP",
    "BOM_DESIGNATOR_EXTRA": "BOM designator variant merge",
    "BOM_DUPLICATE_DESIGNATOR": "BOM designator range duplicate",
    "VARIANT_DNP_NOT_PROPAGATED": "variant DNP BOM assembly",
    "ISOLATED_NET": "isolated net net label wire junction",
    "UNCONNECTED_PIN": "unconnected pin no-connect test point",
    "DUPLICATE_DESIGNATOR": "designator annotation multi-unit",
    "NET_NAME_CONFLICT": "net label conflict global local",
    "RULES_EMPTY": "design rules DRC clearance track width",
    "PARSE_ISSUES": "file format revision parse",
    "MANUAL_REVIEW_REQUIRED": "manual review DRC clearance copper",
}


def _knowledge_query(finding: dict[str, Any]) -> str:
    evidence = finding.get("evidence") or {}
    title = finding.get("title") or {}
    parts = [str(finding.get("rule") or ""), str(title.get("en") or ""),
             str(evidence.get("field") or ""), str(evidence.get("schematic_net") or ""),
             str(evidence.get("pcb_net") or "")]
    return " ".join(part for part in parts if part)


def troubleshoot(loaded: LoadedSnapshot, *, lang: str = "en", limit: int = 12,
                 knowledge_db: str | Path | None = None, drc: dict[str, Any] | None = None) -> dict[str, Any]:
    cross = audit_loaded("crosscheck", loaded, lang=lang)
    scan = audit_loaded("scan", loaded, lang=lang)
    merged: dict[str, dict[str, Any]] = {}
    for finding in [*(cross.get("findings") or []), *(scan.get("findings") or [])]:
        merged.setdefault(finding["id"], finding)
    findings = sorted(merged.values(), key=lambda item: (
        SEVERITY_RANK.get(item.get("severity"), 9),
        RULE_PRIORITY.get(item.get("rule"), 50),
        natural_key(str((item.get("evidence") or {}).get("designator") or "")),
        natural_key(str((item.get("evidence") or {}).get("pin") or "")),
        str(item.get("id")),
    ))
    root = Path(knowledge_db).expanduser() if knowledge_db else (
        Path(loaded.project_path).parent if loaded.project_path else Path.cwd())
    db_file = root / ".hw-audit" / "knowledge.sqlite3"
    conn = connect(db_file)
    try:
        if not stats(conn)["documents"]:
            seed_knowledge(conn)
        items = []
        for finding in findings[:limit]:
            playbook = RULE_PLAYBOOK.get(str(finding.get("rule")), DEFAULT_PLAYBOOK)
            query = RULE_QUERIES.get(str(finding.get("rule")), _knowledge_query(finding))
            citations = search_knowledge(conn, query, limit=2)
            if not citations:
                citations = search_knowledge(conn, _knowledge_query(finding), limit=2)
            items.append({
                "finding": finding,
                "priority": RULE_PRIORITY.get(str(finding.get("rule")), 50),
                "likelyCauses": playbook["causes"],
                "nextActions": playbook["actions"],
                "citations": citations,
            })
    finally:
        conn.close()
    combined = {"summary": {"errors": 0, "warnings": 0, "infos": 0, "findings": len(merged)}}
    for finding in merged.values():
        severity = finding.get("severity")
        key = {"error": "errors", "warning": "warnings", "info": "infos"}.get(severity)
        if key:
            combined["summary"][key] += 1
    warnings = [*(cross.get("warnings") or []), *(scan.get("warnings") or [])]
    return {
        "schema": "hw-audit.troubleshoot/v1",
        "source": cross.get("source"),
        "summary": combined["summary"],
        "findings": items,
        "drc": drc,
        "warnings": warnings,
        "knowledge": {"path": str(db_file), "citations": sum(len(item["citations"]) for item in items)},
    }
