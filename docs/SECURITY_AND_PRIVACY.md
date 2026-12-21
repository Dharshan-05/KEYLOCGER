# Security and Privacy Architecture

## Privacy-First Keyboard Analytics

- **Explicit Consent Required**: Keyboard analytics are disabled by default and refuse to start unless `SecurityPrivacyManager.set_keyboard_consent(True)` is granted.
- **Application Allowlist**: Only explicitly approved development applications (e.g., `Code.exe`, `Unity.exe`, `Godot_v4`, `UnrealEditor.exe`, `WindowsTerminal.exe`) are eligible for aggregate counting.
- **Zero Raw Text Capture**: Raw typed text, passwords, clipboard contents, private messages, and complete keystroke sequences are never captured or stored. `SecurityPrivacyManager.validate_payload_privacy()` raises `PermissionError` if forbidden fields appear.
- **Aggregate-Only Storage**: Only key category counts, recognized shortcut categories (`COPY`, `PASTE`, `SAVE`, etc.), average hold durations, keys-per-minute, and per-window heatmaps are persisted.

## Secret Scanning & Execution Safety

- Unknown game code is **never executed** during discovery, engine inspection, or historical investigation.
- Pre-publish secret scanning checks report artifacts for GitHub PATs, AWS keys, OpenAI/Anthropic-style keys, Google API keys, Slack tokens, private keys, and generic secret assignments.
- Retention controls (`ForensicsDatabase.apply_retention_policy`) purge old transient telemetry according to `retention_days`.
