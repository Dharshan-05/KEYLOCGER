# End-to-End Validation

## Automated Test Coverage
- `tests/test_master_e2e_validation.py` validates Scenarios 1–10 using temporary workspaces and local bare Git remotes (never real user repos or external GitHub remotes):
  1. Two independent Git repositories (`SEPARATE`).
  2. One monorepo with two separate games (`SHARED`).
  3. One non-Git local game project (`NONE`).
  4. Unrelated desktop application activity (`UNASSIGNED` exclusion).
  5. Real file modifications and Git commits.
  6. Session pause, resume, stop, and restart recovery.
  7. Report regeneration following new evidence.
  8. Local bare Git remote synchronization & `ls-remote` verification.
  9. Unrelated dirty Git files preserved during sync.
  10. Secret detection, network/remote failure, and rejected push handling.
- `tests/test_project_reporting_and_sync.py` validates all 22 reporting & sync unit/integration scenarios.
- `tests/test_all_13_modules.py` validates all 13 UI modules in `ForensicsMainWindow`.
