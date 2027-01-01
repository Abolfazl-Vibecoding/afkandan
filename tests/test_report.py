import unittest
from datetime import datetime

from afkandan.core.models import (
    DistroInfo,
    ManagerStatus,
    Package,
    ScanIssue,
    ScanResult,
)
from afkandan.core.report import build_report
from tests.support import make_package


def _distro() -> DistroInfo:
    return DistroInfo(
        id="ubuntu",
        name="Ubuntu",
        pretty_name="Ubuntu 26.04.1 LTS",
        version="26.04 LTS",
        version_id="26.04",
        id_like=("debian",),
        family="debian",
    )


class ReportTests(unittest.TestCase):
    def test_report_contains_distro_statuses_issues_and_blocked_items(self):
        managers = (
            ManagerStatus(
                id="apt",
                display_name="APT / DPKG",
                state="available",
                detected_tools=("dpkg-query", "apt-get"),
                note="apt note",
                removal_tool="apt-get remove",
            ),
            ManagerStatus(
                id="rpm",
                display_name="RPM / DNF / YUM",
                state="unsupported",
                detected_tools=("rpm", "zypper"),
                note="zypper unsupported",
            ),
            ManagerStatus(
                id="snap",
                display_name="Snap",
                state="unavailable",
                note="snap missing",
            ),
            ManagerStatus(
                id="appimage",
                display_name="AppImage",
                state="available",
                note="appimage note",
            ),
        )
        packages = (
            make_package("apt", "nano", title="nano", source_label="APT / DPKG"),
            make_package(
                "apt",
                "bash",
                title="bash",
                source_label="APT / DPKG",
                removable=False,
                unavailable_reason="protected essential",
            ),
            make_package(
                "appimage",
                "simba.AppImage",
                title="simba",
                removable=False,
                unavailable_reason="no uninstall tool",
            ),
        )
        issues = (
            ScanIssue(
                source_id="rpm",
                source_label="RPM / DNF / YUM",
                message="zypper unsupported",
                detail="detail line1\ndetail line2",
                severity="warning",
            ),
            ScanIssue(
                source_id="snap",
                source_label="Snap",
                message="snap failed",
                detail="\x1b[31mraw\x1b[0m",
                severity="error",
            ),
        )
        scan = ScanResult(
            distro=_distro(),
            managers=managers,
            packages=packages,
            issues=issues,
            scanned_at=datetime(2026, 1, 1, 12, 30, 45),
        )
        report = build_report(scan)
        self.assertTrue(report.startswith("گزارش Afkandan"))
        self.assertIn(
            "توزیع: Ubuntu 26.04.1 LTS (شناسه: ubuntu، خانواده: دبیان / اوبونتو، نسخه: 26.04 LTS)",
            report,
        )
        self.assertIn("زمان اسکن: 2026-01-01T12:30:45", report)
        self.assertIn(
            "برنامه‌های شناسایی‌شده: 3 — قابل حذف: 1 — بدون امکان حذف در این برنامه: 2",
            report,
        )
        self.assertIn("منابع فعال: 2 از 4", report)

        self.assertIn(
            "  - APT / DPKG: فعال — 2 مورد — ابزارها: dpkg-query، apt-get — روش حذف: apt-get remove",
            report,
        )
        self.assertIn("      apt note", report)
        self.assertIn(
            "  - RPM / DNF / YUM: پشتیبانی نمی‌شود — 0 مورد — ابزارها: rpm، zypper",
            report,
        )
        self.assertNotIn("zypper unsupported — روش حذف", report)
        self.assertIn("  - Snap: در دسترس نیست — 0 مورد — ابزارها: —", report)
        self.assertIn("  - AppImage: فعال — 1 مورد — ابزارها: —", report)
        self.assertIn("      appimage note", report)

        self.assertIn("خطاها و هشدارها (2):", report)
        self.assertIn("  [هشدار] RPM / DNF / YUM: zypper unsupported", report)
        self.assertIn("      جزئیات: detail line1\n      detail line2", report)
        self.assertIn("  [خطا] Snap: snap failed", report)
        self.assertIn("      جزئیات: raw", report)
        self.assertNotIn("\x1b", report)

        self.assertIn("برنامه‌های بدون امکان حذف در این برنامه (2):", report)
        self.assertIn("  - bash [APT / DPKG]: protected essential", report)
        self.assertIn("  - simba — simba.AppImage [test]: no uninstall tool", report)
        blocked_section = report.split("برنامه‌های بدون امکان حذف در این برنامه (2):", 1)[1]
        self.assertNotIn("nano", blocked_section)

    def test_report_without_issues_or_blocked_items(self):
        scan = ScanResult(
            distro=_distro(),
            managers=(
                ManagerStatus(
                    id="apt",
                    display_name="APT / DPKG",
                    state="available",
                    detected_tools=("dpkg-query", "apt-get"),
                ),
            ),
            packages=(make_package("apt", "nano"),),
            issues=(),
            scanned_at="yesterday",
        )
        report = build_report(scan)
        self.assertIn("زمان اسکن: yesterday", report)
        self.assertIn("خطاها و هشدارها: موردی گزارش نشد.", report)
        self.assertIn("همهٔ برنامه‌های شناسایی‌شده در این برنامه قابل حذف هستند.", report)
        self.assertNotIn("بدون امکان حذف در این برنامه (", report)

    def test_report_truncates_blocked_list_after_forty_items(self):
        packages = tuple(
            make_package(
                "apt",
                f"pkg{index:02d}",
                removable=False,
                unavailable_reason="reason",
            )
            for index in range(1, 46)
        )
        scan = ScanResult(
            distro=_distro(),
            managers=(),
            packages=packages,
            issues=(),
            scanned_at=datetime(2026, 5, 6, 7, 8, 9),
        )
        report = build_report(scan)
        self.assertIn("برنامه‌های بدون امکان حذف در این برنامه (45):", report)
        blocked_section = report.split("برنامه‌های بدون امکان حذف در این برنامه (45):", 1)[1]
        listed = [line for line in blocked_section.splitlines() if line.startswith("  - ")]
        self.assertEqual(len(listed), 40)
        self.assertIn("pkg01", blocked_section)
        self.assertIn("pkg40", blocked_section)
        self.assertNotIn("pkg41", blocked_section)
        self.assertIn("… و 5 مورد دیگر", blocked_section)
        self.assertIn("منابع فعال: 0 از 0", report)

    def test_report_missing_reason_and_missing_timestamp(self):
        pkg = Package(
            uid="apt:x",
            manager="apt",
            name="x-pkg",
            title="x-pkg",
            version="1",
            source_label="APT",
            summary="",
            remove_method="",
            removable=False,
        )
        scan = ScanResult(
            distro=_distro(),
            managers=(),
            packages=(pkg,),
            issues=(),
            scanned_at=None,
        )
        report = build_report(scan)
        self.assertIn("زمان اسکن: ", report)
        self.assertIn("  - x-pkg [APT]: دلیل مشخص نشده است.", report)


if __name__ == "__main__":
    unittest.main()
