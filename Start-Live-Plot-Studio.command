#!/bin/bash
cd -- "$(dirname -- "$0")" || exit 1
echo "Live Plot Studio — simulator, trusted private Wi-Fi only."
read -r -p "Allow the iPad to pair over your private LAN? [y/N] " answer
case "$answer" in y|Y|yes|YES) exec python3 -m liveplot.server --lan;; *) exec python3 -m liveplot.server;; esac
