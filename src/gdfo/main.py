"""Application entry point for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import argparse
import ctypes
import platform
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GDFO — Global Digital Forensics & Observation")
    parser.add_argument("--config", default=None, help="Path to config JSON")
    parser.add_argument("--headless-check", action="store_true", help="Initialize DB/recovery and exit")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    args = parser.parse_args(argv)

    _set_windows_app_id()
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
        db.close()
        return 0

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox
    from gdfo.ui.main_window import ForensicsMainWindow

    app = QApplication(sys.argv)
    icon_path = get_resource_path("assets/gdfo.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    try:
        window = ForensicsMainWindow(config, db)
        if not args.minimized:
            window.show()
        else:
            window.hide()
        exit_code = app.exec()
    except Exception as exc:
        logger.exception("Fatal startup error: %s", exc)
        QMessageBox.critical(None, "GDFO Startup Error", f"Failed to start GDFO — Global Digital Forensics & Observation:\n{exc}")
        exit_code = 1
    finally:
        db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
