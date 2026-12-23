"""Reader and parser for external raw keylogger log files (e.g. Python-Keylogger log.txt)."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from gdfo.core.security import SecurityPrivacyManager

_PYNPUT_KEY_NAMES = (
    "media_play_pause|media_volume_mute|media_volume_down|media_volume_up|"
    "media_previous|media_next|print_screen|scroll_lock|caps_lock|num_lock|"
    "backspace|page_down|page_up|shift_l|shift_r|ctrl_l|ctrl_r|alt_gr|"
    "alt_l|alt_r|cmd_l|cmd_r|delete|insert|enter|space|shift|right|pause|"
    "ctrl|home|down|left|menu|cmd|alt|tab|esc|end|up|f(?:20|1[0-9]|[1-9])"
)
_SPECIAL_KEY_RE = re.compile(rf"Key\.(?:{_PYNPUT_KEY_NAMES}|[a-z0-9_]+?(?=Key\.|[^a-z0-9_]|$))")

# Bracket tokens written by the updated keypen.py
_CNTRL_TOKEN_RE = re.compile(r"\[cntrl\+([CVX])\]", re.IGNORECASE)
_FN_TOKEN_RE = re.compile(r"\[fn\+(F(?:1[0-2]|[1-9]))\]", re.IGNORECASE)
_MARKER_TOKEN_RE = re.compile(
    r"\[(BACKSPACE|ENTER|SHIFT|ALT|CTRL|SPACE|TAB|ESC|UP|DOWN|LEFT|RIGHT)\]",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ExternalKeyloggerLogSummary:
    """Structured summary of an external raw keylogger log file."""

    file_path: str
    exists: bool
    status: str
    file_size_bytes: int = 0
    sha256: str = ""
    modified_utc: str = ""
    line_count: int = 0
    char_count: int = 0
    special_key_counts: dict[str, int] = field(default_factory=dict)
    preview_lines: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize summary to a JSON-compatible dictionary."""
        return {
            "file_path": self.file_path,
            "exists": self.exists,
            "status": self.status,
            "file_size_bytes": self.file_size_bytes,
            "sha256": self.sha256,
            "modified_utc": self.modified_utc,
            "line_count": self.line_count,
            "char_count": self.char_count,
            "special_key_counts": dict(self.special_key_counts),
            "preview_lines": list(self.preview_lines),
            "error": self.error,
        }


def load_external_keylogger_log(
    log_path: Path | str | None,
    max_preview_lines: int = 20,
    max_line_chars: int = 160,
) -> ExternalKeyloggerLogSummary | None:
    """Read and summarize an external keylogger log file without failing on missing files."""
    if log_path is None or not str(log_path).strip():
        return None

    path = Path(str(log_path).strip())
    if not path.exists() or not path.is_file():
        return ExternalKeyloggerLogSummary(
            file_path=str(path),
            exists=False,
            status="NOT_FOUND",
        )

    try:
        raw_bytes = path.read_bytes()
        stat = path.stat()
    except OSError as exc:
        return ExternalKeyloggerLogSummary(
            file_path=str(path),
            exists=True,
            status="UNREADABLE",
            error=str(exc),
        )

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    modified_utc = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    text = raw_bytes.decode("utf-8", errors="replace")

    findings = SecurityPrivacyManager().scan_text_for_secrets(text, str(path))
    status = "REDACTED_SECRETS" if findings else "AVAILABLE"

    special_counts = dict(Counter(_SPECIAL_KEY_RE.findall(text)).most_common())

    for m in _CNTRL_TOKEN_RE.findall(text):
        k = f"cntrl+{m.upper()}"
        special_counts[k] = special_counts.get(k, 0) + 1

    for m in _FN_TOKEN_RE.findall(text):
        k = f"fn+{m.upper()}"
        special_counts[k] = special_counts.get(k, 0) + 1

    for m in _MARKER_TOKEN_RE.findall(text):
        k = m.upper()
        special_counts[k] = special_counts.get(k, 0) + 1

    raw_lines = [ln.rstrip("\r\n") for ln in text.splitlines() if ln.strip()]

    if findings:
        preview_lines = ["[REDACTED: Potential secret/token detected in external log]"]
    else:
        preview_lines = [
            (ln[:max_line_chars] + "...") if len(ln) > max_line_chars else ln
            for ln in raw_lines[:max_preview_lines]
        ]

    return ExternalKeyloggerLogSummary(
        file_path=str(path),
        exists=True,
        status=status,
        file_size_bytes=len(raw_bytes),
        sha256=sha256,
        modified_utc=modified_utc,
        line_count=len(raw_lines),
        char_count=len(text),
        special_key_counts=special_counts,
        preview_lines=preview_lines,
    )