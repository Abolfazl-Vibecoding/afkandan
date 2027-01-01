"""Text/search/sort helpers for the UI layer."""

from __future__ import annotations

import re
from datetime import datetime

from ..core.models import Package

_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ARABIC_FOLD = str.maketrans({"ي": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه", "أ": "ا", "إ": "ا", "آ": "آ"})
_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640\u200c\u200f\u200e]")
_SPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"(\d+)")


def fa_digits(value: object) -> str:
    return str(value).translate(_DIGITS)


def normalize_search(text: str) -> str:
    folded = (text or "").translate(_ARABIC_FOLD)
    folded = _DIACRITICS_RE.sub("", folded).casefold()
    return _SPACE_RE.sub(" ", folded).strip()


def package_haystack(package: Package) -> str:
    parts: list[str] = [
        package.title,
        package.name,
        package.version,
        package.source_label,
        package.summary,
        package.remove_method,
        package.unavailable_reason,
    ]
    for key, value in package.details:
        parts.extend((key, value))
    return normalize_search(" ".join(parts))


def natural_key(text: str) -> tuple[tuple[int, object], ...]:
    parts = _TOKEN_RE.split((text or "").casefold())
    key: list[tuple[int, object]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return tuple(key)


def version_key(text: str) -> tuple[tuple[int, object], ...]:
    cleaned = (text or "").strip()
    if not cleaned or cleaned == "نامشخص":
        return ((2, ""),)
    parts = _TOKEN_RE.split(cleaned.casefold())
    key: list[tuple[int, object]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return tuple(key)


def time_label(value: object) -> str:
    if isinstance(value, datetime):
        return fa_digits(value.astimezone().strftime("%H:%M:%S"))
    return "—"
