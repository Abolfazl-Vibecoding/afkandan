"""RPM family adapter: lists with rpm -qa; removes with dnf, yum, or rpm -e.

dnf is preferred, then yum. Raw ``rpm -e`` is offered only when neither exists
and zypper is absent (on openSUSE, zypper is the distribution tool and is not
supported by this app). If zypper is the only high-level tool, the source is
reported as unsupported instead of bypassing it with raw rpm.
"""

from __future__ import annotations

from collections import Counter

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

_QUERY_FORMAT = "%{NAME}\t%{VERSION}-%{RELEASE}\t%{ARCH}\t%{SUMMARY}\n"
_SKIPPED_PSEUDO_PACKAGES = {"gpg-pubkey"}


class RpmManager(PackageManager):
    id = "rpm"
    display_name = "RPM / DNF / YUM"

    def _tools(self) -> dict[str, str | None]:
        return {
            "rpm": self.env.which("rpm"),
            "dnf": self.env.which("dnf"),
            "yum": self.env.which("yum"),
            "zypper": self.env.which("zypper"),
        }

    def _backend(self, tools: dict[str, str | None] | None = None) -> tuple[str, str]:
        """Return (backend, removal_tool_label) or ('unsupported', ...)."""

        tools = tools or self._tools()
        if tools["dnf"]:
            return "dnf", "dnf remove"
        if tools["yum"]:
            return "yum", "yum remove"
        if tools["zypper"]:
            return "zypper", ""
        if tools["rpm"]:
            return "rpm", "rpm -e"
        return "none", ""

    def status(self) -> ManagerStatus:
        tools = self._tools()
        detected = tuple(name for name, path in tools.items() if path)
        if not tools["rpm"]:
            note = (
                "ابزار rpm شناسایی نشد؛ فهرست‌کردن بسته‌های RPM ممکن نیست."
                if not (tools["dnf"] or tools["yum"])
                else "ابزار rpm شناسایی نشد؛ با وجود dnf/yum، فهرست‌کردن پایگاه RPM ممکن نیست."
            )
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unavailable",
                detected_tools=detected,
                note=note,
            )
        backend, label = self._backend(tools)
        if backend == "zypper":
            return ManagerStatus(
                id=self.id,
                display_name=self.display_name,
                state="unsupported",
                detected_tools=detected,
                note=(
                    "rpm و zypper شناسایی شدند، اما zypper (مدیر بستهٔ openSUSE) پشتیبانی "
                    "نمی‌شود. برای جلوگیری از دور زدن zypper با rpm -e، این منبع فهرست یا حذف نمی‌شود."
                ),
            )
        if backend in ("dnf", "yum"):
            note = (
                f"فهرست با rpm -qa و حذف با {backend} انجام می‌شود؛ حذف بر اساس نام بسته است "
                "و وابستگی‌های بلااستفاده به‌صورت خودکار پاک نمی‌شوند."
            )
        else:
            note = (
                "dnf و yum در دسترس نیستند؛ فهرست با rpm -qa و حذف با rpm -e انجام می‌شود. "
                "rpm -e وابستگی‌ها را بررسی می‌کند اما وابستگی‌های بلااستفاده باقی می‌مانند."
            )
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="available",
            detected_tools=detected,
            note=note,
            removal_tool=label,
        )

    def list_packages(self) -> CollectionResult:
        rpm = self.env.which("rpm")
        if not rpm:
            raise ManagerError("ابزار rpm در دسترس نیست.")
        backend, label = self._backend()
        if backend == "zypper":
            raise ManagerError("مدیر بستهٔ zypper پشتیبانی نمی‌شود.")
        tool_name = backend if backend in ("dnf", "yum") else "rpm"
        source_label = {
            "dnf": "RPM / DNF",
            "yum": "RPM / YUM",
            "rpm": "RPM",
        }.get(backend, "RPM")

        result = self._run_list(
            [rpm, "-qa", "--qf", _QUERY_FORMAT],
            "خواندن پایگاه RPM",
        )
        rows: list[tuple[str, str, str, str]] = []
        issues: list[ScanIssue] = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) != 4:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="یک سطر خروجی rpm ساختار مورد انتظار را نداشت و نادیده گرفته شد.",
                        detail=clean_text(line, 200),
                        severity="warning",
                    )
                )
                continue
            name, version, arch, summary = parts
            if name in _SKIPPED_PSEUDO_PACKAGES:
                continue
            try:
                validate_package_name("rpm", name)
            except ValidationError:
                issues.append(
                    ScanIssue(
                        source_id=self.id,
                        source_label=self.display_name,
                        message="نام بسته‌ای در خروجی rpm معتبر نبود و نادیده گرفته شد.",
                        detail=clean_text(name, 120),
                        severity="warning",
                    )
                )
                continue
            rows.append((name, version, arch, summary))

        counts = Counter(row[0] for row in rows)
        packages: list[Package] = []
        for index, (name, version, arch, summary) in enumerate(rows):
            cautions: list[str] = []
            if counts[name] > 1:
                cautions.append(
                    f"چند نسخه یا معماری از بستهٔ «{name}» نصب است ({counts[name]} مورد)؛ "
                    f"حذف با {tool_name} بر اساس نام انجام می‌شود و ممکن است همهٔ آن‌ها را حذف کند."
                )
            if backend == "rpm":
                cautions.append(
                    "حذف مستقیم با rpm -e انجام می‌شود و حل وابستگی‌های سطح بالا مانند dnf/yum در دسترس نیست."
                )
            packages.append(
                Package(
                    uid=f"rpm:{name}:{version}:{arch}:{index}",
                    manager=self.id,
                    name=name,
                    title=name,
                    version=clean_text(version, 120) or "نامشخص",
                    source_label=source_label,
                    summary=clean_text(summary, 400),
                    remove_method=label,
                    removable=True,
                    details=(("معماری", clean_text(arch, 40) or "نامشخص"),),
                    cautions=tuple(cautions),
                )
            )
        return CollectionResult(tuple(packages), tuple(issues))

    def removal_action(self, package: Package) -> RemovalAction:
        name = self._check_package(package, self.id)
        tools = self._tools()
        backend, _ = self._backend(tools)
        common_consequences = (
            f"بستهٔ RPM با نام دقیق «{name}» حذف می‌شود.",
            "حذف بر اساس نام بسته انجام می‌شود؛ اگر چند نسخه یا معماری از این نام نصب باشد، ممکن است همه حذف شوند.",
        )
        if backend == "dnf":
            dnf = self._require_tool("dnf")
            return RemovalAction(
                argv=(dnf, "remove", "-y", "--", name),
                escalation="admin",
                tool="dnf",
                consequences=common_consequences
                + (
                    "DNF بسته‌های وابسته‌ای را که به بستهٔ انتخاب‌شده نیاز دارند نیز ممکن است حذف کند.",
                    "وابستگی‌های بلااستفاده به‌صورت خودکار (autoremove) پاک نمی‌شوند.",
                ),
            )
        if backend == "yum":
            yum = self._require_tool("yum")
            return RemovalAction(
                argv=(yum, "remove", "-y", "--", name),
                escalation="admin",
                tool="yum",
                consequences=common_consequences
                + (
                    "Yum بسته‌های وابسته‌ای را که به بستهٔ انتخاب‌شده نیاز دارند نیز ممکن است حذف کند.",
                    "وابستگی‌های بلااستفاده به‌صورت خودکار پاک نمی‌شوند.",
                ),
            )
        if backend == "rpm":
            rpm = self._require_tool("rpm")
            return RemovalAction(
                argv=(rpm, "-e", "--", name),
                escalation="admin",
                tool="rpm",
                consequences=common_consequences
                + (
                    "حذف مستقیم با rpm -e انجام می‌شود؛ rpm اگر بستهٔ دیگری به آن وابسته باشد معمولاً حذف را رد می‌کند، اما حل وابستگی خودکار وجود ندارد.",
                    "وابستگی‌های بلااستفاده باقی می‌مانند.",
                ),
            )
        if backend == "zypper":
            raise ManagerError("مدیر بستهٔ zypper پشتیبانی نمی‌شود.")
        raise ManagerError("ابزار حذف RPM (dnf، yum یا rpm) در دسترس نیست.")
