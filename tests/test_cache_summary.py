"""Settings -> Experimental: a compaction's summary asked at the end of the chat's own last request,
where the model server has the conversation in its cache, with the usual way as the fallback."""
from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from types import SimpleNamespace

import pytest

from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
pytestmark = ENGINE
LONG = " ".join(f"Requirement {index}: the parser keeps UTF-8 in module_{index}." for index in range(600))
COMPACTING = {"context_compression_enabled": True, "context_auto": False, "model_context_tokens": 30000,
              "compact_trigger_percent": 50}
OWN = "asked in the chat's own conversation"


def two_turns(tmp_path, server, **sent):
    """A context that fills up in its second turn; returns the client, the last request of the
    first turn and the compaction's step as the chat shows it."""
    client = Client(tmp_path, server, mode="agent", permission="bypassPermissions", extra_options=COMPACTING)
    try:
        client.send(type="send", text="First part of the spec. " + LONG, planning=False, **sent)
        client.until("turn_finished", timeout=120)
        before = server.requests[-1]
        client.send(type="send", text="Second part of the spec. " + LONG, planning=False, **sent)
        client.until("turn_finished", timeout=120)
        steps = [event["payload"]["content"] for event in client.seen
                 if event["type"] == "tool_result" and event["payload"].get("name") == "compact_context"]
        assert len(steps) == 1
        # Whichever way the summary was written, the chat goes on from it with the request word for word.
        last = server.requests[-1]["messages"]
        system = "\n".join(str(message.get("content")) for message in last if message["role"] == "system")
        assert "Context compacted automatically" in system and "Read the project files and report." in system
        assert any(message["role"] == "user" and "Second part of the spec." in str(message["content"]) for message in last)
        return before, steps[0]
    finally:
        client.close()


def test_the_summary_is_asked_at_the_end_of_the_chats_own_request(tmp_path, api):  # noqa: F811
    before, step = two_turns(tmp_path, api, compact_cache=True)
    assert len(api.summaries) == 1
    asked = api.summaries[0]
    # The chat's own request to the letter (its tools, its system prompt, its messages), so the
    # model server finds all of it in its cache; then the answer it gave, and the question.
    assert asked["tools"] == before["tools"]
    assert asked["messages"][:len(before["messages"])] == before["messages"]
    added = asked["messages"][len(before["messages"]):]
    assert [row["role"] for row in added] == ["assistant", "user"]
    assert added[1]["content"].startswith("[Context compaction by the app, not a message from the user.]")
    assert "no tool calls" in added[1]["content"] and "## Next step" in added[1]["content"]
    assert asked["stream"] is True and asked["max_tokens"] > 0
    assert "summary written by the model" in step and OWN in step and "not " + OWN not in step


def test_a_tool_call_instead_of_a_summary_falls_back_to_the_usual_way(tmp_path, api):  # noqa: F811
    api.summary_refuses = True
    _before, step = two_turns(tmp_path, api, compact_cache=True)
    # First in the chat's own conversation; the model reached for a tool, so the usual way wrote it.
    assert len(api.summaries) == 2 and api.summaries[0].get("tools") and not api.summaries[1].get("tools")
    assert "summary written by the model" in step
    assert "not " + OWN + ": the model called a tool instead of writing the summary" in step


def test_without_the_switch_the_summary_is_written_the_usual_way(tmp_path, api):  # noqa: F811
    _before, step = two_turns(tmp_path, api)
    assert len(api.summaries) == 1 and not api.summaries[0].get("tools")
    assert [row["role"] for row in api.summaries[0]["messages"]] == ["system", "user"]
    assert "summary written by the model" in step and OWN not in step


class Refusing(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(500)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"model crashed")


def test_the_chats_request_is_left_alone_when_it_cannot_serve():
    from langchain_core.messages import HumanMessage
    from sim_gui.engine import model_gate
    from sim_gui.engine.cache_summary import CacheSummary
    worker = SimpleNamespace(cache_held=29000, meter=None, options={})
    writer = CacheSummary(worker)

    def write(older=()):
        return asyncio.run(writer.write(rules="Rules", budget=1500, ctx_limit=30000, older=list(older)))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Refusing)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    kept = dict(model_gate.LAST_MAIN)
    model_gate.LAST_MAIN.clear()
    try:
        assert write() is None and writer.take() is None  # switched off: not tried, nothing to tell
        writer.enabled = True
        assert write() is None and "has not asked" in writer.take()["reason"]  # a new engine
        model_gate.LAST_MAIN.update(url=f"http://127.0.0.1:{server.server_port}/v1/chat/completions", headers={}, answer="",
                                    body={"messages": [{"role": "user", "content": "fix the parser"}]})
        assert write() is None and "no room left in the context" in writer.take()["reason"]
        worker.cache_held = 0
        assert write() is None and "not known" in writer.take()["reason"]
        worker.cache_held = 4000
        assert write([HumanMessage(content="another chat's words")]) is None
        assert "not the conversation being compacted" in writer.take()["reason"]
        # A server that fails is a reason to write the summary the usual way, never a failed compaction.
        assert write([HumanMessage(content="fix the parser")]) is None
        assert "HTTP 500: model crashed" in writer.take()["reason"]
        assert writer.take() is None  # told once
    finally:
        model_gate.LAST_MAIN.clear()
        model_gate.LAST_MAIN.update(kept)
        server.shutdown()
        server.server_close()


def test_the_question_joins_the_request_without_changing_what_came_before():
    from langchain_core.messages import HumanMessage
    from sim_gui.engine.cache_summary import continued, covers
    original = [{"role": "system", "content": "S"}, {"role": "user", "content": "task"}]
    rows = continued(original, "", "ASK")
    # After the user's own message it joins that message: two of them in a row are refused by some
    # chat templates. The request the chat keeps is not touched.
    assert rows == [{"role": "system", "content": "S"}, {"role": "user", "content": "task\n\nASK"}]
    assert original == [{"role": "system", "content": "S"}, {"role": "user", "content": "task"}]
    parts = continued([{"role": "user", "content": [{"type": "text", "text": "task"}]}], "", "ASK")
    assert parts[-1]["content"] == [{"type": "text", "text": "task"}, {"type": "text", "text": "ASK"}]
    after_tool = continued([{"role": "user", "content": "task"}, {"role": "tool", "content": "r", "tool_call_id": "c"}], "", "ASK")
    assert [row["role"] for row in after_tool] == ["user", "tool", "user"] and after_tool[-1]["content"] == "ASK"
    answered = continued([{"role": "user", "content": "task"}], "Done.", "ASK")
    assert answered[1:] == [{"role": "assistant", "content": "Done."}, {"role": "user", "content": "ASK"}]
    # The request holds the history being summarized when the user's newest words of it are there,
    # under whatever the app and the engine put around them.
    wire = [{"role": "user", "content": "Added by the desktop app\n\n---\n\nUser message:\nfix the parser\n\n## EXECUTION PHASE"}]
    assert covers(wire, [HumanMessage(content="fix the parser")]) and covers(wire, [])
    assert not covers(wire, [HumanMessage(content="write the docs")])


def test_the_switch_rides_on_each_message(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    try:
        assert bridge.settings.values["compact_through_cache"] is False  # off as it comes
        bridge.send_message({"id": sid, "text": "Hello"})
        assert bridge.processes[sid].outbox[-1]["compact_cache"] is False
        session["status"] = "idle"
        bridge.settings.save({"compact_through_cache": True})
        bridge.send_message({"id": sid, "text": "Again"})
        assert bridge.processes[sid].outbox[-1]["compact_cache"] is True
        with pytest.raises(ValueError):
            bridge.settings.save({"compact_through_cache": "yes"})
    finally:
        bridge.close()
