"""Tests validating GitHub Actions CI and release workflow definitions."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_build_cross_platform_linux_uploads_single_verified_appimage() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "build-cross-platform.yml").read_text(encoding="utf-8")
    linux_section = wf.split("build-linux:", 1)[1]

    # Must run AppImage packaging without requiring FUSE
    assert 'APPIMAGE_EXTRACT_AND_RUN: "1"' in linux_section
    assert "bash packaging/make_appimage.sh" in linux_section

    # Must verify non-empty AppImage and emit SHA-256 before upload
    verify_idx = linux_section.index("name: Verify Linux AppImage")
    upload_idx = linux_section.index("name: Upload Linux AppImage")
    assert verify_idx < upload_idx
    assert "test -s Output/GDFO-0.3.1-x86_64.AppImage" in linux_section
    assert "sha256sum Output/GDFO-0.3.1-x86_64.AppImage" in linux_section

    # Must upload ONLY Output/*.AppImage (no duplicate dist/*.AppImage) and fail if missing
    upload_block = linux_section[upload_idx:]
    assert "path: Output/*.AppImage" in upload_block
    assert "dist/*.AppImage" not in upload_block
    assert "if-no-files-found: error" in upload_block
    assert "if-no-files-found: warn" not in upload_block


def test_release_workflow_builds_verifies_and_publishes() -> None:
    rel_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    assert rel_path.exists()
    wf = rel_path.read_text(encoding="utf-8")

    assert "tags:" in wf and "'v*'" in wf
    assert "contents: write" in wf
    assert 'APPIMAGE_EXTRACT_AND_RUN: "1"' in wf
    assert "path: Output/*.AppImage" in wf
    assert "dist/*.AppImage" not in wf
    assert "path: Output/*.dmg" in wf
    assert "if-no-files-found: error" in wf
    assert "sha256sum" in wf
    assert "softprops/action-gh-release@v2" in wf


def test_readme_documents_ci_and_releases() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert ".github/workflows/build-cross-platform.yml" in readme
    assert ".github/workflows/release.yml" in readme
    assert "Output/*.AppImage" in readme
