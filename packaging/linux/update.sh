#!/usr/bin/env bash
# Update Workroom Agent from a new archive. Files you changed stay as they are; everything can be rolled back.
#   ./update.sh                                    window with buttons
#   ./update.sh --cli --new NEW.tar.gz [--old OLD.tar.gz] [--yes]
#   ./update.sh --cli --rollback                   undo the last update
#   ./update.sh --help                             all options
# Started from a freshly unpacked new archive, it finds the installed copy through its menu entry.
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
UPDATER="$HERE/agent_sim_gui/packaging/linux/updater.py"
venv_python() { printf '%s/agent_sim_gui/.venv/bin/python' "$1"; }

[ -f "$UPDATER" ] || { echo "Не найден $UPDATER: запусти update.sh из папки AgentSim." >&2; exit 1; }

ROOT=""
CLI=0
previous=""
for argument in "$@"; do
  [ "$previous" = "--root" ] && ROOT="$argument"
  case "$argument" in
    --root=*) ROOT="${argument#--root=}" ;;
    --cli|--rollback|-h|--help) CLI=1 ;;
  esac
  previous="$argument"
done

if [ -z "$ROOT" ]; then
  if [ -x "$(venv_python "$HERE")" ]; then
    ROOT="$HERE"
  else
    entry="$DATA_HOME/applications/agent-sim.desktop"
    installed=""
    if [ -f "$entry" ]; then
      installed="$(sed -n 's|^Exec="\{0,1\}\(.*\)/start\.sh"\{0,1\}[[:space:]]*$|\1|p' "$entry" | head -n 1)"
    fi
    if [ -n "$installed" ] && [ -x "$(venv_python "$installed")" ]; then
      ROOT="$installed"
      echo "Установленная копия: $ROOT"
    else
      ROOT="$HERE"
    fi
  fi
fi

PY="$(venv_python "$ROOT")"
if [ ! -x "$PY" ]; then
  if [ "$CLI" = 1 ] && command -v python3 >/dev/null 2>&1; then
    PY="$(command -v python3)"
  else
    echo "Workroom Agent в $ROOT ещё не установлен: сначала запусти $ROOT/install.sh" >&2
    echo "(без окна можно так: ./update.sh --cli --root ПАПКА --new НОВЫЙ.tar.gz)" >&2
    exit 1
  fi
fi

exec "$PY" "$UPDATER" --root "$ROOT" "$@"
