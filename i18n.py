"""Bilingual message catalogs (zh / en). Keys are shared by the CLI, the IDE and finding titles."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

LOCALE_DIR = Path(__file__).with_name("locales")
SUPPORTED_LANGS = ("zh", "en")


@lru_cache(maxsize=None)
def _catalog(lang: str) -> dict[str, str]:
    return json.loads((LOCALE_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def normalize_lang(value: str | None) -> str:
    """Map user input (zh, zh-CN, en, auto, None) to 'zh' or 'en'."""
    if value in SUPPORTED_LANGS:
        return str(value)
    if value and value != "auto":
        return "zh" if value.lower().replace("_", "-").startswith("zh") else "en"
    locale = os.environ.get("HW_AUDIT_LANG") or os.environ.get("LANG") or os.environ.get("LC_ALL") or ""
    return "zh" if locale.lower().startswith("zh") else "en"


def t(key: str, lang: str | None = "en", **params: Any) -> str:
    """Translate a key; falls back to English, then to the key itself."""
    code = normalize_lang(lang)
    text = _catalog(code).get(key) or _catalog("en").get(key) or key
    if not params:
        return text
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError):
        return text


def tr(key: str, **params: Any) -> dict[str, str]:
<<<<<<< HEAD
    """Return both languages for backend payloads: {"zh": ..., "en": ...}.

    Formatting happens here rather than by calling :func:`t` so a message parameter may itself be named ``lang``
    without colliding with the language selector.
    """
    out: dict[str, str] = {}
    for code in SUPPORTED_LANGS:
        text = _catalog(code).get(key) or _catalog("en").get(key) or key
        if params:
            try:
                text = text.format(**params)
            except (KeyError, IndexError, ValueError):
                pass
        out[code] = text
    return out
=======
    """Return both languages for backend payloads: {"zh": ..., "en": ...}."""
    return {"zh": t(key, "zh", **params), "en": t(key, "en", **params)}
>>>>>>> 3f82c693b31da4d018d37ead8ef333749e0d608f


def localize(value: Any, lang: str | None = "en") -> str:
    """Pick the right language from a {zh, en} object or pass plain values through."""
    if isinstance(value, dict) and ("zh" in value or "en" in value):
        code = normalize_lang(lang)
        return str(value.get(code) or value.get("en") or value.get("zh") or "")
    return "" if value is None else str(value)


def catalog_keys(lang: str) -> set[str]:
    return set(_catalog(lang))
