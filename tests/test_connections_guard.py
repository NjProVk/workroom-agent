"""Saved connections and what they must not let happen: a closed file in the wrong engine, a file of settings that breaks
the app, work that goes to a cloud because its server was deleted, a key on another port, a server that sends elsewhere."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.lock_desk import LockedFiles
from sim_gui.services import settings_transfer
from sim_gui.services.settings import DEFAULTS, SECRET_KEYS, Settings
from test_connections import LOCAL, ROUTER, chats, finish  # noqa: F401 (fixture)
from test_locks_bypasses import PHRASE
from test_qt_bridge import bridge_with_chat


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


# A file with anything in it ----------------------------------------------------------------------------------------------
WRONG = {"context_auto": "yes", "model_context_tokens": "a lot", "ollama_host": "file:///C:/x", "api_provider": 7, "model": 12, "reasoning_effort": "huge",
         "sampling": [1], "sampling_extra": "{no", "openrouter_order": "groq", "openrouter_sort": None, "llama_slots": "on", "slot_save_min_tokens": float("inf"),
         "model_silence_timeout": -5, "use_think": 2}
ADDRESSES = ["file:///C:/x", "javascript:alert(1)", "https://user:word@evil.example/v1", "https://api.openai.com@evil.example/v1", 8080, "nonsense",
             "http://", "http://a b/v1", "http://[::1", "http://host:99999/v1", "https://good.example\\@evil.example/v1", ["http://a"], None]


def file_of(*rows):
    return {"format": settings_transfer.FORMAT, "version": 1, "settings": {"connections": [
        {"id": f"r{number}", "name": f"Row {number}", "values": values} for number, values in enumerate(rows)]}}


@pytest.mark.parametrize("wrong", [{key: value} for key, value in WRONG.items()] + [{"ollama_host": value} for value in ADDRESSES], ids=str)
def test_a_row_of_a_file_is_checked_as_save_checks_it(tmp_path, wrong):
    _app, bridge, _chat = bridge_with_chat(tmp_path, {"ollama_host": LOCAL, "model": "mine"})
    try:
        good = {"ollama_host": "https://good.example/v1", "model": "g", "context_auto": False, "model_context_tokens": 8192}
        taken = bridge.take_settings(file_of({**good, "ollama_host": "https://bad.example/v1", "model": "b", **wrong}, good), {"connections"})
        assert [row["name"] for row in bridge.settings.public()["connections"]][1:] == ["Row 1"] and taken["skipped"] == ["Row 0"]
        with pytest.raises((ValueError, OverflowError)):
            bridge.settings.save_connection("By hand", {**good, **wrong})
        bridge.settings.keep()
        assert len(Settings(bridge.settings.directory).public()["connections"]) == 2
    finally:
        bridge.close()


def test_an_import_that_fails_leaves_the_connections_as_they_were(tmp_path):
    _app, bridge, _chat = bridge_with_chat(tmp_path, {"ollama_host": LOCAL, "model": "mine"})
    try:
        data = file_of({"ollama_host": "https://good.example/v1", "model": "g"})
        data["settings"]["model_context_tokens"] = 1  # too few: refused as a whole
        with pytest.raises(ValueError):
            bridge.take_settings(data, {"connections", "server"})
        assert len(bridge.settings.values["connections"]) == 1
    finally:
        bridge.close()


def test_a_file_on_the_disk_with_wrong_values_starts_the_app_and_is_kept_aside(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"ollama_host": ROUTER, "model": "a/b", "api_key": PHRASE})
    settings.save({"ollama_host": LOCAL, "model": "m"})
    kept = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    router = next(row for row in kept["connections"] if row["values"]["ollama_host"] == ROUTER)
    router["values"].update(WRONG)
    kept["connections"] += [5, None, {"id": 3}, {"id": "x", "values": []}, {"id": "y", "values": {"ollama_host": "http://ok.example/v1"}, "name": ["n"], "window": "big"}]
    kept.update(model_context_tokens="a lot", sampling="hot")
    text = json.dumps(kept)
    (tmp_path / "settings.json").write_text(text, encoding="utf-8")
    again = Settings(tmp_path)
    assert again.values["model_context_tokens"] == DEFAULTS["model_context_tokens"] and again.values["sampling"] == {}
    rows = {row["id"]: row for row in again.public()["connections"]}
    assert rows[router["id"]]["host"] == "" and not rows[router["id"]]["has_key"] and rows["y"]["host"] == "http://ok.example/v1"
    assert (tmp_path / "settings.json.damaged").read_text(encoding="utf-8") == text
    again.save({"language": "en"})  # and goes on being saved
    Settings(tmp_path).public()


ODD = [5, "x", None, [], {}, [5], [None], ["x"], [{}], {"a": 1}, True, 1.5]


@pytest.mark.parametrize("key", sorted({*DEFAULTS, *SECRET_KEYS} - {"engine_path"}))
def test_no_value_of_any_setting_stops_the_app(tmp_path, key):
    for number, value in enumerate(ODD):
        folder = tmp_path / str(number)
        folder.mkdir()
        (folder / "settings.json").write_text(json.dumps({"ollama_host": LOCAL, "model": "m", "defaults_seen": 4, key: value}), encoding="utf-8")
        Settings(folder).public()
