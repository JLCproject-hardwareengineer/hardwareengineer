"""Local knowledge plane: component index, engineering handbook and full-text search.

The database is ordinary SQLite (FTS5) stored under ``<workspace>/.hw-audit/knowledge.sqlite3``. No vendor data is
invented: components arrive from a live EasyEDA library sync, an imported CSV/JSONL, a BOM, or the clearly-labelled
built-in reference set. Engineering notes are authored locally and carry their license/source metadata.
"""

from __future__ import annotations

from .db import (
    connect,
    default_db_path,
    init_schema,
    search_components,
    search_knowledge,
    stats,
    upsert_component,
    upsert_document,
)

__all__ = [
    "connect",
    "default_db_path",
    "init_schema",
    "search_components",
    "search_knowledge",
    "stats",
    "upsert_component",
    "upsert_document",
]
