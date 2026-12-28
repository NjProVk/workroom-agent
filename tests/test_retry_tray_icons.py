"""Taking back a waiting message, per-turn files and their revert, search filters, auto-retry and the
fallback model, deny-always, the tray icon, one instance, and the user's own SVG icons."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import pytest

from sim_gui.services import icons, search, turns
from sim_gui.services.settings import Settings, DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


# -- Own icons ---------------------------------------------------------------------------------

def test_an_svg_keeps_only_its_shapes():
    hostile = ('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" onload="alert(1)"><script>alert(1)</script>'
               '<path d="M1 1L5 5" stroke="red" onclick="x()" style="fill:red"/><foreignObject><div/></foreignObject>'
               '<circle cx="3" cy="3" r="2" fill="url(http://evil/x)"/><rect width="2" height="2" fill="url(#g)"/>'
               '<a href="javascript:alert(1)"><path d="M0 0"/></a><image href="http://evil/x.png"/></svg>')
    clean = icons.clean_svg(hostile)
    for gone in ("script", "onload", "onclick", "style", "foreignObject", "evil", "javascript", "<a", "image"):
        assert gone not in clean, gone
    assert 'viewBox="0 0 32 32"' in clean and 'stroke="red"' in clean and 'fill="url(#g)"' in clean
    assert 'width="32"' not in clean  # the app sizes it
    for bad in ("", "<html/>", '<!DOCTYPE svg [<!ENTITY x "y">]><svg/>', "<svg><title>only</title></svg>",
                "<svg>" + "<path d='M0 0'/>" * 5000 + "</svg>", "not xml"):
        with pytest.raises(ValueError):
            icons.clean_svg(bad)
    assert icons.clean_icons({"spark": hostile, "plus": ""}) == {"spark": clean}
    with pytest.raises(ValueError):
        icons.clean_icons({"../x": hostile})


@ENGINE
def test_icons_tray_items_and_retry_settings_are_checked(tmp_path):
    settings = Settings(tmp_path / "data")
    saved = settings.save({"custom_icons": {"plus": '<svg viewBox="0 0 24 24"><path d="M1 1" onclick="x()"/></svg>'},
                           "app_logo": '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>',
                           "tray_items": [{"id": "open-docs", "label": " Docs ", "action": "url", "value": "https://example.com"}],
                           "auto_retry_attempts": 5})
    assert "onclick" not in saved["custom_icons"]["plus"] and saved["app_logo"].startswith("<svg")
    assert saved["tray_items"] == [{"id": "open-docs", "label": "Docs", "action": "url", "value": "https://example.com"}]
    for bad in ({"tray_items": [{"id": "abc", "label": "x", "action": "url", "value": "file:///c:/x"}]},
                {"tray_items": [{"id": "abc", "label": "x", "action": "explode", "value": "1"}]},
                {"tray_items": [{"id": "abc", "label": "", "action": "prompt", "value": "1"}]},
                {"fallback_model": "nobody"}, {"auto_retry_attempts": 99}, {"app_logo": "<html/>"}):
        with pytest.raises(ValueError):
            settings.save(bad)


# -- A turn's files ----------------------------------------------------------------------------

def checkpoint(runtime, path, before, after):
    """What the engine's file history records for one write."""
    backup = None
    if before is not None:
        backup = runtime / "core" / "file-history" / (hashlib.md5(str(path).encode() + after).hexdigest() + ".bak")
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(before)
    path.write_bytes(after)
    return {"path": str(path), "backup": str(backup) if backup else "", "after_hash": sha(after)}


def test_a_turn_and_the_turns_after_it_are_put_back_or_refused(tmp_path):
    runtime, project = tmp_path / "runtime", tmp_path / "project"
    project.mkdir()
    app, made = project / "app.py", project / "new.py"
    app.write_bytes(b"v0")
    first = checkpoint(runtime, app, b"v0", b"v1")
    second = [checkpoint(runtime, app, b"v1", b"v2"), checkpoint(runtime, made, None, b"created")]
    messages = [{"id": "u", "role": "user", "text": "go"},
                {"id": "a1", "role": "assistant", "complete": True, "turn_files": [first]},
                {"id": "u2", "role": "user", "text": "more"},
                {"id": "a2", "role": "assistant", "complete": True, "turn_files": second}]
    with pytest.raises(ValueError, match="no files"):
        turns.plan(messages, 0, runtime)
    # Someone edited app.py after the agent: nothing is touched.
    app.write_bytes(b"edited by hand")
    with pytest.raises(ValueError, match="changed after the agent wrote it"):
        turns.revert(messages, 1, runtime)
    assert made.read_bytes() == b"created"
    app.write_bytes(b"v2")
    assert turns.diff(second[0])["content"].count("+v2") == 1
    restored = turns.revert(messages, 1, runtime)  # the first turn, and so the second as well
    assert app.read_bytes() == b"v0" and not made.exists()
    assert set(restored) == {str(app), str(made)} and messages[1]["reverted"] and messages[3]["reverted"]
    with pytest.raises(ValueError):
        turns.revert(messages, 1, runtime)  # done already


# -- Search filters ----------------------------------------------------------------------------

def test_search_can_keep_only_bookmarks_errors_a_period_or_a_folder():
    sessions = [
        {"id": "one", "title": "One", "project": "F:/work/a", "updated": "2026-11-20T10:00:00+00:00", "messages": [
            {"id": "m1", "role": "user", "text": "build the parser", "at": "2026-11-20T10:00:00+00:00", "bookmark": "x"},
            {"id": "m2", "role": "assistant", "at": "2026-11-24T10:00:00+00:00", "blocks": [
                {"type": "tool", "name": "run_command", "args": {}, "state": "error", "result": "Error: build failed"},
                {"type": "content", "text": "the build failed"}]}]},
        {"id": "two", "title": "Two", "project": "F:/work/b", "updated": "2026-11-24T10:00:00+00:00", "messages": [
            {"id": "m3", "role": "user", "text": "build docs", "at": "2026-11-24T10:00:00+00:00"}]},
    ]
    ids = lambda found: [row["message_id"] for row in found["results"]]  # noqa: E731
    assert ids(search.search(sessions, "", filters={"bookmarks": True})) == ["m1"]
    errors = search.search(sessions, "", filters={"errors": True})
    assert ids(errors) == ["m2"] and errors["results"][0]["kind"] == "tool"
    assert ids(search.search(sessions, "build", filters={"since": "2026-11-23T00:00:00+00:00"})) == ["m3", "m2"]
    assert ids(search.search(sessions, "build", filters={"folder": "F:/work/b"})) == ["m3"]
    assert search.search(sessions, "")["results"] == []  # no words and no filter: nothing


# -- The bridge --------------------------------------------------------------------------------

@ENGINE
def test_a_waiting_message_is_taken_back_until_the_agent_has_it(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        session["status"] = "running"
        bridge.send_message({"id": sid, "text": "use port 8080"})
        message = next(row for row in session["messages"] if row["role"] == "steering")
        assert message["pending"] is True
        # The engine still holds it: taken back, out of the chat, back to the field.
        bridge.request(json.dumps({"id": "t1", "method": "steering_take", "args": {"id": sid, "message_id": message["id"]}}))
        assert process.written[-1] == {"type": "inject_cancel", "id": message["id"]}
        bridge.receive(sid, {"type": "steering_taken", "payload": {"id": message["id"], "ok": True}})
        assert responses[-1]["result"] == {"ok": True, "text": "use port 8080", "images": [], "files": [], "points": [], "attachments": []}
        assert all(row["id"] != message["id"] for row in session["messages"])
        # Delivered: too late.
        bridge.send_message({"id": sid, "text": "and log it"})
        second = next(row for row in session["messages"] if row["role"] == "steering")
        bridge.receive(sid, {"type": "steering_delivered", "payload": {"ids": [second["id"]]}})
        assert "pending" not in second
        bridge.request(json.dumps({"id": "t2", "method": "steering_take", "args": {"id": sid, "message_id": second["id"]}}))
        assert responses[-1]["result"] == {"ok": False}
        # Left for the next turn: still taken back from the app's own queue.
        bridge.send_message({"id": sid, "text": "one more"})
        third = next(row for row in reversed(session["messages"]) if row["role"] == "steering")
        bridge.receive(sid, {"type": "steering_left", "payload": {"texts": ["one more"], "ids": [third["id"]]}})
        bridge.request(json.dumps({"id": "t3", "method": "steering_take", "args": {"id": sid, "message_id": third["id"]}}))
        assert responses[-1]["result"]["ok"] is True and sid not in bridge.pending_steering
        # The engine answers too late: the app gives up after three seconds.
        bridge.send_message({"id": sid, "text": "slow"})
        fourth = next(row for row in reversed(session["messages"]) if row["role"] == "steering")
        bridge.request(json.dumps({"id": "t4", "method": "steering_take", "args": {"id": sid, "message_id": fourth["id"]}}))
        spin_until(app, lambda: responses[-1]["id"] == "t4", timeout=6)
        assert responses[-1]["result"] == {"ok": False} and any(row["id"] == fourth["id"] for row in session["messages"])
    finally:
        bridge.close()


@ENGINE
def test_a_turns_files_are_kept_and_put_back_from_the_chat(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    runtime = bridge.settings.directory / "runtime" / sid
    target = tmp_path / "notes.txt"
    target.write_bytes(b"before")
    write = checkpoint(runtime, target, b"before", b"after")
    try:
        bridge.receive(sid, {"type": "content", "payload": "Changed it."})
        outside = {"path": str(target), "backup": str(tmp_path / "elsewhere.bak"), "after_hash": "x"}
        bridge.receive(sid, {"type": "turn_files", "payload": {"files": [write, outside]}})
        bridge.receive(sid, {"type": "turn_finished"})
        answer = session["messages"][-1]
        assert answer["turn_files"] == [write]  # a copy outside the chat's folder is never used
        result = bridge.revert_turn({"id": sid, "message_id": answer["id"]})
        assert result == {"restored": [str(target)]} and target.read_bytes() == b"before"
        assert sid not in bridge.processes and answer["reverted"] is True
        assert session["messages"][-1]["blocks"][-1]["key"] == "turnReverted"
        # The agent hears of it with the next message.
        from sim_gui.engine.process import AgentProcess
        original = AgentProcess.start
        AgentProcess.start = lambda self: None
        try:
            bridge.send_message({"id": sid, "text": "carry on"})
        finally:
            AgentProcess.start = original
        sent = bridge.processes[sid].outbox[-1]["text"]
        assert sent.startswith("[The user reverted the file changes") and sent.endswith("carry on") and "notes.txt" in sent
    finally:
        bridge.close()


@ENGINE
def test_a_reverted_turn_is_counted_again_in_the_changes_card(tmp_path):
    """The revert stops the engine, which otherwise counts the changes: the app counts them itself,
    so "Files changed" does not keep showing files that are back as they were."""
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    runtime = bridge.settings.directory / "runtime" / sid
    target = tmp_path / "notes.txt"
    target.write_bytes(b"before")
    write = checkpoint(runtime, target, b"before", b"after")
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    try:
        bridge.receive(sid, {"type": "content", "payload": "Changed it."})
        bridge.receive(sid, {"type": "turn_files", "payload": {"files": [write]}})
        bridge.receive(sid, {"type": "turn_finished"})
        session["changes"] ={"files": [{"path": "notes.txt"}], "count": 1, "scope": "session"}
        answer = session["messages"][-1]
        bridge.request(json.dumps({"id": "r1", "method": "turn_revert", "args": {"id": sid, "message_id": answer["id"]}}))
        spin_until(app, lambda: any(row["id"] == "r1" for row in responses), timeout=15)
        reply = next(row for row in responses if row["id"] == "r1")
        assert not reply.get("error"), reply
        assert reply["result"] == {"restored": [str(target)]} and target.read_bytes() == b"before"
        assert session["changes"]["count"] == 0 and session["changes"]["scope"] == "session"
    finally:
        bridge.close()


class Models(BaseHTTPRequestHandler):
    def do_GET(self):
        data = b'{"data": []}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


@ENGINE
def test_a_dropped_connection_is_retried_then_the_fallback_model_takes_over(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    keys, original = [], AgentProcess.__init__

    def capture(self, session, options, directory, api_key, *args, **kwargs):
        keys.append(api_key)  # the key the engine is started with
        original(self, session, options, directory, api_key, *args, **kwargs)

    monkeypatch.setattr(AgentProcess, "__init__", capture)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Models)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app, bridge, session = bridge_with_chat(tmp_path, {"auto_retry_attempts": 1, "auto_retry_delay": 2,
                                                       "ollama_host": f"http://127.0.0.1:{server.server_port}/v1"})
    sid = session["id"]
    bridge.settings.save({"external_agents": [{"id": "big-api", "name": "Big API", "host": "https://api.example.com/v1",
                                               "model": "big-model", "api_provider": "openai", "api_key": "sk-test-fallback"}],
                          "fallback_model": "big-api"})
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    try:
        bridge.processes[sid] = FakeProcess()
        bridge.receive(sid, {"type": "content", "payload": "Half an ans"})
        bridge.receive(sid, {"type": "error", "payload": "Connection error."})
        bridge.receive(sid, {"type": "turn_finished"})
        assert session["messages"][-1]["blocks"][-1]["key"] == "retryScheduled"
        assert not [event for event in events if event["type"] == "attention"]  # not "finished": it goes on
        spin_until(app, lambda: session["status"] in {"starting", "running"}, timeout=6)
        retried = bridge.processes[sid].outbox[-1]
        assert retried["type"] == "send" and "Half an ans" in retried["text"]
        assert bridge.process_options[sid]["ollama_host"].startswith("http://127.0.0.1")
        # Again cut off, and no retry left: the fallback model of Other models, with its own key.
        session["status"] = "idle"
        bridge.receive(sid, {"type": "error", "payload": "httpx.ConnectError: [WinError 10061] No connection could be made"})
        bridge.receive(sid, {"type": "turn_finished"})
        assert sid in bridge.fallback_chats and session["messages"][-1]["blocks"][-1]["key"] == "fallbackStarted"
        spin_until(app, lambda: bridge.process_options.get(sid, {}).get("fallback_profile") == "big-api", timeout=6)
        options = bridge.process_options[sid]
        assert options["ollama_host"] == "https://api.example.com/v1" and options["model"] == "big-model"
        assert options["api_provider"] == "openai" and keys[-1] == "sk-test-fallback" and keys[0] != "sk-test-fallback"
        # The main server answers again: the next message goes back to it.
        bridge.check_main_server()
        spin_until(app, lambda: not bridge.fallback_chats, timeout=10)
        assert any(block.get("key") == "fallbackEnded" for block in session["messages"][-1]["blocks"])
        # A turn that fails for another reason is not retried.
        session["status"] = "idle"
        bridge.retries.clear()
        bridge.receive(sid, {"type": "error", "payload": "ValueError: bad tool arguments"})
        bridge.receive(sid, {"type": "turn_finished"})
        assert sid not in bridge.retries
    finally:
        bridge.close()
        server.shutdown()


@ENGINE
def test_deny_always_adds_the_rule_answers_the_card_and_reaches_the_engine(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    try:
        bridge.receive(sid, {"type": "question", "payload": {"id": "q", "kind": "tool_confirm", "message": "Run?",
                                                             "call": {"name": "run_command", "args": {"cmd_command": "git push --force"}}}})
        assert session["question"]["call"]["name"] == "run_command"
        result = bridge.deny_always({"id": sid, "question_id": "q", "rule": "run_command(git push*)"})
        assert result == {"rule": "run_command(git push*)"}
        assert bridge.settings.values["permission_deny"] == ["run_command(git push*)"]
        assert {"type": "answer", "id": "q", "value": "n"} in process.written
        pushed = next(row for row in process.written if row["type"] == "permission_rules")
        assert pushed["deny"] == ["run_command(git push*)"]
        with pytest.raises(ValueError):
            bridge.deny_always({"id": sid, "question_id": "q", "rule": "rm -rf; (evil"})
        with pytest.raises(ValueError):
            bridge.deny_always({"id": sid, "question_id": "old", "rule": "run_command"})
        # A rule change needs no new engine.
        from sim_gui.bridge import Bridge
        assert not Bridge.needs_restart({"permission_deny": []}, {"permission_deny": ["x"]})
    finally:
        bridge.close()


@ENGINE
def test_allowed_until_the_end_of_the_chat_holds_in_that_chat_alone(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    other = bridge.store.create(session["project"], {})
    bridge.sessions[other["id"]] = other
    process, beside = FakeProcess(), FakeProcess()
    bridge.processes.update({session["id"]: process, other["id"]: beside})
    try:
        call = {"name": "run_command", "args": {"cmd_command": "python scripts/recount.py --all | tail -3"}, "allow": ["python scripts/recount.py *", "tail *"]}
        bridge.receive(session["id"], {"type": "question", "payload": {"id": "q", "kind": "tool_confirm", "message": "Run?", "call": call}})
        with pytest.raises(ValueError):
            bridge.allow_here({"id": session["id"], "question_id": "old"})
        bridge.allow_here({"id": session["id"], "question_id": "q", "rule": "run_command(rm *)"})  # a rule of the asker's own is not heard
        assert {"type": "answer", "id": "q", "value": "y"} in process.written
        rules = ["run_command(python scripts/recount.py *)", "run_command(python scripts/recount.py)", "run_command(tail *)", "run_command(tail)"]
        assert [row["allow"] for row in process.written if row["type"] == "permission_rules"][-1] == rules
        assert [row["allow"] for row in beside.written if row["type"] == "permission_rules"][-1] == []
        assert bridge.settings.values["permission_allow"] == []
        assert bridge.chat_rules(session)["permission_allow"] == rules  # and an engine started later for this chat has them
        assert process.written.index({"type": "answer", "id": "q", "value": "y"}) > next(at for at, row in enumerate(process.written) if row["type"] == "permission_rules")
        bridge.receive(session["id"], {"type": "question_resolved", "payload": {"id": "q"}})
        bridge.receive(session["id"], {"type": "question", "payload": {"id": "p", "kind": "tool_confirm", "message": "Run?", "call": {"name": "write_file", "args": {"path": "a"}}}})
        with pytest.raises(ValueError):
            bridge.allow_here({"id": session["id"], "question_id": "p"})
        bridge.receive(session["id"], {"type": "question_resolved", "payload": {"id": "p"}})
        # A line no pattern holds for: this very command alone.
        bridge.receive(session["id"], {"type": "question", "payload": {"id": "s", "kind": "tool_confirm", "message": "Run?", "call": {"name": "run_command", "args": {}, "allow": [], "same": "=0f"}}})
        bridge.allow_here({"id": session["id"], "question_id": "s"})
        assert bridge.chat_rules(session)["permission_allow"] == [*rules, "run_command(=0f)"]
    finally:
        bridge.close()


@ENGINE
def test_always_on_a_local_address_card_keeps_it_and_reaches_running_engines(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    try:
        for address in ("192.168.1.20:8080", "192.168.1.20:8080", "NAS.local"):
            bridge.request(json.dumps({"id": "r", "method": "allow_local_address", "args": {"address": address}}))
        assert all(reply.get("result") is True for reply in replies if reply.get("id") == "r")
        assert bridge.settings.values["web_allow_hosts"] == ["192.168.1.20:8080", "nas.local"]
        # The running chat may reach them at once; the same address twice changes nothing.
        pushed = [row for row in process.written if row["type"] == "permission_rules"]
        assert len(pushed) == 2 and pushed[-1]["web_allow_hosts"] == ["192.168.1.20:8080", "nas.local"]
        from sim_gui.bridge import Bridge
        assert not Bridge.needs_restart({"web_allow_hosts": []}, {"web_allow_hosts": ["x"]})
        # Only addresses: no URL, no command.
        with pytest.raises(ValueError):
            bridge.settings.save({"web_allow_hosts": ["http://192.168.1.20/"]})
        # They belong to this computer's network: a settings file carries none.
        from sim_gui.services import settings_transfer
        assert "web_allow_hosts" in settings_transfer.LOCAL
    finally:
        bridge.close()


# -- The tray, one instance, the favicon --------------------------------------------------------

def qt_app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    if not isinstance(app, QApplication):
        pytest.skip("A widgets application is needed for the tray")
    from PySide6.QtWidgets import QSystemTrayIcon
    if not QSystemTrayIcon.isSystemTrayAvailable():
        pytest.skip("No system tray here (offscreen Qt, a runner without a desktop)")
    return app


@ENGINE
def test_the_tray_menu_runs_the_users_items(tmp_path, monkeypatch):
    qt_app()
    from PySide6.QtWidgets import QMessageBox
    from sim_gui.tray import Tray
    from test_qt_bridge import bridge_with_chat as make
    _app, bridge, session = make(tmp_path, {"tray_close_to_tray": True, "schedules": [
        {"id": "nightly", "name": "Nightly", "prompt": "build", "repeat": "daily", "time": "03:00"}],
        "tray_items": [{"id": "go-docs", "label": "Docs", "action": "url", "value": "https://example.com"},
                       {"id": "run-it", "label": "Nightly now", "action": "task", "value": "nightly"},
                       {"id": "open-tray", "label": "Tray settings", "action": "settings", "value": "tray"}]})
    shown, quit = [], []
    started = []
    monkeypatch.setattr(bridge, "start_schedule", lambda row, manual=False: started.append((row["id"], manual)))
    opened = []
    monkeypatch.setattr("sim_gui.bridge.QDesktopServices.openUrl", lambda url: opened.append(url.toString()))
    try:
        bridge.page_connected = lambda: False
        tray = Tray(bridge, lambda: shown.append(1), lambda: quit.append(1), lambda: False, __import__("sim_gui.app", fromlist=["app_icon"]).app_icon())
        assert tray.keeps_running()
        tray.build()
        labels = [action.text() for action in tray.menu.actions() if not action.isSeparator()]
        assert labels[:4] == ["Show Workroom Agent", "New session" if "New session" in labels else labels[1], "Ask about the screen", "Settings"]
        assert {"Docs", "Nightly now", "Tray settings", "Quit Workroom Agent"} <= set(labels)
        for item in bridge.settings.values["tray_items"]:
            tray.run_item(item)
        assert opened == ["https://example.com"] and started == [("nightly", True)]
        # A window is needed: it is shown, and the command waits for the page.
        assert shown and bridge.page_queue == [{"action": "settings", "tab": "tray"}]
        assert bridge.take_page_queue() == [{"action": "settings", "tab": "tray"}] and bridge.page_queue == []
        # Quitting with agents at work asks first.
        session["status"] = "running"
        monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No)
        tray.quit()
        assert quit == []
        monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
        tray.quit()
        assert quit == [1]
        tray.icon.hide()
    finally:
        bridge.close()


@pytest.mark.parametrize("asked", ["show", "screen"])  # main.py, and main.py --screen
def test_a_second_start_is_told_to_the_app_already_running(tmp_path, asked):
    app = qt_app()
    from sim_gui.web_host import ask_running_instance, single_instance
    shown = []
    server = single_instance(tmp_path, lambda: shown.append("show"), lambda: shown.append("screen"))
    assert server is not None
    try:
        # The second start is another process, as when the app is launched again.
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        code = ("import sys; from pathlib import Path; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
                f"sys.path.insert(0, {str(root)!r}); from sim_gui.web_host import ask_running_instance; "
                f"print(ask_running_instance(Path({str(tmp_path)!r}), {asked.encode()!r}))")
        child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, cwd=root)
        deadline = time.monotonic() + 15
        while (child.poll() is None or not shown) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert child.stdout.read().strip() == "True" and shown == [asked]
        assert ask_running_instance(tmp_path / "nobody") is False
    finally:
        server.close()


def test_the_logo_draws_as_the_window_icon():
    qt_app()
    from PySide6.QtGui import QIcon
    from sim_gui.tray import logo_icon
    fallback = QIcon()
    icon = logo_icon('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="#0a0"/></svg>', fallback)
    image = icon.pixmap(64, 64).toImage()
    assert not icon.isNull() and image.pixelColor(32, 32).green() > 100
    assert logo_icon("", fallback) is fallback and logo_icon("<svg", fallback) is fallback


# -- The live engine ----------------------------------------------------------------------------

@ENGINE
def test_a_live_turn_reports_the_files_it_wrote(tmp_path, api):  # noqa: F811
    from test_worker_integration import Client
    versions = {"made": 0}

    def write(_results):
        # Each turn writes something new: an unchanged file is no change, and leaves no copy.
        versions["made"] += 1
        return "write_file", {"path": "result.txt", "content": f"version {versions['made']}\n"}

    api.tool_override = (write, None)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Write the result file")
        files = client.until("turn_files", timeout=60)["payload"]["files"]
        client.until("turn_finished", timeout=30)
        assert [Path(row["path"]).name for row in files] == ["result.txt"]
        assert files[0]["backup"] == ""  # it was new
        assert files[0]["after_hash"] == sha((client.project / "result.txt").read_bytes())
        # A second turn writes it again: the copy of the first version is kept.
        client.send(type="send", text="Write it once more")
        again = client.until("turn_files", timeout=60)["payload"]["files"]
        client.until("turn_finished", timeout=30)
        assert len(again) == 1 and again[0]["backup"] and Path(again[0]["backup"]).read_bytes() == b"version 1\n"
        assert Path(again[0]["backup"]).resolve().is_relative_to((client.runtime).resolve())
    finally:
        client.close()


def test_closing_the_window_hides_the_app_in_the_tray_by_default(tmp_path):
    """A settings file saved with the old tray_keep_running off still hides in the tray now: the
    setting has a new name, on unless switched off."""
    qt_app()
    from sim_gui.tray import Tray
    from test_qt_bridge import bridge_with_chat as make
    _app, bridge, _session = make(tmp_path, {})
    try:
        saved = json.loads((bridge.settings.directory / "settings.json").read_text(encoding="utf-8"))
        saved["tray_keep_running"] = False
        (bridge.settings.directory / "settings.json").write_text(json.dumps(saved), encoding="utf-8")
        again = Settings(bridge.settings.directory)
        assert again.values["tray_close_to_tray"] is True and "tray_keep_running" not in again.values
        tray = Tray(bridge, lambda: None, lambda: None, lambda: False, __import__("sim_gui.app", fromlist=["app_icon"]).app_icon())
        assert tray.keeps_running()
        bridge.settings.save({"tray_close_to_tray": False})
        assert not tray.keeps_running()
    finally:
        bridge.close()


def test_the_tray_icons_notifications_can_be_switched_off(tmp_path, monkeypatch):
    qt_app()
    from sim_gui.tray import Tray
    from test_qt_bridge import bridge_with_chat as make
    _app, bridge, session = make(tmp_path, {"language": "en"})
    try:
        tray = Tray(bridge, lambda: None, lambda: None, lambda: False, __import__("sim_gui.app", fromlist=["app_icon"]).app_icon())
        shown = []
        monkeypatch.setattr(tray.icon, "isVisible", lambda: True)
        monkeypatch.setattr(tray.icon, "showMessage", lambda *args: shown.append(args[0]))
        event = json.dumps({"type": "attention", "payload": {"kind": "finished", "id": session["id"], "title": "Parser fix"}})
        assert bridge.settings.values["tray_notifications"] is True
        tray.changed(event)
        assert shown and "Parser fix" in shown[-1]
        bridge.settings.save({"tray_notifications": False})
        tray.changed(event)
        assert len(shown) == 1  # nothing more while they are off
    finally:
        bridge.close()
