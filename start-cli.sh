#!/bin/sh
# The engine's console without the window, in this terminal (main.py --cli; start-cli.bat on Windows).
# It works in the folder you start it from. Arguments go to the console, for example
#   ./start-cli.sh --help
HERE="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$HERE/.venv/bin/python"
if [ ! -x "$PYTHON" ] && [ -n "${VIRTUAL_ENV:-}" ]; then
  PYTHON="$VIRTUAL_ENV/bin/python"  # an environment of your own, activated
fi
if [ ! -x "$PYTHON" ]; then
  echo "Run ./setup.sh first (./setup.sh --console installs the console alone)." >&2
  exit 1
fi
exec "$PYTHON" "$HERE/main.py" --cli "$@"
