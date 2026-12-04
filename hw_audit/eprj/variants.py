"""Assembly variant documents (.evar).

Overrides are stored per component id (GROUP_DATA id "<componentId>" or "<componentId>@<instanceId>").
DNP is inferred heuristically from override keys (DNP-like key set to a truthy value, or a Fit-like key set to a
falsy value). The exact DNP encoding is not documented by the public format notes, so the audit reports the
heuristic and degrades the variant layer to "partial" when no explicit DNP data exists.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from ..models import ParseIssue, VariantDoc
from .project import ProjectInfo
from .records import parse_text

DNP_KEYS = ("DNP", "Do Not Populate", "DoNotPopulate", "不贴装", "Not Fitted", "NotFitted")
FIT_KEYS = ("Fit", "Fitted", "装配")
FALSY = {"", "0", "false", "no", "n", "off", "否"}


def _truthy(value: object) -> bool:
    return str(value).strip().lower() not in FALSY


def is_dnp(data: dict[str, object]) -> bool:
    for key, value in data.items():
        if key in DNP_KEYS and _truthy(value):
            return True
        if key in FIT_KEYS and not _truthy(value):
            return True
    return False


def parse_variants(project: ProjectInfo) -> tuple[list[VariantDoc], list[ParseIssue]]:
    variants: list[VariantDoc] = []
    issues: list[ParseIssue] = []
    for rel in project.variant_files:
        docs, file_issues = parse_text(project.source.read_text(rel), rel)
        issues.extend(file_issues)
        names: list[str] = []
        group_data: list[tuple[str, dict[str, object]]] = []
        for doc in docs:
            if doc.doc_type == "VARIANT":
                names.append(doc.title or doc.uuid or PurePosixPath(rel).stem)
            for rec in doc.of_type("GROUP_DATA"):
                group_data.append((rec.id.split("@", 1)[0], rec.data))
        if not names:
            names = [PurePosixPath(rel).stem or "Basic"]
            issues.append(ParseIssue(rel, 0, "VARIANT_IMPLICIT", "no VARIANT document; treated as one variant"))
        for name in names:
            variant = VariantDoc(name=name)
            for comp_id, data in group_data:
                variant.overrides.setdefault(comp_id, {}).update({k: str(v) for k, v in data.items()})
                if is_dnp(data):
                    variant.dnp[comp_id] = True
            variants.append(variant)
    return variants, issues
