"""A message leaves at once and can be cancelled for a moment after (Settings -> General, send_delay_ms): its
request is cut off, the chat and the engine are as they were, and no tool has run. With the real engine against a
model server in the test's own hands."""
from __future__ import annotations

from copy import deepcopy
import json
import time

import pytest

from fake_server import Api, text_plan, tool_plan
from sim_gui.bridge import Bridge
from sim_gui.services.settings import DEFAULT_ENGINE, Settings

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


@pytest.fixture
def app(tmp_path):
    """A bridge, its answers and a model that says what the test's script tells it to."""
    from PySide6.QtWidgets import QApplication
    qt = QApplication.instance() or QApplication([])
    (tmp_path / "project").mkdir()
    api = Api()
    settings = Settings(tmp_path / "data")
    settings.save({"ollama_host": api.url, "api_provider": "llamacpp", "model": "desktop-fixture", "use_mcp": False, "mcp_enabled": [],
                   "planning_enabled": False, "skills_enabled": False, "persistent_memory": False, "permission_mode": "bypassPermissions",
                   "worktree_mode": "off"})
    settings.values["default_project"] = str(tmp_path / "project")
    bridge = Bridge(settings)
    bridge.api, bridge.qt, bridge.replies_seen, bridge.project = api, qt, [], tmp_path / "project"
    bridge.response.connect(lambda raw: bridge.replies_seen.append(json.loads(raw)))
    yield bridge
    bridge.close()
    api.close()


def until(bridge, check, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        bridge.qt.processEvents()
        if check():
            return True
        time.sleep(0.005)
    return False


def rpc(bridge, method, **args):
    bridge.request(json.dumps({"id": "r", "method": method, "args": args}))
    reply = bridge.replies_seen[-1]
    assert reply["error"] is None, reply["error"]
    return reply["result"]


def ended(bridge, session):
    return until(bridge, lambda: session["status"] == "idle" and session["messages"][-1].get("complete"))


def begin(bridge):
    """A chat with one answered message, its engine running."""
    session = bridge.send_message({"text": "Good morning"})
    assert ended(bridge, session)
    until(bridge, lambda: False, 0.3)
    return session


def undone(bridge, session):
    return until(bridge, lambda: session["id"] not in bridge.undoing, 5) and session["id"] in bridge.processes


def files(bridge, session):
    runtime = bridge.settings.directory / "runtime" / session["id"]
    memory = json.loads((runtime / "memory.json").read_text(encoding="utf-8"))
    memory.pop("saved_at")
    archive = json.loads((runtime / "core" / "conversation.json").read_text(encoding="utf-8"))
    return memory, archive["messages"], (runtime / "core" / "history.jsonl").read_text(encoding="utf-8")


def said(request):
    """The conversation of a request, without the system prompt."""
    return [str(row.get("content")) for row in request["messages"] if row["role"] != "system"]


def kept(session):
    return deepcopy({key: session.get(key) for key in ("messages", "title", "stats", "goal", "status", "program_told")})


def test_a_message_cancelled_while_it_is_answered_leaves_no_trace(app):
    session = begin(app)
    before, stored, process = kept(session), files(app, session), app.processes[session["id"]]
    app.api.server.script = lambda request, number: text_plan("A long answer. " * 200, pieces=200, delay=0.05)
    asked = len(app.api.requests)
    app.send_message({"id": session["id"], "text": "Sent by accident", "undo": 1000})
    assert until(app, lambda: session["messages"][-1]["role"] == "assistant" and "A long" in str(session["messages"][-1]["blocks"]))
    assert rpc(app, "cancel", id=session["id"], undo=True) == {"withdrawn": True, "deleted": False}
    assert kept(session) == before  # at once, whatever the engine still does
    assert undone(app, session) and files(app, session) == stored
    # The same engine goes on, and neither it nor the model hears of the cancelled message.
    app.api.server.script = lambda request, number: text_plan("Hello again.")
    app.send_message({"id": session["id"], "text": "On purpose", "undo": 0})
    assert ended(app, session) and app.processes[session["id"]] is process
    assert len(app.api.requests) == asked + 2
    assert "accident" not in json.dumps(app.api.requests[-1]) and said(app.api.requests[-1])[-1].endswith("On purpose")
    assert [row["role"] for row in session["messages"]] == ["user", "assistant"] * 2 and kept(session)["messages"][:2] == before["messages"]


def test_no_tool_runs_while_the_message_can_be_cancelled(app):
    session = begin(app)
    before, target = kept(session), app.project / "made.txt"

    def script(request, number):
        if any(row["role"] == "tool" for row in request["messages"]):
            return text_plan("Written.")
        return tool_plan([("c1", "write_file", {"file_path": str(target), "path": str(target), "content": "x"})])
    app.api.server.script = script
    app.send_message({"id": session["id"], "text": "Write the file", "undo": 1500})
    assert until(app, lambda: any(block["type"] == "tool" for block in (session["messages"][-1].get("blocks") or [])))
    until(app, lambda: False, 0.7)
    assert not target.exists() and session["messages"][-1]["blocks"][-1]["state"] == "running"
    rpc(app, "cancel", id=session["id"], undo=True)
    until(app, lambda: False, 1.5)
    assert not target.exists() and kept(session) == before
    # Not cancelled: it waits for the end of that time, and no longer.
    started = time.monotonic()
    app.send_message({"id": session["id"], "text": "Write the file", "undo": 1000})
    assert until(app, target.exists)
    assert time.monotonic() - started > 1
    assert ended(app, session)


def test_an_answer_done_before_the_time_is_over_can_still_be_cancelled(app):
    session = begin(app)
    before, stored = kept(session), files(app, session)
    app.send_message({"id": session["id"], "text": "Quick one", "undo": 1500})
    assert until(app, lambda: app.sent[session["id"]]["events"])
    assert session["status"] == "running"  # what an answer's end brings waits
    rpc(app, "cancel", id=session["id"], undo=True)
    assert kept(session) == before
    assert undone(app, session) and files(app, session) == stored
    # Left alone it ends by itself.
    app.send_message({"id": session["id"], "text": "Quick one", "undo": 300})
    assert ended(app, session) and session["id"] not in app.sent


def test_a_cancelled_first_message_takes_its_chat_with_it(app):
    app.api.server.script = lambda request, number: text_plan("A long answer. " * 200, pieces=200, delay=0.05)
    app.ready.active = True
    app.ready.warm({})
    assert until(app, lambda: app.ready.draft["process"].ready)
    session = app.send_message({"text": "Sent by accident", "undo": 5000})
    assert until(app, lambda: session["messages"][-1]["role"] == "assistant")
    result = rpc(app, "cancel", id=session["id"], undo=True)
    assert result["withdrawn"] and result["deleted"] and not app.sessions


def test_a_message_cancelled_before_the_engine_is_ready_restores_the_chat_whole(app):
    session = begin(app)
    app.replace_process(session["id"])
    before = kept(session)
    app.send_message({"id": session["id"], "text": "/goal All tests pass", "undo": 1000})
    assert session["goal"] and session["status"] == "starting"
    assert rpc(app, "cancel", id=session["id"], undo=True) == {"withdrawn": True, "deleted": False}
    assert kept(session) == before


def test_a_command_of_the_engine_waits_too(app):
    session = begin(app)
    before, stored = kept(session), files(app, session)
    app.send_message({"id": session["id"], "text": "/clear", "undo": 1000})
    until(app, lambda: False, 0.5)
    rpc(app, "cancel", id=session["id"], undo=True)
    assert undone(app, session) and kept(session) == before and files(app, session) == stored


def test_stop_in_that_time_is_a_stop(app):
    """The page asks to cancel; a Stop from elsewhere (the phone) keeps the message and what was written."""
    session = begin(app)
    app.api.server.script = lambda request, number: text_plan("A long answer. " * 200, pieces=200, delay=0.05)
    app.send_message({"id": session["id"], "text": "Tell me", "undo": 3000})
    assert until(app, lambda: session["messages"][-1]["role"] == "assistant")
    assert rpc(app, "cancel", id=session["id"]) == {"withdrawn": False}
    assert until(app, lambda: session["status"] == "idle", 4)
    assert session["messages"][-2]["text"] == "Tell me" and session["messages"][-1]["cancelled"]


def test_the_card_of_a_stronger_model_comes_back_with_the_chat(app):
    session = begin(app)
    offer = {"id": "o1", "sign": {"sign": "user"}, "to": {"id": "p1", "name": "Big", "model": "big", "own": True}}
    made = {"text": "The task in short", "tokens": 5, "price": None}
    for alive in (True, False):
        session.update(help={"offer": dict(offer), "asked": 1}, facts_sent=True)
        app.help.ready.clear()
        app.help.ready.update({"o1": made} if alive else {})
        app.send_message({"id": session["id"], "text": "Sent by accident", "undo": 1000})
        assert not (session.get("help") or {}).get("offer") and "facts_sent" not in session and "o1" not in app.help.ready
        rpc(app, "cancel", id=session["id"], undo=True)
        assert undone(app, session) and session["facts_sent"] and session["help"]["asked"] == 1
        # A card nothing stands behind would answer "it is gone" to every button.
        assert ("offer" in session["help"]) is alive
    session["help"] = {"offer": dict(offer)}
    app.help.ready["o1"] = made
    app.send_message({"id": session["id"], "text": "Sent by accident", "undo": 1000})
    rpc(app, "cancel", id=session["id"], undo=True)
    assert undone(app, session) and rpc(app, "strong_help", id=session["id"], action="text", offer="o1") == {"text": made["text"]}
