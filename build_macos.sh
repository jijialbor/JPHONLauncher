#!/usr/bin/env bash
# JPHON Launcher — macOS build. Must be run ON macOS (a Windows build cannot produce a Mac app).
#
#   ./build_macos.sh                 build JPHON Launcher.app and a .dmg for this Mac's architecture
#
# Optional code signing / notarization (recommended for distribution; needs an Apple Developer ID):
#   export JPHON_CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#   export JPHON_NOTARY_PROFILE="jphon-notary"     # created with: xcrun notarytool store-credentials
set -euo pipefail
cd "$(dirname "$0")"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "build_macos.sh must be run on macOS." >&2
  exit 1
fi

PY=${PYTHON:-python3}
if [[ ! -x .venv/bin/python ]]; then
  echo "Creating virtual environment…"
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements-dev.txt

VERSION=$(.venv/bin/python -c "from core.paths import APP_VERSION; print(APP_VERSION)")
ARCH=$(uname -m)            # arm64 (Apple Silicon) or x86_64 (Intel)
[[ "$ARCH" == "x86_64" ]] && ARCH_LABEL="x64" || ARCH_LABEL="$ARCH"
echo "JPHON Launcher $VERSION — macOS $ARCH_LABEL"

echo "[1/4] Running tests…"
.venv/bin/python -m pytest -q tests

echo "[2/4] Building JPHON Launcher.app…"
rm -rf "build/JPHONLauncher" "dist/JPHON Launcher" "dist/JPHON Launcher.app"
.venv/bin/python -m PyInstaller --noconfirm --clean JPHONLauncher.spec
APP="dist/JPHON Launcher.app"

if [[ -n "${JPHON_CODESIGN_IDENTITY:-}" ]]; then
  echo "      Signing with: $JPHON_CODESIGN_IDENTITY"
  codesign --force --deep --options runtime --timestamp --sign "$JPHON_CODESIGN_IDENTITY" "$APP"
  codesign --verify --deep --strict "$APP"
else
  echo "      Not code-signed (set JPHON_CODESIGN_IDENTITY to sign). Gatekeeper will warn users on first open."
fi

echo "[3/4] Creating the disk image…"
mkdir -p dist/installer
DMG="dist/installer/JPHON-Launcher-${VERSION}-macOS-${ARCH_LABEL}.dmg"
STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -volname "JPHON Launcher" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
rm -rf "$STAGE"

if [[ -n "${JPHON_CODESIGN_IDENTITY:-}" ]]; then
  codesign --force --timestamp --sign "$JPHON_CODESIGN_IDENTITY" "$DMG"
  if [[ -n "${JPHON_NOTARY_PROFILE:-}" ]]; then
    echo "      Notarizing…"
    xcrun notarytool submit "$DMG" --keychain-profile "$JPHON_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  fi
fi

echo "[4/4] SHA-256…"
( cd dist/installer && shasum -a 256 "$(basename "$DMG")" | tee "$(basename "$DMG").sha256" )

echo
echo "Build complete:"
echo "  Application : $APP"
echo "  Disk image  : $DMG"
echo "Publish it in a GitHub release of jijialbor/JPHONLauncher (tag v$VERSION). See docs/RELEASING.md."
