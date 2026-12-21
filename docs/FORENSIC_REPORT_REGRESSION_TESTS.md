# Forensic Report Regression Tests

## Test Suite Execution Summary
- **Command:** `.\.venv\Scripts\python.exe -m pytest -v`
- **Total Tests:** `62`
- **Passed:** `62`
- **Failed:** `0`
- **Skipped:** `0`
- **Duration:** `180.85s` (`0:03:00`)

## Regression Test Matrix (`tests/test_forensic_report_reconciliation.py`)

| Test Function | Scenario Verified | Result |
| :--- | :--- | :--- |
| `test_1_keyboard_events_and_app_usage_reconcile` | Keyboard events for `python.exe` (283) and `Antigravity.exe` (148) with valid `application_usage` intervals (`180.0s`, `120.0s`) reconcile in MD and TXT without returning 0 intervals. | PASS |
| `test_2_active_session_duration_not_zero` | `ACTIVE` session started 4 minutes prior computes `>= 230.0s` provisional duration and renders `ACTIVE / PROVISIONAL` in MD and TXT. | PASS |
| `test_3_midnight_ist_rollover` | `2026-12-20T18:29:51+00:00` (`2026-12-20 23:59:51 IST`) to `2026-12-20T18:33:51+00:00` (`2026-12-21 00:03:51 IST`) computes `240.0s` with `ACTIVE / PROVISIONAL`. | PASS |
| `test_4_document_text_events_in_all_formats` | Empty state emits `"NO AUTHORIZED DOCUMENT TEXT EVENTS RECORDED."`; populated `document_text_events` appear in MD, TXT, and valid PDF output. | PASS |
| `test_5_missing_integrations_not_verified_zero` | Disabled AI integration reports `INTEGRATION NOT ENABLED` rather than `VERIFIED ZERO`. | PASS |
| `test_6_and_7_per_key_and_app_totals_reconcile` | Per-key counts and application-level keyboard totals reconcile (`DATABASE_RECONCILIATION=PASS`, `overall_health=HEALTHY`). | PASS |
| `test_8_all_25_sections_unique_and_sequential` | `SECTION_COMPLETENESS=PASS`, `section_count=25` (`2..25` + Cover), and Markdown headings `1..11` are unique and sequential. | PASS |
| `test_9_no_essential_truncation_in_md_txt` | Long terminal source and command strings appear intact in both `Forensic_Report.md` and `Forensic_Report.txt`. | PASS |
| `test_10_last_updated_degraded_when_reconciliation_fails` | Mismatched `keyboard_stats` totals trigger `DATABASE_RECONCILIATION=FAIL` and `status=DEGRADED` in `Last_Updated.txt`. | PASS |
| `test_11_repository_identity_verification` | `verify_repository_identity()` returns `NONE`, `LOCAL_ONLY (NO REMOTE)`, `VERIFIED`, and `UNVERIFIED` accurately. | PASS |
| `test_12_pdf_md_txt_consistent_evidence_and_hashes` | All 7 validation checks pass (`HEALTHY`), and `Last_Updated.txt` SHA-256 digests match `Forensic_Report.pdf`, `Forensic_Report.md`, and `Forensic_Report.txt`. | PASS |
