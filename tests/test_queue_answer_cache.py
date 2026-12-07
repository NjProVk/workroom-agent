"""A waiting message taken back with what was attached to it, a subagent's "Answer now", and what
keeps the model server's cache: the chat's system prompt on the turns the app starts itself, the
project's instructions as the chat began with them, an answer written again from the engine's own
memory."""
from __future__ import annotations

import base64
import json

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
PNG = b"\x89PNG\r\n\x1a\n" + b"picture-bytes"
THUMB = "data:image/jpeg;base64,AAAA"


def system_of(request):
    return next(message["content"] for message in request["messages"] if message["role"] == "system")


# -- The bridge --------------------------------------------------------------------------------

@ENGINE
def test_a_waiting_message_comes_back_with_its_pictures_and_files(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid, process = session["id"], FakeProcess()
    bridge.processes[sid] = process
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    (tmp_path / "notes.txt").write_text("from the project\n", encoding="utf-8")
    try:
        session["status"] = "running"
        bridge.send_message({"id": sid, "text": "look at these", "attachments": ["notes.txt"],
                             "images": [{"name": "shot.png", "data": "data:image/png;base64," + base64.b64encode(PNG).decode(), "thumb": THUMB}],
                             "files": [{"name": "log.bin", "data": "data:application/octet-stream;base64," + base64.b64encode(b"\x00\x01log").decode()}]})
        message = next(row for row in session["messages"] if row["role"] == "steering")
        assert message["pending"] is True and message["id"] in bridge.steering_files
        bridge.request(json.dumps({"id": "t1", "method": "steering_take", "args": {"id": sid, "message_id": message["id"]}}))
        bridge.receive(sid, {"type": "steering_taken", "payload": {"id": message["id"], "ok": True}})
        result = responses[-1]["result"]
        assert result["ok"] is True and result["text"] == "look at these"
        # The picture and the dropped file as the page held them; the project's file by its path only.
        assert result["images"] == [{"name": "shot.png", "thumb": THUMB, "data": "data:image/png;base64," + base64.b64encode(PNG).decode()}]
        assert result["files"] == [{"name": "log.bin", "size": 5,
                                    "data": "data:application/octet-stream;base64," + base64.b64encode(b"\x00\x01log").decode()}]
        assert [row["path"] for row in result["attachments"]] == ["notes.txt"]
        assert message["id"] not in bridge.steering_files
        # Delivered: the app no longer holds its files for a way back.
        bridge.send_message({"id": sid, "text": "one more",
                             "images": [{"name": "b.png", "data": base64.b64encode(PNG).decode(), "thumb": THUMB}]})
        second = next(row for row in reversed(session["messages"]) if row["role"] == "steering")
        assert second["id"] in bridge.steering_files
        bridge.receive(sid, {"type": "steering_delivered", "payload": {"ids": [second["id"]]}})
        assert second["id"] not in bridge.steering_files
    finally:
        bridge.close()


@ENGINE
def test_a_turn_the_app_starts_carries_no_system_prompt_of_its_own(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    try:
        bridge.send_message({"id": sid, "text": "Hello", "system_prompt": "Answer briefly."})
        assert bridge.processes[sid].outbox[-1]["system_prompt"] == "Answer briefly."
        session["status"] = "idle"
        # A background command ended: the engine is told to keep the system prompt the chat has.
        bridge.send_message({"id": sid, "text": "[Background task done]", "automatic": True})
        assert bridge.processes[sid].outbox[-1]["system_prompt"] is None
        session["status"] = "idle"
        # "No system prompt" chosen by the user is a choice, and it clears the chat's.
        bridge.send_message({"id": sid, "text": "Again", "system_prompt": ""})
        assert bridge.processes[sid].outbox[-1]["system_prompt"] == ""
    finally:
        bridge.close()


@ENGINE
def test_an_answer_written_again_keeps_the_engines_memory_before_it(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    wrapped = "Added by the desktop app, not typed by the user:\n\n<notebook_index>\nnone\n</notebook_index>\n\n---\n\nUser message:\n"
    rows = [{"role": "system", "content": "S"}, {"role": "user", "content": wrapped + "set it up"},
            {"role": "assistant", "content": "It is set up."}, {"role": "user", "content": "fix the parser"},
            {"role": "assistant", "content": "First answer."}]
    session["messages"] = [{"id": "m0", "role": "user", "text": "set it up", "attachments": [], "images": []},
                           {"id": "a0", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "It is set up."}]},
                           {"id": "m1", "role": "user", "text": "fix the parser", "attachments": [], "images": []},
                           {"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "First answer."}]}]
    memory = bridge.settings.directory / "runtime" / sid / "memory.json"
    memory.parent.mkdir(parents=True, exist_ok=True)
    memory.write_text(json.dumps({"version": 2, "messages": rows}), encoding="utf-8")
    try:
        bridge.regenerate({"id": sid})
        # Cut at the request, not rebuilt from the chat: the first message keeps what the app
        # added to it, so the model server finds everything before the request in its cache.
        assert json.loads(memory.read_text(encoding="utf-8"))["messages"] == rows[:3]
        assert bridge.processes[sid].outbox[-1]["text"] == "fix the parser"
        # A message edited and sent again cuts the same way, at that message.
        session["status"] = "idle"
        memory.write_text(json.dumps({"version": 2, "messages": rows}), encoding="utf-8")
        session["messages"].append({"id": "a2", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Second."}]})
        bridge.edit_message({"id": sid, "message_id": "m1", "text": "fix the lexer", "resend": True})
        assert json.loads(memory.read_text(encoding="utf-8"))["messages"] == rows[:3]
        assert bridge.processes[sid].outbox[-1]["text"] == "fix the lexer"
        # The engine holds no such message (its memory was compacted away): rebuilt from the chat, as before.
        session["status"] = "idle"
        memory.write_text(json.dumps({"version": 2, "messages": rows[:1]}), encoding="utf-8")
        session["messages"].append({"id": "a3", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Third."}]})
        bridge.regenerate({"id": sid})
        assert json.loads(memory.read_text(encoding="utf-8"))["messages"] == [
            {"role": "user", "content": "set it up"}, {"role": "assistant", "content": "It is set up."}]
    finally:
        bridge.close()


# -- The engine --------------------------------------------------------------------------------

def test_the_chats_system_prompt_stays_for_the_turns_the_app_starts(tmp_path, api):  # noqa: F811
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="Hello", system_prompt="Always answer like a security auditor.")
        client.until("turn_finished")
        first = system_of(api.requests[-1])
        assert "like a security auditor" in first
        # No system prompt with the message (the app's own turn): the chat's stays, to the letter.
        client.send(type="send", text="A background command ended")
        client.until("turn_finished")
        assert system_of(api.requests[-1]) == first
    finally:
        client.close()
    # A new engine for the same chat starts with it too.
    client = Client(tmp_path, api)
    try:
        client.send(type="send", text="A message that waited")
        client.until("turn_finished")
        assert system_of(api.requests[-1]) == first
        client.send(type="send", text="Without", system_prompt="")
        client.until("turn_finished")
        assert "<user_system_prompt>" not in system_of(api.requests[-1])
    finally:
        client.close()


def test_the_notes_file_created_by_the_agent_leaves_the_system_prompt_alone(tmp_path, api):  # noqa: F811
    api.tool_override = ("write_file", {"path": "AGENTS.md", "content": "# Notes\nBuild with make.\n"})
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Start", planning=False)
        client.until("turn_finished")
        before = system_of(api.requests[-1])
        assert (client.project / "AGENTS.md").is_file()
        client.send(type="send", text="Go on", planning=False)
        client.until("turn_finished")
        assert system_of(api.requests[-1]) == before
    finally:
        client.close()


def test_included_instructions_stay_as_the_chat_began_and_a_change_is_told(tmp_path, api):  # noqa: F811
    lines = "".join(f"Rule {index}: keep it.\n" for index in range(40))
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"project_instructions": True})
    try:
        notes = client.project / "AGENTS.md"
        notes.write_text("# Notes\n" + lines, encoding="utf-8")
        api.tool_override = ("write_file", {"path": "AGENTS.md", "content": "# Notes\n" + lines + "Deploy from main only.\n"})
        client.send(type="send", text="Start", planning=False)
        client.until("turn_finished")
        before = system_of(api.requests[-1])
        assert "Rule 7: keep it." in before and "Deploy from main only." in notes.read_text(encoding="utf-8")
        api.tool_override = ("read_file", {"path": "AGENTS.md"})
        client.send(type="send", text="Go on", planning=False)
        client.until("turn_finished")
        # The file changed, the system prompt did not: what changed came with the message, once.
        assert system_of(api.requests[-1]) == before and "Deploy from main only." not in before
        said = [message["content"] for message in api.requests[-1]["messages"] if message["role"] == "user"]
        assert "<project_notes_changed>" in said[-1] and "+Deploy from main only." in said[-1]
        client.send(type="send", text="And again", planning=False)
        client.until("turn_finished")
        said = [message["content"] for message in api.requests[-1]["messages"] if message["role"] == "user"]
        assert "<project_notes_changed>" not in said[-1] and system_of(api.requests[-1]) == before
    finally:
        client.close()
    # A new engine for the chat sends the same system prompt, and does not tell the change twice.
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions", extra_options={"project_instructions": True})
    try:
        client.send(type="send", text="After a restart", planning=False)
        client.until("turn_finished")
        assert system_of(api.requests[-1]) == before
        said = [message["content"] for message in api.requests[-1]["messages"] if message["role"] == "user"]
        assert "<project_notes_changed>" not in said[-1]
    finally:
        client.close()


def test_a_subagent_asked_for_its_answer_now_stops_calling_tools(tmp_path, api):  # noqa: F811
    api.subagent_scenario, api.child_rounds = True, 60
    client = Client(tmp_path, api, mode="agent", extra_options={"subagents_enabled": True})
    (client.project / "input.txt").write_text("data\n", encoding="utf-8")
    try:
        client.send(type="send", text="Delegate a task")
        # Its first tool result is in: the user wants what it has so far.
        while True:
            event = client.until("subagent_event", timeout=90)
            if event["payload"]["event"]["type"] == "tool_result" and event["payload"]["event"]["payload"].get("name") == "read_file":
                break
        client.send(type="subagent_answer_now", id=event["payload"]["id"])
        client.until("turn_finished", timeout=120)
        child = [request for request in api.requests if "You have a separate conversation" in str(request["messages"][0].get("content"))]
        # Far from the 60 rounds it was going to make, and it ended with an answer, not a cancellation.
        assert len(child) < 15
        refused = [str(message.get("content")) for message in child[-1]["messages"] if message.get("role") == "tool"]
        assert any("Tool call denied" in text and "asked for your answer now" in text for text in refused)
        statuses = [event["payload"]["status"] for event in client.seen if event["type"] == "subagent_status"]
        assert statuses[-1] == "completed" and "cancelled" not in statuses
        notices = [event["payload"]["event"]["payload"] for event in client.seen
                   if event["type"] == "subagent_event" and event["payload"]["event"]["type"] == "notice"]
        assert {"key": "subagentAnswerNow", "detail": ""} in notices
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "delegate_task")
        assert "completed" in result and "cancelled" not in result
        # Nobody is running by that name any more: the app says so instead of doing nothing.
        client.send(type="subagent_answer_now", id=event["payload"]["id"])
        while True:
            late = client.until("subagent_event", timeout=20)
            if late["payload"]["event"]["type"] == "notice":
                break
        assert late["payload"]["event"]["payload"]["key"] == "subagentNotRunning"
    finally:
        client.close()
