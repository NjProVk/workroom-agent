"""A refused model request (429, a busy server) is repeated after a pause, not argued with in the
conversation; names a model gets slightly wrong still find their server or tool."""
import asyncio
import base64
import json
import time

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent_sim.core import config, model_retry
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.run_control import RunControl, isolated_run_control

REQUEST = httpx.Request("POST", "http://test.invalid/v1/chat/completions")


@pytest.fixture
def settings(monkeypatch, tmp_path):
    current = config.Settings(api_provider="strata", vision_enabled=True, files_base_path=str(tmp_path))
    monkeypatch.setattr(config, "get_settings", lambda: current)
    monkeypatch.setattr("agent_sim.core.get_settings", lambda: current)
    return current


@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr(model_retry, "WAITS", {"rate_limit": (0, 0, 0), "busy": (0, 0), "unreachable": (0,)})


def limited(headers=None, body=None):
    body = body or {"error": {"message": "Provider returned error", "code": 429,
                              "metadata": {"provider_name": "Google"}}}
    response = httpx.Response(429, headers=headers or {}, json=body, request=REQUEST)
    return openai.RateLimitError("Error code: 429 - Provider returned error", response=response, body=body)


def answer(content="done", stream=True):
    if not stream:
        return httpx.Response(200, json={"id": "t", "object": "chat.completion", "model": "t", "choices": [
            {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]})
    events = [{"id": "t", "object": "chat.completion.chunk", "model": "t",
               "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}]},
              {"id": "t", "object": "chat.completion.chunk", "model": "t",
               "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          content="".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n")


def refused(status=429):
    return httpx.Response(status, json={"error": {"message": "Provider returned error", "code": status}})


def model(handler, streaming=True):
    return ChatOpenAI(model="t", base_url="http://test.invalid/v1", api_key="k", streaming=streaming,
                      http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                      http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_what_is_waited_for_and_how_long():
    now = 1_800_000_000.0
    assert model_retry.reason_of(limited()) == "rate_limit"
    assert model_retry.plan(limited(), 0, now)["wait"] == 5
    assert model_retry.plan(limited({"retry-after": "7"}), 0, now)["wait"] == 7
    # OpenRouter: the reset as milliseconds since 1970, in the response or in the error's metadata.
    assert model_retry.plan(limited({"x-ratelimit-reset": str(int((now + 30) * 1000))}), 0, now)["wait"] == 30
    passed_on = {"error": {"message": "Rate limit exceeded: free-models-per-min", "code": 429,
                           "metadata": {"headers": {"X-RateLimit-Reset": str(int((now + 40) * 1000))}}}}
    assert model_retry.plan(limited(body=passed_on), 1, now)["wait"] == 40
    # A limit for the day: asking again within minutes only spends what is left of it.
    daily = model_retry.plan(limited({"x-ratelimit-reset": str(int((now + 7200) * 1000))}), 0, now)
    assert daily["long"] and "wait" not in daily and len(daily["until"]) == 5
    assert model_retry.plan(limited(), 4, now)["gave_up"]
    assert model_retry.detail_of(limited()) == "429 · Provider returned error · Google"
    busy = openai.InternalServerError("busy", response=httpx.Response(503, request=REQUEST), body=None)
    assert model_retry.reason_of(busy) == "busy"
    assert model_retry.reason_of(openai.APIConnectionError(request=REQUEST)) == "unreachable"
    assert model_retry.reason_of(openai.APITimeoutError(request=REQUEST)) is None  # slow, not refusing
    bad = openai.BadRequestError("bad", response=httpx.Response(400, request=REQUEST), body=None)
    assert model_retry.reason_of(bad) is None and model_retry.plan(bad, 0) is None


def test_client_makes_no_quick_retries_of_its_own(settings):
    llm = ChatOpenAI(model="t", base_url="http://test.invalid/v1", api_key="k")
    assert llm.max_retries == 0 and llm.root_async_client.max_retries == 0


@pytest.mark.parametrize("method", ["astream", "stream", "ainvoke", "invoke"])
def test_refused_request_is_repeated_after_a_pause_and_the_reader_told(settings, no_waiting, method):
    calls, told = [], []

    def handler(request):
        calls.append(json.loads(request.content))
        return refused() if len(calls) < 3 else answer("finally", calls[-1].get("stream", False))

    llm = model(handler, streaming=method in {"astream", "stream"})
    control = RunControl()
    control.on_model_retry = told.append
    messages = [HumanMessage(content="hi")]

    async def run_async():
        with isolated_run_control(control):
            if method == "astream":
                return "".join([chunk.content async for chunk in llm.astream(messages)])
            return (await llm.ainvoke(messages)).content

    def run_sync():
        with isolated_run_control(control):
            if method == "stream":
                return "".join(chunk.content for chunk in llm.stream(messages))
            return llm.invoke(messages).content

    text = asyncio.run(run_async()) if method.startswith("a") else run_sync()
    assert text == "finally" and len(calls) == 3
    # The same request each time: nothing about the refusal went into the conversation.
    assert calls[0]["messages"] == calls[2]["messages"]
    assert [row["attempt"] for row in told] == [1, 2] and all(row["reason"] == "rate_limit" for row in told)
    assert told[0]["attempts"] == 3 and told[0]["detail"].startswith("429")


def test_tries_run_out_and_the_error_is_marked_given_up(settings, no_waiting):
    calls, told = [], []

    def handler(request):
        calls.append(1)
        return refused(503)

    control = RunControl()
    control.on_model_retry = told.append

    async def run():
        with isolated_run_control(control):
            async for _ in model(handler).astream([HumanMessage(content="hi")]):
                pass

    with pytest.raises(openai.InternalServerError) as caught:
        asyncio.run(run())
    assert len(calls) == 3 and model_retry.gave_up(caught.value)
    assert told[-1]["gave_up"] and told[-1]["attempt"] == 2


def test_waiting_stops_when_the_turn_is_stopped(settings, monkeypatch):
    monkeypatch.setattr(model_retry, "WAITS", {**model_retry.WAITS, "rate_limit": (30,)})
    control = RunControl()
    control.cancel.set()
    started = time.monotonic()

    async def run():
        with isolated_run_control(control):
            await model(lambda request: refused()).ainvoke([HumanMessage(content="hi")])

    with pytest.raises(openai.RateLimitError) as caught:
        asyncio.run(run())
    assert time.monotonic() - started < 5 and caught.value.agent_sim_gave_up["cancelled"]


def test_an_answer_cut_off_midway_is_not_asked_again(settings, no_waiting):
    calls = []

    class Broken(httpx.SyncByteStream, httpx.AsyncByteStream):
        first = ("data: " + json.dumps({"id": "t", "object": "chat.completion.chunk", "model": "t", "choices": [
            {"index": 0, "delta": {"content": "half"}, "finish_reason": None}]}) + "\n\n").encode()

        async def __aiter__(self):
            yield self.first
            raise httpx.RemoteProtocolError("peer closed connection")

        def __iter__(self):
            yield self.first
            raise httpx.RemoteProtocolError("peer closed connection")

    def handler(request):
        calls.append(1)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Broken())

    async def run():
        async for _ in model(handler).astream([HumanMessage(content="hi")]):
            pass

    with pytest.raises(Exception):
        asyncio.run(run())
    assert len(calls) == 1  # asked again, "half" would be written twice


def test_server_names_with_dashes_or_underscores_find_their_server():
    from agent_sim.mcp_client.manager import MCPManager
    manager = MCPManager({"system_master_server": {}, "kali-mcp": {}, "a-b": {}, "a_b": {}}, False,
                         client_factory=lambda config: None)
    try:
        assert manager.resolve("system-master-server") == "system_master_server"
        assert manager.resolve(" KALI_MCP ") == "kali-mcp"
        assert manager.resolve("a_b") == "a_b" and manager.resolve("a b") is None  # two would fit
        assert "is not selected" in manager.restart("nothing-like-it")
    finally:
        manager.close()


def test_unknown_tool_error_names_the_tool_meant():
    from agent_sim.core.runtime import similar_tool_names
    names = ["get_page_screenshot", "browser_navigate", "browser_get_page_content", "read_file"]
    assert similar_tool_names("browser_get_page_screenshot", names) == ["get_page_screenshot"]
    assert similar_tool_names("Browser-Navigate", names) == ["browser_navigate"]
    assert similar_tool_names("server__read_file", names) == ["read_file"]
    assert similar_tool_names("launch_rocket", names) == []


def test_restored_history_keeps_a_tool_image_after_all_results_of_its_step(settings):
    from agent_sim.core.memory import ChatMemory
    from agent_sim.core.vision import prepare_vision_messages
    from agent_sim.models.agent.run import AgentModel

    image = json.dumps({"is_vision_content": True, "url": "shot.png", "mime_type": "image/png",
                        "screenshot_base64": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()})
    memory = ChatMemory("system")
    memory.add_user("Look at the page")
    memory.add_message(AIMessage(content="", tool_calls=[
        {"name": name, "args": {}, "id": name, "type": "tool_call"} for name in ("info", "shot", "title")]))
    for name in ("info", "shot", "title"):
        memory.add_message(ToolMessage(content=image if name == "shot" else name + " result", name=name, tool_call_id=name))
    restored = AgentModel._messages_to_langgraph(type("Mode", (), {"memory": memory})())
    sent = prepare_vision_messages(restored, enabled=True)
    kinds = [type(message).__name__ for message in sent]
    assert kinds == ["HumanMessage", "AIMessage", "ToolMessage", "ToolMessage", "ToolMessage", "HumanMessage"]
    assert [message.tool_call_id for message in sent[2:5]] == ["info", "shot", "title"]
    assert any(block.get("type") == "image_url" for block in sent[-1].content)


def capture(model_id, marks, settings, monkeypatch, messages):
    """The body a chat request to OpenRouter carries for this model, with the cache marks on or off."""
    from langchain_core.messages import SystemMessage
    monkeypatch.setattr(settings, "prompt_cache_marks", marks, raising=False)
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return answer("ok", sent[-1].get("stream", False))

    llm = ChatOpenAI(model=model_id, base_url="https://openrouter.ai/api/v1", api_key="k",
                     http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                     http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    llm.invoke([SystemMessage(content="You are the agent."), *messages])
    return sent[0]


def test_claude_gets_one_cache_mark_at_the_top_and_qwen_marks_on_its_blocks(settings, monkeypatch):
    turn = [HumanMessage(content="read a.py"),
            AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": "c1", "type": "tool_call"}]),
            ToolMessage(content="print(1)", name="read_file", tool_call_id="c1")]
    claude = capture("anthropic/claude-sonnet-5.5", True, settings, monkeypatch, turn)
    assert claude["cache_control"] == {"type": "ephemeral"}
    assert all(isinstance(message.get("content"), (str, type(None))) for message in claude["messages"])
    qwen = capture("qwen/qwen3-max", True, settings, monkeypatch, turn)
    assert "cache_control" not in qwen
    system, *_, tool = qwen["messages"]
    assert system["content"] == [{"type": "text", "text": "You are the agent.", "cache_control": {"type": "ephemeral"}}]
    assert tool["role"] == "tool" and tool["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert qwen["messages"][1]["content"] == "read a.py"  # only the system prompt and the newest message
    assert turn[2].content == "print(1)"  # the history itself is not touched
    # Models that cache by themselves get nothing, nor does anyone with the switch off.
    for model_id, marks in (("google/gemini-3-flash", True), ("anthropic/claude-sonnet-5.5", False), ("qwen/qwen3-max", False)):
        body = capture(model_id, marks, settings, monkeypatch, turn)
        assert "cache_control" not in json.dumps(body), model_id


def test_marks_go_only_to_openrouter(settings, monkeypatch):
    from agent_sim.core.prompt_cache import cache_style
    monkeypatch.setattr(settings, "prompt_cache_marks", True, raising=False)
    assert cache_style("~anthropic/claude-sonnet-latest", "https://openrouter.ai/api/v1") == "top"
    assert cache_style("anthropic/claude-sonnet-5.5", "http://127.0.0.1:47831/v1") is None
    assert cache_style("Qwen/Qwen3-Max", "https://openrouter.ai/api/v1") == "blocks"
    assert cache_style("deepseek/deepseek-v3.2", "https://openrouter.ai/api/v1") is None
