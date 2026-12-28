"""Where the app of a data folder is found from a terminal: its data folder, and the socket of the system's own it listens at.

The folder alone gives the socket's name, so a console and the app find each other from anywhere: a desktop, an SSH line, cron.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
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


def own_image() -> Path | None:
    """The AppImage this program runs from. A terminal inside of another program that is one (an editor) has that one's variables: ours are
    those of the disk our own files lie on."""
    image, disk = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not image or not Path(image).is_file():
        return None
    if disk:
        return Path(image) if ROOT.is_relative_to(Path(disk).resolve()) else None
    return Path(image) if "workroom" in Path(image).name.lower() else None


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


def language_of(folder: Path) -> str:
    """The language chosen in the app, before the app itself can say it; "": none is."""
    try:
        chosen = json.loads((folder / "settings.json").read_text(encoding="utf-8")).get("language")
    except (OSError, ValueError, AttributeError):
        return ""
    return chosen if isinstance(chosen, str) else ""


def branch_of(folder: Path) -> str:
    """The branch the folder's git is on, read from its own file: git itself may take a while. "": no git, or no branch."""
    for home in (folder, *folder.parents):
        git = home / ".git"
        try:
            if git.is_file():  # a working copy beside the main one, or a submodule
                git = home / git.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
            if (git / "HEAD").is_file():
                head = (git / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
                return head.removeprefix("ref: refs/heads/") if head.startswith("ref: refs/heads/") else ""
        except OSError:
            return ""
    return ""
