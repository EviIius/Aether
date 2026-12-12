#!/bin/sh
# Build Aether for Mac (desktop/): Aether in its own window, with a real browser beside the
# chat. Installs ~/Applications/Aether.app, signed for this Mac only (ad hoc).
#
#     make desktop
#
# The app opens the Aether already running on this Mac (http://127.0.0.1:8787). Keep it
# open (closing the window keeps it running in the Dock) so Aether can use its browser,
# also from the phone. To open it at login: System Settings › General › Login Items.
set -eu

if [ "$(uname)" != Darwin ]; then
  echo "Aether for Mac builds on a Mac." >&2
  exit 1
fi

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DESK="$ROOT/desktop"
APP="${AETHER_APP:-$HOME/Applications/Aether.app}"
ID="local.aether.desktop"

cd "$DESK"
npm ci --no-audit --no-fund
# npm may skip Electron's own download step; fetch the app it is built from if so.
[ -d node_modules/electron/dist/Electron.app ] || node node_modules/electron/install.js
npm run check

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
BUILT="$STAGE/Aether.app"
cp -R node_modules/electron/dist/Electron.app "$BUILT"
RES="$BUILT/Contents/Resources"
rm -f "$RES/default_app.asar"
mkdir "$RES/app"
cp package.json main.js preload.js browser-preload.js sites.js offline.html "$RES/app/"

PLIST="$BUILT/Contents/Info.plist"
set_key() {
  /usr/libexec/PlistBuddy -c "Set :$1 $2" "$PLIST" 2>/dev/null ||
    /usr/libexec/PlistBuddy -c "Add :$1 string $2" "$PLIST"
}
set_key CFBundleName Aether
set_key CFBundleDisplayName Aether
set_key CFBundleIdentifier "$ID"

# The icon, at every size the Mac asks for.
ICONS="$STAGE/Aether.iconset"
mkdir "$ICONS"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" icon.png --out "$ICONS/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" icon.png --out "$ICONS/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONS" -o "$RES/electron.icns"

xattr -cr "$BUILT"
codesign --force --deep --sign - "$BUILT"

# Quit a running copy, then put the new one in place.
if pgrep -f "$APP/Contents/MacOS/" >/dev/null 2>&1; then
  osascript -e "tell application id \"$ID\" to quit" >/dev/null 2>&1 || true
  sleep 2
fi
mkdir -p "$(dirname "$APP")"
rm -rf "$APP"
mv "$BUILT" "$APP"

echo "Built $APP"
echo "Open it with: open \"$APP\""
