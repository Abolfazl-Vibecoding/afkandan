"""Shared package-manager adapter behaviour."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import ClassVar

from ..environment import Environment
from ..errors import CommandExecutionError, ManagerError, RemovalBlockedError, ValidationError
from ..models import (
    CollectionResult,
    ManagerStatus,
    Package,
    RemovalAction,
)
from ..runner import CommandResult, CommandRunner
from ..validation import clean_output, validate_package_name


class PackageManager(ABC):
    id: ClassVar[str]
    display_name: ClassVar[str]

    def __init__(self, env: Environment, runner: CommandRunner) -> None:
        self.env = env
        self.runner = runner

    @abstractmethod
    def status(self) -> ManagerStatus:
        """Detect whether the tools for this source exist."""

    @abstractmethod
    def list_packages(self) -> CollectionResult:
        """List installed packages, or raise ManagerError."""

    @abstractmethod
    def removal_action(self, package: Package) -> RemovalAction:
        """Return the official-tool action for a package, after validation."""

    def _run_list(self, argv: Sequence[str], label: str) -> CommandResult:
        try:
            result = self.runner.run(
                tuple(argv),
                env=self.env.command_env(),
                timeout=self.env.command_timeout,
            )
        except CommandExecutionError as exc:
            raise ManagerError(
                f"{label}: {exc}",
                detail=clean_output(exc.output, max_length=1500),
            ) from exc
        if result.returncode != 0:
            raise ManagerError(
                f"{label} با کد خطای {result.returncode} متوقف شد.",
                detail=clean_output(result.combined, max_length=1800),
            )
        return result

    def _require_tool(self, tool: str, *, purpose: str = "حذف") -> str:
        path = self.env.which(tool)
        if not path:
            raise RemovalBlockedError(
                f"ابزار «{tool}» برای {purpose} در دسترس نیست؛ ممکن است بعد از فهرست‌گیری تغییر کرده باشد."
            )
        return path

    @staticmethod
    def _check_package(package: Package, manager_id: str) -> str:
        if not isinstance(package, Package):
            raise ValidationError("بستهٔ نامعتبر.")
        if package.manager != manager_id:
            raise ValidationError("این بسته متعلق به منبع انتخاب‌شده نیست.")
        return validate_package_name(manager_id, package.name)
