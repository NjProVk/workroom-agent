"""How many subagents of a chat work: the list of chats, the questions before the app is closed, and a start after it went
away in the middle. They may work on after the main agent has answered, and the chat is idle by its status then."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from sim_gui.bridge import Bridge
from test_qt_bridge import bridge_with_chat


def agent(name, status="running", **more):
    return {"type": "subagent_status", "payload": {"id": name, "name": name, "status": status, **more}}


@pytest.fixture
def chat(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path)
    session["messages"].append({"id": "m2", "role": "assistant", "complete": True, "blocks": [{"type": "text", "text": "Two of them look at it, I will tell you."}]})
    yield bridge, session
    bridge.close()


def test_a_chat_that_is_not_open_tells_the_list_how_many_work(chat):
    bridge, session = chat
    bridge.incremental, bridge.visible, told = True, "another", []
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)))
    for event in (agent("one"), agent("two"), agent("one", "completed")):
        bridge.receive(session["id"], event)
        bridge.publish_dirty()
    assert [event["payload"]["agents_running"] for event in told if event["type"] == "session_summary"] == [1, 2, 1]
    assert bridge.summaries()[0]["agents_running"] == 1  # what the page gets as it opens
    assert session["status"] == "idle"


@pytest.mark.parametrize("beside", [False, True])
def test_a_chat_on_the_screen_is_told_the_same_way(chat, beside):
    """Whole, and then by what has changed: in its own place and beside another chat."""
    bridge, session = chat
    bridge.incremental, told = True, []
    bridge.visible, bridge.split = ("another", session["id"]) if beside else (session["id"], None)
    bridge.changed.connect(lambda raw: told.append(json.loads(raw)))
    for event in (agent("one"), agent("two"), agent("one", "completed")):
        bridge.receive(session["id"], event)
        bridge.publish_dirty()
    told = [event for event in told if event["type"] in {"session", "session_delta"}]
    assert [event["type"] for event in told] == ["session", "session_delta", "session_delta"]
    assert [event["payload"]["agents_running"] for event in told] == [1, 2, 1]
    assert "agents_running" not in session  # counted when it is told, never kept


def test_a_subagent_that_asks_you_is_not_hidden_by_the_answer_of_the_main_agent(chat):
    bridge, session = chat
    bridge.receive(session["id"], agent("one"))
    bridge.receive(session["id"], {"type": "question", "payload": {"id": "q1", "kind": "approval", "subagent_id": "one", "title": "write_file", "text": "Write cart.js?"}})
    assert session["status"] == "idle" and bridge.summary(session)["asks"] is True
    assert bridge.activity_counts() == {"running": 0, "waiting": 1, "background": 0}
    bridge.receive(session["id"], {"type": "question_resolved", "payload": {"id": "q1"}})
    assert bridge.summary(session)["asks"] is False
    assert bridge.activity_counts() == {"running": 1, "waiting": 0, "background": 0}


def test_a_chat_whose_subagents_work_counts_as_working_before_the_app_quits(chat):
    bridge, session = chat
    assert bridge.activity_counts() == {"running": 0, "waiting": 0, "background": 0}
    bridge.receive(session["id"], agent("one"))
    bridge.receive(session["id"], agent("two"))
    assert bridge.activity_counts() == {"running": 1, "waiting": 0, "background": 0}
    session["status"] = "running"
    assert bridge.activity_counts()["running"] == 1  # one chat, whoever works in it
    session["status"] = "waiting"
    assert bridge.activity_counts() == {"running": 0, "waiting": 1, "background": 0}


@pytest.mark.parametrize("busy", [True, False])
def test_the_app_s_own_window_asks_before_it_closes_on_working_subagents(chat, monkeypatch, busy):
    window = pytest.importorskip("sim_gui.qt_window")
    bridge, session = chat
    bridge.receive(session["id"], agent("one", "running" if busy else "completed"))
    asked, closed = [], []
    monkeypatch.setattr(window.QMessageBox, "question", lambda *args: asked.append(args[2]) or window.QMessageBox.StandardButton.No)
    monkeypatch.setattr(bridge, "close", lambda: closed.append(True))
    event = SimpleNamespace(accept=lambda: closed.append("accepted"), ignore=lambda: closed.append("ignored"))
    window.Window.closeEvent(SimpleNamespace(quitting=False, tray=SimpleNamespace(keeps_running=lambda: False), bridge=bridge, settings=bridge.settings, persist_geometry=False), event)
    assert (len(asked), closed) == ((1, ["ignored"]) if busy else (0, [True, "accepted"]))
    monkeypatch.undo()


def test_subagents_do_not_work_for_ever_once_the_app_went_away(chat):
    bridge, session = chat
    bridge.receive(session["id"], agent("one"))
    bridge.receive(session["id"], {"type": "subagent_event", "payload": {"id": "one", "event": {"type": "content", "payload": "Reading the"}}})
    bridge.receive(session["id"], agent("two", "completed"))
    bridge.store.save(session)
    bridge.close()
    again = Bridge(bridge.settings)
    try:
        found = again.sessions[session["id"]]
        assert {name: row["status"] for name, row in found["subagents"].items()} == {"one": "interrupted", "two": "completed"}
        assert found["subagents"]["one"]["messages"][-1]["complete"] is True
        assert again.summary(found)["agents_running"] == 0
        again.require_idle(found)  # such a chat could not be deleted: "Stop the current run and its subagents first"
        assert not found["messages"][-1].get("interrupted")  # the main agent's own answer was whole
        assert again.store.list()[0]["subagents"]["one"]["status"] == "interrupted"
    finally:
        again.close()
