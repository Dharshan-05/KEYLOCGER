# KEYLOCGER — GDFO (Global Digital Forensics & Observation)

**BLACKVERSE** • Windows 10 / 11 x64 desktop application for system-wide aggregate keyboard analytics, foreground application activity tracking, session lifecycle timelines, and consolidated forensic dossier reporting.

## Key Features
- **System-Wide Aggregate Keyboard Analytics**: Tracks physical key identity, counts, categories, shortcuts (`Ctrl+A..Z`, `Undo`/`Redo` including `Ctrl+Z`, `Ctrl+Y`, `Ctrl+Shift+Z`), numpad/navigation/function keys, hold durations, typing speeds (`Avg Window Speed`, `Active Typing Speed (Weighted)`, `Session Average Speed`), and held-key auto-repeat detection.
- **Interactive 104-Key ANSI / 105-Key ISO Heatmap**: Dynamically scaled responsive heatmap widget with click-to-inspect key details and layout switching.
- **Explicit Start/Stop Workflow**: Launches in `MONITORING: IDLE`. Tracking (session, keyboard analytics, application focus activity, and external `keypen` log) starts only when **START MONITORING** is clicked — no consent or auto-start checkboxes required.
- **Privacy Exclusions**: Password managers (`1password.exe`, `bitwarden.exe`, `keepass.exe`, `keepassxc.exe`) and credential contexts are excluded automatically. Legacy Watched Folders, Selected Apps, and Document Content Tracking UI controls have been removed.
- **Consolidated Reports (PDF, Markdown, TXT, JSON)**: Saved to timestamped folders under `data/reports/YYYY-MM-DD_HH-MM-SS/` with a Page 2 Table of Contents, SHA-256 verification, and **Section 12: Linked External Keylogger Log** including **Reconstructed Typed Text (Backspaces Applied)** and streaming tail-bounded reads for very large logs (>2 MB).
- **Responsive HiDPI Desktop UI**: Fractional HiDPI scaling (`PassThrough`), adaptive breakpoints, collapsible sidebar (`☰`), adaptive splitters/KPI grids, scrollable pages, and persisted window geometry.
- **Production Hardening**: Single-instance mutex/lockfile, orphan `keypen` parent-PID watchdog, buffered thread-safe log writes, bounded event queue (50,000 events), retention policy cleanup on launch, and temp/uninstaller artifact filtering (`_unins*`, `unins*`, `*.tmp`, `~*`, `%TEMP%`).

## Installation (Windows 10/11 x64)
- Run `Output\KEYLOCGER-Setup.exe` (per-user install to `%LOCALAPPDATA%\Programs\GDFO`, no admin privileges required).

## Development & Testing
```powershell
.\.venv\Scripts\python.exe -m gdfo.main
.\.venv\Scripts\python.exe -m pytest tests -q
```

## Notes
- Settings page manages Database path, Idle Threshold, Windows Startup toggle, Save Settings, Backup Database, and Restore Database.
- User settings persist to `data/user_config.json` (dev) or `%LOCALAPPDATA%\GDFO\config\user_config.json` (frozen), leaving `config/default_config.json` untouched.
- **Clear History** requires monitoring to be stopped and deletes DB history, truncates `log.txt`, and removes timestamped report subfolders under `data/reports/`.
