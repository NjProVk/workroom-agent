"""Offline checks for unsupported vision, including real LangGraph tool turns."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import sys

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))

from agent_sim.core import config, run_control
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.run_control import RunControl
from agent_sim.core.vision import (
    VISION_UNAVAILABLE, create_view_image_tool, is_vision_unsupported_error,
    prepare_vision_messages,
)
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.content import create_image_block
from openai import BadRequestError

NO_VISION = ("this server was started without the vision encoder "
             "(run setup again and choose 'vision'), so it cannot read images")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=")


@pytest.fixture
def vision_settings(monkeypatch, tmp_path):
    settings = config.Settings(api_provider="strata", vision_enabled=True, files_base_path=str(tmp_path))
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr("agent_sim.core.get_settings", lambda: settings)
    return settings


def has_image_payload(payload):
    return any(isinstance(message.get("content"), list) and any(
        isinstance(block, dict) and block.get("type") in {"image", "image_url", "input_image"}
        for block in message["content"]) for message in payload["messages"])


def reply(payload, content="Image unavailable; continue using text."):
    if payload.get("stream"):
        events = [
            {"id": "test", "object": "chat.completion.chunk", "model": "test",
             "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}]},
            {"id": "test", "object": "chat.completion.chunk", "model": "test",
             "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        ]
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content="".join("data: " + json.dumps(event) + "\n\n" for event in events)
                                      + "data: [DONE]\n\n")
    return httpx.Response(200, json={"id": "test", "object": "chat.completion", "model": "test",
                                   "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                                                "finish_reason": "stop"}]})


def make_llm(handler, *, streaming=False):
    return ChatOpenAI(model="test", base_url="http://test.invalid/v1", api_key="test-key",
                      max_retries=0, streaming=streaming,
                      http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                      http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def image_turn():
    return [
        HumanMessage(content="Inspect the screenshot"),
        AIMessage(content="", tool_calls=[{"name": "view_image", "args": {"file_path": "screen.png"},
                                          "id": "image-call", "type": "tool_call"}],
                  additional_kwargs={"reasoning_content": "Need visual context"}),
        ToolMessage(content=json.dumps({"is_vision_content": True, "url": "screen.png", "mime_type": "image/png",
                                        "screenshot_base64": base64.b64encode(PNG).decode()}),
                    name="view_image", tool_call_id="image-call"),
    ]


@pytest.mark.parametrize("method", ["invoke", "ainvoke", "stream", "astream", "ainvoke_streaming"])
def test_reject_once_then_continue_with_text_and_disable_tool(vision_settings, method, monkeypatch):
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if has_image_payload(payload):
            return httpx.Response(400, json={"error": {"type": "invalid_request_error", "message": NO_VISION}})
        assert VISION_UNAVAILABLE in json.dumps(payload, ensure_ascii=False)
        assert not any(tool.get("function", {}).get("name") == "view_image" for tool in payload.get("tools", []))
        assert payload["messages"][-1]["tool_call_id"] == "image-call"
        assert payload["messages"][-2]["reasoning_content"] == "Need visual context"
        assert "screenshot_base64" not in json.dumps(payload)
        return reply(payload)

    told = []  # whoever shows the chat hears of it once: the question can go to a model that sees
    control = RunControl()
    control.on_vision_refused = lambda: told.append(True)
    monkeypatch.setattr(run_control, "get_active_control", lambda: control)
    llm = make_llm(handle, streaming=method == "ainvoke_streaming")
    bound = llm.bind_tools([create_view_image_tool(llm)])
    messages = image_turn()
    original = messages[-1].content

    def invoke():
        if method == "invoke":
            return bound.invoke(messages).content
        if method in ("ainvoke", "ainvoke_streaming"):
            return asyncio.run(bound.ainvoke(messages)).content
        if method == "stream":
            return "".join(chunk.content for chunk in bound.stream(messages))

        async def collect():
            return "".join([chunk.content async for chunk in bound.astream(messages)])

        return asyncio.run(collect())

    assert "continue using text" in invoke()
    assert len(requests) == 2 and has_image_payload(requests[0])
    assert not llm.vision_available
    assert "continue using text" in invoke()
    assert len(requests) == 3 and told == [True]
    assert messages[-1].content == original
    # A later explicit tool invocation cannot reopen/re-encode even a missing file.
    assert VISION_UNAVAILABLE in create_view_image_tool(llm).invoke({"file_path": "missing-file.png"})
    assert not llm.model_copy().vision_available


def test_working_vision_keeps_image_and_correct_mime(vision_settings, tmp_path):
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert has_image_payload(payload)
        assert payload["messages"][-1]["content"][-1]["image_url"]["url"].startswith("data:image/png;base64,")
        return reply(payload, "Image inspected")

    llm = make_llm(handle)
    # Sniff the actual content rather than blindly marking every image as JPEG.
    path = tmp_path / "misnamed.jpg"
    path.write_bytes(PNG)
    tool = create_view_image_tool(llm)
    data = tool.invoke({"file_path": str(path)})
    assert json.loads(data)["mime_type"] == "image/png"
    messages = image_turn()
    messages[-1] = messages[-1].model_copy(update={"content": data})
    assert llm.invoke(messages).content == "Image inspected"
    assert llm.vision_available and len(requests) == 1


def test_explicit_disable_strips_old_and_direct_images_without_a_failed_request(vision_settings):
    vision_settings.vision_enabled = False
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert not has_image_payload(payload)
        assert "screenshot_base64" not in json.dumps(payload)
        assert "data:image/" not in json.dumps(payload)
        assert "Explain this" in json.dumps(payload)
        return reply(payload)

    llm = make_llm(handle)
    messages = image_turn() + [HumanMessage(content=[
        {"type": "text", "text": "Explain this"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,old"}},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "old"}},
        {"type": "input_image", "image_url": "data:image/png;base64,old"},
    ])]
    assert llm.invoke(messages).content
    assert len(requests) == 1
    assert VISION_UNAVAILABLE in create_view_image_tool(llm).invoke({"file_path": "missing.png"})


@pytest.mark.parametrize("message,expected", [
    (NO_VISION, True),
    ("This model does not support image input.", True),
    ("image input is not supported by this model", True),
    ("Invalid content type. image_url is only supported by certain models.", True),
    ("vision encoder not loaded", True),
    ("maximum context length exceeded for image input", False),
    ("invalid image data: cannot decode base64", False),
    ("cannot read image from URL: connection refused", False),
    ("cannot process image: corrupt image data", False),
    ("Image too large", False),
    ("Invalid API key", False),
])
def test_capability_error_detection_is_specific(message, expected):
    error = BadRequestError(message, response=httpx.Response(400, request=httpx.Request("POST", "http://test.invalid")), body=None)
    assert is_vision_unsupported_error(error) is expected


def test_unrelated_errors_are_not_retried_or_masked(vision_settings):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(400, json={"error": {"message": "invalid image data: cannot decode base64"}})

    llm = make_llm(handle)
    with pytest.raises(BadRequestError, match="invalid image"):
        llm.invoke(image_turn())
    assert len(calls) == 1 and llm.vision_available


def test_capability_state_is_per_client(vision_settings):
    first = make_llm(lambda request: reply(json.loads(request.content)))
    second = make_llm(lambda request: reply(json.loads(request.content)))
    first._vision_state.unavailable = True
    assert not first.vision_available
    assert second.vision_available


def test_multiple_tool_replies_stay_adjacent_and_keep_call_ids():
    messages = image_turn()
    messages[1].tool_calls.append({"name": "read_file", "args": {}, "id": "text-call", "type": "tool_call"})
    messages.append(ToolMessage(content="text", name="read_file", tool_call_id="text-call"))
    prepared = prepare_vision_messages(messages, enabled=True)
    assert [m.type for m in prepared] == ["human", "ai", "tool", "tool", "human"]
    assert [m.tool_call_id for m in prepared if isinstance(m, ToolMessage)] == ["image-call", "text-call"]
    assert prepared[1] is messages[1]


@pytest.mark.parametrize("stream", [False, True])
def test_langgraph_continues_after_missing_vision_encoder(vision_settings, tmp_path, stream):
    from langchain.agents import create_agent
    from agent_sim.core.tool_errors import catch_tool_errors_middleware

    path = tmp_path / "screen.png"
    path.write_bytes(PNG)
    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            if payload.get("stream"):
                chunk = {"id": "test", "object": "chat.completion.chunk", "model": "test",
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": "",
                        "tool_calls": [{"index": 0, "id": "image-call", "type": "function", "function": {
                            "name": "view_image", "arguments": json.dumps({"file_path": str(path)})}}]},
                        "finish_reason": "tool_calls"}]}
                return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                      content="data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n")
            return httpx.Response(200, json={"id": "test", "object": "chat.completion", "model": "test",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"id": "image-call", "type": "function", "function": {
                        "name": "view_image", "arguments": json.dumps({"file_path": str(path)})}}]},
                    "finish_reason": "tool_calls"}]})
        if has_image_payload(payload):
            return httpx.Response(400, json={"error": {"message": NO_VISION, "type": "invalid_request_error"}})
        assert "Image contents have NOT been inspected" in payload["messages"][-1]["content"]
        assert "tools" not in payload
        return reply(payload, "Cannot inspect images on this server; I will use text instead.")

    llm = make_llm(handle)
    agent = create_agent(model=llm, tools=[create_view_image_tool(llm)],
                         middleware=[catch_tool_errors_middleware()])

    async def run():
        input_state = {"messages": [HumanMessage(content="Inspect screenshot")]}
        if not stream:
            result = await agent.ainvoke(input_state)
            return result["messages"][-1].content
        output = []
        async for kind, event in agent.astream(input_state, stream_mode=["messages", "updates"]):
            if kind == "messages":
                chunk, _ = event
                if isinstance(chunk, AIMessage):
                    output.append(chunk.content)
        return "".join(output)

    assert "use text instead" in asyncio.run(run())
    assert len(requests) == 3
    assert sum(has_image_payload(p) for p in requests) == 1
    assert not llm.vision_available


def test_partial_stream_is_not_replayed(vision_settings, monkeypatch):
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk
    from langchain_openai import ChatOpenAI as BaseChatOpenAI

    calls = []

    async def partial(self, messages, **kwargs):
        calls.append(messages)
        yield ChatGenerationChunk(message=AIMessageChunk(content="partial"))
        raise BadRequestError(NO_VISION, response=httpx.Response(400, request=httpx.Request("POST", "http://test.invalid")), body=None)

    monkeypatch.setattr(BaseChatOpenAI, "_astream", partial)
    llm = make_llm(lambda request: reply(json.loads(request.content)))

    async def collect():
        output = []
        with pytest.raises(BadRequestError):
            async for chunk in llm._astream(image_turn()):
                output.append(chunk.message.content)
        return output

    assert asyncio.run(collect()) == ["partial"]
    assert len(calls) == 1
    assert not llm.vision_available


@pytest.mark.parametrize("shot", [create_image_block(base64="QUJD", mime_type="image/jpeg"), {"type": "image", "data": "QUJD", "mimeType": "image/jpeg"},
                                  {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}])
def test_a_picture_from_a_server_follows_the_results_of_its_step(shot):
    """Many servers take a picture only from the user, and some refuse the whole request over one in a tool's result."""
    calls = [{"id": name, "name": "machine_screen", "args": {}} for name in "ab"]
    messages = [HumanMessage("Look"), AIMessage("", tool_calls=calls), ToolMessage([{"type": "text", "text": "laptop obs_1"}, shot], tool_call_id="a", name="machine_screen"),
                ToolMessage("done", tool_call_id="b"), AIMessage("I see it.")]
    prepared = prepare_vision_messages(messages, enabled=True)
    assert [message.type for message in prepared] == ["human", "ai", "tool", "tool", "human", "ai"]
    assert isinstance(prepared[2].content, str) and prepared[2].content.startswith("laptop obs_1\n") and prepared[2].tool_call_id == "a"
    assert prepared[4].content[-1] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}} and "machine_screen" in prepared[4].content[0]["text"]
    assert messages[2].content[1] == shot  # the chat's own history stays as it is
    # What was sent stays word for word the beginning of the next request: the cache holds.
    assert prepare_vision_messages(messages[:4], enabled=True) == prepared[:5]

