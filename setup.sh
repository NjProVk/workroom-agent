#!/bin/sh
# macOS and Linux: a .venv with the app's and the engine's dependencies (setup.bat on Windows).
# Needs Python 3.11 or newer: on a Mac, `brew install python@3.12` or python.org's installer.
set -e
cd "$(dirname "$0")"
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
[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt -r requirements-engine.txt
# desktop-pilot (an MCP server that comes with the app, Linux only here) runs on packages of its own:
# see scripts/vendor_mcp.py.
if [ "$(uname)" = "Linux" ]; then
  .venv/bin/python -m pip install --upgrade --target mcp-servers/desktop-pilot/packages \
    -r mcp-servers/desktop-pilot/requirements.txt || echo "desktop-pilot's packages were not installed; the app works without it."
fi
chmod +x start.sh start-cli.sh 2>/dev/null || true
# In a git checkout: every commit is checked for private files first (scripts/check_private.py).
if [ -d .git ]; then git config core.hooksPath .githooks 2>/dev/null || true; fi
echo
echo "Ready. Run ./start.sh (the window) or ./start-cli.sh (the console without it)"
if [ "$(uname)" = "Darwin" ]; then
  echo "Settings -> About -> Create shortcut puts Workroom Agent in your Applications folder."
fi
