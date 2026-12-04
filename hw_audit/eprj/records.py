"""Reader for the EasyEDA Pro V3 line-record format used by .esch2 / .epcb2 / .ecfg / .evar / .epan2.

Each non-empty line is ``<meta-json>||<data-json>|``. ``DOCHEAD`` starts a new document inside the same file,
and one file commonly holds several documents (sheet, embedded symbols, footprints, devices).
Empty data (``{...}|||``) is legal in real files and is read as an empty object.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..models import ParseIssue


@dataclass
class Record:
    line: int
    type: str
    id: str
    ticket: int | None
    data: dict[str, Any]
    doc: int


@dataclass
class Document:
    index: int
    doc_type: str | None
    uuid: str | None
    head: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)
    records: list[Record] = field(default_factory=list)

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or "")

    def of_type(self, *types: str) -> list[Record]:
        return [r for r in self.records if r.type in types]


def _json_object(text: str) -> Any:
    return json.loads(text) if text else {}


def parse_text(text: str, path: str = "") -> tuple[list[Document], list[ParseIssue]]:
    docs: list[Document] = []
    issues: list[ParseIssue] = []
    current: Document | None = None
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if "||" not in line:
            issues.append(ParseIssue(path, lineno, "NO_SEPARATOR", "line has no '||' separator"))
            continue
        meta_text, data_text = line.split("||", 1)
        data_text = data_text.strip().rstrip("|").strip()
        try:
            meta = _json_object(meta_text.strip())
            data = _json_object(data_text)
        except json.JSONDecodeError as exc:
            issues.append(ParseIssue(path, lineno, "BAD_JSON", str(exc.msg)))
            continue
        if not isinstance(meta, dict):
            issues.append(ParseIssue(path, lineno, "BAD_META", "meta is not an object"))
            continue
        if not isinstance(data, dict):
            data = {"value": data}
        rtype = str(meta.get("type", ""))
        if rtype == "DOCHEAD":
            current = Document(
                index=len(docs),
                doc_type=data.get("docType"),
                uuid=data.get("uuid"),
                head=data,
            )
            docs.append(current)
            continue
        if current is None:
            current = Document(index=0, doc_type=None, uuid=None, head={})
            docs.append(current)
        if rtype == "META" and not current.meta:
            current.meta = data
        current.records.append(
            Record(
                line=lineno,
                type=rtype,
                id=str(meta.get("id", "")),
                ticket=meta.get("ticket"),
                data=data,
                doc=current.index,
            )
        )
    return docs, issues


def parse_id_tuple(record_id: str) -> list[str]:
    """Some record ids are JSON arrays serialised as strings, e.g. ["PAD_NET", comp, num, pad]."""
    if record_id.startswith("["):
        try:
            value = json.loads(record_id)
            if isinstance(value, list):
                return [str(v) for v in value]
        except json.JSONDecodeError:
            pass
    return [record_id]


def attributes_by_parent(records: list[Record]) -> dict[str, dict[str, str]]:
    """Collect ATTR records (key/value) grouped by their parentId."""
    out: dict[str, dict[str, str]] = {}
    for rec in records:
        if rec.type != "ATTR":
            continue
        parent = str(rec.data.get("parentId") or "")
        key = rec.data.get("key")
        if not key:
            continue
        value = rec.data.get("value")
        out.setdefault(parent, {})[str(key)] = "" if value is None else str(value)
    return out
