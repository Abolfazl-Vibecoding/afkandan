"""Inventory scanning and removal orchestration."""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable, Iterable
from datetime import datetime

from .environment import Environment
from .errors import (
    AfkandanError,
    CommandExecutionError,
    DistroDetectionError,
    ManagerError,
    ValidationError,
)
from .managers import PackageManager, build_managers
from .models import (
    CollectionResult,
    ManagerStatus,
    Package,
    RemovalOutcome,
    RemovalPlan,
    ScanIssue,
    ScanResult,
)
from .privileges import PrivilegeBroker
from .runner import CommandRunner, SubprocessRunner
from .system import detect_distro, unknown_distro
from .validation import clean_output, clean_stream_chunk, clean_text


def format_command(argv: Iterable[str]) -> str:
    """Readable command for display only (never executed)."""

    shown = [os.path.basename(part) if part.startswith("/") else part for part in argv]
    return shlex.join(shown)


class InventoryService:
    """Scans the system and executes validated removals.

    The UI never supplies command arguments: it passes Package/RemovalPlan
    objects. Before execution the plan is rebuilt from the trusted manager
    adapter and validated again.
    """

    def __init__(
        self,
        env: Environment | None = None,
        runner: CommandRunner | None = None,
        managers: Iterable[PackageManager] | None = None,
    ) -> None:
        self.env = env or Environment()
        self.runner: CommandRunner = runner or SubprocessRunner()
        self._managers: tuple[PackageManager, ...] = (
            tuple(managers) if managers is not None else build_managers(self.env, self.runner)
        )
        self._by_id: dict[str, PackageManager] = {manager.id: manager for manager in self._managers}
        self.privileges = PrivilegeBroker(self.env)

    @property
    def managers(self) -> tuple[PackageManager, ...]:
        return self._managers

    # ------------------------------------------------------------------ scan
    def scan(self) -> ScanResult:
        scanned_at = datetime.now().astimezone()
        issues: list[ScanIssue] = []
        try:
            distro = detect_distro(self.env.os_release_path)
        except DistroDetectionError as exc:
            distro = unknown_distro()
            issues.append(
                ScanIssue(
                    source_id="system",
                    source_label="سیستم",
                    message=str(exc),
                    severity="error",
                )
            )

        statuses: list[ManagerStatus] = []
        packages: list[Package] = []
        for manager in self._managers:
            try:
                status = manager.status()
            except Exception as exc:  # defensive: one broken source must not abort the scan
                status = ManagerStatus(
                    id=manager.id,
                    display_name=manager.display_name,
                    state="unavailable",
                    note="خطا در تشخیص ابزارهای این منبع.",
                )
                statuses.append(status)
                issues.append(
                    ScanIssue(
                        source_id=manager.id,
                        source_label=manager.display_name,
                        message="تشخیص منبع با خطای پیش‌بینی‌نشده روبه‌رو شد.",
                        detail=clean_text(f"{type(exc).__name__}: {exc}", 300),
                        severity="error",
                    )
                )
                continue

            statuses.append(status)
            if status.state == "unsupported":
                issues.append(
                    ScanIssue(
                        source_id=manager.id,
                        source_label=manager.display_name,
                        message=status.note or "این منبع در این سیستم پشتیبانی نمی‌شود.",
                        severity="warning",
                    )
                )
                continue
            if not status.available:
                continue

            try:
                collection: CollectionResult = manager.list_packages()
            except ManagerError as exc:
                issues.append(
                    ScanIssue(
                        source_id=manager.id,
                        source_label=manager.display_name,
                        message=str(exc),
                        detail=clean_output(exc.detail, max_length=2000),
                        severity="error",
                    )
                )
                continue
            except CommandExecutionError as exc:
                issues.append(
                    ScanIssue(
                        source_id=manager.id,
                        source_label=manager.display_name,
                        message=str(exc),
                        detail=clean_output(exc.output, max_length=2000),
                        severity="error",
                    )
                )
                continue
            except Exception as exc:  # defensive isolation between sources
                issues.append(
                    ScanIssue(
                        source_id=manager.id,
                        source_label=manager.display_name,
                        message="فهرست‌کردن این منبع با خطای پیش‌بینی‌نشده متوقف شد.",
                        detail=clean_text(f"{type(exc).__name__}: {exc}", 400),
                        severity="error",
                    )
                )
                continue
            packages.extend(collection.packages)
            issues.extend(collection.issues)

        return ScanResult(
            distro=distro,
            managers=tuple(statuses),
            packages=tuple(packages),
            issues=tuple(issues),
            scanned_at=scanned_at,
        )

    # --------------------------------------------------------------- removal
    @staticmethod
    def _blocked(package: Package, reason: str, *, tool: str = "") -> RemovalPlan:
        return RemovalPlan(
            package=package,
            argv=(),
            display_command="",
            requires_admin=False,
            privilege_method="unavailable",
            privilege_note="",
            consequences=(),
            tool=tool,
            blocked_reason=reason,
        )

    def prepare_removal(self, package: Package) -> RemovalPlan:
        """Build a removal plan for confirmation; does not execute anything."""

        if not isinstance(package, Package):
            raise ValidationError("بستهٔ نامعتبر.")
        manager = self._by_id.get(package.manager)
        if manager is None:
            return self._blocked(package, "مدیر بستهٔ این مورد پشتیبانی نمی‌شود.")
        if not package.removable:
            return self._blocked(
                package,
                package.unavailable_reason or "این مورد قابل حذف نیست.",
            )
        try:
            action = manager.removal_action(package)
        except AfkandanError as exc:
            return self._blocked(package, str(exc))
        except Exception as exc:  # never trust a half-built action
            return self._blocked(
                package,
                f"آماده‌سازی حذف با خطای پیش‌بینی‌نشده متوقف شد: {clean_text(exc, 160)}",
            )

        decision = self.privileges.wrap(action)
        if decision.blocked_reason:
            return self._blocked(package, decision.blocked_reason, tool=action.tool)

        consequences: list[str] = []
        for line in (*package.cautions, *action.consequences):
            if line and line not in consequences:
                consequences.append(line)
        return RemovalPlan(
            package=package,
            argv=decision.argv,
            display_command=format_command(decision.argv),
            requires_admin=decision.requires_admin,
            privilege_method=decision.method,
            privilege_note=decision.note,
            consequences=tuple(consequences),
            tool=action.tool,
        )

    def _failure_message(self, plan: RemovalPlan, returncode: int, output: str) -> str:
        if plan.privilege_method == "pkexec":
            if returncode == 126:
                return "احراز هویت مدیر لغو شد یا پنجرهٔ Polkit بسته شد؛ فرمان حذف اجرا نشد."
            if returncode == 127:
                return "احراز هویت مدیر انجام نشد یا ابزار حذف اجرا نشد."
        if plan.privilege_method == "sudo-nopasswd" and "password is required" in output.lower():
            return (
                "sudo بدون رمز در دسترس نیست؛ pkexec را نصب کنید یا برنامه را با دسترسی مدیر "
                "اجرا کنید. هیچ رمزی در این برنامه درخواست نشد."
            )
        return f"فرمان حذف با کد خطای {returncode} متوقف شد."

    def execute_removal(
        self,
        plan: RemovalPlan,
        on_output: Callable[[str], None] | None = None,
    ) -> RemovalOutcome:
        """Execute an official-tool removal after rebuilding and re-validating the plan."""

        if not isinstance(plan, RemovalPlan) or not isinstance(plan.package, Package):
            raise ValidationError("برنامهٔ حذف نامعتبر.")
        package = plan.package
        # Never execute argv supplied by a caller/UI: rebuild from the adapter.
        fresh = self.prepare_removal(package)
        if not fresh.executable:
            return RemovalOutcome(
                package=package,
                success=False,
                returncode=None,
                output="",
                message=fresh.blocked_reason,
                command_display="",
            )

        def deliver(chunk: str) -> None:
            if on_output is None or not chunk:
                return
            cleaned = clean_stream_chunk(chunk)
            if cleaned:
                on_output(cleaned)

        try:
            result = self.runner.run(
                fresh.argv,
                env=self.env.command_env(),
                timeout=self.env.removal_timeout,
                on_output=deliver,
            )
        except CommandExecutionError as exc:
            output = clean_output(exc.output, max_length=12000)
            return RemovalOutcome(
                package=package,
                success=False,
                returncode=exc.returncode,
                output=output,
                message=str(exc),
                command_display=fresh.display_command,
            )
        except Exception as exc:  # defensive: report instead of crashing a worker thread
            return RemovalOutcome(
                package=package,
                success=False,
                returncode=None,
                output="",
                message=f"خطای پیش‌بینی‌نشده در اجرای حذف: {clean_text(exc, 200)}",
                command_display=fresh.display_command,
            )

        output = clean_output(result.combined, max_length=12000)
        if result.returncode == 0:
            return RemovalOutcome(
                package=package,
                success=True,
                returncode=0,
                output=output,
                message="حذف با موفقیت انجام شد.",
                command_display=fresh.display_command,
            )
        return RemovalOutcome(
            package=package,
            success=False,
            returncode=result.returncode,
            output=output,
            message=self._failure_message(fresh, result.returncode, output),
            command_display=fresh.display_command,
        )
