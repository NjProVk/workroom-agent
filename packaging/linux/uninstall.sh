#!/usr/bin/env bash
# Remove the menu entry and the virtual environment. Chats, notes and settings stay unless --data is given.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -f "$DATA_HOME/applications/agent-sim.desktop" "$DATA_HOME/applications/agent-sim-update.desktop"
rm -rf "$HERE/agent_sim_gui/.venv"
echo "Removed the menu entries and $HERE/agent_sim_gui/.venv"
if [ "${1:-}" = "--data" ]; then
  rm -rf "$DATA_HOME/AgentSim"
  echo "Removed chats, notes and settings in $DATA_HOME/AgentSim"
else
  echo "Chats, notes and settings are kept in $DATA_HOME/AgentSim (remove them with --data)."
fi
echo "Delete the folder $HERE to remove the program itself."
