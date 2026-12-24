#!/bin/bash
# Native unsigned flat package; must run on macOS.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$ROOT"
if [[ "$(uname -s)" != Darwin ]]; then
  echo "pkgbuild requires macOS; use python3 macos/build_installer.py for the ZIP." >&2
  exit 1
fi
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$ROOT/dist"
python3 macos/build_installer.py --bundle-only --output "$stage/payload"
python3 macos/build_installer.py --output "$ROOT/dist"
pkg="$ROOT/dist/Live-Plot-Studio-0.1.1-macOS.pkg"
/usr/bin/pkgbuild --root "$stage/payload" --install-location /Applications \
  --identifier com.gwb2025.liveplotstudio.installer --version 0.1.1 "$pkg"
# Verify that Apple Installer can expand and read the actual payload.
/usr/sbin/pkgutil --expand-full "$pkg" "$stage/expanded"
plist="$(find "$stage/expanded" -path '*/Live Plot Studio.app/Contents/Info.plist' -print -quit)"
test -n "$plist"
test "$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$plist")" = "com.gwb2025.liveplotstudio"
test -x "$(dirname "$plist")/MacOS/LivePlotStudio"
printf 'Verified native package: %s\n' "$pkg"
