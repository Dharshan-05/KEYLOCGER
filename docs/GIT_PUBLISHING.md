# Git Publishing Documentation

## Supported Repository Topologies

1. **Separate Repositories (`SEPARATE`)**: Each game project resides in its own Git repository. Publishing stages and commits only files inside that game's `DEVELOPMENT_REPORT/` directory and pushes to the discovered remote branch.
2. **Shared Repositories (`SHARED`)**: Multiple game projects reside in subdirectories of one shared Git repository. Each game writes its report into `<game_dir>/DEVELOPMENT_REPORT/`. All approved report changes for that shared repository can be committed together in a single report-only commit.

## Safety Guarantees

- Remote URLs are never hardcoded; `GitHubReportPublisher` inspects the repository's configured remote (`origin` by default).
- Detached `HEAD` states are blocked.
- Uncommitted user changes outside `DEVELOPMENT_REPORT/` are detected and never staged (`git add .` is never used).
- All report text/markdown/JSON files are scanned for secrets/tokens before commit.
- Explicit user approval (`SecurityPrivacyManager.grant_publish_approval(job_id)`) is required before every commit and push.
- Force push (`--force`) and history rewrites (`reset`/`rebase`) are never executed.
- Remote commit hash is verified via `git ls-remote` after push.
