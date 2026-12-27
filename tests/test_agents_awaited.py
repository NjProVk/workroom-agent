"""A chat somebody else started (a webhook, a scheme, the queue) is over when its subagents are: the agent answers "two of them
look into it" and its turn ends, their reports start the next one. The webhook closed the engine under them, the scheme's next
block began with nothing done."""
from __future__ import annotations

import pytest

from sim_gui.engine.process import AgentProcess
from test_qt_bridge import bridge_with_chat, spin_until
from test_schemes import turn
from test_webhooks import call, free_port


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    project = tmp_path / "shop"
    project.mkdir()
    app, bridge, _chat = bridge_with_chat(tmp_path, {"language": "en", "task_queue": True})
    bridge.project, bridge.app = project, app
    yield bridge
    bridge.close()


def agents(bridge, chat, **states):
    for name, status in states.items():
        bridge.receive(chat, {"type": "subagent_status", "payload": {"id": name, "name": name, "status": status}})


def report(bridge, chat, name, text):
    """A subagent is done: its report starts a turn of the chat, as the engine tells it."""
    agents(bridge, chat, **{name: "completed"})
    bridge.receive(chat, {"type": "background_done", "payload": {"task_id": name, "text": f"{name} is done", "detail": name, "key": "backgroundSubagentDone"}})
    spin_until(bridge.app, lambda: bridge.sessions[chat]["status"] != "idle", timeout=10)
    turn(bridge, chat, text)


def webhook(bridge):
    bridge.webhooks.configure({"enabled": True, "host": "127.0.0.1", "port": free_port()})
    made = bridge.webhooks.save({"name": "Parser repair", "project": str(bridge.project), "git": "none", "instructions": "Fix it", "permission_mode": "bypassPermissions", "close_engine": True})
    _status, answer = call(bridge.app, made["hooks"][0]["url"], {"message": "The parser broke"}, token=made["token"])
    return made["hooks"][0]["id"], answer["chat_id"]


def test_a_webhook_waits_for_the_subagents_of_its_chat(desk):
    hook, chat = webhook(desk)
    agents(desk, chat, one="running", two="running")
    turn(desk, chat, "Two subagents look into it, I will report when they are done.")
    report(desk, chat, "one", "One is done, the other is still at work.")
    assert chat in desk.webhooks.runs and chat in desk.processes
    report(desk, chat, "two", "The parser is mended.")
    spin_until(desk.app, lambda: chat not in desk.webhooks.runs, timeout=10)
    assert desk.webhooks.history[hook]["status"] == "done" and chat not in desk.processes
    assert desk.webhooks.status_of(chat, desk.webhooks.history[hook])["answer"] == "The parser is mended."


def test_a_subagent_that_was_stopped_reports_nothing_and_the_run_ends(desk):
    hook, chat = webhook(desk)
    agents(desk, chat, one="running")
    turn(desk, chat, "A subagent looks into it.")
    assert chat in desk.webhooks.runs
    agents(desk, chat, one="cancelled")
    spin_until(desk.app, lambda: chat not in desk.webhooks.runs, timeout=10)
    assert desk.webhooks.history[hook]["status"] == "done"


def test_an_engine_that_ends_under_its_subagents_fails_the_run(desk):
    hook, chat = webhook(desk)
    agents(desk, chat, one="running")
    turn(desk, chat, "A subagent looks into it.")
    desk.receive(chat, {"type": "worker_exit"})
    spin_until(desk.app, lambda: chat not in desk.webhooks.runs, timeout=10)
    assert desk.webhooks.history[hook]["status"] == "failed"


def test_the_next_block_of_a_scheme_gets_what_the_subagents_found(desk):
    made = desk.schemes.save({"name": "Two", "project": str(desk.project), "blocks": [{"id": "a", "name": "Reviewer", "start": True, "subagents": True}, {"id": "b", "name": "Writer"}],
                              "links": [{"from": "a", "to": "b"}]})
    run = desk.schemes.runs[desk.schemes.start(made["id"], "Review the cart")["run"]]
    chat = run["chats"]["a"]
    agents(desk, chat, one="running")
    turn(desk, chat, "A subagent looks into it, I will report when it is done.")
    assert run["current"]["block"] == "a" and "b" not in run["chats"]
    report(desk, chat, "one", "The discount is taken twice.")
    assert run["current"]["block"] == "b"
    assert "The discount is taken twice." in desk.sessions[run["chats"]["b"]]["messages"][0]["text"]


def test_the_queue_goes_on_after_the_subagents(desk):
    for text in ("First", "Second"):
        desk.queue.action({"action": "add", "text": text, "folder": str(desk.project)})
    desk.queue.action({"action": "start"})
    first, second = desk.queue.tasks
    agents(desk, first["chat"], one="running")
    turn(desk, first["chat"], "A subagent looks into it.")
    assert first["status"] == "running" and second["status"] == "waiting"
    report(desk, first["chat"], "one", "Done.")
    assert first["status"] == "done" and second["status"] == "running"
    # Its engine ends while a subagent works: the task does not wait for ever.
    agents(desk, second["chat"], two="running")
    turn(desk, second["chat"], "Another one looks into it.")
    desk.receive(second["chat"], {"type": "worker_exit"})
    spin_until(desk.app, lambda: second["status"] != "running", timeout=10)
