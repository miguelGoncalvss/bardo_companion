"""Application entry point for Bardo — Local AI Desktop Companion."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from config.settings import APP_VERSION, SettingsStore, get_default_data_dir, is_frozen, resolve_database_path
from core.backup import apply_pending_restore
from core.orchestrator import BardoOrchestrator
from interface.main_window import MainWindow
from interface.styles.theme import apply_appearance


def configure_logging() -> None:
    """Configure console and rotating file logging for Bardo."""
    log_dir = get_default_data_dir()
    log_file = log_dir / "bardo.log"

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    try:
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=1_500_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    except OSError as exc:
        root_logger.warning("Could not initialize log file at %s: %s", log_file, exc)


def main() -> int:
    """Launch the Bardo desktop companion."""
    configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting Bardo v%s%s", APP_VERSION, " (executable)" if is_frozen() else "")

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    # Theme and text size must be chosen before any widget exists.
    appearance = SettingsStore().load()
    apply_appearance(appearance.theme, appearance.ui_scale)
    app = QApplication(sys.argv)
    app.setApplicationName("Bardo")
    app.setApplicationVersion(APP_VERSION)
    font = QFont("Segoe UI")
    font.setPointSizeF(10 * appearance.ui_scale)
    app.setFont(font)

    # A restore chosen in Settings is applied now, before the database is opened.
    store = SettingsStore()
    db_path = resolve_database_path(store.load().database_path)
    if apply_pending_restore(get_default_data_dir(), db_path, store.path):
        logger.info("Backup restored into %s", db_path)

    orchestrator = BardoOrchestrator()
    window = MainWindow(orchestrator)
    window.show()
    if "--self-test" in sys.argv:
        # Packaging smoke test: start everything, then quit cleanly after a moment.
        QTimer.singleShot(2500, window.close)
        code = app.exec()
        logger.info("SELF-TEST OK (exit %s)", code)
        return code
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
