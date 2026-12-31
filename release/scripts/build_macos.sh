#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RELEASE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$RELEASE_DIR/.." && pwd)"

HOST_UNAME="$(uname -m)"
if [ $# -ge 1 ] && [ -n "${1:-}" ]; then
  ARCH_SUFFIX="$1"
elif [ "$HOST_UNAME" = "arm64" ]; then
  ARCH_SUFFIX="arm64"
else
  ARCH_SUFFIX="x64"
fi

if [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PY_BIN="$ROOT_DIR/.venv/bin/python"
else
  PY_BIN="$(command -v python3)"
fi

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/markday_pyi_work.XXXXXX")"
DMG_STAGING="$(mktemp -d "${TMPDIR:-/tmp}/markday_dmg_stage.XXXXXX")"
ICONSET_DIR="$SCRIPT_DIR/Markday.iconset"
ICNS_FILE="$ROOT_DIR/assets/app_icon.icns"
SPEC_FILE="$SCRIPT_DIR/markday_macos.spec"
APP_BUNDLE="$RELEASE_DIR/Markday.app"
DIST_RAW_DIR="$RELEASE_DIR/Markday"
OUT_DMG="$RELEASE_DIR/Markday_macOS_${ARCH_SUFFIX}.dmg"

cleanup() {
  rm -rf "$WORK_DIR" "$DMG_STAGING" "$ICONSET_DIR" "$DIST_RAW_DIR"
}
trap cleanup EXIT

cd "$ROOT_DIR"

echo "[1/7] Building web bundle (web/index.html)..."
"$PY_BIN" "$ROOT_DIR/core/web_builder.py"

echo "[2/7] Running unit tests..."
"$PY_BIN" -m unittest discover -s "$ROOT_DIR/tests" -v

echo "[3/7] Generating macOS .icns icon..."
rm -rf "$ICONSET_DIR" "$ICNS_FILE"
mkdir -p "$ICONSET_DIR"
"$PY_BIN" - "$ROOT_DIR/assets/app_icon.png" "$ICONSET_DIR" <<'PYEOF'
import os
import sys
from PIL import Image

src_png, out_dir = sys.argv[1], sys.argv[2]
img = Image.open(src_png).convert("RGBA")
targets = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
resampler = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.LANCZOS)
for filename, size in targets:
    resized = img.resize((size, size), resampler)
    resized.save(os.path.join(out_dir, filename), format="PNG")
PYEOF
iconutil -c icns "$ICONSET_DIR" -o "$ICNS_FILE"

echo "[4/7] Packaging Markday.app with PyInstaller..."
rm -rf "$APP_BUNDLE" "$DIST_RAW_DIR" "$OUT_DMG"
mkdir -p "$RELEASE_DIR"
"$PY_BIN" -m PyInstaller --noconfirm --clean --distpath "$RELEASE_DIR" --workpath "$WORK_DIR" "$SPEC_FILE"

if [ ! -d "$APP_BUNDLE" ]; then
  echo "ERROR: $APP_BUNDLE was not produced!" >&2
  exit 1
fi
for forbidden in \
  "$APP_BUNDLE/Contents/Resources/Personal" \
  "$APP_BUNDLE/Contents/MacOS/Personal" \
  "$APP_BUNDLE/Contents/Frameworks/Personal" \
  "$APP_BUNDLE/Contents/Resources/data" \
  "$APP_BUNDLE/Contents/MacOS/data" \
  "$APP_BUNDLE/Contents/Frameworks/data"; do
  if [ -e "$forbidden" ]; then
    echo "SECURITY ABORT: private path leaked into bundle: $forbidden" >&2
    exit 1
  fi
done

echo "[5/7] Ad-hoc signing Markday.app..."
while IFS= read -r -d '' bin_file; do
  codesign --force --sign - "$bin_file"
done < <(find "$APP_BUNDLE/Contents" -type f \( -name "*.dylib" -o -name "*.so" \) -print0)

while IFS= read -r -d '' fw_dir; do
  codesign --force --sign - "$fw_dir"
done < <(find "$APP_BUNDLE/Contents" -type d -name "*.framework" -print0)

if [ -f "$APP_BUNDLE/Contents/MacOS/MarkdayMCP" ]; then
  codesign --force --sign - "$APP_BUNDLE/Contents/MacOS/MarkdayMCP"
fi
codesign --force --sign - "$APP_BUNDLE/Contents/MacOS/Markday"
codesign --force --deep --sign - "$APP_BUNDLE"
codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE"

echo "[6/7] Smoke-testing frozen MarkdayMCP binary..."
"$APP_BUNDLE/Contents/MacOS/MarkdayMCP" --help >/dev/null

echo "[7/7] Creating DMG archive ($OUT_DMG)..."
cp -R "$APP_BUNDLE" "$DMG_STAGING/Markday.app"
ln -s /Applications "$DMG_STAGING/Applications"
hdiutil create -volname "Markday" -srcfolder "$DMG_STAGING" -ov -format UDZO "$OUT_DMG"

# Keep generated bundle/icon outside git working tree after packing DMG
rm -rf "$APP_BUNDLE" "$ICNS_FILE"

ls -lh "$OUT_DMG"
