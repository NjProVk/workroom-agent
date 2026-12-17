"""The real engine with Claude: a server that speaks the Messages API and refuses what it refuses.

Nothing leaves this computer: the engine's process takes a local address for Anthropic's.
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services.settings import ROOT
from test_worker_integration import Client, pytestmark  # noqa: F401

KNOWN = {"model", "messages", "system", "tools", "tool_choice", "max_tokens", "stream", "stop_sequences", "thinking", "output_config", "cache_control"}
LONG = "строка файла\n" * 4000


def problem(body, headers):
    """What the API would answer 400 for (its documented rules for the newest models)."""
    if set(body) - KNOWN:
        return f"{sorted(set(body) - KNOWN)[0]}: Extra inputs are not permitted"
    if not headers.get("x-api-key") or not headers.get("anthropic-version") or headers.get("Authorization"):
        return "headers"
    thinking = body.get("thinking") or {}
    if thinking.get("type") not in (None, "adaptive"):
        return "thinking.type: only adaptive is supported for this model"
    if "block_binding" in thinking and "thinking-binding-controls-2026-08-01" not in headers.get("anthropic-beta", ""):
        return "block_binding: Extra inputs are not permitted"
    if json.dumps(body).count('"cache_control"') > 4:
        return "A maximum of 4 blocks with cache_control may be provided"
    if not body["messages"] or body["messages"][0]["role"] != "user" or body["messages"][-1]["role"] != "user":
        return "This model does not support assistant message prefill"
    waiting = set()
    for message in body["messages"]:
        results = {block["tool_use_id"] for block in message["content"] if block["type"] == "tool_result"}
        if results != waiting:
            return f"tool_use ids were found without tool_result blocks: {waiting ^ results}"
        waiting = {block["id"] for block in message["content"] if block["type"] == "tool_use"}
        for block in message["content"]:
            if block["type"] == "text" and not block["text"].strip():
                return "text content blocks must contain non-whitespace text"
            if block["type"] == "thinking" and set(block) != {"type", "thinking", "signature"}:
                return "thinking: Extra inputs are not permitted"
    return None


class Messages(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.gets.append(self.path)
        row = {"id": "claude-opus-5-5", "type": "model", "max_input_tokens": 1000000, "max_tokens": 128000}
        self.reply(200, row if self.path.startswith("/v1/models/") else {"data": [row]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        wrong = "not the Messages API" if self.path != "/v1/messages" else problem(body, self.headers)
        self.server.requests.append(body)
        if wrong:
            self.server.wrong.append(wrong)
            return self.reply(400, {"type": "error", "error": {"type": "invalid_request_error", "message": wrong}})
        last = body["messages"][-1]["content"]
        blocks = [{"type": "text", "text": "Готово, файл записан."}]
        if self.server.refuse:
            blocks = []
        elif body.get("tools") and not any(block["type"] == "tool_result" for block in last) and "result.txt" in json.dumps(last):
            blocks = [{"type": "thinking", "thinking": "Надо записать файл.", "signature": "s1"}, {"type": "text", "text": "Записываю."},
                      {"type": "thinking", "thinking": "Имя известно.", "signature": "s2"},
                      {"type": "tool_use", "id": "toolu_1", "name": "write_file", "input": {"path": "result.txt", "content": LONG}}]
        self.reply(200, self.stream(blocks), "text/event-stream") if body.get("stream") else self.reply(200, {
            "id": "m", "model": body["model"], "content": blocks, "stop_reason": "end_turn", "usage": {"input_tokens": 5, "output_tokens": 5}})

    def stream(self, blocks):
        events = [{"type": "message_start", "message": {"id": "m", "model": "claude-opus-5-5", "usage": {
            "input_tokens": 10, "cache_read_input_tokens": 4000 * (len(self.server.requests) > 1), "cache_creation_input_tokens": 300, "output_tokens": 1}}}]
        for index, block in enumerate(blocks):
            kind = block["type"]
            start = {"thinking": {"type": kind, "thinking": "", "signature": ""}, "text": {"type": kind, "text": ""}}.get(kind) or {**block, "input": {}}
            text = block.get("text") or block.get("thinking") or json.dumps(block.get("input"), ensure_ascii=False)
            field, name = {"thinking": ("thinking", "thinking_delta"), "text": ("text", "text_delta")}.get(kind, ("partial_json", "input_json_delta"))
            events += [{"type": "content_block_start", "index": index, "content_block": start}, {"type": "ping"}]
            events += [{"type": "content_block_delta", "index": index, "delta": {"type": name, field: text[at:at + 5000]}} for at in range(0, len(text), 5000)]
            if kind == "thinking":
                events.append({"type": "content_block_delta", "index": index, "delta": {"type": "signature_delta", "signature": block["signature"]}})
            events.append({"type": "content_block_stop", "index": index})
        reason = "refusal" if self.server.refuse else "tool_use" if blocks[-1]["type"] == "tool_use" else "end_turn"
        details = {"stop_details": {"type": "refusal", "category": "cyber", "explanation": "Not this."}} if self.server.refuse else {}
        events += [{"type": "message_delta", "delta": {"stop_reason": reason, **details}, "usage": {"output_tokens": 40}}, {"type": "message_stop"}]
        return "".join(f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n" for event in events).encode()


@pytest.fixture
def claude(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Messages)
    server.requests, server.wrong, server.gets, server.refuse = [], [], [], False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(
        f"from agent_sim.core import claude\nclaude.is_anthropic = lambda url: '127.0.0.1:{server.server_port}' in str(url)\n", encoding="utf-8")
    server.env = {"PYTHONPATH": os.pathsep.join((str(site), str(ROOT)))}
    yield server
    server.shutdown()
    server.server_close()


def engine(tmp_path, claude, **options):
    return Client(tmp_path, claude, mode="agent", permission="bypassPermissions", api_key="sk-ant-test", extra_env=claude.env,
                  extra_options={"api_provider": "anthropic", "model": "claude-opus-5-5", "use_think": True, "reasoning_effort": "high", **options})


def unmarked(value):
    if isinstance(value, dict):
        return {key: unmarked(item) for key, item in value.items() if key != "cache_control"}
    return [unmarked(item) for item in value] if isinstance(value, list) else value


def test_a_turn_with_a_long_file_and_the_next_one(tmp_path, claude):
    client = engine(tmp_path, claude)
    try:
        ready = next(event for event in client.seen if event["type"] == "ready")["payload"]
        assert ready["provider"] == "anthropic" and ready["ctx_limit"] == 1000000
        client.send(type="send", text="Write result.txt", planning=False)
        client.until("turn_finished")
        assert (client.project / "result.txt").read_text(encoding="utf-8").replace("\r\n", "\n") == LONG
        thoughts = "".join(event["payload"] for event in client.seen if event["type"] == "thinking")
        assert "Надо записать файл." in thoughts and thoughts.count("Имя известно.") == 1
        client.send(type="send", text="Thanks", planning=False)
        client.until("turn_finished")
    finally:
        client.close()
    assert claude.wrong == []
    first, second, third = claude.requests
    assert first["output_config"] == {"effort": "high"} and first["max_tokens"] == 64000
    assert [block["type"] for block in second["messages"][-2]["content"]] == ["thinking", "text", "thinking", "tool_use"]
    # Each request begins with the whole one before it: Claude's cache serves it, and no thought is dropped.
    for before, after in ((first, second), (second, third)):
        assert unmarked(after["system"]) == unmarked(before["system"]) and after["tools"] == before["tools"]
        assert unmarked(after["messages"])[:len(before["messages"])] == unmarked(before["messages"])
    usage = [event["payload"]["cache"] for event in client.seen if event["type"] == "turn_usage"]
    assert usage and usage[-1]["cache_read"] == 4000


def test_a_declined_request_is_an_error_the_user_sees(tmp_path, claude):
    claude.refuse = True
    client = engine(tmp_path, claude)
    try:
        client.send(type="send", text="Hello", planning=False)
        with pytest.raises(AssertionError, match="Claude declined this request"):
            client.until("turn_finished")
    finally:
        client.close()
    assert claude.wrong == [] and len(claude.requests) == 1
