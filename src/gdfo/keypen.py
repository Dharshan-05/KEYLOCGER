import argparse
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import TextIO
from pynput.keyboard import Key, KeyCode, Listener

_active_listener: Listener | None = None
_active_log_path: Path | None = None
_active_log_file: TextIO | None = None
_write_lock = threading.Lock()

_NUMPAD_OP_MAP = {
    106: "*",
    107: "+",
    108: ",",
    109: "-",
    110: ".",
    111: "/",
}
_VK_TOKEN_RE = re.compile(r"^<(\d+)>$")
_RAW_DISALLOWED_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# Windows reports Ctrl+A..Z as ASCII control chars; Linux/macOS may report the letter.
# Excludes \x08 (Backspace), \x09 (Tab), \x0a (LF), and \x0d (CR).
_CTRL_CHAR_MAP = {
    "\x01": "A", "\x02": "B", "\x03": "C", "\x04": "D", "\x05": "E",
    "\x06": "F", "\x07": "G", "\x0b": "K", "\x0c": "L", "\x0e": "N",
    "\x0f": "O", "\x10": "P", "\x11": "Q", "\x12": "R", "\x13": "S",
    "\x14": "T", "\x15": "U", "\x16": "V", "\x17": "W", "\x18": "X",
    "\x19": "Y", "\x1a": "Z",
}


def _vk_to_char(vk: int | None, char: str | None) -> str | None:
    """Map KeyCode virtual-key codes (main row, space, numpad) to printable characters."""
    if char:
        return char
    if vk is None:
        return None
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    if vk == 0x20:
        return " "
    if 96 <= vk <= 105:
        return str(vk - 96)
    return _NUMPAD_OP_MAP.get(vk)


def _get_windows_lock_states() -> tuple[bool, bool]:
    """Return (caps_lock_on, shift_down) using Win32 GetKeyState on Windows."""
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            caps_on = bool(user32.GetKeyState(0x14) & 1)  # VK_CAPITAL toggle bit
            shift_on = bool(user32.GetKeyState(0x10) & 0x8000)  # VK_SHIFT high bit
            return caps_on, shift_on
        except Exception:
            return False, False
    return False, False


def _is_pid_alive(pid: int) -> bool:
    """Return True if a process with the given PID is currently running."""
    if pid <= 0:
        return False
    try:
        import psutil

        return bool(psutil.pid_exists(pid))
    except Exception:
        if sys.platform == "win32":
            try:
                import ctypes

                SYNCHRONIZE = 0x00100000
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                handle = ctypes.windll.kernel32.OpenProcess(
                    PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid
                )
                if handle:
                    ctypes.windll.kernel32.CloseHandle(handle)
                    return True
                return False
            except Exception:
                return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _acquire_keypen_lock() -> Path | None:
    """Create a PID lockfile for keypen; return None if another live instance owns it."""
    try:
        from gdfo.core.paths import get_persistent_data_dir

        lock_path = get_persistent_data_dir() / "keypen.lock"
    except Exception:
        lock_path = Path("keypen.lock")

    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid() and _is_pid_alive(old_pid):
                return None
        except (ValueError, OSError):
            pass
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    return lock_path


def _release_keypen_lock(lock_path: Path | None) -> None:
    if lock_path is None:
        return
    try:
        if lock_path.exists():
            lock_path.unlink()
    except OSError:
        pass


def start_keypen_listener(log_path: Path | str = "log.txt") -> Listener:
    """Start a pynput keyboard listener that appends keystrokes to log_path using a buffered handle."""
    global _active_listener, _active_log_path, _active_log_file

    target = Path(log_path)
    resolved_target = target.resolve()
    if _active_listener is not None and getattr(_active_listener, "running", False):
        if _active_log_path == resolved_target:
            return _active_listener
        stop_fn = getattr(_active_listener, "stop", None)
        if callable(stop_fn):
            stop_fn()
        _active_listener = None
        _active_log_path = None

    target.parent.mkdir(parents=True, exist_ok=True)
    log_handle: TextIO = target.open("a", encoding="utf-8", buffering=1)
    _active_log_file = log_handle
    closed_flag = {"closed": False}

    held_ctrls: set = set()  # tracks held Ctrl keys idempotently (Ctrl_L / Ctrl_R)
    held_shifts: set = set()  # tracks held Shift keys (for Ctrl+Shift+Z Redo)
    held_cmds: set = set()  # tracks held Cmd/Super keys (macOS shortcut modifier)
    held_alts: set = set()  # tracks held Alt keys (does not trigger [cntrl+...])
    last_printable: str | None = None
    last_printable_time = 0.0

    def _key_tuple(*names: str) -> tuple:
        return tuple(k for n in names if (k := getattr(Key, n, None)) is not None)

    _cmd_keys = _key_tuple("cmd", "cmd_l", "cmd_r")
    _ctrl_keys = _key_tuple("ctrl", "ctrl_l", "ctrl_r")
    _alt_keys = _key_tuple("alt", "alt_l", "alt_r")
    _shift_keys = _key_tuple("shift", "shift_l", "shift_r")

    _posix_special_map = {
        "Key.page_up": "[PGUP]",
        "Key.page_down": "[PGDN]",
        "Key.up": "[UP]",
        "Key.down": "[DOWN]",
        "Key.left": "[LEFT]",
        "Key.right": "[RIGHT]",
        "Key.home": "[HOME]",
        "Key.end": "[END]",
        "Key.delete": "[DELETE]",
        "Key.insert": "[INSERT]",
    }

    def _append(text: str, is_special: bool = False) -> None:
        safe = _RAW_DISALLOWED_CTRL_RE.sub(
            lambda m: f" [CTRL_0x{ord(m.group(0)):02X}] ",
            text,
        )
        with _write_lock:
            if closed_flag["closed"]:
                return
            if is_special:
                log_handle.write(f" {safe} ")
            else:
                log_handle.write(safe)
            log_handle.flush()

    def _apply_letter_casing(ch: str) -> str:
        if len(ch) == 1 and "a" <= ch.lower() <= "z":
            caps_on, win_shift = _get_windows_lock_states()
            shift_on = bool(held_shifts) or win_shift
            return ch.upper() if (caps_on ^ shift_on) else ch.lower()
        return ch

    def _append_mapped_vk(mapped: str) -> None:
        nonlocal last_printable
        if mapped == " ":
            last_printable = None
            _append(" ")
            return
        if len(mapped) == 1 and "a" <= mapped.lower() <= "z":
            mapped = _apply_letter_casing(mapped)
        _append_printable(mapped)

    def _append_printable(text: str) -> None:
        nonlocal last_printable, last_printable_time
        now = time.monotonic()
        if text == last_printable and (now - last_printable_time) < 0.025:
            return
        last_printable = text
        last_printable_time = now
        _append(text)

    def _write_posix_event(key) -> None:
        nonlocal last_printable

        if key in _cmd_keys:
            held_cmds.add(key)
            return
        if key in _ctrl_keys:
            held_ctrls.add(key)
            return
        if key in _alt_keys:
            held_alts.add(key)
            return
        if key in _shift_keys:
            held_shifts.add(key)
            return

        if isinstance(key, KeyCode) and key.char:
            shortcut_held = bool(held_cmds) if sys.platform == "darwin" else bool(held_ctrls)
            if shortcut_held:
                last_printable = None
                _append(f"[cntrl+{key.char.upper()}]", is_special=True)
                return
            _append_printable(key.char)
            return

        letter = str(key).replace("'", "")

        if letter == "Key.space":
            last_printable = None
            _append(" ")
            return
        if letter == "Key.enter":
            last_printable = None
            _append("\n")
            return
        if letter == "Key.tab":
            last_printable = None
            _append("\t")
            return
        if letter == "Key.backspace":
            last_printable = None
            _append("[BACKSPACE]", is_special=True)
            return

        if letter.startswith("Key.f") and letter[5:].isdigit():
            n = int(letter[5:])
            if 1 <= n <= 12:
                last_printable = None
                _append(f"[fn+F{n}]", is_special=True)
                return

        if letter in _posix_special_map:
            last_printable = None
            _append(_posix_special_map[letter], is_special=True)
            return

        if letter.startswith("Key."):
            last_printable = None
            _append(f"[{letter[4:].upper()}]", is_special=True)
            return

    def write_to_file(key):
        nonlocal last_printable

        if sys.platform != "win32":
            _write_posix_event(key)
            return

        if key in (Key.ctrl_l, Key.ctrl_r):
            held_ctrls.add(key)
            return

        if key in (Key.shift, Key.shift_l, Key.shift_r):
            held_shifts.add(key)
            return

        # Unconditional control-byte handling (works even if held_ctrls was missed/cleared)
        if isinstance(key, KeyCode) and key.char:
            char = key.char
            if char in _CTRL_CHAR_MAP:
                ctrl_letter = _CTRL_CHAR_MAP[char]
                last_printable = None
                if ctrl_letter == "Z" and held_shifts:
                    _append("[cntrl+Shift+Z]", is_special=True)
                else:
                    _append(f"[cntrl+{ctrl_letter}]", is_special=True)
                return
            if char == "\x08":
                last_printable = None
                _append("[BACKSPACE]", is_special=True)
                return
            if char == "\x09":
                last_printable = None
                _append("\t")
                return
            if char in ("\x0a", "\x0d"):
                last_printable = None
                _append("\n")
                return
            if len(char) == 1 and ord(char) < 0x20:
                last_printable = None
                _append(f"[CTRL_0x{ord(char):02X}]", is_special=True)
                return

        if held_ctrls and isinstance(key, KeyCode):
            char = key.char or ""
            ctrl_letter: str | None = None
            if char.lower() in ("c", "v", "x"):
                ctrl_letter = char.upper()
            elif not char:
                vk = getattr(key, "vk", None)
                if isinstance(vk, int) and 0x41 <= vk <= 0x5A:
                    ctrl_letter = chr(vk)
            if ctrl_letter is not None:
                last_printable = None
                if ctrl_letter == "Z" and held_shifts:
                    _append("[cntrl+Shift+Z]", is_special=True)
                else:
                    _append(f"[cntrl+{ctrl_letter}]", is_special=True)
                return
            if char and ord(char) < 32:
                return
            # Stale Ctrl recovery: clear stuck Ctrl state and fall through to log normally
            held_ctrls.clear()

        if isinstance(key, KeyCode) and not key.char:
            vk = getattr(key, "vk", None)
            mapped = _vk_to_char(vk, key.char)
            if mapped is not None:
                _append_mapped_vk(mapped)
            elif vk is not None:
                last_printable = None
                _append(f"[VK_{vk}]", is_special=True)
            return

        letter = str(key).replace("'", "")

        vk_match = _VK_TOKEN_RE.match(letter)
        if vk_match:
            vk_num = int(vk_match.group(1))
            mapped = _vk_to_char(vk_num, None)
            if mapped is not None:
                _append_mapped_vk(mapped)
            else:
                last_printable = None
                _append(f"[VK_{vk_num}]", is_special=True)
            return

        # Function keys F1-F12 -> [fn+F1] ... [fn+F12]
        if letter.startswith("Key.f") and letter[5:].isdigit():
            n = int(letter[5:])
            if 1 <= n <= 12:
                last_printable = None
                _append(f"[fn+F{n}]", is_special=True)
                return

        if letter == "Key.space":
            last_printable = None
            _append(" ")
            return
        if letter == "Key.backspace":
            last_printable = None
            _append("[BACKSPACE]", is_special=True)
            return
        if letter == "Key.enter":
            last_printable = None
            _append("\n")
            return
        if letter in (
            "Key.shift",
            "Key.shift_l",
            "Key.shift_r",
            "Key.caps_lock",
        ):
            return

        # Other special Key.* names -> spaced bracket token (no repeat guard)
        if letter.startswith("Key."):
            last_printable = None
            _append(f"[{letter[4:].upper()}]", is_special=True)
            return

        if len(letter) == 1 and ord(letter) < 0x20 and letter not in ("\n", "\t"):
            last_printable = None
            _append(f"[CTRL_0x{ord(letter):02X}]", is_special=True)
            return

        if len(letter) == 1 and "a" <= letter.lower() <= "z":
            caps_on, win_shift = _get_windows_lock_states()
            shift_on = bool(held_shifts) or win_shift
            if caps_on or shift_on:
                letter = letter.upper() if (caps_on ^ shift_on) else letter.lower()

        _append_printable(letter)

    def on_release(key):
        if sys.platform != "win32":
            if key in _cmd_keys:
                held_cmds.discard(key)
            elif key in _ctrl_keys:
                held_ctrls.discard(key)
            elif key in _alt_keys:
                held_alts.discard(key)
            elif key in _shift_keys:
                held_shifts.discard(key)
            return
        if key in (Key.ctrl_l, Key.ctrl_r):
            held_ctrls.discard(key)
        elif key in (Key.shift, Key.shift_l, Key.shift_r):
            held_shifts.discard(key)

    listener = Listener(on_press=write_to_file, on_release=on_release)
    orig_stop = listener.stop

    def _close_handle() -> None:
        global _active_log_file
        with _write_lock:
            if not closed_flag["closed"]:
                closed_flag["closed"] = True
                try:
                    log_handle.flush()
                    log_handle.close()
                except Exception:
                    pass
            if _active_log_file is log_handle:
                _active_log_file = None

    def _wrapped_stop() -> None:
        try:
            orig_stop()
        finally:
            _close_handle()

    listener.stop = _wrapped_stop  # type: ignore[method-assign]
    try:
        listener.start()
    except Exception:
        _close_handle()
        raise
    _active_listener = listener
    _active_log_path = resolved_target
    return listener


def _watch_parent_process(parent_pid: int, listener: Listener, check_interval: float = 2.0) -> None:
    """Stop the listener and exit if the parent process dies."""
    while getattr(listener, "running", False):
        if not _is_pid_alive(parent_pid):
            try:
                listener.stop()
            finally:
                os._exit(0)
        time.sleep(check_interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="GDFO external keypen listener")
    parser.add_argument("legacy_log_path", nargs="?", default=None, help="Optional positional log path")
    parser.add_argument("--log-path", dest="log_path", default=None, help="Explicit output log file path")
    parser.add_argument("--parent-pid", dest="parent_pid", type=int, default=None, help="Exit if parent PID dies")
    args = parser.parse_args()

    lock_path = _acquire_keypen_lock()
    if lock_path is None:
        print("Another keypen instance is already running; exiting.")
        raise SystemExit(0)

    log_path = Path(args.log_path or args.legacy_log_path or "log.txt")
    print(f"Logging to: {log_path.resolve()}")
    print("Type in ANOTHER window to test Ctrl+C and F1-F12. Ctrl+C here stops.\n")

    _listener = start_keypen_listener(log_path)
    if args.parent_pid is not None:
        watchdog = threading.Thread(
            target=_watch_parent_process,
            args=(args.parent_pid, _listener),
            daemon=True,
        )
        watchdog.start()
    try:
        _listener.join()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        _listener.stop()
        _release_keypen_lock(lock_path)