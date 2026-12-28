"""Requests that can be switched off, reworded and taken out one by one (Settings -> Agent -> File changes).

What each request of the user's changed is known line by line (services/layer_book.py), from what the engines tell of
every file they write (engine/layer_events.py). A card under the answer shows it, with an eye that takes the request's
lines out of the project's files and puts them back, whatever was asked for since. Rewording a request, and taking one
out that others stand on, is a turn of the agent: a message like any other at the end of the chat, with which it gets
the places of the lines.

The book is asked and written in one thread, in the order things happened; what it says is shown on the main one.
"""
from __future__ import annotations

from pathlib import Path
import queue
import threading

from PySide6.QtCore import QObject, Signal

from .engine.layer_events import unpacked
from .services.changes import ChangeTracker
from .services.layer_book import Busy, Half, Damaged, Held, LayerBook, Quarrel
from .services.store import apply_event
from .services.wrong import said

REWORK = ("reword", "takeout")
LONGEST = 300  # letters of a request where another names it

END = ("If the new words leave another request without a point, or make it give something its user did not ask for, do not touch that request: name it in your answer and say why. "
       "Answer the user in the language of the request, in one or two sentences: what is different now, and what the user should know.]")


def words(brief, kind) -> str:
    """What the agent is told with such a message. It is tried with a live model: whose each line is keeps the rest whole,
    and the lines where two requests meet have to be named, or nothing in a dense program could be reworked."""
    listed = lambda rows: "\n".join(f"- {row}" for row in rows)  # noqa: E731
    mine = listed(f"{path}: {lines}" for path, lines in brief["mine"]) or "- none is left: later requests rewrote them all"
    hidden = "\nSome of its lines are in files that are closed to you: leave those, the user is told of them.\n" if brief["closed"] else ""
    theirs = f"\nLines of other requests, not to be changed:\n{listed(f'“{title}”: {lines}' for title, lines in brief['others'])}\n" if brief["others"] else ""
    met = (f"\nLater requests rewrote some of its lines, there the two meet. Such a line may be changed, as long as what the later request does in it goes on working:\n"
           f"{listed(f'{lines} (“{title}”)' for lines, title in brief['met'])}\n") if brief["met"] else ""
    names = ", ".join(f"`{name}`" for name in brief["names"])
    if kind == "takeout":
        relied = f"\nOther requests use these names of it: {names}. What they need of them has to stay.\n" if names else ""
        return (f"[The user takes back one of their earlier requests: what it made is to go, and everything asked for before and after it stays and goes on working.\n\nThe request that goes: {brief['request']}\n"
                f"Its lines:\n{mine}\n{hidden}{theirs}{met}{relied}\nTake out what only this request needed: its lines, its files, its words in help texts and notes. Keep of it only what the others cannot do "
                "without. No reformatting. Answer the user in the language of the request, in one or two sentences: what is gone, and what had to stay and why.]")
    relied = f"\nOther requests use these names of it, so they must go on working: {names}.\n" if names else ""
    return (f"[The user has changed the words of one of their earlier requests. What it made is in this folder already, together with what was asked for later. Bring its part in line with the new words; everything "
            f"else stays as it is.\n\nThe request was: {brief['request']}\nHow it reads now is below.\n\nIts lines:\n{mine}\n{hidden}{theirs}{met}{relied}\n"
            f"Change the lines of this request, and add lines of its own where you need them, as few as you can; no reformatting. {END}")


def titled(text) -> str:
    return " ".join(str(text or "").split())[:LONGEST]


class LayerDesk(QObject):
    over = Signal(object)

    def __init__(self, bridge):
        super().__init__(bridge)
        self.bridge = bridge
        self.line, self.thread = queue.SimpleQueue(), None
        self.agents = {}  # (chat, subagent) -> the request it was started for: it may work on into the next one
        self.left = {}  # a rework -> the files its own checks left behind (known in the book's thread)
        self.counts = {}  # chat -> how often its changed files were counted anew: only the last count is shown
        self.over.connect(lambda done: done())

    @property
    def values(self):
        return self.bridge.settings.values

    def on(self) -> bool:
        return bool(self.values.get("layers", True))

    # The thread with the book ------------------------------------------------------------------------------------------------
    def put(self, work, then=None):
        """work(book) in its turn; then(its value, its error) on the main thread."""
        if self.thread is None:
            self.thread = threading.Thread(target=self.work, daemon=True, name="layers")
            self.thread.start()
        self.line.put((work, then))

    def work(self):
        book = LayerBook(self.bridge.settings.directory)
        while (task := self.line.get()) is not None:
            self.do(book, *task)
        book.close()

    def do(self, book, work, then):
        value = error = None
        while True:
            try:
                value = work(book)
            except Damaged as exc:
                print(f"Layers: what was kept of {exc} was damaged and is let go")
                continue
            except Exception as exc:
                error = exc
                if then is None:
                    print(f"Layers: {type(exc).__name__}: {exc}")
            break
        if then is not None:
            self.over.emit(lambda: then(value, error))

    def close(self):
        if self.thread is not None:
            self.line.put(None)
            self.thread.join(5)

    # What the engines tell ---------------------------------------------------------------------------------------------------
    def request(self, session):
        """What a chat works at: the last message of the user's. What the app adds by itself (the check failed, a goal goes
        on) is the same request, and so is a word in the middle of the turn; the block of a scheme works for its scheme's."""
        met = set()
        while (session.get("scheme_block") or session.get("scheme_helper")) and session.get("parent_id") in self.bridge.sessions and session["id"] not in met:
            met.add(session["id"])
            session = self.bridge.sessions[session["parent_id"]]
        rows = [row for row in session["messages"] if row.get("role") == "user"]
        row = next((row for row in reversed(rows) if not row.get("automatic") or row.get("chat")), rows[-1] if rows else None)
        if row is None:
            return None
        layer = row.get("layer") or {}
        return {"id": row["id"], "chat": session["id"], "root": str(Path(session["project"]).resolve()) if session.get("project") else "", "title": titled(row.get("text")),
                "of": layer.get("of") or "", "kind": layer.get("kind") or ""}

    def agent_began(self, session, payload):
        if payload.get("status") == "running":
            self.agents[(session["id"], str(payload.get("id") or ""))] = self.request(session)

    def heard(self, session, payload):
        if not self.on():
            return
        info = self.agents.get((session["id"], str(payload.get("agent") or ""))) or self.request(session)
        if info is not None:
            self.put(lambda book: self.take(book, info, payload))

    def take(self, book, info, payload):
        if payload.get("look"):
            return book.look(payload["look"])
        if payload.get("skipped"):
            return book.skipped(info, payload["skipped"], int(payload.get("count") or 0))
        path, before, after = payload["path"], unpacked(payload.get("before")), unpacked(payload.get("after"))
        command, old = payload.get("command"), payload.get("old")
        if info["kind"] in REWORK:
            left = self.left.setdefault(info["id"], set())
            if command and before is None and not old or path in left and (command or after is None):
                (left.discard if after is None else left.add)(path)
                return None  # what the agent's own check left behind, or put away again, is no part of the request
            if path in left:
                left.discard(path)
                before = None  # the agent writes in it itself: its work, and all of it
        if command and before is not None and after is not None and b"\0" in before[:8192] + after[:8192]:
            return book.look([path])  # a database the program writes in as it runs
        if old:
            return book.renamed(info, old, path, after)
        return book.wrote(info, path, before, after, command=bool(command))

    def turn_ended(self, session):
        if not self.on() or self.thread is None:
            return
        info = self.request(session)

        def work(book):
            way = self.values.get("layers_touched", "ask")
            if info and info["kind"] in REWORK and way in ("keep", "give_back") and book.touched(info["id"]):
                book.settle(info["id"]) if way == "keep" else book.give_back(info["id"])
            if info:
                book.look_at(info["chat"])  # a program beside the engine (an MCP server's, a build) may have written too
            book.tidy()
            return book.news()
        self.put(work, self.show)

    def opened(self, session):
        """The chat is on the screen (again): an editor or git may have been at its files."""
        if self.on() and session is not None and session.get("layers"):
            chat = session["id"]
            self.put(lambda book: (book.look_at(chat), book.news())[1], self.show)

    # What the page sees ------------------------------------------------------------------------------------------------------
    def show(self, news, error=None, pressed=False):
        for session, rows in [(session, rows) for chat, rows in (news or {}).items() for session in self.with_cards(chat, rows)]:
            old, there = session.get("layers") or {}, {row["id"] for row in session["messages"]}
            new = {name: row for name, row in {**old, **rows}.items() if row is not None and name in there}
            if new == old:
                continue
            back = self.switched(session, old, new) if pressed else set()
            session["layers"] = new
            self.bridge.mark(session, True, full=self.not_reverted(session, back))

    def with_cards(self, chat, rows) -> list:
        """The chat, and the copies made of it ("New chat from here"): they show the same requests."""
        own = self.bridge.sessions.get(chat)
        return [*([own] if own else []), *(session for session in self.bridge.sessions.values() if session.get("forked_from") and session is not own and any(row["id"] in rows for row in session["messages"]))]

    def not_reverted(self, session, back) -> bool:
        """Requests whose turn had been put back and that are there again: their answers do not say otherwise."""
        found, request = False, ""
        for row in session["messages"] if back else ():
            if row.get("role") == "user" and (not row.get("automatic") or row.get("chat")):
                request = row["id"]
            elif row.get("reverted") and request in back:
                del row["reverted"]
                found = True
        return found

    @staticmethod
    def switched(session, old, new):
        """For the agent's next message: what is off now and was not when it was last told, and the other way round."""
        there = lambda row: row["state"] in ("on", "covered")  # noqa: E731
        back = set()
        for name, row in new.items():
            if name in old and there(row) != there(old[name]):
                switches = session.setdefault("layer_switches", {})
                if name in switches:
                    del switches[name]
                else:
                    switches[name] = there(old[name])
                back |= {name} if there(row) else set()
        return back

    def note(self, session) -> str:
        switches, layers = session.pop("layer_switches", None) or {}, session.get("layers") or {}
        titles = {True: [], False: []}
        for name, was in switches.items():
            if name in layers:
                titles[not was].append(f"“{layers[name]['title'][:120]}”")
        told = []
        if titles[False]:
            told.append(f"The user switched off some of their earlier requests: {', '.join(titles[False][:20])}. What they made is gone from the files, everything else stays. Do not bring it back unless the user asks for it.")
        if titles[True]:
            told.append(f"These requests are switched on again, and what they made is back in the files: {', '.join(titles[True][:20])}.")
        return f"[{' '.join(told)} Read the files anew before you rely on them.]" if told else ""

    # What the page asks ------------------------------------------------------------------------------------------------------
    def recount(self, session):
        """The engine counts the changed files when its turn ends; this change was no turn."""
        if session["status"] != "idle" or not session.get("changes"):
            return
        from .bridge import Task  # which imports this module
        sid = session["id"]
        turn = self.counts[sid] = self.counts.get(sid, 0) + 1
        task = Task(lambda: ChangeTracker(session["project"], self.bridge.settings.directory / "runtime" / sid).summary(True))

        def counted(changes, error):
            self.bridge.tasks.discard(task)
            if error is None and self.counts.get(sid) == turn and session["status"] == "idle" and sid in self.bridge.sessions:
                apply_event(session, {"type": "file_changes", "payload": changes})
                self.bridge.mark(session, True, full=False)
        task.signals.done.connect(counted)
        self.bridge.tasks.add(task)
        self.bridge.pool.start(task)

    def answer(self, identifier, session, work, then=None):
        """work(book) for the page: its value, or what stands in the way of it."""
        def job(book):
            try:
                value = work(book)
            except Held as exc:
                value = {"held": exc.rows, "below": exc.below}
            except Quarrel as exc:
                value = {"quarrel": exc.rows}
            except Busy as exc:
                value = {"busy": Path(str(exc.filename or "")).name}
            except KeyError:
                value = {"gone": True}
            except OSError as exc:
                value = {"failed": f"{Path(str(exc.filename or '')).name}: {exc.strerror or exc}",
                         **({"half": ", ".join(Path(path).name for path in exc.files)} if isinstance(exc, Half) else {})}
            return value, book.news()

        def done(result, error):
            value, news = result or (None, None)
            self.show(news, pressed=True)
            if value and "done" in value:
                self.recount(session)
            if error is None and then is not None and not {"held", "quarrel", "busy", "gone", "failed"} & set(value):
                try:
                    value = then(value)
                except Exception as exc:
                    error = exc
            if error is None:
                self.bridge.reply(identifier, value)
            else:
                self.bridge.reply(identifier, error=said(error))
        self.put(job, done)

    @staticmethod
    def head(session, request) -> str:
        """The request itself, also where one of its rewordings was pressed."""
        row = next((row for row in session["messages"] if row["id"] == request), {})
        return (row.get("layer") or {}).get("of") or request

    def call(self, identifier, method, args):
        session = self.bridge.session(args["id"])
        layer = str(args.get("request") or "")
        request = self.head(session, layer)
        together = bool(args.get("together")) or self.values.get("layers_held") == "together"
        if method == "layer_switch":
            on = bool(args.get("on"))
            self.answer(identifier, session, lambda book: {"done": book.switch(request, on, together)})
        elif method == "layer_variant":
            number = int(args.get("number") or 1)
            self.answer(identifier, session, lambda book: {"done": book.variant(request, number, together)})
        elif method == "layer_standing":
            self.answer(identifier, session, lambda book: {"rows": book.standing(request)})
        elif method == "layer_undo":
            self.answer(identifier, session, lambda book: {"done": book.undo()})
        elif method == "layer_touched":
            self.answer(identifier, session, lambda book: {"rows": book.touched(layer)})
        elif method == "layer_settle":
            work = (lambda book: book.give_back(layer)) if args.get("give_back") else (lambda book: book.settle(layer))
            self.answer(identifier, session, lambda book: (work(book), {"done": True})[1])
        elif method == "layer_agent":
            self.rework(identifier, session, request, args)

    def rework(self, identifier, session, request, args):
        """The user's new words for a request, or that it is to go: a message at the end of the chat, and a turn."""
        self.bridge.require_idle(session)
        kind = "takeout" if args.get("kind") == "takeout" else "reword"
        text = str(args.get("text") or "").strip()
        if kind == "takeout":
            title = ((session.get("layers") or {}).get(request) or {}).get("title") or ""
            text = self.bridge.settings.text("layerTakeOutSays").replace("{request}", title)
        if not text:
            raise ValueError("Enter the new words of the request")
        closed = self.closed(session)

        def work(book):
            if not book.about(request):
                raise KeyError(request)
            book.look_at(session["id"], quick=False)
            if book.about(request)["state"] in ("off", "out"):
                book.switch(request, True, bool(args.get("together")))
            return {"brief": book.brief(request, closed)}

        def then(value):
            self.bridge.require_idle(session)
            sent = {key: args[key] for key in ("model", "permission_mode", "undo") if key in args}
            return {"session": self.bridge.send_message({**sent, "id": session["id"], "text": text, "layer": {"kind": kind, "of": request}, "layer_words": words(value["brief"], kind)})}
        self.answer(identifier, session, work, then)

    def closed(self, session):
        """Whether a file is closed to the chat's model (Settings -> Locks): its lines are not even named to it."""
        desk = self.bridge.lock_desk
        if not desk.enabled() or desk.own(session.get("options") or {}):
            return lambda path: False
        locks = desk.chat(desk.home(session) or session["project"])
        return lambda path: locks.of(path, own_chat=session["id"]) is not None

    # Words and chats that go -------------------------------------------------------------------------------------------------
    def kept(self) -> bool:
        return self.thread is not None or (Path(self.bridge.settings.directory) / "layers.sqlite3").exists()

    def said(self, words):
        """{message: its words now}: what the user deleted from a chat is not kept here either."""
        if words and self.kept():
            self.put(lambda book: (book.name({name: titled(text) for name, text in words.items()}), book.news())[1], self.show)

    def forget(self, chats):
        """Chats deleted for good: their work stays in the files, nothing of their words stays with the app."""
        chats = list(chats)
        self.agents = {key: value for key, value in self.agents.items() if key[0] not in chats}
        if chats and self.kept():
            self.put(lambda book: ([book.forget(chat) for chat in chats], book.news())[1], self.show)
