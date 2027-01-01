"""Offscreen UI smoke tests (skipped automatically when PySide6 is unavailable)."""

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:  # pragma: no cover - availability depends on the test machine
    from PySide6.QtWidgets import QApplication, QLabel

    from afkandan.core.service import InventoryService
    from afkandan.ui.dialogs import ConfirmRemovalDialog, SourcesDialog
    from afkandan.ui.main_window import MainWindow
    from afkandan.ui.theme import apply_theme

    HAS_QT = True
    QT_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - optional dependency
    HAS_QT = False
    QT_IMPORT_ERROR = str(exc)

from tests.support import FakeRunner, apt_row, by_program, make_environment, ok


@unittest.skipUnless(HAS_QT, f"PySide6/Qt is not available: {QT_IMPORT_ERROR}")
class MainWindowSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-ui-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        stdout = "\n".join(
            [
                apt_row("bash", "5.2-2", essential="yes"),
                apt_row("nano", "7.2-1", summary="small text editor"),
                apt_row("htop", "3.3.0-4", summary="interactive process viewer"),
            ]
        )
        env = make_environment(self.tmp, ["dpkg-query", "apt-get", "pkexec"], distro="ubuntu")
        self.runner = FakeRunner(by_program({"dpkg-query": ok(stdout)}))
        self.service = InventoryService(env, self.runner)
        self.window = MainWindow(self.service)
        self.window.resize(1100, 760)
        self.window.show()
        self.addCleanup(self._close_window)
        self._wait_until(
            lambda: (
                self.window._has_loaded
                and not self.window._busy
                and self.window._scan_thread is None
            )
        )

    def _close_window(self):
        if hasattr(self, "window") and self.window is not None:
            self.window.close()
            self.app.processEvents()

    def _wait_until(self, condition, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if condition():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return condition()

    def _search(self, text):
        self.window._search.setText(text)
        self.app.processEvents()

    def test_scan_filters_selection_and_details(self):
        window = self.window
        scan = window._scan
        self.assertIsNotNone(scan)
        self.assertEqual([pkg.name for pkg in scan.packages], ["bash", "nano", "htop"])
        self.assertEqual(window._model.rowCount(), 3)
        self.assertEqual(window._proxy.rowCount(), 3)
        self.assertEqual(self.runner.calls[0].program, "dpkg-query")
        self.assertEqual(len(self.runner.calls), 1)

        current = window._current_package()
        self.assertIsNotNone(current)

        # A removable package gets an enabled button and a visible command.
        self._search("nano")
        current = window._current_package()
        self.assertIsNotNone(current)
        self.assertEqual(current.name, "nano")
        self.assertEqual(window._proxy.rowCount(), 1)
        self.assertTrue(window._remove_btn.isEnabled())
        self.assertEqual(
            window._detail_command.text(), "pkexec apt-get remove --assume-yes -- nano"
        )
        self.assertFalse(window._detail_command.isHidden())
        self.assertTrue(window._detail_note.isHidden())
        self.assertIn("7.2-1", window._detail_meta.text())

        # The protected package is shown but cannot be removed.
        self._search("bash")
        current = window._current_package()
        self.assertIsNotNone(current)
        self.assertEqual(current.name, "bash")
        self.assertFalse(window._remove_btn.isEnabled())
        self.assertTrue(window._detail_command.isHidden())
        self.assertFalse(window._detail_note.isHidden())
        self.assertTrue(window._detail_note.text())
        self.assertTrue(window._detail_exact.text().endswith("bash"))

        # No match: empty state, no stale details, no enabled removal.
        self._search("zzz-no-such-package")
        self.assertEqual(window._proxy.rowCount(), 0)
        self.assertIs(window._table_stack.currentWidget(), window._empty_page)
        self.assertIsNone(window._current_package())
        self.assertFalse(window._remove_btn.isEnabled())
        self.assertTrue(window._empty_title.text())
        self.assertFalse(window._clear_filters_btn.isHidden())

        # Clearing filters restores the table and selects the first row.
        window._clear_filters()
        self.app.processEvents()
        self.assertEqual(window._proxy.rowCount(), 3)
        self.assertIs(window._table_stack.currentWidget(), window._table)
        self.assertIsNotNone(window._current_package())

        # Source filter only offers sources present in the scan.
        apt_index = window._source_combo.findData("apt")
        self.assertGreaterEqual(apt_index, 0)
        window._source_combo.setCurrentIndex(apt_index)
        self.app.processEvents()
        self.assertEqual(window._proxy.rowCount(), 3)
        all_index = window._source_combo.findData("all")
        window._source_combo.setCurrentIndex(all_index)
        self.app.processEvents()
        self.assertEqual(window._proxy.rowCount(), 3)

        # The detail command fits inside its label and the scroll area is at the top.
        self._search("nano")
        width = window._detail_command.width()
        needed = window._detail_command.fontMetrics().horizontalAdvance(
            window._detail_command.text()
        )
        self.assertGreater(width, needed)

    def test_confirmation_dialog_requires_explicit_checkbox(self):
        plan = self.service.prepare_removal(
            next(pkg for pkg in self.window._scan.packages if pkg.name == "nano")
        )
        self.assertTrue(plan.executable)
        dialog = ConfirmRemovalDialog(plan, self.window)
        dialog.show()
        self.app.processEvents()
        self.addCleanup(dialog.close)
        self.assertFalse(dialog._confirm_btn.isEnabled())
        self.assertFalse(dialog._confirm_check.isChecked())
        code_texts = [
            label.text()
            for label in dialog.findChildren(QLabel)
            if label.objectName() == "codeLabel"
        ]
        self.assertIn("nano", code_texts)
        self.assertIn("pkexec apt-get remove --assume-yes -- nano", code_texts)
        dialog._confirm_check.setChecked(True)
        self.app.processEvents()
        self.assertTrue(dialog._confirm_btn.isEnabled())
        dialog._confirm_check.setChecked(False)
        self.app.processEvents()
        self.assertFalse(dialog._confirm_btn.isEnabled())

    def test_sources_dialog_lists_all_managers_and_report(self):
        dialog = SourcesDialog(self.window._scan, self.window)
        dialog.show()
        self.app.processEvents()
        self.addCleanup(dialog.close)
        self.assertEqual(dialog._manager_table.rowCount(), 6)
        sources = [dialog._manager_table.item(row, 0).text() for row in range(6)]
        self.assertIn("APT / DPKG", sources)
        self.assertIn("AppImage", sources)
        report = dialog._report_view.toPlainText()
        self.assertTrue(report)
        self.assertIn("bash", report)
        self.assertIn("apt-get remove", dialog._report_text)


if __name__ == "__main__":
    unittest.main()
