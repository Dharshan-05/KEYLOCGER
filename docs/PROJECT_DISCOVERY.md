# Project Discovery & Folder Selection

## Modules
- `GameProjectDiscovery` (`src/gdfo/discovery/project_discovery.py`)
- `MultiRepoGitManager` (`src/gdfo/discovery/git_manager.py`)

## Supported Engines & Signatures
- **Unity**: `Assets/` + `ProjectSettings/ProjectVersion.txt`
- **Godot**: `project.godot`
- **Unreal Engine**: `*.uproject`
- **Python Games**: `pyproject.toml` / `requirements.txt` / `setup.py` or top-level `.py` imports for `pygame`, `arcade`, `panda3d`, `ursina`, `pyglet`, `pyray`, `raylib`
- **JavaScript / TypeScript Games**: `package.json` dependencies for `phaser`, `pixi.js`, `three`, `babylonjs`, `@babylonjs/core`, `kaplay`, `kaboom`
- **Custom**: Configurable marker files or manual configuration via `add_project_folder`

## Git & Monorepo Handling
- Walks upward from the selected project root to locate `.git` (standard repo or worktree).
- Extracts `repo_root`, `remote_url`, `remote_protocol` (`HTTPS`, `SSH`, `LOCAL`, `NONE`), `default_branch`, and `head_sha`.
- Classifies repositories as `SEPARATE`, `SHARED` (multiple games in one monorepo), or `NONE`.
- Assigns stable `project_id` and configures `<project-root>/.gdfo/reports/` for `add_project_folder`.
