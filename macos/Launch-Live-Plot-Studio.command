#!/bin/bash
# No hardware option is passed by this application launcher.
set -u
here="$(cd "$(dirname "$0")" && pwd -P)" || exit 1
cd "$here" || exit 1
echo "Live Plot Studio 0.1.1 — Simulator"
echo "No USB connection or physical motion will be initiated."
echo
PY=""
for candidate in /opt/homebrew/bin/python3 /usr/local/bin/python3 "$HOME/.local/bin/python3" "$(command -v python3 2>/dev/null || true)"; do
  if [[ -n "$candidate" && -x "$candidate" ]] && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3,10))' >/dev/null 2>&1; then
    PY="$candidate"; break
  fi
done
if [[ -z "$PY" ]]; then
  echo "Python 3.10 or newer is required. Install Python from python.org or Homebrew, then reopen the app."
  read -r -p "Press Return to close this window. " _
  exit 1
fi
read -r -p "Allow an iPad to pair over your trusted private Wi-Fi? [y/N] " answer
args=(--open-browser)
case "$answer" in y|Y|yes|YES) args+=(--lan);; esac
echo "Using $PY"
echo "Keep this window open. Press Control-C when you have exported your drawing and wish to stop."
"$PY" -m liveplot.server "${args[@]}"
result=$?
if [[ $result -ne 0 ]]; then
  read -r -p "The server stopped with an error. Press Return to close. " _
fi
exit "$result"
