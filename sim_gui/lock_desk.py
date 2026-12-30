"""The app's side of the locks (Settings -> Locks): the lists, the journal, the chats that read closed
files, and what the app itself sends out. The chat's engine has the rest (engine/lock_guard.py)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading

from sim_gui.engine import secret_mask
from sim_gui.engine.lock_exit import LockExit, install
from sim_gui.engine.model_gate import host_key
from sim_gui.home_desk import HomeDesk
from sim_gui.secret_desk import SecretDesk
from sim_gui.services import proxies
from sim_gui.services.app_requests import LISTENERS
from sim_gui.services.lock_prints import ProjectPrints
from sim_gui.services.locks import NT, ChatLocks, LockList, clean_choice, clean_rule, compiled, covered, line_for, project_key, real
from sim_gui.services.program_log import Journal
from sim_gui.services.proxy_relay import ASKED, RELAY
from sim_gui.services.store import apply_event
from sim_gui.terminal_host import DRAFT

EVENTS = {"lock_event", "lock_read", "lock_cut", "lock_unsure", "lock_sent"}
SHOWN = 2000  # closed files the page is told of by name


class LockedFiles(ValueError):
    """Closed files in what the user is about to send to a cloud model: names, for the page to ask once."""

    def __init__(self, names):
        super().__init__("lockedFiles: " + ", ".join(names))
        self.names = names


class AppExit(LockExit):
    """What the app's own process sends out: checked against the closed files of every project known."""

    def __init__(self, desk):
        super().__init__()
        self.desk, self.prints = desk, {}

    @property
    def on(self) -> bool:
        if not self.desk.enabled():
            return False
        lists = self.desk.known()
        self.prints = {key: self.prints.get(key) or ProjectPrints(locks) for key, locks in lists.items()}
        self.books = list(self.prints.values())
        self.relays = self.desk.servers()
        return super().on

    @property
    def looks(self) -> bool:
        return self.on or bool(self.desk.own_secrets().rows)

    def request(self, httpx, request, agent=None):
        """The user's own secrets go by name here too, whether or not there are locks."""
        return self.desk.own_secrets().request(httpx, super().request(httpx, request, agent))

    def checked(self, httpx, request, agent):
        request = super().checked(httpx, request, agent)
        if not secret_mask.local(request.url):
            from sim_gui.services.app_requests import told
            told(request.url, len(request.content or b""))
        return request

    def closed_project(self):
        return None  # the app's own requests belong to no project; what is a chat's is held by quiet()


class HelpLocks:
    """What the locks say of the summary for a stronger model (services/strong_model.Exit). What leaves is cut on
    its way out as well (AppExit); here before the user is shown it, so that what they read is what leaves."""

    def __init__(self, desk):
        self.desk = desk

    def own(self, profile) -> bool:
        return self.desk.own({"ollama_host": profile.get("host"), "model": profile.get("model")})

    def closed(self, session, profile) -> str:
        """Why nothing of this chat may go to that model, in the user's language; "" when it may."""
        desk = self.desk
        if not desk.enabled() or self.own(profile):
            return ""
        if session.get("locks_read"):
            return desk.bridge.settings.text("lockedChatError")
        return desk.bridge.settings.text("lockedProjectError") if desk.home_on(desk.chat(desk.home(session))) else ""

    def clean(self, session, profile, text) -> str:
        way = self.desk.exit
        if not way.on:
            return text
        way.refresh()
        return way.text(text, self.own(profile), False, {})


class LockDesk:
    def __init__(self, bridge):
        self.bridge, self.lists, self.chats, self.journals = bridge, {}, {}, {}
        self.lock = threading.RLock()
        self.secret_desk = SecretDesk(bridge)
        self.exit = AppExit(self)
        self.network = HomeDesk(lambda session: self.chat(self.home(session)), self.write, proxies=lambda: self.values().get("proxies") or [])
        LISTENERS[:] = [self.app_sent]

    def values(self):
        return self.bridge.settings.values

    def own_secrets(self) -> SecretDesk:
        return self.secret_desk

    def enabled(self) -> bool:
        return bool(self.values().get("locks_enabled"))

    def servers(self) -> dict:
        return dict(self.values().get("locks_servers") or {})

    def guard_own_requests(self):
        """The app's channels, webhooks, judge, speech and embeddings go through httpx: one place for all."""
        import httpx
        install(httpx, self.exit)

    # Lists ------------------------------------------------------------------------------------
    def list(self, project) -> LockList:
        key = project_key(project)
        with self.lock:
            if key not in self.lists:
                self.lists[key] = LockList(self.bridge.settings.directory, project)
            return self.lists[key]

    def chat(self, project) -> ChatLocks:
        """What is closed to a chat of a project, by whichever project's list (services/locks.py): for asking only."""
        key = project_key(project)
        with self.lock:
            if key not in self.chats:
                self.chats[key] = ChatLocks(self.bridge.settings.directory, project)
            self.chats[key].fresh()
            return self.chats[key]

    def known(self) -> dict:
        """The lists of the projects of the chats at hand and of those with a list of their own."""
        with self.lock:
            for session in list(self.bridge.sessions.values()):
                place = self.home(session)
                if place and Path(place).is_dir():
                    self.list(place)
            for path in (Path(self.bridge.settings.directory) / "locks").glob("*/locks.json"):
                if path.parent.name not in self.lists:
                    try:
                        project = json.loads(path.read_text(encoding="utf-8")).get("project") or ""
                    except (OSError, ValueError, AttributeError):
                        continue
                    if project and Path(project).is_dir():
                        self.list(project)
            return dict(self.lists)

    @staticmethod
    def home(session) -> str:
        return ((session or {}).get("worktree") or {}).get("project") or (session or {}).get("project") or ""

    def journal(self, project) -> Journal:
        key = project_key(project)
        if key not in self.journals:
            self.journals[key] = Journal(Path(self.bridge.settings.directory) / "locks" / key)
        return self.journals[key]

    # A message on its way -----------------------------------------------------------------------
    def own(self, options) -> bool:
        """Whether a chat's model is the user's own, as its address and name tell; its engine knows more."""
        host, model = options.get("ollama_host") or "", options.get("model") or ""
        word = self.servers().get(host_key(host))
        return word != "cloud" and secret_mask.local(host) and not secret_mask.cloud_tag(model) \
            and (word == "own" or not secret_mask.cloud_name(model))

    def check_message(self, session, project, options, attached, agreed) -> list[str]:
        """The closed files the user sends with a message, once they agreed; raises until they do."""
        if not self.enabled():
            return []
        if session is not None and session.get("locks_read") and not self.own(options):
            raise ValueError("lockedChat")
        locks = self.chat(self.home(session) or project)
        if self.home_on(locks) and not self.own(options):
            raise ValueError("lockedProject")
        names = [lock.name for lock in (locks.of(Path(project) / str(name)) for name in attached or ()) if lock is not None]
        if names and not agreed and not self.own(options):
            raise LockedFiles(names)
        return names

    # What the page asks -----------------------------------------------------------------------------
    def call(self, method, args, project):
        """The page's requests, in a thread of their own: a look through a large project takes a while."""
        work = {"locks_view": self.view, "locks_check": self.check, "locks_journal": self.lines, "locks_export": self.export}.get(method)
        if work is not None:
            return work(project, args)
        change = {"locks_add": self.add, "locks_remove": self.remove, "locks_rule": self.choose, "locks_accept": self.accept,
                  "locks_leave": self.leave, "locks_others": self.set_others, "locks_home": self.set_home}.get(method)
        if change is None:
            raise ValueError("Unknown request")
        change(self.list(project), project, args)
        return self.view(project, args)

    def view(self, project, args=None) -> dict:
        """What the page shows of a project's locks. brief: only what is closed, for the icons."""
        locks = self.list(project)
        brief = {"enabled": self.enabled(), "project": str(project), "name": Path(project).name}
        if not self.enabled():
            return {**brief, "count": 0, "files": [], **({} if (args or {}).get("brief") else self.settings_of(locks, []))}
        closed = locks.files(0.0 if not (args or {}).get("brief") else 5.0)
        names = [lock.name for lock in closed.values() if lock is not None]
        brief.update(count=len(names), files=names[:SHOWN], broken=locks.broken, home=self.home_on(locks))
        return brief if (args or {}).get("brief") else {**brief, **self.settings_of(locks, names)}

    def settings_of(self, locks, names) -> dict:
        def met(line):
            return sum(1 for name in names[:20_000] if covered([line], name))
        lines = {}
        for file, _folder, texts in locks.ignore_files():
            for text in texts:
                for line in text.splitlines():
                    rule = compiled(line)
                    if rule and not rule[1]:
                        lines.setdefault(line.strip(), file)
        return {"rules": [{**row, "source": "user", "met": met(row["rule"])} for row in locks.rules]
                + [{"id": "", "rule": line, "source": file, "met": met(line), **clean_choice(locks.file_rules.get(line))}
                   for line, file in list(lines.items())[:500]],
                "waiting": locks.waiting(), "suggestions": locks.suggestions() if self.enabled() else [], "others": locks.others,
                "home_lock": locks.home_lock, "servers": self.server_rows()}

    def server_rows(self) -> list[dict]:
        """The model servers on this computer or in the local network, and what each is taken for."""
        rows, values = {}, self.values()
        for host, model in [(values.get("ollama_host"), values.get("model")),
                            *((row["values"].get("ollama_host"), row["values"].get("model")) for row in values.get("connections") or []),
                            *((row.get("host"), row.get("model")) for row in values.get("external_agents") or [])]:
            if host and secret_mask.local(host):
                rows.setdefault(host_key(host), str(model or ""))
        for session in list(self.bridge.sessions.values()):
            unsure = session.get("locks_unsure") or {}
            if unsure.get("host"):
                rows[unsure["host"]] = str(unsure.get("model") or "")
        return [{"host": host, "model": model, "word": self.servers().get(host, ""),
                 "own": self.own({"ollama_host": "http://" + host, "model": model})} for host, model in rows.items()]

    @staticmethod
    def add(locks, project, args):
        """A line as the user writes it, or a file of the project from its menu."""
        rows = []
        for name in args.get("paths") or []:
            place = real(str(name), project)
            relative, inside = locks.relative(place)
            if not inside:
                rows.append({"rule": str(place).replace("\\", "/") if NT else "/" + str(place)})
            elif relative not in ("", "."):
                rows.append({"rule": line_for(relative, place.is_dir())})
        if str(args.get("rule") or "").strip():
            rows.append({"rule": str(args["rule"]).strip(), "who": args.get("who"), "programs": args.get("programs")})
        own = {row["rule"] for row in locks.rules}
        fresh = [clean_rule(row) for row in rows if row["rule"] not in own]
        if not rows:
            raise ValueError("lockRuleInvalid")
        locks.set_rules([*locks.rules, *fresh])

    @staticmethod
    def remove(locks, project, args):
        """By its number ("id" is the chat's), or the locks of the user's own that close one file and nothing else."""
        wanted = str(args.get("lock") or "")
        if args.get("path"):
            relative, _inside = locks.relative(real(str(args["path"]), project))
            lines = {line_for(relative), line_for(relative, True), line_for(relative)[1:], line_for(relative, True)[1:]}
            locks.set_rules([row for row in locks.rules if row["rule"] not in lines])
            return
        locks.set_rules([row for row in locks.rules if row["id"] != wanted])

    @staticmethod
    def choose(locks, project, args):
        """Who may read, and whether programs may use, what one line closes."""
        choice = clean_choice(args)
        if args.get("lock"):
            locks.set_rules([{**row, **choice} if row["id"] == args["lock"] else row for row in locks.rules])
            return
        locks.file_rules[str(args.get("rule") or "").strip()[:1000]] = choice
        locks.set_rules(locks.rules)

    @staticmethod
    def accept(locks, project, args):
        locks.accept(str(args.get("file") or ""), keep=bool(args.get("keep")))

    @staticmethod
    def leave(locks, project, args):
        locks.left = list(dict.fromkeys([*locks.left, *(str(name) for name in args.get("paths") or [])]))[-5000:]
        locks.set_rules(locks.rules)

    @staticmethod
    def set_others(locks, project, args):
        locks.others = bool(args.get("on"))
        locks.set_rules(locks.rules)

    def set_home(self, locks, project, args):
        if args.get("on") and not locks.home_lock["on"] and self.bridge.program_hub.program_of({"id": "", "project": str(project)}) is not None:
            raise ValueError("lockHasProgram")
        locks.set_home(args.get("on"), str(args.get("add") or ""), str(args.get("remove") or ""))

    # The whole project closed ---------------------------------------------------------------------------
    def closed(self, session) -> bool:
        place = self.home(session)
        return bool(self.enabled() and place and Path(place).is_dir() and self.home_on(self.chat(place)))

    def closed_file(self, session, path) -> bool:
        """Whether a file of a chat's project is closed (Settings -> Locks)."""
        return self.enabled() and self.chat(self.home(session) or session["project"]).of(Path(session["project"]) / path, own_chat=session["id"]) is not None

    def only_added(self, session, change) -> dict:
        """A change of a closed file as a screen shows it: what was added, and the names whose value was replaced. The
        lines beside it and the value that was there are for nobody who happens to look."""
        if not change.get("content") or not self.closed_file(session, change["path"]):
            return change
        rows = []
        for line in change["content"].splitlines():
            if line.startswith("-") and not line.startswith("--- "):
                name = re.match(r"-\s*(?:export\s+)?([\w.-]+)\s*[=:]", line)
                rows.append(f"-{name[1]}=•••" if name else "-•••")
            elif line.startswith(("+", "--- ", "@@")):
                rows.append(line)
        return {**change, "content": "\n".join(rows) + "\n"}

    def quiet(self, session, what) -> bool:
        """Whether nothing about a chat may go out by the app itself: a channel, Telegram."""
        if not session or not self.closed(session):
            return False
        self.write(session, who="app", tool=what, target=what, result="refused")
        return True

    def ports(self, session) -> list[dict]:
        """Only the relay's: the user's own proxies would be a way around it."""
        return proxies.for_program(RELAY.guard(self.network, self.network.seat(session)), [])

    def place(self, options, session) -> dict:
        """What a chat's engine is started with: in a closed project it goes out by ports of its own."""
        options.pop("home_lock", None)
        if self.closed(session):
            options.pop("program", None)  # stricter than any program: nothing but the addresses of the list
            options["home_lock"] = True
            options["proxies"] = self.ports(session)
        return options

    def secrets(self, options, session) -> dict:
        if not options.get("home_lock"):
            return {}
        seat = self.network.seat(session)
        return {"home": {"url": f"http://127.0.0.1:{RELAY.guard(self.network, seat)['network']}{ASKED}", "token": seat.token}}

    def console(self, sid):
        """The environment of a closed project's console; None where others say."""
        session = self.bridge.sessions.get(sid) or ({"id": sid, "project": sid[len(DRAFT):]} if sid.startswith(DRAFT) else None)
        if session is None or not self.closed(session):
            return None
        rows = self.ports(session)
        return proxies.console_env(rows), proxies.console_setup(rows)

    def forget(self, sid):
        if sid in self.network.seats:
            RELAY.unguard(sid)
            self.network.leave(sid)

    def app_sent(self, address, size):
        """The app asked something of the network for itself (updates, lists of models): it is no chat's,
        and the journals of the closed projects say so too."""
        if not self.enabled():
            return
        for key, locks in list(self.lists.items()):
            if self.home_on(locks):
                self.journal(locks.home).add(who="app", tool="app", target=host_key(address), result="sent", size=size or None)

    def check(self, project, args) -> dict:
        """What closes a path, whatever way it is written, and which file it leads to."""
        locks, text = self.chat(project), str(args.get("path") or "").strip()
        if not text:
            return {}
        place = real(text, project)
        relative, inside = locks.relative(place)
        lock = locks.of(place)
        return {"path": relative if inside else str(place), "there": place.exists(),
                "lock": None if lock is None else {"rule": lock.rule, "source": lock.source, "who": lock.who, "programs": lock.programs}}

    def lines(self, project, args) -> dict:
        view = self.journal(project).view(limit=min(500, int(args.get("limit") or 50)), before=args.get("before"), text=args.get("text") or "")
        return {**view, "failed": self.journal(project).failed, "sent": self.sent(project)}

    def sent(self, project) -> dict:
        """What left the project through the app in the last seven days, and what was refused."""
        since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="milliseconds")
        journal, size, refused = self.journal(project), 0, 0
        for line in journal.backwards():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if str(row.get("at") or "") < since:
                break
            if row.get("result") == "sent" and row.get("who") != "app":
                size += int(row.get("size") or 0)
            refused += row.get("result") in {"refused", "declined"}
        return {"bytes": size, "refused": refused}

    def export(self, project, args) -> str:
        return self.journal(project).export("csv" if args.get("kind") == "csv" else "jsonl")

    def mark_files(self, project, entries) -> list[dict]:
        """The list of a folder with what is closed in it marked, for the page's file panel."""
        if not self.enabled():
            return entries
        locks = self.chat(project)
        for entry in entries:
            if "path" not in entry:
                continue  # how many more there are
            lock = locks.of(Path(project) / entry["path"])
            if lock is not None:
                entry["locked"] = {"rule": lock.rule, "source": lock.source}
        return entries

    @staticmethod
    def home_on(locks) -> bool:
        return bool(locks.home_lock.get("on"))

    def given(self, session, names):
        """The user gave closed files to a model of their own: from here on the chat stays with such models."""
        read = session.get("locks_read") or []
        if fresh := [name for name in names if name not in read]:
            self.event(session, {"type": "lock_read", "payload": {"names": [*read, *fresh]}})

    # What a chat's engine tells ------------------------------------------------------------------------
    def event(self, session, event):
        payload = event.get("payload") or {}
        if event["type"] == "lock_read":
            session["locks_read"] = [str(name) for name in payload.get("names") or []][:200]
            self.notice(session, "lockRead", ", ".join(session["locks_read"][:3]) + (" …" if len(session["locks_read"]) > 3 else ""))
            self.bridge.mark(session, True)
            return
        if event["type"] == "lock_unsure":
            session["locks_unsure"] = {"host": str(payload.get("host"))[:200], "model": str(payload.get("model"))[:200]}
            self.bridge.mark(session)
            return
        if event["type"] == "lock_sent":
            self.write(session, who="agent", tool="request", target=payload.get("host"), result="sent", size=int(payload.get("size") or 0) or None)
            return
        if event["type"] == "lock_cut":
            names = [str(name) for name in payload.get("names") or [] if name]
            fresh = [name for name in names if name not in session.setdefault("locks_cut", [])]
            session["locks_cut"] = [*session["locks_cut"], *fresh][-200:]
            if fresh or not names and not session.get("locks_cut_hidden"):
                # Said once for a file: every request after this one carries the same chat again.
                session["locks_cut_hidden"] = session.get("locks_cut_hidden") or not names
                self.notice(session, "lockCutOwn" if payload.get("own") else "lockCut", ", ".join(fresh[:3]) + (" …" if len(fresh) > 3 else ""))
            self.bridge.mark(session)
            row = {"result": "cut", "lock": ", ".join(names), "tool": "request", "target": payload.get("host"), "own": payload.get("own")}
        else:
            row = payload
            if row.get("result") == "refused":
                target = " ".join(str(row.get("target") or "").split())
                self.notice(session, "lockRefused", f"{row.get('lock') or ''}" + (f" · {target[:160]}" if target and target != row.get("lock") else ""))
                self.bridge.mark(session)
        self.write(session, who="own model" if row.get("own") else "cloud model", tool=row.get("tool"), target=row.get("target"),
                   kind=row.get("lock"), result=row.get("result"), rule=row.get("rule"), note=row.get("agent") or "")

    @staticmethod
    def notice(session, key, detail):
        apply_event(session, {"type": "notice", "payload": {"key": key, "detail": detail}})

    def write(self, session, **fields):
        self.journal(self.home(session)).add(chat=session["id"], title=session.get("title") or "", **fields)
