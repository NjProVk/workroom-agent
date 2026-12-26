"""A chat as the page gets it: what can be seen when it opens, the rest when it is asked for.

A long chat is mostly out of sight: what its steps were given and brought back, the thoughts between
them, the transcripts of its subagents. In a chat of 17 MB the words of the answers are 0.13. So a
step goes with its name, state, times and the line its row shows, and with "held" in place of the
rest: a number that stays the same for as long as the rest does. The page asks for a step when it is
opened (chat_step) and for a subagent's transcript when it is shown (subagent_messages).

The step being written and the calls at work go whole: they are what the next pieces are added to
(Bridge.tail_delta). The chat itself is never changed here: the page gets copies of what is cut.
A step's words go with the user's secrets covered (secret_cover.py).
"""
from __future__ import annotations

import json
import re
import sys

from .services import points

# What a call's row shows of its arguments (transcript.js, updateBlock), and how much of it fits there.
ROW_ARGS = ("path", "file_path", "cmd_command", "command", "url", "query", "title", "description")
ROW_CHARS = 400
# The app's own steps: their rows are written from their arguments, a few numbers and names.
ROW_IS_ARGS = {"compact_context", "subagent_setup", "subagent_question"}
STEPS = {"tool", "thinking"}
_WIDE = re.compile("[\U00010000-\U0010ffff]")


def _escaped(match):
    code = ord(match[0]) - 0x10000
    return f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}"


def to_json(value) -> str:
    """JSON for the page. An emoji makes Python's text four bytes a letter wide, and Qt takes such a
    text many times longer: those letters alone go as escapes, every other as it is."""
    text = json.dumps(value, ensure_ascii=False)
    return _WIDE.sub(_escaped, text) if sys.getsizeof(text) > 3 * len(text) else text


def _row_value(value):
    """An argument as the row can show it: a long one is cut, with a mark that there is more."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    return value if len(text) <= ROW_CHARS else text[:ROW_CHARS] + "…"


def _mark(block, state=0) -> int:
    parts = (block.get(key) for key in ("text", "result", "state", "args", "output", "media", "talk"))
    return hash((state, *(part if isinstance(part, str) else repr(part) for part in parts))) & 0xFFFFFFFF


def _step(block, todos=False, state=0):
    """A step without what is seen only when it is opened."""
    if block["type"] == "thinking":
        return {"type": "thinking", "held": _mark(block)}
    args = block.get("args")
    if not isinstance(args, dict):
        args = {}
    elif not todos and block.get("name") not in ROW_IS_ARGS:
        args = {key: _row_value(args[key]) for key in ROW_ARGS if args.get(key)}
    # talk: what was written to another chat, which stands open in the answer (frontend/talk.js).
    return {**{key: block[key] for key in ("type", "name", "state", "started", "ended", "talk") if key in block}, "args": args, "held": _mark(block, state)}


def messages(rows, main=False, whole=lambda block: block, state=0):
    """Messages with their steps held. main: the chat itself, not a subagent's transcript: the newest
    task list the agent wrote is shown over the message field (workbench.js) and goes whole, and so do
    the newest turn's files, counted under the chat. whole(block): a step that is not held, as the page
    is to have it. state: another number when a held one may look different now."""
    shown, todos, files = [], main, main
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        blocks = row.get("blocks")
        if blocks is None:
            shown.append(points.shown(row))
            continue
        last, held = len(blocks) - 1 if index == len(rows) - 1 else -1, []
        for at in range(len(blocks) - 1, -1, -1):
            block = blocks[at]
            if block.get("type") not in STEPS or at == last or block.get("state") == "running":
                held.append(whole(block))
                continue
            listed = todos and block.get("name") == "todo_write" and block.get("state") != "error" and \
                isinstance((block.get("args") or {}).get("todos"), list)
            held.append(_step(block, listed, state))
            todos = todos and not listed
        row = {**row, "blocks": held[::-1]}
        if row.get("turn_files"):
            if files and not row.get("reverted"):
                files = False
            else:
                row["turn_files"] = {"length": len(row["turn_files"])}  # how many; the page asks for them (turn_files)
        if row.get("variants"):  # an answer's other versions: how many, and what they cost
            row["variants"] = [{key: value for key, value in one.items() if key not in {"blocks", "turn_files", "facts", "memory"}} for one in row["variants"]]
        shown.append(row)
    return shown[::-1]


class PageView:
    """What the page has of the chats it shows. watched: the subagents whose transcripts it asked for;
    they go with the chat from then on, and their news with its news."""
    def __init__(self, cover=None):
        self.watched, self.cover = {}, cover

    def whole(self, session, block):
        """A step with all its words, as the user's screen shows them."""
        return self.cover.block(session, block) if self.cover else block

    def change(self, session, delta):
        """What has changed at the end of a chat (Bridge.tail_delta), its steps as the screen shows them."""
        if delta.get("blocks"):
            delta["blocks"] = [(index, self.whole(session, block)) for index, block in delta["blocks"]]
        if (delta.get("tail") or {}).get("blocks"):
            delta["tail"] = {**delta["tail"], "blocks": [self.whole(session, block) for block in delta["tail"]["blocks"]]}
        return delta

    def rows(self, session, rows, main=False):
        return messages(rows, main, lambda block: self.whole(session, block), self.cover.state() if self.cover else 0)

    def opens(self, identifier=None):
        """The page turns to another chat (None: it starts anew): no transcript is open in it yet."""
        self.watched.pop(identifier, None) if identifier else self.watched.clear()

    def watches(self, session, agent) -> bool:
        return agent in self.watched.get(session["id"], ())

    def chat(self, session):
        agents = {key: {**agent, "messages": self.rows(session, agent.get("messages") or [])} if self.watches(session, key)
                  else {name: value for name, value in agent.items() if name != "messages"}
                  for key, agent in (session.get("subagents") or {}).items()}
        return {**session, "messages": self.rows(session, session["messages"], main=True), **({"subagents": agents} if agents else {})}

    def shown(self, result, chats):
        """An answer to the page: a chat in it goes as the page gets chats."""
        if not isinstance(result, dict):
            return result
        if "messages" in result and chats.get(result.get("id")) is result:
            return self.chat(result)
        inner = result.get("session")
        return {**result, "session": self.chat(inner)} if isinstance(inner, dict) and chats.get(inner.get("id")) is inner else result

    def agent(self, session, key):
        """A subagent's transcript, the page's from now on."""
        agent = (session.get("subagents") or {}).get(key)
        if agent is None:
            raise ValueError("Subagent not found")
        self.watched.setdefault(session["id"], set()).add(key)
        return self.rows(session, agent.get("messages") or [])

    @staticmethod
    def find(session, message, agent=None):
        rows = (session.get("subagents") or {}).get(agent, {}).get("messages") or [] if agent else session["messages"]
        row = next((row for row in rows if row["id"] == message), None)
        if row is None:
            raise ValueError("Message not found")
        return row

    def step(self, session, message, index, agent=None):
        """A step whole."""
        blocks = self.find(session, message, agent).get("blocks") or []
        if not 0 <= index < len(blocks):
            raise ValueError("Step not found")
        return self.whole(session, blocks[index])
