#!/bin/sh
# The line for Linux in a system that has nothing of the app (.github/workflows/install.yml): try_line.sh PREPARE YES
#   PREPARE  what this system needs before anybody could type the line
#   YES      how its package manager is told not to ask
set -eu
prepare="$1" yes="$2"
sh -c "$prepare" >/dev/null 2>&1
export HOME=/root
line() { if command -v curl >/dev/null 2>&1; then curl -fsSL "$WORKROOM_RELEASES/latest/download/install.sh"; else wget -qO- "$WORKROOM_RELEASES/latest/download/install.sh"; fi | sh -s -- "$@"; }
app="$HOME/.local/share/workroom-agent"

echo "== installed, and once more over itself"
line
line

echo "== what the app needs of this system, by the command that it names itself"
needs() { # needs WHAT: until nothing is missing for it
  for time in 1 2 3; do
    if "$app/workroom-agent" --libraries 2>/tmp/said; then echo "$1: all there"; return; fi
    command="$(sed -n 's/^ *sudo \(\(apt\|dnf\|pacman\|zypper\) .*\)$/\1/p' /tmp/said)"
    [ -n "$command" ] || { cat /tmp/said; exit 1; }
    echo "$1, time $time: $(head -1 /tmp/said)"; echo "  $command"
    case "$command" in
      zypper*) command="zypper --non-interactive ${command#zypper }" ;;
      *) command="$command $yes" ;;
    esac
    sh -c "$command" >/tmp/log 2>&1 || { tail -20 /tmp/log; exit 1; }
  done
  cat /tmp/said
  exit 1
}
needs "the terminal"
"$HOME/.local/bin/workroom" --version
"$HOME/.local/bin/workroom" chats
"$app/workroom-agent" --quit
DISPLAY=:0 needs "the window"
[ "$time" -le 2 ] || { echo "it took more than one command"; exit 1; }
qt="$(find "$app/runtime" -type d -path "*PySide6/Qt")"
missing="$(find "$qt/lib" "$qt/libexec" "$qt/plugins/platforms" -type f \( -name "libQt6WebEngine*" -o -name "libQt6Widgets*" -o -name QtWebEngineProcess -o -name "libqxcb*" -o -name "libqwayland*" \) -exec ldd {} + 2>/dev/null | grep "not found" | sort -u || true)"
[ -z "$missing" ] || { echo "$missing"; exit 1; }

echo "== the window, drawn"
QT_QPA_PLATFORM=offscreen QTWEBENGINE_DISABLE_SANDBOX=1 timeout 120 "$app/workroom-agent" --smoke-test /tmp/shown --data-dir /tmp/data >/tmp/log 2>&1 || { tail -20 /tmp/log; exit 1; }
grep -q '"ready": true' /tmp/shown/smoke.json || { head -c 900 /tmp/shown/smoke.json; tail -20 /tmp/log; exit 1; }
ls -la /tmp/shown

echo "== taken away, once the app of that terminal has gone"
"$HOME/.local/bin/workroom" chats
line --uninstall
[ ! -e "$app" ] && [ ! -L "$HOME/.local/bin/workroom" ] && [ ! -e "$HOME/.local/share/applications/workroom-agent.desktop" ]
