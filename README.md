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

## Cross-Platform Support (macOS & Linux)

GDFO remains Windows-primary and additionally provides cross-platform foundations, adapters, autostart managers, and packaging assets on branch `mac-linux-support`.

### Data, Config, and Log Directories
- **Windows**: `%LOCALAPPDATA%\GDFO` (`config/`, `logs/`)
- **macOS**: `~/Library/Application Support/GDFO` (`config/`), `~/Library/Logs/GDFO`
- **Linux**: `$XDG_DATA_HOME/gdfo` (default `~/.local/share/gdfo`), `$XDG_CONFIG_HOME/gdfo` (default `~/.config/gdfo`), logs under `<data_dir>/logs`

### Platform Capabilities & Permissions
- **macOS (12.0+)**:
  - Install dependencies: `pip install -r requirements-macos.txt`
  - Foreground tracking uses `AppKit.NSWorkspace` (with `lsappinfo` fallback); idle detection uses `Quartz` (with `ioreg` fallback).
  - Global keyboard capture uses `pynput` (`Cmd` as default shortcut modifier) and requires user-granted **Accessibility** and **Input Monitoring** permissions in *System Settings → Privacy & Security*.
  - Autostart uses `~/Library/LaunchAgents/com.blackverse.gdfo.plist` (template at `packaging/com.blackverse.gdfo.plist`).
- **Linux (X11 & Wayland)**:
  - Install dependencies: `pip install -r requirements-linux.txt`
  - On **X11**, foreground tracking uses `xdotool` (with `python-xlib` fallback), idle detection uses `xprintidle` (with DBus `org.freedesktop.ScreenSaver` fallback), and global keyboard capture uses `pynput` (`Ctrl` as default shortcut modifier).
  - On **Wayland**, the OS blocks global keyboard/window inspection by design; GDFO detects `XDG_SESSION_TYPE=wayland`, logs a single warning, and runs in limited mode (file-system watching, Git investigation, and reporting remain available).
  - Autostart uses `$XDG_CONFIG_HOME/autostart/gdfo.desktop` (template at `packaging/gdfo.desktop`).

### Packaging (macOS & Linux)
- **macOS `.app` / `.dmg`**: run `bash packaging/make_dmg.sh` on macOS (uses `gdfo-macos.spec`; place `assets/gdfo.icns` for a native `.icns` icon).
- **Linux AppImage**: run `bash packaging/make_appimage.sh` on Linux with `appimagetool` available (uses `gdfo-linux.spec` and `packaging/gdfo.desktop`).

### CI & Releases
- **Cross-platform builds**: `.github/workflows/build-cross-platform.yml` builds macOS DMG and Linux AppImage artifacts on pushes to `main` (and `workflow_dispatch`). The Linux job runs with `APPIMAGE_EXTRACT_AND_RUN=1`, verifies `Output/GDFO-0.3.1-x86_64.AppImage` (`sha256sum`), and uploads only `Output/*.AppImage` with `if-no-files-found: error`.
- **Tagged releases**: `.github/workflows/release.yml` builds, verifies, and publishes macOS and Linux artifacts when pushing a `v*` tag (attach the locally built Windows `Output/KEYLOCGER-Setup.exe` separately if desired).

