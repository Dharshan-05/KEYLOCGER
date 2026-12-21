# SYSTEM_ARCHITECTURE.md — Game Development Forensics OS

## Shared Backend Architecture

All 13 UI modules in `ForensicsMainWindow` (`src/gdfo/ui/main_window.py`) read from and write to a single normalized SQLite source of truth (`ForensicsDatabase` in `src/gdfo/db/database.py`, schema v2 in `src/gdfo/db/migrations.py`).

### Layers
1. **Core & Security (`src/gdfo/core/`)**: `AppConfig`, `ForensicEvent` / `ConfidenceStatus` models, `time_utils` (UTC, local, `Asia/Kolkata`, `monotonic_ns`), `JsonFormatter` logging, `SecurityPrivacyManager` (keyboard consent, secret scanning, publish approval, forbidden-field rejection).
2. **OS Adapters (`src/gdfo/adapters/`)**: `BaseOSAdapter`, `WindowsAdapter` (Win32 foreground window + idle time + `WH_KEYBOARD_LL`), `MacOSAdapter`, `LinuxAdapter`.
3. **Discovery & Git (`src/gdfo/discovery/`)**: `GameProjectDiscovery` (Unity, Godot, Unreal, Python, JS/TS, custom/manual, move detection) and `MultiRepoGitManager` (separate, shared monorepo, worktree/submodule inspection).
4. **Live Monitoring (`src/gdfo/monitoring/`)**: `SessionManager` (monotonic durations + crash recovery), `LiveFileMonitor` (Watchdog), `KeyboardAnalyticsCollector` (lock-free `SimpleQueue` + `WH_KEYBOARD_LL` + credential-context suspension), `IDEActivityCollector`, `TerminalActivityCollector` (with secret redaction + PSReadLine import), `AIIntegrationFramework`, `GameEngineInspector`, and `LiveDevelopmentMonitor`.
5. **Analysis & Timeline (`src/gdfo/analysis/`)**: `CodeDiffAnalyzer` (Tree-sitter + AST), `HistoricalProjectInvestigator`, `TimelineReconstructionEngine`, `EvidenceConfidenceManager`.
6. **Reporting & Publishing (`src/gdfo/reporting/`, `src/gdfo/publishing/`)**: `ConsolidatedPDFGenerator` (one 25-section PDF per game with dark cover, TOC, charts, heatmap, and companion MD/JSON) and `GitHubReportPublisher` (safe report-only staging, secret scan, explicit approval, remote verification).
7. **Desktop UI (`src/gdfo/ui/`)**: PySide6 black/charcoal/crimson interface with 13 sidebar modules, live 500ms keyboard activity panel, 42-key heatmap, and `QSystemTrayIcon` indicator.
