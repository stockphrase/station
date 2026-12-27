#!/usr/bin/env bash
# Remove Station's command, app-menu entry and cache. Your journal folder is not touched.
set -euo pipefail
rm -f "$HOME/.local/bin/station"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/station.desktop"
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/station"
echo "Removed the station command, the app-menu entry and the index cache."
echo "Your journal and ${XDG_CONFIG_HOME:-$HOME/.config}/station are untouched."
echo "Delete this folder to remove the program itself."
