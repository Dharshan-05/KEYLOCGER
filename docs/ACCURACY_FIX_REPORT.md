# ACCURACY_FIX_REPORT.md — Game Development Forensics OS

## Accuracy Matrix

| Feature | Implemented | Real / Automated Test | Result |
| :--- | :--- | :--- | :--- |
| System-wide keyboard metadata | Yes (`WH_KEYBOARD_LL` + `SimpleQueue` + repeat filter) | Real Win32 hook install + auto-repeat & consent tests | Hook installs (`HEALTHY (WH_KEYBOARD_LL)`); auto-repeats excluded from `total_keys` |
| Application detection | Yes (`pid`, `exe_path`, `GetTickCount64()`) | Real Win32 `WindowsAdapter` + mock-adapter tests | Captures `pid` & `exe_path`; 64-bit idle tick avoids 49.7-day wrap |
| Project attribution | Yes (`EvidenceEngine.attribute_project`) | Monorepo + canonical path + `UNASSIGNED` test | Correctly attributes monorepo subprojects and marks unrelated apps `UNASSIGNED` |
| Timestamp accuracy | Yes (UTC + `Asia/Kolkata` + `monotonic_ns` + skew check) | Midnight UTC->IST rollover + 60s skew test | Correctly handles midnight/date rollover and detects wall-clock jumps |
| IDE activity | Yes (`IDEActivityCollector` + `application_usage`) | JSON telemetry ingest + `application_usage` test | Separates app focus from verified file editing |
| Terminal history | Yes (`TerminalActivityCollector` + PSReadLine + redaction) | PowerShell history import + secret redaction test | Redacts tokens/passwords; marks history `CORROBORATED` |
| File tracking | Yes (`LiveFileMonitor` + 500ms debounce + SHA-256 skip) | Real Watchdog temp-file & unchanged-hash test | Ignores `*.tmp` and unchanged-content saves |
| Git analysis | Yes (`MultiRepoGitManager` + `CodeDiffAnalyzer`) | Separate/shared repo + Tree-sitter diff tests | Extracts added/modified symbols and repo details |
| AI activity | Yes (`AIIntegrationFramework` authorized JSON only) | Authorized JSON export ingest test | Never infers AI from code style or scrapes private chats |
| Historical investigation | Yes (`HistoricalProjectInvestigator` + `dedup_key`) | Re-run dedup test on Git repo | Zero duplicate `GIT_COMMIT` events on repeated runs |
| PDF reporting | Yes (`ConsolidatedPDFGenerator` + reconciliation) | 25-section PDF + DB reconciliation test | Totals reconcile with SQLite and exclude `UNASSIGNED` |
