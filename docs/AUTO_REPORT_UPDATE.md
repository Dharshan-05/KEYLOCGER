# Continuous Automatic Report Updates

## Scheduler Design (`ReportUpdateScheduler`)
Implemented in `src/gdfo/reporting/report_scheduler.py`, `ReportUpdateScheduler` manages debounced, thread-safe background report regeneration.

### Triggers
Regeneration is triggered when:
1. New relevant evidence is persisted (`EvidenceEngine.record_event`, `LiveFileMonitor`).
2. A monitoring session stops (`LiveDevelopmentMonitor.stop_monitoring`).
3. A Git commit or branch change is detected (`LiveDevelopmentMonitor.poll_git_updates`).
4. Project metadata or sync settings change.
5. The user clicks **Generate Report Now**.

### Debouncing & Concurrency Safety
- Rapid events (e.g. bursts of file saves or keyboard aggregation windows) coalesce per `project_id` using `debounce_seconds` (default `5.0s`, configurable per project).
- Per-project `threading.Lock` instances prevent concurrent report corruption for the same project.
- Evidence watermarks (`compute_evidence_watermark`) skip redundant regeneration when persisted SQLite evidence has not changed.

### Atomic Replacement & Crash Recovery
- Reports are written to `.tmp_<token>_*` files in the target `.gdfo/reports/` directory, validated (`%PDF-` header, UTF-8 Markdown, valid JSON), and promoted via `os.replace`.
- If generation fails, temporary files are cleaned up, the last valid report on disk is preserved untouched, and `project_sync_configs.report_health` is set to `FAILED` with `last_report_error` recorded.
- On startup, `recover_pending_projects()` re-queues any project left in `PENDING` state or with a stale evidence watermark.
