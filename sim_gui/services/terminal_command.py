"""The command workroom: typed in any folder of a terminal, it opens the app there (sim_gui/console).

What it starts lies in bin/ of this copy of the app. On Windows that folder goes on the user's own PATH; elsewhere a link to it goes
into ~/.local/bin, where most systems look for a user's own programs. The setup, the installer and Settings -> About all come here:

    python -m sim_gui.services.terminal_command add | remove | state
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

from agent_sim.core.own_command import own_image
from sim_gui.services.updates import bundle

ROOT = Path(__file__).resolve().parents[2]
NAME = "workroom"
WINDOWS = os.name == "nt"
PROGRAMS = (".exe", ".cmd", ".bat", ".com")
VARIABLES = r"Environment"  # of this user, under HKEY_CURRENT_USER
# Where macOS runs an app that was not moved out of its disk image, or was opened where it was downloaded: gone by the next start.
FOR_NOW = ("/AppTranslocation/", "/Volumes/Workroom Agent/")


class Taken(ValueError):
    """Another program has the name already: path."""
    def __init__(self, path):
        super().__init__(f"Another program is called {NAME}: {path}")
        self.path = str(path)


def program() -> Path | None:
    """What starts the console of this copy. None: there is nothing to give a name to (a package of pip's has its own command)."""
    if image := own_image():
        return image  # called by the name of a link to it, it opens in the terminal (AppRun, packaging/build_bundle.py)
    if any(place in ROOT.as_posix() for place in FOR_NOW) or bundle().get("kind") == "deb":  # that one has its command in /usr/bin
        return None
    folder = (ROOT if bundle().get("kind") == "source" else ROOT.parent) / "bin"
    return next((folder / name for name in ([NAME + ".exe", NAME + ".cmd"] if WINDOWS else [NAME]) if (folder / name).is_file()), None)


def same(one, other) -> bool:
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


# Windows: the user's own PATH ----------------------------------------------------------------------------------------
def read_path() -> tuple[str, int]:
    """The user's own part of PATH as it is kept, and its kind of value."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, VARIABLES) as key:
            value, kind = winreg.QueryValueEx(key, "Path")
            return str(value), kind
    except FileNotFoundError:
        return "", winreg.REG_EXPAND_SZ


def write_path(value: str, kind: int) -> None:
    if os.environ.get("WORKROOM_TRIAL"):
        raise RuntimeError("A trial of the app leaves the user's PATH alone")
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, VARIABLES, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)
    import ctypes
    # Terminals opened from now on have it; those that are open keep what they began with.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 1000, None)  # to everybody: WM_SETTINGCHANGE


def folders_of(value: str) -> list[str]:
    """The folders of a PATH, each as it is written there: one with a ; in its name stands in quotes."""
    out, one, quoted = [], "", False
    for sign in value:
        quoted ^= sign == '"'
        if sign == ";" and not quoted:
            out.append(one)
            one = ""
        else:
            one += sign
    return [*out, one] if one or out else []


def names(entry: str, folder: Path) -> bool:
    """Whether this part of a PATH is the folder."""
    plain = os.path.expandvars(entry.strip().strip('"'))
    return bool(plain) and os.path.normcase(os.path.normpath(plain)) == os.path.normcase(os.path.normpath(str(folder)))


def with_folder(value: str, folder: Path) -> str:
    if any(names(entry, folder) for entry in folders_of(value)):
        return value
    entry = f'"{folder}"' if ";" in str(folder) else str(folder)
    return entry if not value.strip() else value.rstrip(";") + ";" + entry


def without_folder(value: str, folder: Path) -> str:
    left = [entry for entry in folders_of(value) if not names(entry, folder)]
    return value if len(left) == len(folders_of(value)) else ";".join(left)


def found_in(value: str) -> Path | None:
    """The program a terminal would start by the name, by this PATH."""
    for entry in folders_of(value):
        folder = os.path.expandvars(entry.strip().strip('"'))
        for ending in PROGRAMS:
            if folder and os.path.isfile(os.path.join(folder, NAME + ending)):
                return Path(folder, NAME + ending)
    return None


def system_path() -> str:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as key:
            return str(winreg.QueryValueEx(key, "Path")[0])
    except OSError:
        return ""


# Elsewhere: a link among the user's own programs --------------------------------------------------------------------------
def link() -> Path:
    return Path.home() / ".local" / "bin" / NAME


def ours(path: Path) -> bool:
    """A link this app has made: to this copy, to one that is gone (an update of the AppImage has another name), or to another copy."""
    if not path.is_symlink():
        return False
    there = os.readlink(path)
    return not path.exists() or Path(there).parts[-2:] == ("bin", NAME) or there.lower().endswith(".appimage")


def line_for_path() -> str:
    """What makes the terminal look in the link's folder, to be typed once; "" where it does already."""
    folder = link().parent
    if any(same(entry, folder) for entry in os.environ.get("PATH", "").split(os.pathsep) if entry):
        return ""
    shell = Path(os.environ.get("SHELL") or "/bin/sh").name
    if shell == "fish":
        return "fish_add_path ~/.local/bin"
    profile = {"zsh": "~/.zshrc", "bash": "~/.bash_profile" if sys.platform == "darwin" else "~/.bashrc"}.get(shell, "~/.profile")
    return f"echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> {profile}"


# What is asked for ----------------------------------------------------------------------------------------------------
def state() -> dict:
    """{"can", "on", "other": another program by that name, which a terminal finds first, "line": what is left to type}."""
    file = program()
    out = {"can": file is not None, "on": False, "other": "", "line": ""}
    if file is None:
        return out
    if WINDOWS:
        own = read_path()[0]
        out["on"] = any(names(entry, file.parent) for entry in folders_of(own))
        first = found_in(system_path() + ";" + own)
        out["other"] = str(first) if first and first.parent != file.parent and not same(first.parent, file.parent) else ""
        return out
    place = link()
    out["on"] = place.is_symlink() and same(place, file)
    if os.path.lexists(place) and not ours(place) and not out["on"]:
        out["other"] = str(place)
    if out["on"]:
        out["line"] = line_for_path()
    return out


def add() -> dict:
    file = program()
    if file is None:
        raise ValueError(f"There is no {NAME} in this copy of the app")
    if WINDOWS:
        value, kind = read_path()
        wanted = with_folder(value, file.parent)
        if wanted != value:
            write_path(wanted, kind)
        return state()
    place = link()
    if os.path.lexists(place):
        if not ours(place):
            raise Taken(place)
        place.unlink()
    place.parent.mkdir(parents=True, exist_ok=True)
    place.symlink_to(file)
    return state()


def remove() -> dict:
    file, place = program(), link()
    if WINDOWS:
        if file is not None:
            value, kind = read_path()
            left = without_folder(value, file.parent)
            if left != value:
                write_path(left, kind)
    elif place.is_symlink() and (not place.exists() or file is not None and same(place, file)):  # one to another copy is that one's
        place.unlink()
    return state()


def main(arguments: list[str]) -> int:
    """For the setup scripts and the installer, which speak English."""
    wanted = {"add": add, "remove": remove, "state": state}.get(arguments[0] if len(arguments) == 1 else "")
    if wanted is None:
        print(f"python -m sim_gui.services.terminal_command {'|'.join(('add', 'remove', 'state'))}", file=sys.stderr)
        return 2
    try:
        now = wanted()
    except (OSError, ValueError) as error:
        print(f"The command {NAME} could not be set up: {error}", file=sys.stderr)
        return 1
    if arguments == ["remove"]:
        left = now["other"] or (str(link()) if not WINDOWS and os.path.lexists(link()) else "")
        print(f"The command {NAME} of another copy or program stays: {left}" if left else f"The command {NAME} is gone from your terminals.")
    elif not now["on"]:
        print(f"The command {NAME} is not set up.")
    elif now["other"]:
        print(f"The command {NAME} is set up, but your terminal finds another program by that name first: {now['other']}")
    else:
        print(f"{program().parent} is on your PATH now." if WINDOWS else f"{link()} leads to this copy of the app now.")
        if now["line"]:
            print(f"Your terminal does not look there yet. Type this once and open a new one:\n  {now['line']}")
        else:
            print(f"Open a new terminal and type {NAME} in any folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
