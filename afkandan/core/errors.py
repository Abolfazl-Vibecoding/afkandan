"""Domain exceptions for Afkandan."""

from __future__ import annotations


class AfkandanError(Exception):
    """Base class for expected, user-presentable errors."""


class ValidationError(AfkandanError):
    """A package identifier or argument failed strict validation."""


class ManagerError(AfkandanError):
    """A package manager could not list packages or returned an error."""

    def __init__(self, message: str, *, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


class RemovalBlockedError(AfkandanError):
    """Removing a package is intentionally refused."""


class CommandExecutionError(AfkandanError):
    """A subprocess could not be started, timed out, or was interrupted."""

    def __init__(self, message: str, *, returncode: int | None = None, output: str = "") -> None:
        super().__init__(message)
        self.returncode = returncode
        self.output = output


class DistroDetectionError(AfkandanError):
    """The distribution could not be identified from os-release."""
