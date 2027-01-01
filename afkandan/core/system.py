"""Linux distribution detection from os-release (without executing it)."""

from __future__ import annotations

import re
from pathlib import Path

from .errors import DistroDetectionError
from .models import DistroInfo

_KEY_RE = re.compile(r"^[A-Z0-9_]+$")

_SUSE_IDS = {"opensuse", "opensuse-leap", "opensuse-tumbleweed", "sles", "sled", "suse"}
_ARCH_IDS = {"arch", "manjaro", "endeavouros", "garuda", "cachyos", "artix", "arcolinux"}
_DEBIAN_IDS = {
    "debian",
    "ubuntu",
    "linuxmint",
    "pop",
    "kali",
    "elementary",
    "zorin",
    "deepin",
    "raspbian",
    "devuan",
    "neon",
    "mx",
}
_RPM_IDS = {
    "rhel",
    "fedora",
    "centos",
    "rocky",
    "almalinux",
    "ol",
    "oracle",
    "mageia",
    "amzn",
    "opensuse",
    "opensuse-leap",
    "opensuse-tumbleweed",
    "sles",
    "sled",
    "suse",
}


def _unquote(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        quote = raw[0]
        inner = raw[1:-1]
        if quote == "'":
            return inner
        # os-release double-quoted values support a small set of escapes.
        out: list[str] = []
        index = 0
        while index < len(inner):
            ch = inner[index]
            if ch == "\\" and index + 1 < len(inner) and inner[index + 1] in '\\"$`':
                out.append(inner[index + 1])
                index += 2
            else:
                out.append(ch)
                index += 1
        return "".join(out)
    return raw


def parse_os_release(text: str) -> dict[str, str]:
    """Parse os-release syntax; never executes file contents."""

    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            continue
        key, raw = stripped.split("=", 1)
        key = key.strip()
        if not _KEY_RE.fullmatch(key):
            continue
        values[key] = _unquote(raw)
    return values


def _family_for(distro_id: str, id_like: tuple[str, ...]) -> str:
    tokens = {distro_id, *id_like}
    if tokens & _SUSE_IDS:
        return "suse"
    if tokens & _ARCH_IDS:
        return "arch"
    if tokens & _DEBIAN_IDS:
        return "debian"
    if tokens & _RPM_IDS:
        return "rpm"
    return "other"


def detect_distro(path: Path = Path("/etc/os-release")) -> DistroInfo:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise DistroDetectionError(f"فایل {path} خوانده نشد؛ توزیع لینوکس شناسایی نشد.") from exc
    data = parse_os_release(text)
    if not data:
        raise DistroDetectionError(f"فایل {path} خالی یا نامعتبر است؛ توزیع لینوکس شناسایی نشد.")
    distro_id = (data.get("ID") or "unknown").strip().lower()
    id_like = tuple(part.lower() for part in (data.get("ID_LIKE") or "").split())
    name = (data.get("NAME") or distro_id).strip() or "نامشخص"
    pretty_name = (data.get("PRETTY_NAME") or name).strip() or name
    version = (data.get("VERSION") or data.get("VERSION_ID") or "").strip() or "نامشخص"
    version_id = (data.get("VERSION_ID") or "").strip()
    return DistroInfo(
        id=distro_id,
        name=name,
        pretty_name=pretty_name,
        version=version,
        version_id=version_id,
        id_like=id_like,
        family=_family_for(distro_id, id_like),
    )


def unknown_distro() -> DistroInfo:
    return DistroInfo(
        id="unknown",
        name="نامشخص",
        pretty_name="توزیع ناشناخته",
        version="نامشخص",
        version_id="",
        id_like=(),
        family="other",
    )
