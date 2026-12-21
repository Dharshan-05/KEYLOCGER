# KEYBOARD_MONITORING_MANUAL_VALIDATION.md

Run GDFO in your interactive Windows PowerShell session:

```powershell
cd D:\KEYLOCGER
.\.venv\Scripts\python.exe -m gdfo.main
```

1. Select a registered game project and check **Keyboard Consent**.
2. Click **START MONITORING** (or **START RECORDING**). Confirm the system tray icon appears and status shows `SYSTEM-WIDE KEYBOARD TRACKING ACTIVE` (`HOOK_INSTALLED_AWAITING_EVENTS`).
3. **Minimize GDFO** (do NOT open the built-in editor).
4. Type in each of the following applications:
   - **VS Code** (type + press `Ctrl+S`)
   - **Antigravity**
   - **Chrome** (non-password tab)
   - **Notepad** (type English and Tamil/Unicode text)
   - **PowerShell**
   - **File Explorer** (press `Win` + arrow keys)
5. Restore GDFO and open **Keyboard Analytics** / **Live Monitor**:
   - Confirm `Collector Health` is `HEALTHY (RECEIVING_EVENTS)`.
   - Confirm `System-Wide Total Keys`, `Distinct Keys`, `Repeat Events`, `Shortcuts`, `App Activity`, and `Attribution` updated across all switched applications.
6. Test **Pause** (keys stop incrementing), **Resume** (keys resume), and **Stop** (`DB Write Status: OK`, tray icon hides).
7. Click **GENERATE REPORT** and inspect `.gdfo/reports/Live_Activity_Report.{pdf,md,txt}` to verify global keyboard analytics match SQLite totals.
