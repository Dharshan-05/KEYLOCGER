# Updated Feature List — GDFO (Global Digital Forensics & Observation)

## Before vs. After Feature Comparison

| Feature / Module | Before Cleanup | After Cleanup |
| :--- | :--- | :--- |
| Application Identity | Game Development Forensics OS | **GDFO — Global Digital Forensics & Observation** |
| Monitoring Scope | Required Game Project registration | **Global system-wide monitoring (no project required)** |
| System-Wide Keyboard Analytics | Present (`WH_KEYBOARD_LL`) | **Preserved & Enhanced** (heatmaps, per-key, shortcuts, KPM, active/idle) |
| Foreground Application Tracking | Present (`application_usage`) | **Preserved** (`Application Activity` page + report reconciliation) |
| Session Monitoring & Crash Recovery | Present (`sessions`) | **Preserved** (`Session History` + `ACTIVE / PROVISIONAL` midnight IST duration) |
| File Activity Monitoring | Project-scoped Watchdog | **Preserved** (watches configured `watched_roots` globally) |
| Authorized Document Text Recording | Project-scoped (`AuthorizedTextRecorder`) | **Preserved** (`Document Recorder` page + workspace/secret filtering) |
| Forensic Timeline & Confidence | Present (`events`, `evidence_sources`) | **Preserved** |
| Consolidated Reporting | 25-section game/git/AI/terminal report | **14-section clean forensic report** (`PDF`, `Markdown`, `TXT`, `Last_Updated.txt`) |
| Terminal History & Monitoring | Present | **REMOVED** |
| AI Activity Tracking | Present | **REMOVED** |
| Git Manager, Hooks & GitHub Sync | Present | **REMOVED** |
| Game Project Discovery & Management | Present | **REMOVED** |
| Code Analysis & Diff Tracking | Present | **REMOVED** |

## Remaining Runtime Dependencies (`pyproject.toml`)
- `PySide6>=6.7.0` — Desktop UI & system tray
- `watchdog>=4.0.0` — Filesystem monitoring on configured watched folders
- `reportlab>=4.2.0` — Consolidated PDF report & chart/heatmap rendering
- `psutil>=6.0.0` — Process & foreground application metadata
- `tzdata>=2024.1` — `Asia/Kolkata` (IST) timezone conversions

Removed dependencies: `GitPython`, `tree-sitter`, `tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-c-sharp`.
