"""A copy of the app that uv, pipx or pip has installed: two packages of code, with no main.py, docs/ or mcp-servers/ beside them."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
import zipfile

import pytest

from agent_sim.core import bundled_servers, own_files, server_packages
from sim_gui import launch
from sim_gui.services import shortcut

ROOT = Path(__file__).resolve().parents[1]


def test_what_lies_beside_the_code_is_found_in_a_checkout_and_in_a_package(tmp_path):
    assert own_files.beside("docs") == ROOT / "docs" and own_files.beside("mcp-servers") == ROOT / "mcp-servers"
    (tmp_path / "docs").mkdir()
    assert own_files.beside("docs", tmp_path) == tmp_path / "docs"
    (tmp_path / "sim_gui/beside/docs").mkdir(parents=True)
    assert own_files.beside("docs", tmp_path) == tmp_path / "sim_gui/beside/docs"


@pytest.mark.parametrize("mark, prefix, by, typed", [
    ("uv-receipt.toml", "uv/tools/workroom", "uv", "uv tool upgrade workroom"),
    ("uv-receipt.toml", "uv/tools/workroom-agent", "uv", "uv tool upgrade workroom-agent"),
    ("pipx_metadata.json", "pipx/venvs/workroom", "pipx", "pipx upgrade workroom"),
    ("", "uv/cache/archive-v0/a1b2", "uvx", "uvx workroom@latest"),
    ("", "somebody/.venv", "pip", "-m pip install --upgrade workroom")])
def test_who_has_installed_a_package_and_what_brings_it_up_to_date(tmp_path, mark, prefix, by, typed):
    place = tmp_path / prefix
    place.mkdir(parents=True)
    (tmp_path / "sim_gui/beside").mkdir(parents=True)
    (tmp_path / "main.py").write_text("")  # of somebody's package that lies beside: it is not the app's
    if mark:
        (place / mark).write_text("")
    assert own_files.installer(tmp_path, place) == by
    said = own_files.upgrade(tmp_path, place)
    assert said == typed if by != "pip" else said.endswith(typed) and Path(sys.executable).stem in said
    assert own_files.start(tmp_path) == ["-P", "-m", "sim_gui"]


def test_a_build_that_the_line_has_installed_names_the_line_again(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    receipt = tmp_path / own_files.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_text(f"{tmp_path}/Applications/Workroom Agent.app\n")
    # An app that was dragged out of its image is told of with a link, as before.
    for place, said in ((".local/share/workroom-agent/app", own_files.LINE), ("Applications/Workroom Agent.app/Contents/Resources/app", own_files.LINE),
                        ("System/Applications/Workroom Agent.app/Contents/Resources/app", ""), ("Downloads/WorkroomAgent/app", "")):
        (tmp_path / place).mkdir(parents=True)
        for name in ("main.py", "BUNDLE.json"):
            (tmp_path / place / name).write_text("{}")
        assert own_files.upgrade(tmp_path / place) == said
    monkeypatch.setenv("WORKROOM_UPGRADE", "docker pull ghcr.io/njprovk/workroom-agent")
    assert own_files.upgrade() == "docker pull ghcr.io/njprovk/workroom-agent"


@pytest.mark.skipif(os.name == "nt", reason="The line is for macOS and Linux")
def test_a_home_that_is_reached_by_a_link_is_the_same_home(tmp_path, monkeypatch):
    """/home moved to another disk: the app knows the place itself, and the home goes by the link."""
    (tmp_path / "disk").mkdir()
    (tmp_path / "home").symlink_to(tmp_path / "disk")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    receipt = tmp_path / "home" / own_files.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_text(f"{tmp_path}/home/Applications/Workroom Agent.app\n")
    for place in (".local/share/workroom-agent/app", "Applications/Workroom Agent.app/Contents/Resources/app"):
        (tmp_path / "disk" / place).mkdir(parents=True)
        (tmp_path / "disk" / place / "BUNDLE.json").write_text("{}")
        assert own_files.upgrade(tmp_path / "disk" / place) == own_files.LINE, place


def test_the_window_comes_to_a_copy_whatever_its_name(tmp_path):
    """uv gives a command to one tool alone, and those of workroom-agent have the two that workroom brings."""
    (tmp_path / "sim_gui/beside").mkdir(parents=True)
    for name, said in (("workroom", 'uv tool install "workroom[window]"'), ("workroom-agent", 'uv tool install --force "workroom[window]"')):
        (tmp_path / name).mkdir()
        (tmp_path / name / "uv-receipt.toml").write_text("")
        assert own_files.with_window(tmp_path, tmp_path / name) == said


def test_a_command_to_be_typed_names_the_python_that_speaks_in_a_terminal(monkeypatch):
    """The window of Windows runs on pythonw.exe, which does what it is told there and says nothing."""
    from agent_sim.core import own_command
    monkeypatch.setattr(own_command, "packaged", lambda: True)
    monkeypatch.setattr(own_command, "_start", lambda: (None, ""))
    monkeypatch.setattr(own_command, "which", lambda _name: None)
    monkeypatch.setattr(own_command.sys, "executable", str(Path("Scripts", "pythonw.exe")))
    assert own_command.own_pip("list") == f"{Path('Scripts', 'python.exe')} -m pip list" and own_command.own_command("") == f"{Path('Scripts', 'python.exe')} -P -m sim_gui --cli"


def test_its_console_is_named_as_it_can_be_typed(monkeypatch):
    from agent_sim.core import own_command
    monkeypatch.setattr(own_command, "packaged", lambda: True)
    monkeypatch.setattr(own_command, "_start", lambda: (None, ""))
    for found, wanted in (("/home/oleh/.local/bin/workroom-agent", "workroom-agent --cli"), (None, " -P -m sim_gui --cli")):  # uv says it when its folder is not looked in
        monkeypatch.setattr(own_command, "which", lambda _name, found=found: found)
        assert own_command.own_command("").endswith(wanted) and launch.own("--server").endswith(wanted.replace("--cli", "--server"))


def test_a_checkout_is_no_package():
    assert own_files.installer() == "" and own_files.upgrade() == "" and own_files.start() == [str(ROOT / "main.py")]


@pytest.mark.skipif(sys.platform != "win32", reason="Only there does a terminal wait for a program with a window, and take it along")
def test_the_window_is_no_child_of_the_terminal_it_is_opened_from(monkeypatch):
    begun, here = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **about: begun.append((command, about)))
    monkeypatch.setattr(launch, "main", lambda words: here.append(words) or 7)
    monkeypatch.setattr(sys, "argv", ["workroom-agent", "--screen"])
    assert launch.window() == 0 and here == []
    [(command, about)] = begun
    assert Path(command[0]).name == "pythonw.exe" and command[1:] == [*own_files.start(), "--screen"]
    assert about["creationflags"] & subprocess.DETACHED_PROCESS and about["cwd"] == Path.home()  # not a folder somebody will want to delete
    # These speak to the terminal, or write into the folder they were typed in.
    for words in (["--help"], ["--server"], ["--quit", "--data-dir", "x"], ["--cli"], ["--version"], ["-V"], ["--terminal", "chats"], ["--smoke-test", "x"], ["--smoke-test=x"]):
        monkeypatch.setattr(sys, "argv", ["workroom-agent", *words])
        assert launch.window() == 7 and here.pop() == words and len(begun) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Only there is the window's process another one")
@pytest.mark.parametrize("words", [["--project", ".", "--data-dir=my data", "--engine-path", "../engine"], ["--project=.", "--data-dir", "my data", "--engine-path=../engine"]])
def test_a_folder_is_the_one_where_the_command_was_typed(tmp_path, monkeypatch, words):
    """The window's own process begins in the home folder: with "--project ." the agent was given all of that."""
    shop, begun = tmp_path / "shop", []
    shop.mkdir()
    monkeypatch.chdir(shop)
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_about: begun.append(command))
    monkeypatch.setattr(sys, "argv", ["workroom-agent", *words])
    assert launch.window() == 0
    monkeypatch.chdir(tmp_path)
    reader = argparse.ArgumentParser()  # as the app reads them (app.py)
    for name in ("--project", "--data-dir", "--engine-path"):
        reader.add_argument(name)
    read = reader.parse_args(begun[0][1 + len(own_files.start()):])
    assert [os.path.realpath(one) for one in (read.project, read.data_dir, read.engine_path)] == [os.path.realpath(one) for one in (shop, shop / "my data", tmp_path / "engine")]


@pytest.mark.skipif(sys.platform != "win32", reason="Only there is the window's process another one")
def test_the_command_that_was_typed_says_what_the_window_lacks(monkeypatch, capsys):
    """The window's own process has no terminal: without Chrome and Edge the command ended without a word, and no window came."""
    begun, browsers = [], {"chrome": None, "edge": "msedge.exe"}
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_about: begun.append(command))
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda preferred="auto": browsers["edge"] or browsers["chrome"] if preferred == "auto" else browsers[preferred])
    monkeypatch.setattr(launch.own_files, "with_window", lambda: 'uv tool install "workroom[window]"')
    monkeypatch.setitem(sys.modules, "PySide6.QtWebEngineCore", None)  # as the package on PyPI is without [window]

    def typed(*words):
        begun.clear()
        monkeypatch.setattr(sys, "argv", ["workroom-agent", *words])
        return launch.window(), len(begun), capsys.readouterr().err
    assert typed() == (0, 1, "")
    for words in (["--browser", "chrome"], ["--qt-window"]):
        code, opened, said = typed(*words)
        assert (code, opened) == (1, 0) and "Google Chrome, Chromium or Microsoft Edge" in said and '\n  uv tool install "workroom[window]"\n' in said
    browsers["edge"] = None
    assert typed()[:2] == (1, 0)
    monkeypatch.delitem(sys.modules, "PySide6.QtWebEngineCore")
    assert typed() == (0, 1, "")  # it has the window of its own


def test_linux_gets_a_place_in_its_menu(tmp_path, monkeypatch):
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtWidgets import QApplication
    application = QApplication.instance() or QApplication([])  # noqa: F841
    pixmap = QPixmap(64, 64)
    pixmap.fill()
    monkeypatch.setattr(shortcut, "own_image", lambda: None)
    monkeypatch.setattr(shortcut.sys, "executable", "/home/o leh/.local/uv $tools/bin/python")
    monkeypatch.setattr(shortcut.own_files, "start", lambda *_: ["-P", "-m", "sim_gui"])
    [made] = shortcut.make_menu_entry(QIcon(pixmap), tmp_path)
    entry = Path(made)
    assert entry == tmp_path / "applications/workroom-agent.desktop"
    rows = dict(line.split("=", 1) for line in entry.read_text(encoding="utf-8").splitlines() if "=" in line)
    assert rows["Exec"] == r'"/home/o leh/.local/uv \\$tools/bin/python" -P -m sim_gui' and Path(rows["Icon"]).is_file()
    if check := shutil.which("desktop-file-validate"):
        said = subprocess.run([check, str(entry)], capture_output=True, text=True, timeout=30)
        assert said.returncode == 0, said.stdout


def test_words_of_a_command_are_marked_as_a_menu_entry_has_them():
    assert [shortcut.as_entry(word) for word in ("/usr/bin/python3", "a b", "100%", 'say "hi"', "back\\slash")] == \
        ["/usr/bin/python3", '"a b"', "100%%", r'"say \\"hi\\""', r'"back\\\\slash"']


def test_the_module_starts_the_same_app(tmp_path):
    said = subprocess.run([sys.executable, "-m", "sim_gui", "--help"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert said.returncode == 0 and "--project" in said.stdout and "--server" in said.stdout, said.stderr


# The servers that come with the app ------------------------------------------------------------------------------------------
@pytest.fixture
def package(tmp_path, monkeypatch):
    """Such a copy: its servers in sim_gui/beside, its Python in a folder of the user's, and a pip that is played."""
    folder, prefix = tmp_path / "beside", tmp_path / "python"
    for name in server_packages.NAMES:
        (folder / name / "locks").mkdir(parents=True)
        (folder / name / "requirements.txt").write_text(name + ">=1\n")
        (folder / name / "locks" / f"{server_packages.system()}.txt").write_text(name + "==1.5 --hash=sha256:00\n")
    prefix.mkdir()
    asked = []

    def pip(command, **_more):
        asked.append(command)
        there = Path(command[command.index("--target") + 1])
        (there / "half").mkdir()
        refused = "--require-hashes" in command and pip.old or pip.offline
        if not refused:
            for whole in ("whole", "curl_cffi", "bs4", "mcp", "cryptography"):
                (there / whole).mkdir()
        return SimpleNamespace(returncode=int(bool(refused)), kill=lambda: None, communicate=lambda timeout: ("", "WARNING: x\nERROR: No matching distribution\n"))
    pip.old = pip.offline = False
    monkeypatch.setattr(server_packages.subprocess, "Popen", pip)
    monkeypatch.setattr(server_packages.sys, "prefix", str(prefix))
    monkeypatch.setattr(own_files, "installer", lambda *_: "uv")
    return SimpleNamespace(folder=folder, prefix=prefix, pip=pip, asked=asked)


def test_a_checkout_keeps_the_packages_of_its_servers_beside_them():
    assert server_packages.place(ROOT / "mcp-servers/network") == ROOT / "mcp-servers/network/packages" and server_packages.missing() == []


def test_the_packages_of_a_server_come_whole_and_lie_with_the_python(package):
    left = server_packages.missing(package.folder)
    assert left[0] == "network" and set(left) == set(server_packages.names())
    there = server_packages.bring("network", package.folder)
    assert there.parent == package.prefix / "workroom-servers" and (there / "whole").is_dir() and server_packages.place(package.folder / "network") == there
    if os.name != "nt":  # root has put it there, and somebody else runs the app
        assert there.stat().st_mode & 0o777 == 0o755
    assert "network" not in server_packages.missing(package.folder) and len(package.asked) == 1 and "--require-hashes" in package.asked[0]
    # Of another version of the app: new ones, and the old ones go.
    (package.folder / "network/requirements.txt").write_text("network>=2\n")
    assert "network" in server_packages.missing(package.folder)
    newer = server_packages.bring("network", package.folder)
    assert newer != there and not there.exists() and [one.name for one in newer.parent.iterdir()] == [newer.name]


def test_another_python_takes_the_versions_that_fit_it(package):
    package.pip.old = True  # no files of the locked versions for it
    assert (server_packages.bring("browser", package.folder) / "whole").is_dir()
    assert ["--require-hashes" in one for one in package.asked] == [True, False]


def test_what_did_not_come_leaves_nothing_behind_and_says_why(package):
    package.pip.offline = True
    with pytest.raises(OSError, match="No matching distribution"):
        server_packages.bring("network", package.folder)
    assert list((package.prefix / "workroom-servers").iterdir()) == [] and "network" in server_packages.missing(package.folder)


def test_an_app_that_is_closed_meanwhile_leaves_no_pip_at_work(package):
    """The first pip was ended with the app, and the second way was tried after that by a pip that nobody would end."""
    package.pip.offline, closed, held = True, [], []
    kept = server_packages.subprocess.Popen

    def ended(command, **more):
        closed.append(True)
        return kept(command, **more)
    server_packages.subprocess.Popen = ended
    with pytest.raises(OSError, match="not waited for"):
        server_packages.bring("network", package.folder, held, lambda: bool(closed))
    home = package.prefix / "workroom-servers"
    assert len(package.asked) == 1 and list(home.iterdir()) == []
    server_packages.subprocess.Popen, package.pip.offline = kept, False
    for name, age in ((".network-old", 7200), (".browser-now", 5)):  # one of a computer that lost its power, one of another app at work
        (home / name).mkdir()
        os.utime(home / name, (time.time() - age,) * 2)
    server_packages.bring("network", package.folder)
    assert sorted(one.name for one in home.iterdir() if one.name.startswith(".")) == [".browser-now"]


def test_a_python_of_the_system_is_left_alone(package, tmp_path, monkeypatch):
    monkeypatch.setattr(server_packages, "writable", lambda home: home.is_relative_to(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "cache/workroom-servers").mkdir(parents=True)
    assert server_packages.bring("network", package.folder).is_relative_to(tmp_path / "cache")


@pytest.fixture
def asked_for(tmp_path, monkeypatch):
    """The folder of a server that asks for one package, made here, and the pip of this very Python. Nothing is asked of the network."""
    pytest.importorskip("pip")
    (tmp_path / "links").mkdir()
    about = "something-1.0.dist-info"
    with zipfile.ZipFile(tmp_path / "links/something-1.0-py3-none-any.whl", "w") as wheel:
        for name, text in (("something.py", ""), (f"{about}/METADATA", "Metadata-Version: 2.1\nName: something\nVersion: 1.0\n"), (f"{about}/RECORD", f"something.py,,\n{about}/RECORD,,\n"),
                           (f"{about}/WHEEL", "Wheel-Version: 1.0\nGenerator: this test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")):
            wheel.writestr(name, text)
    (tmp_path / "servers/network/locks").mkdir(parents=True)
    (tmp_path / "servers/network/requirements.txt").write_text("something>=1\n")
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(tmp_path / "links"))
    monkeypatch.setattr(server_packages, "homes", lambda: [tmp_path / "home"])
    return tmp_path / "servers"


def test_a_file_of_the_project_is_not_taken_for_pip(asked_for, tmp_path, monkeypatch):
    """workroom-agent is typed in the folder of a project, and that may be somebody else's."""
    (tmp_path / "project").mkdir()
    (tmp_path / "project/pip.py").write_text("raise SystemExit('A file of the project was run')\n")
    monkeypatch.chdir(tmp_path / "project")
    assert (server_packages.bring("network", asked_for) / "something.py").is_file()


def test_what_somebody_has_told_their_own_pip_does_not_stop_it(asked_for, monkeypatch):
    monkeypatch.setenv("PIP_USER", "1")  # user = true in their pip.conf
    assert (server_packages.bring("network", asked_for) / "something.py").is_file()


def test_another_file_than_the_lock_names_is_not_taken_the_second_way(asked_for, tmp_path):
    (asked_for / "network/locks" / f"{server_packages.system()}.txt").write_text(f"something==1.0 --hash=sha256:{'0' * 64}\n")
    with pytest.raises(OSError, match="DO NOT MATCH THE HASHES"):
        server_packages.bring("network", asked_for)
    assert list((tmp_path / "home").iterdir()) == []


# ... while the app is at work ------------------------------------------------------------------------------------------------
@pytest.fixture
def app(package, tmp_path, monkeypatch):
    """The app on such a copy, with its real servers in it."""
    import shutil
    from sim_gui.services import machine_pilot, mcp
    from test_console_stats_voice import bridge_with_chat
    for name in server_packages.NAMES:
        shutil.copytree(ROOT / "mcp-servers" / name, package.folder / name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("packages", "requirements.txt", "__pycache__"))
    monkeypatch.setattr(own_files, "beside", lambda name, *_: package.folder)
    for function in (bundled_servers.bundled_servers, mcp.is_own, mcp.is_network, mcp.bundled_names, mcp.switched_off, mcp.way_out):
        kept = function.__defaults__
        monkeypatch.setattr(function, "__defaults__", tuple(package.folder if one == mcp.BUNDLED else one for one in kept))
    monkeypatch.setattr(machine_pilot, "FOLDER", package.folder / "machine-pilot")
    _app, bridge, _session = bridge_with_chat(tmp_path)
    news = []
    bridge.changed.connect(lambda raw: news.append(json.loads(raw)))
    yield SimpleNamespace(bridge=bridge, package=package, qt=_app, news=lambda: [row["payload"] for row in news if row["type"] == "own_servers"])
    bridge.close()


def until(app, check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not check():
        app.qt.processEvents()
        time.sleep(.01)
    return check()


def rows(bridge):
    return {row["name"]: row["coming"] for row in bridge.catalog()["mcp"]}


def test_a_terminal_brings_in_the_internet_and_a_window_the_rest(app):
    bridge, own = app.bridge, app.bridge.own_servers
    assert bridge.setup_server("network") == {"available": True, "enabled": True}  # the first start offers it, though it is only on its way
    before = bridge.place_options({}, bridge.store.create(str(app.package.prefix), {}))["own_servers"]
    assert before == [] and rows(bridge)["network"] is True and rows(bridge)["browser"] is False
    own.begin()
    assert until(app, lambda: "network" in bundled_servers.bundled_servers()) and until(app, lambda: app.news() and app.news()[-1]["coming"] == [])
    assert server_packages.missing()[0] == "browser" and rows(bridge)["network"] is False
    # An engine that began without it makes way for one that has it.
    assert bridge.place_options({}, bridge.store.create(str(app.package.prefix), {}))["own_servers"] == ["network"]
    # A terminal comes in by the same request as the page, and needs no more than that.
    bridge.serve(bridge.join(lambda *_: None), json.dumps({"id": 1, "method": "bootstrap", "args": {"incremental": True}}))
    assert not until(app, lambda: sum("--target" in command for command in app.package.asked) > 1, 0.5) and own.due() == []
    # The browser is switched on in the list of the terminal.
    bridge.update_configuration({"use_mcp": True, "mcp_enabled": ["network", "browser"]})
    assert until(app, lambda: "browser" in bundled_servers.bundled_servers()) and "machine-pilot" in server_packages.missing()
    bridge.request(json.dumps({"id": "1", "method": "bootstrap", "args": {}}))
    assert until(app, lambda: server_packages.missing() == []) and until(app, lambda: app.news()[-1] == {"coming": [], "trouble": ""})


def test_a_container_is_brought_nothing_that_cannot_work_there(app, monkeypatch):
    """It has no screen, and no browser unless somebody has put one in."""
    bridge, found = app.bridge, []
    monkeypatch.setenv("WORKROOM_CONTAINER", "1")
    monkeypatch.setattr("sim_gui.services.browsers.find_browser", lambda *_: found[0] if found else None)
    bridge.update_configuration({"use_mcp": True, "mcp_enabled": ["browser", "desktop-pilot"]})  # settings of another computer
    bridge.request(json.dumps({"id": "1", "method": "bootstrap", "args": {}}))
    assert until(app, lambda: app.news() and app.news()[-1] == {"coming": [], "trouble": ""} and "machine-pilot" not in server_packages.missing())
    assert set(server_packages.missing()) == {"browser", "desktop-pilot"} & set(server_packages.names())
    assert rows(bridge) == {"network": False} and bridge.setup_server("browser")["available"] is False
    found.append("/usr/bin/chromium")
    assert rows(bridge) == {"network": False, "browser": True} and bridge.setup_server("browser")["available"] is True
    bridge.own_servers.begin()
    assert until(app, lambda: "browser" in bundled_servers.bundled_servers()) and "browser" not in server_packages.missing()


def test_a_server_that_did_not_come_says_why_and_is_asked_for_again(app):
    app.package.pip.offline = True
    app.bridge.own_servers.begin()
    assert until(app, lambda: app.news() and app.news()[-1]["trouble"])
    assert app.news()[-1] == {"coming": ["network"], "trouble": "ERROR: No matching distribution"}
    assert app.bridge.devices.view()["coming_trouble"] == app.news()[-1]["trouble"]
    app.package.pip.offline = False
    app.bridge.request(json.dumps({"id": "2", "method": "own_servers_again", "args": {}}))
    assert until(app, lambda: app.news()[-1] == {"coming": [], "trouble": ""}) and "network" in bundled_servers.bundled_servers()
