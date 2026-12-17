"""Claude through Anthropic's Messages API (agent_sim/core/claude.py says why).

Translate at the HTTP boundary, inside the existing masking, retry and usage layers.
The rest of the engine continues to receive Chat Completions and its SSE chunks.
"""
from __future__ import annotations

import hashlib
import json

from agent_sim.core import claude
from agent_sim.core.prompt_cache import EPHEMERAL

AT = "text_before"  # app's own note in a kept thought, never sent: the length of the answer's text before it
BETA = "thinking-binding-controls-2026-08-01"  # thinking.block_binding
# Fields a later version of the API may stop taking: the chat goes on without them.
CONTROLS = ("block_binding", "eager_input_streaming", "anthropic-beta")


def _blocks(content):
    if isinstance(content, str):
        content = [content]
    for part in content or []:
        if isinstance(part, str):
            part = {"type": "text", "text": part}
        if part["type"] == "text":
            if part["text"].strip():
                yield {"type": "text", "text": part["text"]}
        elif part["type"] == "image_url":
            image = part["image_url"]
            url = image["url"] if isinstance(image, dict) else image
            if url.startswith("data:"):
                media, data = url[5:].split(";base64,", 1)
                source = {"type": "base64", "media_type": media, "data": data}
            else:
                source = {"type": "url", "url": url}
            yield {"type": "image", "source": source}
        else:
            yield part


def _arguments(text):
    """A call's arguments as an object: one cut short by the answer's limit must not stop every
    later request of the chat."""
    try:
        value = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {"unreadable_arguments": str(text)[:2000]}
    return value if isinstance(value, dict) else {"value": value} if value is not None else {}


def _answer_blocks(row):
    """An answer's blocks in the order the model wrote them: Events notes after how much of the text
    each piece of thinking came (AT), and the thinking goes back unchanged."""
    thoughts = [part for part in row.get("reasoning_details") or []
                if isinstance(part, dict) and part.get("type") in ("thinking", "redacted_thinking")]
    content = row.get("content")
    if not isinstance(content, str) or not any(part.get(AT) for part in thoughts):
        return [_plain(part) for part in thoughts] + list(_blocks(content))
    blocks, start = [], 0
    for part in thoughts:
        end = max(start, min(len(content), int(part.get(AT) or 0)))
        blocks.extend(_blocks(content[start:end]))
        blocks.append(_plain(part))
        start = end
    return blocks + list(_blocks(content[start:]))


def _plain(thought):
    return {key: value for key, value in thought.items() if key != AT}


def _think(payload, body, forced):
    """The depth of thinking in the words this model takes (agent_sim/core/claude.py)."""
    model, effort, asked = body["model"], body.get("reasoning_effort"), body.get("thinking")
    if effort is None and isinstance(asked, dict):
        budget = asked.get("budget_tokens", 8192)
        effort = "low" if budget <= claude.BUDGETS["low"] else "medium" if budget <= claude.BUDGETS["medium"] else "high"
    if effort is None and not forced:
        return  # nothing was chosen: the model's own default
    off = effort == "none" or effort is None or forced
    if claude.by_budget(model):
        budget = min(claude.BUDGETS.get(effort, 0), payload["max_tokens"] - 1)
        if not off and budget >= 1024:
            payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
        return
    switch = claude.thinking_off(model) if off else None
    if switch is not None:
        payload["thinking"] = switch
        return
    # Shown as a summary: by default the newer models send an empty text, and the chat looks frozen.
    # After an edit or a compaction the old thoughts no longer fit the conversation: dropped, not a 400.
    payload["thinking"] = {"type": "adaptive", "display": "summarized",
                           "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
    payload["output_config"] = {"effort": "low" if off else effort}


def native_body(body, cache=True):
    system, messages = [], []
    for row in body["messages"]:
        role = row["role"]
        if role in ("system", "developer"):
            system.extend(_blocks(row.get("content")))
            continue
        if role == "tool":
            role = "user"
            blocks = [{"type": "tool_result", "tool_use_id": row["tool_call_id"], "content": list(_blocks(row.get("content"))) or ""}]
        elif role == "assistant":
            blocks = _answer_blocks(row)
            for call in row.get("tool_calls") or []:
                fn = call["function"]
                blocks.append({"type": "tool_use", "id": call["id"], "name": fn["name"], "input": _arguments(fn.get("arguments"))})
        else:
            blocks = list(_blocks(row.get("content")))
        if not blocks:
            continue
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"].extend(blocks)
        else:
            messages.append({"role": role, "content": blocks})
    if messages and messages[-1]["role"] == "assistant":
        # The newer models take no answer begun for them.
        messages.append({"role": "user", "content": [{"type": "text", "text": "Go on from exactly where you stopped."}]})

    limit = body.get("max_tokens") or body.get("max_completion_tokens") or claude.OUTPUT
    payload = {"model": body["model"], "messages": messages, "stream": bool(body.get("stream")),
               "max_tokens": min(limit, claude.output_limit(body["model"]))}
    if cache:
        # One mark moves on with the conversation; one stays at the end of the system prompt (with the
        # tools before it), so a new chat, a subagent or a compacted history still finds that part.
        payload["cache_control"] = dict(EPHEMERAL)
        if system:
            system[-1] = {**system[-1], "cache_control": dict(EPHEMERAL)}
    if system:
        payload["system"] = system
    forced = False
    if body.get("tools"):
        payload["tools"] = [{"name": fn["name"], "description": fn.get("description", ""),
                             "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
                             # A long file arrives as it is written, not in one burst at its end.
                             **({"eager_input_streaming": True} if body.get("stream") else {})}
                            for fn in (tool["function"] for tool in body["tools"])]
        choice = body.get("tool_choice")
        forced = (isinstance(choice, dict) or choice == "required") and claude.may_force_tools(body["model"])
        if isinstance(choice, dict) and forced:
            payload["tool_choice"] = {"type": "tool", "name": choice["function"]["name"]}
        elif choice or body.get("parallel_tool_calls") is False:
            payload["tool_choice"] = {"type": "any" if forced else "none" if choice == "none" else "auto"}
        if body.get("parallel_tool_calls") is False and choice != "none":
            payload["tool_choice"]["disable_parallel_tool_use"] = True
    if body.get("stop"):
        payload["stop_sequences"] = [body["stop"]] if isinstance(body["stop"], str) else body["stop"]
    _think(payload, body, forced)
    return payload


def _thought_id(block):
    if block.get("type") not in ("thinking", "redacted_thinking"):
        return None
    value = block.get("signature") or block.get("data")
    return hashlib.sha256(value.encode()).digest() if isinstance(value, str) and value else None


def _skip_rejected(body, rejected):
    """Only touch the outgoing JSON copy. New signed blocks remain eligible."""
    if not rejected:
        return
    messages = []
    for row in body["messages"]:
        if row["role"] == "assistant":
            row["content"] = [b for b in row["content"] if _thought_id(b) not in rejected]
        if row["content"]:
            messages.append(row)
    body["messages"] = messages


def _without_controls(body, headers):
    if isinstance(body.get("thinking"), dict):
        body["thinking"].pop("block_binding", None)
    for tool in body.get("tools") or []:
        tool.pop("eager_input_streaming", None)
    headers.pop("anthropic-beta", None)


def retry_for_binding(httpx, target, response, rejected):
    """After a prefix mismatch, omit the named block and later dependent thinking.
    Remember only their digests in this worker, never edit the chat or tool history.
    """
    try:
        data = response.json()
    except ValueError:
        return None
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict) or error.get("type") != "invalid_request_error":
        return None
    match = claude.BINDING_ERROR.search(str(error.get("message", "")))
    if not match and "controls" not in rejected and any(name in str(error.get("message", "")) for name in CONTROLS):
        rejected.add("controls")
        body, headers = json.loads(target.content), dict(target.headers)
        _without_controls(body, headers)
        headers.pop("content-length", None)
        return httpx.Request("POST", target.url, headers=headers, json=body, extensions=target.extensions)
    if not match:
        return None
    i, j = map(int, match.groups())
    body = json.loads(target.content)
    rows = body["messages"]
    if i >= len(rows) or rows[i]["role"] != "assistant" or j >= len(rows[i]["content"]):
        return None
    if not _thought_id(rows[i]["content"][j]):
        return None
    invalid = {_thought_id(block) for k, row in enumerate(rows[i:]) if row["role"] == "assistant"
               for block in row["content"][j if k == 0 else 0:]}
    invalid.discard(None)
    _skip_rejected(body, invalid)
    rejected.update(invalid)
    headers = dict(target.headers)
    headers.pop("content-length", None)
    return httpx.Request("POST", target.url, headers=headers, json=body, extensions=target.extensions)


def request_for(httpx, request, rejected=None, *, cache=True):
    if (request.method != "POST" or request.url.path.rstrip("/") != "/v1/chat/completions"
            or not claude.is_anthropic(request.url)):
        return request
    body = native_body(json.loads(request.content), cache)
    _skip_rejected(body, rejected)
    headers = dict(request.headers)
    headers.pop("content-length", None)
    key = headers.pop("authorization", "").removeprefix("Bearer ").strip()
    headers.update(claude.model_headers(key))
    headers["accept-encoding"] = "identity"
    if "block_binding" in (body.get("thinking") or {}):
        headers["anthropic-beta"] = BETA
    if "controls" in (rejected or ()):
        _without_controls(body, headers)
    return httpx.Request("POST", request.url.copy_with(path="/v1/messages"), headers=headers,
                         json=body, extensions=request.extensions)


def _usage(counts):
    read = counts.get("cache_read_input_tokens") or 0
    write = counts.get("cache_creation_input_tokens") or 0
    prompt = (counts.get("input_tokens") or 0) + read + write
    output = counts.get("output_tokens") or 0
    return {"prompt_tokens": prompt, "completion_tokens": output, "total_tokens": prompt + output,
            "prompt_tokens_details": {"cached_tokens": read, "cache_write_tokens": write},
            "cache_creation_input_tokens": write, "cache_read_input_tokens": read}


def _finish(reason):
    return {"tool_use": "tool_calls", "max_tokens": "length", "model_context_window_exceeded": "length"}.get(reason, "stop")


def _call(block, args):
    return {"id": block["id"], "type": "function", "function": {"name": block["name"], "arguments": args}}


def _declined(message):
    """What a declined request says: without it the answer is empty, and reads as a finished task."""
    details = message.get("stop_details") if isinstance(message.get("stop_details"), dict) else {}
    category, words = str(details.get("category") or ""), str(details.get("explanation") or "")
    return {"message": claude.DECLINED + (f" ({category})" if category else "") + (f": {words}" if words else "."), "type": "refusal"}


def completion(message):
    blocks = message["content"]
    reply = {"role": "assistant", "content": "".join(b["text"] for b in blocks if b["type"] == "text")}
    calls = [_call(b, json.dumps(b["input"], ensure_ascii=False)) for b in blocks if b["type"] == "tool_use"]
    if calls:
        reply["tool_calls"] = calls
    thoughts = [b for b in blocks if b["type"] in ("thinking", "redacted_thinking")]
    if thoughts:
        reply.update(reasoning_details=thoughts, reasoning_content="".join(b.get("thinking", "") for b in thoughts))
    return {"id": message["id"], "model": message["model"], "created": 0, "object": "chat.completion",
            "usage": _usage(message["usage"]), "choices": [{"index": 0, "message": reply,
                                                            "finish_reason": _finish(message.get("stop_reason"))}]}


class Events:
    """Native SSE events arrive one block at a time. Usage deltas are cumulative."""

    def __init__(self):
        self.base = {}
        self.counts = {}
        self.tool = -1
        self.thought = None
        self.reason = None
        self.stop = {}
        self.written = 0

    def chunk(self, delta=None, finish=None, **extra):
        choices = [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish}]
        return b"data: " + json.dumps({**self.base, "choices": choices, **extra}, ensure_ascii=False).encode() + b"\n\n"

    def line(self, line):
        if not line.startswith("data:"):
            return
        event = json.loads(line[5:])
        kind = event["type"]
        if kind == "message_start":
            msg = event["message"]
            self.base = {"id": msg["id"], "model": msg["model"], "object": "chat.completion.chunk", "created": 0}
            self.counts.update(msg.get("usage") or {})
            yield self.chunk({"role": "assistant", "content": ""})
        elif kind == "content_block_start":
            block = event["content_block"]
            if block["type"] == "tool_use":
                self.tool += 1
                yield self.chunk({"tool_calls": [{"index": self.tool, **_call(block, "")}]})
            elif block["type"] in ("thinking", "redacted_thinking"):
                self.thought = {**block, AT: self.written}
            elif block["type"] == "text" and block["text"]:
                self.written += len(block["text"])
                yield self.chunk({"content": block["text"]})
        elif kind == "content_block_delta":
            delta = event["delta"]
            if delta["type"] == "text_delta":
                self.written += len(delta["text"])
                yield self.chunk({"content": delta["text"]})
            elif delta["type"] == "input_json_delta":
                yield self.chunk({"tool_calls": [{"index": self.tool, "function": {"arguments": delta["partial_json"]}}]})
            elif delta["type"] == "thinking_delta":
                self.thought["thinking"] += delta["thinking"]
                yield self.chunk({"reasoning_content": delta["thinking"]})
            elif delta["type"] == "signature_delta":
                self.thought["signature"] = delta["signature"]
        elif kind == "content_block_stop" and self.thought is not None:
            yield self.chunk({"reasoning_details": [self.thought]})
            self.thought = None
        elif kind == "message_delta":
            self.counts.update(event.get("usage") or {})
            self.reason = event["delta"].get("stop_reason") or self.reason
            self.stop = event["delta"].get("stop_details") or self.stop
        elif kind == "message_stop" and self.reason == "refusal":
            yield self.chunk(usage=_usage(self.counts))
            yield self.chunk(error=_declined({"stop_details": self.stop}))
        elif kind == "message_stop":
            yield self.chunk({}, _finish(self.reason))
            yield self.chunk(usage=_usage(self.counts))
            yield b"data: [DONE]\n\n"
        elif kind == "error":
            yield self.chunk(error=event["error"])


def response_for(httpx, response, streamed):
    if response.status_code != 200:
        return response
    headers = {k: v for k, v in response.headers.items() if k not in ("content-length", "content-encoding", "transfer-encoding")}
    if not streamed:
        message = response.json()
        if message.get("stop_reason") == "refusal":
            return httpx.Response(400, json={"error": _declined(message)}, headers=headers, request=response.request)
        return httpx.Response(200, json=completion(message), headers=headers, request=response.request)

    class Sync(httpx.SyncByteStream):
        def __iter__(self):
            # The SDK may iterate a second time to drain the connection after [DONE].
            if getattr(self, "started", False):
                return
            self.started = True
            events = Events()
            for line in response.iter_lines():
                yield from events.line(line)

        def close(self):
            response.close()

    class Async(httpx.AsyncByteStream):
        async def __aiter__(self):
            if getattr(self, "started", False):
                return
            self.started = True
            events = Events()
            async for line in response.aiter_lines():
                for chunk in events.line(line):
                    yield chunk

        async def aclose(self):
            await response.aclose()

    stream = Async() if isinstance(response.stream, httpx.AsyncByteStream) else Sync()
    return httpx.Response(200, stream=stream, headers=headers, request=response.request)


def post(httpx, url, key, body, timeout):
    """One whole answer outside a chat's engine, in the Chat Completions form."""
    request, rejected = httpx.Request("POST", url, headers={"Authorization": "Bearer " + key}, json={**body, "stream": False}), set()
    target = request_for(httpx, request, cache=False)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        response = client.send(target)
        retry = retry_for_binding(httpx, target, response, rejected) if response.status_code == 400 else None
        return response_for(httpx, client.send(retry) if retry is not None else response, False)
