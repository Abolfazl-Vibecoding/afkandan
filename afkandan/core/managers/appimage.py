"""AppImage discovery.

AppImage has no package database or official uninstall tool. Files are
identified conservatively (``.AppImage`` suffix + ELF AppImage magic bytes),
listed for visibility, and are never deleted or modified by this application.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from ..errors import RemovalBlockedError, ValidationError
from ..models import (
    CollectionResult,
    ManagerStatus,
    Package,
    RemovalAction,
    ScanIssue,
)
from ..validation import clean_text
from .base import PackageManager

_MAX_DEPTH = 4
_MAX_VISITED_FILES = 20000
# Extracted AppImage payload directories often contain helper binaries named *.AppImage;
# those are not separately installed applications.
_PRUNED_DIRS = {"squashfs-root"}
_VERSION_SUFFIX = re.compile(
    r"^(?P<title>.+?)[-_. ]v?(?P<version>\d+(?:\.\d+){1,3}(?:[-+~][0-9A-Za-z][0-9A-Za-z.+~-]*)?)$"
)
_APPIMAGE_SUFFIX = ".appimage"


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("بایت", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            if unit == "بایت":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} بایت"


def _split_name_version(stem: str) -> tuple[str, str]:
    match = _VERSION_SUFFIX.fullmatch(stem)
    if match:
        title = match.group("title").strip(" -_.")
        version = match.group("version").strip()
        if title and version:
            return title, version
    return stem, "نامشخص"


def _is_appimage_magic(path: Path) -> tuple[bool, str]:
    """Return (is_valid, error). AppImage type 1/2 stores 'AI\\x01'/'AI\\x02' at offset 8."""

    try:
        with path.open("rb") as handle:
            header = handle.read(12)
    except OSError as exc:
        return False, exc.strerror or str(exc)
    if len(header) < 11 or header[:4] != b"\x7fELF":
        return False, ""
    return header[8:11] in (b"AI\x01", b"AI\x02"), ""


class AppImageManager(PackageManager):
    id = "appimage"
    display_name = "AppImage"

    def status(self) -> ManagerStatus:
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            note=(
                "اسکن‌کنندهٔ فایل‌های AppImage در مسیرهای رایج (Applications، AppImages، "
                ".local/bin، bin، Desktop، Downloads، /opt و /usr/local/bin). AppImage مدیر "
                "بسته یا ابزار حذف رسمی ندارد؛ این برنامه فایل‌ها را فقط فهرست می‌کند و حذف "
                "دستی انجام نمی‌دهد."
            ),
        )

    def list_packages(self) -> CollectionResult:
        roots = (
            self.env.appimage_dirs
            if self.env.appimage_dirs is not None
            else self.env.default_appimage_dirs()
        )
        packages: list[Package] = []
        issues: list[ScanIssue] = []
        seen_roots: set[str] = set()
        seen_paths: set[str] = set()
        visited = 0
        truncated = False

        def on_walk_error(error: OSError) -> None:
            issues.append(
                ScanIssue(
                    source_id=self.id,
                    source_label=self.display_name,
                    message="پوشه‌ای هنگام اسکن AppImage قابل خواندن نبود.",
                    detail=clean_text(getattr(error, "filename", "") or str(error), 300),
                    severity="warning",
                )
            )

        for root in roots:
            if truncated:
                break
            normalized = os.path.normpath(os.path.abspath(os.path.expanduser(str(root))))
            if normalized in seen_roots:
                continue
            seen_roots.add(normalized)
            root_path = Path(normalized)
            if not root_path.exists():
                continue
            if not root_path.is_dir():
                continue
            for current, dirnames, filenames in os.walk(
                root_path, onerror=on_walk_error, followlinks=False
            ):
                current_path = Path(current)
                depth = len(current_path.relative_to(root_path).parts)
                # Prune hidden and symlinked directories, and stop at the depth cap.
                dirnames[:] = sorted(
                    d
                    for d in dirnames
                    if not d.startswith(".")
                    and d not in _PRUNED_DIRS
                    and not d.startswith("squashfs-root")
                    and not (current_path / d).is_symlink()
                )
                if depth >= _MAX_DEPTH:
                    dirnames[:] = []
                for filename in sorted(filenames):
                    if not filename.lower().endswith(_APPIMAGE_SUFFIX):
                        continue
                    if filename.startswith("."):
                        continue
                    visited += 1
                    if visited > _MAX_VISITED_FILES:
                        truncated = True
                        break
                    candidate = current_path / filename
                    try:
                        real_path = candidate.resolve(strict=True)
                    except OSError:
                        continue
                    real_key = str(real_path)
                    if real_key in seen_paths:
                        continue
                    seen_paths.add(real_key)
                    if not real_path.is_file():
                        continue
                    valid, error = _is_appimage_magic(real_path)
                    if error:
                        issues.append(
                            ScanIssue(
                                source_id=self.id,
                                source_label=self.display_name,
                                message="خواندن یک فایل AppImage ناموفق بود و نادیده گرفته شد.",
                                detail=clean_text(f"{real_path}: {error}", 300),
                                severity="warning",
                            )
                        )
                        continue
                    if not valid:
                        issues.append(
                            ScanIssue(
                                source_id=self.id,
                                source_label=self.display_name,
                                message=(
                                    "فایلی با پسوند AppImage امضای معتبر AppImage (AI\\x01/AI\\x02) "
                                    "نداشت؛ با اطمینان شناسایی نشد و نادیده گرفته شد."
                                ),
                                detail=clean_text(str(real_path), 300),
                                severity="warning",
                            )
                        )
                        continue
                    try:
                        stat = real_path.stat()
                    except OSError:
                        continue
                    filename_clean = clean_text(real_path.name, 255)
                    if not filename_clean:
                        continue
                    stem = Path(filename_clean).stem
                    title, version = _split_name_version(stem)
                    executable = os.access(real_path, os.X_OK)
                    digest = hashlib.sha256(os.fsencode(str(real_path))).hexdigest()[:16]
                    packages.append(
                        Package(
                            uid=f"appimage:{digest}",
                            manager=self.id,
                            name=filename_clean,
                            title=clean_text(title, 200) or filename_clean,
                            version=clean_text(version, 100) or "نامشخص",
                            source_label="AppImage",
                            summary="فایل AppImage معتبر (شناسایی از روی امضای فایل)؛ نسخه از نام فایل استخراج شده است.",
                            remove_method="پشتیبانی نمی‌شود",
                            removable=False,
                            unavailable_reason=(
                                "AppImage مدیر بسته یا ابزار حذف رسمی ندارد. طبق سیاست این برنامه، "
                                "فایل‌ها به‌صورت دستی حذف نمی‌شوند؛ حذف AppImage باید توسط خود کاربر "
                                "و خارج از این برنامه انجام شود."
                            ),
                            details=(
                                ("مسیر فایل", str(real_path)),
                                ("وضعیت اجرا", "اجراپذیر" if executable else "غیراجراپذیر"),
                                ("حجم", _human_size(stat.st_size)),
                            ),
                        )
                    )
                if truncated:
                    break
        if truncated:
            issues.append(
                ScanIssue(
                    source_id=self.id,
                    source_label=self.display_name,
                    message=(
                        f"اسکن AppImage به سقف {_MAX_VISITED_FILES} فایل رسید و متوقف شد؛ ممکن "
                        "است برخی AppImageها در پوشه‌های دیگر نادیده گرفته شوند."
                    ),
                    severity="warning",
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        if isinstance(package, Package) and package.manager != self.id:
            raise ValidationError("این بسته متعلق به منبع انتخاب‌شده نیست.")
        raise RemovalBlockedError(
            "AppImage مدیر بسته یا ابزار حذف رسمی ندارد؛ این برنامه فایل AppImage را حذف نمی‌کند."
        )
