# TEST_REPORT.md — Game Development Forensics OS

## Test Execution Summary
- **Command**: `.\.venv\Scripts\python.exe -m pytest -v`
- **Python**: `3.12.15` (Windows 10/11)
- **Result**: **20 passed in 20.61s** (0 failed, 0 skipped)

## Test Suite Breakdown

| Test File | Test Case | Outcome |
| :--- | :--- | :--- |
| `tests/test_accuracy_repairs.py` | `test_keyboard_auto_repeat_not_inflating_total_keys` | PASSED |
| `tests/test_accuracy_repairs.py` | `test_timestamp_midnight_ist_conversion_and_clock_skew` | PASSED |
| `tests/test_accuracy_repairs.py` | `test_project_attribution_monorepo_and_unassigned` | PASSED |
| `tests/test_accuracy_repairs.py` | `test_file_monitor_ignores_temp_and_unchanged_hash` | PASSED |
| `tests/test_accuracy_repairs.py` | `test_database_dedup_concurrency_and_rollback` | PASSED |
| `tests/test_accuracy_repairs.py` | `test_historical_dedup_and_pdf_reconciliation` | PASSED |
| `tests/test_all_13_modules.py` | `test_ide_terminal_ai_and_db_backup_restore` | PASSED |
| `tests/test_all_13_modules.py` | `test_all_13_navigation_pages_open_and_refresh` | PASSED |
| `tests/test_instant_keyboard_tracking.py` | `test_instant_keyboard_tracking_all_10_scenarios` | PASSED |
| `tests/test_keyboard_analytics.py` | `test_system_wide_tracking_and_credential_suspension` | PASSED |
| `tests/test_migrations.py` | `test_all_required_tables_exist` | PASSED |
| `tests/test_project_discovery.py` | `test_multi_engine_discovery_and_non_game_rejection` | PASSED |
| `tests/test_git_manager.py` | `test_separate_and_shared_repo_detection` | PASSED |
| `tests/test_session_manager.py` | `test_session_lifecycle_and_crash_recovery` | PASSED |
| `tests/test_file_monitor.py` | `test_live_file_monitor_records_changes` | PASSED |
| `tests/test_keyboard_analytics.py` | `test_keyboard_consent_and_allowlist_aggregation` | PASSED |
| `tests/test_code_diff_and_history.py` | `test_code_diff_and_historical_investigation` | PASSED |
| `tests/test_pdf_generator.py` | `test_consolidated_pdf_contains_all_25_sections` | PASSED |
| `tests/test_github_publisher.py` | `test_separate_repo_publishing_and_approval_gate` | PASSED |
| `tests/test_github_publisher.py` | `test_shared_repo_publishing_commits_multiple_games_together` | PASSED |
| `tests/test_security_and_privacy.py` | `test_secret_scanner_detects_tokens_and_privacy_blocks_raw_text` | PASSED |

## Additional Smoke Checks
- `.\.venv\Scripts\python.exe -m gdfo.main --headless-check` -> Exited with code 0 (`Headless check passed.`).
- PySide6 `ForensicsMainWindow` live tracking flow -> `GUI_INSTANT_KB_FLOW_OK` (`KEYBOARD TRACKING ACTIVE`, `KEYBOARD TRACKING PAUSED`, `KEYBOARD TRACKING STOPPED`, `Total Key Presses: 1`, `WH_KEYBOARD_LL` hook installed without admin privileges).
- Sample Consolidated PDF generation -> Generated `SAMPLE-PROJECT-37D613_COMPLETE_FORENSIC_REPORT.pdf` (6 pages, 25 sections).
