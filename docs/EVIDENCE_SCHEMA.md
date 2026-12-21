# EVIDENCE_SCHEMA.md — Forensic Event & Provenance Schema (v3)

## Canonical Event Record (`events` table)

| Column | Type | Purpose |
| :--- | :--- | :--- |
| `event_id` | `TEXT PRIMARY KEY` | Unique `EVT-...` identifier |
| `project_id` | `TEXT` (FK -> `projects`) | Associated game project, or `NULL` when `UNASSIGNED` |
| `session_id` | `TEXT` (FK -> `sessions`) | Active monitoring session, or `NULL` for historical imports |
| `utc_timestamp` | `TEXT NOT NULL` | Canonical ISO-8601 UTC event timestamp |
| `local_timestamp` | `TEXT NOT NULL` | Host local ISO-8601 timestamp |
| `ist_timestamp` | `TEXT NOT NULL` | `Asia/Kolkata` display timestamp |
| `collection_utc` | `TEXT` | UTC timestamp when `EvidenceEngine` persisted the record |
| `monotonic_ns` | `INTEGER` | `time.monotonic_ns()` reference for duration & skew checks |
| `clock_skew_detected` | `INTEGER` | `1` if wall-clock delta diverged from monotonic delta by >5s |
| `event_source` | `TEXT NOT NULL` | Collector/source (`SessionManager`, `FileMonitor`, `AppMonitor`, `GitHistory`, etc.) |
| `event_type` | `TEXT NOT NULL` | Event category/type |
| `confidence_status` | `TEXT NOT NULL` | `VERIFIED`, `CORROBORATED`, `INFERRED`, or `UNKNOWN` |
| `attribution_status` | `TEXT NOT NULL` | `ASSIGNED` or `UNASSIGNED` |
| `dedup_key` | `TEXT` (unique partial index) | Deterministic deduplication key preventing duplicate persistence |
| `evidence_id` | `TEXT` (FK -> `evidence_sources`) | Provenance link to `evidence_sources` |
| `payload_json` | `TEXT NOT NULL` | Structured metadata (forbidden raw-text/clipboard fields rejected) |
