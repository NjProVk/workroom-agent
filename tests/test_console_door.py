"""A terminal finds the app by its data folder: the one at work, or one that is started without a window. It is this user's alone; it goes
on when a terminal is cut off, gives a window to whoever opens the app meanwhile, and leaves by itself once nobody needs it."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

from PySide6.QtCore import QCoreApplication, QStandardPaths, QTimer
from PySide6.QtWidgets import QApplication
import pytest

from sim_gui.console import link, place
from sim_gui.console.chats import Chats
from sim_gui.console_door import Door, Stays
from test_qt_bridge import bridge_with_chat, spin_until

ROOT = Path(__file__).resolve().parents[1]


class Console:
    """The console's end of the line, with the app in this very process: its answers come while Qt's events are let through."""
    def __init__(self, app, folder):
        self.app, self.chats, self.news, self.gone = app, Chats(), [], False
        found = []
        spin_until(app, lambda: found or found.append(link.connect(folder)) or found[0] is None and found.clear() or found, timeout=10)
        self.link = link.Link(found[0])

    def take(self):
        self.app.processEvents()
        while not self.link.inbox.empty():
            kind, value = self.link.inbox.get()
            if kind == "answer":
                self.link.answered(value)
            elif kind == "gone":
                self.gone = True
            else:
                self.news.append(value)
                assert self.chats.take(value) != "lost"

    def until(self, there, timeout=10):
        spin_until(self.app, lambda: (self.take(), there())[1], timeout)

    def ask(self, method, **args):
        got = []
        self.link.ask(method, lambda result, refused: got.append((result, refused)), **args)
        self.until(lambda: got)
        if got[0][1]:
            raise got[0][1]
        return got[0][0]


@pytest.fixture
def desk(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    door = Door(bridge, tmp_path / "data")
    yield app, bridge, session, door
    door.close()
    bridge.close()


# The place ------------------------------------------------------------------------------------------------------------
def test_the_console_looks_where_the_app_keeps_its_data(monkeypatch):
    monkeypatch.delenv("WORKROOM_TRIAL")
    monkeypatch.delenv(place.VARIABLE, raising=False)
    code = ("from PySide6.QtCore import QCoreApplication, QStandardPaths; QCoreApplication.setOrganizationName('AgentSim'); "
            "QCoreApplication.setApplicationName('Agent Sim'); print(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))")
    asked = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout.strip()
    assert Path(asked) == place.data_folder()
    monkeypatch.setenv(place.VARIABLE, str(ROOT))
    assert place.data_folder() == ROOT and place.data_folder(ROOT / "tests") == ROOT / "tests"


def test_a_trial_cannot_forget_its_own_folder(monkeypatch):
    """Every test and every trial start: without a folder of their own they would be at work in the user's chats."""
    monkeypatch.delenv(place.VARIABLE, raising=False)
    with pytest.raises(RuntimeError):
        place.data_folder()
    done = subprocess.run([sys.executable, str(ROOT / "main.py"), "--for-console"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and place.VARIABLE in done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows names its pipes apart from the files")
def test_a_long_path_has_its_socket_elsewhere(tmp_path):
    short, long = tmp_path / "a", tmp_path / ("b" * 120)
    usual = os.path.realpath("/home/oleh/.local/share/AgentSim/Agent Sim")  # /home itself leads elsewhere on macOS
    assert place.doors(Path(usual))[0] == usual + "/console.sock"
    assert all(len(os.fsencode(one)) <= 100 for one in place.doors(short) + place.doors(long)) and len(place.doors(long)) == 1
    assert place.doors(long) != place.doors(tmp_path / ("c" * 120))


@pytest.mark.skipif(os.name == "nt", reason="The pipe's owner is asked there instead")
def test_nobody_elses_socket_is_spoken_to(tmp_path, monkeypatch, request):
    import socket
    import tempfile
    short = tempfile.TemporaryDirectory(dir="/tmp", prefix="wr-")  # as the corner itself: a folder of the checks is too deep for a socket on macOS
    request.addfinalizer(short.cleanup)
    corner = Path(short.name) / "corner"
    corner.mkdir(mode=0o777)
    corner.chmod(0o777)
    monkeypatch.setattr(place, "own_corner", lambda: corner)
    folder = tmp_path / ("d" * 120)
    folder.mkdir()
    trap = socket.socket(socket.AF_UNIX)
    trap.bind(place.doors(folder)[0])
    trap.listen()
    assert link.connect(folder) is None  # anybody may write in that corner
    corner.chmod(0o700)
    os.chmod(place.doors(folder)[0], 0o600)
    assert link.connect(folder)
    trap.close()


# The line -------------------------------------------------------------------------------------------------------------
def test_questions_and_news_go_over_the_line(desk, tmp_path):
    app, bridge, session, door = desk
    console, other = Console(app, tmp_path / "data"), Console(app, tmp_path / "data")
    for one in (console, other):
        assert [row["id"] for row in one.ask("bootstrap", incremental=True)["sessions"]] == [session["id"]]
        one.chats.show(one.ask("get_session", id=session["id"]))
    assert len(door.lines) == 2
    session["status"] = "running"
    for piece in range(60):
        bridge.receive(session["id"], {"type": "content", "payload": f"слово {piece} \U0001f7e1 "})
        if not piece % 7:
            bridge.publish_dirty()
    bridge.publish_dirty()
    for one in (console, other):
        one.until(lambda: one.chats.open["messages"][-1].get("blocks", [{}])[-1].get("text") == session["messages"][-1]["blocks"][-1]["text"])
    with pytest.raises(link.Refused) as refused:
        console.ask("choose_project")
    assert refused.value.told["key"] == "pathWanted"
    long = "длинное сообщение " * 14_000  # many pieces of the pipe in one line
    assert console.ask("save_draft", id=session["id"], text=long[:250_000]) is True and bridge.store.drafts()[session["id"]]["text"] == long[:250_000]


def test_a_line_that_breaks_stops_nothing(desk, tmp_path):
    app, bridge, session, door = desk
    console = Console(app, tmp_path / "data")
    console.ask("get_session", id=session["id"])
    session["status"] = "running"
    console.link.line.close()
    spin_until(app, lambda: not door.lines, timeout=10)
    assert len(bridge.viewers) == 1 and session["status"] == "running" and bridge.at_work()
    bridge.receive(session["id"], {"type": "content", "payload": "It goes on."})
    again = Console(app, tmp_path / "data")
    assert again.ask("get_session", id=session["id"])["messages"][-1]["blocks"][-1]["text"] == "It goes on."


def test_what_is_no_request_is_answered_and_the_line_holds(desk, tmp_path):
    app, _bridge, session, _door = desk
    console = Console(app, tmp_path / "data")
    for raw in (b"nonsense\n", b"\xff\xfe\n", b"[]\n", b"{}\n", b'{"id": 5}\n'):
        console.link.outbox.put(raw)
    assert console.ask("get_session", id=session["id"])["id"] == session["id"]


def test_the_consoles_hear_that_the_app_goes(desk, tmp_path):
    app, _bridge, _session, door = desk
    console = Console(app, tmp_path / "data")
    console.ask("active_sessions")
    door.close("moved")
    console.until(lambda: console.gone)
    assert console.news[-1] == {"type": "app_gone", "payload": "moved"}


def test_an_app_nobody_needs_goes_by_itself(desk, tmp_path):
    app, _bridge, session, door = desk
    left, window = [], [True]
    stays = Stays(door, lambda: window[0], lambda: left.append(1), alone=0)
    stays.timer.setInterval(20)

    def goes(seconds=0.4):
        until = time.monotonic() + seconds
        while time.monotonic() < until and not left:
            app.processEvents()
            time.sleep(0.01)
        return bool(left)
    assert not goes()  # the window is open
    console = Console(app, tmp_path / "data")
    window[0] = False
    assert not goes()  # a console is there
    session["status"] = "running"
    console.link.line.close()
    spin_until(app, lambda: not door.lines, timeout=10)
    assert not goes()  # a chat works, and its console may come back
    session["status"] = "idle"
    assert goes()


def test_an_app_whose_update_is_typed_next_does_not_linger(desk, monkeypatch):
    """uv, pipx and pip cannot replace files that are in use on Windows: `workroom check` names their command, and leaves the app behind it."""
    _app, bridge, _session, door = desk
    left = []
    monkeypatch.setattr("sim_gui.console_door.ON_ITS_WAY_OUT", 0)
    stays = Stays(door, lambda: False, lambda: left.append(1))
    for found, goes in (({"available": False, "command": "uv tool upgrade workroom"}, []), ({"available": True, "command": ""}, []), ({"available": True, "command": "uv tool upgrade workroom"}, [1])):
        bridge.update_checked(found)
        stays.look()
        assert left == goes


def test_the_model_is_asked_by_the_app_unless_it_is_busy(desk, tmp_path, monkeypatch):
    from sim_gui.services import model_check
    app, bridge, session, _door = desk
    asked = []
    assert Console(app, tmp_path / "data").ask("model_check")["why"] == "consoleNoModel"
    # The rule for OpenRouter's companies goes with the question to the saved server; an address just typed has none.
    monkeypatch.setattr(model_check, "check", lambda host, key, model, provider, routing: asked.append((host, key, model, provider, routing.get("openrouter_zdr"))) or {"ok": True})
    bridge.settings.save({"ollama_host": "http://127.0.0.1:8080/v1", "model": "qwen3-coder", "api_provider": "llamacpp", "openrouter_zdr": True})
    console = Console(app, tmp_path / "data")
    assert console.ask("model_check")["ok"] and asked == [("http://127.0.0.1:8080/v1", "", "qwen3-coder", "llamacpp", True)]
    assert console.ask("model_check", url="https://api.example.com/v1", key="sk-1", model="m")["ok"] and asked[-1] == ("https://api.example.com/v1", "sk-1", "m", "auto", None)
    session["status"] = "running"
    bridge.process_options[session["id"]] = {"ollama_host": "http://127.0.0.1:8080/v1"}
    assert console.ask("model_check") == {"host": "http://127.0.0.1:8080/v1", "model": "qwen3-coder", "saved_key": False, "ok": True, "busy": True, "local": True} and len(asked) == 2
    session["status"] = "idle"


def test_an_app_steps_aside_only_when_nobody_misses_it(desk, tmp_path, monkeypatch):
    app, bridge, session, door = desk
    left = []
    monkeypatch.setattr(bridge, "quit_app", lambda: left.append(1), raising=False)
    console = Console(app, tmp_path / "data")
    assert console.ask("step_aside") is False  # it has a window
    monkeypatch.setattr(bridge, "has_window", lambda: False)
    session["status"] = "running"
    assert console.ask("step_aside") is False
    session["status"] = "idle"
    other = Console(app, tmp_path / "data")
    assert console.ask("step_aside") is False
    other.link.close()
    spin_until(app, lambda: len(door.lines) == 1, timeout=10)
    assert console.ask("step_aside") is True
    console.until(lambda: console.gone)
    assert console.news[-1] == {"type": "app_gone", "payload": "moved"} and left == [1]


# The app is replaced by a newer one --------------------------------------------------------------------------------------
class Played:
    """A whole console, on a thread of its own, over a real line to the app in this process: its terminal is played."""
    def __init__(self, folder, make=None, **about):
        import threading

        from a_desk import Terminal
        from sim_gui.console.talk import Talk
        from sim_gui.console.words import Words
        self.terminal, self.code = Terminal(90, 30), None
        self.talk = (make or Talk)(self.terminal, Words("ru"), str(folder.parent), folder, **about)
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        self.code = self.talk.run()

    def press(self, signs):
        self.terminal.inbox.put(("keys", (signs, time.time())))

    def over(self):
        return not self.thread.is_alive()


@pytest.fixture
def installer(desk, monkeypatch):
    """The app is about to update itself: what it downloads is played, and so is what it starts and that it goes."""
    from sim_gui import bridge as bridge_module
    app, bridge, _session, door = desk
    bridge.settings.save({"setup_done": True})
    started, left = [], []
    monkeypatch.setattr(bridge, "update_release", {"tag": "v9"}, raising=False)
    monkeypatch.setattr(bridge_module.app_updates, "installer_for", lambda release: {"name": "setup.exe"})
    monkeypatch.setattr(bridge_module.app_updates, "download", lambda asset, folder: folder / "setup.exe")
    monkeypatch.setattr(bridge_module.QProcess, "startDetached", staticmethod(lambda path, words: started.append((path, len(door.lines))) or (True, os.getpid())))
    monkeypatch.setattr(bridge, "quit_app", lambda: left.append(len(door.lines)), raising=False)
    return started, left


def test_the_consoles_end_before_the_app_goes_to_be_replaced(desk, installer, tmp_path):
    """Their programs hold the files that are to be replaced, and Enter would bring the old app back in the middle of it."""
    app, bridge, session, _door = desk
    started, left = installer
    console, window = Played(tmp_path / "data", chat=session["id"]), Console(app, tmp_path / "data")
    spin_until(app, lambda: console.talk.known and console.talk.chats.open, timeout=20)
    console.press("не дописано")
    spin_until(app, lambda: console.talk.field.text == "не дописано", timeout=20)
    window.link.ask("update_install", lambda *_: None)
    window.until(lambda: {"type": "app_gone", "payload": "update"} in window.news)
    assert started == [(str(tmp_path / "data" / "updates" / "setup.exe"), 2)]
    window.link.close()
    spin_until(app, lambda: left, timeout=20)
    assert left == [0] and console.over() and console.code == 0  # it had left by then
    assert any("The app is being updated. When it is done, type workroom continue" in line for line in console.terminal.glass.seen())
    assert console.terminal.glass.modes["?25"] and bridge.store.drafts()[session["id"]]["text"] == "не дописано"
    # Until the installer has ended nothing brings the old app back.
    assert place.updating(tmp_path / "data")
    with pytest.raises(link.NoApp) as none:
        link.reach(tmp_path / "data")
    assert none.value.why == "update"


def test_a_task_of_a_script_ends_with_the_app(desk, installer, tmp_path, monkeypatch):
    import io

    from sim_gui.console import run
    from sim_gui.engine.process import AgentProcess
    app, bridge, _session, _door = desk
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    said = io.StringIO()

    class Task(run.Run):
        def __init__(self, terminal, *given, **about):
            super().__init__(run_terminal(terminal.inbox, said), *given, text="Почини", **about)
    task = Played(tmp_path / "data", make=Task)
    spin_until(app, lambda: task.talk.chats.open, timeout=20)
    bridge.install_update("0")
    spin_until(app, lambda: installer[1] and task.over(), timeout=20)
    assert task.code == run.FAILED and "The app is being updated. When it is done, type workroom continue" in said.getvalue()


def run_terminal(inbox, out):
    from sim_gui.console.paper import Nobody
    return Nobody(inbox, out)


def test_an_installer_that_does_not_start_leaves_all_as_it_is(desk, installer, tmp_path, monkeypatch):
    from sim_gui import bridge as bridge_module
    app, _bridge, _session, door = desk
    _started, left = installer
    monkeypatch.setattr(bridge_module.QProcess, "startDetached", staticmethod(lambda path, words: (False, -1)))
    console = Console(app, tmp_path / "data")
    with pytest.raises(link.Refused):
        console.ask("update_install")
    assert len(door.lines) == 1 and left == [] and not place.updating(tmp_path / "data")
    assert console.ask("active_sessions") is not None


def test_an_installer_that_has_ended_holds_nobody_up(tmp_path):
    folder = tmp_path / "data"
    assert not place.updating(folder)
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    place.is_being_updated(folder, gone.pid)
    assert not place.updating(folder)
    place.is_being_updated(folder, os.getpid())
    assert place.updating(folder)


# The window over it ---------------------------------------------------------------------------------------------------
@pytest.fixture
def host(tmp_path, monkeypatch):
    """run_for_consoles in this process; the browser is never started."""
    from sim_gui import console_host, web_host
    from sim_gui.app import FRONTEND, app_icon
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    app = QApplication.instance() or QApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path), "setup_done": True, "tray_enabled": False})
    kept, launched = {}, []

    def start():
        kept["bridge"] = Bridge(settings)
        return kept["bridge"]

    def opened(self, executable, extra=()):
        launched.append(executable)
        self.browser = type("Browser", (), {"poll": lambda _self: None, "pid": 1, "terminate": lambda _self: None})()
    monkeypatch.setattr(web_host.WebHost, "launch", opened)
    monkeypatch.setattr(web_host, "focus_window", lambda *_args: False)

    def go(steps, browser="chrome", blind=False, alone=0.3):
        """steps(bridge): a generator; what it yields is waited for."""
        monkeypatch.setattr(web_host, "blind", lambda: blind)
        failures, run = [], []
        timer = QTimer()

        def on():
            try:
                run or run.append(steps(kept["bridge"]))
                if not hasattr(on, "wanted") or on.wanted():
                    on.wanted = next(run[0])
                    on.since = time.monotonic()
                assert time.monotonic() - on.since < 15, "waited in vain"
            except StopIteration:
                timer.stop()
            except BaseException as error:
                failures.append(error)
                timer.stop()
                app.quit()
        timer.timeout.connect(on)
        timer.start(10)
        QTimer.singleShot(40_000, app.quit)
        code = console_host.run_for_consoles(settings, start, FRONTEND, app_icon, lambda: browser, alone=alone)
        if failures:
            raise failures[0]
        return code, launched, settings
    return go


def asks_for_a_window(folder, told):
    """A second start of the app, in a process of its own."""
    code = ("import sys; from pathlib import Path; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
            f"sys.path.insert(0, {str(ROOT)!r}); from sim_gui.one_app import ask_running_instance; print(ask_running_instance(Path({str(folder)!r})))")
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={**os.environ, "DISPLAY": ":7"})

    def ended(wait=None):
        if wait:
            child.wait(wait)
        if child.poll() is None:
            return False
        told.append(child.stdout.read().strip())
        return True
    return ended


def test_a_window_opens_over_the_chats_of_the_terminal(host, tmp_path):
    told = []

    def steps(bridge):
        app = QCoreApplication.instance()
        first = link.connect(tmp_path / "data")
        yield lambda: len(bridge.viewers) == 2
        yield asks_for_a_window(tmp_path / "data", told)
        assert told == ["True"] and bridge.page_connected() is False and bridge.sessions == {}
        first.close()
        yield lambda: len(bridge.viewers) == 1
        app.processEvents()
    code, launched, _settings = host(steps)
    assert code == 0 and launched == ["chrome"]  # the window never came, nobody else was there: the app has left


@pytest.mark.parametrize("browser,blind", [("chrome", True), (None, False)])
def test_an_app_that_can_open_no_window_leaves_its_place(host, tmp_path, browser, blind):
    """Started from an SSH line it has no screen; then somebody opens the app at that computer."""
    told, heard = [], []

    def steps(_bridge):
        console = link.Link(link.connect(tmp_path / "data"))
        console.ask("active_sessions", lambda result, _refused: heard.append(result))
        yield lambda: not console.inbox.empty()
        steps.console, steps.asked = console, asks_for_a_window(tmp_path / "data", told)
        yield lambda: False
    assert host(steps, browser, blind)[:2] == (0, [])
    assert steps.asked(20) and told == ["take"]
    rows = []
    while not rows or rows[-1][0] != "gone":
        rows.append(steps.console.inbox.get(timeout=10))
    assert ("news", {"type": "app_gone", "payload": "moved"}) in rows  # the console goes over to the one that takes its place


def test_a_window_over_an_agent_at_work_opens_on_the_screen_of_who_asks(host, tmp_path):
    told = []

    def steps(bridge):
        chat = bridge.store.create(str(tmp_path), {})
        chat.update(title="At work", status="running")
        bridge.sessions[chat["id"]] = chat
        yield asks_for_a_window(tmp_path / "data", told)
        chat["status"] = "idle"
    code, launched, _settings = host(steps, blind=True)
    assert told == ["True"] and launched == ["chrome"] and code == 0


def test_a_busy_app_without_a_browser_says_so(host, tmp_path):
    told = []

    def steps(bridge):
        chat = bridge.store.create(str(tmp_path), {})
        chat.update(title="At work", status="running")
        bridge.sessions[chat["id"]] = chat
        yield asks_for_a_window(tmp_path / "data", told)
        assert chat["status"] == "running"
        chat["status"] = "idle"
    assert host(steps, browser=None)[:2] == (0, []) and told == ["busy"]


# How it is started ----------------------------------------------------------------------------------------------------
@pytest.fixture
def started(monkeypatch, tmp_path):
    """What begin() would run, and where."""
    ran = []
    monkeypatch.setattr(link.subprocess, "Popen", lambda command, **about: ran.append((command, about)))
    for name in ("APPIMAGE", "APPDIR"):
        monkeypatch.delenv(name, raising=False)

    def begin(**environment):
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        link.begin(tmp_path / "data")
        return ran[-1]
    return begin


def test_the_app_is_started_by_the_same_python_and_as_the_console_was(started, monkeypatch, tmp_path):
    after = [str(ROOT / "main.py"), "--for-console", "--data-dir", str(tmp_path / "data")]
    command, _about = started()
    assert Path(command[0]).stem.lower().startswith("python") and command[1:] == after

    class Flags:
        ignore_environment, no_user_site = 1, 1
    monkeypatch.setattr(link.sys, "flags", Flags)  # python -E -s main.py: a build that keeps to its own packages
    assert started()[0][1:] == ["-E", "-s", *after]


def test_an_image_starts_itself_for_its_disk_goes_with_the_console(started, tmp_path):
    image = tmp_path / "Workroom Agent.AppImage"
    image.write_bytes(b"")
    command, about = started(APPIMAGE=str(image), APPDIR=str(ROOT.parent))
    assert command == [str(image), "--for-console", "--data-dir", str(tmp_path / "data")]
    assert not Path(about["cwd"]).is_relative_to(ROOT)  # else the disk could not go


def test_an_image_of_another_program_is_not_started(started, tmp_path):
    """An editor that is an AppImage leaves its variables to the terminal it has inside."""
    image = tmp_path / "Editor.AppImage"
    image.write_bytes(b"")
    assert started(APPIMAGE=str(image), APPDIR=str(tmp_path / "mount"))[0][-4:-3] == [str(ROOT / "main.py")]


def test_where_qt_has_no_packages_the_simple_console_is_named(tmp_path, monkeypatch, capsys):
    from sim_gui.console import main
    monkeypatch.setattr(link.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(link, "begin", lambda *_: pytest.fail("the app cannot start here"))
    with pytest.raises(link.NoApp) as failed:
        link.reach(tmp_path / "data")
    assert failed.value.why == "qt"
    monkeypatch.setenv(place.VARIABLE, str(tmp_path / "data"))
    monkeypatch.setattr("sim_gui.console.tty.person", lambda piped: False)
    monkeypatch.setattr("sim_gui.console.tty.signals", lambda inbox: None)
    assert main.main(["run", "почини"]) == 1
    told = capsys.readouterr().err
    from sim_gui.launch import own
    assert "Qt" in told and own("--cli") in told
    assert "Traceback" not in told and "ModuleNotFound" not in told


# A real start ---------------------------------------------------------------------------------------------------------
def end(folder):
    """The app of this folder, started by the check, and all it has started."""
    import psutil
    app = psutil.Process(int((folder / "desktop.lock").read_text(encoding="utf-8").splitlines()[0]))
    for one in [*app.children(recursive=True), app]:
        try:
            one.kill()
        except psutil.NoSuchProcess:
            pass  # it has ended by itself
    psutil.wait_procs([app], timeout=10)


def test_a_console_starts_the_app_and_the_next_one_finds_it(tmp_path):
    folder, starts = tmp_path / "data", []
    folder.mkdir()
    (folder / "settings.json").write_text(json.dumps({"default_project": str(tmp_path), "engine_ready": False}), encoding="utf-8")
    first = link.Link(link.reach(folder, lambda: starts.append(1)))
    second = link.Link(link.reach(folder, lambda: starts.append(2)))
    assert starts == [1]
    try:
        assert first.wait("bootstrap", incremental=True)["version"] and second.wait("active_sessions") == 0
        assert (folder / "desktop.lock").is_file()
        # What it prints from here on is in the app's own log; the console read there only why it would not start.
        assert (folder / "terminal-start.log").read_text(encoding="utf-8") == ""
        with pytest.raises(link.Refused):
            first.wait("get_session", id="nothing")
    finally:
        end(folder)
    assert [kind for kind, _value in iter(lambda: first.inbox.get(timeout=10), ("gone", None))] == []


@pytest.mark.skipif(os.name == "nt", reason="Windows ends a program without a word to it")
def test_told_to_end_by_the_system_it_ends_as_by_its_own_menu(tmp_path):
    """A service is stopped, the computer goes off: what the agents have written is saved first, and a console hears why its line breaks."""
    import signal
    folder = tmp_path / "data"
    one = link.Link(link.reach(folder))
    try:
        one.wait("bootstrap", incremental=True)
        os.kill(int((folder / "desktop.lock").read_text(encoding="utf-8").splitlines()[0]), signal.SIGTERM)
        assert [value for _kind, value in iter(lambda: one.inbox.get(timeout=20), ("gone", None))][-1] == {"type": "app_gone", "payload": "closed"}
    finally:
        end(folder)


def test_a_start_that_fails_says_why(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "settings.json").write_text("{ not json", encoding="utf-8")
    with pytest.raises(link.NoApp) as failed:
        link.reach(folder)
    assert failed.value.why == "start" and "settings.json" in failed.value.words and "Traceback" not in failed.value.words


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Only there is the screen named by a variable")
@pytest.mark.parametrize("names", [{"DISPLAY": ":97"}, {"DISPLAY": "localhost:10.0", "SSH_CONNECTION": "10.0.0.2 50000 10.0.0.1 22"}, {}])
def test_a_screen_that_is_not_there_is_done_without(tmp_path, monkeypatch, names):
    """The one of an old session in tmux, or the one an SSH line has brought: the app would end with it."""
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "SSH_CONNECTION", "SSH_TTY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in names.items():
        monkeypatch.setenv(name, value)
    folder = tmp_path / "data"
    line = link.Link(link.reach(folder))
    try:
        assert line.wait("active_sessions") == 0
    finally:
        end(folder)
