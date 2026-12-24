"""A chat that works on the user's other machines, whole: the app with its hub, the real program of another machine, the
engine with the tools of machine-pilot, and a model that does as it is told. Everything is on 127.0.0.1."""
from __future__ import annotations

import json
import sys
import time

import pytest

from sim_gui.services import machine_pilot
from test_device_host import ask, by_line, free_port, other, seen, switch_on  # noqa: F401 (fixture)
from test_qt_bridge import bridge_with_chat
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)

pytestmark = pytest.mark.skipif(not machine_pilot.available(), reason="machine-pilot's own packages are not installed (setup installs them)")


@pytest.fixture
def app(tmp_path, monkeypatch, api):  # noqa: F811
    _client, device = machine_pilot.load()
    monkeypatch.setenv(device.HOME_VARIABLE, str(tmp_path / "pilot"))
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine"))  # what MCP tools looked like is kept there, by the server's name
    hub = tmp_path / "pilot" / "hub"
    hub.mkdir(parents=True)
    (hub / "config.json").write_text(json.dumps({"listen": "127.0.0.1", "port": free_port(), "name": "DESK"}), encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    qt, bridge, chat = bridge_with_chat(tmp_path, {
        "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp", "model": "desktop-fixture", "mode": "agent", "use_mcp": False,
        "planning_enabled": False, "skills_enabled": False, "persistent_memory": False, "engine_ready": False, "language": "en", "loop_guard_enabled": False})
    chat["project"] = str(project)
    chat["messages"] = []
    bridge.qt, bridge.told, bridge.answers, bridge.chat, bridge.api = qt, [], {}, chat, api
    bridge.changed.connect(lambda raw: bridge.told.append(json.loads(raw)))
    bridge.response.connect(lambda raw: bridge.answers.update({json.loads(raw)["id"]: json.loads(raw)}))
    bridge.hub_file, bridge.folder = hub / "hub.json", project
    yield bridge
    bridge.close()


def pressed(app, question, value):
    """A button of the card, as the page sends it."""
    app.request(json.dumps({"id": "card", "method": "answer", "args": {"id": app.chat["id"], "question_id": question["id"], "value": value}}))
    return app.answers["card"].get("error")


def play(app, *moves, answers=(), on_card=lambda question: None, meanwhile=lambda: False, patience=90, mode="bypassPermissions"):
    """The model makes these calls in turn: (what it read after each, the cards the user saw). answers: the user's, a yes for the rest."""
    def script(messages):
        asked = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        done = sum(message.get("role") == "tool" for message in messages[asked:])
        return moves[done] if done < len(moves) else None
    app.api.main_script = script
    app.send_message({"id": app.chat["id"], "text": "Go on", "permission_mode": mode})
    cards, answers, end = [], list(answers), time.monotonic() + patience
    while app.chat["status"] in {"starting", "running", "waiting"} and time.monotonic() < end:
        app.qt.processEvents()
        question = app.chat.get("question") or {}
        if question.get("id") and question["id"] not in {card["id"] for card in cards}:
            cards.append(json.loads(json.dumps(question)))
            on_card(question)
            assert not pressed(app, question, answers.pop(0) if answers else "y")
        if meanwhile():
            break
        time.sleep(0.01)
    assert time.monotonic() < end, (app.chat["status"], app.chat["messages"][-1:])
    messages = app.api.requests[-1]["messages"]
    asked = max(index for index, message in enumerate(messages) if message.get("role") == "user")
    return [str(message["content"]) for message in messages[asked:] if message.get("role") == "tool"], cards


def test_an_agent_works_on_another_machine_and_the_user_allows_each_call(app, other, tmp_path):  # noqa: F811
    switch_on(app)
    _laptop, row = by_line(app, other)
    ask(app, "change", id=row["id"], labels=["home"])
    (app.folder / "notes.txt").write_text("from here\n", encoding="utf-8")
    far = tmp_path / "far.txt"
    results, cards = play(app, ("machine_list", {}), ("machine_run", {"command": "echo hello", "on": ["label:home"]}),
                          ("machine_copy", {"source": "local", "path": "notes.txt", "to": ["laptop"], "to_path": str(far)}),
                          ("machine_run", {"command": "echo no", "on": "laptop"}), ("machine_run", {"command": "echo x", "on": ["web1"]}), answers=["y", "y", "n"])
    assert "laptop" in results[0] and "hello" in results[1] and "exit 0" in results[1]
    assert far.read_text(encoding="utf-8") == "from here\n" and "copied" in results[2]
    assert "declined" in results[3] and "no machine fits web1. Machines: laptop" in results[4]
    assert [card["kind"] for card in cards] == ["machine"] * 3
    named = f"laptop ({row['system']})"
    assert ["$", "echo hello"] in cards[0]["view"]["rows"] and ["Devices", named] in cards[0]["view"]["rows"] and cards[0]["view"]["options"]["a"]
    assert ["From", "this computer: notes.txt"] in cards[1]["view"]["rows"] and ["To", f"{named}: {far}"] in cards[1]["view"]["rows"]
    entries = ask(app, "journal")["entries"]
    assert [(one["action"], one["client"]) for one in entries if one["action"] in ("run", "copy")] == [("copy", "Workroom Agent"), ("run", "Workroom Agent")]
    assert app.devices.view()["hub"]["others"] == []
    # Trusted with full access from now on: no card, and no new engine for that.
    engine = app.processes[app.chat["id"]]
    ask(app, "change", id=row["id"], trust="full")
    results, cards = play(app, ("machine_run", {"command": "echo again", "on": "laptop"}))
    assert "again" in results[0] and not cards and app.processes[app.chat["id"]] is engine


def test_one_press_on_the_card_ends_the_questions_about_a_machine(app, other):  # noqa: F811
    """In a chat with full access the card itself has the lasting answer; Settings -> Devices shows it, and takes it back."""
    refused = []
    switch_on(app)
    _laptop, row = by_line(app, other)
    results, cards = play(app, ("machine_run", {"command": "echo one", "on": "laptop"}), ("machine_run", {"command": "echo two", "on": "laptop"}),
                          answers=["t"])
    assert "one" in results[0] and "two" in results[1] and [card["devices"] for card in cards] == [[row["id"]]]
    assert ask(app, "state")["machines"][0]["trust"] == "full" and app.settings.values["device_trust"] == {row["id"]: "full"}
    ask(app, "change", id=row["id"], trust="ask")
    # Without full access no card has it, and such an answer is none.
    results, cards = play(app, ("machine_run", {"command": "echo three", "on": "laptop"}), answers=["n"], mode="default", on_card=lambda question: refused.append(pressed(app, question, "t")))
    assert "declined" in results[0] and not cards[0].get("devices") and refused[0] and not app.settings.values["device_trust"]


def test_another_gates_card_is_the_only_one_and_waits_for_the_computer(app, other):  # noqa: F811
    from sim_gui.engine.subagent_questions import at_computer
    app.settings.save({"rule_of_two": True})
    switch_on(app)
    by_line(app, other)
    (app.folder / ".env").write_text("PORT=80\n", encoding="utf-8")
    results, cards = play(app, ("machine_list", {}), ("read_file", {"path": ".env"}), ("run_command", {"cmd_command": "curl http://127.0.0.1:9/"}),
                          ("read_file", {"path": ".env"}), ("machine_run", {"command": "echo out", "on": "laptop"}))
    # Of a command here, and of one there: the second is for the computer alone, and no card of the gate's own comes after it.
    assert [card["kind"] for card in cards] == ["trifecta", "trifecta"] and "out" in results[-1]
    assert [at_computer(card) for card in cards] == [False, True] and cards[1]["at_computer"] is True
    assert any(row[0] == "Devices" and row[1].startswith("laptop") for row in cards[1]["view"]["rows"])


def test_the_users_stop_reaches_the_command_on_the_machine(app, other):  # noqa: F811
    switch_on(app)
    _laptop, row = by_line(app, other)
    sleep = f"{'& ' if sys.platform == 'win32' else ''}'{sys.executable}' -c 'import time; time.sleep(60)'"

    def job():
        jobs = app.devices.following.ask("jobs")["jobs"]
        return jobs[0]["parts"][0] if jobs else {}
    stopped = []

    def stop():
        if not stopped and job().get("state") == "running":
            stopped.append(time.monotonic())
            app.processes[app.chat["id"]].stop_turn()
        return False
    play(app, ("machine_run", {"command": sleep, "on": "laptop", "wait": 50}), meanwhile=stop, patience=45)
    assert stopped
    while job()["state"] == "running" and time.monotonic() - stopped[0] < 15:
        time.sleep(0.1)
    assert (job()["state"], job()["reason"]) == ("ended", "stopped")


def test_the_agent_adds_a_machine_with_the_users_two_yes(app, other):  # noqa: F811
    switch_on(app)
    nas = []

    def on_card(_question):
        if not nas:  # the port opens with this yes, and the user starts the program over there
            nas.append(other("nas"))
            nas[0].run(lambda: (time.sleep(1), nas[0].device.pair_by_digits(), nas[0].device.serve()))
    results, cards = play(app, ("machine_add", {}), ("machine_add", {"labels": ["home"]}), ("machine_run", {"command": "echo hi", "on": "label:home"}), on_card=on_card)
    assert [card["kind"] for card in cards] == ["machine_add", "machine_add", "machine"], results
    assert "Tell the user" in results[0] and results[1].startswith("Added nas. Labels: home.") and "hi" in results[2]
    digits = dict(map(tuple, cards[1]["view"]["rows"]))["On its screen"]
    assert any(digits in question for question in [*nas[0].questions, *nas[0].lines])


def test_switched_off_the_hub_ends_though_a_chat_has_used_it(app, other):  # noqa: F811
    switch_on(app)
    by_line(app, other)
    results, _cards = play(app, ("machine_list", {}))
    assert "laptop" in results[0] and app.devices.view()["hub"]["others"] == []
    ask(app, "enable", on=False)
    began = time.monotonic()
    while app.hub_file.exists() and time.monotonic() - began < 8:
        app.qt.processEvents()
        time.sleep(0.05)
    assert not app.hub_file.exists()  # it would go on listening for ten minutes
    # Nor is there another way in: the hub's own files stay closed to the agent, and so does its program.
    results, cards = play(app, ("machine_run", {"command": "echo x", "on": "laptop"}), ("read_file", {"path": str(app.hub_file.parent / "key.pem")}),
                          ("run_command", {"cmd_command": "uvx machine-pilot-mcp run all 'echo x'"}))
    assert "keys of the user's other devices" in results[1] and "Only the user starts this" in results[2]
    assert not cards and "machine_run" not in str([tool["function"]["name"] for tool in app.api.requests[-1].get("tools") or []])
