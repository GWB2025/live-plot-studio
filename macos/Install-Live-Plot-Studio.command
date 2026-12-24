#!/bin/bash
# A transparent user-level installer for an unsigned, source-based app.
set -eu
if [[ "$(/usr/bin/uname -s)" != "Darwin" ]]; then
  echo "This installer is for macOS only."
  exit 1
fi
here="$(cd "$(dirname "$0")" && pwd -P)"
source_app="$here/Live Plot Studio.app"
identifier="com.gwb2025.liveplotstudio"
if [[ ! -d "$source_app" ]] || [[ "$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$source_app/Contents/Info.plist" 2>/dev/null || true)" != "$identifier" ]]; then
  echo "The Live Plot Studio app bundle is missing or invalid. Extract the entire ZIP again."
  exit 1
fi
destination="/Applications"
if [[ ! -w "$destination" ]]; then
  destination="$HOME/Applications"
  /bin/mkdir -p "$destination"
fi
target="$destination/Live Plot Studio.app"
echo "Live Plot Studio installer 0.1.1"
echo "Destination: $target"
echo "The app requires Python 3.10 or newer. It is not Apple-notarised."
echo "Close any running Live Plot Studio session and export your artwork before continuing."
read -r -p "Install to this location? [y/N] " answer
case "$answer" in y|Y|yes|YES) ;; *) echo "Installation cancelled."; exit 0;; esac
if [[ -e "$target" || -L "$target" ]]; then
  if [[ -L "$target" || "$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$target/Contents/Info.plist" 2>/dev/null || true)" != "$identifier" ]]; then
    echo "An unrecognised item already exists at the destination; no files changed."
    exit 1
  fi
  echo "A previous Live Plot Studio bundle exists. It will be preserved in your Library/Application Support backup folder."
  read -r -p "Replace this recognised application? [y/N] " upgrade
  case "$upgrade" in y|Y|yes|YES) ;; *) echo "Installation cancelled."; exit 0;; esac
fi
if /usr/sbin/lsof -nP -iTCP:8780 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port 8780 is in use. Quit the existing server before installing."
  exit 1
fi
stage="$(/usr/bin/mktemp -d "$destination/.liveplot-install.XXXXXX")"
backup=""
cleanup() {
  if [[ -n "$backup" && -d "$backup" && ! -e "$target" ]]; then
    /bin/mv "$backup" "$target" || echo "Restore your prior app from $backup"
  fi
  /bin/rm -rf "$stage"
}
trap cleanup EXIT
/usr/bin/ditto "$source_app" "$stage/Live Plot Studio.app"
if [[ ! -x "$stage/Live Plot Studio.app/Contents/MacOS/LivePlotStudio" ]]; then
  echo "The copied application executable is not valid."
  exit 1
fi
if [[ -d "$target" ]]; then
  backup_dir="$HOME/Library/Application Support/Live Plot Studio/Backups"
  /bin/mkdir -p "$backup_dir"
  unique="$(/usr/bin/mktemp -d "$backup_dir/previous.XXXXXX")"
  backup="$unique/Live Plot Studio.app"
  /bin/mv "$target" "$backup"
fi
/bin/mv "$stage/Live Plot Studio.app" "$target"
echo "Installed: $target"
if [[ -n "$backup" ]]; then echo "Previous app preserved: $backup"; fi
echo "Launch from Finder. Startup is simulator-only."
read -r -p "Launch Live Plot Studio now? [y/N] " start
case "$start" in y|Y|yes|YES) /usr/bin/open "$target";; esac
