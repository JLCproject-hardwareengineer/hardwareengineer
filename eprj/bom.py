"""BOM reader for CSV exports (EasyEDA, JLCPCB-style, or hand-made). Header aliases are bilingual (zh/en)."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path

from ..models import BomDoc, BomRow, ParseIssue

ALIASES: dict[str, tuple[str, ...]] = {
    "designator": ("designator", "designators", "refdes", "reference", "references", "ref", "位号", "标号"),
    "value": ("value", "数值", "值", "参数"),
    "comment": ("comment", "comments", "comment/value", "备注"),
    "footprint": ("footprint", "package", "封装", "pattern"),
    "mpn": ("mpn", "manufacturer part", "manufacturer part number", "manufacturer part no", "part number",
            "manufacturer_part_number", "型号", "制造商型号"),
    "lcsc": ("lcsc", "lcsc part", "lcsc part #", "lcsc part number", "supplier part", "supplier part number",
             "jlcpcb part #", "立创编号", "立创商城编号", "供应商编号"),
    "manufacturer": ("manufacturer", "mfr", "制造商", "manufacturer name"),
    "quantity": ("quantity", "qty", "数量"),
    "dnp": ("dnp", "do not populate", "not fitted", "不贴装"),
    "description": ("description", "desc", "描述"),
}
DNP_TRUE = {"dnp", "yes", "y", "true", "1", "x", "不贴装"}
VARIANT_FLAG_VALUES = {"dnp", "fit", "fitted", "-", "x", "y", "yes", "no", "n", "0", "1", "true", "false"}
_RANGE = re.compile(r"^([A-Za-z]+)(\d+)\s*[-~–]\s*([A-Za-z]*)(\d+)$")
_SPLIT = re.compile(r"[,\s;，、]+")
MAX_RANGE = 500


def expand_designators(text: str) -> list[str]:
    """'R1,R2 R4-R6' -> ['R1','R2','R4','R5','R6']; unparsable tokens are kept upper-cased."""
    out: list[str] = []
    for token in _SPLIT.split(text.strip()):
        if not token:
            continue
        match = _RANGE.match(token)
        if match and (not match.group(3) or match.group(3).upper() == match.group(1).upper()):
            prefix, start, end = match.group(1).upper(), int(match.group(2)), int(match.group(4))
            if start <= end and end - start <= MAX_RANGE:
                out.extend(f"{prefix}{i}" for i in range(start, end + 1))
                continue
        out.append(token.upper())
    seen: set[str] = set()
    unique = []
    for ref in out:
        if ref not in seen:
            seen.add(ref)
            unique.append(ref)
    return unique


def _canonical(header: str) -> str | None:
    norm = re.sub(r"\s+", " ", header.strip().lower())
    for canon, names in ALIASES.items():
        if norm in names:
            return canon
    return None


def _delimiter(sample: str) -> str:
    first = sample.splitlines()[0] if sample.strip() else ""
    counts = {d: first.count(d) for d in ("\t", ";", ",")}
    return max(counts, key=lambda d: counts[d]) if max(counts.values()) else ","


def parse_bom_text(text: str, source: str = "bom.csv") -> BomDoc:
    raw = text.lstrip("\ufeff")
    doc = BomDoc(source=source, sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest())
    reader = csv.reader(io.StringIO(raw), delimiter=_delimiter(raw))
    header: list[str] | None = None
    mapping: dict[int, str] = {}
    variant_cols: dict[int, str] = {}
    seen_refs: dict[str, int] = {}
    for line_no, cells in enumerate(reader, start=1):
        if not any(c.strip() for c in cells):
            continue
        if header is None:
            header = [c.strip() for c in cells]
            for idx, name in enumerate(header):
                canon = _canonical(name)
                if canon:
                    mapping[idx] = canon
            doc.columns = header
            if "designator" not in mapping.values():
                doc.issues.append(ParseIssue(source, line_no, "BOM_NO_DESIGNATOR_COLUMN",
                                             "no designator column found in header"))
            continue
        fields: dict[str, str] = {}
        flags: dict[str, str] = {}
        for idx, value in enumerate(cells):
            if idx >= len(header):
                break
            if idx in mapping:
                fields[mapping[idx]] = value.strip()
            elif value.strip():
                name = header[idx]
                if value.strip().lower() in VARIANT_FLAG_VALUES:
                    flags[name] = value.strip()
                    variant_cols[idx] = name
        refs = expand_designators(fields.get("designator", ""))
        if not refs:
            doc.issues.append(ParseIssue(source, line_no, "BOM_ROW_NO_DESIGNATOR", "row has no designator"))
        for ref in refs:
            if ref in seen_refs:
                doc.issues.append(ParseIssue(source, line_no, "BOM_DUPLICATE_DESIGNATOR",
                                             f"{ref} already listed on line {seen_refs[ref]}"))
            else:
                seen_refs[ref] = line_no
        dnp = fields.get("dnp", "").strip().lower() in DNP_TRUE
        quantity = fields.get("quantity", "")
        if quantity.isdigit() and refs and int(quantity) != len(refs):
            doc.issues.append(ParseIssue(source, line_no, "BOM_QUANTITY_MISMATCH",
                                         f"quantity {quantity} but {len(refs)} designators"))
        doc.rows.append(BomRow(line=line_no, designators=refs, fields=fields, dnp=dnp, variant_flags=flags))
    if header is None:
        doc.issues.append(ParseIssue(source, 0, "BOM_EMPTY", "file has no header row"))
    return doc


def read_bom(path: str | Path) -> BomDoc:
    data = Path(path).read_bytes()
    return parse_bom_text(data.decode("utf-8-sig", errors="replace"), Path(path).name)


_BOM_SKIP_DIRS = frozenset({".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
                            ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hw-audit"})
_ELECTRICAL_FIELDS = ("value", "footprint", "mpn", "lcsc")


def find_bom(project_path: str | Path) -> Path | None:
    """Find the single plausible BOM CSV next to a project.

    A file qualifies only when it parses with a designator column, at least one designator, and at least one
    electrical field. Several equally plausible candidates are treated as ambiguous and ``None`` is returned;
    guessing could attach an unrelated table to the audit.
    """
    root = Path(project_path).expanduser()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        return None
    scored: list[tuple[int, str, Path]] = []
    for path in sorted(root.rglob("*.csv")):
        if any(part in _BOM_SKIP_DIRS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        doc = parse_bom_text(text, path.name)
        rows = [row for row in doc.rows if row.designators]
        if not rows:
            continue
        if not any(row.fields.get(field) for row in rows for field in _ELECTRICAL_FIELDS):
            continue
        name = path.stem.lower()
        score = 2 if ("bom" in name or "物料" in name) else 1
        scored.append((score, name, path))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], item[1]))
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][2]
