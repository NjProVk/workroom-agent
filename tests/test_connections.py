"""Saved connections (services/connections.py): each with its server, its key and what goes with the server; a switch
overwrites none of them, and every chat keeps to its own."""
from __future__ import annotations

import json

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.services import connections, settings_transfer
from sim_gui.services.settings import DEFAULTS, Settings
from test_qt_bridge import bridge_with_chat, spin_until
from test_worker_integration import FixtureAPI, api  # noqa: F401 (fixture)

ROUTER, LOCAL, CLAUDE = "https://openrouter.ai/api/v1", "http://127.0.0.1:47831/v1", "https://api.anthropic.com/v1"


def told(settings):
    return [(row["name"], row["model"], row["host"], row["has_key"]) for row in settings.public()["connections"]]


def two(folder, **more):
    """OpenRouter with a key, then Strata without one, which is in use."""
    settings = Settings(folder)
    settings.save({"ollama_host": ROUTER, "api_provider": "openrouter", "model": "qwen/qwen4-coder", "api_key": "sk-router",
                   "sampling": {"temperature": 0.3}, "openrouter_order": ["groq"], "reasoning_effort": "high", **more})
    settings.save({"ollama_host": LOCAL, "api_provider": "strata", "model": "Qwen4-35B"})
    return settings


def ids(settings):
    return {row["name"]: row["id"] for row in settings.values["connections"]}


# What was there before ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("values, name", [
    ({"ollama_host": ROUTER, "api_provider": "auto", "model": "a/b"}, "OpenRouter"), ({"ollama_host": CLAUDE, "model": "claude"}, "Claude"),
    ({"ollama_host": "http://127.0.0.1:11434", "model": "q"}, "Ollama"), ({"ollama_host": LOCAL, "api_provider": "strata", "model": "q"}, "Strata"),
    ({"ollama_host": "http://127.0.0.1:8080/v1", "api_provider": "llamacpp", "model": "q"}, "llama.cpp"),
    ({"ollama_host": "http://10.0.0.5:9000/v1", "model": "q"}, "10.0.0.5:9000")])
def test_the_connection_of_an_earlier_version_becomes_the_first(tmp_path, values, name):
    from sim_gui.services.secrets import protect
    old = {**{key: value for key, value in DEFAULTS.items() if key not in {"connections", "connection", "env_key_host"}}, **values,
           "protected_key": protect("sk-old"), "key_host": values["ollama_host"], "permission_mode": "acceptEdits",
           "webhook_hooks": [{"id": "h", "model": "a/b"}, {"id": "g", "model": ""}],
           "schemes": [{"id": "s", "blocks": [{"id": "b", "model": "a/b", "advanced": {}, "helpers": [{"id": "c", "model": "x", "profile": "p"}]}]}]}
    (tmp_path / "settings.json").write_text(json.dumps(old), encoding="utf-8")
    settings = Settings(tmp_path)
    assert told(settings) == [(name, values["model"], values["ollama_host"], True)] and settings.api_key() == "sk-old"
    assert all(settings.values[key] == value for key, value in values.items()) and settings.values["permission_mode"] == "acceptEdits"
    # The models named elsewhere are that connection's: they are asked of it after a switch too.
    first = settings.values["connection"]
    assert [row.get("connection") for row in settings.values["webhook_hooks"]] == [first, None]
    block = settings.values["schemes"][0]["blocks"][0]
    assert block["connection"] == first and "connection" not in block["helpers"][0]
    settings.keep()
    assert Settings(tmp_path).values["connections"] == settings.values["connections"]
    assert "sk-old" not in json.dumps(settings.public()) and settings.values["protected_key"] not in json.dumps(settings.public())


def test_an_app_not_set_up_yet_has_none(tmp_path, monkeypatch):
    monkeypatch.setattr("sim_gui.services.settings.engine_defaults", lambda _engine: {})
    settings = Settings(tmp_path)
    settings.save({"language": "en"})
    assert settings.public()["connections"] == []
    settings.save({"ollama_host": LOCAL, "api_provider": "strata", "model": "m"})
    assert [row["name"] for row in settings.public()["connections"]] == ["Strata"]


# Switching ------------------------------------------------------------------------------------------------------------
def test_there_and_back_everything_of_the_server_is_as_it_was_and_the_rest_is_left_alone(tmp_path):
    settings = two(tmp_path, permission_mode="acceptEdits", disabled_tools=["run_command"])
    settings.save({"sampling": {"temperature": 1.0}, "llama_slots": True})
    settings.save({"permission_mode": "plan"})
    settings.use_connection(ids(settings)["OpenRouter"])
    values = settings.values
    assert (values["ollama_host"], values["model"], values["sampling"], values["openrouter_order"], values["reasoning_effort"]) == \
        (ROUTER, "qwen/qwen4-coder", {"temperature": 0.3}, ["groq"], "high") and values["llama_slots"] is False
    assert settings.api_key() == "sk-router" and (values["permission_mode"], values["disabled_tools"]) == ("plan", ["run_command"])
    settings.use_connection(ids(settings)["Strata"])
    assert (settings.values["model"], settings.values["sampling"], settings.values["llama_slots"], settings.api_key()) == ("Qwen4-35B", {"temperature": 1.0}, True, "")
    again = Settings(tmp_path)
    assert again.values["connections"] == settings.values["connections"] and again.key_for(ROUTER) == "sk-router"


def test_a_key_is_never_anothers(tmp_path):
    settings = two(tmp_path)
    router, strata = ids(settings)["OpenRouter"], ids(settings)["Strata"]
    assert (settings.connection_key(router), settings.connection_key(strata), settings.api_key()) == ("sk-router", "", "")
    settings.save({"api_key": "local-secret"})
    assert (settings.connection_key(router), settings.connection_key(strata)) == ("sk-router", "local-secret")
    # The user moves this very connection to a server of another owner: its key stays at home.
    settings.save({"ollama_host": "https://models.example.com/v1"}, "change")
    assert settings.api_key() == "" and settings.key_for("https://models.example.com/v1") == "" and len(settings.values["connections"]) == 2
    settings.use_connection(router)
    settings.save({"clear_api_key": True})
    assert settings.connection_key(router) == "" and settings.key_for(ROUTER) == ""


def test_a_key_of_the_environment_stays_with_its_server(tmp_path, monkeypatch):
    monkeypatch.setattr("sim_gui.services.settings.engine_defaults", lambda _engine: {})
    monkeypatch.setenv("AGENT_SIM_API_KEY", "sk-env")
    monkeypatch.delenv("AGENT_SIM_OLLAMA_HOST", raising=False)
    (tmp_path / "settings.json").write_text(json.dumps({"ollama_host": ROUTER, "model": "a/b"}), encoding="utf-8")
    settings = Settings(tmp_path)
    assert settings.environment_key(ROUTER) == "sk-env" and settings.public()["has_api_key"]
    settings.save({"ollama_host": CLAUDE, "model": "claude"})
    assert settings.environment_key(CLAUDE) == "" and not settings.public()["has_api_key"] and settings.environment_key(ROUTER) == "sk-env"


# Nobody's connection is overwritten --------------------------------------------------------------------------------------
def test_an_address_that_comes_from_elsewhere_takes_the_connection_with_that_server_or_a_new_one(tmp_path):
    settings = two(tmp_path)
    before = connections.find(settings.values, ids(settings)["Strata"])["values"]
    settings.save({"ollama_host": ROUTER + "/", "api_provider": "openrouter"})  # the server is known: its key and model come with it
    assert settings.values["model"] == "qwen/qwen4-coder" and settings.api_key() == "sk-router" and len(settings.values["connections"]) == 2
    settings.save({"ollama_host": "http://127.0.0.1:11434/v1", "model": "qwen3"})
    assert [row[0] for row in told(settings)] == ["OpenRouter", "Strata", "Ollama"] and settings.values["openrouter_order"] == [] and settings.api_key() == ""
    assert connections.find(settings.values, ids(settings)["Strata"])["values"] == before
    # The page's word: another one even for a server there is.
    settings.save({"ollama_host": LOCAL, "model": "Other"}, "new")
    assert [row[:2] for row in told(settings)] == [("OpenRouter", "qwen/qwen4-coder"), ("Strata", "Qwen4-35B"), ("Ollama", "qwen3"), ("127.0.0.1:47831", "Other")]


def test_every_other_way_to_another_server_spares_the_connection_in_use(tmp_path, monkeypatch):
    app, bridge, _session = bridge_with_chat(tmp_path, {"ollama_host": ROUTER, "api_provider": "openrouter", "model": "a/b", "api_key": "sk-router"})
    monkeypatch.setattr("sim_gui.services.providers.list_models", lambda *a, **k: {"ok": True, "models": ["only"]})
    try:
        settings, router = bridge.settings, bridge.settings.values["connection"]

        def spared():
            row = connections.find(settings.values, router)
            return (row["values"]["ollama_host"], row["values"]["model"], settings.connection_key(router)) == (ROUTER, "a/b", "sk-router")
        # Model servers and one's own model.
        saved = bridge.server_save({"profile": {"name": "Mine", "engine": "llamacpp", "command": "llama-server -m a.gguf", "url": "http://127.0.0.1:8080/v1", "manual": True}})
        bridge.server_use({"id": saved["id"]})
        spin_until(app, lambda: settings.values["model"] == "only")  # the name of a model it does not have is not kept
        assert settings.values["connection"] != router and spared()
        # The first run's steps, gone through again.
        settings.use_connection(router)
        bridge.finish_setup({"url": CLAUDE, "provider": "anthropic", "model": "claude", "key": "sk-claude"})
        assert settings.api_key() == "sk-claude" and spared()
        # A profile.
        settings.save_profile("On Claude")
        settings.use_connection(router)
        bridge.profile_action("profile_apply", {"id": settings.values["settings_profiles"][0]["id"]})
        assert settings.values["ollama_host"] == CLAUDE and settings.api_key() == "sk-claude" and spared() and len(settings.values["connections"]) == 3
        # A settings file: its server is new here and has no key.
        settings.use_connection(router)
        data = {"format": settings_transfer.FORMAT, "version": 1, "settings": {"ollama_host": "https://api.example.com/v1", "model": "m"}}
        bridge.take_settings(data, {"server"})
        assert settings.values["ollama_host"] == "https://api.example.com/v1" and settings.api_key() == "" and spared()
    finally:
        bridge.close()


def test_the_page_says_whose_a_new_address_is(tmp_path):
    _app, bridge, _session = bridge_with_chat(tmp_path, {"ollama_host": ROUTER, "model": "a/b", "api_key": "sk-router"})
    try:
        def save(**args):
            bridge.request(json.dumps({"id": "s", "method": "save_settings", "args": args}))
        save(ollama_host="https://router.example.com/v1", new_address="change")
        assert [row[2] for row in told(bridge.settings)] == ["https://router.example.com/v1"]
        save(ollama_host=LOCAL, new_address="new", connections=[], connection="x")  # what the page cannot say this way is not heard
        assert [row[2] for row in told(bridge.settings)] == ["https://router.example.com/v1", LOCAL]
    finally:
        bridge.close()


# The list --------------------------------------------------------------------------------------------------------------
def test_one_is_made_of_the_fields_renamed_and_deleted(tmp_path):
    settings = two(tmp_path)
    settings.use_connection(ids(settings)["OpenRouter"])
    settings.save_connection("Cheap", {"model": "a/cheap", "sampling": {}, "permission_mode": "bypassPermissions"})
    assert settings.api_key() == "sk-router" and settings.values["permission_mode"] != "bypassPermissions"  # a copy of the key of the same server
    assert [row[:2] for row in told(settings)] == [("OpenRouter", "qwen/qwen4-coder"), ("Strata", "Qwen4-35B"), ("Cheap", "a/cheap")]
    settings.save_connection("There", {"ollama_host": "https://there.example.com/v1", "model": "t"})
    assert settings.api_key() == ""  # and none for another
    for wrong in ("", "cheap"):
        with pytest.raises(ValueError):
            settings.rename_connection(ids(settings)["Strata"], wrong)
    settings.rename_connection(ids(settings)["Strata"], "  At   home ")
    settings.delete_connection(ids(settings)["There"])  # the one in use: the first of the others takes over
    assert settings.values["ollama_host"] == ROUTER and [row[0] for row in told(settings)] == ["OpenRouter", "At home", "Cheap"]
    settings.delete_connection(ids(settings)["OpenRouter"])
    settings.delete_connection(ids(settings)["At home"])
    assert settings.api_key() == "sk-router"
    with pytest.raises(ValueError):
        settings.delete_connection(ids(settings)["Cheap"])
    with pytest.raises(ValueError):
        settings.save_connection("Bad", {"ollama_host": "nonsense"})
    assert [row[0] for row in told(settings)] == ["Cheap"]


def test_a_settings_file_brings_them_without_keys_and_only_when_ticked(tmp_path):
    there, here = two(tmp_path / "there"), Settings(tmp_path / "here")
    here.save({"ollama_host": LOCAL, "api_provider": "strata", "model": "Qwen4-35B", "api_key": "mine"})
    data = settings_transfer.export(there.values, DEFAULTS, "1")
    assert "sk-router" not in json.dumps(data) and "protected" not in json.dumps(data)
    row = next(row for row in settings_transfer.asked(data, DEFAULTS, here.values) if row["name"] == "connections")
    assert "OpenRouter" in row["changes"][0]["to"] and "protected" not in json.dumps(row)
    assert "connections" not in settings_transfer.read(data, DEFAULTS, here.values)[0]
    rows = connections.taken_from(here.values, settings_transfer.read(data, DEFAULTS, here.values, {"connections"})[0]["connections"])[0]
    assert [row["name"] for row in rows] == ["Strata", "OpenRouter"] and "protected_key" in rows[0] and "protected_key" not in rows[1]


# Chats -----------------------------------------------------------------------------------------------------------------
@pytest.fixture
def chats(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    started = []
    original = AgentProcess.__init__

    def spy(self, session, options, directory, api_key, *rest, **more):
        started.append((session["id"], dict(options), api_key, more.get("secrets") or {}))
        original(self, session, options, directory, api_key, *rest, **more)
    monkeypatch.setattr(AgentProcess, "__init__", spy)
    app, bridge, session = bridge_with_chat(tmp_path, {"ollama_host": ROUTER, "api_provider": "openrouter", "model": "a/b", "api_key": "sk-router"})
    bridge.settings.save({"ollama_host": LOCAL, "api_provider": "strata", "model": "Qwen4-35B"})
    bridge.started, bridge.chat = started, session
    bridge.router, bridge.strata = (ids(bridge.settings)[name] for name in ("OpenRouter", "Strata"))
    yield bridge
    bridge.close()


def finish(bridge, session):
    bridge.receive(session["id"], {"type": "turn_finished"})


def test_a_chat_keeps_its_own_and_another_follows_the_settings(chats):
    mine = chats.chat
    assert chats.pick_model({"id": mine["id"], "connection": chats.router, "model": "a/big"}) == {"connection": chats.router, "model": "a/big"}
    chats.send_message({"id": mine["id"], "text": "one", "model": "a/big"})
    sid, options, key, _secrets = chats.started[-1]
    assert (sid, options["ollama_host"], options["model"], key) == (mine["id"], ROUTER, "a/big", "sk-router") and options["sampling"] == {}
    finish(chats, mine)
    other = chats.send_message({"text": "two"})
    assert (chats.started[-1][1]["ollama_host"], chats.started[-1][1]["model"], chats.started[-1][2]) == (LOCAL, "Qwen4-35B", "")
    finish(chats, other)
    # The settings go to the other server: the chat with a connection of its own hears nothing of it, its engine goes on.
    count = len(chats.started)
    chats.connection_action("connection_save", {"name": "Third", "values": {"ollama_host": CLAUDE, "model": "claude", "api_key": "sk-claude"}})
    chats.send_message({"id": mine["id"], "text": "three"})  # the app's own message, from a phone: no model named
    assert len(chats.started) == count and mine["options"]["model"] == "a/big"
    finish(chats, mine)
    chats.send_message({"id": other["id"], "text": "four"})
    assert (chats.started[-1][0], chats.started[-1][1]["ollama_host"], chats.started[-1][1]["model"], chats.started[-1][2]) == (other["id"], CLAUDE, "claude", "sk-claude")
    # A branch of the chat goes on where it is.
    child = chats.fork_session({"id": mine["id"], "message_id": mine["messages"][0]["id"]})["session"]
    assert chats.chosen_options(child, {})["connection"] == chats.router


def test_how_much_a_model_holds_is_known_once_a_chat_was_answered(chats):
    session = chats.send_message({"text": "hi"})
    session["stats"]["ctx_limit"] = 32768
    finish(chats, session)
    assert {row["name"]: row["window"] for row in chats.settings.public()["connections"]} == {"OpenRouter": 0, "Strata": 32768}
    chats.settings.save({"model": "Another"})
    assert chats.settings.public()["connections"][1]["window"] == 0


def test_a_new_chat_begins_with_what_was_picked_for_it(chats):
    session = chats.send_message({"text": "hi", "connection": chats.router, "model": "a/big"})
    assert session["picked"] == {"connection": chats.router, "model": "a/big"} and chats.started[-1][2] == "sk-router"


def test_another_key_starts_the_engines_of_its_connection_alone(chats):
    mine = chats.chat
    chats.pick_model({"id": mine["id"], "connection": chats.router})
    chats.send_message({"id": mine["id"], "text": "one"})
    finish(chats, mine)
    count = len(chats.started)
    chats.update_configuration({"api_key": "for-strata"})
    chats.send_message({"id": mine["id"], "text": "two"})
    assert len(chats.started) == count
    finish(chats, mine)
    chats.connection_action("connection_use", {"connection": chats.router})
    chats.update_configuration({"api_key": "sk-new"})
    chats.send_message({"id": mine["id"], "text": "three"})
    assert len(chats.started) == count + 1 and chats.started[-1][2] == "sk-new"


def test_a_deleted_connection_is_told_of_and_the_chat_goes_on(chats):
    mine = chats.chat
    chats.pick_model({"id": mine["id"], "connection": chats.router, "model": "a/big"})
    chats.connection_action("connection_delete", {"connection": chats.router})
    said = json.dumps(mine["messages"], ensure_ascii=False)
    assert "connectionGone" in said and "OpenRouter \u2192 Strata" in said and "picked" not in mine
    chats.send_message({"id": mine["id"], "text": "on", "connection": chats.router, "model": "a/big"})  # a page that had not heard
    assert (chats.started[-1][1]["ollama_host"], chats.started[-1][1]["model"], chats.started[-1][2]) == (LOCAL, "Qwen4-35B", "")


def test_a_model_named_in_a_webhook_a_task_or_a_block_stays_its_servers(chats, tmp_path):
    saved = chats.webhooks.save({"name": "Parser", "project": str(tmp_path), "model": "Qwen4-14B"})
    chats.settings.values["task_queue"] = True
    chats.queue.action({"action": "add", "text": "do", "folder": str(tmp_path), "model": "Qwen4-14B", "permission_mode": ""})
    scheme = {"name": "S", "project": str(tmp_path), "blocks": [{"id": "a", "name": "One", "start": True, "model": "Qwen4-14B"}]}
    made = chats.schemes.save(scheme)
    chats.connection_action("connection_use", {"connection": chats.router})
    # Saved again with the same model it is the same server's still.
    chats.webhooks.save({**next(row for row in chats.settings.values["webhook_hooks"] if row["id"] == saved["id"]), "name": "Parser 2"})
    chats.schemes.save({**scheme, "id": made["id"], "name": "S2"})
    assert chats.settings.values["webhook_hooks"][0]["connection"] == chats.queue.tasks[0]["connection"] == chats.strata
    chats.schemes.start(made["id"], "task")
    assert (chats.started[-1][1]["ollama_host"], chats.started[-1][1]["model"], chats.started[-1][2]) == (LOCAL, "Qwen4-14B", "")
    session = chats.send_message({"text": "x", "scheduled": "webhook", "model": "Qwen4-14B", "connection": chats.strata})
    assert chats.started[-1][1]["ollama_host"] == LOCAL and session["options"]["model"] == "Qwen4-14B"
    # Another model chosen now is of the server there is now.
    chats.webhooks.save({**chats.settings.values["webhook_hooks"][0], "model": "a/b"})
    assert chats.settings.values["webhook_hooks"][0]["connection"] == chats.router


def test_the_locks_look_at_the_chats_own_server(chats, tmp_path):
    chats.settings.values["locks_enabled"] = True
    mine = chats.chat
    chats.connection_action("connection_use", {"connection": chats.router})
    chats.pick_model({"id": mine["id"], "connection": chats.strata})  # at home, though the settings name a cloud
    mine["locks_read"] = True
    assert chats.model_place({"id": mine["id"]}) == {"own": True} and chats.model_place({}) == {"own": False}
    chats.send_message({"id": mine["id"], "text": "read on"})
    finish(chats, mine)
    with pytest.raises(ValueError, match="lockedChat"):
        chats.pick_model({"id": mine["id"], "connection": chats.router})
    assert mine["picked"]["connection"] == chats.strata
    # And the other way round: the settings name the server at home, the chat a cloud.
    chats.connection_action("connection_use", {"connection": chats.strata})
    cloud = chats.send_message({"text": "hi", "connection": chats.router})
    cloud["locks_read"] = True
    finish(chats, cloud)
    with pytest.raises(ValueError, match="lockedChat"):
        chats.send_message({"id": cloud["id"], "text": "more"})
    assert {row["host"] for row in chats.lock_desk.server_rows()} >= {"127.0.0.1:47831"}


def test_the_fallback_waits_for_the_chats_own_server(chats, monkeypatch):
    asked = []
    monkeypatch.setattr(chats, "check_server", lambda host, key, waiting: asked.append((host, key, waiting)))
    mine = chats.chat
    chats.pick_model({"id": mine["id"], "connection": chats.router})
    other = chats.send_message({"text": "two"})
    chats.fallback_chats = {mine["id"], other["id"]}
    chats.check_main_server()
    assert sorted(asked) == [(LOCAL, "", [other["id"]]), (ROUTER, "sk-router", [mine["id"]])]


def test_slots_are_counted_by_server(chats):
    for identifier in (chats.router, chats.strata):
        chats.settings.use_connection(identifier)
        chats.settings.save({"llama_slots": True})
    chats.pick_model({"id": chats.chat["id"], "connection": chats.router})
    first, second = chats.send_message({"text": "a"}), chats.send_message({"text": "b"})
    chats.send_message({"id": chats.chat["id"], "text": "c"})
    assert [chats.slots[row["id"]] for row in (first, second, chats.chat)] == [0, 1, 0]


@pytest.fixture
def second_api():
    from http.server import ThreadingHTTPServer
    import threading
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests, server.summaries, server.consults, server.auth, server.slow = [], [], [], [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_two_chats_at_once_each_at_its_own_server_with_its_own_key(tmp_path, api, second_api):  # noqa: F811
    """Real engines and two servers: what one chat says never reaches the other's, and a switch in the settings leaves the
    beginning of a chat's request as it was."""
    here, there = (f"http://127.0.0.1:{server.server_port}/v1" for server in (api, second_api))
    app, bridge, session = bridge_with_chat(tmp_path, {"mode": "chat", "ollama_host": here, "api_provider": "llamacpp", "model": "desktop-fixture", "api_key": "key-one"})
    try:
        bridge.settings.save({"ollama_host": there, "model": "desktop-fixture", "api_key": "key-two"})
        first, second = (row["id"] for row in bridge.settings.values["connections"])
        bridge.pick_model({"id": session["id"], "connection": first})
        bridge.send_message({"id": session["id"], "text": "for the first"})
        other = bridge.send_message({"text": "for the second"})
        spin_until(app, lambda: session["status"] == other["status"] == "idle", 90)
        texts = lambda server: json.dumps(server.requests, ensure_ascii=False)  # noqa: E731
        assert "for the first" in texts(api) and "for the second" not in texts(api)
        assert "for the second" in texts(second_api) and "for the first" not in texts(second_api)
        assert set(api.auth) == {"Bearer key-one"} and set(second_api.auth) == {"Bearer key-two"}
        before = api.requests[-1]["messages"]
        bridge.connection_action("connection_save", {"name": "Third", "values": {"model": "else"}})
        bridge.send_message({"id": session["id"], "text": "and again", "model": "desktop-fixture"})
        spin_until(app, lambda: session["status"] == "idle", 90)
        assert api.requests[-1]["messages"][:len(before)] == before and api.requests[-1]["model"] == "desktop-fixture"
    finally:
        bridge.close()
