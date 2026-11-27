"""The server's own context count, prompts and other models in settings, and taking back a
message the engine never received."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from sim_gui.engine import model_gate
from sim_gui.engine.model_gate import Gate, install, set_main_host, set_overrides, usage_of
from sim_gui.services import external_models
from sim_gui.services.settings import Settings


def test_usage_comes_from_usage_or_llama_timings():
    assert usage_of({"usage": {"prompt_tokens": 1227, "completion_tokens": 8}}) == {"prompt": 1227, "completion": 8,
                                                                                    "cached": None, "fresh": None}
    # llama.cpp counts the reused cache apart from the newly read prompt.
    assert usage_of({"timings": {"prompt_n": 27, "cache_n": 1200, "predicted_n": 8}}) == {"prompt": 1227, "completion": 8,
                                                                                         "cached": 1200, "fresh": 27}
    assert usage_of({"usage": None}) is None and usage_of({"choices": []}) is None


class Recorder(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunk = {"choices": [{"index": 0, "delta": {"content": "hi"}, "finish_reason": None}]}
        self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        self.wfile.flush()
        time.sleep(self.server.hold)
        final = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 500, "completion_tokens": 7}}
        self.wfile.write(b"data: " + json.dumps(final).encode() + b"\n\ndata: [DONE]\n\n")


def server(hold=0.0):
    instance = ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
    instance.bodies, instance.hold = [], hold
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    return instance


@pytest.fixture
def gate(tmp_path):
    import httpx2
    originals = {module: (module.Client.send, module.AsyncClient.send) for module in (httpx, httpx2)}
    waits, reports = [], []
    install(Gate(tmp_path / "gate.lock", waits.append))
    model_gate.USAGE.listener = lambda url, usage: reports.append((url, usage))
    yield waits, reports
    for module, (sync, asynchronous) in originals.items():
        module.Client.send, module.AsyncClient.send = sync, asynchronous
    model_gate.USAGE.listener = None
    set_main_host("")
    set_overrides({})


def stream(url, body=None):
    with httpx.Client() as client, client.stream("POST", url + "/v1/chat/completions", json=body or {"stream": True}) as response:
        for line in response.iter_lines():
            if line == "data: [DONE]":
                break  # as the OpenAI client does, before the stream is exhausted


def test_another_models_server_neither_waits_nor_takes_the_chats_parameters(gate):
    waits, reports = gate
    main, other = server(hold=1.5), server()
    try:
        set_main_host(f"http://127.0.0.1:{main.server_port}/v1")
        set_overrides({"temperature": 0.11})
        holder = threading.Thread(target=stream, args=(f"http://127.0.0.1:{main.server_port}",))
        holder.start()
        time.sleep(0.3)
        started = time.monotonic()
        stream(f"http://127.0.0.1:{other.server_port}")  # while the chat's model holds the gate
        assert time.monotonic() - started < 1.0 and waits == []
        holder.join(5)
        assert main.bodies[0]["temperature"] == 0.11
        assert "temperature" not in other.bodies[0]
        # Only the chat's own server counts toward its context, reported before [DONE] closes the stream.
        # The chat's own server, with what made it read anew (its first request: "first").
        assert [{key: usage[key] for key in ("prompt", "completion")} for url, usage in reports] == [{"prompt": 500, "completion": 7}]
        assert str(main.server_port) in reports[0][0]
    finally:
        main.shutdown()
        other.shutdown()


def test_other_models_keep_their_keys_out_of_the_page_and_the_engine_options(tmp_path):
    settings = Settings(tmp_path)
    row = {"id": "helper01", "name": "Helper", "host": "https://openrouter.ai/api/v1", "model": "gpt-test",
           "api_key": "sk-secret-value", "access": "read", "reasoning": "high"}
    saved = settings.save({"external_agents": [row]})
    assert saved["external_agents"][0]["has_key"] is True
    assert "sk-secret-value" not in json.dumps(saved) and "protected_key" not in json.dumps(saved)
    assert "sk-secret-value" not in (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert external_models.keys(settings.values["external_agents"]) == {"helper01": "sk-secret-value"}
    # Saving the page's copy, which has no key, keeps the stored one.
    settings.save({"external_agents": [{k: v for k, v in saved["external_agents"][0].items()}]})
    assert external_models.keys(settings.values["external_agents"]) == {"helper01": "sk-secret-value"}
    worker = external_models.for_worker(settings.values["external_agents"])
    assert "protected_key" not in worker[0] and worker[0]["key_tag"]
    settings.save({"external_agents": [{**saved["external_agents"][0], "clear_key": True}]})
    assert external_models.keys(settings.values["external_agents"]) == {}
    for bad in ({**row, "host": "ftp://x"}, {**row, "model": ""}, {**row, "access": "root"}):
        with pytest.raises(ValueError):
            settings.save({"external_agents": [bad]})
    with pytest.raises(ValueError):
        settings.save({"external_agents": [row, {**row, "id": "helper02"}]})  # the same name twice


def test_thinking_switch_in_each_servers_words():
    assert external_models.extra_body("strata", "off") == {"reasoning_effort": "none"}
    assert external_models.extra_body("openrouter", "high")["reasoning"] == {"effort": "high"}
    assert external_models.extra_body("llamacpp", "off") == {"chat_template_kwargs": {"enable_thinking": False}}
    assert external_models.extra_body("openai", "default") == {}
    assert external_models.chat_base("http://127.0.0.1:11434") == "http://127.0.0.1:11434/v1"
    assert external_models.chat_base("https://openrouter.ai/api/v1/") == "https://openrouter.ai/api/v1"
    assert external_models.provider_of({"host": "https://openrouter.ai/api/v1"}, probe=False) == "openrouter"


def test_prompts_are_validated(tmp_path):
    settings = Settings(tmp_path)
    own = {"id": "own-abc123", "kind": "task", "name": "Migrations", "text": "Check the migrations", "icon": "layers", "home": True}
    saved = settings.save({"custom_prompts": [own], "hidden_prompts": ["task-new"], "active_system_prompt": "role-security"})
    assert saved["custom_prompts"] == [{**own, "description": ""}]
    for bad in ({**own, "kind": "other"}, {**own, "text": " "}, {**own, "id": "Bad Id"}):
        with pytest.raises(ValueError):
            settings.save({"custom_prompts": [bad]})


def test_both_languages_ship_the_same_prompts():
    from sim_gui.services.settings import Settings as S
    sets = {language: [(row["id"], row["kind"], row["icon"], bool(row.get("home"))) for row in table["builtinPrompts"]]
            for language, table in S.translations().items()}
    assert sets["ru"] == sets["en"]
    assert sum(home for *_, home in sets["ru"]) == 6
    assert all(row["text"].strip() and row["name"] for table in S.translations().values() for row in table["builtinPrompts"])


def test_context_grows_live_and_the_server_sets_it_right():
    from sim_gui.engine.turn_support import ContextMeter
    meter = ContextMeter(1000)
    meter.grow(40)    # what the model writes
    meter.grow(2500)  # what a tool returned
    assert meter.used == 3540 and not meter.synced
    meter.sync(3300)  # the next call's usage
    assert meter.used == 3300 and meter.synced
    meter.grow(10)
    assert meter.used == 3310


def test_a_broken_step_reads_as_what_broke():
    from sim_gui.engine.turn_support import is_stream_failure, step_notice

    class StreamChunkTimeoutError(TimeoutError):
        pass
    assert is_stream_failure(StreamChunkTimeoutError("x")) and not is_stream_failure(KeyError("x"))
    stalled = step_notice("Your previous response was cut off because the model server stopped sending data "
                          "(StreamChunkTimeoutError: No streaming chunk received for 120.0s (model=m, chunks_received=1)). ...")
    assert stalled["key"] == "stepStalled" and stalled["detail"].startswith("StreamChunkTimeoutError: No streaming chunk")
    other = step_notice("Tool 'mcp' failed with an error (the chat continues; this is a tool result, not a crash):\n"
                        "KeyError: 'name'\nDo not retry")
    assert other == {"key": "stepFailed", "detail": "KeyError: 'name'"}


def test_a_notice_keeps_its_key_and_detail():
    from sim_gui.services.store import apply_event
    session = {"messages": [{"role": "assistant", "blocks": [], "complete": False}], "stats": {}}
    apply_event(session, {"type": "notice", "payload": {"key": "stepStalled", "detail": "StreamChunkTimeoutError: 120 s"}})
    apply_event(session, {"type": "notice", "payload": "plain text"})
    blocks = session["messages"][-1]["blocks"]
    assert blocks[0] == {"type": "notice", "text": "StreamChunkTimeoutError: 120 s", "key": "stepStalled",
                         "detail": "StreamChunkTimeoutError: 120 s"}
    assert blocks[1] == {"type": "notice", "text": "plain text"}
