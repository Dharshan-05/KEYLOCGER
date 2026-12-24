"""Application entry point for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import argparse
import ctypes
import platform
import signal
import sys

from gdfo.core.config import AppConfig
from gdfo.core.logging_setup import setup_logging
from gdfo.core.paths import get_resource_path
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.session_manager import SessionManager


def _set_windows_app_id() -> None:
    if platform.system().lower() == "windows":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GDFO.DigitalForensics.App.0.2")
        except Exception:
            pass


def _configure_hidpi() -> None:
    """Enable fractional HiDPI scaling before creating QApplication."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass


def _show_startup_error_dialog(message: str) -> None:
    """Display a user-friendly startup error dialog even if initialization failed early."""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        _configure_hidpi()
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "GDFO Startup Error", message)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GDFO — Global Digital Forensics & Observation")
    parser.add_argument("--config", default=None, help="Path to config JSON")
    parser.add_argument("--headless-check", action="store_true", help="Initialize DB/recovery and exit")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    args = parser.parse_args(argv)

    _set_windows_app_id()
    logger = None
    db: ForensicsDatabase | None = None
    try:
        config = AppConfig.load(args.config)
        logger = setup_logging(config.log_dir)
        db = ForensicsDatabase(config.database_path)

        # Crash recovery on startup
        session_mgr = SessionManager(db)
        recovered = session_mgr.recover_interrupted_sessions()
        if recovered:
            logger.warning("Recovered %d interrupted session(s): %s", len(recovered), recovered)

        if args.headless_check:
            logger.info("Headless check passed. DB=%s", config.database_path)
            return 0

        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from gdfo.ui.main_window import ForensicsMainWindow

        _configure_hidpi()
        app = QApplication(sys.argv)
        icon_path = get_resource_path("assets/gdfo.ico")
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))

        window = ForensicsMainWindow(config, db)
        signal.signal(signal.SIGINT, lambda *_args: window._quit_application())
        if not args.minimized:
            window.show()
        else:
            window.hide()
        return app.exec()
    except Exception as exc:
        if logger is not None:
            logger.exception("Fatal startup error: %s", exc)
        else:
            sys.stderr.write(f"Fatal startup error: {exc}\n")
        if not args.headless_check:
            _show_startup_error_dialog(
                f"Failed to start GDFO — Global Digital Forensics & Observation:\n\n{exc}"
            )
        return 1
    finally:
        if db is not None:
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
