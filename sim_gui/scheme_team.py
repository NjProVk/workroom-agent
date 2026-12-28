"""Schemes, the team mode (chosen in the scheme): the scheme's start block leads a team.

The leader gets the user's task; every other block is a member with a chat of its own that lasts the
whole run. Blocks joined by a link may write to each other, both ways, with ask_block: the message
starts a turn of the block written to (or waits in its queue while it is busy), and its last answer
of that turn comes back as the tool's result, while the one who asked waits. Under each block are
its helpers: subagents in its own engine, subsessions (a chat and an engine of their own that the
block waits for) and sessions (a chat of their own that works while the block goes on). Only the
leader's finish_scheme ends a run; the Finish card's checks and steps follow, as in a chain.

What a block is told is fixed for the whole run (its system prompt and its tools), so a model
server keeps the run's every chat in its cache; who is busy and who waits is said only in messages
and tool results.
"""
from __future__ import annotations

import re
import time

from PySide6.QtCore import QTimer

from .engine.team_tools import NAMES as TEAM_TOOLS

KINDS = ("subagent", "subsession", "session")
TOOL_MODES = {"all", "read", "chosen", "none"}
PERMISSIONS = {"", "default", "acceptEdits", "bypassPermissions", "plan"}
REASONING = {"", "off", "low", "medium", "high"}
NAME = re.compile(r"[\w .,()'&+/-]{1,40}")
HELPERS_PER_BLOCK = 8


def clean_helpers(raw, block_name: str) -> list[dict]:
    """A block's helpers as the editor sends them, checked. Raises ValueError naming the block and
    the helper. A subagent runs in its block's engine: it never has a server of its own nor
    subagents of its own (the engine gives it at most what its block has)."""
    helpers, seen = [], {}
    for row in (raw if isinstance(raw, list) else [])[:HELPERS_PER_BLOCK]:
        row = row if isinstance(row, dict) else {}
        name = " ".join(str(row.get("name") or "").split())[:40]
        if not name or not NAME.fullmatch(name):
            raise ValueError(f"Block {block_name}: every helper needs a name: letters, digits and simple punctuation")
        if name.casefold() in seen:
            raise ValueError(f"Block {block_name}: two helpers are called {seen[name.casefold()]}")
        seen[name.casefold()] = name
        kind = str(row.get("kind") or "")
        if kind not in KINDS:
            raise ValueError(f"Block {block_name}, helper {name}: unknown kind")
        tools = str(row.get("tools") or "all")
        mode = str(row.get("permission_mode") or "")
        reasoning = str(row.get("reasoning") or "")
        if tools not in TOOL_MODES or mode not in PERMISSIONS or reasoning not in REASONING:
            raise ValueError(f"Block {block_name}, helper {name}: unknown tools, permission mode or reasoning")
        try:
            parallel = int(float(row.get("max_parallel") or 1))
        except (TypeError, ValueError):
            parallel = 1
        subagent = kind == "subagent"
        helpers.append({
            "id": str(row.get("id") or __import__("secrets").token_hex(4))[:20], "name": name, "kind": kind,
            "when": " ".join(str(row.get("when") or "").split())[:300], "prompt": str(row.get("prompt") or "")[:20000],
            "tools": tools, "tool_list": [str(item) for item in (row.get("tool_list") or []) if str(item).isidentifier()][:200],
            "mcp": bool(row.get("mcp")),
            "mcp_servers": sorted({str(item)[:100] for item in row.get("mcp_servers") or [] if str(item).strip()})[:50],
            "permission_mode": mode, "max_parallel": max(1, min(8, parallel)),
            "profile": "" if subagent else str(row.get("profile") or "")[:64],
            "model": str(row.get("model") or "")[:200], "connection": str(row.get("connection") or "")[:40], "reasoning": reasoning,
            "subagents": False if subagent else bool(row.get("subagents"))})
    return helpers


def clean_money(value) -> float:
    """A cost limit in dollars: 0 (none) up to 1000, to the cent."""
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(max(0.0, min(1000.0, number)), 2)


def would_deadlock(edges: dict[str, set[str]], caller: str, callee: str) -> bool:
    """Whether caller waiting for callee closes a circle: edges[a] are the blocks a waits for (its
    messages queued or being worked on). A block never waits for itself."""
    if caller == callee:
        return True
    seen, pending = set(), [callee]
    while pending:
        name = pending.pop()
        if name == caller:
            return True
        if name in seen:
            continue
        seen.add(name)
        pending.extend(edges.get(name, ()))
    return False


def contacts(scheme: dict, block: dict) -> list[tuple[str, str]]:
    """The blocks this one may write to (its links, both ways), in the scheme's order of blocks, each
    with what the two talk about (the first link's words that have any)."""
    found: dict[str, str] = {}
    for link in scheme["links"]:
        if block["id"] not in (link["from"], link["to"]):
            continue
        other = link["to"] if link["from"] == block["id"] else link["from"]
        if other != block["id"] and not found.get(other):
            found[other] = link.get("about") or ""
    return [(row["name"], found[row["id"]]) for row in scheme["blocks"] if row["id"] in found]


KIND_WORDS = {
    "subagent": "a subagent in your own engine; you wait for its result",
    "subsession": "an agent with a chat of its own; you wait for its answer, and instance= continues the same one",
    "session": ("an agent with a chat of its own that works while you go on; check on it with helper_result "
                "and stop it with stop_helper"),
}


def team_rules(scheme: dict, block: dict, task: str) -> str:
    """What a block of a team is told after its own prompt. The same words for its every turn, so
    a model server keeps the chat in its cache."""
    leader = bool(block.get("start"))
    lines = [f'[Scheme "{scheme["name"]}": a team of agents. You are its block "{block["name"]}".']
    if leader:
        lines.append("You lead the team: you get the user's task, share the work out among the blocks you can "
                     "write to, and only you can end the scheme.")
    else:
        shown = task.strip()
        if len(shown) > TASK_IN_RULES:
            shown = shown[:TASK_IN_RULES] + "\n[The task goes on; ask the leader for what you need of it.]"
        lines += ["The task of the whole team (the leader shares the work out; your part is what is asked of you, "
                  "do not do the others' parts):", "<team_task>", shown, "</team_task>"]
    people = contacts(scheme, block)
    if people:
        lines.append("You can write to:")
        lines += [f'- "{name}"' + (f" — {about}" if about else "") for name, about in people]
        lines.append("Write with ask_block(block, message): it waits for that block's answer and returns it. The block "
                     "sees only what you write, so give it everything it needs. A block works on one message at a "
                     "time: a message to a busy block waits in its queue. To ask several blocks at once, call "
                     "ask_block for each in the same step.")
    lines.append("Your last message of a turn goes back to whoever wrote to you. If you need something from the "
                 "block that is waiting for your answer, end your turn with your question: it will answer by writing "
                 "to you again.")
    helpers = block.get("helpers") or []
    if helpers:
        lines.append("Your helpers, started with run_helper(helper, task):")
        for helper in helpers:
            lines.append(f'- "{helper["name"]}" ({KIND_WORDS[helper["kind"]]}; up to {helper["max_parallel"]} at once)'
                         + (f": {helper['when']}" if helper.get("when") else ""))
    lines.append("Everyone in the team works in the same folder at the same time. "
                 + ("Share the work out by files, so that no two blocks edit the same file." if leader
                    else "Others may be editing other files meanwhile."))
    if leader:
        lines += [f"Done means: {scheme.get('done_when') or 'the user task is fully solved'}.",
                  "When it is done, call finish_scheme(answer) with the final answer for the user. Nothing else ends "
                  "the scheme. Wait for the answers you asked for and for your sessions first."]
    return "\n".join(lines) + "]"


def team_options(scheme: dict, block: dict, builtins=()) -> dict:
    """What the block's engine gets as options["scheme_team"]: its role, who it may write to, and its
    helpers; a subagent helper also brings what the engine needs to define it (builtins: the
    engine's own tools, each with "name" and "read_only", for a helper limited to reading)."""
    block_servers = set((block.get("advanced") or {}).get("mcp_servers") or [])
    rows = []
    for helper in block.get("helpers") or []:
        row = {"name": helper["name"], "kind": helper["kind"], "when": helper.get("when") or "",
               "max_parallel": helper["max_parallel"], "definition": "helper-" + helper["id"]}
        if helper["kind"] == "subagent":
            tools = {"all": [], "none": ["__none__"], "chosen": list(helper["tool_list"]) or ["__none__"],
                     "read": [tool["name"] for tool in builtins if tool.get("read_only")] or ["__none__"]}[helper["tools"]]
            if helper["mcp"] and block.get("mcp"):
                servers = [name for name in helper["mcp_servers"] if not block_servers or name in block_servers]
            else:
                servers = ["__none__"]  # no MCP server is called that: no MCP tool at all
            row.update(prompt=helper.get("prompt") or "", tools=tools, mcp_servers=servers, model=helper.get("model") or "",
                       reasoning=helper.get("reasoning") or "", permission_mode=helper.get("permission_mode") or "")
        rows.append(row)
    return {"role": "leader" if block.get("start") else "member", "block": block["name"],
            "contacts": [{"name": name, "about": about} for name, about in contacts(scheme, block)], "helpers": rows}


# The engine's events of a team block's tools (sim_gui/engine/team_tools.py).
EVENTS = {"team_ask", "team_cancel", "team_finish", "team_helper", "team_helper_result", "team_helper_stop"}
ACTIVE = {"running", "waiting", "checking"}
BUSY = {"running", "starting", "waiting"}
DELEGATION = ("delegate_task", "continue_subagent", "list_subagents", "cancel_subagent", "subagent_output")
ANSWER_LIMIT = 60000
PROMPT_LIMIT = 20000  # what a turn's system prompt may hold (Bridge.send_message)
TASK_IN_RULES = 6000  # of the team's task in a member's rules: a webhook's whole log must not push the rest out
GRANT_AGE = 120  # seconds a subagent helper counts as started before its engine reports it


class TeamRunner:
    """The runs of schemes in the team mode, for SchemeRunner (which keeps the runs and their chats)."""

    def __init__(self, runner):
        self.runner = runner

    @property
    def bridge(self):
        return self.runner.bridge

    # A run's state --------------------------------------------------------------------------------
    def start(self, run: dict):
        scheme = run["scheme"]
        leader = next(block for block in scheme["blocks"] if block["start"])
        run["team"] = {"leader": leader["id"], "turns": 0, "reminded": False, "finishing": None, "leader_end": "",
                       "requests": {}, "helpers": {}, "cancelling": [], "numbers": {}, "grants": {},
                       "blocks": {block["id"]: {"chat": "", "request": "", "queue": [], "failed": False}
                                  for block in scheme["blocks"]}}
        self.runner.note(run, "schemeStarted", scheme["name"])
        self.to_leader(run, f'[Scheme "{scheme["name"]}" · you lead the team]\n<task>\n{run["task"]}\n</task>')

    def system(self, run: dict, block: dict) -> str:
        """The block's own words, then its team's rules (cut from its own words, never from the rules)."""
        rules = team_rules(run["scheme"], block, run["task"])
        own = block["prompt"].strip()[:max(0, PROMPT_LIMIT - len(rules) - 2)]
        return (own + "\n\n" if own else "") + rules

    def overrides(self, run: dict, block: dict) -> dict:
        """The block's chat settings: its own tools, MCP and model, its team, and no turn limit (the
        run has its own limits, and waiting for another block is no work)."""
        result = self.runner.overrides(block)
        # The team's own tools are never among those switched off (a block with chosen tools or none
        # still writes to its team, and the leader still finishes).
        result["disabled_tools"] = sorted(set(result["disabled_tools"]) - set(TEAM_TOOLS))
        result.update(scheme_block=False, turn_limit_enabled=False,
                      scheme_team=team_options(run["scheme"], block, self.bridge.tool_cache.get("builtins") or []))
        subagents = [helper for helper in block.get("helpers") or [] if helper["kind"] == "subagent"]
        if subagents:
            result["subagents_enabled"] = True
            # Room for every helper at its most at once (the app counts each helper's own limit).
            result["subagents_max_concurrent"] = min(8, max(int(result.get("subagents_max_concurrent") or 2),
                                                            sum(helper["max_parallel"] for helper in subagents)))
            if not block["subagents"]:
                # Its own subagents stay off: only its helpers run, through run_helper.
                result["disabled_tools"] = sorted(set(result["disabled_tools"]) | set(DELEGATION))
            if block["mcp"] and any(helper["mcp"] for helper in subagents):
                result["subagents_allow_mcp"] = True
        return result

    def chat_of(self, run: dict, block: dict) -> str:
        """The block's chat, made with its first message; it lasts the whole run."""
        slot = run["team"]["blocks"][block["id"]]
        if slot["chat"] and slot["chat"] in self.bridge.sessions:
            return slot["chat"]
        parent = self.bridge.sessions.get(run["chat"]) or {}
        session = self.bridge.store.create(run["project"], self.runner.settings.public())
        session.update(title=f"{block['name']} · {run['scheme']['name']}", parent_id=run["chat"],
                       workspace_id=parent.get("workspace_id", ""), scheme_block=block["id"],
                       overrides=self.overrides(run, block), **({"program_part": block["program"]} if block.get("program") else {}))
        self.bridge.sessions[session["id"]] = session
        slot["chat"] = run["chats"][block["id"]] = session["id"]
        self.runner.by_chat[session["id"]] = run["id"]
        return session["id"]

    def deliver(self, run: dict, block: dict, text: str) -> str:
        """A turn of the block with this message (the block is free); why it could not be begun, or ""."""
        chat = self.chat_of(run, block)
        run["visits"][block["id"]] = run["visits"].get(block["id"], 0) + 1
        scheme = run["scheme"]
        try:
            self.bridge.send_message({"id": chat, "text": text, "system_prompt": self.system(run, block),
                                      "scheduled": "scheme " + scheme["name"], "model": block["model"] or None,
                                      "permission_mode": block["permission_mode"] or scheme["permission_mode"]})
        except Exception as exc:
            why = f"{block['name']}: {exc}"[:300]
            self.runner.note(run, "schemeTeamFailed", why)
            return why
        return ""

    def to_leader(self, run: dict, text: str, answer: str = ""):
        """A turn of the leader. When it cannot be begun nobody is left to go on, so the run ends (answer: with what there is)."""
        why = self.deliver(run, self.runner.block(run, run["team"]["leader"]), text)
        if why:
            self.runner.finish(run, "failed", answer or self.runner.answer_of(self.leader_chat(run)), why)

    def busy(self, chat: str) -> bool:
        return bool(chat) and (self.bridge.sessions.get(chat) or {}).get("status") in BUSY

    def block_of(self, run: dict, chat: str) -> dict | None:
        identifier = next((key for key, slot in run["team"]["blocks"].items() if slot["chat"] == chat), None)
        return self.runner.block(run, identifier) if identifier else None

    def name(self, run: dict, identifier: str) -> str:
        return (self.runner.block(run, identifier) or {}).get("name", "")

    def busy_chats(self) -> set[str]:
        """Chats of the team runs going on: their engines stay (a block keeps its browser and state)."""
        chats = set()
        for run in self.runner.runs.values():
            if run.get("team") and run["status"] in ACTIVE:
                chats |= {slot["chat"] for slot in run["team"]["blocks"].values() if slot["chat"]}
                chats |= {row["chat"] for row in run["team"]["helpers"].values() if row.get("chat")}
        return chats

    def reply(self, chat: str, identifier: str, value: dict):
        process = self.bridge.processes.get(chat)
        if process is not None and identifier:
            process.write({"type": "answer", "id": identifier, "value": value})

    # The engines' events ------------------------------------------------------------------------
    def event(self, run: dict, chat: str, event: dict):
        payload = event.get("payload") or {}
        kind = event["type"]
        if kind == "team_ask":
            self.ask(run, chat, payload)
        elif kind == "team_cancel":
            self.cancel(run, chat, str(payload.get("id") or ""))
            self.settle(run)
        elif kind == "team_finish":
            self.finish_asked(run, chat, payload)
        elif kind == "team_helper":
            self.helper_asked(run, chat, payload)
        elif kind == "team_helper_result":
            self.helper_result(run, chat, payload)
        elif kind == "team_helper_stop":
            self.helper_stop(run, chat, payload)

    def edges(self, run: dict) -> dict[str, set[str]]:
        """Who waits for whom: the senders and receivers of the messages queued or worked on."""
        found: dict[str, set[str]] = {}
        for request in run["team"]["requests"].values():
            if request["status"] in {"queued", "working"}:
                found.setdefault(self.name(run, request["from"]), set()).add(self.name(run, request["to"]))
        return found

    def ask(self, run: dict, chat: str, payload: dict):
        """ask_block: the message goes to the block named, at once or after its queue."""
        team, scheme = run["team"], run["scheme"]
        identifier = str(payload.get("id") or "")
        sender = self.block_of(run, chat)
        if sender is None:
            self.reply(chat, identifier, {"error": "Refused: only the blocks of the team write to each other."})
            return
        allowed = [name for name, _about in contacts(scheme, sender)]
        target = self.runner.by_name(run, payload.get("block"))
        if target is None or target["id"] == sender["id"] or target["name"] not in allowed:
            listed = ", ".join(allowed) or "nobody (this block has no links)"
            self.reply(chat, identifier, {"error": f"Refused: you can write only to: {listed}."})
            return
        if team["turns"] >= scheme["max_turns"]:
            self.reply(chat, identifier, {"error": f"Refused: the scheme's limit of {scheme['max_turns']} turns is used up. "
                                                   "Finish with what you have."})
            return
        if would_deadlock(self.edges(run), sender["name"], target["name"]):
            self.reply(chat, identifier, {"error": f"Refused: {target['name']} is waiting for your answer right now. Put your "
                                                   "question at the end of your turn instead; it will answer by writing to you again."})
            return
        text = str(payload.get("message") or "").strip()[:120000]
        key = __import__("uuid").uuid4().hex[:10]
        team["requests"][key] = {"id": key, "reply": identifier, "caller_chat": chat, "from": sender["id"],
                                 "to": target["id"], "text": text, "status": "queued"}
        team["turns"] += 1
        if sender["id"] == team["leader"]:
            team["reminded"] = False  # the leader works again: a quiet team reminds it once more
            team["finishing"] = None  # and has not finished after all
        self.runner.note(run, "schemeTeamAsked", f"{sender['name']} → {target['name']}: {text[:160]}")
        slot = team["blocks"][target["id"]]
        slot["queue"].append(key)
        if not slot["request"] and not self.busy(slot["chat"]):
            self.next_message(run, target)

    def next_message(self, run: dict, block: dict):
        """A free block takes the first message of its queue."""
        team = run["team"]
        slot = team["blocks"][block["id"]]
        if any(team["requests"][key]["status"] == "queued" for key in slot["queue"]) and self.runner.held(run, block, lambda: self.held_message(run, block)):
            return
        while slot["queue"]:
            request = team["requests"][slot["queue"].pop(0)]
            if request["status"] != "queued":
                continue
            sender = self.name(run, request["from"])
            text = (f'[Message from "{sender}"]\n<message>\n{request["text"]}\n</message>\n'
                    f"Your answer at the end of this turn goes back to {sender}.")
            request["status"] = "working"
            slot["request"] = request["id"]
            if self.deliver(run, block, text):
                slot["request"] = ""
                request["status"] = "answered"
                self.reply(request["caller_chat"], request["reply"], {"error": f"{block['name']} could not start."})
                continue
            return

    def held_message(self, run: dict, block: dict):
        """A message that waited for a target to rest: taken now, unless the block has work again."""
        slot = run["team"]["blocks"][block["id"]]
        if not slot["request"] and not self.busy(slot["chat"]):
            self.next_message(run, block)

    def cancel(self, run: dict, chat: str, identifier: str):
        """The wait of a stopped turn: its message leaves the queue, or the work on it stops."""
        team = run["team"]
        for row in team["helpers"].values():
            row["waiters"] = [pair for pair in row.get("waiters") or [] if pair != [chat, identifier]]
            if row.get("caller_chat") == chat and row.get("reply") == identifier and row["status"] == "working":
                row["reply"] = ""  # a subsession the stopped turn waited for: its work stops too
                team["cancelling"].append(row["chat"])
                if self.bridge.processes.get(row["chat"]) is not None:
                    self.bridge.processes[row["chat"]].stop_turn()
        for request in team["requests"].values():
            if request["caller_chat"] != chat or request["reply"] != identifier or request["status"] not in {"queued", "working"}:
                continue
            working = request["status"] == "working"
            request["status"] = "cancelled"
            if working:
                target = team["blocks"][request["to"]]["chat"]
                team["cancelling"].append(target)
                process = self.bridge.processes.get(target)
                if process is not None:
                    process.stop_turn()

    def drop_waits(self, run: dict, chat: str):
        """A turn that ended (stopped, or its engine gone) waits for nothing any more."""
        for request in list(run["team"]["requests"].values()):
            if request["caller_chat"] == chat and request["status"] in {"queued", "working"}:
                self.cancel(run, chat, request["reply"])
        for row in list(run["team"]["helpers"].values()):
            if row.get("caller_chat") == chat and row.get("reply"):
                self.cancel(run, chat, row["reply"])
            row["waiters"] = [pair for pair in row.get("waiters") or [] if pair[0] != chat]

    def answer_text(self, chat: str, name: str) -> str:
        text = self.runner.answer_of(chat)
        if not text:
            return f"{name} ended its turn without an answer."
        if len(text) > ANSWER_LIMIT:
            return text[:ANSWER_LIMIT] + f"\n[The answer was cut at {ANSWER_LIMIT:,} characters.]"
        return text

    # A turn's end -----------------------------------------------------------------------------------
    def ending(self, chat: str, failed: bool, user_stop: bool) -> tuple[str, str]:
        """How a turn ended: "done", "user" (the user stopped it) or "error", with the error's words.
        The user's Stop marks the answer cancelled; a model's error or a crash, interrupted."""
        last = ((self.bridge.sessions.get(chat) or {}).get("messages") or [{}])[-1]
        if user_stop or last.get("cancelled"):
            return "user", ""
        if failed or last.get("interrupted"):
            said = next((block.get("text", "") for block in reversed(last.get("blocks") or []) if block.get("type") == "error"), "")
            return "error", said.strip()[:600] or "its engine stopped"
        return "done", ""

    def finished(self, run: dict, chat: str, failed: bool, user_stop: bool = False):
        team = run.get("team")
        if team is None or run["status"] not in ACTIVE:
            return  # a late event of a run that is over
        ours = chat in team["cancelling"]
        if ours:
            team["cancelling"].remove(chat)
        end, said = self.ending(chat, failed, user_stop)
        block = self.block_of(run, chat)
        if block is None:
            row = self.helper_of(run, chat)
            if row is not None:
                self.helper_finished(run, row, chat, end, said)
                self.later(run, None, failed)
            return
        slot = team["blocks"][block["id"]]
        request = team["requests"].get(slot["request"]) if slot["request"] else None
        if request is not None and request["status"] == "working":
            request["status"] = "answered"
            value = ({"answer": self.answer_text(chat, block["name"])} if end == "done"
                     else {"error": f"The user stopped {block['name']}'s turn."} if end == "user"
                     else {"error": f"{block['name']} stopped with an error: {said}"})
            self.reply(request["caller_chat"], request["reply"], value)
        slot["request"] = ""
        slot["failed"] = end == "error"
        if end != "done":
            self.drop_waits(run, chat)
        if block["id"] == team["leader"]:
            team["leader_end"] = "user" if end == "user" and not ours else "failed" if end == "error" else "self"
            if team["finishing"] is not None:
                answer, team["finishing"] = team["finishing"], None
                if end == "done":
                    self.checks(run, answer)
                    return
        self.later(run, block, failed)

    def later(self, run: dict, block: dict | None, failed: bool):
        """After a turn: the cost is weighed, the block takes its next message, a quiet team is settled.
        After an engine is gone (failed), only once the app has forgotten it: a message sent now would
        go to the process that just exited."""
        def go():
            if run["status"] not in ACTIVE or self.over_budget(run):
                return
            if block is not None:
                self.next_message(run, block)
            self.settle(run)
        if failed:
            QTimer.singleShot(0, go)
        else:
            go()

    def withdrawn(self, run: dict, chat: str):
        """Stop pressed while a chat's engine was still starting: its message was taken back with no
        turn's end, so the turn ends here, as the user's Stop."""
        self.finished(run, chat, False, user_stop=True)

    def turn_started(self, run: dict, chat: str):
        """A turn began in one of the run's chats (the user wrote there, or the team did)."""
        if run.get("team") and run["status"] == "waiting":
            run["status"] = "running"

    # The end of a run -------------------------------------------------------------------------------
    def leader_chat(self, run: dict) -> str:
        return run["team"]["blocks"][run["team"]["leader"]]["chat"]

    def finish_asked(self, run: dict, chat: str, payload: dict):
        """finish_scheme: accepted once the leader waits for nobody; the checks run when its turn ends."""
        team = run["team"]
        identifier = str(payload.get("id") or "")
        if chat != self.leader_chat(run):
            self.reply(chat, identifier, {"error": "Refused: only the leader ends the scheme."})
            return
        if any(row["caller_chat"] == chat and row["status"] in {"queued", "working"} for row in team["requests"].values()):
            self.reply(chat, identifier, {"error": "Refused: wait for the answers you asked for first."})
            return
        busy = [self.name(run, key) for key, slot in team["blocks"].items() if slot["chat"] != chat and self.busy(slot["chat"])]
        busy += [f"{row['name']} #{row['number']}" for row in team["helpers"].values()
                 if row["kind"] == "subsession" and row["status"] == "working"]
        if busy or any(row["status"] in {"queued", "working"} for row in team["requests"].values()):
            self.reply(chat, identifier, {"error": "Refused: the team is still working"
                                                   + (f" ({', '.join(busy)})" if busy else " (a message waits for an answer)")
                                                   + ": wait for it to finish, then call finish_scheme again."})
            return
        working = self.working_sessions(run)
        if working:
            self.reply(chat, identifier, {"error": f"Refused: session {working[0]} is still working: wait for it "
                                                   "(helper_result with wait) or stop it (stop_helper)."})
            return
        team["finishing"] = str(payload.get("answer") or "").strip()[:100000]
        self.runner.note(run, "schemeTeamFinishing", team["finishing"][:200])
        self.reply(chat, identifier, {"answer": "Accepted. End your turn now; the checks of the Finish card run next."})

    def working_sessions(self, run: dict) -> list[str]:
        """The session helpers of the run that still work, by their names."""
        return [f"{row['name']} #{row['number']}" for row in run["team"]["helpers"].values()
                if row["kind"] == "session" and row["status"] == "working"]

    def checks(self, run: dict, answer: str):
        """The leader called the task done: the Finish card's checks, then done, or back to the leader."""
        def failed(row):
            # Work sent back is a turn like any other: it costs, and a check that never passes would go on for ever.
            if self.over_budget(run):
                return
            team, limit = run["team"], run["scheme"]["max_turns"]
            if team["turns"] >= limit:
                self.runner.finish(run, "failed", answer, f"check failed: {row['step']} · limit of {limit} turns")
                return
            team["turns"] += 1
            text = (f'[Scheme "{run["scheme"]["name"]}"] finish_scheme was accepted, but the check `{row["step"]}` '
                    "failed. Fix what it shows (ask your team), then call finish_scheme again.\n\n"
                    + str(row.get("output") or "")[-6000:])
            self.runner.note(run, "schemeCheckFailed", f"{row['step']} → {self.name(run, run['team']['leader'])}")
            self.to_leader(run, text, answer)
        self.runner.run_checks(run, lambda: self.runner.finish(run, "done", answer), failed)

    def quiet(self, run: dict) -> bool:
        """Nobody of the team works: no chat of it busy, no message waiting, no helper at work."""
        team = run["team"]
        if any(row["status"] in {"queued", "working"} for row in team["requests"].values()):
            return False
        if any(row["status"] == "working" for row in team["helpers"].values()):
            return False
        chats = [slot["chat"] for slot in team["blocks"].values()] + [row.get("chat") for row in team["helpers"].values()]
        return not any(self.busy(chat) for chat in chats if chat)

    def settle(self, run: dict):
        """A quiet team whose leader has not finished: the leader is reminded once, then the run waits
        for the user (or, with nobody to wait for, ends)."""
        team = run["team"]
        if run["status"] != "running" or team["finishing"] is not None or not team["leader_end"] or not self.quiet(run):
            return
        if team["leader_end"] != "user" and not team["reminded"]:
            team["reminded"] = True
            self.to_leader(run, f'[Scheme "{run["scheme"]["name"]}"] The scheme is not finished and nobody in the team is '
                                "working now. Call finish_scheme with the final answer if the task is done, or keep working.")
            return
        if run["scheme"].get("unattended") or (run.get("origin") or {}).get("hook"):
            self.runner.finish(run, "failed", self.runner.answer_of(self.leader_chat(run)),
                               "the leader did not finish the scheme")
            return
        run["status"] = "waiting"
        self.runner.note(run, "schemeTeamWaiting", self.name(run, team["leader"]))
        parent = self.bridge.sessions.get(run["chat"])
        self.bridge.channels.notify("workflow", f"Workroom Agent · {run['scheme']['name']}",
                                    self.runner.settings.text("schemeTeamWaiting"), parent, "high")

    def run_cost(self, run: dict) -> float | None:
        """What the run's chats cost so far (the prices OpenRouter gives); None with no price at all."""
        total, priced = 0.0, False
        for chat in [*run["chats"].values(), *run["old_chats"]]:
            for message in (self.bridge.sessions.get(chat) or {}).get("messages") or []:
                cost = (message.get("usage") or {}).get("cost") if message.get("role") == "assistant" else None
                if isinstance(cost, (int, float)):
                    total, priced = total + float(cost), True
        return round(total, 6) if priced else None

    def over_budget(self, run: dict) -> bool:
        limit, minutes = run["scheme"].get("cost_limit") or 0, self.runner.loop(run)["minutes"]
        cost = self.run_cost(run) if limit else None
        if cost is not None and cost > limit:
            self.stop(run, f"cost limit ${limit:g}")
        elif minutes and self.runner.worked(run) >= minutes * 60:
            self.stop(run, f"time limit {minutes} min")
        else:
            return False
        return True

    def stop(self, run: dict, reason: str = ""):
        """Every turn of the run stops, nothing waits any more, and later events find a run that is over."""
        team = run["team"]
        for request in team["requests"].values():
            if request["status"] in {"queued", "working"}:
                request["status"] = "cancelled"
        for slot in team["blocks"].values():
            slot["queue"].clear()
        chats = [slot["chat"] for slot in team["blocks"].values()] + [row.get("chat") for row in team["helpers"].values()]
        busy = [chat for chat in chats if chat and self.busy(chat)]
        for row in team["helpers"].values():
            if row["status"] == "working":
                row["status"] = "stopped"
        run["status"] = "running"  # finish() ends only a run that goes on
        self.runner.finish(run, "stopped", self.runner.answer_of(self.leader_chat(run)) if self.leader_chat(run) else "",
                           reason)
        for chat in busy:
            process = self.bridge.processes.get(chat)
            if process is not None:
                process.stop_turn()  # its engine stays (the Finish card keeps engines): the turn ends by itself
            else:
                self.runner.let_go(chat)

    # Helpers ----------------------------------------------------------------------------------------
    def helper_of(self, run: dict, chat: str) -> dict | None:
        return next((row for row in run["team"]["helpers"].values() if row.get("chat") == chat), None)

    def working(self, run: dict, block: dict, helper: dict) -> int:
        """How many of this helper of this block work now (a subagent: in its block's engine)."""
        if helper["kind"] == "subagent":
            chat = run["team"]["blocks"][block["id"]]["chat"]
            definition = "helper-" + helper["id"]
            agents = [row for row in ((self.bridge.sessions.get(chat) or {}).get("subagents") or {}).values()
                      if row.get("agent") == definition]
            seen = {str(row.get("name") or "") for row in agents}
            grants = run["team"]["grants"].setdefault(definition, [])
            grants[:] = [row for row in grants if row[0] not in seen and time.time() - row[1] < GRANT_AGE]
            return sum(row.get("status") == "running" for row in agents) + len(grants)
        return sum(row["block"] == block["id"] and row["helper"] == helper["id"] and row["status"] == "working"
                   for row in run["team"]["helpers"].values())

    def helper_asked(self, run: dict, chat: str, payload: dict):
        """run_helper: a subagent is counted (its block's engine runs it), a subsession or a session
        gets a chat of its own (or the instance named goes on)."""
        team, scheme = run["team"], run["scheme"]
        identifier = str(payload.get("id") or "")
        block = self.block_of(run, chat)
        if block is None:
            self.reply(chat, identifier, {"error": "Refused: only the blocks of the team have helpers."})
            return
        wanted = str(payload.get("helper") or "").strip().casefold()
        helper = next((row for row in block.get("helpers") or [] if row["name"].casefold() == wanted), None)
        if helper is None:
            names = ", ".join(row["name"] for row in block.get("helpers") or []) or "none"
            self.reply(chat, identifier, {"error": f"Refused: your helpers are: {names}."})
            return
        task = str(payload.get("task") or "").strip()[:120000]
        instance = str(payload.get("instance") or "").strip()
        row = team["helpers"].get(instance) if instance and helper["kind"] != "subagent" else None
        if instance and helper["kind"] != "subagent" and (row is None or row["block"] != block["id"] or row["helper"] != helper["id"]):
            self.reply(chat, identifier, {"error": f"Refused: {helper['name']} has no instance {instance}."})
            return
        if row is not None and row["status"] == "working":
            self.reply(chat, identifier, {"error": f"Refused: {row['name']} #{row['number']} is still working."})
            return
        if team["turns"] >= scheme["max_turns"]:
            self.reply(chat, identifier, {"error": f"Refused: the scheme's limit of {scheme['max_turns']} turns is used up. "
                                                   "Finish with what you have."})
            return
        if row is None and self.working(run, block, helper) >= helper["max_parallel"]:
            self.reply(chat, identifier, {"error": f"Refused: {helper['name']} already runs {helper['max_parallel']} at once; "
                                                   "wait for one to finish."})
            return
        team["turns"] += 1
        if block["id"] == team["leader"]:
            team["reminded"], team["finishing"] = False, None
        if row is None:
            key = f"{block['id']}/{helper['id']}"
            team["numbers"][key] = number = team["numbers"].get(key, 0) + 1
        else:
            number = row["number"]
        self.runner.note(run, "schemeTeamHelper", f"{block['name']} → {helper['name']} #{number}: {task[:160]}")
        if helper["kind"] == "subagent":
            name = f"{helper['name']} #{number}"
            if not instance:  # counted until the engine reports it running (see working)
                team["grants"].setdefault("helper-" + helper["id"], []).append([name, time.time()])
            self.reply(chat, identifier, {"ok": True, "name": name, "definition": "helper-" + helper["id"]})
            return
        if row is None:
            key = __import__("uuid").uuid4().hex[:8]
            row = team["helpers"][key] = {"id": key, "block": block["id"], "helper": helper["id"], "name": helper["name"],
                                          "kind": helper["kind"], "number": number, "chat": "", "status": "working",
                                          "reply": "", "caller_chat": "", "waiters": []}
            self.helper_chat(run, block, helper, row)
        row.update(status="working", caller_chat=chat, reply=identifier if helper["kind"] == "subsession" else "")
        text = f'[Task from "{block["name"]}"]\n<task>\n{task}\n</task>'
        try:
            self.bridge.send_message({"id": row["chat"], "text": text, "system_prompt": self.helper_system(run, block, helper),
                                      "scheduled": "scheme " + scheme["name"], "model": helper["model"] or block["model"] or None,
                                      "permission_mode": helper["permission_mode"] or block["permission_mode"] or scheme["permission_mode"]})
        except Exception as exc:
            row.update(status="failed", reply="")
            self.reply(chat, identifier, {"error": f"{helper['name']} could not start: {exc}"})
            return
        if helper["kind"] == "session":
            self.reply(chat, identifier, {"instance": row["id"], "started": True})

    def helper_system(self, run: dict, block: dict, helper: dict) -> str:
        rules = (f'[Scheme "{run["scheme"]["name"]}": you are "{helper["name"]}", a helper of the block "{block["name"]}". '
                 "It sees only your last message of a turn: end with what it needs. Others may be working in the same "
                 "folder at the same time.]")
        own = (helper.get("prompt") or "").strip()[:max(0, PROMPT_LIMIT - len(rules) - 2)]
        return (own + "\n\n" if own else "") + rules

    def helper_chat(self, run: dict, block: dict, helper: dict, row: dict):
        """A subsession's chat, under its block's; a session's, a chat of its own in the list."""
        block_chat = run["team"]["blocks"][block["id"]]["chat"]
        parent = self.bridge.sessions.get(run["chat"]) or {}
        session = self.bridge.store.create(run["project"], self.runner.settings.public())
        session.update(title=f"{helper['name']} #{row['number']} · {block['name']}",
                       parent_id=block_chat if helper["kind"] == "subsession" else "",
                       workspace_id=parent.get("workspace_id", ""), scheme_helper=row["id"],
                       overrides=helper_overrides(self.runner, block, helper),
                       **({"program_part": block["program"]} if block.get("program") else {}))
        if helper["kind"] == "session":
            session["description"] = ("\u21b3 " + ((self.bridge.sessions.get(block_chat) or {}).get("title") or block["name"]))[:120]
        self.bridge.sessions[session["id"]] = session
        row["chat"] = run["chats"]["helper:" + row["id"]] = session["id"]
        self.runner.by_chat[session["id"]] = run["id"]

    def helper_finished(self, run: dict, row: dict, chat: str, end: str, said: str = ""):
        row["status"] = {"done": "done", "user": "stopped", "error": "failed"}[end]
        name = f"{row['name']} #{row['number']}"
        answer = self.answer_text(chat, name) if row["status"] == "done" else ""
        if row.get("reply"):
            value = ({"answer": answer, "instance": row["id"]} if row["status"] == "done"
                     else {"error": f"{name} stopped with an error: {said}" if end == "error" else f"{name} was stopped."})
            self.reply(row["caller_chat"], row["reply"], value)
            row["reply"] = ""
        for waiter, identifier in row.get("waiters") or []:
            self.reply(waiter, identifier, {"status": row["status"], "answer": answer})
        row["waiters"] = []

    def helper_row(self, run: dict, chat: str, payload: dict) -> dict | None:
        block = self.block_of(run, chat)
        row = run["team"]["helpers"].get(str(payload.get("instance") or "").strip())
        if block is None or row is None or row["block"] != block["id"]:
            self.reply(chat, str(payload.get("id") or ""), {"error": "Refused: no helper of yours has that instance."})
            return None
        return row

    def helper_result(self, run: dict, chat: str, payload: dict):
        """helper_result: a session's state and its last answer, now or (wait) when its turn ends."""
        row = self.helper_row(run, chat, payload)
        if row is None:
            return
        identifier = str(payload.get("id") or "")
        if row["status"] == "working" and payload.get("wait"):
            row["waiters"].append([chat, identifier])
            return
        answer = self.answer_text(row["chat"], row["name"]) if row["status"] == "done" else ""
        self.reply(chat, identifier, {"status": row["status"], "answer": answer})

    def helper_stop(self, run: dict, chat: str, payload: dict):
        row = self.helper_row(run, chat, payload)
        if row is None:
            return
        identifier = str(payload.get("id") or "")
        if row["status"] != "working":
            self.reply(chat, identifier, {"answer": f"{row['name']} #{row['number']} is not working ({row['status']})."})
            return
        row["status"] = "stopped"
        process = self.bridge.processes.get(row["chat"])
        if process is not None:
            process.stop_turn()
        self.reply(chat, identifier, {"answer": f"{row['name']} #{row['number']} is stopped."})


    # What a run shows -----------------------------------------------------------------------------------
    @staticmethod
    def thinking(messages) -> bool:
        """Its model reasons now: the answer being written ends with its thinking (as the chat shows it)."""
        last = (messages or [{}])[-1]
        blocks = last.get("blocks") or []
        return last.get("role") == "assistant" and not last.get("complete") and bool(blocks) and blocks[-1].get("type") == "thinking"

    def view(self, run: dict) -> dict:
        """For the schemes window: each block's state (working, waiting for whom, its queue, thinking),
        the messages being answered, and every helper's instances with their chats."""
        team = run["team"]
        waits: dict[str, list[str]] = {}
        for request in team["requests"].values():
            if request["status"] in {"queued", "working"}:
                waits.setdefault(request["from"], []).append(self.name(run, request["to"]))
        for row in team["helpers"].values():
            if row["status"] == "working" and row.get("reply"):  # a subsession its block waits for
                waits.setdefault(row["block"], []).append(f"{row['name']} #{row['number']}")
        blocks = {}
        for block in run["scheme"]["blocks"]:
            slot = team["blocks"][block["id"]]
            busy = self.busy(slot["chat"])
            messages = (self.bridge.sessions.get(slot["chat"]) or {}).get("messages")
            state = ("waiting" if busy and waits.get(block["id"]) else "working" if busy
                     else "failed" if slot["failed"] else "idle")
            blocks[block["id"]] = {"chat": slot["chat"], "state": state, "waiting_for": waits.get(block["id"], []) if busy else [],
                                   "queued": sum(team["requests"][key]["status"] == "queued" for key in slot["queue"]),
                                   "thinking": bool(busy and self.thinking(messages))}
        helpers: dict[str, dict[str, list]] = {}
        for row in team["helpers"].values():
            session = self.bridge.sessions.get(row["chat"]) or {}
            helpers.setdefault(row["block"], {}).setdefault(row["helper"], []).append({
                "instance": row["id"], "number": row["number"], "kind": row["kind"], "chat": row["chat"], "subagent": "",
                "status": row["status"], "thinking": row["status"] == "working" and self.thinking(session.get("messages")),
                "browser": bool(session.get("browser_connected"))})
        states = {"running": "working", "completed": "done", "error": "failed", "cancelled": "stopped"}
        for block in run["scheme"]["blocks"]:
            chat = team["blocks"][block["id"]]["chat"]
            agents = ((self.bridge.sessions.get(chat) or {}).get("subagents") or {}).values()
            for helper in block.get("helpers") or []:
                if helper["kind"] != "subagent":
                    continue
                rows = [agent for agent in agents if agent.get("agent") == "helper-" + helper["id"]]
                for index, agent in enumerate(rows, 1):
                    number = re.search(r"#(\d+)$", str(agent.get("name") or ""))
                    status = states.get(agent.get("status"), "done")
                    helpers.setdefault(block["id"], {}).setdefault(helper["id"], []).append({
                        "instance": agent["id"], "number": int(number.group(1)) if number else index, "kind": "subagent",
                        "chat": chat, "subagent": agent["id"], "status": status,
                        "thinking": status == "working" and self.thinking(agent.get("messages")), "browser": False})
        return {"leader": team["leader"], "turns": team["turns"], "max_turns": run["scheme"]["max_turns"],
                "cost": self.run_cost(run), "cost_limit": run["scheme"].get("cost_limit") or 0, "blocks": blocks,
                "calls": [{"from": row["from"], "to": row["to"], "status": row["status"]} for row in team["requests"].values()
                          if row["status"] in {"queued", "working"}],
                "helpers": helpers}


def helper_overrides(runner, block: dict, helper: dict) -> dict:
    """A subsession's or a session's chat settings: the helper's tools, MCP and subagents, its model
    (its own server from Settings -> Other models, or its block's), no team tools, no turn limit."""
    from .schemes import clean_advanced
    own = block.get("advanced") or clean_advanced({}, block["name"])
    advanced = {**clean_advanced({}, helper["name"]), "profile": helper["profile"] or own.get("profile") or "",
                "reasoning": helper["reasoning"], "mcp_servers": list(helper["mcp_servers"])}
    pseudo = {"name": helper["name"], "tools": helper["tools"], "tool_list": helper["tool_list"], "mcp": helper["mcp"],
              "subagents": helper["subagents"], "model": helper["model"] or (block.get("model") if not helper["profile"] else ""),
              "connection": (helper if helper["model"] else block).get("connection") or "",
              "advanced": advanced}
    result = runner.overrides(pseudo)
    result.update(scheme_block=False, turn_limit_enabled=False)
    result.pop("scheme_team", None)
    return result
