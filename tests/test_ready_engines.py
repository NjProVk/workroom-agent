"""Engines started before they are needed: the spare process, a chat's engine while its message is typed,
and the engine of a chat not made yet. With the real engine, against a local model server."""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from sim_gui.bridge import Bridge
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from test_worker_integration import FixtureAPI

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


@pytest.fixture
def api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests, server.summaries, server.consults, server.auth, server.slow = [], [], [], [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def bridge(tmp_path, api):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    (tmp_path / "project").mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp", "model": "desktop-fixture", "mode": "chat",
                   "use_mcp": False, "mcp_enabled": [], "planning_enabled": False, "skills_enabled": False, "persistent_memory": False})
    settings.values["default_project"] = str(tmp_path / "project")
    made = Bridge(settings)
    made.app = app
    yield made
    made.close()


def until(bridge, check, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        bridge.app.processEvents()
        if check():
            return True
        time.sleep(0.005)
    return False


def answered(bridge, session):
    return lambda: session["status"] == "idle" and session["messages"][-1]["role"] == "assistant" and session["messages"][-1].get("complete")


def test_nothing_starts_by_itself_without_the_apps_window(bridge):
    assert bridge.ready.warm({}) is False and bridge.ready.draft is None
    bridge.ready.active = True
    bridge.settings.values["engine_ready"] = False
    assert bridge.ready.warm({}) is False and bridge.ready.draft is None


def test_a_browser_opened_before_the_first_message_is_there_after_it(bridge, monkeypatch):
    """The engine that holds the browser is the one the message goes to: another would close the site the user opened."""
    bridge.settings.values.update(use_mcp=True, mcp_enabled=["browser"])
    started = []
    monkeypatch.setattr(bridge, "make_process", lambda session, options, after=None: started.append(options) or real(session, {**options, "use_mcp": False}, after))
    real = type(bridge).make_process.__get__(bridge)
    chosen = {"model": "another-model", "permission_mode": "acceptEdits", "mode": {"planning_enabled": False}}
    bridge.request(json.dumps({"id": "b", "method": "browser_start", "args": chosen}))
    session = bridge.sessions[bridge.visible]
    process = bridge.processes[session["id"]]
    assert until(bridge, lambda: process.ready and session["status"] == "idle")
    bridge.send_message({"id": session["id"], "text": "Hello", "model": "another-model", "permission_mode": "acceptEdits"})
    assert bridge.processes[session["id"]] is process and len(started) == 1
    assert until(bridge, answered(bridge, session))
    assert session["mode"] == {"planning_enabled": False}


def test_a_new_chats_engine_is_ready_when_its_message_is_sent(bridge):
    bridge.ready.active = True
    assert bridge.ready.warm({}) is True
    process = bridge.ready.draft["process"]
    assert bridge.ready.warm({}) is False  # typed on: the same one
    assert not bridge.sessions  # no chat yet
    assert until(bridge, lambda: process.ready)
    started = time.monotonic()
    session = bridge.send_message({"text": "Hello"})
    assert bridge.processes[session["id"]] is process and session["status"] == "running"
    assert until(bridge, answered(bridge, session))
    assert time.monotonic() - started < 2.5  # no start of an engine in it
    assert bridge.ready.draft is None


def test_a_message_sent_while_the_engine_still_starts_waits_for_it(bridge):
    bridge.ready.active = True
    bridge.ready.warm({})
    process = bridge.ready.draft["process"]
    session = bridge.send_message({"text": "Hello"})
    assert bridge.processes[session["id"]] is process and session["status"] == "starting"
    assert until(bridge, answered(bridge, session))
    # The next message of the chat, and a message after a pause, use the engine it has.
    assert bridge.ready.warm({"id": session["id"]}) is False
    # An engine let go meanwhile is started again while the next message is typed, and says nothing in the chat.
    bridge.replace_process(session["id"])
    count = len(session["messages"])
    assert bridge.ready.warm({"id": session["id"]}) is True and session["status"] == "idle"
    assert until(bridge, lambda: bridge.process_ready(session["id"]))
    assert session["status"] == "idle" and len(session["messages"]) == count
    second = bridge.processes[session["id"]]
    bridge.send_message({"id": session["id"], "text": "Again"})
    assert bridge.processes[session["id"]] is second
    assert until(bridge, answered(bridge, session))


def test_a_changed_choice_starts_the_right_engine(bridge):
    bridge.ready.active = True
    bridge.ready.warm({"model": "one"})
    waiting, gone = bridge.ready.draft["process"], []
    waiting.exited.connect(lambda: gone.append(1))
    session = bridge.send_message({"text": "Hello", "model": "two"})
    assert bridge.processes[session["id"]] is not waiting and session["options"]["model"] == "two"
    assert until(bridge, answered(bridge, session))
    assert until(bridge, lambda: gone, 10)


def test_an_engine_let_go_leaves_its_folder_to_the_chat_that_began_in_it(bridge, monkeypatch):
    """The next chat without a project, its console and the engine that waits for it share one temporary folder. The engine of
    another model ended after the message was sent, and took the folder, empty still, from under the chat."""
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(bridge.settings.directory.parent / "temp"))
    bridge.settings.values["default_project"] = ""
    bridge.ready.active = True
    bridge.ready.warm({"model": "one"})
    waiting, gone, taken, rmdir = bridge.ready.draft["process"], [], [], os.rmdir
    monkeypatch.setattr("os.rmdir", lambda folder, **more: (taken.append(str(folder)), rmdir(folder, **more)))  # Windows itself keeps a folder a program is in
    waiting.exited.connect(lambda: gone.append(1))
    assert bridge.ready.warm({"model": "two"}) is True and not gone  # the model was changed, and the message typed on
    session = bridge.send_message({"text": "Hello", "model": "two"})
    assert session["temporary"] and bridge.processes[session["id"]] is not waiting and not gone
    assert until(bridge, lambda: gone, 20)
    assert session["project"] not in taken and Path(session["project"]).is_dir()
    assert until(bridge, answered(bridge, session))


def test_a_mode_chosen_after_the_engine_started_is_told_to_it(bridge):
    bridge.ready.active = True
    bridge.ready.warm({"permission_mode": "default"})
    waiting = bridge.ready.draft["process"]
    told = []
    plain = waiting.write
    waiting.write = lambda command: (told.append(command), plain(command))
    session = bridge.send_message({"text": "Hello", "permission_mode": "acceptEdits"})
    assert bridge.processes[session["id"]] is waiting and session["options"]["permission_mode"] == "acceptEdits"
    assert until(bridge, answered(bridge, session))
    kinds = [command["type"] for command in told if command["type"] != "init"]
    assert kinds[:2] == ["permission", "send"] and next(c for c in told if c["type"] == "permission")["mode"] == "acceptEdits"


def test_an_engine_that_cannot_start_ahead_says_nothing_until_the_message(bridge, monkeypatch):
    bridge.ready.active = True
    session = bridge.send_message({"text": "Hello"})
    assert until(bridge, answered(bridge, session))
    bridge.replace_process(session["id"])
    count = len(session["messages"])
    bridge.settings.save({"ollama_host": "https://api.anthropic.com/v1", "api_provider": "anthropic", "model": "claude-opus-5-5"})  # no key
    assert bridge.ready.warm({"id": session["id"]}) is True
    assert until(bridge, lambda: session["id"] not in bridge.processes)
    assert session["status"] == "idle" and len(session["messages"]) == count
    bridge.send_message({"id": session["id"], "text": "Again"})
    assert until(bridge, lambda: any(block.get("type") == "error" and "API key" in block["text"]
                                     for message in session["messages"] for block in message.get("blocks") or []))


def test_the_spare_becomes_the_next_chats_engine(bridge, monkeypatch):
    from sim_gui import ready_engines
    monkeypatch.setattr(ready_engines, "NEXT_SPARE", 300)
    bridge.ready.activate(delay=0)
    assert until(bridge, lambda: bridge.ready.spare is not None and bridge.ready.spare.processId())
    pid = bridge.ready.spare.processId()
    time.sleep(4)  # its libraries load
    started = time.monotonic()
    session = bridge.send_message({"text": "Hello"})
    assert until(bridge, lambda: bridge.process_ready(session["id"]))
    print("from the spare to ready:", round(time.monotonic() - started, 2))
    assert bridge.processes[session["id"]].process.processId() == pid
    assert until(bridge, answered(bridge, session))
    # And another waits for the chat after it.
    assert until(bridge, lambda: bridge.ready.spare is not None and bridge.ready.spare.processId() not in (0, pid), 10)


def test_a_draft_nobody_wrote_to_leaves_nothing_behind(bridge):
    bridge.ready.active = True
    bridge.settings.values["default_project"] = ""
    bridge.ready.warm({})
    draft = bridge.ready.draft
    from pathlib import Path
    folder, process = Path(draft["session"]["project"]), draft["process"]
    assert folder.is_dir() and until(bridge, lambda: process.ready)
    gone = []
    process.exited.connect(lambda: gone.append(1))
    bridge.ready.drop_draft()
    assert until(bridge, lambda: gone and not folder.exists(), 15)
    assert not (bridge.settings.directory / "runtime" / draft["session"]["id"]).exists()


def test_replacing_an_engine_does_not_keep_the_window_waiting(bridge):
    session = bridge.send_message({"text": "Hello"})
    assert until(bridge, answered(bridge, session))
    old = bridge.processes[session["id"]]
    gone = []
    old.exited.connect(lambda: gone.append(1))
    started = time.monotonic()
    bridge.replace_process(session["id"])
    assert time.monotonic() - started < 0.1
    bridge.send_message({"id": session["id"], "text": "Again"})
    new = bridge.processes[session["id"]]
    assert new is not old
    assert until(bridge, lambda: gone or new.alive()) and gone  # never both at the chat's files
    assert until(bridge, answered(bridge, session))


def test_a_message_taken_back_leaves_its_engine_for_the_corrected_one(bridge):
    bridge.ready.active = True
    session = bridge.send_message({"text": "Helo"})
    process = bridge.processes[session["id"]]
    until(bridge, process.alive)
    assert not process.ready
    assert bridge.withdraw(session, process)["deleted"] and not bridge.sessions
    again = bridge.send_message({"text": "Hello"})  # a new chat, the engine that was starting
    assert bridge.processes[again["id"]] is process
    assert until(bridge, answered(bridge, again)) and again["messages"][0]["text"] == "Hello"
    # In a chat that stays, the same.
    bridge.replace_process(again["id"])
    bridge.send_message({"id": again["id"], "text": "Agan"})
    second = bridge.processes[again["id"]]
    assert until(bridge, second.alive)
    assert not bridge.withdraw(again, second)["deleted"] and again["status"] == "idle"
    bridge.send_message({"id": again["id"], "text": "Again"})
    assert bridge.processes[again["id"]] is second and until(bridge, answered(bridge, again))
    assert [m["text"] for m in again["messages"] if m["role"] == "user"] == ["Hello", "Again"]


def test_a_mode_chosen_for_a_message_taken_back_is_still_told_to_the_engine(bridge):
    bridge.ready.active = True
    bridge.ready.warm({"permission_mode": "bypassPermissions"})
    process, told = bridge.ready.draft["process"], []
    plain = process.write
    process.write = lambda command: (told.append(command), plain(command))
    assert bridge.ready.warm({"permission_mode": "default"}) is False  # the same engine does
    session = bridge.send_message({"text": "Helo", "permission_mode": "default"})
    assert bridge.processes[session["id"]] is process and until(bridge, process.alive) and not process.ready
    bridge.withdraw(session, process)
    again = bridge.send_message({"text": "Hello", "permission_mode": "default"})
    assert bridge.processes[again["id"]] is process and until(bridge, answered(bridge, again))
    modes = [command["mode"] for command in told if command["type"] == "permission"]
    assert modes and modes[-1] == "default"
    assert [command["type"] for command in told if command["type"] != "init"].index("permission") == 0
