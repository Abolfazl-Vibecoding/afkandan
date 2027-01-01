"""Human-readable text report for the sources/report dialog and clipboard."""

from __future__ import annotations

from datetime import datetime

from .models import ScanResult
from .validation import clean_output

STATE_LABELS = {
    "available": "فعال",
    "unavailable": "در دسترس نیست",
    "unsupported": "پشتیبانی نمی‌شود",
}


def build_report(scan: ScanResult) -> str:
    counts = scan.counts_by_manager()
    removable = sum(1 for pkg in scan.packages if pkg.removable)
    blocked = [pkg for pkg in scan.packages if not pkg.removable]
    active = sum(1 for status in scan.managers if status.available)
    when = scan.scanned_at
    when_text = (
        when.isoformat(timespec="seconds") if isinstance(when, datetime) else str(when or "")
    )

    lines: list[str] = [
        "گزارش Afkandan (افکندن)",
        f"توزیع: {scan.distro.pretty_name} (شناسه: {scan.distro.id}، خانواده: {scan.distro.family_label}، نسخه: {scan.distro.version})",
        f"زمان اسکن: {when_text}",
        f"برنامه‌های شناسایی‌شده: {len(scan.packages)} — قابل حذف: {removable} — بدون امکان حذف در این برنامه: {len(blocked)}",
        f"منابع فعال: {active} از {len(scan.managers)}",
        "",
        "وضعیت منابع:",
    ]
    for status in scan.managers:
        state = STATE_LABELS.get(status.state, status.state)
        tools = "، ".join(status.detected_tools) if status.detected_tools else "—"
        line = f"  - {status.display_name}: {state} — {counts.get(status.id, 0)} مورد — ابزارها: {tools}"
        if status.removal_tool:
            line += f" — روش حذف: {status.removal_tool}"
        lines.append(line)
        if status.note:
            lines.append(f"      {status.note}")

    lines.append("")
    if scan.issues:
        lines.append(f"خطاها و هشدارها ({len(scan.issues)}):")
        for issue in scan.issues:
            label = "خطا" if issue.severity == "error" else "هشدار"
            lines.append(f"  [{label}] {issue.source_label}: {issue.message}")
            if issue.detail:
                detail = clean_output(issue.detail, max_length=1200).replace("\n", "\n      ")
                lines.append(f"      جزئیات: {detail}")
    else:
        lines.append("خطاها و هشدارها: موردی گزارش نشد.")

    lines.append("")
    if blocked:
        lines.append(f"برنامه‌های بدون امکان حذف در این برنامه ({len(blocked)}):")
        for pkg in blocked[:40]:
            reason = pkg.unavailable_reason or "دلیل مشخص نشده است."
            lines.append(f"  - {pkg.display_name} [{pkg.source_label}]: {reason}")
        if len(blocked) > 40:
            lines.append(f"  … و {len(blocked) - 40} مورد دیگر")
    else:
        lines.append("همهٔ برنامه‌های شناسایی‌شده در این برنامه قابل حذف هستند.")
    return "\n".join(lines)
