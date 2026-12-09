"""Pieces of a turn that need no engine: speed, approval text, context size, carried tool results."""
from __future__ import annotations

import json
import re

# Moved into the engine; the app uses them under the same names (server_probe needs only httpx).
from agent_sim.core.server_probe import (  # noqa: F401
    CONTEXT_KEYS, detect_context, detect_provider, detect_slots, find_number, number,
)


def is_stream_failure(exc):
    """The engine's own test (agent_sim/core/tool_errors.py), loaded only when asked: it brings LangChain."""
    from agent_sim.core.tool_errors import is_stream_failure as engine_test
    return engine_test(exc)


class Speed:
    """Tokens per second while the model streams. Tool runs, approvals and prompt reading
    between two model calls are left out, so a long tool call no longer drags the figure down."""

    GAP = 5.0

    def __init__(self):
        self.chars = 0
        self.active = 0.0
        self.last = None
        self.arguments = {}

    def token(self, now, chars):
        if self.last is not None and now - self.last < self.GAP:
            self.active += now - self.last
        self.last = now
        self.chars += chars

    def event(self, now, kind, payload):
        if kind in {"content", "thinking"}:
            self.token(now, len(str(payload or "")))
        elif kind == "tool_args" and isinstance(payload, dict):
            # Arguments arrive as the text so far; count only what was added.
            key = (payload.get("index"), payload.get("name"))
            length = len(str(payload.get("args_partial") or ""))
            self.token(now, max(0, length - self.arguments.get(key, 0)))
            self.arguments[key] = max(length, self.arguments.get(key, 0))
        elif kind not in {"stats", "status", "telemetry"}:
            self.last = None
            self.arguments = {}

    def rate(self, tokens=None):
        if self.active < 0.5:
            return 0
        return round((self.chars / 4 if tokens is None else tokens) / self.active, 1)


class ContextMeter:
    """How much of the context the chat holds, live. Between two model calls it grows by what
    the model writes and what tools return; each time the server counts (usage at the end of
    a call) the figure is set to the server's number."""

    def __init__(self, start):
        self.base = max(0, int(start or 0))
        self.added = 0.0
        self.synced = False

    def grow(self, tokens):
        self.added += max(0.0, tokens)

    def sync(self, total):
        self.base, self.added, self.synced = int(total), 0.0, True

    @property
    def used(self):
        return round(self.base + self.added)


def step_notice(content):
    """What the reader sees instead of a fake tool: what broke, in one line."""
    text = str(content or "")
    stalled = "StreamChunkTimeoutError" in text or "No streaming chunk received" in text
    match = re.search(r"\(([A-Za-z]+(?:Error|Timeout|Exception)[^)]*)", text) or re.search(r"\n([^\n]+)\n", text)
    detail = (match.group(1) if match else text).strip()[:300]
    if detail.count("(") > detail.count(")"):
        detail += ")"
    return {"key": "stepStalled" if stalled else "stepFailed", "detail": detail}


OPTION = re.compile(r"^\s*([ynar])(?:\s*/\s*\w+)?\s*(?::|—|–|-)\s*(.{6,})$", re.IGNORECASE)
# "· call #12" after the tool's name, in whatever language the engine writes ("· Aufruf #12", "· lần gọi #12").
CALL_ID = re.compile(r"\s*·\s*[^·#\n]{1,24}#\S+")


COMMAND_SHOWN = 4000  # characters of a command a card shows; a longer one says how much is left


def question_view(message, command=None):
    """The engine writes approvals for a console: key legends, reset commands, call ids.
    The card keeps the facts; what each key does becomes the matching button's tooltip.

    command: the command the call will really run, from its own arguments. It is taken out of the
    console text and shown whole as the first fact ("$"): the clean-up below (call ids, the
    /permissions hint, repeated lines) must never hide a line of what will run."""
    text = str(message or "")
    if command:
        command = str(command)
        if command in text:
            text = text.replace(command, "", 1)
        else:  # shown a little differently: its lines go, wherever they stand
            parts = {line.strip() for line in command.splitlines() if line.strip()}
            text = "\n".join(line for line in text.splitlines() if line.strip() not in parts)
    title, lines, options = "", [], {}
    for raw in text.splitlines():
        line = CALL_ID.sub("", raw).strip()
        if not line or "/permissions" in line:
            continue
        pieces = [piece.strip() for piece in line.split(" · ")]
        if all(OPTION.match(piece) for piece in pieces):
            for piece in pieces:
                key, text = OPTION.match(piece).groups()
                key, text = key.lower(), text.strip().rstrip(".")
                if len(text) > len(options.get(key, "")):
                    options[key] = text[:1].upper() + text[1:]
            continue
        if not title:
            title = line
        elif line not in lines and line != title:
            lines.append(line)
    rows, notes = [], []
    for line in lines:
        key, separator, value = line.partition(": ")
        if not separator:  # Chinese and Japanese write a full-width colon with no space
            key, separator, value = line.partition("：")
        if separator and value and 0 < len(key) <= 32:
            rows.append([key, value])
        else:
            notes.append(line)
    if command:
        shown = command if len(command) <= COMMAND_SHOWN else command[:COMMAND_SHOWN] + f"\n… (+{len(command) - COMMAND_SHOWN})"
        rows.insert(0, ["$", shown])
    return {"title": title, "rows": rows, "notes": notes, "options": options}


def call_command(call):
    """The command a call runs, from its arguments; None for other tools."""
    if not isinstance(call, dict):
        return None
    args = call.get("args") or {}
    value = args.get("cmd_command", args.get("command"))
    return str(value) if isinstance(value, str) and value.strip() else None


def tool_digest(calls, budget):
    """The previous turn's tool calls and results, cut to fit the budget evenly."""
    if not calls or budget < 500:
        return ""
    share = max(400, budget // len(calls))
    parts = []
    for call in calls:
        arguments = json.dumps(call.get("args") or {}, ensure_ascii=False, default=str)
        if len(arguments) > 600:
            arguments = arguments[:600] + "…"
        result = str(call.get("result") or "")
        if len(result) > share:
            result = result[:share] + f"\n… ({len(result) - share} more characters)"
        parts.append(f"### {call.get('name', 'tool')} {arguments}\n{result or '(no result)'}")
    text = "\n\n".join(parts)
    return text if len(text) <= budget else text[:budget] + "\n… (cut)"
