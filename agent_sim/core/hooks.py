"""Explicit in-process hook points; project JSON hooks contain data, not shell commands."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import inspect
import json
from pathlib import Path
import threading
from typing import Any, Callable

EVENTS = frozenset({"pre_tool_use", "post_tool_use", "pre_compact", "post_compact", "compact_progress", "session_start"})
_callbacks: dict[str, list[Callable]] = {event: [] for event in EVENTS}
_local: ContextVar[dict | None] = ContextVar("agent_hooks", default=None)
_lock = threading.RLock()


def register_hook(event: str, callback: Callable):
    if event not in EVENTS:
        raise ValueError(f"Unknown hook event: {event}")
    with _lock:
        _callbacks[event].append(callback)
    return callback


def unregister_hook(event: str, callback: Callable):
    with _lock:
        if callback in _callbacks.get(event, []):
            _callbacks[event].remove(callback)


@contextmanager
def isolated_hooks(config: dict | None):
    token = _local.set(config or {})
    try:
        yield
    finally:
        _local.reset(token)


def load_hooks(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(key not in EVENTS for key in data):
        raise ValueError("Hook config must map supported event names to hook lists.")
    return data


def _items(event):
    if event not in EVENTS:
        raise ValueError(f"Unknown hook event: {event}")
    with _lock:
        callbacks = list(_callbacks[event])
    local = (_local.get() or {}).get(event, [])
    if not isinstance(local, list):
        local = [local]
    return callbacks + local


def _merge(result: dict, value: Any):
    if value is None:
        return
    if not isinstance(value, dict):
        raise ValueError("A hook must return a mapping or None.")
    behavior = value.get("behavior", value.get("decision"))
    if behavior is not None and behavior not in {"allow", "deny", "ask"}:
        raise ValueError(f"Invalid hook behavior: {behavior}")
    priority = {None: -1, "allow": 0, "ask": 1, "deny": 2}
    if behavior is not None and priority[behavior] >= priority[result.get("behavior")]:
        result["behavior"] = behavior
        result["reason"] = str(value.get("reason", ""))
    updated = value.get("updated_input", value.get("updatedInput"))
    if updated is not None:
        if not isinstance(updated, dict):
            raise ValueError("Hook updated_input must be a mapping.")
        result["updated_input"] = dict(updated)
    # After a call: the text the model reads in place of the tool's own result (a frame around it).
    text = value.get("updated_result")
    if text is not None:
        if not isinstance(text, str):
            raise ValueError("Hook updated_result must be text.")
        result["updated_result"] = text
    # After a call: what the host itself has to say of it, under the result and outside any frame.
    note = value.get("note")
    if note:
        result.setdefault("notes", []).append(str(note))


def _rewritten(payload: dict, result: dict) -> dict:
    """The next hook sees a tool's result as the ones before it left it, so none undoes another."""
    text, message = result.get("updated_result"), payload.get("result")
    if text is None or getattr(message, "content", text) == text or not hasattr(message, "model_copy"):
        return payload
    return {**payload, "result": message.model_copy(update={"content": text})}


def dispatch(event: str, payload: dict) -> dict:
    result = {}
    for callback in _items(event):
        # Copy the observable input: hooks must never mutate the original API request.
        observed = deepcopy(payload)
        if "updated_input" in result:
            for key in ("args", "input", "arguments"):
                if key in observed:
                    observed[key] = deepcopy(result["updated_input"])
        value = callback(observed) if callable(callback) else callback
        if inspect.isawaitable(value):
            if inspect.iscoroutine(value):
                value.close()
            raise TypeError("Async hooks require adispatch().")
        _merge(result, value)
        payload = _rewritten(payload, result)
        if result.get("behavior") == "deny":
            break  # the call will not run: a later hook must not ask the user about it
    return result


async def adispatch(event: str, payload: dict) -> dict:
    result = {}
    for callback in _items(event):
        observed = deepcopy(payload)
        if "updated_input" in result:
            for key in ("args", "input", "arguments"):
                if key in observed:
                    observed[key] = deepcopy(result["updated_input"])
        value = callback(observed) if callable(callback) else callback
        if inspect.isawaitable(value):
            value = await value
        _merge(result, value)
        payload = _rewritten(payload, result)
        if result.get("behavior") == "deny":
            break
    return result


run_hooks = dispatch
