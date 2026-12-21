# Project-Wise Reporting Architecture

## Overview
Game Development Forensics OS (GDFO) isolates forensic telemetry, report generation, and GitHub publishing per registered game project.

## Per-Project Report Directory
When a project is registered via the **Add Project** workflow (`GameProjectDiscovery.add_project_folder` in `src/gdfo/discovery/project_discovery.py`), its report directory is configured at:

```text
<project-root>/.gdfo/reports/
```

Generated artifacts:
- `<project-name>_Forensic_Report.pdf` — 25-section consolidated ReportLab PDF report.
- `<project-name>_Forensic_Report.md` — Full Markdown companion report covering all forensic sections.
- `Evidence_Summary.json` — Machine-readable reconciliation totals, confidence counts, coverage period, and SHA-256 digest.
- `Last_Updated.txt` — Human-readable freshness watermark (`report_version`, `evidence_watermark`, UTC/IST timestamps, `pdf_sha256`, `status`).

*(Legacy `DEVELOPMENT_REPORT/` directories remain supported for existing configurations and regression tests.)*

## Monorepo & Multi-Repository Isolation
- **Separate Repositories (`RepoMode.SEPARATE`)**: Each project maps to its own `repo_id` and independent `.gdfo/reports/` directory.
- **Shared Monorepo (`RepoMode.SHARED`)**: Multiple games inside a single Git repository share `repo_id` for Git inspection while maintaining strictly separate `project_id` records and independent `<game-root>/.gdfo/reports/` directories. Two projects never share or mix evidence totals.
