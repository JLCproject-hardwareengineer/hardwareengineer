"""Open an EasyEDA Pro project (.eprj3 folder, .eprj3 index file, or .epro2/.zip container) read-only."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import ParseError, ProjectNotFoundError
from ..models import ParseIssue
<<<<<<< HEAD
from .source import EpruSource, FolderSource, ZipSource
=======
from .source import FolderSource, ZipSource
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f

LEGACY_SUFFIXES = (".eprj2", ".eprj")
SOURCE_SUFFIXES = (".esch2", ".epcb2", ".ecfg", ".evar", ".epan2", ".eprj3")


@dataclass
class ProjectInfo:
    name: str
    path: str
    format: str
<<<<<<< HEAD
    source: FolderSource | ZipSource | EpruSource
=======
    source: FolderSource | ZipSource
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    index: dict[str, Any] = field(default_factory=dict)
    schematic_files: list[str] = field(default_factory=list)
    pcb_files: list[str] = field(default_factory=list)
    rules_files: list[str] = field(default_factory=list)
    variant_files: list[str] = field(default_factory=list)
    panel_files: list[str] = field(default_factory=list)
    sheet_titles: dict[str, str] = field(default_factory=dict)
    issues: list[ParseIssue] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
<<<<<<< HEAD
        payload = {
=======
        return {
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
            "name": self.name,
            "path": self.path,
            "format": self.format,
            "schematic_files": self.schematic_files,
            "pcb_files": self.pcb_files,
            "rules_files": self.rules_files,
            "variant_files": self.variant_files,
        }
<<<<<<< HEAD
        selection = getattr(self.source, "selection", None)
        if selection:
            payload["epru"] = selection
        return payload
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f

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


<<<<<<< HEAD
def _read_index(source: FolderSource | ZipSource | EpruSource, rel: str) -> dict[str, Any]:
=======
def _read_index(source: FolderSource | ZipSource, rel: str) -> dict[str, Any]:
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
    try:
        data = json.loads(source.read_text(rel))
    except json.JSONDecodeError as exc:
        raise ParseError("index_invalid", path=rel, reason=exc.msg) from exc
    if not isinstance(data, dict):
        raise ParseError("index_invalid", path=rel, reason="not an object")
    return data


<<<<<<< HEAD
def _open_epru(source: FolderSource | ZipSource, epru_rel: str, target: Path, *, format_name: str,
               path: str | None = None) -> ProjectInfo:
    """Open a ``.epro2`` archive (or a bare ``.epru``) by adapting the newest board's documents."""
    epru = EpruSource(source, epru_rel)
    index: dict[str, Any] = {}
    if source.exists("project2.json"):
        try:
            index = _read_index(source, "project2.json")
        except ParseError:
            index = {}
    name = str(index.get("title") or Path(epru_rel).stem or target.stem)
    info = ProjectInfo(name=name, path=path or str(target), format=format_name, source=epru, index=index)
    for issue in epru.issues:
        info.issues.append(ParseIssue(epru_rel, 0, str(issue.get("code") or "EPRU_ISSUE"),
                                      str(issue.get("message") or "")))
    _collect(info)
    if not (info.schematic_files or info.pcb_files):
        raise ProjectNotFoundError("project_no_sources", path=str(target))
    return info


=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
def open_project(path: str | Path) -> ProjectInfo:
    target = Path(path).expanduser()
    if not target.exists():
        raise ProjectNotFoundError("project_path_missing", path=str(target))
    suffix = target.suffix.lower()
    if suffix in LEGACY_SUFFIXES:
        raise ParseError("legacy_project_format", path=target.name)
    if suffix in (".epro2", ".zip") and target.is_file():
<<<<<<< HEAD
        container = ZipSource(target)
        index_rel = next((n for n in container.list_files((".eprj3",))), None)
        epru_rel = next((n for n in container.list_files((".epru",))), None)
        if index_rel is None and epru_rel:
            return _open_epru(container, epru_rel, target, format_name="epro2")
        if index_rel is None:
            info = ProjectInfo(name=target.stem, path=str(target), format="zip", source=container)
            info.issues.append(ParseIssue(target.name, 0, "INDEX_MISSING",
                                          "no .eprj3 index or .epru document inside the archive"))
            _collect(info)
            return info
        index = _read_index(container, index_rel)
        info = ProjectInfo(name=target.stem, path=str(target), format="zip", source=container, index=index)
        _collect(info)
        return info

    if target.is_file() and suffix == ".epru":
        root = target.parent
        inner = FolderSource(root)
        return _open_epru(inner, target.name, target, format_name="epru", path=str(root))

=======
        source: FolderSource | ZipSource = ZipSource(target)
        index_rel = next((n for n in source.list_files((".eprj3",))), None)
        index = _read_index(source, index_rel) if index_rel else {}
        info = ProjectInfo(name=target.stem, path=str(target), format="zip", source=source, index=index)
        if not index_rel:
            info.issues.append(ParseIssue(target.name, 0, "INDEX_MISSING", "no .eprj3 index inside the archive"))
        _collect(info)
        return info

>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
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
