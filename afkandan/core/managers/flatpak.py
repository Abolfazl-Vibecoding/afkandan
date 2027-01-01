"""Flatpak adapter (applications only; runtimes are intentionally not listed)."""

from __future__ import annotations

from ..errors import ManagerError, ValidationError
from ..models import (
    CollectionResult,
    ManagerStatus,
    Package,
    RemovalAction,
    ScanIssue,
)
from ..validation import (
    clean_text,
    validate_flatpak_installation,
    validate_package_name,
)
from .base import PackageManager

_LIST_COLUMNS = "application,name,version,origin,installation"


def _scope_label(scope: str) -> str:
    if scope == "system":
        return "سیستمی"
    if scope == "user":
        return "کاربری"
    return f"نصب سفارشی ({scope})"


class FlatpakManager(PackageManager):
    id = "flatpak"
    display_name = "Flatpak"

    def status(self) -> ManagerStatus:
        flatpak = self.env.which("flatpak")
        if not flatpak:
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unavailable",
                note="ابزار flatpak شناسایی نشد.",
            )
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            detected_tools=("flatpak",),
            note=(
                "فقط برنامه‌های Flatpak (نه runtimeها) فهرست می‌شوند. حذف نصب‌های سیستمی "
                "از Polkit خود Flatpak استفاده می‌کند؛ داده‌های کاربری و runtimeهای بلااستفاده "
                "به‌طور خودکار پاک نمی‌شوند."
            ),
            removal_tool="flatpak uninstall",
        )

    def list_packages(self) -> CollectionResult:
        flatpak = self.env.which("flatpak")
        if not flatpak:
            raise ManagerError("ابزار flatpak در دسترس نیست.")
        result = self._run_list(
            [flatpak, "list", "--app", f"--columns={_LIST_COLUMNS}"],
            "خواندن فهرست Flatpak",
        )
        packages: list[Package] = []
        issues: list[ScanIssue] = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 4 or len(parts) > 5:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="یک سطر خروجی flatpak ساختار مورد انتظار را نداشت و نادیده گرفته شد.",
                        detail=clean_text(line, 200),
                        severity="warning",
                    )
                )
                continue
            app_id, name, version, origin = parts[:4]
            installation = parts[4].strip() if len(parts) > 4 and parts[4].strip() else "system"
            app_id = app_id.strip()
            try:
                validate_package_name("flatpak", app_id)
                validate_flatpak_installation(installation)
            except ValidationError:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="شناسه یا محل نصب یک برنامهٔ Flatpak معتبر نبود و نادیده گرفته شد.",
                        detail=clean_text(f"{app_id} [{installation}]", 180),
                        severity="warning",
                    )
                )
                continue
            title = clean_text(name, 160) or app_id
            version_text = clean_text(version, 100) or "نامشخص"
            origin_text = clean_text(origin, 80) or "نامشخص"
            scope_label = _scope_label(installation)
            packages.append(
                Package(
                    uid=f"flatpak:{installation}:{app_id}",
                    manager=self.id,
                    name=app_id,
                    title=title,
                    version=version_text,
                    source_label=f"Flatpak · {origin_text} · {scope_label}",
                    summary="برنامهٔ Flatpak (فقط برنامه‌ها فهرست می‌شوند، نه runtimeها)",
                    remove_method=f"flatpak uninstall ({scope_label})",
                    removable=True,
                    details=(
                        ("شناسهٔ Flatpak", app_id),
                        ("مخزن (origin)", origin_text),
                        ("محل نصب", scope_label),
                    ),
                    installation=installation,
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        app_id = self._check_package(package, self.id)
        installation = validate_flatpak_installation(package.installation)
        flatpak = self._require_tool("flatpak")
        if installation == "system":
            flags = ("--system",)
            escalation = "self-polkit"
            scope_sentence = (
                "این نصب سیستمی است؛ خود Flatpak برای دریافت مجوز از Polkit سیستم استفاده "
                "می‌کند و رمز عبور فقط در پنجرهٔ سیستم وارد می‌شود."
            )
        elif installation == "user":
            flags = ("--user",)
            escalation = "none"
            scope_sentence = "این نصب کاربری است و به دسترسی مدیر نیاز ندارد."
        else:
            flags = (f"--installation={installation}",)
            escalation = "self-polkit"
            scope_sentence = (
                f"این برنامه در نصب سفارشی «{installation}» قرار دارد؛ Flatpak برای دریافت "
                "مجوز از Polkit سیستم استفاده می‌کند."
            )
        return RemovalAction(
            argv=(
                flatpak,
                "uninstall",
                "--noninteractive",
                "--assumeyes",
                *flags,
                app_id,
            ),
            escalation=escalation,
            tool="flatpak",
            consequences=(
                f"برنامهٔ Flatpak با شناسهٔ دقیق «{app_id}» از محل نصب «{_scope_label(installation)}» حذف می‌شود.",
                "داده‌های کاربری برنامه (معمولاً در ~/.var/app) به‌طور پیش‌فرض پاک نمی‌شوند؛ گزینهٔ --delete-data استفاده نمی‌شود.",
                "runtimeها و افزونه‌های Flatpakِ بلااستفاده ممکن است باقی بمانند؛ دستور flatpak uninstall --unused اجرا نمی‌شود.",
                scope_sentence,
            ),
        )
