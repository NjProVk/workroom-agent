"""The memory's page and the line under an answer: the app's side of the agent's notes.

The notes are the notebooks' (services/notebook.py), written by each chat's engine as well. Here is what the user does
with them, what ends by itself, and what goes to a model or a file when the user asks for it.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import uuid

from PySide6.QtWidgets import QFileDialog

from .engine.memory_use import TEMPORARY
from .services import external_models, memory_file, memory_tidy, strong_model
from .services.notebook import TASK, Notebook, checked_term, keep_private, project_mark, project_notebook, projects
from .services.wrong import Wrong

QUIET = 14  # days after which the task of a silent chat is over
UNUSED = 90
DOUBTED = 182  # days after which what always holds is asked about
SHOWN = ("scope", "title", "body", "updated", "until", "author", "project", "used")
WRITTEN = 800  # tokens of a usual answer to the request to tidy up


def stamp(days=0):
    """The time as the notebooks keep it."""
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


class MemoryHub:
    def __init__(self, bridge):
        self.bridge = bridge
        self.tidying = None  # a request ready to go: the user is told its size first
        self.incoming = []   # the notes of a file, until the user says which to take

    @property
    def data(self):
        return self.bridge.settings.directory

    @property
    def values(self):
        return self.bridge.settings.values

    # Where the notes are ------------------------------------------------------------------------------------
    def home(self, session):
        """The project a chat's notes belong to: of a chat on a branch, the project itself."""
        return self.bridge.lock_desk.home(session) if session else str(self.values.get("default_project") or "")

    def books(self, session):
        """The shared notes, the open project's, and those of projects whose folder is gone ("other:…")."""
        home, books = self.home(session), {"global": Notebook(self.data)}
        if home:
            books["project"] = project_notebook(self.data, home)
        for _, book in projects(self.data, gone=True):
            if not home or book.path != books["project"].path:
                books["other:" + book.path.parent.name] = book
        return books

    def alive(self):
        """The chats whose tasks go on."""
        edge = (datetime.now(timezone.utc) - timedelta(days=QUIET)).isoformat()
        return {sid for sid, session in list(self.bridge.sessions.items()) if session.get("status") != "idle" or str(session.get("updated") or "") >= edge}

    def settle(self, books=None):
        """Ended terms and old rows of the past. Without books: all there are, away from the window's thread."""
        days, data = int(self.values.get("trash_days", 30)), self.data
        if books is not None:
            alive = self.alive()
            return [book.settle(alive, days) for book in books]
        # The thread asks by itself who is there: it may start late, and a chat begun meanwhile would lose its task's notes.
        return self.bridge.run_task(lambda: [book.settle(self.alive(), days) for book in (Notebook(data), *(book for _, book in projects(data))) if book.path.exists()],
                                    lambda _value, error: print("Memory: " + str(error)) if error else None)

    # What the page sees -------------------------------------------------------------------------------------
    def view(self, session, books):
        self.settle(books.values())
        trashed = {row["id"]: row for row in self.bridge.store.trashed()}

        def chat(sid):
            row = self.bridge.sessions.get(sid) or trashed.get(sid)
            return {"id": sid if sid in self.bridge.sessions else "", "title": str(row.get("title") or "")} if row else None

        def shown(scope, note):
            return {**{key: {**note, "scope": scope}[key] for key in SHOWN}, "chat": chat(note["chat"]) if note["chat"] else None,
                    "not_here": list(json.loads(note["not_here"] or "{}").values())}
        notes, past, rivals, others = [], [], [], []
        gone = {book.path: name for name, book in projects(self.data, gone=True)}
        for scope, book in books.items():
            since = book.since().isoformat()
            rows = book.all()
            for note in rows:
                notes.append({**shown(scope, note), "unused": max(note["used_at"], note["updated"], since) < stamp(UNUSED),
                              "doubted": not note["until"] and max(note["updated"], note["checked"]) < stamp(DOUBTED)})
            left = book.past()
            past += [{**shown(scope, note), "id": note["id"], "reason": note["reason"], "gone": note["gone"]} for note in left]
            if scope.startswith("other:") and (rows or left):
                others.append({"scope": scope, "name": gone[book.path], "count": len(rows)})
            for note in rows:
                other = json.loads(note["rival"] or "{}")
                older = books[other["scope"]].get(other["title"]) if other.get("scope") in books else None
                if older and older["updated"] <= note["updated"]:  # a change of the older one since has settled it
                    rivals.append({"kind": "similar", "notes": [{"scope": other["scope"], "title": older["title"]}, {"scope": scope, "title": note["title"]}]})
        return {"notes": sorted(notes, key=lambda note: note["updated"], reverse=True), "past": sorted(past, key=lambda note: note["gone"], reverse=True),
                "rivals": rivals, "others": others, "project": self.name(session) if "project" in books else "", "days": int(self.values.get("trash_days", 30)),
                "chat": {"id": session["id"], "title": session.get("title") or ""} if session else None}

    def name(self, session):
        return TEMPORARY if (session or {}).get("temporary") else Path(self.home(session)).name

    # What the user does -------------------------------------------------------------------------------------
    def request(self, identifier, args):
        """The page's request: a look or a change at once; what waits for a dialog or a model answers later."""
        session = self.bridge.session(args["id"]) if args.get("id") else None
        books = self.books(session)
        action = str(args.get("action") or "view")
        if action in {"tidy_plan", "tidy"}:
            work = self.tidy_plan(session, books, args) if action == "tidy_plan" else self.tidy(args)
            self.bridge.background(identifier, work)
        elif action in {"save_file", "open_file"}:
            self.bridge.reply(identifier, self.save_file() if action == "save_file" else self.open_file(books))
        else:
            self.bridge.reply(identifier, self.act(action, session, books, args))

    def act(self, action, session, books, args):
        done = {}
        if action != "view":
            keep_private(self.data, books.values())
            work = {"save": self.save, "term": self.term, "retire": self.retire, "restore": self.restore, "forget": self.forget, "delete": self.delete,
                    "move": self.move, "adopt": self.adopt, "here": self.here, "confirm": self.confirm, "choose": self.choose, "take": self.take}.get(action)
            if work is None:
                raise ValueError("Unknown request")
            done = work(session, books, args) or {}
        return {**self.view(session, books), **done}

    @staticmethod
    def book(books, ref):
        if ref.get("scope") not in books:
            raise ValueError("Choose a project folder first")
        return books[ref["scope"]]

    def save(self, session, books, args):
        book, title, previous = self.book(books, args), str(args.get("title") or "").strip(), str(args.get("previous") or "")
        if not title:
            raise Wrong("A note needs a title", "wrongNoName", field="title")
        if title != previous and book.get(title) is not None and book.get(title)["title"] != previous:
            raise Wrong("The title is taken", "wrongNameTwice", field="title", name=title)
        book.save(title, args.get("body"), previous, origin={"author": "user", "project": self.name(session) if args["scope"] == "project" else ""})
        if previous:
            book.set(title, checked=stamp())
        if "until" in args:
            self.term(session, books, args)

    def term(self, session, books, args):
        book, until = self.book(books, args), checked_term(args.get("until"))
        fields = {"until": until, "checked": stamp()}
        if until == TASK:
            note = book.get(args["title"]) or {}
            if note.get("chat") not in self.alive():
                if session is None:
                    raise ValueError("Open the chat of the task first")
                fields["chat"] = session["id"]
        elif until and until < date.today().isoformat():
            raise Wrong("This day has passed", "memoryDayPassed", field="until")
        book.set(args["title"], **fields)

    def retire(self, session, books, args):
        self.book(books, args).retire(args["title"], "user")

    def restore(self, session, books, args):
        self.book(books, args).restore(int(args["past"]))

    def forget(self, session, books, args):
        self.book(books, args).forget(int(args["past"]))

    def delete(self, session, books, args):
        self.book(books, args).delete(args["title"])

    def move(self, session, books, args):
        """Between the shared notes and the open project's, or to either from a project whose folder is gone."""
        book = self.book(books, args)
        other = self.book(books, {"scope": args.get("to") or ("global" if args["scope"] == "project" else "project")})
        if other.get(args["title"]) is not None:
            raise Wrong("The title is taken", "wrongNameTwice", name=args["title"])
        if args["scope"] == "project" and not book.get(args["title"])["project"]:
            book.set(args["title"], project=self.name(session))
        elif args["scope"] == "global":
            book.set(args["title"], not_here="")
        book.move(args["title"], other)

    def adopt(self, session, books, args):
        """The notes of a project that was renamed, to the open one."""
        return {"left": self.book(books, {"scope": "project"}).adopt(self.book(books, args))}

    def here(self, session, books, args):
        """A shared note offered in the open project, or not. on without a project named: in all of them again."""
        book = self.book(books, args)
        note = book.get(args["title"])
        if note is None:
            return
        hidden = {} if args.get("everywhere") else json.loads(note["not_here"] or "{}")
        mark = project_mark(self.home(session)) if self.home(session) else ""
        if args.get("on"):
            hidden.pop(mark, None)
        elif mark:
            hidden[mark] = self.name(session)
        book.set(note["title"], not_here=json.dumps(hidden, ensure_ascii=False) if hidden else "")

    def confirm(self, session, books, args):
        self.book(books, args).set(args["title"], checked=stamp())

    def choose(self, session, books, args):
        """Of notes that argue or repeat each other: one kept (keep) and the others to the past, or all of them."""
        refs = [ref for ref in args.get("notes") or [] if ref.get("scope") in books]
        keep = args.get("keep")
        for ref in refs:
            if keep and (ref["scope"], ref["title"]) != (keep.get("scope"), keep.get("title")):
                books[ref["scope"]].retire(ref["title"], "user")
            else:
                books[ref["scope"]].set(ref["title"], rival="", checked=stamp())

    # The line under an answer -------------------------------------------------------------------------------
    def heard(self, session, rows):
        """The notes an answer drew on, from its engine: kept on the answer (an answer that goes on gathers them)."""
        answer = session["messages"][-1] if session["messages"] else {}
        if answer.get("role") != "assistant" or not rows:
            return
        known = {(row["scope"], row["title"]): row for row in [*(answer.get("memory") or []), *rows]}
        answer["memory"] = list(known.values())
        self.bridge.mark(session)

    # Tidying up ---------------------------------------------------------------------------------------------
    def model(self, session, args):
        """The chat's model as a request outside its engine names it, and its key."""
        options = self.bridge.chosen_options(session, {"model": args.get("model"), "connection": args.get("connection")})
        chosen, settings = options.get("model_profile"), self.bridge.settings
        # The key of the connection this address is of, as the chat's engine is given it (Bridge.make_process).
        key = external_models.keys(self.values["external_agents"]).get(chosen, "") if chosen \
            else settings.connection_key(options.get("connection")) or settings.environment_key(options.get("ollama_host"))
        profile = {"host": options.get("ollama_host"), "model": options.get("model"), "api_provider": options.get("api_provider"), "reasoning": "off",
                   **{name: options.get(name) for name in ("openrouter_order", "openrouter_sort", "openrouter_fallbacks")}}
        return profile, key

    def tidy_plan(self, session, books, args):
        profile, key = self.model(session, args)
        way, place = self.bridge.help.exit, session or {"id": "", "project": self.home(None)}
        if closed := way.closed(place, profile):
            raise ValueError(closed)
        own = self.bridge.lock_desk.own({"ollama_host": profile["host"], "model": profile["model"]})
        books = {scope: book for scope, book in books.items() if not scope.startswith("other:")}
        keep_private(self.data, books.values())
        # A note that retells closed files is not for a model of someone else's.
        notes = [{**note, "scope": scope} for scope, book in books.items() for note in book.all() if own or not note["private"]]
        notes.sort(key=lambda note: note["updated"], reverse=True)
        if len(notes) < 2:
            raise Wrong("Nothing to tidy yet", "memoryTidyFew")
        hide = strong_model.Hidden(str(self.values.get("secret_mask_words") or ""), self.bridge.help.secrets(), os.urandom(16),
                                   self.bridge.lock_desk.secret_desk.secrets(), None if own or not session else self.bridge.program_hub.hidden(session))
        text, given = memory_tidy.request([{**note, "title": hide(note["title"]), "body": hide(note["body"])} for note in notes],
                                          date.today().isoformat(), self.values.get("language") or "en")
        given = [{"scope": note["scope"], "title": note["title"]} for note in notes[:len(given)]]

        def work():
            ready = {"id": uuid.uuid4().hex, "text": way.clean(place, profile, text), "given": given, "profile": profile, "key": key, "hide": hide}
            size, price = strong_model.tokens(ready["text"]), strong_model.price(profile)
            self.tidying = ready
            return {"id": ready["id"], "own": strong_model.own(profile), "model": profile["model"], "tokens": size, "given": len(given), "all": len(notes),
                    "cost": strong_model.cost(price, size, WRITTEN)}
        return work

    def tidy(self, args):
        ready, self.tidying = self.tidying, None
        if ready is None or ready["id"] != args.get("plan"):
            raise ValueError("Ask again: the notes have changed")

        def work():
            try:
                got = self.bridge.help.exit.send(ready["profile"], ready["key"], ready["text"])
            except strong_model.NoAdvice as failed:
                raise (Wrong(str(failed), failed.key) if failed.key else ValueError(str(failed))) from failed
            cards = memory_tidy.found(got["text"], ready["given"])
            return {"cards": [{**card, "why": strong_model.shown_again(card["why"], ready["hide"].found)} for card in cards]}
        return work

    # A file -------------------------------------------------------------------------------------------------
    def pick(self, title, name=""):
        """A file chosen in the system's own dialog. name: what a new one is called."""
        parent, kinds = self.bridge.dialog_parent(), "Markdown (*.md)"
        if name:
            return QFileDialog.getSaveFileName(parent, title, str(Path.home() / name), kinds)[0]
        return QFileDialog.getOpenFileName(parent, title, str(Path.home()), kinds + ";;All files (*)")[0]

    def save_file(self):
        """All that is remembered but tasks, which mean nothing elsewhere."""
        words = self.bridge.settings.text
        keep_private(self.data, [Notebook(self.data), *(book for _, book in projects(self.data))])
        sections = [("global", words("memoryShared"), Notebook(self.data).all()), *(("project", name, book.all()) for name, book in projects(self.data))]
        sections = [(scope, name, [note for note in notes if note["until"] != TASK]) for scope, name, notes in sections]
        path = self.pick(words("memoryToFile"), f"{words('memoryPage')} {date.today().isoformat()}.md")
        if not path:
            return None
        Path(path).write_text(memory_file.write(words("memoryPage"), sections), encoding="utf-8")
        return {"path": path, "count": sum(len(notes) for *_, notes in sections)}

    def open_file(self, books):
        """What a file would add, for the user to choose from: nothing is written yet."""
        path = self.pick(self.bridge.settings.text("memoryFromFile"))
        if not path:
            return None
        if Path(path).stat().st_size > 20_000_000:
            raise Wrong("The file is too large", "memoryFileWrong")
        found = memory_file.read(Path(path).read_text(encoding="utf-8", errors="replace"))
        if not found:
            raise Wrong("No notes in this file", "memoryFileWrong")
        places, today = projects(self.data), date.today().isoformat()
        lost = {book.path for _, book in projects(self.data, gone=True)}
        self.incoming, rows, nowhere = [], [], {}
        for note in found:
            if note["scope"] == "project":
                here = [book for name, book in places if name == note["name"]]
                here = [book for book in here if book.path not in lost] or here
                if len(here) != 1:  # no such project on this computer, or two of one name
                    nowhere[note["name"]] = nowhere.get(note["name"], 0) + 1
                    continue
                book = here[0]
            else:
                book = books["global"]
            held = book.get(note["title"])
            state = "over" if note.get("until") and note["until"] < today else "new" if held is None \
                else "same" if held["body"].split() == note["body"].split() else "other"
            if any(row["title"].casefold() == note["title"].casefold() and where.path == book.path for row, where in self.incoming):
                state = "same"
            rows.append({"index": len(self.incoming), "title": note["title"], "body": note["body"], "project": note["name"], "state": state})
            self.incoming.append((note, book))
        return {"name": Path(path).name, "rows": rows, "nowhere": [{"name": name, "count": count} for name, count in nowhere.items()]}

    def take(self, session, books, args):
        """The chosen notes of the file. A note of the same title gives its place and waits in the past."""
        chosen = [self.incoming[int(index)] for index in dict.fromkeys(args.get("rows") or []) if 0 <= int(index) < len(self.incoming)]
        for note, book in chosen:
            if (held := book.get(note["title"])) is not None:
                book.retire(held["title"], "user")
            fresh = {key: note[key] for key in ("title", "body", "until", "project", "used", "private") if key in note}
            book.add({"author": "file", "created": stamp(), "updated": stamp(), **fresh, **({"updated": note["updated"]} if note.get("updated") else {})})
        self.incoming = []
        keep_private(self.data, [book for _, book in chosen])
        return {"taken": len(chosen)}
