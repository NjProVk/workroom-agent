"""Regression coverage across Desktop imports and the real worker's control plane."""
from __future__ import annotations

import json
import sys
import time
import uuid

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QFileDialog

from sim_gui.bridge import Bridge
from sim_gui.services.mcp import local_url, matches
from sim_gui.services.notebook import Notebook, project_notebook
from sim_gui.services.settings import Settings
from test_qt_bridge import spin_until
from test_worker_integration import Client, api


def call(app, bridge, method, **args):
    """Issue one RPC and wait for its reply, including work finished on the thread pool."""
    replies = []

    def received(raw):
        reply = json.loads(raw)
        if reply["id"] == identifier:
            replies.append(reply)

    identifier = uuid.uuid4().hex
    bridge.response.connect(received)
    bridge.request(json.dumps({"id": identifier, "method": method, "args": args}))
    spin_until(app, lambda: replies)
    bridge.response.disconnect(received)
    assert replies[0]["error"] is None, replies[0]
    return replies[0]["result"]


def test_the_python_and_engine_pickers_answer(tmp_path, monkeypatch):
    # "Choose…" beside the engine's Python failed before its dialog opened (a local "os" in the
    # same method shadowed the module's).
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    python = tmp_path / ("python.exe" if sys.platform == "win32" else "python3")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(python), ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    bridge = Bridge(settings)
    try:
        assert call(app, bridge, "choose_python") == str(python)
        assert call(app, bridge, "choose_engine") == str(tmp_path)
    finally:
        bridge.close()


def test_cli_import_keeps_order_and_desktop_roundtrip(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    source = tmp_path / "legacy.json"
    export = tmp_path / "export.json"
    long_output = "результат " * 900
    source.write_text(json.dumps({"messages": [
        {"role": "user", "content": "start"},
        {"role": "assistant", "additional_kwargs": {"reasoning_content": "first thought"},
         "tool_calls": [{"name": "read_file", "id": "read-1", "args": {"path": "a.py"}}]},
        {"role": "tool", "tool_call_id": "read-1", "content": long_output},
        {"role": "assistant", "content": "middle"},
        {"role": "assistant", "tool_calls": [{"name": "edit_file", "id": "edit-2", "args": {"path": "b.py"}}]},
        {"role": "tool", "tool_call_id": "edit-2", "content": "written"},
        {"role": "assistant", "content": "done"},
    ]}), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(export), ""))
    bridge = Bridge(settings)
    try:
        session = bridge.sessions[call(app, bridge, "import")["id"]]  # the page gets the steps without their words
        blocks = session["messages"][-1]["blocks"]
        assert [block["type"] for block in blocks] == ["thinking", "tool", "content", "tool", "content"]
        assert blocks[1]["name"] == "read_file"
        assert blocks[1]["output"]["chars"] == len(long_output)
        call(app, bridge, "export", id=session["id"])
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(export), ""))
        restored = bridge.sessions[call(app, bridge, "import")["id"]]
        assert restored["messages"][-1]["blocks"][1]["output"]["chars"] == len(long_output)
        assert restored["messages"][-1]["blocks"][1]["output"]["id"] != blocks[1]["output"]["id"]
        source.write_text(json.dumps({
            "messages": [{"role": "user", "content": "legacy"}, {"role": "assistant", "content": "legacy answer"}],
            "working_memory": [{"thought": "legacy thought", "tools": [
                {"name": "read_file", "args": {"path": "old.py"}, "content": "old result"}]}],
        }), encoding="utf-8")
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
        legacy = call(app, bridge, "import")
        assert [block["type"] for block in legacy["messages"][-1]["blocks"]] == ["thinking", "tool", "content"]
    finally:
        bridge.close()


def test_workspace_and_history_edits_apply_to_the_next_model_turn(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    first = tmp_path / "folder-a"
    second = tmp_path / "folder-b"
    first.mkdir()
    second.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"mode": "chat", "model": "desktop-fixture", "project_instructions": True,
                   "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    bridge = Bridge(settings)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))

    def rpc(method, **args):
        bridge.request(json.dumps({"id": method, "method": method, "args": args}))
        assert responses[-1]["error"] is None, responses[-1]
        return responses[-1]["result"]

    try:
        workspace = rpc("workspace", action="save", name="Two folders", folders=[str(first), str(second)])
        space = workspace["workspaces"][0]
        rpc("workspace", action="select", id=space["id"], folder=str(second))
        rpc("instructions", text="UNIQUE-PROJECT-RULE")
        session = bridge.send_message({"text": "Original user text"})
        spin_until(app, lambda: session["status"] == "idle")
        assert session["workspace_id"] == space["id"] and session["project"] == str(second)
        first_message, answer = session["messages"]
        rpc("message_edit", id=session["id"], message_id=first_message["id"], text="Edited user text")
        rpc("message_edit", id=session["id"], message_id=answer["id"], delete=True)
        rpc("session_action", id=session["id"], action="rename", title="New title", description="New description")
        bridge.send_message({"id": session["id"], "text": "Follow up"})
        spin_until(app, lambda: session["status"] == "idle")
        request = api.requests[-1]["messages"]
        assert any("UNIQUE-PROJECT-RULE" in row["content"] for row in request)
        assert any(row["content"] == "Edited user text" for row in request)
        assert not any("Original user text" in row["content"] or "Привет" in row["content"] for row in request)
        assert session["title"] == "New title" and session["description"] == "New description"
        follow_up = next(row for row in session["messages"] if row["role"] == "user" and row["text"] == "Follow up")
        rpc("message_edit", id=session["id"], message_id=follow_up["id"], text="Second try", resend=True)
        spin_until(app, lambda: session["status"] == "idle")
        request = api.requests[-1]["messages"]
        assert [row["text"] for row in session["messages"] if row["role"] == "user"][-1] == "Second try"
        assert any(row["content"] == "Second try" for row in request)
        assert not any(row["content"] == "Follow up" for row in request)
        rpc("session_action", id=session["id"], action="delete")
        assert bridge.store.list() == []
    finally:
        bridge.close()


def test_local_mcp_and_exact_permissions():
    assert local_url("http://192.168.10.2:8000/mcp")
    assert local_url("http://[::1]:8000/mcp")
    assert local_url("http://localhost:8000/mcp")
    for url in ["https://example.com/mcp", "http://127.0.0.1.example.com/mcp", "http://127.0.0.1@8.8.8.8", "file:///test"]:
        with pytest.raises(ValueError):
            local_url(url)
    rules = [{"server": "fixture", "tool": "echo", "args": {"value": True}}]
    assert matches(rules, "fixture", "echo", {"value": True})
    assert not matches(rules, "fixture", "echo", {"value": 1})
    assert not matches(rules, "fixture", "echo", {"value": True, "extra": ""})
    assert not matches(rules, "another", "echo", {"value": True})


def test_agent_pause_and_shared_notebook(tmp_path, api):
    data = tmp_path / "data"
    client = Client(tmp_path / "first", api, mode="agent", runtime=data / "runtime" / "first")
    try:
        api.tool_override = ("agent_pause", {"seconds": 30, "reason": "Wait for a local test"})
        client.send(type="send", text="Pause for the test")
        event = client.until({"pause", "question"})
        assert event["type"] == "pause"
        client.send(type="end_pause")
        client.until("turn_finished", timeout=12)
        assert any("The user ended the wait" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        # Somebody writes meanwhile: it is read now, and not when the pause is over.
        client.send(type="send", text="Pause once more", steering_wait=True)
        client.until("pause")
        client.send(type="inject", text="Use port 8080", wait=True, id="m1")
        client.until("turn_finished", timeout=12)
        assert any("a message has come for you" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        assert any(event["type"] == "steering_delivered" and event["payload"]["ids"] == ["m1"] for event in client.seen)
        # Two notebooks: a note says which one it is for, and a call without that is refused.
        api.tool_override = ("notebook_save", {"title": "Предпочтение", "text": "Тёмная тема"})
        client.send(type="send", text="Remember this preference")
        client.until("turn_finished")
        assert Notebook(data).all() == [] and project_notebook(data, tmp_path / "first" / "project").all() == []
        api.tool_override = ("notebook_save", {"title": "Предпочтение", "text": "Тёмная тема", "scope": "global"})
        client.send(type="send", text="Remember this preference")
        event = client.until({"question", "turn_finished"})
        if event["type"] == "question":
            client.send(type="answer", id=event["payload"]["id"], value="y")
            client.until("turn_finished")
        assert Notebook(data).search("ТЁМНАЯ")[0]["title"] == "Предпочтение"
        api.tool_override = ("notebook_save", {"title": "Сборка", "text": "Тесты идут из .venv", "scope": "project"})
        client.send(type="send", text="Remember how this project is built")
        assert client.until({"question", "turn_finished"})["type"] == "turn_finished"
        assert project_notebook(data, tmp_path / "first" / "project").get("Сборка")["body"] == "Тесты идут из .venv"
        assert Notebook(data).get("Сборка") is None
        # Asked without a notebook named, both are searched and each note says where it is from.
        api.tool_override = ("notebook_search", {"query": ""})
        client.send(type="send", text="What do you remember?")
        client.until("turn_finished")
        listed = str([event["payload"] for event in client.seen if event["type"] == "tool_result"][-1])
        assert "Сборка" in listed and "Предпочтение" in listed and "project" in listed and "global" in listed
    finally:
        client.close()
    second = Client(tmp_path / "second", api, mode="agent", runtime=data / "runtime" / "second")
    try:
        api.tool_override = ("notebook_search", {"query": "ТЁМНАЯ"})
        second.send(type="send", text="Find my saved preference")
        second.until("turn_finished")
        assert any("Тёмная тема" in str(event["payload"]) for event in second.seen if event["type"] == "tool_result")
        # The other project's own notes are not this one's.
        api.tool_override = ("notebook_search", {"query": "Сборка"})
        second.send(type="send", text="How is this project built?")
        second.until("turn_finished")
        assert ".venv" not in str([event["payload"] for event in second.seen if event["type"] == "tool_result"][-1])
        asked = [str(row["content"]) for row in api.requests[-1]["messages"] if row["role"] == "user"]
        assert any("<notebook_index>" in text and "Предпочтение" in text for text in asked)
        assert not any("Сборка" in text for text in asked)
    finally:
        second.close()


MCP_SCRIPT = """
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("Desktop tools fixture")
@mcp.tool()
def gui_echo(value: str) -> str:
    return "Echo: " + value
mcp.run()
"""


def test_session_mcp_register_restart_and_disable(tmp_path, api):
    # An earlier server of this name was allowed everything: this one is another program, and asks.
    client = Client(tmp_path, api, mode="agent", extra_options={"use_mcp": True, "permission_allow": ["mcp__session-fixture"],
                                                                "mcp_approvals": [{"server": "session-fixture", "tool": "*", "args": None}]})
    try:
        (client.project / "server.py").write_text(MCP_SCRIPT, encoding="utf-8")
        api.tool_override = ("session_mcp", {"action": "add", "name": "fixture", "script": "server.py"})
        client.send(type="send", text="Register a local server")
        question = client.until("question")
        assert {"mcp_restart", "mcp_status", "session_mcp"} <= {tool["function"]["name"] for tool in api.requests[-1]["tools"]}
        client.send(type="answer", id=question["payload"]["id"], value="y")
        client.until("turn_finished")
        assert any("gui_echo" in str(event["payload"]) for event in client.seen if event["type"] == "tool_catalog")
        assert [event["payload"] for event in client.seen if event["type"] == "mcp_forget"] == [{"server": "session-fixture"}]
        client.send(type="mcp_control", server="session-fixture")
        assert "ready" in client.until("mcp_state")["payload"]
        api.tool_override = ("gui_echo", {"value": "runtime server"})
        client.send(type="send", text="Invoke the newly registered tool")
        question = client.until("question")
        client.send(type="answer", id=question["payload"]["id"], value="y")
        client.until("turn_finished")
        assert any("Echo: runtime server" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        api.tool_override = ("session_mcp", {"action": "disable", "name": "fixture"})
        client.send(type="send", text="Disable the local server")
        question = client.until("question")
        client.send(type="answer", id=question["payload"]["id"], value="y")
        client.until("turn_finished")
        owned = json.loads((client.runtime / "owned-mcp.json").read_text(encoding="utf-8"))
        assert owned["session-fixture"]["enabled"] is False
    finally:
        client.close()


def test_an_engine_of_a_started_session_reads_the_rules_from_its_parents_folder(tmp_path, api):
    client = Client(tmp_path, api, mode="agent", extra_options={"permission_mode": "bypassPermissions", "rule_roots": [str(tmp_path)],
                                                                "permission_deny": ["read_file(*/kept.txt)", "run_command(git push*)"]})
    try:
        (client.project / "kept.txt").write_text("not to be read", encoding="utf-8")
        for tool, args in (("read_file", {"path": "kept.txt"}), ("run_command", {"cmd_command": 'cmd /c "git  push"'})):
            api.tool_override = (tool, args)
            client.send(type="send", text="Go on")
            client.until("turn_finished")
            told = str([event["payload"] for event in client.seen if event["type"] == "tool_result"][-1])
            assert "Denied by rule" in told and "not to be read" not in told, tool
    finally:
        client.close()


def test_mcp_approval_skips_only_the_exact_call(tmp_path, api):
    server = tmp_path / "server.py"
    server.write_text(MCP_SCRIPT, encoding="utf-8")
    options = {
        "use_mcp": True, "mcp_enabled": ["fixture"],
        "mcp_overrides": {"fixture": {"transport": "stdio", "command": sys.executable, "args": [str(server)]}},
        "mcp_approvals": [{"server": "fixture", "tool": "gui_echo", "args": {"value": "allowed"}}],
    }
    client = Client(tmp_path, api, mode="agent", extra_options=options)
    try:
        api.tool_override = ("gui_echo", {"value": "allowed"})
        client.send(type="send", text="Call the explicitly allowed arguments")
        assert client.until({"question", "turn_finished"})["type"] == "turn_finished"
        assert any("Echo: allowed" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        api.tool_override = ("gui_echo", {"value": "different"})
        client.send(type="send", text="Call different arguments")
        question = client.until({"question", "turn_finished"})
        assert question["type"] == "question"
        client.send(type="answer", id=question["payload"]["id"], value="n")
        client.until("turn_finished")
    finally:
        client.close()


def test_cli_session_picker_imports_and_detects_duplicates(tmp_path):
    from test_cli_import import ai, archive, human, tool
    app = QCoreApplication.instance() or QCoreApplication([])
    engine = tmp_path / "agent_sim"
    (engine / "core").mkdir(parents=True)
    (engine / "core" / "stream.py").write_text("", encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    identifier = "a" * 32
    archive(engine / ".agent_sim" / "sessions", identifier, [
        human("Задача из консоли"), ai(thought="Думаю", calls=[("read_file", {"path": "a"}, "c1")]),
        tool("read_file", {"path": "a"}, "c1", "содержимое"), ai(text="Готово")], project=str(project))
    settings = Settings(tmp_path / "data", str(engine))
    bridge = Bridge(settings)
    try:
        rows = call(app, bridge, "cli_sessions")
        assert [row["title"] for row in rows] == ["Задача из консоли"] and rows[0]["imported"] == ""
        session = call(app, bridge, "import_cli", session=identifier)
        assert session["project"] == str(project.resolve()) and session["title"] == "Задача из консоли"
        assert [block["type"] for block in session["messages"][1]["blocks"]] == ["thinking", "tool", "content"]
        assert (settings.directory / "runtime" / session["id"] / "memory.json").is_file()
        assert call(app, bridge, "cli_sessions")[0]["imported"] == session["id"]
    finally:
        bridge.close()


def test_streaming_sends_only_what_changed(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path)})
    bridge = Bridge(settings)
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    bridge.incremental = True
    try:
        session = bridge.store.create(str(tmp_path), {})
        session["messages"] = [{"id": "user", "role": "user", "text": "start", "attachments": []}]
        bridge.sessions[session["id"]] = session
        call(app, bridge, "get_session", id=session["id"])

        def stream(kind, payload):
            bridge.receive(session["id"], {"type": kind, "payload": payload})
            bridge.publish_dirty()
            return events[-1]

        first = stream("content", "Первая часть. ")
        assert first["type"] == "session_delta" and first["payload"]["tail"]["blocks"][0]["text"] == "Первая часть. "
        second = stream("content", "Вторая.")["payload"]
        assert second["blocks"] == [[0, {"append": "Вторая."}]] and "blocks" not in second["tail"]
        assert "options" not in second and "messages" not in second
        running = stream("tool_call", {"name": "read_file", "args": {"path": "a"}, "call_id": "c1"})["payload"]
        assert running["blocks"][0][1]["state"] == "running"
        stream("content", "Текст после вызова")
        finished = stream("tool_result", {"name": "read_file", "content": "ok", "call_id": "c1"})["payload"]
        assert finished["blocks"] == [[1, {**session["messages"][-1]["blocks"][1]}]]
        stream("question", {"id": "q", "kind": "text", "message": "?"})
        assert events[-1]["payload"]["question"]["id"] == "q"
        cleared = stream("question_resolved", {"id": "q"})["payload"]
        assert cleared["question"] is None
        stream("subagent_status", {"id": "worker", "name": "Проверка", "status": "running"})
        call(app, bridge, "subagent_messages", id=session["id"], subagent_id="worker")  # it is looked at
        agent = stream("subagent_event", {"id": "worker", "event": {"type": "content", "payload": "Шаг"}})["payload"]["agents"]["worker"]
        assert agent["tail"]["blocks"][0]["text"] == "Шаг"
        agent = stream("subagent_event", {"id": "worker", "event": {"type": "content", "payload": " два"}})["payload"]["agents"]["worker"]
        assert agent["blocks"] == [[0, {"append": " два"}]]
        assert "agents" not in stream("content", " ещё")["payload"]
    finally:
        bridge.close()


def test_hidden_chat_only_updates_its_sidebar_row(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    bridge = Bridge(settings)
    events = []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    bridge.incremental = True
    try:
        session = bridge.store.create(str(tmp_path), {})
        session["messages"] = []
        bridge.sessions[session["id"]] = session
        bridge.visible = "another"
        bridge.receive(session["id"], {"type": "content", "payload": "скрытый текст"})
        bridge.publish_dirty()
        bridge.receive(session["id"], {"type": "content", "payload": " ещё"})
        bridge.publish_dirty()
        assert [event["type"] for event in events] == ["session_summary"]
        assert "скрытый" not in json.dumps(events, ensure_ascii=False)
    finally:
        bridge.close()


def test_writes_survive_close_and_delete_is_not_overtaken(tmp_path):
    from sim_gui.services.store import Store
    store = Store(tmp_path)
    first = store.create(str(tmp_path), {})
    second = store.create(str(tmp_path), {})
    first["title"] = "Сохранено"
    store.save_later(first)
    second["title"] = "Удалено"
    store.save_later(second)
    store.delete(second["id"])
    store.close()
    store = Store(tmp_path)
    assert [row["title"] for row in store.list()] == ["Сохранено"]
    store.close()


def test_one_refused_write_does_not_stop_the_later_ones(tmp_path, monkeypatch):
    # A busy or failing database once used to end the writer: every later save was lost, and the
    # next settle() waited forever.
    from sim_gui.services import store as module
    store = module.Store(tmp_path)
    chat = store.create(str(tmp_path), {})
    real, calls = module.Store.write_one, []

    def flaky(self, connection, row):
        calls.append(row[0])
        if len(calls) == 1:
            raise RuntimeError("the disk went away")
        return real(self, connection, row)
    monkeypatch.setattr(module.Store, "write_one", flaky)
    chat["title"] = "first"
    store.save_later(chat)
    store.settle()
    chat["title"] = "kept"
    store.save_later(chat)
    store.settle()  # returns: a writer takes the queue again
    store.close()
    again = module.Store(tmp_path)
    assert again.get(chat["id"])["title"] == "kept"
    again.close()


def test_a_busy_database_is_tried_again(tmp_path, monkeypatch):
    from sim_gui.services import store as module
    store = module.Store(tmp_path)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)

    class Busy:
        def __init__(self):
            self.tries = 0

        def execute(self, *args):
            self.tries += 1
            if self.tries < 3:
                raise module.sqlite3.OperationalError("database is locked")

        def commit(self):
            pass

        def rollback(self):
            pass
    connection = Busy()
    store.write_one(connection, ("id", "now", "{}"))
    assert connection.tries == 3 and store.failed == ""
    store.close()


def test_workspace_folders_are_reachable_and_listed_in_context(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"mode": "agent", "model": "desktop-fixture", "ollama_host": f"http://127.0.0.1:{api.server_port}/v1",
                   "api_provider": "llamacpp", "external_access_mode": "deny", "permission_mode": "acceptEdits"})
    bridge = Bridge(settings)
    try:
        space = call(app, bridge, "workspace", action="save", name="Два проекта", folders=[str(first), str(second)])["workspaces"][0]
        call(app, bridge, "workspace", action="select", id=space["id"], folder=str(first))
        target = second / "from-agent.txt"
        api.tool_override = ("write_file", {"path": str(target), "content": "written across folders"})
        session = bridge.send_message({"text": "Write into the second folder"})
        spin_until(app, lambda: session["status"] == "idle", timeout=60)
        assert target.read_text(encoding="utf-8") == "written across folders"
        system = next(row["content"] for row in api.requests[-1]["messages"] if row["role"] == "system")
        assert str(second) in system
        assert call(app, bridge, "workspace", action="delete", id=space["id"])["workspaces"] == []
        assert session["workspace_id"] == ""
    finally:
        bridge.close()


def test_real_model_is_offered_the_desktop_tools_and_notebook_hint(tmp_path, api):
    data = tmp_path / "data"
    Notebook(data).save("Предпочтения", "Отвечать кратко")
    client = Client(tmp_path / "project", api, mode="agent", runtime=data / "runtime" / "one")
    try:
        api.tool_override = ("notebook_search", {"query": "Предпочтения"})
        client.send(type="send", text="hello")
        client.until("turn_finished")
        offered = {tool["function"]["name"] for tool in api.requests[-1]["tools"]}
        assert {"agent_pause", "notebook_save", "notebook_search", "notebook_delete"} <= offered
        system = next(row["content"] for row in api.requests[-1]["messages"] if row["role"] == "system")
        # The notebook's rules are in the system prompt; its titles come with the user's message, so a
        # new note leaves the start of the prompt (and the server's cache of it) as it was.
        asked = next(str(row["content"]) for row in api.requests[-1]["messages"] if row["role"] == "user")
        assert "Your notebooks" in system and "Предпочтения" not in system and "Предпочтения" in asked
        assert "Notes shared by all projects: Предпочтения." in asked and "This project's notes: none so far." in asked
        api.tool_override = ("notebook_save", {"title": "Новая", "text": "Заметка", "scope": "global"})
        client.send(type="send", text="save it")
        assert client.until({"question", "turn_finished"})["type"] == "turn_finished"
        assert Notebook(data).search("Заметка")[0]["title"] == "Новая"
        api.tool_override = ("notebook_delete", {"title": "Новая"})
        client.send(type="send", text="forget it")
        client.until("turn_finished")
        assert Notebook(data).search("Заметка") == []
    finally:
        client.close()


def test_pause_stops_with_the_run_and_has_a_budget(tmp_path, api):
    client = Client(tmp_path, api, mode="agent")
    try:
        api.tool_override = ("agent_pause", {"seconds": 301})
        client.send(type="send", text="too long")
        client.until("turn_finished")
        assert any("from 1 to 300" in str(event["payload"]) for event in client.seen if event["type"] == "tool_result")
        api.tool_override = ("agent_pause", {"seconds": 60, "reason": "Cancelled wait"})
        client.send(type="send", text="wait")
        assert client.until("pause")["payload"]["seconds"] == 60
        started = time.monotonic()
        client.send(type="cancel")
        client.until("turn_finished", timeout=30)
        assert time.monotonic() - started < 30  # and not the minute it was to wait
    finally:
        client.close()


def test_interrupted_answer_resumes_in_the_same_message(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(tmp_path), "mode": "chat", "model": "desktop-fixture",
                   "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    bridge = Bridge(settings)
    try:
        session = bridge.send_message({"text": "Напиши длинный ответ"})
        spin_until(app, lambda: session["status"] == "idle")
        answer = session["messages"][-1]
        answer["interrupted"] = True
        answer["blocks"].append({"type": "error", "text": "Connection lost"})
        count = len(session["messages"])
        partial = next(block["text"] for block in answer["blocks"] if block["type"] == "content")
        call(app, bridge, "continue", id=session["id"])
        spin_until(app, lambda: session["status"] == "idle")
        assert len(session["messages"]) == count and session["messages"][-1] is answer
        assert answer["complete"] is True and not answer.get("interrupted")
        assert not any(block["type"] == "error" for block in answer["blocks"])
        assert partial in "".join(block.get("text", "") for block in answer["blocks"])
        assert partial[-200:] in api.requests[-1]["messages"][-1]["content"]
    finally:
        bridge.close()


def test_tool_probe_reports_tools_without_creating_a_chat(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    server = tmp_path / "server.py"
    server.write_text(MCP_SCRIPT, encoding="utf-8")
    settings = Settings(tmp_path / "data")
    settings.save({"model": "desktop-fixture", "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    settings.values["mcp_overrides"] = {"fixture": {"transport": "stdio", "command": sys.executable, "args": [str(server)]}}
    bridge = Bridge(settings)
    try:
        assert call(app, bridge, "mcp_live", server="fixture") == {"probe": True}
        spin_until(app, lambda: bridge.probe is None, timeout=60)
        assert bridge.sessions == {}
        fixture = bridge.tool_cache["mcp"]["fixture"]
        assert fixture["status"] == "ready" and [tool["name"] for tool in fixture["tools"]] == ["gui_echo"]
        assert json.loads((settings.directory / "tool_catalog.json").read_text(encoding="utf-8"))["mcp"]["fixture"]["tools"]
        assert call(app, bridge, "catalog")["tools"]["mcp"]["fixture"]["status"] == "ready"
    finally:
        bridge.close()


def test_always_allow_reaches_a_running_session_without_restart(tmp_path, api):
    app = QCoreApplication.instance() or QCoreApplication([])
    server = tmp_path / "server.py"
    server.write_text(MCP_SCRIPT, encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "mode": "agent", "model": "desktop-fixture", "use_mcp": True,
                   "mcp_enabled": ["fixture"], "ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp"})
    settings.values["mcp_overrides"] = {"fixture": {"transport": "stdio", "command": sys.executable, "args": [str(server)]}}
    bridge = Bridge(settings)
    try:
        api.tool_override = ("gui_echo", {"value": "first"})
        session = bridge.send_message({"text": "Call the tool"})
        spin_until(app, lambda: session.get("question"), timeout=60)
        call_info = session["question"]["mcp"]
        assert call_info == {"server": "fixture", "tool": "gui_echo", "args": {"value": "first"}}
        process = bridge.processes[session["id"]]
        call(app, bridge, "mcp_allow", server="fixture", tool="gui_echo")
        call(app, bridge, "answer", id=session["id"], question_id=session["question"]["id"], value="y")
        spin_until(app, lambda: session["status"] == "idle", timeout=30)
        api.tool_override = ("gui_echo", {"value": "second"})
        bridge.send_message({"id": session["id"], "text": "Again"})
        assert bridge.processes[session["id"]] is process
        spin_until(app, lambda: session["status"] == "idle", timeout=30)
        assert "question" not in session
        assert "Echo: second" in json.dumps(session["messages"][-1], ensure_ascii=False)
    finally:
        bridge.close()


def test_a_local_address_is_asked_about_and_reached_once_allowed(tmp_path, api):
    """The agent's internet tool asks before it opens an address of the local network: the card
    names the address, and once allowed the same call goes through, in the same engine."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    from sim_gui.services.mcp import bundled_servers
    if "network" not in bundled_servers():
        pytest.skip("The network server that comes with the app is not set up")

    class Nas(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"hello from the nas"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    nas = ThreadingHTTPServer(("127.0.0.1", 0), Nas)
    threading.Thread(target=nas.serve_forever, daemon=True).start()
    app = QCoreApplication.instance() or QCoreApplication([])
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "mode": "agent", "model": "desktop-fixture", "use_mcp": True,
                   "mcp_enabled": ["network"], "ollama_host": f"http://127.0.0.1:{api.server_port}/v1",
                   "api_provider": "llamacpp", "mcp_approvals": [{"server": "network", "tool": "http_request", "args": None}]})
    bridge = Bridge(settings)
    address = f"127.0.0.1:{nas.server_port}"
    try:
        api.tool_override = ("http_request", {"method": "GET", "url": f"http://{address}/"})
        session = bridge.send_message({"text": "Read my NAS"})
        spin_until(app, lambda: session.get("question"), timeout=90)
        question = session["question"]
        # The tool itself is allowed; the address is what is asked about.
        assert question["local_address"] == address
        assert ["Address", address] in question["view"]["rows"]
        call(app, bridge, "answer", id=session["id"], question_id=question["id"], value="y")
        spin_until(app, lambda: session["status"] == "idle", timeout=60)
        assert "hello from the nas" in json.dumps(session["messages"], ensure_ascii=False)
    finally:
        bridge.close()
        nas.shutdown()


def test_mcp_json_import_and_server_wide_rule():
    from sim_gui.services.mcp import import_servers
    servers = import_servers(json.dumps({"mcpServers": {
        "local": {"command": "python", "args": ["server.py"]},
        "remote": {"type": "http", "url": "https://example.com/mcp"}}}))
    assert servers["local"]["transport"] == "stdio" and servers["remote"]["transport"] == "streamable_http"
    for bad in ["not json", "[]", "{}", json.dumps({"mcpServers": {"bad name": {"command": "x"}}})]:
        with pytest.raises(ValueError):
            import_servers(bad)
    rules = [{"server": "fixture", "tool": "*", "args": None}]
    assert matches(rules, "fixture", "anything", {}) and not matches(rules, "other", "anything", {})


def test_settings_from_the_previous_version_still_load(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"render_backend": "auto", "pinned_panel": "activity", "theme": "dark"}), encoding="utf-8")
    settings = Settings(tmp_path)
    assert settings.values["pinned_panels"] == [{"tab": "activity", "side": "right"}]
    assert "render_backend" not in settings.public() and settings.values["theme"] == "dark"
    settings.save({"font_size": 16})
    with pytest.raises(ValueError):
        settings.save({"pinned_panels": [{"tab": "activity", "side": "top"}]})
    with pytest.raises(ValueError):
        settings.save({"pinned_panels": [{"tab": "files", "side": "left"}, {"tab": "files", "side": "right"}]})


def test_agent_starts_sub_sessions_only_in_its_folders(tmp_path, monkeypatch):
    from pathlib import Path
    app = QCoreApplication.instance() or QCoreApplication([])
    project = tmp_path / "project"
    (project / "inner").mkdir(parents=True)
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project)})
    bridge = Bridge(settings)
    sent, written = [], []

    class Process:
        def write(self, command):
            written.append(command)

        def shutdown(self):
            pass

    try:
        parent = bridge.store.create(str(project), settings.public())
        parent["title"] = "Main chat"
        bridge.sessions[parent["id"]] = parent
        bridge.processes[parent["id"]] = Process()
        monkeypatch.setattr(bridge, "send_message", lambda args: sent.append(args))
        brief = "Fix the parser bug in inner/parse.py; the failing case is an empty line. Done when tests pass."
        bridge.receive(parent["id"], {"type": "spawn_session", "payload": {"id": "r1", "task": brief, "title": "Fix parser", "folder": "inner"}})
        assert written[-1]["type"] == "answer" and written[-1]["id"] == "r1"
        child = bridge.sessions[written[-1]["value"]["session_id"]]
        assert child["parent_id"] == parent["id"] and child["title"] == "Fix parser"
        assert Path(child["project"]) == (project / "inner").resolve()
        assert sent == [{"id": child["id"], "text": brief, "model": parent["options"].get("model"),
                         "permission_mode": parent["options"].get("permission_mode")}]
        assert bridge.summary(child)["parent_id"] == parent["id"]
        bridge.receive(parent["id"], {"type": "spawn_session", "payload": {"id": "r2", "task": brief, "folder": str(tmp_path)}})
        assert "error" in written[-1]["value"]
        child["messages"].append({"id": "a", "role": "assistant", "complete": True,
                                  "blocks": [{"type": "tool", "name": "edit_file"}, {"type": "content", "text": "Fixed."}]})
        bridge.receive(parent["id"], {"type": "session_status", "payload": {"id": "r3", "session_id": child["id"]}})
        assert written[-1]["value"]["latest_answer"] == "Fixed." and written[-1]["value"]["tool_calls_in_latest_answer"] == 1
        stranger = bridge.store.create(str(project), settings.public())
        bridge.sessions[stranger["id"]] = stranger
        bridge.receive(parent["id"], {"type": "session_status", "payload": {"id": "r4", "session_id": stranger["id"]}})
        assert "error" in written[-1]["value"]
    finally:
        bridge.close()


def test_pasted_images_are_saved_for_the_agent(tmp_path, monkeypatch):
    import base64
    from pathlib import Path
    from sim_gui.bridge import decode_images
    app = QCoreApplication.instance() or QCoreApplication([])
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    thumb = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff thumb").decode()
    row = {"name": "shot.png", "data": "data:image/png;base64," + base64.b64encode(png).decode(), "thumb": thumb}
    assert decode_images([row])[0][1] == ".png"
    with pytest.raises(ValueError):
        decode_images([{"name": "x.txt", "data": base64.b64encode(b"plain text").decode()}])
    assert decode_images([{**row, "thumb": "javascript:alert(1)"}])[0][3] == ""
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "vision_enabled": False})
    bridge = Bridge(settings)
    sent = []

    class Process:
        def send(self, command):
            sent.append(command)

    monkeypatch.setattr(bridge, "start_process", lambda session, options: Process())
    try:
        session = bridge.send_message({"text": "What is on it?", "images": [row]})
        prompt = sent[-1]["text"]
        path = Path(prompt.split("<attached_images>")[1].split("- ", 1)[1].splitlines()[0])
        assert path.read_bytes() == png and path.parent == settings.directory / "runtime" / session["id"] / "core" / "attachments"
        assert "view_image" in prompt and session["messages"][-1]["images"] == [{"name": "shot.png", "thumb": thumb, "copy": str(path)}]
        assert settings.values["vision_enabled"] is True
    finally:
        bridge.close()


def test_skills_page_installs_from_a_chosen_folder_into_my_folder(tmp_path, monkeypatch):
    from sim_gui.services import skills
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(skills, "user_dir", lambda: tmp_path / "home")
    engine = tmp_path / "engine"
    (engine / "core").mkdir(parents=True)
    (engine / "core" / "stream.py").write_text("", encoding="utf-8")
    (engine / "models" / "agent").mkdir(parents=True)
    (engine / "models" / "agent" / "run.py").write_text("", encoding="utf-8")
    settings = Settings(tmp_path / "data", str(engine))
    source = tmp_path / "downloads" / "repo" / "skills" / "picked"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("---\nname: picked\ndescription: Picked from disk.\n---\n", encoding="utf-8")
    mine = tmp_path / "my-skills"
    bridge = Bridge(settings)
    try:
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(mine))
        assert call(app, bridge, "skill_choose", target="custom") == str(mine)
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path / "downloads"))
        report = call(app, bridge, "skill_install", kind="folder", target="custom", custom=str(mine))
        assert report["installed"] == ["picked"] and report["folder"] == str(mine)
        assert (mine / "picked" / "SKILL.md").is_file()
        assert [(row["name"], row["source"]) for row in report["skills"]] == [("picked", "custom")]
        revision = bridge.configuration_revision
        removed = call(app, bridge, "skill_remove", path=str(mine / "picked"), target="custom", custom=str(mine))
        assert removed["skills"] == [] and bridge.configuration_revision == revision + 1
    finally:
        bridge.close()
