"""Workspace helpers shared by the CLI, the IDE and the tool registry.

All file access goes through :func:`resolve_in`, which refuses absolute paths and any path that resolves outside
the workspace (including symlinks). Directory listings intentionally skip VCS, virtualenv and tool cache folders.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .errors import PathForbiddenError, ProjectNotFoundError

SKIP_DIRS = frozenset({".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
                       ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hw-audit", "build", "dist",
                       "opencode-dev", "hw-zip", "projects"})
PROJECT_GLOBS = ("*.eprj3", "*.epro2", "*.zip")


def resolve_in(root: Path, rel: str | Path | None) -> Path:
    """Resolve ``rel`` inside ``root``; ``None`` or an empty string resolves to the root itself."""
    base = root.resolve()
    if rel in (None, ""):
        return base
    text = str(rel)
    candidate = Path(text).expanduser()
    if candidate.is_absolute() or candidate.drive:
        raise PathForbiddenError("path_absolute_forbidden", path=text)
    target = (base / candidate).resolve()
    if not target.is_relative_to(base):
        raise PathForbiddenError("path_traversal_forbidden", path=text)
    return target


def relative_label(root: Path, target: Path) -> str:
    try:
        return target.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return target.name


def detect_project(root: Path) -> Path | None:
    """Find the single project a workspace refers to.

    A project can be the ``.eprj3`` index file, the folder that contains it, a zip archive, or a bare folder with
    ``sch/`` and ``pcb/``. Nested projects are searched, but tool/VCS folders are ignored.
    """
    root = root.resolve()
    if root.is_file():
        return root
    direct: list[Path] = []
    for pattern in PROJECT_GLOBS:
        direct.extend(sorted(root.glob(pattern)))
    if direct:
        return sorted(direct, key=lambda p: (p.suffix.lower() != ".eprj3", p.name.lower()))[0]
    for candidate in sorted(root.rglob("*.eprj3")):
        if not any(part in SKIP_DIRS for part in candidate.parts):
            return candidate
    for pattern in ("*.epro2", "*.zip"):
        for candidate in sorted(root.rglob(pattern)):
            if not any(part in SKIP_DIRS for part in candidate.parts):
                return candidate
    if (root / "sch").is_dir() and (root / "pcb").is_dir():
        return root
    return None


def require_project(root: Path, project: str | Path | None = None) -> Path:
    if project not in (None, ""):
        target = resolve_in(root, project)
        if not target.exists():
            raise ProjectNotFoundError("project_path_missing", path=str(project))
        return target
    found = detect_project(root)
    if found is None:
        raise ProjectNotFoundError("project_none_detected", path=str(root))
    return found


def iter_children(path: Path) -> Iterable[Path]:
    try:
        children = list(path.iterdir())
    except OSError:
        return []
    return sorted(children, key=lambda p: (not p.is_dir(), p.name.lower()))


def tree_entries(root: Path, rel: str | Path | None = "") -> list[dict[str, Any]]:
    """List one directory level, with paths relative to the workspace root."""
    target = resolve_in(root, rel)
    if not target.exists():
        raise FileNotFoundError(str(rel))
    if not target.is_dir():
        raise NotADirectoryError(str(rel))
    out: list[dict[str, Any]] = []
    for child in iter_children(target):
        if child.name in SKIP_DIRS:
            continue
        if child.is_symlink() and not child.resolve().is_relative_to(root.resolve()):
            continue
        is_dir = child.is_dir()
        try:
            size = None if is_dir else child.stat().st_size
        except OSError:
            size = None
        out.append({"name": child.name, "path": relative_label(root, child), "type": "dir" if is_dir else "file",
                    "size": size})
    return out


def is_binary(raw: bytes) -> bool:
    return b"\x00" in raw[:2048]
