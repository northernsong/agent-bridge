#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/dist/Agent Bridge.app"
DEST="${1:-/Applications/Agent Bridge.app}"

if [[ ! -d "$APP" ]]; then
  "$ROOT/scripts/build-app.sh"
fi

rm -rf "$DEST"
cp -R "$APP" "$DEST"
echo "Installed $DEST"
