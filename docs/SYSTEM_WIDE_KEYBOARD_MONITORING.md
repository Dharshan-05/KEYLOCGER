# SYSTEM_WIDE_KEYBOARD_MONITORING.md — Architecture & Implementation

## Overview
Game Development Forensics OS (`d:\KEYLOCGER`) implements standalone, system-wide Windows keyboard metadata monitoring via `WH_KEYBOARD_LL` (`SetWindowsHookExW`) decoupled from the built-in document editor.

## Architecture
1. **Low-Level Hook Thread (`KeyboardAnalyticsCollector._windows_hook_loop`)**:
   - Captures only `(vkCode, is_key_down, monotonic_ns)` into a lock-free `queue.SimpleQueue` and returns `CallNextHookEx` immediately so Windows `LowLevelHooksTimeout` is never triggered.
2. **Asynchronous Consumer Worker (`_consumer_loop`)**:
   - Resolves foreground window (`process_name`, `pid`, `exe_path`, `window_title_redacted`) via `WindowsAdapter.get_active_window()`.
   - Normalizes L/R modifiers (`Ctrl`, `Alt`, `Shift`, `Win`), detects `VK_PACKET` (`0xE7`) Unicode/Tamil IME input, separates OS auto-repeats (`<= 0.6s` while held) from distinct key presses, and handles sleep/wake gaps (`> 30s`).
3. **Database Persistence (Migration v8)**:
   - `keyboard_events` stores structured per-event metadata (`project_id`, `session_id`, `application_name`, `executable_path`, `process_id`, `key_code`, `key_category`, `event_type`, `is_repeat`, `modifier_state`, `utc_timestamp`, `ist_timestamp`, `attribution_status`, `dedup_key`) batch-flushed asynchronously in `flush()`.
   - `keyboard_stats` stores per-window aggregates (`total_keys`, `keys_per_minute`, `avg_hold_ms`, `repeat_events`, `dropped_events_estimate`, `category_counts_json`, `shortcut_counts_json`, `heatmap_json`).
4. **Packaging Rebuild Note**:
   - Because `src/gdfo/` and `migrations.py` (v8) were updated, any previously built PyInstaller `dist/` executable or Inno Setup installer must be rebuilt (`pyinstaller` + `iscc`) to include Migration v8 and `keyboard_events` support.
