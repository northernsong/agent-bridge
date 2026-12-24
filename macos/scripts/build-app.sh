#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKG="$ROOT/AgentBridgeApp"
DIST="$ROOT/dist"
APP_NAME="Agent Bridge"
APP="$DIST/${APP_NAME}.app"
CONTENTS="$APP/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES="$CONTENTS/Resources"
SVG="$PKG/Resources/AppIcon.svg"

cd "$PKG"
swift build -c release --product AgentBridgeApp

BIN="$(swift build -c release --show-bin-path)/AgentBridgeApp"
if [[ ! -x "$BIN" ]]; then
  echo "release binary not found: $BIN" >&2
  exit 1
fi

rm -rf "$APP"
mkdir -p "$MACOS_DIR" "$RES" "$DIST"
cp "$BIN" "$MACOS_DIR/AgentBridge"
chmod 755 "$MACOS_DIR/AgentBridge"
cp "$SVG" "$RES/AppIcon.svg"

ICON_PNG="$DIST/AppIcon.png"
render_png() {
  local out="$1"
  local px="$2"
  if command -v rsvg-convert >/dev/null 2>&1; then
    rsvg-convert -w "$px" -h "$px" "$SVG" -o "$out"
    return
  fi
  if command -v magick >/dev/null 2>&1; then
    magick -background none "$SVG" -resize "${px}x${px}" "$out"
    return
  fi
  swift "$ROOT/scripts/make-icon.swift" "$out" "$px"
}

render_png "$ICON_PNG" 1024

ICONSET="$DIST/AppIcon.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$ICON_PNG" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$ICON_PNG" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RES/AppIcon.icns"

cat > "$CONTENTS/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>Agent Bridge</string>
  <key>CFBundleExecutable</key>
  <string>AgentBridge</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.northernsong.agent-bridge</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Agent Bridge</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>0.1.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSPrincipalClass</key>
  <string>NSApplication</string>
  <key>NSUserNotificationAlertStyle</key>
  <string>banner</string>
</dict>
</plist>
EOF

echo "Built $APP"
