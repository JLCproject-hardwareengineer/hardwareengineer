"""Sharded, memory-bounded LCSC catalog store (format ``lcscat/1``).

Design goals
------------
* **Every file <= 100 MiB.**  The catalog is split into immutable shard files
  (``part-000.lcs`` ...).  A shard is rotated *before* it can cross
  ``MAX_SHARD_BYTES``; the writer asserts the limit for every shard it closes.
* **Bounded RAM.**  The query engine never loads the catalog into memory.  It
  keeps a tiny LRU cache of *decompressed blocks* (default budget 24 MiB,
  hard-capped below the 100 MB memory budget) plus small per-shard sparse
  indexes.  Code lookup is ``O(log blocks)`` + one block decompression;
  keyword search streams blocks one at a time.
* **Scales to 7.74M+ parts.**  Records are compact (dictionary-free, ``\\x1f``
  delimited, ``zlib`` compressed blocks of 256 records).  At the measured
  ~48 bytes/record a 7.74M-part catalog is ~370 MB on disk => 4-5 shards.

File layout of ``part-NNN.lcs``::

    magic       8 bytes   b"LCSCAT1\\x00"
    header_len  uint32 LE
    header      UTF-8 JSON: {"shard", "count", "first_code", "last_code",
                             "blocks": [[first_code, last_code, offset, length, count], ...]}
    blocks      concatenated zlib-compressed blocks, each block is
                "\\n"-joined records, each record "\\x1f"-joined fields:
                code, mpn, brand, category, package, description,
                stock, price, flags, source

Records inside a shard are ordered by ``code`` (plain string order); shards are
ordered and non-overlapping, which makes range lookup a binary search over the
manifest plus a binary search over the shard's block index.
"""

from __future__ import annotations

import argparse
import heapq
import json
import os
import sqlite3
import struct
import sys
import threading
import time
import zlib
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

FORMAT = "lcscat/1"
MAGIC = b"LCSCAT1\x00"
MAX_SHARD_BYTES = 12 * 1024 * 1024           # hard cap per shard file (12 MiB): many small 10-20 MB shards
SHARD_HEADER_RESERVE = 1024 * 1024           # reserved for the shard header
BLOCK_RECORDS = 256
LCSC_CATALOG_TARGET = 7_742_265              # public LCSC catalog size; expansion goal
MEMORY_BUDGET_BYTES = 100 * 1024 * 1024      # documented runtime memory budget
DEFAULT_CACHE_BYTES = 24 * 1024 * 1024       # decompressed-block LRU budget
DEFAULT_HEADER_CACHE_BYTES = 16 * 1024 * 1024

FLAG_OFFICIAL = 1
FLAG_IN_STOCK = 2
FLAG_HAS_PRICE = 4
FLAG_BASE = 8
FLAG_EXPAND = 16

FIELD_SEP = "\x1f"
RECORD_SEP = "\n"
FIELDS = ("code", "mpn", "brand", "category", "package", "description", "stock", "price", "flags", "source")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def data_dir() -> Path:
    override = os.environ.get("WB_DATA_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "data" / "workbench"


def catalog_dir() -> Path:
    override = os.environ.get("WB_CATALOG_DIR")
    return Path(override) if override else data_dir() / "catalog"


def staging_db_path() -> Path:
    override = os.environ.get("WB_STAGING_DB")
    return Path(override) if override else data_dir() / "catalog_staging.sqlite3"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text:
        return ""
    return (
        text.replace(FIELD_SEP, " ")
        .replace(RECORD_SEP, " ")
        .replace("\r", " ")
        .replace("\x00", "")
        .strip()
    )


def _fmt_price(value: Any) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return ""
    if num <= 0:
        return ""
    text = f"{num:.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _price_float(text: str) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def rss_bytes() -> int:
    """Current process resident set size in bytes (0 when unavailable)."""
    try:
        if os.name == "nt":
            import ctypes
            import ctypes.wintypes as wt

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wt.DWORD),
                    ("PageFaultCount", wt.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = wt.HANDLE
            psapi = ctypes.windll.psapi
            psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(_PMC), wt.DWORD]
            psapi.GetProcessMemoryInfo.restype = wt.BOOL
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return int(pmc.WorkingSetSize)
            return 0
        with open("/proc/self/statm", "r", encoding="ascii") as fh:
            pages = int(fh.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE")
    except Exception:  # noqa: BLE001 - best effort metric
        return 0


# ---------------------------------------------------------------------------
# Record encoding
# ---------------------------------------------------------------------------


def record_to_fields(rec: dict[str, Any]) -> list[str]:
    stock = rec.get("stock") or 0
    try:
        stock_i = max(0, int(stock))
    except (TypeError, ValueError):
        stock_i = 0
    flags = rec.get("flags")
    if flags is None:
        flags = 0
        if rec.get("official") or rec.get("footprint_source") == "jlc_library":
            flags |= FLAG_OFFICIAL
        if stock_i > 0:
            flags |= FLAG_IN_STOCK
        price_text = _fmt_price(rec.get("price"))
        if price_text:
            flags |= FLAG_HAS_PRICE
        klass = str(rec.get("jlc_class") or "").lower()
        if klass == "base":
            flags |= FLAG_BASE
        elif klass == "expand":
            flags |= FLAG_EXPAND
    else:
        price_text = _fmt_price(rec.get("price"))
    return [
        _clean(rec.get("code")).upper(),
        _clean(rec.get("mpn")),
        _clean(rec.get("brand")),
        _clean(rec.get("category")),
        _clean(rec.get("package")),
        _clean(rec.get("description")),
        str(stock_i),
        price_text,
        str(int(flags)),
        _clean(rec.get("source")),
    ]


def encode_record(rec: dict[str, Any]) -> str:
    return FIELD_SEP.join(record_to_fields(rec))


def decode_record(line: str) -> dict[str, Any]:
    parts = line.split(FIELD_SEP)
    if len(parts) < 10:
        parts += [""] * (10 - len(parts))
    code, mpn, brand, category, package, description, stock, price, flags, source = parts[:10]
    try:
        stock_i = int(stock or 0)
    except ValueError:
        stock_i = 0
    try:
        flags_i = int(flags or 0)
    except ValueError:
        flags_i = 0
    return {
        "code": code,
        "mpn": mpn,
        "brand": brand,
        "category": category,
        "package": package,
        "description": description,
        "stock": stock_i,
        "price": _price_float(price),
        "price_text": price,
        "flags": flags_i,
        "official": bool(flags_i & FLAG_OFFICIAL),
        "in_stock": bool(flags_i & FLAG_IN_STOCK),
        "jlc_class": "base" if flags_i & FLAG_BASE else ("expand" if flags_i & FLAG_EXPAND else ""),
        "source": source,
    }


# ---------------------------------------------------------------------------
# Writer / builder
# ---------------------------------------------------------------------------


class CatalogShardWriter:
    """Streams records (already sorted by code) into shard files <= 100 MiB."""

    def __init__(self, out_dir: Path, *, max_shard_bytes: int = MAX_SHARD_BYTES,
                 block_records: int = BLOCK_RECORDS, compress_level: int = 6) -> None:
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.max_shard_bytes = int(max_shard_bytes)
        self.data_budget = self.max_shard_bytes - SHARD_HEADER_RESERVE
        self.block_records = int(block_records)
        self.compress_level = int(compress_level)

        self._blocks: list[bytes] = []
        self._index: list[list[Any]] = []
        self._data_bytes = 0
        self._pending: list[str] = []
        self._pending_first = ""
        self._pending_last = ""
        self._count = 0
        self._first_code = ""
        self._last_code = ""
        self.shards: list[dict[str, Any]] = []
        self._last_key = ""
        self._max_block_bytes = 0

    # -- public API ---------------------------------------------------------
    def add(self, rec: dict[str, Any]) -> None:
        code = _clean(rec.get("code")).upper()
        if not code:
            return
        if self._last_key and code < self._last_key:
            raise ValueError(f"records must be added in ascending code order: {code} after {self._last_key}")
        self._last_key = code
        if not self._pending:
            self._pending_first = code
        self._pending.append(encode_record(rec))
        self._pending_last = code
        self._count += 1
        if not self._first_code:
            self._first_code = code
        self._last_code = code
        if len(self._pending) >= self.block_records:
            self._flush_block()

    def close(self) -> list[dict[str, Any]]:
        if self._pending:
            self._flush_block()
        if self._blocks:
            self._finish_shard()
        return self.shards

    def abort(self) -> None:
        self._blocks.clear()
        self._index.clear()
        self._pending.clear()

    # -- internals ----------------------------------------------------------
    def _flush_block(self) -> None:
        if not self._pending:
            return
        raw = RECORD_SEP.join(self._pending).encode("utf-8")
        blob = zlib.compress(raw, self.compress_level)
        if self._data_bytes + len(blob) > self.data_budget and self._blocks:
            self._finish_shard()
        self._blocks.append(blob)
        self._index.append([self._pending_first, self._pending_last, 0, len(blob), len(self._pending)])
        self._data_bytes += len(blob)
        self._max_block_bytes = max(self._max_block_bytes, len(blob))
        self._pending = []
        self._pending_first = ""
        self._pending_last = ""

    def _finish_shard(self) -> None:
        shard_no = len(self.shards)
        file_name = f"part-{shard_no:03d}.lcs"
        header = {
            "shard": shard_no,
            "count": sum(int(b[4]) for b in self._index),
            "first_code": self._index[0][0],
            "last_code": self._index[-1][1],
            "block_records": self.block_records,
            "blocks": [],
        }
        # The block offsets depend on the header length, and the header embeds the
        # offsets, so iterate to a fixed point (converges in 2 passes).
        base = 8 + 4
        offset = base
        blocks_out: list[list[Any]] = []
        for first, last, _off, length, count in self._index:
            blocks_out.append([first, last, offset, length, count])
            offset += length
        for _ in range(8):
            header["blocks"] = blocks_out
            header_bytes = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            new_base = 8 + 4 + len(header_bytes)
            if new_base == base:
                break
            shift = new_base - base
            blocks_out = [[b[0], b[1], b[2] + shift, b[3], b[4]] for b in blocks_out]
            base = new_base
        header["blocks"] = blocks_out
        header_bytes = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        total = 8 + 4 + len(header_bytes) + self._data_bytes
        if total > self.max_shard_bytes:
            raise RuntimeError(
                f"shard {file_name} would be {total} bytes, above the {self.max_shard_bytes} byte cap"
            )
        path = self.out_dir / file_name
        with open(path, "wb") as fh:
            fh.write(MAGIC)
            fh.write(struct.pack("<I", len(header_bytes)))
            fh.write(header_bytes)
            for blob in self._blocks:
                fh.write(blob)
        self.shards.append({
            "file": file_name,
            "bytes": total,
            "count": header["count"],
            "first_code": header["first_code"],
            "last_code": header["last_code"],
            "blocks": len(blocks_out),
        })
        self._blocks = []
        self._index = []
        self._data_bytes = 0


def _write_manifest(out_dir: Path, writer: CatalogShardWriter, *, total: int,
                    categories: list[dict[str, Any]] | None, sources: list[dict[str, Any]] | None,
                    meta: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = {
        "format": FORMAT,
        "generated_at": _now(),
        "total": total,
        "shard_count": len(writer.shards),
        "shard_max_bytes": writer.max_shard_bytes,
        "block_records": writer.block_records,
        "memory_budget_bytes": MEMORY_BUDGET_BYTES,
        "shards": writer.shards,
        "categories": categories or [],
        "sources": sources or [],
        "meta": meta or {},
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    return manifest


def _scan_staging(staging: Path) -> tuple[int, dict[str, int], dict[str, int]]:
    """Single streaming pass over the staging DB: totals, category and source counts."""
    conn = sqlite3.connect(f"file:{staging}?mode=ro", uri=True)
    try:
        total = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        cats = {str(r[0] or "Uncategorized"): int(r[1]) for r in
                conn.execute("SELECT category, COUNT(*) FROM parts GROUP BY category")}
        srcs = {str(r[0] or "unknown"): int(r[1]) for r in
                conn.execute("SELECT source, COUNT(*) FROM parts GROUP BY source")}
        return total, cats, srcs
    finally:
        conn.close()


def build_from_staging(staging_db: Path | str | None = None, out_dir: Path | str | None = None,
                       *, max_shard_bytes: int = MAX_SHARD_BYTES,
                       block_records: int = BLOCK_RECORDS,
                       progress: Any = None) -> dict[str, Any]:
    """Build shards from the lean staging SQLite (``parts`` table, ordered by code)."""
    staging = Path(staging_db) if staging_db else staging_db_path()
    out = Path(out_dir) if out_dir else catalog_dir()
    if not staging.exists():
        raise FileNotFoundError(f"staging catalog database not found: {staging.name}")
    out.mkdir(parents=True, exist_ok=True)

    total, cat_counts, src_counts = _scan_staging(staging)
    conn = sqlite3.connect(f"file:{staging}?mode=ro", uri=True)
    conn.text_factory = str
    writer = CatalogShardWriter(out, max_shard_bytes=max_shard_bytes, block_records=block_records)
    started = time.perf_counter()
    try:
        cur = conn.execute(
            "SELECT code, mpn, brand, category, package, description, stock, price, jlc_class, source "
            "FROM parts ORDER BY code"
        )
        seen = 0
        while True:
            rows = cur.fetchmany(4096)
            if not rows:
                break
            for code, mpn, brand, category, package, description, stock, price, jlc_class, source in rows:
                flags = 0
                try:
                    stock_i = int(stock or 0)
                except (TypeError, ValueError):
                    stock_i = 0
                price_text = _fmt_price(price)
                if stock_i > 0:
                    flags |= FLAG_IN_STOCK
                if price_text:
                    flags |= FLAG_HAS_PRICE
                klass = str(jlc_class or "").lower()
                if klass == "base":
                    flags |= FLAG_BASE
                elif klass == "expand":
                    flags |= FLAG_EXPAND
                writer.add({
                    "code": code, "mpn": mpn, "brand": brand, "category": category, "package": package,
                    "description": description, "stock": stock_i, "price": price_text, "flags": flags,
                    "source": source,
                })
                seen += 1
            if progress and seen % 100000 < 4096:
                progress({"phase": "build", "seen": seen, "total": total})
        shards = writer.close()
    finally:
        conn.close()
    # Remove stale shards that are no longer referenced.
    keep = {s["file"] for s in shards}
    for stale in out.glob("part-*.lcs"):
        if stale.name not in keep:
            stale.unlink(missing_ok=True)
    categories = [{"name": k, "count": v} for k, v in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    sources = [{"name": k, "count": v} for k, v in sorted(src_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    manifest = _write_manifest(
        out, writer, total=sum(s["count"] for s in shards), categories=categories, sources=sources,
        meta={"build_seconds": round(time.perf_counter() - started, 2), "staging": staging.name},
    )
    return {
        "total": manifest["total"],
        "shards": len(shards),
        "shard_count": len(shards),
        "bytes": sum(s["bytes"] for s in shards),
        "max_shard_bytes": max((s["bytes"] for s in shards), default=0),
        "seconds": manifest["meta"]["build_seconds"],
        "dir": str(out),
    }


# ---------------------------------------------------------------------------
# Staging database helpers
# ---------------------------------------------------------------------------

STAGING_SCHEMA = """
CREATE TABLE IF NOT EXISTS parts (
    code TEXT PRIMARY KEY,
    mpn TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    package TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    stock INTEGER NOT NULL DEFAULT 0,
    price TEXT NOT NULL DEFAULT '',
    jlc_class TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def open_staging(path: Path | str | None = None) -> sqlite3.Connection:
    target = Path(path) if path else staging_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(STAGING_SCHEMA)
    return conn


def import_legacy_sqlite(legacy_path: Path | str, staging_path: Path | str | None = None) -> dict[str, Any]:
    """Copy core columns from the legacy studio SQLite mirror into the lean staging DB."""
    legacy = Path(legacy_path)
    conn = open_staging(staging_path)
    try:
        conn.execute("ATTACH DATABASE ? AS legacy", (str(legacy),))
        before = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        conn.execute(
            """
            INSERT OR IGNORE INTO parts (code, mpn, brand, category, package, description, stock, price, jlc_class, source, updated_at)
            SELECT upper(trim(code)), coalesce(mpn, ''), coalesce(brand, ''), coalesce(category, ''),
                   coalesce(package, ''), coalesce(description, ''), coalesce(stock, 0),
                   CASE WHEN price IS NOT NULL AND price > 0 THEN printf('%.4f', price) ELSE '' END,
                   coalesce(jlc_class, ''), coalesce(source, ''), coalesce(updated_at, '')
            FROM legacy.parts WHERE code IS NOT NULL AND upper(trim(code)) LIKE 'C%'
            """
        )
        conn.commit()
        after = int(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0])
        conn.execute("DETACH DATABASE legacy")
        return {"before": before, "after": after, "added": after - before}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Reader / query engine
# ---------------------------------------------------------------------------


class _BlockCache:
    """Byte-budgeted LRU cache for decompressed block text (keyed by (shard, block_index))."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max(0, int(max_bytes))
        self._data: OrderedDict[tuple[int, int], tuple[list[str], int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple[int, int]) -> list[str] | None:
        with self._lock:
            value = self._data.get(key)
            if value is None:
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return value[0]

    def put(self, key: tuple[int, int], lines: list[str], size: int) -> None:
        if self.max_bytes <= 0 or size > self.max_bytes:
            return
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                return
            self._data[key] = (lines, size)
            self._bytes += size
            while self._bytes > self.max_bytes and self._data:
                _, (_old_lines, old_size) = self._data.popitem(last=False)
                self._bytes -= old_size

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._bytes = 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"blocks": len(self._data), "bytes": self._bytes, "max_bytes": self.max_bytes,
                    "hits": self.hits, "misses": self.misses}


class CatalogStore:
    """Read-only query engine over a sharded catalog directory."""

    def __init__(self, directory: Path | str | None = None, *,
                 cache_bytes: int = DEFAULT_CACHE_BYTES,
                 header_cache_bytes: int = DEFAULT_HEADER_CACHE_BYTES) -> None:
        self.dir = Path(directory) if directory else catalog_dir()
        manifest_path = self.dir / "manifest.json"
        self.manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        self.shards: list[dict[str, Any]] = list(self.manifest.get("shards") or [])
        self.total = int(self.manifest.get("total") or 0)
        budget = int(self.manifest.get("memory_budget_bytes") or MEMORY_BUDGET_BYTES)
        # never allow the cache to be configured above half of the documented memory budget
        cache_bytes = max(0, min(int(cache_bytes), budget // 2))
        self._cache = _BlockCache(cache_bytes)
        self._header_cache: OrderedDict[int, tuple[dict[str, Any], int]] = OrderedDict()
        self._header_cache_bytes = 0
        self._header_cache_max = max(0, int(header_cache_bytes))
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self.scans = 0
        self.last_scan_blocks = 0
        self._handles: dict[int, Any] = {}
        try:
            mp = manifest_path.stat()
            self._manifest_sig: tuple[int, int] | None = (mp.st_mtime_ns, mp.st_size)
        except OSError:
            self._manifest_sig = None

    # -- metadata -----------------------------------------------------------
    @property
    def available(self) -> bool:
        return bool(self.shards) and self.total > 0

    def refresh_if_changed(self) -> bool:
        """Pick up a newly published manifest without restarting the server."""
        manifest_path = self.dir / "manifest.json"
        try:
            mp = manifest_path.stat()
            sig = (mp.st_mtime_ns, mp.st_size)
        except OSError:
            return False
        if sig == self._manifest_sig:
            return False
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        self._manifest_sig = sig
        self.manifest = manifest
        self.shards = list(manifest.get("shards") or [])
        self.total = int(manifest.get("total") or 0)
        self._cache.clear()
        self._header_cache.clear()
        self._header_cache_bytes = 0
        for handle in list(self._handles.values()):
            try:
                handle.close()
            except OSError:
                pass
        self._handles.clear()
        return True

    def stats(self) -> dict[str, Any]:
        self.refresh_if_changed()
        cache = self._cache.stats()
        rss = rss_bytes()
        return {
            "format": self.manifest.get("format", FORMAT),
            "available": self.available,
            "total": self.total,
            "target_total": LCSC_CATALOG_TARGET,
            "coverage_pct": round(100.0 * self.total / LCSC_CATALOG_TARGET, 2),
            "shard_count": len(self.shards),
            "shard_max_bytes": int(self.manifest.get("shard_max_bytes") or MAX_SHARD_BYTES),
            "largest_shard_bytes": max((int(s["bytes"]) for s in self.shards), default=0),
            "disk_bytes": sum(int(s["bytes"]) for s in self.shards),
            "block_records": int(self.manifest.get("block_records") or BLOCK_RECORDS),
            "generated_at": self.manifest.get("generated_at", ""),
            "shards": self.shards,
            "categories": len(self.manifest.get("categories") or []),
            "sources": self.manifest.get("sources") or [],
            "memory_budget_bytes": int(self.manifest.get("memory_budget_bytes") or MEMORY_BUDGET_BYTES),
            "cache": cache,
            "rss_bytes": rss,
            "meta": self.manifest.get("meta") or {},
        }

    def categories(self, limit: int = 0) -> list[dict[str, Any]]:
        self.refresh_if_changed()
        cats = list(self.manifest.get("categories") or [])
        return cats[:limit] if limit and limit > 0 else cats

    def memory_report(self) -> dict[str, Any]:
        self.refresh_if_changed()
        cache = self._cache.stats()
        budget = int(self.manifest.get("memory_budget_bytes") or MEMORY_BUDGET_BYTES)
        rss = rss_bytes()
        return {
            "memory_budget_bytes": budget,
            "cache_bytes": cache["bytes"],
            "cache_max_bytes": cache["max_bytes"],
            "cache_blocks": cache["blocks"],
            "header_cache_bytes": self._header_cache_bytes,
            "rss_bytes": rss,
            "cache_within_budget": cache["bytes"] <= budget,
            "note": "query engine keeps only a decompressed-block LRU cache; the catalog itself stays on disk",
        }

    def close(self) -> None:
        with self._lock:
            for fh in self._handles.values():
                try:
                    fh.close()
                except Exception:  # noqa: BLE001
                    pass
            self._handles.clear()

    # -- low level ----------------------------------------------------------
    def _shard_path(self, idx: int) -> Path:
        return self.dir / self.shards[idx]["file"]

    def _handle(self, idx: int) -> Any:
        fh = self._handles.get(idx)
        if fh is None or fh.closed:
            fh = open(self._shard_path(idx), "rb")
            self._handles[idx] = fh
        return fh

    def _load_header(self, idx: int) -> dict[str, Any]:
        with self._lock:
            cached = self._header_cache.get(idx)
            if cached is not None:
                self._header_cache.move_to_end(idx)
                return cached[0]
        path = self._shard_path(idx)
        with open(path, "rb") as fh:
            magic = fh.read(8)
            if magic != MAGIC:
                raise ValueError(f"bad shard magic in {path.name}")
            (header_len,) = struct.unpack("<I", fh.read(4))
            header = json.loads(fh.read(header_len).decode("utf-8"))
        size = header_len + 12
        with self._lock:
            if idx not in self._header_cache:
                self._header_cache[idx] = (header, size)
                self._header_cache_bytes += size
                while self._header_cache_bytes > self._header_cache_max and len(self._header_cache) > 1:
                    _, (_, old_size) = self._header_cache.popitem(last=False)
                    self._header_cache_bytes -= old_size
        return header

    def _read_block_lines(self, idx: int, block_no: int) -> list[str]:
        key = (idx, block_no)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        header = self._load_header(idx)
        _first, _last, offset, length, _count = header["blocks"][block_no]
        with self._io_lock:
            fh = self._handle(idx)
            fh.seek(int(offset))
            blob = fh.read(int(length))
        raw = zlib.decompress(blob)
        text = raw.decode("utf-8")
        lines = text.split(RECORD_SEP)
        if lines and lines[-1] == "":
            lines.pop()
        size = len(text) + 64 * len(lines) + 256
        self._cache.put(key, lines, size)
        return lines

    def _strip(self, rec: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in rec.items() if not k.startswith("_")}

    # -- public queries -----------------------------------------------------
    def get(self, code: str) -> dict[str, Any] | None:
        self.refresh_if_changed()
        key = str(code or "").strip().upper()
        if not key or not self.shards:
            return None
        lo, hi = 0, len(self.shards) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            shard = self.shards[mid]
            if key < shard["first_code"]:
                hi = mid - 1
            elif key > shard["last_code"]:
                lo = mid + 1
            else:
                header = self._load_header(mid)
                blocks = header["blocks"]
                a, b = 0, len(blocks) - 1
                while a <= b:
                    m = (a + b) // 2
                    first, last = blocks[m][0], blocks[m][1]
                    if key < first:
                        b = m - 1
                    elif key > last:
                        a = m + 1
                    else:
                        for line in self._read_block_lines(mid, m):
                            if line.startswith(key) and line[len(key):len(key) + 1] == FIELD_SEP:
                                return decode_record(line)
                        return None
                return None
        return None

    def iter_blocks(self, shard_idx: int) -> Iterator[list[dict[str, Any]]]:
        header = self._load_header(shard_idx)
        for block_no in range(len(header["blocks"])):
            yield [decode_record(line) for line in self._read_block_lines(shard_idx, block_no)]

    def iter_records(self) -> Iterator[dict[str, Any]]:
        for idx in range(len(self.shards)):
            for block in self.iter_blocks(idx):
                yield from block

    def search(self, query: str = "", *, category: str = "", package: str = "", brand: str = "",
               in_stock: bool | None = None, official: bool | None = None, source: str = "",
               sort: str = "relevance", limit: int = 20, offset: int = 0) -> dict[str, Any]:
        """Streaming keyword search.  Only raw block text is cached, so RAM stays bounded."""
        self.refresh_if_changed()
        started = time.perf_counter()
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        tokens = [t for t in (query or "").lower().split() if t]
        cat_l = (category or "").strip().lower()
        pkg_l = (package or "").strip().lower()
        brand_l = (brand or "").strip().lower()
        source_l = (source or "").strip().lower()
        need_fields = bool(cat_l or pkg_l or brand_l or in_stock is not None or official is not None or source_l)
        k = min(offset + limit, 500)
        heap: list[tuple[tuple[float, ...], int, str]] = []
        seq = 0
        matched = 0
        scanned_blocks = 0
        sort_rank = sort if sort in ("relevance", "stock", "price_asc", "price_desc", "code") else "relevance"

        for shard_idx in range(len(self.shards)):
            header = self._load_header(shard_idx)
            for block_no in range(len(header["blocks"])):
                lines = self._read_block_lines(shard_idx, block_no)
                scanned_blocks += 1
                for line in lines:
                    fields: list[str] | None = None
                    if need_fields:
                        fields = line.split(FIELD_SEP)
                        if len(fields) < 10:
                            fields += [""] * (10 - len(fields))
                        if cat_l and fields[3].lower() != cat_l:
                            continue
                        if pkg_l and pkg_l not in fields[4].lower():
                            continue
                        if brand_l and brand_l not in fields[2].lower():
                            continue
                        if source_l and fields[9].lower() != source_l:
                            continue
                        flags_i = int(fields[8] or 0)
                        if in_stock is True and not (flags_i & FLAG_IN_STOCK):
                            continue
                        if in_stock is False and (flags_i & FLAG_IN_STOCK):
                            continue
                        if official is True and not (flags_i & FLAG_OFFICIAL):
                            continue
                        if official is False and (flags_i & FLAG_OFFICIAL):
                            continue
                    if tokens:
                        low = line.lower()
                        if not all(tok in low for tok in tokens):
                            continue
                    matched += 1
                    seq += 1
                    if sort_rank == "relevance":
                        key = self._relevance_key(line, fields, tokens, seq)
                    else:
                        if fields is None:
                            fields = line.split(FIELD_SEP)
                            if len(fields) < 10:
                                fields += [""] * (10 - len(fields))
                        key = self._sort_key(fields, sort_rank, seq)
                    if len(heap) < k:
                        heapq.heappush(heap, (key, seq, line))
                    elif key > heap[0][0]:
                        heapq.heapreplace(heap, (key, seq, line))

        top = sorted(heap, key=lambda item: item[0], reverse=True)[offset:offset + limit]
        items = []
        for key, _seq, line in top:
            item = decode_record(line)
            item["score"] = round(float(key[0]), 1) if sort_rank == "relevance" else None
            items.append(item)
        self.scans += 1
        self.last_scan_blocks = scanned_blocks
        return {
            "query": query,
            "total": matched,
            "returned": len(items),
            "offset": offset,
            "limit": limit,
            "sort": sort_rank,
            "scanned_blocks": scanned_blocks,
            "took_ms": round((time.perf_counter() - started) * 1000, 1),
            "items": items,
        }

    @staticmethod
    def _sort_key(fields: list[str], sort: str, seq: int) -> tuple[float, ...]:
        try:
            stock = float(fields[6] or 0)
        except ValueError:
            stock = 0.0
        price = _price_float(fields[7])
        if sort == "stock":
            return (stock, price, -float(seq))
        if sort == "price_asc":
            return (-(price if price > 0 else 1e12), stock, -float(seq))
        if sort == "price_desc":
            return (price, stock, -float(seq))
        return (-float(seq),)

    @staticmethod
    def _relevance_key(line: str, fields: list[str] | None, tokens: list[str], seq: int) -> tuple[float, ...]:
        if fields is None:
            fields = line.split(FIELD_SEP)
            if len(fields) < 10:
                fields += [""] * (10 - len(fields))
        code_l = fields[0].lower()
        mpn_l = fields[1].lower()
        brand_l = fields[2].lower()
        cat_l = fields[3].lower()
        pkg_l = fields[4].lower()
        desc_l = fields[5].lower()
        score = 0.0
        for tok in tokens:
            if tok == code_l:
                score += 1000
            elif code_l.startswith(tok):
                score += 400
            elif tok in code_l:
                score += 200
            if tok == mpn_l:
                score += 900
            elif mpn_l.startswith(tok):
                score += 300
            elif tok in mpn_l:
                score += 120
            if tok in brand_l:
                score += 40
            if tok in cat_l:
                score += 30
            if tok == pkg_l:
                score += 60
            elif tok in pkg_l:
                score += 20
            if tok in desc_l:
                score += 10
        flags_i = int(fields[8] or 0)
        if flags_i & FLAG_IN_STOCK:
            score += 25
        if flags_i & FLAG_OFFICIAL:
            score += 50
        return (score, -float(seq))

    def verify(self, sample: int = 200) -> dict[str, Any]:
        """Consistency check: manifest vs shard headers, ordering, file sizes, random gets."""
        self.refresh_if_changed()
        import random

        problems: list[str] = []
        total = 0
        for idx, shard in enumerate(self.shards):
            path = self._shard_path(idx)
            if not path.exists():
                problems.append(f"missing shard file {shard['file']}")
                continue
            size = path.stat().st_size
            if size != int(shard["bytes"]):
                problems.append(f"{shard['file']}: manifest bytes {shard['bytes']} != file size {size}")
            if size > MAX_SHARD_BYTES:
                problems.append(f"{shard['file']}: {size} bytes exceeds {MAX_SHARD_BYTES}")
            header = self._load_header(idx)
            count = sum(int(b[4]) for b in header["blocks"])
            if count != int(shard["count"]):
                problems.append(f"{shard['file']}: header count {count} != manifest {shard['count']}")
            total += count
        if total != self.total:
            problems.append(f"manifest total {self.total} != shard counts {total}")
        checked = 0
        codes: list[str] = []
        if self.shards:
            rng = random.Random(7)
            for idx in range(len(self.shards)):
                header = self._load_header(idx)
                blocks = header["blocks"]
                for b in rng.sample(range(len(blocks)), min(3, len(blocks))):
                    recs = [decode_record(line) for line in self._read_block_lines(idx, b)]
                    for rec in recs[:2]:
                        codes.append(rec["code"])
        for code in codes[:sample]:
            found = self.get(code)
            checked += 1
            if not found or found["code"] != code:
                problems.append(f"get({code}) failed")
        return {"ok": not problems, "problems": problems[:20], "checked_codes": checked,
                "total": total, "shards": len(self.shards),
                "max_shard_bytes": max((int(s["bytes"]) for s in self.shards), default=0)}


# ---------------------------------------------------------------------------
# Module-level convenience (process-wide store)
# ---------------------------------------------------------------------------

_STORE: CatalogStore | None = None
_STORE_LOCK = threading.Lock()


def get_store() -> CatalogStore:
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = CatalogStore()
        return _STORE


def reset_store() -> None:
    global _STORE
    with _STORE_LOCK:
        _STORE = None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.workbench.catalog", description="LCSC sharded catalog tools")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build shards from the staging SQLite")
    b.add_argument("--staging", default="")
    b.add_argument("--out", default="")
    b.add_argument("--max-shard-mb", type=float, default=MAX_SHARD_BYTES / 1048576)
    imp = sub.add_parser("import-legacy", help="copy the legacy studio SQLite mirror into staging")
    imp.add_argument("--legacy", default=str(Path(__file__).resolve().parents[2] / "data" / "studio" / "jlc_library.sqlite3"))
    imp.add_argument("--staging", default="")
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--category", default="")
    s.add_argument("--in-stock", action="store_true")
    g = sub.add_parser("get")
    g.add_argument("code")
    sub.add_parser("stats")
    sub.add_parser("verify")

    args = parser.parse_args(argv)
    if args.cmd == "import-legacy":
        print(json.dumps(import_legacy_sqlite(args.legacy, args.staging or None), ensure_ascii=False))
        return 0
    if args.cmd == "build":
        res = build_from_staging(args.staging or None, args.out or None,
                                 max_shard_bytes=int(args.max_shard_mb * 1048576))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    store = CatalogStore()
    if args.cmd == "stats":
        print(json.dumps(store.stats(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "verify":
        res = store.verify()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "get":
        print(json.dumps(store.get(args.code), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "search":
        res = store.search(args.query, category=args.category, in_stock=True if args.in_stock else None, limit=args.limit)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())
