"""Find words in every chat: the user's messages, the agent's answers and its tool calls.

Every word of the query must appear in the same piece (a message, or one tool call with its
arguments and result); case does not matter. Runs away from the UI thread over a snapshot of
the chats, so it only reads.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re

from . import points

SNIPPET_BEFORE, SNIPPET_AFTER = 70, 130
PER_CHAT = 6


def _pieces(message, errors_only=False):
    """(kind, tool name, text) for each searchable part of a message; with errors_only, only
    tool calls that failed and error notes."""
    if errors_only:
        for block in message.get("blocks") or []:
            if block.get("type") == "tool" and block.get("state") == "error":
                name = str(block.get("name") or "tool")
                yield "tool", name, f"{name}\n{block.get('result') or ''}"
            elif block.get("type") == "error":
                yield "error", "", str(block.get("text") or "")
        return
    if message.get("role") in {"user", "steering"}:
        yield ("automatic" if message.get("automatic") else message["role"]), "", points.said(message)
        return
    for block in message.get("blocks") or []:
        kind = block.get("type")
        if kind == "content":
            yield "assistant", "", str(block.get("text") or "")
        elif kind == "tool":
            try:
                arguments = json.dumps(block.get("args") or {}, ensure_ascii=False)
            except (TypeError, ValueError):
                arguments = str(block.get("args"))
            name = str(block.get("name") or "tool")
            yield "tool", name, f"{name} {arguments}\n{block.get('result') or ''}"
        elif kind == "error":
            yield "error", "", str(block.get("text") or "")


def _snippet(text, folded, words, kind=""):
    if kind == "assistant":
        # An answer is found by anything in it and shown as it is read, without the marks Markdown puts in it.
        read = bare(text)
        if all(word in read.casefold() for word in words):
            text, folded = read, read.casefold()
    start = min(folded.find(word) for word in words) if words else 0
    left, right = max(0, start - SNIPPET_BEFORE), min(len(text), start + SNIPPET_AFTER)
    piece = re.sub(r"\s+", " ", text[left:right]).strip()
    return ("…" if left else "") + piece + ("…" if right < len(text) else "")


# An answer may hold anything, and the list of bookmarks is made in the app's own thread: each of these goes over a
# line once. What may repeat has a mark of its own between the repeats, and a run of marks is begun at its start only.
FENCE, DASHES = re.compile(r"\s*(?:```|~~~)"), re.compile(r":?-{3,}:?")
CODE = re.compile(r"(?<!`)`+([^`]+)`+")
LEAD = re.compile(r"\s*(?:>\s?)*\s*(?:#{1,6}\s+)?(?:[-*+]\s+(?:\[[ xX]\]\s+)?)?")
LINK = re.compile(r"!?\[([^\[\]\n]*)\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+\"[^\"\n]*\")?\)")
STRONG = re.compile(r"(\*\*|~~|__(?=[^_\n]*\s))(?=\S)((?:(?!\1).)+)(?<=\S)\1(?!\w)")  # __init__ is a name, __two words__ are not
EMPHASIS = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])")


def ruled(line):
    """A line drawn across the text, or the one under a table's head: |---|:---:|, ***, ___."""
    line = line.strip()
    if line[:1] in {"*", "_"}:
        return line.count(line[0]) >= 3 and not line.strip(line[0] + " ")
    return "-" in line and all(map(DASHES.fullmatch, line.replace("|", " ").split()))


def bare(text, limit=0):
    """An answer as one plain line, for a list: its words without the marks Markdown puts around them. What stands in
    `code` is left as it is, so __init__ and **options keep their marks there."""
    lines, code, taken = [], False, 0
    for line in str(text or "").split("\n"):
        if FENCE.match(line):
            code = not code
            continue
        if not code:
            if ruled(line):
                continue
            line = LEAD.sub("", line, count=1)
            parts = CODE.split(LINK.sub(r"\1", line))
            line = "".join(part if number % 2 else EMPHASIS.sub(r"\1", STRONG.sub(r"\2", part)) for number, part in enumerate(parts))
            if line.lstrip().startswith("|"):
                line = " · ".join(cell.strip() for cell in line.strip().strip("|").split("|"))
        lines.append(line)
        taken += len(line)
        if limit and taken > 4 * limit:
            break
    line = " ".join(" ".join(lines).split())
    return line[:limit] if limit else line


def _since(filters):
    value = str((filters or {}).get("since") or "")
    try:
        moment = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    if moment is not None and moment.tzinfo is None:
        moment = moment.astimezone()
    return moment


def _folder(path):
    try:
        return str(Path(path).resolve()).casefold()
    except (OSError, ValueError):
        return str(path or "").casefold()


def search(sessions, query: str, limit: int = 80, filters: dict | None = None) -> dict:
    """filters: bookmarks (only bookmarked messages), errors (only failed tool calls and errors),
    since (an ISO time: messages from then on), folder (only chats in that project folder).
    With a filter on, an empty query lists what the filter keeps."""
    filters = filters or {}
    words = [word for word in str(query or "").casefold().split() if word][:8]
    filtered = bool(filters.get("bookmarks") or filters.get("errors") or filters.get("since") or filters.get("folder"))
    if (not words or sum(map(len, words)) < 2) and not filtered:
        return {"query": query, "results": [], "chats": 0, "more": False}
    since, folder = _since(filters), _folder(filters["folder"]) if filters.get("folder") else ""
    results, chats, more = [], 0, False
    for session in sorted(sessions, key=lambda row: str(row.get("updated") or ""), reverse=True):
        if folder and _folder(session.get("project")) != folder:
            continue
        found = 0
        for agent_id, agent_name, message, kind, tool, text, folded in _hits(session, words, filters, since):
            if found >= PER_CHAT or len(results) >= limit:
                more = True
                break
            found += 1
            results.append({"session_id": session["id"], "title": session.get("title") or "",
                            "project": session.get("project") or "", "updated": session.get("updated") or "",
                            "archived": bool(session.get("archived")), "message_id": message.get("id") or "",
                            "agent_id": agent_id, "agent_name": agent_name, "kind": kind, "tool": tool,
                            "at": message.get("at") or "", "snippet": _snippet(text, folded, words, kind)})
        chats += bool(found)
        if len(results) >= limit and more:
            break
    return {"query": query, "results": results, "chats": chats, "more": more}


def _when(message, session):
    for value in (message.get("at"), session.get("updated")):
        try:
            moment = datetime.fromisoformat(str(value)) if value else None
        except ValueError:
            continue
        if moment is not None:
            return moment if moment.tzinfo else moment.astimezone()
    return None


def _hits(session, words, filters=None, since=None):
    """Matching messages of a chat and of its subagents, one hit per message."""
    filters = filters or {}
    groups = [("", "", session.get("messages") or [])]
    if not filters.get("bookmarks"):
        groups += [(agent_id, str(agent.get("name") or agent_id), agent.get("messages") or [])
                   for agent_id, agent in (session.get("subagents") or {}).items()]
    for agent_id, agent_name, messages in groups:
        for message in list(messages):
            if filters.get("bookmarks") and not message.get("bookmark"):
                continue
            if since is not None:
                moment = _when(message, session)
                if moment is None or moment < since:
                    continue
            for kind, tool, text in _pieces(message, errors_only=bool(filters.get("errors"))):
                folded = text.casefold()
                if all(word in folded for word in words):
                    yield agent_id, agent_name, message, kind, tool, text, folded
                    break
