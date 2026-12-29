"""The environment of a terminal: what the user has switched on and set there (a venv, DATABASE_URL) is for the chats that are written in it.

The console sends it once (of_this_terminal). The app keeps it in memory alone, under a name that says nothing (Terminals): that name goes
with a chat's options, and an engine that starts for the chat is told the values themselves (AgentProcess.greet). The app itself starts
without them (for_the_app), or the first terminal's venv would be that of every chat of the window.
"""
from __future__ import annotations

import os
import re
import secrets
import sys

# The app's own words to itself and to its engines: they are told by the app and by nobody else.
OF_THE_APP = re.compile(r"(?:WORKROOM|AGENT_SIM|MCP_FILES|AGENT_WEB|DESKTOP_PILOT)_|PYTHON(?:IOENCODING|UNBUFFERED)$|__PYVENV_LAUNCHER__$|=", re.I)
VENV = re.compile(r"(?:VIRTUAL_ENV(?:_\w+)?|CONDA_\w+|_CE_\w+|_OLD_VIRTUAL_\w+|PYTHONHOME|PYTHONPATH|__PYVENV_LAUNCHER__|PS1)$", re.I)
# What the app does need of the terminal it is started from: where it is and what it is told, the screen and its bus, the way out into the
# network, the language.
ALONG = re.compile(r"(?:WORKROOM|AGENT_SIM|QT|LC|SSH|XDG|COVERAGE)_|(?:LANG|LANGUAGE|TZ|TMPDIR|DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|PYTHONUTF8|PYTHONDONTWRITEBYTECODE"
                   r"|(?:HTTP|HTTPS|ALL|NO|FTP)_PROXY|SSL_CERT_FILE|SSL_CERT_DIR|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE|NODE_EXTRA_CA_CERTS|APPIMAGE|APPDIR)$", re.I)
# Which window it is, how deep the shell is and where it stands: no program works another way for these, and an engine need not start anew.
OF_THE_WINDOW = re.compile(r"(?:PWD|OLDPWD|SHLVL|_|COLUMNS|LINES|WINDOWID|PROMPT|TERM_SESSION_ID|ITERM_SESSION_ID|WT_SESSION|WT_PROFILE_ID|TMUX|TMUX_PANE|STY|WINDOW|SSH_TTY|SSH_CLIENT|SSH_CONNECTION"
                           r"|XDG_SESSION_ID|KITTY_WINDOW_ID|KITTY_PID|ALACRITTY_WINDOW_ID|ALACRITTY_SOCKET|WEZTERM_PANE|KONSOLE_DBUS_\w+|KONSOLE_VERSION|GNOME_TERMINAL_SCREEN|INVOCATION_ID|JOURNAL_STREAM"
                           r"|ZELLIJ_PANE_ID|SECURITYSESSIONID|SHELL_SESSION_ID)$", re.I)
# Whose home it is: a trial run (WORKROOM_TRIAL) has one of its own, and reads and writes nothing in that of whoever is logged in.
HOME = re.compile(r"(?:HOME|USERPROFILE)$", re.I)
# What a login itself gives on macOS. Its PATH there is the terminal's: Homebrew's folder is put on it by the shell, and without that one neither
# the user's git nor their node would be found.
OF_A_LOGIN = re.compile(r"(?:HOME|USER|LOGNAME|SHELL|PATH|COMMAND_MODE|__CF_USER_TEXT_ENCODING)$")
MOST = 4_000_000  # characters of one environment


def of_this_terminal(environment=os.environ) -> dict[str, str]:
    """What the console tells the app."""
    return {name: value for name, value in environment.items() if not OF_THE_APP.match(name)}


def without_a_venv(environment) -> dict[str, str]:
    """The same with no venv or conda switched on: neither their variables nor their folders on PATH."""
    inside = [os.path.normcase(os.path.normpath(folder)) for name in ("VIRTUAL_ENV", "CONDA_PREFIX") if (folder := environment.get(name))]
    out = {name: value for name, value in environment.items() if not VENV.match(name)}
    for name in out:
        if name.upper() == "PATH" and inside:
            out[name] = os.pathsep.join(part for part in out[name].split(os.pathsep)
                                        if not any((os.path.normcase(os.path.normpath(part)) + os.sep).startswith(folder + os.sep) for folder in inside))
    return out


def for_the_app(environment=None) -> dict[str, str]:
    """The environment to start the app with: that of the user's login, as if it was opened from the desktop."""
    now = dict(os.environ if environment is None else environment)
    trial = bool(now.get("WORKROOM_TRIAL"))
    return without_a_venv({**(of_the_login(now) or now), **{name: value for name, value in now.items() if ALONG.match(name) or trial and HOME.match(name)}})


def of_the_login(now=os.environ, system=sys.platform) -> dict[str, str] | None:
    """The environment before anything was set in the terminal; None when nobody tells it. now: the terminal's own."""
    if system == "darwin":  # no process tells there what it was started with
        return {name: value for name, value in now.items() if OF_A_LOGIN.match(name)}
    try:
        if os.name == "nt":
            from .windows import login_environment
            return login_environment()
        if system.startswith("linux"):
            # What the shell of this terminal was started with. What it has set since is not there.
            with open(f"/proc/{os.getsid(0)}/environ", "rb") as file:
                rows = [row.partition(b"=") for row in file.read().split(b"\0") if b"=" in row]
            return {os.fsdecode(name): os.fsdecode(value) for name, _, value in rows} if any(name == b"PATH" for name, *_ in rows) else None
    except OSError:
        pass
    return None


class Terminals:
    """The environments the consoles have told, for as long as a console or an engine needs them."""
    def __init__(self):
        self.known: dict[str, dict] = {}  # a name that means nothing -> the environment
        self.chats: dict[str, str] = {}   # a chat -> the one its last engine had

    def take(self, values) -> str:
        """Its name. Another window of a terminal that is known already has the same one."""
        if not isinstance(values, dict) or sum(len(str(name)) + len(str(value)) for name, value in values.items()) > MOST:
            raise ValueError("This is no environment")
        given = {str(name): str(value) for name, value in values.items() if "\0" not in f"{name}{value}" and not OF_THE_APP.match(str(name))}
        name = next((name for name, known in self.known.items() if self.lasting(known) == self.lasting(given)), "") or secrets.token_hex(8)
        self.known.setdefault(name, given)
        return name

    @staticmethod
    def lasting(environment) -> dict:
        return {name: value for name, value in environment.items() if not OF_THE_WINDOW.match(name)}

    def of(self, name) -> dict | None:
        return self.known.get(name or "")

    def of_chat(self, *chats) -> str:
        """The one this chat, or else the one that began it, had last."""
        return next((name for chat in chats if (name := self.chats.get(chat or "", "")) in self.known), "")

    def keep(self, needed) -> None:
        """The others are forgotten: there may be keys in them."""
        needed = set(needed)
        self.known = {name: known for name, known in self.known.items() if name in needed}
        self.chats = {chat: name for chat, name in self.chats.items() if name in needed}
