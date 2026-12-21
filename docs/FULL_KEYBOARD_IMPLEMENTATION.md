# Full-Size Keyboard Visualization & Analytics Implementation

## Architecture
- **Shared 104/105-Key Layout & Filtered Analytics (`src/gdfo/monitoring/keyboard_layout.py`)**
  - Defines `KeySpec(key_id, label, group, x, y, w, h)` for all **104 ANSI** (and **105 ISO** with `ISO_BS`) Windows physical keys across 5 clusters:
    - **Function Row**: `ESC`, `F1`–`F12`, `PRTSCR`, `SCRLK`, `PAUSE`
    - **Main Typing Section**: `0`–`9`, `A`–`Z`, symbol keys (`` ` ``, `-`, `=`, `[`, `]`, `\`, `;`, `'`, `,`, `.`, `/`), `BACKSPACE`, `TAB`, `CAPS`, `ENTER`, `LSHIFT`/`RSHIFT`, `LCTRL`/`RCTRL`, `LALT`/`RALT`, `LWIN`/`RWIN`, `APPS`, `SPACE`
    - **Navigation Cluster**: `INSERT`, `HOME`, `PGUP`, `DELETE`, `END`, `PGDN`
    - **Arrow Cluster**: `UP`, `DOWN`, `LEFT`, `RIGHT`
    - **Numeric Keypad**: `NUMLOCK`, `NUMPAD_DIV`, `NUMPAD_MUL`, `NUMPAD_SUB`, `NUMPAD_ADD` (2u tall), `NUMPAD_0` (2u wide), `NUMPAD_1`–`NUMPAD_9`, `NUMPAD_DEC`, `NUMPAD_ENTER` (2u tall)
  - Implements `query_filtered_keyboard_analytics()` for `session_id`, `date_ist`, and `app_name` filtering and per-key drilldown (`first_ist`, `last_ist`, `app_dist`, `session_dist`).

- **Virtual-Key & Extended Flag Identification (`src/gdfo/monitoring/keyboard_analytics.py`)**
  - `WH_KEYBOARD_LL` `_low_level_handler` passes `is_extended = bool(kb.flags & 0x01)` to distinguish Main `ENTER` (`0x0D`, `is_extended=False`) from `NUMPAD_ENTER` (`0x0D`, `is_extended=True`).
  - `classify_vk_code()` preserves Left vs Right modifiers (`LCTRL`/`RCTRL`, `LALT`/`RALT`, `LSHIFT`/`RSHIFT`, `LWIN`/`RWIN`, `APPS`), all Numpad keys (`NUMPAD_0`–`NUMPAD_9`, `NUMPAD_DEC`, `NUMPAD_DIV`, `NUMPAD_MUL`, `NUMPAD_SUB`, `NUMPAD_ADD`, `NUMLOCK`), `PRTSCR`, `SCRLK`, `PAUSE`, `INSERT`–`PGDN`, and maps unidentified keys to `UNKNOWN`.
  - Auto-repeat tracking uses `(vk_code, is_extended)` so held-key repeats increment `repeat_events` without inflating `total_keys` or `distinct_keys`.

- **Interactive Dashboard (`src/gdfo/ui/keyboard_widget.py`, `src/gdfo/ui/main_window.py`)**
  - `FullKeyboardWidget` renders every physical keycap inside a `QScrollArea` (horizontal scroll on smaller screens) with 5-tier heat colors (`Zero`, `Low`, `Medium`, `High`, `Highest`), visible legend, optional `%` toggle, `104-Key ANSI / 105-Key ISO` toggle, and click-to-inspect key detail panel.

- **Dedicated Landscape PDF + MD/TXT Reporting (`src/gdfo/reporting/pdf_generator.py`)**
  - Uses `LandscapeBody` (`landscape(A4)`) in Section 7 so the complete 105-key ANSI (with physical `Fn` key) heatmap and section breakdown (`FUNCTION`, `MAIN_TYPING`, `NAVIGATION`, `ARROWS`, `NUMPAD`, `MODIFIER`, `UNKNOWN`) fit cleanly on a single dedicated landscape page without splitting.
  - Synchronizes PDF, Markdown, and TXT outputs from the same `query_filtered_keyboard_analytics()` snapshot.

## Physical `Fn` Key & Function Layer Analytics
- **Physical `FN` Keycap**: Placed on the bottom modifier row (`1.25u` width) in both `105-key ANSI` and `106-key ISO` layouts.
- **Function Layer Combination Tracking (`FN_COMBO_KEYS`)**:
  - `FN+F1` through `FN+F12`
  - `FN+UP`, `FN+DOWN`, `FN+LEFT`, `FN+RIGHT`
  - `FN+HOME`, `FN+END`, `FN+PGUP`, `FN+PGDN`, `FN+INSERT`, `FN+DELETE`
  - `FN+NUMLOCK`, `FN+NUMPAD_DIV`, `FN+NUMPAD_MUL`, `FN+NUMPAD_SUB`, `FN+NUMPAD_ADD`, `FN+NUMPAD_DEC`, `FN+NUMPAD_ENTER`, `FN+NUMPAD_0`–`FN+NUMPAD_9`
  - Zero-count combinations remain visible in the UI Function Layer table and in PDF/Markdown/TXT reports.
- **Windows Hardware Limitation (Verified on Local Machine)**:
  - `Get-PnpDevice -Class Keyboard` on this machine reports `Standard PS/2 Keyboard (ACPI\10251758\4&2B66A051&0)` and `HID Keyboard Device (HID\VID_1EA7&PID_0066&MI_00\8&23B7C63D&0&0000)`.
  - On standard Windows laptop keyboards, the `Fn` key is intercepted by the keyboard firmware / Embedded Controller (EC) and does not emit a standard Win32 `WH_KEYBOARD_LL` Virtual-Key event.
  - Accordingly, `detect_fn_hardware_capability(None)` reports `PRESENT — NOT DETECTABLE`, the `FN` keycap displays `Fn\nN/D`, Function Layer entries display `NOT DETECTABLE` when unexposed, and `Fn` combinations are **never** inferred from ordinary `F1–F12` presses or fabricated. When an OEM/configured `fn_vk_code` is provided, `KeyboardAnalyticsCollector` tracks `FN` and `FN+<KEY>` counts and last-used IST timestamps directly.

## Regression Suite
- `.\.venv\Scripts\python.exe -m pytest -v`: **29 passed in 14.33s** (`0 failed`, `0 skipped`), including `tests/test_fn_layer_tracking.py` and `tests/test_full_keyboard_visualization.py`.
