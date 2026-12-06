"""SQLite/FTS5 storage for the component index and engineering knowledge.

Tables are additive and versioned. Component and chunk search use the FTS5 trigram tokenizer, which handles both
English substrings and Chinese text without a word segmenter; if a query is too short or contains CJK, the caller
falls back to LIKE so a two-character Chinese term still works.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_TOKEN = re.compile(r"[\w\u3400-\u9fff.+/-]+", re.UNICODE)

COMPONENT_COLUMNS = (
    "lcsc", "mpn", "manufacturer", "package", "category", "description", "basic", "stock", "price",
    "datasheet", "attributes", "source", "source_ref", "updated_at",
)


def default_db_path(workspace: str | Path) -> Path:
    return Path(workspace) / ".hw-audit" / "knowledge.sqlite3"


def connect(path: str | Path | None = None, *, workspace: str | Path | None = None) -> sqlite3.Connection:
    target = Path(path).expanduser() if path not in (None, "") else default_db_path(workspace or Path.cwd())
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS components (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lcsc TEXT NOT NULL DEFAULT '',
            mpn TEXT NOT NULL DEFAULT '',
            manufacturer TEXT NOT NULL DEFAULT '',
            package TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            basic INTEGER,
            stock INTEGER,
            price TEXT,
            datasheet TEXT,
            attributes TEXT,
            source TEXT NOT NULL DEFAULT 'user',
            source_ref TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_components_lcsc
            ON components(lcsc) WHERE lcsc <> '';
        CREATE INDEX IF NOT EXISTS idx_components_mpn ON components(mpn);
        CREATE INDEX IF NOT EXISTS idx_components_category ON components(category);
        CREATE VIRTUAL TABLE IF NOT EXISTS components_fts USING fts5(
            lcsc, mpn, manufacturer, package, category, description, attributes,
            content='components', content_rowid='id', tokenize='trigram'
        );
        CREATE TRIGGER IF NOT EXISTS components_ai AFTER INSERT ON components BEGIN
            INSERT INTO components_fts(rowid, lcsc, mpn, manufacturer, package, category, description, attributes)
            VALUES (new.id, new.lcsc, new.mpn, new.manufacturer, new.package, new.category, new.description,
                    new.attributes);
        END;
        CREATE TRIGGER IF NOT EXISTS components_ad AFTER DELETE ON components BEGIN
            INSERT INTO components_fts(components_fts, rowid, lcsc, mpn, manufacturer, package, category,
                                       description, attributes)
            VALUES ('delete', old.id, old.lcsc, old.mpn, old.manufacturer, old.package, old.category,
                    old.description, old.attributes);
        END;
        CREATE TRIGGER IF NOT EXISTS components_au AFTER UPDATE ON components BEGIN
            INSERT INTO components_fts(components_fts, rowid, lcsc, mpn, manufacturer, package, category,
                                       description, attributes)
            VALUES ('delete', old.id, old.lcsc, old.mpn, old.manufacturer, old.package, old.category,
                    old.description, old.attributes);
            INSERT INTO components_fts(rowid, lcsc, mpn, manufacturer, package, category, description, attributes)
            VALUES (new.id, new.lcsc, new.mpn, new.manufacturer, new.package, new.category, new.description,
                    new.attributes);
        END;

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'note',
            license TEXT,
            url TEXT,
            sha256 TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(source, title)
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL,
            heading TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id, ordinal);
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            heading, text, content='chunks', content_rowid='id', tokenize='trigram'
        );
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, heading, text) VALUES (new.id, new.heading, new.text);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, heading, text) VALUES ('delete', old.id, old.heading, old.text);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, heading, text) VALUES ('delete', old.id, old.heading, old.text);
            INSERT INTO chunks_fts(rowid, heading, text) VALUES (new.id, new.heading, new.text);
        END;

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            title TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            tool TEXT,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    conn.commit()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "resistor": ["电阻"], "capacitor": ["电容"], "inductor": ["电感"], "ferrite bead": ["磁珠"],
    "diode": ["二极管"], "led": ["发光二极管", "灯"], "transistor": ["三极管", "晶体管"],
    "crystal": ["晶振"], "connector": ["连接器", "接插件"], "switch": ["开关", "按键"],
    "fuse": ["保险丝"], "relay": ["继电器"], "sensor": ["传感器"], "regulator": ["稳压器", "电源"],
    "mcu": ["单片机", "主控"], "module": ["模块"], "level shifter": ["电平转换"],
    "protection": ["保护", "静电"], "ic": ["芯片", "集成电路"], "test point": ["测试点"],
}


def _merge_keywords(attributes: Any, category: str) -> str:
    value: dict[str, Any]
    if isinstance(attributes, dict):
        value = dict(attributes)
    elif isinstance(attributes, str) and attributes.strip():
        try:
            parsed = json.loads(attributes)
            value = parsed if isinstance(parsed, dict) else {"raw": attributes}
        except ValueError:
            value = {"raw": attributes}
    else:
        value = {}
    keywords = value.get("keywords")
    if not isinstance(keywords, list):
        keywords = []
    for word in CATEGORY_KEYWORDS.get(category.lower(), []):
        if word not in keywords:
            keywords.append(word)
    if keywords:
        value["keywords"] = keywords
    return json.dumps(value, ensure_ascii=False, sort_keys=True) if value else ""


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _basic(value: Any) -> int | None:
    if value in (None, ""):
        return None
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y", "basic", "基础", "基础库"):
        return 1
    if text in ("0", "false", "no", "n", "extended", "扩展", "扩展库"):
        return 0
    return None


def _stock(value: Any) -> int | None:
    try:
        return int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


def _json(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def upsert_component(conn: sqlite3.Connection, item: dict[str, Any], *, source: str = "user",
                     source_ref: str | None = None) -> tuple[int, bool]:
    """Insert or update one component. Returns ``(rowid, created)``.

    Rows with an LCSC id are matched by it; rows without one are matched by MPN + package + manufacturer so repeated
    imports do not multiply entries.
    """
    lcsc = _clean(item.get("lcsc")).upper()
    mpn = _clean(item.get("mpn"))
    package = _clean(item.get("package") or item.get("footprint"))
    manufacturer = _clean(item.get("manufacturer") or item.get("mfr"))
    if not (lcsc or mpn):
        raise ValueError("component needs lcsc or mpn")
    values = {
        "lcsc": lcsc,
        "mpn": mpn,
        "manufacturer": manufacturer,
        "package": package,
        "category": _clean(item.get("category")),
        "description": _clean(item.get("description") or item.get("name")),
        "basic": _basic(item.get("basic")),
        "stock": _stock(item.get("stock")),
        "price": _json(item.get("price")),
        "datasheet": _clean(item.get("datasheet")),
        "attributes": _merge_keywords(item.get("attributes"), _clean(item.get("category"))),
        "source": _clean(source) or "user",
        "source_ref": _clean(source_ref),
        "updated_at": now(),
    }
    if lcsc:
        existing = conn.execute("SELECT id FROM components WHERE lcsc = ?", (lcsc,)).fetchone()
    else:
        existing = conn.execute(
            "SELECT id FROM components WHERE lcsc = '' AND mpn = ? AND package = ? AND manufacturer = ?",
            (mpn, package, manufacturer)).fetchone()
    if existing:
        assignments = ", ".join(f"{column} = ?" for column in COMPONENT_COLUMNS if column != "lcsc")
        params = [values[column] for column in COMPONENT_COLUMNS if column != "lcsc"]
        conn.execute(f"UPDATE components SET {assignments} WHERE id = ?", (*params, existing["id"]))
        conn.commit()
        return int(existing["id"]), False
    columns = ", ".join(COMPONENT_COLUMNS)
    placeholders = ", ".join("?" for _ in COMPONENT_COLUMNS)
    cursor = conn.execute(f"INSERT INTO components ({columns}) VALUES ({placeholders})",
                          [values[column] for column in COMPONENT_COLUMNS])
    conn.commit()
    return int(cursor.lastrowid), True


def component_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    for key in ("price", "attributes"):
        value = item.get(key)
        if value:
            try:
                item[key] = json.loads(value)
            except (TypeError, ValueError):
                pass
    return item


def upsert_document(conn: sqlite3.Connection, *, title: str, source: str, text: str,
                    kind: str = "note", license: str | None = None, url: str | None = None,
                    sha256: str | None = None, chunks: Iterable[tuple[str, str]] | None = None) -> int:
    existing = conn.execute("SELECT id FROM documents WHERE source = ? AND title = ?",
                            (source, title)).fetchone()
    if existing:
        document_id = int(existing["id"])
        conn.execute("UPDATE documents SET kind = ?, license = ?, url = ?, sha256 = ?, updated_at = ? WHERE id = ?",
                     (kind, license, url, sha256, now(), document_id))
        conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
    else:
        cursor = conn.execute(
            "INSERT INTO documents(title, source, kind, license, url, sha256, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", (title, source, kind, license, url, sha256, now()))
        document_id = int(cursor.lastrowid)
    parts = list(chunks) if chunks is not None else chunk_text(text)
    for ordinal, (heading, chunk) in enumerate(parts):
        conn.execute("INSERT INTO chunks(document_id, ordinal, heading, text) VALUES (?, ?, ?, ?)",
                     (document_id, ordinal, heading, chunk))
    conn.commit()
    return document_id


def _tokens(query: str) -> list[str]:
    return [token for token in _TOKEN.findall(query or "") if token]


def _has_cjk(text: str) -> bool:
    return bool(_CJK.search(text or ""))


def _fts_match(tokens: list[str]) -> str | None:
    cleaned = []
    for token in tokens:
        token = token.replace('"', "").strip()
        if len(token) >= 3 and not _has_cjk(token):
            cleaned.append(f'"{token}"')
    return " AND ".join(cleaned) if cleaned else None


def _like_rows(conn: sqlite3.Connection, query: str, limit: int, category: str | None) -> list[sqlite3.Row]:
    tokens = _tokens(query)
    if not tokens:
        sql = "SELECT * FROM components"
        params: list[Any] = []
        if category:
            sql += " WHERE category = ?"
            params.append(category)
        sql += " ORDER BY COALESCE(basic, 0) DESC, COALESCE(stock, 0) DESC, id ASC LIMIT ?"
        params.append(limit)
        return list(conn.execute(sql, params))
    clauses = []
    params = []
    for token in tokens:
        clauses.append("(lcsc LIKE ? OR mpn LIKE ? OR manufacturer LIKE ? OR package LIKE ? OR category LIKE ? "
                       "OR description LIKE ? OR attributes LIKE ?)")
        params.extend([f"%{token}%"] * 7)
    sql = "SELECT * FROM components WHERE (" + " OR ".join(clauses) + ")"
    if category:
        sql += " AND category = ?"
        params.append(category)
    params.append(max(limit * 10, 50))
    rows = list(conn.execute(sql + " LIMIT ?", params))
    lowered = [token.lower() for token in tokens]
    exact_lcsc = query.strip().upper()
    exact_mpn = query.strip().lower()

    def score(row: sqlite3.Row) -> tuple[Any, ...]:
        haystack = " ".join(str(row[key] or "") for key in
                            ("lcsc", "mpn", "manufacturer", "package", "category", "description",
                             "attributes")).lower()
        hits = sum(1 for token in lowered if token in haystack)
        exact = 10 if (str(row["lcsc"]).upper() == exact_lcsc
                       or str(row["mpn"]).lower() == exact_mpn) else 0
        return (-(hits + exact), -(int(row["basic"] or 0)), -(int(row["stock"] or 0)), row["id"])

    rows.sort(key=score)
    return rows[:limit]


def search_components(conn: sqlite3.Connection, query: str, *, limit: int = 20,
                      category: str | None = None) -> list[dict[str, Any]]:
    query = (query or "").strip()
    tokens = _tokens(query)
    match = _fts_match(tokens)
    rows: list[sqlite3.Row] = []
    if match and not _has_cjk(query):
        sql = ("SELECT c.*, bm25(components_fts) AS rank FROM components_fts f "
               "JOIN components c ON c.id = f.rowid WHERE components_fts MATCH ?")
        params: list[Any] = [match]
        if category:
            sql += " AND c.category = ?"
            params.append(category)
        sql += " ORDER BY rank ASC, COALESCE(c.basic, 0) DESC, COALESCE(c.stock, 0) DESC LIMIT ?"
        params.append(limit)
        try:
            rows = list(conn.execute(sql, params))
        except sqlite3.OperationalError:
            rows = []
    if not rows:
        rows = _like_rows(conn, query, limit, category)
    return [component_from_row(row) for row in rows]


def search_knowledge(conn: sqlite3.Connection, query: str, *, limit: int = 6) -> list[dict[str, Any]]:
    query = (query or "").strip()
    tokens = _tokens(query)
    match = _fts_match(tokens)
    rows: list[sqlite3.Row] = []
    if match and not _has_cjk(query):
        try:
            rows = list(conn.execute(
                "SELECT c.id AS chunk_id, c.heading, c.text, d.id AS document_id, d.title, d.source, d.kind, "
                "d.license, d.url, bm25(chunks_fts) AS rank, "
                "snippet(chunks_fts, 1, '[', ']', '…', 18) AS snippet "
                "FROM chunks_fts f JOIN chunks c ON c.id = f.rowid JOIN documents d ON d.id = c.document_id "
                "WHERE chunks_fts MATCH ? ORDER BY rank ASC LIMIT ?", (match, limit)))
        except sqlite3.OperationalError:
            rows = []
    if not rows:
        if not tokens:
            rows = list(conn.execute(
                "SELECT c.id AS chunk_id, c.heading, c.text, d.id AS document_id, d.title, d.source, d.kind, "
                "d.license, d.url, 0 AS rank, substr(c.text, 1, 300) AS snippet "
                "FROM chunks c JOIN documents d ON d.id = c.document_id ORDER BY d.id, c.ordinal LIMIT ?", (limit,)))
        else:
            clauses, params = [], []
            for token in tokens:
                clauses.append("(c.heading LIKE ? OR c.text LIKE ?)")
                params.extend([f"%{token}%", f"%{token}%"])
            params.append(max(limit * 10, 50))
            rows = list(conn.execute(
                "SELECT c.id AS chunk_id, c.heading, c.text, d.id AS document_id, d.title, d.source, d.kind, "
                "d.license, d.url, 0 AS rank, substr(c.text, 1, 300) AS snippet "
                "FROM chunks c JOIN documents d ON d.id = c.document_id WHERE " + " OR ".join(clauses) +
                " LIMIT ?", params))
            lowered = [token.lower() for token in tokens]

            def score(row: sqlite3.Row) -> tuple[Any, ...]:
                haystack = f"{row['heading']} {row['text']}".lower()
                hits = sum(1 for token in lowered if token in haystack)
                return (-hits, row["document_id"], row["chunk_id"])

            rows.sort(key=score)
            rows = rows[:limit]
    return [{
        "chunk_id": row["chunk_id"], "document_id": row["document_id"], "title": row["title"],
        "source": row["source"], "kind": row["kind"], "license": row["license"], "url": row["url"],
        "heading": row["heading"], "snippet": row["snippet"], "rank": row["rank"],
    } for row in rows]


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    components = conn.execute("SELECT COUNT(*) FROM components").fetchone()[0]
    documents = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    by_source = {row[0]: row[1] for row in conn.execute(
        "SELECT source, COUNT(*) FROM components GROUP BY source ORDER BY COUNT(*) DESC")}
    knowledge_by_source = {row[0]: row[1] for row in conn.execute(
        "SELECT source, COUNT(*) FROM documents GROUP BY source ORDER BY COUNT(*) DESC")}
    database = conn.execute("PRAGMA database_list").fetchone()
    return {
        "path": database["file"] if database else None,
        "schemaVersion": SCHEMA_VERSION,
        "components": components,
        "componentSources": by_source,
        "documents": documents,
        "chunks": chunks,
        "knowledgeSources": knowledge_by_source,
    }


def chunk_text(text: str, *, max_chars: int = 900, overlap: int = 120) -> list[tuple[str, str]]:
    """Split Markdown/plain text into heading-aware chunks with a small overlap."""
    clean = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not clean:
        return []
    sections: list[tuple[str, list[str]]] = []
    heading = ""
    buffer: list[str] = []
    for line in clean.splitlines():
        if re.match(r"^#{1,6}\s+", line):
            if buffer and "".join(buffer).strip():
                sections.append((heading, buffer))
            heading = line.lstrip("#").strip()
            buffer = []
        else:
            buffer.append(line)
    if buffer and "".join(buffer).strip():
        sections.append((heading, buffer))
    if not sections:
        sections = [("", clean.splitlines())]
    chunks: list[tuple[str, str]] = []
    for section_heading, lines in sections:
        paragraph = "\n".join(lines).strip()
        if len(paragraph) <= max_chars:
            if paragraph:
                chunks.append((section_heading, paragraph))
            continue
        start = 0
        while start < len(paragraph):
            end = min(len(paragraph), start + max_chars)
            if end < len(paragraph):
                boundary = paragraph.rfind("\n", start + max_chars // 2, end)
                if boundary == -1:
                    boundary = paragraph.rfind("。", start + max_chars // 2, end)
                if boundary != -1:
                    end = boundary + 1
            piece = paragraph[start:end].strip()
            if piece:
                chunks.append((section_heading, piece))
            if end >= len(paragraph):
                break
            start = max(end - overlap, start + 1)
    return chunks
