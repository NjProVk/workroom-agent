"""Tasks (Settings -> Experimental): the queue does tasks one after another, each in a chat of its own,
and says what became of each; the board shows the chats by what they are doing."""
from __future__ import annotations

from datetime import datetime, timedelta
import json

import pytest
from PySide6.QtCore import QCoreApplication

from sim_gui import task_queue
from sim_gui.bridge import Bridge
from sim_gui.engine.process import AgentProcess
from sim_gui.services.settings import Settings
from test_qt_bridge import FakeProcess


@pytest.fixture
def queue_app(tmp_path, monkeypatch):
    """A bridge whose engines never start: each chat's turn is played by the test."""
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    project = tmp_path / "shop"
    project.mkdir()
    settings.save({"default_project": str(project), "task_queue": True, "task_board": True})
    bridge = Bridge(settings)
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    yield app, bridge, project, events
    bridge.close()


def add(bridge, text, **values):
    return bridge.queue.action({"action": "add", "text": text, **values})


def task(bridge, text):
    return next(row for row in bridge.queue.view()["tasks"] if row["text"] == text)


def answer(bridge, sid, text="Done.", files=(), tool=True):
    """A chat's turn: a tool call, the answer, the files it changed, the end."""
    bridge.sessions[sid]["status"] = "running"
    if tool:
        bridge.receive(sid, {"type": "tool_call", "payload": {"name": "edit_file", "args": {"path": "src/cart.py"}, "call_id": "c1"}})
        bridge.receive(sid, {"type": "tool_result", "payload": {"name": "edit_file", "call_id": "c1", "content": "ok"}})
    bridge.receive(sid, {"type": "content", "payload": text})
    if files:
        bridge.receive(sid, {"type": "turn_files", "payload": {"files": [{"path": path, "backup": "", "after_hash": "x"} for path in files]}})
    bridge.receive(sid, {"type": "turn_finished"})


def test_the_queue_does_its_tasks_in_order_each_in_a_chat_of_its_own(queue_app):
    app, bridge, project, events = queue_app
    add(bridge, "Update the dependencies\nand fix the tests", folder=str(project), permission_mode="acceptEdits")
    add(bridge, "Translate the README", folder=str(project), model="qwen3-coder")
    view = add(bridge, "Compare three queue libraries")
    assert [row["status"] for row in view["tasks"]] == ["waiting"] * 3 and view["run"]["state"] == "idle"
    assert view["tasks"][0]["title"] == "Update the dependencies" and view["tasks"][0]["project"] == "shop"
    assert view["tasks"][2]["project"] == "" and view["counts"]["waiting"] == 3
    bridge.queue.action({"action": "start"})
    first = task(bridge, "Update the dependencies\nand fix the tests")
    # One at a time: the first has a chat with the task as its first message, the others wait.
    assert first["status"] == "running" and task(bridge, "Translate the README")["status"] == "waiting"
    session = bridge.sessions[first["chat"]]
    assert session["title"] == "Update the dependencies" and session["project"] == str(project) and session["queue_task"] == first["id"]
    assert session["messages"][0]["text"].startswith("Update the dependencies") and session["messages"][0]["scheduled"]
    sent = bridge.processes[first["chat"]].outbox[-1]
    assert sent["type"] == "send" and bridge.process_options[first["chat"]]["permission_mode"] == "acceptEdits"
    assert bridge.visible != first["chat"]  # the chat the user looks at stays theirs
    answer(bridge, first["chat"], files=["a.py", "b.py", "a.py"])
    first = task(bridge, first["text"])
    assert first["status"] == "done" and first["files"] == 2 and first["finished"] >= first["started"]
    # The next one started by itself, with its own model.
    second = task(bridge, "Translate the README")
    assert second["status"] == "running" and bridge.process_options[second["chat"]]["model"] == "qwen3-coder"
    answer(bridge, second["chat"], tool=False)
    third = task(bridge, "Compare three queue libraries")
    assert third["status"] == "running" and bridge.sessions[third["chat"]].get("temporary") is True
    assert not [row for row in events if row["type"] == "queue_done"]
    answer(bridge, third["chat"])
    view = bridge.queue.view()
    assert [row["status"] for row in view["tasks"]] == ["done"] * 3 and view["run"]["state"] == "idle" and view["run"]["finished"]
    assert [row["payload"] for row in events if row["type"] == "queue_done"] == [{"done": 3, "asking": 0, "failed": 0, "stopped": 0}]
    # Finished tasks are cleared by hand; a later message in a finished task's chat changes nothing.
    answer(bridge, first["chat"], "And one more thing.")
    assert task(bridge, first["text"])["status"] == "done"
    assert bridge.queue.action({"action": "clear"})["tasks"] == []


def test_a_task_that_fails_is_noted_and_the_queue_goes_on_or_stops(queue_app):
    app, bridge, project, events = queue_app
    add(bridge, "First", folder=str(project))
    add(bridge, "Second", folder=str(project))
    add(bridge, "Third", folder=str(project))
    bridge.queue.action({"action": "start"})
    first = task(bridge, "First")
    sid = first["chat"]
    bridge.sessions[sid]["status"] = "running"
    bridge.receive(sid, {"type": "content", "payload": "Working"})
    bridge.receive(sid, {"type": "error", "payload": "the tool server crashed"})
    bridge.receive(sid, {"type": "turn_finished"})
    first = task(bridge, "First")
    assert first["status"] == "failed" and first["note"] == {"key": "queueNoteError", "detail": "the tool server crashed"}
    assert task(bridge, "Second")["status"] == "running"  # it goes on
    # Told to stop at an error: the run ends there, and the rest waits.
    bridge.queue.action({"action": "options", "continue_on_error": False, "defer_questions": True})
    second = task(bridge, "Second")
    bridge.sessions[second["chat"]]["status"] = "running"
    bridge.receive(second["chat"], {"type": "content", "payload": "Half"})
    bridge.receive(second["chat"], {"type": "cancelled"})
    bridge.receive(second["chat"], {"type": "turn_finished"})
    view = bridge.queue.view()
    assert task(bridge, "Second")["status"] == "stopped" and task(bridge, "Third")["status"] == "waiting"
    assert view["run"]["state"] == "idle" and view["counts"] == {"waiting": 1, "running": 0, "asking": 0, "done": 0, "failed": 1, "stopped": 1}
    # Tried again: the task goes to the end of the queue as a new one.
    view = bridge.queue.action({"action": "retry", "id": first["id"]})
    assert [row["text"] for row in view["tasks"] if row["status"] == "waiting"] == ["Third", "First"]
    assert task(bridge, "First")["chat"] == "" and task(bridge, "First")["note"] is None
    # An engine that ends in the middle of a task is a failure too.
    bridge.queue.action({"action": "start"})
    third = task(bridge, "Third")
    bridge.sessions[third["chat"]]["status"] = "running"
    bridge.receive(third["chat"], {"type": "worker_exit"})
    assert task(bridge, "Third")["status"] == "failed" and task(bridge, "Third")["note"]["key"] == "queueNoteClosed"
    # A folder that is gone fails the task before any chat is made.
    gone = add(bridge, "Nowhere", folder=str(project))["tasks"][-1]
    bridge.queue.find(gone["id"])["folder"] = str(project / "gone")
    bridge.queue.action({"action": "options", "continue_on_error": True, "defer_questions": True})
    bridge.queue.action({"action": "start"}) if bridge.queue.run["state"] != "running" else None
    for _ in range(3):
        running = next((row for row in bridge.queue.view()["tasks"] if row["status"] == "running"), None)
        if running is None:
            break
        answer(bridge, running["chat"])
    assert task(bridge, "Nowhere")["status"] == "failed" and "is gone" in task(bridge, "Nowhere")["note"]["detail"]


def test_an_approval_is_set_aside_for_the_user_or_holds_the_queue(queue_app):
    app, bridge, project, events = queue_app
    add(bridge, "Review the payments", folder=str(project))
    add(bridge, "Dark theme", folder=str(project))
    bridge.queue.action({"action": "start"})
    first = task(bridge, "Review the payments")
    sid = first["chat"]
    process = FakeProcess()
    bridge.processes[sid] = process
    bridge.sessions[sid]["status"] = "running"
    question = {"id": "q1", "kind": "confirm", "message": "Run git push?", "view": {"title": "Run a command?", "rows": [["Command", "git push origin review"]],
                                                                             "notes": [], "options": {}}}
    bridge.receive(sid, {"type": "question", "payload": dict(question)})
    first = task(bridge, "Review the payments")
    # Set aside: the task waits for the user with what it asks, and the next task starts.
    assert first["status"] == "asking" and first["note"] == {"key": "queueNoteAsk", "detail": "Run a command?"}
    assert first["question"]["detail"] == "git push origin review" and task(bridge, "Dark theme")["status"] == "running"
    # Answered: it is at work again, beside the other one, and ends as any task does.
    bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q1"}})
    assert task(bridge, "Review the payments")["status"] == "running"
    answer(bridge, sid)
    assert task(bridge, "Review the payments")["status"] == "done" and bridge.queue.run["state"] == "running"
    answer(bridge, task(bridge, "Dark theme")["chat"])
    assert bridge.queue.run["state"] == "idle"
    # Told to wait instead: the queue holds until the user answers.
    bridge.queue.action({"action": "options", "continue_on_error": True, "defer_questions": False})
    add(bridge, "Push the branch", folder=str(project))
    add(bridge, "After it", folder=str(project))
    bridge.queue.action({"action": "start"})
    held = task(bridge, "Push the branch")
    bridge.processes[held["chat"]] = FakeProcess()
    bridge.sessions[held["chat"]]["status"] = "running"
    bridge.receive(held["chat"], {"type": "question", "payload": {**question, "id": "q2"}})
    assert task(bridge, "Push the branch")["status"] == "asking" and task(bridge, "After it")["status"] == "waiting"
    bridge.receive(held["chat"], {"type": "question_resolved", "payload": {"id": "q2"}})
    answer(bridge, held["chat"])
    assert task(bridge, "After it")["status"] == "running"


def test_the_queue_starts_at_a_time_is_changed_by_hand_and_is_kept(queue_app, tmp_path):
    app, bridge, project, events = queue_app
    with pytest.raises(ValueError, match="no task waiting"):
        bridge.queue.action({"action": "start"})
    for bad, word in (({"text": " "}, "needs a text"), ({"text": "x", "folder": str(project / "none")}, "does not exist"),
                      ({"text": "x", "permission_mode": "root"}, "permission mode")):
        with pytest.raises(ValueError, match=word):
            bridge.queue.action({"action": "add", **bad})
    one = add(bridge, "One", folder=str(project))["tasks"][0]
    two = add(bridge, "Two")["tasks"][1]
    three = add(bridge, "Three")["tasks"][2]
    # Changed, moved and removed while it waits.
    bridge.queue.action({"action": "edit", "id": two["id"], "text": "Two, changed", "folder": str(project), "model": "small", "permission_mode": "plan"})
    view = bridge.queue.action({"action": "move", "id": three["id"], "before": one["id"]})
    assert [row["text"] for row in view["tasks"]] == ["Three", "One", "Two, changed"] and view["tasks"][2]["model"] == "small"
    view = bridge.queue.action({"action": "remove", "id": one["id"]})
    assert [row["text"] for row in view["tasks"]] == ["Three", "Two, changed"]
    # A start set for a time: nothing before it, the first task at it.
    with pytest.raises(ValueError, match="HH:MM"):
        bridge.queue.action({"action": "schedule", "time": "25:00"})
    moment = (datetime.now() + timedelta(hours=2)).strftime("%H:%M")
    view = bridge.queue.action({"action": "schedule", "time": moment})
    when = datetime.fromisoformat(view["run"]["at"])
    assert view["run"]["state"] == "scheduled" and when > datetime.now()
    bridge.queue.tick(when - timedelta(minutes=1))
    assert bridge.queue.run["state"] == "scheduled"
    # Kept in a file of its own: after a restart the tasks and the start set for later are there.
    again = task_queue.TaskQueue(bridge)
    assert [row["text"] for row in again.tasks] == ["Three", "Two, changed"] and again.run["state"] == "scheduled"
    bridge.queue.tick(when + timedelta(seconds=1))
    assert bridge.queue.run["state"] == "running" and task(bridge, "Three")["status"] == "running"
    with pytest.raises(ValueError, match="has not started"):
        bridge.queue.action({"action": "edit", "id": three["id"], "text": "late"})
    # Stopped: the task under way goes on to its end, no further one starts.
    bridge.queue.action({"action": "stop"})
    answer(bridge, task(bridge, "Three")["chat"])
    assert task(bridge, "Three")["status"] == "done" and task(bridge, "Two, changed")["status"] == "waiting"
    # A task that was running when the app closed is marked as stopped.
    bridge.queue.action({"action": "start"})
    assert task(bridge, "Two, changed")["status"] == "running"
    bridge.queue.save()
    later = task_queue.TaskQueue(bridge)
    stale = next(row for row in later.tasks if row["text"] == "Two, changed")
    assert stale["status"] == "stopped" and stale["note"]["key"] == "queueNoteClosed" and later.run["state"] == "idle"
    # Switched off in Settings: the queue takes no orders, and a run under way starts nothing more.
    bridge.settings.save({"task_queue": False})
    with pytest.raises(ValueError, match="switched off"):
        bridge.queue.action({"action": "add", "text": "x"})
    bridge.queue.tick()
    assert bridge.queue.run["state"] == "idle" and bridge.queue.action({"action": "state"})["enabled"] is False


def test_the_board_shows_the_chats_by_what_they_are_doing(queue_app):
    app, bridge, project, events = queue_app
    add(bridge, "Waiting in the queue", folder=str(project))

    def chat(title, **values):
        session = bridge.store.create(str(project), {})
        session.update(title=title, **values)
        bridge.sessions[session["id"]] = session
        return session
    working = chat("Dependencies", status="running", worktree={"branch": "workroom/deps", "project": str(project), "path": str(project)})
    bridge.receive(working["id"], {"type": "tool_call", "payload": {"name": "todo_write", "call_id": "t", "args": {"todos": [
        {"content": "a", "status": "completed"}, {"content": "b", "status": "in_progress"}, {"content": "c", "status": "pending"}, {"content": "d", "status": "pending"}]}}})
    bridge.receive(working["id"], {"type": "tool_result", "payload": {"name": "todo_write", "call_id": "t", "content": "ok"}})
    bridge.receive(working["id"], {"type": "tool_call", "payload": {"name": "edit_file", "call_id": "e", "args": {"file_path": str(project / "package.json")}}})
    asking = chat("Payments review", status="running")
    bridge.processes[asking["id"]] = FakeProcess()
    bridge.receive(asking["id"], {"type": "question", "payload": {"id": "q", "kind": "confirm", "message": "x", "view": {
        "title": "Run a command?", "rows": [["Command", "git push"]], "notes": [], "options": {}}}})
    done = chat("Login fix", status="running")
    answer(bridge, done["id"], "Fixed.", files=["login.py", "test_login.py"])
    failed = chat("Log review", status="running")
    bridge.receive(failed["id"], {"type": "error", "payload": "boom"})
    bridge.receive(failed["id"], {"type": "turn_finished"})
    chat("Archived", status="running", archived=True)
    chat("Never used")  # no answer yet: nothing to show
    board = task_queue.board(bridge)
    assert [row["title"] for row in board["queue"]] == ["Waiting in the queue"] and board["queue_on"] is True
    card = board["working"][0]
    assert card["title"] == "Dependencies" and card["branch"] == "workroom/deps" and card["project"] == "shop"
    assert (card["phase"], card["tool"], card["target"]) == ("tool", "edit_file", "package.json") and (card["todo_done"], card["todo_total"]) == (1, 4)
    assert [(row["title"], row["question"]["kind"], row["question"]["title"], row["question"]["detail"]) for row in board["waiting"]] == [
        ("Payments review", "approval", "Run a command?", "git push")]
    by_title = {row["title"]: row for row in board["done"]}
    assert set(by_title) == {"Login fix", "Log review"}
    assert by_title["Login fix"]["files"] == 2 and by_title["Login fix"]["failed"] is False and by_title["Log review"]["failed"] is True
    # An approval answered from its card goes to the chat's engine like any other answer.
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    bridge.request(json.dumps({"id": "a", "method": "answer", "args": {"id": asking["id"], "question_id": "q", "value": "y"}}))
    assert replies[-1]["error"] is None and bridge.processes[asking["id"]].written[-1] == {"type": "answer", "id": "q", "value": "y"}
    bridge.request(json.dumps({"id": "b", "method": "board", "args": {}}))
    assert replies[-1]["result"]["working"][0]["title"] == "Dependencies"
    # Without the queue, the board has no column for it.
    bridge.settings.save({"task_queue": False})
    assert task_queue.board(bridge)["queue_on"] is False and task_queue.board(bridge)["queue"] == []


def test_a_card_says_when_it_does_not_show_the_whole_of_what_is_approved():
    # The board's card holds a summary: a short command whole, but a long one cut, and of an MCP
    # call only its first argument. Such a card is not to be approved from: the chat shows it all.
    from sim_gui.engine.turn_support import question_view

    def card(message, command=None, call=None):
        return task_queue.asked({"id": "q", "kind": "tool_confirm", "message": message, "view": question_view(message, command, call)})

    short = card("Run a command?\ngit push origin review", "git push origin review")
    assert short["detail"] == "git push origin review" and short["partial"] is False
    long_command = "git push --force-with-lease origin " + "feature/very-long-branch-name-" * 8
    cut = card("Run a command?\n" + long_command, long_command)
    assert cut["partial"] is True and cut["detail"].endswith("…") and len(cut["detail"]) <= 201
    call = {"server": "tracker", "tool": "create_ticket", "args": {"title": "Parser", "body": "Steps", "assignee": "elena"}}
    hidden = card("MCP: approval\nMCP: tracker / create_ticket\n" + str(call["args"]), None, call)
    assert hidden["detail"] == "tracker / create_ticket · Parser" and hidden["partial"] is True
    one = {**call, "args": {"title": "Parser"}}
    assert card("MCP: approval\nMCP: tracker / create_ticket\n" + str(one["args"]), None, one)["partial"] is False
    # A question in words is shown by its text alone.
    assert task_queue.asked({"id": "t", "kind": "text", "message": "Which version?"})["partial"] is False
