# PHASE2_E2E_TEST_REPORT.md — Real Windows E2E Validation

**Test Environment**: Windows (`win32`), Python `3.12.15`, `pytest 9.2.0`, workspace `d:\KEYLOCGER`  
**Overall Automated Suite**: `.\.venv\Scripts\python.exe -m pytest -v` → **22 passed in 28.64s**

| Test ID | Input | Expected Result | Actual Result | Status | Evidence Location |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `P2-KB-01` | Real `WH_KEYBOARD_LL` hook start, pause, resume, stop (no admin) | Hook installs (`HEALTHY (WH_KEYBOARD_LL)`), pauses, resumes, stops cleanly | Observed `is_running=True`, `HEALTHY (WH_KEYBOARD_LL)`, pause/resume/stop verified | **PASS** | `tests/test_phase2_e2e_validation.py::test_phase2_windows_hook_lifecycle_and_isolated_clock` |
| `P2-KB-02` | OS-level `SendInput` / `keybd_event` injection into `notepad.exe` from headless agent shell | `SendInput` injects keystrokes across desktop apps for automated E2E capture | `SendInput` returned `0` in non-interactive background agent shell (`GetForegroundWindow() == None`) | **BLOCKED** | Non-interactive shell session isolation (requires interactive desktop session) |
| `P2-KB-03` | Held-key auto-repeat simulation (`3` down events before release) | Distinct `total_keys == 1`, `repeat_events == 2` | `total_keys == 1`, `repeat_events == 2` | **PASS** | `tests/test_accuracy_repairs.py::test_keyboard_auto_repeat_not_inflating_total_keys` |
| `P2-PRJ-01` | 2 separate repos (`RepoA`, `RepoB`) + 1 monorepo (`GameC`, `GameD`) + real Watchdog ops | Each file attributed to exact `project_id` & `repo_id`; unrelated app marked `UNASSIGNED` | All 4 projects matched; `RepoA`/`RepoB`=`SEPARATE`, `GameC`/`GameD`=`SHARED`; Chrome=`UNASSIGNED` | **PASS** | `tests/test_phase2_e2e_validation.py::test_phase2_4_projects_watchdog_attribution_and_pdf_reconciliation` |
| `P2-FM-01` | Create, modify, rapid consecutive save, unchanged save, `*.tmp`, rename, delete, >25MB file | Temp & unchanged saves ignored; >25MB size recorded with `sha256=None`; rename/delete tracked | Exact match in `file_changes` | **PASS** | `tests/test_phase2_e2e_validation.py`, `tests/test_accuracy_repairs.py` |
| `P2-TS-01` | Isolated UTC `18:30:00` -> IST midnight rollover + 20s clock-jump check | IST shows `2026-12-18 00:00:00 IST`; `detect_clock_adjustment()` returns `True` | Verified without modifying OS system clock | **PASS** | `tests/test_phase2_e2e_validation.py`, `tests/test_accuracy_repairs.py` |
| `P2-PDF-01` | Generate 4 consolidated 25-section PDFs + `UNASSIGNED` event in DB | PDFs generated; `reconciliation_totals` match SQLite and exclude `UNASSIGNED` | Exact match for all 4 games | **PASS** | `tests/test_phase2_e2e_validation.py`, `tests/test_accuracy_repairs.py` |
