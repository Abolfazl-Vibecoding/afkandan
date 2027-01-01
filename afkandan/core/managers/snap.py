"""Snap adapter. Lists snaps with `snap list` and removes with `snap remove`."""

from __future__ import annotations

import re

from ..errors import ManagerError, ValidationError
from ..models import (
    CollectionResult,
    ManagerStatus,
    Package,
    RemovalAction,
    ScanIssue,
)
from ..validation import clean_text, validate_package_name
from .base import PackageManager

_COLUMN_SPLIT = re.compile(r"\s{2,}")


class SnapManager(PackageManager):
    id = "snap"
    display_name = "Snap"
    _PROTECTED = {"snapd"}

    def status(self) -> ManagerStatus:
        snap = self.env.which("snap")
        if not snap:
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unavailable",
                note="ابزار snap شناسایی نشد.",
            )
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            detected_tools=("snap",),
            note=(
                "فهرست با snap list و حذف با snap remove انجام می‌شود. همهٔ نسخه‌های یک Snap "
                "حذف می‌شوند و Snapd در صورت فعال بودن پیش از حذف snapshot ذخیره می‌کند؛ "
                "برای دسترسی مدیر از pkexec/Polkit استفاده می‌شود."
            ),
            removal_tool="snap remove",
        )

    def list_packages(self) -> CollectionResult:
        snap = self.env.which("snap")
        if not snap:
            raise ManagerError("ابزار snap در دسترس نیست.")
        result = self._run_list([snap, "list"], "خواندن فهرست Snap")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            return CollectionResult()
        header = _COLUMN_SPLIT.split(lines[0].strip())
        if not header or header[0] != "Name" or "Version" not in header:
            raise ManagerError(
                "خروجی «snap list» قابل تفسیر نبود.",
                detail=clean_text(lines[0], 200),
            )
        packages: list[Package] = []
        issues: list[ScanIssue] = []
        for line in lines[1:]:
            columns = _COLUMN_SPLIT.split(line.strip())
            if len(columns) < 5:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="یک سطر خروجی snap list ساختار مورد انتظار را نداشت و نادیده گرفته شد.",
                        detail=clean_text(line, 200),
                        severity="warning",
                    )
                )
                continue
            name, version, revision, tracking, publisher = columns[:5]
            notes = " ".join(columns[5:]) if len(columns) > 5 else "-"
            try:
                validate_package_name("snap", name)
            except ValidationError:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="نام Snapi در خروجی snap list معتبر نبود و نادیده گرفته شد.",
                        detail=clean_text(name, 120),
                        severity="warning",
                    )
                )
                continue
            notes_clean = clean_text(notes, 120) or "-"
            note_tokens = {token.strip().lower() for token in re.split(r"[,\s]+", notes_clean)}
            protected = name in self._PROTECTED
            removable = not protected
            reason = (
                "بستهٔ snapd زیرساخت Snap است و حذف آن مدیر بستهٔ Snap را از کار می‌اندازد؛ "
                "این برنامه اجازهٔ حذف آن را نمی‌دهد."
                if protected
                else ""
            )
            if protected:
                summary = "زیرساخت Snapd"
            elif "base" in note_tokens:
                summary = "پایهٔ Snap (base)"
            elif "classic" in note_tokens:
                summary = "برنامهٔ Snap با محدودسازی classic"
            else:
                summary = "برنامهٔ Snap"
            packages.append(
                Package(
                    uid=f"snap:{name}",
                    manager=self.id,
                    name=name,
                    title=name,
                    version=clean_text(version, 120) or "نامشخص",
                    source_label="Snap",
                    summary=summary,
                    remove_method="snap remove" if removable else "قابل حذف نیست",
                    removable=removable,
                    unavailable_reason=reason,
                    details=(
                        ("بازبینی (Rev)", clean_text(revision, 40) or "نامشخص"),
                        ("کانال (Tracking)", clean_text(tracking, 120) or "نامشخص"),
                        ("ناشر", clean_text(publisher, 120) or "نامشخص"),
                        ("یادداشت‌ها", notes_clean),
                    ),
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        name = self._check_package(package, self.id)
        if name in self._PROTECTED:
            raise ManagerError("بستهٔ snapd محافظت‌شده است و حذف نمی‌شود.")
        snap = self._require_tool("snap")
        return RemovalAction(
            argv=(snap, "remove", name),
            escalation="admin",
            tool="snap",
            consequences=(
                f"Snap با نام دقیق «{name}» حذف می‌شود؛ همهٔ نسخه‌های نصب‌شدهٔ آن حذف می‌شوند.",
                "بر اساس راهنمای Snap، داده‌های Snap و پوشهٔ دادهٔ مشترک نیز حذف می‌شوند؛ Snapd در صورت فعال بودن پیش از حذف snapshot ذخیره می‌کند.",
                "گزینهٔ --purge استفاده نمی‌شود؛ snapshot (در صورت وجود) برای بازیابی باقی می‌ماند.",
                "حذف Snap سیستمی است و برای دریافت مجوز مدیر از pkexec/Polkit استفاده می‌شود.",
            ),
        )
