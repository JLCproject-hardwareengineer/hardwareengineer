"""Open an EasyEDA Pro project (.eprj3 folder, .eprj3 index file, or .epro2/.zip container) read-only."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import ParseError, ProjectNotFoundError
from ..models import ParseIssue
from .source import FolderSource, ZipSource

LEGACY_SUFFIXES = (".eprj2", ".eprj")
SOURCE_SUFFIXES = (".esch2", ".epcb2", ".ecfg", ".evar", ".epan2", ".eprj3")


@dataclass
class ProjectInfo:
    name: str
    path: str
    format: str
    source: FolderSource | ZipSource
    index: dict[str, Any] = field(default_factory=dict)
    schematic_files: list[str] = field(default_factory=list)
    pcb_files: list[str] = field(default_factory=list)
    rules_files: list[str] = field(default_factory=list)
    variant_files: list[str] = field(default_factory=list)
    panel_files: list[str] = field(default_factory=list)
    sheet_titles: dict[str, str] = field(default_factory=dict)
    issues: list[ParseIssue] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "format": self.format,
            "schematic_files": self.schematic_files,
            "pcb_files": self.pcb_files,
            "rules_files": self.rules_files,
            "variant_files": self.variant_files,
        }

    def fingerprint(self) -> dict[str, str]:
        import hashlib

        out: dict[str, str] = {}
        for rel in self.schematic_files + self.pcb_files + self.rules_files + self.variant_files:
            out[rel] = hashlib.sha256(self.source.read_bytes(rel)).hexdigest()
        return out


def _collect(info: ProjectInfo) -> None:
    src = info.source
    info.schematic_files = src.list_files((".esch2",), "sch")
    info.pcb_files = src.list_files((".epcb2",), "pcb")
    info.rules_files = src.list_files((".ecfg",), "sch")
    info.variant_files = src.list_files((".evar",), "sch")
    info.panel_files = src.list_files((".epan2",), "panel")
    if not info.schematic_files and not info.pcb_files:
        info.schematic_files = src.list_files((".esch2",))
        info.pcb_files = src.list_files((".epcb2",))
        info.rules_files = src.list_files((".ecfg",))
        info.variant_files = src.list_files((".evar",))
    profile = info.index.get("profile", {}) if isinstance(info.index, dict) else {}
    for sheet in (profile.get("sheets") or {}).values():
        if isinstance(sheet, dict) and sheet.get("uuid"):
            info.sheet_titles[str(sheet["uuid"])] = str(sheet.get("title") or "")


def _read_index(source: FolderSource | ZipSource, rel: str) -> dict[str, Any]:
    try:
        data = json.loads(source.read_text(rel))
    except json.JSONDecodeError as exc:
        raise ParseError("index_invalid", path=rel, reason=exc.msg) from exc
    if not isinstance(data, dict):
        raise ParseError("index_invalid", path=rel, reason="not an object")
    return data


def open_project(path: str | Path) -> ProjectInfo:
    target = Path(path).expanduser()
    if not target.exists():
        raise ProjectNotFoundError("project_path_missing", path=str(target))
    suffix = target.suffix.lower()
    if suffix in LEGACY_SUFFIXES:
        raise ParseError("legacy_project_format", path=target.name)
    if suffix in (".epro2", ".zip") and target.is_file():
        source: FolderSource | ZipSource = ZipSource(target)
        index_rel = next((n for n in source.list_files((".eprj3",))), None)
        index = _read_index(source, index_rel) if index_rel else {}
        info = ProjectInfo(name=target.stem, path=str(target), format="zip", source=source, index=index)
        if not index_rel:
            info.issues.append(ParseIssue(target.name, 0, "INDEX_MISSING", "no .eprj3 index inside the archive"))
        _collect(info)
        return info

    if target.is_file() and suffix == ".eprj3":
        root = target.parent
        source = FolderSource(root)
        index = _read_index(source, target.name)
        info = ProjectInfo(name=str(index.get("name") or target.stem), path=str(root), format="folder",
                           source=source, index=index)
        _collect(info)
        return info

    if not target.is_dir():
        raise ProjectNotFoundError("project_path_missing", path=str(target))
    source = FolderSource(target)
    indexes = source.list_files((".eprj3",))
    issues: list[ParseIssue] = []
    if indexes:
        rel = next((r for r in indexes if Path(r).stem == target.name), indexes[0])
        if len(indexes) > 1 and rel == indexes[0] and Path(rel).stem != target.name:
            issues.append(ParseIssue(rel, 0, "MULTIPLE_INDEX", "several .eprj3 files; using the first one"))
        index = _read_index(source, rel)
        name = str(index.get("name") or Path(rel).stem)
    else:
        index = {}
        name = target.name
        issues.append(ParseIssue(target.name, 0, "INDEX_MISSING", "no .eprj3 index; reading sch/ and pcb/ directly"))
    info = ProjectInfo(name=name, path=str(target), format="folder", source=source, index=index, issues=issues)
    _collect(info)
    if not (info.schematic_files or info.pcb_files):
        raise ProjectNotFoundError("project_no_sources", path=str(target))
    return info
