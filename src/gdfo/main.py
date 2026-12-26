"""Application entry point for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import argparse
import atexit
import ctypes
from datetime import datetime, timezone
import json
import os
import platform
import signal
import sys
import time
from pathlib import Path
from typing import Any

from gdfo.core.config import AppConfig
from gdfo.core.logging_setup import setup_logging
from gdfo.core.paths import get_persistent_data_dir, get_resource_path, is_frozen
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.session_manager import SessionManager

_INSTANCE_MUTEX_HANDLE: Any = None
_INSTANCE_LOCK_PATH: Path | None = None
_ERROR_ALREADY_EXISTS = 183
_SINGLE_INSTANCE_MUTEX_NAME = "Local\\GDFO_SINGLE_INSTANCE"
_LOCK_EXPIRY_SECONDS = 24 * 3600
_LOCK_RETRY_ATTEMPTS = 5
_LOCK_RETRY_SLEEP_SECONDS = 0.2


def _pid_is_alive(pid: int) -> bool:
    """Return True if a process with the given PID appears to be alive."""
    if pid <= 0:
        return False
    try:
        import psutil

        return bool(psutil.Process(pid).is_running())
    except Exception:
        if sys.platform == "win32":
            try:
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                handle = kernel32.OpenProcess(0x1000 | 0x00100000, False, pid)
                if handle:
                    kernel32.CloseHandle(handle)
                    return True
                return False
            except Exception:
                return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _is_gdfo_pid_alive(pid: int) -> bool:
    """Return True only if pid is running AND belongs to GDFO (or Python in dev mode)."""
    if pid <= 0:
        return False
    try:
        import psutil

        try:
            proc = psutil.Process(pid)
            if not proc.is_running():
                return False
            pname = (proc.name() or "").lower()
        except psutil.NoSuchProcess:
            return False
        except psutil.AccessDenied:
            return _pid_is_alive(pid)
        expected = ("gdfo",) if is_frozen() else ("gdfo", "python")
        return any(tok in pname for tok in expected)
    except Exception:
        return _pid_is_alive(pid)


def _parse_lockfile(lock_path: Path) -> tuple[int | None, datetime | None]:
    """Parse JSON {'pid', 'timestamp_utc'} or legacy plain-int lockfile."""
    raw = lock_path.read_text(encoding="utf-8").strip()
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            pid_val = int(data["pid"]) if data.get("pid") is not None else None
            ts_val = None
            ts_raw = data.get("timestamp_utc")
            if isinstance(ts_raw, str) and ts_raw:
                ts_val = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                if ts_val.tzinfo is None:
                    ts_val = ts_val.replace(tzinfo=timezone.utc)
            return pid_val, ts_val
    except (ValueError, KeyError, TypeError):
        pass
    try:
        return int(raw), None
    except ValueError:
        return None, None


def _write_lockfile(lock_path: Path) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": os.getpid(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    lock_path.write_text(json.dumps(payload), encoding="utf-8")


def _refresh_pid_lockfile() -> None:
    """Refresh timestamp in the active PID lockfile (no-op if using mutex only)."""
    lp = _INSTANCE_LOCK_PATH
    if lp is None:
        return
    try:
        _write_lockfile(lp)
    except OSError:
        pass


def _release_pid_lockfile() -> None:
    """Remove the PID lockfile owned by this process on clean exit."""
    global _INSTANCE_LOCK_PATH
    lp = _INSTANCE_LOCK_PATH
    if lp is None:
        return
    try:
        if lp.exists():
            owner_pid, _ = _parse_lockfile(lp)
            if owner_pid is None or owner_pid == os.getpid():
                lp.unlink()
    except OSError:
        pass
    _INSTANCE_LOCK_PATH = None


def _acquire_pid_lockfile() -> bool:
    """Acquire or refresh a PID lockfile; overwrite stale/unrelated/expired entries."""
    global _INSTANCE_LOCK_PATH
    lock_path = get_persistent_data_dir() / "gdfo.lock"
    if lock_path.exists():
        try:
            existing_pid, existing_ts = _parse_lockfile(lock_path)
        except OSError:
            existing_pid, existing_ts = None, None
        is_expired = (
            existing_ts is not None
            and (datetime.now(timezone.utc) - existing_ts).total_seconds() > _LOCK_EXPIRY_SECONDS
        )
        if existing_pid is not None and existing_pid != os.getpid():
            alive = False
            for attempt in range(_LOCK_RETRY_ATTEMPTS):
                if not _is_gdfo_pid_alive(existing_pid):
                    alive = False
                    break
                alive = True
                if attempt + 1 < _LOCK_RETRY_ATTEMPTS:
                    time.sleep(_LOCK_RETRY_SLEEP_SECONDS)
            if alive and not is_expired:
                return False
            if alive and is_expired and _is_gdfo_pid_alive(existing_pid):
                return False
    try:
        _write_lockfile(lock_path)
        _INSTANCE_LOCK_PATH = lock_path
        atexit.register(_release_pid_lockfile)
    except OSError:
        # Inconclusive lock check: allow startup instead of silently blocking.
        return True
    return True


def _acquire_single_instance() -> bool:
    """Try Local Win32 mutex first; fall back to PID lockfile only if mutex creation fails."""
    global _INSTANCE_MUTEX_HANDLE
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
            err = ctypes.get_last_error()
            if err == _ERROR_ALREADY_EXISTS:
                if handle:
                    kernel32.CloseHandle(handle)
                return False
            if not handle:
                # Unexpected CreateMutexW failure: fall back to PID lockfile.
                return _acquire_pid_lockfile()
            _INSTANCE_MUTEX_HANDLE = handle
            return True
        except Exception:
            return _acquire_pid_lockfile()

    return _acquire_pid_lockfile()


def _set_windows_app_id() -> None:
    if sys.platform == "win32":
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


def _show_already_running_message() -> None:
    """Show a native Win32 info dialog without initializing Qt (stderr fallback elsewhere)."""
    msg = "GDFO is already running."
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, msg, "GDFO", 0x00000040)
            return
        except Exception:
            pass
    try:
        sys.stderr.write(f"{msg}\n")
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
        try:
            sys.stderr.write(f"GDFO Startup Error: {message}\n")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GDFO — Global Digital Forensics & Observation")
    parser.add_argument("--config", default=None, help="Path to config JSON")
    parser.add_argument("--headless-check", action="store_true", help="Initialize DB/recovery and exit")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    args = parser.parse_args(argv)

    if sys.platform == "win32":
        _set_windows_app_id()
    if not args.headless_check and not _acquire_single_instance():
        _show_already_running_message()
        return 1

    logger = None
    db: ForensicsDatabase | None = None
    try:
        config = AppConfig.load(args.config)
        logger = setup_logging(config.log_dir)
        if sys.platform.startswith("linux"):
            from gdfo.core.platform_caps import get_platform_capabilities

            get_platform_capabilities()
        db = ForensicsDatabase(config.database_path)

        if config.retention_days > 0:
            purged = db.cleanup_older_than(config.retention_days)
            if purged:
                logger.info("Retention cleanup removed %d old row(s) (>%d days).", purged, config.retention_days)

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
        _release_pid_lockfile()


if __name__ == "__main__":
    raise SystemExit(main())
