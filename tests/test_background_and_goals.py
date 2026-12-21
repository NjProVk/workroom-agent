"""Work left running in the background is not stopped without a word, a turn whose engine died is known to
the next one, a goal is checked beside a running command, and a task stopped at its start frees the queue."""
from __future__ import annotations

import json
import time

import pytest

from sim_gui.engine.process import AgentProcess
from sim_gui.services import goals
from sim_gui.services.settings import DEFAULT_ENGINE
from test_nothing_lost import answer, asked, chat, rpc  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


class Live(FakeProcess):
    """A chat's engine at work, whose end can be told of."""
    def __init__(self, bridge, session):
        super().__init__()
        self.real = AgentProcess(session, {}, bridge.settings.directory / "x", "", bridge)
        self.exited, self.stopped = self.real.exited, False

    def alive(self):
        return not self.stopped

    def stop_later(self, patience=0):
        self.stopped = True


@pytest.fixture
def working(chat):  # noqa: F811
    """A chat at rest whose agent left a command and a subagent running."""
    bridge, session, runtime = chat
    process = Live(bridge, session)
    bridge.processes[session["id"]] = process
    bridge.process_options[session["id"]] = bridge.engine_options(session, {"model": "old-model"})
    session["options"] = {"model": "old-model"}
    session.update(background_running=1, background_tasks=[{"id": "bg1", "label": "npm run dev", "status": "running"}],
                   subagents={"s1": {"id": "s1", "name": "Scout", "status": "running", "messages": [], "stats": {}}})
    return bridge, session, process


def test_a_message_that_needs_another_engine_asks_about_the_work_left_running(working):
    bridge, session, process = working
    before = len(session["messages"])
    result, error = rpc(bridge, "send", id=session["id"], text="go on", model="new-model")
    assert error is None and result["ask"] == "background" and result["running"] == ["npm run dev", "Scout"]
    assert result["stay"] is True and result["model"] == "old-model"
    assert len(session["messages"]) == before and not process.stopped and session["status"] == "idle"
    # To stay: the engine and its work go on, with the model they have.
    result, error = rpc(bridge, "send", id=session["id"], text="go on", model="new-model", background="stay")
    assert error is None and not process.stopped and process.written[-1]["text"] == "go on"
    assert session["options"]["model"] == "old-model" and session["background_running"] == 1


def test_work_stopped_for_another_engine_is_marked_and_the_agent_told(working):
    bridge, session, process = working
    result, error = rpc(bridge, "send", id=session["id"], text="go on", model="new-model", background="stop")
    assert error is None and process.stopped and session["options"]["model"] == "new-model"
    assert session["background_running"] == 0 and session["background_tasks"][0]["status"] == "closed"
    assert session["subagents"]["s1"]["status"] == "interrupted"
    told = bridge.processes[session["id"]].outbox[-1]["text"]
    assert "npm run dev" in told and "Scout" in told and "stopped" in told and told.endswith("go on")


def test_a_message_of_the_apps_own_leaves_the_work_running(working):
    bridge, session, process = working
    bridge.configuration_revision += 1  # a setting engines start with was changed
    bridge.send_message({"id": session["id"], "text": "[Background task done]", "automatic": True})
    assert not process.stopped and process.written[-1]["text"] == "[Background task done]"


@pytest.mark.parametrize("method,args", [("regenerate", {}), ("message_edit", {"message_id": "m1", "text": "again", "resend": True}),
                                         ("message_edit", {"message_id": "m1", "delete": True}),
                                         ("turn_revert", {"message_id": "a1"})])
def test_what_always_starts_another_engine_asks_too(working, method, args):
    bridge, session, process = working
    session["subagents"]["s1"]["status"] = "completed"
    before = json.dumps(session["messages"])
    result, error = rpc(bridge, method, id=session["id"], **args)
    assert error is None and result["ask"] == "background" and result["stay"] is False and result["running"] == ["npm run dev"]
    assert json.dumps(session["messages"]) == before and not process.stopped


def test_nothing_running_nothing_asked(working):
    bridge, session, process = working
    session.update(background_running=0, background_tasks=[], subagents={})
    result, error = rpc(bridge, "send", id=session["id"], text="go on", model="new-model")
    assert error is None and "ask" not in result and process.stopped


# -- A turn whose engine died ----------------------------------------------------------------------

def dying(bridge, session, *events):
    process = Live(bridge, session)
    bridge.processes[session["id"]] = process
    bridge.process_options[session["id"]] = bridge.engine_options(session, {})
    session["status"] = "idle"
    bridge.send_message({"id": session["id"], "text": "clean the cache"})
    for kind, payload in events:
        bridge.receive(session["id"], {"type": kind, "payload": payload})
    bridge.receive(session["id"], {"type": "worker_exit", "payload": None})


STEPS = (("content", "First the folder. "),
         ("tool_call", {"name": "run_command", "args": {"cmd_command": "rm -r cache"}, "call_id": "c1"}),
         ("tool_result", {"name": "run_command", "call_id": "c1", "content": "removed 14 files"}),
         ("tool_call", {"name": "run_command", "args": {"cmd_command": "du -sh ."}, "call_id": "c2"}),
         ("content", "Now I am half"))


def test_the_next_turn_knows_of_the_one_whose_engine_died(chat):  # noqa: F811
    bridge, session, runtime = chat
    before = json.loads((runtime / "memory.json").read_text(encoding="utf-8"))["messages"]
    dying(bridge, session, *STEPS)
    rows = json.loads((runtime / "memory.json").read_text(encoding="utf-8"))["messages"]
    assert rows[:len(before)] == before  # what the server has in its cache stays as it was
    lost = rows[len(before):]
    assert [row["role"] for row in lost] == ["user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert lost[0]["content"] == "clean the cache"
    assert lost[1]["content"] == "First the folder." and lost[1]["tool_calls"][0]["args"] == {"cmd_command": "rm -r cache"}
    assert lost[2]["content"] == "removed 14 files" and lost[2]["tool_call_id"] == lost[1]["tool_calls"][0]["id"]
    assert "no result" in lost[4]["content"].lower()
    assert lost[5]["content"].startswith("Now I am half") and "engine stopped" in lost[5]["content"]


def test_a_turn_saved_before_the_engine_died_is_not_added_twice(chat):  # noqa: F811
    bridge, session, runtime = chat
    process = Live(bridge, session)
    bridge.processes[session["id"]] = process
    bridge.process_options[session["id"]] = bridge.engine_options(session, {})
    bridge.send_message({"id": session["id"], "text": "clean the cache"})
    bridge.receive(session["id"], {"type": "content", "payload": "Done."})
    # The engine saved the turn (it was closed in good order), and only then went.
    time.sleep(.05)
    saved = json.dumps({"messages": [{"role": "user", "content": "clean the cache"}, {"role": "assistant", "content": "Done."}]})
    (runtime / "memory.json").write_text(saved, encoding="utf-8")
    bridge.receive(session["id"], {"type": "worker_exit", "payload": None})
    assert (runtime / "memory.json").read_text(encoding="utf-8") == saved


def test_the_app_that_died_with_a_turn_at_work_adds_it_at_its_next_start(tmp_path):
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    app, bridge, session = bridge_with_chat(tmp_path)
    session.update(status="running", messages=[asked("m1", "fix the parser", at="2026-12-20T10:00:00+00:00"),
                                               {**answer("a1", "Half of"), "complete": False}])
    bridge.store.save(session)
    bridge.close()
    again = Bridge(Settings(tmp_path / "data"))
    try:
        rows = json.loads((again.settings.directory / "runtime" / session["id"] / "memory.json").read_text(encoding="utf-8"))["messages"]
        assert rows[0] == {"role": "user", "content": "fix the parser"} and rows[1]["content"].startswith("Half of")
    finally:
        again.close()


# -- Goals and the queue ---------------------------------------------------------------------------

def with_goal(bridge, session, **more):
    session.update(goal=goals.new("GET /health answers"), status="idle", **more)
    process = FakeProcess()
    bridge.processes[session["id"]] = process
    bridge.goal_after_turn(session["id"])
    return [command for command in process.written if command["type"] == "goal_check"]


def test_a_goal_is_checked_while_a_command_runs_and_the_judge_hears_of_it(chat):  # noqa: F811
    bridge, session, _ = chat
    checks = with_goal(bridge, session, background_running=1, background_tasks=[{"id": "b", "label": "npm run dev", "status": "running"}])
    assert len(checks) == 1 and checks[0]["running"] == ["npm run dev"]
    assert "npm run dev" in goals.judge_message("x", checks[0]["running"]) and "running" in goals.judge_message("x", checks[0]["running"])
    assert goals.judge_message("x") == goals.JUDGE.format(condition="x")


def test_a_goal_waits_for_a_subagent_and_is_checked_when_it_ends_without_a_turn(chat):  # noqa: F811
    bridge, session, _ = chat
    agents = {"s1": {"id": "s1", "name": "Scout", "status": "running", "messages": [], "stats": {}}}
    assert with_goal(bridge, session, subagents=agents) == [] and session["goal"]["waiting"]
    bridge.receive(session["id"], {"type": "subagent_status", "payload": {"id": "s1", "status": "stopped"}})
    process = bridge.processes[session["id"]]
    spin_until(bridge.app, lambda: any(command["type"] == "goal_check" for command in process.written), timeout=5)
    assert not session["goal"]["waiting"]


@pytest.mark.parametrize("text,verdict,reason", [
    ('{"verdict": "met", "reason": "GET /health answers {\\"ok\\": true} now."}', "met", 'GET /health answers {"ok": true} now.'),
    ('Evidence: {"ok": true}\n```json\n{"verdict": "not_met", "reason": "function f() { return 1; } is missing"}\n```', "not_met",
     "function f() { return 1; } is missing"),
    ('{"verdict": "impossible", "reason": "no {braces", "more": {"a": {"b": 1}}}', "impossible", "no {braces"),
    ("I think {so}", "unknown", "I think {so}"),
])
def test_the_judges_answer_is_read_as_json(text, verdict, reason):
    assert goals.verdict_of(text) == (verdict, reason)


def test_a_task_stopped_while_its_engine_starts_frees_the_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, _ = bridge_with_chat(tmp_path, {"task_queue": True})
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        for text in ("the first task", "the second task"):
            bridge.request(json.dumps({"id": "a", "method": "queue", "args": {"action": "add", "text": text, "project": str(tmp_path)}}))
            assert responses[-1]["error"] is None, responses[-1]
        bridge.request(json.dumps({"id": "s", "method": "queue", "args": {"action": "start"}}))
        spin_until(app, lambda: bridge.queue.tasks[0]["status"] == "running", timeout=5)
        chat_id = bridge.queue.tasks[0]["chat"]
        bridge.request(json.dumps({"id": "c", "method": "cancel", "args": {"id": chat_id}}))
        spin_until(app, lambda: bridge.queue.tasks[1]["status"] == "running", timeout=5)
        assert bridge.queue.tasks[0]["status"] == "stopped"
    finally:
        bridge.close()


def test_a_webhooks_run_stopped_while_its_engine_starts_is_over(chat):  # noqa: F811
    bridge, session, _ = chat
    ended = []
    bridge.webhooks.finished = lambda sid, failed=False: ended.append((sid, failed))
    bridge.webhooks.runs[session["id"]] = {}
    bridge.send_message({"id": session["id"], "text": "run it"})
    rpc(bridge, "cancel", id=session["id"])
    bridge.webhooks.runs.clear()
    assert ended == [(session["id"], True)]


# -- The page's question ---------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_nothing_lost_page import calls, fast, open_chat, reply, typed, until  # noqa: F401,E402

ASKS = """return method === 'send' && args.background === undefined ? { result: { ask: 'background', running: ['npm run dev', 'Scout'], stay: true, model: 'org/old-model' } }
                                                                    : null"""


@pytest.mark.parametrize("button,background", [("Остановить и продолжить", "stop"), ("Остаться на old-model", "stay"), ("Отмена", None)])
def test_the_page_asks_before_the_work_is_stopped(fast, button, background):  # noqa: F811
    page = fast  # noqa: F811
    open_chat(page)
    reply(page, ASKS)
    page.fill("#prompt", "go on")
    page.press("#prompt", "Enter")
    box = page.locator(".settings-confirm-box")
    expect(box).to_contain_text("«npm run dev», «Scout»")
    box.get_by_role("button", name=button).click()
    expect(box).to_have_count(0)
    if background:
        assert until(lambda: calls(page, "send")[-1].get("background") == background)
        assert until(lambda: typed(page) == "")
    else:
        assert until(lambda: typed(page) == "go on") and len(calls(page, "send")) == 1
