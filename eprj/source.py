"""Read-only, bounded access to a project folder or a zip container.

All relative paths are validated: no absolute paths, no drive letters, no '..' segments, and no symlink escapes.
Zip members get Zip-Slip, size and compression-ratio checks. Nothing is extracted to disk.
"""

from __future__ import annotations

<<<<<<< HEAD
import json
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any
=======
import zipfile
from pathlib import Path, PurePosixPath
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f

from ..errors import ParseError, PathForbiddenError

DEFAULT_MAX_FILE_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 200 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200


def validate_rel(rel: str) -> str:
    text = rel.replace("\\", "/").strip()
    if not text or text.startswith("/") or ":" in text.split("/")[0]:
        raise PathForbiddenError("path_absolute_forbidden", path=rel)
    parts = PurePosixPath(text).parts
    if any(part in ("..", "") for part in parts):
        raise PathForbiddenError("path_traversal_forbidden", path=rel)
    return "/".join(parts)


class FolderSource:
    kind = "folder"

    def __init__(self, root: Path, max_file_bytes: int = DEFAULT_MAX_FILE_BYTES) -> None:
        self.root = root.resolve()
        self.max_file_bytes = max_file_bytes

    def _resolve(self, rel: str) -> Path:
        target = (self.root / validate_rel(rel)).resolve()
        if not target.is_relative_to(self.root):
            raise PathForbiddenError("path_traversal_forbidden", path=rel)
        return target

    def exists(self, rel: str) -> bool:
        try:
            return self._resolve(rel).is_file()
        except PathForbiddenError:
            return False

    def read_bytes(self, rel: str) -> bytes:
        target = self._resolve(rel)
        if target.stat().st_size > self.max_file_bytes:
            raise ParseError("file_too_large", path=rel)
        return target.read_bytes()

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8-sig", errors="replace")

    def list_files(self, suffixes: tuple[str, ...], under: str = "") -> list[str]:
        base = self._resolve(under) if under else self.root
        if not base.is_dir():
            return []
        found = []
        for path in base.rglob("*"):
            if path.is_file() and path.suffix.lower() in suffixes:
                found.append(path.relative_to(self.root).as_posix())
        return sorted(found)

    def display_name(self) -> str:
        return self.root.name


class ZipSource:
    kind = "zip"

    def __init__(self, path: Path, max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
                 max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES) -> None:
        self.path = path
        self.max_file_bytes = max_file_bytes
        self.max_total_bytes = max_total_bytes
        self._zip = zipfile.ZipFile(path)
        total = 0
        self._members: dict[str, zipfile.ZipInfo] = {}
        for info in self._zip.infolist():
            if info.is_dir():
                continue
            name = validate_rel(info.filename)
            if info.file_size > max_file_bytes:
                raise ParseError("file_too_large", path=name)
            if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                raise ParseError("zip_bomb_suspected", path=name)
            total += info.file_size
            if total > max_total_bytes:
                raise ParseError("project_too_large", path=path.name)
            self._members[name] = info

    def exists(self, rel: str) -> bool:
        return validate_rel(rel) in self._members

    def read_bytes(self, rel: str) -> bytes:
        name = validate_rel(rel)
        if name not in self._members:
            raise ParseError("file_missing", path=rel)
        return self._zip.read(self._members[name])

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8-sig", errors="replace")

    def list_files(self, suffixes: tuple[str, ...], under: str = "") -> list[str]:
        prefix = validate_rel(under) + "/" if under else ""
        return sorted(n for n in self._members if n.startswith(prefix) and n.lower().endswith(suffixes))

    def display_name(self) -> str:
        return self.path.stem

    def close(self) -> None:
        self._zip.close()
<<<<<<< HEAD


def split_epru_documents(text: str) -> list[dict[str, Any]]:
    """Split a ``.epru`` record stream into one dict per ``DOCHEAD`` document.

    Each entry holds the parsed ``DOCHEAD`` data, the document's ``META`` records (titles and relations) and the
    raw record lines. Malformed lines are skipped, mirroring the tolerant reader used for the other formats.
    """
    documents: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "||" not in line:
            continue
        meta_text, data_text = line.split("||", 1)
        try:
            meta = json.loads(meta_text)
        except json.JSONDecodeError:
            continue
        if not isinstance(meta, dict):
            continue
        if meta.get("type") == "DOCHEAD":
            if current is not None:
                documents.append(current)
            try:
                head = json.loads(data_text.strip().rstrip("|").strip())
            except json.JSONDecodeError:
                head = {}
            current = {"head": head if isinstance(head, dict) else {}, "metas": [], "lines": [line]}
            continue
        if current is None:
            continue
        current["lines"].append(line)
        if meta.get("type") == "META":
            try:
                data = json.loads(data_text.strip().rstrip("|").strip())
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                current["metas"].append(data)
    if current is not None:
        documents.append(current)
    return documents


def _doc_kind(doc: dict[str, Any]) -> str:
    return str((doc.get("head") or {}).get("docType") or "")


def _doc_uuid(doc: dict[str, Any]) -> str:
    return str((doc.get("head") or {}).get("uuid") or "")


def _doc_updated(doc: dict[str, Any]) -> int:
    try:
        return int((doc.get("head") or {}).get("updateTime") or 0)
    except (TypeError, ValueError):
        return 0


def _doc_meta(doc: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for meta in doc.get("metas") or []:
        if isinstance(meta, dict):
            out.update(meta)
    return out


def _newest(documents: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the deterministic newest document: highest updateTime, then highest uuid."""
    if not documents:
        return None
    return max(documents, key=lambda d: (_doc_updated(d), _doc_uuid(d)))


class EpruSource:
    """Expose the virtual documents inside a ``.epru`` container as normal ``.esch2``/``.epcb2`` files.

    ``.epro2`` releases store every document in one JSON-line ``.epru`` stream instead of the ``sch/`` + ``pcb/``
    folder layout. This adapter selects one board, its newest schematic and PCB (plus every embedded symbol/device)
    and re-presents them under virtual paths so the existing parsers run unchanged. It is strictly read-only.
    """

    kind = "epru"

    def __init__(self, inner: FolderSource | ZipSource, epru_rel: str) -> None:
        self.inner = inner
        self.epru_rel = validate_rel(epru_rel)
        self._documents = split_epru_documents(inner.read_text(self.epru_rel))
        self._virtual: dict[str, str] = {}
        self.selection: dict[str, Any] = {"source": "epru", "file": self.epru_rel}
        self.issues: list[dict[str, Any]] = []
        self._build()

    def _build(self) -> None:
        boards = [d for d in self._documents if _doc_kind(d) == "BOARD"]
        board = _newest(boards)
        board_uuid = _doc_uuid(board) if board else ""
        if board is None:
            self.issues.append({"code": "EPRU_BOARD_MISSING",
                                "message": "no BOARD document found; using the newest schematic/PCB"})

        schs = [d for d in self._documents if _doc_kind(d) == "SCH"]
        if board_uuid:
            scoped = [d for d in schs if str(_doc_meta(d).get("board") or "") == board_uuid]
            schs = scoped or schs
        sch = _newest(schs)
        sch_uuid = _doc_uuid(sch) if sch else ""

        pages = [d for d in self._documents if _doc_kind(d) == "SCH_PAGE"]
        if sch_uuid:
            pages = [d for d in pages if str(_doc_meta(d).get("schematic") or "") == sch_uuid]

        pcbs = [d for d in self._documents if _doc_kind(d) == "PCB"]
        if board_uuid:
            scoped = [d for d in pcbs if str(_doc_meta(d).get("board") or "") == board_uuid]
            pcbs = scoped or pcbs
        pcb = _newest(pcbs)

        symbols = [d for d in self._documents if _doc_kind(d) in ("SYMBOL", "DEVICE")]
        footprints = [d for d in self._documents if _doc_kind(d) == "FOOTPRINT"]
        config = [d for d in self._documents if _doc_kind(d) == "CONFIG"]

        if sch is not None or pages:
            chunk_docs = ([sch] if sch is not None else []) + pages + symbols
            rel = f"sch/{sch_uuid or 'epru'}.esch2"
            self._virtual[rel] = "\n".join(line for doc in chunk_docs for line in doc["lines"])
            self.selection["schematic"] = sch_uuid
            self.selection["pages"] = [{"uuid": _doc_uuid(p), "title": str(_doc_meta(p).get("title") or "")}
                                       for p in pages]
        if pcb is not None:
            rel = f"pcb/{_doc_uuid(pcb)}.epcb2"
            chunk_docs = [pcb] + footprints
            self._virtual[rel] = "\n".join(line for doc in chunk_docs for line in doc["lines"])
            self.selection["pcb"] = _doc_uuid(pcb)
        if config:
            rel = "sch/epru.ecfg"
            self._virtual[rel] = "\n".join(line for doc in config for line in doc["lines"])
        variants = [d for d in self._documents
                    if _doc_kind(d) == "VARIANT" or any("GROUP_DATA" in line for line in d["lines"])]
        if variants:
            rel = "sch/epru.evar"
            self._virtual[rel] = "\n".join(line for doc in variants for line in doc["lines"])
        self.selection["board"] = board_uuid
        if board is not None:
            self.selection["board_title"] = str(_doc_meta(board).get("title") or "")
        self.selection["documents"] = len(self._documents)

    # -- source interface -------------------------------------------------------------------------------------
    def exists(self, rel: str) -> bool:
        try:
            return validate_rel(rel) in self._virtual
        except PathForbiddenError:
            return False

    def read_bytes(self, rel: str) -> bytes:
        name = validate_rel(rel)
        if name not in self._virtual:
            raise ParseError("file_missing", path=rel)
        return self._virtual[name].encode("utf-8")

    def read_text(self, rel: str) -> str:
        return self.read_bytes(rel).decode("utf-8")

    def list_files(self, suffixes: tuple[str, ...], under: str = "") -> list[str]:
        prefix = validate_rel(under) + "/" if under else ""
        return sorted(n for n in self._virtual if n.startswith(prefix) and n.lower().endswith(suffixes))

    def display_name(self) -> str:
        return Path(self.epru_rel).stem
=======
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f
