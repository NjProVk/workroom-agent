"""Whose the changes in a project's folder are. What a chat's folder has changed since the chat began is compared with its first state
(changes.py), whoever did it; here a chat's own changes are told from those of another chat, of the user and of other programs."""
from __future__ import annotations

import os
from datetime import datetime

COMMANDS = {"run_command", "terminal_run"}
WRITES = {"edit_file", "write_file", "multi_edit", "apply_patch", "delete_file", "create_directory"}
READ_ONLY_SERVERS = ("mcp__network__", "mcp__browser__")  # tools of other servers may write anywhere, and nobody notes where
SUMS = ("added", "removed", "chars_added", "chars_removed")


def key(project: str, path: str) -> str:
    """A file by its place in the project, one for every way to write it. "": it is not in the project."""
    try:
        said = os.path.relpath(os.path.join(project, path), project).replace("\\", "/")
    except ValueError:
        return ""  # on another disk
    return "" if said == ".." or said.startswith("../") else os.path.normcase(said).replace("\\", "/")


def tools(message) -> list[dict]:
    return [block for block in message.get("blocks") or [] if block.get("type") == "tool"]


def told(session) -> bool:
    """Whether every answer of the chat says what it changed. Chats of earlier versions have not kept it, commands may not have been followed
    (a folder too large, an engine without the copies), and a tool of another server says nothing."""
    answers = [row for row in session.get("messages") or [] if row.get("role") == "assistant"]
    if any(row.get("complete") and not row.get("commands_followed") and any(block.get("name") in COMMANDS for block in tools(row)) for row in answers):
        return False
    inner = [row for agent in (session.get("subagents") or {}).values() for row in agent.get("messages") or []]
    return not any(str(block.get("name") or "").startswith("mcp__") and not str(block["name"]).startswith(READ_ONLY_SERVERS) for row in [*answers, *inner] for block in tools(row))


def written(session, project: str, since: float = 0) -> set[str]:
    """The files a chat has written, with its tools or its commands, by their places in this project."""
    found, home = set(), session.get("project") or project  # a path of its own is told from its own folder
    for message in session.get("messages") or []:
        if message.get("role") != "assistant" or moment(message.get("ended") or message.get("at")) < since:
            continue
        found.update(key(project, os.path.join(home, str(row.get("path") or ""))) for row in message.get("turn_files") or [])
        for block in tools(message):
            args = block.get("args") if isinstance(block.get("args"), dict) else {}
            path = args.get("path") or args.get("file_path")
            if block.get("name") in WRITES and block.get("state") != "error" and isinstance(path, str):
                found.add(key(project, os.path.join(home, path)))
    return found - {""}


def moment(value) -> float:
    """Seconds of a time as it is kept: a number, or a date in words."""
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("inf")


def told_apart(session, summary: dict, others) -> dict:
    """The summary of changes with whose each file is ("whose": "own", "chat" with "by", "other"), the chat's own first, and "own": their sums.
    others: the other chats. Unchanged where it cannot be told."""
    if not isinstance(summary, dict) or not isinstance(summary.get("files"), list) or not told(session):
        return summary
    project, last = session["project"], (session.get("messages") or [{}])[-1]
    own, began = written(session, project), moment(session.get("created") or 0)
    root = os.path.normcase(os.path.abspath(project))
    near = [other for other in others if other["id"] != session["id"] and (place := os.path.normcase(os.path.abspath(other.get("project") or "")))
            and (place == root or place.startswith(root + os.sep) or root.startswith(place + os.sep))]
    by = {}
    for other in sorted(near, key=lambda row: str(row.get("updated") or "")):  # the last to write it is named
        for file in written(other, project, began if began != float("inf") else 0):
            by[file] = {"id": other["id"], "title": other.get("title") or ""}
    # While an answer is being written what its commands have changed is not told yet: a file that is new in the list is this chat's.
    works = last.get("role") == "assistant" and not last.get("complete") and session.get("status") in {"running", "starting", "waiting"}
    before = {row["path"]: row for row in (session.get("changes") or {}).get("files") or []} if works else {}
    files = []
    for row in summary["files"]:
        row, place = {name: value for name, value in row.items() if name not in ("whose", "by", "also")}, key(project, row["path"])
        was = before.get(row["path"]) or {}
        if place in own:
            row["whose"] = "own"
            if place in by:
                row["also"] = by[place]
        elif place in by:
            row.update(whose="chat", by=by[place])
        else:
            row["whose"] = "own" if works and not (was.get("whose") == "other" and was.get("mark") == row.get("mark")) else "other"
        files.append(row)
    mine = [row for row in files if row["whose"] == "own"]
    return {**summary, "files": [*mine, *(row for row in files if row["whose"] != "own")], "own": {"count": len(mine), **{name: sum(row.get(name, 0) for row in mine) for name in SUMS}}}
