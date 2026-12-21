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
    """Return the persistent user data root outside any temporary _MEIPASS directory."""
    if is_frozen():
        base = os.environ.get("LOCALAPPDATA")
        root = (Path(base) if base else (Path.home() / "AppData" / "Local")) / "GDFO"
        root.mkdir(parents=True, exist_ok=True)
        return root
    return Path(".")


def get_executable_path() -> Path:
    """Return the current GDFO executable path (or Python interpreter in dev)."""
    return Path(sys.executable).resolve()
