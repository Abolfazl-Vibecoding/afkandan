"""Background workers: scanning and removal never block the GUI thread."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..core.models import RemovalOutcome, RemovalPlan
from ..core.service import InventoryService


class ScanThread(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, service: InventoryService, parent=None) -> None:
        super().__init__(parent)
        self._service = service

    def run(self) -> None:  # noqa: D401
        try:
            result = self._service.scan()
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.failed.emit(str(exc) or type(exc).__name__)
            return
        self.succeeded.emit(result)


class RemovalThread(QThread):
    output = Signal(str)
    completed = Signal(object)

    def __init__(self, service: InventoryService, plan: RemovalPlan, parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._plan = plan

    def _emit_output(self, chunk: str) -> None:
        self.output.emit(chunk)

    def run(self) -> None:  # noqa: D401
        try:
            outcome = self._service.execute_removal(self._plan, on_output=self._emit_output)
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            outcome = RemovalOutcome(
                package=self._plan.package,
                success=False,
                returncode=None,
                output="",
                message=f"خطای پیش‌بینی‌نشده در اجرای حذف: {exc}",
                command_display="",
            )
        self.completed.emit(outcome)
