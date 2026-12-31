"""Where Workroom Agent starts: the window, or with --cli the engine's console without it.

    python main.py                  the window
    python main.py --terminal       the app in this terminal (sim_gui/console): what the command workroom starts
    python main.py --cli            the engine's own console (agent_sim/main.py) in this terminal
    python main.py --cli --help     every other argument goes to the console: its modes, flags and commands

Qt is not loaded for --cli, so the console also runs where PySide6 is not installed. It works in
the folder it is started from and reads the engine's own config.ini, as agent_sim/main.py always has.
Where no window can open, the program says so in words and names the console and --server.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
import platform
import re
import sys
from pathlib import Path

from agent_sim.core import own_files

ROOT = Path(__file__).resolve().parents[1]
# What a bare Linux lacks, by the words of its /etc/os-release: the command, the packages for --server, those for the window, and those for
# the built-in one, which opens where there is no Chrome, with a font: Arch and openSUSE have none until something asks for it.
# .github/workflows/install.yml tries each command on such a system.
PACKAGES = {
    "debian ubuntu": ("sudo apt install", "libglib2.0-0 libgssapi-krb5-2 libbrotli1",
                      "libegl1 libgl1 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libwayland-cursor0",
                      # alsa-utils: the library itself has another name on every second system.
                      "libnss3 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libxtst6 libxkbfile1 alsa-utils", "fonts-dejavu-core"),
    "fedora rhel centos": ("sudo dnf install", "glib2 krb5-libs libbrotli",
                           "mesa-libEGL mesa-libGL fontconfig dbus-libs libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms libwayland-cursor",
                           "nss libXcomposite libXdamage libXfixes libXrandr libXtst libxkbfile alsa-lib", "dejavu-sans-fonts"),
    "arch": ("sudo pacman -S --needed", "glib2 krb5 brotli",
             "mesa libglvnd fontconfig dbus libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms wayland",
             "nss libxcomposite libxdamage libxfixes libxrandr libxtst libxkbfile alsa-lib", "ttf-dejavu"),
    "suse opensuse": ("sudo zypper install", "libgthread-2_0-0 krb5 libbrotlidec1",
                      "Mesa-libEGL1 Mesa-libGL1 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libwayland-cursor0",
                      "mozilla-nss libXcomposite1 libXdamage1 libXfixes3 libXrandr2 libXtst6 libxkbfile1 libasound2", "dejavu-fonts"),
}
OF_THE_BUILT_IN = re.compile(r"lib(?:nss|nspr|smime|plc|plds|xcomposite|xdamage|xfixes|xrandr|xtst|xkbfile|asound)", re.I)
WITHOUT_A_SCREEN = ("--server", "--for-console", "--quit", "--help", "-h", "--version", "-V", "--smoke-test", "--libraries")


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
    if arguments[:1] == ["--terminal"]:
        from sim_gui.console.main import main as terminal
        return terminal(arguments[1:])
    if "--cli" in arguments:
        arguments.remove("--cli")
        return console(arguments)
    if arguments in (["--version"], ["-V"]):
        from sim_gui.version import VERSION
        print(f"Workroom Agent {VERSION}")
        return 0
    # Qt ends the whole program where it finds no screen, with a word about reinstalling.
    here = os.environ.get
    screen = here("DISPLAY") or here("WAYLAND_DISPLAY") or here("QT_QPA_PLATFORM")
    if sys.platform.startswith("linux") and not screen and not any(argument.split("=")[0] in WITHOUT_A_SCREEN for argument in arguments):
        return say("start.noScreen", console=own("--cli"), server=own("--server"))
    try:
        if arguments == ["--libraries"]:
            return libraries(bool(screen))
        from sim_gui.app import main as window
        return window()
    except ModuleNotFoundError as error:
        if (error.name or "").split(".")[0] not in ("PySide6", "shiboken6", "yaml", "psutil"):
            raise
        if "WebEngine" in str(error.name):
            return no_browser()
        return say("start.noWindowPackages", error=error, command=setup(), console=own("--cli"))
    except ImportError as error:
        if ".so" not in str(error):
            raise
        return no_libraries(error, bool({"--server", "--for-console"} & set(arguments)) or "--libraries" in arguments and not screen)


def terminal() -> int:
    """The command workroom of a package installed with pip or uv; every other copy has bin/workroom."""
    return main(["--terminal", *sys.argv[1:]])


def window() -> int:
    """The command workroom-agent of such a package. On Windows the window is no child of the terminal it is opened from, which would
    wait for it, and take it along when it is closed."""
    arguments = sys.argv[1:]
    quiet = Path(sys.executable).with_name("pythonw.exe")
    if os.name != "nt" or not quiet.is_file() or any(word.split("=")[0] in (*WITHOUT_A_SCREEN, "--cli", "--terminal") for word in arguments):
        return main(arguments)
    import argparse
    from importlib.util import find_spec
    import subprocess
    from sim_gui.services.browsers import find_browser
    # That process has no terminal to say in what it lacks, and it begins in another folder than the one these words were typed in.
    reader, folders = argparse.ArgumentParser(add_help=False), ("--project", "--data-dir", "--engine-path")
    for name in folders:
        reader.add_argument(name, dest=name, metavar="FOLDER")
    reader.add_argument("--browser", choices=["auto", "chrome", "edge"], default="auto")
    reader.add_argument("--qt-window", action="store_true")
    known = vars(reader.parse_known_args(arguments)[0])
    if (known["qt_window"] or find_browser(known["browser"]) is None) and find_spec("PySide6.QtWebEngineCore") is None:
        return no_browser()
    whole = [f"{name}={os.path.abspath(os.path.expanduser(known[name]))}" for name in folders if known[name]]  # said twice, the last one counts
    subprocess.Popen([str(quiet), *own_files.start(), *arguments, *whole], cwd=Path.home(), close_fds=True,
                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
    return 0


def family() -> str:
    """Which of PACKAGES this system is one of, by its own name or by those it says it is like; "": none of them."""
    try:
        about = platform.freedesktop_os_release()
    except OSError:
        return ""
    names = f"{about.get('ID', '')} {about.get('ID_LIKE', '')}".lower().split()
    return next((family for name in names for family in PACKAGES if name.split("-")[0] in family.split()), "")


def libraries(window: bool) -> int:
    """--libraries: whether this Linux has what the window needs, or, where there is no screen, what the app needs that serves a terminal. If not,
    main() says what is missing, with the command that brings it. packaging/install/install.sh asks for this."""
    from PySide6 import QtNetwork
    if window:
        import ctypes
        from PySide6 import QtSvg, QtWebChannel, QtWidgets  # noqa: F401
        from sim_gui.services.browsers import find_browser
        try:  # Qt looks for this one when the window opens, and ends the program without it
            ctypes.CDLL(str(Path(QtNetwork.__file__).parent / "Qt" / "plugins" / "platforms" / "libqxcb.so"))
        except OSError as error:
            raise ImportError(str(error)) from error
        if find_browser() is None:
            from PySide6 import QtWebEngineWidgets  # noqa: F401
            if not fonts():
                return no_fonts()
    return 0


def fonts() -> bool:
    """Whether the built-in window has a font to write with: its page would come up without a single letter."""
    if not sys.platform.startswith("linux"):
        return True
    import ctypes
    library, pointer = ctypes.CDLL("libfontconfig.so.1"), ctypes.c_void_p
    library.FcNameParse.restype = library.FcObjectSetCreate.restype = pointer
    library.FcFontList.restype = ctypes.POINTER(ctypes.c_int)  # a structure that begins with how many there are

    def any_of(kind):
        found = library.FcFontList(None, pointer(library.FcNameParse(b":fontformat=" + kind)), pointer(library.FcObjectSetCreate()))
        return bool(found) and found[0] > 0
    return any_of(b"TrueType") or any_of(b"CFF")  # the other kinds, of X11 and of printers, are none for a browser


def no_fonts() -> int:
    command, *_, font = PACKAGES[family() or "debian ubuntu"]
    return say("start.noFonts", command=f"{command} {font}", console=own("--cli"))


def no_browser() -> int:
    return say("start.noBrowser", command=own_files.with_window() or setup())


def no_libraries(error, server=False) -> int:
    from sim_gui.services.browsers import find_browser
    known = family()
    command, *packages = PACKAGES[known or "debian ubuntu"]
    needed = packages[:1 if server else None if OF_THE_BUILT_IN.search(str(error)) or find_browser() is None else 2]
    return say("start.noLibrariesHere" if known else "start.noLibraries", error=error, command=" ".join([command, *needed]), console=own("--cli"))


@contextmanager
def qt_ends_in_words(code=0):
    """A screen may be named and not answer (DISPLAY left over from an old ssh -X), or a library of the X11 part of Qt may be missing.
    Qt then ends the whole program by itself, with a word about reinstalling it: what is wrong is said here before that. code: only
    this exit code is, to a console that will start the app once more without a screen."""
    if not sys.platform.startswith("linux"):
        yield
        return
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    heard = []

    def hear(kind, _context, text):
        if kind != QtMsgType.QtFatalMsg:
            heard.append(text)
            return
        if code:
            os._exit(code)
        gone = next((line for line in heard if "connect to display" in line or "wl_display" in line), "")
        if gone:
            print(gone, file=sys.stderr)  # which screen it was
            say("start.noScreen", console=own("--cli"), server=own("--server"))
        else:
            no_libraries(next((line for line in heard if "is needed to load" in line), next(iter(heard), text)))
        sys.stderr.flush()
        os._exit(1)
    before = qInstallMessageHandler(hear)
    try:
        yield
    finally:
        qInstallMessageHandler(before)
    for line in heard:
        print(line, file=sys.stderr)


def own(words: str) -> str:
    """This program started again with these words, as it can be typed in any folder."""
    from agent_sim.core.own_command import own_command, quoted, typed
    command = own_command("")
    if words == "--cli":
        return command
    script = ROOT / ("start.bat" if os.name == "nt" else "start.sh")
    if (ROOT / ".venv").is_dir() and script.is_file():
        return typed(script, words)
    return command.replace("--cli", words) if "--cli" in command else typed(sys.executable, f"{quoted(ROOT / 'main.py')} {words}")


def setup(words: str = "") -> str:
    from agent_sim.core.own_command import typed
    return typed(ROOT / ("setup.bat" if os.name == "nt" else "setup.sh"), words)


def say(key: str, **params) -> int:
    """Why it did not start, for whoever sits at the terminal. main.py's own report would be a long Python error."""
    from agent_sim.core.i18n import t
    print(t(key, **params), file=sys.stderr)
    return 1
