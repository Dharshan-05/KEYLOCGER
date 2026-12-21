# GitHub Synchronization & Safety Policy

## Strict Allowlist & File Isolation
`GitHubReportPublisher` (`src/gdfo/publishing/github_publisher.py`) and `ProjectSyncManager` (`src/gdfo/publishing/sync_manager.py`) enforce a strict allowlist (`is_allowlisted_report_file`):
- `*_Forensic_Report.pdf`
- `*_Forensic_Report.md`
- `Evidence_Summary.json`
- `Last_Updated.txt`
- Legacy: `*_COMPLETE_FORENSIC_REPORT.pdf`, `*_EVIDENCE_SUMMARY.md`, `*_EVIDENCE_BUNDLE.json`

Source code, assets, `.env` files, build artifacts, and temporary `.tmp_*` files are **never** staged.

## 10-Step Pre-Sync Safety Pipeline
1. **Git Status**: Inspects `git status --porcelain`; unrelated dirty user files are preserved and never staged.
2. **Branch & Remote**: Verifies named branch (rejects detached HEAD) and remote existence (HTTPS, SSH, or local bare remote).
3. **Upstream Check**: Fetches remote with `GIT_TERMINAL_PROMPT=0` and checks `HEAD...<remote>/<branch>`; blocks if upstream is ahead.
4. **Merge Conflict Check**: Blocks if unmerged paths (`UU`, `AA`, `DD`) exist.
5. **Secret Scanning**: Scans report text/JSON/Markdown via `SecurityPrivacyManager.scan_files_for_secrets`.
6. **Content Validation**: Verifies `%PDF-` header, non-empty Markdown, and valid JSON.
7. **Exact-File Staging**: Stages only `git add -- <exact-allowlisted-paths>`.
8. **Sync Preview**: Produces `PublishPreview` with exact files, uncommitted user changes, and any blocked reasons.
9. **Sync Mode & Duplicate Prevention**: Enforces `OFF` / `MANUAL` / `AUTO_UPDATE` / `AUTO_SYNC` (with explicit policy approval & pause check), and skips empty commits when `git diff --cached --quiet` succeeds.
10. **Remote Verification**: Pushes without `--force` and verifies `git ls-remote <remote> refs/heads/<branch>` matches `HEAD` SHA before marking `SYNCED` / `VERIFIED`.
