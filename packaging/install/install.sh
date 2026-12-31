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
    # The curl of Ubuntu's snap may not write to our folder: it gives, and we write. A pipe ends with the word of its last program alone, so a
    # file tells that all of it came.
    { curl -fL --retry 3 "$how" "$1" && : >"$2.whole"; } | cat >"$2" && [ -e "$2.whole" ]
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
    page="$(wget -S --spider "$RELEASES/latest" 2>&1 | sed -n 's/^ *[Ll]ocation: *\([^ ]*\).*/\1/p' | tail -1)" # wget adds a word to the address
  fi
  case "$page" in
    */tag/v*) printf '%s' "${page##*/tag/v}" | tr -d '\r' ;;
    *) return 1 ;;
  esac
}

sum_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1
}

# Whether a program of the app in that folder is at work. The folder is looked for as it is written: a "+" or "(" in it is no pattern. Its programs
# go by the place itself where the home is reached by a link; and ps writes "?" for each letter that the language of this terminal has not, so it is
# asked in one that has them all too.
at_work() {
  real="$(cd "$1" 2>/dev/null && pwd -P)" || return 1
  { ps -A -ww -o args=; LC_ALL=C.UTF-8 ps -A -ww -o args=; } 2>/dev/null | grep -F -e "$1/" -e "$real/" | grep -q "runtime/python"
}

# An app at work would lose what it is running, and files it still has to read. One that a terminal has started goes by itself, a minute
# after that terminal.
closed() {
  second=0
  while at_work "$1"; do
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
  take "macos-$arch.tar.xz"
  part="$place/.$name.new-$$" # beside its place: moved there in one go
  mkdir -p "$part"
  tar -xJf "$file" -C "$part"
  # Read by hand: the plutil of the systems this is asked for, macOS 11 and older, cannot say it.
  least="$(sed -n '/<key>LSMinimumSystemVersion</{n;s/.*<string>\([0-9]*\).*/\1/p;}' "$part/$name/Contents/Info.plist")"
  have="$(sw_vers -productVersion)"
  if [ "${have%%.*}" -lt "${least:-0}" ]; then fail "it needs macOS $least or newer, and this is $have. Nothing was changed."; fi
  closed "$app" # opened again while the new one was on its way
  swap "$part/$name" "$app"
  mkdir -p "$(dirname "$RECEIPT")" && printf '%s\n' "$app" >"$RECEIPT"
  command_of "$inside" add || typed="'$inside/bin/workroom'"
  "$inside/bin/workroom" --version
  say "It is in $place. In the folder of a project, type: $typed"
}

linux() {
  there="$HOME/.local/share/workroom-agent"
  if [ -n "$gone" ]; then
    ours "$there" || fail "it is not in $there."
    closed "$there"
    command_of "$there" remove || true
    entry="$HOME/.local/share/applications/workroom-agent.desktop"
    if grep -qsF "$(cd "$there" && pwd -P)/workroom-agent" "$entry"; then rm -f "$entry"; fi # not the one of another copy
    rm -rf "$there"
    return
  fi
  if [ -e "$there" ] && ! ours "$there"; then fail "$there holds something else. Move it away first."; fi
  closed "$there"
  # The C library, as the packages of the app were built for it; Alpine has another one altogether.
  libc="$(getconf GNU_LIBC_VERSION 2>/dev/null | sed -n 's/^glibc 2\.\([0-9]*\).*/\1/p')"
  where="on Ubuntu 22.04, Debian 12, Fedora 35 and newer it does"
  case "$(uname -m)" in
    x86_64) least=34 ;;
    aarch64) least=39 where="with uv it does on Ubuntu 24.04, Debian 13, Fedora 40 and newer" ;;
    *) fail "there is none for this processor ($(uname -m)), only for those of Intel, AMD and ARM with 64 bits." ;;
  esac
  if [ "${libc:-0}" -lt "$least" ]; then
    fail "it does not run on this Linux itself ($(uname -m), ${libc:+glibc 2.}${libc:-no glibc}); $where.
In a container it runs here too: docker run -it --rm --user \"\$(id -u):\$(id -g)\" -v \"\$PWD:/work\" -v workroom:/data ghcr.io/njprovk/workroom-agent"
  fi
  if [ "$(uname -m)" = aarch64 ]; then fail "there is no ready file for ARM. With uv it installs all the same: uv tool install workroom"; fi
  command -v xz >/dev/null 2>&1 || fail "xz is needed to unpack it: the package xz-utils on Debian and Ubuntu, and xz elsewhere."
  take "linux-x64.tar.xz"
  mkdir -p "$there.new-$$"
  part="$there.new-$$"
  tar -xJf "$file" -C "$part" --strip-components 1
  closed "$there" # opened again while the new one was on its way
  swap "$part" "$there"
  sh "$there/install-desktop-entry.sh" || typed="'$there/bin/workroom'" # another program has the name: it says so itself
  "$there/bin/workroom" --version
  # What the app needs of the system, if it is not here: it says so, with the command that brings it.
  "$there/workroom-agent" --libraries || true
  say "It is in $there. In the folder of a project, type: $typed"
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
  rm -rf "$work"
  if [ -n "$part" ]; then rm -rf "$part"; fi
}

main() {
  version="" gone="" part="" typed=workroom
  while [ $# -gt 0 ]; do
    case "$1" in
      --version) [ $# -gt 1 ] || fail "--version needs one, like 0.14.0"; version="${2#v}"; shift 2 ;;
      --uninstall) gone=1; shift ;;
      *) fail "it does not know $1. There are --version and --uninstall." ;;
    esac
  done
  work="$(mktemp -d)"
  trap tidy EXIT
  trap 'exit 129' HUP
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
