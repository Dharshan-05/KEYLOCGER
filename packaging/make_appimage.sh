#!/usr/bin/env bash
# Build GDFO via PyInstaller (if not pre-built) and package it as a Linux AppImage.
# Usage: bash packaging/make_appimage.sh [version]
# Requirements (Linux): pyinstaller, appimagetool (or wget/curl), python3 with Pillow.
# Note: Set APPIMAGE_EXTRACT_AND_RUN=1 in containers/CI without FUSE.

set -euo pipefail

VERSION="${1:-0.3.1}"
ARCH="${ARCH:-$(uname -m)}"
if [[ "${ARCH}" == "amd64" ]]; then
    ARCH="x86_64"
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_ROOT="${REPO_ROOT}/dist"
DIST_TARGET="${DIST_ROOT}/GDFO"
APPDIR="${REPO_ROOT}/build/GDFO.AppDir"
OUTPUT_DIR="${REPO_ROOT}/Output"
APPIMAGE_NAME="GDFO-${VERSION}-${ARCH}.AppImage"
APPIMAGE_PATH="${OUTPUT_DIR}/${APPIMAGE_NAME}"
DIST_APPIMAGE_PATH="${DIST_ROOT}/${APPIMAGE_NAME}"
PYTHON_BIN="$(command -v python3 || command -v python || true)"

cd "${REPO_ROOT}"
mkdir -p "${DIST_ROOT}" "${OUTPUT_DIR}"

echo "=== Initial dist/ and Output/ state ==="
ls -la "${DIST_ROOT}" "${OUTPUT_DIR}" || true

if [[ ! -e "${DIST_TARGET}" ]]; then
    echo "dist/GDFO not found; building Linux bundle with PyInstaller..."
    if command -v pyinstaller >/dev/null 2>&1; then
        pyinstaller --noconfirm --clean gdfo-linux.spec
    elif [[ -n "${PYTHON_BIN}" ]]; then
        "${PYTHON_BIN}" -m PyInstaller --noconfirm --clean gdfo-linux.spec
    else
        echo "ERROR: Neither pyinstaller nor python3/python found on PATH." >&2
        exit 1
    fi
fi

if [[ ! -e "${DIST_TARGET}" ]]; then
    echo "ERROR: Expected PyInstaller output not found at ${DIST_TARGET}" >&2
    ls -la "${DIST_ROOT}" || true
    exit 1
fi

echo "=== Assembling AppDir at ${APPDIR} ==="
rm -rf "${APPDIR}"
mkdir -p \
    "${APPDIR}/usr/bin" \
    "${APPDIR}/usr/share/applications" \
    "${APPDIR}/usr/share/icons/hicolor/256x256/apps"

if [[ -d "${DIST_TARGET}" && -f "${DIST_TARGET}/GDFO" ]]; then
    echo "Detected PyInstaller onedir bundle at ${DIST_TARGET}"
    cp -R "${DIST_TARGET}" "${APPDIR}/usr/bin/GDFO"
    chmod +x "${APPDIR}/usr/bin/GDFO/GDFO"
    RUN_REL="usr/bin/GDFO/GDFO"
elif [[ -f "${DIST_TARGET}" ]]; then
    echo "Detected PyInstaller onefile binary at ${DIST_TARGET}"
    cp "${DIST_TARGET}" "${APPDIR}/usr/bin/GDFO"
    chmod +x "${APPDIR}/usr/bin/GDFO"
    RUN_REL="usr/bin/GDFO"
else
    echo "ERROR: ${DIST_TARGET} is neither a file nor a directory containing GDFO." >&2
    ls -la "${DIST_TARGET}" || true
    exit 1
fi

cat > "${APPDIR}/AppRun" <<EOF
#!/usr/bin/env bash
HERE="\$(dirname "\$(readlink -f "\${0}")")"
exec "\${HERE}/${RUN_REL}" "\$@"
EOF
chmod +x "${APPDIR}/AppRun"

# Desktop entry at AppDir root and standard XDG location (Icon=gdfo matches gdfo.png)
cp "${REPO_ROOT}/packaging/gdfo.desktop" "${APPDIR}/gdfo.desktop"
cp "${REPO_ROOT}/packaging/gdfo.desktop" "${APPDIR}/usr/share/applications/gdfo.desktop"

# Ensure a valid 256x256 PNG icon exists at AppDir/gdfo.png and hicolor icon path
ICON_OUT="${APPDIR}/gdfo.png"
if [[ -f "${REPO_ROOT}/assets/gdfo.png" ]]; then
    cp "${REPO_ROOT}/assets/gdfo.png" "${ICON_OUT}"
elif [[ -n "${PYTHON_BIN}" ]]; then
    "${PYTHON_BIN}" - "${REPO_ROOT}/assets/gdfo.ico" "${ICON_OUT}" <<'PYEOF'
import sys
from pathlib import Path
from PIL import Image

ico_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])

try:
    if ico_path.exists():
        img = Image.open(ico_path).convert("RGBA")
        if img.size != (256, 256):
            img = img.resize((256, 256))
        img.save(out_path, format="PNG")
        print(f"Converted {ico_path} -> {out_path} (256x256 PNG)")
    else:
        raise FileNotFoundError(f"Icon not found: {ico_path}")
except Exception as exc:
    print(f"Icon conversion failed ({exc}); generating fallback 256x256 PNG.")
    fallback = Image.new("RGBA", (256, 256), (26, 32, 44, 255))
    fallback.save(out_path, format="PNG")
PYEOF
else
    echo "ERROR: Neither assets/gdfo.png nor python3/python (with Pillow) available to create gdfo.png." >&2
    exit 1
fi
cp "${ICON_OUT}" "${APPDIR}/usr/share/icons/hicolor/256x256/apps/gdfo.png"

echo "=== AppDir layout before appimagetool ==="
ls -la "${APPDIR}" "${APPDIR}/usr/bin" || true

# Resolve appimagetool (PATH -> /usr/local/bin/appimagetool -> download locally)
APPIMAGETOOL="$(command -v appimagetool || true)"
if [[ -z "${APPIMAGETOOL}" && -x "/usr/local/bin/appimagetool" ]]; then
    APPIMAGETOOL="/usr/local/bin/appimagetool"
fi
if [[ -z "${APPIMAGETOOL}" && -x "${REPO_ROOT}/appimagetool-x86_64.AppImage" ]]; then
    APPIMAGETOOL="${REPO_ROOT}/appimagetool-x86_64.AppImage"
fi
if [[ -z "${APPIMAGETOOL}" ]]; then
    DL_URL="https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
    DL_PATH="${REPO_ROOT}/appimagetool-x86_64.AppImage"
    echo "appimagetool not found; downloading to ${DL_PATH}..."
    if command -v wget >/dev/null 2>&1; then
        wget -q -O "${DL_PATH}" "${DL_URL}"
    elif command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "${DL_PATH}" "${DL_URL}"
    else
        echo "ERROR: appimagetool not found and neither wget nor curl is available." >&2
        exit 1
    fi
    chmod +x "${DL_PATH}"
    APPIMAGETOOL="${DL_PATH}"
fi
echo "Using appimagetool: ${APPIMAGETOOL}"

# Pass --no-appstream when supported to avoid appstream validation failures
EXTRA_ARGS=()
HELP_OUT="$(APPIMAGE_EXTRACT_AND_RUN=1 "${APPIMAGETOOL}" --help 2>&1 || true)"
if [[ "${HELP_OUT}" == *"--no-appstream"* ]]; then
    EXTRA_ARGS+=(--no-appstream)
fi

rm -f "${APPIMAGE_PATH}" "${DIST_APPIMAGE_PATH}"
echo "=== Creating AppImage at ${APPIMAGE_PATH} (ARCH=${ARCH}) ==="
if ! ARCH="${ARCH}" "${APPIMAGETOOL}" "${EXTRA_ARGS[@]}" "${APPDIR}" "${APPIMAGE_PATH}"; then
    echo "Direct appimagetool invocation failed; retrying with --appimage-extract-and-run..."
    ARCH="${ARCH}" APPIMAGE_EXTRACT_AND_RUN=1 \
        "${APPIMAGETOOL}" --appimage-extract-and-run "${EXTRA_ARGS[@]}" "${APPDIR}" "${APPIMAGE_PATH}"
fi

if [[ ! -f "${APPIMAGE_PATH}" ]]; then
    echo "ERROR: appimagetool exited 0 but ${APPIMAGE_PATH} was not created." >&2
    exit 1
fi

cp -f "${APPIMAGE_PATH}" "${DIST_APPIMAGE_PATH}"

echo "=== Final dist/ and Output/ state ==="
ls -la "${DIST_ROOT}" "${OUTPUT_DIR}" || true
echo "Done: ${APPIMAGE_PATH}"
