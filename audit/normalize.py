"""Normalisation helpers so that equivalent spellings compare equal (e.g. 10k == 10kΩ, 100nF == 0.1uF)."""

from __future__ import annotations

import re

_UNIT = r"(?:Ω|ohm|OHM|Ohm|F|H|V|A|W|Hz|HZ|R)?"
_VALUE = re.compile(rf"^\s*(\d+(?:\.\d+)?)\s*([pnuµmkKMGR]?)\s*{_UNIT}\s*$")
_NOTATION = re.compile(rf"^\s*(\d+)([pnuµmkKMG])(\d+)\s*{_UNIT}\s*$")
_IMPERIAL = re.compile(r"(?<!\d)(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?!\d)")


def _multiplier(prefix: str) -> float | None:
    table = {"": 1.0, "R": 1.0, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3,
             "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
    return table.get(prefix)


def parse_electrical(text: str | None) -> float | None:
    """'10kΩ' -> 10000.0, '100nF' -> 1e-7, '4k7' -> 4700.0, '4R7' -> 4.7. None when not an electrical value."""
    if not text:
        return None
    raw = text.strip()
    match = _NOTATION.match(raw)
    if match:
        whole, prefix, frac = match.groups()
        scale = _multiplier(prefix)
        return None if scale is None else float(f"{whole}.{frac}") * scale
    match = _VALUE.match(raw)
    if not match:
        return None
    scale = _multiplier(match.group(2))
    return None if scale is None else float(match.group(1)) * scale


def same_electrical(a: str | None, b: str | None, rel_tol: float = 1e-9) -> bool | None:
    """True/False when both values are electrical, None when either cannot be interpreted."""
    va, vb = parse_electrical(a), parse_electrical(b)
    if va is None or vb is None:
        return None
    if va == 0 or vb == 0:
        return va == vb
    return abs(va - vb) <= rel_tol * max(abs(va), abs(vb))


def norm_footprint(text: str | None) -> str | None:
    if not text:
        return None
    match = _IMPERIAL.search(text.upper())
    if match:
        return match.group(1)
    return re.sub(r"[\s_\-]", "", text.upper()) or None


def norm_code(text: str | None) -> str | None:
    if not text:
        return None
    return re.sub(r"\s+", "", text).upper() or None


def norm_text(text: str | None) -> str | None:
    if not text:
        return None
    return re.sub(r"\s+", " ", text).strip().lower() or None


def natural_key(text: str) -> list[object]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]
