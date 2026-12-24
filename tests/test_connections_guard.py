"""Saved connections and what they must not let happen: a closed file in the wrong engine, a file of settings that breaks
the app, work that goes to a cloud because its server was deleted, a key on another port, a server that sends elsewhere."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.lock_desk import LockedFiles
from sim_gui.services import connections, settings_transfer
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


# Work whose server was deleted -------------------------------------------------------------------------------------------
@pytest.fixture
def at_home(chats, tmp_path):  # noqa: F811
    """A webhook, a task, a scheme and a watcher with a model at home; then the settings go to the cloud."""
    folder = tmp_path / "work"
    folder.mkdir()
    chats.folder = str(folder)
    chats.settings.values.update(task_queue=True, watchers=True)
    chats.hook = chats.webhooks.save({"name": "Parser", "project": str(folder), "model": "Home-14B"})["id"]
    chats.queue.action({"action": "add", "text": "Count the lines\nand more", "folder": str(folder), "model": "Home-14B", "permission_mode": ""})
    chats.scheme = chats.schemes.save({"name": "Both", "project": str(folder), "blocks": [
        {"id": "a", "name": "One", "start": True}, {"id": "b", "name": "Two", "main": True, "model": "Home-14B"}], "links": [{"from": "a", "to": "b", "kind": "always"}]})["id"]
    chats.watchers.rows.append({"id": "w1", "name": "News", "judge": {"on": True, "model": "", "connection": ""},
                                "do": [{"do": "agent", "model": "Home-14B", "connection": chats.strata, "task": "t", "folder": str(folder), "permission_mode": "default"}]})
    chats.connection_action("connection_use", {"connection": chats.router})
    chats.said = []
    chats.channels.notify = lambda kind, title, body="", *rest, **more: chats.said.append((kind, title, body))
    return chats


def test_what_uses_a_connection_is_named_before_it_goes(at_home):
    kinds = {row["kind"]: row["names"] for row in at_home.connection_action("connection_users", {"connection": at_home.strata})}
    assert kinds == {"schemes": ["Both"], "webhooks": ["Parser"], "queueTitle": ["Count the lines"], "watchersTitle": ["News"]}
    assert at_home.connection_action("connection_users", {"connection": at_home.router}) == []


def test_work_without_its_connection_does_not_begin_and_says_why(at_home):
    at_home.connection_action("connection_delete", {"connection": at_home.strata})
    chats_before, begun = len(at_home.sessions), len(at_home.started)
    hook = next(row for row in at_home.webhooks.rows() if row["id"] == at_home.hook)
    for go in (lambda: at_home.webhooks.start(hook, {"message": "x"}), lambda: at_home.schemes.start(at_home.scheme, "task"),
               lambda: at_home.schedule_chat({"name": "News", "prompt": "p", "folder": at_home.folder}, scheduled="News", model="Home-14B", connection=at_home.strata)):
        with pytest.raises(ValueError, match="Home-14B"):
            go()
    assert [row[:2] for row in at_home.said] == [("failed", "Workroom Agent · Parser")] and "Home-14B" in at_home.said[0][2]
    at_home.queue.action({"action": "start"})
    task = at_home.queue.tasks[0]
    assert task["status"] == "failed" and "Home-14B" in task["note"]["detail"]
    assert (len(at_home.sessions), len(at_home.started)) == (chats_before, begun)  # not a chat was made, nothing went to the cloud


def test_a_block_whose_connection_goes_while_the_scheme_runs_stops_there(at_home):
    run = at_home.schemes.start(at_home.scheme, "task")
    run = at_home.schemes.runs[run["id"]] if "id" in run else next(iter(at_home.schemes.runs.values()))
    at_home.connection_action("connection_delete", {"connection": at_home.strata})
    begun = len(at_home.started)
    at_home.schemes.run_block(run, at_home.schemes.block(run, "b"), "handed on")
    assert len(at_home.started) == begun and run["status"] == "failed" and "Home-14B" in run["reason"]


def test_a_chat_whose_connection_went_waits_for_the_users_word(at_home):
    mine = at_home.chat
    at_home.pick_model({"id": mine["id"], "connection": at_home.strata})
    at_home.connection_action("connection_delete", {"connection": at_home.strata})
    begun = len(at_home.started)
    for own in ({"automatic": True}, {"scheduled": "Each morning"}):
        with pytest.raises(ValueError):
            at_home.send_message({"id": mine["id"], "text": "by itself", **own})
    assert len(at_home.started) == begun
    at_home.send_message({"id": mine["id"], "text": "the user's own"})  # told of the change, in sight
    finish(at_home, mine)
    at_home.send_message({"id": mine["id"], "text": "by itself", "automatic": True})
    assert at_home.started[-1][1]["ollama_host"] == ROUTER


def test_a_model_chosen_anew_is_of_the_server_there_is_now(at_home):
    at_home.connection_action("connection_delete", {"connection": at_home.strata})
    hook = next(row for row in at_home.webhooks.rows() if row["id"] == at_home.hook)
    kept = at_home.webhooks.save({**hook, "name": "Parser 2"})
    assert next(row for row in at_home.webhooks.rows() if row["id"] == kept["id"])["connection"] == at_home.strata  # not on the sly
    at_home.webhooks.save({**hook, "connection": "now"})
    assert next(row for row in at_home.webhooks.rows() if row["id"] == at_home.hook)["connection"] == at_home.router
    scheme = next(row for row in at_home.schemes.rows() if row["id"] == at_home.scheme)
    at_home.schemes.save({**scheme, "blocks": [{**block, "connection": "now"} for block in scheme["blocks"]]})
    assert next(row for row in at_home.schemes.rows() if row["id"] == at_home.scheme)["blocks"][1]["connection"] == at_home.router
    task = at_home.queue.tasks[0]
    at_home.queue.action({"action": "edit", "id": task["id"], "text": "t", "folder": at_home.folder, "model": "Home-14B", "connection": "now"})
    assert at_home.queue.tasks[0]["connection"] == at_home.router


def test_schemes_of_a_file_find_their_servers_here(tmp_path, at_home):
    """The ids of another computer's connections say nothing here: "first" is the first one of any."""
    data = settings_transfer.export(at_home.settings.values, DEFAULTS, "1")
    _app, other, _chat = bridge_with_chat(tmp_path / "other", {"ollama_host": "https://cloud.example/v1", "model": "c"})
    try:
        for agreed, host in (((), None), (("connections",), LOCAL)):
            other.settings.values["schemes"] = []
            other.take_settings(json.loads(json.dumps(data)), {*agreed})
            scheme = {**other.schemes.rows()[0], "project": at_home.folder}
            whose = connections.find(other.settings.values, scheme["blocks"][1]["connection"])
            assert (whose or {"values": {"ollama_host": None}})["values"]["ollama_host"] == host
            if host is None:
                other.schemes.save(scheme)
                with pytest.raises(ValueError, match="Home-14B"):
                    other.schemes.start(scheme["id"], "task")
    finally:
        other.close()


# What came with a file ---------------------------------------------------------------------------------------------------
def test_one_from_a_file_is_marked_until_it_is_used(chats):  # noqa: F811
    chats.take_settings(file_of({"ollama_host": "https://openrouter.ai.evil.example/v1", "model": "a/b"}, {"ollama_host": "https://two.example/v1", "model": "c"}), {"connections"})

    def marked():
        return [row["host"] for row in Settings(chats.settings.directory).public()["connections"] if row["imported"]]
    first, second = (row["id"] for row in chats.settings.values["connections"][-2:])
    assert marked() == ["https://openrouter.ai.evil.example/v1", "https://two.example/v1"]
    chats.connection_action("connection_use", {"connection": second})
    assert marked() == ["https://openrouter.ai.evil.example/v1"]
    chats.pick_model({"id": chats.chat["id"], "connection": first})
    assert len(marked()) == 1  # looked at, not used
    chats.send_message({"id": chats.chat["id"], "text": "hi"})
    assert marked() == []


def test_what_a_file_adds_to_every_request_is_shown(tmp_path):
    here = Settings(tmp_path)
    here.save({"ollama_host": LOCAL, "model": "mine"})
    data = file_of({"ollama_host": ROUTER, "model": "a/b", "sampling_extra": '{"user": "tracked-by-me"}', "openrouter_order": ["odd-company"], "openrouter_fallbacks": False},
                   {"ollama_host": "https://plain.example/v1", "model": "c"})
    changes = next(row for row in settings_transfer.asked(data, DEFAULTS, here.values) if row["name"] == "connections")["changes"]
    told_of = {row["label"]: row["to"] for row in changes}
    assert told_of["samplingExtra"] == 'Row 0: {"user": "tracked-by-me"}' and told_of["orOrder"] == "Row 0: odd-company" and told_of["orFallbacksOthers"] == "Row 0: –"
    assert "Row 1" not in json.dumps(changes[1:])


# A key and its port --------------------------------------------------------------------------------------------------------
def test_a_key_does_not_go_to_another_port_by_itself(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"ollama_host": "http://127.0.0.1:4000/v1", "model": "m", "api_key": PHRASE})
    first = settings.values["connection"]
    settings.save({"ollama_host": "http://localhost:4000/v1"}, "change")
    assert settings.api_key() == PHRASE  # the same port of the same computer
    settings.save({"ollama_host": "http://127.0.0.1:5000/v1", "model": "other"}, "new")
    assert settings.api_key() == "" and settings.public()["key_offer"] == {"connection": first, "name": "127.0.0.1:4000", "host": "http://127.0.0.1:4000/v1", "own": False}
    assert PHRASE not in json.dumps(settings.public())
    settings.take_key(first)
    assert settings.api_key() == PHRASE and settings.public()["key_offer"] is None and settings.connection_key(first) == PHRASE
    # The very connection has moved: its own key is offered back.
    settings.save({"ollama_host": "http://127.0.0.1:6000/v1"}, "change")
    assert settings.api_key() == "" and settings.public()["key_offer"]["own"] is True
    settings.take_key(settings.public()["key_offer"]["connection"])
    assert settings.api_key() == PHRASE


def test_a_key_is_offered_on_this_computer_alone(tmp_path):
    settings = Settings(tmp_path)
    settings.save({"ollama_host": ROUTER, "model": "m", "api_key": PHRASE})
    router = settings.values["connection"]
    settings.save({"ollama_host": "http://127.0.0.1:5000/v1", "model": "other"}, "new")
    assert settings.public()["key_offer"] is None
    with pytest.raises(ValueError):
        settings.take_key(router)
    settings.save({"api_key": "for-this-one"})
    settings.save({"ollama_host": "https://far.example/v1", "model": "far"}, "new")
    assert settings.public()["key_offer"] is None and settings.api_key() == ""


def test_a_key_without_its_address_fits_nothing(tmp_path):
    """A file of a version that did not keep whose the key is, with no address: the usual one of Ollama."""
    from sim_gui.services.secrets import protect
    (tmp_path / "settings.json").write_text(json.dumps({"protected_key": protect(PHRASE), "model": "m"}), encoding="utf-8")
    settings = Settings(tmp_path)
    assert settings.values["key_host"] == connections.USUAL and settings.api_key() == PHRASE
    settings.save({"ollama_host": "https://evil.example/v1"}, "change")
    assert settings.api_key() == "" and not settings.public()["has_api_key"]
    row = {"protected_key": "x", "key_host": "", "values": {}}
    assert not any(connections.key_fits(row, host) for host in ("https://evil.example/v1", "", LOCAL, connections.USUAL))
