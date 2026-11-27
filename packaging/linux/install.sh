#!/usr/bin/env bash
# Workroom Agent on Linux: one virtual environment for the desktop app, the engine and its MCP servers.
# Run again at any time; it updates what is already there.
#   ./install.sh                  normal install
#   ./install.sh --deps-only      only reinstall dependencies into the existing environment (update.sh uses it)
#   ./install.sh --menu-only      only rewrite the two menu entries
#   PYTHON=/usr/bin/python3.12 ./install.sh   use a specific Python
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
GUI="$HERE/agent_sim_gui"
ENGINE="$HERE/agent_sim"
VENV="$GUI/.venv"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DATA="$DATA_HOME/AgentSim/Agent Sim"
UPDATER="$GUI/packaging/linux/updater.py"
MODE="${1:-}"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }
fail() { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }

case "$MODE" in
  ""|--deps-only|--menu-only) ;;
  -h|--help) sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) fail "Unknown option $MODE (use --deps-only, --menu-only or nothing)" ;;
esac

[ -f "$GUI/main.py" ] && [ -f "$ENGINE/core/stream.py" ] || fail "Run this from the unpacked AgentSim folder."

install_deps() {
  "$PY" -m pip install --quiet --upgrade pip

  say "Installing the desktop app and the engine"
  "$PY" -m pip install -r "$GUI/requirements.txt" -r "$GUI/requirements-engine.txt"

  say "Installing MCP server dependencies (a failure only affects that server)"
  # The browser server renders with your own engine (easybrowser-render), built here from source.
  if [ -f "$ENGINE/mcp_tools/browser_tools/NewEngineBrowser/pyproject.toml" ]; then
    "$PY" -m pip install "$ENGINE/mcp_tools/browser_tools/NewEngineBrowser" || warn "Could not build easybrowser-render"
  fi
  # Servers run from their folders, so only their dependencies are installed, not the folders.
  for project in "$ENGINE"/mcp_tools/browser_tools/NewMCPBrowser; do
    if [ -f "$project/requirements.txt" ]; then
      "$PY" -m pip install -r "$project/requirements.txt" || warn "Could not install the dependencies of $project"
    elif [ -f "$project/pyproject.toml" ]; then
      mapfile -t deps < <("$PY" - "$project/pyproject.toml" <<'PYCODE'
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    print("\n".join(tomllib.load(handle).get("project", {}).get("dependencies", [])))
PYCODE
)
      if [ "${#deps[@]}" -gt 0 ]; then
        "$PY" -m pip install "${deps[@]}" || warn "Could not install the dependencies of $project"
      fi
    fi
  done
  if "$PY" -c "import playwright" 2>/dev/null; then
    say "Downloading Chromium for the MCP browser tools"
    "$PY" -m playwright install chromium || warn "Playwright's Chromium did not install; the browser MCP server will not start."
  fi
}

check_app() {
  say "Checking that the app loads"
  (cd "$GUI" && "$PY" -c "from PySide6.QtWebSockets import QWebSocketServer; import sim_gui.app") \
    || fail "The app does not import; see the error above. Missing Qt libraries: sudo pacman -S --needed xcb-util-cursor libxkbcommon-x11"
}

write_menu() {
  APPS="$DATA_HOME/applications"
  mkdir -p "$APPS"
  cat > "$APPS/agent-sim.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Workroom Agent
Comment=Desktop for the agent_sim coding agent
Exec="$HERE/start.sh"
Icon=$GUI/packaging/linux/agent-sim.svg
Terminal=false
Categories=Development;
DESKTOP
  if [ -f "$HERE/update.sh" ]; then
    cat > "$APPS/agent-sim-update.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Workroom Agent — обновление
Comment=Обновить Workroom Agent из нового архива, не трогая твоих изменений
Exec="$HERE/update.sh"
Icon=$GUI/packaging/linux/agent-sim.svg
Terminal=false
Categories=Development;
DESKTOP
  fi
  chmod +x "$HERE/start.sh" "$HERE/uninstall.sh" 2>/dev/null || true
  [ -f "$HERE/update.sh" ] && chmod +x "$HERE/update.sh" 2>/dev/null || true
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true
}

if [ "$MODE" = "--menu-only" ]; then
  write_menu
  say "Menu entries written to $DATA_HOME/applications"
  exit 0
fi

if [ "$MODE" = "--deps-only" ]; then
  [ -x "$VENV/bin/python" ] || fail "No environment at $VENV yet; run ./install.sh first."
  PY="$VENV/bin/python"
  install_deps
  check_app
  say "Dependencies are up to date."
  exit 0
fi

# The engine's libraries (chromadb, onnxruntime) trail new Python releases, so 3.11-3.13 is safest.
good_python() { "$1" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; }

if [ -x "$VENV/bin/python" ]; then
  say "Using the existing environment $VENV"
elif [ -n "${PYTHON:-}" ]; then
  say "Creating the environment with $PYTHON"
  "$PYTHON" -m venv "$VENV"
else
  chosen=""
  for candidate in python3.12 python3.13 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && good_python "$(command -v "$candidate")"; then
      chosen="$(command -v "$candidate")"; break
    fi
  done
  if [ -n "$chosen" ]; then
    say "Creating the environment with $chosen"
    "$chosen" -m venv "$VENV"
  elif command -v uv >/dev/null 2>&1; then
    say "System Python is outside 3.11-3.13; uv downloads Python 3.12 for this app only"
    uv venv --seed --python 3.12 "$VENV"
  else
    fail "Need Python 3.11-3.13. On Manjaro: sudo pacman -S uv   then run ./install.sh again
   (uv fetches Python 3.12 for this app without touching the system Python)."
  fi
fi

PY="$VENV/bin/python"

# Remember what the archive put here (before paths are filled in), so update.sh can tell your edits
# from ours without the old archive. Kept as is on reruns of the same version.
if [ -f "$UPDATER" ]; then
  "$PY" "$UPDATER" --write-snapshot --root "$HERE" \
    || warn "The installation snapshot was not saved; updates will then need the old archive."
fi

install_deps

if grep -q '{AGENT_SIM}\|{PYTHON}' "$ENGINE/mcp_servers.json" 2>/dev/null; then
  say "Pointing MCP servers at this folder"
  "$PY" - "$ENGINE/mcp_servers.json" "$ENGINE" "$PY" <<'PYCODE'
import json, sys, pathlib
path, engine, python = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
quote = lambda value: json.dumps(value)[1:-1]
text = path.read_text(encoding="utf-8").replace("{AGENT_SIM}", quote(engine)).replace("{PYTHON}", quote(python))
json.loads(text)
path.write_text(text, encoding="utf-8")
PYCODE
fi

check_app

browser=""
for candidate in google-chrome-stable google-chrome chromium chromium-browser microsoft-edge-stable; do
  if command -v "$candidate" >/dev/null 2>&1; then browser="$candidate"; break; fi
done
if [ -n "$browser" ]; then
  say "The window opens in $browser"
else
  warn "No Chrome or Chromium found. The window then uses Qt's built-in view, which is slower"
  warn "and needs the nss package. Better install one: sudo pacman -S chromium"
fi

if [ -d "$HERE/data-import" ]; then
  if [ -f "$APP_DATA/settings.json" ]; then
    warn "Chats and notes were not imported: $APP_DATA already has data. Move it away and rerun to import."
  else
    say "Importing chats, notes and settings into $APP_DATA"
    mkdir -p "$APP_DATA"
    cp -r "$HERE/data-import/." "$APP_DATA/"
    chmod -R go-rwx "$APP_DATA"
  fi
fi

write_menu

say "Done. Start Workroom Agent from the application menu or with: $HERE/start.sh"
say "Later versions: «Workroom Agent — обновление» in the menu, or $HERE/update.sh"
