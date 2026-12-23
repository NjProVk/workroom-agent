"""Whether a model takes pictures, asked of the server it runs on (sim_gui/services/model_sight.py)."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

import pytest

from sim_gui.services import model_sight, providers


@pytest.fixture
def server():
    """A model server that answers what a test tells it to, and says what it was asked."""
    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            size = int(self.headers.get("Content-Length") or 0)
            handler.asked.append((self.path, json.loads(self.rfile.read(size)) if size else None, self.headers.get("Authorization")))
            found = handler.answers.get(self.path)
            self.send_response(200 if found is not None else 404)
            self.end_headers()
            self.wfile.write(json.dumps(found or {}).encode())
        do_GET = do_POST = reply

        def log_message(self, *_args):
            pass
    handler = Handler
    handler.answers, handler.asked = {}, []
    http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    handler.url = f"http://127.0.0.1:{http.server_port}/v1"
    model_sight.known.clear()
    yield handler
    http.shutdown()
    model_sight.known.clear()


@pytest.mark.parametrize("answers, sees", [
    ({"/props": {"modalities": {"vision": True, "audio": False}}}, True), ({"/props": {"modalities": {"vision": False}}}, False),
    ({"/api/show": {"capabilities": ["completion", "vision"]}}, True), ({"/api/show": {"capabilities": ["completion"]}}, False),
    ({"/api/v0/models": {"data": [{"id": "m", "type": "vlm"}]}}, True), ({"/api/v0/models": {"data": [{"id": "m", "type": "llm"}]}}, False),
    ({"/props": {"default_generation_settings": {}}}, None), ({}, None)])
def test_each_kind_of_server_is_asked_in_its_own_way(server, answers, sees):
    server.answers = answers
    assert model_sight.sees(server.url, "m", "key-1") is sees
    assert {row[2] for row in server.asked} == {"Bearer key-1"}
    if "/api/show" in answers:
        assert ("/api/show", {"model": "m"}, "Bearer key-1") in server.asked


def test_a_server_is_not_asked_about_the_same_model_each_time(server, monkeypatch):
    server.answers = {"/props": {"modalities": {"vision": False}}}
    assert model_sight.sees(server.url, "m") is False and model_sight.sees(server.url, "m") is False and len(server.asked) == 1
    server.answers = {"/props": {"modalities": {"vision": True}}}  # started anew, with its vision part
    now = model_sight.time.time()
    monkeypatch.setattr(model_sight.time, "time", lambda: now + model_sight.AGE + 1)
    assert model_sight.sees(server.url, "m") is True


def test_a_model_whose_server_refused_a_picture_is_known_not_to_see(server):
    model_sight.refused(server.url, "m")
    assert model_sight.sees(server.url, "m") is False and server.asked == []


def test_a_server_that_is_down_is_asked_once(monkeypatch):
    model_sight.known.clear()
    asked = []

    def down(request, timeout):
        asked.append(request.full_url)
        raise OSError("refused")
    monkeypatch.setattr(providers.KEYED, "open", down)
    assert model_sight.sees("http://127.0.0.1:1/v1", "m") is None and asked == ["http://127.0.0.1:1/props"]


def test_clouds(monkeypatch):
    model_sight.known.clear()
    monkeypatch.setattr(providers.KEYED, "open", lambda *_a, **_k: pytest.fail("nobody is to be asked"))
    monkeypatch.setattr(providers, "_public_models", lambda: None)
    monkeypatch.setitem(providers._models, "rows", [{"id": "qwen/qwen3-vl", "architecture": {"input_modalities": ["text", "image"]}},
                                                    {"id": "qwen/qwen3-coder", "architecture": {"input_modalities": ["text"]}}, {"id": "old/one"}])
    assert model_sight.sees("https://openrouter.ai/api/v1", "qwen/qwen3-vl:free") is True
    assert model_sight.sees("https://openrouter.ai/api/v1", "qwen/qwen3-coder") is False
    assert model_sight.sees("https://openrouter.ai/api/v1", "old/one") is None
    assert model_sight.sees("https://api.anthropic.com/v1", "claude-any") is True  # each of these models sees
    assert model_sight.sees("https://api.example.com/v1", "some-model") is None
    model_sight.known.clear()
