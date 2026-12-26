#!/usr/bin/env bash
# Build GDFO onedir bundle via PyInstaller and package it as a Linux AppImage.
# Usage: bash packaging/make_appimage.sh [version]
# Requirements (Linux): pyinstaller, appimagetool (in PATH or ./tools/appimagetool), python3.

set -euo pipefail

VERSION="${1:-0.3.1}"
ARCH="$(uname -m)"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${REPO_ROOT}/dist/GDFO"
APPDIR="${REPO_ROOT}/build/GDFO.AppDir"
OUTPUT_DIR="${REPO_ROOT}/Output"
APPIMAGE_PATH="${OUTPUT_DIR}/GDFO-${VERSION}-${ARCH}.AppImage"

cd "${REPO_ROOT}"

echo "Building Linux bundle with PyInstaller..."
pyinstaller --noconfirm --clean gdfo-linux.spec

if [[ ! -d "${DIST_DIR}" ]]; then
    echo "ERROR: Expected PyInstaller output directory not found at ${DIST_DIR}" >&2
    exit 1
fi

echo "Assembling AppDir at ${APPDIR}..."
rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${OUTPUT_DIR}"
cp -R "${DIST_DIR}/." "${APPDIR}/usr/bin/"
cp "${REPO_ROOT}/packaging/gdfo.desktop" "${APPDIR}/gdfo.desktop"

if [[ -f "${REPO_ROOT}/assets/gdfo.png" ]]; then
    cp "${REPO_ROOT}/assets/gdfo.png" "${APPDIR}/gdfo.png"
else
    cp "${REPO_ROOT}/assets/gdfo.ico" "${APPDIR}/gdfo.ico"
fi

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/GDFO" "$@"
EOF
chmod +x "${APPDIR}/AppRun"

APPIMAGETOOL="$(command -v appimagetool || true)"
if [[ -z "${APPIMAGETOOL}" && -x "${REPO_ROOT}/tools/appimagetool" ]]; then
    APPIMAGETOOL="${REPO_ROOT}/tools/appimagetool"
fi
if [[ -z "${APPIMAGETOOL}" ]]; then
    echo "ERROR: appimagetool not found in PATH or ./tools/appimagetool" >&2
    exit 1
fi

echo "Creating AppImage at ${APPIMAGE_PATH}..."
ARCH="${ARCH}" "${APPIMAGETOOL}" "${APPDIR}" "${APPIMAGE_PATH}"
echo "Done: ${APPIMAGE_PATH}"
