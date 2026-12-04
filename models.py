"""Canonical data model shared by the file parsers, the live snapshot, the audit rules and the IDE."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ParseIssue:
    path: str
    line: int
    code: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SchPin:
    designator: str
    number: str
    name: str | None
    net: str | None
    nc: bool
    x: float
    y: float
    component_id: str
    pin_id: str


@dataclass
class SchComponent:
    component_id: str
    designator: str
    value: str | None
    footprint: str | None
    mpn: str | None
    lcsc: str | None
    sheet: str
    device_uuid: str | None
    symbol_uuid: str | None
    attrs: dict[str, str] = field(default_factory=dict)
    pins: list[SchPin] = field(default_factory=list)


@dataclass
class SchematicDoc:
    name: str
    components: dict[str, SchComponent] = field(default_factory=dict)
    nets: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    net_flags: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    duplicate_designators: list[str] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)

    def pins(self) -> list[SchPin]:
        return [p for c in self.components.values() for p in c.pins]


@dataclass
class PcbPad:
    designator: str
    number: str
    net: str | None
    component_id: str
    primitive_id: str | None = None


@dataclass
class PcbComponent:
    component_id: str
    designator: str
    footprint: str | None
    attrs: dict[str, str] = field(default_factory=dict)
    pads: list[PcbPad] = field(default_factory=list)


@dataclass
class PcbDoc:
    name: str
    components: dict[str, PcbComponent] = field(default_factory=dict)
    nets: set[str] = field(default_factory=set)
    drc_violations: list[dict[str, Any]] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)

    def pads(self) -> list[PcbPad]:
        return [p for c in self.components.values() for p in c.pads]


@dataclass
class BomRow:
    line: int
    designators: list[str]
    fields: dict[str, str]
    dnp: bool
    variant_flags: dict[str, str] = field(default_factory=dict)


@dataclass
class BomDoc:
    source: str
    rows: list[BomRow] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    sha256: str | None = None

    def designator_index(self) -> dict[str, BomRow]:
        index: dict[str, BomRow] = {}
        for row in self.rows:
            for ref in row.designators:
                index.setdefault(ref, row)
        return index


@dataclass
class VariantDoc:
    name: str
    dnp: dict[str, bool] = field(default_factory=dict)
    overrides: dict[str, dict[str, str]] = field(default_factory=dict)
    unknown_refs: list[str] = field(default_factory=list)


@dataclass
class RuleDoc:
    rule_id: str
    rule_type: str
    name: str
    state: str
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class Snapshot:
    schematic: SchematicDoc | None = None
    pcb: PcbDoc | None = None
    bom: BomDoc | None = None
    variants: list[VariantDoc] = field(default_factory=list)
    rules: list[RuleDoc] = field(default_factory=list)
    project: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    issues: list[ParseIssue] = field(default_factory=list)


@dataclass
class Finding:
    rule: str
    severity: str
    title: dict[str, str]
    evidence: dict[str, Any]
    repair_options: list[dict[str, Any]] = field(default_factory=list)
    explanation: dict[str, str] | None = None
    id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule": self.rule,
            "severity": self.severity,
            "title": self.title,
            "evidence": self.evidence,
            "repair_options": self.repair_options,
            "explanation": self.explanation,
        }
