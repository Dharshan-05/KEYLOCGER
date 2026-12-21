# Feature Removal Audit

## Objective
Complete removal of 5 obsolete feature domains from GDFO (**GDFO — Global Digital Forensics & Observation**):
1. Terminal History and Terminal Monitoring
2. AI Activity Tracking
3. Git Manager and Git Integration (including Git hooks & GitHub sync)
4. Game Project Management (discovery, registration, project selectors, game-dev branding)
5. Code Analysis and Code Diff Tracking

## Audited & Removed Components

| Domain | Removed Backend Modules | Removed UI Pages / Controls | Removed Database Tables |
| :--- | :--- | :--- | :--- |
| Terminal History | `src/gdfo/monitoring/terminal_collector.py`, `src/gdfo/monitoring/build_detector.py` | `Terminal History` nav page, terminal tables | `terminal_events`, `build_events` |
| AI Activity | `src/gdfo/monitoring/ai_integration.py` | `AI Activity` nav page, AI tables | `ai_events` |
| Git Manager & GitHub Sync | `src/gdfo/discovery/git_manager.py`, `src/gdfo/discovery/git_hook_manager.py`, `src/gdfo/publishing/*`, `live_monitor.py` Git polling, `--hook-commit` CLI flag | `GitHub Manager` nav page, Git sync/status controls | `repositories`, `publish_jobs`, `project_sync_configs`, `git_sync_logs`, `processed_commits` |
| Game Project Management | `src/gdfo/discovery/project_discovery.py`, `src/gdfo/monitoring/engine_integration.py`, `src/gdfo/analysis/historical_investigator.py`, `src/gdfo/reporting/report_scheduler.py`, `src/gdfo/reporting/live_report_generator.py` | `Game Projects` & `Historical Investigation` nav pages, top-bar project selector | `projects`, `report_generation_logs` |
| Code Analysis & Diffs | `src/gdfo/analysis/code_diff_analyzer.py`, `tree-sitter*` dependencies | `Code Analysis` nav page, diff tables | `code_diffs` |
