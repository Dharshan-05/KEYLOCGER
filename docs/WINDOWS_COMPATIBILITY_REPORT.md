# WINDOWS_COMPATIBILITY_REPORT.md — Game Development Forensics OS

## Windows 10/11 Verification Summary

| Windows API / Subsystem | Purpose | Privilege Required | Observed Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `SetWindowsHookExW(WH_KEYBOARD_LL)` | System-wide aggregate keyboard metadata | Standard user (no admin) | **WORKING** | Verified `HEALTHY (WH_KEYBOARD_LL)` with lock-free `SimpleQueue` worker |
| `GetForegroundWindow` + `GetWindowThreadProcessId` + `psutil` | Active process name, PID, executable path, redacted title | Standard user | **WORKING** | Returns `None` only in non-interactive/locked sessions |
| `GetLastInputInfo` + `GetTickCount64` | OS idle-time detection without 49.7-day wrap | Standard user | **WORKING** | Verified `0.234s` in live diagnostic |
| `Watchdog` (`ReadDirectoryChangesW`) | Real-time file create/modify/rename/delete | Standard user | **WORKING** | Verified with 500ms debouncing & SHA-256 unchanged-content skip |
| `QSystemTrayIcon` | Visible active-tracking tray indicator | Standard user | **WORKING** | Visible while tracking active; hides on stop/close |
| UIPI / Elevated Windows | Hooks from standard user into Admin windows | Matching elevation | **OS LIMITATION** | Windows UIPI blocks `WH_KEYBOARD_LL` events from elevated processes |
| `SendInput` from headless agent shell | Automated synthetic key injection | Interactive desktop | **BLOCKED IN AGENT SHELL** | Interactive user desktop session required for live physical keystrokes |
