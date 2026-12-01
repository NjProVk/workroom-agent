"""Rebuild complete chats from the archives agent_sim writes for every CLI session.

conversation.json is only the model's compact memory: one user row and one merged
assistant row per turn. The step-by-step truth lives in history.jsonl, so the
transcript comes from there and the snapshot only supplies what the log cannot:
turns restored from an earlier session and answers of modes that do not log.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re

from .store import apply_event
from .transfers import edited_memory, saved_rows, text_content

SESSION_ID = re.compile(r"[0-9a-f]{32}\Z")
INJECTED = "\n\n---\n\nUser message:\n"
TITLE_LENGTH = 75


def archive_roots(engine) -> list[Path]:
    """Where the engine's console keeps its sessions (agent_sim/core/paths.py: home()/sessions):
    the engine's own .agent_sim folder, and AGENT_SIM_HOME or else ~/.agent_sim. Every one that exists."""
    candidates = [Path(engine) / ".agent_sim" / "sessions"]
    chosen = os.environ.get("AGENT_SIM_HOME", "").strip()
    candidates.append((Path(chosen).expanduser() if chosen else Path.home() / ".agent_sim") / "sessions")
    seen, roots = set(), []
    for root in candidates:
        key = os.path.normcase(os.path.abspath(root))
        if key not in seen and root.is_dir():
            seen.add(key)
            roots.append(root)
    return roots


def archive_directories(engine) -> list[Path]:
    return [path for root in archive_roots(engine) for path in root.iterdir() if path.is_dir()]


def session_directory(engine, identifier: str) -> Path:
    if not SESSION_ID.fullmatch(str(identifier)):
        raise ValueError("Invalid CLI session identifier")
    for root in archive_roots(engine):
        if (root / identifier).is_dir():
            return root / identifier
    raise ValueError("The CLI session no longer exists")


def visible_text(value) -> str:
    """Strip recalled-session and skill blocks the engine puts ahead of the user's words."""
    text = text_content(value)
    return text.rsplit(INJECTED, 1)[-1] if INJECTED in text else text


def title_from(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")[:TITLE_LENGTH]


def records(path: Path):
    """Yield log rows. A crash can leave a torn final line; earlier rows stay valid."""
    try:
        with path.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def snapshot(directory: Path):
    try:
        data = json.loads((directory / "conversation.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("messages"), list) else None


def message_of(row):
    message = row.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("data"), dict):
        return None, {}
    return message.get("type"), message["data"]


def snapshot_turns(conversation):
    """Pair each user row with the assistant text that answered it."""
    turns = []
    for row in saved_rows(conversation or {}):
        role = row.get("role")
        if role in {"user", "human"}:
            turns.append({"user": visible_text(row.get("content")), "assistant": ""})
        elif role in {"assistant", "ai"} and turns:
            text = text_content(row.get("content"))
            turns[-1]["assistant"] = (turns[-1]["assistant"] + "\n\n" + text).strip() if turns[-1]["assistant"] else text
    return turns


def seconds_between(first: str, last: str) -> float:
    try:
        return max(0.0, (datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds())
    except (TypeError, ValueError):
        return 0.0


class Rebuilder:
    def __init__(self, outputs):
        self.outputs = outputs
        self.view = {"messages": [], "stats": {}}
        self.turn_output = self.total = 0
        self.input_tokens = self.output_tokens = 0
        self.elapsed = 0.0
        self.started = self.latest = ""

    def emit(self, kind, payload=None):
        apply_event(self.view, {"type": kind, "payload": payload})

    def begin_user(self, text):
        self.finish_turn()
        self.view["messages"].append({"id": _identifier(), "role": "user", "text": text, "attachments": []})

    def finish_turn(self):
        self.emit("turn_finished")
        if self.started and self.latest:
            self.elapsed += seconds_between(self.started, self.latest)
        self.total += self.input_tokens + self.turn_output
        self.turn_output = 0
        self.started = self.latest = ""

    def assistant_blocks(self):
        last = self.view["messages"][-1] if self.view["messages"] else None
        return last["blocks"] if last and last["role"] == "assistant" and not last.get("complete") else []

    def thinking(self, text):
        if text and text.strip():
            self.emit("thinking", text)

    def content(self, text):
        if text and text.strip():
            self.emit("content", text)

    def tool_result(self, name, args, content, call_id="", failed=False):
        known = any(block["type"] == "tool" and block["state"] == "running"
                    and (block.get("call_id") == call_id if call_id else block["name"] == name)
                    for block in self.assistant_blocks())
        if not known:
            self.emit("tool_call", {"name": name, "args": args, "call_id": call_id})
        self.emit("tool_result", self.outputs.capture({"name": name, "content": content, "call_id": call_id, "failed": failed}))

    def assistant(self, data):
        extra = data.get("additional_kwargs")
        if isinstance(extra, dict):
            self.thinking(text_content(extra.get("reasoning_content") or extra.get("reasoning")))
        content = data.get("content", "")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    if part.get("type") in {"reasoning", "thinking"}:
                        self.thinking(str(part.get("reasoning") or part.get("thinking") or part.get("text") or ""))
                    elif part.get("type") in {"text", "output_text"}:
                        self.content(str(part.get("text", "")))
        else:
            self.content(text_content(content))
        for call in data.get("tool_calls") or []:
            if isinstance(call, dict):
                self.emit("tool_call", {"name": str(call.get("name") or "tool"), "args": call.get("args", {}),
                                        "call_id": str(call.get("id") or "")})
        usage = data.get("usage_metadata")
        if isinstance(usage, dict):
            self.input_tokens = int(usage.get("input_tokens") or 0) or self.input_tokens
            self.output_tokens += int(usage.get("output_tokens") or 0)
            self.turn_output += int(usage.get("output_tokens") or 0)
            self.last_output = int(usage.get("output_tokens") or 0)

    def journal(self, entry):
        """The journal is lossy, but it is all that remains of turns from an older archive."""
        self.thinking(str(entry.get("thought") or ""))
        for call in entry.get("tools") or []:
            if isinstance(call, dict):
                name = str(call.get("name") or "tool")
                self.tool_result(name, call.get("args", {}), call.get("content", ""))

    def stats(self):
        result = {"total_elapsed": round(self.elapsed, 2), "total_tok": self.total}
        if self.input_tokens or self.output_tokens:
            result.update(in_tok=self.input_tokens, out_tok=self.output_tokens,
                          context_used=self.input_tokens + getattr(self, "last_output", 0))
        return result


def _identifier() -> str:
    import uuid
    return uuid.uuid4().hex


def load(directory: Path, outputs, conversation=None) -> dict:
    directory = Path(directory)
    conversation = conversation if conversation is not None else snapshot(directory)
    rows = list(records(directory / "history.jsonl"))
    humans = [visible_text(data.get("content")) for row in rows
              for kind, data in [message_of(row)] if row.get("kind") == "message" and kind == "human"]
    turns = snapshot_turns(conversation)
    journals = [entry for entry in ((conversation or {}).get("working_memory") or []) if isinstance(entry, dict)]
    aligned = len(journals) == len(turns)
    first = next((index for index, turn in enumerate(turns) if humans and turn["user"] == humans[0]), None)
    # Without a match the snapshot was compacted; the log is the better record.
    earlier = turns[:first] if first else ([] if humans else turns)
    following = turns[first:] if first is not None else []
    rebuilder = Rebuilder(outputs)

    for index, turn in enumerate(earlier):
        rebuilder.begin_user(turn["user"])
        if aligned:
            rebuilder.journal(journals[index])
        rebuilder.content(turn["assistant"])

    def close_logged_turn():
        """Modes without step logging only have their answer in the snapshot."""
        if current is not None and not any(block["type"] == "content" for block in rebuilder.assistant_blocks()):
            rebuilder.content(current["assistant"])

    current = None
    for row in rows:
        kind, data = message_of(row)
        if row.get("kind") == "message" and kind == "human":
            close_logged_turn()
            text = visible_text(data.get("content"))
            current = next((turn for turn in following if turn["user"] == text), None)
            if current is not None:
                following = following[following.index(current) + 1:]
            rebuilder.begin_user(text)
            rebuilder.started = rebuilder.latest = str(row.get("at") or "")
        elif row.get("kind") == "message" and kind == "ai":
            rebuilder.assistant(data)
            rebuilder.latest = str(row.get("at") or rebuilder.latest)
        elif row.get("kind") == "tool_result":
            name = str(row.get("name") or data.get("name") or "tool")
            rebuilder.tool_result(name, row.get("args") or {}, data.get("content", ""),
                                  str(data.get("tool_call_id") or ""), data.get("status") == "error")
            rebuilder.latest = str(row.get("at") or rebuilder.latest)
    close_logged_turn()
    rebuilder.finish_turn()
    messages = rebuilder.view["messages"]
    if not messages:
        raise ValueError("This CLI session has no messages to import")
    first_user = next((row["text"] for row in messages if row["role"] == "user"), "")
    memory = conversation if conversation is not None else edited_memory(messages)
    return {"messages": messages, "stats": rebuilder.stats(), "title": title_from(first_user),
            "memory": {**memory, "messages": saved_rows(memory)}}


def summary(directory: Path):
    """Describe an archive without parsing tool payloads, which dominate the log size."""
    title, turns, tools, answers, latest = "", 0, 0, 0, ""
    path = directory / "history.jsonl"
    try:
        with path.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                if '"kind": "tool_result"' in line[:200]:
                    tools += 1
                elif '"type": "ai"' in line[:400]:
                    answers += 1
                elif '"type": "human"' in line[:400]:
                    turns += 1
                    if not title:
                        try:
                            title = title_from(visible_text(json.loads(line)["message"]["data"].get("content")))
                        except (ValueError, KeyError, AttributeError, TypeError):
                            pass
    except OSError:
        return None
    if not title or not (tools or answers or snapshot_has_answer(directory)):
        return None
    try:
        manifest = json.loads((directory / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    return {"id": directory.name, "title": title, "project": str(manifest.get("project", "")),
            "started": str(manifest.get("started_at", "")), "modified": path.stat().st_mtime,
            "turns": turns, "tools": tools}


def snapshot_has_answer(directory: Path) -> bool:
    return any(turn["assistant"] for turn in snapshot_turns(snapshot(directory) or {}))


def list_sessions(engine) -> list[dict]:
    rows = (summary(path) for path in archive_directories(engine) if SESSION_ID.fullmatch(path.name))
    return sorted((row for row in rows if row), key=lambda row: row["modified"], reverse=True)


def find_archive(dump, engine):
    """A /dump file holds only the compact memory; its full log may still be on disk."""
    turns = snapshot_turns(dump)
    if not turns:
        return None
    wanted = turns[-1]["user"]
    for directory in sorted(archive_directories(engine), key=lambda path: path.stat().st_mtime, reverse=True):
        for row in records(directory / "history.jsonl"):
            kind, data = message_of(row)
            if row.get("kind") == "message" and kind == "human" and visible_text(data.get("content")) == wanted:
                return directory
    return None
