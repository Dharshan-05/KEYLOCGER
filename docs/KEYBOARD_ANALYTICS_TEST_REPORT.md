# Keyboard Analytics Test Report

## Full Regression Suite
- **Command:** `.\.venv\Scripts\python.exe -m pytest -v`
- **Total Tests:** `26`
- **Passed:** `26`
- **Failed:** `0`
- **Skipped:** `0`
- **Duration:** `8.51s`

## Full-Size Keyboard Test Coverage (`tests/test_full_keyboard_visualization.py`)

| Test | Verified Behavior | Result |
| :--- | :--- | :--- |
| `test_01_layout_104_and_105_key_completeness` | 104 ANSI keys and 105 ISO keys (`ISO_BS`), including `F1`–`F12`, `PRTSCR`, `SCRLK`, `PAUSE`, `INSERT`–`PGDN`, `UP`/`DOWN`/`LEFT`/`RIGHT`, all 17 Numpad keys, and Left/Right modifiers | PASS |
| `test_02_vk_classification_distinguishes_all_groups_and_unknown` | `0x31` (`1`) vs `0x61` (`NUMPAD_1`), `0x0D` (`ENTER`) vs `0x0D`+extended (`NUMPAD_ENTER`), `0xBE` (`.`) vs `0x6E` (`NUMPAD_DEC`), Left/Right modifiers, Navigation, Arrows, `UNKNOWN` fallback | PASS |
| `test_03_auto_repeat_reconciliation_and_filtered_analytics` | Auto-repeat ignored in distinct/total counts, `total_keys == sum(group_counts) == sum(per_key_counts)`, `app_name` & `session_id` filters, landscape PDF + MD + TXT generation | PASS |
| `test_04_small_screen_keyboard_widget_and_click_selection` | `FullKeyboardWidget` at `640x360` retains all 104 keys inside `QScrollArea`, emits `keySelected` on click, switches to 105-key ISO | PASS |
