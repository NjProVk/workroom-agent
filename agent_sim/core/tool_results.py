"""Persist bulky tool results intact, with bounded model-visible previews.

A result too large for the model is saved whole to a file of the session, and the model gets its
start and the file's path, so nothing is lost and nothing overflows the context. This always
holds; how much stays in the model's hands depends on context compaction:

- compaction on (the thrifty way): a result over its tool's limit (50,000 characters) leaves a
  short preview, and one batch of calls 200,000 characters at most;
- compaction off: a result is whole up to about 20,000 tokens (a quarter of a smaller context
  window), a larger one shows that much of its start, and one batch takes half the window at
  most. Before each model call, results that still do not fit into what is left of the context
  are shown shorter (fit_fresh_results), since nothing else shortens such a conversation.
"""
from __future__ import annotations

import ast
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
# Without context compaction: what one result may take whole (and a larger one shows of its start),
# as characters and as a share of the context window; and the share one batch of calls may take.
IN_HAND_CHARS = 80_000
IN_HAND_SHARE = 0.25
BATCH_SHARE = 0.5
WRAPPER_ROOM = 600  # what the note around the shown part may take
TOOL_SUMMARY_MAX_LENGTH = 50
OLD_TOOL_RESULT_STUB = "[Old tool result content cleared]"
_session_dir: Path | None = None
_lock = threading.RLock()
_persisted: OrderedDict = OrderedDict()


def get_session_dir(create: bool = True) -> Path:
    """This run's own folder. create=False only names it: a console that is opened and left leaves no folder behind."""
    global _session_dir
    with _lock:
        if _session_dir is None:
            from agent_sim.core import paths
            _session_dir = paths.sessions_dir() / uuid.uuid4().hex
        if create:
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


def event_text(content) -> str:
    """A tool's result as the agent's event carries it: text. An MCP tool returns a list of blocks; str() of it is a Python list,
    with quotes, backslash-n for line breaks and the blocks' ids. A list that carries anything but text (an image) stays as it
    was: a host program takes the picture out of it."""
    if isinstance(content, list) and content and all(
            isinstance(block, str) or (isinstance(block, dict) and block.get("type") == "text"
                                       and isinstance(block.get("text"), str)) for block in content):
        return "\n".join(block if isinstance(block, str) else block["text"] for block in content)
    return str(content)


def event_blocks(content):
    """The list with a picture that event_text() wrote as it was; anything else as it came."""
    if isinstance(content, str) and content.startswith("[") and "'type': '" in content:
        try:
            blocks = ast.literal_eval(content)
        except (ValueError, SyntaxError, RecursionError, MemoryError):
            return content  # words that only look like one
        if media_summary(blocks) is not None:
            return blocks
    return content


def _named(block) -> str:
    """A picture in a word, with the address of one that has its own: the model can look there again."""
    link = block.get("image_url") or block.get("url")
    link = link.get("url") if isinstance(link, dict) else link
    at = f": {link}" if isinstance(link, str) and link and not link.startswith("data:") else ""
    return f"[Media attachment{at}, not repeated here]"


def result_words(content, picture: str = "") -> str:
    """What a result says, for a model that is told of it once more: by the journal of past turns, by a recall, by the digest of a
    turn. A picture is only named: its bytes are written in letters, which no model reads, and they crowded out the words.
    picture: what a reader calls one."""
    blocks = event_blocks(content)
    summary = media_summary(blocks)
    if summary is None:
        return event_text(content)
    if isinstance(blocks, list):
        return "\n".join(picture or _named(block) if isinstance(block, dict) and block.get("type") in _MEDIA_TYPES
                         else event_text([block]) for block in blocks)
    return picture or summary[:-1] + ", not repeated here]"  # view_image: with the path of the file


def compressing() -> bool:
    from agent_sim.core.config import get_settings
    return bool(getattr(get_settings(), "context_compression_enabled", False))


def context_chars() -> int:
    """The model's context window in characters, as far as it is known here."""
    from agent_sim.core import run_control
    from agent_sim.core.config import get_settings
    tokens = 0
    for control in (run_control.get_active_control(), run_control._active_control):
        tokens = tokens or int(getattr(control, "ctx_limit", 0) or 0)
    tokens = tokens or int(getattr(get_settings(), "model_context_tokens", 0) or 0) or 32_768
    return tokens * BYTES_PER_TOKEN


def in_hand_limit() -> int:
    """With compaction off: how much of one result reaches the model."""
    return max(2 * PREVIEW_SIZE_BYTES, min(IN_HAND_CHARS, int(context_chars() * IN_HAND_SHARE)))


SAVED = re.compile(r"\A<persisted-output>\nFull output \((\d+) characters\) saved to: ([^\r\n]+)\n")


def _wrap(text: str, path: Path, shown: int) -> str:
    """What the model gets in place of a saved result: where the whole is, and its start."""
    if shown <= PREVIEW_SIZE_BYTES:
        preview = text.encode("utf-8")[:PREVIEW_SIZE_BYTES].decode("utf-8", errors="ignore")
        return (f"<persisted-output>\nFull output ({len(text)} characters) saved to: {path}\n"
                f"Read a targeted part with read_file. Preview:\n{preview}\n</persisted-output>")
    head = text[:shown]
    # Whole lines where a line ends near the cut: the model reads on from the next one.
    cut = head.rfind("\n", int(shown * 0.8))
    whole = cut > 0
    if whole:
        head = head[:cut]
    lines = head.count("\n") + 1
    return (f"<persisted-output>\nFull output ({len(text)} characters) saved to: {path}\n"
            f"Only its start is below: the first {len(head)} characters ({lines} lines). The rest is in the file: read on "
            f"with read_file from line {lines + 1 if whole else lines} (start_column for one very long line), or find what "
            f"you need there with grep_search.\n{head}\n</persisted-output>")


def _shown_less(text: str, shown: int) -> str | None:
    """A result that is in a file of this session already, with less of it shown; None when the
    text only looks like one (a tool may print the tag itself)."""
    found = SAVED.match(text)
    if not found:
        return None
    try:
        path = Path(found.group(2).strip())
        if not path.resolve().is_relative_to((get_session_dir() / "tool-results").resolve()) or not path.is_file():
            return None
        whole = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    return _wrap(whole, path, shown) if len(whole) == int(found.group(1)) else None


def persist_output(content, tool_use_id: str, *, name: str = "tool", force: bool = False,
                   shown: int | None = None) -> str | object:
    """content as the model gets it: itself when it is small enough, else a note with the path
    of the file it was saved to and its start. force: saved even when it is under the limit.
    shown: at most this many characters of it stay in the model's hands."""
    from agent_sim.core.tool_meta import get_tool_meta

    meta = get_tool_meta(name)
    # Hard opt-out prevents recursive Read -> persisted file -> Read chains.
    if meta.max_result_chars == float("inf"):
        return content
    if media_summary(content) is not None:
        if isinstance(content, list):
            media = [block for block in content if isinstance(block, dict) and block.get("type") in _MEDIA_TYPES]
            text_blocks = [block for block in content if block not in media]
            bounded = persist_output(text_blocks, tool_use_id, name=name, force=force, shown=shown)
            if bounded is not text_blocks:
                return [{"type": "text", "text": content_text(bounded)}, *media]
        return content
    text = content_text(content)
    if compressing():
        limit, kept = min(meta.max_result_chars, MAX_TOOL_RESULT_TOKENS * BYTES_PER_TOKEN), PREVIEW_SIZE_BYTES
    else:
        limit = in_hand_limit()
        kept = limit - WRAPPER_ROOM
    if shown is not None:
        kept = max(PREVIEW_SIZE_BYTES, min(kept, int(shown)))
    if text.startswith("<persisted-output>"):
        if len(text) <= PREVIEW_SIZE_BYTES + 2000:
            return content  # as short as it gets
        if not force and len(text) <= limit:
            return content
        again = _shown_less(text, kept)
        if again is not None:
            return again if len(again) < len(text) else content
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
            # The same result asked for again: its file is there, shown as much as asked this time.
            return _wrap(text, cached[0], kept)
        if path.exists():
            path = directory / f"{identifier}-{uuid.uuid4().hex[:8]}.txt"
        path.write_text(text, encoding="utf-8")
    wrapped = _wrap(text, path, kept)
    with _lock:
        _persisted[cache_key] = (path, wrapped)
        while len(_persisted) > 512:
            _persisted.popitem(last=False)
    return wrapped


def _fair_share(sizes, budget: int) -> int:
    """The most each of several results may take so that together they take the budget: the small
    ones stay whole, and what they leave unused is shared by the large ones alike."""
    remaining, left = budget, len(sizes)
    for size in sorted(sizes):
        share = remaining / left
        if size > share:
            return max(PREVIEW_SIZE_BYTES, int(share))
        remaining -= size
        left -= 1
    return max(sizes, default=0)


def bound_tool_message(message, *, force=False, shown=None):
    from langchain_core.messages import ToolMessage

    if not isinstance(message, ToolMessage):
        return message
    content = persist_output(message.content, message.tool_call_id, name=message.name or "tool", force=force, shown=shown)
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

    thrifty = compressing()
    cap = MAX_TOOL_RESULTS_PER_MESSAGE_CHARS if thrifty else max(in_hand_limit(), int(context_chars() * BATCH_SHARE))
    result = list(messages)
    indices = []

    def flush():
        sizes = {i: len(budget_text(result[i].content)) for i in indices}
        total = sum(sizes.values())
        if total <= cap:
            return
        if not thrifty:
            # Compaction off: every result of the batch keeps a fair share of what the batch may take.
            share = _fair_share(list(sizes.values()), cap)
            for i, size in sizes.items():
                if size > share:
                    bounded = bound_tool_message(result[i], force=True, shown=share - WRAPPER_ROOM)
                    if len(budget_text(bounded.content)) < size:
                        result[i] = bounded
            return
        for i in sorted(indices, key=sizes.get, reverse=True):
            if total <= cap:
                break
            bounded = bound_tool_message(result[i], force=True)  # compaction on: a short preview
            if len(budget_text(bounded.content)) >= sizes[i]:
                continue  # as short as it gets already
            result[i] = bounded
            total -= sizes[i] - len(budget_text(bounded.content))

    for i, message in enumerate(result):
        if isinstance(message, ToolMessage):
            result[i] = bound_tool_message(message)
            indices.append(i)
        elif isinstance(message, AIMessage) or indices:
            flush()
            indices = []
    flush()
    return result


def fit_fresh_results(messages, *, ctx_limit, overhead=0, share=0.92):
    """The conversation with its newest tool results shown shorter where it would otherwise not
    fit into the model's context, or None when it fits as it is. Only the results that came since
    the model's last answer are touched (the server has not read them yet, so its cache of what
    came before stays), the largest first, each no shorter than a preview; their whole text is in
    files. For a conversation that nothing else shortens: with context compaction on, the
    compactor does this and more."""
    from langchain_core.messages import AIMessage, ToolMessage
    from agent_sim.core.summarize import measure

    ceiling = int((ctx_limit or 0) * share)
    if ceiling <= 0 or measure(list(messages), overhead) <= ceiling:
        return None
    counted = max((index for index, message in enumerate(messages) if isinstance(message, AIMessage)
                   and (getattr(message, "usage_metadata", None) or {}).get("input_tokens")), default=-1)
    fresh = [index for index in range(counted + 1, len(messages)) if isinstance(messages[index], ToolMessage)]
    out, changed = list(messages), False
    for _ in range(4):
        excess = measure(out, overhead) - ceiling
        if excess <= 0 or not fresh:
            break
        # What the new results may take together, shared fairly; the estimate errs on the short side.
        sizes = {index: len(budget_text(out[index].content)) for index in fresh}
        share = _fair_share(list(sizes.values()), max(0, sum(sizes.values()) - int(excess * BYTES_PER_TOKEN * 1.1) - WRAPPER_ROOM))
        shortened = False
        for index, size in sizes.items():
            if size > share:
                shorter = bound_tool_message(out[index], force=True, shown=share - WRAPPER_ROOM)
                if shorter is not out[index] and len(budget_text(shorter.content)) < size:
                    out[index], changed, shortened = shorter, True, True
        if not shortened:
            break  # nothing left that can be shown shorter
    return out if changed else None
