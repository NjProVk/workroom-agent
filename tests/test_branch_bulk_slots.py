"""A new chat from a message, several chats at once, llama.cpp slots, files dropped from any
folder, Telegram buttons (answers and approvals), Windows-notification events and message times."""
from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import pytest

from sim_gui import bridge as bridge_module
from sim_gui.engine import model_gate
from sim_gui.engine.turn_support import detect_slots
from sim_gui.services import export, notifications
from sim_gui.services.settings import Settings, DEFAULT_ENGINE
from sim_gui.web_host import prepare_profile
from test_qt_bridge import FakeProcess, FakeReplies, bridge_with_chat, spin_until
from test_trash_search_notify import TOKEN, Telegram, telegram  # noqa: F401 (fixture)

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def data_url(raw: bytes, kind="application/octet-stream"):
    return f"data:{kind};base64," + base64.b64encode(raw).decode()


def test_settings_know_their_defaults_and_the_new_switches(tmp_path):
    settings = Settings(tmp_path / "data")
    defaults = settings.defaults()
    assert defaults["desktop_notifications"] is True and defaults["desktop_notification_sound"] is False
    assert defaults["llama_slots"] is False and defaults["show_message_time"] is True and defaults["composer_history"] is True
    assert defaults["telegram_approvals"] is True and defaults["trash_days"] == 30
    # Only simple values, never a secret or a list.
    assert not {"protected_key", "protected_telegram_token", "custom_prompts", "workspaces"} & set(defaults)
    with pytest.raises(ValueError):
        settings.save({"llama_slots": "yes"})
    assert settings.save({"telegram_approvals": False, "desktop_notification_sound": True})["telegram_approvals"] is False
    assert not settings.telegram_approvals_ready()  # no bot configured either


def test_a_new_chat_from_a_message_takes_the_history_up_to_it(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, output = session["id"], "a" * 32 + ".txt"
    session["messages"] = [
        {"id": "u1", "role": "user", "text": "first", "attachments": [], "images": [], "at": "2026-11-23T10:00:00+00:00"},
        {"id": "a1", "role": "assistant", "complete": True, "blocks": [
            {"type": "tool", "name": "run_command", "state": "done", "result": "…", "output": {"id": output}},
            {"type": "content", "text": "done one"}]},
        {"id": "u2", "role": "user", "text": "second", "attachments": [], "images": []},
        {"id": "a2", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "done two"}]},
    ]
    runtime = bridge.settings.directory / "runtime" / sid
    (runtime / "outputs").mkdir(parents=True)
    (runtime / "outputs" / output).write_text("the whole output", encoding="utf-8")
    (runtime / "memory.json").write_text(json.dumps({"messages": [{"role": "user", "content": "engine memory"}]}), encoding="utf-8")
    try:
        result = bridge.fork_session({"id": sid, "message_id": "a1"})
        child = result["session"]
        assert [row["id"] for row in child["messages"]] == ["u1", "a1"] and result["draft"] is None
        assert child["forked_from"] == {"id": sid, "message_id": "a1"} and child["title"] == "Parser fix · branch"
        assert child["project"] == session["project"] and child["id"] in bridge.sessions
        folder = bridge.settings.directory / "runtime" / child["id"]
        assert (folder / "outputs" / output).read_text(encoding="utf-8") == "the whole output"
        memory = json.loads((folder / "memory.json").read_text(encoding="utf-8"))
        assert memory["messages"] == [{"role": "user", "content": "first"}, {"role": "assistant", "content": "done one"}]
        assert len(session["messages"]) == 4  # the original chat stays as it is
        # From the newest answer the engine's own memory is copied as it is.
        whole = bridge.fork_session({"id": sid, "message_id": "a2"})["session"]
        copied = json.loads((bridge.settings.directory / "runtime" / whole["id"] / "memory.json").read_text(encoding="utf-8"))
        assert copied == {"messages": [{"role": "user", "content": "engine memory"}]}
        # From one of the user's own messages: what came before, the message waiting in the field.
        branch = bridge.fork_session({"id": sid, "message_id": "u2"})
        assert [row["id"] for row in branch["session"]["messages"]] == ["u1", "a1"]
        assert branch["draft"]["text"] == "second" and bridge.store.drafts()[branch["session"]["id"]]["text"] == "second"
        session["messages"].append({"id": "a3", "role": "assistant", "complete": False, "blocks": []})
        with pytest.raises(ValueError):
            bridge.fork_session({"id": sid, "message_id": "a3"})  # still being written
        with pytest.raises(ValueError):
            bridge.fork_session({"id": sid, "message_id": "gone"})
    finally:
        bridge.close()


def test_several_chats_are_archived_pinned_moved_and_trashed_at_once(tmp_path):
    app, bridge, first = bridge_with_chat(tmp_path)
    second = bridge.store.create(str(tmp_path), {})
    busy = bridge.store.create(str(tmp_path), {})
    busy["status"] = "running"
    for row in (second, busy):
        bridge.sessions[row["id"]] = row
    ids = [first["id"], second["id"], "missing"]
    try:
        result = bridge.bulk_action({"ids": ids, "action": "archive"})
        assert result["done"] == ids[:2] and first["archived"] and second["archived"]
        assert {row["id"]: row["archived"] for row in result["sessions"]}[first["id"]] is True
        bridge.bulk_action({"ids": ids, "action": "pin"})
        assert first["pinned"] and second["pinned"]
        bridge.settings.values["workspaces"] = [{"id": "w1", "name": "Work", "folders": [str(tmp_path)]}]
        bridge.bulk_action({"ids": ids, "action": "move", "workspace": "w1"})
        assert first["workspace_id"] == second["workspace_id"] == "w1"
        with pytest.raises(ValueError):
            bridge.bulk_action({"ids": ids, "action": "move", "workspace": "nowhere"})
        with pytest.raises(ValueError):
            bridge.bulk_action({"ids": ids, "action": "explode"})
        # A chat that works now is left as it is and named in the answer.
        result = bridge.bulk_action({"ids": [first["id"], busy["id"]], "action": "trash"})
        assert result["done"] == [first["id"]] and result["skipped"] == [busy["id"]]
        assert first["id"] not in bridge.sessions and busy["id"] in bridge.sessions
        assert [row["id"] for row in bridge.store.trashed()] == [first["id"]]
    finally:
        bridge.close()


def test_each_chat_keeps_its_own_kv_slot_and_subagents_take_the_free_ones(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"llama_slots": True})
    try:
        # The server's slot count is not known yet: the chat takes the first slot.
        assert bridge.slot_plan("a") == {"main": 0, "spare": []}
        bridge.receive(session["id"], {"type": "telemetry", "payload": {"llama_slots": 3}})
        assert bridge.llama_total == 3
        assert bridge.slot_plan("a") == {"main": 0, "spare": [1, 2]}
        assert bridge.slot_plan("b") == {"main": 1, "spare": [2, 0]}
        assert bridge.slot_plan("c") == {"main": 2, "spare": [0, 1]}
        # Every slot taken: the chat used longest ago (a) gives its slot up.
        assert bridge.slot_plan("d")["main"] == 0 and "a" not in bridge.slots
        assert bridge.slot_plan("b")["main"] == 1  # kept
        bridge.forget_session("c")
        assert bridge.slot_plan("e")["main"] == 2
        bridge.settings.save({"llama_slots": False})
        assert bridge.slot_plan("a") is None
    finally:
        bridge.close()


def test_requests_carry_the_chats_slot_and_a_subagent_its_own():
    from sim_gui.engine.subagents import CURRENT_SUBAGENT
    model_gate.set_slots(None)
    assert model_gate.slot_fields() == {}
    model_gate.set_slots(1, [2, 3])
    try:
        assert model_gate.slot_fields() == {"id_slot": 1, "cache_prompt": True}
        for agent, slot in (({"id": "s1"}, 2), ({"id": "s2"}, 3), ({"id": "s1"}, 2)):
            token = CURRENT_SUBAGENT.set(agent)
            try:
                assert model_gate.slot_fields()["id_slot"] == slot
            finally:
                CURRENT_SUBAGENT.reset(token)
        import httpx
        request = httpx.Request("POST", "http://127.0.0.1:1/v1/chat/completions", json={"model": "m", "messages": []})
        changed, body = model_gate.with_overrides(httpx, request, {"model": "m", "messages": []})
        assert body["id_slot"] == 1 and json.loads(changed.content)["id_slot"] == 1
    finally:
        model_gate.set_slots(None)


class Props(BaseHTTPRequestHandler):
    reply = {"total_slots": 4}

    def do_GET(self):
        data = json.dumps(Props.reply if self.path.startswith("/props") else [{"id": 0}, {"id": 1}]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


def test_the_server_itself_says_how_many_slots_it_has():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Props)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        assert detect_slots(base) == 4
        Props.reply = {"model_path": "x"}  # no count in /props: the list in /slots
        assert detect_slots(base) == 2
        assert detect_slots("http://127.0.0.1:9/v1", timeout=1) == 0
    finally:
        Props.reply = {"total_slots": 4}
        server.shutdown()


def test_a_file_dropped_from_any_folder_travels_with_the_message(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"llama_slots": True})
    sid = session["id"]
    try:
        bridge.send_message({"id": sid, "text": "look at these", "files": [
            {"name": "tool.py", "data": data_url(b"print('hi')\n", "text/x-python")},
            {"name": "../../evil.bin", "data": data_url(bytes(range(256)))}]})
        sent = bridge.processes[sid].outbox[-1]
        assert sent["type"] == "send" and '<attached_file name="tool.py"' in sent["text"] and "print('hi')" in sent["text"]
        assert "evil.bin (256 bytes, binary)" in sent["text"] and sent["slots"] == {"main": 0, "spare": []}
        folder = bridge.settings.directory / "runtime" / sid / "core" / "attachments"
        copies = sorted(path.name for path in folder.iterdir())
        assert len(copies) == 2 and any(name.endswith("-tool.py") for name in copies) and all(".." not in name for name in copies)
        message = session["messages"][-1]
        assert [row["path"] for row in message["attachments"]] == ["tool.py", "evil.bin"] and message["at"]
        with pytest.raises(ValueError):
            bridge.send_message({"id": sid, "text": "big", "files": [{"name": "x", "data": "not base64!"}]})
    finally:
        bridge.close()


def test_a_file_of_the_project_that_is_no_text_goes_by_its_place(tmp_path, monkeypatch):
    """It was refused with the message itself, and in English: "Binary file: open it in its associated application"."""
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {})
    project = Path(session["project"])
    (project / "0.npy").write_bytes(b"\x93NUMPY\1\0" + bytes(300))
    (project / "run.log").write_bytes(b"line\n" * 120000)
    (project / "tool.py").write_text("print('hi')\n", encoding="utf-8")
    try:
        bridge.send_message({"id": session["id"], "text": "look at these", "attachments": ["0.npy", "tool.py", "run.log"]})
        sent = bridge.processes[session["id"]].outbox[-1]["text"]
        assert '<attached_file path="tool.py">\nprint(\'hi\')' in sent
        assert "- 0.npy (308 bytes, binary)\n- run.log (600,000 bytes, too long to include)\n</attached_files>" in sent
        assert [(row["path"], row["size"]) for row in session["messages"][-1]["attachments"]] == [("0.npy", 308), ("tool.py", (project / "tool.py").stat().st_size), ("run.log", 600000)]
    finally:
        bridge.close()


def test_options_and_approvals_are_answered_with_buttons_in_telegram(tmp_path, monkeypatch):
    sent, calls = [], []

    def send(token, chat, text, fmt="text", silent=False, **extra):
        sent.append({"text": text, **extra})
        return {"ok": True, "message_id": 100 + len(sent)}

    monkeypatch.setattr(notifications, "send", send)
    monkeypatch.setattr(notifications, "answer_button", lambda token, cid, text="": calls.append(("answer", cid)) or {"ok": True})
    monkeypatch.setattr(notifications, "clear_buttons", lambda token, chat, mid: calls.append(("clear", mid)) or {"ok": True})
    monkeypatch.setattr(bridge_module, "APPROVAL_GRACE", 0.3)
    app, bridge, session = bridge_with_chat(tmp_path, {"notifications_enabled": True, "telegram_chat_id": "42",
                                                       "telegram_token": "123456789:" + "E" * 35, "ask_user_timeout": 0})
    bridge.replies = FakeReplies()
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        bridge.receive(sid, {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which database?",
                                                             "options": ["PostgreSQL", "SQLite"]}})
        spin_until(app, lambda: bridge.telegram_questions, timeout=5)
        keyboard = sent[0]["reply_markup"]["inline_keyboard"]
        assert [row[0]["text"] for row in keyboard] == ["PostgreSQL", "SQLite"] and "Tap an answer" in sent[0]["text"]
        # A made-up or old button never answers.
        bridge.telegram_received({"button": "q:nope:0", "callback_id": "c0", "message_id": 101})
        bridge.telegram_received({"button": keyboard[0][0]["callback_data"].replace(":0", ":9"), "callback_id": "c0", "message_id": 101})
        assert process.written == []
        bridge.telegram_received({"button": keyboard[1][0]["callback_data"], "callback_id": "c1", "message_id": 101})
        assert process.written[-1] == {"type": "answer", "id": "q1", "value": "SQLite"}
        assert session["messages"][-1]["blocks"][-1]["detail"] == "SQLite"
        spin_until(app, lambda: ("clear", 101) in calls and ("answer", "c1") in calls, timeout=5)
        bridge.telegram_received({"button": keyboard[0][0]["callback_data"], "callback_id": "c2", "message_id": 101})
        assert len(process.written) == 1  # pressed again: the question is closed
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q1"}})

        # An approval: two buttons; words are not an approval; the button is.
        bridge.window_focused = False
        view = {"title": "Run a command", "rows": [["Command", "rm -rf build"]], "notes": []}
        bridge.receive(sid, {"type": "question", "payload": {"id": "q2", "kind": "tool_confirm", "message": "Run rm?", "view": view}})
        spin_until(app, lambda: any("Run a command" in row["text"] for row in sent), timeout=5)
        approval = next(row for row in sent if "Run a command" in row["text"])
        assert "rm -rf build" in approval["text"]
        buttons = approval["reply_markup"]["inline_keyboard"][0]
        assert [button["callback_data"][-1] for button in buttons] == ["y", "n"]
        spin_until(app, lambda: bridge.telegram_questions, timeout=5)
        message_id = next(iter(bridge.telegram_questions))
        count = len(sent)
        bridge.telegram_received({"text": "yes", "message_id": 9, "reply_to": message_id})
        spin_until(app, lambda: len(sent) > count, timeout=5)
        assert "buttons" in sent[-1]["text"] and len(process.written) == 1
        bridge.telegram_received({"button": buttons[0]["callback_data"], "callback_id": "c3", "message_id": message_id})
        assert process.written[-1] == {"type": "answer", "id": "q2", "value": "y"}
        assert session["messages"][-1]["blocks"][-1]["key"] == "telegramApprovedNotice"
        spin_until(app, lambda: any(row["text"] == "✓ Approved" for row in sent), timeout=5)
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q2"}})

        # With the window in front, an approval answered in the app never reaches the phone.
        bridge.window_focused = True
        count = len(sent)
        bridge.receive(sid, {"type": "question", "payload": {"id": "q3", "kind": "tool_confirm", "message": "Write?",
                                                             "view": {"title": "Write a file", "rows": [], "notes": []}}})
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q3"}})
        deadline = time.monotonic() + 0.8
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert len(sent) == count
        # Not answered in time: it goes after the grace period.
        bridge.receive(sid, {"type": "question", "payload": {"id": "q4", "kind": "tool_confirm", "message": "Write?",
                                                             "view": {"title": "Write a file", "rows": [], "notes": []}}})
        spin_until(app, lambda: len(sent) > count, timeout=5)
        assert "Write a file" in sent[-1]["text"]
    finally:
        bridge.close()


def test_the_page_hears_when_to_show_a_windows_notification_and_messages_get_times(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    attention = lambda: [event["payload"] for event in events if event["type"] == "attention"]  # noqa: E731
    try:
        bridge.receive(sid, {"type": "content", "payload": "All tests pass."})
        assert session["messages"][-1]["at"]
        bridge.receive(sid, {"type": "turn_finished"})
        last = attention()[-1]
        assert last["kind"] == "finished" and last["detail"] == "All tests pass." and last["title"] == "Parser fix"
        assert last["failed"] is False
        bridge.receive(sid, {"type": "question", "payload": {"id": "q", "kind": "path_write_confirm", "message": "w",
                                                             "view": {"title": "Write a file", "rows": [], "notes": []}}})
        assert attention()[-1]["kind"] == "approval" and attention()[-1]["detail"] == "Write a file"
        bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q"}})
        # A turn whose leftover words start the next one has not finished yet.
        bridge.pending_steering[sid] = [{"id": "w1", "text": "one more thing"}]
        count = len(attention())
        bridge.receive(sid, {"type": "turn_finished"})
        assert len(attention()) == count
        # A replayed old message is not stamped with today's time.
        session["messages"].append({"id": "old", "role": "assistant", "complete": True, "blocks": []})
        bridge.receive(sid, {"type": "stats", "payload": {"tps": 1}})
        assert "at" not in session["messages"][-1]
    finally:
        bridge.close()


def test_exports_say_when_each_message_was_sent():
    session = {"title": "T", "project": "F:/p", "options": {}, "created": "", "updated": "", "messages": [
        {"id": "u", "role": "user", "text": "hi", "at": "2026-11-23T10:05:00+00:00"},
        {"id": "a", "role": "assistant", "blocks": [{"type": "content", "text": "hello"}], "at": "2026-11-23T10:05:02+00:00", "elapsed": 4}]}
    labels = export.labels_from(lambda key: key)
    text = export.to_markdown(session, labels)
    assert "2026-11-23" in text and text.count("2026-11-23 ") >= 2
    assert "2026-11-23" in export.to_html(session, labels)


def test_button_presses_count_only_from_the_users_own_chat(telegram):  # noqa: F811
    heard = []
    press = lambda number, chat, person: {"update_id": number, "callback_query": {  # noqa: E731
        "id": f"cb{number}", "data": "a:key:y", "from": {"id": person}, "message": {"message_id": 7, "chat": {"id": chat}}}}
    watcher = notifications.ReplyWatcher(heard.append, api=telegram, timeout=0)
    watcher.watch(TOKEN, "42")
    deadline = time.monotonic() + 5
    while not any(call[1].get("offset") == 0 for call in Telegram.calls) and time.monotonic() < deadline:
        time.sleep(0.05)
    Telegram.updates += [press(1, 777, 777), press(2, 42, 555), press(3, 42, 42)]
    while not heard and time.monotonic() < deadline:
        time.sleep(0.05)
    watcher.close()
    assert heard == [{"button": "a:key:y", "callback_id": "cb3", "message_id": 7}]
    assert notifications.buttons([[("Yes", "a:1:y"), ("No", "a:1:n")]]) == {
        "inline_keyboard": [[{"text": "Yes", "callback_data": "a:1:y"}, {"text": "No", "callback_data": "a:1:n"}]]}
    assert notifications.answer_button(TOKEN, "cb3", "ok", api=telegram)["ok"]
    assert notifications.clear_buttons(TOKEN, "42", 7, api=telegram)["ok"]
    assert Telegram.calls[-1][0] == f"/bot{TOKEN}/editMessageReplyMarkup"
    assert Telegram.calls[-1][1]["reply_markup"] == {"inline_keyboard": []}


def test_the_app_window_may_show_notifications_for_this_launch_only(tmp_path):
    profile = tmp_path / "profile"
    prepare_profile(profile, "http://127.0.0.1:5000")
    prepare_profile(profile, "http://127.0.0.1:6000")
    preferences = json.loads((profile / "Default" / "Preferences").read_text(encoding="utf-8"))
    rules = preferences["profile"]["content_settings"]["exceptions"]["notifications"]
    assert list(rules) == ["http://127.0.0.1:6000,*"] and rules["http://127.0.0.1:6000,*"]["setting"] == 1
    assert preferences["translate"] == {"enabled": False}
