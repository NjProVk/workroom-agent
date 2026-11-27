#!/usr/bin/env bash
# Start Workroom Agent. Arguments go to main.py, for example: ./start.sh --browser chrome
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY="$HERE/agent_sim_gui/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Workroom Agent is not installed yet. Run: $HERE/install.sh" >&2
  exit 1
fi
cd "$HERE/agent_sim_gui"
exec "$PY" main.py "$@"
