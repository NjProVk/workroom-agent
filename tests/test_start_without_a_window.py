"""The program where no window can open: a server without a screen, without the libraries of a desktop, without Qt. It says so in
words, starts its console, and works as a server (--server); setup.sh --console installs the console alone."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
import tomllib
from urllib.request import urlopen

import pytest

from agent_sim.core import own_command
from sim_gui import launch

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")


@pytest.fixture
def told(monkeypatch, capsys):
    """launch.main(words) on a computer of this kind: its exit code and what it says."""
    def start(*words, screen="", error=None, system="linux"):
        monkeypatch.setattr(sys, "platform", system)
        for name in SCREENS:
            monkeypatch.delenv(name, raising=False)
        if screen:
            monkeypatch.setenv("DISPLAY", screen)

        def window():
            if error is not None:
                raise error
            return 0
        import types
        monkeypatch.setitem(sys.modules, "sim_gui.app", types.SimpleNamespace(main=window))
        code = launch.main(list(words))
        return code, capsys.readouterr().err
    return start


def test_without_a_screen_it_names_the_console_and_the_server(told):
    code, words = told()
    assert code == 1 and "There is no screen here" in words
    assert launch.own("--cli") in words and launch.own("--server") in words and "Traceback" not in words
    assert launch.own("--server").endswith("--server") and "--cli" not in launch.own("--server")


@pytest.mark.parametrize("word", ["--version", "-V"])
def test_it_tells_its_version_without_a_screen_and_the_libraries_of_a_window(monkeypatch, capsys, word):
    from sim_gui.version import VERSION
    for name in SCREENS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "sim_gui.app", None)
    assert launch.main([word]) == 0 and capsys.readouterr().out == f"Workroom Agent {VERSION}\n"


def test_with_a_screen_or_without_need_of_one_it_starts(told):
    assert told(screen=":0") == (0, "") and told("--server") == (0, "") and told("--server", "--data-dir", "x") == (0, "")
    assert told(system="win32") == (0, "") and told(system="darwin") == (0, "")


@pytest.mark.parametrize("about, command, font", [
    ({"ID": "ubuntu", "ID_LIKE": "debian"}, "sudo apt install", "fonts-dejavu-core"), ({"ID": "fedora"}, "sudo dnf install", "dejavu-sans-fonts"),
    ({"ID": "rocky", "ID_LIKE": "rhel centos fedora"}, "sudo dnf install", "dejavu-sans-fonts"), ({"ID": "manjaro", "ID_LIKE": "arch"}, "sudo pacman -S --needed", "ttf-dejavu"),
    ({"ID": "opensuse-tumbleweed", "ID_LIKE": "opensuse suse"}, "sudo zypper install", "dejavu-fonts")])
def test_each_linux_is_told_its_own_command(told, monkeypatch, capsys, about, command, font):
    monkeypatch.setattr(launch.platform, "freedesktop_os_release", lambda: about)
    assert launch.no_fonts() == 1 and f"\n  {command} {font}\n" in capsys.readouterr().err
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda: None)  # a browser brings its fonts, the app's own window none
    assert f" {font}\n" in told(screen=":0", error=ImportError("libGL.so.1: cannot open shared object file: No such file or directory"))[1]
    _code, words = told(screen=":0", error=ImportError("libGL.so.1: cannot open shared object file: No such file or directory"))
    assert "To install it:\n  " + command + " " in words and "Debian" not in words
    _code, words = told("--server", error=ImportError("libgthread-2.0.so.0: cannot open shared object file"))
    line = words[words.index(command):].splitlines()[0]
    assert line.count(" ") == command.count(" ") + 3  # three packages: a server needs nothing else


def test_a_linux_nobody_knows_is_told_of_debian(told, monkeypatch):
    for about in ({"ID": "nixos"}, {}):
        monkeypatch.setattr(launch.platform, "freedesktop_os_release", lambda about=about: about)
        assert "On Debian and Ubuntu it comes with:\n  sudo apt install libglib2.0-0 libgssapi-krb5-2 libbrotli1 libegl1" in told(screen=":0", error=ImportError("libGL.so.1: cannot open"))[1]


def test_the_app_is_asked_to_end_where_no_window_can_open(tmp_path):
    """An app that a terminal has started goes on there without a window; --quit asked for the libraries of one."""
    script = ("import sys; sys.modules['PySide6.QtGui'] = sys.modules['PySide6.QtWidgets'] = None; from sim_gui import qt_parts; assert qt_parts.MISSING; "
              f"sys.argv = ['main.py', '--quit', '--data-dir', {str(tmp_path)!r}]; from sim_gui.launch import main; sys.exit(main())")
    said = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert said.returncode == 0 and not said.stderr, said.stderr


def test_a_missing_library_is_named_with_the_command_for_it(told, monkeypatch):
    monkeypatch.setattr(launch.platform, "freedesktop_os_release", lambda: {"ID": "debian"})
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda: "/usr/bin/chromium")
    error = ImportError("libEGL.so.1: cannot open shared object file: No such file or directory")
    code, words = told(screen=":0", error=error)
    assert code == 1 and "libEGL.so.1" in words and "sudo apt install" in words and "libegl1" in words and launch.own("--cli") in words
    assert "libnss3" not in words
    for library in ("libnss3.so", "libXfixes.so.3"):  # of the window without Chrome
        code, words = told(screen=":0", error=ImportError(f"{library}: cannot open shared object file"))
        assert code == 1 and "libnss3 " in words and "libxfixes3 " in words and "libegl1" in words
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda: None)  # there is none: what comes next is named at once
    assert "libnss3 " in told(screen=":0", error=error)[1]
    code, words = told("--server", error=ImportError("libglib-2.0.so.0: cannot open shared object file"))
    assert code == 1 and "sudo apt install libglib2.0-0 libgssapi-krb5-2 libbrotli1\n" in words  # a server needs nothing else


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only there may a screen be named and be gone")
@pytest.mark.parametrize("words", [(), ("--server",)])
def test_a_screen_that_does_not_answer_is_told_of_and_stops_no_server(tmp_path, words):
    """Qt itself ended the whole program there: "Reinstalling the application may fix this problem", exit code 134."""
    kept = {name: value for name, value in os.environ.items() if name not in SCREENS and not name.startswith("AGENT_SIM")}
    environment = {**kept, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PYTHONUTF8": "1", "AGENT_SIM_LANGUAGE": "en", "XDG_RUNTIME_DIR": str(tmp_path),
                   "WAYLAND_DISPLAY": "gone-9", **({} if words else {"QT_QPA_PLATFORM": "wayland"})}
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"webhooks_port": port}), encoding="utf-8")
    program = subprocess.Popen([sys.executable, str(ROOT / "main.py"), *words, "--data-dir", str(tmp_path / "data")], cwd=tmp_path, env=environment,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True)
    if words:
        until = time.monotonic() + 40
        while time.monotonic() < until and program.poll() is None:
            try:
                assert urlopen(f"http://127.0.0.1:{port}/health", timeout=2).status == 200
                break
            except OSError:
                time.sleep(0.2)
        program.terminate()
    said = program.communicate(timeout=40)[0]
    assert "Reinstalling" not in said and program.returncode == (0 if words else 1), said[-2000:]
    if not words:
        assert "There is no screen here" in said and launch.own("--cli") in said and launch.own("--server") in said


NOT_LOADED = 'Could not load the Qt platform plugin "xcb" in "" even though it was found.'


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only there may a screen be named and be gone")
@pytest.mark.parametrize("before,words", [
    (["From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin.", NOT_LOADED], "libxcb-cursor0 is needed to load"),
    ([NOT_LOADED], "even though it was found"),  # another library of the X11 part: Qt does not say which
    (["could not connect to display :9", NOT_LOADED], "There is no screen here")])
def test_what_qt_ends_with_is_told_apart(before, words):
    """libxcb-cursor0 is on few desktops from the beginning; Qt looks for it after all its modules were loaded."""
    script = "\n".join(["from PySide6.QtCore import qWarning, qFatal", "from sim_gui.launch import qt_ends_in_words", "with qt_ends_in_words():",
                        *(f"    qWarning({line!r})" for line in before), "    qFatal('Reinstalling the application may fix this problem.')"])
    said = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env={**os.environ, "AGENT_SIM_LANGUAGE": "en"}, capture_output=True, text=True, timeout=60)
    assert said.returncode == 1 and words in said.stderr and "Reinstalling" not in said.stderr
    assert ("sudo apt install" in said.stderr) is ("screen" not in words) and launch.own("--cli") in said.stderr


def test_where_there_is_no_browser_a_package_names_the_window_it_can_have(told, monkeypatch):
    """The package for PyPI leaves the built-in window out: 200 MB more, for the few who have neither Chrome nor Edge."""
    monkeypatch.setattr(launch.own_files, "with_window", lambda: "uv tool install 'workroom[window]'")
    code, words = told(screen=":0", error=ModuleNotFoundError("No module named 'PySide6.QtWebEngineWidgets'", name="PySide6.QtWebEngineWidgets"))
    assert code == 1 and "Google Chrome, Chromium or Microsoft Edge" in words and "uv tool install 'workroom[window]'" in words and "\n  workroom" in words


def test_the_installer_asks_which_libraries_are_missing(told, monkeypatch):
    monkeypatch.setattr(launch.platform, "freedesktop_os_release", lambda: {"ID": "fedora"})
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda: None)
    seen = []

    def missing(window):
        seen.append(window)
        raise ImportError("libGL.so.1: cannot open shared object file: No such file or directory")
    monkeypatch.setattr(launch, "libraries", missing)
    code, words = told("--libraries", screen=":0")
    assert code == 1 and "mesa-libGL" in words and "nss " in words
    code, words = told("--libraries")  # nobody opens a window there: only what serves a terminal is asked for
    assert code == 1 and "sudo dnf install glib2 krb5-libs libbrotli\n" in words and seen == [True, False]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only there do they come from the system")
def test_the_libraries_are_looked_for_as_qt_does(monkeypatch):
    import ctypes
    assert launch.libraries(False) == 0
    monkeypatch.setattr(ctypes, "CDLL", lambda path: (_ for _ in ()).throw(OSError("libxcb-cursor.so.0: cannot open shared object file")) if path.endswith("platforms/libqxcb.so") else None)
    with pytest.raises(ImportError, match="libxcb-cursor"):
        launch.libraries(True)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only there may a system have no font")
@pytest.mark.parametrize("words", [["--smoke-test", "shown", "--data-dir", "data"], ["--libraries"]])
def test_where_there_is_no_font_the_window_says_so(tmp_path, no_fonts, words):
    """A bare Arch or openSUSE: the app's own window opened without a letter in it, or hung."""
    script = "\n".join(["import ctypes, os, sys", f"sys.path.insert(0, {str(ROOT)!r})", "from sim_gui.services import browsers", "browsers.find_browser = lambda *_: None",
                        # of the X11 part, which the machines of the tests may lack
                        "real = ctypes.CDLL", "ctypes.CDLL = lambda path, *rest: None if 'libqxcb' in str(path) else real(path, *rest)",
                        f"sys.argv = ['main.py', *{words!r}]", "from sim_gui.launch import main", "sys.exit(main())"])
    said = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "AGENT_SIM_LANGUAGE": "en"},
                          capture_output=True, text=True, timeout=30)
    assert said.returncode == 1 and "No font is installed here" in said.stderr and "\n  sudo " in said.stderr, said.stderr[-2000:]


def test_missing_packages_are_named_with_the_setup_that_brings_them(told):
    code, words = told(screen=":0", error=ModuleNotFoundError("No module named 'PySide6'", name="PySide6"))
    assert code == 1 and "PySide6" in words and launch.setup() in words and launch.own("--cli") in words


def test_a_fault_of_the_program_itself_is_not_dressed_up(told):
    for error in (ModuleNotFoundError("No module named 'sim_gui.gone'", name="sim_gui.gone"), ImportError("cannot import name 'x'")):
        with pytest.raises(ImportError):
            told(screen=":0", error=error)


def test_the_console_without_its_packages_names_the_small_setup(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.setitem(sys.modules, "agent_sim.main", None)  # as an import that finds nothing
    real = __import__

    def missing(name, *args, **kwargs):
        if name == "agent_sim.main":
            raise ModuleNotFoundError("No module named 'langchain_core'", name="langchain_core")
        return real(name, *args, **kwargs)
    monkeypatch.setattr("builtins.__import__", missing)
    assert launch.main(["--cli", "--help"]) == 1
    words = capsys.readouterr().err
    assert "langchain_core" in words and launch.setup("--console") in words


# --server without the libraries of a desktop ----------------------------------------------------------------
BARE = """
import sys
class NoDesktop:
    def find_spec(self, name, path=None, target=None):
        if name in ("PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtSvg"):
            raise ImportError("libEGL.so.1: cannot open shared object file: No such file or directory")
sys.meta_path.insert(0, NoDesktop())
sys.argv = ["main.py", *sys.argv[1:]]
from sim_gui.launch import main
raise SystemExit(main())
"""


def test_the_server_works_without_the_libraries_of_a_desktop(tmp_path):
    kept = {name: value for name, value in os.environ.items() if name not in SCREENS and not name.startswith("AGENT_SIM")}
    environment = {**kept, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PYTHONUTF8": "1", "PYTHONPATH": str(ROOT)}
    with socket.socket() as probe:  # the usual port may be the one of an app that runs here
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"webhooks_port": port}), encoding="utf-8")
    with open(tmp_path / "said.txt", "wb") as said:
        server = subprocess.Popen([sys.executable, "-c", BARE, "--server", "--data-dir", str(tmp_path / "data")], cwd=tmp_path,
                                  env=environment, stdout=said, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        until, address = time.monotonic() + 60, None
        while address is None and time.monotonic() < until and server.poll() is None:
            time.sleep(0.1)  # its words come while it works, not when it ends
            address = re.search(r"health: (http://\S+/health)", (tmp_path / "said.txt").read_text(encoding="utf-8", errors="replace"))
        assert address, (tmp_path / "said.txt").read_text(encoding="utf-8", errors="replace")[-3000:]
        assert f":{port}/" in address[1]
        with urlopen(address[1], timeout=20) as answer:
            assert answer.status == 200
        if os.name != "nt":
            server.terminate()
            assert server.wait(20) == 0
    finally:
        if server.poll() is None:
            server.kill()
        server.wait()


# Installing -------------------------------------------------------------------------------------------------
def test_the_packages_of_the_console_are_part_of_the_project():
    """workroom-agent --cli after pip install: both lists of requirements are the project's."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "dependencies" in project["project"]["dynamic"]
    files = project["tool"]["setuptools"]["dynamic"]["dependencies"]["file"]
    assert files == ["requirements.txt", "agent_sim/requirements.txt"] and all((ROOT / name).is_file() for name in files)
    assert "PySide6" not in (ROOT / "agent_sim" / "requirements.txt").read_text(encoding="utf-8")


PRETENDED = """#!/bin/sh
# A Python that installs nothing and writes down what it was asked for.
echo "$*" >> "$ASKED"
case "$*" in
  *"-m venv"*) mkdir -p .venv/bin; cp "$0" .venv/bin/python ;;
  *"-r requirements.txt"*) exit ${WINDOW_CODE:-0} ;;
  *"-r requirements-terminal.txt"*) exit ${QT_CODE:-0} ;;
esac
exit 0
"""


@pytest.mark.skipif(os.name == "nt", reason="setup.bat is its own script on Windows")
@pytest.mark.parametrize("words,window_code,qt_code,console_alone", [((), 0, 0, False), (("--console",), 0, 0, True), ((), 1, 0, True), ((), 1, 1, True)])
def test_setup_installs_the_terminal_alone_when_told_or_where_there_is_no_window(tmp_path, words, window_code, qt_code, console_alone):
    shutil.copy2(ROOT / "setup.sh", tmp_path)
    python = tmp_path / "python"
    python.write_text(PRETENDED, encoding="utf-8")
    python.chmod(0o755)
    environment = {**os.environ, "PYTHON": str(python), "ASKED": str(tmp_path / "asked"), "WINDOW_CODE": str(window_code),
                   "QT_CODE": str(qt_code), "HOME": str(tmp_path / "home")}
    done = subprocess.run(["sh", str(tmp_path / "setup.sh"), *words], env=environment, capture_output=True, text=True, timeout=60)
    asked = (tmp_path / "asked").read_text(encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("-r agent_sim/requirements.txt" in asked) is console_alone
    assert ("mcp-servers/browser" in asked) is not console_alone and "mcp-servers/network" in asked
    assert ("-r requirements-terminal.txt" in asked) is console_alone
    # The command goes among the user's programs, unless there is no Qt for it: the plain console is left then.
    assert ("sim_gui.services.terminal_command add" in asked) is not bool(qt_code)
    assert ("./start-cli.sh (the plain console)" in done.stdout) is bool(qt_code) and ("type workroom" in done.stdout.lower()) is not bool(qt_code)
    assert ("./start.sh" in done.stdout) is not console_alone
    assert ("requirements-engine.txt" in asked) is not bool(words)


@pytest.mark.skipif(os.name == "nt", reason="setup.bat is its own script on Windows")
def test_setup_does_not_begin_with_a_word_it_does_not_know(tmp_path):
    shutil.copy2(ROOT / "setup.sh", tmp_path)
    done = subprocess.run(["sh", str(tmp_path / "setup.sh"), "--consol"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "--console" in done.stderr and not (tmp_path / ".venv").exists()


@pytest.mark.skipif(os.name != "nt", reason="setup.sh is its own script on Linux and macOS")
def test_setup_bat_knows_its_word_too(tmp_path):
    shutil.copy2(ROOT / "setup.bat", tmp_path)
    done = subprocess.run(["cmd", "/c", str(tmp_path / "setup.bat"), "--consol"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "--console" in done.stderr and not (tmp_path / ".venv").exists()


@pytest.mark.skipif(os.name == "nt", reason="start-cli.bat takes the Python on PATH")
def test_the_console_starts_in_an_environment_of_ones_own(tmp_path):
    shutil.copy2(ROOT / "start-cli.sh", tmp_path)
    (tmp_path / "own" / "bin").mkdir(parents=True)
    python = tmp_path / "own" / "bin" / "python"
    python.write_text('#!/bin/sh\necho "started $*"\n', encoding="utf-8")
    python.chmod(0o755)
    start = ["sh", str(tmp_path / "start-cli.sh"), "--help"]
    without = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    assert "setup.sh --console" in subprocess.run(start, env=without, capture_output=True, text=True, timeout=20).stderr
    done = subprocess.run(start, env={**without, "VIRTUAL_ENV": str(tmp_path / "own")}, capture_output=True, text=True, timeout=20)
    assert done.stdout.strip() == f"started {tmp_path}/main.py --cli --help"


# The command the hints name ---------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="PowerShell and cmd are the shells of Windows")
@pytest.mark.parametrize("shell", ["powershell", "cmd"])
def test_a_command_in_a_folder_with_a_space_runs_in_the_shell_it_is_shown_in(tmp_path, shell):
    """The Windows builds are installed into "Workroom Agent": the program says how to start itself, and the same shell runs that."""
    folder = tmp_path / "Workroom Agent"
    folder.mkdir()
    program, say = folder / "say.cmd", folder / "say.py"
    say.write_text(f"import sys; sys.path.insert(0, {str(ROOT)!r})\nfrom agent_sim.core.own_command import typed\n"
                   f"print('STARTED', *sys.argv[1:]) if sys.argv[1:] else print('TYPE:' + typed({str(program)!r}, 'one two'))\n", encoding="utf-8")
    program.write_text(f'@"{sys.executable}" "{say}" %*\n', encoding="utf-8")

    def run(line):
        if shell == "powershell":
            command, line = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", line], None
        else:
            command, line = "cmd.exe /d /q", line + "\nexit\n"
        done = subprocess.run(command, input=line, cwd=tmp_path, capture_output=True, text=True, timeout=60)
        return done.stdout + done.stderr
    first = f"& '{program}'" if shell == "powershell" else f'"{program}"'
    shown = next(line for line in run(first).splitlines() if "TYPE:" in line).partition("TYPE:")[2]
    assert "STARTED one two" in run(shown), shown


def test_a_folder_with_a_space_is_quoted_in_every_hint(tmp_path, monkeypatch):
    root = tmp_path / "my projects"
    (root / ".venv" / "bin").mkdir(parents=True)
    for name in ("main.py", "start.bat", "start.sh", "setup.bat", "setup.sh"):
        (root / name).write_text("", encoding="utf-8")
    monkeypatch.setattr(launch, "ROOT", root)
    monkeypatch.setattr(own_command, "ROOT", root)
    monkeypatch.setattr(own_command, "in_powershell", lambda: False)
    monkeypatch.delenv("APPIMAGE", raising=False)
    for hint in (launch.own("--cli"), launch.own("--server"), launch.setup("--console"), own_command.own_pip("list")):
        words = [word.strip('"') for word in shlex.split(hint, posix=os.name != "nt")]
        assert all(Path(word).exists() for word in words if str(root) in word) and not any(word == str(tmp_path / "my") for word in words), hint
    assert launch.setup("--console").endswith("--console") and launch.own("--server").endswith("--server")


def test_each_way_of_installing_has_its_own_command(tmp_path, monkeypatch):
    root = tmp_path / "with a space" / "app"
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(own_command, "ROOT", root)
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setattr(own_command, "in_powershell", lambda: False)
    quoted = own_command.quoted
    assert quoted(root) == (f'"{root}"' if os.name == "nt" else f"'{root}'")
    assert own_command.own_command("--help").endswith(f"{quoted(root / 'main.py')} --cli --help") and own_command.own_name() == "main.py --cli"
    script = root / ("start-cli.bat" if os.name == "nt" else "start-cli.sh")
    script.write_text("", encoding="utf-8")
    (root / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
    assert own_command.own_command("mcp servers") == f"{quoted(script)} mcp servers" and own_command.own_name() == script.name
    built = root.parent / ("workroom-cli.cmd" if os.name == "nt" else "workroom-agent")  # beside the app in a release build
    built.write_text("", encoding="utf-8")
    assert own_command.own_command("") == quoted(built) + ("" if os.name == "nt" else " --cli")
    monkeypatch.setenv("APPIMAGE", "/opt/Workroom.AppImage")
    if os.name != "nt":
        (tmp_path / "W.AppImage").write_text("", encoding="utf-8")
        monkeypatch.setenv("APPIMAGE", str(tmp_path / "W.AppImage"))
        monkeypatch.setenv("APPDIR", str(root.parent))  # an image says both, and our files lie on its disk
        assert own_command.own_command("--help") == f"{tmp_path}/W.AppImage --cli --help"
        monkeypatch.setenv("APPDIR", str(tmp_path / "editor"))  # a terminal inside an editor that is an image itself: its words, not ours
        assert own_command.own_command("") == quoted(built) + " --cli"
