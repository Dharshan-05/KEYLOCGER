"""Frozen-executable-safe resource and persistent data path utilities."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """Return True when running from a packaged PyInstaller/Nuitka executable."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Return the read-only bundle directory (_MEIPASS when frozen, repo root in dev)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parents[3]


def get_resource_path(relative_path: str | Path) -> Path:
    """Resolve a bundled read-only asset or default config path."""
    rel = Path(relative_path)
    bundled = get_bundle_dir() / rel
    if bundled.exists():
        return bundled
    return rel.resolve()


def get_persistent_data_dir() -> Path:
    """Return the OS-appropriate persistent user data root outside any _MEIPASS directory."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else (Path.home() / "AppData" / "Local")) / "GDFO"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "GDFO"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    return (Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")) / "gdfo"


def get_config_dir() -> Path:
    """Return the OS-appropriate configuration directory without creating it."""
    if sys.platform == "win32":
        return get_persistent_data_dir() / "config"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "GDFO" / "config"
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg_config) if xdg_config else (Path.home() / ".config")) / "gdfo"


def get_log_dir() -> Path:
    """Return the OS-appropriate log directory without creating it."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "GDFO"
    return get_persistent_data_dir() / "logs"


def get_executable_path() -> Path:
    """Return the current GDFO executable path (or Python interpreter in dev)."""
    return Path(sys.executable).resolve()
