"""A chat that is written in a terminal works in the environment of that terminal: its PATH with the venv that is on there, its variables. They
are nobody else's: not another terminal's, not the window's, and they are kept in no file."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

from agent_sim.core import child_env
from sim_gui.console import link, surroundings
from sim_gui.console.chats import Chats
from test_console_door import end
from test_qt_bridge import FakeProcess, bridge_with_chat


# What is sent, and what an engine makes of it ----------------------------------------------------------------------------------
def test_an_engine_has_the_terminals_environment_and_the_apps_own_words(monkeypatch):
    kept = dict(os.environ)
    try:
        for name, value in {"SHOP": "app", "ONLY_THE_APP": "1", "AGENT_SIM_MODEL": "m", "WORKROOM_DATA_DIR": "/data", "PYTHONIOENCODING": "utf-8", "QT_QPA_PLATFORM": "offscreen"}.items():
            os.environ[name] = value
        given = {"SHOP": "one", "PATH": os.pathsep.join(["/venv/bin", kept["PATH"]]), "VIRTUAL_ENV": "/venv", "AGENT_SIM_MODEL": "other", "WORKROOM_DATA_DIR": "/elsewhere", "PYTHONIOENCODING": "latin-1", "QT_QPA_PLATFORM": "xcb"}
        child_env.as_in_a_terminal(given)
        assert os.environ["SHOP"] == "one" and os.environ["PATH"].startswith("/venv/bin") and os.environ["VIRTUAL_ENV"] == "/venv" and "ONLY_THE_APP" not in os.environ
        assert (os.environ["AGENT_SIM_MODEL"], os.environ["WORKROOM_DATA_DIR"], os.environ["PYTHONIOENCODING"], os.environ["QT_QPA_PLATFORM"]) == ("m", "/data", "utf-8", "offscreen")
        if os.name == "nt":
            assert os.environ["SYSTEMROOT"] == kept["SYSTEMROOT"]  # without it no program starts
    finally:
        os.environ.clear()
        os.environ.update(kept)


def test_a_venv_of_the_terminal_does_not_come_to_the_app(tmp_path):
    bin_of = "Scripts" if os.name == "nt" else "bin"
    venv, conda, other = tmp_path / "venv", tmp_path / "conda", tmp_path / "tools"
    path = os.pathsep.join(map(str, [venv / bin_of, conda / bin_of, conda, other, venv.with_name("venv-tools")]))
    now = {"PATH": path, "VIRTUAL_ENV": str(venv), "VIRTUAL_ENV_PROMPT": "(venv)", "CONDA_PREFIX": str(conda), "CONDA_DEFAULT_ENV": "base", "PYTHONHOME": "/x", "PYTHONPATH": "/y", "HOME": "/home/o", "LANG": "uk_UA.UTF-8"}
    assert surroundings.without_a_venv(now) == {"PATH": os.pathsep.join(map(str, [other, venv.with_name("venv-tools")])), "HOME": "/home/o", "LANG": "uk_UA.UTF-8"}


def test_the_app_started_from_a_terminal_has_the_environment_of_a_login(monkeypatch, tmp_path):
    """What was set in the terminal since is this terminal's alone; where the app is, its screen and the way to the network come along."""
    monkeypatch.setenv("SHOP", "one")
    monkeypatch.setenv("DATABASE_URL", "postgres://shop:sekret@db/shop")
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path))
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine"))
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path / "bin"), os.environ["PATH"]]))
    given = {name.upper(): value for name, value in surroundings.for_the_app().items()}
    assert given["AGENT_SIM_HOME"] == str(tmp_path / "engine") and given["HTTPS_PROXY"] == "http://proxy:3128" and "VIRTUAL_ENV" not in given and given["PATH"]
    assert "SHOP" not in given and "DATABASE_URL" not in given
    if sys.platform != "darwin":
        assert str(tmp_path / "bin") not in given["PATH"]


def test_macos_does_not_tell_what_a_shell_was_started_with():
    """What a login gives there is known by name. The folders of PATH stay the terminal's: Homebrew's is put there by the shell itself."""
    now = {"HOME": "/Users/o", "USER": "o", "SHELL": "/bin/zsh", "PATH": "/opt/homebrew/bin:/usr/bin", "SHOP": "one", "OPENAI_API_KEY": "sekret", "HOMEBREW_PREFIX": "/opt/homebrew"}
    assert surroundings.of_the_login(now, "darwin") == {name: now[name] for name in ("HOME", "USER", "SHELL", "PATH")}


def test_a_trial_run_keeps_out_of_the_home_of_whoever_runs_it(monkeypatch, tmp_path, engine_data_in_tmp):
    """The login's home is the user's real one, with their skills and what they allowed: the app a check starts goes by the check's own."""
    monkeypatch.setattr(surroundings, "of_the_login", lambda _now: {"PATH": "/usr/bin", "HOME": "/home/olena", "USERPROFILE": "C:\\Users\\olena"})
    given = {"PATH": "/usr/bin", "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "AGENT_SIM_HOME": str(engine_data_in_tmp)}
    assert surroundings.for_the_app(given)["HOME"] == "/home/olena"
    started = surroundings.for_the_app({**given, "WORKROOM_TRIAL": "1"})
    assert started["HOME"] == started["USERPROFILE"] == str(tmp_path) and started["WORKROOM_TRIAL"] == "1"


def test_the_users_skills_and_permits_are_not_a_trial_runs(monkeypatch, tmp_path, engine_data_in_tmp):
    import subprocess

    from agent_sim.core import paths
    from agent_sim.core.skills import registry
    from sim_gui.services import skills
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda _cls: tmp_path))
    assert skills.user_dir() == registry.get_user_skills_dir() == engine_data_in_tmp / "skills" and paths.of_the_user() == engine_data_in_tmp
    code = "from agent_sim.core.skills import registry; from agent_sim.core import paths; print(registry.get_user_skills_dir()); print(paths.mcp_known_dir()); print(paths.mcp_tool_prints_file()); print(paths.mcp_allow_list_file())"
    said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stdout.split("\n")[:4]
    assert all(os.path.normcase(line).startswith(os.path.normcase(str(engine_data_in_tmp))) for line in said) and len(said) == 4
    monkeypatch.delenv("WORKROOM_TRIAL")
    assert skills.user_dir() == registry.get_user_skills_dir() == tmp_path / ".agent_sim" / "skills"  # any other time they are where they were


# Which chat has which ------------------------------------------------------------------------------------------------------------
@pytest.fixture
def desk(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    yield bridge, session
    bridge.close()


class Seat:
    """A console, or the window (no environment)."""
    def __init__(self, bridge, environment=None):
        self.bridge, self.heard, self.number = bridge, [], 0
        self.viewer = bridge.join(lambda channel, raw: self.heard.append(json.loads(raw)))
        if environment is not None:
            self.ask("terminal", values=environment)

    def ask(self, method, **args):
        self.number += 1
        self.bridge.serve(self.viewer, json.dumps({"id": self.number, "method": method, "args": args}))
        answer = next(row for row in reversed(self.heard) if row.get("id") == self.number)
        assert not answer["error"], answer
        return answer["result"]


def given_to(bridge, chat):
    return bridge.processes[chat].terminal


def test_each_chat_has_the_terminal_it_is_written_in(desk):
    bridge, _session = desk
    one, two, window = Seat(bridge, {"SHOP": "one", "PATH": "/one"}), Seat(bridge, {"SHOP": "two", "PATH": "/two"}), Seat(bridge)
    first, second, third = (seat.ask("send", text="Привет")["id"] for seat in (one, two, window))
    assert given_to(bridge, first) == {"SHOP": "one", "PATH": "/one"} and given_to(bridge, second)["SHOP"] == "two" and given_to(bridge, third) is None


def test_the_engine_at_work_goes_on_where_nothing_has_changed_for_it(desk):
    bridge, _session = desk
    one = Seat(bridge, {"SHOP": "one", "WINDOWID": "1", "SHLVL": "1", "PWD": "/a"})
    chat = one.ask("send", text="Привет")["id"]
    engine = bridge.processes[chat]
    assert bridge.terminals.take({"SHOP": "one", "WINDOWID": "2", "SHLVL": "3", "PWD": "/b"}) == one.viewer.terminal  # another window of the same terminal

    def free():
        bridge.receive(chat, {"type": "turn_finished", "payload": None})
    free()
    window = Seat(bridge)
    window.ask("send", id=chat, text="ещё")  # from the window: the engine that is there takes it
    free()
    assert bridge.processes[chat] is engine
    two = Seat(bridge, {"SHOP": "two"})
    two.ask("send", id=chat, text="и ещё")   # from another terminal: it is that one's from now on
    assert bridge.processes[chat] is not engine and given_to(bridge, chat) == {"SHOP": "two"}


def test_an_engine_with_work_left_running_is_not_ended_for_another_terminal(desk):
    bridge, _session = desk
    chat = Seat(bridge, {"SHOP": "one"}).ask("send", text="Привет")["id"]
    engine = bridge.processes[chat]
    engine.alive = lambda: True
    bridge.receive(chat, {"type": "turn_finished", "payload": None})
    bridge.sessions[chat]["background_tasks"] = [{"id": "b", "label": "npm run dev", "status": "running"}]
    answer = Seat(bridge, {"SHOP": "two"}).ask("send", id=chat, text="ещё")
    assert "ask" not in answer and bridge.processes[chat] is engine


def test_it_is_forgotten_with_the_last_who_needs_it(desk):
    bridge, _session = desk
    one = Seat(bridge, {"SHOP": "one"})
    chat = one.ask("send", text="Привет")["id"]
    bridge.leave(one.viewer)
    assert len(bridge.terminals.known) == 1  # its line broke, and the agent is at work
    bridge.forget_process(chat)
    bridge.leave(Seat(bridge, {"SHOP": "two"}).viewer)
    assert bridge.terminals.known == {}


def what_is_in(file) -> bytes:
    """Nothing in a folder, nor in a file that is gone by now: a copy of the chats is being made beside, under another name until it is whole."""
    try:
        return file.read_bytes() if file.is_file() else b""
    except FileNotFoundError:
        return b""


def test_no_value_goes_to_the_chats_file_or_to_another_viewer(desk):
    bridge, _session = desk
    one, other = Seat(bridge, {"SHOP_KEY": "sekret-7f3a"}), Seat(bridge)
    chat = one.ask("send", text="Привет")["id"]
    other.ask("get_session", id=chat)
    bridge.flush()
    assert "sekret-7f3a" not in json.dumps(bridge.sessions[chat], ensure_ascii=False, default=str) and "sekret-7f3a" not in json.dumps(one.heard + other.heard)
    for file in bridge.settings.directory.rglob("*"):
        assert b"sekret-7f3a" not in what_is_in(file), file


def test_a_chat_an_agent_began_has_the_terminal_of_its_own(desk):
    bridge, _session = desk
    parent = Seat(bridge, {"SHOP": "one"}).ask("send", text="Привет")["id"]
    child = bridge.store.create(bridge.sessions[parent]["project"], {})
    child["parent_id"] = parent
    bridge.sessions[child["id"]] = child
    bridge.send_message({"id": child["id"], "text": "Проверь"})
    assert given_to(bridge, child["id"]) == {"SHOP": "one"}


# With a real app, real engines and a played model --------------------------------------------------------------------------------
class Model(BaseHTTPRequestHandler):
    """Whatever it is asked, it runs one command, and then says that it is done."""
    COMMAND = "python -c \"import os; print('SHOP=' + os.environ.get('SHOP', 'none'))\"; hello-shop"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        body = json.dumps({"data": [{"id": "played", "meta": {"n_ctx": 32768}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = request["messages"][-1]
        planning = "PLANNING PHASE" in str(last.get("content"))
        delta, finish = {"content": "<plan>\nNo tools required.\n</plan>" if planning else "Готово."}, "stop"
        if last["role"] == "user" and not planning:
            delta, finish = {"tool_calls": [{"index": 0, "id": f"c{time.time_ns()}", "type": "function", "function": {"name": "run_command", "arguments": json.dumps({"cmd_command": self.COMMAND})}}]}, "tool_calls"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for row in ({"index": 0, "delta": delta, "finish_reason": None}, {"index": 0, "delta": {}, "finish_reason": finish}):
            self.wfile.write(f"data: {json.dumps({'id': 'c', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'played', 'choices': [row]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


def tool(folder: Path, says: str) -> str:
    """A program hello-shop in a folder of its own, as a venv has its pytest."""
    folder.mkdir()
    file = folder / ("hello-shop.cmd" if os.name == "nt" else "hello-shop")
    file.write_text(f"@echo {says}\r\n" if os.name == "nt" else f"#!/bin/sh\necho {says}\n", encoding="utf-8", newline="")
    file.chmod(0o755)
    return str(folder)


def test_two_terminals_and_a_window_each_with_their_own(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    folder, project = tmp_path / "data", tmp_path / "shop"
    folder.mkdir()
    project.mkdir()
    (folder / "settings.json").write_text(json.dumps({"ollama_host": f"http://127.0.0.1:{server.server_port}/v1", "api_provider": "llamacpp", "model": "played", "setup_done": True, "update_check": False,
                                                      "permission_mode": "bypassPermissions", "chat_titles": False, "planning_enabled": False}), encoding="utf-8")
    plain = os.environ["PATH"]
    ones, twos = ({"SHOP": name, "SHOP_KEY": f"sekret-{name}-7f3a", "PATH": os.pathsep.join([tool(tmp_path / f"bin-{name}", f"hello from {name}"), plain])} for name in ("one", "two"))
    for name, value in ones.items():
        monkeypatch.setenv(name, value)  # the first terminal starts the app
    seats, heard = {}, {"one": [], "two": [], "window": []}
    first = link.Link(link.reach(folder))
    try:
        for name, line in (("one", first), ("two", link.Link(link.connect(folder))), ("window", link.Link(link.connect(folder)))):
            seats[name] = line, Chats(line.wait("bootstrap", incremental=True)["sessions"])
            line.wait("use_folder", folder=str(project))
        seats["one"][0].wait("terminal", values=surroundings.of_this_terminal())
        seats["two"][0].wait("terminal", values={**surroundings.of_this_terminal(), **twos})
        for line, chats in seats.values():
            chats.show(line.wait("send", text="Поздоровайся"))
        until = time.monotonic() + 120

        def said(name):
            blocks = (seats[name][1].open["messages"][-1].get("blocks") or []) if seats[name][1].open["messages"][-1].get("complete") else []
            return next((block["result"] for block in blocks if block.get("name") == "run_command" and "result" in block), "")
        while not all(map(said, seats)) and time.monotonic() < until:
            for name, (line, chats) in seats.items():
                while not line.inbox.empty():
                    kind, value = line.inbox.get()
                    assert kind == "news", kind
                    heard[name].append(value)
                    assert chats.take(value) != "lost"
            time.sleep(0.02)
        assert "hello from one" in said("one") and "SHOP=one" in said("one")
        assert "hello from two" in said("two") and "SHOP=two" in said("two")
        assert "SHOP=none" in said("window") and (sys.platform == "darwin" or "hello from" not in said("window")), said("window")
        # The values that no command has printed are nowhere.
        assert "sekret-" not in json.dumps(heard)
        for file in folder.rglob("*"):
            try:
                assert b"sekret-" not in what_is_in(file), file
            except PermissionError:
                pass  # a lock's file of the app at work
    finally:
        end(folder)
        server.shutdown()
