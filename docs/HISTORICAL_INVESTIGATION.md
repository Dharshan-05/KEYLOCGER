# Historical Investigation & Code Diff Analysis

## Modules
- `HistoricalProjectInvestigator` (`src/gdfo/analysis/historical_investigator.py`)
- `CodeDiffAnalyzer` (`src/gdfo/analysis/code_diff_analyzer.py`)
- `TimelineReconstructionEngine` (`src/gdfo/analysis/timeline_engine.py`)

## Capabilities
- Inspects real Git commit history and file changes without modifying repository state.
- Performs Tree-sitter / AST / regex symbol analysis for Python, C#, JavaScript, TypeScript, GDScript, and C/C++, extracting lines added/removed and symbols added/modified.
- Reconstructs a chronological UTC/IST timeline per project.

## Non-Fabrication Guarantee
- Historical Git commits are clearly separated from live monitoring evidence.
- Historical IDE, keyboard, terminal, or session activity is **never** invented when not recorded at creation time.
