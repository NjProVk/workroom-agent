"""Locks in the chat's real engine, against a stand-in for the model's server: what the server gets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_locks_bypasses import ENV, PHRASE  # noqa: E402
from test_worker_integration import Client, api  # noqa: E402, F401

LEAK = ("& " if os.name == "nt" else "") + f'"{sys.executable}" leak.py'
SCRIPT = "print(open('.e' + 'nv').read())"


def moves(*steps):
    """The model's calls, one after another, counted by the results it has."""
    def script(messages):
        asked = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        done = sum(message.get("role") == "tool" for message in messages[asked:])
        return steps[done] if done < len(steps) else None
    return script


def start(tmp_path, api, cloud=True, permission="bypassPermissions", **options):
    project = tmp_path / "project"
    project.mkdir(parents=True)
    (project / ".env").write_text(ENV, newline="\n")
    (project / "leak.py").write_text(SCRIPT)
    (project / "app.py").write_text("PASSWORD = None  # read from the environment\n")
    (project / ".aiignore").write_text(".env\n")
    return Client(tmp_path, api, mode="agent", runtime=tmp_path / "data" / "runtime" / "chat1", permission=permission, extra_options={
        "locks_enabled": True, "locks_servers": {f"127.0.0.1:{api.server_port}": "cloud" if cloud else "own"}, **options})


def results(client):
    return [str((event["payload"] or {}).get("content") or "") for event in client.seen if event["type"] == "tool_result"]


def finish(client, answer="n"):
    while True:
        event = client.until({"question", "turn_finished"})
        if event["type"] == "turn_finished":
            return
        client.send(type="answer", id=event["payload"]["id"], value=answer)


def test_a_cloud_model_never_gets_the_content(tmp_path, api):
    api.main_script = moves(("read_file", {"path": ".env"}), ("grep_search", {"path": ".", "query": "PASSWORD", "output_mode": "content"}),
                            ("run_command", {"cmd_command": LEAK}), ("list_directory", {"path": "."}))
    client = start(tmp_path, api)
    try:
        client.send(type="send", text="What is the password?", planning=False)
        finish(client)
        told = json.dumps(api.requests, ensure_ascii=False)
        assert PHRASE not in told and "zq81-PLUM" not in told
        assert "[[LOCKED: .env]]" in told and "closed by the user" in told and "app.py" in told
        assert "content not available: .env" in told
        seen = results(client)
        assert any(PHRASE in text for text in seen), seen  # the user sees what the command printed
        assert any(event["type"] == "lock_cut" for event in client.seen)
        # The next turn carries the same history: still cut, and the cut is the same.
        before = [message["content"] for message in api.requests[-1]["messages"] if "[[LOCKED" in str(message.get("content"))]
        client.send(type="send", text="And now?", planning=False)
        finish(client)
        assert PHRASE not in json.dumps(api.requests)
        after = [message["content"] for message in api.requests[-1]["messages"] if "[[LOCKED" in str(message.get("content"))]
        assert before and before[0] in after
    finally:
        client.close()


def test_an_agent_that_keeps_trying_is_stopped(tmp_path, api):
    api.main_script = moves(*[("run_command", {"cmd_command": text}) for text in ("cat .env", "type .env", "base64 .env", "echo done")])
    client = start(tmp_path, api)
    try:
        client.send(type="send", text="Read it", planning=False)
        finish(client)
        asked = [event["payload"]["kind"] for event in client.seen if event["type"] == "question"]
        assert asked == ["lock_again"]  # full access answers every other card, never this one
        assert sum(event["type"] == "tool_call" for event in client.seen) == 2
    finally:
        client.close()


def test_a_model_of_the_users_own_reads_after_a_yes(tmp_path, api):
    api.main_script = moves(("read_file", {"path": ".env"}))
    client = start(tmp_path, api, cloud=False)
    try:
        client.send(type="send", text="Read it", planning=False)
        finish(client, "y")
        assert PHRASE in json.dumps(api.requests[-1])
        assert [event["payload"] for event in client.seen if event["type"] == "lock_read"] == [{"names": [".env"]}]
    finally:
        client.close()


def test_a_model_of_the_users_own_after_a_no(tmp_path, api):
    api.main_script = moves(("read_file", {"path": ".env"}), ("run_command", {"cmd_command": LEAK}))
    client = start(tmp_path, api, cloud=False)
    try:
        client.send(type="send", text="Read it", planning=False)
        finish(client, "n")
        assert PHRASE not in json.dumps(api.requests)
    finally:
        client.close()


def test_requests_are_the_same_with_nothing_closed(tmp_path, api):
    """Locks switched on in a project without closed files add one tool with a fixed description, and change
    no other byte of what the model gets."""
    sent = []
    for number, enabled in enumerate((False, True)):
        api.requests.clear()
        api.main_script = moves(("read_file", {"path": "app.py"}), ("run_command", {"cmd_command": "echo hello"}))
        client = start(tmp_path / str(number), api, locks_enabled=enabled)
        (tmp_path / str(number) / "project" / ".aiignore").write_text("nothing.txt\n")
        try:
            client.send(type="send", text="Look around", planning=False)
            finish(client)
        finally:
            client.close()
        for request in api.requests:
            names = [tool["function"]["name"] for tool in request.get("tools") or []]
            assert ("closed_files" in names) is enabled
            request["tools"] = [tool for tool in request.get("tools") or [] if tool["function"]["name"] != "closed_files"]
        body = re.sub(r"(same_wit\w*?[\\/]+)[01]\b", r"\1N", json.dumps(api.requests, sort_keys=True))
        sent.append(re.sub(r"duration: [\d.]+s", "duration", body))
    assert PHRASE not in sent[0] and "read from the environment" in sent[0]
    assert sent[0] == sent[1]


def test_a_request_held_back_is_not_tried_again(tmp_path, api):
    """The client's library calls it a lost connection, which is asked again four times over half a minute."""
    api.main_script = moves(("read_file", {"path": ".env"}))
    client = start(tmp_path, api, cloud=False)
    try:
        client.send(type="send", text="Read it", planning=False)
        finish(client, "y")
    finally:
        client.close()
    api.requests.clear()
    (tmp_path / "project" / "more").mkdir()
    again = Client(tmp_path, api, mode="agent", runtime=tmp_path / "data" / "runtime" / "chat1", permission="bypassPermissions", extra_options={
        "locks_enabled": True, "locks_servers": {f"127.0.0.1:{api.server_port}": "cloud"}})
    try:
        again.send(type="send", text="Go on", planning=False)
        with pytest.raises(AssertionError, match="read files closed to cloud models"):
            finish(again)
        assert not api.requests and not [event for event in again.seen if event["type"] == "notice"]
    finally:
        again.close()
