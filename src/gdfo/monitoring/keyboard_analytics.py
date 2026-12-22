"""Consent-based, system-wide aggregate keyboard analytics with Windows WH_KEYBOARD_LL hook."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import logging
import platform
import queue
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field

from gdfo.adapters.base import BaseOSAdapter
from gdfo.analysis.evidence_engine import EvidenceEngine
from gdfo.core.models import ConfidenceStatus
from gdfo.core.security import SecurityPrivacyManager
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_layout import FN_TARGET_KEYS, detect_fn_hardware_capability

SHORTCUT_MAP: dict[tuple[str, str], str] = {
    ("CTRL", "C"): "COPY",
    ("CTRL", "V"): "PASTE",
    ("CTRL", "X"): "CUT",
    ("CTRL", "S"): "SAVE",
    ("CTRL", "Z"): "UNDO",
    ("CTRL", "Y"): "REDO",
    ("CTRL", "F"): "FIND",
    ("CTRL", "B"): "BUILD_RUN",
    ("CTRL", "/"): "COMMENT",
}

CREDENTIAL_PROCESSES = frozenset(
    {
        "consent.exe",
        "credentialuibroker.exe",
        "lockapp.exe",
        "logonui.exe",
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
    }
)

CREDENTIAL_TITLE_KEYWORDS = (
    "password",
    "passphrase",
    "credential",
    "sign in",
    "log in",
    "unlock",
    "2fa",
    "otp",
    "private key",
    "windows security",
)

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", ctypes.wintypes.DWORD),
        ("scanCode", ctypes.wintypes.DWORD),
        ("flags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


def classify_vk_code(vk_code: int, is_extended: bool = False, fn_vk_code: int | None = None) -> tuple[str, str]:
    """Map a Windows Virtual-Key code (+ extended flag) to (category, key_id) without text logging."""
    if fn_vk_code is not None and vk_code == fn_vk_code:
        return "MODIFIER", "FN"
    if 0x41 <= vk_code <= 0x5A:
        return "A-Z", chr(vk_code)
    if 0x30 <= vk_code <= 0x39:
        return "0-9", chr(vk_code)
    if 0x70 <= vk_code <= 0x7B:
        return "FUNCTION", f"F{vk_code - 0x6F}"
    if vk_code == 0x1B:
        return "FUNCTION", "ESC"
    if vk_code == 0x2C:
        return "FUNCTION", "PRTSCR"
    if vk_code == 0x91:
        return "FUNCTION", "SCRLK"
    if vk_code == 0x13:
        return "FUNCTION", "PAUSE"
    if 0x60 <= vk_code <= 0x69:
        return "NUMPAD", f"NUMPAD_{vk_code - 0x60}"
    if vk_code == 0x90:
        return "NUMPAD", "NUMLOCK"
    if vk_code == 0x6F:
        return "NUMPAD", "NUMPAD_DIV"
    if vk_code == 0x6A:
        return "NUMPAD", "NUMPAD_MUL"
    if vk_code == 0x6D:
        return "NUMPAD", "NUMPAD_SUB"
    if vk_code == 0x6B:
        return "NUMPAD", "NUMPAD_ADD"
    if vk_code == 0x6E:
        return "NUMPAD", "NUMPAD_DEC"
    if vk_code == 0x0D:
        return ("NUMPAD", "NUMPAD_ENTER") if is_extended else ("ENTER", "ENTER")
    if vk_code in (0x25, 0x26, 0x27, 0x28):
        names = {0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN"}
        return "ARROWS", names[vk_code]
    if vk_code in (0x11, 0xA2):
        return "CTRL", "LCTRL"
    if vk_code == 0xA3:
        return "CTRL", "RCTRL"
    if vk_code in (0x12, 0xA4):
        return "ALT", "LALT"
    if vk_code == 0xA5:
        return "ALT", "RALT"
    if vk_code in (0x10, 0xA0):
        return "SHIFT", "LSHIFT"
    if vk_code == 0xA1:
        return "SHIFT", "RSHIFT"
    if vk_code == 0x5B:
        return "MODIFIER", "LWIN"
    if vk_code == 0x5C:
        return "MODIFIER", "RWIN"
    if vk_code == 0x5D:
        return "MODIFIER", "APPS"
    if vk_code == 0x20:
        return "SPACE", "SPACE"
    if vk_code == 0x09:
        return "TAB", "TAB"
    if vk_code == 0x08:
        return "BACKSPACE", "BACKSPACE"
    if vk_code == 0x14:
        return "CAPS", "CAPS"
    if vk_code == 0x2D:
        return "NAVIGATION", "INSERT"
    if vk_code == 0x24:
        return "NAVIGATION", "HOME"
    if vk_code == 0x21:
        return "NAVIGATION", "PGUP"
    if vk_code == 0x2E:
        return "NAVIGATION", "DELETE"
    if vk_code == 0x23:
        return "NAVIGATION", "END"
    if vk_code == 0x22:
        return "NAVIGATION", "PGDN"
    oem_map = {
        0xC0: "`", 0xBD: "-", 0xBB: "=",
        0xDB: "[", 0xDD: "]", 0xDC: "\\",
        0xBA: ";", 0xDE: "'",
        0xBC: ",", 0xBE: ".", 0xBF: "/",
        0xE2: "ISO_BS",
    }
    if vk_code == 0xE7:
        return "UNICODE_IME", "IME"
    if vk_code in oem_map:
        return "SYMBOL", oem_map[vk_code]
    return "UNKNOWN", "UNKNOWN"


def is_sensitive_context(process_name: str, window_title: str) -> bool:
    """Detect credential/security contexts where collection must be suspended."""
    proc = (process_name or "").lower()
    if proc in CREDENTIAL_PROCESSES:
        return True
    title = (window_title or "").lower()
    return any(kw in title for kw in CREDENTIAL_TITLE_KEYWORDS)


@dataclass
class _WindowBucket:
    app_name: str
    window_start_utc: str
    window_start_mono: float
    total_keys: int = 0
    category_counts: Counter[str] = field(default_factory=Counter)
    shortcut_counts: Counter[str] = field(default_factory=Counter)
    heatmap_counts: Counter[str] = field(default_factory=Counter)
    hold_durations_ms: list[float] = field(default_factory=list)
    active_typing_seconds: float = 0.0
    last_key_mono: float | None = None
    last_activity_utc: str | None = None
    last_activity_ist: str | None = None
    repeat_events: int = 0
    dropped_events_estimate: int = 0


class KeyboardAnalyticsCollector:
    """System-wide, consent-based, aggregate-only keyboard metadata collector."""

    def __init__(
        self,
        db: ForensicsDatabase,
        security: SecurityPrivacyManager,
        os_adapter: BaseOSAdapter,
        enable_os_hook: bool = True,
        fn_vk_code: int | None = None,
        app_filter: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.db = db
        self.security = security
        self.os_adapter = os_adapter
        self.enable_os_hook = enable_os_hook
        self.fn_vk_code = fn_vk_code
        self.app_filter = app_filter
        self.fn_detectable, self.fn_status_text = detect_fn_hardware_capability(fn_vk_code)
        self._logger = logging.getLogger("gdfo.keyboard")
        self._evidence_engine = EvidenceEngine(db)
        self._lock = threading.Lock()
        self._running = False
        self._paused = False
        self._buckets: dict[str, _WindowBucket] = {}
        self._pressed_mono: dict[tuple[int, bool], float] = {}
        self._ctrl_down = False
        self._alt_down = False
        self._shift_down = False
        self._win_down = False
        self._fn_down = False
        self._limitation_note: str | None = None
        self._hook_thread: threading.Thread | None = None
        self._hook_thread_id: int | None = None
        self._hook_ready = threading.Event()
        self._hook_installed = False
        self._hook_cb: object | None = None
        self._raw_queue: queue.SimpleQueue[tuple[int, bool, float] | None] = queue.SimpleQueue()
        self._consumer_thread: threading.Thread | None = None
        self._cached_app: str = "desktop"
        self._cached_exe: str = ""
        self._cached_pid: int | None = None
        self._cached_title: str = ""
        self._cached_app_ts: float = 0.0
        self._live_totals: Counter[str] = Counter()
        self._session_start_mono: float = 0.0
        self._session_total_keys: int = 0
        self._distinct_vk_codes: set[int] = set()
        self._session_active_typing_seconds: float = 0.0
        self._session_shortcuts: Counter[str] = Counter()
        self._session_categories: Counter[str] = Counter()
        self._session_modifiers: Counter[str] = Counter()
        self._session_app_counts: Counter[str] = Counter()
        self._last_activity_utc: str | None = None
        self._last_activity_ist: str | None = None
        self._last_any_key_mono: float = 0.0
        self._last_attribution: str = "UNASSIGNED"
        self._active_session_id: str | None = None
        self._pending_kb_events: list[tuple[object, ...]] = []
        self._tracking_state: str = "STOPPED"
        self._collector_health: str = "STOPPED"
        self._suspended_sensitive: bool = False
        self._session_repeat_events: int = 0
        self._dropped_events_estimate: int = 0
        self._callback_seen: bool = False
        self._last_error: str | None = None
        self._db_write_status: str = "IDLE (no flushes yet)"

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def limitation_note(self) -> str | None:
        return self._limitation_note

    @property
    def collector_health(self) -> str:
        return self._collector_health

    def get_live_heatmap_snapshot(self) -> dict[str, int]:
        """Return current in-memory + session heatmap counts for live UI display."""
        with self._lock:
            combined = Counter(self._live_totals)
            for b in self._buckets.values():
                combined.update(b.heatmap_counts)
            return dict(combined)

    def get_live_metrics(self) -> dict[str, object]:
        """Return real-time system-wide keyboard analytics metrics for the live dashboard."""
        with self._lock:
            elapsed_min = (
                max(1.0 / 60.0, (time.monotonic() - self._session_start_mono) / 60.0)
                if self._session_start_mono > 0
                else 1.0
            )
            kpm = round(self._session_total_keys / elapsed_min, 2) if self._session_total_keys > 0 else 0.0
            return {
                "tracking_state": self._tracking_state,
                "collector_health": self._collector_health,
                "suspended_sensitive": self._suspended_sensitive,
                "total_keys": self._session_total_keys,
                "distinct_keys": len(self._distinct_vk_codes),
                "repeat_events": self._session_repeat_events,
                "dropped_events_estimate": self._dropped_events_estimate,
                "last_attribution": self._last_attribution,
                "last_error": self._last_error,
                "db_write_status": self._db_write_status,
                "callback_seen": self._callback_seen,
                "keys_per_minute": kpm,
                "active_typing_seconds": round(self._session_active_typing_seconds, 1),
                "category_counts": dict(self._session_categories),
                "modifier_counts": dict(self._session_modifiers),
                "shortcut_counts": dict(self._session_shortcuts),
                "app_counts": dict(self._session_app_counts),
                "last_activity_utc": self._last_activity_utc,
                "last_activity_ist": self._last_activity_ist,
                "fn_detectable": self.fn_detectable,
                "fn_status_text": self.fn_status_text,
                "app_live_rows": [
                    [
                        app_n,
                        self._last_activity_ist or "-",
                        str(cnt),
                        f"{round(cnt / elapsed_min, 1):.1f}",
                        "-",
                        "{}",
                    ]
                    for app_n, cnt in sorted(self._session_app_counts.items(), key=lambda x: x[1], reverse=True)
                ],
            }

    def start(self) -> tuple[bool, str]:
        """Start system-wide keyboard analytics and verify OS hook initialization."""
        if self._running:
            return True, "SYSTEM-WIDE KEYBOARD TRACKING ACTIVE"

        if not self.security.has_keyboard_consent():
            self._tracking_state = "STOPPED"
            self._collector_health = "CONSENT_REQUIRED"
            return False, "Keyboard analytics consent has not been granted."

        caps = self.os_adapter.get_capabilities()
        if not caps.consented_keyboard_hook:
            self._tracking_state = "STOPPED"
            self._collector_health = "UNSUPPORTED_OS"
            self._limitation_note = (
                f"OS '{caps.os_name}' does not support consented system-wide keyboard hook in this build."
            )
            return False, self._limitation_note

        with self._lock:
            self._running = True
            self._paused = False
            self._tracking_state = "ACTIVE"
            self._collector_health = "INITIALIZING"
            self._limitation_note = None
            self._suspended_sensitive = False
            self._session_start_mono = time.monotonic()
            self._session_total_keys = 0
            self._distinct_vk_codes.clear()
            self._session_repeat_events = 0
            self._session_active_typing_seconds = 0.0
            self._session_shortcuts.clear()
            self._session_categories.clear()
            self._session_modifiers.clear()
            self._session_app_counts.clear()
            self._live_totals.clear()
            self._pending_kb_events.clear()
            self._last_activity_utc = None
            self._last_activity_ist = None
            self._last_any_key_mono = 0.0
            self._last_attribution = "UNASSIGNED"
            self._callback_seen = False
            self._last_error = None
            self._db_write_status = "PENDING"

        if self.enable_os_hook and platform.system().lower() == "windows":
            ok_hook = self._start_windows_hook()
            if not ok_hook:
                self._running = False
                self._tracking_state = "STOPPED"
                self._collector_health = "ERROR"
                self._last_error = self._limitation_note or "Failed to initialize WH_KEYBOARD_LL hook."
                self._logger.error("Hook start failed: %s", self._last_error)
                return False, self._last_error
            self._collector_health = "HOOK_INSTALLED_AWAITING_EVENTS"
            self._logger.info("WH_KEYBOARD_LL installed; awaiting real physical events.")
        else:
            self._collector_health = "IN_MEMORY_READY"

        return True, "SYSTEM-WIDE KEYBOARD TRACKING ACTIVE"

    def _start_windows_hook(self) -> bool:
        if self._hook_thread is not None and self._hook_thread.is_alive():
            return self._hook_installed
        self._hook_ready.clear()
        self._hook_installed = False
        self._consumer_thread = threading.Thread(target=self._consumer_loop, daemon=True)
        self._consumer_thread.start()
        self._hook_thread = threading.Thread(target=self._windows_hook_loop, daemon=True)
        self._hook_thread.start()
        self._hook_ready.wait(timeout=2.0)
        return self._hook_installed

    def _stop_windows_hook(self) -> None:
        if self._hook_thread_id is not None and platform.system().lower() == "windows":
            try:
                ctypes.WinDLL("user32").PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._hook_thread is not None:
            self._hook_thread.join(timeout=2.0)
            self._hook_thread = None
            self._hook_thread_id = None
        self._raw_queue.put(None)
        if self._consumer_thread is not None:
            self._consumer_thread.join(timeout=2.0)
            self._consumer_thread = None
        self._hook_installed = False
        self._hook_cb = None

    def _consumer_loop(self) -> None:
        """Process queued raw VK events off the WH_KEYBOARD_LL thread so the OS hook never times out."""
        while True:
            item = self._raw_queue.get()
            if item is None:
                break
            vk, is_ext, is_down, now_m = item
            if not self._running or self._paused:
                continue
            if not self._callback_seen:
                self._callback_seen = True
                self._collector_health = "HEALTHY (RECEIVING_EVENTS)"
                self._logger.info("First WH_KEYBOARD_LL callback event received by consumer worker.")
            if now_m - self._cached_app_ts > 0.05:
                win = self.os_adapter.get_active_window()
                if win and win.process_name and win.pid and win.exe_path:
                    self._cached_app = win.process_name
                    self._cached_exe = win.exe_path
                    self._cached_pid = win.pid
                    self._cached_title = win.window_title_redacted
                else:
                    self._cached_app = "UNKNOWN"
                    self._cached_exe = ""
                    self._cached_pid = None
                    self._cached_title = ""
                self._cached_app_ts = now_m
            self.record_key_event(
                vk,
                is_down,
                self._cached_app,
                window_title=self._cached_title,
                exe_path=self._cached_exe,
                pid=self._cached_pid,
                monotonic_now=now_m,
                is_extended=is_ext,
            )

    def _windows_hook_loop(self) -> None:
        """Dedicated background worker running Win32 WH_KEYBOARD_LL message pump."""
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._hook_thread_id = int(kernel32.GetCurrentThreadId())

        HOOKPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_int,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        )

        def _low_level_handler(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0 and self._running and not self._paused:
                kb = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                is_ext = bool(int(kb.flags) & 0x01)
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self._raw_queue.put((int(kb.vkCode), is_ext, True, time.monotonic()))
                elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                    self._raw_queue.put((int(kb.vkCode), is_ext, False, time.monotonic()))
            return int(user32.CallNextHookEx(None, n_code, w_param, l_param))

        self._hook_cb = HOOKPROC(_low_level_handler)
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            HOOKPROC,
            ctypes.wintypes.HINSTANCE,
            ctypes.wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = ctypes.wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [
            ctypes.wintypes.HHOOK,
            ctypes.c_int,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [ctypes.wintypes.HHOOK]

        hook_id = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_cb, None, 0)
        if not hook_id:
            err_code = ctypes.get_last_error()
            self._limitation_note = f"Failed to install Windows WH_KEYBOARD_LL hook (Win32 error {err_code})."
            self._last_error = self._limitation_note
            self._hook_installed = False
            self._hook_ready.set()
            return

        self._hook_installed = True
        self._hook_ready.set()
        self._logger.info("Installed WH_KEYBOARD_LL hook_id=%s on thread_id=%s", hook_id, self._hook_thread_id)

        msg = ctypes.wintypes.MSG()
        try:
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnhookWindowsHookEx(hook_id)

    def pause(self) -> None:
        self._paused = True
        with self._lock:
            self._pressed_mono.clear()
            self._ctrl_down = False
            self._alt_down = False
            self._shift_down = False
        if self._running:
            self._tracking_state = "PAUSED"
            self._collector_health = "PAUSED"

    def resume(self) -> None:
        with self._lock:
            self._pressed_mono.clear()
            self._ctrl_down = False
            self._alt_down = False
            self._shift_down = False
        if self._running:
            self._paused = False
            self._tracking_state = "ACTIVE"
            self._collector_health = "HEALTHY (RECEIVING_EVENTS)" if self._callback_seen else "HOOK_INSTALLED_AWAITING_EVENTS"

    def stop(self, project_id: str | None = None, session_id: str | None = None) -> list[str]:
        """Stop collection, unhook OS listener, and flush any pending aggregate buckets."""
        self._running = False
        self._paused = False
        self._tracking_state = "STOPPED"
        self._collector_health = "STOPPED"
        self._suspended_sensitive = False
        with self._lock:
            self._pressed_mono.clear()
            self._ctrl_down = False
            self._alt_down = False
            self._shift_down = False
        self._stop_windows_hook()
        return self.flush(project_id=project_id, session_id=session_id)

    def record_key_event(
        self,
        vk_code: int,
        is_key_down: bool,
        app_name: str,
        window_title: str = "",
        exe_path: str = "",
        pid: int | None = None,
        monotonic_now: float | None = None,
        is_extended: bool = False,
    ) -> bool:
        """Process a single system-wide key down/up event into aggregate counters only (no raw text)."""
        if not app_name or app_name.strip().lower() in ("", "desktop"):
            app_name = "UNKNOWN"
        if not self._running or self._paused:
            return False
        if not self.security.has_keyboard_consent():
            return False
        if self.app_filter is not None and not self.app_filter(app_name, exe_path):
            return False

        # Suspend collection in excluded apps or detectable credential/security contexts
        if self.security.is_app_excluded(app_name) or is_sensitive_context(app_name, window_title):
            with self._lock:
                self._suspended_sensitive = True
                self._collector_health = "SUSPENDED (CREDENTIAL_CONTEXT)"
            return False

        now_m = monotonic_now if monotonic_now is not None else time.monotonic()
        category, label = classify_vk_code(vk_code, is_extended=is_extended, fn_vk_code=self.fn_vk_code)
        phys_key = (vk_code, bool(is_extended))
        norm_app = app_name or "desktop"

        attr_pid, attr_status = self._evidence_engine.attribute_project(window_title=window_title)

        with self._lock:
            # Handle sleep/wake/lock gaps (>30s) by clearing stale held keys
            if self._last_any_key_mono > 0 and (now_m - self._last_any_key_mono) > 30.0:
                self._pressed_mono.clear()
                self._ctrl_down = False
                self._alt_down = False
                self._shift_down = False
                self._win_down = False
            self._last_any_key_mono = now_m
            self._last_attribution = f"{attr_status}:{attr_pid}" if attr_pid else "UNASSIGNED"

            self._suspended_sensitive = False
            if self._collector_health.startswith("SUSPENDED"):
                self._collector_health = "HEALTHY (RECEIVING_EVENTS)" if self._callback_seen else "HOOK_INSTALLED_AWAITING_EVENTS"

            if category == "CTRL":
                self._ctrl_down = is_key_down
            elif category == "ALT":
                self._alt_down = is_key_down
            elif category == "SHIFT":
                self._shift_down = is_key_down
            elif label in ("LWIN", "RWIN", "WIN"):
                self._win_down = is_key_down
            elif label == "FN":
                self._fn_down = is_key_down

            mod_parts = []
            if self._ctrl_down:
                mod_parts.append("CTRL")
            if self._alt_down:
                mod_parts.append("ALT")
            if self._shift_down:
                mod_parts.append("SHIFT")
            if self._win_down:
                mod_parts.append("WIN")
            mod_state = "+".join(mod_parts) if mod_parts else "NONE"

            ts_now = now_bundle(include_monotonic=False)
            is_repeat = False

            if is_key_down:
                bucket = self._buckets.get(norm_app)
                if bucket is None:
                    bucket = _WindowBucket(
                        app_name=norm_app,
                        window_start_utc=ts_now.utc_timestamp,
                        window_start_mono=now_m,
                    )
                    self._buckets[norm_app] = bucket

                prev_down = self._pressed_mono.get(phys_key)
                if prev_down is not None and (now_m - prev_down) <= 0.6:
                    # True OS auto-repeat while key is held: do not inflate distinct key-press total
                    is_repeat = True
                    bucket.repeat_events += 1
                    self._session_repeat_events += 1
                    self._pressed_mono[phys_key] = now_m
                else:
                    self._pressed_mono[phys_key] = now_m
                    if bucket.last_key_mono is not None:
                        gap = now_m - bucket.last_key_mono
                        if 0.0 < gap <= 5.0:
                            bucket.active_typing_seconds += gap
                            self._session_active_typing_seconds += gap
                    bucket.last_key_mono = now_m
                    bucket.last_activity_utc = ts_now.utc_timestamp
                    bucket.last_activity_ist = ts_now.ist_timestamp
                    self._last_activity_utc = ts_now.utc_timestamp
                    self._last_activity_ist = ts_now.ist_timestamp

                    bucket.total_keys += 1
                    bucket.category_counts[category] += 1
                    bucket.heatmap_counts[label] += 1
                    self._session_total_keys += 1
                    self._distinct_vk_codes.add(phys_key)
                    self._session_categories[category] += 1
                    self._session_app_counts[norm_app] += 1

                    if category in ("CTRL", "ALT", "SHIFT"):
                        self._session_modifiers[category] += 1
                    elif label in ("LWIN", "RWIN", "WIN"):
                        self._session_modifiers["WIN"] += 1
                    elif label == "FN":
                        self._session_modifiers["FN"] += 1

                    if self._fn_down and label in FN_TARGET_KEYS:
                        fn_combo = f"FN+{label}"
                        bucket.shortcut_counts[fn_combo] += 1
                        self._session_shortcuts[fn_combo] += 1

                    if self._ctrl_down and category not in ("CTRL", "ALT", "SHIFT"):
                        shortcut_cat = SHORTCUT_MAP.get(("CTRL", label), "OTHER_SHORTCUT")
                        bucket.shortcut_counts[shortcut_cat] += 1
                        self._session_shortcuts[shortcut_cat] += 1
            else:
                down_t = self._pressed_mono.pop(phys_key, None)
                if down_t is not None:
                    hold_ms = max(0.0, (now_m - down_t) * 1000.0)
                    bucket = self._buckets.get(norm_app)
                    if bucket is not None and hold_ms < 10000.0:
                        bucket.hold_durations_ms.append(hold_ms)

            # Queue structured event metadata (never raw text) for batch persistence
            ev_id = f"KBE-{uuid.uuid4().hex[:12].upper()}"
            ev_type = "KEY_DOWN" if is_key_down else "KEY_UP"
            dedup_k = f"KBE:{self._active_session_id or 'NONE'}:{vk_code}:{int(is_extended)}:{ev_type}:{int(now_m * 10000)}"
            self._pending_kb_events.append(
                (
                    ev_id,
                    attr_pid,
                    self._active_session_id,
                    norm_app,
                    exe_path,
                    pid,
                    vk_code,
                    category,
                    ev_type,
                    int(is_repeat),
                    mod_state,
                    ts_now.utc_timestamp,
                    ts_now.ist_timestamp,
                    attr_status,
                    dedup_k,
                )
            )
            if len(self._pending_kb_events) > 5000:
                self._pending_kb_events.pop(0)
                self._dropped_events_estimate += 1
        return True

    def flush(
        self,
        project_id: str | None = None,
        session_id: str | None = None,
        is_demo: bool = False,
    ) -> list[str]:
        """Persist aggregated system-wide keyboard statistics to SQLite and clear in-memory buckets."""
        with self._lock:
            buckets = list(self._buckets.values())
            for b in buckets:
                self._live_totals.update(b.heatmap_counts)
            self._buckets.clear()
            pending_events = list(self._pending_kb_events)
            self._pending_kb_events.clear()

        if pending_events:
            with self.db.transaction() as conn:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO keyboard_events (
                        event_id, project_id, session_id, application_name, executable_path,
                        process_id, key_code, key_category, event_type, is_repeat,
                        modifier_state, utc_timestamp, ist_timestamp, attribution_status, dedup_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    pending_events,
                )

        if not buckets:
            return []

        ts = now_bundle(include_monotonic=False)
        now_m = time.monotonic()
        stat_ids: list[str] = []

        for bucket in buckets:
            elapsed_min = max(1.0 / 60.0, (now_m - bucket.window_start_mono) / 60.0)
            kpm = bucket.total_keys / elapsed_min
            avg_hold = (
                sum(bucket.hold_durations_ms) / len(bucket.hold_durations_ms)
                if bucket.hold_durations_ms
                else 0.0
            )
            stat_id = f"KBD-{uuid.uuid4().hex[:12].upper()}"
            self.db.execute(
                """
                INSERT INTO keyboard_stats (
                    stat_id, project_id, session_id, app_name,
                    window_start_utc, window_end_utc, window_ist,
                    total_keys, keys_per_minute, avg_hold_ms,
                    category_counts_json, shortcut_counts_json, heatmap_json,
                    confidence_status, is_demo,
                    tracking_state, active_typing_seconds, last_activity_utc, last_activity_ist,
                    repeat_events, dropped_events_estimate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stat_id,
                    project_id,
                    session_id,
                    bucket.app_name,
                    bucket.window_start_utc,
                    ts.utc_timestamp,
                    ts.ist_timestamp,
                    bucket.total_keys,
                    round(kpm, 2),
                    round(avg_hold, 2),
                    json.dumps(dict(bucket.category_counts)),
                    json.dumps(dict(bucket.shortcut_counts)),
                    json.dumps(dict(bucket.heatmap_counts)),
                    ConfidenceStatus.VERIFIED.value,
                    int(is_demo),
                    self._tracking_state,
                    round(bucket.active_typing_seconds, 2),
                    bucket.last_activity_utc,
                    bucket.last_activity_ist,
                    bucket.repeat_events,
                    self._dropped_events_estimate,
                ),
            )
            stat_ids.append(stat_id)
            self._evidence_engine.record_event(
                project_id=project_id,
                session_id=session_id,
                event_source="KeyboardAnalytics",
                event_type="KEYBOARD_WINDOW_FLUSHED",
                confidence=ConfidenceStatus.VERIFIED,
                summary=f"Flushed {bucket.total_keys} keys for {bucket.app_name}",
                payload={"stat_id": stat_id, "app_name": bucket.app_name, "total_keys": bucket.total_keys},
                dedup_key=f"KB_FLUSH:{stat_id}",
                attribution_status="ASSIGNED" if project_id else "UNASSIGNED",
            )
        self._db_write_status = f"OK ({len(stat_ids)} window(s) saved at {ts.ist_timestamp})"
        self._logger.info("Persisted %d keyboard_stats window(s) to SQLite.", len(stat_ids))
        return stat_ids
