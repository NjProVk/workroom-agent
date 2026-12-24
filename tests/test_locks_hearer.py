"""Which model hears a message with a closed file in it: the one that answers, whatever Settings say by then."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.lock_desk import LockedFiles
from test_qt_bridge import bridge_with_chat

CLOUD = {"ollama_host": "https://openrouter.ai/api/v1", "api_provider": "openrouter", "model": "some/model"}
HOME = {"ollama_host": "http://127.0.0.1:11434", "api_provider": "ollama", "model": "home"}
FALLBACK = {"external_agents": [{"id": "f", "name": "Cloud", "host": "https://cloud.example/v1", "model": "c"}], "fallback_model": "f"}


@pytest.fixture
def closed(tmp_path, monkeypatch):
    """A chat with a closed file in its project; written: what its engines were told."""
    from sim_gui.engine.process import AgentProcess
    written = []
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr(AgentProcess, "alive", lambda self: True)
    monkeypatch.setattr(AgentProcess, "write", lambda self, row: written.append(row))
    monkeypatch.setattr(AgentProcess, "send", lambda self, row: written.append(row))
    _app, bridge, chat = bridge_with_chat(tmp_path, {"engine_ready": False})
    bridge.settings.values["locks_enabled"] = True
    project = Path(chat["project"])
    (project / "secret.txt").write_text("PLUM-7741", encoding="utf-8")
    (project / "open.txt").write_text("nothing", encoding="utf-8")
    bridge.lock_desk.list(project).set_rules([{"rule": "secret.txt"}])
    bridge.chat, bridge.written = chat, written

    def at(server):
        bridge.settings.save(server)
        bridge.send_message({"id": chat["id"], "text": "work"})
        bridge.processes[chat["id"]].ready = True
        chat["status"] = "running"
    bridge.at = at
    yield bridge
    bridge.close()


def told(bridge):
    return "PLUM-7741" in json.dumps(bridge.written, default=str)


def attach(bridge, **more):
    return bridge.send_message({"id": bridge.chat["id"], "text": "and this", "attachments": ["secret.txt"], **more})


def finish(bridge):
    bridge.receive(bridge.chat["id"], {"type": "turn_finished"})
    bridge.chat["status"] = "idle"


def test_a_file_sent_meanwhile_is_judged_by_the_model_that_answers(closed):
    closed.at(CLOUD)
    closed.settings.save(HOME)  # from the next answer on
    assert closed.model_place({"id": closed.chat["id"]}) == {"own": False}
    with pytest.raises(LockedFiles):
        attach(closed)
    assert not told(closed)
    attach(closed, locks_agreed=True)
    assert told(closed) and closed.written[-1]["locks_sent"] == ["secret.txt"]
    closed.lock_desk.list(closed.chat["project"]).set_home(on=True)
    with pytest.raises(ValueError, match="lockedProject"):
        closed.send_message({"id": closed.chat["id"], "text": "go on"})
    finish(closed)
    assert closed.model_place({"id": closed.chat["id"]}) == {"own": True}


@pytest.mark.parametrize("more", [{"automatic": True}, {"background": "stay"}])
def test_an_engine_kept_for_a_subagent_is_the_one_that_hears(closed, more):
    closed.at(CLOUD)
    finish(closed)
    closed.chat["subagents"] = {"s": {"id": "s", "name": "worker", "status": "running", "messages": []}}
    closed.settings.save(HOME)
    engine = closed.processes[closed.chat["id"]]
    with pytest.raises(LockedFiles):
        attach(closed, **more)
    assert not told(closed) and closed.chat["subagents"]["s"]["status"] == "running" and closed.processes[closed.chat["id"]] is engine
    # The work stopped, the message goes to the model chosen since.
    attach(closed, background="stop")
    assert told(closed) and closed.process_options[closed.chat["id"]]["ollama_host"] == HOME["ollama_host"]
    assert closed.chat["subagents"]["s"]["status"] == "interrupted" and closed.written[-1]["locks_given"] == ["secret.txt"]


def test_the_fallback_model_is_the_one_that_hears(closed):
    closed.at(HOME)
    finish(closed)
    closed.settings.values.update(FALLBACK)
    closed.fallback_chats = {closed.chat["id"]}
    with pytest.raises(LockedFiles):
        attach(closed)
    assert not told(closed)


def test_a_file_given_to_a_model_at_home_does_not_go_to_a_cloud_after_it(closed):
    """No question there: the model is the user's own. But the words are in the chat from then on."""
    closed.at(HOME)
    attach(closed)
    assert told(closed) and closed.written[-1]["locks_given"] == ["secret.txt"] and not closed.written[-1]["locks_sent"]
    assert closed.chat["locks_read"] == ["secret.txt"]
    finish(closed)
    closed.settings.save(CLOUD)
    with pytest.raises(ValueError, match="lockedChat"):
        closed.send_message({"id": closed.chat["id"], "text": "go on"})
    closed.settings.save(HOME)
    closed.settings.values.update(FALLBACK)
    closed.fallback_chats = {closed.chat["id"]}
    assert "fallback_profile" not in closed.engine_options(closed.chat, {})


def test_a_file_that_is_open_stops_nobody(closed):
    closed.at(CLOUD)
    closed.send_message({"id": closed.chat["id"], "text": "this", "attachments": ["open.txt"]})
    assert closed.written[-1]["type"] == "inject" and not closed.written[-1]["locks_sent"] and "locks_read" not in closed.chat
