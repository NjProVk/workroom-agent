"""Parse OpenRouter (and LangChain) reasoning deltas + prompt-cache usage."""
from __future__ import annotations

from agent_sim.core.i18n import t

import uuid
from typing import Any


def _as_int(val: Any) -> int:
    try:
        n = int(val or 0)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def _reasoning_details_text(details: Any) -> list[str]:
    if not isinstance(details, list):
        return []
    out: list[str] = []
    for item in details:
        if isinstance(item, str) and item:
            out.append(item)
            continue
        if not isinstance(item, dict):
            text = getattr(item, "text", None) or getattr(item, "reasoning", None)
            if isinstance(text, str) and text:
                out.append(text)
            continue
        for key in ("text", "reasoning", "content"):
            val = item.get(key)
            if isinstance(val, str) and val:
                out.append(val)
                break
    return out


def _block_reasoning(block: Any) -> list[str]:
    if isinstance(block, dict):
        btype = str(block.get("type") or "")
        if btype in ("reasoning", "thinking", "reasoning.text"):
            for key in ("text", "reasoning", "thinking"):
                val = block.get(key)
                if isinstance(val, str) and val:
                    return [val]
        nested = block.get("reasoning_details")
        if nested:
            return _reasoning_details_text(nested)
        return []
    btype = str(getattr(block, "type", "") or "")
    if btype in ("reasoning", "thinking", "reasoning.text"):
        for attr in ("text", "reasoning", "thinking"):
            val = getattr(block, attr, None)
            if isinstance(val, str) and val:
                return [val]
    return []


def extract_reasoning_delta(msg: Any) -> str:
    """Native thinking text from an OpenRouter / LangChain chunk (not llama <think> tags)."""
    parts: list[str] = []
    kwargs = getattr(msg, "additional_kwargs", None) or {}
    if not isinstance(kwargs, dict):
        kwargs = {}

    for key in ("reasoning_content", "reasoning"):
        val = kwargs.get(key)
        if isinstance(val, str) and val:
            parts.append(val)
        elif isinstance(val, dict):
            for inner in ("text", "content", "reasoning"):
                inner_val = val.get(inner)
                if isinstance(inner_val, str) and inner_val:
                    parts.append(inner_val)
                    break

    parts.extend(_reasoning_details_text(kwargs.get("reasoning_details")))

    content = getattr(msg, "content", None)
    if isinstance(content, list):
        for block in content:
            parts.extend(_block_reasoning(block))

    content_blocks = getattr(msg, "content_blocks", None)
    if content_blocks:
        for block in content_blocks:
            parts.extend(_block_reasoning(block))

    seen: list[str] = []
    out: list[str] = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
            out.append(part)
    return "".join(out)


def extract_prompt_cache_tokens(msg: Any) -> tuple[int, int]:
    """Return (cached_read, cache_write) from LangChain / OpenRouter usage payloads."""
    cached = 0
    written = 0

    usage_meta = getattr(msg, "usage_metadata", None) or {}
    if isinstance(usage_meta, dict):
        details = usage_meta.get("input_token_details") or {}
        if isinstance(details, dict):
            cached = max(
                cached,
                _as_int(details.get("cache_read")),
                _as_int(details.get("cached")),
                _as_int(details.get("cached_tokens")),
            )
            written = max(
                written,
                _as_int(details.get("cache_creation")),
                _as_int(details.get("cache_write")),
                _as_int(details.get("cache_creation_tokens")),
            )

    resp = getattr(msg, "response_metadata", None) or {}
    if not isinstance(resp, dict):
        resp = {}
    token_usage = resp.get("token_usage") or resp.get("usage") or {}
    if isinstance(token_usage, dict):
        ptd = token_usage.get("prompt_tokens_details") or {}
        if isinstance(ptd, dict):
            cached = max(
                cached,
                _as_int(ptd.get("cached_tokens")),
                _as_int(ptd.get("cached")),
                _as_int(ptd.get("cache_read_tokens")),
            )
            written = max(
                written,
                _as_int(ptd.get("cache_write_tokens")),
                _as_int(ptd.get("cache_creation_tokens")),
            )
        cached = max(
            cached,
            _as_int(token_usage.get("cache_read_input_tokens")),
            _as_int(token_usage.get("cached_tokens")),
        )
        written = max(
            written,
            _as_int(token_usage.get("cache_creation_input_tokens")),
            _as_int(token_usage.get("cache_write_input_tokens")),
        )

    return cached, written


def format_cache_stats_suffix(stats: dict[str, Any]) -> str:
    """Footer fragment when cached_tok is present (OpenRouter). Empty otherwise."""
    if "cached_tok" not in stats:
        return ""
    cached = int(stats.get("cached_tok") or 0)
    write = int(stats.get("cache_write_tok") or 0)
    in_tok = int(stats.get("in_tok") or 0)
    if cached > 0:
        if in_tok:
            pct = min(100.0, 100.0 * cached / in_tok)
            return "  |  " + t("cache.hitShare", tokens=cached, share=f"{pct:.0f}")
        return "  |  " + t("cache.hit", tokens=cached)
    if write > 0:
        return "  |  " + t("cache.missWrite", tokens=write)
    return "  |  " + t("cache.miss")


# A host program that keeps a chat across engine starts names the chat's id here (a random one of
# its own, never the chat's title or words): OpenRouter keeps the chat with the provider that has
# it in its cache, and an engine started again does not begin a new one.
SESSION_ENV = "AGENT_SIM_OPENROUTER_SESSION"


def new_openrouter_session_id() -> str:
    import os
    import re

    fixed = os.environ.get(SESSION_ENV, "").strip()
    if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", fixed):
        return fixed
    return f"agent-sim-{uuid.uuid4().hex}"


# What a turn puts at the end of the user's message, kept with it in the history (the plan, the
# working memory): not the user's own words, so summaries and edits leave them out.
TURN_BLOCKS = ("\n\n## EXECUTION PHASE\n", "\n\n[PERSISTENT WORKING MEMORY")


def user_words(text: str) -> str:
    """A user message without what the turn added at its end."""
    text = str(text or "")
    for mark in TURN_BLOCKS:
        text = text.split(mark, 1)[0]
    return text


def attach_plan_to_last_human(messages: list, plan: str) -> list:
    """Put the per-turn plan on the last user message so the system prefix stays cacheable."""
    plan = (plan or "").strip()
    if not plan or not messages:
        return list(messages)

    block = (
        "\n\n## EXECUTION PHASE\n"
        "You must now execute the plan below.\n"
        f"<plan>\n{plan}\n</plan>"
    )
    out = list(messages)
    last = out[-1]
    content = getattr(last, "content", None)
    cls = type(last)
    name = type(last).__name__
    if name == "HumanMessage" or name.endswith("HumanMessage"):
        if isinstance(content, str):
            out[-1] = cls(content=f"{content}{block}")
        elif isinstance(content, list):
            out[-1] = cls(content=list(content) + [{"type": "text", "text": block.strip()}])
        else:
            out[-1] = cls(content=f"{content}{block}")
        return out

    from langchain_core.messages import HumanMessage

    out.append(HumanMessage(content=block.strip()))
    return out


def extract_tokens(msg: Any) -> tuple[int, int]:
    """(input, output) tokens a message chunk reports: OpenAI-style usage or Ollama's eval counts."""
    i_tok, o_tok = 0, 0
    usage = getattr(msg, "usage_metadata", None)
    if usage:
        i_tok = usage.get("input_tokens", 0) or 0
        o_tok = usage.get("output_tokens", 0) or 0
    response = getattr(msg, "response_metadata", None)
    if response:
        i_tok = max(i_tok, response.get("prompt_eval_count", 0) or 0)
        o_tok = max(o_tok, response.get("eval_count", 0) or 0)
    return i_tok, o_tok


class TurnUsage:
    """A turn's token counts. input is the largest prompt seen (the history, not counted again per
    tool step); output adds up; cached/cache_write are the server's prompt-cache figures."""

    def __init__(self):
        self.input = self.output = self.cached = self.cache_write = 0

    def add(self, msg: Any) -> bool:
        """Count a message chunk. True when the prompt size grew (worth showing at once)."""
        i_tok, o_tok = extract_tokens(msg)
        cached, cache_write = extract_prompt_cache_tokens(msg)
        self.cached = max(self.cached, cached)
        self.cache_write = max(self.cache_write, cache_write)
        self.output += o_tok
        if i_tok:
            self.input = max(self.input, i_tok)
        return bool(i_tok)

    def merge(self, data: dict) -> None:
        """A step's figures as {"in", "out", "cached", "cache_write"} (the planning step sends these)."""
        self.input = max(self.input, int(data.get("in") or 0))
        self.output += int(data.get("out") or 0)
        self.cached = max(self.cached, int(data.get("cached") or 0))
        self.cache_write = max(self.cache_write, int(data.get("cache_write") or 0))
