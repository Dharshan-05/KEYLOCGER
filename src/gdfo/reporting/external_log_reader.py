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
_CNTRL_TOKEN_RE = re.compile(r"\[cntrl\+(Shift\+[A-Z]|[A-Z])\]", re.IGNORECASE)
_FN_TOKEN_RE = re.compile(r"\[fn\+(F(?:1[0-2]|[1-9]))\]", re.IGNORECASE)
_MARKER_TOKEN_RE = re.compile(
    r"\[(BACKSPACE|ENTER|SHIFT|ALT|CTRL|SPACE|TAB|ESC|UP|DOWN|LEFT|RIGHT)\]",
    re.IGNORECASE,
)
_VK_MARKER_RE = re.compile(r"\[VK_(\d+)\]")

# Legacy raw ASCII control chars \x01..\x1a (excluding \x08 BS, \x09 TAB, \x0a LF, \x0d CR)
_CTRL_CHAR_MAP = {
    "\x01": "A", "\x02": "B", "\x03": "C", "\x04": "D", "\x05": "E",
    "\x06": "F", "\x07": "G", "\x0b": "K", "\x0c": "L", "\x0e": "N",
    "\x0f": "O", "\x10": "P", "\x11": "Q", "\x12": "R", "\x13": "S",
    "\x14": "T", "\x15": "U", "\x16": "V", "\x17": "W", "\x18": "X",
    "\x19": "Y", "\x1a": "Z",
}
_RAW_CTRL_RE = re.compile(r"[\x01-\x07\x0b\x0c\x0e-\x1a]")

_RECON_TOKEN_RE = re.compile(
    rf"\[([A-Za-z0-9_+.-]+)\]|Key\.({_PYNPUT_KEY_NAMES}|[a-z0-9_]+?(?=Key\.|[^a-z0-9_]|$))|<(\d+)>|([\x00-\x09\x0b-\x1f])"
)

_NUMPAD_VK_OP_MAP = {
    106: "*",
    107: "+",
    108: ",",
    109: "-",
    110: ".",
    111: "/",
}

_TRANSPARENT_LEGACY_KEYS = frozenset(
    {"ctrl_l", "ctrl_r", "shift", "shift_l", "shift_r", "caps_lock"}
)


def _pop_one_char(out: list[str]) -> None:
    """Remove exactly one character unless at start of buffer or immediately after newline."""
    if not out or out[-1].endswith("\n"):
        return
    if len(out[-1]) > 1:
        out[-1] = out[-1][:-1]
    else:
        out.pop()


def _reconstruct_typed_text(raw_text: str) -> str:
    """Replay keystrokes and special tokens into readable reconstructed typed text."""
    raw_text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    pos = 0

    for m in _RECON_TOKEN_RE.finditer(raw_text):
        if m.start() > pos:
            out.extend(raw_text[pos : m.start()])

        bracket_tok = m.group(1)
        legacy_key = m.group(2)
        vk_str = m.group(3)
        raw_ctrl = m.group(4)

        if bracket_tok is not None:
            # Strip artificial leading/trailing space padding added by keypen.py
            if m.start() > pos and raw_text[m.start() - 1] == " " and out and out[-1] == " ":
                out.pop()
            next_pos = m.end()
            if next_pos < len(raw_text) and raw_text[next_pos] == " ":
                next_pos += 1
            pos = next_pos

            upper = bracket_tok.upper()
            if upper == "BACKSPACE":
                _pop_one_char(out)
            elif upper == "ENTER":
                out.append("\n")
            elif upper == "TAB":
                out.extend([" ", " ", " ", " "])
            elif upper == "SPACE":
                out.append(" ")
            elif upper.startswith("CNTRL+") or upper.startswith("FN+"):
                out.append(f"[{bracket_tok}]")
            else:
                out.append(f"[{upper}]")
        elif vk_str is not None:
            pos = m.end()
            vk = int(vk_str)
            if 96 <= vk <= 105:
                out.append(str(vk - 96))
            elif vk in _NUMPAD_VK_OP_MAP:
                out.append(_NUMPAD_VK_OP_MAP[vk])
            elif 48 <= vk <= 57 or 65 <= vk <= 90:
                out.append(chr(vk))
            elif vk == 32:
                out.append(" ")
            else:
                out.append(f"[VK_{vk}]")
        elif raw_ctrl is not None:
            pos = m.end()
            if raw_ctrl == "\x08":
                _pop_one_char(out)
            elif raw_ctrl == "\x09":
                out.extend([" ", " ", " ", " "])
            elif raw_ctrl in _CTRL_CHAR_MAP:
                out.append(f"[cntrl+{_CTRL_CHAR_MAP[raw_ctrl]}]")
            else:
                out.append(f"[CTRL_0x{ord(raw_ctrl):02X}]")
        else:
            pos = m.end()
            kname = (legacy_key or "").lower()
            if kname == "backspace":
                _pop_one_char(out)
            elif kname == "enter":
                out.append("\n")
            elif kname == "tab":
                out.extend([" ", " ", " ", " "])
            elif kname == "space":
                out.append(" ")
            elif kname in _TRANSPARENT_LEGACY_KEYS:
                continue
            elif re.fullmatch(r"f(?:20|1[0-9]|[1-9])", kname):
                out.append(f"[FN+{kname.upper()}]")
            else:
                out.append(f"[{kname.upper()}]")

    if pos < len(raw_text):
        out.extend(raw_text[pos:])

    return "".join(out)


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
    reconstructed_text: str = ""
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
            "reconstructed_text": self.reconstructed_text,
            "error": self.error,
        }


_HASH_CHUNK_BYTES = 1024 * 1024  # 1 MB streaming hash chunks
_TAIL_LIMIT_BYTES = 2 * 1024 * 1024  # Read only last 2 MB for preview/reconstruction


def load_external_keylogger_log(
    log_path: Path | str | None,
    max_preview_lines: int = 500,
    max_line_chars: int = 50000,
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

    trunc_error: str | None = None
    try:
        stat = path.stat()
        file_size = stat.st_size
        hasher = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(_HASH_CHUNK_BYTES)
                if not chunk:
                    break
                hasher.update(chunk)
            if file_size > _TAIL_LIMIT_BYTES:
                fh.seek(file_size - _TAIL_LIMIT_BYTES)
                raw_bytes = fh.read(_TAIL_LIMIT_BYTES)
                trunc_error = "LOG_TRUNCATED_TO_LAST_2MB"
            else:
                fh.seek(0)
                raw_bytes = fh.read()
        sha256 = hasher.hexdigest()
    except OSError as exc:
        return ExternalKeyloggerLogSummary(
            file_path=str(path),
            exists=True,
            status="UNREADABLE",
            error=str(exc),
        )

    modified_utc = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    text = raw_bytes.decode("utf-8", errors="replace")

    findings = SecurityPrivacyManager().scan_text_for_secrets(text, str(path))
    status = "REDACTED_SECRETS" if findings else "AVAILABLE"

    special_counts = dict(Counter(_SPECIAL_KEY_RE.findall(text)).most_common())

    for m in _CNTRL_TOKEN_RE.findall(text):
        norm = "+".join(p.capitalize() if p.lower() == "shift" else p.upper() for p in m.split("+"))
        k = f"cntrl+{norm}"
        special_counts[k] = special_counts.get(k, 0) + 1

    for m in _FN_TOKEN_RE.findall(text):
        k = f"fn+{m.upper()}"
        special_counts[k] = special_counts.get(k, 0) + 1

    for m in _MARKER_TOKEN_RE.findall(text):
        k = m.upper()
        special_counts[k] = special_counts.get(k, 0) + 1

    for ctrl_ch in _RAW_CTRL_RE.findall(text):
        k = f"cntrl+{_CTRL_CHAR_MAP[ctrl_ch]}"
        special_counts[k] = special_counts.get(k, 0) + 1

    for vk_num in _VK_MARKER_RE.findall(text):
        k = f"VK_{vk_num}"
        special_counts[k] = special_counts.get(k, 0) + 1

    special_counts = dict(sorted(special_counts.items(), key=lambda kv: (-kv[1], kv[0])))

    raw_lines = [ln.rstrip("\r\n") for ln in text.splitlines() if ln.strip()]

    if findings:
        preview_lines = ["[REDACTED: Potential secret/token detected in external log]"]
        reconstructed_text = "[REDACTED: Potential secret/token detected in external log]"
    else:
        preview_lines = [
            ln[:max_line_chars] if len(ln) > max_line_chars else ln
            for ln in raw_lines[:max_preview_lines]
        ]
        reconstructed_text = _reconstruct_typed_text(text)

    return ExternalKeyloggerLogSummary(
        file_path=str(path),
        exists=True,
        status=status,
        file_size_bytes=file_size,
        sha256=sha256,
        modified_utc=modified_utc,
        line_count=len(raw_lines),
        char_count=len(text),
        special_key_counts=special_counts,
        preview_lines=preview_lines,
        reconstructed_text=reconstructed_text,
        error=trunc_error,
    )