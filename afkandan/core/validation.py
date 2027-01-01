"""Strict validation and text-sanitising helpers.

No string from package databases or tool output is ever passed to a shell.
Before a package identifier reaches an official package tool it must match the
manager-specific allow-list pattern below.
"""

from __future__ import annotations

import re

from .errors import ValidationError
from .models import MANAGER_DISPLAY_NAMES, MANAGER_ORDER

# Debian policy: lowercase alphanumerics plus "+.-", at least two characters.
# An optional ":arch" qualifier is what apt/dpkg print for multi-arch packages.
_APT_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{1,254}(?::[a-z0-9][a-z0-9-]{0,63})?$")
_RPM_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9+._-]{0,254}$")
_PACMAN_RE = re.compile(r"^[a-z0-9@_][a-z0-9@._+-]{0,254}$")
_FLATPAK_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*$")
_SNAP_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:_[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)?$")
_INSTALLATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

_NAME_PATTERNS: dict[str, re.Pattern[str]] = {
    "apt": _APT_RE,
    "rpm": _RPM_RE,
    "pacman": _PACMAN_RE,
    "flatpak": _FLATPAK_RE,
    "snap": _SNAP_RE,
}

_ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\)|[@-Z\\-_])")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def validate_manager_id(manager: str) -> str:
    if manager not in MANAGER_ORDER:
        raise ValidationError("مدیر بستهٔ ناشناخته است.")
    return manager


def validate_package_name(manager: str, name: str) -> str:
    """Validate an exact package identifier against its manager allow-list."""

    validate_manager_id(manager)
    if manager == "appimage":
        raise ValidationError("AppImage مدیر بسته ندارد و حذف آن پشتیبانی نمی‌شود.")
    if not isinstance(name, str) or not name or len(name) > 255:
        raise ValidationError("نام بسته معتبر نیست.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ValidationError("نام بسته شامل نویسه‌های کنترلی است.")
    pattern = _NAME_PATTERNS[manager]
    if not pattern.fullmatch(name):
        label = MANAGER_DISPLAY_NAMES.get(manager, manager)
        raise ValidationError(f"نام بسته برای منبع «{label}» با الگوی مجاز مطابقت ندارد.")
    if manager == "snap":
        parts = name.split("_")
        if len(parts) > 2 or any(len(part) > 40 for part in parts):
            raise ValidationError("نام Snap از محدودهٔ مجاز طولانی‌تر است.")
    return name


def validate_flatpak_installation(installation: str) -> str:
    """Validate a Flatpak installation scope (system/user/custom name)."""

    if installation in ("system", "user"):
        return installation
    if isinstance(installation, str) and _INSTALLATION_RE.fullmatch(installation):
        return installation
    raise ValidationError("محل نصب Flatpak معتبر نیست.")


def clean_text(value: object, max_length: int = 300) -> str:
    """Make untrusted single-line display text safe and bounded."""

    text = _ANSI_RE.sub("", str(value or ""))
    text = _CONTROL_RE.sub(" ", text)
    text = " ".join(text.split())
    return text[:max_length]


def clean_output(value: object, *, max_length: int = 8000, keep_tail: bool = True) -> str:
    """Sanitise multi-line tool output for display (ANSI/control sequences removed)."""

    text = _ANSI_RE.sub("", str(value or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    cleaned = "\n".join(lines).strip()
    if len(cleaned) > max_length:
        if keep_tail:
            cleaned = "… " + cleaned[-max_length:]
        else:
            cleaned = cleaned[:max_length] + " …"
    return cleaned


def clean_stream_chunk(value: str) -> str:
    """Sanitise a live output chunk without trimming its whitespace."""

    text = _ANSI_RE.sub("", str(value or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL_RE.sub("", text)
