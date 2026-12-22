"""The one place in the app that says yes or no for the chats under a security program.

Three ask it: the gate before an agent's tool call (engine/program_gate.py), the app's network server
before each request and each step of a redirect (mcp-servers/network/server.py), and the relay for
every connection of the browser, the commands and the user's own MCP servers (proxy_relay.py). Here
are the rules, the one measure of how fast a host is asked, and the journal, so none of the three can
be a way around the others. The first two ask over HTTP on the chat's own port of the relay, with the
chat's token (api); the relay calls admit().

When the rules cannot be read, or the journal cannot be written, the answer is no. A program (or the
whole mode) that the user switched off holds nobody: a turn under way goes on without it.

Everything but seat(), leave() and rules() runs on the relay's loop.
"""
from __future__ import annotations

import asyncio
from collections import Counter, OrderedDict, deque
import ipaddress
import re
import secrets
import socket
import threading
import time

from . import proxies as user_proxies
from .program_log import Journal
from .program_rate import Later, NeedsWord, Pace
from .program_scope import Address, Scope, Unreadable, Verdict, own, read, read_rule, rule_nets
from .programs import same_machine
from .quiet_text import masked

# Who comes through the relay, by the port they were given; and which of the user's proxies each goes
# on through when the program leaves that to Settings -> Proxies.
USES = {"network": "http", "mcp": "http", "pages": "http", "browser": "browser", "console": "console"}
# How a connection is called in the journal when no tool call it belongs to is under way.
UNNAMED = {"network": "http_request", "mcp": "MCP server", "pages": "read_pages", "browser": "browser", "console": "command"}
READING = {"GET", "HEAD", "DNS", "TCP"}  # what may be done to a helper
LOOKUP, LOOKUP_KEPT, LOOKUP_FAILED = 10.0, 60.0, 5.0
TOGETHER = 20      # addresses of one call looked up at once
FORGOTTEN = 400.0  # a request that never said how it ended: longer than any may take
SHOWN = 60         # lines of a list in program_rules
SHOWN_ALONE = 150  # the same for a chat that has no such tool
RULES_MOST = 8000
GROUPS = 500  # chats and runs whose answers are remembered

# What Chrome and Edge ask by themselves as they start and end, whatever page is open (the time, updates,
# accounts, Safe Browsing). A page may need the same hosts, so while one is loaded they are news.
BROWSERS_OWN = re.compile(r"(?:^|\.)(?:(?:accounts|clients\d?|mtalk|sb-ssl|chrome|ogs|apis|www)\.google\.com|googleapis\.com|gvt[12]\.com|www\.gstatic\.com|"
                          r"edge\.microsoft\.com|msedge\.api\.cdp\.microsoft\.com|smartscreen\.microsoft\.com|edge\.skype\.com|msn\.com)$", re.I)
STARTS_OR_ENDS = re.compile(r"init|close", re.I)

NO_OTHER_WAY = ("Do not try to reach it another way. If the work needs it, tell the user: only they can change the program, in "
                "Settings -> Bug bounty.")
CLOSED = {"programNoTargets": "it has no targets", "programUnknown": "it is gone"}


class Refused(PermissionError):
    """A connection that may not be made. status: the HTTP answer for a client that hears one."""

    def __init__(self, message: str, status: int = 403):
        super().__init__(message)
        self.status = status


class Group:
    """What the user said in one chat, or in one run of a scheme: all its blocks and rounds together."""

    def __init__(self):
        self.same = set()      # (commands, targets, machine, way out) allowed to the end, whatever their options
        self.exact = set()     # the same with the call itself: a run does not ask about that a second time
        self.declined = set()  # hosts in trouble the user said to leave alone


def called(program, start="the program") -> str:
    """The program as the agent hears of it: by its name, unless its targets are kept from a cloud model. The addresses
    are hidden on their way there (engine/secret_mask.py), and the name would tell whose they are."""
    return start if program.get("hide_targets") else f"{start} \"{program['name']}\""


def narrow(part) -> Scope | None:
    """The targets a scheme's block has of the program (programs.clean_part), read; None: all of them. A
    line that cannot be read gives nothing."""
    if part is None or part["targets"] is None:
        return None
    lines = []
    for line in part["targets"]:
        try:
            read_rule(line)
        except ValueError:
            continue
        lines.append(line)
    return Scope(lines, [], [])


def noted(verdict) -> str:
    """What the journal says of a refusal beside the line that decided."""
    return "" if verdict.kind == "outside" else verdict.kind


class Seat:
    """A chat that works under a program."""

    def __init__(self, chat):
        self.chat, self.token = chat, secrets.token_urlsafe(24)
        self.program = self.title = self.block = ""   # title: text, or what gives it when asked
        self.part = self.scope = None        # what a scheme's block has of the program, and its targets as they are read
        self.work = dict                     # gives {"run", "scheme", "block", "round"} while the chat works in a run
        self.machine = ""                    # the user's other machine its last call went out from
        self.calls = {}                      # the tool calls under way: id -> {"tool", "use", "agent", "named", ...} (gate)
        self.tunnels = Counter()             # connections open now, by (use, host)
        self.refused = deque(maxlen=200)     # what the relay refused: (number, use, address, words)
        self.count, self.told = 0, {}        # use -> the last of those its agent heard of
        self.known = set()                   # addresses a page asked for that it heard of already

    @property
    def name(self) -> str:
        return str(self.title() if callable(self.title) else self.title)

    def note(self, use, address, words):
        self.count += 1
        self.refused.append((self.count, use, address, words))


class Passage:
    """A connection let through: where to, and what is still to be told of it."""

    def __init__(self, desk=None, row=None, ticket=None, *, host="", port=0, addresses=(), kind="", by_address=False, headers=None):
        self.desk, self.row, self.ticket = desk, row, ticket
        self.host, self.port, self.addresses = host, port, list(addresses)
        self.own, self.by_address, self.headers = kind == "own", by_address, headers or {}
        self.held = None  # (the seat's tunnels, the key this one is counted under)

    def hold(self, tunnels, key):
        tunnels[key] += 1
        self.held = (tunnels, key)
        return self

    def finish(self, result, retry_after=None):
        """How it went: "connected", an HTTP status, or why it did not."""
        if self.row is not None:
            self.desk.write(self.row, result=str(result))
            self.row = None
            if self.ticket is not None and str(result).isdigit():
                self.desk.pace_of(self.ticket).answered(self.host, int(result), retry_after)

    def touch(self):
        if self.ticket is not None:
            self.ticket.touch()

    def rest(self, after):
        if self.ticket is not None:
            self.ticket.rest(after)

    def leave(self):
        if self.ticket is not None:
            self.ticket.leave()
        if self.held is not None:
            tunnels, key = self.held
            self.held = None
            tunnels[key] -= 1


async def look_up(host: str) -> list[str]:
    found = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM), LOOKUP)
    return list(dict.fromkeys(row[4][0].split("%")[0] for row in found))


class Desk:
    def __init__(self, programs, on=lambda: True, resolve=look_up, proxies=lambda: [], machines=lambda: [], tell=lambda chat, refusal: None):
        """machines(): the user's other computers as the app knows them, each with its "id" and "name".
        tell(chat, refusal): hears of each refusal ({"kind": why, "target", "rule", "detail", "tool", "who", "machine"}), and
        with None that the chat works from another machine now; on whatever thread it happened."""
        self.programs, self.on, self.resolve, self.proxies, self.machines, self.tell = programs, on, resolve, proxies, machines, tell
        self.seats, self.journals, self.paces = {}, {}, {}
        self.groups = OrderedDict()  # (program, chat or run) -> Group
        self.asking = {}             # (program, host in trouble) -> (seat, call) whose card asks about it now
        self.found = {}  # name -> (until when, addresses)
        self.open = {}   # requests let through and not ended: id -> {"seat", "ticket", "row", "host", "since"}
        self.lock = threading.Lock()

    # Chats -------------------------------------------------------------------------------------
    def seat(self, chat, program, title="", block="", part=None, work=dict) -> Seat:
        """The chat's seat, the same one as long as the app runs. block: its block of a scheme; part: what
        that has of the program (programs.clean_part); work: gives its place in the run (Seat.work)."""
        with self.lock:
            seat = self.seats.get(chat)
            if seat is None:
                seat = self.seats[chat] = Seat(chat)
        seat.program, seat.title, seat.block, seat.work = program, title, block, work
        if part != seat.part:
            seat.part, seat.scope = part, narrow(part)
        return seat

    def leave(self, chat):
        with self.lock:
            self.seats.pop(chat, None)
        self.forget(chat)

    def gone(self, chat):
        """The chat's engine ended: none of its calls is under way, none of its cards open."""
        seat = self.seats.get(chat)
        if seat is not None:
            seat.calls.clear()

    def forget(self, group):
        """A run of a scheme (or a chat) is over, and with it what the user allowed in it."""
        with self.lock:
            for key in [key for key in self.groups if key[1] == group]:
                del self.groups[key]

    def group(self, seat, program) -> Group:
        key = (program["id"], (seat.work() or {}).get("run") or seat.chat)
        with self.lock:
            if key not in self.groups:
                self.groups[key] = Group()
                while len(self.groups) > GROUPS:
                    self.groups.popitem(last=False)
            self.groups.move_to_end(key)
            return self.groups[key]

    def journal(self, program) -> Journal:
        with self.lock:
            if program not in self.journals:
                self.journals[program] = Journal(self.programs.folder / program)
            return self.journals[program]

    def pace(self, row) -> Pace:
        pace = self.paces.get(row["id"])
        if pace is None:
            pace = self.paces[row["id"]] = Pace()
        pace.configure(row["rate"], row["burst"], row["parallel"])
        return pace

    @staticmethod
    def pace_of(ticket) -> Pace:
        return ticket.pace

    def paused(self, program, part=None) -> dict | None:
        """The target that is left alone for a while now ({"host", "seconds"}), for a scheme to wait it out;
        part: only what the block that is next has of the program."""
        row, pace, scope = self.programs.get(program), self.paces.get(program), narrow(part)
        if pace is None or not self.on() or row is None or not row["enabled"]:
            return None
        resting = [entry for entry in pace.resting() if scope is None or scope.decide(read(entry["host"])).kind in {"target", "unclear"}]
        return max(resting, key=lambda entry: entry["seconds"], default=None)

    def close(self):
        for journal in list(self.journals.values()):
            journal.close()

    # The program's word ------------------------------------------------------------------------
    def standing(self, seat):
        """(the program, why nothing goes): (None, "") when nobody holds the chat."""
        if not self.on():
            return None, ""
        if self.programs.problem:
            return {"id": seat.program, "name": ""}, ("The security programs cannot be read, so nothing goes out: the user has to look at "
                                                      f"Settings -> Bug bounty ({self.programs.problem}).")
        row = self.programs.get(seat.program)
        if row is None or not row["enabled"]:
            return None, ""
        trouble = self.programs.trouble(row["id"])
        if trouble:
            return row, (f"{called(row, 'The security program')} lets nothing through: {CLOSED.get(trouble, trouble)}. The user has to "
                         "look at it in Settings -> Bug bounty.")
        failed = self.journal(row["id"]).failed
        if failed:
            return row, f"Nothing goes out while the program's journal cannot be written ({failed}). Tell the user."
        return row, ""

    async def addresses(self, host: str) -> tuple:
        now = time.monotonic()
        until, found = self.found.get(host, (0, ()))
        if until > now:
            return found
        try:
            found = tuple(ipaddress.ip_address(value) for value in await self.resolve(host))
        except (OSError, ValueError, asyncio.TimeoutError):
            found = ()
        if len(self.found) > 5000:
            self.found = {name: kept for name, kept in self.found.items() if kept[0] > now}
        self.found[host] = (now + (LOOKUP_KEPT if found else LOOKUP_FAILED), found)
        return found

    async def decide(self, seat, row, address: Address, loose=False, away=False) -> tuple[Verdict, tuple]:
        """What the program, and the part of it the chat has, make of an address; and the addresses its name
        leads to. away: it is reached from another machine."""
        verdict, found = await self.by_program(row, address, loose)
        return self.narrowed(seat, row, verdict, address, found, loose, away), found

    @staticmethod
    def narrowed(seat, row, verdict, address, found=(), loose=False, away=False) -> Verdict:
        """The program's word on a target, held to what the chat has of it."""
        if verdict.kind not in {"target", "unclear"}:
            return verdict
        if seat.scope is not None:
            mine = seat.scope.decide(address, found, loose)
            if mine.kind == "unclear":
                verdict = mine
            elif mine.kind not in {"target", "inner"}:  # inner: the program names that network, asked before
                return Verdict("part", "", verdict.shown)
        if not away and not (row.get("here", True) and (seat.part is None or seat.part["here"])):
            return Verdict("here", "", verdict.shown)
        return verdict

    async def by_program(self, row, address: Address, loose=False) -> tuple[Verdict, tuple]:
        """What the program makes of an address, and the addresses its name leads to. A name is looked
        up only when that can matter: one the program has nothing to do with is never asked about, for
        a name can carry what somebody wants to leak."""
        scope = self.programs.scope(row["id"])
        if scope is None:
            return Verdict("closed", "", address.shown), ()
        verdict = scope.decide(address, (), loose)
        names = [host for host in address.hosts if isinstance(host, str)]
        if not names or verdict.kind in {"own", "excluded", "blocked"} or (verdict.kind == "outside" and not scope.by_address):
            return verdict, tuple(host for host in address.hosts if not isinstance(host, str))
        found = []
        for name in names:
            found += [ip for ip in await self.addresses(name) if ip not in found]
        return scope.decide(address, found, loose), tuple(found)

    async def tried(self, row, text) -> dict:
        """What the program makes of an address the user tries on its page: {"kind", "rule", "shown", "detail",
        "over": the target an exclusion is stronger than}. No chat's part, no turn taken, no line written."""
        told = {"kind": "unreadable", "rule": "", "shown": masked(text)[:300], "detail": "", "over": ""}
        try:
            address = read(text)
        except Unreadable as exc:
            return {**told, "detail": str(exc)}
        if address is None:
            return told
        if self.programs.scope(row["id"]) is None:
            return {**told, "kind": "closed", "shown": address.shown}
        verdict, found = await self.by_program(row, address)
        told.update(kind=verdict.kind, rule=verdict.rule, shown=verdict.shown, detail=verdict.detail)
        if verdict.kind == "excluded":
            without = Scope([line["rule"] for line in row["targets"]], [], []).decide(address, found)
            told["over"] = without.rule if without.kind == "target" else ""
        return told

    def resting(self, program) -> list[dict]:
        """The hosts of a program in trouble now: {"host", "seconds" to go, or 0 where only the user's word helps}."""
        pace = self.paces.get(program)
        return pace.resting(asks=True) if pace is not None else []

    def words(self, seat, row, verdict: Verdict, text="") -> str:
        """A refusal as the agent reads it: which line decided, and what may be reached."""
        shown, whose = verdict.shown or masked(text)[:200], called(row)
        if verdict.kind == "part":
            mine = ", ".join(seat.part["targets"][:6])
            return (f"{shown} is a target of {whose}, but not of this block's part: "
                    + (f"it has {mine}." if mine else "this block has none, it may only read the helpers.") + " Leave it to the block that has it.")
        if verdict.kind == "here":
            machines = ", ".join(machine["name"] for machine in self.machines_for(seat, row))
            return (f"{shown} is a target, but not from this computer: "
                    + (f"work from the user's other machines ({machines}), with machine_run." if machines else "leave it to the block that has a machine for it."))
        if verdict.kind == "excluded":
            by = f" (it leads to {verdict.detail})" if verdict.detail else ""
            return f"{shown} is excluded from {whose} by its line \"{verdict.rule}\"{by}: leave it alone, whatever else names it."
        if verdict.kind == "blocked":
            by = f" (it leads to {verdict.detail})" if verdict.detail else ""
            return f"{shown} is never opened{by}: a cloud's metadata service, a link-local or a reserved address."
        if verdict.kind == "inner":
            return (f"{shown} leads to {verdict.detail}, an address in the user's own network that {whose} does not name. "
                    + NO_OTHER_WAY)
        if verdict.kind == "unclear":
            return f"{called(row, 'The program')} names only \"{verdict.rule}\" there: say the port (and the page) with the address {shown}."
        if verdict.kind == "unreadable":
            return f"\"{shown}\" is not an address every program reads the same way ({verdict.detail}): write it plainly, as https://host/page."
        lines = [line["rule"] for line in row.get("targets") or []]
        targets = ", ".join(lines[:6]) + (f" and {len(lines) - 6} more" if len(lines) > 6 else "")
        return (f"{shown} is outside {whose}: none of its lines names it. In scope: {targets}; program_rules shows the rest. "
                + NO_OTHER_WAY)

    # The journal ---------------------------------------------------------------------------------
    def who(self, seat, agent="") -> str:
        name = (seat.work() or {}).get("block") or seat.block
        block = f"scheme: {name}" if name else ""
        helper = f"subagent: {agent}" if agent else ""
        return ", ".join(part for part in (block, helper) if part) or "agent"

    @staticmethod
    def line(seat, program, who, tool, **more) -> dict:
        """What the journal says of anything a chat does."""
        work = seat.work() or {}
        return {"program": program["id"], "chat": seat.chat, "title": seat.name, "run": work.get("run") or "", "scheme": work.get("scheme") or "",
                "round": work.get("round") or None, "who": who, "tool": tool, **more}

    def write(self, row, **more):
        program = row.pop("program")
        self.journal(program).add(**row, **more)

    def refuse(self, seat, program, who, tool, target, rule="", method="", note="", machine="", detail=""):
        self.write(self.line(seat, program, who, tool, machine=machine, method=method, target=target, rule=rule, note=note), result="refused")
        self.tell(seat.chat, {"kind": note, "target": target, "rule": rule, "detail": detail, "tool": tool, "who": who, "machine": machine})

    # What the gate and the network server ask ----------------------------------------------------------
    async def api(self, seat, action: str, body: dict) -> dict:
        work = {"gate": self.gate, "granted": self.granted, "asked": self.asked, "ended": self.ended, "check": self.check, "done": self.done,
                "resume": self.resume}.get(action)
        if work is None:
            return {"allow": False, "reason": "Unknown request"}
        return await work(seat, body if isinstance(body, dict) else {})

    @staticmethod
    def users_own(program, host) -> bool:
        """Whether the host is an address the user gave as their own; a name is none, it may lead anywhere."""
        return any(isinstance(host, (ipaddress.IPv4Address, ipaddress.IPv6Address)) and host.version == net.version and host in net
                   for line in program.get("addresses") or [] for net in rule_nets(line["rule"]) or ())

    @staticmethod
    def machines_for(seat, program) -> list[dict]:
        """The user's other machines the chat may work from: the program's, or those its block has of them."""
        allowed, part = program.get("machines") or [], (seat.part or {}).get("machines")
        if part is None:
            return allowed
        return [row for row in allowed if any(same_machine(row, mine) for mine in part)]

    def worked_from(self, seat, program, given: list) -> tuple[list[str], str, str]:
        """The machines a call works on, by name; the one it may not, and why. A group (a label, "all") is
        what the machines' own server makes of it a moment later: only single names can be answered for."""
        allowed, known = self.machines_for(seat, program), self.machines() or []
        names, found = ", ".join(row["name"] for row in allowed), []
        only = "Only the user adds one, in Settings -> Bug bounty."
        if not allowed and program.get("machines"):
            return [], ", ".join(given), "This block of the scheme has no other machine to work from: leave it to the block that has one."
        if not allowed:
            return [], ", ".join(given), f"{called(program, 'The program')} names no other machine to work from. {only}"
        group = next((item for item in given if item.casefold() == "all" or item.casefold().startswith("label:")), "")
        if group or not given:
            return [], group, f"Name the machines one by one, by their names: {names}. {only}"
        for item in given:
            wanted = item.casefold()
            if wanted == "local":  # this computer, as machine_copy calls it
                continue
            row = next((row for row in known if wanted in {row["id"].casefold(), row["name"].casefold()}), None)
            if known:
                ours = row is not None and any(entry["id"] == row["id"] if entry["id"] else entry["name"].casefold() == row["name"].casefold()
                                               for entry in allowed)
            else:
                row = next((entry for entry in allowed if wanted in {entry["id"].casefold(), entry["name"].casefold()}), None)
                ours = row is not None
            if not ours:
                return found, item, f"\"{item}\" is not one of the machines {called(program)} may be worked from: {names}. {only}"
            if row["name"] not in found:
                found.append(row["name"])
        return found, "", ""

    async def gate(self, seat, body) -> dict:
        """A tool call about to run: {"tool", "call", "use", "agent", "addresses": [{"text", "port"}],
        "scanners": [...], "around": the commands that go past the relay, "blind" (where it goes could not be
        read), "line" (the call itself, whole), "proxy" (the way out it picks itself), "way" (the same, where
        that is shown and not refused), "login" (it logs in to a machine, which may be one of the user's own
        addresses), "later" (it is only started now), "machines" (the user's other
        computers it works on, as it names them), "machine" (the one an SSH session is on)}. Its addresses
        are judged together: one refused stops the call. "granted": the user has allowed it already."""
        program, closed = self.standing(seat)
        if program is None:
            return {"allow": True, "free": True}
        tool, agent = str(body.get("tool") or ""), str(body.get("agent") or "")
        who = self.who(seat, agent)
        verdicts, reasons, asks, inside = [], [], [], []
        group, around = self.group(seat, program), [str(name) for name in body.get("around") or []]
        machines, machine = [], str(body.get("machine") or "")
        if body.get("machines") is not None:
            given = [str(item) for item in body["machines"]]
            machines, stranger, reason = ([], ", ".join(given), closed) if closed else self.worked_from(seat, program, given)
            machine = ", ".join(machines)
            if reason:
                reasons.append(reason)
                self.refuse(seat, program, who, tool, "", note="machine", machine=stranger or "?")

        async def judged(given):
            text = str(given.get("text") or "")
            try:
                address = read(text, given.get("port"))
            except Unreadable as exc:
                return text, None, Verdict("unreadable", "", "", str(exc))
            if address is None:
                return text, None, None
            if closed:
                return text, address, Verdict("own" if all(own(host) for host in address.hosts) else "closed", "", address.shown)
            if body.get("login") and all(self.users_own(program, host) for host in address.hosts):
                return text, address, Verdict("own", "", address.shown)
            return text, address, (await self.decide(seat, program, address, away=bool(machine)))[0]
        named = body.get("addresses") or []
        judgements = [row for start in range(0, len(named), TOGETHER) for row in await asyncio.gather(*map(judged, named[start:start + TOGETHER]))]
        for text, address, verdict in judgements:
            if verdict is None:
                continue
            verdicts.append({"text": text, "kind": verdict.kind, "rule": verdict.rule, "shown": verdict.shown, "detail": verdict.detail})
            if verdict.kind in {"target", "helper"}:
                inside.append((verdict, str(address.hosts[0]), address.path not in (None, "", "/")))
            if not verdict.allowed and not (verdict.kind == "unclear" and around):
                reason = closed or self.words(seat, program, verdict, text)
                if reason not in reasons:
                    reasons.append(reason)
                self.refuse(seat, program, who, tool, verdict.shown or text[:200], verdict.rule, note=noted(verdict),
                            machine=machine, detail=verdict.detail)
            elif verdict.kind == "target":
                host = str(address.hosts[0])
                state = self.pace(program).state(host)
                if state["mode"] == "asks" and host not in {row["host"] for row in asks}:
                    asks.append({"host": host, "errors": state["errors"]})
        scanners = [str(name) for name in body.get("scanners") or []]
        if scanners and program.get("automation") == "forbidden" and not reasons:
            reasons.append(f"{called(program, 'The program')} forbids automated tools, and {', '.join(scanners)} is one: test by hand, "
                           "request by request.")
            self.refuse(seat, program, who, tool, ", ".join(scanners), note="automation", machine=machine)
        for row in [] if reasons else asks:  # the user is asked about a host once, not by every chat that comes to it
            other, call = self.asking.get((program["id"], row["host"])) or (None, "")
            if row["host"] in group.declined:
                reasons.append(f"{row['host']} keeps answering with errors, and the user said not to go on with it in this run of the scheme: "
                               "leave it alone and say so in your answer.")
            elif other is not None and call in other.calls and (other is not seat or call != str(body.get("call") or "")):
                reasons.append(f"{row['host']} keeps answering with errors, and the user is being asked about it now, in another chat: do something "
                               "else until they have answered.")
            else:
                continue
            self.refuse(seat, program, who, tool, row["host"], note="errors", machine=machine)
        way = str(body.get("proxy") or "")
        if way and not reasons:
            reasons.append(f"In this chat the app picks the way out, so that the rules of the security program hold: make the call without {way}. "
                           "A proxy for the program is chosen by the user, in Settings -> Bug bounty.")
            self.refuse(seat, program, who, tool, ", ".join(row["shown"] for row in verdicts) or way, note="proxy")
        if closed and around and not reasons:
            reasons.append(closed)
        if reasons:
            return {"allow": False, "reason": "\n".join(reasons[:5]) + (f"\n(and {len(reasons) - 5} more)" if len(reasons) > 5 else ""),
                    "verdicts": verdicts}
        if (machines or machine or verdicts) and seat.machine != machine:
            seat.machine = machine
            self.tell(seat.chat, None)
        if len(seat.calls) > 200:
            seat.calls.pop(next(iter(seat.calls)))
        same = (frozenset(around), frozenset(row["shown"] for row in verdicts if row["kind"] in {"target", "unclear"}), machine, str(body.get("way") or ""))
        call = seat.calls[str(body.get("call") or "")] = {
            "tool": tool, "use": str(body.get("use") or ""), "agent": agent, "machine": machine, "lines": set(), "hosts": set(),
            "named": [] if body.get("later") else inside,
            "same": None if body.get("blind") or not around else same, "exact": (*same, str(body.get("line") or ""))}
        for row in asks:
            self.asking[(program["id"], row["host"])] = (seat, str(body.get("call") or ""))
        return {"allow": True, "program": program["name"], "machine": machine, "verdicts": verdicts, "work": seat.work() or {},
                "granted": self.allowed(group, call), **({"asks": asks} if asks else {})}

    @staticmethod
    def allowed(group, call) -> bool:
        """Whether the user has allowed the call in its chat or run: never one whose targets could not be read."""
        return call["same"] is not None and (call["same"] in group.same or call["exact"] in group.exact)

    async def granted(self, seat, body) -> dict:
        """Whether a call whose card is open was allowed meanwhile, on another card: {"call"}."""
        program, _closed = self.standing(seat)
        call = seat.calls.get(str(body.get("call") or ""))
        return {"granted": program is not None and call is not None and self.allowed(self.group(seat, program), call)}

    async def asked(self, seat, body) -> dict:
        """The user was asked about a call: {"tool", "agent", "target", "note", "yes", "call" (the card showed
        all it names: nothing more is to be written of it), "machine", "how": "once", "session" (to the end of
        the chat, or of the scheme's run) or "earlier" (allowed before, so nobody was asked)}. note "errors":
        it was about a target in trouble."""
        program, _closed = self.standing(seat)
        yes, how, target, note = bool(body.get("yes")), str(body.get("how") or "once"), str(body.get("target") or ""), str(body.get("note") or "")
        call = seat.calls.get(str(body.get("call") or ""))
        if program is not None:
            group, in_run = self.group(seat, program), bool((seat.work() or {}).get("run"))
            if note == "errors":
                self.asking.pop((program["id"], target), None)
                if not yes and in_run:
                    group.declined.add(target)
            elif yes and call is not None and call["same"] is not None:
                if how == "session":
                    group.same.add(call["same"])
                elif how == "once" and in_run:
                    group.exact.add(call["exact"])
            self.write(self.line(seat, program, self.who(seat, str(body.get("agent") or "")), str(body.get("tool") or ""),
                                 machine=str(body.get("machine") or ""), target=target, note=note),
                       result="the user refused" if not yes else "allowed earlier" if how == "earlier" else "the user allowed it")
        if call is not None and note != "errors":
            call["named"] = []
        return {"allow": yes}

    async def ended(self, seat, body) -> dict:
        """A call is over: what the relay refused to its kind meanwhile, told once. "uses": the kinds
        whose refusals a call reads that ran nothing itself (the output of what was left running). "ran":
        false for a call that was stopped or never began."""
        call = seat.calls.pop(str(body.get("call") or ""), None)
        if call is not None and body.get("ran", True):
            self.by_name(seat, call)
        uses = {str(use) for use in body.get("uses") or [body.get("use") or (call or {}).get("use")] if use}
        fresh = [row for row in seat.refused if row[1] in uses and row[0] > seat.told.get(row[1], 0)]
        words = {}
        for number, use, address, said in fresh:
            seat.told[use] = number
            if use != "browser" or address not in seat.known:  # a page asks for the same counters and fonts each time it loads
                words[address] = said
        seat.known.update(address for _number, use, address, _said in fresh if use == "browser")
        if not words:
            return {"note": ""}
        first, *others = words
        more = f" Refused as well: {', '.join(others[:8])}" + (f" and {len(others) - 8} more" if len(others) > 8 else "") + "." if others else ""
        return {"note": words[first] + more}

    def by_name(self, seat, call):
        """The lines of a call that only its words tell: a page inside https (the relay sees the host and the
        port), and a target the app saw no connection to (a server that sends by itself, such as Burp's)."""
        program, _closed = self.standing(seat)
        if program is None or call["use"] in {"network", "pages"}:  # they ask about each request
            return
        for verdict, host, page in call["named"][:20]:
            seen = host in call["hosts"] or seat.tunnels[(call["use"], host)] > 0
            if verdict.shown in call["lines"] or (seen and not page):
                continue
            self.write(self.line(seat, program, self.who(seat, call["agent"]), call["tool"], machine=call["machine"], target=verdict.shown,
                                 kind=verdict.kind, rule=verdict.rule), result="in a tunnel" if seen else "no connection seen")

    async def check(self, seat, body) -> dict:
        """One request, whole: {"method", "url", "hop" (the page that redirected here), "tool", "agent"}.
        It waits its turn here; done() says how it ended."""
        program, closed = self.standing(seat)
        if program is None:
            return {"allow": True, "free": True}
        now = time.monotonic()
        for identifier in [key for key, kept in self.open.items() if now - kept["since"] > FORGOTTEN]:
            self.over(identifier, "no answer")
        method, url, tool = str(body.get("method") or "GET").upper(), str(body.get("url") or ""), str(body.get("tool") or "http_request")
        who = self.who(seat, str(body.get("agent") or "") or self.agent_of(seat, tool))
        try:
            address = read(url)
            if address is None:
                raise Unreadable("it names no host")
        except Unreadable as exc:
            address, verdict, found = None, Verdict("unreadable", "", "", str(exc)), ()
        else:
            if closed:
                verdict, found = Verdict("own" if all(own(host) for host in address.hosts) else "closed", "", address.shown), ()
            else:
                verdict, found = await self.decide(seat, program, address)
                if method == "DNS" and verdict.kind == "unclear":  # a lookup asks for a name, whatever port of it is the program's
                    verdict = Verdict("target", verdict.rule, verdict.shown)
        query = url.split("#", 1)[0].partition("?")[2]
        target = (verdict.shown + (f"?{query}" if query else "")) or url[:300]
        reason = "" if verdict.allowed else closed or self.words(seat, program, verdict, url)
        if verdict.kind == "helper" and method not in READING:
            reason = (f"{verdict.shown} is a helper of {called(program)} (its line \"{verdict.rule}\"), not a target: it may "
                      f"only be read (GET, HEAD), not sent {method}.")
        if reason:
            self.refuse(seat, program, who, tool, target, verdict.rule, method, "redirect" if body.get("hop") else noted(verdict), detail=verdict.detail)
            if body.get("hop"):
                reason = f"Stopped at a redirect: {str(body['hop'])[:300]} sends on to {target[:500]}. Nothing was sent there. {reason}"
            return {"allow": False, "reason": reason, "kind": verdict.kind}
        if verdict.kind == "own":
            return {"allow": True, "kind": "own"}
        host, ticket = str(address.hosts[0]), None
        if verdict.kind == "target":
            try:
                ticket = await self.pace(program).enter(host)
            except (Later, NeedsWord) as exc:
                self.refuse(seat, program, who, tool, target, verdict.rule, method, "wait")
                return {"allow": False, "kind": "wait", "reason": self.wait_words(program, host, exc), **({"asks": host} if isinstance(exc, NeedsWord) else {})}
        identifier = secrets.token_hex(8)
        self.open[identifier] = {"seat": seat, "ticket": ticket, "host": host, "since": time.monotonic(),
                                 "row": self.line(seat, program, who, tool, method=method, target=target, kind=verdict.kind, rule=verdict.rule)}
        return {"allow": True, "id": identifier, "kind": verdict.kind, "headers": self.headers(program) if verdict.kind == "target" else {},
                "addresses": [str(ip) for ip in found]}

    @staticmethod
    def headers(program) -> dict:
        sent = {row["name"]: row["value"] for row in program.get("headers") or []}
        return {**sent, "User-Agent": program["user_agent"]} if program.get("user_agent") else sent

    @staticmethod
    def wait_words(program, host, exc) -> str:
        if isinstance(exc, NeedsWord):
            return (f"{host} answered with an error of its own (429 or 5xx) {exc.errors} times in a row, also after a pause. The app asks the user "
                    "before anything more goes there: make the call again and the question comes up, or go on with something else.")
        why = {"asked": f"{host} asked to be left alone for a while (Retry-After)",
               "paused": f"{host} answered with errors several times in a row and is left alone for a while"}.get(
            exc.why, f"too many requests wait for {host} (the program allows {program['rate']:g} a second, {program['parallel']} at once)")
        return f"{why[:1].upper() + why[1:]}: come back in {exc.seconds} s, and do something else until then."

    async def done(self, seat, body) -> dict:
        """How a request ended: {"id", "status" (the HTTP status, or what broke it off), "retry_after"}."""
        kept = self.open.get(str(body.get("id") or ""))
        if kept is not None and kept["seat"] is seat:
            self.over(str(body["id"]), str(body.get("status") or "no answer")[:200], body.get("retry_after"))
        return {}

    def over(self, identifier, result, retry_after=None):
        kept = self.open.pop(identifier)
        self.write(kept["row"], result=str(result))
        if kept["ticket"] is not None:
            if str(result).isdigit():
                kept["ticket"].pace.answered(kept["host"], int(result), retry_after)
            kept["ticket"].leave()

    async def resume(self, seat, body) -> dict:
        """The user's yes to a host in trouble."""
        program, _closed = self.standing(seat)
        if program is not None:
            self.pace(program).resume(str(body.get("host") or ""))
        return {}

    def finding_outside(self, chat, target) -> str:
        """Why no finding of the chat's can be about this target, "" when the program names it. Nothing is
        looked up for it: a name that is the program's only by where it leads is taken at its word."""
        seat = self.seats.get(chat)
        program, closed = self.standing(seat) if seat is not None else (None, "")
        scope = self.programs.scope(program["id"]) if program is not None and not closed else None
        if scope is None:
            return closed or "No security program is in force over this chat: a finding has no place to be kept in."
        try:
            address = read(target)
        except Unreadable as exc:
            return self.words(seat, program, Verdict("unreadable", "", "", str(exc)), target)
        verdict = scope.decide(address) if address is not None else Verdict("unreadable", "", "", "it names no host")
        fine = verdict.kind in {"target", "unclear"} or (verdict.kind == "outside" and any(rule.nets for rule in scope.targets))
        return "" if fine else self.words(seat, program, verdict, target)

    # Connections of the relay -----------------------------------------------------------------------
    def agent_of(self, seat, tool="", use="") -> str:
        """The subagent whose call this belongs to, when only one such call is under way."""
        calls = [call for call in seat.calls.values() if call["tool"] == tool or call["use"] == use]
        return calls[0]["agent"] if len(calls) == 1 else ""

    async def admit(self, seat, use: str, target: str, method="CONNECT") -> Passage:
        """A connection asked of the relay: host:port, or a whole address when the request is plain
        HTTP. Refused with the words for whoever asked; let through, it goes only to the addresses
        looked at here."""
        program, closed = self.standing(seat)
        tunnel = method == "CONNECT"
        try:
            address = read(target)
            if address is None or address.port is None or isinstance(address.hosts[0], (ipaddress.IPv4Network, ipaddress.IPv6Network)):
                raise Unreadable("it names no host and port")
        except Unreadable as exc:
            if program is None:
                raise Refused(f"Not an address: {exc}", 400) from None
            address, verdict, found = None, Verdict("unreadable", "", "", str(exc)), ()
        else:
            here = all(own(host) for host in address.hosts)
            if program is None:
                return Passage(host=str(address.hosts[0]), port=address.port, kind="own" if here else "")
            verdict, found = (Verdict("own" if here else "closed", "", address.shown), ()) if closed else await self.decide(seat, program, address, tunnel)
        calls = [call for call in seat.calls.values() if call["use"] == use]
        call = calls[0] if len(calls) == 1 else None
        who, tool = (self.who(seat, call["agent"]), call["tool"]) if call else ("", UNNAMED[use])
        if not verdict.allowed:
            words, name = closed or self.words(seat, program, verdict, target), str(address.hosts[0]) if address else ""
            if name.endswith(".invalid"):  # it exists nowhere by the rules of DNS: a client tries whether its proxy answers
                raise Refused(words)
            by_itself = use == "browser" and BROWSERS_OWN.search(name) and all(STARTS_OR_ENDS.search(call["tool"]) for call in calls)
            if not by_itself:
                seat.note(use, verdict.shown or target[:200], words)
            self.refuse(seat, program, who, tool, verdict.shown or target[:200], verdict.rule, method,
                        "browser" if by_itself else noted(verdict), detail=verdict.detail)
            raise Refused(words)
        host, port = str(address.hosts[0]), address.port
        if verdict.kind == "own":
            addresses = [ip for ip in address.hosts if not isinstance(ip, str)] or [ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")]
            return Passage(host=host, port=port, addresses=addresses, kind="own")
        literal = not isinstance(address.hosts[0], str)
        going = {"host": host, "port": port, "addresses": found, "kind": verdict.kind, "by_address": literal or bool(verdict.detail),
                 "headers": self.headers(program) if verdict.kind == "target" and not tunnel else {}}
        for one in calls:
            one["lines"].add(verdict.shown)
            one["hosts"].add(host)
        if any(kept["seat"] is seat and kept["host"] == host for kept in self.open.values()) and use in {"network", "pages"}:
            return Passage(**going)  # check() counted this request and writes its line
        ticket = None
        if verdict.kind == "target":
            try:
                ticket = await self.pace(program).enter(host)
            except (Later, NeedsWord) as exc:
                words = self.wait_words(program, host, exc)
                seat.note(use, verdict.shown, words)
                self.refuse(seat, program, who, tool, verdict.shown, verdict.rule, method, "wait")
                raise Refused(words, 429) from None
        return Passage(self, self.line(seat, program, who, tool, method=method, target=verdict.shown, kind=verdict.kind, rule=verdict.rule),
                       ticket, **going).hold(seat.tunnels, (use, host))

    def way(self, seat, use: str) -> str:
        """The proxy of the user's a connection goes on through, by its id; "" goes straight out."""
        program, _closed = self.standing(seat)
        rows, chosen = self.proxies() or [], (program or {}).get("proxy") or ""
        if chosen == "direct":
            return ""
        if chosen:
            if not any(row["id"] == chosen for row in rows):
                raise Refused("The proxy chosen for this security program is gone from Settings -> Proxies: nothing goes out without it.", 503)
            return chosen
        entry = user_proxies.default_for(rows, USES[use])
        return entry["id"] if entry else ""

    # The rules as the agent reads them ----------------------------------------------------------------
    def rules(self, chat, query="", tool=True) -> str:
        """tool: whether the agent can ask for more of them; without it the lists come as whole as they fit."""
        seat = self.seats.get(chat)
        if seat is None:
            return "This chat's folder has no program: nothing here is held by one."
        program, closed = self.standing(seat)
        if program is None:
            return "The security program of this chat's folder is switched off now: nothing here is held by it."
        if closed:
            return closed
        query = str(query or "").strip()
        head = [f"This chat works under {called(program, 'the security program')}" + (f" ({program['link']})" if program["link"] and not program.get("hide_targets") else "") + ". Only what it names may be reached; the app holds every tool to that and writes a journal."]
        mine = None if seat.part is None else seat.part["targets"]
        if mine is not None:
            head.append(f"This chat is a block of a scheme and has only a part of the program: {len(mine)} of its targets." if mine else
                        "This chat is a block of a scheme and has none of the program's targets: it may only read the helpers.")
        if query:
            head += self.search(seat, program, query)
            return "\n".join(head)[:RULES_MOST]
        for title, where in (("In scope", "targets"), ("Excluded, always, over everything else", "exclusions"),
                             ("Helpers: not targets, may only be read", "helpers")):
            lines = [line["rule"] + (f" ({line['note']})" if line.get("note") else "") for line in self.lists(seat, program, where)]
            if lines:
                shown = SHOWN if tool else SHOWN_ALONE
                more = (f" and {len(lines) - shown} more: " + ("program_rules(query=...) finds them" if tool else "a refusal says when an address is none of them")
                        if len(lines) > shown else "")
                head.append(f"{title} ({len(lines)}): " + ", ".join(lines[:shown]) + more)
        head.append("example.com means only itself; *.example.com means what is under it, not itself."
                    + (" An excluded name closes everything under it." if program["exclusions"] else ""))
        head.append(f"Pace: {program['rate']:g} requests a second to one host, {program['burst']} in a burst, {program['parallel']} at once. "
                    "The app spaces requests by itself; keep commands to it with their own options.")
        automation = {"allowed": "allowed", "forbidden": "forbidden: no scanners, no brute force; test by hand, request by request",
                      "unknown": "the program does not say: ask the user before you run a scanner"}[program["automation"]]
        head.append(f"Automated tools: {automation}.")
        machines = self.machines_for(seat, program)
        if machines:
            head.append("Other machines it may be worked from: " + ", ".join(row["name"] for row in machines) + ". Name them one by one "
                        "(machine_run). The app cannot check, slow down or log what goes out there, so the user is asked about each target.")
        if not (program.get("here", True) and (seat.part is None or seat.part["here"])):
            head.append("Targets are not to be reached from this computer" + (": only from those machines." if machines else "."))
        if program.get("addresses"):
            head.append("The tests come from the user's own addresses: " + ", ".join(line["rule"] + (f" ({line['note']})" if line["note"] else "")
                                                                                     for line in program["addresses"]) + ".")
        sent = self.headers(program)
        if sent:
            head.append("Every request to a target carries: " + "; ".join(f"{name}: {value}" for name, value in sent.items())
                        + ". http_request adds them itself; in a command add them yourself.")
        if program["forbidden"]:
            head.append("The program's own rules, to be kept:\n" + program["forbidden"][:4000])
        if program["contacts"]:
            head.append("Contacts: " + program["contacts"][:500])
        return "\n".join(head)[:RULES_MOST]

    @staticmethod
    def lists(seat, program, where) -> list[dict]:
        """A list of the program as the chat has it: a block's targets are its own lines."""
        if where != "targets" or seat.part is None or seat.part["targets"] is None:
            return program[where]
        return [{"rule": line} for line in seat.part["targets"]]

    def search(self, seat, program, query) -> list[str]:
        found = []
        try:
            address = read(query)
            if address is not None and ("." in query or ":" in query):
                verdict = self.narrowed(seat, program, self.programs.scope(program["id"]).decide(address), address)
                found.append(f"{verdict.shown}: " + {"target": "in scope", "helper": "a helper, may only be read", "own": "this computer"}.get(
                    verdict.kind, self.words(seat, program, verdict, query)) + (f" (line \"{verdict.rule}\")" if verdict.allowed and verdict.rule else ""))
        except Unreadable:
            pass
        words = query.casefold()
        for title, where in (("In scope", "targets"), ("Excluded", "exclusions"), ("Helpers", "helpers")):
            lines = [line["rule"] for line in self.lists(seat, program, where) if words in line["rule"].casefold() or words in (line.get("note") or "").casefold()]
            if lines:
                found.append(f"{title}: " + ", ".join(lines[:200]) + (f" and {len(lines) - 200} more" if len(lines) > 200 else ""))
        return found or [f"No line has \"{query}\" in it."]
