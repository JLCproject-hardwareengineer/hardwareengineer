"""Read-only, bounded access to a project folder or a zip container.

All relative paths are validated: no absolute paths, no drive letters, no '..' segments, and no symlink escapes.
Zip members get Zip-Slip, size and compression-ratio checks. Nothing is extracted to disk.
"""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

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
