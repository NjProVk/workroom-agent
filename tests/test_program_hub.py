"""A security program on the app's side (sim_gui/program_hub.py): the chats of its folders get ports of
their own, a chat of any other folder is started exactly as before, and the change of a program never
leaves a chat at work under the old rules."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui import bridge as bridge_module
from sim_gui.program_hub import ChatsBusy
from sim_gui.services import proxies
from sim_gui.services.proxy_relay import RELAY
from test_qt_bridge import FakeProcess, bridge_with_chat


class Signal:
    def connect(self, *_):
        pass


class Engine(FakeProcess):
    """Stands in for a chat's engine: what it was started with, and what it was told."""

    def __init__(self, session, options, directory, key, parent=None, secrets=None, spare=None, after=None, terminal=None):
        super().__init__()
        self.session, self.options, self.secrets = session, options, secrets or {}
        self.event, self.exited = Signal(), Signal()
        self.stopped = False

    def stop_later(self, patience=0):
        self.stopped = True

    def alive(self):
        return not self.stopped

    def sent(self):
        return [row for row in self.written if row.get("type") == "send"][-1]["text"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge_module, "AgentProcess", Engine)
    shop, other = tmp_path / "shop", tmp_path / "other"
    shop.mkdir()
    other.mkdir()
    _qt, bridge, _first = bridge_with_chat(tmp_path, {"engine_ready": False})
    bridge.shop, bridge.other = shop, other
    yield bridge
    bridge.close()


def program(bridge, on=True, **fields):
    row = bridge.program_hub.save({"name": "Shop", "folders": [str(bridge.shop)], "targets": ["shop.test"], **fields})
    if on:
        bridge.program_hub.set_mode(True)
        bridge.program_hub.switch(row["id"], True, confirmed=True)
    return row


def chat(bridge, folder, **fields):
    session = bridge.store.create(str(folder), {})
    session.update(fields)
    bridge.sessions[session["id"]] = session
    return session


def say(bridge, session, text="go on"):
    """A message to the chat, answered at once; its engine."""
    bridge.send_message({"id": session["id"], "text": text})
    session["status"] = "idle"
    session["messages"].append({"id": "a", "role": "assistant", "blocks": [], "complete": True})
    return bridge.processes[session["id"]]


def started(bridge, folder, **fields):
    session = chat(bridge, folder, **fields)
    return session, say(bridge, session)


# Whose rules a chat works by --------------------------------------------------------------------------
def test_a_folder_without_a_program_is_started_exactly_as_before(app):
    plain, engine = started(app, app.other)
    before = dict(engine.options)
    program(app)
    same = say(app, plain)
    assert same is engine and not engine.stopped  # not even started anew
    _fresh, second = started(app, app.other)
    live = {"program_files"}  # the programs' own folder, closed to every chat's tools
    assert {key: value for key, value in second.options.items() if key not in live} == {key: value for key, value in before.items() if key not in live}
    assert "program" not in second.secrets and "program" not in second.sent()
    assert not RELAY.guards


def test_nothing_changes_while_the_mode_is_off(app):
    program(app, on=False)
    _session, engine = started(app, app.shop)
    assert "program" not in engine.options and "program_tools" not in engine.options and "program" not in engine.secrets and not RELAY.guards


def test_a_chat_of_the_folder_goes_out_by_ports_of_its_own(app):
    row = program(app)
    session, engine = started(app, app.shop)
    assert engine.options["program"] == {"id": row["id"]}
    rows, ports = engine.options["proxies"], RELAY.guards[session["id"]]
    url = lambda use: f"http://127.0.0.1:{ports[use][1]}"  # noqa: E731
    assert proxies.url_for(rows, "http") == url("mcp") and proxies.url_for(rows, "browser") == url("browser")
    assert proxies.url_for(rows, "console") == url("console") and proxies.url_for(rows, "network") == url("network")
    assert proxies.url_for(rows, "pages") == url("pages") and proxies.url_for(rows, "search") == ""
    # The local network is judged too: only this computer is reached around the relay.
    assert proxies.console_env(rows)["NO_PROXY"] == "localhost,127.0.0.1,::1" and "$false" in proxies.console_setup(rows)
    assert engine.secrets["program"]["url"] == url("network") + "/workroom/program/"
    assert engine.secrets["program"]["token"] not in json.dumps(engine.options) + json.dumps(session)
    assert say(app, session) is engine  # the same ports, the same engine


def test_a_nested_folder_a_session_of_the_agents_and_a_copy_keep_the_program(app):
    row = program(app)
    (app.shop / "api").mkdir()
    _inner, engine = started(app, app.shop / "api")
    assert engine.options["program"] == {"id": row["id"]}
    parent, _engine = started(app, app.shop)
    # The agent opens a session in another folder of its workspace: it takes its limits along.
    child, engine = started(app, app.other, parent_id=parent["id"])
    assert engine.options["program"] == {"id": row["id"]} and child["program"] == row["id"]
    copy = app.fork_session({"id": child["id"], "message_id": child["messages"][-1]["id"]})["session"]
    assert say(app, copy).options["program"] == {"id": row["id"]}
    # Also when the chat it came from is gone.
    app.trash_session(parent)
    assert say(app, child).options["program"] == {"id": row["id"]}


def test_the_proxies_of_the_user_are_not_the_agents_to_choose_in_such_a_chat(app):
    own = app.proxy_save({"proxy": {"name": "us-1", "kind": "http", "host": "us.example.com", "port": 8080, "defaults": ["http"]}})["proxies"][0]
    program(app)
    session, engine = started(app, app.shop)
    rows = engine.options["proxies"]
    assert proxies.url_for(rows, "http") != own["url"] and proxies.url_for(rows, "search") == own["url"]
    app.agent_request(session, {"type": "proxy_list", "payload": {"id": "q1"}})
    told = proxies.listing(engine.written[-1]["value"]["proxies"])
    assert "the app itself picks the way out" in told and own["url"] not in told
    _plain, other = started(app, app.other)
    assert proxies.url_for(other.options["proxies"], "http") == own["url"]


# What the agent is told -----------------------------------------------------------------------------------
def test_the_agent_asks_the_app_for_the_rules(app):
    program(app, forbidden="No load testing")
    session, engine = started(app, app.shop)
    app.agent_request(session, {"type": "program_rules", "payload": {"id": "q1", "query": ""}})
    assert engine.written[-1]["id"] == "q1" and "shop.test" in engine.written[-1]["value"]["text"] and "No load testing" in engine.written[-1]["value"]["text"]


def test_a_chat_has_the_rules_tool_from_its_first_message_or_never(app):
    """A tool that comes or goes in the middle of a chat makes the model read all of it again."""
    old, engine = started(app, app.shop)
    row = program(app)
    fresh, second = started(app, app.shop)
    assert second.options["program_tools"] is True and "program_tools" not in say(app, old).options
    app.program_hub.switch(row["id"], False)
    third = say(app, fresh)
    assert third is not second and third.options["program_tools"] is True and "program" not in third.options


def test_the_agent_hears_of_the_program_with_a_message(app):
    row = program(app)
    session, engine = started(app, app.shop)
    first = engine.sent()
    assert "security program" in first and "program_rules" in first and first.endswith("go on") and "shop.test" not in first
    assert session["messages"][0]["text"] == "go on"  # the user's own words stay as they are
    assert say(app, session).sent() == "go on"
    row = app.program_hub.save({**row, "targets": ["shop.test", "api.shop.test"]})
    assert "changed" in say(app, session).sent() and say(app, session).sent() == "go on"
    app.program_hub.switch(row["id"], False)
    assert "switched off" in say(app, session).sent()


def test_a_chat_older_than_the_program_gets_the_rules_in_the_message(app):
    old, _engine = started(app, app.shop)
    program(app)
    text = say(app, old).sent()
    assert "In scope (1): shop.test" in text and "program_rules" not in text


def test_a_command_of_the_engine_is_sent_as_it_was_typed(app):
    program(app)
    session = chat(app, app.shop)
    app.send_message({"id": session["id"], "text": "/compact"})
    assert [row["text"] for row in app.processes[session["id"]].written if row["type"] == "command"] == ["/compact"]


# Changes ---------------------------------------------------------------------------------------------------
def test_a_program_does_not_take_over_a_chat_at_work(app):
    working, engine = started(app, app.shop, title="Checkout")
    elsewhere, other = started(app, app.other)
    working["status"] = elsewhere["status"] = "running"
    row = program(app, on=False)
    app.program_hub.set_mode(True)
    with pytest.raises(ChatsBusy) as refused:
        app.program_hub.switch(row["id"], True, confirmed=True)
    assert refused.value.titles == ["Checkout"] and not app.program_hub.programs.get(row["id"])["enabled"] and not engine.stopped
    working["status"] = "idle"
    app.program_hub.switch(row["id"], True, confirmed=True)
    # Its engine was started without the rules: it goes at once, with whatever it left running.
    assert engine.stopped and working["id"] not in app.processes and not other.stopped


def test_a_command_left_running_and_a_console_at_work_hold_a_program_back_too(app):
    session, _engine = started(app, app.shop, title="Watcher")
    row = program(app, on=False)
    app.program_hub.set_mode(True)
    session["background_running"] = 1
    with pytest.raises(ChatsBusy):
        app.program_hub.switch(row["id"], True, confirmed=True)
    session["background_running"] = 0
    app.terminal_host.terminal(session["id"]).current = {"id": "c1", "source": "user", "done": type("Done", (), {"set": lambda self: None})()}
    with pytest.raises(ChatsBusy):
        app.program_hub.switch(row["id"], True, confirmed=True)


def test_the_mode_and_new_folders_are_held_to_the_same(app):
    session, engine = started(app, app.other, title="Docs")
    row = program(app)
    session["status"] = "running"
    with pytest.raises(ChatsBusy):
        app.program_hub.save({**row, "folders": [str(app.shop), str(app.other)]})
    assert app.program_hub.programs.of(app.other) is None
    app.program_hub.set_mode(False)
    app.program_hub.save({**row, "folders": [str(app.shop), str(app.other)]})
    with pytest.raises(ChatsBusy):
        app.program_hub.set_mode(True)
    assert app.settings.values["programs_enabled"] is False and not engine.stopped


def test_a_program_switched_off_lets_a_chat_at_work_go_on(app):
    row = program(app)
    session, engine = started(app, app.shop)
    session["status"] = "running"
    app.program_hub.switch(row["id"], False)
    assert not engine.stopped
    app.program_hub.switch(row["id"], True)  # back while it still works: its engine has the gate and the ports
    assert not engine.stopped


def test_an_unreadable_file_closes_every_chat(app):
    program(app)
    app.program_hub.programs.path.write_text("{", encoding="utf-8")
    app.program_hub.programs.load()
    _session, engine = started(app, app.other)
    assert engine.options["program"] == {"id": ""} and engine.secrets["program"]["token"]
    app.program_hub.set_mode(False)
    _session, engine = started(app, app.other)
    assert "program" not in engine.options


def test_a_chat_that_goes_leaves_no_ports_behind(app):
    program(app)
    session, _engine = started(app, app.shop)
    assert session["id"] in RELAY.guards and session["id"] in app.program_hub.desk.seats
    app.trash_session(session)
    assert session["id"] not in RELAY.guards and session["id"] not in app.program_hub.desk.seats


# The programs' own files -------------------------------------------------------------------------------------
def test_the_programs_and_the_settings_are_closed_to_the_tools_of_every_chat(app):
    """The settings too: the mode is switched there, and the file is read again when the app starts."""
    _session, engine = started(app, app.other)
    assert "program_files" not in engine.options
    program(app, on=False)
    paths = [str(app.program_hub.programs.folder), str(app.settings.path)]
    assert engine.written[-1] == {"type": "program_files", "paths": paths}  # told to one at work, with no new engine
    _second, fresh = started(app, app.other)
    assert fresh.options["program_files"] == paths


# What else goes out for a chat ----------------------------------------------------------------------------------
def test_the_chats_console_and_pictures_go_by_the_same_ports(app):
    from sim_gui.services import terminal
    program(app)
    session, _engine = started(app, app.shop)
    plain = chat(app, app.other)
    port = RELAY.guards[session["id"]]["console"][1]
    env, setup = app.terminal_host.terminal(session["id"]).surroundings()
    assert env["HTTPS_PROXY"] == f"http://127.0.0.1:{port}" and str(port) in setup
    assert app.terminal_host.terminal(plain["id"]).surroundings() == (terminal.EXTRA_ENV, terminal.SETUP)
    # A new chat's console, before its first message.
    env, _setup = app.terminal_host.terminal(f"new:{app.shop}").surroundings()
    assert env["HTTPS_PROXY"].startswith("http://127.0.0.1:")
    assert app.program_hub.pictures(session) == f"http://127.0.0.1:{RELAY.guards[session['id']]['pages'][1]}" and app.program_hub.pictures(plain) == ""


def test_the_browser_opened_without_a_message_has_the_ports_too(app):
    program(app)
    session = chat(app, app.shop)
    app.settings.values.update(use_mcp=True, mcp_enabled=["browser"])
    app.request(json.dumps({"id": "b", "method": "browser_start", "args": {"id": session["id"]}}))
    engine = app.processes[session["id"]]
    assert engine.options["program"]["id"] and engine.secrets["program"]["token"]


def test_without_the_devices_tab_there_are_no_other_machines(app):
    assert app.program_hub.machines() == [] and app.program_hub.desk.machines() == []


def test_the_journal_names_the_block_of_a_scheme(app):
    row = program(app)
    parent, _engine = started(app, app.shop)
    block, _engine = started(app, app.shop, parent_id=parent["id"], scheme_block="b1", title="Recon · Audit")
    desk = app.program_hub.desk
    assert desk.seats[block["id"]].block == "Recon" and desk.seats[block["id"]].name == "Recon · Audit" and desk.seats[parent["id"]].block == ""
    assert desk.seats[block["id"]].program == row["id"]


def test_the_setting_is_kept_by_requests_of_its_own(app):
    """Settings' Save does not touch it, and a settings file neither takes it along nor brings it."""
    from sim_gui.services import settings_transfer
    from sim_gui.services.settings import DEFAULTS
    app.update_configuration({"programs_enabled": True})
    assert app.settings.values["programs_enabled"] is False
    app.program_hub.set_mode(True)
    data = settings_transfer.export(app.settings.values, DEFAULTS, "1.0")
    assert "programs_enabled" not in data["settings"]
    data["settings"]["programs_enabled"] = False
    assert "programs_enabled" not in settings_transfer.read(data, DEFAULTS)[0]
    assert Path(app.program_hub.programs.path).parent == Path(app.settings.directory) / "programs"
