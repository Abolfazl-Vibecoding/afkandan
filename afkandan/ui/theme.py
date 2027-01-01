"""Qt styling and font setup (light, high-contrast, RTL-friendly)."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

STYLESHEET = r"""
QWidget {
    color: #0F172A;
}
QMainWindow, QDialog, QWidget#appRoot {
    background-color: #F4F6FA;
}
QWidget#transparentPane, QScrollArea#detailsScroll, QWidget#detailsBody {
    background: transparent;
}
QLabel {
    background: transparent;
}
QLabel#appTitle {
    font-size: 20pt;
    font-weight: 700;
    color: #0F172A;
}
QLabel#appSubtitle {
    font-size: 10pt;
    color: #475569;
}
QLabel#sectionTitle {
    font-size: 11pt;
    font-weight: 700;
    color: #0F172A;
}
QLabel#distroChip {
    background-color: #E0ECFF;
    color: #1E3A8A;
    border: 1px solid #BFDBFE;
    border-radius: 13px;
    padding: 5px 12px;
    font-weight: 600;
}
QLabel#statChip {
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 5px 11px;
}
QLabel#badgeOk {
    background-color: #DCFCE7;
    color: #166534;
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 600;
    font-size: 9pt;
}
QLabel#badgeWarn {
    background-color: #FEF3C7;
    color: #92400E;
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 600;
    font-size: 9pt;
}
QLabel#badgeInfo {
    background-color: #E0F2FE;
    color: #075985;
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 600;
    font-size: 9pt;
}
QLabel#mutedLabel {
    color: #64748B;
}
QLabel#secondaryLabel {
    color: #475569;
}
QLabel#detailTitle {
    font-size: 13pt;
    font-weight: 700;
    color: #0F172A;
}
QLabel#detailMeta {
    color: #334155;
}
QLabel#detailSummary {
    color: #475569;
}
QLabel#detailExtra {
    color: #64748B;
    font-size: 9.5pt;
}
QLabel#warnNote {
    color: #92400E;
}
QLabel#errorNote {
    color: #B91C1C;
}
QLabel#bannerText {
    color: #92400E;
}
QLabel#fieldLabel {
    color: #475569;
    font-weight: 600;
}
QFrame#card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}
QFrame#banner {
    background-color: #FFFBEB;
    border: 1px solid #FDE68A;
    border-radius: 10px;
}
QFrame#warnBox {
    background-color: #FFFBEB;
    border: 1px solid #FDE68A;
    border-radius: 9px;
}
QFrame#infoBox {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-radius: 9px;
}
QFrame#divider {
    background-color: #E2E8F0;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QPushButton {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}
QPushButton:pressed {
    background-color: #F1F5F9;
}
QPushButton:focus {
    border: 2px solid #2563EB;
    padding: 6px 13px;
}
QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton#primaryButton {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
}
QPushButton#primaryButton:hover {
    background-color: #1E40AF;
    border-color: #1E40AF;
}
QPushButton#primaryButton:pressed {
    background-color: #1E3A8A;
}
QPushButton#primaryButton:focus {
    border: 2px solid #93C5FD;
    padding: 6px 13px;
}
QPushButton#primaryButton:disabled {
    background-color: #E2E8F0;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton#dangerButton {
    background-color: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #B91C1C;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: #991B1B;
    border-color: #991B1B;
}
QPushButton#dangerButton:pressed {
    background-color: #7F1D1D;
}
QPushButton#dangerButton:focus {
    border: 2px solid #FCA5A5;
    padding: 6px 13px;
}
QPushButton#dangerButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton#linkButton {
    background: transparent;
    border: none;
    color: #1D4ED8;
    padding: 4px 6px;
    font-weight: 600;
}
QPushButton#linkButton:hover {
    background-color: #EFF6FF;
    border-radius: 6px;
}
QPushButton#linkButton:focus {
    border: 1px solid #2563EB;
    padding: 3px 5px;
}
QLineEdit, QComboBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 7px 10px;
    min-height: 20px;
    selection-background-color: #BFDBFE;
    selection-color: #0F172A;
}
QLineEdit:hover, QComboBox:hover {
    border-color: #94A3B8;
}
QLineEdit:focus, QComboBox:focus {
    border: 2px solid #2563EB;
    padding: 6px 9px;
}
QLineEdit:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
    outline: 0;
    padding: 4px;
}
QLineEdit#codeField {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 6px 9px;
    color: #0F172A;
    font-family: "DejaVu Sans Mono", "Liberation Mono", monospace;
    font-size: 9.5pt;
}
QLineEdit#codeField:focus {
    border: 1px solid #60A5FA;
    padding: 6px 9px;
}
QLabel#codeLabel {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 6px 9px;
    color: #0F172A;
    font-family: "DejaVu Sans Mono", "Liberation Mono", monospace;
    font-size: 9.5pt;
}
QLabel#codeLabel:focus {
    border: 1px solid #60A5FA;
}
QTableView {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    gridline-color: transparent;
    outline: 0;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
}
QTableView::item {
    padding: 6px 8px;
    border: none;
}
QTableView::item:hover {
    background-color: #F1F5F9;
}
QTableView::item:selected {
    background-color: #DBEAFE;
    color: #0F172A;
}
QTableView::item:selected:hover {
    background-color: #CFE0FB;
    color: #0F172A;
}
QTableView:focus {
    border: 1px solid #60A5FA;
}
QHeaderView::section {
    background-color: #F1F5F9;
    color: #334155;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    font-weight: 600;
}
QTableCornerButton::section {
    background-color: #F1F5F9;
    border: none;
}
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: #E2E8F0;
    outline: 0;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
}
QTableWidget::item {
    padding: 6px 8px;
}
QHeaderView::section:vertical {
    padding: 6px;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::handle:horizontal:hover {
    background: #94A3B8;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}
QProgressBar#busyBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 3px;
    max-height: 6px;
    min-height: 6px;
}
QProgressBar#busyBar::chunk {
    background-color: #2563EB;
    border-radius: 3px;
}
QProgressBar#loadingBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 4px;
    max-height: 8px;
    min-height: 8px;
}
QProgressBar#loadingBar::chunk {
    background-color: #2563EB;
    border-radius: 4px;
}
QPlainTextEdit#outputLog {
    background-color: #0B1220;
    color: #E2E8F0;
    border: 1px solid #1E293B;
    border-radius: 8px;
    padding: 8px;
    font-family: "DejaVu Sans Mono", "Liberation Mono", monospace;
    font-size: 9.5pt;
    selection-background-color: #334155;
    selection-color: #F8FAFC;
}
QPlainTextEdit#reportText {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: #BFDBFE;
    selection-color: #0F172A;
}
QCheckBox {
    spacing: 8px;
    color: #0F172A;
}
QSplitter::handle:vertical {
    height: 8px;
    background: transparent;
}
QSplitter::handle:vertical:hover {
    background: #E2E8F0;
    border-radius: 4px;
}
QToolTip {
    background-color: #0F172A;
    color: #F8FAFC;
    border: none;
    padding: 6px 8px;
}
"""


def pick_font_family() -> str:
    families = set(QFontDatabase.families())
    for candidate in ("Vazirmatn", "IRANSansX", "Noto Sans Arabic", "DejaVu Sans"):
        if candidate in families:
            return candidate
    default = QFont().defaultFamily()
    return default or "Sans Serif"


def apply_theme(app: QApplication) -> None:
    from PySide6.QtCore import Qt

    app.setStyle("Fusion")
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    app.setFont(QFont(pick_font_family(), 10))
    app.setStyleSheet(STYLESHEET)
