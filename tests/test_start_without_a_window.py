"""The program where no window can open: a server without a screen, without the libraries of a desktop, without Qt. It says so in
words, starts its console, and works as a server (--server); setup.sh --console installs the console alone."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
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


def test_with_a_screen_or_without_need_of_one_it_starts(told):
    assert told(screen=":0") == (0, "") and told("--server") == (0, "") and told("--server", "--data-dir", "x") == (0, "")
    assert told(system="win32") == (0, "") and told(system="darwin") == (0, "")


def test_a_missing_library_is_named_with_the_command_for_it(told):
    error = ImportError("libEGL.so.1: cannot open shared object file: No such file or directory")
    code, words = told(screen=":0", error=error)
    assert code == 1 and "libEGL.so.1" in words and "sudo apt install" in words and "libegl1" in words and launch.own("--cli") in words
    code, words = told("--server", error=ImportError("libglib-2.0.so.0: cannot open shared object file"))
    assert code == 1 and "sudo apt install libglib2.0-0\n" in words  # a server needs nothing else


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
esac
exit 0
"""


@pytest.mark.skipif(os.name == "nt", reason="setup.bat is its own script on Windows")
@pytest.mark.parametrize("words,window_code,console_alone", [((), 0, False), (("--console",), 0, True), ((), 1, True)])
def test_setup_installs_the_console_alone_when_told_or_where_there_is_no_qt(tmp_path, words, window_code, console_alone):
    shutil.copy2(ROOT / "setup.sh", tmp_path)
    python = tmp_path / "python"
    python.write_text(PRETENDED, encoding="utf-8")
    python.chmod(0o755)
    environment = {**os.environ, "PYTHON": str(python), "ASKED": str(tmp_path / "asked"), "WINDOW_CODE": str(window_code)}
    done = subprocess.run(["sh", str(tmp_path / "setup.sh"), *words], env=environment, capture_output=True, text=True, timeout=60)
    asked = (tmp_path / "asked").read_text(encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("-r agent_sim/requirements.txt" in asked) is console_alone
    assert ("mcp-servers/browser" in asked) is not console_alone and "mcp-servers/network" in asked
    assert ("./start-cli.sh (the console)" in done.stdout) is console_alone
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
def test_each_way_of_installing_has_its_own_command(tmp_path, monkeypatch):
    root = tmp_path / "with a space" / "app"
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / "main.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(own_command, "ROOT", root)
    monkeypatch.delenv("APPIMAGE", raising=False)
    assert own_command.own_command("--help").endswith(f'"{root / "main.py"}" --cli --help') and own_command.own_name() == "main.py --cli"
    script = root / ("start-cli.bat" if os.name == "nt" else "start-cli.sh")
    script.write_text("", encoding="utf-8")
    (root / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
    assert own_command.own_command("mcp servers") == f'"{script}" mcp servers' and own_command.own_name() == script.name
    built = root.parent / ("workroom-cli.cmd" if os.name == "nt" else "workroom-agent")  # beside the app in a release build
    built.write_text("", encoding="utf-8")
    assert own_command.own_command("") == f'"{built}"' + ("" if os.name == "nt" else " --cli")
    monkeypatch.setenv("APPIMAGE", "/opt/Workroom.AppImage")
    if os.name != "nt":
        (tmp_path / "W.AppImage").write_text("", encoding="utf-8")
        monkeypatch.setenv("APPIMAGE", str(tmp_path / "W.AppImage"))
        assert own_command.own_command("--help") == f"{tmp_path}/W.AppImage --cli --help"
