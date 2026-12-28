#!/bin/sh
# macOS and Linux: a .venv with the app's and the engine's dependencies (setup.bat on Windows).
#   ./setup.sh             the window, and the command workroom for the terminal
#   ./setup.sh --console   the terminal alone, for a server or a small machine: 750 MB instead of 1.6 GB, and no window
# Needs Python 3.11 or newer: on a Mac, `brew install python@3.12` or python.org's installer.
set -e
cd "$(dirname "$0")"
console=""
for word in "$@"; do
  case "$word" in
    --console) console=1 ;;
    -h|--help) sed -n '2,5s/^# \{0,1\}//p' setup.sh; exit 0 ;;
    *) echo "setup.sh does not know $word. ./setup.sh installs everything, ./setup.sh --console the terminal alone." >&2; exit 2 ;;
  esac
done
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
      PYTHON="$candidate"
      break
    fi
  done
fi
if [ -z "$PYTHON" ]; then
  echo "Python 3.11 or newer was not found. On a Mac: brew install python@3.12" >&2
  exit 1
fi
# A .venv begun on a system without its python3-venv has no pip: it is finished here.
.venv/bin/python -m pip --version >/dev/null 2>&1 || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
plain=""
if [ -z "$console" ] && ! .venv/bin/python -m pip install -r requirements.txt -r requirements-engine.txt; then
  echo
  echo "The window's packages could not be installed (the reason is above). Installing the terminal alone."
  console=1
fi
if [ -n "$console" ]; then
  .venv/bin/python -m pip install -r agent_sim/requirements.txt
  if ! .venv/bin/python -m pip install -r requirements-terminal.txt; then
    # Qt has no packages for an older or a rarer Linux (glibc before 2.34, on ARM before 2.39, Alpine). The engine's are there, and it
    # has a plain console of its own.
    echo
    echo "Qt, which keeps the chats, could not be installed here (the reason is above). The plain console works without it."
    plain=1
  fi
fi
# The MCP servers that come with the app run on packages of their own (scripts/vendor_mcp.py):
# network, browser and machine-pilot everywhere, desktop-pilot on Linux (it does not run on macOS).
# pip would compare them with the app's own packages and say "ERROR" where nothing is wrong.
servers="network"
if [ -z "$console" ]; then
  servers="network browser machine-pilot"
  if [ "$(uname)" = "Linux" ]; then servers="$servers desktop-pilot"; fi
fi
for server in $servers; do
  .venv/bin/python -m pip install --upgrade --no-warn-conflicts --target "mcp-servers/$server/packages" \
    -r "mcp-servers/$server/requirements.txt" || echo "$server's packages were not installed; the app works without it."
done
chmod +x start.sh start-cli.sh bin/workroom 2>/dev/null || true
# In a git checkout: every commit is checked for private files first (scripts/check_private.py).
# git runs no hook that lacks the executable bit, so the hook gets it here too.
if [ -d .git ]; then
  chmod +x .githooks/pre-commit 2>/dev/null || true
  git config core.hooksPath .githooks 2>/dev/null || true
fi
echo
if [ -n "$plain" ]; then
  echo "Ready. Run ./start-cli.sh (the plain console)."
  exit 0
fi
# workroom, typed in any folder: a link in ~/.local/bin. It says itself what is left to do, if anything.
.venv/bin/python -m sim_gui.services.terminal_command add || echo "Start it by its place: $(pwd)/bin/workroom"
echo
if [ -n "$console" ]; then
  echo "Ready. Type workroom in the folder of your project. ./setup.sh adds the window later."
  exit 0
fi
echo "Ready. Run ./start.sh (the window), or type workroom in the folder of your project."
if [ "$(uname)" = "Darwin" ]; then
  echo "Settings -> About -> Create shortcut puts Workroom Agent in your Applications folder."
fi
