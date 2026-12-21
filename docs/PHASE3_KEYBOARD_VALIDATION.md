# PHASE3_KEYBOARD_VALIDATION.md — Interactive Windows Keyboard Capture Verification

## 1. Automated & Diagnostic Verification Results

| Check ID | Scope | Observed Result | Status |
| :--- | :--- | :--- | :--- |
| `P3-HOOK-01` | `SetWindowsHookExW(WH_KEYBOARD_LL)` installation & `HOOK_INSTALLED_AWAITING_EVENTS` initial state | Installed cleanly without admin; health reports `HOOK_INSTALLED_AWAITING_EVENTS` (never prematurely `HEALTHY`) | **PASS** |
| `P3-DIAG-01` | Live diagnostic panel (`kb_metric_health`, `kb_metric_repeats`, `kb_metric_db_status`, `kb_metric_errors`, `kb_metric_last_act`) | `PHASE3_DIAG_PANEL_OK` in `ForensicsMainWindow` | **PASS** |
| `P3-EVD-01` | `EvidenceEngine` persistence (`KEYBOARD_WINDOW_FLUSHED` + `keyboard_stats` row) | Persists `dedup_key = KB_FLUSH:<stat_id>` and updates `db_write_status` | **PASS** |
| `P3-SUITE-01` | Full pytest suite (`.\.venv\Scripts\python.exe -m pytest -v`) | **22 passed in 28.06s** (0 failed, 0 skipped) | **PASS** |
| `P3-PHYS-01` | Physical interactive keyboard capture across VS Code, Chrome, PowerShell, File Explorer | Automated agent runs in a non-interactive background shell (`GetForegroundWindow() == None`, `SendInput == 0`); physical desktop input cannot be injected or typed by the agent | **BLOCKED** |

## 2. Exact Manual Verification Instructions (Interactive Windows Desktop)

Run the application in your interactive Windows PowerShell session:

```powershell
cd D:\KEYLOCGER
.\.venv\Scripts\python.exe -m gdfo.main
```

1. **Select Project & Consent**: Select a game project in the top bar and check **Keyboard Consent**.
2. **Start Monitoring**: Click **START MONITORING**. Confirm:
   - Status badge shows `SYSTEM-WIDE KEYBOARD TRACKING ACTIVE` and tray icon appears.
   - **Keyboard Analytics** → `Collector Health` initially shows `HOOK_INSTALLED_AWAITING_EVENTS`.
3. **Physical Cross-App Typing**:
   - Switch to **VS Code**, type 10 keys, and press `Ctrl+S`.
   - Switch to **Chrome**, type 5 keys in a non-password tab.
   - Switch to **PowerShell** and **File Explorer**, press navigation/Enter keys.
   - Return to GDFO **Keyboard Analytics** (or minimize and restore):
     - `Collector Health` transitions to `HEALTHY (RECEIVING_EVENTS)`.
     - `System-Wide Total Keys`, `App Activity`, `Shortcuts`, `Last Activity`, and the 42-key heatmap update automatically.
4. **Hold-Key Repeat Check**: Hold `A` for 1 second → `System-Wide Total Keys` increments by `1`, while `Repeat Events` increments for auto-repeats.
5. **Pause / Resume / Stop**:
   - Click **Pause** → status becomes `SYSTEM-WIDE KEYBOARD TRACKING PAUSED`; typing does not increment counts.
   - Click **Resume** → status returns to `SYSTEM-WIDE KEYBOARD TRACKING ACTIVE`; typing increments counts again.
   - Click **Stop** → `DB Write Status` updates to `OK (<N> window(s) saved at ...)`, and tray icon hides.
6. **Verify Persistence & Privacy**: Restart the app and confirm **Keyboard Analytics** and **Session History** retain the saved counts with zero raw typed text, passwords, or clipboard contents.
