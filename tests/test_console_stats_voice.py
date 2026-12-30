"""The chat's console (the shell, the app's side, the agent's tools), statistics over every chat,
voice input through a local recognition server, and this round's settings."""
from __future__ import annotations

import base64
import json
import os
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sim_gui.services import stats, voice
from sim_gui.services.settings import DEFAULT_ENGINE, Settings
from sim_gui.services.terminal import Terminal, shell_command
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
SHELL = pytest.mark.skipif(not (shutil.which("powershell") or shutil.which("pwsh") or shutil.which("bash")),
                           reason="A shell is needed")
# The shell the console picks, as the app picks it: PowerShell on Windows, and pwsh elsewhere when it is
# installed (GitHub's Linux and macOS runners have it), bash otherwise.
try:
    POWERSHELL = shell_command()[1] == "powershell"
except OSError:
    POWERSHELL = False


def run(terminal, command, wait=60):
    entry = terminal.run(command)
    assert entry["done"].wait(wait), f"{command} did not finish: {entry['output']!r}"
    return entry


# -- The shell ----------------------------------------------------------------------------------------
@SHELL
def test_the_console_keeps_its_state_between_commands(tmp_path):
    (tmp_path / "sub").mkdir()
    events = []
    terminal = Terminal(tmp_path, on_event=events.append)
    try:
        if POWERSHELL:
            assert run(terminal, "$answer = 41").get("exit") == 0
            assert run(terminal, "$answer + 1")["output"].strip() == "42"
            moved = run(terminal, "Set-Location sub")
            assert moved["cwd_after"].endswith("sub") and terminal.cwd.endswith("sub")
            text = run(terminal, "Write-Output 'привет, консоль'")
            assert "привет, консоль" in text["output"]
            missing = run(terminal, "Get-Item nothing-here")
            assert missing["exit"] == 1 and "Get-Item" in missing["output"] and "nothing-here" in missing["output"]
            assert run(terminal, "python -c \"import sys; sys.exit(3)\"")["exit"] == 3
            # A program's own error output is not a failure; its exit code says.
            noisy = run(terminal, "python -c \"import sys; sys.stderr.write('warn\\n'); print('ok')\"")
            assert noisy["exit"] == 0 and "ok" in noisy["output"] and "warn" in noisy["output"]
        else:
            assert run(terminal, "answer=41")["exit"] == 0
            assert run(terminal, "echo $((answer + 1))")["output"].strip() == "42"
            assert run(terminal, "cd sub")["cwd_after"].endswith("sub")
            assert run(terminal, "false")["exit"] == 1
        kinds = [event["kind"] for event in events]
        assert kinds[:3] == ["queued", "start", "end"] or "output" in kinds
        assert all(event["kind"] != "output" or event["text"] for event in events)
    finally:
        terminal.close()


@SHELL
def test_what_the_open_shell_is_told_is_not_lost_with_a_command_that_does_not_parse(tmp_path, monkeypatch):
    from sim_gui.services import terminal as console
    shell = Terminal(tmp_path)
    try:
        run(shell, "echo ready")
        # Settings -> Proxies changed meanwhile: the shell is told with the next command, a broken one.
        monkeypatch.setitem(console.EXTRA_ENV, "WORKROOM_TOLD", "yes")
        monkeypatch.setattr(console, "SETUP", "$global:workroomSetup = 'done'")
        run(shell, "if (" if POWERSHELL else "if then")
        shown = run(shell, "\"$env:WORKROOM_TOLD $workroomSetup\"" if POWERSHELL else 'echo "$WORKROOM_TOLD done"')
        assert shown["output"].strip() == "yes done"
    finally:
        shell.close()


@SHELL
def test_a_long_command_is_stopped_and_the_shell_starts_again(tmp_path):
    terminal = Terminal(tmp_path)
    try:
        slow = terminal.run("Start-Sleep 30" if POWERSHELL else "sleep 30")
        deadline = time.monotonic() + 30
        while terminal.current is None and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.5)
        terminal.stop()
        assert slow["done"].wait(10) and slow["exit"] is None and "Stopped" in slow["output"]
        after = run(terminal, "Write-Output again" if POWERSHELL else "echo again")
        assert after["exit"] == 0 and "again" in after["output"]
    finally:
        terminal.close()


@SHELL
def test_a_running_command_reads_what_the_user_types(tmp_path):
    terminal = Terminal(tmp_path)
    try:
        command = ("python -c \"print('name?'); print('hello ' + input())\"" if POWERSHELL
                   else "python3 -c \"print('name?'); print('hello ' + input())\"")
        entry = terminal.run(command)
        deadline = time.monotonic() + 30
        while "name?" not in entry["output"] and time.monotonic() < deadline:
            time.sleep(0.05)
        assert terminal.send_input("Ada")
        assert entry["done"].wait(30)
        assert "hello Ada" in entry["output"]
    finally:
        terminal.close()


@SHELL
def test_the_agent_hears_only_what_the_user_ran_and_only_once(tmp_path):
    terminal = Terminal(tmp_path)
    try:
        run(terminal, "Write-Output from-user" if POWERSHELL else "echo from-user")
        agent = terminal.run("Write-Output from-agent" if POWERSHELL else "echo from-agent", "agent")
        assert agent["done"].wait(60)
        told = terminal.unseen(6000)
        assert "from-user" in told and "from-agent" not in told and "[exit 0]" in told
        assert terminal.unseen(6000) == ""
        read = terminal.transcript(80)
        assert "from-user" in read and "from-agent" in read and "[you, the agent]" in read
    finally:
        terminal.close()


def test_the_shell_is_chosen_by_the_setting():
    argv, family = shell_command("auto")
    assert family in {"powershell", "bash"} and argv
    if POWERSHELL:
        assert family == "powershell" and "-NonInteractive" in argv
    if not shutil.which("pwsh"):
        with pytest.raises(OSError):
            shell_command("pwsh")


def test_a_marker_split_between_reads_is_still_found(tmp_path):
    events = []
    terminal = Terminal(tmp_path, on_event=events.append)
    entry = {"id": "abc", "source": "user", "command": "x", "output": "", "exit": None, "started": 1, "ended": None,
             "cwd": str(tmp_path), "done": threading.Event()}
    terminal.current = entry
    rest = terminal.consume("line one\nline two\n\x01EN")
    assert rest == "\x01EN" and entry["output"] == "line one\nline two\n"
    assert terminal.consume(rest + "D abc 0 C:\\work\nnext") == ""
    assert entry["exit"] == 0 and entry["done"].is_set() and terminal.cwd == "C:\\work"


# -- The app's side ----------------------------------------------------------------------------------------
@SHELL
def test_the_page_and_the_agent_share_the_chats_console(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    responses, pushed = [], []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    bridge.changed.connect(lambda raw: pushed.append(json.loads(raw)))
    sid = session["id"]
    process = FakeProcess()
    bridge.processes[sid] = process

    def pump(until, timeout=60):
        deadline = time.monotonic() + timeout
        while not until() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()
        assert until(), "timed out"
    try:
        bridge.request(json.dumps({"id": "o", "method": "terminal_open", "args": {"id": sid}}))
        view = responses[-1]["result"]
        assert view["cwd"] == str(tmp_path) and view["entries"] == []
        command = "Write-Output shared" if POWERSHELL else "echo shared"
        bridge.request(json.dumps({"id": "r", "method": "terminal_run", "args": {"id": sid, "command": command}}))
        pump(lambda: any(row.get("payload", {}).get("kind") == "end" for row in pushed if row["type"] == "terminal"))
        kinds = [row["payload"]["kind"] for row in pushed if row["type"] == "terminal"]
        assert kinds[0] == "queued" and "output" in kinds and kinds[-1] == "end"
        assert "shared" in "".join(row["payload"].get("text", "") for row in pushed if row["type"] == "terminal")
        # The agent runs a command: its answer goes back to the engine; the tab is brought up.
        bridge.receive(sid, {"type": "terminal_run", "payload": {"id": "q1", "command": command.replace("shared", "agent-ran"), "timeout": 30}})
        pump(lambda: any(row.get("id") == "q1" for row in process.written))
        answer = next(row for row in process.written if row.get("id") == "q1")["value"]
        assert answer["exit"] == 0 and "agent-ran" in answer["text"] and not answer["timed_out"]
        assert any(row["type"] == "terminal" and row["payload"].get("kind") == "agent" for row in pushed)
        bridge.receive(sid, {"type": "terminal_read", "payload": {"id": "q2", "lines": 50}})
        read = next(row for row in process.written if row.get("id") == "q2")["value"]
        assert "shared" in read["text"] and "agent-ran" in read["text"]
        # The user's command goes with the next message; the agent's does not.
        told = bridge.terminal_host.unseen(sid)
        assert "shared" in told and "agent-ran" not in told
        # A deleted chat's console goes with it.
        bridge.forget_session(sid)
        assert sid not in bridge.terminal_host.terminals
    finally:
        bridge.terminal_host.close()


@SHELL
def test_a_new_chats_console_goes_to_the_chat_its_first_message_makes(tmp_path, monkeypatch):
    app, bridge, _session = bridge_with_chat(tmp_path)
    responses, pushed, sent = [], [], []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    bridge.changed.connect(lambda raw: pushed.append(json.loads(raw)))

    class Process:
        def send(self, command):
            sent.append(command)

    monkeypatch.setattr(bridge, "start_process", lambda session, options: Process())
    draft = "new:" + str(tmp_path)
    try:
        bridge.request(json.dumps({"id": "o", "method": "terminal_open", "args": {"id": draft}}))
        assert responses[-1]["error"] is None and responses[-1]["result"]["cwd"] == str(tmp_path)
        command = "Write-Output before-the-chat" if POWERSHELL else "echo before-the-chat"
        bridge.request(json.dumps({"id": "r", "method": "terminal_run", "args": {"id": draft, "command": command}}))
        deadline = time.monotonic() + 60
        while not any(row["type"] == "terminal" and row["payload"].get("kind") == "end" for row in pushed) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        session = bridge.send_message({"text": "What did I run?", "terminal_draft": draft})
        host = bridge.terminal_host
        assert session["id"] in host.terminals and draft not in host.terminals
        assert host.terminals[session["id"]].owner["sid"] == session["id"]
        assert "before-the-chat" in sent[-1]["terminal"]  # what ran goes with the first message
        assert any(row["type"] == "terminal" and row["payload"] == {"chat": session["id"], "kind": "adopted", "from": draft}
                   for row in pushed)
        # Its events now carry the chat's id.
        pushed.clear()
        host.terminals[session["id"]].run(command.replace("before", "after"))
        deadline = time.monotonic() + 60
        while not any(row["type"] == "terminal" and row["payload"].get("kind") == "end" for row in pushed) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert {row["payload"]["chat"] for row in pushed if row["type"] == "terminal"} == {session["id"]}
        # Only a new chat's console can be handed over, and never onto a chat that has one.
        assert not host.adopt("not-a-draft", "x") and not host.adopt(draft, session["id"])
    finally:
        bridge.terminal_host.close()
        bridge.close()


@SHELL
def test_a_console_before_the_first_message_is_in_the_folder_the_chat_gets(tmp_path, monkeypatch):
    """With no project chosen it was open in the user's home folder, and the agent then worked in another one, a temporary
    folder made for the chat: what the user had run before was out of its reach."""
    app, bridge, _session = bridge_with_chat(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "temp"))
    monkeypatch.setattr(bridge, "start_process", lambda session, options: type("Process", (), {"send": lambda self, command: None})())
    bridge.settings.values["default_project"] = ""
    host = bridge.terminal_host
    try:
        folder = Path(host.rpc("terminal_open", {"id": "new:"})["cwd"])
        assert folder.parent == tmp_path / "temp" / "AgentSim" and folder.is_dir()
        assert Path(host.rpc("terminal_open", {"id": "new:"})["cwd"]) == folder  # looked at again: the same one
        session = bridge.send_message({"text": "It failed", "terminal_draft": "new:"})
        assert Path(session["project"]) == folder and session["temporary"]
        assert host.terminals[session["id"]].cwd == str(folder) and "new:" not in host.terminals
        # The next chat has a folder of its own.
        other = Path(host.rpc("terminal_open", {"id": "new:"})["cwd"])
        assert other != folder and other.is_dir()
    finally:
        host.close()
        bridge.close()
    assert folder.is_dir() and not other.exists()  # one that no chat has taken goes with the app


@SHELL
def test_a_first_message_taken_back_leaves_the_console(tmp_path, monkeypatch):
    app, bridge, _session = bridge_with_chat(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "temp"))
    process = type("Process", (), {"send": lambda self, command: None, "outbox": [], "ready": False, "alive": lambda self: True, "kill_tree": lambda self: None})()

    def start(session, options):
        bridge.processes[session["id"]], session["status"] = process, "starting"
        return process
    monkeypatch.setattr(bridge, "start_process", start)
    monkeypatch.setattr(bridge.ready, "on", lambda: False)
    pushed = []
    bridge.changed.connect(lambda raw: pushed.append(json.loads(raw)))
    bridge.settings.values["default_project"] = ""
    host = bridge.terminal_host
    try:
        folder = host.rpc("terminal_open", {"id": "new:"})["cwd"]
        terminal = host.terminals["new:"]
        ran = terminal.run("Write-Output 'ran before'" if POWERSHELL else "echo 'ran before'")
        assert ran["done"].wait(60)
        session = bridge.send_message({"text": "Look", "terminal_draft": "new:"})
        assert host.terminals[session["id"]] is terminal
        assert bridge.withdraw(bridge.sessions[session["id"]], process)["deleted"]
        assert host.terminals == {"new:": terminal} and terminal.owner["sid"] == "new:" and Path(folder).is_dir()
        assert "ran before" in host.unseen("new:")  # the agent never had it: it goes with the next message
        host.untell("new:")
        assert any(row["type"] == "terminal" and row["payload"] == {"chat": "new:", "kind": "adopted", "from": session["id"]} for row in pushed)
        # The corrected message begins a chat in the same folder, with the same console.
        again = bridge.send_message({"text": "Look here", "terminal_draft": "new:"})
        assert again["project"] == folder and host.terminals[again["id"]] is terminal
    finally:
        host.close()
        bridge.processes.clear()
        bridge.close()


def test_a_message_taken_back_leaves_the_next_chat_where_it_has_begun(tmp_path, monkeypatch):
    """Another new chat was looked at meanwhile, and an engine waits for its message in a folder of its own: that folder was taken
    away, and the next message was refused for want of one."""
    app, bridge, _session = bridge_with_chat(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "temp"))
    process = type("Process", (), {"send": lambda self, command: None, "outbox": [], "ready": True, "alive": lambda self: True, "kill_tree": lambda self: None,
                                   "event": type("Signal", (), {"connect": lambda self, to: None})()})()

    def start(session, options):
        bridge.processes[session["id"]], session["status"] = process, "starting"
        return process
    monkeypatch.setattr(bridge, "start_process", start)
    monkeypatch.setattr(bridge, "make_process", lambda session, options: process)
    bridge.settings.values["default_project"] = ""
    try:
        first = bridge.send_message({"text": "Look"})
        assert bridge.ready.warm_draft({})
        waits = bridge.ready.draft["session"]["project"]
        assert waits != first["project"]
        assert bridge.withdraw(bridge.sessions[first["id"]], process)["deleted"]
        assert Path(waits).is_dir() and not Path(first["project"]).exists() and bridge.next_folder() == waits
        assert bridge.chat_folder(None, bridge.ready.waiting_draft("")) == (waits, True)
        # The system may clear its folder for such things while the app is open.
        Path(waits).rmdir()
        assert bridge.chat_folder(None, bridge.ready.waiting_draft("")) == (waits, True) and Path(waits).is_dir()
    finally:
        bridge.ready.draft = None
        bridge.processes.clear()
        bridge.close()


def test_the_engine_that_waits_is_in_the_folder_of_the_console(tmp_path, monkeypatch):
    app, bridge, _session = bridge_with_chat(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "temp"))
    bridge.settings.values["default_project"] = ""
    try:
        ahead = bridge.next_folder()
        assert str(bridge.terminal_host.folder("new:")) == ahead
        made = []
        monkeypatch.setattr(bridge, "make_process", lambda session, options: made.append(session) or type("Process", (), {"event": type("Signal", (), {"connect": lambda self, to: None})()})())
        assert bridge.ready.warm_draft({}) and made[0]["project"] == ahead and made[0]["temporary"]
        assert bridge.chat_folder(None, bridge.ready.waiting_draft("")) == (ahead, True)
        bridge.ready.draft = None
    finally:
        bridge.close()


def test_the_console_switched_off_answers_the_agent(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"terminal_enabled": False})
    process = FakeProcess()
    bridge.processes[session["id"]] = process
    bridge.receive(session["id"], {"type": "terminal_run", "payload": {"id": "q", "command": "dir"}})
    assert "switched off" in process.written[-1]["value"]["error"]
    assert bridge.terminal_host.unseen(session["id"]) == ""


# -- Statistics --------------------------------------------------------------------------------------------
def test_statistics_count_turns_by_day_and_model():
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    day = lambda back: (now - timedelta(days=back)).isoformat()  # noqa: E731
    sessions = [
        {"id": "a", "title": "Parser", "stats": {"model": "coder"}, "messages": [
            {"role": "user", "text": "x", "at": day(0)},
            {"id": "a1", "role": "assistant", "at": day(0), "elapsed": 120.0, "model": "coder",
             "usage": {"read": 40000, "written": 900, "calls": 3,
                       "cache": {"cached": 30000, "fresh": 10000, "lost": 5000,
                                 "rows": [{"cached": 30000, "fresh": 2000}, {"cached": 38000, "fresh": 1500}]}}},
            {"id": "a2", "role": "assistant", "at": day(2), "elapsed": 30.0, "usage": {"read": 10000, "written": 100}},
            {"id": "old", "role": "assistant", "at": day(60), "elapsed": 999.0, "usage": {"read": 1, "written": 1}},
        ]},
        {"id": "b", "title": "", "stats": {"model": "big"}, "messages": [
            {"id": "b1", "role": "assistant", "at": day(1), "elapsed": 300.0},
            {"id": "b2", "role": "assistant", "at": "not a date", "elapsed": 5.0},
        ]},
    ]
    result = stats.compute(sessions, days=7, today=now)
    total = result["total"]
    assert total["turns"] == 3 and total["chats"] == 2 and total["read"] == 50000 and total["written"] == 1000
    assert total["seconds"] == 450.0 and total["calls"] == 3 and total["lost"] == 5000
    assert (total["cached"], total["fresh"]) == (68000, 3500)  # each call of the turn, not just the first
    assert len(result["by_day"]) == 7 and result["by_day"][-1]["turns"] == 1
    models = {row["model"]: row for row in result["by_model"]}
    assert models["coder"]["turns"] == 2 and models["big"]["seconds"] == 300.0
    assert models["coder"]["speed"] == round(1000 / 150, 1)
    assert result["longest"][0]["message"] == "b1" and result["chats"][0]["id"] == "a"
    # A bar picked: the cards count that day alone, the bars still show the whole period.
    picked = stats.compute(sessions, days=7, today=now, day=(now - timedelta(days=1)).date().isoformat())
    assert picked["day"] == "2026-11-25" and picked["total"]["turns"] == 1 and picked["total"]["chats"] == 1
    assert [row["model"] for row in picked["by_model"]] == ["big"] and picked["chats"][0]["id"] == "b"
    assert [row["turns"] for row in picked["by_day"]] == [row["turns"] for row in result["by_day"]]
    assert stats.compute(sessions, days=7, today=now, day="1999-01-01")["day"] is None


def test_the_bridge_gives_statistics_unless_switched_off(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    bridge.request(json.dumps({"id": "s", "method": "chat_stats", "args": {"days": 30}}))
    assert responses[-1]["error"] is None and responses[-1]["result"]["days"] == 30
    bridge.settings.save({"stats_page": False})
    bridge.request(json.dumps({"id": "s2", "method": "chat_stats", "args": {}}))
    assert "switched off" in responses[-1]["error"]


# -- Voice input ---------------------------------------------------------------------------------------------
class Recognizer(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append((self.path, self.headers.get("Content-Type", ""), body))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"text": "  привет   мир \n"}).encode())


@pytest.fixture
def recognizer():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Recognizer)
    server.seen = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_voice_goes_to_the_named_server_only(recognizer):
    wav = b"RIFF" + b"\x00" * 40 + b"\x01\x02" * 8000
    audio = base64.b64encode(wav).decode()
    url = f"http://127.0.0.1:{recognizer.server_port}/inference"
    values = {"voice_enabled": True, "voice_url": url, "voice_api": "whispercpp", "voice_language": "ru"}
    assert voice.transcribe(values, audio) == {"text": "привет мир"}
    path, kind, body = recognizer.seen[-1]
    assert path == "/inference" and kind.startswith("multipart/form-data")
    assert b'name="language"' in body and b"ru" in body and b'filename="speech.wav"' in body and wav[:40] in body
    openai = {**values, "voice_api": "openai", "voice_url": url.replace("/inference", "/v1/audio/transcriptions"),
              "voice_model": "small", "voice_language": "auto"}
    voice.transcribe(openai, audio)
    path, _kind, body = recognizer.seen[-1]
    assert path == "/v1/audio/transcriptions" and b'name="model"' in body and b"small" in body and b'name="language"' not in body
    with pytest.raises(ValueError, match="switched off"):
        voice.transcribe({**values, "voice_enabled": False}, audio)
    with pytest.raises(ValueError, match="address"):
        voice.transcribe({**values, "voice_url": ""}, audio)
    with pytest.raises(ValueError, match="could not be read"):
        voice.transcribe(values, "not base64 !!")


# -- Settings -------------------------------------------------------------------------------------------------
def test_this_rounds_settings_are_checked(tmp_path):
    settings = Settings(tmp_path)
    saved = settings.save({"tab_order": ["terminal", "changes", "terminal", "", 5], "voice_language": "ru-RU; drop",
                           "terminal_timeout": "120", "slot_save_min_tokens": 0})
    assert saved["tab_order"] == ["terminal", "changes", "5"] and saved["voice_language"] == "ru-RUdrop"
    assert saved["terminal_timeout"] == 120 and saved["slot_save_min_tokens"] == 0
    for bad in ({"voice_url": "ftp://host/x"}, {"voice_api": "cloud"}, {"terminal_shell": "cmd"},
                {"terminal_timeout": 1}, {"terminal_tab_side": "top"}):
        with pytest.raises(ValueError):
            settings.save(bad)
    defaults = Settings(tmp_path / "fresh").values
    assert defaults["planning_shared_prefix"] and not defaults["mode_in_system_prompt"] and defaults["stable_tool_list"]
    assert not defaults["slot_save"] and defaults["terminal_enabled"] and not defaults["voice_enabled"]


# -- The agent's console tools through a real engine ------------------------------------------------------------
@ENGINE
def test_the_agent_runs_and_reads_the_console_through_the_app(tmp_path, api):
    api.tool_rounds = 2
    api.tool_override = (lambda results: ("terminal_run", {"command": "Write-Output hi"}) if results == 0
                         else ("terminal_read", {"lines": 20}), None)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Run it in my console", planning=False,
                    terminal="PS C:\\work> git status\nOn branch main\n[exit 0]")
        first = client.until("terminal_run")["payload"]
        assert first["command"] == "Write-Output hi"
        client.send(type="answer", id=first["id"], value={"text": "PS C:\\work> Write-Output hi\nhi\n[exit 0]", "exit": 0,
                                                           "cwd": "C:\\work", "timed_out": False})
        second = client.until("terminal_read")["payload"]
        client.send(type="answer", id=second["id"], value={"text": "everything so far", "cwd": "C:\\work", "running": False})
        client.until("turn_finished")
        results = {event["payload"]["name"]: str(event["payload"].get("content")) for event in client.seen
                   if event["type"] == "tool_result"}
        assert "hi" in results["terminal_run"] and "Current folder: C:\\work" in results["terminal_run"]
        assert "everything so far" in results["terminal_read"]
        sent = json.dumps(api.requests[0]["messages"], ensure_ascii=False)
        assert "<terminal_activity>" in sent and "git status" in sent
        tools = [tool["function"]["name"] for tool in api.requests[0].get("tools") or []]
        assert "terminal_run" in tools and "terminal_read" in tools
    finally:
        client.close()


@ENGINE
def test_without_console_tools_the_agent_has_none(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"terminal_agent": False})
    try:
        client.send(type="send", text="Hello", planning=False)
        client.until("turn_finished")
        tools = [tool["function"]["name"] for tool in api.requests[-1].get("tools") or []]
        assert "terminal_run" not in tools and "terminal_read" not in tools
    finally:
        client.close()
