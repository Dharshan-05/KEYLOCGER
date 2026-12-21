# Report Reconciliation Specification

## Single Source of Truth
All PDF, Markdown, and JSON reports are generated directly from the normalized SQLite database (`ForensicsDatabase`, schema v4).

## Reconciliation Invariants
For every project `P`:
1. `Evidence_Summary.json` `reconciliation_totals` equals the exact SQLite row counts for `project_id = P`:
   - `sessions`
   - `timeline_events` (excluding `UNASSIGNED` events)
   - `keyboard_windows` & `total_key_presses`
   - `app_intervals`
   - `file_changes`
   - `code_diffs`
   - `terminal_events`
   - `ai_events`
   - `build_events`
   - `unassigned_events_excluded` (count of global `UNASSIGNED` events excluded from project totals)
2. `reports.pdf_sha256` in SQLite matches the SHA-256 of the atomic PDF written to disk and `Last_Updated.txt`.
3. `reports.evidence_watermark` matches `compute_evidence_watermark(db, P)` at generation time.
4. All timestamps store UTC (`utc_timestamp`, `collection_utc`), monotonic timing (`monotonic_ns`), and IST display (`ist_timestamp`).
