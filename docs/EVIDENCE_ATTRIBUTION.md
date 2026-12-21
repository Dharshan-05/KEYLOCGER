# Evidence Attribution & Privacy Governance

## Attribution (`EvidenceEngine.attribute_project`)
- Canonicalizes paths (`Path.resolve()`) and assigns file events to the **deepest matching `CONFIRMED` project root**.
- Assigns foreground window events only when a single `CONFIRMED` project name matches unambiguously.
- Unrelated desktop activity is marked `UNASSIGNED` (`project_id = NULL`) and excluded from all project totals and reports.

## Deduplication & Confidence
- Events use `dedup_key` with `INSERT OR IGNORE` and a partial unique index `idx_events_dedup_key` in SQLite.
- Assigned events include `repository_id` in `payload_json` where applicable.
- Confidence levels: `VERIFIED`, `CORROBORATED`, `INFERRED`, `UNKNOWN`.
- Forbidden capture fields (`raw_text`, `clipboard_content`, `password`, `keystroke_sequence`, `private_message`) are rejected by `SecurityPrivacyManager.validate_payload_privacy`.
