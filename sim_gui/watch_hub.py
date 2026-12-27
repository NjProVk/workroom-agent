"""Watchers as the app runs them (Settings -> Schedule; services/watchers.py decides what is an event,
watch_steps.py does what was asked).

A look is made on a thread of its own, two at a time at the most, and everything it leads to happens here, on the
window's thread; the threads all chats share are left alone, and none is waited for when the app closes. Watchers are kept in the data folder: watchers.json, and what each has seen with its journal in
watchers/<id>.json. Nobody looks while the computer sleeps or the app is closed: the journal says from when to when,
each watcher then looks once, and nothing that was missed is made up. The agent sets one up through the same requests
as the page, but only on what the app itself has just read for it (try_, then add)."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from .engine.outside_frame import framed_text
from .services import kept_file, watch_sources, watchers
from .services.channels import schema
from .services.settings import atomic_json
from .services.watch_sources import Context, Reading, Trouble
from .services.watch_sources.web import SILENT, stands
from .services.wrong import said
from .watch_steps import Steps

AT_ONCE = 2
GAP = 180             # seconds without a tick that mean nobody was looking
ALIVE_EVERY = 300     # how often the app notes that it is running
FAILED = 3            # looks in a row that failed before the user hears of it
SAVE_SAME = 900       # a look that found nothing new is written down now and then, not each time
TRIES, TRY_LASTS = 20, 1800


class Mail(QObject):
    """From a look's thread to the window's: a slot of an object that lives there."""
    came = Signal(object)

    def __init__(self):
        super().__init__()
        self.came.connect(self.open)

    @Slot(object)
    def open(self, letter):
        letter()


class WatchHub:
    def __init__(self, bridge):
        self.bridge, self.folder = bridge, bridge.settings.directory / "watchers"
        self.damaged = None               # watchers.json could not be read: where it is now, how many came from its copy
        self.held = False                 # another program does not let it be read
        self.rows, self.states, self.saved = self.load(), {}, {}
        self.steps = Steps(self)
        self.busy: set[str] = set()       # looked at right now
        self.after: dict[str, list] = {}  # watcher -> what to do once it has looked
        self.asked: set[str] = set()      # looked at by hand: paused ones too, and before the others
        self.tries: dict[str, dict] = {}  # what was read before a watcher is set up: token -> its source and reading
        self.closing, self.ticked, self.noted = threading.Event(), None, 0.0
        self.mail, self.jobs = Mail(), set()  # what goes on aside: its threads

    # Kept --------------------------------------------------------------------------------------------------
    @property
    def values(self):
        return self.bridge.settings.values

    def enabled(self) -> bool:
        return bool(self.values.get("watchers"))

    def load(self, wait=kept_file.WAIT) -> list[dict]:
        path = self.bridge.settings.directory / "watchers.json"
        try:
            rows = self.rows_in(path, wait) if path.exists() else []
        except kept_file.Held as exc:  # read once the other program lets go (tick); nothing is written over it until then
            if not self.held:
                print(f"Watchers: {exc}")
                self.bridge.tell_of_file("watchers", "held")
            self.held = True
            return []
        self.held = False
        if rows is None:
            rows, aside = self.rows_in(path.with_name("watchers.json.bak")) or [], path.with_name(f"watchers.damaged-{datetime.now():%Y-%m-%d-%H%M%S}.json")
            try:
                path.replace(aside)
                atomic_json(path, rows)
            except OSError as exc:  # held by another program: it stays where it is
                print(f"Watchers: {exc}")
                aside = path
            self.damaged = {"file": aside.name, "left": len(rows)}
        old = [row for row in rows if any(part.get("model") and "connection" not in part for part in (row.get("judge") or {}, *(row.get("do") or [])))]
        if old:  # from before there were connections: theirs is the one there is now
            for row in old:
                watchers.bind(row, self.values)
            self.write(path, rows)
        return rows

    @staticmethod
    def rows_in(path, wait=kept_file.WAIT) -> list[dict] | None:
        """The watchers of a file; None when it is damaged. kept_file.Held: another program does not let go of it."""
        try:
            rows = json.loads(kept_file.text(path, wait))
            return [row for row in rows if isinstance(row, dict) and row.get("id")] if isinstance(rows, list) else None
        except (FileNotFoundError, ValueError):
            return None

    def let_go(self) -> bool:
        """Whether the watchers there were are known: the file of them, held at the start, may be free by now."""
        if self.held:
            rows = self.load(0)
            if not self.held:
                self.rows[:0] = [row for row in rows if self.find(row["id"]) is None]
        return not self.held

    @staticmethod
    def write(path, value):
        """A file of the hub's own notes. A full disk or a file that another program holds costs the note, not the work."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_json(path, value)
        except OSError as exc:
            print(f"Watchers: {path.name}: {exc}")

    @staticmethod
    def read_json(path, empty):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty

    def keep(self):
        if self.let_go():
            atomic_json(self.bridge.settings.directory / "watchers.json", self.rows, keep_previous=True)

    def find(self, identifier) -> dict | None:
        return next((row for row in self.rows if row["id"] == identifier), None)

    def state(self, identifier) -> dict:
        if identifier not in self.states:
            kept = self.read_json(self.folder / f"{identifier}.json", {})
            self.states[identifier] = {**watchers.fresh(), **(kept if isinstance(kept, dict) else {})}
        return self.states[identifier]

    def changed(self, identifier, quietly=False):
        """A watcher's state moved on: written down, and shown."""
        if self.find(identifier) is None:
            return
        if not quietly or time.time() - self.saved.get(identifier, 0) > SAVE_SAME:
            self.saved[identifier] = time.time()
            self.write(self.folder / f"{identifier}.json", self.state(identifier))
        self.bridge.notify("watchers", self.view())

    # The clock ---------------------------------------------------------------------------------------------
    def tick(self, now=None):
        """Every twenty seconds (Bridge.slow_tick): the nights that were slept through, what waits, whose time has come."""
        now = now or time.time()
        if not self.enabled():
            if self.ticked:
                self.note(now, "off")
                self.ticked = None
            return
        if self.held and self.let_go():
            self.keep()
            self.bridge.notify("watchers", self.view())
        if self.ticked is None:
            last = self.read_json(self.folder / "alive.json", {})
            if last.get("at") and now - last["at"] > GAP:
                self.gap(last["at"], now, "off" if last.get("why") == "off" else "closed")
        elif now - self.ticked > GAP:
            self.gap(self.ticked, now, "asleep")
        self.ticked = now
        if abs(now - self.noted) > ALIVE_EVERY:
            self.note(now)
            self.bridge.channels.tidy()
        self.steps.tidy()
        for row in self.rows:
            if watchers.clock_back(self.state(row["id"]), now) | self.steps.tick(row, self.state(row["id"]), now):
                self.changed(row["id"])
        self.go_on(now)

    def note(self, now, why=""):
        self.noted = now
        if self.rows:
            self.write(self.folder / "alive.json", {"at": now, "why": why})

    def gap(self, since, until, why):
        """The journal of each watcher that missed a look says so."""
        for row in self.rows:
            state = self.state(row["id"])
            if not row["paused"] and state["started"] and state["next"] < until - 60:
                watchers.write(state, "gap", since, until=until, why=why)
                self.changed(row["id"])

    def go_on(self, now=None):
        """The next looks: those asked for by hand, then the ones that are the most overdue."""
        if self.closing.is_set():
            return
        now = now or time.time()
        due = [row for row in self.rows if row["id"] not in self.busy and (row["id"] in self.asked or not row["paused"] and self.enabled() and self.state(row["id"])["next"] <= now)]
        due.sort(key=lambda row: (row["id"] not in self.asked, self.state(row["id"])["next"]))
        for row in due[:max(0, AT_ONCE - len(self.busy))]:
            self.asked.discard(row["id"])
            self.start(row)

    def look_now(self, identifier, then=None):
        """Outside its turn: a folder that says it changed, a button. then() is called once it has looked."""
        if self.find(identifier) is None:
            return
        self.asked.add(identifier)
        if then:
            self.after.setdefault(identifier, []).append(then)
        self.go_on()

    # A look ------------------------------------------------------------------------------------------------
    def context(self, kind, kept) -> Context:
        settings, options = self.bridge.settings, self.values
        render = None
        if options.get("web_render"):
            from .services.watch_sources.render import drawn
            sent = {**options, "proxies": self.proxies()}
            render = lambda address, local: drawn(address, local, sent, settings.web_render_key(), stop=self.closing)  # noqa: E731
        return Context(data=str(settings.directory), proxy=self.bridge.http_proxy(), kept=dict(kept), render=render, stop=self.closing, proxies=self.proxies(),
                       **({"closed": self.closed_path()} if kind == "folder" else {"servers": self.ready_servers()} if kind == "mcp" else {}))

    def read(self, source, kept, made=None) -> tuple:
        """On a pool thread: (the reading or None when nothing changed, the trouble or None, what to keep). made: who set
        the watcher up; what the agent did is held to the rules as they are now."""
        context = self.context(source["kind"], kept)
        try:
            self.still_allowed(source, made or {})
            address = watchers.address(source)
            listed = {row.casefold() for row in self.values.get("web_allow_hosts") or []}
            reading = watch_sources.read({**source, "local": source.get("local") or bool(listed & places(address))}, address, context)
            if reading is not None and reading.up is False and not source.get("local") and not online():
                raise Trouble("offline")
            return reading, None, context.kept
        except Trouble as trouble:
            if trouble.code in SILENT and not source.get("local") and not online():
                trouble = Trouble("offline")
            return None, trouble, {}
        except Exception as exc:
            return None, Trouble("failed", f"{type(exc).__name__}: {exc}"), {}

    def still_allowed(self, source, made):
        """A command or a tool the agent set to run by itself outlives the chat and its permissions: before each run it
        is held to the user's rules and locks as they stand today. The user's own watchers are their own word."""
        if made.get("by") != "agent" or source["kind"] not in {"command", "mcp"}:
            return
        from agent_sim.core.permissions import PermissionContext, check_tool_permission, isolated_permissions
        values, project = self.values, made.get("project") or source.get("cwd") or ""
        names, given = ["run_command"], {"cmd_command": source.get("command"), "cwd": source.get("cwd")}
        if source["kind"] == "mcp":
            names, given = [f"mcp__{source['server']}__{source['tool']}", source["tool"]], source.get("args") or {}
            if not values.get("use_mcp") or source["server"] not in (values.get("mcp_enabled") or []) or set(names) & set(values.get("disabled_tools") or []):
                raise Trouble("rules", f"{source['server']} / {source['tool']}")
        with isolated_permissions(PermissionContext(deny_rules=list(values.get("permission_deny") or []), rule_roots=[Path(project)] if project else [])):
            refused = next((found for found in (check_tool_permission(name, given) for name in names) if found.behavior == "deny"), None)
        if refused:
            raise Trouble("rules", refused.reason.split(". ")[0].removeprefix("Denied by rule: "))
        desk = self.bridge.lock_desk
        if desk.enabled() and project and (desk.closed({"id": "", "project": project}) or desk.list(project).active()):
            raise Trouble("locks", Path(project).name)

    @staticmethod
    def placed(source, was=False) -> dict:
        """The user's word for an address opens their own network only when that is where it leads now: a name of
        somebody else's may be pointed there later. was: it stood there before; a server that is off has not moved."""
        if source["kind"] not in {"page", "feed", "json", "alive"}:
            return source
        address = watchers.address(source)
        try:
            host = urlsplit(address if "://" in address else "//" + address).hostname or ""
        except ValueError:
            host = ""
        where = stands(host) if host else "nowhere"
        return {**source, "local": bool(source.get("local")) and (where == "near" or where == "nowhere" and was)}

    def aside(self, work, done):
        """work() on a thread of its own; done(value, error) back on the window's."""
        def go():
            try:
                value, error = work(), None
            except Exception as exc:
                value, error = None, said(exc)

            def back():
                self.jobs.discard(thread)
                if not self.closing.is_set():
                    done(value, error)
            try:
                self.mail.came.emit(back)
            except RuntimeError:
                pass  # the window's side is gone
        thread = threading.Thread(target=go, daemon=True, name="watch-look")
        self.jobs.add(thread)
        thread.start()
        return thread

    def answer_later(self, identifier, work, finish):
        """A request of the page that takes a look: finish(what work gave) is its answer."""
        from .bridge import LONG_WORK

        def done(value, error):
            if error is None:
                try:
                    value = finish(value)
                except Exception as exc:
                    value, error = None, said(exc)
            self.bridge.reply(identifier, value, error)
        job = self.aside(work, done)
        QTimer.singleShot(LONG_WORK, lambda: self.bridge.under_way(identifier) if job in self.jobs else None)

    def start(self, row):
        identifier, source = row["id"], row["source"]
        self.busy.add(identifier)
        kept = self.state(identifier)["kept"]

        def done(value, error):
            self.busy.discard(identifier)
            now = self.find(identifier)
            if now is not None and now["source"] == source:  # not removed or changed meanwhile
                reading, trouble, left = value or (None, Trouble("failed", error), {})
                self.looked(now, reading, trouble, left)
            for then in self.after.pop(identifier, []):
                then()
            self.go_on()
        self.aside(lambda: self.read(source, kept, row["made"]), done)
        self.bridge.notify("watchers", self.view())

    def looked(self, row, reading: Reading | None, trouble: Trouble | None, kept, now=None):
        """What one look leads to."""
        state, now = self.state(row["id"]), now or time.time()
        if trouble is not None:
            self.could_not(row, state, trouble, now)
            return
        state["kept"], state["at"] = kept, now
        if state["trouble"]:
            watchers.write(state, "back", now)
        state["failed"], state["trouble"] = 0, None
        watchers.plan(row, state, now)
        first = not state["started"]
        state["down"] = down = reading.up is False if reading is not None else state["down"]
        if reading is not None and row["source"]["kind"] == "folder":
            running = self.steps.running(row["id"])
            watchers.expect(state, reading, [*state["own"], *(file for run in running for file in run.files)])
            if not running and not reading.again:  # they have been met; whatever comes to those names later is another's
                state["own"] = []
        event = watchers.look(row, state, reading) if reading is not None else None
        if first:
            watchers.write(state, "start", now, to=state["last"], down=down, holds=watchers.holds_now(row, state))
        elif event is None:
            watchers.write(state, "same", now, to=state["last"], down=down)
        else:
            event["at"] = now
            line = watchers.write(state, "event", now, **{key: event[key] for key in ("why", "from", "to")},
                                  items=[{"title": item["title"], "link": item.get("link") or ""} for item in event["items"][:10]], left=event.get("left"))
            self.steps.happened(row, state, event, line)
        if reading is not None and reading.again:
            QTimer.singleShot(int(reading.again * 1000), lambda: self.look_now(row["id"]))
        self.changed(row["id"], quietly=event is None and not first)

    def could_not(self, row, state, trouble, now):
        state["at"], state["kept"] = now, {}
        if trouble.code == "local" and state["started"]:
            trouble = Trouble("home", trouble.detail)  # it led outside before: that was not the user's word
        if trouble.code == "offline":  # this computer's own network is not there: nothing is known of the other end
            watchers.write(state, "offline", now)
            watchers.plan(row, state, now)
        elif trouble.code == "slow":
            watchers.plan(row, state, now, slow=True, wait=trouble.wait)
            watchers.write(state, "slow", now, why=trouble.detail, next=state["next"])
        else:
            state["failed"] += 1
            watchers.write(state, "trouble", now, why=trouble.code, text=trouble.detail)
            watchers.plan(row, state, now)
            if state["failed"] == FAILED:
                state["trouble"] = {"code": trouble.code, "detail": trouble.detail, "since": now}
                self.steps.trouble(row, state, self.steps.words.trouble(trouble.code, trouble.detail))
        self.changed(row["id"])

    # What it looks at ----------------------------------------------------------------------------------------
    def proxies(self) -> list[dict]:
        from .services import proxies
        return proxies.for_engine(self.values.get("proxies") or [])

    def servers(self) -> dict:
        from .services.mcp import configured_servers
        try:
            return configured_servers(self.values["engine_path"], self.values.get("mcp_overrides") or {})
        except (KeyError, ValueError):
            return {}

    def ready_servers(self) -> dict:
        """The same with the way out each gets in a chat (services/mcp.way_out)."""
        from .services.mcp import way_out
        options = {**self.values, "proxies": self.proxies()}
        return {name: {**config, "env": way_out(config, options, self.bridge.settings.web_render_key())} for name, config in self.servers().items()}

    def closed_path(self):
        """Whether a file is closed to the models (Settings -> Locks), asked from the look's own thread."""
        desk = self.bridge.lock_desk
        if not desk.enabled():
            return lambda _path: False
        lists = [locks for locks in desk.known().values() if locks.rules or locks.active()]
        return lambda path: any(Path(path).is_relative_to(locks.home) and locks.of(path) is not None for locks in lists)

    # What the page asks -----------------------------------------------------------------------------------------
    def request(self, identifier, args):
        """The page's "watchers" request."""
        action = str(args.get("action") or "state")
        if action == "try":
            source, was = self.users_source(args.get("source"), args.get("id"))

            def look():
                found = self.placed(source, was)
                return found, *self.read(found, {})
            self.answer_later(identifier, look, lambda value: self.tried(*value))
            return
        if action == "save":
            given, trial = args.get("watcher") or {}, str(args.get("trial") or "")

            def keep(source=None):
                row = self.save({**given, **({"source": source} if source else {})}, trial)
                return {**self.view(), "saved": row["id"]}
            if trial in self.tries:
                self.bridge.reply(identifier, keep())
            else:
                source, was = self.users_source(given.get("source"), given.get("id"))
                watchers.clean({**given, "source": source}, {**(self.find(given.get("id")) or {}), "source": source})  # what is wrong is said before the name is looked up
                self.answer_later(identifier, lambda: self.placed(source, was), keep)
            return
        if action == "words":
            self.bridge.reply(identifier, {"said": self.foretold(args.get("watcher"))})
            return
        work = {"state": lambda _id: None, "open": self.seen, "understood": lambda _id: setattr(self, "damaged", None), "remove": self.remove, "look": self.look_now,
                "pause": lambda one: self.pause(one, True), "resume": lambda one: self.pause(one, False)}.get(action)
        if work is None:
            raise ValueError("Unknown request")
        one = str(args.get("id") or "")
        work(one)
        self.bridge.reply(identifier, {**self.view(), **({"options": self.options()} if args.get("options") else {}), **({"journal": self.state(one)["journal"]} if self.find(one) else {})})

    def foretold(self, given) -> dict:
        """What a form amounts to so far, in the words its watcher will be told in. A part not filled in yet says nothing."""
        words, given = self.steps.words, given if isinstance(given, dict) else {}
        source, judge = (given.get(name) if isinstance(given.get(name), dict) else {} for name in ("source", "judge"))
        kind = source.get("kind") if source.get("kind") in watch_sources.FASTEST or str(source.get("kind")).startswith("own:") else "page"
        ask = str(judge.get("ask") or "").strip()
        row = {"source": {"kind": kind}, "match": "all" if given.get("match") == "all" else "any", "judge": {"on": bool(judge.get("on")) and bool(ask), "ask": ask},
               "every": watchers.whole(given.get("every"), 30, watch_sources.FASTEST.get(kind, 5), watchers.LONGEST)}

        def filled_in(name, clean):
            """The rows of a list that are whole: [as they would be saved]."""
            for one in given.get(name) if isinstance(given.get(name), list) else []:
                try:
                    yield from clean([one])
                except (ValueError, KeyError, TypeError):
                    continue
        when = list(filled_in("when", lambda rows: watchers.clean_when(rows, kind)))
        told = [*([words.when({**row, "when": when})] if when else []), *(words.step(step) for step in filled_in("do", watchers.clean_steps))]
        told = [text[:1].upper() + text[1:] for text in told]
        return {"kind": words.kind(row), "every": words.every(row), "when": told[0] if when else "", "steps": told[bool(when):]}

    def users_source(self, given, identifier) -> tuple[dict, bool]:
        """(a source as the user gave it, whether it was in their own network before)."""
        old = (self.find(identifier) or {}).get("source") or {}
        source = watchers.clean_source({**(given or {}), "local": True}, old)
        return source, bool(old.get("local")) and watchers.address(old) == watchers.address(source)

    def view(self) -> dict:
        rows = [{**watchers.public(row), "said": self.steps.words.all(row), "state": self.shown(row)} for row in self.rows]
        return {"enabled": self.enabled(), "watchers": rows, "gap": self.last_gap(), "damaged": self.damaged,
                "unseen": bool(self.damaged) + sum(row["state"]["unseen"] > 0 or bool(row["state"]["trouble"]) for row in rows)}

    def last_gap(self) -> dict | None:
        """The last time nobody looked, while it is still news."""
        gaps = [line for row in self.rows for line in self.state(row["id"])["journal"] if line["kind"] == "gap" and line["until"] > time.time() - 86400]
        last = max(gaps, key=lambda line: line["until"], default=None)
        return last and {key: last[key] for key in ("at", "until", "why")}

    def shown(self, row) -> dict:
        state = self.state(row["id"])
        last = state["journal"][-1] if state["journal"] else {}
        return {**{key: state[key] for key in ("last", "at", "next", "trouble", "unseen", "woken", "chat", "started", "down")}, "looking": row["id"] in self.busy,
                "why": self.steps.words.trouble(state["trouble"]["code"], state["trouble"]["detail"]) if state["trouble"] else "",
                "holds": watchers.holds_now(row, state), "today": watchers.today(state, datetime.now()), "line": {key: last.get(key) for key in ("kind", "at", "why")},
                "lines": len(state["journal"]), "stamp": f"{len(state['journal'])}:{last.get('until') or last.get('at') or 0}:{len(last.get('did') or [])}"}

    def options(self) -> dict:
        """What the form offers: the channels, the schemes, the actions shown once, the MCP servers, the models, the user's own sources."""
        language = self.values.get("language", "en")
        kinds, errors = watch_sources.own_kinds(self.bridge.settings.directory / "watch_sources")
        return {"channels": [*([{"id": "telegram", "name": "Telegram"}] if self.bridge.settings.notifications_ready() else []),
                             *({"id": row["id"], "name": row["name"]} for row in self.bridge.channels.rows() if row.get("enabled"))],
                "schemes": [{"id": row["id"], "name": row["name"]} for row in self.bridge.schemes.rows()],
                "actions": [{"id": row["id"], "name": row["name"]} for row in self.bridge.shown.rows] if self.bridge.shown.enabled() else [], "servers": sorted(self.servers()),
                "models": [{"id": row["id"], "name": row.get("name") or row.get("model")} for row in self.values.get("external_agents") or []],
                "own": [{**schema(cls_as(cls, kind), language), "kind": kind} for kind, cls in kinds.items()], "errors": errors, "folder": str(self.bridge.settings.directory / "watch_sources"),
                "fastest": watch_sources.FASTEST, "render": bool(self.values.get("web_render"))}

    def tried(self, source, reading, trouble, kept) -> dict:
        """What a source gives right now, before there is a watcher: shown, and kept for the watcher to start from."""
        if trouble is not None:
            return {"trouble": {"code": trouble.code, "detail": trouble.detail, "text": self.steps.words.trouble(trouble.code, trouble.detail)}}
        source = self.with_found(source, reading)
        now = time.time()
        self.tries = {key: one for key, one in list(self.tries.items())[-TRIES:] if now - one["at"] < TRY_LASTS}
        token = secrets.token_hex(8)
        self.tries[token] = {"at": now, "source": source, "reading": reading, "kept": kept}
        return {"trial": token, "source": watchers.public(source), "title": reading.title, "number": reading.number, "up": reading.up,
                "text": reading.text[:3000], "items": None if reading.items is None else [{"title": item["title"], "link": item.get("link") or "", "text": item.get("text") or ""} for item in reading.items[:8]],
                "count": len(reading.items or []), "choices": reading.choices}

    @staticmethod
    def with_found(source, reading) -> dict:
        """The source with what the look found out: the feed of a site, the only value of an answer, that Chrome is needed."""
        found = dict(reading.found)
        address = found.pop("address", "")
        return watchers.clean_source({**source, **({"address": address} if address else {}), **found}, None if address else source)

    def save(self, given, trial="", made=None) -> dict:
        """A new watcher or a changed one. Set up on a trial, it starts from what the trial saw."""
        old, seen = self.find(given.get("id")), self.tries.get(trial)
        if old is None and len(self.rows) >= watchers.LIMIT:
            raise ValueError(f"At most {watchers.LIMIT} watchers")
        source = seen["source"] if seen else given.get("source") or {}
        base = {**(old or {}), "source": source} if source.get("protected_address") else old
        row = watchers.clean({**given, "source": source, "made": old["made"] if old else made or {}, "created": old["created"] if old else 0}, base)
        watchers.bind(row, self.values, old)
        if old and not made and old["source"] != row["source"]:
            row["made"] = {**row["made"], "by": "user"}  # what it looks at is the user's own choice from here on
        if old is None:
            self.rows.append(row)
            self.states[row["id"]] = watchers.fresh()
        else:
            self.rows[self.rows.index(old)] = row
            state = self.state(row["id"])
            if old["source"] != row["source"] or old["when"] != row["when"]:
                # Another thing to compare with, or another question about it: it starts anew, its journal stays.
                watchers.write(state, "edited", time.time())
                state.update(started=False, marks=[], seen=[], text="", kept={}, failed=0, trouble=None, later=[], next=0.0, slow=1)
            else:
                state["next"] = min(state["next"], time.time() + row["every"] * 60)
        self.keep()
        if seen and not self.state(row["id"])["started"]:
            self.tries.pop(trial, None)
            self.looked(row, seen["reading"], None, seen["kept"])
        self.changed(row["id"])
        self.go_on()
        return row

    def pause(self, identifier, on):
        row = self.find(identifier)
        if row is None or row["paused"] == on:
            return
        row["paused"], state = on, self.state(identifier)
        watchers.write(state, "paused" if on else "resumed", time.time())
        state["held"], state["later"] = [], []
        if not on:
            state["next"] = 0.0
        self.keep()
        self.changed(identifier)
        if self.enabled():
            self.go_on()

    def remove(self, identifier):
        self.rows = [row for row in self.rows if row["id"] != identifier]
        self.states.pop(identifier, None)
        self.steps.forget(identifier)
        if watchers.IDENTIFIER.fullmatch(identifier):
            (self.folder / f"{identifier}.json").unlink(missing_ok=True)
        self.keep()
        self.bridge.notify("watchers", self.view())

    def seen(self, identifier):
        """The user has looked at a watcher: its mark goes, and "if I have not seen it" need not be sent."""
        if self.find(identifier) is None:
            return
        state = self.state(identifier)
        if state["unseen"] or state["later"]:
            state["unseen"], state["later"], state["held"] = 0, [], []
            self.changed(identifier)

    def failed_step(self, identifier, error):
        if self.find(identifier) is not None:
            watchers.write(self.state(identifier), "stepFailed", time.time(), text=error[:300])
            self.changed(identifier)

    def arrive(self, rows) -> int:
        """The watchers of a settings file: paused, for the user to look at."""
        taken = watchers.arrived(rows)[:max(0, watchers.LIMIT - len(self.rows))]
        if taken:
            self.rows += taken
            self.keep()
            self.bridge.notify("watchers", self.view())
        return len(taken)

    def close(self):
        self.closing.set()
        if self.enabled():
            self.note(time.time())
        for identifier in list(self.states):
            if self.find(identifier) is not None:
                self.write(self.folder / f"{identifier}.json", self.states[identifier])
        until = time.monotonic() + 3
        for thread in list(self.jobs):  # each ends as it hears of it; what does not in time is ended with the app
            thread.join(max(0, until - time.monotonic()))

    # What the agent asks (engine/watch_tools.py) -------------------------------------------------------------------
    def agent(self, session, event):
        payload, process = event.get("payload") or {}, self.bridge.processes.get(session["id"])

        def answer(value, error=None):
            if process is not None and self.bridge.processes.get(session["id"]) is process:
                process.write({"type": "answer", "id": payload.get("id"), "value": value if error is None else {"error": str(error)}})
        try:
            refusal = self.refusal(session)
            if refusal:
                raise ValueError(refusal)
            if payload.get("action") == "try":
                old = self.find(payload.get("watcher"))
                source = watchers.clean_source({**(payload.get("source") or {}), "local": bool(payload.get("local"))}, (old or {}).get("source"))
                made = {"by": "agent", "project": session.get("project") or ""}

                def look():
                    found = self.placed(source)
                    return found, *self.read(found, {}, made)
                self.aside(look, lambda value, error: answer(self.told(*value) if error is None else None, error))
                return
            answer(self.agents_word(session, payload))
        except Exception as exc:
            answer(None, exc)

    def refusal(self, session) -> str:
        if not session.get("watch_tools") or not self.enabled():
            return "Watchers are switched off in Settings -> Schedule."
        if self.bridge.lock_desk.closed(session):
            return "The user closed this project: nothing here may reach the network or send anything, a watcher neither. They can set one up on the Watchers page."
        if self.bridge.program_hub.program_of(session) is not None:
            return "This chat is held to a security program, and a watcher would not be. The user can set one up on the Watchers page."
        return ""

    def told(self, source, reading, trouble, kept) -> dict:
        """A trial for the agent: what was read is another's text."""
        seen = self.tried(source, reading, trouble, kept)
        if "trouble" in seen:
            return {"failed": seen["trouble"]["code"], "detail": seen["trouble"]["detail"], "words": seen["trouble"]["text"]}
        lines = [f"title: {seen['title']}"] if seen["title"] else []
        if seen["up"] is not None:
            lines.append("answers now" if seen["up"] else "does not answer now")
        if seen["number"] is not None:
            lines.append(f"number read: {seen['number']:g}")
        lines += [f"{seen['count']} entries, the newest:"] + [f"- {item['title']} {item['link']}".rstrip() for item in seen["items"]] if seen["items"] is not None else [seen["text"]]
        if seen["choices"] and not seen["source"].get("path"):
            lines += ["values to choose from (path = value):", *(f"{one['path']} = {one['value']}" for one in seen["choices"])]
        return {"trial": seen["trial"], "seen": framed_text("watch", "\n".join(lines)), "summary": watchers.summary(reading) or (lines[0] if lines else "")}

    def agents_word(self, session, payload) -> dict:
        action, one = payload.get("action"), str(payload.get("watcher") or "")
        if action == "list":
            return {"watchers": [{"id": row["id"], "name": row["name"], "paused": row["paused"], "said": row["said"], "last": row["state"]["last"], "trouble": row["state"]["why"]}
                                 for row in self.view()["watchers"]]}
        note = ""
        if "do" in (payload.get("given") or {}):
            steps = [self.by_name(step) for step in payload["given"]["do"]]
            heard = [step for step in steps if step["do"] != "channel" or step["to"] or self.steps.any_channel()]
            if len(heard) < len(steps):
                note = "No channel takes watchers' messages yet, so they are told in the app only. The user can choose \"Watchers\" for a channel in Settings -> Notifications."
            payload["given"]["do"] = heard or [{"do": "app"}]
        if action in {"card", "add"} and payload.get("trial") not in self.tries:
            raise ValueError("Nothing was read for this watcher: try the source first.")
        if action == "card":
            tried = self.tries[payload["trial"]]
            return {"card": self.steps.words.card(watchers.clean({**(payload.get("given") or {}), "id": "", "source": tried["source"]}, {"source": tried["source"]}), watchers.summary(tried["reading"]))}
        if action == "add":
            row = self.save({**(payload.get("given") or {}), "id": ""}, payload["trial"], {"by": "agent", "chat": session["id"], "project": session.get("project") or ""})
            self.card(session, row)
            return {"id": row["id"], "name": row["name"], "note": note, "saw": self.state(row["id"])["last"], "holds": watchers.holds_now(row, self.state(row["id"]))}
        row = self.find(one)
        if row is None and not (action == "ask" and payload.get("name")):
            raise ValueError("There is no such watcher; action list names them.")
        if action == "ask":  # what the card says before a change, a removal, a command, an address of the user's own network
            words, what = self.steps.words, str(payload.get("what"))
            title = self.steps.text("watchAsk_" + what, name=payload.get("name") or row["name"])
            if what == "change":
                source = (self.tries.get(payload.get("trial")) or row)["source"]
                facts = words.changes(row, watchers.clean({**row, **{key: value for key, value in (payload.get("given") or {}).items() if key != "source"}, "source": source}, {**row, "source": source}))
            else:
                facts = words.facts(row) if what == "resume" else [["$", str(payload["name"])], [self.steps.text("watchCwd"), str(payload.get("cwd") or "")]] if what == "command" else \
                    [[self.steps.text("watchArgs"), json.dumps(payload["args"], ensure_ascii=False)]] if payload.get("args") else []
            return {"card": {"title": title, "rows": [fact for fact in facts if fact[1]]}}
        if action == "change":
            given = payload.get("given") or {}
            if "source" in given and payload.get("trial") not in self.tries:
                raise ValueError("Nothing was read from the new source: try it first.")
            row = self.save({**row, **{key: value for key, value in given.items() if key != "source"}, "id": one}, str(payload.get("trial") or ""), row["made"])
            self.card(session, row)
        elif action in {"pause", "resume"}:
            self.pause(one, action == "pause")
        elif action == "remove":
            self.remove(one)
        else:
            raise ValueError("Unknown action")
        return {"id": one, "name": row["name"], "note": note}

    def by_name(self, step) -> dict:
        """A model names a channel as the user does."""
        if step["do"] != "channel" or step["to"] in {"", "telegram"}:
            return step
        rows = [row for row in self.bridge.channels.rows() if row.get("enabled")]
        found = next((row for row in rows if step["to"].casefold() in {row["id"], row["name"].casefold()}), None)
        if found is None:
            raise ValueError(f"There is no channel {step['to']!r}. Channels: " + (", ".join(row["name"] for row in rows) or "none; tell in the app"))
        return {**step, "to": found["id"]}

    def card(self, session, row):
        """The watcher under the answer being written: the page draws it from its state as it is then."""
        answer = next((message for message in reversed(session.get("messages") or []) if message.get("role") == "assistant"), None)
        if answer is not None and row["id"] not in (known := answer.setdefault("watchers", [])):
            known.append(row["id"])
            self.bridge.mark(session)


def cls_as(cls, kind):
    """A source has the form of a notification channel (services/channels, schema)."""
    return type(cls.__name__, (cls,), {"interactive": False, "kind": kind})


def places(address) -> set[str]:
    """How an address may stand in the list of local addresses the user allowed: its name, and with its port."""
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(address if "://" in address else "//" + address)
        host, port = (parts.hostname or "").casefold(), parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return set()
    return {host, f"{host}:{port}"} - {""}


def online() -> bool:
    """Whether this computer has a network at all: right after it wakes it has none, and no site is to blame."""
    import psutil
    try:
        up = {name for name, told in psutil.net_if_stats().items() if told.isup}
        return any(name in up and not row.address.startswith(("127.", "169.254.", "::1", "fe80")) and row.family.name in {"AF_INET", "AF_INET6"}
                   for name, rows in psutil.net_if_addrs().items() for row in rows)
    except OSError:
        return True
