# Architecture Cleanup Report

## Overview
GDFO has been refactored into **GDFO — Global Digital Forensics & Observation**, operating independently of any game project, Git repository, IDE, or terminal.

## Key Architectural Changes
1. **Standalone Global Monitoring (`src/gdfo/monitoring/live_monitor.py`)**
   - `LiveDevelopmentMonitor.start_monitoring()` no longer requires a registered project or `projects` table lookup.
   - Removed all Git CLI polling (`_snapshot_git_heads`, `poll_git_updates`, `_run_git_quiet`).
   - Watches configured `config.watched_roots` via `LiveFileMonitor` and records foreground application intervals (`application_usage`), session lifecycles (`sessions`), and consented system-wide keyboard metadata (`keyboard_stats`, `keyboard_events`).

2. **Database Migration v9 & Pre-Cleanup Backup (`src/gdfo/db/migrations.py`, `src/gdfo/db/database.py`)**
   - Before applying Migration v9 on an existing SQLite database, `ForensicsDatabase._backup_before_v9_cleanup()` automatically creates `<db_path>.pre_v9_cleanup.bak`.
   - Migration v9 (`remove_obsolete_features_and_preserve_evidence`) drops all 11 obsolete tables and rebuilds the 10 preserved tables without `REFERENCES projects(project_id)` foreign-key dependencies, preserving 100% of existing session, keyboard, application, file, document text, snapshot, evidence, and report rows.
   - Removed obsolete `ForensicsDatabase` methods (`upsert_repository`, `upsert_project`, `ensure_project_sync_config`, `get_project_sync_config`, `update_project_sync_config`, `insert_report_generation_log`, `finish_report_generation_log`, `insert_git_sync_log`).

3. **Consolidated 14-Section Report Generator (`src/gdfo/reporting/pdf_generator.py`, `src/gdfo/reporting/report_model.py`)**
   - Removed all 7 obsolete report sections (Terminal Command History, AI-Assisted Development Evidence, Git Repository Analysis, Code-Change Analysis, Game Project Details, Game Architecture, Game Design and Asset Development).
   - Implemented a clean sequential 14-section report structure (Cover + Sections 2..14) generating synchronized `Forensic_Report.pdf`, `Forensic_Report.md`, `Forensic_Report.txt`, `Evidence_Summary.json`, and `Last_Updated.txt`.

4. **Clean 8-Page Desktop UI & Branding (`src/gdfo/ui/main_window.py`, `src/gdfo/main.py`, `config/default_config.json`, `installer/`)**
   - Updated application identity to **GDFO — Global Digital Forensics & Observation**.
   - Replaced the 13-page UI with 8 focused pages: `Overview`, `Live Monitor`, `Session History`, `Keyboard Analytics`, `Application Activity`, `Document Recorder`, `Forensic Reports`, `Settings`.
   - Removed the top-bar project selector and `--hook-commit` CLI flag.
