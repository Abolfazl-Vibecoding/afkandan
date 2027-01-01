"""Modal dialogs: confirmation, live progress, result, sources & report."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QTextCursor, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.models import RemovalOutcome, RemovalPlan, ScanResult
from ..core.report import STATE_LABELS, build_report
from ..core.validation import clean_output, clean_text
from .formatting import fa_digits


def _plain_label(
    text: str = "",
    *,
    object_name: str = "",
    wrap: bool = False,
    selectable: bool = False,
) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if object_name:
        label.setObjectName(object_name)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _code_label(text: str, accessible_name: str) -> QLabel:
    """Selectable, wrapping, LTR code display so long commands/IDs stay fully visible."""

    label = QLabel(text)
    label.setObjectName("codeLabel")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
        | Qt.TextInteractionFlag.TextSelectableByKeyboard
    )
    label.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    label.setAccessibleName(accessible_name)
    label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    label.setToolTip(text)
    return label


def _standard_icon(widget: QWidget, pixmap: QStyle.StandardPixmap, size: int = 30):
    icon = widget.style().standardIcon(pixmap)
    return icon.pixmap(size, size)


def show_message(
    parent: QWidget | None,
    title: str,
    text: str,
    *,
    icon: QStyle.StandardPixmap = QStyle.StandardPixmap.SP_MessageBoxWarning,
    informative: str = "",
) -> None:
    """Message box with a single Persian button (Qt's default buttons are English)."""

    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIconPixmap(_standard_icon(box, icon, 40))
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(clean_text(text, 1200))
    if informative:
        box.setInformativeText(clean_text(informative, 800))
    ok = box.addButton("باشه", QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(ok)
    box.exec()


class ConfirmRemovalDialog(QDialog):
    """Explicit confirmation: exact identity, method, consequences, checkbox."""

    def __init__(self, plan: RemovalPlan, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.plan = plan
        package = plan.package
        self.setWindowTitle("تأیید حذف")
        self.setModal(True)
        self.setMinimumWidth(640)
        self.resize(720, 660)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(12)
        icon_label = QLabel()
        icon_label.setPixmap(_standard_icon(self, QStyle.StandardPixmap.SP_MessageBoxWarning, 34))
        icon_label.setFixedSize(38, 38)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(icon_label)
        title = package.title if package.title and package.title != package.name else package.name
        title_label = _plain_label(f"حذف «{title}»؟", object_name="sectionTitle", wrap=True)
        title_label.setStyleSheet("font-size: 14pt; font-weight: 700;")
        header.addWidget(title_label, 1)
        root.addLayout(header)

        intro = _plain_label(
            "لطفاً پیش از تأیید، نام دقیق برنامه، روش حذف و پیامدهای احتمالی را بررسی کنید.",
            object_name="secondaryLabel",
            wrap=True,
        )
        root.addWidget(intro)

        info_card = QFrame()
        info_card.setObjectName("card")
        grid = QGridLayout(info_card)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)

        exact_field = _code_label(package.name, f"نام دقیق برنامه: {package.name}")
        method_field = _code_label(plan.display_command, "دستور حذف")
        rows: list[tuple[str, QWidget]] = [
            ("نام دقیق:", exact_field),
            ("نسخه:", _plain_label(package.version, selectable=True)),
            ("منبع نصب:", _plain_label(package.source_label, wrap=True, selectable=True)),
            ("روش حذف:", method_field),
            (
                "دسترسی مدیر:",
                _plain_label("بله" if plan.requires_admin else "خیر", selectable=True),
            ),
        ]
        for row, (label_text, field) in enumerate(rows):
            label = _plain_label(label_text, object_name="fieldLabel")
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label, row, 0)
            grid.addWidget(field, row, 1)
        root.addWidget(info_card)

        consequences_card = QFrame()
        consequences_card.setObjectName("card")
        consequences_layout = QVBoxLayout(consequences_card)
        consequences_layout.setContentsMargins(14, 12, 14, 12)
        consequences_layout.setSpacing(6)
        consequences_title = _plain_label("پیامدهای احتمالی:", object_name="sectionTitle")
        consequences_layout.addWidget(consequences_title)
        bullets = "\n".join(f"• {line}" for line in plan.consequences) or "• موردی ثبت نشده است."
        consequences_label = _plain_label(
            bullets, object_name="detailMeta", wrap=True, selectable=True
        )
        consequences_layout.addWidget(consequences_label)
        root.addWidget(consequences_card)

        privilege_box = QFrame()
        privilege_box.setObjectName("warnBox" if plan.requires_admin else "infoBox")
        privilege_layout = QVBoxLayout(privilege_box)
        privilege_layout.setContentsMargins(12, 10, 12, 10)
        privilege_label = _plain_label(
            plan.privilege_note,
            object_name="warnNote" if plan.requires_admin else "secondaryLabel",
            wrap=True,
            selectable=True,
        )
        privilege_layout.addWidget(privilege_label)
        root.addWidget(privilege_box)

        self._confirm_check = QCheckBox("تأیید می‌کنم و از پیامدهای حذف آگاهم.")
        self._confirm_check.setAccessibleName(f"تأیید حذف {package.name}")
        self._confirm_check.setAccessibleDescription(
            "برای فعال‌شدن دکمهٔ حذف، این گزینه باید علامت بخورد."
        )
        root.addWidget(self._confirm_check)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self._cancel_btn = QPushButton("انصراف")
        self._cancel_btn.setDefault(True)
        self._cancel_btn.setAutoDefault(True)
        self._confirm_btn = QPushButton("حذف برنامه")
        self._confirm_btn.setObjectName("dangerButton")
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.setAutoDefault(False)
        self._confirm_btn.setDefault(False)
        self._confirm_btn.setAccessibleName("تأیید و حذف برنامه")
        buttons.addWidget(self._cancel_btn)
        buttons.addWidget(self._confirm_btn)
        root.addLayout(buttons)

        self._confirm_check.toggled.connect(self._confirm_btn.setEnabled)
        self._cancel_btn.clicked.connect(self.reject)
        self._confirm_btn.clicked.connect(self.accept)


class RemovalProgressDialog(QDialog):
    """Non-dismissible progress view while the official tool runs."""

    def __init__(self, plan: RemovalPlan, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._running = True
        package = plan.package
        self.setWindowTitle("در حال حذف")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(620)
        self.resize(700, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(10)
        self._heading = _plain_label(
            f"در حال حذف «{package.title}»…", object_name="sectionTitle", wrap=True
        )
        self._heading.setStyleSheet("font-size: 13pt; font-weight: 700;")
        root.addWidget(self._heading)
        root.addWidget(
            _plain_label(f"نام دقیق: {package.name}", object_name="secondaryLabel", wrap=True)
        )
        note = _plain_label(
            "لطفاً صبر کنید. اگر پنجرهٔ احراز هویت سیستم (Polkit) ظاهر شد، آن را تکمیل کنید. "
            "رمز عبور فقط در همان پنجرهٔ سیستم وارد می‌شود و در این برنامه ذخیره یا ثبت نمی‌شود.",
            object_name="secondaryLabel",
            wrap=True,
        )
        root.addWidget(note)
        self._bar = QProgressBar()
        self._bar.setObjectName("loadingBar")
        self._bar.setRange(0, 0)
        self._bar.setTextVisible(False)
        root.addWidget(self._bar)
        root.addWidget(_plain_label("خروجی ابزار:", object_name="fieldLabel"))
        self._log = QPlainTextEdit()
        self._log.setObjectName("outputLog")
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(2500)
        self._log.setPlaceholderText("خروجی ابزار حذف اینجا نمایش داده می‌شود…")
        self._log.setAccessibleName("خروجی ابزار حذف")
        root.addWidget(self._log, 1)

    def append_output(self, chunk: str) -> None:
        if not chunk:
            return
        cursor = self._log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk)
        self._log.setTextCursor(cursor)
        self._log.ensureCursorVisible()

    def finish(self) -> None:
        self._running = False
        self.accept()

    def reject(self) -> None:  # noqa: D401 - Esc while running must not dismiss
        if self._running:
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._running:
            event.ignore()
            return
        super().closeEvent(event)


class ResultDialog(QDialog):
    def __init__(self, outcome: RemovalOutcome, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._outcome = outcome
        package = outcome.package
        title = package.title if package.title and package.title != package.name else package.name
        self.setWindowTitle("حذف موفق" if outcome.success else "حذف ناموفق")
        self.setModal(True)
        self.setMinimumWidth(600)
        self.resize(700, 480 if outcome.output else 300)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(12)
        icon_label = QLabel()
        icon_label.setPixmap(
            _standard_icon(
                self,
                QStyle.StandardPixmap.SP_MessageBoxInformation
                if outcome.success
                else QStyle.StandardPixmap.SP_MessageBoxCritical,
                34,
            )
        )
        icon_label.setFixedSize(38, 38)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(icon_label)
        heading = (
            f"«{title}» با موفقیت حذف شد." if outcome.success else f"حذف «{title}» ناموفق بود."
        )
        heading_label = _plain_label(heading, object_name="sectionTitle", wrap=True)
        heading_label.setStyleSheet("font-size: 14pt; font-weight: 700;")
        header.addWidget(heading_label, 1)
        root.addLayout(header)

        if outcome.success:
            detail_text = "فهرست برنامه‌ها پس از بستن این پیام به‌طور خودکار بازخوانی می‌شود."
        else:
            detail_text = outcome.message or "ابزار حذف با خطا متوقف شد."
        root.addWidget(
            _plain_label(
                detail_text,
                object_name="secondaryLabel",
                wrap=True,
                selectable=True,
            )
        )

        if outcome.command_display:
            root.addWidget(_plain_label("فرمان اجراشده:", object_name="fieldLabel"))
            root.addWidget(_code_label(outcome.command_display, "فرمان اجراشده"))

        if outcome.output:
            root.addWidget(_plain_label("خروجی ابزار:", object_name="fieldLabel"))
            output_view = QPlainTextEdit()
            output_view.setObjectName("outputLog")
            output_view.setReadOnly(True)
            output_view.setPlainText(clean_output(outcome.output, max_length=12000))
            output_view.setAccessibleName("خروجی ابزار حذف")
            root.addWidget(output_view, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        ok_button = QPushButton("باشه")
        ok_button.setObjectName("primaryButton")
        ok_button.setDefault(True)
        ok_button.clicked.connect(self.accept)
        buttons.addWidget(ok_button)
        root.addLayout(buttons)


def _report_excerpt(scan: ScanResult) -> str:
    lines: list[str] = []
    if scan.issues:
        lines.append(f"خطاها و هشدارها ({fa_digits(len(scan.issues))}):")
        for issue in scan.issues:
            label = "خطا" if issue.severity == "error" else "هشدار"
            lines.append(f"[{label}] {issue.source_label}: {issue.message}")
            if issue.detail:
                detail = clean_output(issue.detail, max_length=1500).replace("\n", "\n    ")
                lines.append(f"    جزئیات: {detail}")
            lines.append("")
    else:
        lines.append("خطا یا هشداری گزارش نشد.")

    blocked = [pkg for pkg in scan.packages if not pkg.removable]
    if blocked:
        lines.append("")
        lines.append(f"موارد بدون امکان حذف در این برنامه ({fa_digits(len(blocked))}):")
        for pkg in blocked[:15]:
            reason = pkg.unavailable_reason or "دلیل مشخص نشده است."
            lines.append(f"• {pkg.display_name} [{pkg.source_label}]: {reason}")
        if len(blocked) > 15:
            lines.append(
                f"… و {fa_digits(len(blocked) - 15)} مورد دیگر (فهرست کامل در گزارش کپی می‌شود)"
            )
    return "\n".join(lines).strip()


class SourcesDialog(QDialog):
    """Shows distro, per-source status, issues and non-removable items."""

    def __init__(self, scan: ScanResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scan = scan
        self._report_text = build_report(scan)
        counts = scan.counts_by_manager()
        self.setWindowTitle("منابع و گزارش")
        self.setModal(True)
        self.setMinimumSize(780, 620)
        self.resize(980, 780)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(10)

        heading = _plain_label("منابع و گزارش", object_name="sectionTitle")
        heading.setStyleSheet("font-size: 15pt; font-weight: 700;")
        root.addWidget(heading)

        distro_card = QFrame()
        distro_card.setObjectName("card")
        distro_layout = QGridLayout(distro_card)
        distro_layout.setContentsMargins(14, 10, 14, 10)
        distro_layout.setHorizontalSpacing(10)
        distro_layout.setVerticalSpacing(5)
        distro_layout.setColumnStretch(1, 1)
        distro_layout.setColumnStretch(3, 1)
        distro_pairs = (
            ("نام توزیع:", scan.distro.pretty_name),
            ("شناسه:", scan.distro.id),
            ("خانواده:", scan.distro.family_label),
            ("نسخه:", scan.distro.version),
        )
        for index, (key, value) in enumerate(distro_pairs):
            row, pair_col = divmod(index, 2)
            key_label = _plain_label(key, object_name="fieldLabel")
            value_label = _plain_label(value, wrap=True, selectable=True)
            distro_layout.addWidget(key_label, row, pair_col * 2)
            distro_layout.addWidget(value_label, row, pair_col * 2 + 1)
        root.addWidget(distro_card)

        root.addWidget(_plain_label("منابع شناسایی‌شده", object_name="sectionTitle"))
        self._manager_table = QTableWidget(len(scan.managers), 4)
        self._manager_table.setHorizontalHeaderLabels(["منبع", "وضعیت", "ابزارها", "توضیح"])
        self._manager_table.verticalHeader().setVisible(False)
        self._manager_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._manager_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._manager_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._manager_table.setAlternatingRowColors(True)
        # Single-line rows keep all sources visible at once; the full note is in
        # the tooltip and in the report below.
        self._manager_table.setWordWrap(False)
        self._manager_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._manager_table.setShowGrid(False)
        header = self._manager_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for row, status in enumerate(scan.managers):
            state_text = STATE_LABELS.get(status.state, status.state)
            if status.available:
                state_text = f"{state_text} — {fa_digits(counts.get(status.id, 0))} مورد"
            tools_text = "، ".join(status.detected_tools) if status.detected_tools else "—"
            values = (status.display_name, state_text, tools_text, status.note or "—")
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
                item.setToolTip(value)
                if column == 1:
                    item.setForeground(
                        QColor(
                            "#166534"
                            if status.available
                            else ("#92400E" if status.state == "unsupported" else "#64748B")
                        )
                    )
                self._manager_table.setItem(row, column, item)
        self._manager_table.resizeRowsToContents()
        header_height = max(self._manager_table.horizontalHeader().height(), 32)
        rows_height = sum(
            max(self._manager_table.rowHeight(row), 34)
            for row in range(self._manager_table.rowCount())
        )
        table_height = min(
            header_height + rows_height + 2 * self._manager_table.frameWidth() + 4, 320
        )
        self._manager_table.setFixedHeight(max(table_height, 210))
        root.addWidget(self._manager_table, 0)

        issues_heading = (
            f"گزارش خطاها و موارد پشتیبانی‌نشده ({fa_digits(len(scan.issues))} خطا/هشدار)"
        )
        root.addWidget(_plain_label(issues_heading, object_name="sectionTitle"))
        self._report_view = QPlainTextEdit()
        self._report_view.setObjectName("reportText")
        self._report_view.setReadOnly(True)
        self._report_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._report_view.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self._report_view.setPlainText(_report_excerpt(scan))
        self._report_view.setAccessibleName("گزارش خطاها و موارد پشتیبانی‌نشده")
        self._report_view.setMinimumHeight(140)
        root.addWidget(self._report_view, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self._copy_btn = QPushButton("کپی گزارش")
        self._copy_btn.setAutoDefault(False)
        self._copy_btn.clicked.connect(self._copy_report)
        close_btn = QPushButton("بستن")
        close_btn.setObjectName("primaryButton")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(self._copy_btn)
        buttons.addWidget(close_btn)
        root.addLayout(buttons)

    def _copy_report(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._report_text)
        self._copy_btn.setText("کپی شد ✓")
        QTimer.singleShot(
            1600,
            lambda: self._copy_btn.setText("کپی گزارش") if self._copy_btn else None,
        )
