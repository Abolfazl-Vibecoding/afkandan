"""Qt table model and filter/sort proxy for the inventory."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor

from ..core.models import Package
from .formatting import (
    natural_key,
    normalize_search,
    package_haystack,
    version_key,
)


class PackageTableModel(QAbstractTableModel):
    HEADERS = ("نام برنامه", "نسخه", "منبع نصب", "روش حذف")
    COLUMN_NAME = 0
    COLUMN_VERSION = 1
    COLUMN_SOURCE = 2
    COLUMN_METHOD = 3

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._packages: list[Package] = []

    def set_packages(self, packages) -> None:
        self.beginResetModel()
        self._packages = list(packages)
        self.endResetModel()

    def packages(self) -> list[Package]:
        return list(self._packages)

    def package_at(self, row: int) -> Package | None:
        if 0 <= row < len(self._packages):
            return self._packages[row]
        return None

    def row_for_uid(self, uid: str) -> int:
        for row, package in enumerate(self._packages):
            if package.uid == uid:
                return row
        return -1

    def rowCount(  # noqa: N802
        self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._packages)

    def columnCount(  # noqa: N802
        self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> int:
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if not index.isValid():
            return None
        package = self.package_at(index.row())
        if package is None:
            return None
        column = index.column()

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if column == self.COLUMN_NAME:
                return package.display_name
            if column == self.COLUMN_VERSION:
                return package.version
            if column == self.COLUMN_SOURCE:
                return package.source_label
            if column == self.COLUMN_METHOD:
                return package.remove_method
            return None

        if role == Qt.ItemDataRole.ToolTipRole:
            if column == self.COLUMN_NAME:
                lines = [package.title]
                if package.summary:
                    lines.append(package.summary)
                if package.removable:
                    lines.append(f"نسخه: {package.version} • {package.source_label}")
                else:
                    lines.append(package.unavailable_reason or "قابل حذف نیست.")
                return "\n".join(line for line in lines if line)
            if column == self.COLUMN_VERSION:
                return f"نسخه: {package.version}"
            if column == self.COLUMN_SOURCE:
                return f"منبع نصب: {package.source_label}"
            if column == self.COLUMN_METHOD:
                if package.removable:
                    return f"روش حذف: {package.remove_method}\nبرای دیدن دستور دقیق، برنامه را انتخاب کنید."
                return package.unavailable_reason or "این مورد قابل حذف نیست."
            return None

        if role == Qt.ItemDataRole.ForegroundRole and column == self.COLUMN_METHOD:
            return QColor("#166534") if package.removable else QColor("#92400E")

        if role == Qt.ItemDataRole.AccessibleTextRole:
            return (
                f"نام برنامه: {package.display_name}؛ نسخه: {package.version}؛ "
                f"منبع نصب: {package.source_label}؛ روش حذف: {package.remove_method}"
            )

        if role == Qt.ItemDataRole.UserRole:
            return package.uid
        return None

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
            if orientation == Qt.Orientation.Vertical:
                return str(section + 1)
        if role == Qt.ItemDataRole.TextAlignmentRole and orientation == Qt.Orientation.Horizontal:
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.AccessibleTextRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < len(self.HEADERS):
                return f"ستون {self.HEADERS[section]}"
        return None


class InventoryFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tokens: tuple[str, ...] = ()
        self._source = "all"
        self.setDynamicSortFilter(True)
        self.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def _invalidate_filter(self) -> None:
        # Qt 6.10 deprecates invalidateFilter(); older PySide6 releases lack the
        # newer row-only replacement, so pick whichever exists at runtime.
        rows_filter = getattr(self, "invalidateRowsFilter", None)
        if callable(rows_filter):
            rows_filter()
        else:
            self.invalidateFilter()

    def set_query(self, text: str) -> None:
        normalized = normalize_search(text)
        self._tokens = tuple(normalized.split())
        self._invalidate_filter()

    def set_source(self, source_id: str | None) -> None:
        self._source = source_id or "all"
        self._invalidate_filter()

    def source_filter(self) -> str:
        return self._source

    def query_tokens(self) -> tuple[str, ...]:
        return self._tokens

    def filterAcceptsRow(  # noqa: N802
        self,
        source_row: int,
        source_parent: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        if not isinstance(model, PackageTableModel):
            return False
        package = model.package_at(source_row)
        if package is None:
            return False
        if self._source != "all" and package.manager != self._source:
            return False
        if not self._tokens:
            return True
        haystack = package_haystack(package)
        return all(token in haystack for token in self._tokens)

    def lessThan(  # noqa: N802
        self,
        left: QModelIndex | QPersistentModelIndex,
        right: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        model = self.sourceModel()
        if not isinstance(model, PackageTableModel):
            return False
        a = model.package_at(left.row())
        b = model.package_at(right.row())
        if a is None or b is None:
            return False
        column = left.column()
        ak: Any
        bk: Any
        if column == PackageTableModel.COLUMN_NAME:
            ak = (natural_key(f"{a.title} {a.name}"), a.name)
            bk = (natural_key(f"{b.title} {b.name}"), b.name)
        elif column == PackageTableModel.COLUMN_VERSION:
            ak = (version_key(a.version), natural_key(a.title), a.name)
            bk = (version_key(b.version), natural_key(b.title), b.name)
        elif column == PackageTableModel.COLUMN_SOURCE:
            ak = (natural_key(a.source_label), natural_key(a.title), a.name)
            bk = (natural_key(b.source_label), natural_key(b.title), b.name)
        else:
            ak = (
                0 if a.removable else 1,
                normalize_search(a.remove_method),
                natural_key(a.title),
                a.name,
            )
            bk = (
                0 if b.removable else 1,
                normalize_search(b.remove_method),
                natural_key(b.title),
                b.name,
            )
        return ak < bk
