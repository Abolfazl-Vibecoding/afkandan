"""Main application window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, APP_NAME_FA
from ..core.models import Package, RemovalOutcome, RemovalPlan, ScanResult
from ..core.service import InventoryService
from ..core.validation import clean_text
from .dialogs import (
    ConfirmRemovalDialog,
    RemovalProgressDialog,
    ResultDialog,
    SourcesDialog,
    show_message,
)
from .formatting import fa_digits, time_label
from .models import InventoryFilterProxy, PackageTableModel
from .workers import RemovalThread, ScanThread


def _plain(text: str = "", object_name: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if object_name:
        label.setObjectName(object_name)
    return label


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)


class MainWindow(QMainWindow):
    def __init__(self, service: InventoryService | None = None) -> None:
        super().__init__()
        self.service = service or InventoryService()
        self._scan: ScanResult | None = None
        self._has_loaded = False
        self._busy = False
        self._scan_thread: ScanThread | None = None
        self._removal_thread: RemovalThread | None = None
        self._progress_dialog: RemovalProgressDialog | None = None
        self._syncing_sort = False
        self._selected_plan: RemovalPlan | None = None

        self.setWindowTitle(f"{APP_NAME_FA} ({APP_NAME}) — شناسایی و حذف نرم‌افزارها")
        self.setMinimumSize(920, 640)
        self.resize(1240, 840)
        self.setWindowIcon(self._load_icon())

        self._build_ui()
        self._connect_shortcuts()
        QTimer.singleShot(0, self._start_scan)

    # --------------------------------------------------------------- building
    @staticmethod
    def _load_icon() -> QIcon:
        asset = Path(__file__).resolve().parent.parent / "assets" / "afkandan.svg"
        if asset.is_file():
            return QIcon(str(asset))
        return QIcon()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("appRoot")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(22, 18, 22, 14)
        root.setSpacing(10)

        root.addLayout(self._build_header())
        root.addLayout(self._build_chips())
        root.addWidget(self._build_banner())

        self._stack = QStackedWidget()
        self._loading_page = self._build_loading_page()
        self._content_page = self._build_content_page()
        self._stack.addWidget(self._loading_page)
        self._stack.addWidget(self._content_page)
        self._stack.setCurrentWidget(self._loading_page)
        root.addWidget(self._stack, 1)

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(12)

        icon_label = QLabel()
        icon_label.setFixedSize(48, 48)
        icon_label.setPixmap(self.windowIcon().pixmap(QSize(46, 46)))
        icon_label.setAccessibleName("نشان افکندن")
        header.addWidget(icon_label)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = _plain(f"{APP_NAME_FA} — مدیریت و حذف نرم‌افزارها", "appTitle")
        title.setStyleSheet("font-size: 18pt; font-weight: 700;")
        titles.addWidget(title)
        subtitle = _plain(
            "شناسایی برنامه‌های نصب‌شده و حذف آن‌ها فقط با ابزار رسمی هر مدیر بسته", "appSubtitle"
        )
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        self._sources_btn = QPushButton("منابع و گزارش")
        self._sources_btn.setObjectName("sourcesButton")
        self._sources_btn.setToolTip("مشاهدهٔ توزیع، وضعیت منابع، خطاها و موارد پشتیبانی‌نشده")
        self._sources_btn.setEnabled(False)
        self._sources_btn.clicked.connect(self._show_sources)
        header.addWidget(self._sources_btn)

        self._refresh_btn = QPushButton("بازخوانی فهرست")
        self._refresh_btn.setObjectName("refreshButton")
        self._refresh_btn.setToolTip("شناسایی دوبارهٔ منابع و برنامه‌های نصب‌شده (F5)")
        self._refresh_btn.setStyleSheet("font-weight: 600;")
        self._refresh_btn.clicked.connect(self._start_scan)
        header.addWidget(self._refresh_btn)
        return header

    def _build_chips(self) -> QHBoxLayout:
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self._distro_chip = _plain("در حال شناسایی توزیع…", "distroChip")
        self._distro_chip.setAccessibleName("توزیع لینوکس شناسایی‌شده")
        chips.addWidget(self._distro_chip)
        self._summary_chip = _plain("در حال شناسایی منابع…", "statChip")
        self._summary_chip.setAccessibleName("خلاصهٔ برنامه‌ها و منابع")
        chips.addWidget(self._summary_chip)
        chips.addStretch(1)
        return chips

    def _build_banner(self) -> QFrame:
        self._banner = QFrame()
        self._banner.setObjectName("banner")
        layout = QHBoxLayout(self._banner)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)
        icon_label = QLabel()
        icon_label.setPixmap(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning).pixmap(20, 20)
        )
        layout.addWidget(icon_label)
        self._banner_label = _plain("", "bannerText", wrap=True)
        layout.addWidget(self._banner_label, 1)
        report_btn = QPushButton("مشاهدهٔ گزارش")
        report_btn.setObjectName("linkButton")
        report_btn.setAutoDefault(False)
        report_btn.clicked.connect(self._show_sources)
        layout.addWidget(report_btn)
        self._banner.setVisible(False)
        return self._banner

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("transparentPane")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addStretch(1)
        self._loading_title = _plain("در حال شناسایی سیستم…", "sectionTitle")
        self._loading_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._loading_title.setStyleSheet("font-size: 16pt; font-weight: 700;")
        layout.addWidget(self._loading_title)
        self._loading_desc = _plain(
            "توزیع لینوکس، مدیرهای بستهٔ موجود و برنامه‌های نصب‌شده بررسی می‌شوند. "
            "این کار ممکن است چند لحظه طول بکشد.",
            "secondaryLabel",
            wrap=True,
        )
        self._loading_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._loading_desc.setMaximumWidth(560)
        layout.addWidget(self._loading_desc, 0, Qt.AlignmentFlag.AlignHCenter)
        self._loading_bar = QProgressBar()
        self._loading_bar.setObjectName("loadingBar")
        self._loading_bar.setRange(0, 0)
        self._loading_bar.setTextVisible(False)
        self._loading_bar.setFixedWidth(320)
        layout.addSpacing(6)
        layout.addWidget(self._loading_bar, 0, Qt.AlignmentFlag.AlignHCenter)
        self._retry_btn = QPushButton("تلاش دوباره")
        self._retry_btn.setObjectName("primaryButton")
        self._retry_btn.clicked.connect(self._start_scan)
        self._retry_btn.setVisible(False)
        layout.addSpacing(6)
        layout.addWidget(self._retry_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return page

    def _build_content_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("transparentPane")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(self._build_toolbar())
        layout.addWidget(self._build_table_and_details(), 1)

        self._busy_bar = QProgressBar()
        self._busy_bar.setObjectName("busyBar")
        self._busy_bar.setRange(0, 0)
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setVisible(False)
        layout.addWidget(self._busy_bar)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._status_label = _plain("آماده", "mutedLabel", wrap=True)
        self._status_label.setAccessibleName("وضعیت برنامه")
        footer.addWidget(self._status_label, 1)
        self._last_scan_label = _plain("آخرین بازخوانی: —", "mutedLabel")
        self._last_scan_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        footer.addWidget(self._last_scan_label, 0)
        layout.addLayout(footer)
        return page

    def _build_toolbar(self) -> QHBoxLayout:
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._search = QLineEdit()
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("جست‌وجو در نام، شناسه، نسخه، توضیح یا منبع… (Ctrl+F)")
        self._search.setClearButtonEnabled(True)
        self._search.setAccessibleName("جست‌وجو در فهرست برنامه‌ها")
        self._search.setAccessibleDescription(
            "با تایپ عبارت، فهرست برنامه‌ها فیلتر می‌شود. Ctrl+F برای تمرکز روی این کادر."
        )
        self._search.setMinimumWidth(240)
        self._search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        toolbar.addWidget(self._search, 3)

        source_label = _plain("منبع:", "fieldLabel")
        self._source_combo = QComboBox()
        self._source_combo.setObjectName("sourceFilter")
        self._source_combo.setAccessibleName("فیلتر بر اساس منبع نصب")
        self._source_combo.setMinimumWidth(165)
        source_label.setBuddy(self._source_combo)
        toolbar.addSpacing(4)
        toolbar.addWidget(source_label)
        toolbar.addWidget(self._source_combo)

        sort_label = _plain("ترتیب:", "fieldLabel")
        self._sort_key_combo = QComboBox()
        self._sort_key_combo.setObjectName("sortKey")
        self._sort_key_combo.setAccessibleName("کلید مرتب‌سازی فهرست")
        self._sort_key_combo.addItem("نام برنامه", PackageTableModel.COLUMN_NAME)
        self._sort_key_combo.addItem("نسخه", PackageTableModel.COLUMN_VERSION)
        self._sort_key_combo.addItem("منبع نصب", PackageTableModel.COLUMN_SOURCE)
        self._sort_key_combo.addItem("روش حذف", PackageTableModel.COLUMN_METHOD)
        self._sort_key_combo.setMinimumWidth(125)
        sort_label.setBuddy(self._sort_key_combo)
        toolbar.addSpacing(4)
        toolbar.addWidget(sort_label)
        toolbar.addWidget(self._sort_key_combo)

        order_label = _plain("جهت:", "fieldLabel")
        self._sort_order_combo = QComboBox()
        self._sort_order_combo.setObjectName("sortOrder")
        self._sort_order_combo.setAccessibleName("جهت مرتب‌سازی")
        self._sort_order_combo.addItem("صعودی", False)
        self._sort_order_combo.addItem("نزولی", True)
        self._sort_order_combo.setMinimumWidth(90)
        order_label.setBuddy(self._sort_order_combo)
        toolbar.addSpacing(4)
        toolbar.addWidget(order_label)
        toolbar.addWidget(self._sort_order_combo)

        self._search.textChanged.connect(self._on_search_changed)
        self._source_combo.currentIndexChanged.connect(self._on_source_changed)
        self._sort_key_combo.currentIndexChanged.connect(self._on_sort_controls_changed)
        self._sort_order_combo.currentIndexChanged.connect(self._on_sort_controls_changed)
        return toolbar

    def _build_table_and_details(self) -> QSplitter:
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)

        self._model = PackageTableModel(self)
        self._proxy = InventoryFilterProxy(self)
        self._proxy.setSourceModel(self._model)

        # Table / empty-state stack
        self._table_stack = QStackedWidget()
        self._table = QTableView()
        self._table.setObjectName("packageTable")
        self._table.setAccessibleName("فهرست نرم‌افزارهای نصب‌شده")
        self._table.setAccessibleDescription(
            "برای مشاهدهٔ جزئیات و حذف، یک ردیف را انتخاب کنید. ستون‌ها با کلیک قابل مرتب‌سازی هستند."
        )
        self._table.setModel(self._proxy)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._table.setCornerButtonEnabled(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(40)
        self._table.verticalHeader().setMinimumSectionSize(34)
        header = self._table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSortIndicatorShown(True)
        header.setSectionsClickable(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 140), (2, 270), (3, 235)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            header.resizeSection(column, width)
        header.setMinimumSectionSize(90)
        header.sortIndicatorChanged.connect(self._on_header_sort_changed)
        self._table.setSortingEnabled(True)
        self._table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._table_stack.addWidget(self._table)

        empty_page = QWidget()
        empty_page.setObjectName("transparentPane")
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.setContentsMargins(24, 24, 24, 24)
        empty_layout.addStretch(1)
        self._empty_title = _plain("نتیجه‌ای یافت نشد.", "sectionTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title.setStyleSheet("font-size: 13pt; font-weight: 700;")
        empty_layout.addWidget(self._empty_title)
        self._empty_desc = _plain(
            "عبارت جست‌وجو یا فیلتر منبع را تغییر دهید.", "secondaryLabel", wrap=True
        )
        self._empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self._empty_desc)
        self._clear_filters_btn = QPushButton("پاک‌کردن جست‌وجو و فیلترها")
        self._clear_filters_btn.setAutoDefault(False)
        self._clear_filters_btn.clicked.connect(self._clear_filters)
        empty_layout.addSpacing(4)
        empty_layout.addWidget(self._clear_filters_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        self._empty_page = empty_page
        self._table_stack.addWidget(empty_page)
        splitter.addWidget(self._table_stack)

        splitter.addWidget(self._build_details_card())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([430, 280])
        return splitter

    def _build_details_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumHeight(170)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.setSpacing(8)
        self._detail_title = _plain("برنامه‌ای انتخاب نشده است", "detailTitle", wrap=True)
        header.addWidget(self._detail_title, 1)
        self._detail_badge = QLabel("")
        self._detail_badge.setTextFormat(Qt.TextFormat.PlainText)
        self._detail_badge.setObjectName("badgeInfo")
        self._detail_badge.setVisible(False)
        header.addWidget(self._detail_badge, 0, Qt.AlignmentFlag.AlignTop)
        self._remove_btn = QPushButton("حذف برنامه…")
        self._remove_btn.setObjectName("removeButton")
        self._remove_btn.setStyleSheet("")
        self._remove_btn.setEnabled(False)
        self._remove_btn.setAutoDefault(False)
        self._remove_btn.setAccessibleName("حذف برنامهٔ انتخاب‌شده")
        self._remove_btn.clicked.connect(self._on_remove_clicked)
        header.addWidget(self._remove_btn, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setObjectName("detailsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("detailsBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(4)
        body_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._detail_exact = _plain("", "secondaryLabel", wrap=True)
        self._detail_exact.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(self._detail_exact)
        self._detail_meta = _plain("", "detailMeta", wrap=True)
        self._detail_meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(self._detail_meta)
        self._detail_summary = _plain("", "detailSummary", wrap=True)
        self._detail_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(self._detail_summary)
        self._detail_extra = _plain("", "detailExtra", wrap=True)
        self._detail_extra.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(self._detail_extra)
        self._detail_command_label = _plain("دستور حذف (پس از تأیید):", "fieldLabel")
        self._detail_command_label.setVisible(False)
        body_layout.addWidget(self._detail_command_label)
        self._detail_command = QLabel()
        self._detail_command.setObjectName("codeLabel")
        self._detail_command.setTextFormat(Qt.TextFormat.PlainText)
        self._detail_command.setWordWrap(True)
        self._detail_command.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._detail_command.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._detail_command.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self._detail_command.setAccessibleName("دستور حذف پس از تأیید")
        self._detail_command.setVisible(False)
        body_layout.addWidget(self._detail_command)
        self._detail_note = _plain("", "warnNote", wrap=True)
        self._detail_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body_layout.addWidget(self._detail_note)
        body_layout.addStretch(1)
        scroll.setWidget(body)
        self._details_scroll = scroll
        layout.addWidget(scroll, 1)
        self._render_details(None, None)
        return card

    def _connect_shortcuts(self) -> None:
        focus_search = QShortcut(QKeySequence("Ctrl+F"), self)
        focus_search.setContext(Qt.ShortcutContext.WindowShortcut)
        focus_search.activated.connect(self._focus_search)
        refresh = QShortcut(QKeySequence("F5"), self)
        refresh.setContext(Qt.ShortcutContext.WindowShortcut)
        refresh.activated.connect(self._start_scan)

    # ------------------------------------------------------------------ scan
    def _focus_search(self) -> None:
        if self._stack.currentWidget() is self._content_page and not self._busy:
            self._search.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self._search.selectAll()

    def _start_scan(self) -> None:
        if self._busy:
            return
        self._busy = True
        if not self._has_loaded or self._scan is None:
            self._stack.setCurrentWidget(self._loading_page)
            self._loading_title.setText("در حال شناسایی سیستم…")
            self._loading_desc.setText(
                "توزیع لینوکس، مدیرهای بستهٔ موجود و برنامه‌های نصب‌شده بررسی می‌شوند. "
                "این کار ممکن است چند لحظه طول بکشد."
            )
            self._loading_bar.setVisible(True)
            self._retry_btn.setVisible(False)
        else:
            self._busy_bar.setVisible(True)
            self._status_label.setText("در حال بازخوانی فهرست برنامه‌ها…")
        self._set_controls_enabled(False)

        thread = ScanThread(self.service, self)
        thread.succeeded.connect(self._on_scan_succeeded)
        thread.failed.connect(self._on_scan_failed)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda t=thread: self._on_scan_thread_finished(t))
        self._scan_thread = thread
        thread.start()

    def _on_scan_thread_finished(self, thread: ScanThread) -> None:
        if self._scan_thread is thread:
            self._scan_thread = None

    def _on_scan_succeeded(self, result: ScanResult) -> None:
        self._scan = result
        self._has_loaded = True
        self._busy = False
        self._busy_bar.setVisible(False)
        self._stack.setCurrentWidget(self._content_page)
        self._set_controls_enabled(True)

        previous_uid = ""
        current = self._current_package()
        if current is not None:
            previous_uid = current.uid
        previous_source = self._proxy.source_filter()

        self._model.set_packages(result.packages)
        self._rebuild_source_combo(previous_source)
        self._update_scan_summary(result)
        self._update_empty_state()
        self._select_after_scan(previous_uid)
        self._status_label.setText("فهرست برنامه‌ها بازخوانی شد.")
        self._last_scan_label.setText(f"آخرین بازخوانی: {time_label(result.scanned_at)}")
        self._last_scan_label.setMinimumWidth(self._last_scan_label.sizeHint().width() + 4)
        self._sources_btn.setText(
            f"منابع و گزارش ({fa_digits(len(result.issues))})" if result.issues else "منابع و گزارش"
        )
        self._on_selection_changed()

    def _on_scan_failed(self, message: str) -> None:
        self._busy = False
        self._busy_bar.setVisible(False)
        self._set_controls_enabled(True)
        clean_message = clean_text(message, 500) or "خطای ناشناخته"
        if not self._has_loaded:
            self._loading_title.setText("خواندن فهرست ناموفق بود")
            self._loading_desc.setText(
                f"خطا: {clean_message}\nبرای تلاش دوباره روی دکمهٔ «تلاش دوباره» کلیک کنید."
            )
            self._loading_bar.setVisible(False)
            self._retry_btn.setVisible(True)
            self._retry_btn.setFocus()
        else:
            self._status_label.setText("بازخوانی فهرست ناموفق بود.")
            show_message(
                self,
                "بازخوانی ناموفق بود",
                f"خواندن فهرست برنامه‌ها با خطا متوقف شد:\n{clean_message}",
                icon=QStyle.StandardPixmap.SP_MessageBoxCritical,
            )

    def _rebuild_source_combo(self, previous_source: str) -> None:
        counts = self._scan.counts_by_manager() if self._scan else {}
        statuses = self._scan.managers if self._scan else ()
        blocker = QSignalBlocker(self._source_combo)
        self._source_combo.clear()
        total = len(self._scan.packages) if self._scan else 0
        self._source_combo.addItem(f"همهٔ منابع ({fa_digits(total)})", "all")
        for status in statuses:
            if status.state == "unavailable" and counts.get(status.id, 0) == 0:
                continue
            label = f"{status.display_name} ({fa_digits(counts.get(status.id, 0))})"
            self._source_combo.addItem(label, status.id)
        target_index = self._source_combo.findData(previous_source)
        if target_index < 0:
            target_index = 0
        self._source_combo.setCurrentIndex(target_index)
        del blocker
        self._proxy.set_source(self._source_combo.currentData())

    def _update_scan_summary(self, result: ScanResult) -> None:
        removable = sum(1 for pkg in result.packages if pkg.removable)
        blocked = len(result.packages) - removable
        active = sum(1 for status in result.managers if status.available)
        self._distro_chip.setText(f"{result.distro.pretty_name}  •  {result.distro.family_label}")
        summary = f"{fa_digits(len(result.packages))} برنامه  •  {fa_digits(removable)} قابل حذف"
        if blocked:
            summary += f"  •  {fa_digits(blocked)} بدون امکان حذف"
        summary += f"  •  {fa_digits(active)} منبع فعال"
        self._summary_chip.setText(summary)
        if result.issues:
            self._banner_label.setText(
                f"{fa_digits(len(result.issues))} خطا یا هشدار در شناسایی گزارش شد؛ "
                "ممکن است برخی منابع کامل فهرست نشده باشند."
            )
            self._banner.setVisible(True)
        else:
            self._banner.setVisible(False)

    def _select_after_scan(self, previous_uid: str) -> None:
        proxy_row = -1
        if previous_uid:
            for source_row, package in enumerate(self._model.packages()):
                if package.uid == previous_uid:
                    source_index = self._model.index(source_row, 0)
                    proxy_index = self._proxy.mapFromSource(source_index)
                    if proxy_index.isValid():
                        proxy_row = proxy_index.row()
                    break
        if proxy_row < 0 and self._proxy.rowCount() > 0:
            proxy_row = 0
        if proxy_row >= 0:
            self._select_proxy_row(proxy_row)

    def _select_proxy_row(self, row: int) -> None:
        index = self._proxy.index(row, 0)
        if not index.isValid():
            return
        selection_model = self._table.selectionModel()
        if selection_model is None:
            return
        selection_model.setCurrentIndex(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        self._table.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        self._on_selection_changed()

    # --------------------------------------------------------------- filtering
    def _on_search_changed(self, text: str) -> None:
        self._proxy.set_query(text)
        self._after_filter_changed()

    def _on_source_changed(self) -> None:
        self._proxy.set_source(self._source_combo.currentData())
        self._after_filter_changed()

    def _after_filter_changed(self) -> None:
        self._update_empty_state()
        if self._proxy.rowCount() > 0:
            # Filtering can hide the previously selected row; always select the first
            # visible match so the detail pane never describes a hidden package.
            self._select_proxy_row(0)
        else:
            self._table.clearSelection()
            self._on_selection_changed()

    def _clear_filters(self) -> None:
        self._search.clear()
        all_index = self._source_combo.findData("all")
        if all_index >= 0:
            self._source_combo.setCurrentIndex(all_index)
        self._search.setFocus()

    def _update_empty_state(self) -> None:
        if self._proxy.rowCount() > 0:
            self._table_stack.setCurrentWidget(self._table)
            return
        self._table_stack.setCurrentWidget(self._empty_page)
        total = len(self._model.packages())
        if total == 0:
            self._empty_title.setText("هیچ برنامهٔ نصب‌شده‌ای شناسایی نشد.")
            self._empty_desc.setText(
                "منبع فعالی برنامه‌ای برنگرداند. برای جزئیات، «منابع و گزارش» را ببینید."
            )
            self._clear_filters_btn.setVisible(False)
        else:
            self._empty_title.setText("نتیجه‌ای یافت نشد.")
            self._empty_desc.setText("عبارت جست‌وجو یا فیلتر منبع را تغییر دهید.")
            self._clear_filters_btn.setVisible(True)

    # ----------------------------------------------------------------- sorting
    def _apply_sort_from_controls(self) -> None:
        if self._syncing_sort:
            return
        column = int(self._sort_key_combo.currentData())
        descending = bool(self._sort_order_combo.currentData())
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self._syncing_sort = True
        self._table.horizontalHeader().setSortIndicator(column, order)
        self._syncing_sort = False
        self._proxy.sort(column, order)

    def _on_sort_controls_changed(self) -> None:
        self._apply_sort_from_controls()

    def _on_header_sort_changed(self, column: int, order: Qt.SortOrder) -> None:
        if self._syncing_sort:
            return
        key_index = self._sort_key_combo.findData(column)
        if key_index < 0:
            return
        descending = order == Qt.SortOrder.DescendingOrder
        order_index = self._sort_order_combo.findData(descending)
        self._syncing_sort = True
        if key_index >= 0:
            self._sort_key_combo.setCurrentIndex(key_index)
        if order_index >= 0:
            self._sort_order_combo.setCurrentIndex(order_index)
        self._syncing_sort = False

    # ---------------------------------------------------------------- details
    def _current_package(self) -> Package | None:
        selection_model = self._table.selectionModel()
        if selection_model is None:
            return None
        rows = selection_model.selectedRows()
        if not rows:
            return None
        proxy_index = rows[0]
        source_index = self._proxy.mapToSource(proxy_index)
        if not source_index.isValid():
            return None
        return self._model.package_at(source_index.row())

    def _on_selection_changed(self, *_args) -> None:
        package = self._current_package()
        self._render_details(package, None)

    def _plan_for(self, package: Package) -> tuple[RemovalPlan | None, str]:
        if not package.removable:
            return None, package.unavailable_reason or "این مورد قابل حذف نیست."
        try:
            plan = self.service.prepare_removal(package)
        except Exception as exc:
            return None, f"آماده‌سازی حذف ناموفق بود: {clean_text(exc, 200)}"
        if plan.blocked_reason:
            return None, plan.blocked_reason
        return plan, ""

    def _set_badge(self, text: str, object_name: str) -> None:
        self._detail_badge.setObjectName(object_name)
        self._detail_badge.setText(text)
        _repolish(self._detail_badge)

    def _render_details(self, package: Package | None, _plan: RemovalPlan | None = None) -> None:
        self._selected_plan = None
        if package is None:
            self._detail_title.setText("برنامه‌ای انتخاب نشده است")
            self._detail_badge.setVisible(False)
            self._detail_exact.setVisible(False)
            self._detail_meta.setText(
                "برای مشاهدهٔ جزئیات و امکان حذف، یک ردیف از فهرست را انتخاب کنید."
            )
            self._detail_summary.setVisible(False)
            self._detail_extra.setVisible(False)
            self._detail_command_label.setVisible(False)
            self._detail_command.setText("")
            self._detail_command.setVisible(False)
            self._detail_note.setVisible(False)
            self._remove_btn.setEnabled(False)
            self._remove_btn.setToolTip("ابتدا یک برنامه را از فهرست انتخاب کنید.")
            self._details_scroll.verticalScrollBar().setValue(0)
            return

        plan, blocked_reason = self._plan_for(package)
        self._selected_plan = plan
        title = package.title if package.title else package.name
        self._detail_title.setText(title)
        self._detail_exact.setText(f"نام دقیق: {package.name}")
        self._detail_exact.setVisible(True)
        # Isolate Latin identifiers so RTL bidi reordering cannot scramble versions.
        lri, pdi = "\u2066", "\u2069"
        self._detail_meta.setText(
            f"نسخه: {lri}{package.version}{pdi}  •  منبع نصب: {lri}{package.source_label}{pdi}  •  "
            f"روش حذف: {lri}{package.remove_method}{pdi}"
        )
        if package.summary:
            self._detail_summary.setText(package.summary)
            self._detail_summary.setVisible(True)
        else:
            self._detail_summary.setVisible(False)
        if package.details:
            self._detail_extra.setText(
                "  •  ".join(f"{key}: {value}" for key, value in package.details)
            )
            self._detail_extra.setVisible(True)
        else:
            self._detail_extra.setVisible(False)

        if plan is not None:
            self._set_badge("قابل حذف", "badgeOk")
            self._detail_badge.setVisible(True)
            self._detail_note.setVisible(False)
            self._detail_command.setText(plan.display_command)
            self._detail_command.setToolTip(plan.display_command)
            self._detail_command_label.setVisible(True)
            self._detail_command.setVisible(True)
            self._remove_btn.setEnabled(not self._busy)
            self._remove_btn.setToolTip(
                f"حذف «{package.title}» با روش رسمی {package.remove_method} (نیاز به تأیید صریح)"
            )
        else:
            self._set_badge("حذف ممکن نیست", "badgeWarn")
            self._detail_badge.setVisible(True)
            self._detail_command_label.setVisible(False)
            self._detail_command.setVisible(False)
            self._detail_note.setText(blocked_reason)
            self._detail_note.setVisible(bool(blocked_reason))
            self._remove_btn.setEnabled(False)
            self._remove_btn.setToolTip(blocked_reason or "این مورد قابل حذف نیست.")
        self._details_scroll.verticalScrollBar().setValue(0)

    def _set_controls_enabled(self, enabled: bool) -> None:
        self._refresh_btn.setEnabled(enabled)
        self._sources_btn.setEnabled(enabled and self._scan is not None)
        self._search.setEnabled(enabled)
        self._source_combo.setEnabled(enabled)
        self._sort_key_combo.setEnabled(enabled)
        self._sort_order_combo.setEnabled(enabled)
        self._table.setEnabled(enabled)
        if not enabled:
            self._remove_btn.setEnabled(False)
        elif self._stack.currentWidget() is self._content_page:
            package = self._current_package()
            plan, _ = self._plan_for(package) if package is not None else (None, "")
            self._selected_plan = plan
            self._remove_btn.setEnabled(plan is not None and not self._busy)

    # ----------------------------------------------------------------- removal
    def _on_remove_clicked(self) -> None:
        if self._busy:
            return
        package = self._current_package()
        if package is None:
            return
        try:
            plan = self.service.prepare_removal(package)
        except Exception as exc:
            show_message(
                self,
                "حذف ممکن نیست",
                f"آماده‌سازی حذف ناموفق بود: {clean_text(exc, 300)}",
                icon=QStyle.StandardPixmap.SP_MessageBoxCritical,
            )
            return
        if not plan.executable:
            show_message(self, "حذف ممکن نیست", plan.blocked_reason)
            self._render_details(package)
            return
        dialog = ConfirmRemovalDialog(plan, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        # Rebuild the plan inside the worker; the UI never supplies raw argv.
        self._start_removal(plan)

    def _start_removal(self, plan: RemovalPlan) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_controls_enabled(False)
        self._busy_bar.setVisible(True)
        self._status_label.setText(f"در حال حذف «{plan.package.name}»…")

        progress = RemovalProgressDialog(plan, self)
        thread = RemovalThread(self.service, plan, self)
        thread.output.connect(progress.append_output)
        thread.completed.connect(lambda outcome, p=progress: self._on_removal_completed(outcome, p))
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda t=thread: self._on_removal_thread_finished(t))
        self._progress_dialog = progress
        self._removal_thread = thread
        progress.show()
        thread.start()

    def _on_removal_thread_finished(self, thread: RemovalThread) -> None:
        if self._removal_thread is thread:
            self._removal_thread = None

    def _on_removal_completed(
        self, outcome: RemovalOutcome, progress: RemovalProgressDialog
    ) -> None:
        if self._progress_dialog is progress:
            self._progress_dialog = None
        progress.finish()
        self._busy_bar.setVisible(False)
        self._busy = False
        self._set_controls_enabled(True)
        self._status_label.setText("حذف انجام شد." if outcome.success else "حذف ناموفق بود.")
        dialog = ResultDialog(outcome, self)
        dialog.exec()
        # Refresh either way: a failed command may still have changed some packages.
        self._start_scan()

    def _show_sources(self) -> None:
        if self._scan is None:
            return
        dialog = SourcesDialog(self._scan, self)
        dialog.exec()

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:  # noqa: N802
        if self._busy or (self._removal_thread is not None and self._removal_thread.isRunning()):
            event.ignore()
            self._status_label.setText("عملیاتی در حال اجراست؛ لطفاً تا پایان آن صبر کنید.")
            return
        if self._scan_thread is not None and self._scan_thread.isRunning():
            event.ignore()
            self._status_label.setText("خواندن فهرست در حال انجام است؛ لطفاً چند لحظه صبر کنید.")
            return
        super().closeEvent(event)
