"""APT / DPKG adapter.

Listing uses dpkg-query (the authoritative installed-package database).
Removal always goes through apt-get remove, without purge and without autoremove.
"""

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

# Literal tabs: dpkg-query expands \t and \n in its format string.
_QUERY_FORMAT = (
    "${binary:Package}\t${Version}\t${Status}\t${binary:Summary}\t"
    "${Architecture}\t${Essential}\t${Protected}\n"
)


class AptManager(PackageManager):
    id = "apt"
    display_name = "APT / DPKG"

    def status(self) -> ManagerStatus:
        dpkg_query = self.env.which("dpkg-query")
        apt_get = self.env.which("apt-get")
        tools = tuple(
            name for name, path in (("dpkg-query", dpkg_query), ("apt-get", apt_get)) if path
        )
        if not dpkg_query:
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unavailable",
                detected_tools=tools,
                note="ابزار dpkg-query شناسایی نشد؛ فهرست‌کردن بسته‌های APT/DPKG ممکن نیست.",
            )
        if apt_get:
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="available",
                detected_tools=tools,
                note=(
                    "فهرست با dpkg-query و حذف با apt-get انجام می‌شود؛ فایل‌های پیکربندی "
                    "حذف نمی‌شوند (purge و autoremove استفاده نمی‌شوند)."
                ),
                removal_tool="apt-get remove",
            )
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            detected_tools=tools,
            note=(
                "بسته‌های نصب‌شده با dpkg-query فهرست می‌شوند، اما apt-get در دسترس نیست؛ "
                "حذف از این برنامه ممکن نیست."
            ),
        )

    def list_packages(self) -> CollectionResult:
        dpkg_query = self.env.which("dpkg-query")
        if not dpkg_query:
            raise ManagerError("dpkg-query در دسترس نیست.")
        apt_get = self.env.which("apt-get")
        result = self._run_list(
            [dpkg_query, "-W", f"-f={_QUERY_FORMAT}"],
            "خواندن پایگاه dpkg",
        )
        packages: list[Package] = []
        issues: list[ScanIssue] = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) != 7:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="یک سطر خروجی dpkg-query ساختار مورد انتظار را نداشت و نادیده گرفته شد.",
                        detail=clean_text(line, 200),
                        severity="warning",
                    )
                )
                continue
            name, version, status, summary, arch, essential, protected = parts
            if status != "install ok installed":
                # Removed-but-configured packages (deinstall ok config-files) are not installed.
                continue
            try:
                validate_package_name("apt", name)
            except ValidationError:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="نام بسته‌ای در خروجی dpkg-query معتبر نبود و نادیده گرفته شد.",
                        detail=clean_text(name, 120),
                        severity="warning",
                    )
                )
                continue

            flags: list[str] = []
            if essential.strip().lower() == "yes":
                flags.append("Essential")
            if protected.strip().lower() == "yes":
                flags.append("Protected")

            removable = True
            reason = ""
            if flags:
                removable = False
                reason = (
                    f"این بسته در dpkg با پرچم {' و '.join(flags)} محافظت شده است؛ حذف آن "
                    "می‌تواند سیستم را ناپایدار یا غیرقابل استفاده کند و این برنامه اجازهٔ حذف آن را نمی‌دهد."
                )
            elif not apt_get:
                removable = False
                reason = "apt-get در دسترس نیست؛ این بسته فهرست می‌شود اما حذف آن از این برنامه ممکن نیست."

            details: list[tuple[str, str]] = [("معماری", clean_text(arch, 40) or "نامشخص")]
            if flags:
                details.append(("محافظت dpkg", " و ".join(flags)))
            packages.append(
                Package(
                    uid=f"apt:{name}",
                    manager=self.id,
                    name=name,
                    title=name,
                    version=clean_text(version, 100) or "نامشخص",
                    source_label="APT / DPKG",
                    summary=clean_text(summary, 400),
                    remove_method="apt-get remove" if removable else "قابل حذف نیست",
                    removable=removable,
                    unavailable_reason=reason,
                    details=tuple(details),
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        name = self._check_package(package, self.id)
        apt_get = self._require_tool("apt-get")
        return RemovalAction(
            argv=(apt_get, "remove", "--assume-yes", "--", name),
            escalation="admin",
            tool="apt-get",
            consequences=(
                f"بستهٔ APT/Dpkg با نام دقیق «{name}» از سیستم حذف می‌شود.",
                "فایل‌های پیکربندی بسته معمولاً باقی می‌مانند؛ دستور purge اجرا نمی‌شود.",
                "autoremove اجرا نمی‌شود؛ اما اگر بستهٔ دیگری به این بسته وابسته باشد، APT ممکن است برای حل وابستگی آن را نیز حذف کند.",
                "در صورت نیاز، کتابخانه‌ها یا بسته‌های وابستهٔ بلااستفاده به‌صورت خودکار پاک نمی‌شوند.",
            ),
        )
