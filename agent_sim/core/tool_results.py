"""Persist bulky tool results intact, with bounded model-visible previews."""
from __future__ import annotations

import json
import hashlib
from collections import OrderedDict
import re
import threading
import uuid
from pathlib import Path

DEFAULT_MAX_RESULT_SIZE_CHARS = 50_000
MAX_TOOL_RESULTS_PER_MESSAGE_CHARS = 200_000
MAX_TOOL_RESULT_TOKENS = 100_000
BYTES_PER_TOKEN = 4
PREVIEW_SIZE_BYTES = 2_000
TOOL_SUMMARY_MAX_LENGTH = 50
OLD_TOOL_RESULT_STUB = "[Old tool result content cleared]"
_session_dir: Path | None = None
_lock = threading.RLock()
_persisted: OrderedDict = OrderedDict()


def get_session_dir() -> Path:
    global _session_dir
    with _lock:
        if _session_dir is None:
            from agent_sim.core import paths
            _session_dir = paths.sessions_dir() / uuid.uuid4().hex
        _session_dir.mkdir(parents=True, exist_ok=True)
        return _session_dir


def set_session_dir(path: Path | None) -> None:
    """This run's own folder; None starts a new one under paths.sessions_dir() on next use."""
    global _session_dir
    with _lock:
        _session_dir = Path(path).resolve() if path is not None else None
        _persisted.clear()


def content_text(content) -> str:
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)


_MEDIA_TYPES = {"image", "image_url", "input_image", "audio", "input_audio", "video"}


def media_summary(content) -> str | None:
    """Binary image/audio transports are not plain-text context or log output."""
    if isinstance(content, str) and '"is_vision_content"' in content:
        try:
            data = json.loads(content)
            if isinstance(data, dict) and data.get("is_vision_content"):
                return "[Image attachment: " + str(data.get("url", "image")) + "]"
        except (ValueError, TypeError):
            pass
    if isinstance(content, list) and any(isinstance(block, dict) and block.get("type") in _MEDIA_TYPES for block in content):
        text = [block for block in content if not isinstance(block, dict) or block.get("type") not in _MEDIA_TYPES]
        return content_text(text) + "\n[Media attachment]"
    return None


def budget_text(content) -> str:
    summary = media_summary(content)
    return summary if summary is not None else content_text(content)


def persist_output(content, tool_use_id: str, *, name: str = "tool", force: bool = False) -> str | object:
    from agent_sim.core.tool_meta import get_tool_meta

    meta = get_tool_meta(name)
    # Hard opt-out prevents recursive Read -> persisted file -> Read chains.
    if meta.max_result_chars == float("inf"):
        return content
    if media_summary(content) is not None:
        if isinstance(content, list):
            media = [block for block in content if isinstance(block, dict) and block.get("type") in _MEDIA_TYPES]
            text_blocks = [block for block in content if block not in media]
            bounded = persist_output(text_blocks, tool_use_id, name=name, force=force)
            if bounded is not text_blocks:
                return [{"type": "text", "text": content_text(bounded)}, *media]
        return content
    text = content_text(content)
    if text.startswith("<persisted-output>") and len(text) <= PREVIEW_SIZE_BYTES + 2000:
        return content
    limit = min(meta.max_result_chars, MAX_TOOL_RESULT_TOKENS * BYTES_PER_TOKEN)
    if not force and len(text) <= limit:
        return content
    directory = get_session_dir() / "tool-results"
    directory.mkdir(parents=True, exist_ok=True)
    identifier = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(tool_use_id))[:100] or uuid.uuid4().hex
    cache_key = (str(directory), identifier, hashlib.sha256(text.encode("utf-8")).hexdigest())
    # A call ID may recur in a restored or delegated conversation. Never overwrite its evidence.
    path = directory / f"{identifier}.txt"
    with _lock:
        cached = _persisted.get(cache_key)
        if cached is not None and cached[0].is_file():
            _persisted.move_to_end(cache_key)
            return cached[1]
        if path.exists():
            path = directory / f"{identifier}-{uuid.uuid4().hex[:8]}.txt"
        path.write_text(text, encoding="utf-8")
    preview = text.encode("utf-8")[:PREVIEW_SIZE_BYTES].decode("utf-8", errors="ignore")
    wrapped = (f"<persisted-output>\nFull output ({len(text)} characters) saved to: {path}\n"
               f"Read a targeted part with read_file. Preview:\n{preview}\n</persisted-output>")
    with _lock:
        _persisted[cache_key] = (path, wrapped)
        while len(_persisted) > 512:
            _persisted.popitem(last=False)
    return wrapped


def bound_tool_message(message, *, force=False):
    from langchain_core.messages import ToolMessage
    from agent_sim.core.config import get_settings

    if not isinstance(message, ToolMessage) or not getattr(get_settings(), "context_compression_enabled", False):
        return message
    content = persist_output(message.content, message.tool_call_id, name=message.name or "tool", force=force)
    if content is message.content:
        return message
    return message.model_copy(update={"content": content})


def bound_result(result):
    """Also handle Command results without discarding their state updates or artifacts."""
    from langgraph.types import Command

    if isinstance(result, Command) and isinstance(result.update, dict):
        update = dict(result.update)
        if "messages" in update:
            messages = update["messages"]
            update["messages"] = [bound_tool_message(m) for m in messages] if isinstance(messages, list) else bound_tool_message(messages)
        from dataclasses import replace
        return replace(result, update=update)
    return bound_tool_message(result)


def bound_message_batch(messages):
    """Enforce the aggregate limit for each AI tool-call batch, preserving Read's opt-out."""
    from langchain_core.messages import AIMessage, ToolMessage
    from agent_sim.core.config import get_settings
    if not getattr(get_settings(), "context_compression_enabled", False):
        return list(messages)

    result = list(messages)
    indices = []

    def flush():
        total = sum(len(budget_text(result[i].content)) for i in indices)
        for i in sorted(indices, key=lambda j: len(budget_text(result[j].content)), reverse=True):
            if total <= MAX_TOOL_RESULTS_PER_MESSAGE_CHARS:
                break
            old = result[i]
            bounded = bound_tool_message(old, force=True)
            result[i] = bounded
            total -= len(budget_text(old.content)) - len(budget_text(bounded.content))

    for i, message in enumerate(result):
        if isinstance(message, ToolMessage):
            result[i] = bound_tool_message(message)
            indices.append(i)
        elif isinstance(message, AIMessage) or indices:
            flush()
            indices = []
    flush()
    return result
