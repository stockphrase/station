#!/usr/bin/env bash
# Install Station for this user on Pop!_OS (or any Ubuntu-based system).
#
#   ./install.sh               everything, including the app window
#   ./install.sh --no-window   skip the window; Station opens in your browser
#
# Everything goes into .venv inside this folder; nothing is installed system-wide.
set -euo pipefail
cd "$(dirname "$0")"
HERE="$(pwd)"
WINDOW=1
[[ "${1:-}" == "--no-window" ]] && WINDOW=0

if ! command -v python3 >/dev/null; then
  echo "Python 3 is needed:  sudo apt install python3"; exit 1
fi
if ! python3 -c "import venv, ensurepip" 2>/dev/null; then
  echo "Python's venv module is needed:  sudo apt install python3-venv"; exit 1
fi

echo "Setting up Station in $HERE/.venv …"
python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -e .

if [[ $WINDOW == 1 ]]; then
  echo "Installing the app window (this download is large, about 150 MB) …"
  if ! .venv/bin/pip install --quiet -e ".[window]"; then
    echo "The window library didn't install, so Station will open in your browser."
    echo "You can try again later with:  $HERE/.venv/bin/pip install -e '.[window]'"
  fi
fi

# Station used to be called Lantern: remove that name's command and menu entry.
if [[ -L "$HOME/.local/bin/lantern" ]]; then rm -f "$HOME/.local/bin/lantern"; fi
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/lantern.desktop"
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/lantern"

# The `station` command
mkdir -p "$HOME/.local/bin"
ln -sf "$HERE/.venv/bin/station" "$HOME/.local/bin/station"

# The app-menu entry, so Station appears in COSMIC's launcher and can be pinned to the dock
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS"
cat > "$APPS/station.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Station
Comment=Your journal, trackers and dashboard
Exec="$HERE/.venv/bin/station" app
Icon=$HERE/station/web/icon.svg
Terminal=false
Categories=Office;Utility;
Keywords=journal;diary;habits;tracker;
StartupNotify=true
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

# Where the journal lives
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/station/config.yaml"
if [[ ! -f "$CONFIG" ]]; then
  echo
  read -r -p "Where should your journal folder be? [~/Journal] " JPATH
  JPATH="${JPATH:-$HOME/Journal}"
  JPATH="${JPATH/#\~/$HOME}"
  "$HERE/.venv/bin/station" init "$JPATH"
fi

echo
echo "Station is installed. Open it from your app launcher, or run:  station"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "(Open a new terminal first so the station command is found.)";;
esac
