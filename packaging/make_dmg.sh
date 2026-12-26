#!/usr/bin/env bash
# Build GDFO.app via PyInstaller and package it into a macOS DMG image.
# Usage: bash packaging/make_dmg.sh [version]
# Requirements (macOS): pyinstaller, hdiutil, python3 (with requirements-macos.txt installed).

set -euo pipefail

VERSION="${1:-0.3.1}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist"
APP_BUNDLE="${DIST_DIR}/GDFO.app"
DMG_STAGING="${REPO_ROOT}/build/dmg_staging"
OUTPUT_DIR="${REPO_ROOT}/Output"
DMG_PATH="${OUTPUT_DIR}/GDFO-${VERSION}-macOS.dmg"

cd "${REPO_ROOT}"

echo "Building GDFO.app with PyInstaller..."
pyinstaller --noconfirm --clean gdfo-macos.spec

if [[ ! -d "${APP_BUNDLE}" ]]; then
    echo "ERROR: Expected app bundle not found at ${APP_BUNDLE}" >&2
    exit 1
fi

echo "Staging DMG contents..."
rm -rf "${DMG_STAGING}"
mkdir -p "${DMG_STAGING}" "${OUTPUT_DIR}"
cp -R "${APP_BUNDLE}" "${DMG_STAGING}/GDFO.app"
ln -s /Applications "${DMG_STAGING}/Applications"

echo "Creating compressed DMG at ${DMG_PATH}..."
rm -f "${DMG_PATH}"
hdiutil create \
    -volname "GDFO ${VERSION}" \
    -srcfolder "${DMG_STAGING}" \
    -ov \
    -format UDZO \
    "${DMG_PATH}"

rm -rf "${DMG_STAGING}"
echo "Done: ${DMG_PATH}"
