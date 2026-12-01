"""Shared streaming of tool-call argument generation (write_file, etc.)."""
from __future__ import annotations

import json
import re
from typing import Any, Iterator

from agent_sim.core.stream import StreamEvent


def _field(tc: Any, key: str, default: Any = None) -> Any:
    if isinstance(tc, dict):
        return tc.get(key, default)
    return getattr(tc, key, default)


def tool_argument_path(arguments: str) -> str:
    match = re.search(r'"(?:path|file_path|filename)"\s*:\s*("(?:\\.|[^"\\])*")', arguments)
    if match:
        try:
            return json.loads(match.group(1))
        except ValueError:
            pass
    return ""


def iter_tool_args_events(
    chunks: list[Any],
    acc: dict[int, dict[str, str]],
) -> Iterator[StreamEvent]:
    """
    Yield tool_args StreamEvents from LangChain tool_call_chunks (args are deltas).

    Providers reuse indices across calls and may repeat the name on every delta.
    A new call ID resets its slot; repeated metadata never drops accumulated JSON.
    """
    for tc in chunks:
        idx = _field(tc, "index", 0)
        if idx is None:
            idx = 0
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            idx = 0

        name = _field(tc, "name", None) or ""
        call_id = str(_field(tc, "id", "") or "")
        args_piece = _field(tc, "args", None) or ""
        if not isinstance(args_piece, str):
            args_piece = str(args_piece) if args_piece else ""

        previous = acc.get(idx, {})
        reset = bool(name and (not previous or
                     (call_id and call_id != previous.get("id")) or
                     (not call_id and name != previous.get("name")) or
                     (not call_id and args_piece.lstrip().startswith("{") and previous.get("args", "").rstrip().endswith("}"))))
        if reset:
            acc[idx] = {"name": str(name), "args": args_piece, "id": call_id}
            slot = acc[idx]
        else:
            slot = acc.setdefault(idx, {"name": "", "args": ""})
            if args_piece:
                slot["args"] += args_piece
            if name:
                slot["name"] = str(name)
            if call_id:
                slot["id"] = call_id

        if not slot["name"] and not slot["args"]:
            continue

        yield StreamEvent(
            type="tool_args",
            payload={
                "name": slot["name"] or "tool",
                "args_partial": slot["args"],
                "delta": args_piece,
                "index": idx,
                "reset": reset,
                "call_id": slot.get("id", ""),
                "path": tool_argument_path(slot["args"]),
            },
        )


def iter_tool_calls_preview(
    tool_calls: list[Any],
    acc: dict[int, dict[str, str]],
) -> Iterator[StreamEvent]:
    """Fallback preview when provider streams tool_calls dicts without chunks."""
    for i, tc in enumerate(tool_calls):
        name = _field(tc, "name", None) or ""
        args = _field(tc, "args", None)
        if isinstance(args, dict):
            try:
                args_str = json.dumps(args, ensure_ascii=False)
            except (TypeError, ValueError):
                args_str = str(args)
        elif args is None:
            args_str = ""
        else:
            args_str = str(args)

        if not name and not args_str:
            continue

        slot = acc.setdefault(i, {"name": "", "args": ""})
        prev = slot["args"]
        prev_name = slot["name"]
        reset = False

        if name and prev_name and name != prev_name:
            reset = True
        elif prev and args_str and not args_str.startswith(prev) and prev != args_str:
            reset = True
        elif name and not prev_name and prev:
            reset = True

        if reset:
            slot["name"] = str(name or prev_name or "tool")
            slot["args"] = args_str
            delta = args_str
        else:
            if name:
                slot["name"] = str(name)
            if len(args_str) <= len(prev):
                continue
            delta = args_str[len(prev) :]
            slot["args"] = args_str

        yield StreamEvent(
            type="tool_args",
            payload={
                "name": slot["name"] or "tool",
                "args_partial": slot["args"],
                "delta": delta,
                "index": i,
                "reset": reset or bool(name and not prev),
                "call_id": str(_field(tc, "id", "") or ""),
                "path": tool_argument_path(slot["args"]),
            },
        )
