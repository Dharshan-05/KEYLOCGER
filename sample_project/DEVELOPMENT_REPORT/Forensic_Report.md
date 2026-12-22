# sample_project (SAMPLE-PROJECT-37D613) — Forensic Report

## 1. Project Identity & Metadata
- **Display Name:** sample_project
- **Project UUID (GDFO):** `SAMPLE-PROJECT-37D613`
- **Folder Name:** `sample_project`
- **Canonical Folder Path:** `D:\KEYLOCGER\sample_project`
- **Registered At (UTC):** 2026-12-20T18:47:56.824796+00:00
- **Engine / Project Category:** Python Game (Python Game)
- **Programming Languages:** Python
- **Technology Stack / Dependencies:** pygame>=2.5.0
- **Classification:** CONFIRMED
- **Report Version:** v1
- **Evidence Watermark:** `86c6776eb443d87a`
- **Generated (UTC):** 2026-12-20T18:47:57.440763+00:00
- **Generated (IST):** 2026-12-21 00:17:57.440 IST
- **Data Coverage Period (UTC):** 2026-12-20T18:47:56.825801+00:00 to 2026-12-20T18:47:56.829797+00:00
- **Data Coverage Period (IST):** 2026-12-21 00:17:56.825 IST to 2026-12-21 00:17:56.829 IST

## 2. Repository & Branch Information (Live Git Verified)
- **Repository ID:** `REPO-2D578F8549`
- **Repository Mode:** SEPARATE
- **Repository Root:** `D:\KEYLOCGER`
- **Repository Name:** `KEYLOCGER`
- **Active Branch:** `main`
- **HEAD Commit SHA:** `UNBORN (no commits yet)`
- **Remote / GitHub:** `LOCAL ONLY` (Verification: `LOCAL_ONLY (NO REMOTE)`)

## 3. Monitoring Sessions (1)
| Session ID | State | Start UTC | Start IST | Active Duration |
| :--- | :--- | :--- | :--- | :--- |
| SES-C85DE6A9FD | ACTIVE (ACTIVE / PROVISIONAL) | 2026-12-20T18:43:56.826798+00:00 | 2026-12-21 00:13:56 IST | 240.6s |

## 4. File Activity (0)
| UTC | IST | Type | Category | Path |
| :--- | :--- | :--- | :--- | :--- |
| (none) | - | - | - | - |

## 5. Git History & Code Changes (0 diffs)
| UTC | File | Language | +/- | Summary |
| :--- | :--- | :--- | :--- | :--- |
| (none) | - | - | +0/-0 | - |

## 6. IDE, Terminal, Build & AI Activity
- **IDE Events:** 0 | **Terminal Events:** 1 | **Build Events:** 1 | **AI Events:** 0

### IDE Activity
| UTC | Type | Confidence | Summary |
| :--- | :--- | :--- | :--- |
| (none) | - | - | - |

### Terminal Activity (Secrets Redacted)
| UTC | Shell | Command (Redacted) | Exit Code |
| :--- | :--- | :--- | :--- |
| 2026-12-20T18:47:56.826798+00:00 | pwsh | `pytest -q` | 0 |

### Build & Test Activity
| UTC | Kind | Tool | Status | Summary |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-20T18:47:56.826798+00:00 | TEST | pwsh | SUCCESS | TEST via pwsh: pytest -q |

### Authorized AI Activity (INTEGRATION NOT ENABLED)
| UTC | Provider | Type | Confidence | Summary |
| :--- | :--- | :--- | :--- | :--- |
| (none) | - | - | - | - |

### Authorized Document Text Changes (EVIDENCE AVAILABLE)
| IST | File | Editor | Action | State | Content / Deleted |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 2026-12-21 00:17:56.829 IST | notes.txt | GDFOEditor | TEXT_INSERTED | UNSAVED | Sample forensic verification note |

## 7. Keyboard Analytics (Consented Metadata Only — EVIDENCE AVAILABLE)
- **Windows:** 2 | **Total Key Presses:** 431 | **Average KPM:** 84.15

### Full Keyboard Per-Key Counts (Privacy-Safe Metadata Only)
| Key | Count |
| :--- | :--- |
| A | 200 |
| E | 100 |
| SPACE | 83 |
| ENTER | 48 |

### Shortcut Usage (Ctrl+C, Ctrl+V, etc.)
| Shortcut | Count |
| :--- | :--- |
| (none) | 0 |

## 8. Application Activity (EVIDENCE AVAILABLE — 2 intervals, 2 apps)
| Application | Intervals | Start UTC | Duration | Key Presses | Confidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| python.exe | 1 | 2026-12-20T18:43:56 | 180.0s | 283 | VERIFIED |
| Antigravity.exe | 1 | 2026-12-20T18:46:56 | 60.0s | 148 | VERIFIED |

## 9. Forensic Timeline (UTC & IST)
| UTC | IST | Source | Type | Attribution | Confidence | Summary |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 2026-12-20T18:47:56.825801+00:00 | 2026-12-21 00:17:56.825 IST | SessionManager | SESSION_START | ASSIGNED | VERIFIED | Started development session SES-C85DE6A9FD. |
| 2026-12-20T18:47:56.826798+00:00 | 2026-12-21 00:17:56.826 IST | Terminal:pwsh | TERMINAL_COMMAND | ASSIGNED | VERIFIED | [pwsh] pytest -q (exit=0) |
| 2026-12-20T18:47:56.829797+00:00 | 2026-12-21 00:17:56.829 IST | Editor:GDFOEditor | TEXT_INSERTED | ASSIGNED | VERIFIED | TEXT_INSERTED in notes.txt: "Sample forensic verification note" |

## 10. Evidence Confidence, Attribution & Reconciliation
- **Confidence Summary:** `{"VERIFIED": 3, "CORROBORATED": 0, "INFERRED": 0, "UNKNOWN": 0}`
- **Unassigned Events Excluded:** 0 (Reason: unrelated desktop activity not matching project root)
- **Zero-Count Note:** Categories with 0 indicate no evidence was captured/recorded in SQLite (never fabricated).
- **Reconciliation Totals:** `{"sessions": 1, "timeline_events": 3, "keyboard_windows": 2, "total_key_presses": 431, "app_intervals": 2, "distinct_apps": 2, "file_changes": 0, "code_diffs": 0, "document_text_events": 1, "terminal_events": 1, "ai_events": 0, "build_events": 1, "unassigned_events_excluded": 0}`
- **Inventory Status:** COMPLETE (4 entries; 1 excluded dirs)
- **PDF SHA-256:** `7632636cf41311bf4c1bdf2ab3952a417404d61a6dc0c333e3bfb230bd0b5df8`

## 11. Known Limitations
- Historical Git commits do not include live keyboard analytics, terminal exit codes, or AI prompts unless explicitly logged at creation time.
- Interrupted sessions without clean shutdown are marked `timestamp_uncertain=1` rather than fabricating stop times.
- Raw typed text, passwords, clipboard contents, and private messages are never collected.
