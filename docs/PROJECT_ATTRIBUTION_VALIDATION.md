# Project Attribution Validation

## Attribution Rules (`EvidenceEngine.attribute_project`)
- File-path attribution resolves canonical paths (`Path.resolve()`) and selects the **deepest matching** `CONFIRMED` project root.
- This ensures multiple games inside a single monorepo are attributed to their exact game directory rather than the parent repository.
- Window-title attribution assigns a project only when a single `CONFIRMED` project name matches unambiguously.
- Unrelated desktop activity (e.g., browsers, personal notes, system dialogs) is marked `UNASSIGNED` with `project_id = NULL`.

## Privacy & Non-Fabrication
- Raw keystroke text, passwords, clipboard contents, and private messages are rejected by `SecurityPrivacyManager.validate_payload_privacy`.
- Terminal commands are redacted via `redact_sensitive_args` before persistence.
- `UNASSIGNED` events are strictly excluded from project totals and logged separately in `unassigned_events_excluded`.
