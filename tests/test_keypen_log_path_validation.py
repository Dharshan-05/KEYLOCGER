from pathlib import Path

import pytest

from gdfo.ui.main_window import ForensicsMainWindow


def test_validate_log_path_accepts_paths_under_allowed_roots(tmp_path: Path) -> None:
    allowed_root = Path.home() / "AppData" / "Local" / "GDFO"
    candidate = allowed_root / "log.txt"

    assert ForensicsMainWindow._validate_log_path(candidate) == candidate.resolve()


def test_validate_log_path_rejects_directories(tmp_path: Path) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()

    with pytest.raises(ValueError, match="Log path is a directory"):
        ForensicsMainWindow._validate_log_path(directory)


def test_validate_log_path_rejects_paths_outside_allowed_roots(tmp_path: Path) -> None:
    candidate = tmp_path / "log.txt"

    with pytest.raises(ValueError, match="outside allowed directories"):
        ForensicsMainWindow._validate_log_path(candidate)