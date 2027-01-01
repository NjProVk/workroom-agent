"""Session journal: tool calls, results, and thoughts.

Always recorded (capped). `--persistent-memory` auto-injects a compact block
into each agent turn. `/recall` injects a fuller dump on the next prompt.
"""
from __future__ import annotations

import re
import time
from typing import Any, AsyncIterator, Iterable

from agent_sim.core.debug import debug, is_debug
from agent_sim.core.stream import StreamEvent
from agent_sim.core.tool_results import event_blocks, result_words

_MAX_TURNS = 50
_THOUGHT_CAP = 8000
_RESULT_CAP = 8000
_CUT = "...[TRUNCATED]"


def _clip(text: str, limit: int) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + _CUT


_CUT_PICTURE = re.compile(r"(\[.*?)\{'type': '(?:image|image_url|input_image)', ", re.S)


def _saved_words(content: str) -> str:
    """A result of a saved journal. Versions up to 0.14.1 kept the letters of a picture in it, cut by _clip: it is named instead."""
    if content.endswith(_CUT):
        if content.startswith('{"is_vision_content": true'):
            return "[Image attachment, not repeated here]"
        cut = _CUT_PICTURE.match(content)
        blocks = event_blocks(cut[1] + "{'type': 'image'}]") if cut else content
        content = blocks if isinstance(blocks, list) else content
    return result_words(content)


def format_tool_cycles(cycles: Iterable[list[dict[str, Any]]], *, last_n: int = 4) -> str:
    """Format stored tool cycles the way recall_past_tools used to."""
    items = list(cycles)
    if not items:
        return "History of past tools is empty. You haven't used any tools yet."

    window = items[-last_n:]
    res = "=== PREVIOUS TOOL RESULTS ===\n"
    for idx, cycle in enumerate(window):
        res += f"\n--- Conversation Turn -{min(last_n, len(items)) - idx} ---\n"
        for t in cycle:
            name = str(t.get("name") or "tool")
            content = str(t.get("content") or "")
            snippet = _clip(content, 5000)
            res += f"Tool: '{name}' | Result: {snippet}\n"
    return res


class WorkingMemory:
    """Per-session journal of thoughts + tool activity."""

    def __init__(self) -> None:
        self.turns: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None
        self._thought_buf: list[str] = []
        self._last_tool_t = 0.0

    def has_content(self) -> bool:
        if self.turns:
            return True
        cur = self._current
        if not cur:
            return False
        return bool(cur.get("tools") or cur.get("thought") or self._thought_buf)

    def begin_turn(self) -> None:
        self.end_turn()
        self._current = {
            "ts": time.time(),
            "thought": "",
            "tools": [],
        }
        self._thought_buf = []
        self._last_tool_t = time.perf_counter()

    def end_turn(self) -> None:
        cur = self._current
        if cur is None:
            return
        if self._thought_buf:
            thought = "".join(self._thought_buf).strip()
            if thought:
                cur["thought"] = _clip(thought, _THOUGHT_CAP)
            self._thought_buf = []
        if cur.get("tools") or cur.get("thought"):
            self.turns.append(cur)
            if len(self.turns) > _MAX_TURNS:
                self.turns = self.turns[-_MAX_TURNS:]
        self._current = None

    def observe(self, event: StreamEvent) -> None:
        if self._current is None:
            self.begin_turn()
        cur = self._current
        assert cur is not None
        et = event.type
        payload = event.payload

        if et == "thinking" and isinstance(payload, str) and payload:
            self._thought_buf.append(payload)
        elif et == "thinking_done":
            if self._thought_buf:
                cur["thought"] = _clip("".join(self._thought_buf).strip(), _THOUGHT_CAP)
                self._thought_buf = []
        elif et == "tool_call" and isinstance(payload, dict):
            name = str(payload.get("name") or "tool")
            args = payload.get("args")
            cur["tools"].append({
                "name": name,
                "args": args if isinstance(args, dict) else {},
                "content": "",
            })
            self._last_tool_t = time.perf_counter()
        elif et == "tool_result" and isinstance(payload, dict):
            name = str(payload.get("name") or "tool")
            content = result_words(payload.get("content") or "")
            tools = cur["tools"]
            for item in reversed(tools):
                if item.get("name") == name and not item.get("content"):
                    item["content"] = _clip(content, _RESULT_CAP)
                    break
            else:
                tools.append({"name": name, "args": {}, "content": _clip(content, _RESULT_CAP)})

    def tool_cycles(self) -> list[list[dict[str, str]]]:
        """Shape expected by the existing recall_past_tools tool."""
        cycles: list[list[dict[str, str]]] = []
        for turn in self.turns:
            cycle = []
            for t in turn.get("tools") or []:
                name = str(t.get("name") or "tool")
                if name == "recall_past_tools":
                    continue
                cycle.append({
                    "name": name,
                    "content": str(t.get("content") or ""),
                })
            if cycle:
                cycles.append(cycle)
        return cycles

    def format_recall(self, *, last_n: int = 8) -> str:
        """Fuller dump for `/recall` (tools + thoughts)."""
        if not self.has_content():
            return "History of past tools is empty. You haven't used any tools yet."

        self.end_turn()
        window = self.turns[-last_n:]
        lines = ["=== RESTORED SESSION MEMORY ==="]
        for idx, turn in enumerate(window):
            lines.append(f"\n--- Turn -{min(last_n, len(self.turns)) - idx} ---")
            thought = str(turn.get("thought") or "").strip()
            if thought:
                lines.append(f"Thought: {_clip(thought, 2000)}")
            tools = turn.get("tools") or []
            if not tools:
                continue
            for t in tools:
                name = str(t.get("name") or "tool")
                args = t.get("args") or {}
                args_s = ""
                if isinstance(args, dict) and args:
                    preview = ", ".join(f"{k}={v!r}" for k, v in list(args.items())[:4])
                    if len(preview) > 240:
                        preview = preview[:240] + "…"
                    args_s = f"({preview})"
                content = _clip(str(t.get("content") or ""), 4000)
                lines.append(f"Tool: '{name}'{args_s}")
                if content:
                    lines.append(f"  Result: {content}")
        return "\n".join(lines)

    def format_prompt_block(self, *, last_n: int = 6) -> str:
        """Compact block auto-injected each turn when `--persistent-memory` is on."""
        if not self.turns:
            return ""
        window = self.turns[-last_n:]
        lines = [
            "[PERSISTENT WORKING MEMORY — facts from earlier in this session. "
            "Prefer these over guesses. Do not repeat the same tool call if the result is already here.]",
        ]
        for idx, turn in enumerate(window):
            lines.append(f"Turn -{min(last_n, len(self.turns)) - idx}:")
            thought = str(turn.get("thought") or "").strip()
            if thought:
                lines.append(f"  Thought: {_clip(thought, 700).replace(chr(10), ' ')}")
            for t in turn.get("tools") or []:
                name = str(t.get("name") or "tool")
                if name in ("recall_past_tools", "user_steering"):
                    continue
                preview = str(t.get("content") or "").replace("\n", " ").strip()
                preview = _clip(preview, 500)
                lines.append(f"  {name}: {preview}" if preview else f"  {name}")
        return "\n".join(lines)

    def to_list(self) -> list[dict[str, Any]]:
        self.end_turn()
        return list(self.turns)

    def load_list(self, items: list[Any]) -> int:
        self.end_turn()
        loaded: list[dict[str, Any]] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            tools_in = item.get("tools") or []
            tools = []
            if isinstance(tools_in, list):
                for t in tools_in:
                    if isinstance(t, dict) and t.get("name"):
                        tools.append({
                            "name": str(t.get("name")),
                            "args": t.get("args") if isinstance(t.get("args"), dict) else {},
                            "content": _saved_words(str(t.get("content") or "")),
                        })
            loaded.append({
                "ts": item.get("ts") or 0,
                "thought": str(item.get("thought") or ""),
                "tools": tools,
            })
        self.turns = loaded[-_MAX_TURNS:]
        return len(self.turns)

    def clear(self) -> None:
        self.turns = []
        self._current = None
        self._thought_buf = []


def attach_text_to_last_human(messages: list, text: str) -> list:
    """Append a per-turn block to the last user message (keeps system prefix cacheable)."""
    text = (text or "").strip()
    if not text or not messages:
        return list(messages)
    block = "\n\n" + text
    out = list(messages)
    last = out[-1]
    content = getattr(last, "content", None)
    cls = type(last)
    name = type(last).__name__
    if name == "HumanMessage" or name.endswith("HumanMessage"):
        if isinstance(content, str):
            out[-1] = cls(content=f"{content}{block}")
        elif isinstance(content, list):
            out[-1] = cls(content=list(content) + [{"type": "text", "text": text}])
        else:
            out[-1] = cls(content=f"{content}{block}")
        return out
    from langchain_core.messages import HumanMessage

    out.append(HumanMessage(content=text))
    return out


def _debug_event(event: StreamEvent, dt: float) -> None:
    et = event.type
    if et in ("thinking", "content", "tool_args", "status", "stats"):
        return
    payload = event.payload
    if et == "tool_call" and isinstance(payload, dict):
        debug(f"tool_call {payload.get('name', '?')}")
        return
    if et == "tool_result" and isinstance(payload, dict):
        name = payload.get("name", "?")
        n = len(str(payload.get("content") or ""))
        debug(f"tool_result {name} ({n} chars, +{dt:.2f}s)")
        return
    if et == "thinking_done":
        debug("thinking_done")
        return
    if et in ("done", "error", "cancelled"):
        extra = ""
        if isinstance(payload, str) and payload:
            extra = f" ({_clip(payload.replace(chr(10), ' '), 120)})"
        debug(f"{et}{extra}")
        return


async def tap_stream(stream: AsyncIterator[StreamEvent], mode: Any) -> AsyncIterator[StreamEvent]:
    """Record working memory + optional debug timings around a model stream."""
    wm = getattr(mode, "working_memory", None)
    if wm is not None and callable(getattr(wm, "begin_turn", None)):
        wm.begin_turn()
    t_ev = time.perf_counter()
    try:
        async for event in stream:
            if is_debug():
                _debug_event(event, time.perf_counter() - t_ev)
                t_ev = time.perf_counter()
            if wm is not None and callable(getattr(wm, "observe", None)):
                wm.observe(event)
            yield event
    finally:
        if wm is not None and callable(getattr(wm, "end_turn", None)):
            wm.end_turn()
        if getattr(mode, "memory", None) is not None:
            from agent_sim.core.session_history import save_session_snapshot
            save_session_snapshot(mode)
