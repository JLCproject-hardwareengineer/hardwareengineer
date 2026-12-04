"""Importers for components, BOMs, engineering documents and open-library manifests.

Nothing is scraped. Components come from user CSV/JSONL, a BOM, the built-in reference set, or a live library sync.
Documents come from local files the user owns. PDF import is optional (requires ``pypdf``) and fails explicitly.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

from ..catalog import BUILTIN
from ..eprj.bom import read_bom
from .db import chunk_text, upsert_component, upsert_document

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "lcsc": ("lcsc", "lcscpart", "lcscpartnumber", "lcscpartno", "supplierpart", "supplierpartnumber",
             "jlcpcbpart", "jlcpcbpartnumber", "立创编号", "立创商城编号", "供应商编号"),
    "mpn": ("mpn", "mfrpart", "mfrpartnumber", "manufacturerpart", "manufacturerpartnumber", "partnumber",
            "model", "型号", "制造商型号"),
    "manufacturer": ("manufacturer", "mfr", "brand", "制造商", "品牌"),
    "package": ("package", "footprint", "case", "封装", "规格"),
    "category": ("category", "type", "分类", "类别"),
    "description": ("description", "desc", "comment", "name", "描述", "备注"),
    "basic": ("basic", "basicextended", "librarytype", "基础扩展", "基础库"),
    "stock": ("stock", "inventory", "quantityavailable", "库存"),
    "price": ("price", "价格"),
    "datasheet": ("datasheet", "datasheeturl", "数据手册"),
    "attributes": ("attributes", "attrs", "properties", "参数"),
}

CATEGORY_PREFIXES = {
    "R": "resistor", "C": "capacitor", "L": "inductor", "FB": "ferrite bead", "D": "diode",
    "LED": "led", "Q": "transistor", "U": "ic", "IC": "ic", "J": "connector", "P": "connector",
    "CN": "connector", "SW": "switch", "Y": "crystal", "X": "crystal", "F": "fuse", "K": "relay",
    "M": "module", "TP": "test point",
}

CATEGORY_WORDS = (
    ("resistor", ("resistor", "电阻")), ("capacitor", ("capacitor", "电容")),
    ("inductor", ("inductor", "电感")), ("ferrite bead", ("ferrite", "磁珠")),
    ("diode", ("diode", "二极管")), ("led", ("led", "发光二极管")),
    ("transistor", ("transistor", "mosfet", "三极管", "场效应")), ("crystal", ("crystal", "oscillator", "晶振")),
    ("connector", ("connector", "header", "socket", "连接器", "端子")),
    ("switch", ("switch", "button", "开关", "按键")), ("fuse", ("fuse", "保险丝")),
    ("relay", ("relay", "继电器")), ("sensor", ("sensor", "传感器")),
    ("regulator", ("regulator", "ldo", "buck", "boost", "稳压", "降压", "升压")),
    ("mcu", ("mcu", "microcontroller", "单片机", "esp32", "stm32", "rp2040", "nrf52")),
    ("module", ("module", "模块")), ("level shifter", ("level shifter", "电平转换")),
    ("protection", ("tvs", "esd", "protection", "保护")),
)


def infer_category(text: str = "", designator: str = "") -> str:
    lower = f"{text} {designator}".lower()
    prefix = re.match(r"^([A-Za-z]+)", designator.strip())
    if prefix:
        letters = prefix.group(1).upper()
        for candidate in (letters, letters[:2], letters[:1]):
            if candidate in CATEGORY_PREFIXES:
                return CATEGORY_PREFIXES[candidate]
    for category, words in CATEGORY_WORDS:
        if any(word in lower for word in words):
            return category
    return ""


def _norm_header(value: str) -> str:
    return re.sub(r"[\s_\-/#.]+", "", (value or "").strip().lower())


def _header_map(header: list[str]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for index, name in enumerate(header):
        normalized = _norm_header(name)
        for canonical, aliases in HEADER_ALIASES.items():
            if normalized in {_norm_header(alias) for alias in aliases}:
                mapping[index] = canonical
                break
    return mapping


def _delimiter(text: str) -> str:
    first = text.splitlines()[0] if text.strip() else ""
    counts = {delimiter: first.count(delimiter) for delimiter in ("\t", ";", ",")}
    return max(counts, key=lambda item: counts[item]) if max(counts.values()) else ","


def _component_from_fields(fields: dict[str, str]) -> dict[str, Any]:
    description = fields.get("description", "")
    category = fields.get("category", "") or infer_category(description)
    attributes: dict[str, Any] = {}
    if fields.get("attributes"):
        try:
            parsed = json.loads(fields["attributes"])
            if isinstance(parsed, dict):
                attributes = parsed
        except ValueError:
            attributes["raw"] = fields["attributes"]
    if category and not fields.get("category"):
        attributes["category_inferred"] = True
    return {
        "lcsc": fields.get("lcsc", ""), "mpn": fields.get("mpn", ""),
        "manufacturer": fields.get("manufacturer", ""), "package": fields.get("package", ""),
        "category": category, "description": description, "basic": fields.get("basic") or None,
        "stock": fields.get("stock") or None, "price": fields.get("price") or None,
        "datasheet": fields.get("datasheet", ""), "attributes": attributes or None,
    }


def import_components_csv(conn: Any, source: str | Path, *, source_name: str = "csv",
                          source_ref: str | None = None) -> dict[str, Any]:
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).exists()):
        path = Path(source)
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        source_ref = source_ref or path.name
    else:
        text = str(source)
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=_delimiter(text))
    header: list[str] | None = None
    mapping: dict[int, str] = {}
    created = updated = skipped = 0
    issues: list[dict[str, Any]] = []
    for line_no, cells in enumerate(reader, start=1):
        if not any(cell.strip() for cell in cells):
            continue
        if header is None:
            header = [cell.strip() for cell in cells]
            mapping = _header_map(header)
            if "lcsc" not in mapping.values() and "mpn" not in mapping.values():
                return {"imported": 0, "updated": 0, "skipped": len(cells), "issues": [
                    {"line": line_no, "reason": "no lcsc/mpn column", "header": header}]}
            continue
        fields: dict[str, str] = {}
        for index, cell in enumerate(cells):
            if index in mapping:
                fields[mapping[index]] = cell.strip()
        if not (fields.get("lcsc") or fields.get("mpn")):
            skipped += 1
            continue
        try:
            _, was_created = upsert_component(conn, _component_from_fields(fields), source=source_name,
                                              source_ref=source_ref)
            created += 1 if was_created else 0
            updated += 0 if was_created else 1
        except ValueError as exc:
            skipped += 1
            issues.append({"line": line_no, "reason": str(exc)[:160]})
    return {"imported": created, "updated": updated, "skipped": skipped, "issues": issues[:50]}


def import_components_jsonl(conn: Any, source: str | Path, *, source_name: str = "jsonl",
                            source_ref: str | None = None) -> dict[str, Any]:
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).exists()):
        path = Path(source)
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        source_ref = source_ref or path.name
    else:
        text = str(source)
    items: list[dict[str, Any]] = []
    stripped = text.strip()
    if stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
            items = [item for item in parsed if isinstance(item, dict)]
        except ValueError as exc:
            return {"imported": 0, "updated": 0, "skipped": 0,
                    "issues": [{"line": 0, "reason": f"invalid JSON: {exc}"}]}
    else:
        for line_no, line in enumerate(stripped.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except ValueError as exc:
                items.append({"_line": line_no, "_error": str(exc)})
                continue
            if isinstance(value, dict):
                value.setdefault("_line", line_no)
                items.append(value)
    created = updated = skipped = 0
    issues: list[dict[str, Any]] = []
    for item in items:
        line_no = item.pop("_line", 0)
        if "_error" in item:
            skipped += 1
            issues.append({"line": line_no, "reason": item["_error"]})
            continue
        try:
            _, was_created = upsert_component(conn, item, source=source_name, source_ref=source_ref)
            created += 1 if was_created else 0
            updated += 0 if was_created else 1
        except ValueError as exc:
            skipped += 1
            issues.append({"line": line_no, "reason": str(exc)[:160]})
    return {"imported": created, "updated": updated, "skipped": skipped, "issues": issues[:50]}


def import_bom_components(conn: Any, path: str | Path, *, source_name: str | None = None) -> dict[str, Any]:
    bom = read_bom(path)
    source_name = source_name or f"bom:{Path(path).name}"
    created = updated = skipped = 0
    for row in bom.rows:
        fields = row.fields
        lcsc = fields.get("lcsc", "")
        mpn = fields.get("mpn", "") or fields.get("comment", "")
        if not (lcsc or mpn):
            skipped += 1
            continue
        description = fields.get("description", "") or fields.get("value", "")
        category = infer_category(description, row.designators[0] if row.designators else "")
        item = {
            "lcsc": lcsc, "mpn": mpn, "package": fields.get("footprint", ""),
            "description": description, "category": category,
            "attributes": {"designators": row.designators, "bom": Path(path).name,
                           "category_inferred": bool(category and not fields.get("category"))},
        }
        try:
            _, was_created = upsert_component(conn, item, source=source_name, source_ref=Path(path).name)
            created += 1 if was_created else 0
            updated += 0 if was_created else 1
        except ValueError:
            skipped += 1
    return {"imported": created, "updated": updated, "skipped": skipped, "issues": [],
            "bom": Path(path).name, "rows": len(bom.rows)}


def _read_document(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore
        except ImportError as exc:
            raise ValueError("PDF import requires the optional 'pypdf' package") from exc
        reader = PdfReader(str(path))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    return path.read_text(encoding="utf-8-sig", errors="replace")


def import_document_text(conn: Any, *, title: str, text: str, source: str, kind: str = "note",
                         license: str | None = None, url: str | None = None) -> dict[str, Any]:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    chunks = chunk_text(text)
    document_id = upsert_document(conn, title=title, source=source, text=text, kind=kind,
                                  license=license, url=url, sha256=digest, chunks=chunks)
    return {"documentId": document_id, "title": title, "chunks": len(chunks), "sha256": digest}


def import_documents(conn: Any, paths: str | Path | list[str | Path], *, source: str | None = None,
                     kind: str = "note", license: str | None = None, url: str | None = None) -> dict[str, Any]:
    values = paths if isinstance(paths, list) else [paths]
    imported: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for value in values:
        path = Path(value).expanduser()
        if path.is_dir():
            files = sorted(p for p in path.rglob("*") if p.suffix.lower() in (".md", ".txt", ".rst", ".pdf", ".json"))
        else:
            files = [path]
        for file in files:
            try:
                text = _read_document(file)
                title = file.stem
                document_source = source or file.parent.name or "local"
                imported.append(import_document_text(conn, title=title, text=text, source=document_source,
                                                     kind=kind, license=license, url=url))
            except (OSError, ValueError) as exc:
                issues.append({"path": str(file), "reason": str(exc)[:200]})
    return {"imported": len(imported), "documents": imported, "issues": issues}


def import_openlib_manifest(conn: Any, path: str | Path, *, source: str = "openlib") -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    entries = raw.get("libraries") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise ValueError("manifest must be a list or {'libraries': [...]}")
    imported = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("title") or "").strip()
        if not name:
            continue
        lines = [f"# {name}", "", str(entry.get("description") or ""), ""]
        if entry.get("url"):
            lines.append(f"URL: {entry['url']}")
        if entry.get("license"):
            lines.append(f"License: {entry['license']}")
        if entry.get("tags"):
            lines.append("Tags: " + ", ".join(str(tag) for tag in entry["tags"]))
        if entry.get("notes"):
            lines.append("")
            lines.append(str(entry["notes"]))
        imported.append(import_document_text(conn, title=name, text="\n".join(lines), source=source,
                                             kind=str(entry.get("kind") or "openlib"),
                                             license=entry.get("license"), url=entry.get("url")))
    return {"imported": len(imported), "documents": imported}


def data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def seed_knowledge(conn: Any, *, include_builtin: bool = True, include_handbook: bool = True,
                   include_openlib: bool = True) -> dict[str, Any]:
    """Seed the labelled built-in reference set and the authored handbook. Safe to run repeatedly."""
    result: dict[str, Any] = {"components": 0, "handbook": 0, "openlib": 0, "seedComponents": 0}
    if include_builtin:
        for item in BUILTIN:
            try:
                upsert_component(conn, item, source="builtin", source_ref="hw_audit.catalog.BUILTIN")
                result["components"] += 1
            except ValueError:
                continue
    seed_file = data_dir() / "components_seed.json"
    if seed_file.is_file():
        imported = import_components_jsonl(conn, seed_file, source_name="seed", source_ref=seed_file.name)
        result["seedComponents"] = imported["imported"] + imported["updated"]
    if include_handbook:
        for path in sorted((data_dir() / "handbook").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = next((line.lstrip("#").strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
            import_document_text(conn, title=title, text=text, source="handbook", kind="handbook",
                                 license="Apache-2.0")
            result["handbook"] += 1
    manifest = data_dir() / "openlib.json"
    if include_openlib and manifest.is_file():
        imported = import_openlib_manifest(conn, manifest)
        result["openlib"] = imported["imported"]
    return result
