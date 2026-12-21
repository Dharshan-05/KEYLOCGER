# Forensic Report Fix Report

## Summary of Changes

1. **Shared Report Data Model (`src/gdfo/reporting/report_model.py`)**
   - Added `EvidenceAvailability` enum (`EVIDENCE AVAILABLE`, `VERIFIED ZERO`, `NO EVENTS DETECTED`, `INTEGRATION NOT ENABLED`, `DATA NOT AVAILABLE`, `COLLECTION INTERRUPTED`).
   - Added `compute_effective_session_duration()` for `ACTIVE` sessions (`ACTIVE / PROVISIONAL`), handling UTC/IST midnight rollover without fabricating stop timestamps.
   - Added `detect_languages_from_files()` to infer programming languages from actual project source file extensions.
   - Added `validate_reconciliation()` to verify `total_key_presses == sum(per_key_counts)`, `total_key_presses == sum(app_kb_totals)`, and sequential section numbering `2..25`.
   - Added `classify_section_status()` and `verify_repository_identity()`.

2. **Live Application Interval Persistence (`src/gdfo/monitoring/live_monitor.py`)**
   - Updated `_track_app_switch()` and `_flush_active_app()` to insert `application_usage` immediately on app focus and update `end_utc` / `duration_seconds` in-place via `_last_app_usage_id`, preventing 0-interval active sessions and duplicate rows.

3. **Consolidated Report Generator (`src/gdfo/reporting/pdf_generator.py`)**
   - Updated `application_usage` query to include `session_id IN (SELECT session_id FROM sessions WHERE project_id = ?)` and correlated `seen_apps` with `app_kb_totals`, labeling missing intervals `DATA NOT AVAILABLE` rather than fabricating durations.
   - Added `document_text_events` query and rendering across PDF, Markdown, and TXT (with explicit `"NO AUTHORIZED DOCUMENT TEXT EVENTS RECORDED."` when empty).
   - Fixed duplicate section numbers (`2..25` sequential after Cover `1`) and wrapped PDF table cells in `Paragraph` with explicit `colWidths`.
   - Removed truncation (`[:80]`) on Markdown/TXT timeline summaries and document text entries.
   - Added `Forensic_Report.txt` generation and SHA-256 hashing.
   - Updated `Last_Updated.txt` to report all 7 checks (`FILE_GENERATION`, `PDF_INTEGRITY`, `MARKDOWN_INTEGRITY`, `TXT_INTEGRITY`, `DATABASE_RECONCILIATION`, `SECTION_COMPLETENESS`, `EVIDENCE_CONSISTENCY`) and `status=HEALTHY|DEGRADED|FAILED`.

## Before-and-After Defect Matrix

| Defect | Before | After | Verification |
| :--- | :--- | :--- | :--- |
| Application Activity vs Keyboard Totals | `application_usage` returned 0 intervals while `keyboard_stats` had 431 presses (`python.exe`: 283, `Antigravity.exe`: 148). | `application_usage` persists immediately on focus and updates in-place; missing intervals display `DATA NOT AVAILABLE`; `seen_apps` correlates with `app_kb_totals`. | `test_1_keyboard_events_and_app_usage_reconcile` (PASS) |
| Active Session Duration | `ACTIVE` session across `23:59:51 IST` -> `00:03:51 IST` showed `0.0s`. | `compute_effective_session_duration()` computes elapsed UTC seconds (`240.0s`) and labels `ACTIVE / PROVISIONAL`. | `test_2_active_session_duration_not_zero`, `test_3_midnight_ist_rollover` (PASS) |
| Document Text Events | `document_text_events` omitted from generated reports. | Queried and rendered in PDF, MD, and TXT; empty state explicitly states `"NO AUTHORIZED DOCUMENT TEXT EVENTS RECORDED."`. | `test_4_document_text_events_in_all_formats` (PASS) |
| Missing Integrations | Zero AI events indistinguishable from verified zero activity. | `classify_section_status()` labels disabled AI integration as `INTEGRATION NOT ENABLED`. | `test_5_missing_integrations_not_verified_zero` (PASS) |
| Per-Key & App Keyboard Reconciliation | No automated reconciliation check. | `validate_reconciliation()` checks `per_key_counts` sum and `app_kb_totals` sum against `total_key_presses`. | `test_6_and_7_per_key_and_app_totals_reconcile` (PASS) |
| Section Numbering & Truncation | Duplicate section numbers (`7`, `8`) and truncated summaries/sources. | Unique sequential PDF sections `2..25` + Cover, MD sections `1..11`, wrapped PDF cells, full MD/TXT strings. | `test_8_all_25_sections_unique_and_sequential`, `test_9_no_essential_truncation_in_md_txt` (PASS) |
| `Last_Updated.txt` Health | `HEALTHY` based solely on PDF existence. | 7 explicit checks (`FILE_GENERATION`, `PDF_INTEGRITY`, `MARKDOWN_INTEGRITY`, `TXT_INTEGRITY`, `DATABASE_RECONCILIATION`, `SECTION_COMPLETENESS`, `EVIDENCE_CONSISTENCY`); `DEGRADED` on reconciliation failure. | `test_10_last_updated_degraded_when_reconciliation_fails`, `test_12_pdf_md_txt_consistent_evidence_and_hashes` (PASS) |
| Repository Identity | Unverified remote strings. | `verify_repository_identity()` returns `VERIFIED`, `LOCAL_ONLY (NO REMOTE)`, `UNVERIFIED`, or `NONE`. | `test_11_repository_identity_verification` (PASS) |
