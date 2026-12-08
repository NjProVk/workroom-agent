"""Settings -> Experimental: a compaction's summary asked in the chat's own conversation.

The engine's usual way gives the model the older history as a conversation of its own, which the
model server reads from its first token, and which takes the chat's place in a server that holds
one conversation at a time. Here the model is asked at the end of the request the chat made last:
the same system prompt, tools, settings and messages, then one message that asks for the summary.
A server with the conversation in its cache reads only that message, and the chat's cache stays.

Whenever this does not apply (no room left in the context, a subagent's conversation, a new
engine) or does not work (a tool call instead of a summary, an error), nothing is returned and
the engine writes the summary its usual way. What came of it is kept for the compaction's step in
the chat (CompactionView)."""
from __future__ import annotations

import asyncio
import json
import time

LEAD = ("[Context compaction by the app, not a message from the user.] The context is almost full, and the earlier "
        "part of this conversation is about to be replaced by a handoff summary that you will read in its place. "
        "Write that summary now, as your whole reply: plain text, no tool calls, nothing before it and nothing "
        "after it.\n\n")
# Tokens left free beside the summary, and what a model that reasons may spend before it writes.
MARGIN, THINK_ROOM = 512, 2048


def wire_text(content):
    """The text of a message as a request carries it: a string, or the text parts of a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text") or "") if isinstance(part, dict) else str(part) for part in content)
    return "" if content is None else str(content)


def covers(messages, older):
    """Whether the request holds the history that is being summarized: the newest words of the
    user in that history are in it. They are not when the request was another conversation's."""
    asked = next((message for message in reversed(older or []) if getattr(message, "type", "") == "human"), None)
    text = wire_text(getattr(asked, "content", "")).strip() if asked is not None else ""
    if not text:
        return True
    return any(row.get("role") == "user" and text[:400] in wire_text(row.get("content")) for row in messages
               if isinstance(row, dict))


def continued(messages, answer, instruction):
    """The request's messages, the answer the model gave to them when it wrote one, and the
    instruction last. After a message of the user it joins that message: two of them in a row are
    refused by some chat templates, and added at its end it leaves the cached text before it alone."""
    rows = [dict(row) if isinstance(row, dict) else row for row in messages]
    if answer:
        rows.append({"role": "assistant", "content": answer})
    last = rows[-1] if rows else None
    if isinstance(last, dict) and last.get("role") == "user" and isinstance(last.get("content"), str):
        last["content"] = last["content"] + "\n\n" + instruction
    elif isinstance(last, dict) and last.get("role") == "user" and isinstance(last.get("content"), list):
        last["content"] = [*last["content"], {"type": "text", "text": instruction}]
    else:
        rows.append({"role": "user", "content": instruction})
    return rows


class CacheSummary:
    def __init__(self, worker):
        self.worker = worker
        self.enabled = False
        # What the last compaction's summary came to: {"used": True, "prompt", "cached", "fresh"} or
        # {"used": False, "reason"}; None when this way was not tried at all.
        self.outcome = None

    def install(self):
        from agent_sim import embed
        embed.set_summary_writer(self.write)

    def take(self):
        outcome, self.outcome = self.outcome, None
        return outcome

    def skip(self, reason):
        self.outcome = {"used": False, "reason": str(reason)[:200]}
        return None

    async def write(self, *, rules, budget, ctx_limit=0, older=None, progress=None):
        """The summary's text, or None for the engine's usual way."""
        self.outcome = None
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        if not self.enabled or CURRENT_SUBAGENT.get() is not None:
            return None  # a subagent's conversation is not the one the chat's last request holds
        try:
            return await self.ask(str(rules), int(budget), int(ctx_limit or 0), older or [], progress)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            return self.skip(f"{type(error).__name__}: {error}")

    def held(self):
        """Tokens the chat's conversation takes on the server: its count after the last call, or
        the app's own meter where the server gave none."""
        worker = self.worker
        if worker.cache_held:
            return int(worker.cache_held)
        meter = getattr(worker, "meter", None)
        return int(meter.used) if meter is not None and meter.used else 0

    async def ask(self, rules, budget, ctx_limit, older, progress):
        import httpx
        from agent_sim.core.summarize import SUMMARIZING, count_tokens
        from sim_gui.engine import model_gate
        from sim_gui.services.goals import strip_thinking
        last = dict(model_gate.LAST_MAIN)
        body = last.get("body")
        if not isinstance(body, dict) or not body.get("messages") or not last.get("url"):
            return self.skip("this engine has not asked the chat's model anything yet")
        if not covers(body["messages"], older):
            return self.skip("the chat's last request is not the conversation being compacted")
        instruction = LEAD + rules
        room = budget + (THINK_ROOM if self.worker.options.get("use_think") else 0)
        held, need = self.held(), count_tokens(instruction) + room + MARGIN
        if not held:
            return self.skip("the size of the conversation on the server is not known")
        if ctx_limit and held + need > ctx_limit:
            return self.skip(f"no room left in the context: {held} of {ctx_limit} tokens held, {need} more needed")
        request = {**body, "messages": continued(body["messages"], strip_thinking(last.get("answer") or "").strip(), instruction),
                   "stream": True, "temperature": 0.2, "max_tokens": room}
        if "max_completion_tokens" in request:
            request["max_completion_tokens"] = room
        silence = int(self.worker.options.get("model_silence_timeout", 600) or 0)
        parts, usage, called, told = [], None, False, 0.0
        token = SUMMARIZING.set(True)  # the app's own reading: not the chat's answer, usage or last request
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(silence or None, connect=20)) as client:
                async with client.stream("POST", last["url"], json=request, headers=last.get("headers") or {}) as response:
                    if response.status_code != 200:
                        detail = (await response.aread()).decode("utf-8", "replace")
                        return self.skip(f"HTTP {response.status_code}: {detail[:120]}")
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            event = json.loads(data)
                        except ValueError:
                            continue
                        usage = model_gate.usage_of(event) or usage
                        for choice in event.get("choices") or []:
                            delta = choice.get("delta") or {}
                            called = called or bool(delta.get("tool_calls"))
                            if isinstance(delta.get("content"), str):
                                parts.append(delta["content"])
                        if called:
                            break  # it wants a tool, not a summary: no use reading on
                        if progress is not None and time.monotonic() - told > 1.0:
                            told = time.monotonic()
                            await progress({"stage": "writing", "chars": sum(map(len, parts))})
        finally:
            SUMMARIZING.reset(token)
        text = strip_thinking("".join(parts)).strip()
        if called:
            return self.skip("the model called a tool instead of writing the summary")
        if len(text) < 80:
            return self.skip("the model wrote no summary")
        self.outcome = {"used": True, **{key: (usage or {}).get(key) for key in ("prompt", "cached", "fresh")}}
        return text
