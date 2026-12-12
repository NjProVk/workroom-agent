"""Cache marks for the models that cache only where they are told (Settings -> Experimental).

Most providers behind OpenRouter keep a conversation's beginning in their cache by themselves. Claude
and Qwen (served by Alibaba) do it only when the request carries `cache_control`; without it every
request is read, and paid for, in full. The model's id tells which way: OpenRouter ids begin with
the model's maker (`anthropic/…`, `qwen/…`), and the mark is passed on only to providers that take it.

- Claude: one `cache_control` at the top of the request. The provider puts the mark at the end of
  what it was sent and moves it on with the conversation (Anthropic, Vertex, Bedrock, Azure).
- Qwen: marks on the message blocks themselves. One ends the system prompt (with the tools before
  it, the same in every request of the chat); one ends the newest message, so what the next request
  repeats of this one is read from the cache too.
"""
from __future__ import annotations

from typing import Any

EPHEMERAL = {"type": "ephemeral"}  # five minutes, renewed each time it is read


def cache_style(model: str, host: str | None) -> str | None:
    """"top" (Claude), "blocks" (Qwen) or None: no marks, the provider caches by itself or not at all."""
    from agent_sim.core.config import get_settings, is_openrouter_host

    if not getattr(get_settings(), "prompt_cache_marks", False) or not is_openrouter_host(host or ""):
        return None
    name = str(model or "").strip().lower().lstrip("~")
    if name.startswith("anthropic/"):
        return "top"
    if name.startswith("qwen/"):
        return "blocks"
    return None


def _mark_end(message: dict) -> bool:
    """A mark on the message's last text block; text given as a string becomes one block."""
    content = message.get("content")
    if isinstance(content, str):
        if not content:
            return False
        message["content"] = [{"type": "text", "text": content, "cache_control": dict(EPHEMERAL)}]
        return True
    if isinstance(content, list):
        for index in range(len(content) - 1, -1, -1):
            part = content[index]
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                content = list(content)  # the history's own blocks stay as they are
                content[index] = {**part, "cache_control": dict(EPHEMERAL)}
                message["content"] = content
                return True
    return False


def mark_payload(payload: dict[str, Any], model: str, host: str | None) -> None:
    """Add the cache marks this model needs to a chat request about to be sent (in place)."""
    style = cache_style(model, host)
    if style == "top":
        payload["extra_body"] = {**(payload.get("extra_body") or {}), "cache_control": dict(EPHEMERAL)}
        return
    if style != "blocks":
        return
    messages = [message for message in payload.get("messages") or [] if isinstance(message, dict)]
    system = next((message for message in messages if message.get("role") in ("system", "developer")), None)
    if system is not None:
        _mark_end(system)
    if messages and messages[-1] is not system and messages[-1].get("role") in ("user", "tool"):
        _mark_end(messages[-1])
