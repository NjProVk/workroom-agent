"""The chats as this console has them: a row for each, and the open one whole.

The app sends the open chat's news as what has changed since the last (Bridge.publish_dirty), the way it does for its page, and
of the others only their rows. A piece that does not fit what is here means that something was missed: the chat is asked for anew.
"""
from __future__ import annotations


def add_tail(owner: dict, change: dict) -> bool:
    """The end of a transcript, as it is now (Bridge.tail_delta). False: it does not fit what is here."""
    messages, tail, count = owner["messages"], change.get("tail"), change.get("message_count")
    if tail is None:
        return count == len(messages)
    same = bool(messages) and messages[-1]["id"] == tail["id"]
    if "block_count" in change:
        if not same or "blocks" not in messages[-1] or count != len(messages):
            return False
        blocks = messages[-1]["blocks"][:change["block_count"]]
        for index, block in change["blocks"]:
            if "append" in block:
                if index >= len(blocks):
                    return False
                blocks[index] = {**blocks[index], "text": blocks[index]["text"] + block["append"]}
            elif index < len(blocks):
                blocks[index] = block
            elif index == len(blocks):
                blocks.append(block)
            else:
                return False
        messages[-1] = {**tail, "blocks": blocks}
        return True
    if same and count == len(messages):
        messages[-1] = tail
    elif count == len(messages) + 1:
        messages.append(tail)
    else:
        return False
    return True


class Chats:
    def __init__(self, rows=()):
        self.rows = {row["id"]: row for row in rows}
        self.open: dict | None = None

    def show(self, chat: dict | None) -> None:
        self.open = chat
        if chat:
            self.keep_row(chat)

    def keep_row(self, chat: dict) -> None:
        row = {**self.rows.get(chat["id"], {}), **{key: chat[key] for key in ROW if key in chat}}
        if "asks" not in chat:  # a chat asked for comes as it is kept; its news say these two themselves (Bridge.summary)
            row["asks"] = bool(chat.get("question"))
            row["agents_running"] = sum(agent.get("status") == "running" for agent in (chat.get("subagents") or {}).values())
        self.rows[chat["id"]] = row

    def take(self, event: dict) -> str:
        """What the news changed: "open" (the open chat), "rows" (the list), "lost" (the open chat has to be asked for anew), or ""."""
        kind, payload = event.get("type"), event.get("payload")
        if kind == "session_summary":
            self.rows[payload["id"]] = payload
            return "rows"
        if kind == "session_gone":
            self.rows.pop(payload, None)
            return "rows"
        if kind not in {"session", "session_delta"}:
            return ""
        if self.open is None or self.open["id"] != payload["id"]:
            self.keep_row(payload)
            return "rows"
        if kind == "session":
            self.open = payload
        elif not self.merge(payload):
            return "lost"
        self.keep_row(self.open)
        return "open"

    def merge(self, delta: dict) -> bool:
        base = {**self.open, "messages": list(self.open.get("messages") or [])}
        fields = {key: value for key, value in delta.items() if key not in TRANSCRIPT}
        turns = {turn["id"]: turn for turn in [*(base.get("timeline") or []), *(delta.get("timeline_turns") or [])]}
        if "timeline_ids" in delta:
            fields["timeline"] = [turns[one] for one in delta["timeline_ids"] if one in turns]
        fits = add_tail(base, delta)
        agents = dict(base.get("subagents") or {})
        for name, change in (delta.get("agents") or {}).items():
            agent = agents[name] = {**agents.get(name, {}), **{key: value for key, value in change.items() if key not in TRANSCRIPT}}
            if "message_count" in change:  # else its transcript was not asked for
                agent["messages"] = list(agent.get("messages") or [])
                fits = add_tail(agent, change) and fits
        if fits:
            self.open = {**base, **fields, "subagents": agents}
        return fits


# What a delta carries of a transcript; the rest of it are the chat's own fields.
TRANSCRIPT = {"message_count", "tail", "block_count", "blocks", "agents", "timeline_turns", "timeline_ids"}
# What the list shows of a chat (SUMMARY_KEYS of bridge.py, and what Bridge.summary counts).
ROW = ("id", "title", "description", "project", "workspace_id", "pinned", "archived", "status", "created", "updated", "source", "parent_id",
       "temporary", "background_running", "unread", "holds", "agents_running", "asks", "worktree")
