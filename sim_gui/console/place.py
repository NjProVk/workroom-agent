"""Where the app of a data folder is found from a terminal: its data folder, and the socket of the system's own it listens at.

The folder alone gives the socket's name, so a console and the app find each other from anywhere: a desktop, an SSH line, cron.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys

VARIABLE = "WORKROOM_DATA_DIR"
LONGEST = 100  # bytes of a socket's path: the system takes 107, on macOS 103


def named_folder() -> Path | None:
    """The data folder the environment names. A trial of the app has to: one that forgot would work in the user's own chats."""
    if named := os.environ.get(VARIABLE):
        return Path(named).expanduser().resolve()
    if os.environ.get("WORKROOM_TRIAL"):
        raise RuntimeError(f"A trial names a data folder of its own: --data-dir or {VARIABLE}")
    return None


def data_folder(given=None) -> Path:
    """The folder with the chats and the settings: the one named, or the app's own. The app itself asks Qt for that (app.py),
    which is not loaded here; tests/test_console_door.py holds the two together."""
    if given:
        return Path(given).expanduser().resolve()
    if named := named_folder():
        return named
    if os.name == "nt":
        home = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        home = Path.home() / "Library" / "Application Support"
    else:
        home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return home / "AgentSim" / "Agent Sim"


def doors(folder: Path) -> list[str]:
    """The addresses the app of this folder may listen at, the usual one first: a named pipe on Windows, else a socket's file."""
    folder = Path(os.path.realpath(folder))
    mark = hashlib.sha1(os.path.normcase(str(folder)).encode("utf-8", "surrogatepass")).hexdigest()[:16]
    if os.name == "nt":
        return ["WorkroomAgent-" + mark]
    # Not every disk holds a socket (a Windows one in WSL), and the folder's own path may be too long for one.
    return [str(path) for path in (folder / "console.sock", own_corner() / f"{mark}.sock") if len(os.fsencode(path)) <= LONGEST]


def own_corner() -> Path:
    return Path("/tmp") / f"workroom-{os.getuid()}"


def is_own(path: Path) -> bool:
    """Whether the file or folder is this user's alone: anybody may write in /tmp, and could wait there under our name."""
    try:
        about = os.lstat(path)
    except OSError:
        return False
    import stat
    return about.st_uid == os.getuid() and not stat.S_ISLNK(about.st_mode) and not about.st_mode & 0o077
