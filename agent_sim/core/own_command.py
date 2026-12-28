"""The command that starts this console, as it can be typed in any folder: hints name it instead of a module that Python finds
only from the project's own folder."""
from __future__ import annotations

import os
from pathlib import Path
from shutil import which
import sys

ROOT = Path(__file__).resolve().parents[2]


def _start() -> tuple[Path | None, str]:
    """The script that starts the console here, and what it has to be told for it."""
    if os.environ.get("APPIMAGE"):
        return Path(os.environ["APPIMAGE"]), " --cli"
    if os.name == "nt":
        ways = [(ROOT.parent / "workroom-cli.cmd", ""), (ROOT / "start-cli.bat", "")]
    else:
        ways = [(ROOT.parent / "workroom-agent", " --cli"), (ROOT.parents[1] / "MacOS" / "Workroom Agent", " --cli")]
        if (ROOT / ".venv" / "bin" / "python").exists():  # start-cli.sh runs that one alone
            ways.append((ROOT / "start-cli.sh", ""))
    return next((way for way in ways if way[0].is_file()), (None, ""))


def _quoted(path) -> str:
    return f'"{path}"' if " " in str(path) else str(path)


def own_pip(words: str) -> str:
    """pip of the Python this runs on. A bare `pip` is another one's, and Debian's refuses to install anything."""
    return f"{_quoted(sys.executable)} -m pip {words}"


def own_name() -> str:
    script, words = _start()
    if script is None:
        return "workroom-agent --cli" if not (ROOT / "main.py").is_file() and which("workroom-agent") else "main.py --cli"
    return script.name + words


def own_command(arguments: str = "") -> str:
    """The whole command line, with these arguments."""
    script, words = _start()
    if script is None:
        main = ROOT / "main.py"
        if not main.is_file() and which("workroom-agent"):  # installed with pip
            started = "workroom-agent --cli"
        else:
            started = f"{_quoted(sys.executable)} " + (f"{_quoted(main)} --cli" if main.is_file() else _quoted(ROOT / "agent_sim" / "main.py"))
    else:
        started = _quoted(script) + words
    return f"{started} {arguments}".rstrip()
