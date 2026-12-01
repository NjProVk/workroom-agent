#!/bin/sh
# macOS and Linux: opens Workroom Agent (start.bat on Windows). Arguments go to main.py, for example
#   ./start.sh --browser edge
#   ./start.sh --server          (no window: webhooks, notification channels and the agent only)
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Run ./setup.sh first." >&2
  exit 1
fi
exec .venv/bin/python main.py "$@"
