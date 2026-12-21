# DATABASE_RECONCILIATION_REPORT.md — SQLite-to-PDF Reconciliation

## Reconciliation Guarantees

1. **Assigned-Only Game Totals**: `ConsolidatedPDFGenerator.generate_report(project_id)` queries `WHERE project_id = ?` across `sessions`, `events`, `keyboard_stats`, `application_usage`, `file_changes`, `code_diffs`, `terminal_events`, `ai_events`, `build_events`, and `evidence_sources`. Any `UNASSIGNED` record (`project_id IS NULL`, `attribution_status = 'UNASSIGNED'`) is excluded from game-specific totals.
2. **Deduplication**:
   - `events.dedup_key` unique partial index (`idx_events_dedup_key`) prevents duplicate `GIT_COMMIT` and repeated historical imports (`INSERT OR IGNORE`).
   - File monitor 500ms debouncing + SHA-256 comparison prevents duplicate `MODIFIED` entries on unchanged saves.
3. **Verified Reconciliation Counts (`test_phase2_4_projects_watchdog_attribution_and_pdf_reconciliation` & `test_historical_dedup_and_pdf_reconciliation`)**:
   - For all 4 temporary games (`RepoA`, `RepoB`, `GameC`, `GameD`), `GeneratedReportResult.reconciliation_totals["file_changes"]` matched `SELECT COUNT(*) FROM file_changes WHERE project_id = ?`, and `reconciliation_totals["timeline_events"]` matched `SELECT COUNT(*) FROM events WHERE project_id = ?` while excluding `UNASSIGNED` events.
   - Re-running `HistoricalProjectInvestigator.investigate_project()` produced `1` `GIT_COMMIT` event (zero duplicates).
