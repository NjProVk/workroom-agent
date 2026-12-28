"""The turn limit and the loop guard, scheduled tasks, new-answer marks, tokens per answer and bookmarks."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json

import pytest

from sim_gui.engine import turn_guard
from sim_gui.engine.turn_guard import TurnGuard
from sim_gui.services import schedules
from sim_gui.services.settings import Settings, DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)


class FakeWorker:
    """What the guard asks of the chat's worker: a hint, a stop, a question with answers."""

    def __init__(self, answers=()):
        self.notes, self.stopped, self.asked = [], 0, []
        self.answers = list(answers)

    def guard_note(self, text):
        self.notes.append(text)

    def stop_turn(self):
        self.stopped += 1

    def ask_choice(self, message, options, timeout, source):
        self.asked.append((message, options, timeout, source))
        answer = self.answers.pop(0) if self.answers else None
        return options[answer] if isinstance(answer, int) else answer


def guard(worker, **options):
    result = TurnGuard(worker)
    result.configure({"language": "en", **options})
    result.start_turn()
    return result


def call(guard_, name="read_file", args=None):
    return guard_.check({"name": name, "args": args if args is not None else {"path": "a.py"}})


def test_the_same_call_in_a_row_gets_a_hint_then_a_question():
    worker = FakeWorker(answers=[0])  # "Go on"
    watch = guard(worker, loop_guard_warn=3, loop_guard_ask=5, loop_guard_timeout=120)
    assert [call(watch) for _ in range(2)] == [None, None] and worker.notes == []
    assert call(watch) is None and "3 times in a row" in worker.notes[0]  # the third goes ahead, with a hint
    assert call(watch) is None
    assert call(watch) is None  # the fifth: the user chose to go on
    message, options, timeout, source = worker.asked[0]
    assert "read_file" in message and options[0] == "Go on" and timeout == 120 and source == "loop_guard"
    # Going on starts the count again; another call in between starts it too.
    assert call(watch, args={"path": "b.py"}) is None and len(worker.asked) == 1


def test_a_command_run_again_is_the_same_call_whatever_its_label_says():
    # A model that numbers its attempts in the description ran one failing command thirty times.
    worker = FakeWorker(answers=[1])  # "Stop the turn"
    watch = guard(worker, loop_guard_warn=3, loop_guard_ask=5)
    run = [call(watch, "run_command", {"cmd_command": "python flaky.py", "description": f"Run flaky.py (attempt {number})",
                                       "cwd": None}) for number in range(1, 6)]
    assert run[:4] == [None] * 4 and "3 times in a row" in worker.notes[0]
    assert run[4]["behavior"] == "deny" and worker.stopped == 1 and len(worker.asked) == 1
    # Spaces do not make another command; another command, folder or way of running does.
    same = turn_guard.signature("run_command", {"cmd_command": "python  flaky.py ", "description": "again"})
    assert same == turn_guard.signature("run_command", {"cmd_command": "python flaky.py", "background": False})
    assert same != turn_guard.signature("run_command", {"cmd_command": "python flaky.py --verbose"})
    assert same != turn_guard.signature("run_command", {"cmd_command": "python flaky.py", "cwd": "sub"})
    assert same != turn_guard.signature("run_command", {"cmd_command": "python flaky.py", "background": True})
    # Any other tool's description is what the call is about.
    assert turn_guard.signature("create_ticket", {"description": "a"}) != turn_guard.signature("create_ticket", {"description": "b"})


def test_stop_on_an_open_guard_card_is_not_taken_for_the_users_words():
    # Stop answered every open card with "n"; the guard heard it as words of the user's own and the
    # agent went on with a new turn after Stop.
    class Cancelled:
        def __init__(self):
            import threading
            self.cancel = threading.Event()
            self.cancel.set()
    worker = FakeWorker(answers=["n"])
    worker.control = Cancelled()
    watch = guard(worker, loop_guard_warn=3, loop_guard_ask=5, loop_guard_timeout=120)
    for _ in range(5):
        call(watch)
    assert worker.asked and not any(note == "n" for note in worker.notes)


def test_a_stopped_turn_gives_text_questions_no_words():
    from sim_gui.engine.worker import Worker
    import threading
    worker = Worker.__new__(Worker)
    worker.lock, worker.control, worker.shutting_down = threading.RLock(), None, False
    worker.pending = {"a": {"event": threading.Event(), "value": None, "kind": "text"},
                      "b": {"event": threading.Event(), "value": None, "kind": "approval"},
                      "c": {"event": threading.Event(), "value": None, "kind": "app"}}
    worker.answer_all_on_stop()
    assert [worker.pending[key]["value"] for key in "abc"] == ["", "n", None]


def test_a_question_carries_what_the_engine_adds_beside_its_text(monkeypatch):
    # A local address card: the address travels with the question, so the card can allow it always.
    import threading
    import time
    from agent_sim.core.confirmation import QUESTION_EXTRA
    from sim_gui.engine import worker as module
    sent = []
    monkeypatch.setattr(module, "emit", lambda kind, payload: sent.append((kind, payload)))
    worker = module.Worker.__new__(module.Worker)
    worker.lock, worker.control, worker.shutting_down = threading.RLock(), None, False
    worker.pending, worker.desk, worker.permission_context, worker.options = {}, None, None, {}
    worker.recent_calls, worker.latest_calls, worker.command_copies, worker.timeline = {}, {}, None, None
    worker.device_gate, worker.secrets = None, None

    def answer():
        while not worker.pending:
            time.sleep(0.01)
        item = next(iter(worker.pending.values()))
        item["value"] = "a"
        item["event"].set()
    threading.Thread(target=answer, daemon=True).start()
    token = QUESTION_EXTRA.set({"local_address": "192.168.1.20:8080"})
    try:
        assert worker.question("tool_confirm", "Allow a local address?\nAddress: 192.168.1.20:8080") == "a"
    finally:
        QUESTION_EXTRA.reset(token)
    question = next(payload for kind, payload in sent if kind == "question")
    assert question["local_address"] == "192.168.1.20:8080"
    assert question["view"]["rows"] == [["Address", "192.168.1.20:8080"]]


def test_a_loop_nobody_answers_ends_with_the_agent_saying_it_is_stuck():
    worker = FakeWorker(answers=[None])
    watch = guard(worker, loop_guard_warn=2, loop_guard_ask=3)
    for _ in range(2):
        call(watch)
    refused = call(watch)
    assert refused["behavior"] == "deny" and "most likely stuck in a loop" in refused["reason"]
    # Every later call of the turn is refused with the same words; the next turn starts clean.
    assert call(watch, name="write_file", args={"path": "x"})["reason"] == refused["reason"]
    watch.start_turn()
    assert call(watch, name="write_file", args={"path": "x"}) is None
    # "Stop the turn" stops it.
    stopper = FakeWorker(answers=[1])
    watch = guard(stopper, loop_guard_warn=2, loop_guard_ask=3)
    for _ in range(3):
        result = call(watch)
    assert result["behavior"] == "deny" and stopper.stopped == 1


def test_a_subagent_in_a_loop_is_refused_without_asking():
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    worker = FakeWorker()
    watch = guard(worker, loop_guard_warn=2, loop_guard_ask=3)
    token = CURRENT_SUBAGENT.set({"id": "sa1", "name": "Explorer"})
    try:
        results = [call(watch) for _ in range(3)]
    finally:
        CURRENT_SUBAGENT.reset(token)
    assert results[2]["behavior"] == "deny" and "Refused" in results[2]["reason"] and worker.asked == []
    # The main agent's own count is apart from the subagent's.
    assert call(watch) is None


def test_the_turn_limit_asks_and_applies_the_default_when_nobody_answers():
    worker = FakeWorker(answers=[0, None])
    watch = guard(worker, turn_limit_enabled=True, turn_limit_calls=5, turn_limit_minutes=600,
                  turn_limit_default="answer", loop_guard_enabled=False)
    assert [call(watch, args={"n": index}) for index in range(5)] == [None] * 5
    assert call(watch, args={"n": 5}) is None and "5 tool calls" in worker.asked[0][0]  # going on grants 5 more
    assert [call(watch, args={"n": index}) for index in range(6, 10)] == [None] * 4
    refused = call(watch, args={"n": 10})  # nobody answered: the default, answer now
    assert refused["reason"] == turn_guard.ANSWER_NOW and call(watch, args={"n": 11})["reason"] == turn_guard.ANSWER_NOW
    # Words of the user's own: the agent goes on and hears them.
    talker = FakeWorker(answers=["use the cache instead"])
    watch = guard(talker, turn_limit_enabled=True, turn_limit_calls=5, loop_guard_enabled=False)
    for index in range(6):
        result = call(watch, args={"n": index})
    assert result is None and talker.notes == ["use the cache instead"]
    # By time as well as by calls.
    timer = FakeWorker(answers=[1])
    watch = guard(timer, turn_limit_enabled=True, turn_limit_minutes=1, turn_limit_calls=1000, loop_guard_enabled=False)
    watch.started -= 61
    assert call(watch)["reason"] == turn_guard.STOPPED and timer.stopped == 1


def test_the_hook_waits_for_the_user_away_from_the_engines_event_loop():
    worker = FakeWorker(answers=[0])
    watch = guard(worker, loop_guard_warn=2, loop_guard_ask=3)

    async def run():
        values = [watch.pre_tool_use({"name": "grep", "args": {"q": "x"}}) for _ in range(3)]
        # Decided at once while nobody is asked; only the question waits, away from the loop.
        assert values[:2] == [None, None] and asyncio.iscoroutine(values[2])
        return await values[2]

    assert asyncio.run(run()) is None and worker.asked


def test_scheduled_tasks_are_checked_and_know_when_they_run():
    now = datetime(2026, 11, 23, 10, 30)  # a Monday
    rows = schedules.clean([
        {"id": "daily", "name": "Build", "prompt": "run the build", "repeat": "daily", "time": "09:00", "created": "2026-11-01T00:00:00"},
        {"id": "week", "name": "Report", "prompt": "weekly report", "repeat": "weekdays", "time": "08:00", "days": [4, "2", 9],
         "created": "2026-11-01T00:00:00"},
        {"id": "every", "name": "Ping", "prompt": "check the server", "repeat": "interval", "every": 15, "created": "2026-11-23T10:00:00"},
        {"id": "once", "name": "Once", "prompt": "do it", "repeat": "once", "date": "2026-11-24", "time": "07:15", "target": "chat",
         "session_id": "abc"},
    ], now)
    daily, week, every, once = rows
    assert week["days"] == [2, 4] and once["created"] == "2026-11-23T10:30:00" and every["target"] == "new"
    assert schedules.last_due(daily, now) == datetime(2026, 11, 23, 9, 0)
    assert schedules.next_due(daily, now) == datetime(2026, 11, 24, 9, 0)
    assert schedules.last_due(week, now) == datetime(2026, 11, 20, 8, 0)  # last Friday
    assert schedules.next_due(week, now) == datetime(2026, 11, 25, 8, 0)  # Wednesday
    assert schedules.last_due(every, now) == datetime(2026, 11, 23, 10, 30)
    assert schedules.next_due(every, now) == datetime(2026, 11, 23, 10, 45)
    assert schedules.last_due(once, now) is None and schedules.next_due(once, now) == datetime(2026, 11, 24, 7, 15)
    # Due only after the app started, after it was saved and after its last run: nothing is caught up.
    since = datetime(2026, 11, 23, 8, 0)
    assert schedules.due(daily, now, since, None) == datetime(2026, 11, 23, 9, 0)
    assert schedules.due(daily, now, since, datetime(2026, 11, 23, 9, 0, 5)) is None
    assert schedules.due(daily, now, datetime(2026, 11, 23, 9, 30), None) is None
    assert schedules.due({**daily, "enabled": False}, now, since, None) is None
    for bad in ([{"id": "x1x", "name": "", "prompt": "p", "repeat": "daily"}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "hourly"}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "daily", "time": "25:00"}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "weekdays", "days": []}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "interval", "every": 1}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "once"}],
                [{"id": "x1x", "name": "n", "prompt": "p", "repeat": "daily", "target": "chat"}]):
        with pytest.raises(ValueError):
            schedules.clean(bad, now)


AHEAD = datetime(2027, 2, 10, 9, 0, 20)  # where the computer's clock once was by mistake


def test_what_was_noted_under_a_clock_that_ran_ahead_does_not_count():
    daily = {"id": "daily", "enabled": True, "repeat": "daily", "time": "09:00", "created": "2026-11-01T00:00:00"}
    now = datetime(2026, 12, 6, 12, 0)  # put right
    since = schedules.counted_from(datetime(2026, 12, 1), AHEAD, now)
    assert since == schedules.counted_from(AHEAD, None, now) == now  # the app looked, or was started, while it was wrong
    assert schedules.due(daily, now, since, AHEAD) is None  # nothing is caught up
    assert schedules.due(daily, datetime(2026, 12, 7, 9, 0, 20), since, AHEAD) == datetime(2026, 12, 7, 9, 0)
    assert schedules.due(daily, now, AHEAD, None) is None
    # Saved while it was wrong: every hour is every hour from now on.
    hourly = {"id": "hourly", "enabled": True, "repeat": "interval", "every": 60, "created": AHEAD.isoformat()}
    assert schedules.next_due(hourly, now) == datetime(2026, 12, 6, 12, 0, 20)
    assert schedules.due(hourly, datetime(2026, 12, 6, 12, 1), now, None) == datetime(2026, 12, 6, 12, 0, 20)
    # The hour that comes twice when summer time ends, or a second set right, runs nothing twice.
    ran, again, start = datetime(2026, 10, 25, 2, 30, 20), datetime(2026, 10, 25, 2, 0, 10), datetime(2026, 10, 20)
    night = {**daily, "time": "02:30", "created": "2026-10-01T00:00:00"}
    assert schedules.counted_from(start, ran, again) == start
    assert schedules.due(night, again, start, ran) is schedules.due(night, datetime(2026, 10, 25, 2, 30, 5), start, ran) is None


def test_a_task_switched_on_counts_from_that_minute():
    # Switched on at 21:14, a daily task of 19:14 began at once, while the page said "next: tomorrow, 19:14".
    morning, evening = datetime(2026, 12, 1, 8, 0), datetime(2026, 12, 1, 21, 14)
    off = schedules.clean([{"id": "daily", "name": "Build", "prompt": "p", "repeat": "daily", "time": "19:14", "enabled": False}], datetime(2026, 11, 1), was=[])
    on = schedules.clean([{**off[0], "enabled": True}], evening, was=off)
    assert schedules.due(on[0], evening + timedelta(seconds=9), morning, None) is None
    assert schedules.due(on[0], datetime(2026, 12, 2, 19, 14, 9), morning, None) == datetime(2026, 12, 2, 19, 14)
    # Given an hour that has passed today; a new name or prompt alone moves nothing.
    late = datetime(2026, 12, 2, 12, 0)
    moved = schedules.clean([{**on[0], "time": "11:00"}], late, was=on)
    assert schedules.due(moved[0], late, morning, None) is None and schedules.due(moved[0], datetime(2026, 12, 3, 11, 0, 5), morning, None)
    named = schedules.clean([{**moved[0], "name": "Another", "prompt": "q"}], datetime(2026, 12, 3, 11, 0, 3), was=moved)
    assert named[0]["since"] == moved[0]["since"] and schedules.due(named[0], datetime(2026, 12, 3, 11, 0, 5), morning, None)
    # One from a file of settings was saved long ago somewhere else.
    brought = schedules.clean([{**on[0], "id": "brought", "created": "2026-01-01T00:00:00"}], evening, was=on)
    assert schedules.due(brought[0], evening, morning, None) is None


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_nothing_is_missed_while_the_schedule_is_off(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    started = []
    bridge.start_schedule = lambda row, **_more: started.append(row["id"])
    try:
        bridge.settings.save({"schedules": [{"id": "daily", "name": "Build", "prompt": "p", "repeat": "daily", "time": "09:00", "created": "2026-11-01T00:00:00"}]})
        bridge.settings.values["schedules"][0]["since"] = ""
        bridge.schedule_since, bridge.schedule_seen = datetime(2026, 11, 23, 8, 0), None
        bridge.settings.save({"schedules_enabled": False})
        bridge.run_schedules(datetime(2026, 11, 23, 10, 0))
        bridge.settings.save({"schedules_enabled": True})
        bridge.run_schedules(datetime(2026, 11, 23, 10, 0, 20))
        assert started == []
        bridge.run_schedules(datetime(2026, 11, 24, 9, 0, 10))
        assert started == ["daily"]
    finally:
        bridge.close()


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_guard_and_schedule_settings_are_checked(tmp_path):
    settings = Settings(tmp_path / "data")
    with pytest.raises(ValueError, match="Loop guard"):
        settings.save({"loop_guard_warn": 5, "loop_guard_ask": 5})
    with pytest.raises(ValueError):
        settings.save({"turn_limit_default": "explode"})
    saved = settings.save({"turn_limit_enabled": True, "turn_limit_minutes": 10, "schedules": [
        {"id": "nightly", "name": "Nightly", "prompt": "build it", "repeat": "daily", "time": "03:00"}]})
    assert saved["turn_limit_minutes"] == 10 and saved["schedules"][0]["created"]
    assert settings.defaults()["loop_guard_ask"] == 5 and "schedules" not in settings.defaults()


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_a_new_answer_elsewhere_marks_the_chat_and_each_answer_keeps_its_tokens(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        bridge.visible = "another-chat"
        bridge.receive(sid, {"type": "content", "payload": "Done."})
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 45200, "written": 830, "calls": 3, "exact": True}})
        bridge.receive(sid, {"type": "turn_finished"})
        assert session["unread"] is True and bridge.summary(session)["unread"] is True
        assert session["messages"][-1]["usage"] == {"read": 45200, "written": 830, "calls": 3, "exact": True}
        bridge.request(json.dumps({"id": "g", "method": "get_session", "args": {"id": sid}}))
        assert "unread" not in session
        # In the chat being looked at, no mark; and the switch turns it off.
        bridge.receive(sid, {"type": "content", "payload": "More."})
        bridge.receive(sid, {"type": "turn_finished"})
        assert "unread" not in session
        bridge.settings.save({"mark_unread": False})
        bridge.visible = "another-chat"
        bridge.receive(sid, {"type": "content", "payload": "Again."})
        bridge.receive(sid, {"type": "turn_finished"})
        assert "unread" not in session
        # Bookmarks: set, listed for the chat and for all chats, removed.
        answer = session["messages"][-1]["id"]
        assert bridge.set_bookmark({"id": sid, "message_id": answer, "value": True}) is True
        rows = bridge.bookmarks(sid)
        assert [row["message_id"] for row in rows] == [answer] and rows[0]["snippet"] == "Again." and rows[0]["role"] == "assistant"
        assert [row["message_id"] for row in bridge.bookmarks()] == [answer]
        bridge.set_bookmark({"id": sid, "message_id": answer, "value": False})
        assert bridge.bookmarks() == [] and "bookmark" not in session["messages"][-1]
        with pytest.raises(ValueError):
            bridge.set_bookmark({"id": sid, "message_id": "gone", "value": True})
        # The guard's own question says how long it waits; the worker acts when the time is up.
        bridge.receive(sid, {"type": "question", "payload": {"id": "q", "kind": "text", "message": "Go on?", "timeout": 120,
                                                             "options": ["Go on", "Stop"], "source": "turn_limit"}})
        assert 115 < session["question"]["deadline"] - __import__("time").time() <= 120
    finally:
        bridge.close()


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_a_scheduled_task_starts_a_chat_or_waits_for_its_own(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"turn_limit_enabled": True, "turn_limit_calls": 50})
    sid = session["id"]
    rows = [{"id": "nightly", "name": "Nightly", "prompt": "build it", "repeat": "daily", "time": "09:00",
             "created": "2026-11-01T00:00:00", "target": "new", "folder": str(tmp_path)},
            {"id": "mine", "name": "Mine", "prompt": "check this chat", "repeat": "interval", "every": 15,
             "created": "2026-11-23T10:00:00", "target": "chat", "session_id": sid}]
    bridge.settings.save({"schedules": rows})
    try:
        before = set(bridge.sessions)
        bridge.schedule_since = datetime(2026, 11, 23, 8, 0)
        bridge.run_schedules(datetime(2026, 11, 23, 10, 31))
        created = [bridge.sessions[key] for key in set(bridge.sessions) - before]
        assert len(created) == 1 and created[0]["title"].startswith("Nightly") and created[0]["project"] == str(tmp_path)
        message = created[0]["messages"][-1]
        assert message["text"] == "build it" and message["scheduled"] == "Nightly"
        sent = bridge.processes[created[0]["id"]].outbox[-1]
        assert sent["guard"]["turn_limit_enabled"] is True and sent["guard"]["turn_limit_calls"] == 50
        assert bridge.visible != created[0]["id"]  # the chat being looked at stays open
        # Its own chat: started, then a later time while it works waits for the turn to end.
        assert session["messages"][-1]["scheduled"] == "Mine"
        assert bridge.schedule_state["mine"]["chat"] == sid
        session["status"] = "running"
        bridge.run_schedules(datetime(2026, 11, 23, 10, 46))
        assert bridge.pending_schedules == {sid: ["mine"]}
        assert bridge.schedules_view()["tasks"]["mine"]["waiting"] is True
        # Switched off while it waits: it does not start after all.
        session["status"], said = "idle", len(session["messages"])
        bridge.settings.save({"schedules": [rows[0], {**rows[1], "enabled": False}]})
        bridge.flush_schedules(sid)
        assert session["status"] == "idle" and len(session["messages"]) == said and sid not in bridge.pending_schedules
        bridge.settings.save({"schedules": rows})
        bridge.pending_schedules[sid] = ["mine"]
        bridge.flush_schedules(sid)
        assert sid not in bridge.pending_schedules and session["status"] in {"starting", "running"}
        # Not twice for the same time; the state survives in a file.
        count = len(bridge.sessions)
        bridge.run_schedules(datetime(2026, 11, 23, 10, 47))
        assert len(bridge.sessions) == count
        saved = json.loads((bridge.settings.directory / "schedule-state.json").read_text(encoding="utf-8"))
        assert set(saved) == {"nightly", "mine"}
        # The clock ran ahead for a while: the task goes on from where it was put right, and no sooner than planned.
        for moment, more in ((AHEAD, 1), (datetime(2026, 12, 6, 12, 0), 0), (datetime(2026, 12, 7, 9, 0, 20), 1)):
            count = len(bridge.sessions)
            session["status"] = "idle"
            bridge.run_schedules(moment)
            assert len(bridge.sessions) == count + more
        count = len(bridge.sessions)
        # Switched off: nothing starts.
        bridge.settings.save({"schedules_enabled": False})
        bridge.run_schedules(datetime(2026, 11, 24, 9, 1))
        assert len(bridge.sessions) == count
        responses = []
        bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
        bridge.request(json.dumps({"id": "r", "method": "schedule_run", "args": {"id": "missing"}}))
        assert responses[-1]["error"] == "Save this task first"
    finally:
        bridge.close()


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_a_live_engine_hears_the_hint_and_stops_when_stuck(tmp_path, api):
    from test_worker_integration import Client

    def main(messages):
        results = [str(message.get("content")) for message in messages if message.get("role") == "tool"]
        if any("stuck in a loop" in result for result in results):
            return None  # the agent gives up and answers
        return "read_file", {"path": "same.txt"}

    api.main_script = main
    # The server reports what each answer read and wrote, as llama.cpp does.
    api.usage = {"prompt_tokens": 1200, "completion_tokens": 30, "total_tokens": 1230}
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    (client.project / "same.txt").write_text("nothing new\n", encoding="utf-8")
    try:
        client.send(type="send", text="Read same.txt until it changes", steering_wait=True,
                    guard={"loop_guard_enabled": True, "loop_guard_warn": 2, "loop_guard_ask": 3,
                           "loop_guard_timeout": 60, "language": "en"})
        question = client.until("question", timeout=60)["payload"]
        assert question["source"] == "loop_guard" and question["timeout"] == 60 and "read_file" in question["message"]
        assert question["options"] == ["Go on", "Stop the turn", "Have it say it is stuck"]
        client.send(type="answer", id=question["id"], value="Have it say it is stuck")
        usage = client.until("turn_usage", timeout=60)["payload"]
        client.until("turn_finished", timeout=30)
        refused = [event["payload"]["content"] for event in client.seen
                   if event["type"] == "tool_result" and "stuck in a loop" in str(event["payload"].get("content"))]
        assert refused, "the third identical call was refused with the loop message"
        # The hint at the second call reached the model with the next step.
        assert any("2 times in a row" in json.dumps(request["messages"], ensure_ascii=False) for request in api.requests)
        assert usage["exact"] and usage["read"] == 1200 and usage["calls"] >= 3 and usage["written"] == 30 * usage["calls"]
    finally:
        client.close()


def test_the_reason_of_a_refusal_is_asked_as_such(monkeypatch):
    # "Deny with a reason" asks for the reason with a typed question; the host hears what it is for,
    # so its card is not drawn as a question of the agent's.
    from agent_sim.core import confirmation
    from agent_sim.ui import prompt_bridge
    asked = []

    def request(kind, message, default=None, check=None):
        asked.append((kind, dict(confirmation.QUESTION_EXTRA.get() or {})))
        return True, "r" if kind != "text" else "use the staging database"
    monkeypatch.setattr(prompt_bridge, "request", request)
    decision = confirmation._confirm_action("Run it?", "Approval", False, None, lambda: None, "this tool", "red", None)
    assert not decision and decision.reason == "use the staging database"
    assert asked == [("tool_confirm", {}), ("text", {"purpose": "deny_reason"})]
    assert confirmation.QUESTION_EXTRA.get() is None
