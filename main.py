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
    _record_crashes()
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
    unlock_database(db_path, store.load().encrypt_database)

    orchestrator = BardoOrchestrator()
    window = MainWindow(orchestrator, manage_model=True)
    window.show()
    if "--self-test" in sys.argv:
        # Packaging smoke test: start everything, then quit cleanly after a moment.
        QTimer.singleShot(2500, window.close)
        code = app.exec()
        logger.info("SELF-TEST OK (exit %s)", code)
        return code
    code = app.exec()
    lock_database(db_path, SettingsStore().load().encrypt_database)
    return code


def _record_crashes() -> None:
    """Native crashes leave no Python error: write where Bardo was to ``bardo-crash.log``."""
    import faulthandler
    from datetime import datetime

    try:
        path = get_default_data_dir() / "bardo-crash.log"
        crash_file = path.open("a", encoding="utf-8")  # must stay open while Bardo runs
        crash_file.write(f"--- Bardo {APP_VERSION} · {datetime.now():%Y-%m-%d %H:%M:%S}\n")
        crash_file.flush()
        faulthandler.enable(file=crash_file)
    except OSError as exc:
        logging.getLogger("bardo.main").warning("Crash recording is off: %s", exc)


_log = logging.getLogger("bardo.main")


def unlock_database(db_path, wanted: bool) -> None:
    """Decrypt the database for this session (when it was saved encrypted)."""
    from core import db_crypto

    if not db_crypto.encrypted_path(db_path).is_file():
        return
    try:
        if db_crypto.decrypt_database(db_path, db_crypto.load_or_create_key(get_default_data_dir())):
            _log.info("Database decrypted for this session")
    except Exception as exc:
        _log.error("Could not decrypt the database: %s", exc)


def lock_database(db_path, wanted: bool) -> None:
    """After Bardo closed: encrypt the database (or drop a stale encrypted copy)."""
    from core import db_crypto

    try:
        if wanted:
            db_crypto.encrypt_database(db_path, db_crypto.load_or_create_key(get_default_data_dir()))
            _log.info("Database encrypted")
        elif db_path.is_file() and db_crypto.encrypted_path(db_path).is_file():
            db_crypto.encrypted_path(db_path).unlink()  # encryption was turned off
    except Exception as exc:
        _log.error("Could not encrypt the database (it stays as it was): %s", exc)


if __name__ == "__main__":
    raise SystemExit(main())
