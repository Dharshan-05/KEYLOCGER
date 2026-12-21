# MODULE_AUDIT.md — Game Development Forensics OS

Audit performed on `d:\KEYLOCGER` prior to Phase 2–6 upgrades.

## 1. Sidebar Navigation & Module Status

| # | Module | Status | Existing Implementation | Identified Gaps |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Overview** | PARTIALLY WORKING | Summary label + recent events table | Missing total dev hours, keyboard totals, code/file counts, IDE/Terminal/AI summaries, latest reports & repo status |
| 2 | **Live Monitor** | PARTIALLY WORKING | Start/Pause/Resume/Stop, Watchdog, App monitor, Keyboard hook | Missing live session timer (`HH:MM:SS`) and collector health/error diagnostics panel |
| 3 | **Game Projects** | PARTIALLY WORKING | Auto-discovery, parent folder scan, confirm ambiguous | Missing manual Add, Edit, Remove registration, and Project Structure/Assets/Activity inspector |
| 4 | **Session History** | PARTIALLY WORKING | Sessions table + crash recovery | Missing search/filter by game & date, session detail viewer, and JSON/CSV export |
| 5 | **Keyboard Analytics** | WORKING | System-wide `WH_KEYBOARD_LL` hook, queue worker, credential suspension, 42-key heatmap, 500ms live panel, tray icon | Preserve and verify with full suite |
| 6 | **IDE Activity** | PARTIALLY WORKING | `application_usage` table | Missing IDE/editor summary, language-wise & file-edit breakdown, and explicit IDE telemetry JSON import |
| 7 | **Terminal History** | PARTIALLY WORKING | `terminal_events` table + `TerminalActivityCollector` | Missing consented PowerShell history import (with secret redaction), command category, and interactive filter |
| 8 | **Code Analysis** | PARTIALLY WORKING | `code_diffs` table + `CodeDiffAnalyzer` (Tree-sitter/AST) | Missing on-demand Git/working-tree diff scan button and bug-fix/test-change summary |
| 9 | **AI Activity** | PARTIALLY WORKING | `ai_events` table + `AIIntegrationFramework` | Missing integration status indicator (connected vs unavailable) and Import Authorized AI Export button |
| 10 | **GitHub Manager** | PARTIALLY WORKING | Publish preview, secret scan, explicit approval, separate/shared publish, repos table | Missing repository inspector (branches, recent commits, changed files, working tree status) |
| 11 | **Historical Investigation** | PARTIALLY WORKING | `HistoricalProjectInvestigator` + text summary | Missing reconstructed timeline table with confidence labels (`VERIFIED`, `CORROBORATED`, `INFERRED`, `UNKNOWN`) |
| 12 | **PDF Reports** | PARTIALLY WORKING | Single & batch 25-section PDF generation + reports table | Missing Open PDF, Export Copy, and Report Preview |
| 13 | **Settings** | PARTIALLY WORKING | Keyboard consent toggle, retention days, save config, OS capabilities | Missing Backup DB, Restore DB, Reset Config, and System Diagnostics |

## 2. Backend & Database Audit
- **Database**: `src/gdfo/db/database.py` and `migrations.py` (v1 + v2, 14 tables, foreign keys enabled, WAL mode, thread-safe `RLock`).
- **Missing Backend Helpers**:
  - `TerminalActivityCollector.import_powershell_history()` with secret redaction.
  - `MultiRepoGitManager.get_repo_details()` for branches, recent commits, and working tree status.
  - `ForensicsDatabase.backup_to()` / `restore_from()`.
- **No Mock Data**: All tables read from SQLite; `is_demo` flag isolates sample data.
