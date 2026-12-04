"""Build audit snapshots from disk (file channel). The live channel builds the same Snapshot shape."""

from __future__ import annotations

from pathlib import Path

from ..eprj.bom import read_bom
from ..eprj.pcb import parse_pcb
from ..eprj.project import open_project
from ..eprj.rules import parse_rules
from ..eprj.schematic import parse_schematic
from ..eprj.variants import parse_variants
from ..models import Snapshot


def build_file_snapshot(project_path: str | Path, bom_path: str | Path | None = None) -> Snapshot:
    project = open_project(project_path)
    sch = parse_schematic(project)
    pcb = parse_pcb(project)
    variants, variant_issues = parse_variants(project)
    rules, rule_issues = parse_rules(project)
    bom = read_bom(bom_path) if bom_path else None
    issues = [*project.issues, *sch.issues, *pcb.issues, *variant_issues, *rule_issues]
    if bom is not None:
        issues.extend(bom.issues)
    return Snapshot(
        schematic=sch,
        pcb=pcb,
        bom=bom,
        variants=variants,
        rules=rules,
        project={
            "name": project.name,
            "path": project.path,
            "format": project.format,
            "schematic_files": project.schematic_files,
            "pcb_files": project.pcb_files,
            "rules_files": project.rules_files,
            "variant_files": project.variant_files,
        },
        provenance={
            "schematic": "file",
            "pcb": "file",
            "bom": "file" if bom is not None else None,
            "variants": "file",
            "rules": "file",
            "fingerprint": project.fingerprint(),
            "bom_path": str(bom_path) if bom_path else None,
        },
        issues=issues,
    )
