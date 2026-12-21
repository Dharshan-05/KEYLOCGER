# KEYBOARD_PRIVACY_AND_SECURITY.md

## Privacy & Security Guarantees
1. **No Raw Global Character Logging**: `keyboard_events` and `keyboard_stats` store only `key_code` (VK integer), `key_category`, `modifier_state`, counts, and timestamps—never typed words, sentences, passwords, or clipboard contents.
2. **Credential Context Suspension**: Collection is automatically suspended (`SUSPENDED (CREDENTIAL_CONTEXT)`) for excluded processes (`1password.exe`, `bitwarden.exe`, `keepass.exe`, `keepassxc.exe`, `consent.exe`, `credentialuibroker.exe`, `lockapp.exe`, `logonui.exe`) and credential window titles (`password`, `passphrase`, `credential`, `sign in`, `log in`, `unlock`, `2fa`, `otp`, `private key`, `windows security`).
3. **Configurable App Exclusions**: `AppConfig.excluded_apps` and `SecurityPrivacyManager.is_app_excluded()` allow excluding any sensitive application.
4. **Visible Recording Indicators**: Persistent status badge (`SYSTEM-WIDE KEYBOARD TRACKING ACTIVE`) in the dashboard and `QSystemTrayIcon` in the Windows system tray, with immediate Pause, Resume, and Stop controls.
5. **Authorized Document Text Separation**: Actual words/code are captured ONLY from explicitly authorized project files or IDE extensions (`AuthorizedTextRecorder`), never from the global keyboard hook.
