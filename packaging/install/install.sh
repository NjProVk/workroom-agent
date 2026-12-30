#!/bin/sh
# Workroom Agent for macOS and Linux, by one line in a terminal:
#
#   curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh
#
# It takes the newest release's file for this computer, checks it against the SHA256SUMS.txt of that release, and puts the app
#
#   macOS    into /Applications, or ~/Applications where that one is not yours to write to
#   Linux    into ~/.local/share/workroom-agent, and into the applications menu
#
# with the command workroom in ~/.local/bin. Nothing of it needs sudo. The same line brings a newer version later on.
#
#   ... | sh -s -- --version 0.14.0    that version
#   ... | sh -s -- --uninstall         takes the app away; your chats and settings stay
set -eu

RELEASES="${WORKROOM_RELEASES:-https://github.com/NjProVk/workroom-agent/releases}"
# Which app of a Mac came by this line: that one is told of a newer version with the line (agent_sim/core/own_files.py), any other with a link.
RECEIPT="$HOME/.local/state/workroom-agent/installed"

say() { printf '%s\n' "$*"; }
fail() {
  printf 'Workroom Agent: %s\n' "$*" >&2
  exit 1
}

# fetch ADDRESS FILE: whole, or not at all. A long one shows how far it has got.
fetch() {
  if command -v curl >/dev/null 2>&1; then
    if [ -t 2 ]; then how=--progress-bar; else how=-sS; fi
    curl -fL --retry 3 "$how" -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$2" "$1"
  else
    fail "curl or wget is needed to download it."
  fi
}

# The newest version, as the address of its page says it: no limit on questions, unlike GitHub's API.
newest() {
  if command -v curl >/dev/null 2>&1; then
    page="$(curl -fsSL -o /dev/null -w '%{url_effective}' "$RELEASES/latest")"
  else
    page="$(wget -S --spider "$RELEASES/latest" 2>&1 | sed -n 's/^ *Location: *//p' | tail -1)"
  fi
  case "$page" in
    */tag/v*) printf '%s' "${page##*/tag/v}" | tr -d '\r' ;;
    *) return 1 ;;
  esac
}

sum_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1
}

# An app at work would lose what it is running, and files it still has to read. One that a terminal has started goes by itself, a minute
# after that terminal.
closed() {
  command -v pgrep >/dev/null 2>&1 || return 0
  second=0
  while pgrep -f "$1/.*runtime/python" >/dev/null 2>&1; do
    if [ "$second" = 0 ]; then say "It is open. Close it, its icon near the clock and the terminals with workroom too: this goes on by itself then."; fi
    if [ "$second" -ge "${WORKROOM_WAIT:-600}" ]; then fail "it is still open. Nothing was changed; close it and type the line again."; fi
    sleep 1
    second=$((second + 1))
  done
}

# The new one in the place of the old one, which comes back when that does not work.
swap() {
  old="$2.old-$$"
  if [ -e "$2" ]; then mv "$2" "$old"; fi
  if mv "$1" "$2"; then
    rm -rf "$old"
  else
    if [ -e "$old" ]; then mv "$old" "$2"; fi
    fail "$2 could not be written."
  fi
}

ours() { [ -f "$1/app/BUNDLE.json" ]; }

command_of() { # FOLDER add|remove: the command workroom for the user's terminals
  (cd "$1/app" && PYTHONDONTWRITEBYTECODE=1 "$1/runtime/python/bin/python3" -E -s -m sim_gui.services.terminal_command "$2")
}

mac() {
  name="Workroom Agent.app"
  place="/Applications"
  if [ ! -w "$place" ] || { [ -e "$place/$name" ] && [ ! -w "$place/$name" ]; }; then place="$HOME/Applications"; fi
  app="$place/$name"
  inside="$app/Contents/Resources"
  if [ -n "$gone" ]; then
    ours "$inside" || fail "it is not in $place."
    closed "$app"
    command_of "$inside" remove || true
    rm -rf "$app" "$RECEIPT"
    return
  fi
  if [ -e "$app" ] && ! ours "$inside"; then fail "$app is something else. Move it away first."; fi
  closed "$app"
  arch="$(uname -m)"
  if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = 1 ]; then arch=arm64; fi # a terminal that runs in Rosetta
  case "$arch" in arm64) arch=arm64 ;; *) arch=x64 ;; esac
  take "macos-$arch.dmg"
  mkdir -p "$place" "$work/image"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/image" "$file"
  least="$(plutil -extract LSMinimumSystemVersion raw "$work/image/$name/Contents/Info.plist" 2>/dev/null || echo 0)"
  have="$(sw_vers -productVersion)"
  if [ "${have%%.*}" -lt "${least%%.*}" ]; then fail "it needs macOS ${least%%.*} or newer, and this is $have. Nothing was changed."; fi
  ditto "$work/image/$name" "$place/.$name.new-$$"
  hdiutil detach -quiet "$work/image"
  closed "$app" # opened again while the new one was on its way
  swap "$place/.$name.new-$$" "$app"
  mkdir -p "$(dirname "$RECEIPT")" && printf '%s\n' "$app" >"$RECEIPT"
  command_of "$inside" add || true
  "$inside/bin/workroom" --version
  say "It is in $place. In the folder of a project, type: workroom"
}

linux() {
  there="$HOME/.local/share/workroom-agent"
  if [ -n "$gone" ]; then
    ours "$there" || fail "it is not in $there."
    closed "$there"
    command_of "$there" remove || true
    rm -rf "$there" "$HOME/.local/share/applications/workroom-agent.desktop"
    return
  fi
  if [ -e "$there" ] && ! ours "$there"; then fail "$there holds something else. Move it away first."; fi
  closed "$there"
  # The C library, as the packages of the app were built for it; Alpine has another one altogether.
  libc="$(getconf GNU_LIBC_VERSION 2>/dev/null | sed -n 's/^glibc 2\.\([0-9]*\).*/\1/p')"
  case "$(uname -m)" in
    x86_64) least=34 ;;
    aarch64) least=39 ;;
    *) least=1000 ;;
  esac
  if [ "${libc:-0}" -lt "$least" ]; then
    fail "it does not run on this Linux itself ($(uname -m), ${libc:+glibc 2.}${libc:-no glibc}); on Ubuntu 22.04, Debian 12, Fedora 35 and newer it does.
In a container it runs here too: docker run -it --rm -v \"\$PWD:/work\" -v workroom:/data ghcr.io/njprovk/workroom-agent"
  fi
  if [ "$(uname -m)" = aarch64 ]; then fail "there is no ready file for ARM. With uv it installs all the same: uv tool install workroom"; fi
  command -v xz >/dev/null 2>&1 || fail "xz is needed to unpack it: the package xz-utils on Debian and Ubuntu, and xz elsewhere."
  take "linux-x64.tar.xz"
  mkdir -p "$there.new-$$"
  part="$there.new-$$"
  tar -xJf "$file" -C "$part" --strip-components 1
  closed "$there" # opened again while the new one was on its way
  swap "$part" "$there"
  sh "$there/install-desktop-entry.sh"
  "$there/bin/workroom" --version
  # What the app needs of the system, if it is not here: it says so, with the command that brings it.
  "$there/workroom-agent" --libraries || true
  say "It is in $there. In the folder of a project, type: workroom"
}

# take ENDING: the file of the release that ends so, into $file, once it is the one the release names.
take() {
  if [ -z "$version" ]; then version="$(newest)" || fail "GitHub did not say which version is the newest. Try again, or name one: --version"; fi
  what="WorkroomAgent-$version-$1"
  file="$work/$what"
  say "Workroom Agent $version for this computer: $what"
  fetch "$RELEASES/download/v$version/SHA256SUMS.txt" "$work/sums" || fail "there is no release $version."
  wanted="$(sed -n "s/^\([0-9a-f]\{64\}\) [ *]*$what\$/\1/p" "$work/sums" | head -1)"
  [ -n "$wanted" ] || fail "release $version has no file for this computer."
  fetch "$RELEASES/download/v$version/$what" "$file" || fail "the download did not finish. Nothing was changed; type the line again."
  [ "$(sum_of "$file")" = "$wanted" ] || fail "the file is not the one the release names. Nothing was changed; type the line again."
}

tidy() {
  if [ -d "$work/image" ] && [ "$(uname -s)" = Darwin ]; then hdiutil detach -quiet "$work/image" 2>/dev/null || true; fi
  rm -rf "$work"
  if [ -n "$part" ]; then rm -rf "$part"; fi
}

main() {
  version="" gone="" part=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --version) [ $# -gt 1 ] || fail "--version needs one, like 0.14.0"; version="${2#v}"; shift 2 ;;
      --uninstall) gone=1; shift ;;
      *) fail "it does not know $1. There are --version and --uninstall." ;;
    esac
  done
  work="$(mktemp -d)"
  trap tidy EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  case "$(uname -s)" in
    Darwin) mac ;;
    Linux) linux ;;
    *) fail "this line is for macOS and Linux. For Windows there is another: $RELEASES/latest" ;;
  esac
  if [ -n "$gone" ]; then say "Workroom Agent is gone. Your chats and settings are where they were."; fi
}

main "$@" # the last line: of a script that did not arrive whole nothing runs
