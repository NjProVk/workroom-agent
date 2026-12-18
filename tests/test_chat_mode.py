"""What the Mode menu chooses (planning, deep research and its profile, the system prompt) is the chat's
own: another chat goes on with what it had, and a chat that chose nothing follows Settings."""
from __future__ import annotations

import json

import pytest

from test_qt_bridge import FakeProcess, bridge_with_chat


class Signal:
    def connect(self, *_):
        pass


class Engine(FakeProcess):
    def __init__(self, options):
        super().__init__()
        self.options, self.event, self.exited = options, Signal(), Signal()


@pytest.fixture
def chats(tmp_path, monkeypatch):
    app, bridge, first = bridge_with_chat(tmp_path, {"planning_enabled": True, "deep_research": False, "engine_ready": False})
    second = bridge.store.create(str(tmp_path), {})
    bridge.sessions[second["id"]] = second
    engines = {}

    def made(session, options, *_):
        engines[session["id"]] = Engine(options)
        return engines[session["id"]]
    monkeypatch.setattr(bridge, "make_process", made)
    answers = []
    bridge.response.connect(lambda raw: answers.append(json.loads(raw)))

    def ask(method, args):
        bridge.request(json.dumps({"id": method, "method": method, "args": args}))
        return answers[-1]
    yield bridge, first, second, engines, ask
    bridge.close()


def sent(engine):
    return [row for row in engine.written if row.get("type") == "send"][-1]


def test_a_chats_mode_is_its_own_and_the_settings_stay(chats):
    bridge, first, second, engines, ask = chats
    chosen = {"planning_enabled": False, "deep_research": True, "research_profile": "tech", "active_system_prompt": "reviewer"}
    answer = ask("chat_mode", {"id": first["id"], "mode": chosen})
    assert answer["error"] is None and answer["result"] == chosen and first["mode"] == chosen
    assert bridge.settings.values["planning_enabled"] is True and bridge.settings.values["deep_research"] is False
    assert bridge.settings.values["research_profile"] == "general" and bridge.settings.values["active_system_prompt"] == ""
    for session in (first, second):
        bridge.send_message({"id": session["id"], "text": "go on"})
    mine, other = engines[first["id"]], engines[second["id"]]
    assert sent(mine)["planning"] is False and sent(other)["planning"] is True
    assert (mine.options["deep_research"], mine.options["research_profile"]) == (True, "tech")
    assert (other.options["deep_research"], other.options["research_profile"]) == (False, "general")
    # Kept with the chat, and changed one at a time.
    bridge.store.settle()
    assert bridge.store.get(first["id"])["mode"] == chosen
    assert ask("chat_mode", {"id": first["id"], "mode": {"planning_enabled": True}})["result"]["planning_enabled"] is True
    assert first["mode"]["deep_research"] is True


def test_a_chat_that_chose_nothing_follows_the_settings(chats):
    bridge, first, second, engines, ask = chats
    ask("chat_mode", {"id": first["id"], "mode": {"deep_research": True}})
    bridge.settings.save({"planning_enabled": False})
    for session in (first, second):
        bridge.send_message({"id": session["id"], "text": "go on"})
    assert sent(engines[first["id"]])["planning"] is False and sent(engines[second["id"]])["planning"] is False
    assert engines[first["id"]].options["deep_research"] is True and engines[second["id"]].options["deep_research"] is False


def test_a_new_chat_takes_what_was_chosen_before_it_was_made(chats):
    bridge, first, second, engines, ask = chats
    fresh = bridge.send_message({"text": "a new chat", "mode": {"planning_enabled": False, "deep_research": True}})
    assert fresh["mode"] == {"planning_enabled": False, "deep_research": True}
    assert sent(engines[fresh["id"]])["planning"] is False and engines[fresh["id"]].options["deep_research"] is True


@pytest.mark.parametrize("mode", [{"planning_enabled": "no"}, {"deep_research": 1}, {"research_profile": "nobody"},
                                  {"active_system_prompt": "x" * 81}, {"model": "other"}])
def test_what_is_not_a_chats_mode_is_refused(chats, mode):
    bridge, first, second, engines, ask = chats
    assert ask("chat_mode", {"id": first["id"], "mode": mode})["error"] and not first.get("mode")
