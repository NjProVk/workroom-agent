"""What the engine learns from the model server, and the generation parameters it sends."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agent_sim.core import config, sampling, server_probe


class Server(BaseHTTPRequestHandler):
    answers: dict = {}

    def do_GET(self):
        body = self.answers.get(self.path.split("?")[0])
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body or {}).encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    server_probe.forget_providers()
    yield httpd, f"http://127.0.0.1:{httpd.server_port}/v1"
    httpd.shutdown()
    server_probe.forget_providers()
    Server.answers = {}


def test_the_context_the_server_runs_with_beats_the_training_maximum(server):
    _, url = server
    Server.answers = {"/props": {"default_generation_settings": {"n_ctx": 32768}},
                      "/v1/models": {"data": [{"id": "m", "meta": {"n_ctx_train": 262144}}]}}
    assert server_probe.detect_context(url, model="m") == 32768
    Server.answers = {"/v1/models": {"data": [{"id": "m", "meta": {"n_ctx_train": 262144}}]}}
    assert server_probe.detect_context(url, model="m") == 262144  # nothing better said


def test_auto_provider_asks_a_v1_server_whether_it_is_strata(server, monkeypatch):
    _, url = server
    settings = config.Settings(ollama_host=url, api_provider="auto")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    Server.answers = {"/health": {"status": "ok", "service": "strata"}}
    assert config.get_api_provider() == "strata"
    assert config.build_chat_extra_body(False) == {"reasoning_effort": "none"}
    Server.answers = {"/health": {"status": "ok"}}
    assert config.get_api_provider() == "strata"  # asked once per address
    server_probe.forget_providers()
    assert config.get_api_provider() == "llamacpp"


def test_the_strata_app_is_known_by_its_list_of_models(server):
    # The Strata app's own address answers /health with its page; its models name the owner.
    _, url = server
    Server.answers = {"/v1/models": {"data": [{"id": "qwen", "owned_by": "strata", "context_length": 131072}]}}
    assert server_probe.detect_provider(url) == "strata"
    assert server_probe.detect_context(url, model="qwen") == 131072
    Server.answers = {"/v1/models": {"data": [{"id": "qwen", "owned_by": "llamacpp"}]}}
    assert server_probe.detect_provider(url) == "llamacpp"
    Server.answers = {"/v1/models": {"data": []}}
    assert server_probe.detect_provider(url) == ""
    Server.answers = {"/health": {"status": "ok"}, "/v1/models": {"data": [{"id": "a", "owned_by": "strata"}, {"id": "b", "owned_by": "other"}]}}
    assert server_probe.detect_provider(url) == ""


def test_explicit_provider_and_addresses_without_v1_are_not_probed(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no probe expected")
    monkeypatch.setattr(server_probe, "detect_provider", fail)
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(ollama_host="http://h:11434"))
    assert config.get_api_provider() == "ollama"
    monkeypatch.setattr(config, "get_settings", lambda: config.Settings(ollama_host="http://h/v1", api_provider="llamacpp"))
    assert config.get_api_provider() == "llamacpp"


def test_generation_parameters_come_from_settings(monkeypatch):
    settings = config.Settings(ollama_host="http://h/v1", api_provider="llamacpp", temperature=0.2, top_k=40,
                               repetition_penalty=1.1, sampling_extra='{"typical_p": 0.9}')
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    from agent_sim.core.chat_client import create_chat_model
    model = create_chat_model("m")
    assert model.temperature == 0.2
    assert model.extra_body["top_k"] == 40 and model.extra_body["repeat_penalty"] == 1.1
    assert model.extra_body["typical_p"] == 0.9


def test_empty_temperature_leaves_the_server_default(monkeypatch):
    settings = config.Settings(ollama_host="http://h/v1", api_provider="llamacpp", temperature=None)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    from agent_sim.core.chat_client import create_chat_model
    assert create_chat_model("m").temperature is None


def test_sampling_checks_values():
    assert sampling.clean({"temperature": "0.5", "top_k": ""}) == {"temperature": 0.5}
    with pytest.raises(ValueError, match="top_k"):
        sampling.clean({"top_k": 1.5})
    with pytest.raises(ValueError, match="cannot change"):
        sampling.extra('{"messages": []}')


def test_a_broken_answer_stream_is_not_reported_as_a_tool():
    from openai import APIConnectionError
    import httpx
    from agent_sim.core.tool_errors import leaked_error

    trace = []
    error = APIConnectionError(request=httpx.Request("POST", "http://h/v1/chat/completions"))
    text, _ = leaked_error(error, [], trace)
    assert trace[0]["name"] == "model_stream" and "no tool named model_stream exists" in text
    trace.clear()
    leaked_error(ValueError("bad argument"), [], trace)
    assert trace[0]["name"] == "mcp"
