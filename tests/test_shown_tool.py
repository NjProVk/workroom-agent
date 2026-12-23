"""The agent's one tool for what the person showed once (sim_gui/engine/shown_tool.py), with the real engine and a model in
the test's own hands: it reads the steps, starts an action with the person's yes, and offers what a place is called now."""
from __future__ import annotations

import pytest

from fake_server import text_plan, tool_plan
from sim_gui.services import shown
from sim_gui.services.settings import DEFAULT_ENGINE
from test_cancel_sent import app, ended, rpc, until  # noqa: F401 (fixture)
from test_shown import SALT, visit

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def keep(app, **more):  # noqa: F811
    return app.shown.save({**shown.begin(visit(), [], SALT), "name": "Invoice", **more})


def call(app, session, **arguments):  # noqa: F811
    """One turn in which the model calls the tool; the words it gets back."""
    app.api.server.script = lambda request, number: text_plan("Done.") if request["messages"][-1]["role"] == "tool" else tool_plan([("c1", "recorded_actions", arguments)])
    if session is None:
        session = app.send_message({"text": "Do it", "permission_mode": "default"})
    else:
        app.send_message({"id": session["id"], "text": "Do it", "permission_mode": "default"})
    return session


def told(app, session):  # noqa: F811
    assert until(app, lambda: session["status"] == "idle" and session["messages"][-1].get("complete"))
    return next(str(row["content"]) for row in reversed(app.api.requests[-1]["messages"]) if row["role"] == "tool")


def test_the_agent_reads_the_steps_and_starts_an_action_with_a_yes(app, monkeypatch):  # noqa: F811
    row = keep(app)
    session = call(app, None, action="list")
    assert "Invoice" in told(app, session) and row["id"] in told(app, session)
    call(app, session, action="steps", name="Invoice")
    text = told(app, session)
    assert "7. Choose \"November 2026\" in the list \"Month\"" in text and "place: .x" in text and "data" in text.lower()
    assert "question" not in session  # to look costs no yes
    ran = []

    def run(identifier, data=None, by="person", chat="", done=None):
        ran.append((identifier, data, by, chat))
        done({"id": identifier, "state": "done", "files": ["C:/Invoices/invoice-1203.pdf"], "note": "", "seconds": 5.2, "step": 8})
        return identifier
    monkeypatch.setattr(app.shown, "run", run)
    call(app, session, action="run", name="Invoice", data={"client": "Globex"})
    assert until(app, lambda: session.get("question")) and not ran
    assert "Invoice" in str(session["question"])
    rpc(app, "answer", id=session["id"], question_id=session["question"]["id"], value="y")
    assert "C:/Invoices/invoice-1203.pdf" in told(app, session) and ran == [(row["id"], {"client": "Globex"}, "agent", session["id"])]
    call(app, session, action="run", name="Invoice")
    assert until(app, lambda: session.get("question"))
    rpc(app, "answer", id=session["id"], question_id=session["question"]["id"], value="n")
    told(app, session)
    assert len(ran) == 1


def test_a_stopped_turn_stops_the_action_it_started(app, monkeypatch):  # noqa: F811
    row, ran, stopped = keep(app), [], []
    monkeypatch.setattr(app.shown, "run", lambda identifier, *_args, **_more: ran.append(identifier))
    monkeypatch.setattr(app.shown, "stop", stopped.append)
    session = call(app, None, action="run", name="Invoice")
    assert until(app, lambda: session.get("question"))
    rpc(app, "answer", id=session["id"], question_id=session["question"]["id"], value="y")
    assert until(app, lambda: ran)
    rpc(app, "cancel", id=session["id"])
    assert until(app, lambda: stopped, 10) and stopped == [row["id"]]


def test_the_agent_offers_a_repair_and_the_person_decides(app):  # noqa: F811
    row = keep(app)
    session = call(app, None, action="repair", name="Invoice", step=8, called="Save as")
    assert "offered" in told(app, session).lower()
    step = app.shown.find(row["id"])["steps"][7]
    assert step["place"]["name"] == "Download" and step["repair"] == "Save as"  # nothing is changed by it
    assert app.shown.view(app.shown.find(row["id"]))["steps"][7]["repair"] == "Save as"
    app.shown.do("repair", {"id": row["id"], "n": 8, "yes": True})
    step = app.shown.find(row["id"])["steps"][7]
    assert step["place"]["name"] == "Save as" and "repair" not in step and step["was"] == ["Download"]
    call(app, session, action="steps", name="No such")
    assert "no action" in told(app, session).lower() and "Invoice" in told(app, session)


def test_a_chat_without_actions_has_no_such_tool(app):  # noqa: F811
    session = app.send_message({"text": "Hello"})
    assert ended(app, session)
    names = lambda: [tool["function"]["name"] for tool in app.api.requests[-1].get("tools") or []]  # noqa: E731
    assert "recorded_actions" not in names()
    keep(app)
    app.send_message({"id": session["id"], "text": "Again"})
    assert ended(app, session) and "recorded_actions" not in names()  # a chat's tools stay as they began: so does its cache
    other = app.send_message({"text": "Another chat"})
    assert ended(app, other) and "recorded_actions" in names()
