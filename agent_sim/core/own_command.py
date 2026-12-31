"""The command that starts this console, as it can be typed in any folder: hints name it instead of a module that Python finds
only from the project's own folder."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
from shutil import which
import sys

from .own_files import packaged

ROOT = Path(__file__).resolve().parents[2]


def own_image() -> Path | None:
    """The AppImage this program runs from. A terminal inside of another program that is one (an editor) has that one's variables: ours are
    those of the disk our own files lie on."""
    image, disk = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not image:
        return None
    if disk:
        return Path(image) if ROOT.is_relative_to(Path(disk).resolve()) else None
    return Path(image) if "workroom" in Path(image).name.lower() else None


def _start() -> tuple[Path | None, str]:
    """The script that starts the console here, and what it has to be told for it."""
    if image := own_image():
        return image, " --cli"
    if os.name == "nt":
        ways = [(ROOT.parent / "workroom-cli.cmd", ""), (ROOT / "start-cli.bat", "")]
    else:
        ways = [(ROOT.parent / "workroom-agent", " --cli"), (ROOT.parents[1] / "MacOS" / "Workroom Agent", " --cli")]
        if (ROOT / ".venv" / "bin" / "python").exists():  # start-cli.sh runs that one alone
            ways.append((ROOT / "start-cli.sh", ""))
    return next((way for way in ways if way[0].is_file()), (None, ""))


def quoted(path) -> str:
    if os.name != "nt":
        return shlex.quote(str(path))
    return f'"{path}"' if re.search(r"[^\w\\/:.~+-]", str(path)) else str(path)


def in_powershell() -> bool:
    """Whether the console was started from PowerShell. A name in quotes is no command there until an & stands before it, and the
    Windows builds are installed into a folder with a space."""
    if os.name != "nt":
        return False
    try:
        import psutil
    except ImportError:
        return False
    try:
        for parent in psutil.Process().parents():
            name = Path(parent.name()).stem.lower()
            if name.startswith(("powershell", "pwsh")):
                return True
            # Between the shell and this program: the launcher of a .venv, and the cmd that runs our .cmd or .bat.
            if not (name.startswith("python") or name == "cmd" and "/c" in [part.lower() for part in parent.cmdline()]):
                return False
    except (OSError, psutil.Error):
        pass
    return False


def typed(program, words: str = "") -> str:
    """This program with these words, as the reader can type it where they are."""
    name = quoted(program)
    return f"{'& ' if name.startswith(chr(34)) and in_powershell() else ''}{name} {words}".rstrip()


def own_python() -> Path:
    """The Python this runs on, to be typed. The window of Windows has pythonw.exe, which would work in a terminal and say nothing."""
    python = Path(sys.executable)
    return python.with_name("python.exe") if python.name.lower() == "pythonw.exe" else python


def own_pip(words: str) -> str:
    """pip of the Python this runs on. A bare `pip` is another one's, and Debian's refuses to install anything."""
    return typed(own_python(), f"-m pip {words}")


def own_name() -> str:
    script, words = _start()
    if script is None:
        return "workroom-agent --cli" if packaged() and which("workroom-agent") else "main.py --cli"
    return script.name + words


def own_command(arguments: str = "") -> str:
    """The whole command line, with these arguments."""
    script, words = _start()
    if script is not None:
        return typed(script, f"{words} {arguments}".strip())
    if packaged():  # by uv, pipx or pip, whose folder of commands may not be one that terminals look in
        return f"workroom-agent --cli {arguments}".rstrip() if which("workroom-agent") else typed(own_python(), f"-P -m sim_gui --cli {arguments}")
    main = ROOT / "main.py"
    if main.is_file():
        return typed(own_python(), f"{quoted(main)} --cli {arguments}")
    return typed(own_python(), f"{quoted(ROOT / 'agent_sim' / 'main.py')} {arguments}")
