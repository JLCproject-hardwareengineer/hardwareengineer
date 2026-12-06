"""Optional C accelerator with a pure-Python fallback.

The extension is built from ``native/hw_audit_native.c`` by ``scripts/build_native.py``. All call sites use this
module, so a machine without a compiler still gets correct results (only slower).
"""

from __future__ import annotations

import re
from typing import Iterable

try:  # pragma: no cover - depends on whether the extension was built
    from . import _native  # type: ignore[attr-defined]

    HAS_NATIVE = True
except Exception:  # noqa: BLE001 - any import problem must fall back, not crash
    _native = None  # type: ignore[assignment]
    HAS_NATIVE = False

_TOKEN = re.compile(r"[\w\u3400-\u9fff]+", re.UNICODE)
_SEPARATOR = re.compile(r"[^\w\u3400-\u9fff]+", re.UNICODE)


def normalize_text(text: str) -> str:
    if _native is not None:
        return str(_native.normalize_text(text))
    return _SEPARATOR.sub(" ", (text or "").lower()).strip()


def tokenize(text: str) -> list[str]:
    if _native is not None:
        return [str(token) for token in _native.tokenize(text)]
    return _TOKEN.findall(text or "")


def fnv1a64(text: str) -> int:
    if _native is not None:
        return int(_native.fnv1a64(text))
    value = 1469598103934665603
    for byte in (text or "").encode("utf-8"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


def dsu_components(count: int, edges: Iterable[int]) -> int:
    if _native is not None:
        return int(_native.dsu_components(count, list(edges)))
    parent = list(range(max(0, count)))

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    values = list(edges)
    if len(values) % 2:
        raise ValueError("edges must contain (u, v) pairs")
    for index in range(0, len(values), 2):
        left, right = int(values[index]), int(values[index + 1])
        if not (0 <= left < count and 0 <= right < count):
            raise ValueError("edge endpoint out of range")
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a
    return sum(1 for value in range(count) if find(value) == value)


def info() -> dict[str, object]:
    return {
        "available": HAS_NATIVE,
        "version": getattr(_native, "__version__", None) if _native is not None else None,
        "fallback": "python",
    }
