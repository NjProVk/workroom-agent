"""Where Workroom Agent starts: the window, or with --cli the engine's console without it.

    python main.py                  the window
    python main.py --cli            the engine's own console (agent_sim/main.py) in this terminal
    python main.py --cli --help     every other argument goes to the console: its modes, flags and commands

Qt is not loaded for --cli, so the console also runs where PySide6 is not installed. It works in
the folder it is started from and reads the engine's own config.ini, as agent_sim/main.py always has.
Where no window can open, the program says so in words and names the console and --server.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# What a bare Debian or Ubuntu lacks for the window, by the library a start stops at.
DESKTOP_PACKAGES = "libglib2.0-0 libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libxcb-cursor0"
SERVER_PACKAGES = "libglib2.0-0"  # all that --server needs
WITHOUT_A_SCREEN = ("--server", "--for-console", "--help", "-h", "--smoke-test")


def console(arguments: list[str]) -> int:
    engine = ROOT / "agent_sim" / "main.py"
    if not engine.is_file():
        print(f"Workroom Agent: no engine at {engine.parent}", file=sys.stderr)
        return 1
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.argv = [str(engine), *arguments]
    try:
        from agent_sim.main import main as engine_main
    except ModuleNotFoundError as error:
        if (error.name or "").split(".")[0] in ("agent_sim", "sim_gui"):
            raise
        return say("start.noPackages", error=error, command=setup("--console"))
    try:
        result = engine_main()
    except KeyboardInterrupt:  # Ctrl+C outside a turn ends the console without a traceback
        return 130
    return result if isinstance(result, int) else 0


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if "--cli" in arguments:
        arguments.remove("--cli")
        return console(arguments)
    # Qt ends the whole program where it finds no screen, with a word about reinstalling.
    here = os.environ.get
    if sys.platform.startswith("linux") and not (here("DISPLAY") or here("WAYLAND_DISPLAY") or here("QT_QPA_PLATFORM")) \
            and not any(argument.split("=")[0] in WITHOUT_A_SCREEN for argument in arguments):
        return say("start.noScreen", console=own("--cli"), server=own("--server"))
    try:
        from sim_gui.app import main as window
        return window()
    except ModuleNotFoundError as error:
        if (error.name or "").split(".")[0] not in ("PySide6", "shiboken6", "yaml", "psutil"):
            raise
        return say("start.noWindowPackages", error=error, command=setup(), console=own("--cli"))
    except ImportError as error:
        if ".so" not in str(error):
            raise
        packages = SERVER_PACKAGES if {"--server", "--for-console"} & set(arguments) else DESKTOP_PACKAGES
        return say("start.noLibraries", error=error, command=f"sudo apt install {packages}", console=own("--cli"))


def own(words: str) -> str:
    """This program started again with these words, as it can be typed in any folder."""
    from agent_sim.core.own_command import own_command
    command = own_command("")
    if words == "--cli":
        return command
    script = ROOT / ("start.bat" if os.name == "nt" else "start.sh")
    if (ROOT / ".venv").is_dir() and script.is_file():
        return f"{script} {words}"
    return command.replace("--cli", words) if "--cli" in command else f"{sys.executable} {ROOT / 'main.py'} {words}"


def setup(words: str = "") -> str:
    return f"{ROOT / ('setup.bat' if os.name == 'nt' else 'setup.sh')} {words}".rstrip()


def say(key: str, **params) -> int:
    """Why it did not start, for whoever sits at the terminal. main.py's own report would be a long Python error."""
    from agent_sim.core.i18n import t
    print(t(key, **params), file=sys.stderr)
    return 1
