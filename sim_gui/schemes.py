"""Schemes: a task worked through by a chain of agent blocks.

A block is an agent with its own system prompt, its own tools (all, read-only, chosen ones or
none), MCP and subagents on or off, and its own model. Links join blocks: a link passes the block's
result on always, when the block is confident, when it is not, when its result mentions some text,
or by the user's own condition in words, which the block reads and judges itself (the editor's
templates fill in their words; changing them makes the condition the user's own). Every block is
told all its links and their conditions. One block may be the
main one: it checks the result against what the scheme counts as done, and either finishes or sends
the work back to an earlier block with its feedback, which continues its own conversation or starts
over. After a finished run: notify the channels, commit or push with Git, run a command.

Each block works in a chat of its own (a child of the run's chat, which keeps the log). A block ends
its answer with a handoff the runner reads:

    <handoff>{"confident": true, "route": "Reviewer", "output": "..."}</handoff>

and the main block with {"done": true} or {"done": false, "back_to": "Coder", "context": "keep",
"feedback": "..."}. A step limit stops a scheme that would go round for ever. A round is over when work
goes back to a block that worked in it; the scheme may say after how many the loop ends, or by what else
(clean_loop), and then the work goes on past the loop with what there is.
"""
from __future__ import annotations

import json
import re
import secrets
import time
import uuid
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from .scheme_team import EVENTS as TEAM_EVENTS, TEAM_TOOLS, TeamRunner, clean_helpers, clean_money
from .services import connections
from .services.programs import PROGRAM_TOOLS, RuleProblem, clean_part
from .services.store import apply_event

TOOL_MODES = {"all", "read", "chosen", "none"}
CONDITIONS = {"always", "confident", "unsure", "contains", "decide"}
WORDED = {"contains", "decide"}  # the link's words: what to look for, or the user's own condition
# How a block is told about a link the app checks itself.
CHECKED = {"always": "always", "confident": 'when you are sure of your part ("confident": true)',
           "unsure": 'when you are not sure: something is missing, broken or unclear ("confident": false)'}
MODES = {"", "default", "acceptEdits", "bypassPermissions", "plan"}
GIT = {"none", "commit", "push"}
GOING = {"running", "waiting", "checking"}  # a run that is not over
LONG_HOLD = 600  # seconds: a pause of a target the user is told of
NAME = re.compile(r"[\w .,()'&+/-]{1,40}")
# A block's advanced settings: each one empty ("inherit") keeps the app's own.
REASONING = {"", "off", "low", "medium", "high"}
SWITCHES = {"skills": "skills_enabled", "memory": "persistent_memory", "vision": "vision_enabled",
            "subagents_tools": "subagents_allow_tools", "subagents_mcp": "subagents_allow_mcp"}
NUMBERS = {"context_tokens": ("model_context_tokens", 1024, 10_000_000), "tool_concurrency": ("max_tool_concurrency", 1, 64),
           "silence_timeout": ("model_silence_timeout", 0, 3600), "subagents_max": ("subagents_max_concurrent", 1, 8),
           "subagents_turns": ("subagents_max_turns", 0, 1_000_000), "subagents_timeout": ("subagents_timeout", 0, 604800)}


def clean_advanced(raw, block_name: str) -> dict:
    """A block's advanced settings, checked: its model profile, reasoning, generation parameters,
    MCP servers and tools, subagents and the rest. Raises ValueError naming the block."""
    from .services import sampling
    raw = raw if isinstance(raw, dict) else {}
    reasoning = str(raw.get("reasoning") or "")
    if reasoning not in REASONING:
        raise ValueError(f"Block {block_name}: unknown reasoning effort")
    try:
        chosen = sampling.clean(raw.get("sampling") or {})
    except ValueError as exc:
        raise ValueError(f"Block {block_name}: {exc}") from None
    result = {"profile": str(raw.get("profile") or "")[:64], "reasoning": reasoning, "sampling": chosen,
              "mcp_servers": sorted({str(name)[:100] for name in raw.get("mcp_servers") or [] if str(name).strip()})[:50],
              # "server/tool": an MCP tool this block goes without.
              "mcp_tools_off": sorted({str(name)[:200] for name in raw.get("mcp_tools_off") or [] if "/" in str(name)})[:500]}
    for key in SWITCHES:
        value = str(raw.get(key) or "")
        if value not in {"", "on", "off"}:
            raise ValueError(f"Block {block_name}: {key} is on, off or inherited")
        result[key] = value
    for key, (_option, low, high) in NUMBERS.items():
        value = raw.get(key)
        if value is None or value == "":
            result[key] = None
            continue
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            raise ValueError(f"Block {block_name}: {key} must be a whole number") from None
        if not low <= number <= high:
            raise ValueError(f"Block {block_name}: {key} is {low}–{high}")
        result[key] = number
    return result


# Why a loop ended, as the block after it reads that; the user reads it in their language (schemeLoop_…).
LOOP_ENDS = {"repeated": "every finding was reproduced", "quiet": "{limit} rounds in a row brought nothing new", "rounds": "all {limit} rounds are used",
             "minutes": "{limit} minutes of work are over", "cost": "${limit} are spent"}


def clean_loop(raw) -> dict:
    """When going round ends: after "rounds", when the run's findings were all "repeated", after "quiet"
    rounds in a row that brought nothing new, after "minutes" of work, or when "cost" dollars are spent (0:
    no such limit, only the scheme's steps count). The two about findings are for schemes that look for them,
    under a security program: a loop where a text goes from its writer to its editor has none to bring."""
    raw = raw if isinstance(raw, dict) else {}

    def whole(key, most):
        try:
            return max(0, min(most, int(float(raw.get(key) or 0))))
        except (TypeError, ValueError, OverflowError):
            return 0
    return {"rounds": whole("rounds", 100), "repeated": bool(raw.get("repeated")), "quiet": whole("quiet", 20),
            "minutes": whole("minutes", 10080), "cost": clean_money(raw.get("cost"))}


def clean_block_part(raw, block_name: str) -> dict | None:
    """What a block has of the security program of the scheme's folder, None for all of it."""
    try:
        return clean_part(raw)
    except RuleProblem as exc:
        raise ValueError(f'Block {block_name}: "{exc.text}" is not a target it can have') from None
    except ValueError:
        raise ValueError(f"Block {block_name}: one of its machines has a name no machine can have") from None


def asked_in(question: dict) -> str:
    """What a card is about, in a line: the command it shows, else its words."""
    view = question.get("view") or {}
    command = next((row[1] for row in view.get("rows") or [] if len(row) == 2 and row[0] == "$"), "")
    return " ".join(str(command or question.get("message") or view.get("title") or "").split())[:200]


HANDOFF = re.compile(r"<handoff>((?:(?!<handoff>).)*?)</handoff>", re.S | re.I)


def clean_scheme(raw: dict) -> dict:
    """A scheme as the editor sends it, checked. Raises ValueError naming what is wrong."""
    if not isinstance(raw, dict):
        raise ValueError("A scheme must be an object")
    name = " ".join(str(raw.get("name") or "").split())[:60]
    if not name:
        raise ValueError("Give the scheme a name")
    project = str(raw.get("project") or "").strip()
    if project and not Path(project).expanduser().is_dir():
        raise ValueError("The scheme's folder does not exist: " + project)
    blocks, seen_names = [], set()
    for row in (raw.get("blocks") or [])[:30]:
        block_name = " ".join(str(row.get("name") or "").split())[:40]
        if not NAME.fullmatch(block_name or "-x-") or not block_name:
            raise ValueError("Every block needs a name: letters, digits and simple punctuation")
        if block_name.casefold() in seen_names or block_name.casefold() == "done":
            raise ValueError(f"Two blocks are called {block_name}, or one is called done")
        seen_names.add(block_name.casefold())
        tools = str(row.get("tools") or "all")
        mode = str(row.get("permission_mode") or "")
        if tools not in TOOL_MODES or mode not in MODES:
            raise ValueError(f"Block {block_name}: unknown tools or permission mode")
        blocks.append({
            "id": str(row.get("id") or secrets.token_hex(4))[:20], "name": block_name,
            "prompt": str(row.get("prompt") or "")[:20000], "x": float(row.get("x") or 0), "y": float(row.get("y") or 0),
            "main": bool(row.get("main")), "start": bool(row.get("start")), "tools": tools,
            "tool_list": [str(item) for item in (row.get("tool_list") or []) if str(item).isidentifier()][:200],
            "mcp": bool(row.get("mcp")), "subagents": bool(row.get("subagents")), "model": str(row.get("model") or "")[:200],
            "connection": str(row.get("connection") or "")[:40],
            "permission_mode": mode, "advanced": clean_advanced(row.get("advanced"), block_name),
            # Settings -> Bug bounty: its part of the program of the scheme's folder, never more than that has.
            "program": clean_block_part(row.get("program"), block_name),
            # Its questions: to the block that handed it the work first (the user when that one does
            # not know), or straight to the user.
            "asks": "user" if row.get("asks") == "user" else "sender",
            # The team mode: its helpers (subagents, subsessions, sessions); a chain keeps them unused.
            "helpers": clean_helpers(row.get("helpers"), block_name)})
    if not blocks:
        raise ValueError("A scheme needs at least one block")
    ids = {block["id"] for block in blocks}
    if len(ids) != len(blocks):
        raise ValueError("Two blocks share an id")
    if sum(block["main"] for block in blocks) > 1:
        raise ValueError("Only one block can be the main one")
    starts = [block for block in blocks if block["start"]]
    if len(starts) > 1:
        raise ValueError("Only one block can start the scheme")
    if not starts:
        blocks[0]["start"] = True
    links = []
    for row in (raw.get("links") or [])[:100]:
        source, target = str(row.get("from") or ""), str(row.get("to") or "")
        kind = str(row.get("kind") or "always")
        if source not in ids or target not in ids or source == target:
            raise ValueError("A link must join two different blocks")
        if any(link["from"] == source and link["to"] == target for link in links):
            continue  # one link each way between two blocks: a second one could never be chosen
        if kind not in CONDITIONS:
            raise ValueError("Unknown link condition: " + kind)
        text = " ".join(str(row.get("text") or "").split())[:1000] if kind in WORDED else ""
        if kind in WORDED and not text:
            raise ValueError("A link that checks the text or has its own condition needs its words")
        links.append({"id": str(row.get("id") or secrets.token_hex(4))[:20], "from": source, "to": target, "kind": kind,
                      "text": text, "context": "fresh" if row.get("context") == "fresh" else "keep",
                      # The team mode: what the two blocks talk about (their link works both ways).
                      "about": " ".join(str(row.get("about") or "").split())[:200]})
    after = raw.get("after") if isinstance(raw.get("after"), dict) else {}
    git = str(after.get("git") or "none")
    if git not in GIT:
        raise ValueError("Unknown Git step")
    checks = raw.get("checks") if isinstance(raw.get("checks"), dict) else {}
    on_fail = str(checks.get("on_fail") or "stop")
    if on_fail != "stop" and on_fail not in ids:
        on_fail = "stop"  # the block it named was removed
    finish = raw.get("finish") if isinstance(raw.get("finish"), dict) else {}

    def lines(value):
        rows = value if isinstance(value, list) else str(value or "").splitlines()
        return [str(row).strip()[:2000] for row in rows if str(row).strip()][:10]
    try:
        turns = int(float(raw.get("max_turns") or 60))
    except (TypeError, ValueError):
        turns = 60
    return {
        "id": str(raw.get("id") or secrets.token_hex(5))[:20], "name": name,
        # "team": the start block leads a team; "chain": block after block.
        "mode": "team" if raw.get("mode") == "team" else "chain",
        "max_turns": max(1, min(500, turns)) if turns > 0 else 60, "cost_limit": clean_money(raw.get("cost_limit")),
        "project": str(Path(project).expanduser().resolve()) if project else "",
        "done_when": str(raw.get("done_when") or "")[:5000],
        "max_steps": max(1, min(100, int(raw.get("max_steps") or 20))), "loop": clean_loop(raw.get("loop")),
        "permission_mode": str(raw.get("permission_mode") or "acceptEdits") if str(raw.get("permission_mode") or "acceptEdits") in MODES - {""} else "acceptEdits",
        "close_engines": bool(raw.get("close_engines", True)),
        # Runs with nobody at the computer (at night, from a webhook): no question waits for the user;
        # what the block before cannot answer, the asking block decides itself.
        "unattended": bool(raw.get("unattended")),
        # Each run on a branch of its own (a git worktree): the user's working copy is never touched.
        "worktree": bool(raw.get("worktree")),
        # Commands run when the scheme calls the task done; all must succeed, or the work goes back.
        "checks": {"commands": lines(checks.get("commands")), "on_fail": on_fail},
        # Then: tell the channels, Git, commands (an older scheme had one "command").
        "after": {"notify": bool(after.get("notify", True)), "git": git,
                  "commands": lines(after.get("commands") if "commands" in after else after.get("command"))},
        "finish": {"x": float(finish.get("x") or 0), "y": float(finish.get("y") or 0)},
        "blocks": blocks, "links": links, "updated": time.time()}


def yes(value) -> bool:
    """A handoff's yes: true, or a word for it ("true", "yes", 1). Small models write booleans as
    strings, and "false" or "no" as a string is no yes; anything unclear is no."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return isinstance(value, str) and value.strip().lower() in {"true", "yes", "y", "1", "да"}


def parse_handoff(text: str) -> dict:
    """The block's handoff from its answer; without a readable one, the whole answer, unsure."""
    found = HANDOFF.findall(text or "")
    body = (text or "").strip()
    if found:
        raw = re.sub(r"^```(?:json)?\s*|(?<!\s)\s*```$", "", found[-1].strip())
        body = HANDOFF.sub("", text).strip()
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                data.setdefault("output", body)
                data["output"] = str(data.get("output") or body)
                if "done" in data:
                    data["done"] = yes(data["done"])
                data["confident"] = yes(data["confident"] if "confident" in data else data.get("done"))
                return data
        except ValueError:
            pass
    return {"confident": False, "output": body, "unreadable": True}


class SchemeRunner(QObject):
    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.runs: dict[str, dict] = {}
        self.by_chat: dict[str, str] = {}
        self.waiting: list[tuple] = []  # runs that start once the engine's tool list is known
        self.team = TeamRunner(self)  # the runs of schemes in the team mode

    @property
    def settings(self):
        return self.bridge.settings

    # The schemes -------------------------------------------------------------------------------
    def rows(self) -> list[dict]:
        return list(self.settings.values.get("schemes") or [])

    def public(self) -> dict:
        tools = [{"name": row.get("name"), "read_only": bool(row.get("read_only")), "destructive": bool(row.get("destructive")),
                  "description": str(row.get("description") or "")[:160]} for row in self.bridge.tool_cache.get("builtins") or []
                 if row.get("name") not in {*TEAM_TOOLS, *PROGRAM_TOOLS}]  # what a team or a security program brings is never a choice
        values = self.settings.values
        cache = self.bridge.tool_cache.get("mcp") or {}
        mcp = sorted(set(values.get("mcp_enabled") or []) | set(cache.keys()))
        # For a block's advanced settings: the other models (never their keys), each MCP server's
        # tools as far as a chat has seen them, and the app's own values a block inherits.
        profiles = [{"id": row.get("id"), "name": row.get("name") or row.get("model"), "model": row.get("model") or "",
                     "provider": row.get("api_provider") or "auto"} for row in values.get("external_agents") or [] if row.get("id")]
        mcp_tools = {name: [str(tool.get("name")) for tool in (cache.get(name) or {}).get("tools") or [] if tool.get("name")]
                     for name in mcp}
        inherited = {option: values.get(option) for option, _low, _high in NUMBERS.values()}
        inherited.update({option: bool(values.get(option)) for option in SWITCHES.values()})
        inherited.update(sampling=values.get("sampling") or {}, mcp_enabled=list(values.get("mcp_enabled") or []),
                         reasoning=values.get("reasoning_effort") if values.get("use_think") else "off")
        # A run that goes on is always there, however old: its Stop is with it. Of those that are over, the last ones.
        over = [run["id"] for run in self.runs.values() if run["status"] not in GOING][:-20]
        return {"schemes": self.rows(), "runs": [self.run_view(run) for run in list(self.runs.values()) if run["id"] not in over],
                "tools": tools, "mcp": mcp, "mcp_tools": mcp_tools, "profiles": profiles, "inherited": inherited,
                "default_project": values.get("default_project", "")}

    def facts_of(self, run: dict) -> dict:
        """What each block's last turn really did, in one line (services/turn_facts.py). The scheme's own checks run
        after every edit: once they have passed, none is called unchecked."""
        passed = bool(run.get("checks")) and all(row["ok"] for row in run["checks"])
        team = run.get("team")
        chats = {block: row.get("chat") for block, row in team["blocks"].items()} if team is not None else \
            {step["block"]: step.get("chat") for step in run["steps"]}
        found = {}
        for block, chat in chats.items():
            last = next((row for row in reversed((self.bridge.sessions.get(chat) or {}).get("messages") or []) if row.get("role") == "assistant"), {})
            facts = last.get("facts")
            if not facts:
                continue
            states = [state for state in (facts["state"], *facts["also"]) if not passed or state not in {"unchecked", "stale"}]
            if states:
                found[block] = self.bridge.facts_line({"facts": {**facts, "state": states[0], "also": states[1:]}})
        return found

    def run_view(self, run: dict) -> dict:
        facts = self.facts_of(run)
        end = run["loop_end"] or {}
        # What the run brought to its security program, {} where none is in force.
        told = self.bridge.program_hub.progress(self.bridge.sessions.get(run["chat"]), run["id"]) if run.get("team") is None else {}
        return {**{key: run[key] for key in ("id", "scheme_id", "name", "task", "status", "chat", "steps", "started",
                                             "finished", "result", "reason", "current_block")}, **({"facts": facts} if facts else {}),
                # What it waits for: a card of a block's chat, or a target of the security program that is left alone for a while.
                "waits": self.waits(run), "hold": max(run["holds"].values(), key=lambda hold: hold["seconds"], default=None),
                # A chain: which round it is, of how many, why it goes round no more (with the limit that ended it), and
                # its findings: how many, how many of them were done again, how much is new in this round.
                "loop": {"round": run["round"], "rounds": self.loop(run)["rounds"], "why": end.get("why", ""), "limit": end.get("limit", ""),
                         "found": told.get("found"), "repeated": told.get("repeated"), "news": told["news"].get(run["round"], 0) if told else None},
                # A block asking the one before it, while that one answers.
                "asking": ", ".join(f'{row["asker"]} → {row["answerer"]}' for row in (run.get("consults") or {}).values()),
                # A team: who works, who waits for whom, the helpers at work (sim_gui/scheme_team.py).
                **({"team": self.team.view(run)} if run.get("team") is not None else {})}

    def waits(self, run: dict) -> dict | None:
        """The card in one of its chats that the run waits for."""
        for chat in run["chats"].values() if run["status"] == "running" else ():
            session = self.bridge.sessions.get(chat) or {}
            if session.get("status") == "waiting" and session.get("question"):
                return {"block": self.where(chat).get("block", ""), "chat": chat, "kind": session["question"].get("kind"), "what": asked_in(session["question"])}
        return None

    def where(self, chat: str) -> dict:
        """The place of a chat in a run that goes on, as a security program's cards and journal name it:
        {"run", "scheme", "block", "round"}; {} for any other chat. Asked from the relay's thread too."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is None:
            return {}
        key = next((key for key, value in list(run["chats"].items()) if value == chat), "")
        helper = (run.get("team") or {}).get("helpers", {}).get(key.partition(":")[2]) if key.startswith("helper:") else None
        block = self.block(run, helper["block"] if helper else key) or {}
        name = f"{helper['name']} #{helper['number']} · {block.get('name', '')}" if helper else block.get("name", "")
        return {"run": run["id"], "scheme": run["name"], "block": name,
                "round": run["round"] if run.get("team") is None else run["visits"].get(block.get("id"), 1)}

    def held(self, run: dict, block: dict, go) -> bool:
        """Whether the run waits before this block starts: a target of its security program is left alone for
        a while (it answers with errors, or asked for that). The whole scheme waits, not one block, and goes
        on by itself: go()."""
        hold = self.bridge.program_hub.paused(self.bridge.sessions.get(run["chat"]), block.get("program"))
        self.rests(run, "hold:" + block["id"], hold is not None)
        if hold is None:
            run["holds"].pop(block["id"], None)
            return False
        if not run["holds"]:
            self.note(run, "schemeHeld", f"{hold['host']} · {hold['seconds']} s")
            if hold["seconds"] >= LONG_HOLD:
                self.bridge.channels.notify("workflow", f"Workroom Agent · {run['name']}", f"{self.settings.text('schemeHeld')} ({hold['host']}, "
                                            f"{round(hold['seconds'] / 60)} min)", self.bridge.sessions.get(run["chat"]), "normal")
        run["holds"][block["id"]] = hold
        QTimer.singleShot(min(hold["seconds"], 5) * 1000, lambda: go() if run["status"] == "running" else None)
        return True

    # Rounds ------------------------------------------------------------------------------------
    @staticmethod
    def loop(run: dict) -> dict:
        return run["scheme"].get("loop") or clean_loop(None)

    @staticmethod
    def rests(run: dict, what: str, on: bool):
        """The run waits (for the user's answer to a card, for a target), or waits no more: no time of work."""
        idle = run["idle"]
        if on and what not in idle["by"]:
            idle["by"].append(what)
            idle["since"] = idle["since"] or time.time()
        elif not on and what in idle["by"]:
            idle["by"].remove(what)
            if not idle["by"]:
                idle["total"] += time.time() - idle["since"]
                idle["since"] = None

    def asked(self, chat: str, waits: bool):
        """A card opened in one of its chats, or was answered (Bridge.receive)."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is not None:
            self.rests(run, chat, waits)

    @staticmethod
    def worked(run: dict) -> float:
        """The seconds the run has worked, without those it waited."""
        now, idle = time.time(), run["idle"]
        return now - run["started"] - idle["total"] - (now - idle["since"] if idle["since"] else 0)

    def loop_over(self, run: dict) -> dict | None:
        """Why the work goes round no more ({"why", "limit", "round"}), or None while it may."""
        if run["loop_end"] is None:
            loop, number = self.loop(run), run["round"]
            # What its rounds brought, where a security program is in force: {"found", "repeated", "news": {round: how much}}.
            told, quiet = self.bridge.program_hub.progress(self.bridge.sessions.get(run["chat"]), run["id"]), loop["quiet"]
            if told and loop["repeated"] and told["found"] and told["repeated"] >= told["found"]:
                why, limit = "repeated", 0
            elif told and quiet and number >= quiet and not any(told["news"].get(row) for row in range(number - quiet + 1, number + 1)):
                why, limit = "quiet", quiet
            elif loop["rounds"] and number >= loop["rounds"]:
                why, limit = "rounds", loop["rounds"]
            elif loop["minutes"] and self.worked(run) >= loop["minutes"] * 60:
                why, limit = "minutes", loop["minutes"]
            elif loop["cost"] and (self.team.run_cost(run) or 0) >= loop["cost"]:
                why, limit = "cost", loop["cost"]
            else:
                return None
            run["loop_end"] = {"why": why, "limit": f"{limit:g}", "round": number}
            self.note(run, "schemeLoopOver", self.loop_words(run))
        return run["loop_end"]

    def loop_words(self, run: dict) -> str:
        end = run["loop_end"]
        return (self.settings.text("schemeLoop_" + end["why"]).replace("{limit}", end["limit"]) + " · "
                + self.settings.text("schemeLoopRound").replace("{number}", str(end["round"])))

    def way_on(self, run: dict, block: dict, handoff: dict) -> dict | None:
        """The block the work goes to past the loop: along the block's first line to one that did not work in
        this round, a line whose condition holds before any other; else the main block."""
        links = [link for link in run["scheme"]["links"] if link["from"] == block["id"] and link["to"] not in run["seen"]]
        link = next((link for link in links if self.holds(run, link, handoff)), links[0] if links else None)
        if link is not None:
            return self.block(run, link["to"])
        return next((row for row in run["scheme"]["blocks"] if row["main"] and row["id"] != block["id"] and row["id"] not in run["seen"]), None)

    def save(self, raw: dict) -> dict:
        scheme = clean_scheme(raw)
        rows = self.rows()
        # A model named here is the connection's in use, unless it was named before with another one.
        def workers(one):
            return {row["id"]: row for block in (one or {}).get("blocks") or [] for row in (block, *(block.get("helpers") or []))}
        before = workers(next((row for row in rows if row["id"] == scheme["id"]), None))
        for identifier, row in workers(scheme).items():
            profile = row.get("profile") or (row.get("advanced") or {}).get("profile")
            row["connection"] = "" if profile else connections.chosen_with(self.settings.values, row, before.get(identifier))
        if any(row["id"] == scheme["id"] for row in rows):
            rows = [scheme if row["id"] == scheme["id"] else row for row in rows]
        else:
            rows.append(scheme)
        if len(rows) > 100:
            raise ValueError("At most 100 schemes")
        self.settings.values["schemes"] = rows
        self.settings.keep()
        return {"id": scheme["id"], **self.public()}

    def renamed(self, rename):
        """An MCP server got another name (services/mcp_rename.py): in the saved schemes, in the runs going on
        and in what their chats were started with."""
        rows = deepcopy(self.rows())
        for scheme in [*rows, *(run["scheme"] for run in self.runs.values())]:
            rename.scheme(scheme)
        self.settings.values["schemes"] = rows
        self.settings.keep()
        for session in self.bridge.sessions.values():
            if session.get("overrides") and rename.overrides(session["overrides"]):
                self.bridge.mark(session)

    def delete(self, identifier: str) -> dict:
        """Its runs end with it: they would go on, and the window has no Stop for the run of a scheme that is gone."""
        waiting, self.waiting = self.waiting, [row for row in self.waiting if row[0] != identifier]
        for scheme_id, _task, origin in waiting:
            if scheme_id == identifier and callable((origin or {}).get("failed")):
                origin["failed"]("This scheme no longer exists")
        for run in [run for run in self.runs.values() if run["scheme_id"] == identifier and run["status"] in GOING]:
            self.stop(run["id"])
        self.settings.values["schemes"] = [row for row in self.rows() if row["id"] != identifier]
        self.settings.keep()
        return self.public()

    # A run -------------------------------------------------------------------------------------
    def start(self, scheme_id: str, task: str, origin: dict | None = None, made: dict | None = None) -> dict:
        """A run of the scheme on the task. `origin` is who started it from outside (a webhook):
        its `title` names the run, and it hears when the run `started`, could not start (`failed`)
        and is `done`."""
        scheme = next((row for row in self.rows() if row["id"] == scheme_id), None)
        if scheme is None:
            raise ValueError("This scheme no longer exists")
        task = task.strip()
        if not task:
            raise ValueError("Describe the task for the scheme")
        project = scheme.get("project") or self.settings.values.get("default_project", "")
        if not project or not Path(project).is_dir():
            raise ValueError("Choose a folder for the scheme to work in")
        known = {row.get("id") for row in self.settings.values.get("external_agents") or []}
        for block in scheme["blocks"]:
            if (block.get("advanced") or {}).get("profile") and block["advanced"]["profile"] not in known:
                raise ValueError(f"Block {block['name']}: its model is no longer in Settings -> Other models; choose another")
            for one in (block, *(row for row in block.get("helpers") or [] if scheme.get("mode") == "team" and row.get("kind") != "subagent")):
                self.bridge.its_connection(one, f"{scheme['name']}, {one['name']}")
            line, program = self.bridge.program_hub.beyond(project, block.get("program"))
            if line:
                raise ValueError(f"Block {block['name']}: \"{line}\" is not in the program \"{program}\": a block has a part of it and nothing more")
            for helper in block.get("helpers") or [] if scheme.get("mode") == "team" else []:
                if helper.get("profile") and helper["profile"] not in known:
                    raise ValueError(f"Block {block['name']}, helper {helper['name']}: its model is no longer in "
                                     "Settings -> Other models; choose another")
        if any(block["tools"] != "all" for block in scheme["blocks"]) and not self.bridge.tool_cache.get("builtins"):
            # A block with chosen tools needs the engine's tool list: a short-lived engine reports it
            # (the first time only), and the run starts when it is in.
            self.waiting.append((scheme_id, task, origin))
            self.bridge.start_probe()
            return {"waiting": True, **self.public()}
        if scheme.get("worktree") and made is None:
            self.copy_first(scheme, project, task, origin)
            return {"waiting": "copy", **self.public()}
        run_id, branch = (made["run"], made["branch"]) if made else (uuid.uuid4().hex[:12], None)
        title = str((origin or {}).get("title") or task.splitlines()[0])[:60]
        space = self.bridge.workspace_of(project=project)
        if branch:
            project = branch["path"]
        parent = self.bridge.store.create(project, self.settings.public())
        if branch:
            parent["worktree"] = branch  # its chat's menu merges the branch or deletes it
        parent.update(title=f"▶ {scheme['name']}: {title}", scheme_run=run_id,
                      workspace_id=space["id"] if space else "")
        parent["messages"].append({"id": uuid.uuid4().hex, "role": "user", "text": task, "attachments": [], "images": [],
                                   "created": time.time()})
        self.bridge.sessions[parent["id"]] = parent
        run = {"id": run_id, "scheme_id": scheme["id"], "name": scheme["name"], "scheme": deepcopy(scheme), "task": task,
               "project": project, "status": "running", "chat": parent["id"], "steps": [], "started": time.time(),
               "finished": None, "result": "", "reason": "", "chats": {}, "inputs": {}, "visits": {}, "current": None,
               "current_block": "", "origin": origin or {}, "title": title,
               # The round it is, the blocks that worked in it, and why the loop ended (loop_over); the chats
               # that a new round replaced; what it waits for now, and how long it waited so far (rests).
               "round": 1, "seen": [], "loop_end": None, "old_chats": [], "holds": {}, "idle": {"by": [], "since": None, "total": 0.0}}
        if scheme["after"].get("git") in {"commit", "push"}:
            from .webhooks import changed_files
            run["git_before"] = changed_files(project)  # already changed: the Git step leaves it out
        self.runs[run_id] = run
        if callable((origin or {}).get("started")):
            origin["started"](run)
        if scheme.get("mode") == "team":
            self.team.start(run)
        else:
            start = next(block for block in scheme["blocks"] if block["start"])
            self.note(run, "schemeStarted", scheme["name"])
            self.run_block(run, start, task)
        self.bridge.mark(parent, True)
        # An open schemes window shows a run started anywhere (a webhook, a schedule) at once.
        public = self.public()
        self.bridge.notify("schemes", public)
        return {"run": run_id, "chat": parent["id"], **public}

    def copy_first(self, scheme: dict, project: str, task: str, origin: dict | None):
        """A run on a branch of its own starts once that is there: the copy of a large project takes seconds, and is made aside."""
        from .services import worktrees
        run = uuid.uuid4().hex[:12]

        def work():
            return worktrees.create(self.settings.directory, project, f"scheme-{run[:8]}", f"{worktrees.PREFIX}{worktrees.slug(scheme['name'])}-{run[:6]}") \
                if worktrees.top(project) else None

        def there(branch, error):
            try:
                if error is not None:
                    raise ValueError(error)
                self.start(scheme["id"], task, origin, {"run": run, "branch": branch})
            except ValueError as exc:
                self.refused(origin, exc)
            finally:
                if run not in self.runs:
                    self.bridge.drop_branch(branch)
        self.bridge.run_task(work, there)

    def refused(self, origin: dict | None, exc: ValueError):
        self.bridge.notify("scheme_error", str(exc))
        if callable((origin or {}).get("failed")):
            origin["failed"](str(exc))

    def tools_known(self):
        """The engine's tool list came in: the runs that waited for it start."""
        waiting, self.waiting = self.waiting, []
        for scheme_id, task, origin in waiting:
            try:
                self.start(scheme_id, task, origin)
            except ValueError as exc:
                self.refused(origin, exc)
        if waiting:
            self.bridge.notify("schemes", self.public())

    def block(self, run: dict, identifier: str) -> dict | None:
        return next((block for block in run["scheme"]["blocks"] if block["id"] == identifier), None)

    def by_name(self, run: dict, name: str) -> dict | None:
        name = str(name or "").strip().casefold()
        return next((block for block in run["scheme"]["blocks"] if block["name"].casefold() == name), None)

    def overrides(self, block: dict) -> dict:
        """The block's tools, MCP and subagents, as the settings its chat runs with."""
        values = self.settings.values
        tools = self.bridge.tool_cache.get("builtins") or []
        names = [row["name"] for row in tools if row.get("name")]
        disabled = set(values.get("disabled_tools") or [])
        if block["tools"] == "read":
            disabled |= {row["name"] for row in tools if not row.get("read_only")}
        elif block["tools"] == "none":
            disabled |= set(names)
        elif block["tools"] == "chosen":
            disabled |= {name for name in names if name not in block["tool_list"]}
        advanced = block.get("advanced") or clean_advanced({}, block["name"])
        # scheme_block: its chat has ask_previous_block, for what the handoff it got leaves unclear.
        result = {"subagents_enabled": bool(block["subagents"]), "scheme_block": True}
        # MCP: the servers chosen for the block (none chosen: those on in Settings), less the
        # tools it goes without. An MCP tool whose name a built-in one has runs as server__tool.
        servers = (advanced["mcp_servers"] or list(values.get("mcp_enabled") or [])) if block["mcp"] else []
        result.update(use_mcp=bool(servers), mcp_enabled=servers)
        for pair in advanced["mcp_tools_off"]:
            server, _, tool = pair.partition("/")
            if tool not in names:
                disabled.add(tool)
            disabled.add(re.sub(r"[^a-zA-Z0-9_-]", "_", server) + "__" + tool)
        # The rules of a security program and its findings are read and kept by every block under it.
        result["disabled_tools"] = sorted(disabled - set(PROGRAM_TOOLS))
        # The model: one of Settings -> Other models (its server, provider and key), its name.
        profile = next((row for row in values.get("external_agents") or [] if row.get("id") == advanced["profile"]), None) \
            if advanced["profile"] else None
        reasoning = advanced["reasoning"]
        if profile is not None:
            from .services import external_models
            result.update(external_models.as_chat_model(profile), model_profile=profile["id"])
            result["model"] = block["model"] or result["model"]
            if not reasoning and profile.get("reasoning") in {"off", "low", "medium", "high"}:
                reasoning = profile["reasoning"]
        elif block["model"] and block.get("connection"):
            result["connection"] = block["connection"]
        if reasoning == "off":
            result["use_think"] = False
        elif reasoning:
            result.update(use_think=True, reasoning_effort=reasoning)
        if advanced["sampling"]:
            result["sampling"] = dict(advanced["sampling"])  # over the app's own, field by field
        for key, (option, _low, _high) in NUMBERS.items():
            if advanced[key] is not None:
                result[option] = advanced[key]
        if advanced["context_tokens"] is not None:
            result["context_auto"] = False  # the size given, not the one the server reports
        for key, option in SWITCHES.items():
            if advanced[key]:
                result[option] = advanced[key] == "on"
        return result

    def rules(self, run: dict, block: dict) -> str:
        """What every block is told about handing its work on (its system prompt's end)."""
        scheme = run["scheme"]
        outgoing = [link for link in scheme["links"] if link["from"] == block["id"]]
        lines = [f"[Scheme \"{scheme['name']}\": you are its block \"{block['name']}\". The blocks after you see only "
                 "your handoff, not this conversation.",
                 "When your part is done, end your answer with a handoff in exactly this form:",
                 "<handoff>", '{"confident": true, "route": "", "output": "everything the next block needs"}', "</handoff>",
                 "- confident: true only when your part is done well and you are sure of it; false when something is "
                 "missing, broken or uncertain (say what in the output).",
                 "If something in the work handed to you is unclear, ask the block before you with ask_previous_block "
                 "rather than guess (what it cannot answer goes to the user)."]
        if outgoing:
            # Every line out of the block, so it knows where its work can go and why; the user's
            # own conditions are its to judge, by naming that block in "route".
            lines.append("Where your work goes next: the first of these that holds, in this order:")
            for number, link in enumerate(outgoing, 1):
                target = self.block(run, link["to"])["name"]
                if link["kind"] == "decide":
                    when = f'when this holds: {link["text"]} (to send it there, put "route": "{target}")'
                elif link["kind"] == "contains":
                    when = f'when your output mentions "{link["text"]}"'
                else:
                    when = CHECKED[link["kind"]]
                lines.append(f'{number}. to "{target}" {when}')
            if any(link["kind"] == "decide" for link in outgoing):
                lines.append('- route: the block whose condition holds for your result, or "" when none does.')
        if block["main"]:
            earlier = [row["name"] for row in scheme["blocks"] if row["id"] != block["id"]]
            lines += ["You are the main block: you decide whether the whole task is done.",
                      f"Done means: {scheme['done_when'] or 'the task the user gave is fully solved'}.",
                      'Add "done": true when it is, and the final result in "output".',
                      'When it is not: "done": false, "back_to": the block that should do its part again (one of: '
                      + ", ".join(f'"{name}"' for name in earlier) + '), "feedback": what to fix or add, and "context": '
                      '"keep" to continue that block\'s own conversation or "fresh" to start it over.']
        return "\n".join(lines) + "]"

    def system(self, run: dict, block: dict) -> str:
        """A block's system prompt: its own words, then the scheme's rules. The same for its every
        turn, answers to another block's question included, so the model server keeps its cache."""
        return (block["prompt"].strip() + "\n\n" if block["prompt"].strip() else "") + self.rules(run, block)

    def run_block(self, run: dict, block: dict, incoming: str, feedback: str = "", fresh: bool = False, sender: str = ""):
        scheme = run["scheme"]
        if len(run["steps"]) >= scheme["max_steps"]:
            self.finish(run, "failed", run.get("last_output", ""), f"step limit {scheme['max_steps']}")
            return
        run.update(current=None, current_block=block["name"])  # no turn of the block before counts any more
        if self.held(run, block, lambda: self.run_block(run, block, incoming, feedback, fresh, sender)):
            return
        visits = run["visits"][block["id"]] = run["visits"].get(block["id"], 0) + 1
        if visits > max(3, scheme["max_steps"] // 2) and not self.loop(run)["rounds"]:
            self.finish(run, "failed", run.get("last_output", ""), f"{block['name']} ran {visits - 1} times")
            return
        if block["id"] in run["seen"]:
            run["round"], run["seen"] = run["round"] + 1, []
        run["seen"].append(block["id"])
        chat = None if fresh else run["chats"].get(block["id"])
        if chat is None or chat not in self.bridge.sessions:
            session = self.bridge.store.create(run["project"], self.settings.public())
            session.update(title=f"{block['name']} · {scheme['name']}", parent_id=run["chat"],
                           workspace_id=self.bridge.sessions[run["chat"]].get("workspace_id", ""),
                           scheme_block=block["id"], overrides=self.overrides(block),
                           **({"program_part": block["program"]} if block.get("program") else {}))
            self.bridge.sessions[session["id"]] = session
            old = run["chats"].get(block["id"])
            if old:
                self.by_chat.pop(old, None)
                run["old_chats"].append(old)
            chat = run["chats"][block["id"]] = session["id"]
        self.by_chat[chat] = run["id"]
        run["inputs"].setdefault(block["id"], incoming)
        parts = [f"[Scheme \"{scheme['name']}\" · step {len(run['steps']) + 1}]", f"<task>\n{run['task']}\n</task>"]
        if scheme["done_when"] and block["main"]:
            parts.append(f"<done_when>\n{scheme['done_when']}\n</done_when>")
        checks = sender == "checks"
        if incoming and incoming != run["task"]:
            label = "your earlier input" if checks else sender or "the previous block"
            parts.append(f"<input from={json.dumps(label)}>\n{incoming[:120000]}\n</input>")
        end = run["loop_end"]
        if end and not end.get("told"):
            end["told"] = True
            parts.append(f"[The loop before you ended after round {end['round']}: {LOOP_ENDS[end['why']].format(limit=end['limit'])}. "
                         "Work with what there is.]")
        if feedback:
            source = "the checks" if checks else "the main block"
            parts.append(f"<feedback from={json.dumps(source)}>\n{feedback[:20000]}\n</feedback>")
        system = self.system(run, block)
        run["current"] = {"block": block["id"], "chat": chat}
        run["current_block"] = block["name"]
        run["steps"].append({"block": block["id"], "name": block["name"], "chat": chat, "started": time.time(),
                             "status": "running", "confident": None, "route": "", "summary": ""})
        self.note(run, "schemeBlockStarted", block["name"])
        try:
            self.bridge.send_message({"id": chat, "text": "\n\n".join(parts), "system_prompt": system,
                                      "scheduled": "scheme " + scheme["name"], "model": block["model"] or None,
                                      "permission_mode": block["permission_mode"] or scheme["permission_mode"]})
        except Exception as exc:
            self.finish(run, "failed", "", f"{block['name']}: {exc}")

    def answer_of(self, chat: str) -> str:
        session = self.bridge.sessions.get(chat) or {}
        for message in reversed(session.get("messages") or []):
            if message.get("role") == "assistant":
                return "\n".join(block.get("text", "") for block in message.get("blocks") or []
                                 if block.get("type") == "content").strip()
        return ""

    # A block's question to the block before it -------------------------------------------------
    def ask(self, chat: str, question: dict, tool: bool = False) -> bool:
        """The agent of a block asked something: with its tool ask_previous_block (tool=True; the
        answer goes back to the tool, which asks the user itself when there is none), or with an
        ask_user of an MCP server (the card is then already in its chat). With its questions going
        to the block that handed it the work, that block is asked in its own chat, with all it
        knows; True when it was, so the user is not asked (yet)."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is None or run["status"] != "running" or (run["current"] or {}).get("chat") != chat:
            return False
        block = self.block(run, run["current"]["block"])
        sender = self.block(run, run.get("handed", {}).get(block["id"], ""))
        target = run["chats"].get(sender["id"]) if sender else None
        session = self.bridge.sessions.get(target or "")
        if block.get("asks") == "user" or session is None or session["status"] in {"running", "starting", "waiting"}:
            return False
        run.setdefault("consults", {})[target] = {"chat": chat, "question": question.get("id"), "asker": block["name"],
                                                  "answerer": sender["name"], "tool": tool}
        options = [str(row) for row in question.get("options") or []][:8]
        text = "\n".join([
            f'[Scheme "{run["scheme"]["name"]}": the block "{block["name"]}" you handed your work to asks you]',
            "<question>", str(question.get("message") or "")[:8000], "</question>",
            f"Its choices: {'; '.join(options)}." if options else "",
            "Answer it from what you know of this task and of your own work, in a few sentences. "
            "If you do not know, or only the user can decide, reply with exactly: ASK_USER"])
        self.note(run, "schemeAskedBlock", f'{block["name"]} → {sender["name"]}')
        try:
            self.bridge.send_message({"id": target, "text": text, "system_prompt": self.system(run, sender),
                                      "scheduled": "scheme " + run["scheme"]["name"], "model": sender["model"] or None,
                                      "permission_mode": sender["permission_mode"] or run["scheme"]["permission_mode"]})
        except Exception:
            run["consults"].pop(target, None)
            return False
        return True

    def unattended(self, chat: str) -> bool:
        """A block's chat in a run nobody watches: one without the user, or one a webhook started."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        return bool(run and (run["scheme"].get("unattended") or (run.get("origin") or {}).get("hook")))

    def alone(self, chat: str) -> str:
        """A run with nobody to ask: the answer that tells the asking block to decide itself, or "" when
        the user is there to be asked."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is None or not run["scheme"].get("unattended"):
            return ""
        self.note(run, "schemeDecidedAlone", self.block(run, (run["current"] or {}).get("block", ""))["name"]
                  if run.get("current") else "")
        return ("Nobody can answer now: this scheme runs unattended. Decide from what you know, take the safer "
                "choice, and say in your handoff what you assumed.")

    def consulted(self, run: dict, chat: str, failed: bool):
        """The block asked has answered: its answer goes to the one that asked, or, when it did not
        know, the question goes to the user after all (the card is already in the asking chat)."""
        info = run["consults"].pop(chat)
        asker = self.bridge.sessions.get(info["chat"]) or {}
        question = asker.get("question") or {}
        process = self.bridge.processes.get(info["chat"])
        if not info.get("tool") and question.get("id") != info["question"]:
            return  # answered in the meantime
        # Its rules end every answer with a handoff: the one who asked gets the answer without it.
        answer = "" if failed else HANDOFF.sub("", self.answer_of(chat)).strip()
        if not answer or "ASK_USER" in answer:
            alone = self.alone(info["chat"])
            if alone:
                if process is not None:
                    process.write({"type": "answer", "id": info["question"],
                                   "value": {"answer": alone} if info.get("tool") else alone})
                return
            self.note(run, "schemeAskedUser", info["asker"])
            if info.get("tool"):
                if process is not None:  # the tool puts the question to the user itself
                    process.write({"type": "answer", "id": info["question"], "value": {"ask_user": True}})
            else:
                self.bridge.question_to_user(asker, question)
            return
        if process is not None:
            value = {"answer": answer[:4000]} if info.get("tool") else answer[:4000]
            process.write({"type": "answer", "id": info["question"], "value": value})
        self.note(run, "schemeAnsweredBy", f'{info["answerer"]} → {info["asker"]}')

    def finished(self, chat: str, failed: bool = False):
        """A block's turn is over (Bridge.receive): its handoff decides what runs next."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is not None and run.get("team") is not None:
            self.team.finished(run, chat, failed)
            return
        if run is not None and chat in (run.get("consults") or {}):
            self.consulted(run, chat, failed)
            return
        if run is None or run["status"] != "running" or (run["current"] or {}).get("chat") != chat:
            return
        block = self.block(run, run["current"]["block"])
        step = run["steps"][-1]
        session = self.bridge.sessions.get(chat) or {}
        last = (session.get("messages") or [{}])[-1]
        if failed or last.get("interrupted") or last.get("cancelled"):
            step.update(status="failed", finished=time.time())
            self.finish(run, "failed", "", f"{block['name']} stopped")
            return
        text = self.answer_of(chat)
        handoff = parse_handoff(text)
        output = handoff["output"]
        run["last_output"] = output
        step.update(status="done", finished=time.time(), confident=bool(handoff.get("confident")),
                    route=str(handoff.get("route") or handoff.get("back_to") or ""), summary=output[:300])
        self.note(run, "schemeBlockConfident" if handoff.get("confident") else "schemeBlockUnsure", block["name"])
        handed = run.setdefault("handed", {})
        if block["main"]:
            # With a main block, only its "done" finishes the scheme.
            if handoff.get("done"):
                self.complete(run, output, block)
                return
            feedback = str(handoff.get("feedback") or output)
            target = self.by_name(run, handoff.get("back_to"))
            if target is None or target["id"] == block["id"]:
                link = self.next_link(run, block, handoff)
                if link is not None:
                    target = self.block(run, link["to"])
                    handed[target["id"]] = block["id"]
                    self.run_block(run, target, output, fresh=target["id"] in run["chats"] and link["context"] == "fresh",
                                   sender=block["name"])
                    return
                # Not done, and no block named: back to the one that handed it the work.
                target = self.block(run, handed.get(block["id"], ""))
            if target is None or target["id"] == block["id"]:
                self.finish(run, "failed", output, "the main block did not call the task done and had no block to send it back to")
                return
            if target["id"] in run["seen"] and self.loop_over(run):
                self.finish(run, "failed", output, self.loop_words(run))
                return
            self.note(run, "schemeSentBack", f"{block['name']} → {target['name']}")
            handed[target["id"]] = block["id"]
            self.run_block(run, target, run["inputs"].get(target["id"], run["task"]), feedback,
                           fresh=handoff.get("context") == "fresh", sender=block["name"])
            return
        link = self.next_link(run, block, handoff)
        if link is not None and link["to"] in run["seen"] and self.loop_over(run):
            target = self.way_on(run, block, handoff)
            if target is not None:
                handed[target["id"]] = block["id"]
                self.run_block(run, target, output, sender=block["name"])
            elif run["loop_end"]["why"] in {"repeated", "quiet"}:  # it found what there is to find
                self.complete(run, output, block)
            else:
                self.finish(run, "failed", output, self.loop_words(run))
            return
        if link is not None:
            target = self.block(run, link["to"])
            handed[target["id"]] = block["id"]
            again = target["id"] in run["chats"]
            self.run_block(run, target, output, fresh=again and link["context"] == "fresh", sender=block["name"])
            return
        main = next((row for row in run["scheme"]["blocks"] if row["main"]), None)
        if main is not None:
            handed[main["id"]] = block["id"]
            self.run_block(run, main, output, sender=block["name"])
            return
        # No main block: the chain's end finishes the scheme when its last block is sure.
        if handoff.get("confident"):
            self.complete(run, output, block)
        else:
            self.finish(run, "failed", output, "the last block was not sure")

    def complete(self, run: dict, output: str, block: dict):
        """The scheme calls the task done: its checks run first (the tests, a build). All pass: it
        finishes. One fails: the work goes back to the block the Finish card names, with the
        check's output, or the run stops."""
        checks = run["scheme"].get("checks") or {}

        def failed(row):
            target = self.block(run, checks.get("on_fail") or "")
            if target is None or (target["id"] in run["seen"] and self.loop_over(run)):
                self.finish(run, "failed", output, f"check failed: {row['step']}" + (f" · {self.loop_words(run)}" if target else ""))
                return
            self.note(run, "schemeCheckFailed", f"{row['step']} → {target['name']}")
            feedback = (f"The scheme called the task done, but the check `{row['step']}` failed. Fix what it shows, "
                        f"then hand your work on again.\n\n{row['output'][-6000:]}")
            self.run_block(run, target, run["inputs"].get(target["id"], run["task"]), feedback, sender="checks")
        self.run_checks(run, lambda: self.finish(run, "done", output), failed)

    def run_checks(self, run: dict, passed, failed):
        """The Finish card's checks (its commands, all must succeed): passed() when they do, or
        failed(row) with the first one that did not. No checks: passed() at once."""
        commands = (run["scheme"].get("checks") or {}).get("commands") or []
        if not commands:
            passed()
            return
        run.update(status="checking", current_block="", current=None)
        self.note(run, "schemeChecking", " · ".join(commands)[:300])

        def work():
            from .webhooks import command
            results = []
            for line in commands:
                results.append(command(run["project"], line))
                if not results[-1]["ok"]:
                    break
            return results

        def done(results, error):
            if run["status"] != "checking":
                return  # stopped meanwhile
            results = results or [{"step": "checks", "ok": False, "output": str(error)}]
            run["checks"] = results
            run["status"] = "running"
            row = next((row for row in results if not row["ok"]), None)
            if row is None:
                self.note(run, "schemeCheckPassed", " · ".join(commands)[:300])
                passed()
                return
            failed(row)
        self.bridge.run_task(work, done)

    def next_link(self, run: dict, block: dict, handoff: dict) -> dict | None:
        """The first of the block's links whose condition holds, in the order they were drawn."""
        return next((link for link in run["scheme"]["links"] if link["from"] == block["id"] and self.holds(run, link, handoff)), None)

    def holds(self, run: dict, link: dict, handoff: dict) -> bool:
        """Whether the link's condition holds for this handoff."""
        kind = link["kind"]
        return (kind == "always" or (kind == "confident" and bool(handoff.get("confident")))
                or (kind == "unsure" and not handoff.get("confident"))
                or (kind == "contains" and link["text"].casefold() in handoff["output"].casefold())
                or (kind == "decide" and str(handoff.get("route") or "").strip().casefold() == self.block(run, link["to"])["name"].casefold()))

    def note(self, run: dict, key: str, detail: str):
        parent = self.bridge.sessions.get(run["chat"])
        if parent is not None:
            apply_event(parent, {"type": "notice", "payload": {"key": key, "detail": detail[:300]}})
            self.bridge.mark(parent, True)

    def finish(self, run: dict, status: str, result: str, reason: str = ""):
        if run["status"] != "running":
            return
        if run["loop_end"] and not reason:
            reason = self.loop_words(run)
        run["holds"].clear()
        run.update(status=status, result=result, reason=reason, finished=time.time(), current_block="")
        self.bridge.program_hub.run_over(run["id"])
        scheme = run["scheme"]
        parent = self.bridge.sessions.get(run["chat"])
        text = self.settings.text
        heading = text("schemeDone" if status == "done" else "schemeStopped" if status == "stopped" else "schemeFailed")
        if parent is not None:
            body = f"**{heading}**" + (f" — {reason}" if reason else "") + ("\n\n" + result if result else "")
            apply_event(parent, {"type": "content", "payload": body})
            apply_event(parent, {"type": "turn_finished"})
            if run["chat"] != self.bridge.visible:
                parent["unread"] = True
            self.bridge.mark(parent, True)
        for chat in run["chats"].values():
            self.by_chat.pop(chat, None)
            if scheme.get("close_engines", True):
                self.let_go(chat)
        after = scheme["after"]

        def steps():
            from .webhooks import command, git_steps
            rows = []
            if status == "done" and after["git"] in {"commit", "push"} and (Path(run["project"]) / ".git").exists():
                rows += git_steps(run["project"], f"{scheme['name']}: {run.get('title') or run['task'].splitlines()[0][:60]}",
                                  after["git"] == "push", run.get("git_before"))
            for line in after.get("commands") or [] if status == "done" else []:
                rows.append(command(run["project"], line))
            return rows

        def done(rows, error):
            rows = rows or ([{"step": "after", "ok": False, "output": str(error)}] if error else [])
            run["after"] = rows
            rows = (run.get("checks") or []) + rows
            if after.get("notify", True):
                lines = [f"{heading}: {scheme['name']}" + (f" — {reason}" if reason else ""), "", (result or "")[-1500:]]
                from .webhooks import step_line
                lines += [step_line(row) for row in rows]
                self.bridge.channels.notify("workflow", f"Workroom Agent · {scheme['name']}", "\n".join(lines).strip(),
                                            parent, "normal" if status == "done" else "high")
            origin = run.get("origin") or {}
            if callable(origin.get("done")):
                origin["done"](run)
        self.bridge.run_task(steps, done)

    def team_event(self, chat: str, event: dict):
        """A team block's tool asks the app (team_ask, team_finish...): a run that is over refuses."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is None or run.get("team") is None or run["status"] not in GOING:
            process = self.bridge.processes.get(chat)
            identifier = (event.get("payload") or {}).get("id")
            if process is not None and identifier and event["type"] != "team_cancel":
                process.write({"type": "answer", "id": identifier, "value": {"error": "Refused: the scheme run is over."}})
            return
        self.team.event(run, chat, event)

    def withdrawn(self, chat: str):
        """Stop pressed while a team chat's engine was starting (Bridge.withdraw)."""
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is not None and run.get("team") is not None:
            self.team.withdrawn(run, chat)

    def turn_started(self, chat: str):
        run = self.runs.get(self.by_chat.get(chat, ""))
        if run is not None and run.get("team") is not None:
            self.team.turn_started(run, chat)

    def stop(self, run_id: str) -> dict:
        run = self.runs.get(run_id)
        if run is None or run["status"] not in GOING:
            raise ValueError("This run is not working")
        if run.get("team") is not None:
            self.team.stop(run)
            return self.public()
        chat = (run["current"] or {}).get("chat")
        run["status"] = "running"
        self.finish(run, "stopped", run.get("last_output", ""), "")
        if chat:
            self.let_go(chat)
        return self.public()

    def let_go(self, chat: str):
        """The engine of a run's chat ends with the run, and nothing it says after that is heard: a turn it was in the middle of,
        or was only rising for, ends here. The chat would be "starting" for ever, and could not even be deleted."""
        self.bridge.replace_process(chat)
        session = self.bridge.sessions.get(chat)
        if session is not None and session["status"] != "idle":
            apply_event(session, {"type": "worker_exit", "payload": None})
            self.bridge.mark(session, True)

    def close(self):
        for run in self.runs.values():
            if run["status"] == "running":
                run["status"] = "stopped"
