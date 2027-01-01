"""Application entry point: GUI by default, ``--diagnose`` for a JSON scan report."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from . import APP_NAME, APP_NAME_FA, __version__
from .core.service import InventoryService


def _diagnose() -> int:
    scan = InventoryService().scan()
    removable = sum(1 for pkg in scan.packages if pkg.removable)
    blocked = [pkg for pkg in scan.packages if not pkg.removable]
    payload = {
        "app": APP_NAME,
        "version": __version__,
        "distro": {
            **asdict(scan.distro),
            "family_label": scan.distro.family_label,
        },
        "scanned_at": scan.scanned_at.isoformat(timespec="seconds")
        if hasattr(scan.scanned_at, "isoformat")
        else str(scan.scanned_at),
        "managers": [asdict(status) for status in scan.managers],
        "package_counts": scan.counts_by_manager(),
        "total_packages": len(scan.packages),
        "removable_packages": removable,
        "not_removable": [
            {
                "manager": pkg.manager,
                "name": pkg.name,
                "source": pkg.source_label,
                "reason": pkg.unavailable_reason,
            }
            for pkg in blocked
        ],
        "issues": [asdict(issue) for issue in scan.issues],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="afkandan",
        description=(
            f"{APP_NAME_FA} ({APP_NAME}) — شناسایی برنامه‌های نصب‌شده در لینوکس و حذف آن‌ها "
            "فقط با ابزار رسمی هر مدیر بسته."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="بدون باز کردن پنجره، توزیع و منابع و خطاها را به‌صورت JSON گزارش کن (هیچ چیزی حذف نمی‌شود)",
    )
    args = parser.parse_args(argv)
    if args.diagnose:
        return _diagnose()

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:  # pragma: no cover - dependency hint
        print(
            "خطا: PySide6 نصب نیست. با دستور «pip install -e .» وابستگی‌ها را نصب کنید.\n"
            f"جزئیات: {exc}",
            file=sys.stderr,
        )
        return 1

    from .ui.main_window import MainWindow
    from .ui.theme import apply_theme

    qt_argv = [sys.argv[0], *(argv if argv is not None else sys.argv[1:])]
    app = QApplication(qt_argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName("افکندن")
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
