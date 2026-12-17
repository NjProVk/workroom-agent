"""What each Claude model takes: thinking on and off, long answers, the order of an answer's blocks,
the cache marks, and what is said when the model declines."""
from __future__ import annotations

import json

import httpx
import pytest

from agent_sim.core import claude
from sim_gui.engine import claude_messages
from sim_gui.engine.claude_messages import Events, native_body, request_for

URL = "https://api.anthropic.com/v1/chat/completions"
TOOL = {"type": "function", "function": {"name": "write", "parameters": {"type": "object"}}}


def body(model="claude-opus-5-5", think="high", **extra):
    return native_body({"model": model, "messages": [{"role": "user", "content": "hi"}], "stream": True,
                        **(claude.thinking(think) if think else claude.no_thinking()), **extra})


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-haiku-5-5", "claude-opus-5",
                                   "claude-opus-4-8", "claude-sonnet-4-6", "claude-opus-4-6", "claude-next-9"])
def test_thinking_is_adaptive_shown_and_as_deep_as_chosen(model):
    sent = body(model)
    assert sent["thinking"]["type"] == "adaptive" and sent["thinking"]["display"] == "summarized"
    assert sent["output_config"] == {"effort": "high"}
    assert body(model, "low")["output_config"] == {"effort": "low"}


@pytest.mark.parametrize("model", ["claude-haiku-4-5", "claude-haiku-4-5-20251001", "claude-sonnet-4-5", "claude-opus-4-20250514",
                                   "claude-3-7-sonnet-20250219"])
def test_older_models_think_by_a_budget(model):
    sent = body(model)
    assert sent["thinking"]["type"] == "enabled" and 1024 <= sent["thinking"]["budget_tokens"] < sent["max_tokens"]
    assert "output_config" not in sent
    assert "thinking" not in body(model, None)


@pytest.mark.parametrize("model,thinking,effort", [
    ("claude-sonnet-5-5", {"type": "between_tools"}, "high"), ("claude-haiku-5-5", {"type": "disabled"}, None),
    ("claude-opus-5", {"type": "disabled"}, None), ("claude-sonnet-5", {"type": "disabled"}, None),
    ("claude-opus-4-8", {"type": "disabled"}, None)])
def test_thinking_switched_off_is_off_where_the_model_allows_it(model, thinking, effort):
    sent = body(model, None)
    assert sent["thinking"] == thinking
    assert sent.get("output_config", {}).get("effort") in (effort, None)


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-fable-5-2", "claude-fable-5", "claude-mythos-5-2"])
def test_a_model_that_always_thinks_thinks_little(model):
    sent = body(model, None)
    assert sent["thinking"]["type"] == "adaptive" and sent["output_config"] == {"effort": "low"}


def test_a_long_file_fits_in_one_answer():
    assert body()["max_tokens"] >= 32000
    assert body("claude-haiku-4-5")["max_tokens"] <= 64000
    assert body("claude-opus-4-1")["max_tokens"] <= 32000
    assert body(max_tokens=500)["max_tokens"] == 500  # the user's own limit
    assert body("claude-haiku-4-5", max_tokens=1500)["thinking"]["budget_tokens"] < 1500
    assert "thinking" not in body("claude-haiku-4-5", max_tokens=1024)


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-mythos-5-1"])
def test_a_forced_tool_is_only_asked_for_where_it_may_be_forced(model):
    choice = {"type": "function", "function": {"name": "write"}}
    assert body(model, tools=[TOOL], tool_choice=choice)["tool_choice"]["type"] == "auto"
    forced = body("claude-opus-4-8", tools=[TOOL], tool_choice=choice)
    assert forced["tool_choice"] == {"type": "tool", "name": "write"} and forced["thinking"] == {"type": "disabled"}


def test_the_system_prompt_has_a_mark_of_its_own_and_the_switch_takes_all_marks_out():
    rows = [{"role": "system", "content": "role"}, {"role": "user", "content": "hi"}]
    request = httpx.Request("POST", URL, headers={"Authorization": "Bearer k"},
                            json={"model": "claude-opus-5-5", "messages": rows, "tools": [TOOL], "stream": True})
    cached = json.loads(request_for(httpx, request).content)
    assert cached["cache_control"] == {"type": "ephemeral"} and cached["system"][-1]["cache_control"] == {"type": "ephemeral"}
    plain = request_for(httpx, request, cache=False)
    assert plain.url.path == "/v1/messages" and "cache_control" not in plain.content.decode()


def test_an_edited_history_drops_its_old_thoughts_instead_of_failing():
    request = httpx.Request("POST", URL, headers={"Authorization": "Bearer k"}, json={
        "model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}], **claude.thinking("high")})
    sent = request_for(httpx, request)
    assert json.loads(sent.content)["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}
    assert "thinking-binding-controls-2026-08-01" in sent.headers["anthropic-beta"]


def stream(*events):
    reader, chunks = Events(), []
    for event in events:
        chunks += [json.loads(chunk[6:]) for chunk in reader.line("data: " + json.dumps(event)) if b"[DONE]" not in chunk]
    return chunks


START = {"type": "message_start", "message": {"id": "m", "model": "claude-opus-5-5", "usage": {"input_tokens": 3}}}


def block(index, kind, *deltas, **extra):
    yield {"type": "content_block_start", "index": index, "content_block": {"type": kind, **extra}}
    yield from ({"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas)
    yield {"type": "content_block_stop", "index": index}


def test_an_answer_goes_back_with_its_blocks_in_the_order_they_came():
    chunks = stream(START, *block(0, "thinking", {"type": "thinking_delta", "thinking": "A"}, {"type": "signature_delta", "signature": "s1"}, thinking=""),
                    *block(1, "text", {"type": "text_delta", "text": "First."}, text=""),
                    *block(2, "thinking", {"type": "thinking_delta", "thinking": "B"}, {"type": "signature_delta", "signature": "s2"}, thinking=""),
                    *block(3, "text", {"type": "text_delta", "text": "Second."}, text=""),
                    *block(4, "tool_use", {"type": "input_json_delta", "partial_json": "{}"}, id="t", name="write", input={}))
    deltas = [chunk["choices"][0]["delta"] for chunk in chunks]
    row = {"role": "assistant", "content": "".join(d.get("content") or "" for d in deltas),
           "reasoning_details": [item for d in deltas for item in d.get("reasoning_details") or []],
           "tool_calls": [{"id": "t", "function": {"name": "write", "arguments": "{}"}}]}
    sent = native_body({"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}, row,
                                                                  {"role": "tool", "tool_call_id": "t", "content": "ok"}]})
    blocks = sent["messages"][1]["content"]
    assert [item["type"] for item in blocks] == ["thinking", "text", "thinking", "text", "tool_use"]
    assert blocks[0] == {"type": "thinking", "thinking": "A", "signature": "s1"} and blocks[1]["text"] == "First."


def test_a_call_cut_in_half_does_not_break_the_chat():
    for arguments in ('{"path": "a.py", "content": "x', "[1]", "null", None):
        sent = native_body({"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t", "function": {"name": "write", "arguments": arguments}}]}, {"role": "tool", "tool_call_id": "t", "content": "Error"}]})
        assert isinstance(sent["messages"][1]["content"][0]["input"], dict)


def test_a_request_that_ends_with_the_models_own_words_asks_it_to_go_on():
    sent = native_body({"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Half "}]})
    assert sent["messages"][-1]["role"] == "user"


def test_a_declined_request_says_so_instead_of_an_empty_answer():
    chunks = stream(START, {"type": "message_delta", "delta": {"stop_reason": "refusal", "stop_details": {
        "type": "refusal", "category": "cyber", "explanation": "Not allowed."}}, "usage": {"output_tokens": 1}}, {"type": "message_stop"})
    error = next(chunk["error"] for chunk in chunks if chunk.get("error"))
    assert "cyber" in error["message"] and "Not allowed." in error["message"]
    from agent_sim.core import model_retry
    assert model_retry.gave_up(RuntimeError(error["message"]))  # asking again would be declined again
    whole = claude_messages.response_for(httpx, httpx.Response(200, request=httpx.Request("POST", URL), json={
        "id": "m", "model": "x", "content": [], "usage": {}, "stop_reason": "refusal",
        "stop_details": {"category": "cyber", "explanation": "Not allowed."}}), False)
    assert whole.status_code == 400 and "Not allowed." in whole.json()["error"]["message"]


def test_a_control_the_api_no_longer_takes_is_given_up():
    request = httpx.Request("POST", URL, headers={"Authorization": "Bearer k"}, json={
        "model": "claude-opus-5-5", "stream": True, "tools": [TOOL], "messages": [{"role": "user", "content": "hi"}], **claude.thinking("high")})
    rejected, target = set(), None
    target = request_for(httpx, request, rejected)
    refusal = httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                        "message": "thinking.adaptive.block_binding: Extra inputs are not permitted"}})
    for sent in (claude_messages.retry_for_binding(httpx, target, refusal, rejected), request_for(httpx, request, rejected)):
        assert "block_binding" not in sent.content.decode() and "anthropic-beta" not in sent.headers
        assert json.loads(sent.content)["thinking"]["type"] == "adaptive"


def test_thinking_stopped_by_the_user_is_lowered_the_way_claude_takes():
    from sim_gui.engine import model_gate
    off = model_gate.thinking_off({"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "hi"}], **claude.thinking("high")})
    assert native_body(off)["thinking"] == {"type": "between_tools"}


def test_the_check_of_a_claude_model_uses_its_own_api(monkeypatch):
    from sim_gui.services import external_models
    seen = []

    def reply(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "m", "model": "claude-opus-5-5", "content": [{"type": "text", "text": "OK"}],
                                         "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}})

    plain = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: plain(transport=httpx.MockTransport(reply), **kwargs))
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: httpx.Response(200, json={"data": []}))
    result = external_models.test({"host": "https://api.anthropic.com/v1", "api_provider": "anthropic", "model": "claude-opus-5-5"}, "k")
    assert result["ok"] and result["reply"] == "OK"
    assert seen[0].url.path == "/v1/messages" and seen[0].headers["x-api-key"] == "k"
