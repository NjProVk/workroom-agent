"""Pieces of a turn that need no engine: speed, approval text, context size, carried tool results."""
from __future__ import annotations

import ast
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


def result_tokens(content):
    """What a tool's result adds to the context: one rule for the chat's meter and a subagent's. A picture counts as the
    engine counts it (estimate_tokens), a set reserve: its bytes are written in letters, but no model reads them as text."""
    from langchain_core.messages import ToolMessage
    from agent_sim.core.summarize import count_tokens, estimate_tokens
    from agent_sim.core.tool_results import content_text, media_summary
    blocks = content
    if isinstance(content, str) and content.startswith("[") and "'type': '" in content:
        try:
            blocks = ast.literal_eval(content)  # an event of the agent has the list of blocks as str() writes it
        except (ValueError, SyntaxError, RecursionError, MemoryError):
            pass  # words that only look like one
    if media_summary(blocks) is not None:
        return estimate_tokens([ToolMessage(content=blocks, tool_call_id="")])
    return count_tokens(content_text(content)[:400000])


def step_notice(content):
    """What the reader sees instead of a fake tool: what broke, in one line."""
    text = str(content or "")
    stalled = "StreamChunkTimeoutError" in text or "No streaming chunk received" in text
    match = re.search(r"\(([A-Za-z]+(?:Error|Timeout|Exception)[^)]*)", text) or re.search(r"\n([^\n]+)\n", text)
    detail = (match.group(1) if match else text).strip()[:300]
    if detail.count("(") > detail.count(")"):
        detail += ")"
    return {"key": "stepStalled" if stalled else "stepFailed", "detail": detail}


def chat_session_id(runtime):
    """The id OpenRouter groups this chat's requests by (agent_sim.core.llm_stream.SESSION_ENV):
    made once, at random, and kept in the chat's engine folder, so the chat keeps it when its engine
    starts again. Nothing of the chat (title, folder, words) is in it."""
    import uuid
    from pathlib import Path
    path = Path(runtime) / "openrouter-session.txt"
    try:
        kept = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"agent-sim-[0-9a-f]{32}", kept):
            return kept
    except OSError:
        pass
    made = f"agent-sim-{uuid.uuid4().hex}"
    try:
        path.write_text(made, encoding="utf-8")
    except OSError:
        pass
    return made


RETRY_KEYS = {"rate_limit": "modelRetryLimit", "busy": "modelRetryBusy", "unreachable": "modelRetryOffline"}


def retry_notice(info):
    """A model request that waits to be repeated (agent_sim.core.model_retry), as one line in the
    reader's language. The group makes each try rewrite the line instead of adding another."""
    info = info or {}
    if info.get("gave_up"):
        key, params = "modelRetryGaveUp", {"attempts": info.get("attempt", 0)}
    elif info.get("long"):
        key, params = "modelRetryLong", {name: info[name] for name in ("until", "until_at") if info.get(name)}
    else:
        key = RETRY_KEYS.get(info.get("reason"), "modelRetryBusy")
        params = {name: info.get(name, 0) for name in ("wait", "attempt", "attempts")}
    return {"key": key, "detail": str(info.get("detail") or "")[:300], "params": params, "group": "model-retry"}


ENDED_KEYS = {"length": "answerCut", "content_filter": "answerFiltered", "too_long": "contextTooLong"}


def ended_notice(info):
    """A turn whose answer is missing or cut off (the engine's "ended" event), as one line in the reader's
    language. `ended` stays on the answer: what the page offers for it (go on, compact) follows from it."""
    reason = str((info or {}).get("reason") or "empty")
    return {"key": ENDED_KEYS.get(reason, "answerEmpty"), "detail": str(info.get("detail") or "")[:300], "ended": reason,
            **({"params": {"limit": int(info["limit"])}} if info.get("limit") else {})}


OPTION = re.compile(r"^\s*([ynar])(?:\s*/\s*\w+)?\s*(?::|—|–|-)\s*(.{6,})$", re.IGNORECASE)
# "· call #12" after the tool's name, in whatever language the engine writes ("· Aufruf #12", "· lần gọi #12").
CALL_ID = re.compile(r"\s*·\s*[^·#\n]{1,24}#\S+")


COMMAND_SHOWN = 4000  # characters of a command a card shows; a longer one says how much is left
COMMAND_WHOLE = 200_000  # and goes along whole for a terminal, where it is scrolled (sim_gui/console/asking.py)


def shown_argument(value):
    """One argument of a call as the card shows it: text as written, anything else as JSON; a very
    long one is cut, with how much is left said."""
    if isinstance(value, str):
        text = value or '""'
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
        if len(text) > 80 and isinstance(value, (dict, list)):
            text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return text if len(text) <= COMMAND_SHOWN else text[:COMMAND_SHOWN] + f"\n… (+{len(text) - COMMAND_SHOWN})"


CUT = re.compile(r"\.\.\. \[preview truncated: (\d+) more line")  # agent_sim/tools/file_tools.py, _clip
HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def change_of(text):
    """(the text without the change of a file in it, the lines of that change as they are). A line of code with a colon
    is no fact of the card, two like ones are two, and an indent says something. The name of the file is among the facts;
    of several files each stands before its lines."""
    lines, rest, files, at = text.split("\n"), [], [], 0
    while at < len(lines):
        if not (lines[at].startswith("--- ") and at + 2 < len(lines) and lines[at + 1].startswith("+++ ") and HUNK.match(lines[at + 2])):
            rest.append(lines[at])
            at += 1
            continue
        before, after = (re.sub(r"^(?:---|\+\+\+) (?:[ab]/)?", "", line).split("\t")[0] for line in lines[at:at + 2])
        files.append((before if after == "/dev/null" else after, []))
        at += 2
        while at < len(lines) and (hunk := HUNK.match(lines[at])):
            old, new = (1 if count is None else int(count) for count in hunk.groups())
            files[-1][1].append(lines[at])
            at += 1
            while at < len(lines) and (lines[at].startswith("\\ ") or (old > 0 or new > 0) and lines[at][:1] in ("", "+", "-", " ")):
                mark = lines[at][:1]
                old -= mark not in ("+", "\\")
                new -= mark not in ("-", "\\")
                files[-1][1].append(lines[at])
                at += 1
        if at < len(lines) and (cut := CUT.match(lines[at])):
            files[-1][1].append(f"… (+{cut[1]})" if cut[1] != "0" else "…")
            at += 1
    return "\n".join(rest), [line for name, rows in files for line in ([f"— {name}"] if len(files) > 1 else []) + rows]


def question_view(message, command=None, mcp=None, call=None, reason="", plan=None, plan_id=""):
    """The engine writes approvals for a console: key legends, reset commands, call ids.
    The card keeps the facts; what each key does becomes the matching button's tooltip.

    command: the command the call will really run, from its own arguments. It is taken out of the
    console text and shown whole as the first fact ("$"): the clean-up below (call ids, the
    /permissions hint, repeated lines) must never hide a line of what will run.

    mcp: the MCP call being approved ({"server", "tool", "args"}). The console text shows its
    arguments as one line cut at 300 characters; the card gets every argument whole, one fact each
    (the last "args" rows), so nothing of what is approved stays out of sight.

    call: the call ({"name", "args"}) the engine's own card asks about, for a tool with no card of its
    own (a patch, a console command, a deletion). The card names the tool in its title and shows
    every argument whole, as the MCP card does; reason: why it is asked, when the engine said.

    diff: an edit's change, line by line, drawn as one (change_of).

    plan: the plan a plan-approval card asks about. The page shows it as written; here it only
    leaves the text, so that its lines are not taken for facts, notes and repeated lines. plan_id:
    its id, whose line ("Plan 1a2b…") says nothing to the reader and goes too."""
    text, change = str(message or ""), []
    arguments = None
    own = isinstance(call, dict) and bool(call.get("name"))
    if not (own or command or plan or mcp):
        text, change = change_of(text)
    if own:
        given = [line for line in text.splitlines() if line.strip()]
        legend = [line for line in given[1:]
                  if all(OPTION.match(piece.strip()) for piece in CALL_ID.sub("", line).strip().split(" · "))]
        text = "\n".join([*given[:1], *legend])
        # The command is the card's first fact, and what the agent says it is for stands above it.
        arguments = {key: value for key, value in (call.get("args") if isinstance(call.get("args"), dict) else {}).items()
                     if not (command and (key == "description" or (key in {"cmd_command", "command"} and str(value) == str(command))))}
    if plan and str(plan).strip():
        whole = str(plan).strip()
        if whole in text:
            text = text.replace(whole, "", 1)
        else:  # shown a little differently: its lines go, the first time each stands there
            left = [line.strip() for line in whole.splitlines() if line.strip()]
            kept = []
            for line in text.splitlines():
                if line.strip() in left:
                    left.remove(line.strip())
                else:
                    kept.append(line)
            text = "\n".join(kept)
    if isinstance(mcp, dict) and mcp.get("tool"):
        # The tool's own approval names the call; another card asked during the call (a local
        # address) does not, and keeps its own facts.
        marker = f"MCP: {mcp.get('server') or '?'} / {mcp['tool']}"
        given = text.splitlines()
        at = next((index for index, line in enumerate(given) if line.strip() == marker), None)
        if at is not None:
            arguments = mcp.get("args") if isinstance(mcp.get("args"), dict) else {}
            if at + 1 < len(given) and given[at + 1].lstrip().startswith("{"):
                del given[at + 1]  # the arguments as the console shows them
            text = "\n".join(given)
    if command:
        command = str(command)
        if command in text:
            before, _, after = text.partition(command)
        else:  # shown a little differently: its lines go, wherever they stand
            parts, given = {line.strip() for line in command.splitlines() if line.strip()}, text.splitlines()
            at = next((index for index, line in enumerate(given) if line.strip() in parts), len(given))
            before, after = "\n".join(given[:at]), "\n".join(line for line in given[at:] if line.strip() not in parts)
        # The line that led to it ("Run in the console (timeout 60 s):") leads to nothing now.
        text = re.sub(r"\s*[:：]\s*$", "", before) + "\n" + after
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
    if plan_id:
        notes = [note for note in notes if not note.endswith(str(plan_id))]
    if own:
        title = f"{title}: {call['name']}" if title else str(call["name"])
        if reason:
            notes.insert(0, str(reason))
    elif arguments is not None:
        # The call is named once, by its server and tool; the tool's name alone says nothing more.
        tool = str(mcp["tool"])
        rows = [row for row in rows if row[1] != tool and not row[1].endswith("__" + tool)]
    if arguments is not None:
        rows += [[str(name), shown_argument(value)] for name, value in arguments.items()]
    return {"title": title, "rows": rows, "notes": notes, "options": options, "args": len(arguments or ()), **({"diff": change} if change else {}),
            **({"command": command} if command and COMMAND_SHOWN < len(command) <= COMMAND_WHOLE else {})}


def result_text(content) -> str | None:
    """What a tool's result says; None for one that is more than text. An MCP server's comes in blocks."""
    if isinstance(content, list) and content and all(isinstance(block, dict) and block.get("type") == "text" for block in content):
        return "\n".join(str(block.get("text") or "") for block in content)
    return content if isinstance(content, str) else None


def call_command(call):
    """The command a call runs, from its arguments; None for other tools."""
    if not isinstance(call, dict):
        return None
    args = call.get("args") or {}
    if call.get("name", "watch") == "watch" and isinstance(args.get("spec"), dict):  # a watcher's command stands in its spec
        args = args["spec"]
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
