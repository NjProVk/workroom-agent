"""Schemes, the team mode: a leader and members that write to each other with ask_block, their
helpers (subagents, subsessions, sessions), and a run that only the leader's finish_scheme ends."""
from __future__ import annotations

from copy import deepcopy

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.schemes import clean_scheme
from test_qt_bridge import bridge_with_chat, spin_until  # noqa: F401
from test_schemes import TOOLS, no_engine, turn  # noqa: F401 (fixture)


def team_scheme(project, **extra):
    """Lead (the start; a session helper), Dev (a subagent and a subsession helper), Test; Lead–Dev
    about "the code", Lead–Test and Dev–Test."""
    return {"name": "Landing", "project": str(project), "mode": "team", "done_when": extra.pop("done_when", ""),
            "blocks": [
                {"id": "lead", "name": "Lead", "prompt": "You lead.", "start": True, "tools": "read",
                 "helpers": [{"id": "rev", "name": "Reviews", "kind": "session", "when": "to collect reviews"}]},
                {"id": "dev", "name": "Dev", "prompt": "You code.", "tools": "all",
                 "helpers": [{"id": "srch", "name": "Search", "kind": "subagent", "when": "to look things up"},
                             {"id": "lay", "name": "Layout", "kind": "subsession", "when": "to lay out pages"}]},
                {"id": "test", "name": "Test", "prompt": "You test.", "tools": "read"}],
            "links": [{"from": "lead", "to": "dev", "about": "the code"}, {"from": "lead", "to": "test"},
                      {"from": "dev", "to": "test"}],
            **extra}


def with_helpers(raw, block_name, helpers):
    changed = deepcopy(raw)
    next(block for block in changed["blocks"] if block["name"] == block_name)["helpers"] = helpers
    return changed


def test_team_schemes_keep_their_helpers_and_links(tmp_path):
    raw = team_scheme(tmp_path)
    saved = clean_scheme(raw)
    assert saved["mode"] == "team" and saved["max_turns"] == 60 and saved["cost_limit"] == 0
    assert saved["links"][0]["about"] == "the code" and saved["links"][0]["kind"] == "always"
    helper = saved["blocks"][1]["helpers"][0]
    assert (helper["kind"], helper["max_parallel"], helper["profile"], helper["subagents"]) == ("subagent", 1, "", False)
    assert saved["blocks"][1]["helpers"][1]["kind"] == "subsession" and saved["blocks"][2]["helpers"] == []
    assert clean_scheme({**raw, "mode": "nonsense"})["mode"] == "chain"
    with pytest.raises(ValueError, match="Dev.*Search"):
        clean_scheme(with_helpers(raw, "Dev", [{"name": "Search", "kind": "subagent"}, {"name": "search", "kind": "session"}]))
    with pytest.raises(ValueError, match="kind"):
        clean_scheme(with_helpers(raw, "Dev", [{"name": "X", "kind": "robot"}]))
    with pytest.raises(ValueError, match="Dev"):
        clean_scheme(with_helpers(raw, "Dev", [{"name": "", "kind": "subagent"}]))
    assert clean_scheme({**raw, "max_turns": 9999})["max_turns"] == 500
    assert clean_scheme({**raw, "max_turns": 0})["max_turns"] == 60
    assert clean_scheme({**raw, "cost_limit": "2.345"})["cost_limit"] == 2.35
    assert clean_scheme({**raw, "cost_limit": -3})["cost_limit"] == 0
    # A subagent never gets a model of its own server, nor subagents of its own.
    odd = clean_scheme(with_helpers(raw, "Dev", [{"name": "S", "kind": "subagent", "profile": "cloud", "subagents": True,
                                                  "max_parallel": 99}]))
    assert (odd["blocks"][1]["helpers"][0]["profile"], odd["blocks"][1]["helpers"][0]["subagents"],
            odd["blocks"][1]["helpers"][0]["max_parallel"]) == ("", False, 8)
    # The chain mode's own link words stay as they were.
    chain = clean_scheme({**raw, "mode": "chain", "links": [{"from": "lead", "to": "dev", "kind": "contains", "text": "ready",
                                                             "about": "the code"}]})
    assert (chain["links"][0]["kind"], chain["links"][0]["text"], chain["links"][0]["about"]) == ("contains", "ready", "the code")


def test_a_wait_that_would_close_a_circle_is_found():
    from sim_gui.scheme_team import would_deadlock
    edges = {"Lead": {"Dev"}, "Dev": {"Test"}}
    assert would_deadlock(edges, "Test", "Lead")      # Test -> Lead -> Dev -> Test
    assert would_deadlock(edges, "Test", "Dev")
    assert not would_deadlock(edges, "Lead", "Test")  # Lead already waits for Dev: no circle
    assert would_deadlock({}, "Dev", "Dev")


def test_each_block_is_told_its_team_and_the_words_never_change(tmp_path):
    from sim_gui.scheme_team import team_options, team_rules
    scheme = clean_scheme(team_scheme(tmp_path, done_when="The page works"))
    lead, dev = scheme["blocks"][0], scheme["blocks"][1]
    leader_rules = team_rules(scheme, lead, "Build a landing page")
    dev_rules = team_rules(scheme, dev, "Build a landing page")
    assert "finish_scheme" in leader_rules and "Done means: The page works" in leader_rules
    assert "finish_scheme" not in dev_rules and "<team_task>\nBuild a landing page\n</team_task>" in dev_rules
    assert '"Dev" — the code' in leader_rules and '"Lead" — the code' in dev_rules  # a link works both ways
    assert '"Test"' in dev_rules and "ask_block" in dev_rules
    assert '"Search"' in dev_rules and "Search" not in leader_rules                 # helpers are their block's own
    assert '"Reviews"' in leader_rules and "helper_result" in leader_rules
    assert team_rules(scheme, dev, "Build a landing page") == dev_rules
    tools = [{"name": "read_file", "read_only": True}, {"name": "write_file", "read_only": False}]
    options = team_options(scheme, dev, tools)
    assert options["role"] == "member" and options["block"] == "Dev"
    assert options["contacts"] == [{"name": "Lead", "about": "the code"}, {"name": "Test", "about": ""}]
    search = options["helpers"][0]
    assert search["definition"] == "helper-srch" and search["kind"] == "subagent" and search["tools"] == []
    assert team_options(scheme, lead, tools)["role"] == "leader"


@pytest.fixture
def team_run(tmp_path, monkeypatch, no_engine):  # noqa: F811
    """Starts a run of team_scheme (answers written to engines, run, bridge)."""
    bridges = []
    written = []
    monkeypatch.setattr(AgentProcess, "write", lambda self, command: written.append(command))

    def start(folder="one", checks=None, **extra):
        root = tmp_path / folder
        root.mkdir(exist_ok=True)
        app, bridge, _ = bridge_with_chat(root, {"language": "en"})
        bridges.append(bridge)
        bridge.tool_cache["builtins"] = TOOLS
        raw = team_scheme(root, **extra)
        if checks:
            raw["checks"] = {"commands": checks}
        saved = bridge.schemes.save(raw)
        run = bridge.schemes.runs[bridge.schemes.start(saved["id"], "Build a landing page")["run"]]
        return written, run, bridge
    yield start
    for bridge in bridges:
        bridge.close()


def ask(bridge, chat, reply, block, message):
    bridge.receive(chat, {"type": "team_ask", "payload": {"id": reply, "block": block, "message": message}})


def errors(written, reply):
    return [row["value"]["error"] for row in written if row.get("id") == reply and "error" in (row.get("value") or {})]


def test_blocks_ask_each_other_and_the_answer_goes_back(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    first = bridge.processes[lead].outbox[-1]
    assert "you lead the team" in first["text"] and "Build a landing page" in first["text"]
    assert "finish_scheme" in first["system_prompt"] and first["system_prompt"].startswith("You lead.")
    ask(bridge, lead, "a1", " dev", "Build the page")
    dev = run["team"]["blocks"]["dev"]["chat"]
    sent = bridge.processes[dev].outbox[-1]
    assert '[Message from "Lead"]' in sent["text"] and "Build the page" in sent["text"]
    assert "goes back to Lead" in sent["text"]
    overrides = bridge.sessions[dev]["overrides"]
    assert overrides["turn_limit_enabled"] is False and overrides["scheme_block"] is False
    assert overrides["scheme_team"]["role"] == "member" and overrides["subagents_enabled"] is True
    assert "delegate_task" in overrides["disabled_tools"]  # its own subagents are off: only its helpers run
    turn(bridge, dev, "Done: index.html")
    assert {"type": "answer", "id": "a1", "value": {"answer": "Done: index.html"}} in written
    assert run["team"]["turns"] == 1
    assert dev in bridge.schemes.team.busy_chats()                 # kept alive while the run goes on


def test_a_busy_block_takes_messages_in_turn_and_circles_are_refused(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "Build")
    dev = run["team"]["blocks"]["dev"]["chat"]
    ask(bridge, dev, "b1", "Lead", "Which colour?")
    assert "Lead is waiting for your answer" in errors(written, "b1")[0]
    ask(bridge, dev, "b2", "Test", "Check it")
    test = run["team"]["blocks"]["test"]["chat"]
    ask(bridge, test, "c1", "Dev", "Port?")
    assert "Dev is waiting for your answer" in errors(written, "c1")[0]
    ask(bridge, test, "c2", "Nobody", "Hi")
    assert "you can write only to: Lead, Dev" in errors(written, "c2")[0]
    turn(bridge, test, "Broken button")
    assert {"type": "answer", "id": "b2", "value": {"answer": "Broken button"}} in written


def test_a_message_waits_behind_the_users_own_turn_and_a_crash_is_reported(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "One")
    dev = run["team"]["blocks"]["dev"]["chat"]
    turn(bridge, dev, "First done")
    bridge.send_message({"id": dev, "text": "a word from the user"})       # the user's own turn starts
    ask(bridge, lead, "a2", "Dev", "Two")
    assert "Two" not in bridge.processes[dev].outbox[-1]["text"]             # queued behind the user's turn
    turn(bridge, dev, "Answer to the user")
    assert "Two" in bridge.processes[dev].outbox[-1]["text"]
    assert not any(row.get("id") == "a2" for row in written)
    bridge.receive(dev, {"type": "worker_exit", "payload": {}})
    assert "Dev stopped with an error" in errors(written, "a2")[0]


def test_two_blocks_work_at_once_and_a_cancelled_wait_stops_only_its_work(team_run, monkeypatch):
    written, run, bridge = team_run()
    stopped = []
    monkeypatch.setattr(AgentProcess, "stop_turn", lambda self: stopped.append(self))
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "Code")
    ask(bridge, lead, "a2", "Test", "Plan tests")
    dev, test = run["team"]["blocks"]["dev"]["chat"], run["team"]["blocks"]["test"]["chat"]
    assert "Code" in bridge.processes[dev].outbox[-1]["text"] and "Plan tests" in bridge.processes[test].outbox[-1]["text"]
    bridge.receive(lead, {"type": "team_cancel", "payload": {"id": "a2"}})
    assert stopped == [bridge.processes[test]]
    turn(bridge, dev, "Code done")
    assert {"type": "answer", "id": "a1", "value": {"answer": "Code done"}} in written
    turn(bridge, test, "never mind")
    assert not any(row.get("id") == "a2" for row in written)


def test_only_finish_scheme_ends_a_team_run_and_failed_checks_go_to_the_leader(team_run):
    written, run, bridge = team_run(checks=["exit 1"])
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "Code")
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f0", "answer": "Too early"}})
    assert "wait for the answers" in errors(written, "f0")[0]
    turn(bridge, run["team"]["blocks"]["dev"]["chat"], "Code done")
    dev = run["team"]["blocks"]["dev"]["chat"]
    bridge.receive(dev, {"type": "team_finish", "payload": {"id": "f9", "answer": "Mine"}})
    assert "only the leader" in errors(written, "f9")[0]
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f1", "answer": "The page is ready"}})
    assert any(row.get("id") == "f1" and "Accepted" in row["value"]["answer"] for row in written)
    turn(bridge, lead, "Finishing.")
    from PySide6.QtCore import QCoreApplication
    spin_until(QCoreApplication.instance(), lambda: "check `exit 1` failed" in bridge.processes[lead].outbox[-1]["text"])
    assert run["status"] == "running" and run["team"]["turns"] == 2  # to Dev, and back to the leader


def turn_that_cost(bridge, chat, text, **spent):
    bridge.receive(chat, {"type": "content", "payload": text})
    if spent:
        bridge.receive(chat, {"type": "turn_usage", "payload": {"read": 10, "written": 5, "calls": 1, **spent}})
    bridge.receive(chat, {"type": "turn_finished"})


def finish(bridge, run, answer="The page is ready", **spent):
    """The leader calls the task done, and its turn ends."""
    lead = run["team"]["blocks"]["lead"]["chat"]
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f1", "answer": answer}})
    turn_that_cost(bridge, lead, "Finishing.", **spent)
    from PySide6.QtCore import QCoreApplication
    spin_until(QCoreApplication.instance(), lambda: run["status"] not in ("checking",) and run.get("checks"))
    return lead


def test_a_failed_check_brings_no_turn_past_the_cost(team_run):
    written, run, bridge = team_run(checks=["exit 1"], cost_limit=0.5, close_engines=False)
    lead = run["team"]["blocks"]["lead"]["chat"]
    before = len(bridge.processes[lead].outbox)
    finish(bridge, run, cost=0.7)
    assert run["status"] == "stopped" and "cost limit" in run["reason"]
    assert len(bridge.processes[lead].outbox) == before


def test_a_check_that_never_passes_ends_with_the_turns(team_run):
    written, run, bridge = team_run(checks=["exit 1"], max_turns=2, close_engines=False)
    for _ in range(2):
        run["checks"] = None
        finish(bridge, run)
        assert run["status"] == "running"
    run["checks"] = None
    finish(bridge, run)
    assert run["status"] == "failed" and "exit 1" in run["reason"] and "2" in run["reason"] and run["result"] == "The page is ready"


def test_a_waiting_message_is_not_begun_past_the_cost(team_run):
    written, run, bridge = team_run(cost_limit=0.5, close_engines=False)
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "One")
    ask(bridge, lead, "a2", "Dev", "Two")
    dev = run["team"]["blocks"]["dev"]["chat"]
    before = len(bridge.processes[dev].outbox)
    turn_that_cost(bridge, dev, "The first is done", cost=0.7)
    assert run["status"] == "stopped" and "cost limit" in run["reason"] and len(bridge.processes[dev].outbox) == before


@pytest.mark.parametrize("when", ["start", "reminder", "check"])
def test_a_leader_that_cannot_be_written_to_ends_the_run(team_run, monkeypatch, when):
    """The model's server is gone, the folder is no longer there: nobody is left to go on, and the run says so."""
    from sim_gui.bridge import Bridge
    send = Bridge.send_message

    def refuse(self, args):
        if str(args.get("scheduled") or "").startswith("scheme"):
            raise ValueError("The connection of this chat is no longer in Settings")
        return send(self, args)
    if when == "start":
        monkeypatch.setattr(Bridge, "send_message", refuse)
    written, run, bridge = team_run(checks=["exit 1"] if when == "check" else None)
    if when != "start":
        monkeypatch.setattr(Bridge, "send_message", refuse)
    if when == "reminder":
        turn(bridge, run["team"]["blocks"]["lead"]["chat"], "I think we are done.")
    if when == "check":
        finish(bridge, run)
    assert run["status"] == "failed" and "no longer in Settings" in run["reason"] and run["reason"].startswith("Lead")
    assert run["finished"] and not run["current_block"]


def test_a_finished_team_run_is_done_with_the_leaders_answer(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f1", "answer": "The page is ready"}})
    turn(bridge, lead, "Done, see the answer.")
    assert run["status"] == "done" and run["result"] == "The page is ready"


def test_a_quiet_team_reminds_the_leader_once_then_waits_for_the_user(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    turn(bridge, lead, "I think we are done.")
    assert "The scheme is not finished" in bridge.processes[lead].outbox[-1]["text"]
    turn(bridge, lead, "Still thinking.")
    assert run["status"] == "waiting"
    bridge.send_message({"id": lead, "text": "Finish now"})
    assert run["status"] == "running"


def test_an_unattended_team_run_ends_instead_of_waiting(team_run):
    written, run, bridge = team_run(unattended=True)
    lead = run["team"]["blocks"]["lead"]["chat"]
    turn(bridge, lead, "Done?")
    turn(bridge, lead, "Done.")
    assert run["status"] == "failed" and "did not finish" in run["reason"]


def test_the_users_stop_in_the_leaders_chat_waits_at_once_and_a_stopped_run_ignores_late_events(team_run):
    written, run, bridge = team_run(close_engines=False)  # the engines stay: late events can still come
    lead = run["team"]["blocks"]["lead"]["chat"]
    bridge.receive(lead, {"type": "content", "payload": "Working"})
    bridge.receive(lead, {"type": "cancelled"})  # what the user's Stop marks (an error marks "interrupted")
    bridge.receive(lead, {"type": "turn_finished"})
    assert run["status"] == "waiting" and "not finished" not in bridge.processes[lead].outbox[-1]["text"]
    bridge.send_message({"id": lead, "text": "Go on"})
    ask(bridge, lead, "a1", "Dev", "Code")
    bridge.schemes.stop(run["id"])
    dev = run["team"]["blocks"]["dev"]["chat"]

    def sent():  # its engine may be gone (the Finish card stops the engines): a new one would show
        return len(bridge.processes[dev].outbox) if dev in bridge.processes else 0
    count = sent()
    turn(bridge, dev, "late answer")
    ask(bridge, lead, "a2", "Dev", "More")
    assert run["status"] == "stopped" and sent() == count
    assert "run is over" in errors(written, "a2")[0]


def test_the_turn_and_cost_limits_hold(team_run):
    written, run, bridge = team_run(max_turns=1, cost_limit=0.5)
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "One")
    ask(bridge, lead, "a2", "Test", "Two")
    assert "limit of 1 turns" in errors(written, "a2")[0]
    dev = run["team"]["blocks"]["dev"]["chat"]
    bridge.receive(dev, {"type": "content", "payload": "pricey"})
    bridge.receive(dev, {"type": "turn_usage", "payload": {"read": 10, "written": 5, "calls": 1, "cost": 0.7}})
    bridge.receive(dev, {"type": "turn_finished"})
    assert run["status"] == "stopped" and "cost limit" in run["reason"]


def deliver(bridge, run, block, message):
    """The leader writes to the block; its chat."""
    ask(bridge, run["team"]["blocks"]["lead"]["chat"], "to-" + block, block, message)
    return run["team"]["blocks"][block.lower()]["chat"]


def helper(bridge, chat, reply, name, task, instance=""):
    bridge.receive(chat, {"type": "team_helper", "payload": {"id": reply, "helper": name, "task": task, "instance": instance}})


def value(written, reply):
    return next(row["value"] for row in written if row.get("id") == reply)


def test_a_subsession_answers_its_block_and_can_be_continued(team_run):
    written, run, bridge = team_run()
    dev = deliver(bridge, run, "Dev", "Code")
    helper(bridge, dev, "h1", "layout", "Make the grid")
    instance = next(iter(run["team"]["helpers"].values()))
    sub = instance["chat"]
    session = bridge.sessions[sub]
    assert session["parent_id"] == dev and session["overrides"]["turn_limit_enabled"] is False
    assert "scheme_team" not in session["overrides"] and session["overrides"]["scheme_block"] is False
    assert "Make the grid" in bridge.processes[sub].outbox[-1]["text"]
    assert 'a helper of the block "Dev"' in bridge.processes[sub].outbox[-1]["system_prompt"]
    turn(bridge, sub, "Grid done")
    assert {"type": "answer", "id": "h1", "value": {"answer": "Grid done", "instance": instance["id"]}} in written
    helper(bridge, dev, "h2", "Layout", "Now the footer", instance["id"])
    assert "Now the footer" in bridge.processes[sub].outbox[-1]["text"] and len(run["team"]["helpers"]) == 1
    assert run["team"]["turns"] == 3  # Lead -> Dev, and two tasks for the helper


def test_sessions_run_on_their_own_and_hold_back_the_finish(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    helper(bridge, lead, "s1", "Reviews", "Collect reviews")
    started = value(written, "s1")
    assert started["started"] is True
    session = run["team"]["helpers"][started["instance"]]["chat"]
    assert bridge.sessions[session]["parent_id"] == "" and bridge.sessions[session]["description"].startswith("↳ ")
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f1", "answer": "Done"}})
    assert "session Reviews #1 is still working" in errors(written, "f1")[0]
    bridge.receive(lead, {"type": "team_helper_result", "payload": {"id": "r1", "instance": started["instance"], "wait": True}})
    assert not any(row.get("id") == "r1" for row in written)
    turn(bridge, session, "12 reviews")
    assert {"type": "answer", "id": "r1", "value": {"status": "done", "answer": "12 reviews"}} in written
    bridge.receive(lead, {"type": "team_helper_stop", "payload": {"id": "x1", "instance": started["instance"]}})
    assert "not working" in value(written, "x1")["answer"]


def test_helper_limits_and_subagent_counting(team_run):
    written, run, bridge = team_run()
    dev = deliver(bridge, run, "Dev", "Code")
    helper(bridge, dev, "g1", "Search", "Find icons")
    first = value(written, "g1")
    assert first == {"ok": True, "name": "Search #1", "definition": "helper-srch"}
    bridge.sessions[dev].setdefault("subagents", {})["j1"] = {"id": "j1", "agent": "helper-srch", "status": "running"}
    helper(bridge, dev, "g2", "Search", "More")
    assert "Search already runs 1 at once" in errors(written, "g2")[0]
    helper(bridge, dev, "g3", "Nobody", "x")
    assert "your helpers are: Search, Layout" in errors(written, "g3")[0]
    test = deliver(bridge, run, "Test", "Check")
    helper(bridge, test, "g4", "Search", "x")
    assert "your helpers are: none" in errors(written, "g4")[0]


def test_the_run_view_says_who_works_waits_and_thinks(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    ask(bridge, lead, "a1", "Dev", "Code")
    dev = run["team"]["blocks"]["dev"]["chat"]
    bridge.receive(dev, {"type": "thinking", "payload": "hmm"})
    helper(bridge, dev, "h1", "Layout", "Make the grid")
    sub = next(iter(run["team"]["helpers"].values()))
    bridge.sessions[sub["chat"]]["browser_connected"] = True
    view = next(row for row in bridge.schemes.public()["runs"] if row["id"] == run["id"])["team"]
    assert view["leader"] == "lead" and view["max_turns"] == 60 and view["turns"] == 2 and view["cost"] is None
    assert view["blocks"]["lead"]["state"] == "waiting" and view["blocks"]["lead"]["waiting_for"] == ["Dev"]
    assert view["blocks"]["dev"]["state"] == "waiting" and view["blocks"]["dev"]["thinking"] is True  # waits for Layout
    assert view["blocks"]["test"] == {"chat": "", "state": "idle", "waiting_for": [], "queued": 0, "thinking": False}
    assert view["calls"] == [{"from": "lead", "to": "dev", "status": "working"}]
    shown = view["helpers"]["dev"]["lay"][0]
    assert (shown["number"], shown["kind"], shown["status"], shown["browser"], shown["chat"]) == (1, "subsession", "working", True, sub["chat"])
    # A subagent helper shows from its block's own list of subagents.
    bridge.sessions[dev].setdefault("subagents", {})["j1"] = {"id": "j1", "agent": "helper-srch", "name": "Search #1",
                                                              "status": "running", "messages": []}
    view = next(row for row in bridge.schemes.public()["runs"] if row["id"] == run["id"])["team"]
    assert view["helpers"]["dev"]["srch"] == [{"instance": "j1", "number": 1, "kind": "subagent", "chat": dev, "subagent": "j1",
                                               "status": "working", "thinking": False, "browser": False}]


# The final review's findings: each with the engine's own way of doing it, not only a buffering fake.
TEAM_TOOLS = [{"name": name, "read_only": True} for name in ("ask_block", "finish_scheme", "run_helper", "helper_result", "stop_helper")]


def test_team_tools_stay_on_for_blocks_with_chosen_or_no_tools(team_run):
    from copy import deepcopy as copy_of
    written, run, bridge = team_run()
    bridge.tool_cache["builtins"] = TOOLS + TEAM_TOOLS  # a team engine reported its tools last
    scheme = copy_of(run["scheme"])
    scheme["blocks"][0]["tools"] = "none"
    scheme["blocks"][1].update(tools="chosen", tool_list=["read_file"])
    lead = bridge.schemes.team.overrides({**run, "scheme": scheme}, scheme["blocks"][0])
    dev = bridge.schemes.team.overrides({**run, "scheme": scheme}, scheme["blocks"][1])
    for overrides in (lead, dev):
        assert not set(overrides["disabled_tools"]) & {row["name"] for row in TEAM_TOOLS}
    assert "write_file" in dev["disabled_tools"] and "read_file" not in dev["disabled_tools"]
    assert not {row["name"] for row in bridge.schemes.public()["tools"]} & {row["name"] for row in TEAM_TOOLS}


def test_a_crashed_engine_hands_the_queue_to_a_new_one(team_run):
    from PySide6.QtCore import QCoreApplication
    written, run, bridge = team_run()
    lead, test = run["team"]["blocks"]["lead"]["chat"], None
    ask(bridge, lead, "a1", "Dev", "One")
    dev = run["team"]["blocks"]["dev"]["chat"]
    ask(bridge, lead, "a2", "Dev", "Two")  # queued behind One
    old = bridge.processes[dev]
    bridge.receive(dev, {"type": "worker_exit", "payload": None})
    bridge.process_exited(dev, old)  # what the engine's own exit does right after
    assert "Dev stopped with an error" in errors(written, "a1")[0]
    spin_until(QCoreApplication.instance(), lambda: dev in bridge.processes and bridge.processes[dev] is not old)
    assert "Two" in bridge.processes[dev].outbox[-1]["text"]


def test_finish_waits_until_the_whole_team_is_done(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    dev = deliver(bridge, run, "Dev", "Code")
    turn(bridge, dev, "Code done")
    bridge.send_message({"id": dev, "text": "your build finished"})  # a turn of Dev's own
    ask(bridge, dev, "d1", "Lead", "The build is green")             # queued behind Lead's turn
    bridge.receive(lead, {"type": "team_finish", "payload": {"id": "f1", "answer": "Done"}})
    assert "still working" in errors(written, "f1")[0]


def test_a_stopped_run_leaves_no_chat_running(team_run):
    written, run, bridge = team_run()
    dev = deliver(bridge, run, "Dev", "Code")
    assert bridge.sessions[dev]["status"] in {"starting", "running"}
    bridge.schemes.stop(run["id"])
    assert bridge.sessions[dev]["status"] == "idle" and bridge.sessions[run["team"]["blocks"]["lead"]["chat"]]["status"] == "idle"


def test_an_error_is_not_told_as_the_users_stop(team_run):
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    dev = deliver(bridge, run, "Dev", "Code")
    bridge.receive(dev, {"type": "error", "payload": "Error code: 400 - context length exceeded"})
    bridge.receive(dev, {"type": "turn_finished"})
    said = errors(written, "to-Dev")[0]
    assert "Dev stopped with an error" in said and "context length exceeded" in said and "user" not in said
    ask(bridge, lead, "a2", "Dev", "Again")
    bridge.receive(dev, {"type": "cancelled"})
    bridge.receive(dev, {"type": "turn_finished"})
    assert "The user stopped Dev's turn." in errors(written, "a2")[0]


def test_stop_while_an_engine_starts_frees_the_block(team_run):
    import json as text_json
    written, run, bridge = team_run()
    lead = run["team"]["blocks"]["lead"]["chat"]
    dev = deliver(bridge, run, "Dev", "One")
    ask(bridge, lead, "a2", "Dev", "Two")
    bridge.sessions[dev]["status"] = "starting"  # its engine is still on its way
    bridge.request(text_json.dumps({"id": "c1", "method": "cancel", "args": {"id": dev}}))
    assert "The user stopped Dev's turn." in errors(written, "to-Dev")[0]
    assert "Two" in bridge.processes[dev].outbox[-1]["text"]  # the block took its next message


def test_subagent_helpers_keep_their_limit_within_one_step(team_run):
    written, run, bridge = team_run()
    dev = deliver(bridge, run, "Dev", "Code")
    helper(bridge, dev, "g1", "Search", "One")
    helper(bridge, dev, "g2", "Search", "Two")  # before the first subagent reported itself
    assert value(written, "g1")["ok"] is True
    assert "Search already runs 1 at once" in errors(written, "g2")[0]


def test_a_long_task_never_cuts_a_members_rules(team_run):
    written, run, bridge = team_run()
    run["task"] = "Fix the parser. Log: " + "x" * 40000  # a webhook's whole log as the task
    dev = deliver(bridge, run, "Dev", "Code")
    system = bridge.processes[dev].outbox[-1]["system_prompt"]
    assert len(system) <= 20000 and system.startswith("You code.") and '"Test"' in system and "ask_block" in system


def test_a_helper_whose_model_is_gone_stops_the_run_before_it_starts(team_run):
    written, run, bridge = team_run()
    raw = team_scheme(bridge.settings.values["default_project"])
    raw["blocks"][1]["helpers"][1]["profile"] = "gone"
    saved = bridge.schemes.save(raw)
    with pytest.raises(ValueError, match="Layout"):
        bridge.schemes.start(saved["id"], "Build it")
