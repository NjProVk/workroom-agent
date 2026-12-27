"""What a turn really did, from what the app itself recorded of it: the files changed, the checks run and
how each ended, what was not done, what still runs. No model is asked, and the answer's words are not
judged; where the record does not say how something ended, neither does this ("unknown").

    facts(message, ...)     the turn of one answer, as the chat keeps it (services/store.py)
    of(session, message)    the same, with the chat's subagents and background commands found for it
    kept(...), said(...)    what the answer keeps of them, and the one line that is shown

A check is a run of a known program (services/check_commands.py), the project's own check before an
answer (answer_checks.py), or a command that matches the user's own patterns. It counts for the edits
made before it started.
"""
from __future__ import annotations

from datetime import datetime
import json
import re

from sim_gui import i18n

from .check_commands import (FAILED, PASSED, RUNNING, TESTS, UNKNOWN, changes_files, checks_in, harmless, heard, known, outcome,
                             shown, unwrapped)
from .outputs import COMMANDS
from .turns import work_of

EDITS = {"write_file", "edit_file", "multi_edit", "delete_file"}
# Tools of MCP servers that change files, told by their names.
ACTS = re.compile(r"(?:^|[_\-.])(?:write|edit|create|delete|remove|move|rename|patch|update|replace|insert|append)(?=$|[_\-.])", re.I)
DOCUMENTS = re.compile(r"\.(?:md|markdown|rst|adoc)$|(?:^|[\\/])(?:license|copying|authors|changelog|readme)(?:\.\w+)?$", re.I)
# How the engine tells the agent that a call was not carried out (agent_sim/core/confirmation.py, permissions.py).
REFUSED = re.compile(r"\s*(?:\w*Error: )?(?:tool call (?:denied|refused)|access denied|the user declined |the action was not carried out"
                     r"|blocked for self-preservation)", re.I)
TASK = re.compile(r'"task_id":\s*"([^"]+)"|it goes on as background task ([0-9a-f]{12})')
MOVED = "The user moved this command to the background"  # agent_sim/tools/console_tools.py, _to_background
SHELL_CODE = {"", "sh", "bash", "shell", "console", "powershell", "ps1", "cmd", "bat", "zsh"}
WORDS = {FAILED: "failed", UNKNOWN: "unknown", RUNNING: "running", PASSED: "checked"}


def facts(message, *, patterns=(), agents=(), tasks=()):
    """message: the answer, with its blocks. patterns: the user's own check commands (`make smoke*`).
    agents: [(name, blocks)] of the subagents that worked in this turn. tasks: the chat's background
    commands. The parts say where they come from: "block" is the call's place in the answer, or, with
    "agent", in that subagent's blocks; None when the app knows only that it happened.

    state: the one thing to say first, "" when there is nothing to say; also: what else to say.
      cut            the answer ended at the model's output limit
      failed         a check made after the last edit did not pass
      stale          the last check was before the last edit (check["result"]: how it ended)
      unchecked      files were changed and nothing was checked
      unknown        a check ran after the last edit, but how it ended cannot be told
      running        a check still runs in the background
      checked        the checks after the last edit passed (later: only documents were changed since)
      undone         calls that were refused, stopped or failed, and were not made good"""
    record = _Record(message, list(patterns), {str(row.get("id")): row for row in tasks if row.get("id")})
    calls = [("", index, block) for index, block in enumerate(message.get("blocks") or [])]
    for name, blocks in agents:
        calls += [(name, index, block) for index, block in enumerate(blocks)]
    for *_, block in calls:
        record.waited(block)
    for call in calls:
        record.add(*call)
    record.add_files(calls)
    edits, checks = record.edits, record.checks
    undone = [row for row in record.undone if not any(_made_good(row, *call) for call in calls)]
    # An edit of documents alone needs no check, and takes none back.
    for edit in edits:
        edit["document"] = bool(edit["path"]) and bool(DOCUMENTS.search(edit["path"]))
    code = [edit for edit in edits if not edit["document"]]
    here = [check for check in checks if not check.get("elsewhere")]
    # Of a check that was run again only its last run speaks.
    latest = {check["key"]: check for check in here if all(_after(check, edit) for edit in code)}.values()
    for check in here:
        if any(not _after(check, edit) for edit in code):
            check["before"] = True
    said, main = "", None
    for how in (FAILED, UNKNOWN, RUNNING, PASSED):
        rows = [check for check in latest if check["result"] == how]
        # A check whose end cannot be told does not take back what another one showed.
        if rows and not (how == UNKNOWN and any(check["result"] == PASSED for check in latest)):
            said, main = WORDS[how], max(rows, key=lambda check: (check["kind"] == TESTS, _place(check)))
            break
    if not said and code:
        said, main = ("stale", here[-1]) if here else ("unchecked", None)
    states = [state for state in ("cut" if message.get("ended_as") == "length" else "", said, "undone" if undone else "") if state]
    return {"state": states[0] if states else "", "also": states[1:], "check": main, "checks": checks, "edits": edits, "undone": undone,
            "running": record.running, "named": _named(message, {check["key"] for check in checks}), "errors": record.errors,
            "changed": len({edit["path"] or edit["text"] for edit in edits}),
            "later": said == "checked" and any(edit["document"] and not _after(main, edit) for edit in edits)}


class _Record:
    """The turn's calls sorted into checks, edits and what was not done, in the order they were made."""

    def __init__(self, message, patterns, tasks):
        self.message, self.patterns, self.tasks = message, patterns, tasks
        self.edits, self.checks, self.undone, self.running, self.commands = [], [], [], [], []
        self.errors = self.row = 0  # the longest row of the agent's calls that all failed

    def waited(self, block):
        """What the agent itself read of a background command later in the turn: how it ended."""
        if block.get("type") != "tool" or block.get("name") not in {"task_wait", "task_output"} or block.get("state") != "done":
            return
        text = str(block.get("result") or "").lstrip()
        try:
            row, end = json.JSONDecoder().raw_decode(text)
        except ValueError:
            return
        if isinstance(row, dict) and row.get("task_id") and row.get("status"):
            before = self.tasks.get(str(row["task_id"])) or {}
            self.tasks[str(row["task_id"])] = {**before, "status": row["status"], "exit_code": row.get("exit_code"), "said": text[end:]}

    def add(self, agent, place, block):
        at = {"agent": agent, "block": place, "started": block.get("started"), "ended": block.get("ended")}
        if block.get("type") == "check":
            self.project_check(at, block)
        if block.get("type") != "tool":
            return
        name, args = str(block.get("name") or ""), block.get("args") if isinstance(block.get("args"), dict) else {}
        state, result = block.get("state"), str(block.get("result") or "")
        if not agent:
            self.row = self.row + 1 if state == "error" else 0
            self.errors = max(self.errors, self.row)
        target = _target(name, args)
        acting = name in COMMANDS or name in EDITS or bool(ACTS.search(name) and target)
        if not acting:
            return
        refused, unread = bool(REFUSED.match(result)), state == "error" and result.startswith("Error invoking tool ")  # wrong arguments: never run
        if refused or unread or state == "interrupted" or (state == "error" and name not in COMMANDS):
            self.undone.append({**at, "name": name, "text": shown(target or name),
                                "why": "refused" if refused else "stopped" if state == "interrupted" else "failed"})
        if name in COMMANDS and target and not refused and not unread:
            self.command(at, name, target, args, block)
        elif name not in COMMANDS and state == "done" and not refused and not args.get("dry_run") and name != "create_directory":
            self.edits.append({**at, "path": target, "text": target})

    def project_check(self, at, block):
        steps = block.get("steps") or []
        bad = next((step for step in steps if not step.get("ok")), None)
        step = bad or (steps[-1] if steps else {})
        self.checks.append({**at, "key": "project", "text": shown(step.get("command") or ""), "kind": TESTS, "project": True,
                            "result": PASSED if block.get("ok") else UNKNOWN if block.get("skipped") else FAILED,
                            **({"why": "skipped"} if block.get("skipped") else {}),
                            **({"code": step["code"]} if bad and isinstance(step.get("code"), int) else {})})

    def command(self, at, name, command, args, block):
        state, result = block.get("state"), str(block.get("result") or "")
        self.commands.append((at, command))
        # A chat from before this was kept with the call: what the output's beginning shows.
        told = block.get("heard") or {**heard(result), "short": int(block.get("result_chars") or 0) > len(result)}
        left = bool(args.get("background") or args.get("run_in_background") or args.get("wait_for")) or MOVED in result
        if left:
            task = next((self.tasks[found] for pair in TASK.findall(result) for found in pair if found in self.tasks), {})
            status = str(task.get("status") or "")
            told = {**heard(task.get("said") or ""), "exit_code": task.get("exit_code")}
            state = "running" if status == "running" else "interrupted" if status in {"stopped", "closed"} else "done"
            if status == "running":
                self.running.append({**at, "text": shown(task.get("description") or task.get("label") or command)})
        for check in checks_in(command, self.patterns):
            self.checks.append({**at, **{key: check[key] for key in ("key", "text", "kind")}, **outcome(check, told, state),
                                # On another computer: it says nothing of the files here.
                                **({"elsewhere": True} if name == "ssh_run_command" else {})})
        if not self.message.get("commands_followed") and not left and name != "ssh_run_command":
            # The app did not see what commands change (no git, a very large folder): judged by the command.
            parts = unwrapped(command)
            changing = [index for index, part in enumerate(parts) if changes_files(part)]
            if changing:
                self.edits.append({**at, "path": "", "text": shown(command), "command": True, "guessed": True,
                                   "after_check": max(changing) > _last_check(parts)})

    def add_files(self, calls):
        """The files the app saw change: by commands, and by tools whose calls are not among these."""
        for row in work_of(self.message):
            path, by = str(row.get("path") or ""), " ".join(str(row.get("by") or "").split())
            edit = {"agent": "", "block": None, "started": None, "ended": None, "path": path, "text": path}
            if row.get("command"):
                at, command = next(((at, text) for at, text in reversed(self.commands) if by and " ".join(text.split()) == by), ({}, ""))
                parts = unwrapped(command)
                # Changed by the check itself, or before it on the same line: that check saw it.
                self.edits.append({**edit, **at, "command": True, **({"by": shown(by)} if by else {}),
                                   "after_check": any(not harmless(part) for part in parts[_last_check(parts) + 1:])})
            elif not any(other["path"] and _same_file(other["path"], path) for other in self.edits):
                self.edits.append(edit)


def _target(name, args):
    if name in COMMANDS:
        return str(args.get("cmd_command") or args.get("command") or "")
    return str(next((args[key] for key in ("path", "file_path", "filename", "file", "destination") if isinstance(args.get(key), str)), ""))


def _last_check(parts):
    return max((index for index, part in enumerate(parts) if known(part[0])), default=-1)


def _place(check):
    return -1 if check["block"] is None else check["block"]


def _after(check, edit):
    """Whether the check began when this edit was already made."""
    if edit["block"] is None or check["block"] is None:
        return False  # not known when: never taken for checked
    if check["agent"] == edit["agent"]:
        # An agent's commands and edits run one by one, in the order it called them.
        return not edit.get("after_check") if check["block"] == edit["block"] else check["block"] > edit["block"]
    # Agents work side by side: only the clock tells.
    return bool(check.get("started") and edit.get("ended") and check["started"] >= edit["ended"])


def _same_file(one, other):
    one, other = (str(value).replace("\\", "/").removeprefix("./").rstrip("/").casefold() for value in (one, other))
    return bool(one and other) and (one == other or one.endswith("/" + other) or other.endswith("/" + one))


def _made_good(row, agent, place, block):
    """A later call did what this one could not."""
    if block.get("type") != "tool" or block.get("state") != "done" or agent != row["agent"] or place <= row["block"]:
        return False
    name, args = block.get("name"), block.get("args") if isinstance(block.get("args"), dict) else {}
    if row["name"] in COMMANDS:
        return name in COMMANDS and shown(_target(name, args)) == row["text"]
    return name in EDITS | {row["name"]} and _same_file(_target(name, args), row["text"])


def _named(message, called):
    """Checks the answer names in its code that this turn did not run (the agent may only advise them)."""
    text = "\n".join(str(block.get("text") or "") for block in message.get("blocks") or [] if block.get("type") == "content")
    pieces = [body for language, body in re.findall(r"```[ \t]*(\w*)[^\n]*\n(.*?)```", text, re.S) if language.lower() in SHELL_CODE]
    pieces += re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S))
    found = []
    for line in (line for piece in pieces for line in piece.splitlines()):
        for check in checks_in(re.sub(r"^\s*(?:\$|>|PS [^>]*>)\s+", "", line)):
            if check["key"] not in called and check["text"] not in found:
                found.append(check["text"])
    return found[:10]


def _seconds(value):
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return None


def of(session, message, patterns=()):
    """facts() of an answer of this chat: with its subagents' calls and the background commands."""
    began, ended = _seconds(message.get("at")), _seconds(message.get("ended"))
    agents, names = [], {}
    for key, agent in (session.get("subagents") or {}).items():
        blocks = [block for row in agent.get("messages") or [] for block in row.get("blocks") or []]
        mine = [block for block in blocks if began and block.get("started") and block["started"] >= began - 1
                and (not ended or block["started"] <= ended + 1)]
        if mine:
            agents.append((str(key), mine))
            names[str(key)] = str(agent.get("name") or key)
    found = facts(message, patterns=patterns, agents=agents, tasks=session.get("background_tasks") or [])
    for row in (row for part in ("checks", "edits", "undone", "running") for row in found[part]):
        if row["agent"]:
            row["agent_id"], row["agent"] = row["agent"], names[row["agent"]]
    return found


# -- What is kept and shown --------------------------------------------------------------------------

SHOWN_ROWS = 60


def kept(session, message, patterns=()):
    """The facts as the answer keeps them, or None when there is nothing to say."""
    found = of(session, message, patterns)
    if not found["state"]:
        return None

    def row(one):
        return {key: value for key, value in one.items() if key not in {"started", "ended", "after_check", "path"} and value not in ("", None)}
    return {**found, **{part: [{**row(one), **({"path": one["path"]} if one.get("path") else {})} for one in found[part][-SHOWN_ROWS:]]
                        for part in ("checks", "edits", "undone", "running")}, "check": row(found["check"]) if found["check"] else None}


def patterns_for(text, folder) -> list:
    """The user's own check commands (Settings -> Agent) that hold for this project: one in a line,
    with a folder before it (`C:\\site: make smoke*`) for that project alone."""
    found = []
    for line in str(text or "").splitlines():
        named = re.match(r"\s*((?:[A-Za-z]:)?[\\/][^:]*):\s+(\S.*)$", line)
        if not named:
            found += [line.strip()] if line.strip() else []
            continue
        here, there = (str(value).replace("\\", "/").rstrip("/").casefold() for value in (folder, named[1].strip()))
        if here == there or here.startswith(there + "/"):
            found.append(named[2].strip())
    return found[:50]


LEVELS = {"cut": ("bad", "✕"), "failed": ("bad", "✕"), "stale": ("warn", "⚠"), "unchecked": ("warn", "⚠"), "unknown": ("warn", "?"),
          "running": ("warn", "…"), "checked": ("ok", "✓"), "undone": ("warn", "⚠")}
KEYS = {"cut": "factsCut", "failed": "factsFailed", "stale": "factsStale", "unchecked": "factsUnchecked", "unknown": "factsUnknown",
        "running": "factsRunning"}


def numbers(check, language) -> str:
    """How many failed and passed, when the program said it; else the exit code of a check that failed."""
    if check["kind"] == TESTS:
        parts = [("factsTestsFailed", check.get("failures")), ("factsTestsPassed", check.get("passed"))]
    else:
        parts = [("factsErrors", check.get("failures"))]
    told = ", ".join(i18n.count(language, key, number) for key, number in parts if number)
    return told or (i18n.text(language, "factsExit", code=check["code"]) if check.get("code") else "")


def said(found, language) -> dict:
    """{"level": ok, warn or bad, "text"}: the facts in one line, for a channel, a webhook, a scheme's card."""
    def words(state):
        if state == "undone":
            return i18n.count(language, "factsUndone", len(found["undone"]))
        key = KEYS.get(state) or ("factsLater" if found["later"] else "factsChecked" if found["changed"] else "factsPassed")
        check = found["check"]
        told = numbers(check, language) if check and state in {"failed", "checked"} else ""
        return i18n.text(language, key, check=(check["text"] + (" — " + told if told else "")) if check else "")
    level, mark = LEVELS[found["state"]]
    return {"level": level, "text": mark + " " + " · ".join(words(state) for state in (found["state"], *found["also"]))}


def reminder(found) -> str:
    """What the agent is told, once, of edits it did not check (Settings -> Agent)."""
    files = [str(edit.get("path") or edit["text"]) for edit in found["edits"] if not edit.get("document")]
    named = ", ".join(dict.fromkeys(files[:12])) + (" and others" if len(files) > 12 else "")
    when = f"after the last check ({found['check']['text']}) you made more edits, and they were" if found["state"] == "stale" or "stale" in found["also"] \
        else "the edits of this turn were"
    return (f"[From the app's own record, not typed by the user: {when} not checked: {named}. Check them now (run the project's tests, or "
            "whatever shows that they work), or say plainly to the user that they are not checked, and why.]")
