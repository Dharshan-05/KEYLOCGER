# Live Monitoring & Telemetry

## Modules
- `SessionManager` (`src/gdfo/monitoring/session_manager.py`)
- `LiveDevelopmentMonitor` (`src/gdfo/monitoring/live_monitor.py`)
- `LiveFileMonitor` (`src/gdfo/monitoring/file_monitor.py`)
- `KeyboardAnalyticsCollector` (`src/gdfo/monitoring/keyboard_analytics.py`)
- `IDEActivityCollector`, `TerminalActivityCollector`, `AIIntegrationFramework`

## Session Lifecycle & Timing
- States: `ACTIVE`, `PAUSED`, `STOPPED`, `INTERRUPTED`.
- Every event records `utc_timestamp`, `local_timestamp`, `ist_timestamp` (`Asia/Kolkata`), `collection_utc`, `monotonic_ns`, and `clock_skew_detected`.
- Interrupted sessions recover without fabricating stop timestamps (`timestamp_uncertain=1`).

## File, Git, Terminal & Keyboard Boundaries
- `LiveFileMonitor` records `CREATED`, `MODIFIED`, `DELETED`, `RENAMED` with SHA-256 hashes and categories, ignoring `.git`, `.venv`, `node_modules`, `Library`, `Temp`, `DEVELOPMENT_REPORT`, and `.gdfo`.
- `LiveDevelopmentMonitor.poll_git_updates` observes local `GIT_COMMIT`, `GIT_BRANCH_CHANGE`, and `GIT_PUSH` (tracking `@{u}`). **Limitation**: a local application can observe local Git operations, but cannot guarantee detection of every external remote push without a supported remote event source.
- `TerminalActivityCollector` redacts secrets/tokens via `redact_sensitive_args`.
- `KeyboardAnalyticsCollector` requires explicit consent, suspends in credential/password contexts, and never stores raw typed text, passwords, clipboard contents, or private messages.
