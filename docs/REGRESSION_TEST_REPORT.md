# Regression Test Report

## Full Suite Execution
- **Command:** `.\.venv\Scripts\python.exe -m pytest -v`
- **Total Tests:** `22`
- **Passed:** `22`
- **Failed:** `0`
- **Skipped:** `0`
- **Duration:** `10.72s`

## Verification Coverage

| Test File | Tests | Scope Verified | Result |
| :--- | :--- | :--- | :--- |
| `tests/test_cleanup_and_global_gdfo.py` | 4 | Startup without project registration (`--headless-check`), global keyboard & app tracking, PDF/MD/TXT consistency, removed modules raise `ModuleNotFoundError`, `NAV_ITEMS` has 8 clean pages, `--hook-commit` removed, all 8 UI pages open cleanly | PASS |
| `tests/test_migrations.py` | 2 | Preserved tables exist, all 11 obsolete tables dropped, v8-to-v9 upgrade creates `.pre_v9_cleanup.bak` and preserves existing `sessions` and `keyboard_stats` rows | PASS |
| `tests/test_forensic_report_reconciliation.py` | 10 | App usage reconciliation, active session duration (`ACTIVE / PROVISIONAL`), midnight IST rollover, document text events in PDF/MD/TXT, `INTEGRATION NOT ENABLED`, per-key & app keyboard reconciliation, 14 sequential sections, no truncation, `DEGRADED` on reconciliation failure, SHA-256 hash consistency | PASS |
| `tests/test_instant_keyboard_tracking.py` | 1 | Instant start, key events, shortcuts, pause/resume, stop, DB persistence across restart, PDF report generation | PASS |
| `tests/test_pdf_generator.py` | 1 | Consolidated 14-section PDF/MD/TXT generation without obsolete sections | PASS |
| `tests/test_file_monitor.py` | 1 | Watchdog file monitoring in global scope | PASS |
| `tests/test_keyboard_analytics.py` | 1 | System-wide keyboard tracking & credential context suspension | PASS |
| `tests/test_security_and_privacy.py` | 1 | Secret scanner & privacy protections | PASS |
| `tests/test_session_manager.py` | 1 | Session lifecycle & crash recovery | PASS |
