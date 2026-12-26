"""Complete 104/105-key Windows keyboard geometry, grouping, and filtered DB analytics."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from gdfo.db.database import ForensicsDatabase


@dataclass(frozen=True, slots=True)
class KeySpec:
    """Physical key geometry in standard keyboard units (1u = standard alpha key)."""

    key_id: str
    label: str
    group: str  # FUNCTION | MAIN_TYPING | NAVIGATION | ARROWS | NUMPAD | MODIFIER
    x: float
    y: float
    w: float = 1.0
    h: float = 1.0


def build_windows_keyboard_layout(iso_105: bool = False) -> list[KeySpec]:
    """Return exact 104-key ANSI (or 105-key ISO) Windows keyboard layout coordinates."""
    keys: list[KeySpec] = []

    # Row 0 (y=0.0): Function row (Main block x=0..15, Nav x=15.5..18.5)
    keys.append(KeySpec("ESC", "ESC", "FUNCTION", 0.0, 0.0, 1.0, 1.0))
    for i in range(4):
        keys.append(KeySpec(f"F{i+1}", f"F{i+1}", "FUNCTION", 2.0 + i * 1.0, 0.0))
    for i in range(4):
        keys.append(KeySpec(f"F{i+5}", f"F{i+5}", "FUNCTION", 6.5 + i * 1.0, 0.0))
    for i in range(4):
        keys.append(KeySpec(f"F{i+9}", f"F{i+9}", "FUNCTION", 11.0 + i * 1.0, 0.0))
    keys.append(KeySpec("PRTSCR", "PrtSc", "FUNCTION", 15.5, 0.0))
    keys.append(KeySpec("SCRLK", "ScrLk", "FUNCTION", 16.5, 0.0))
    keys.append(KeySpec("PAUSE", "Pause", "FUNCTION", 17.5, 0.0))

    # Row 1 (y=1.35): Number row + Nav top + Numpad top
    num_row = ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="]
    for i, k in enumerate(num_row):
        keys.append(KeySpec(k, k, "MAIN_TYPING", float(i), 1.35))
    keys.append(KeySpec("BACKSPACE", "Bksp", "MAIN_TYPING", 13.0, 1.35, 2.0, 1.0))

    keys.append(KeySpec("INSERT", "Ins", "NAVIGATION", 15.5, 1.35))
    keys.append(KeySpec("HOME", "Home", "NAVIGATION", 16.5, 1.35))
    keys.append(KeySpec("PGUP", "PgUp", "NAVIGATION", 17.5, 1.35))

    keys.append(KeySpec("NUMLOCK", "Num", "NUMPAD", 19.0, 1.35))
    keys.append(KeySpec("NUMPAD_DIV", "/", "NUMPAD", 20.0, 1.35))
    keys.append(KeySpec("NUMPAD_MUL", "*", "NUMPAD", 21.0, 1.35))
    keys.append(KeySpec("NUMPAD_SUB", "-", "NUMPAD", 22.0, 1.35))

    # Row 2 (y=2.35): QWERTY row + Nav bottom + Numpad 7-9 & tall +
    keys.append(KeySpec("TAB", "Tab", "MAIN_TYPING", 0.0, 2.35, 1.5, 1.0))
    qwerty = ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]"]
    for i, k in enumerate(qwerty):
        keys.append(KeySpec(k, k, "MAIN_TYPING", 1.5 + i, 2.35))
    keys.append(KeySpec("\\", "\\", "MAIN_TYPING", 13.5, 2.35, 1.5, 1.0))

    keys.append(KeySpec("DELETE", "Del", "NAVIGATION", 15.5, 2.35))
    keys.append(KeySpec("END", "End", "NAVIGATION", 16.5, 2.35))
    keys.append(KeySpec("PGDN", "PgDn", "NAVIGATION", 17.5, 2.35))

    keys.append(KeySpec("NUMPAD_7", "N7", "NUMPAD", 19.0, 2.35))
    keys.append(KeySpec("NUMPAD_8", "N8", "NUMPAD", 20.0, 2.35))
    keys.append(KeySpec("NUMPAD_9", "N9", "NUMPAD", 21.0, 2.35))
    keys.append(KeySpec("NUMPAD_ADD", "+", "NUMPAD", 22.0, 2.35, 1.0, 2.0))

    # Row 3 (y=3.35): Home row + Numpad 4-6
    keys.append(KeySpec("CAPS", "Caps", "MAIN_TYPING", 0.0, 3.35, 1.75, 1.0))
    home = ["A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'"]
    for i, k in enumerate(home):
        keys.append(KeySpec(k, k, "MAIN_TYPING", 1.75 + i, 3.35))
    keys.append(KeySpec("ENTER", "Enter", "MAIN_TYPING", 12.75, 3.35, 2.25, 1.0))

    keys.append(KeySpec("NUMPAD_4", "N4", "NUMPAD", 19.0, 3.35))
    keys.append(KeySpec("NUMPAD_5", "N5", "NUMPAD", 20.0, 3.35))
    keys.append(KeySpec("NUMPAD_6", "N6", "NUMPAD", 21.0, 3.35))

    # Row 4 (y=4.35): Bottom alpha row + Up arrow + Numpad 1-3 & tall Enter
    if iso_105:
        keys.append(KeySpec("LSHIFT", "LShift", "MODIFIER", 0.0, 4.35, 1.25, 1.0))
        keys.append(KeySpec("ISO_BS", "<>", "MAIN_TYPING", 1.25, 4.35, 1.0, 1.0))
        z_start = 2.25
    else:
        keys.append(KeySpec("LSHIFT", "LShift", "MODIFIER", 0.0, 4.35, 2.25, 1.0))
        z_start = 2.25
    bottom = ["Z", "X", "C", "V", "B", "N", "M", ",", ".", "/"]
    for i, k in enumerate(bottom):
        keys.append(KeySpec(k, k, "MAIN_TYPING", z_start + i, 4.35))
    keys.append(KeySpec("RSHIFT", "RShift", "MODIFIER", 12.25, 4.35, 2.75, 1.0))

    keys.append(KeySpec("UP", "Up", "ARROWS", 16.5, 4.35))

    keys.append(KeySpec("NUMPAD_1", "N1", "NUMPAD", 19.0, 4.35))
    keys.append(KeySpec("NUMPAD_2", "N2", "NUMPAD", 20.0, 4.35))
    keys.append(KeySpec("NUMPAD_3", "N3", "NUMPAD", 21.0, 4.35))
    keys.append(KeySpec("NUMPAD_ENTER", "NEnt", "NUMPAD", 22.0, 4.35, 1.0, 2.0))

    # Row 5 (y=5.35): Bottom modifier row (with physical Fn key) + Left/Down/Right + Numpad 0 & Decimal
    keys.append(KeySpec("LCTRL", "LCtrl", "MODIFIER", 0.0, 5.35, 1.25, 1.0))
    keys.append(KeySpec("LWIN", "LWin", "MODIFIER", 1.25, 5.35, 1.0, 1.0))
    keys.append(KeySpec("LALT", "LAlt", "MODIFIER", 2.25, 5.35, 1.25, 1.0))
    keys.append(KeySpec("SPACE", "Space", "MAIN_TYPING", 3.5, 5.35, 5.5, 1.0))
    keys.append(KeySpec("RALT", "RAlt", "MODIFIER", 9.0, 5.35, 1.0, 1.0))
    keys.append(KeySpec("FN", "Fn", "MODIFIER", 10.0, 5.35, 1.25, 1.0))
    keys.append(KeySpec("RWIN", "RWin", "MODIFIER", 11.25, 5.35, 1.25, 1.0))
    keys.append(KeySpec("APPS", "Menu", "MODIFIER", 12.5, 5.35, 1.25, 1.0))
    keys.append(KeySpec("RCTRL", "RCtrl", "MODIFIER", 13.75, 5.35, 1.25, 1.0))

    keys.append(KeySpec("LEFT", "Left", "ARROWS", 15.5, 5.35))
    keys.append(KeySpec("DOWN", "Down", "ARROWS", 16.5, 5.35))
    keys.append(KeySpec("RIGHT", "Right", "ARROWS", 17.5, 5.35))

    keys.append(KeySpec("NUMPAD_0", "N0", "NUMPAD", 19.0, 5.35, 2.0, 1.0))
    keys.append(KeySpec("NUMPAD_DEC", "N.", "NUMPAD", 21.0, 5.35))

    return keys


LAYOUT_104: list[KeySpec] = build_windows_keyboard_layout(iso_105=False)
KEY_SPEC_BY_ID: dict[str, KeySpec] = {k.key_id: k for k in LAYOUT_104}

FN_TARGET_KEYS: tuple[str, ...] = (
    *(f"F{i}" for i in range(1, 13)),
    "UP",
    "DOWN",
    "LEFT",
    "RIGHT",
    "HOME",
    "END",
    "PGUP",
    "PGDN",
    "INSERT",
    "DELETE",
    "NUMLOCK",
    "NUMPAD_DIV",
    "NUMPAD_MUL",
    "NUMPAD_SUB",
    "NUMPAD_ADD",
    "NUMPAD_DEC",
    "NUMPAD_ENTER",
    *(f"NUMPAD_{i}" for i in range(10)),
)
FN_COMBO_KEYS: tuple[str, ...] = tuple(f"FN+{k}" for k in FN_TARGET_KEYS)


def detect_fn_hardware_capability(fn_vk_code: int | None = None) -> tuple[bool, str]:
    """Report whether Fn key state is exposed by Windows/OEM hardware."""
    if fn_vk_code is not None:
        return True, f"DETECTABLE (Configured OEM Fn VK=0x{fn_vk_code:02X})"
    return (
        False,
        "PRESENT — NOT DETECTABLE (Handled by laptop keyboard firmware / Embedded Controller; not exposed via Win32 WH_KEYBOARD_LL)",
    )


def format_function_layer_display(
    fn_count: int,
    f1_12_count: int,
    fn_combos: dict[str, int],
    fn_combo_last_ist: dict[str, str],
    fn_detectable: bool,
    fn_supported: bool = True,
) -> tuple[list[str], list[tuple[str, int, str]]]:
    """Return (status_lines, active_combo_rows) following Cases A-D without 39-row clutter."""
    if not fn_supported:
        return ["Function Layer Detection: UNSUPPORTED"], []

    active_rows = [
        (c, int(fn_combos.get(c, 0)), fn_combo_last_ist.get(c, "-"))
        for c in FN_COMBO_KEYS
        if int(fn_combos.get(c, 0)) > 0
    ]
    effective_det = fn_detectable or fn_count > 0 or len(active_rows) > 0
    if not effective_det:
        return [
            "Physical Fn key: PRESENT — NOT DETECTABLE",
            "Reason: Hardware firmware does not expose Fn events to Windows.",
        ], []

    if active_rows:
        return [
            f"Physical Fn key: DETECTED ({fn_count}) | F1-F12: {f1_12_count} | Recorded Fn Combinations: {len(active_rows)}"
        ], active_rows

    return [
        f"Physical Fn key: DETECTED ({fn_count}) | F1-F12: {f1_12_count}",
        "No Fn combinations recorded in this session.",
    ], []

# Map legacy generic modifier labels if present in older DB rows
_LEGACY_ALIASES: dict[str, str] = {
    "CTRL": "LCTRL",
    "ALT": "LALT",
    "SHIFT": "LSHIFT",
    "WIN": "LWIN",
}


_POSIX_SYMBOL_CHARS: frozenset[str] = frozenset(
    ".,;'/" + "[]\\-=`!@#$%^&*()_+{}|:\"<>?~"
)
_POSIX_MAIN_TYPING_KEYS: frozenset[str] = frozenset(
    {"key.space", "space", "key.backspace", "backspace", "key.tab", "tab", "key.enter", "enter", "key.return"}
)
_POSIX_FUNCTION_KEYS: frozenset[str] = frozenset(
    {"key.esc", "key.escape", *(f"key.f{i}" for i in range(1, 13))}
)
_POSIX_ARROW_KEYS: frozenset[str] = frozenset(
    {"key.up", "key.down", "key.left", "key.right"}
)
_POSIX_NAVIGATION_KEYS: frozenset[str] = frozenset(
    {"key.home", "key.end", "key.page_up", "key.page_down", "key.insert", "key.delete"}
)
_POSIX_MODIFIER_KEYS: frozenset[str] = frozenset(
    {
        "key.shift",
        "key.shift_l",
        "key.shift_r",
        "key.ctrl",
        "key.ctrl_l",
        "key.ctrl_r",
        "key.alt",
        "key.alt_l",
        "key.alt_r",
        "key.alt_gr",
        "key.cmd",
        "key.cmd_l",
        "key.cmd_r",
    }
)
_POSIX_NUMPAD_KEYS: frozenset[str] = frozenset({"key.num_lock"})


def normalize_posix_key(key: Any) -> str:
    """Normalize a pynput Key/KeyCode (or compatible stub/string) into a canonical POSIX key_id."""
    if key is None or isinstance(key, bool):
        return "UNKNOWN"

    char_attr = getattr(key, "char", None)
    if isinstance(char_attr, str) and char_attr:
        if char_attr == " ":
            return "Key.space"
        if char_attr == "\t":
            return "Key.tab"
        if char_attr in ("\n", "\r"):
            return "Key.enter"
        if char_attr == "\x08":
            return "Key.backspace"
        if len(char_attr) == 1:
            return char_attr

    name_attr = getattr(key, "name", None)
    if isinstance(name_attr, str) and name_attr.strip():
        return f"Key.{name_attr.strip().lower()}"

    if isinstance(key, str):
        token = key.strip()
        if len(token) >= 3 and ((token[0] == "'" and token[-1] == "'") or (token[0] == '"' and token[-1] == '"')):
            token = token[1:-1]
        if not token:
            return "UNKNOWN"
        low = token.lower()
        if low.startswith("key."):
            return f"Key.{low[4:]}"
        if low in ("space", "backspace", "tab", "enter", "return"):
            return f"Key.{low}"
        return token

    try:
        raw = str(key).strip()
    except TypeError:
        return "UNKNOWN"
    if raw.startswith("Key."):
        return f"Key.{raw[4:].lower()}"
    return "UNKNOWN"


def key_group_for_id(key_id: str) -> str:
    """Return canonical keyboard section group for a Windows or POSIX key_id."""
    # Existing Windows key IDs (unchanged)
    spec = KEY_SPEC_BY_ID.get(key_id)
    if spec is not None:
        return spec.group
    if key_id in ("CTRL", "ALT", "SHIFT", "WIN", "FN", "LCTRL", "RCTRL", "LALT", "RALT", "LSHIFT", "RSHIFT", "LWIN", "RWIN", "APPS"):
        return "MODIFIER"
    if key_id.startswith("NUMPAD_") or key_id == "NUMLOCK":
        return "NUMPAD"
    if key_id in ("PRTSCR", "SCRLK", "PAUSE", "ESC") or (key_id.startswith("F") and key_id[1:].isdigit()):
        return "FUNCTION"
    if key_id in ("INSERT", "HOME", "PGUP", "DELETE", "END", "PGDN"):
        return "NAVIGATION"
    if key_id in ("UP", "DOWN", "LEFT", "RIGHT"):
        return "ARROWS"
    if key_id in ("UNKNOWN", "OTHER", "IME"):
        return "UNKNOWN"

    # POSIX key IDs
    if len(key_id) == 1:
        ch = key_id
        if ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9") or ch in _POSIX_SYMBOL_CHARS:
            return "MAIN_TYPING"
        return "UNKNOWN"

    low = key_id.lower()
    if low in _POSIX_MAIN_TYPING_KEYS:
        return "MAIN_TYPING"
    if low in _POSIX_FUNCTION_KEYS:
        return "FUNCTION"
    if low in _POSIX_ARROW_KEYS:
        return "ARROWS"
    if low in _POSIX_NAVIGATION_KEYS:
        return "NAVIGATION"
    if low in _POSIX_MODIFIER_KEYS:
        return "MODIFIER"
    if low in _POSIX_NUMPAD_KEYS or low.startswith("key.numpad"):
        return "NUMPAD"
    return "UNKNOWN"


@dataclass(slots=True)
class FilteredKeyboardAnalytics:
    """Aggregated keyboard analytics computed from persisted SQLite records."""

    total_keys: int
    distinct_keys: int
    repeat_events: int
    avg_kpm: float
    active_typing_seconds: float
    per_key_counts: dict[str, int]
    group_counts: dict[str, int]
    shortcut_counts: dict[str, int]
    app_counts: dict[str, int]
    session_counts: dict[str, int]
    key_first_ist: dict[str, str]
    key_last_ist: dict[str, str]
    key_app_dist: dict[str, dict[str, int]]
    key_session_dist: dict[str, dict[str, int]]
    fn_combos: dict[str, int]
    fn_combo_last_ist: dict[str, str]


def query_filtered_keyboard_analytics(
    db: ForensicsDatabase,
    session_id: str | None = None,
    date_ist: str | None = None,
    app_name: str | None = None,
) -> FilteredKeyboardAnalytics:
    """Compute full keyboard analytics and per-key drilldown from SQLite with optional filters."""
    clauses: list[str] = []
    params: list[Any] = []
    if session_id:
        clauses.append("session_id = ?")
        params.append(session_id)
    if date_ist:
        clauses.append("window_ist LIKE ?")
        params.append(f"{date_ist}%")
    if app_name:
        clauses.append("app_name = ?")
        params.append(app_name)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    kb_rows = db.fetch_all(
        f"SELECT * FROM keyboard_stats {where_sql} ORDER BY window_start_utc ASC",
        tuple(params),
    )

    per_key: dict[str, int] = {}
    group_counts: dict[str, int] = {
        "FUNCTION": 0,
        "MAIN_TYPING": 0,
        "NAVIGATION": 0,
        "ARROWS": 0,
        "NUMPAD": 0,
        "MODIFIER": 0,
        "UNKNOWN": 0,
    }
    shortcuts: dict[str, int] = {}
    app_counts: dict[str, int] = {}
    session_counts: dict[str, int] = {}
    key_first_ist: dict[str, str] = {}
    key_last_ist: dict[str, str] = {}
    key_app_dist: dict[str, dict[str, int]] = {}
    key_session_dist: dict[str, dict[str, int]] = {}
    fn_combos: dict[str, int] = {k: 0 for k in FN_COMBO_KEYS}
    fn_combo_last_ist: dict[str, str] = {}

    total_keys = 0
    repeat_events = 0
    active_typing_seconds = 0.0
    kpm_values: list[float] = []

    for row in kb_rows:
        t_keys = int(row["total_keys"] or 0)
        total_keys += t_keys
        repeat_events += int(row.get("repeat_events") or 0)
        active_typing_seconds += float(row.get("active_typing_seconds") or 0.0)
        kpm_values.append(float(row.get("keys_per_minute") or 0.0))

        an = str(row["app_name"])
        app_counts[an] = app_counts.get(an, 0) + t_keys
        sid = str(row.get("session_id") or "UNASSIGNED")
        session_counts[sid] = session_counts.get(sid, 0) + t_keys

        win_ist = str(row.get("window_ist") or "")
        for sc_k, sc_v in json.loads(row["shortcut_counts_json"] or "{}").items():
            cnt_sc = int(sc_v)
            shortcuts[sc_k] = shortcuts.get(sc_k, 0) + cnt_sc
            if sc_k.startswith("FN+") and cnt_sc > 0:
                fn_combos[sc_k] = fn_combos.get(sc_k, 0) + cnt_sc
                if win_ist and (sc_k not in fn_combo_last_ist or win_ist > fn_combo_last_ist[sc_k]):
                    fn_combo_last_ist[sc_k] = win_ist

        for raw_k, raw_v in json.loads(row["heatmap_json"] or "{}").items():
            cnt = int(raw_v)
            if cnt <= 0:
                continue
            per_key[raw_k] = per_key.get(raw_k, 0) + cnt
            grp = key_group_for_id(raw_k)
            group_counts[grp] = group_counts.get(grp, 0) + cnt
            if win_ist:
                if raw_k not in key_first_ist or win_ist < key_first_ist[raw_k]:
                    key_first_ist[raw_k] = win_ist
                if raw_k not in key_last_ist or win_ist > key_last_ist[raw_k]:
                    key_last_ist[raw_k] = win_ist
            key_app_dist.setdefault(raw_k, {})[an] = key_app_dist.get(raw_k, {}).get(an, 0) + cnt
            key_session_dist.setdefault(raw_k, {})[sid] = key_session_dist.get(raw_k, {}).get(sid, 0) + cnt

    avg_kpm = round(sum(kpm_values) / len(kpm_values), 2) if kpm_values else 0.0
    distinct_keys = len(per_key)

    return FilteredKeyboardAnalytics(
        total_keys=total_keys,
        distinct_keys=distinct_keys,
        repeat_events=repeat_events,
        avg_kpm=avg_kpm,
        active_typing_seconds=round(active_typing_seconds, 1),
        per_key_counts=per_key,
        group_counts=group_counts,
        shortcut_counts=shortcuts,
        app_counts=app_counts,
        session_counts=session_counts,
        key_first_ist=key_first_ist,
        key_last_ist=key_last_ist,
        key_app_dist=key_app_dist,
        key_session_dist=key_session_dist,
        fn_combos=fn_combos,
        fn_combo_last_ist=fn_combo_last_ist,
    )
