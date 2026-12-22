"""What the page asks of the security programs: Settings -> Bug bounty, the badge of a chat under one and
its notices. The rules, the pace and the journal are services/program_desk.py's, the chats program_hub.py's;
here the text of the page becomes a program, and a mistake comes back as {"problem": {"key", "where",
"line", "text", "titles"}} for the page to show where it belongs.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import platform

from PySide6.QtWidgets import QFileDialog

from .program_hub import ChatsBusy, spot
from .schemes import GOING
from .services import scope_import
from .services.program_scope import Unreadable, read, read_rule
from .services.programs import HELPERS, LISTS, NUMBERS, USUAL, DEFAULT_CHOICE, RuleProblem, clean_headers, clean_lines

LINES = 200  # of the journal at a time
ASKED = ("the user allowed it", "the user refused", "allowed earlier")
READY = {row["rule"]: row["group"] for row in HELPERS}
# The lists of a program: what a line of each cannot be without, and what else it says.
PARTS = {**{where: ("rule", "note") for where in (*LISTS, "addresses")}, "headers": ("name", "value"), "machines": ("name", "id")}


def lines_of(text) -> tuple[list[dict], list[int]]:
    """The lines of a list as they are typed, "rule  # note", and the number of each; a line that is only a
    remark says nothing of its own."""
    rows, numbers = [], []
    for number, line in enumerate(str(text or "").splitlines(), 1):
        rule, _, note = line.partition("#")
        if rule.strip():
            rows.append({"rule": rule.strip(), "note": note.strip()})
            numbers.append(number)
    return rows, numbers


def headers_of(text) -> list[dict]:
    rows = []
    for number, line in enumerate(str(text or "").splitlines(), 1):
        if not line.strip():
            continue
        name, colon, value = line.partition(":")
        try:
            rows += clean_headers([{"name": name.strip(), "value": value.strip()}] if colon else [{}])
        except ValueError as exc:
            raise RuleProblem(str(exc), "headers", number - 1, line.strip()[:200]) from None
    return rows


def program_of_text(entry: dict) -> tuple[dict, dict]:
    """The page's entry with its texts read, and the numbers of their lines (a mistake is told by them)."""
    entry, numbers = dict(entry), {}
    for where in (*LISTS, "addresses"):
        if isinstance(entry.get(where), str):
            entry[where], numbers[where] = lines_of(entry[where])
    for row in entry.get("helpers") or []:
        if row["rule"] in READY:
            row["group"] = READY[row["rule"]]
    if isinstance(entry.get("headers"), str):
        entry["headers"] = headers_of(entry["headers"])
    return entry, numbers


def readable(line: str) -> bool:
    try:
        return bool(read_rule(line, wide=True))
    except ValueError:
        return False


def file_name(name: str, usual: str) -> str:
    """A program's name as the name of a file."""
    return "".join(letter if letter.isalnum() or letter in " -_." else "-" for letter in name).strip(" .")[:60] or usual


def whole(row: dict, fresh: dict) -> dict:
    """A program the file holds wrongly (changed by hand) with every field there and of its kind, so that its
    mistake can be shown and put right on the page."""
    kept = dict(row)
    for key, usual in fresh.items():
        value = row.get(key)
        if key in PARTS:
            first, second = PARTS[key]
            kept[key] = [{**line, first: line[first], second: str(line.get(second) or "")} for line in (value if isinstance(value, list) else [])
                         if isinstance(line, dict) and isinstance(line.get(first), str)]
        elif not isinstance(value, (int, float) if isinstance(usual, (int, float)) and not isinstance(usual, bool) else type(usual)):
            kept[key] = usual
    return kept


def problem_of(exc: Exception, numbers=None) -> dict:
    told = {"key": str(exc)}
    if isinstance(exc, RuleProblem):
        lines = (numbers or {}).get(exc.where)
        told.update(where=exc.where, line=lines[exc.line] if lines else exc.line + 1, text=exc.text)
    if isinstance(exc, ChatsBusy):
        told["titles"] = exc.titles
    return {"problem": told}


def way_through(scheme: dict) -> tuple[list[str], list[str]]:
    """A scheme in a line: its blocks from the start along the links, and those it goes round in."""
    names = {block["id"]: block["name"] for block in scheme["blocks"]}
    links = {key: [link["to"] for link in scheme["links"] if link["from"] == key] for key in names}
    order, waiting = [], [next((block["id"] for block in scheme["blocks"] if block["start"]), next(iter(names)))]
    while waiting:
        key = waiting.pop(0)
        if key not in order:
            order.append(key)
            waiting = links[key] + waiting

    def returns(key) -> bool:
        seen, ahead = set(), list(links[key])
        while ahead:
            step = ahead.pop()
            if step == key:
                return True
            if step not in seen:
                seen.add(step)
                ahead += links[step]
        return False
    order += [key for key in names if key not in order]
    team = scheme.get("mode") == "team"
    return [names[key] for key in order], [] if team else [names[key] for key in order if returns(key)]


class ProgramPage:
    METHODS = ("programs", "program_save", "program_switch", "program_mode", "program_remove", "program_restore", "program_check", "program_journal",
               "program_journal_about", "program_journal_export", "program_chat", "program_chat_lines", "program_helper", "program_folder", "program_part", "program_import")

    def __init__(self, hub):
        self.hub, self.bridge = hub, hub.bridge

    @property
    def programs(self):
        return self.hub.programs

    def request(self, identifier, method, args):
        """A request of the page's, answered now, or from another thread where a journal or a name is read."""
        work = getattr(self, method) if method != "programs" else lambda _args: self.view()
        if method == "program_import":
            path = QFileDialog.getOpenFileName(self.bridge.dialog_parent(), self.bridge.settings.text("bountyTake"), str(Path.home()), "(*.csv *.json *.txt *.md *.tsv)")[0] if args.get("choose") else ""
            if args.get("choose") and not path:
                self.bridge.reply(identifier, {})
            else:
                self.bridge.background(identifier, lambda: self.program_import(args, path))
        elif method in {"program_check", "program_journal", "program_journal_about", "program_chat_lines"}:
            self.bridge.background(identifier, lambda: work(args))
        else:
            self.bridge.reply(identifier, work(args))

    # What the page shows ---------------------------------------------------------------------------------
    FRESH = {"id": "", "name": "", "link": "", "folders": [], "targets": [], "exclusions": [], "headers": [], "user_agent": "", "forbidden": "", "contacts": "",
             "helpers": [row for row in HELPERS if row["group"] in USUAL], "addresses": [], "machines": [], "here": True, "hide_targets": False, "proxy": "",
             **{key: usual for key, (_low, _high, usual) in NUMBERS.items()}, **DEFAULT_CHOICE}

    def view(self) -> dict:
        return {"on": self.hub.on(), "unreadable": self.programs.problem, "programs": [self.row(row) for row in self.programs.rows], "fresh": self.FRESH,
                "helpers": HELPERS, "here": {"name": platform.node() or "-", "system": f"{platform.system()} {platform.release()}".strip()},
                "machines": self.hub.machines(), "proxies": [{"id": row["id"], "name": row.get("name") or row.get("host") or ""} for row in self.hub.values.get("proxies") or []]}

    def row(self, row) -> dict:
        trouble = self.programs.wrong(row["id"])
        return {**(whole(row, self.FRESH) if trouble else row), "trouble": trouble, "schemes": self.schemes(row)}

    def schemes(self, row) -> list[dict]:
        """The schemes that work in the program's folders, each with its last run."""
        runner, found = self.bridge.schemes, []
        for scheme in runner.rows():
            owner = self.programs.of(scheme.get("project") or self.hub.values.get("default_project") or "")
            if owner is None or owner["id"] != row["id"]:
                continue
            flow, loop = way_through(scheme)
            runs = [run for run in runner.runs.values() if run["scheme_id"] == scheme["id"]]
            live = [run for run in runs if run["status"] in GOING]
            found.append({"id": scheme["id"], "name": scheme["name"], "team": scheme.get("mode") == "team", "flow": flow, "loop": loop,
                          "run": runner.run_view((live or runs)[-1]) if runs else None})
        return found

    # The user's changes ------------------------------------------------------------------------------------
    def changed(self, work, numbers=None) -> dict:
        try:
            more = work() or {}
        except (RuleProblem, ChatsBusy) as exc:
            return problem_of(exc, numbers)
        except ValueError as exc:
            if not str(exc).startswith("program"):
                raise
            return problem_of(exc)
        self.bridge.notify("programs", {"on": self.hub.on()})  # the badges of the chats follow
        return {**self.view(), **more}

    def program_save(self, args) -> dict:
        try:
            entry, numbers = program_of_text(args.get("entry") or {})
        except RuleProblem as exc:
            return problem_of(exc)
        return self.changed(lambda: {"saved": self.hub.save(entry)["id"]}, numbers)

    def program_switch(self, args) -> dict:
        identifier, on = str(args.get("id") or ""), args.get("on") is True
        if not on and (asked := self.left_without([identifier], args.get("running"))):
            return asked
        return self.changed(lambda: self.hub.switch(identifier, on, args.get("confirmed") is True) and None)

    def program_mode(self, args) -> dict:
        if args.get("on") is not True and (asked := self.left_without([row["id"] for row in self.programs.rows], args.get("running"))):
            return asked
        return self.changed(lambda: self.hub.set_mode(args.get("on") is True))

    def program_remove(self, args) -> dict:
        identifier = str(args.get("id") or "")
        if asked := self.left_without([identifier], args.get("running")):
            return asked
        return self.changed(lambda: self.hub.remove(identifier))

    def program_restore(self, _args) -> dict:
        return self.changed(lambda: self.programs.restore() and None)

    def left_without(self, programs, running) -> dict | None:
        """Without its program a chat at work would go on with no frames at all: the user says whether it may
        ("keep") or stops ("stop"). What to ask them, or None."""
        busy = [session for session in list(self.bridge.sessions.values()) if self.hub.busy(session)
                and (self.hub.program_of(session) or {}).get("id") in programs]
        if not busy or running == "keep":
            return None
        if running != "stop":
            return {"problem": {"key": "programOffBusy", "titles": [session.get("title") or "" for session in busy]}}
        self.hub.stop(busy)
        return None

    # An address tried ----------------------------------------------------------------------------------------
    def programs_row(self, identifier) -> dict:
        row = self.programs.get(str(identifier or ""))
        if row is None:
            raise ValueError("programUnknown")
        return row

    def program_check(self, args) -> dict:
        return asyncio.run(self.hub.desk.tried(self.programs_row(args.get("id")), str(args.get("address") or "")[:2000]))

    # Targets taken from what a platform gives ------------------------------------------------------------------
    def program_import(self, args, path="") -> dict:
        """Lines for a program's form from a text, a chosen file, or a program of the public lists: first those with
        such a name, then the one the user picks. Only shown here: the form adds them, and the user keeps it."""
        mine = {where: [row["rule"] for row in lines_of(args.get(where))[0] if readable(row["rule"])] for where in ("targets", "exclusions")}
        platform, folder = str(args.get("platform") or ""), self.programs.folder / "lists"
        try:
            if not platform:
                return {"found": scope_import.read(scope_import.text_of(path) if path else args.get("text"), **mine)}
            rows = scope_import.listing(platform, folder)
            if "pick" not in args:
                return {"programs": scope_import.find(platform, rows, args.get("name")), "at": scope_import.loaded_at(platform, folder)}
            row = next((row for row in rows if scope_import.link_of(platform, row) == args["pick"]), None)
            if row is None:
                raise ValueError("programListAnswer")
            return {"found": scope_import.read_program(platform, row, **mine)}
        except ValueError as exc:
            if not str(exc).startswith("program"):
                raise
            return {"problem": {"key": str(exc)}}

    # The journal ----------------------------------------------------------------------------------------------
    def journal(self, args):
        return self.hub.desk.journal(self.programs_row(args.get("id"))["id"])

    def program_journal(self, args) -> dict:
        only = {"refused": ("refused",), "asked": ASKED}.get(str(args.get("only") or ""), ())
        return self.journal(args).view(min(LINES, int(args.get("limit") or LINES)), args.get("before"), str(args.get("text") or "")[:200], only,
                                       chat=args.get("chat"), run=args.get("run"), round=args.get("round"))

    def program_journal_about(self, args) -> dict:
        """Whose lines there are, for the filters, and whether they are the ones that were written."""
        journal = self.journal(args)
        return {**journal.places(), "check": journal.check()}

    def program_journal_export(self, args) -> dict:
        kind = "csv" if args.get("kind") == "csv" else "jsonl"
        row, text = self.programs_row(args.get("id")), self.bridge.settings.text
        name = file_name(row["name"], "journal")
        path, _ = QFileDialog.getSaveFileName(self.bridge.dialog_parent(), text("bountyJournal"), str(Path.home() / f"{name}.{kind}"),
                                              "CSV (*.csv)" if kind == "csv" else "JSON Lines (*.jsonl)")
        if path:
            Path(path).write_text(self.journal(args).export(kind), encoding="utf-8", newline="")
        return {"file": Path(path).name if path else ""}

    # A scheme in the program's folder ----------------------------------------------------------------------------
    def program_folder(self, args) -> dict | None:
        """What the program over the folder has: a scheme's blocks may each have a part of it. None without one."""
        row = self.hub.program_of({"id": "", "project": str(args.get("project") or self.hub.values.get("default_project") or "")})
        if row is None:
            return None
        if not row["id"]:
            return {"id": "", "name": "", "unreadable": self.programs.problem}
        shown = self.row(row)
        return {"id": row["id"], "name": shown["name"], "rate": shown["rate"], "here": shown["here"], "trouble": shown["trouble"], "exclusions": len(shown["exclusions"]),
                "targets": [line["rule"] for line in shown["targets"]], "machines": [machine["name"] for machine in shown["machines"]]}

    def program_part(self, args) -> list[dict]:
        """For each line a block was given: the target it lies inside, or the key of what is wrong with it."""
        told = self.program_folder(args)
        scope = self.programs.scope(told["id"]) if told and told["id"] else None
        rows = []
        for line in [str(line).strip()[:500] for line in args.get("lines") or []][:200]:
            try:
                clean_lines([line], "targets")
                inside = scope.holder(line) if scope is not None else ""
                rows.append({"rule": line, "inside": inside, "key": "" if inside or scope is None else "programPartOutside"})
            except RuleProblem as exc:
                rows.append({"rule": line, "inside": "", "key": str(exc)})
        return rows

    # A chat under a program --------------------------------------------------------------------------------------
    def session(self, args) -> dict | None:
        """The chat, or a folder's chat to come."""
        if args.get("id") or args.get("chat"):
            return self.bridge.sessions.get(str(args.get("id") or args["chat"]))
        return {"id": "", "project": str(args["project"])} if args.get("project") else None

    def program_chat(self, args) -> dict | None:
        """What the chat's badge says; None where no program holds it."""
        session = self.session(args)
        row = self.hub.program_of(session) if session else None
        if row is None:
            return None
        if not row["id"]:
            return {"id": "", "name": "", "unreadable": self.programs.problem}
        seat = self.hub.desk.seats.get(session["id"])
        machine = seat.machine if seat is not None else ""
        # The user's own address the machine works from, where a line of theirs is remarked with its name.
        address = next((line["rule"] for line in row.get("addresses") or [] if machine and line["note"].casefold() == machine.casefold()), "")
        return {"id": row["id"], "name": row["name"], "platform": row["platform"], "link": row["link"], "rate": row["rate"], "here": row.get("here", True), "hidden": bool(row.get("hide_targets")),
                **{where: len(row[where]) for where in LISTS}, "trouble": self.programs.wrong(row["id"]), "part": self.hub.part_of(session),
                "findings": len(self.hub.findings(row["id"]).rows), "machine": machine, "from": address, "machines": [machine["name"] for machine in row.get("machines") or []],
                "resting": self.hub.desk.resting(row["id"])}

    def program_chat_lines(self, args) -> dict:
        """How much the journal says of the chat."""
        session = self.session(args)
        row = self.hub.program_of(session) if session else None
        return self.hub.desk.journal(row["id"]).count(session["id"]) if row and row["id"] else {"lines": 0, "refused": 0}

    def program_helper(self, args) -> dict:
        """The host of an address the agent was refused, added to the helpers of the chat's program."""
        row = self.hub.program_of(self.session(args) or {})
        if row is None or not row["id"]:
            raise ValueError("programUnknown")
        try:
            address = read(str(args.get("address") or ""))
        except Unreadable:
            address = None
        if address is None:
            return {"problem": {"key": "programRuleBad", "where": "helpers", "line": 1, "text": str(args.get("address") or "")[:200]}}
        rule, session = spot(str(args["address"])), self.session(args)
        told = self.view() if any(line["rule"] == rule for line in row["helpers"]) else self.changed(
            lambda: self.hub.save({**row, "helpers": [*row["helpers"], {"rule": rule, "note": ""}]}) and None)
        if "problem" not in told and session.get("id"):
            self.hub.helped(session, rule)
        return told
