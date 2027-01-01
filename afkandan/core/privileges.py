"""Privilege escalation using the system's standard, password-free mechanisms.

Afkandan never sees or stores a password. Root-required operations are wrapped
with pkexec (graphical Polkit dialog) or, only as a non-interactive fallback,
with ``sudo -n``. Flatpak system installs use Flatpak's own Polkit integration.
"""

from __future__ import annotations

from .environment import Environment
from .models import PrivilegeDecision, RemovalAction

NOTE_PKEXEC = (
    "برای این حذف، پنجرهٔ احراز هویت Polkit سیستم از طریق pkexec نمایش داده می‌شود. "
    "رمز عبور فقط در همان پنجرهٔ سیستم وارد می‌شود و در این برنامه ذخیره یا ثبت نمی‌شود."
)
NOTE_SUDO = (
    "pkexec در دسترس نیست؛ فرمان با sudo -n اجرا می‌شود. این روش فقط وقتی کار می‌کند که "
    "sudo بدون درخواست رمز پیکربندی شده باشد. رمز عبور در این برنامه وارد، ذخیره یا ثبت نمی‌شود."
)
NOTE_ROOT = "برنامه با دسترسی مدیر اجرا شده است؛ فرمان مستقیماً اجرا می‌شود."
NOTE_NONE = "این حذف به دسترسی مدیر نیاز ندارد."
NOTE_FLATPAK_POLKIT = (
    "این نصب سیستمی است و خود Flatpak برای دریافت مجوز از Polkit سیستم استفاده می‌کند. "
    "رمز عبور فقط در پنجرهٔ سیستم وارد می‌شود و در این برنامه ذخیره یا ثبت نمی‌شود."
)
NO_ESCALATION = (
    "ابزار ارتقای دسترسی (pkexec یا sudo) در دسترس نیست. برای حذف بسته‌های سیستمی، "
    "pkexec را نصب کنید (برای نمونه بستهٔ polkit یا policykit-1) و فهرست را بازخوانی کنید."
)


class PrivilegeBroker:
    def __init__(self, env: Environment) -> None:
        self.env = env

    def wrap(self, action: RemovalAction) -> PrivilegeDecision:
        if action.escalation == "none":
            return PrivilegeDecision(
                argv=action.argv,
                method="none",
                requires_admin=False,
                note=NOTE_NONE,
            )
        if action.escalation == "self-polkit":
            return PrivilegeDecision(
                argv=action.argv,
                method="polkit-self",
                requires_admin=True,
                note=NOTE_ROOT if self.env.effective_uid() == 0 else NOTE_FLATPAK_POLKIT,
            )
        if action.escalation != "admin":
            return PrivilegeDecision(
                argv=(),
                method="unavailable",
                requires_admin=True,
                note="",
                blocked_reason="نوع ارتقای دسترسی برای این عملیات پشتیبانی نمی‌شود.",
            )
        if self.env.effective_uid() == 0:
            return PrivilegeDecision(
                argv=action.argv,
                method="root",
                requires_admin=True,
                note=NOTE_ROOT,
            )
        pkexec = self.env.which("pkexec")
        if pkexec:
            return PrivilegeDecision(
                argv=(pkexec, *action.argv),
                method="pkexec",
                requires_admin=True,
                note=NOTE_PKEXEC,
            )
        sudo = self.env.which("sudo")
        if sudo:
            return PrivilegeDecision(
                argv=(sudo, "-n", *action.argv),
                method="sudo-nopasswd",
                requires_admin=True,
                note=NOTE_SUDO,
            )
        return PrivilegeDecision(
            argv=(),
            method="unavailable",
            requires_admin=True,
            note="",
            blocked_reason=NO_ESCALATION,
        )
