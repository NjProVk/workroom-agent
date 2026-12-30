"""Real Qt QProcess + RPC + engine integration, using the local fixture API."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import QCoreApplication
import pytest

from sim_gui.bridge import Bridge
from sim_gui.services.settings import Settings, DEFAULT_ENGINE
from test_worker_integration import api

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def spin_until(app, predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(.015)
    raise AssertionError("Qt operation timed out")


def test_qt_rpc_streams_restarts_and_keeps_core_memory(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "model": "desktop-fixture", "mode": "chat",
                   "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    bridge = Bridge(settings)
    responses, events = [], []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    try:
        bridge.request(json.dumps({"id": "first", "method": "send", "args": {"text": "Qt first message"}}))
        assert responses[-1]["error"] is None
        session_id = responses[-1]["result"]["id"]
        spin_until(app, lambda: bridge.sessions[session_id]["status"] == "idle")
        session = bridge.sessions[session_id]
        assert any("Привет" in str(message) for message in session["messages"])
        assert any(event["type"] == "session" for event in events)
        bridge.request(json.dumps({"id": "config", "method": "save_settings", "args": {"model": "changed-fixture"}}))
        # The page sends the model it shows with every message (a message the app sends by itself
        # keeps the chat's own: test_own_commands).
        bridge.request(json.dumps({"id": "second", "method": "send", "args": {"id": session_id, "text": "Qt second message",
                                                                            "model": "changed-fixture"}}))
        assert responses[-1]["error"] is None
        assert bridge.sessions[session_id]["status"] == "starting"
        spin_until(app, lambda: bridge.sessions[session_id]["status"] == "idle")
        assert any(str(message.get("content")).endswith("Qt first message") for message in api.requests[-1]["messages"])
        assert api.requests[-1]["model"] == "changed-fixture"
        bridge.request(json.dumps({"id": "invalid", "method": "arbitrary_method", "args": {}}))
        assert responses[-1]["error"] == "Unknown Desktop method"
    finally:
        bridge.close()


def test_qt_reports_failed_interpreter_without_stuck_session(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path), "python_path": str(tmp_path / "missing-python.exe")})
    bridge = Bridge(settings)
    try:
        session = bridge.send_message({"text": "hello"})
        spin_until(app, lambda: session["status"] == "idle", timeout=5)
        assert any("Cannot start Python" in str(message) for message in session["messages"])
    finally:
        bridge.close()


def test_stop_before_the_engine_is_ready_takes_the_message_back(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    app = QCoreApplication.instance() or QCoreApplication([])
    # An engine that is still starting (or stuck connecting) never becomes ready here.
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    bridge = Bridge(settings)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        session = bridge.send_message({"text": "sent by accident"})
        assert session["status"] == "starting" and not bridge.processes[session["id"]].ready
        started = time.monotonic()
        bridge.request(json.dumps({"id": "stop", "method": "cancel", "args": {"id": session["id"]}}))
        result = responses[-1]["result"]
        assert result["withdrawn"] and result["deleted"] and time.monotonic() - started < 1
        assert session["id"] not in bridge.sessions and session["id"] not in bridge.processes
        # In a chat with history only the last message goes back.
        kept = bridge.send_message({"text": "second"})
        kept["messages"].insert(0, {"id": "old", "role": "user", "text": "earlier"})
        bridge.request(json.dumps({"id": "stop2", "method": "cancel", "args": {"id": kept["id"]}}))
        assert responses[-1]["result"] == {"withdrawn": True, "deleted": False}
        assert [row["text"] for row in bridge.sessions[kept["id"]]["messages"]] == ["earlier"]
        assert bridge.sessions[kept["id"]]["status"] == "idle"
        # An existing chat left with nothing (its first message sent again) is never deleted.
        bridge.sessions[kept["id"]]["messages"].clear()
        runtime = settings.directory / "runtime" / kept["id"]
        runtime.mkdir(parents=True, exist_ok=True)
        bridge.send_message({"id": kept["id"], "text": "first again"})
        bridge.request(json.dumps({"id": "stop3", "method": "cancel", "args": {"id": kept["id"]}}))
        assert responses[-1]["result"] == {"withdrawn": True, "deleted": False}
        assert kept["id"] in bridge.sessions and runtime.is_dir()
        assert any(row["id"] == kept["id"] for row in bridge.store.list())
    finally:
        bridge.close()


def test_a_chat_without_a_folder_works_in_a_temporary_one(tmp_path, monkeypatch):
    import tempfile
    from pathlib import Path
    from sim_gui.engine.process import AgentProcess
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    bridge = Bridge(settings)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        bridge.request(json.dumps({"id": "t", "method": "use_temporary", "args": {}}))
        assert responses[-1]["result"]["default_project"] == ""
        session = bridge.send_message({"text": "a task without a project"})
        folder = Path(session["project"])
        assert session["temporary"] and folder.is_dir() and folder.parent == (tmp_path / "temp" / "AgentSim").resolve()
        assert bridge.process_options[session["id"]]["temporary_project"] is True
        assert next(row for row in bridge.summaries() if row["id"] == session["id"])["temporary"]
        # Taken back before it started: the chat and its empty folder go.
        bridge.request(json.dumps({"id": "stop", "method": "cancel", "args": {"id": session["id"]}}))
        assert responses[-1]["result"]["deleted"] and not folder.exists()
    finally:
        bridge.close()


def test_a_background_result_after_the_answer_starts_the_next_turn(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    bridge = Bridge(settings)
    notice = "[Background task abc has finished: completed, exit code 0, after 3s.\nLast output:\nbuild finished]"
    try:
        session = bridge.send_message({"text": "start the build in the background"})
        session["status"] = "idle"
        bridge.visible = "another-chat"
        bridge.receive(session["id"], {"type": "background_done", "payload": {"text": notice, "detail": "build"}})
        last = session["messages"][-1]
        assert last["role"] == "user" and last["automatic"] and last["text"] == notice
        assert session["status"] in {"starting", "running"} and bridge.visible == "another-chat"
        # While the chat is busy the result waits, and goes when the turn ends.
        bridge.receive(session["id"], {"type": "background_done", "payload": {"text": notice + "2", "detail": "b"}})
        assert session["messages"][-1]["text"] == notice
        session["status"] = "idle"
        # What the turn's end schedules (without running other tests' leftover Qt timers).
        bridge.flush_background(session["id"])
        assert session["messages"][-1]["text"] == notice + "2" and session["messages"][-1]["automatic"]
        # Turned off: only a note in the chat, no turn.
        settings.save({"background_auto_continue": False})
        session["status"] = "idle"
        count = len(session["messages"])
        bridge.receive(session["id"], {"type": "background_done", "payload": {"text": notice, "detail": "build"}})
        assert session["status"] == "idle" and len(session["messages"]) == count + 1
        assert session["messages"][-1]["blocks"][-1]["key"] == "backgroundDone"
        # Commands still running keep the engine from being closed as idle.
        bridge.receive(session["id"], {"type": "background_state", "payload": {"running": 2}})
        assert session["background_running"] == 2
    finally:
        bridge.close()


class FakeProcess:
    """Stands in for a chat's engine: records what the app writes to it."""
    def __init__(self):
        self.written, self.ready, self.outbox = [], True, []

    def write(self, command):
        self.written.append(command)

    def send(self, command):
        self.written.append(command)

    def shutdown(self):
        pass

    def stop_later(self, patience=0):
        pass

    def alive(self):
        return False


def bridge_with_chat(tmp_path, values=None):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path), **(values or {})})
    bridge = Bridge(settings)
    session = bridge.store.create(str(tmp_path), {})
    session.update(title="Parser fix", messages=[{"id": "m1", "role": "user", "text": "fix the parser", "attachments": [], "images": []}])
    bridge.sessions[session["id"]] = session
    bridge.store.save(session)
    return app, bridge, session


def test_the_page_is_told_whose_the_model_is(tmp_path):
    _app, bridge, session = bridge_with_chat(tmp_path, {"ollama_host": "http://127.0.0.1:11434", "model": "qwen3:30b"})
    try:
        answers = []
        bridge.response.connect(lambda value: answers.append(json.loads(value)))
        bridge.request(json.dumps({"id": "p", "method": "model_place", "args": {"model": "qwen3:30b"}}))
        assert answers[-1]["result"] == {"own": True}
        assert bridge.model_place({"model": "gpt-oss:120b-cloud"}) == {"own": False}  # the local server sends it on
        # What the user said of the address in Settings -> Locks counts here too.
        bridge.lock_setting("locks_servers", {"127.0.0.1:11434": "cloud"})
        assert bridge.model_place({"model": "qwen3:30b"}) == {"own": False}
        bridge.settings.save({"ollama_host": "https://api.example.com/v1"})
        assert bridge.model_place({"id": session["id"], "model": "big"}) == {"own": False}
        # A chat the fallback model answers for now: that model is told of.
        bridge.settings.save({"external_agents": [{"id": "home", "name": "Home", "host": "http://192.168.1.5:8080/v1", "model": "qwen3"}], "fallback_model": "home"})
        bridge.fallback_chats.add(session["id"])
        assert bridge.model_place({"id": session["id"], "model": "big"}) == {"own": True}
    finally:
        bridge.close()


def test_a_deleted_chat_goes_to_the_trash_with_its_engine_folder_and_comes_back(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    sid = session["id"]
    runtime = bridge.settings.directory / "runtime" / sid
    runtime.mkdir(parents=True)
    (runtime / "memory.json").write_text('{"messages": []}', encoding="utf-8")
    try:
        bridge.request(json.dumps({"id": "d", "method": "session_action", "args": {"id": sid, "action": "delete"}}))
        assert responses[-1]["error"] is None and sid not in bridge.sessions and not runtime.exists()
        assert (bridge.trash_directory / sid / "memory.json").is_file()
        bridge.request(json.dumps({"id": "t", "method": "trash", "args": {}}))
        assert [row["id"] for row in responses[-1]["result"]["chats"]] == [sid] and responses[-1]["result"]["days"] == 30
        bridge.request(json.dumps({"id": "r", "method": "trash_restore", "args": {"id": sid}}))
        assert responses[-1]["error"] is None and bridge.sessions[sid]["title"] == "Parser fix"
        assert (runtime / "memory.json").is_file() and responses[-1]["result"]["chats"] == []
        # Deleted for good: nothing is left in the trash.
        bridge.request(json.dumps({"id": "d2", "method": "session_action", "args": {"id": sid, "action": "delete"}}))
        bridge.request(json.dumps({"id": "p", "method": "trash_purge", "args": {"id": sid}}))
        bridge.pool.waitForDone(20000)  # thousands of files: removed aside
        assert responses[-1]["result"]["chats"] == [] and not (bridge.trash_directory / sid).exists()
    finally:
        bridge.close()


def test_a_chat_missing_now_comes_back_from_a_daily_copy(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    sid = session["id"]
    try:
        # The copy made at start may predate the chat, and may still be writing on a slow machine: once
        # it is done (its lock is free), today's copy is made again here.
        with bridge.store.backup_lock:
            pass
        for old in bridge.backup_directory.glob("sessions-*.sqlite3"):
            old.unlink()
        bridge.store.backup(bridge.backup_directory, 7)
        name = next(bridge.backup_directory.glob("sessions-*.sqlite3")).name
        bridge.store.delete(sid)  # gone for good, as before the trash existed
        bridge.forget_session(sid)
        bridge.request(json.dumps({"id": "c", "method": "backup_chats", "args": {"name": name}}))
        spin_until(app, lambda: responses and responses[-1]["id"] == "c", timeout=10)
        assert [row["id"] for row in responses[-1]["result"]] == [sid]
        bridge.request(json.dumps({"id": "r", "method": "backup_restore", "args": {"name": name, "id": sid}}))
        assert responses[-1]["error"] is None and bridge.sessions[sid]["messages"][0]["text"] == "fix the parser"
        memory = json.loads((bridge.settings.directory / "runtime" / sid / "memory.json").read_text(encoding="utf-8"))
        assert memory["messages"] == [{"role": "user", "content": "fix the parser"}]
        bridge.request(json.dumps({"id": "bad", "method": "backup_chats", "args": {"name": "../settings.json"}}))
        spin_until(app, lambda: responses[-1]["id"] == "bad", timeout=10)
        assert responses[-1]["error"]
    finally:
        bridge.close()


def test_an_unanswered_question_lets_the_agent_go_on_and_the_phone_hears_of_it(tmp_path, monkeypatch):
    from sim_gui.services import notifications
    sent = []
    monkeypatch.setattr(notifications, "send", lambda *args, **kwargs: sent.append(args) or {"ok": True})
    token = "123456789:" + "B" * 35
    app, bridge, session = bridge_with_chat(tmp_path, {"ask_user_timeout": 60, "notifications_enabled": True,
                                                       "telegram_token": token, "telegram_chat_id": "42"})
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        bridge.receive(sid, {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which database?"}})
        question = session["question"]
        assert question["deadline"] - time.time() > 55 and session["status"] == "waiting"
        spin_until(app, lambda: sent, timeout=5)
        assert sent[0][0] == token and sent[0][1] == "42" and "Which database?" in sent[0][2] and "Parser fix" in sent[0][2]
        bridge.expire_question(sid, "q2")  # another question: nothing happens
        assert process.written == []
        bridge.expire_question(sid, "q1")
        assert process.written[-1]["id"] == "q1" and process.written[-1]["value"].startswith("SYSTEM EVENT: The user did not answer within 1 min")
        assert session["messages"][-1]["blocks"][-1]["key"] == "questionTimedOut"
        # An approval is never answered for the user, and a notification sent a moment ago is not repeated.
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q1"}})
        bridge.receive(sid, {"type": "question", "payload": {"id": "q3", "kind": "tool_confirm", "message": "Run rm?"}})
        assert "deadline" not in session["question"] and len(sent) == 1
    finally:
        bridge.close()


class FakeReplies:
    def __init__(self):
        self.watching = None

    def watch(self, token, chat):
        self.watching = chat

    def pause(self):
        self.watching = None

    def close(self):
        self.watching = None


def test_the_agents_question_is_answered_by_replying_in_telegram(tmp_path, monkeypatch):
    from sim_gui.services import notifications
    sent = []

    def send(token, chat, text, fmt="text", silent=False, **extra):
        sent.append({"text": text, **extra})
        return {"ok": True, "message_id": 70 + len(sent)}

    monkeypatch.setattr(notifications, "send", send)
    app, bridge, session = bridge_with_chat(tmp_path, {"notifications_enabled": True, "telegram_chat_id": "42",
                                                       "telegram_token": "123456789:" + "D" * 35, "ask_user_timeout": 0})
    bridge.replies = FakeReplies()
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        bridge.receive(sid, {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which database?"}})
        spin_until(app, lambda: bridge.telegram_questions, timeout=5)
        assert bridge.replies.watching == "42" and sent[0]["reply_markup"]["force_reply"] is True
        assert "Which database?" in sent[0]["text"] and "Parser fix" in sent[0]["text"]
        assert bridge.telegram_questions == {71: (sid, "q1")}
        # Commands are never answers: /start comes from Telegram itself when the bot is opened.
        for command, expected in (("/start", "/skip"), ("/help@my_bot", "/status"), ("/status", "Waiting for an answer: 1")):
            count = len(sent)
            bridge.telegram_received({"text": command, "message_id": 3, "reply_to": None})
            # Its reply: an approval card of the app's own may come in between.
            spin_until(app, lambda: any(expected in row["text"] for row in sent[count:]), timeout=5)
            reply = next(row["text"] for row in sent[count:] if expected in row["text"])
            assert process.written == []
        assert "Parser fix: Which database?" in reply and bridge.telegram_questions == {71: (sid, "q1")}
        sent[:] = sent[:1]
        # A reply to that message is the answer; the phone hears that it arrived.
        bridge.telegram_received({"text": " PostgreSQL ", "message_id": 5, "reply_to": 71})
        assert process.written[-1] == {"type": "answer", "id": "q1", "value": "PostgreSQL"}
        assert session["messages"][-1]["blocks"][-1]["key"] == "telegramAnswered"
        assert bridge.telegram_questions == {} and bridge.replies.watching is None
        # Replies go out on their own thread, and a notice of the app's own may come in between:
        # each one is looked for by what it says, not by its place in the list.
        spin_until(app, lambda: any(row.get("reply_to") == 5 for row in sent[1:]), timeout=5)
        assert "✅" in next(row for row in sent[1:] if row.get("reply_to") == 5)["text"]
        # Nothing asked: the phone is told so, nothing goes to the engine.
        written, count = len(process.written), len(sent)
        bridge.telegram_received({"text": "hello?", "message_id": 6, "reply_to": None})
        spin_until(app, lambda: any("not asking anything" in row["text"] for row in sent[count:]), timeout=5)
        assert len(process.written) == written
        # With one question waiting, a plain message answers it; /skip declines.
        session["question"] = {"id": "q2", "kind": "text", "message": "Name?"}
        bridge.telegram_questions = {80: (sid, "q2")}
        bridge.telegram_received({"text": "/skip@my_bot", "message_id": 7, "reply_to": None})
        assert process.written[-1] == {"type": "answer", "id": "q2", "value": ""}
        # Answered in the app first: the Telegram message is forgotten.
        bridge.receive(sid, {"type": "question", "payload": {"id": "q3", "kind": "text", "message": "Port?"}})
        spin_until(app, lambda: bridge.telegram_questions, timeout=5)
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q3"}})
        assert bridge.telegram_questions == {} and bridge.replies.watching is None
        # Turned off: the question is only a notification.
        bridge.settings.save({"telegram_answers": False})
        bridge.last_notified.clear()
        count = len(sent)
        bridge.receive(sid, {"type": "question", "payload": {"id": "q4", "kind": "text", "message": "Again?"}})
        spin_until(app, lambda: len(sent) > count, timeout=5)
        assert "reply_markup" not in sent[-1] and bridge.telegram_questions == {}
    finally:
        bridge.close()


def test_a_message_sent_while_the_agent_works_waits_and_is_never_lost(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        session["status"] = "running"
        bridge.send_message({"id": sid, "text": "Use port 8080"})
        inject = process.written[-1]
        assert {key: inject[key] for key in ("type", "text", "wait")} == {"type": "inject", "text": "Use port 8080", "wait": True}
        # The message carries its id, so it can be taken back while it waits.
        assert session["messages"][-1]["role"] == "steering" and session["messages"][-1]["id"] == inject["id"]
        assert session["messages"][-1]["pending"] is True
        bridge.settings.save({"steering_wait": False})
        bridge.send_message({"id": sid, "text": "now"})
        assert process.written[-1]["wait"] is False
        # The turn ended before taking it: the next turn starts with it, without a second copy in the chat.
        bridge.receive(sid, {"type": "steering_left", "payload": {"texts": ["Use port 8080"]}})
        session["status"] = "idle"
        count = len(session["messages"])
        bridge.flush_steering(sid)
        assert len(session["messages"]) == count and session["status"] in {"starting", "running"}
        sent = bridge.processes[sid].outbox[-1] if bridge.processes[sid] is not process else process.written[-1]
        assert sent["type"] == "send" and sent["text"] == "Use port 8080" and sent["steering_wait"] is False
        assert sid not in bridge.pending_steering
    finally:
        bridge.close()


def test_extensions_are_listed_installed_and_documented_through_the_bridge(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "en"})
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        bridge.request(json.dumps({"id": "l", "method": "extensions", "args": {}}))
        view = responses[-1]["result"]
        # The app's own extensions are there from the start, switched on.
        assert [(row["id"], row["enabled"]) for row in view["extensions"]] == [("context-breakdown", True), ("turn-timeline", True)]
        assert "context-bars" in view["examples"] and view["folder"].endswith("extensions")
        bridge.request(json.dumps({"id": "e", "method": "extension_example", "args": {"name": "context-bars"}}))
        assert [row["id"] for row in responses[-1]["result"]["extensions"]] == ["context-breakdown", "turn-timeline", "context-bars"]
        bridge.settings.save({"extensions_enabled": ["context-bars"], "builtin_extensions_off": ["context-breakdown"]})
        bridge.request(json.dumps({"id": "l2", "method": "extensions", "args": {}}))
        rows = {row["id"]: row for row in responses[-1]["result"]["extensions"]}
        assert rows["context-bars"]["code"]  # handed out once switched on
        assert not rows["context-breakdown"]["enabled"] and "code" not in rows["context-breakdown"]
        bridge.request(json.dumps({"id": "d", "method": "extension_docs", "args": {}}))
        assert responses[-1]["result"].startswith("# Workroom Agent extensions")
        # The settings dialog's size is kept apart from the settings, and comes back at start.
        bridge.request(json.dumps({"id": "w", "method": "layout", "args": {"key": "settings", "value": {"width": 980, "height": 99999, "maximized": 1}}}))
        assert responses[-1]["result"]["settings"] == {"width": 980, "height": 10000, "maximized": True, "nav": 0}
        # With the width its list of pages was dragged to.
        bridge.request(json.dumps({"id": "n", "method": "layout", "args": {"key": "settings", "value": {"width": 980, "height": 700, "nav": 312}}}))
        assert responses[-1]["result"]["settings"] == {"width": 980, "height": 700, "maximized": False, "nav": 312}
        bridge.request(json.dumps({"id": "w2", "method": "layout", "args": {"key": "settings", "value": {"width": 980, "height": 99999, "maximized": 1}}}))
        bridge.request(json.dumps({"id": "b", "method": "bootstrap", "args": {}}))
        assert responses[-1]["result"]["layout"]["settings"]["width"] == 980
        # The schemes window too, with the width of its block panel.
        bridge.request(json.dumps({"id": "s", "method": "layout", "args": {"key": "schemes", "value": {"width": 1200, "height": 800, "inspector": 480}}}))
        assert responses[-1]["result"]["schemes"] == {"width": 1200, "height": 800, "maximized": False, "inspector": 480}
        assert "nav" not in responses[-1]["result"]["schemes"]
        bridge.request(json.dumps({"id": "i", "method": "layout", "args": {"key": "schemes", "value": {"width": 1200, "height": 800, "intro_read": True}}}))
        assert responses[-1]["result"]["schemes"]["intro_read"] is True
        assert responses[-1]["result"]["settings"]["width"] == 980
        bridge.request(json.dumps({"id": "t", "method": "layout", "args": {"key": "tabs", "value": {"browser": True, "terminal": "yes", "other": True}}}))
        assert responses[-1]["result"]["tabs"] == {"browser": True, "changes": False, "files": False, "terminal": False, "study": False} and responses[-1]["result"]["settings"]["width"] == 980
        bridge.request(json.dumps({"id": "x", "method": "layout", "args": {"key": "anything", "value": {}}}))
        assert responses[-1]["error"] == "Unknown layout"
        bridge.settings.save({"pinned_panels": [{"tab": "extensions", "side": "left"}]})  # the Extensions tab can be pinned
        assert not {"extensions_enabled", "builtin_extensions_off", "extension_views"} & set(bridge.worker_options())
        # The breakdown is asked of the chat's engine; without one, the user is told.
        bridge.request(json.dumps({"id": "c", "method": "context_breakdown", "args": {"id": session["id"]}}))
        assert "not running" in responses[-1]["error"]
        bridge.receive(session["id"], {"type": "context_breakdown", "payload": {"parts": [], "used": 0}})
        assert session["context_breakdown"] == {"parts": [], "used": 0}
    finally:
        bridge.close()


def test_the_agents_notification_is_sent_by_the_app(tmp_path, monkeypatch):
    from sim_gui.services import notifications
    sent = []
    monkeypatch.setattr(notifications, "send", lambda *args, **kwargs: sent.append(args) or {"ok": True})
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        bridge.receive(sid, {"type": "notify_send", "payload": {"id": "n1", "text": "hi", "format": "html"}})
        assert process.written[-1] == {"type": "answer", "id": "n1",
                                       "value": {"ok": False, "error": "Notifications are turned off in Settings -> Notifications."}}
        # Without Telegram, a channel that takes the agent's own messages is enough for the tool.
        assert bridge.worker_options()["notifications_ready"] is False
        bridge.settings.values["notify_channels"] = [{"id": "c1", "kind": "ntfy", "enabled": True, "events": ["agent"]}]
        assert bridge.worker_options()["notifications_ready"] is True
        bridge.settings.values["notify_channels"] = [{"id": "c1", "kind": "ntfy", "enabled": False, "events": ["agent"]}]
        assert bridge.worker_options()["notifications_ready"] is False
        bridge.settings.values["notify_channels"] = []
        bridge.settings.save({"notifications_enabled": True, "telegram_token": "123456789:" + "C" * 35, "telegram_chat_id": "42"})
        options = bridge.worker_options()
        assert options["notifications_ready"] is True and "telegram_chat_id" not in options and "protected_telegram_token" not in options
        bridge.receive(sid, {"type": "notify_send", "payload": {"id": "n2", "text": "<b>build</b> waits", "format": "html", "silent": True}})
        spin_until(app, lambda: process.written[-1]["id"] == "n2", timeout=5)
        # Among them: a message of a check before this one may still be on its way.
        assert process.written[-1]["value"] == {"ok": True} and ("<b>build</b> waits", "html", True) in [args[2:] for args in sent]
    finally:
        bridge.close()


def test_background_commands_are_listed_read_and_stopped_from_the_app(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    output = bridge.settings.directory / "runtime" / sid / "core" / "background-tasks" / "abc123.txt"
    output.parent.mkdir(parents=True)
    output.write_text("step 1\nstep 2\n", encoding="utf-8")
    try:
        bridge.receive(sid, {"type": "background_state", "payload": {"running": 1, "tasks": [
            {"id": "abc123", "label": "npm run dev", "status": "running", "started": time.time() - 5, "output": str(output)}]}})
        assert session["background_running"] == 1 and session["background_tasks"][0]["label"] == "npm run dev"
        assert bridge.summary(session)["background_running"] == 1
        assert bridge.background_output(session, "abc123")["text"].replace("\r\n", "\n") == "step 1\nstep 2\n"
        # A path outside the chat's engine folder is not read.
        session["background_tasks"][0]["output"] = str(tmp_path / "secret.txt")
        (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
        assert bridge.background_output(session, "abc123")["missing"]
        bridge.stop_background(session, "abc123")
        assert process.written[-1] == {"type": "background_stop", "task_id": "abc123"}
        assert session["messages"][-1]["blocks"][-1]["key"] == "backgroundStopped"
        # The engine went away: nothing runs any more, and the chat may be closed or deleted.
        bridge.receive(sid, {"type": "worker_exit"})
        assert session["background_running"] == 0 and session["background_tasks"][0]["status"] == "closed"
    finally:
        bridge.close()
