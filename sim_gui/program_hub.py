"""The security programs as the app runs them (Settings -> Bug bounty; off as it comes).

services/programs.py keeps them, services/program_desk.py decides, services/proxy_relay.py stands in the
way of the connections; here they meet the chats. A chat of a program's folder is started with ports of
its own in place of the user's proxies (place), and its console and the pictures of its answers go out
by the same ones. A session its agent opens in another folder, and a copy of the chat, keep the program.

A chat's engine has the gate and the ports from its start or not at all. So a change that would put a
chat under a program ends the chat's idle engine, and is refused while the chat is at work.

The program is never in the system prompt, and the chat's tools never change midway (either would make
the model read the whole chat anew): the agent hears of the program with a message, and reads it with
program_rules, a tool the chat has from its first message or not at all.
"""
from __future__ import annotations

import copy
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QTimer

from .services import proxies
from .services.findings import Findings, Unusable
from .services.program_desk import Desk
from .services.quiet_text import masked
from .services.program_scope import Unreadable, read, read_rule
from .services.programs import Programs
from .services.proxy_relay import ASKED, RELAY
from .services.store import apply_event
from .terminal_host import DRAFT

BUSY = {"running", "starting", "waiting"}
# A notice in the chat's answer: of these refusals (the rest is between the app and the agent), one for all of
# an answer, written once they stop coming for a moment (a page asks for thirty addresses at once).
REFUSED, SHOWN = "programRefused", {"", "redirect", "excluded", "helper", "inner", "blocked", "unclear", "here", "machine", "part", "automation", "closed"}
NOTICE_ROWS, NOTICE_WAIT = 40, 250
UNREADABLE = {"id": "", "name": "", "updated": ""}  # what stands for the program of any chat while the file cannot be read

FIRST = ("[This chat works under a security program the user set for its folder: only what the program names may be reached, and the app holds "
         "every tool to that. Call program_rules before you reach any address.]")
CHANGED = "[The user changed the security program of this chat: call program_rules again before you reach another address.]"
TAKEN = "[From now on this chat works under a security program the user set for its folder.\n{rules}]"
OFF = "[The security program of this chat is switched off now: nothing here is held by it.]"


class ChatsBusy(ValueError):
    """A change would put chats at work under a program their engines know nothing of."""

    def __init__(self, titles):
        super().__init__("programChatsBusy")
        self.titles = titles


def spot(target: str) -> str:
    """The host of an address, with a port that is not the web's: what a line of the helpers would name."""
    try:
        address = read(target)
    except Unreadable:
        address = None
    if address is None:
        return target[:200]
    return str(address.hosts[0]) + (f":{address.port}" if address.port not in {None, 80, 443} else "")


class ProgramHub:
    def __init__(self, bridge):
        self.bridge = bridge
        self.programs = Programs(bridge.settings.directory)
        self.kept = {}  # program -> its Findings
        self.refused = {}  # chat -> its refusals to be shown in a moment
        self.desk = Desk(self.programs, on=self.on, proxies=lambda: self.values.get("proxies") or [], machines=self.machines,
                         tell=lambda chat, refusal: bridge.program_event.emit(chat, refusal))

    @property
    def values(self):
        return self.bridge.settings.values

    def machines(self) -> list[dict]:
        """The user's other computers, each with its "id" and "name", as Settings -> Devices keeps them;
        nothing while that is off."""
        devices = getattr(self.bridge, "devices", None)
        return devices.known() if devices is not None else []

    def on(self) -> bool:
        return bool(self.values.get("programs_enabled"))

    # Whose rules a chat works by ----------------------------------------------------------------------
    def program_of(self, session, programs=None, on=None) -> dict | None:
        """The program in force over a chat: its folder's own, else that of the chat it came from."""
        programs = programs or self.programs
        if not (self.on() if on is None else on):
            return None
        if programs.problem:
            return UNREADABLE
        row = programs.of(session.get("project")) or programs.get(self.inherited(session, programs))
        return row if row is not None and row["enabled"] else None

    def inherited(self, session, programs) -> str:
        seen = set()
        while session is not None and session.get("id") not in seen:
            seen.add(session.get("id"))
            if session.get("program"):
                return session["program"]
            row = programs.of(session.get("project"))
            if row is not None:
                return row["id"]
            session = self.bridge.sessions.get(session.get("parent_id") or "")
        return ""

    def part_of(self, session) -> dict | None:
        """What the chat has of the program: a scheme's block may have a part of it (schemes.py), and so has
        whatever its agent opens. None: all of it."""
        seen = set()
        while session is not None and session.get("id") not in seen:
            seen.add(session.get("id"))
            if session.get("program_part"):
                return session["program_part"]
            session = self.bridge.sessions.get(session.get("parent_id") or "")
        return None

    def beyond(self, folder, part) -> tuple[str, str]:
        """What a part given to a scheme's block names that the program of the scheme's folder does not have,
        and the program's name; ("", "") where all is well or no program is in force."""
        row = self.program_of({"project": folder})
        line = self.programs.beyond(row["id"], part) if row and row["id"] else ""
        return (line, row["name"]) if line else ("", "")

    def ports(self, session, row) -> dict:
        """The chat's own ports on the relay, by who goes out there."""
        # A block's chat is titled "block · scheme" (schemes.py, scheme_team.py).
        block = str(session.get("title") or "").rsplit(" · ", 1)[0] if session.get("scheme_block") or session.get("scheme_helper") else ""
        return RELAY.guard(self.desk, self.desk.seat(session["id"], row["id"], title=lambda: session.get("title") or "", block=block,
                                                     part=self.part_of(session), work=lambda: self.bridge.schemes.where(session["id"])))

    def hidden(self, session) -> dict:
        """The hosts a model on somebody else's server sees placeholders of ({"names", "nets"}): what the chat's
        program names as targets and exclusions, where the user asked for that. {} where they did not."""
        row = self.program_of(session)
        if row is None or not row.get("hide_targets") or self.programs.trouble(row["id"]):
            return {}
        names, nets = [], []
        for line in (*row["targets"], *row["exclusions"]):
            rule = read_rule(line["rule"], wide=True)
            nets += [str(net) for net in rule.nets]
            if not rule.nets:  # as it was written, and as it is compared: a name in letters of another script has two forms
                names += [rule.host.rpartition("*")[2].partition(".")[2] if rule.pattern else rule.host, rule.top]
        return {"names": list(dict.fromkeys(names)), "nets": list(dict.fromkeys(nets))}

    def paused(self, session, part=None) -> dict | None:
        """The target of the chat's program that is left alone for a while now: {"host", "seconds"}."""
        row = self.program_of(session) if session else None
        return self.desk.paused(row["id"], part) if row else None

    # What the chats find ----------------------------------------------------------------------------------
    def findings(self, identifier) -> Findings:
        if identifier not in self.kept:
            self.kept[identifier] = Findings(self.programs.folder / identifier)
        return self.kept[identifier]

    def program_with_findings(self, session) -> str:
        row = self.program_of(session)
        if row is None or not row["id"]:
            raise Unusable("There is no security program in force over this chat: a finding has no place to be kept in.")
        return row["id"]

    def finding_save(self, session, given) -> str:
        """The agent's finding_save: what became of it, in words."""
        findings, chat = self.findings(self.program_with_findings(session)), session["id"]
        target = str(given.get("target") or "").strip()
        outside = self.desk.finding_outside(chat, target) if target else ""
        if outside:
            raise Unusable(outside)
        work, seat = self.bridge.schemes.where(chat), self.desk.seats.get(chat)
        done = {"yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}.get(str(given.get("repeated") or "").strip().lower())
        by = {**work, "chat": chat, "title": session.get("title") or "", "who": self.desk.who(seat, str(given.get("agent") or "")) if seat is not None else "agent"}
        row, what = findings.save({**given, "id": given.get("finding"), "repeated": done}, by)
        file = str(given.get("evidence_file") or "").strip()
        trouble = ""
        if file:
            try:
                if findings.attach(row, self.of_chat(session, file), given.get("evidence_title"), by, given.get("machine")) and not what:
                    _row, what = findings.passed(row, "added", given, by)
            except (Unusable, OSError) as exc:
                trouble = f" The evidence_file was not kept: {exc}"
        self.findings_changed(self.program_with_findings(session))
        return self.saved(row, what, given, work, done) + trouble

    @staticmethod
    def of_chat(session, file) -> Path:
        """A file the agent names as evidence: of the chat's own folder and of no other place, wherever a link in it leads."""
        home = Path(session["project"]).resolve()
        path = (home / file).resolve()
        if not path.is_relative_to(home):
            raise Unusable("only a file of this chat's folder can be evidence")
        if not path.is_file():
            raise Unusable("there is no such file in this chat's folder")
        return path

    def findings_changed(self, program):
        self.bridge.notify("findings", {"program": program, "count": len(self.findings(program).rows)})

    @staticmethod
    def saved(row, what, given, work, done) -> str:
        """What became of a finding the agent saved, in words."""
        name = f"{row['id']} ({row['title'][:80]})"
        if what == "found":
            return (f"Saved as {row['id']}. Once it was done again from the start, finding_save(finding=\"{row['id']}\", repeated=\"yes\" or \"no\") says so"
                    + (": in this scheme another block does that." if work else "."))
        if what in {"repeated", "not repeated"}:
            return f"{name}: noted as {'reproduced' if what == 'repeated' else 'not reproduced'}. Only the user confirms it."
        if done is not None:
            return f"{name}: the one that found it in this run cannot say that it holds, another block does it again. " + ("The rest was added." if what else "")
        locked = " The user has confirmed it, so its words stay as they are." if row["state"] != "draft" else ""
        if what == "added":
            return f"{name}: added." + locked if given.get("finding") else (f"{row['id']} was there already: \"{row['title'][:80]}\". What is new was added to it, what it says stays; "
                                                                           f"finding=\"{row['id']}\" changes that." + locked)
        return f"{row['id']} was there already: \"{row['title'][:80]}\", and nothing in this was new." + locked

    def finding_list(self, session, given) -> str:
        findings = self.findings(self.program_with_findings(session))
        return findings.told(str(given.get("query") or "")[:200], str(given.get("which") or ""), self.bridge.schemes.where(session["id"]).get("run", ""))

    def progress(self, session, run) -> dict:
        """What a run of a scheme has brought to its program so far (Findings.progress): {} where none is in force."""
        row = self.program_of(session) if session else None
        return self.findings(row["id"]).progress(run) if row and row["id"] else {}

    def run_over(self, run):
        """What the user allowed in a run of a scheme ends with it."""
        self.desk.forget(run)

    def engine_gone(self, sid):
        self.desk.gone(sid)

    def rows(self, session, row) -> list[dict]:
        return proxies.for_program(self.ports(session, row), proxies.for_engine(self.values.get("proxies") or []))

    # What the chat shows of it ------------------------------------------------------------------------------
    def hear(self, chat, refusal):
        """From the desk, on the app's own thread by now (Bridge.program_event)."""
        session = self.bridge.sessions.get(chat)
        if refusal is None:
            self.bridge.notify("programs", {"on": self.on(), "chat": chat})
        elif refusal["kind"] in SHOWN and session is not None and self.busy(session):
            if not self.refused:
                QTimer.singleShot(NOTICE_WAIT, self.show)
            self.refused.setdefault(chat, []).append(refusal)

    def show(self):
        waiting, self.refused = self.refused, {}
        for chat, refusals in waiting.items():
            session = self.bridge.sessions.get(chat)
            if session is None:
                continue
            last = session["messages"][-1] if session.get("messages") else {}
            block = next((block for block in last.get("blocks") or [] if block.get("key") == REFUSED), None)
            rows = [dict(row) for row in block["params"]["rows"]] if block else []
            for refusal in refusals:
                kind, where = refusal["kind"] or "outside", masked(refusal["target"].split("?", 1)[0])
                address = where[:300] if kind in {"unclear", "automation"} else spot(where)
                row = next((row for row in rows if (row["kind"], row["address"], row["machine"]) == (kind, address, refusal["machine"])), None)
                if row is None:
                    rows.append({"address": address, "kind": kind, "count": 1, **{key: refusal[key] for key in ("rule", "detail", "tool", "who", "machine")}})
                else:
                    row["count"] += 1
            params = {"program": self.desk.seats[chat].program if chat in self.desk.seats else "", "rows": rows[:NOTICE_ROWS]}
            detail = ", ".join(row["address"] or row["machine"] for row in rows[:6]) + (f" (+{len(rows) - 6})" if len(rows) > 6 else "")
            if block is None and last.get("role") == "assistant" and last.get("complete"):
                # The answer ended while the refusals were gathered: the notice is still about it, not a message after it.
                blocks = last["blocks"]
                blocks.insert(len(blocks) - bool(blocks and blocks[-1]["type"] == "content"), {"type": "notice", "key": REFUSED, "text": detail, "detail": detail, "params": params})
            elif block is None:
                apply_event(session, {"type": "notice", "payload": {"key": REFUSED, "detail": detail, "params": params, "before": True}})
            else:
                block.update(text=detail, detail=detail, params=params)
            self.bridge.mark(session, full=True)  # a block in the middle of an answer goes to the page only with the whole chat

    def helped(self, session, rule):
        """The user added the host to the helpers: the notices of the chat say so in place of the button."""
        rows = [row for message in session["messages"] for block in message.get("blocks") or [] if block.get("key") == REFUSED
                for row in block["params"]["rows"] if row["address"] == rule and row["kind"] in {"outside", "redirect"}]
        for row in rows:
            row["added"] = True
        if rows:
            self.bridge.mark(session, immediate=True)

    # What a chat's engine is started with -----------------------------------------------------------------
    def place(self, options, session) -> dict:
        for key in ("program", "program_tools", "program_files"):
            options.pop(key, None)
        files = self.files()
        if files:
            options["program_files"] = files
        row = self.program_of(session)
        if row is not None and not session.get("messages"):
            session["program_tools"] = True
        if session.get("program_tools"):
            options["program_tools"] = True
        if row is None:
            return options
        # Kept with the chat: the one it came from may be deleted.
        if row["id"] and self.programs.of(session.get("project")) is None:
            session["program"] = row["id"]
        part = self.part_of(session)
        if part and not session.get("program_part"):
            session["program_part"] = part
        options["program"] = {"id": row["id"]}
        options["proxies"] = self.rows(session, row)
        return options

    def secrets(self, options, session) -> dict:
        """What lets the chat's engine ask the app about an address. Apart from the options, which chats
        save: whoever has the token may ask in the chat's name."""
        seat = self.desk.seats.get(session["id"])
        if not options.get("program") or seat is None:
            return {}
        port = RELAY.guard(self.desk, seat)["network"]
        return {"program": {"url": f"http://127.0.0.1:{port}{ASKED}", "token": seat.token}}

    def files(self) -> list[str]:
        """What the agent's tools may not touch once there is a program: the programs' folder, and the
        settings, where the mode is switched."""
        return [str(self.programs.folder), str(self.bridge.settings.path)] if self.programs.path.exists() else []

    def note(self, session) -> str:
        """What the agent hears with this message, before the user's words; "" when nothing changed."""
        row = self.program_of(session)
        now = "" if row is None else f"{row['id']}:{row['updated']}"
        fresh = not any(message.get("role") == "user" for message in session.get("messages") or [])
        told = "" if fresh else session.get("program_told") or ""
        session["program_told"] = now
        if now == told:
            return ""
        if not now:
            return OFF
        if not session.get("program_tools"):
            return TAKEN.format(rules=self.desk.rules(session["id"], tool=False))
        return CHANGED if told else FIRST

    # What else goes out for a chat ---------------------------------------------------------------------------
    def console(self, sid) -> tuple[dict, str] | None:
        """The environment of a chat's console, None where it follows Settings -> Proxies."""
        session = self.bridge.sessions.get(sid) or ({"id": sid, "project": sid[len(DRAFT):]} if sid.startswith(DRAFT) else None)
        row = self.program_of(session) if session else None
        if row is None:
            return None
        rows = self.rows(session, row)
        return proxies.console_env(rows), proxies.console_setup(rows)

    def pictures(self, session) -> str:
        """The proxy the pictures of an answer are fetched through, "" where Settings -> Proxies say."""
        row = self.program_of(session)
        return "" if row is None else proxies.url_for(self.rows(session, row), "pages")

    def told_proxies(self, session) -> list[dict]:
        """What the agent's proxy_list answers from."""
        row = self.program_of(session)
        return proxies.for_engine(self.values.get("proxies") or []) if row is None else self.rows(session, row)

    # The user's changes ------------------------------------------------------------------------------------------
    def set_mode(self, on: bool):
        self.change(lambda programs: None, bool(on))

    def save(self, entry: dict) -> dict:
        return self.change(lambda programs: programs.save(entry))

    def remove(self, identifier: str):
        self.change(lambda programs: programs.remove(identifier))

    def switch(self, identifier: str, on: bool, confirmed=False) -> dict:
        return self.change(lambda programs: programs.switch(identifier, on, confirmed))

    def change(self, work, on=None):
        """work(programs) is the change; on: the mode itself switched. It is tried on a copy first."""
        trial = copy.copy(self.programs)
        trial.rows, trial.troubles, trial.scopes = deepcopy(self.programs.rows), dict(self.programs.troubles), {}
        trial.keep = lambda: None
        work(trial)
        taken = [session for session in list(self.bridge.sessions.values()) if self.taken(session, trial, self.on() if on is None else on)]
        busy = [session.get("title") or "" for session in taken if self.busy(session)]
        if busy:
            raise ChatsBusy(busy)
        if on is not None:
            self.values["programs_enabled"] = on
            self.bridge.settings.keep()
        result = work(self.programs)
        for session in taken:
            self.bridge.replace_process(session["id"])
        self.bridge.ready.drop_draft()
        self.push_files()
        return result

    def taken(self, session, programs, on) -> bool:
        """Whether something of the chat's runs now without the program it would be under."""
        sid = session["id"]
        if sid not in self.bridge.processes and self.command(sid) is None:
            return False
        row = self.program_of(session, programs, on)
        had = (self.bridge.process_options.get(sid) or {}).get("program")
        return row is not None and (had or {"id": None})["id"] != row["id"]

    def command(self, sid):
        """The command the chat's console runs now, if any."""
        terminal = self.bridge.terminal_host.terminals.get(sid)
        return terminal.current if terminal is not None else None

    def busy(self, session) -> bool:
        return (session["status"] in BUSY or bool(session.get("background_running")) or self.command(session["id"]) is not None
                or any(agent.get("status") == "running" for agent in (session.get("subagents") or {}).values()))

    def stop(self, sessions):
        """The user's Stop for chats at work, and for the runs of schemes they belong to."""
        runs = {self.bridge.schemes.where(session["id"]).get("run") for session in sessions} - {None}
        for run in runs:
            self.bridge.schemes.stop(run)
        for session in sessions:
            process = self.bridge.processes.get(session["id"])
            if process is None:
                continue
            for task in session.get("background_tasks") or []:
                if task.get("status") == "running":
                    self.bridge.stop_background(session, task["id"])
            process.stop_turn()

    def push_files(self):
        files = self.files()
        for sid, process in self.bridge.processes.items():
            options = self.bridge.process_options.get(sid) or {}
            if (options.get("program_files") or []) != files:
                process.write({"type": "program_files", "paths": files})
                options["program_files"] = files

    # The end ----------------------------------------------------------------------------------------------------------
    def forget(self, sid):
        if sid in self.desk.seats:
            RELAY.unguard(sid)
            self.desk.leave(sid)

    def close(self):
        self.desk.close()
