"""Claude through Anthropic's compatibility endpoint, without real credentials or network."""
import io
import json

import httpx
import pytest

from agent_sim.core import config
from agent_sim.core.chat_client import ChatOpenAI
from sim_gui.engine import model_gate
from sim_gui.services import external_models, providers, workspace
from sim_gui.services.settings import Settings


@pytest.mark.parametrize("provider,host", [
    ("auto", "https://api.anthropic.com/"),
    ("auto", "https://api.anthropic.com/v1"),
    ("anthropic", "https://api.anthropic.com/v1/"),
])
def test_claude_chat(monkeypatch, provider, host):
    settings = config.Settings(ollama_host=host, api_provider=provider, api_key="test-only", reasoning_effort="high")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    assert config.get_api_provider() == "anthropic"
    assert config.build_chat_extra_body(False) == {"reasoning_effort": "none"}  # for the app; the endpoint ignores it
    assert config.embedding_base_url() == "http://localhost:11434"

    def reply(request):
        assert str(request.url) == "https://api.anthropic.com/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only"
        body = json.loads(request.content)
        assert body["model"] == "claude-sonnet-4-6"
        assert body["thinking"]["budget_tokens"] < body["max_tokens"]
        assert not {"temperature", "top_p", "top_k", "chat_template_kwargs"} & body.keys()
        assert body["tools"][0]["function"]["name"] == "lookup"
        return httpx.Response(200, json={"model": body["model"], "choices": [
            {"index": 0, "message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="claude-sonnet-4-6", base_url=config.llm_base_url(), api_key=config.llm_api_key(),
                           temperature=0.6, top_p=0.95, extra_body=config.build_chat_extra_body(True), http_client=client)
        tool = {"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}
        assert model.bind_tools([tool]).invoke("Hello").content == "OK"


def test_claude_without_key_does_not_send_a_dummy(monkeypatch):
    settings = config.Settings(ollama_host="https://api.anthropic.com/", api_provider="auto", api_key="")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    with pytest.raises(ValueError, match="Anthropic"):
        config.llm_api_key()


def test_claude_settings_and_listing(tmp_path, monkeypatch):
    preset = next(row for row in providers.PRESETS if row["id"] == "anthropic")
    saved = Settings(tmp_path).save({"api_provider": preset["provider"], "ollama_host": preset["url"]})
    assert saved["api_provider"] == "anthropic"
    assert external_models.provider_of({"host": preset["url"]}) == "anthropic"

    def listing(request, timeout):
        assert request.full_url == "https://api.anthropic.com/v1/models"
        assert request.get_header("X-api-key") == "test-only"
        assert request.get_header("Anthropic-version")
        return io.BytesIO(b'{"data":[{"id":"claude-sonnet-4-6"}]}')

    monkeypatch.setattr(providers.KEYED, "open", listing)
    assert workspace.discover_models(saved, "test-only") == {"connected": True, "models": ["claude-sonnet-4-6"]}


def test_claude_sampling_overrides_are_scoped(monkeypatch):
    monkeypatch.setattr(model_gate, "OVERRIDES", {"temperature": 0.4, "max_tokens": 2048})
    for host in ("api.anthropic.com", "api.anthropic.com.example.org", "openrouter.ai"):
        request = httpx.Request("POST", f"https://{host}/v1/chat/completions")
        _, body = model_gate.with_overrides(httpx, request, {"thinking": {"type": "enabled", "budget_tokens": 4096}})
        if host == "api.anthropic.com":
            assert "temperature" not in body and body["thinking"]["budget_tokens"] < 2048
        else:
            assert body["temperature"] == 0.4 and body["thinking"]["budget_tokens"] == 4096


@pytest.fixture
def cached_worker(monkeypatch):
    import httpx2
    import sys
    stdout = sys.stdout
    try:
        from sim_gui.engine import worker
    finally:
        sys.stdout = stdout
    monkeypatch.setattr(worker, "emit", lambda *args: None)
    instance = worker.Worker()
    monkeypatch.setattr(model_gate, "MAIN_HOSTS", set())
    monkeypatch.setattr(model_gate, "LAST_MAIN", {})
    monkeypatch.setattr(model_gate, "OVERRIDES", {})
    monkeypatch.setattr(model_gate.USAGE, "listener", lambda url, usage: instance.on_usage(usage))
    for module in (httpx, httpx2):
        for client in (module.Client, module.AsyncClient):
            monkeypatch.setattr(client, "send", client.send)
    model_gate.install(claude_cache=True)
    return instance


def test_native_cache_and_tools(cached_worker):
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from agent_sim.core import claude
    bodies = []

    def reply(request):
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-only" and "authorization" not in request.headers
        assert request.headers["anthropic-version"]
        body = json.loads(request.content)
        bodies.append(body)
        assert body["cache_control"] == {"type": "ephemeral"}
        assert body["system"][0]["text"] == "test role"
        assert body["tools"][0]["name"] == "lookup"
        assert body["thinking"]["type"] == "adaptive"
        if len(bodies) == 1:
            output = [{"type": "tool_use", "name": "lookup", "input": {"a": 1}, "id": "toolu_a"}]
        else:
            assert bodies[0]["messages"] == body["messages"][:1]
            assert body["messages"][1]["content"] == [{"type": "tool_use", "name": "lookup", "input": {"a": 1}, "id": "toolu_a"}]
            assert body["messages"][2]["content"][0]["tool_use_id"] == "toolu_a"
            output = [{"type": "text", "text": "OK"}]
        return httpx.Response(200, json={"id": "msg_1", "model": body["model"], "content": output,
            "stop_reason": "tool_use" if len(bodies) == 1 else "end_turn",
            "usage": {"input_tokens": 2, "output_tokens": 65, "cache_read_input_tokens": 0 if len(bodies) == 1 else 5000,
                      "cache_creation_input_tokens": 5000 if len(bodies) == 1 else 40}})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="claude-sonnet-4-6", base_url="https://api.anthropic.com/v1", api_key="test-only",
                           extra_body=claude.thinking("high"), http_client=client)
        model = model.bind_tools([{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}])
        messages = [SystemMessage("test role"), HumanMessage("test user")]
        first = model.invoke(messages)
        assert first.tool_calls[0]["args"] == {"a": 1}
        result = model.invoke([*messages, first, ToolMessage(content="result", tool_call_id="toolu_a")])
        assert result.content == "OK"
    stats = cached_worker.cache_summary()["cache"]
    assert (stats["calls"], stats["cache_read"], stats["cache_write"], stats["lost"]) == (2, 5000, 5040, 0)
    assert cached_worker.turn_usage["prompt"] == 5042


def test_native_cache_stream(cached_worker):
    import asyncio
    import httpx2

    async def reply(request):
        assert request.url.path == "/v1/messages"
        assert json.loads(request.content)["cache_control"] == {"type": "ephemeral"}
        events = [
            {"type": "message_start", "message": {"id": "msg_x", "model": "claude-sonnet-4-6",
                "usage": {"input_tokens": 5, "cache_creation_input_tokens": 140, "cache_read_input_tokens": 4900}}},
            {"type": "content_block_start", "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hello"}},
            {"type": "content_block_stop"},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 9}},
            {"type": "message_stop"}]
        sse = "".join(f"event: {ev['type']}\r\ndata: {json.dumps(ev)}\r\n\r\n" for ev in events).encode()
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(reply)) as client:
            model = ChatOpenAI(model="claude-sonnet-4-6", base_url="https://api.anthropic.com/v1", api_key="test-only",
                               stream_usage=True, http_async_client=client)
            assert "".join([part.content async for part in model.astream("hello")]) == "Hello"

    asyncio.run(run())
    stats = cached_worker.cache_summary()["cache"]
    assert (stats["calls"], stats["cache_read"], stats["cache_write"]) == (1, 4900, 140)
    assert cached_worker.turn_usage == {"prompt": 5045, "completion": 9, "calls": 1}


def test_streamed_claude_tool_replays_signed_thinking(cached_worker):
    from sim_gui.engine.claude_messages import native_body
    from langchain_core.messages import HumanMessage, ToolMessage

    def reply(request):
        events = [
            {"type": "message_start", "message": {"id": "msg_x", "model": "claude-sonnet-4-6",
                                                   "usage": {"input_tokens": 100}}},
            {"type": "content_block_start", "content_block": {"type": "thinking", "thinking": ""}},
            {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "plan"}},
            {"type": "content_block_delta", "delta": {"type": "signature_delta", "signature": "test-signature"}},
            {"type": "content_block_stop"},
            {"type": "content_block_start", "content_block": {"type": "tool_use", "name": "lookup", "id": "toolu_a"}},
            {"type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": '{"a":1}'}},
            {"type": "content_block_stop"},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 15}},
            {"type": "message_stop"}]
        sse = "".join(f"data: {json.dumps(ev)}\n\n" for ev in events).encode()
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        model = ChatOpenAI(model="claude-sonnet-4-6", base_url="https://api.anthropic.com/v1", api_key="test-only",
                           stream_usage=True, http_client=client)
        parts = list(model.stream("test"))
        response = parts[0] + parts[1:]
        assert response.tool_calls[0]["args"] == {"a": 1}
        follow = model._get_request_payload([HumanMessage("test"), response, ToolMessage("result", tool_call_id="toolu_a")])
        assert native_body({**follow, **follow["extra_body"]})["messages"][1]["content"][0] == {
            "type": "thinking", "thinking": "plan", "signature": "test-signature"}


def test_claude_cache_switch_and_scope(tmp_path):
    from sim_gui.engine.claude_messages import request_for
    settings = Settings(tmp_path)
    assert settings.values["claude_prompt_cache"] is True
    settings.save({"claude_prompt_cache": False})
    assert Settings(tmp_path).values["claude_prompt_cache"] is False
    for url in ("https://openrouter.ai/api/v1/chat/completions", "https://api.anthropic.com.invalid/v1/chat/completions",
                "https://api.anthropic.com/v1/messages", "http://localhost:11434/v1/chat/completions"):
        req = httpx.Request("POST", url, json={})
        assert request_for(httpx, req) is req


def _binding_error(position):
    message = (f"messages.{position}.content.0: Invalid `signature` in `thinking` block. "
               "The block is bound to a different conversation. Remove the block, or set "
               "thinking.block_binding.prefix_mismatch_behavior to drop_block.")
    return {"type": "error", "error": {"type": "invalid_request_error", "message": message}}


def test_claude_recovers_message_85_without_changing_history(cached_worker):
    import asyncio
    from copy import deepcopy
    import httpx2

    def thought(signature):
        return {"type": "thinking", "thinking": "test", "signature": signature}

    rows = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"} for i in range(85)]
    rows[1]["reasoning_details"] = [thought("valid")]
    rows.extend([
        {"role": "assistant", "reasoning_details": [thought("invalid")], "content": "checking",
         "tool_calls": [{"id": "toolu_1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "toolu_1", "content": "result"},
        {"role": "assistant", "reasoning_details": [{"type": "redacted_thinking", "data": "opaque"},
                                                   thought("dependent")], "content": "answer"},
        {"role": "user", "content": "continue"}])
    original = deepcopy(rows)
    seen = []

    async def reply(request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-only"
        assert body["cache_control"] == {"type": "ephemeral"}
        if len(seen) == 1:
            return httpx2.Response(400, json=_binding_error(85))
        events = [{"type": "message_start", "message": {"id": "msg_1", "model": body["model"],
                                                        "usage": {"input_tokens": 50, "cache_read_input_tokens": 5000}}},
                  {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "OK"}},
                  {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1}},
                  {"type": "message_stop"}]
        sse = "".join(f"data: {json.dumps(ev)}\n\n" for ev in events).encode()
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    async def run():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(reply)) as client:
            for messages in (rows, rows + [{"role": "assistant", "reasoning_details": [thought("new")], "content": "OK"},
                                           {"role": "user", "content": "next"}]):
                async with client.stream("POST", "https://api.anthropic.com/v1/chat/completions",
                                         headers={"Authorization": "Bearer test-only"},
                                         json={"model": "claude-opus-5-5", "messages": messages, "stream": True}) as resp:
                    assert resp.status_code == 200
                    assert b'"content": "OK"' in await resp.aread()

    asyncio.run(run())
    assert len(seen) == 3
    before, repaired, later = (body["messages"] for body in seen)
    assert before[85]["content"][0] == thought("invalid")
    assert repaired[:85] == before[:85] and repaired[1]["content"][0] == thought("valid")
    assert repaired[85]["content"] == before[85]["content"][1:]
    assert repaired[86] == before[86] and repaired[87]["content"] == before[87]["content"][2:]
    assert repaired[88] == before[88] and later[:89] == repaired
    assert later[89]["content"][0] == thought("new")
    assert rows == original
    assert cached_worker.cache_summary()["cache"]["calls"] == 2


@pytest.mark.parametrize("binding,expected", [(True, 2), (False, 1)])
def test_claude_recovery_is_bounded_and_ignores_unrelated_400(cached_worker, binding, expected):
    from agent_sim.core import model_retry
    from langchain_core.messages import AIMessage, HumanMessage
    calls = []

    def refusal(request):
        calls.append(json.loads(request.content))
        data = _binding_error(1)
        if not binding:
            data["error"]["message"] = "Bad model ID"
        return httpx.Response(400, json=data)

    with httpx.Client(transport=httpx.MockTransport(refusal)) as client:
        model = ChatOpenAI(model="claude-opus-5-5", base_url="https://api.anthropic.com/v1", api_key="test-only",
                           extra_body={"thinking": {"type": "enabled", "budget_tokens": 2048}}, http_client=client)
        details = [{"type": "thinking", "signature": "test-sig", "thinking": "test"}]
        history = [HumanMessage("hello"), AIMessage("answer", additional_kwargs={"reasoning_details": details}),
                   HumanMessage("continue")]
        with pytest.raises(Exception, match="bound to a different conversation" if binding else "Bad model ID") as caught:
            model.invoke(history)
    assert len(calls) == expected
    assert model_retry.gave_up(caught.value)  # any 400: the turn's loop does not send it again
    if binding:
        assert calls[1]["messages"][1]["content"] == [{"type": "text", "text": "answer"}]
        assert calls[1]["thinking"] == calls[0]["thinking"]
        assert history[1].additional_kwargs["reasoning_details"] == details
