"""Saved connections and what they must not let happen: a closed file in the wrong engine, a file of settings that breaks
the app, work that goes to a cloud because its server was deleted, a key on another port, a server that sends elsewhere."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.lock_desk import LockedFiles
from test_connections import LOCAL, ROUTER, chats, finish  # noqa: F401 (fixture)


# Which model hears it: the locks -----------------------------------------------------------------------------------------
@pytest.fixture
def closed(chats):  # noqa: F811
    """A chat at the cloud at work, with a closed file in its project; written: what its engine was told."""
    chats.settings.values["locks_enabled"] = True
    mine, written = chats.chat, []
    project = Path(mine["project"])
    (project / "secret.txt").write_text("PLUM-7741", encoding="utf-8")
    (project / "open.txt").write_text("nothing", encoding="utf-8")
    chats.lock_desk.list(project).set_rules([{"rule": "secret.txt"}])

    def at(connection, **chosen):
        chats.pick_model({"id": mine["id"], "connection": connection})
        chats.send_message({"id": mine["id"], "text": "work", **chosen})
        process = chats.processes[mine["id"]]
        process.write = process.send = lambda row: written.append(row)
        process.alive = lambda: True
        process.ready = True
        mine["status"] = "running"
        return mine
    chats.at, chats.written = at, written
    return chats


def told(bridge):
    return "PLUM-7741" in json.dumps(bridge.written, default=str)


def attach(bridge, **more):
    return bridge.send_message({"id": bridge.chat["id"], "text": "and this", "attachments": ["secret.txt"], **more})


def test_a_file_sent_meanwhile_is_judged_by_the_model_that_answers(closed):
    closed.at(closed.router)
    closed.pick_model({"id": closed.chat["id"], "connection": closed.strata})  # from the next answer on
    with pytest.raises(LockedFiles):
        attach(closed)
    assert not told(closed)
    attach(closed, locks_agreed=True)
    assert told(closed) and closed.written[-1]["locks_sent"] == ["secret.txt"]


def test_the_same_with_another_server_in_the_settings(closed):
    """Without a connection picked in the chat: the settings go to the model at home while the cloud answers."""
    closed.connection_action("connection_use", {"connection": closed.router})
    closed.chat.pop("picked", None)
    closed.send_message({"id": closed.chat["id"], "text": "work"})
    closed.chat["status"] = "running"
    closed.processes[closed.chat["id"]].write = closed.written.append
    closed.connection_action("connection_use", {"connection": closed.strata})
    with pytest.raises(LockedFiles):
        attach(closed)
    assert not told(closed)


def test_a_project_closed_meanwhile_and_the_badge_go_by_the_model_that_answers(closed):
    closed.at(closed.router)
    closed.pick_model({"id": closed.chat["id"], "connection": closed.strata})
    assert closed.model_place({"id": closed.chat["id"]}) == {"own": False}
    closed.lock_desk.list(closed.chat["project"]).set_home(on=True)
    with pytest.raises(ValueError, match="lockedProject"):
        closed.send_message({"id": closed.chat["id"], "text": "go on"})
    finish(closed, closed.chat)
    assert closed.model_place({"id": closed.chat["id"]}) == {"own": True}


@pytest.mark.parametrize("more", [{"automatic": True}, {"background": "stay"}])
def test_an_engine_kept_for_a_subagent_is_the_one_that_hears(closed, more):
    mine = closed.at(closed.router)
    finish(closed, mine)
    mine["subagents"] = {"s": {"id": "s", "name": "worker", "status": "running", "messages": []}}
    closed.pick_model({"id": mine["id"], "connection": closed.strata})
    with pytest.raises(LockedFiles):
        attach(closed, **more)
    assert not told(closed) and mine["subagents"]["s"]["status"] == "running"
    # The work stopped, the message goes to the model that was picked.
    count = len(closed.started)
    attach(closed, background="stop")
    assert len(closed.started) == count + 1 and closed.started[-1][1]["ollama_host"] == LOCAL and mine["subagents"]["s"]["status"] == "interrupted"


def test_the_fallback_model_is_the_one_that_hears(closed):
    values = closed.settings.values
    values.update(external_agents=[{"id": "f", "name": "Cloud", "host": "https://cloud.example/v1", "model": "c"}], fallback_model="f")
    mine = closed.at(closed.strata)
    finish(closed, mine)
    closed.fallback_chats = {mine["id"]}
    with pytest.raises(LockedFiles):
        attach(closed)
    assert not told(closed)


def test_a_file_given_to_a_model_at_home_does_not_go_to_a_cloud_after_it(closed):
    """No question there: the model is the user's own. But the words are in the chat from then on."""
    mine = closed.at(closed.strata)
    attach(closed)
    assert told(closed) and closed.written[-1]["locks_given"] == ["secret.txt"] and not closed.written[-1]["locks_sent"]
    assert mine["locks_read"] == ["secret.txt"]
    finish(closed, mine)
    with pytest.raises(ValueError, match="lockedChat"):
        closed.pick_model({"id": mine["id"], "connection": closed.router})
    closed.settings.values.update(external_agents=[{"id": "f", "name": "Cloud", "host": "https://cloud.example/v1", "model": "c"}], fallback_model="f")
    closed.fallback_chats = {mine["id"]}
    assert "fallback_profile" not in closed.engine_options(mine, {})


def test_a_file_that_is_open_stops_nobody(closed):
    mine = closed.at(closed.router)
    closed.send_message({"id": mine["id"], "text": "this", "attachments": ["open.txt"]})
    assert closed.written[-1]["type"] == "inject" and not closed.written[-1]["locks_sent"] and "locks_read" not in mine
