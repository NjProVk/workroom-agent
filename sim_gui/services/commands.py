"""The user's own slash commands (Settings -> Commands).

A command is a name, a text with places for what is typed after the name, and what the app does
with the text once the places are filled: send it to the chat's agent, put it into the message
field to finish by hand, start a new chat with it, or have the agent hand it to a subagent.

Places in the text:
    {{args}}             everything typed after the command
    {{1}} ... {{9}}      the words typed after it, one by one; "two words" in quotes are one
    {{2|main}}           with a value for when nothing was typed there
    {{project}}          the chat's folder
    {{file}}             the file open in the side panel, if one is
    {{date}}             today's date
Anything else in double braces stays as it is. A text without {{args}} or a numbered place gets
what was typed added at its end, so the user's words are never dropped.
"""
from __future__ import annotations

from datetime import date
import re

from sim_gui.services.skills import RESERVED
from sim_gui.services.transfers import MESSAGE_MARK
from sim_gui.services.wrong import Wrong

ACTIONS = ("send", "insert", "chat", "subagent")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
CALL = re.compile(r"\A/([A-Za-z0-9][A-Za-z0-9-]{0,39})(?:\s+(.*))?\Z", re.S)
PLACE = re.compile(r"\{\{\s*([a-z0-9]+)\s*(?:\|([^{}]*))?\}\}")
WORD = re.compile(r'"([^"]*)"|\'([^\']*)\'|(\S+)')
LIMIT = 100


def clean(rows) -> list[dict]:
    """The commands as they are kept: a name the app's own commands do not have, a text, an action."""
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise Wrong(f"At most {LIMIT} commands", "wrongTooMany", tab="commands", most=LIMIT)
    result, seen = [], set()
    for number, row in enumerate(rows):
        place = {"tab": "commands", "row": number}
        if not isinstance(row, dict):
            raise ValueError("Invalid command")
        name = str(row.get("name") or "").strip().lstrip("/").lower()
        item = {"name": name, "description": " ".join(str(row.get("description") or "").split())[:300],
                "text": str(row.get("text") or "").strip()[:20000],
                "action": row.get("action") if row.get("action") in ACTIONS else "send"}
        if not NAME.fullmatch(name):
            raise Wrong("A command's name is Latin letters, digits and hyphens, at most 40", "commandNameBad", **place)
        if name in RESERVED or name in {"ui", "stop-tool", "recall-all"}:
            raise Wrong(f"/{name} is a command of the app itself; choose another name", "wrongCommandReserved", **place, name=name)
        if name in seen:
            raise Wrong(f"Two commands are named /{name}", "commandNameTaken", **place)
        if not item["text"]:
            raise Wrong(f"/{name} needs a text", "commandNeedsText", **place)
        seen.add(name)
        result.append(item)
    return result


def invocation(text, rows):
    """(the command, what was typed after its name) when text calls one of the user's commands."""
    match = CALL.match(str(text or "").strip())
    if not match:
        return None
    row = next((row for row in rows or [] if row.get("name") == match.group(1).lower()), None)
    return (row, (match.group(2) or "").strip()) if row else None


def words(typed: str) -> list[str]:
    """What was typed, word by word; quotes hold several words together."""
    return [first or second or third for first, second, third in WORD.findall(typed or "")]


def expand(row, typed: str, context=None) -> str:
    """The command's text with its places filled."""
    context, given = context or {}, words(typed)
    known = {"args": typed, "project": str(context.get("project") or ""), "file": str(context.get("file") or ""),
             "date": date.today().isoformat()}
    used = False

    def fill(match):
        nonlocal used
        name, default = match.group(1), match.group(2)
        if name.isdigit():
            used = True
            value = given[int(name) - 1] if 0 < int(name) <= len(given) else ""
        elif name in known:
            used = used or name == "args"
            value = known[name]
        else:
            return match.group(0)  # not a place of ours: left as it is written
        return value or (default or "").strip()
    text = PLACE.sub(fill, row["text"])
    return text if used or not typed else text + "\n\n" + typed


def prompt(row, typed: str, text: str, context=None) -> str:
    """What the agent reads when the user calls the command: what it stands for, then the user's
    own line, the way the app marks its additions to a message everywhere else."""
    body = expand(row, typed, context)
    if row.get("action") == "subagent":
        body = ("Hand this task to a subagent with the delegate_task tool, word for word as it stands below. When "
                "the subagent finishes, check its result and report it to the user. Without that tool, do the task "
                "yourself.\n\n<task>\n" + body + "\n</task>")
    return (f"Added by the desktop app: the user ran their own command /{row['name']}. What the command stands for is "
            f"the request to carry out:\n\n<command name=\"{row['name']}\">\n{body}\n</command>" + MESSAGE_MARK + text)
