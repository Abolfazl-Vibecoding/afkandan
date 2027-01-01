"""Arch Linux Pacman adapter."""

from __future__ import annotations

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


class PacmanManager(PackageManager):
    id = "pacman"
    display_name = "Pacman"

    def status(self) -> ManagerStatus:
        pacman = self.env.which("pacman")
        if not pacman:
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unavailable",
                note="ابزار pacman شناسایی نشد.",
            )
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            detected_tools=("pacman",),
            note=(
                "فهرست با pacman -Q و حذف با pacman -R انجام می‌شود؛ فقط بستهٔ هدف حذف "
                "می‌شود و وابستگی‌ها به‌صورت خودکار پاک نمی‌شوند."
            ),
            removal_tool="pacman -R",
        )

    def list_packages(self) -> CollectionResult:
        pacman = self.env.which("pacman")
        if not pacman:
            raise ManagerError("ابزار pacman در دسترس نیست.")
        result = self._run_list([pacman, "-Q"], "خواندن پایگاه Pacman")
        packages: list[Package] = []
        issues: list[ScanIssue] = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.strip().split()
            if len(parts) != 2:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="یک سطر خروجی pacman -Q ساختار مورد انتظار را نداشت و نادیده گرفته شد.",
                        detail=clean_text(line, 200),
                        severity="warning",
                    )
                )
                continue
            name, version = parts
            try:
                validate_package_name("pacman", name)
            except ValidationError:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="نام بسته‌ای در خروجی pacman معتبر نبود و نادیده گرفته شد.",
                        detail=clean_text(name, 120),
                        severity="warning",
                    )
                )
                continue
            packages.append(
                Package(
                    uid=f"pacman:{name}",
                    manager=self.id,
                    name=name,
                    title=name,
                    version=clean_text(version, 100) or "نامشخص",
                    source_label="Pacman",
                    summary="بستهٔ نصب‌شده با Pacman",
                    remove_method="pacman -R",
                    removable=True,
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        name = self._check_package(package, self.id)
        pacman = self._require_tool("pacman")
        return RemovalAction(
            argv=(pacman, "-R", "--noconfirm", "--", name),
            escalation="admin",
            tool="pacman",
            consequences=(
                f"بستهٔ Pacman با نام دقیق «{name}» حذف می‌شود.",
                "فقط بستهٔ هدف حذف می‌شود؛ وابستگی‌ها به‌صورت خودکار حذف نمی‌شوند (گزینه‌های -Rns یا -Rs استفاده نمی‌شوند).",
                "اگر بستهٔ دیگری به آن وابسته باشد، Pacman حذف را رد می‌کند.",
                "فایل‌های پیکربندی تغییریافته ممکن است با پسوند .pacsave باقی بمانند.",
            ),
        )
