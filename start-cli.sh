#!/bin/sh
# The engine's console without the window, in this terminal (main.py --cli; start-cli.bat on Windows).
# It works in the folder you start it from. Arguments go to the console, for example
#   ./start-cli.sh --help
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ ! -x "$HERE/.venv/bin/python" ]; then
  echo "Run ./setup.sh first." >&2
  exit 1
fi
exec "$HERE/.venv/bin/python" "$HERE/main.py" --cli "$@"
