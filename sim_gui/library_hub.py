"""The project library, as the app runs it (Settings -> Research; see services/library.py for
one library on disk).

Each project folder has its own library in the app's data folder (library/<name-and-mark>/), so
nothing is added to the project and a chat on a branch of it reads the same documents. Documents
are read one at a time on a thread of their own; the page follows the reading by events. A file that
was written since is read again: before a search, when the window opens and now and then. The agent searches through the app (library_search and the tools beside it ask here), so the key of an
embeddings address never reaches the engine; what a search returned is numbered through the turn
and kept on the answer, where the page shows the passages the answer cites. A document whose file was
closed since (Settings -> Locks) stays in the library and is given to no model the lock keeps out.
"""
from __future__ import annotations

from pathlib import Path
import queue
import threading
import time
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Signal

from .services import library

MODES = ("words", "meaning", "both")
RESULTS = 8
QUOTE = 220
BATCH = 16  # passages sent to the embeddings address at once
REFRESH_TICK = 600
FILES_TICK = 30
PATIENCE = 8  # seconds a search waits for files that are being read again; a book goes on being read without it


def origin(url: str) -> str:
    parts = urlsplit(str(url or "").strip())
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.netloc else ""
NAMED = 60  # documents a chat's list holds with their pages


class LibraryHub(QObject):
    # A document's reading moved on (heard on the reading thread, told to the page on the window's).
    moved = Signal(str)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.shelves: dict[str, library.Shelf] = {}
        self.jobs: queue.Queue = queue.Queue()
        self.thread = None
        self.starting = threading.Lock()  # held while the reading thread is started, or decides to end
        self.closing = threading.Event()
        self.errors: dict[str, str] = {}  # project folder -> why its vectors could not be made
        self.waiting: set[tuple[str, str]] = set()  # (project folder, document) to be read, or being read
        self.used: set[str] = set()  # project folders whose library somebody asked for since the start
        self.looking = False
        self.last_refresh = self.last_look = 0.0
        self.moved.connect(self.tell)

    @property
    def values(self):
        return self.bridge.settings.values

    def enabled(self) -> bool:
        return bool(self.values.get("project_library"))

    def mode(self) -> str:
        mode = self.values.get("library_mode")
        return mode if mode in MODES else "words"

    def embedder(self):
        """(address, model, key) of the embeddings the user named, or None when a search by meaning
        is not asked for or has no address. The key is that of the saved connection to the
        same server, else the key of a model in Other models at that address."""
        url, model = str(self.values.get("library_embed_url") or "").strip(), str(self.values.get("library_embed_model") or "").strip()
        if self.mode() == "words" or not url or not model:
            return None
        key = self.bridge.settings.key_for(url)
        if not key:
            from .services import external_models
            rows = [row for row in self.values.get("external_agents") or [] if origin(row.get("host")) == origin(url)]
            keys = external_models.keys(rows) if rows else {}
            key = next((keys[row["id"]] for row in rows if keys.get(row["id"])), "")
        return url, model, key

    def embed(self, embedder, texts: list[str], timeout=120) -> list[list[float]]:
        """The vectors, from the address the user named. The words of the documents go there: at OpenRouter by the rule for its companies."""
        url, model, key = embedder
        quiet = "openrouter.ai" in url.lower() and self.bridge.settings.zdr_for(url)
        return library.embed(url, model, key, texts, timeout=timeout, **({"provider": {"zdr": True}} if quiet else {}))

    @staticmethod
    def home(session=None, project="") -> str:
        """The project a library belongs to: a chat's own folder, or the project its branch was made
        from. A chat without a project has none."""
        if session is not None:
            if session.get("temporary"):
                return ""
            return str((session.get("worktree") or {}).get("project") or session.get("project") or "")
        return str(project or "")

    def shelf(self, folder: str) -> library.Shelf:
        if not folder or not Path(folder).is_dir():
            raise ValueError("Choose a project folder first: a library belongs to a project")
        key = library.folder_key(folder)
        if key not in self.shelves:
            self.shelves[key] = library.Shelf(self.bridge.settings.directory / "library" / key)
            self.used.add(str(Path(folder).resolve()))
        return self.shelves[key]

    def locked(self, folder: str) -> dict:
        """{document: the lock on its file} of those that are closed to any model at all."""
        desk = self.bridge.lock_desk
        if not desk.enabled() or not (locks := desk.chat(folder)).active():
            return {}
        found = {row["id"]: locks.of(Path(row["source"])) for row in self.shelf(folder).docs()
                 if row["kind"] != "url" and not str(row["source"]).startswith("upload:")}
        return {doc: lock for doc, lock in found.items() if lock is not None}

    def closed(self, folder: str, options, own=None) -> set[str]:
        """The documents whose files a lock closes to the model of these options. own: whether it is the user's own, by the word of
        the chat's engine: a subagent or the fallback model may be at work, and not the one chosen for the chat."""
        own = self.bridge.lock_desk.own(options) if own is None else own
        return {doc for doc, lock in self.locked(folder).items() if not (own and lock.who == "own")}

    def closed_to_vectors(self, folder: str, embedder) -> set[str]:
        """Those whose words do not go to the address that makes the vectors."""
        return self.closed(folder, {"ollama_host": embedder[0], "model": embedder[1]})

    # What the page sees and asks ---------------------------------------------------------------
    def view(self, folder: str) -> dict:
        if not folder or not Path(folder).is_dir():
            return {"enabled": self.enabled(), "folder": "", "docs": [], "stats": {"docs": 0, "pages": 0, "chunks": 0}, "mode": self.mode(),
                    "vectors": None, "error": ""}
        shelf = self.shelf(folder)
        # The documents before the count: they are read on another thread, and one that is ready here has all its passages counted there.
        docs, embedder = shelf.docs(), self.embedder()
        left = shelf.vectors_left(embedder[1], self.closed_to_vectors(folder, embedder)) if embedder else 0
        closed = self.closed(folder, self.values)
        return {"enabled": self.enabled(), "folder": str(Path(folder).resolve()), "stats": shelf.stats(),
                "docs": [{**row, "closed": True} if row["id"] in closed else row for row in docs],
                "mode": self.mode(), "vectors": {"model": embedder[1], "left": left} if embedder else None,
                "error": self.errors.get(str(Path(folder).resolve()), "")}

    def tell(self, folder: str):
        try:
            self.bridge.notify("library", self.view(folder))
        except Exception as exc:  # the folder went away meanwhile
            print("Library: " + str(exc))

    def action(self, args) -> dict:
        action = str(args.get("action") or "state")
        session = self.bridge.sessions.get(str(args.get("id") or ""))
        folder = str(args.get("folder") or "") or self.home(session, self.bridge.new_folder())
        if action == "state":
            if self.enabled() and folder and Path(folder).is_dir():
                self.bridge.run_task(lambda: self.renew(folder))
            return self.view(folder)
        if not self.enabled():
            raise ValueError("The project library is switched off in Settings -> Research")
        shelf = self.shelf(folder)
        folder = str(Path(folder).resolve())
        skipped = []
        if action == "add":
            # Files and folders picked in the system's dialog: a folder gives every file in it that can be read.
            for path in [str(row) for row in (args.get("paths") or [])][:200]:
                target = Path(path)
                files = [target] if target.is_file() else sorted(
                    file for file in target.rglob("*") if file.is_file() and file.suffix.lower() in library.KINDS)[:300] if target.is_dir() else []
                if not files:
                    skipped.append(f"{target.name}: nothing to read")
                for file in files:
                    try:
                        self.read_later(folder, shelf.add_file(file)["id"])
                    except library.Known as known:  # added again: because it is another one now
                        if shelf.differs(shelf.doc(known.doc)):
                            self.read_later(folder, known.doc)
                        else:
                            skipped.append(self.bridge.settings.text("libraryKnown").replace("{name}", file.name))
                    except ValueError as exc:
                        skipped.append(str(exc))
        elif action == "upload":
            # Files dropped on the page arrive as their bytes: each is kept through a copy in a folder
            # of the library's own, which goes once the file is in.
            import tempfile
            from .bridge import decode_files
            with tempfile.TemporaryDirectory(dir=shelf.root) as box:
                for name, data in decode_files(args.get("files") or [], limit=20, largest=40 * 2 ** 20):
                    target = Path(box) / Path(name).name
                    target.write_bytes(data)
                    try:
                        row = shelf.add_file(target)
                        shelf.set(row["id"], source="upload:" + row["id"] + "/" + row["name"])
                        self.read_later(folder, row["id"])
                    except ValueError as exc:
                        skipped.append(str(exc))
        elif action == "add_url":
            self.read_later(folder, shelf.add_url(args.get("url"), str(args.get("refresh") or ""))["id"])
        elif action == "remove":
            shelf.remove(str(args.get("doc") or ""))
        elif action == "retry":
            if shelf.doc(str(args.get("doc") or "")) is None:
                raise ValueError("This document is no longer in the library")
            self.read_later(folder, str(args.get("doc")), again=True)
        elif action == "refresh":
            shelf.set(str(args.get("doc") or ""), refresh=args.get("refresh") if args.get("refresh") in library.REFRESH else "")
        elif action == "vectors":
            self.errors.pop(folder, None)
            self.renew(folder)
            self.read_later(folder, "")  # no document: only the vectors that are missing
        else:
            raise ValueError("Unknown library action")
        return {**self.view(folder), "skipped": skipped}

    # Reading, one document at a time -----------------------------------------------------------
    def renew(self, folder: str, settled=0.0, patience=0.0) -> list[str]:
        """Files written since they were read are read again, and what the app was closed over. Not one that is closed to the model
        that makes the vectors of its words. patience: seconds to wait for it. Returns the names of those still being read. From any
        thread."""
        shelf, folder, embedder = self.shelf(folder), str(Path(folder).resolve()), self.embedder()
        closed = self.closed_to_vectors(folder, embedder) if embedder else ()
        rows = [row for row in shelf.stale(settled) if row["id"] not in closed]
        for row in rows:
            self.read_later(folder, row["id"])
        until = time.monotonic() + patience
        while (late := [row["name"] for row in rows if (folder, row["id"]) in self.waiting]) and time.monotonic() < until and not self.closing.is_set():
            time.sleep(0.05)
        return late

    def read_later(self, folder: str, doc: str, again=False):
        with self.starting:
            if doc and (folder, doc) in self.waiting and not again:
                return
            self.waiting.add((folder, doc))
            self.jobs.put((folder, doc, again))
            if self.thread is None:
                self.thread = threading.Thread(target=self.work, daemon=True, name="library")
                self.thread.start()

    def fetch(self, url: str):
        import httpx
        with httpx.Client(follow_redirects=True, timeout=40, headers={"User-Agent": "Mozilla/5.0 (compatible; WorkroomAgent)"}) as client:
            with client.stream("GET", url) as response:
                if response.status_code >= 400:
                    raise library.Unreadable("fetch", str(response.status_code))
                body = b""
                for part in response.iter_bytes():
                    body += part
                    if len(body) > library.FILE_LIMIT:
                        raise ValueError("The page is larger than the library takes")
                return body, response.headers.get("content-type", "")

    def work(self):
        while True:
            try:
                folder, doc, again = self.jobs.get(timeout=2)
            except queue.Empty:
                # Nothing left: the thread ends, unless a document came this very moment.
                with self.starting:
                    if self.jobs.empty() or self.closing.is_set():
                        self.thread = None
                        return
                continue
            if self.closing.is_set():
                with self.starting:
                    self.thread = None
                return
            try:
                shelf = self.shelf(folder)
                last = [0.0]

                def changed():
                    if time.time() - last[0] > 0.4:
                        last[0] = time.time()
                        self.moved.emit(folder)
                if doc:
                    shelf.read(doc, fetch=self.fetch, stopped=self.closing.is_set, changed=changed, again=again)
                self.waiting.discard((folder, doc))
                self.moved.emit(folder)
                self.vectors(folder, shelf)
            except Exception as exc:
                print("Library: " + str(exc))
            self.waiting.discard((folder, doc))
            self.moved.emit(folder)

    def vectors(self, folder: str, shelf):
        """The passages that have no vector yet get one, a few at a time."""
        embedder = self.embedder()
        if embedder is None:
            return
        model, told = embedder[1], 0.0
        old = {row["id"] for row in shelf.stale()}  # the words of these are not in their files any more
        while not self.closing.is_set():
            rows = shelf.without_vectors(model, BATCH, self.closed_to_vectors(folder, embedder) | old)
            if not rows:
                self.errors.pop(folder, None)
                return
            try:
                found = self.embed(embedder, [(row["heading"] + "\n" if row["heading"] else "") + row["text"] for row in rows])
            except ValueError as exc:
                self.errors[folder] = str(exc)[:300]
                return
            shelf.save_vectors(model, [(row["id"], vector) for row, vector in zip(rows, found)])
            if time.time() - told > 1:
                told = time.time()
                self.moved.emit(folder)

    def tick(self):
        """Now and then: files written since they were read are read again, and web pages whose time has come fetched."""
        if self.enabled() and not self.looking and time.monotonic() - self.last_look >= FILES_TICK:
            self.looking, self.last_look = True, time.monotonic()  # one look at a time: a disk of the network may answer late

            def looked(_value, error):
                self.looking = False
                if error:
                    print("Library: " + error)
            self.bridge.run_task(lambda: [self.renew(folder, settled=2) for folder in list(self.used) if Path(folder).is_dir()], looked)
        if not self.enabled() or time.time() - self.last_refresh < REFRESH_TICK:
            return
        self.last_refresh = time.time()
        root = self.bridge.settings.directory / "library"
        folders = {str(Path(row).resolve()) for space in self.values.get("workspaces") or [] for row in space.get("folders") or []}
        if self.values.get("default_project"):
            folders.add(str(Path(self.values["default_project"]).resolve()))
        for folder in folders:
            if not (root / library.folder_key(folder)).is_dir() or not Path(folder).is_dir():
                continue
            for row in self.shelf(folder).due():
                self.read_later(folder, row["id"])

    def close(self):
        self.closing.set()

    # Search ------------------------------------------------------------------------------------
    def search(self, folder: str, query: str, limit=RESULTS, patience=PATIENCE, options=None, own=None) -> list[dict]:
        """options, own: of the model that is to read it (see closed)."""
        if patience:
            self.renew(folder, patience=patience)
        shelf, closed = self.shelf(folder), self.closed(folder, options or self.values, own)
        limit = max(1, min(20, int(limit or RESULTS)))
        mode, embedder = self.mode(), self.embedder()
        # What has no vectors, yet or for good (closed to the address that makes them), is found by its words.
        by_words = shelf.by_words(query, limit * 2) if mode in {"words", "both"} or embedder is None or shelf.vectors_left(embedder[1]) else []
        by_meaning = []
        if embedder is not None:
            try:
                by_meaning = shelf.by_vector(self.embed(embedder, [query], timeout=40)[0], embedder[1], limit * 2)
            except ValueError as exc:
                self.errors[str(Path(folder).resolve())] = str(exc)[:300]
                if not by_words:
                    by_words = shelf.by_words(query, limit * 2)  # the address is down: by words, rather than nothing
        found = shelf.chunks(library.joined(by_words, by_meaning, limit=limit * 2 if closed else limit))
        return [row for row in found if row["doc"] not in closed][:limit]

    def try_search(self, args) -> list[dict]:
        """The window's own search field: what the agent would be given for these words."""
        rows = self.search(str(args.get("folder") or ""), str(args.get("query") or "").strip()[:500])
        return [{"name": row["name"], "page": row["page"], "pages": row["pages"], "heading": row["heading"] or "", "kind": row["kind"],
                 "text": " ".join(row["text"].split())[:500]} for row in rows]

    def brief(self, session, options=None) -> dict | None:
        """What a chat's engine is told about its project's library when it starts: None with the
        library off or no project, else the documents that are ready. options: those the chat goes on with."""
        folder = self.home(session)
        if not self.enabled() or not folder or not Path(folder).is_dir():
            return None
        if not (self.bridge.settings.directory / "library" / library.folder_key(folder)).is_dir():
            return {"docs": []}
        # One that is being read again is there meanwhile as it was.
        closed = self.closed(folder, options or session.get("options") or self.values)
        rows = [{"name": row["name"], "pages": row["pages"]} for row in self.shelf(folder).docs()
                if row["id"] not in closed and (row["status"] == "ready" or row["chunks"] and row["status"] != "failed")]
        return {"docs": rows[:NAMED], **({"more": [row["name"] for row in rows[NAMED:]]} if len(rows) >= NAMED else {})}

    def listed(self, session, options=None) -> dict | None:
        """The library as the chat's system prompt names it: as the chat began with it. That list stands before all that was
        said, so with a new document in it the model server would read the whole chat anew, and its engine start again."""
        was = session.get("options") or {}
        now, began, desk = self.brief(session, options), was.get("library") or {}, self.bridge.lock_desk
        if not now or not (began.get("whole") or began).get("docs") or not session.get("messages"):
            return now
        if desk.own(options or was):
            began = began.get("whole") or began
        elif desk.own(was):  # it was made for a model of the user's own, and another one answers now
            closed = self.closed(self.home(session), options or was)
            shut = {row["name"] for row in self.shelf(self.home(session)).docs() if row["id"] in closed}
            if shut & {*(row["name"] for row in began["docs"]), *began.get("more", [])}:
                began = {**began, "docs": [row for row in began["docs"] if row["name"] not in shut], "whole": began,
                         **({"more": [name for name in began["more"] if name not in shut]} if "more" in began else {})}
        # A chat from before does not say what there was past the names it was given.
        return began if len((began.get("whole") or began)["docs"]) < NAMED or "more" in began else {**began, "more": now.get("more", [])}

    def news(self, session, listed, options=None) -> dict | None:
        """What the library has now and the chat's list does not, and the other way round: it goes with the user's message."""
        if not (listed or {}).get("docs"):
            return None
        folder = self.home(session)
        closed = self.closed(folder, options or session.get("options") or self.values)
        rows = [row for row in self.shelf(folder).docs() if row["id"] not in closed]
        known = {*(row["name"] for row in listed["docs"]), *listed.get("more", [])}
        new = [{"name": row["name"], "pages": row["pages"]} for row in rows if row["status"] == "ready" and row["name"] not in known]
        gone = sorted(known - {row["name"] for row in rows})
        return {"new": new, "gone": gone} if new or gone else None

    # The agent's tools ---------------------------------------------------------------------------
    def request(self, session, event):
        """library_search, library_read and library_list from a chat's engine: answered from a pool
        thread, since a search by meaning asks the embeddings address."""
        payload = event.get("payload") or {}
        kind, sid = event["type"], session["id"]
        process = self.bridge.processes.get(sid)
        folder = self.home(session)

        def answer(value, error=None):
            if error is not None:
                value = {"error": str(error)}
            if process is not None and self.bridge.processes.get(sid) is process:
                process.write({"type": "answer", "id": payload.get("id"), "value": value})
        if not self.enabled() or not folder:
            answer({"error": "This chat has no project library (the library is off, or the chat has no project folder)."})
            return
        try:
            shelf = self.shelf(folder)
        except ValueError as exc:
            answer({"error": str(exc)})
            return
        options = self.bridge.process_options.get(sid) or session.get("options") or self.values
        own = payload["own"] if isinstance(payload.get("own"), bool) else None

        def let_in(docs) -> list[str]:
            """The files a lock closes to other models: the chat that was given their words stays with the user's own."""
            locks = self.locked(folder)
            return sorted({locks[doc].name for doc in docs if doc in locks})
        if kind == "library_list":
            closed = self.closed(folder, options, own)
            answer({"documents": [{"name": row["name"], "pages": row["pages"], "status": row["status"]} for row in shelf.docs() if row["id"] not in closed]})
        elif kind == "library_read":
            def page():
                late = self.renew(folder, patience=PATIENCE)
                found = shelf.page(str(payload.get("document") or ""), int(payload.get("page") or 1), self.closed(folder, options, own))
                return {**found, "late": late, "locked": let_in([found["doc"]])} if found and found["text"] else \
                    {"error": "No such document or page; library_list names the documents and their pages."}
            self.bridge.run_task(page, answer)
        else:
            query, limit = str(payload.get("query") or "").strip()[:500], payload.get("limit")

            def look():
                late = self.renew(folder, patience=PATIENCE)
                rows = self.search(folder, query, limit, 0, options, own)
                return rows, {"late": late, "locked": let_in({row["doc"] for row in rows})}
            self.bridge.run_task(look, lambda found, error: answer({**self.numbered(session, query, found[0]), **found[1]} if error is None else None, error))

    def numbered(self, session, query, rows) -> dict:
        """The passages with numbers that hold through the whole turn, kept on the answer being
        written: [3] is the same passage in every search of the turn, and under the answer."""
        messages = session.get("messages") or []
        answer = messages[-1] if messages and messages[-1].get("role") == "assistant" and not messages[-1].get("complete") else None
        known = answer.setdefault("sources", []) if answer is not None else []
        found = []
        for row in rows:
            ref = next((item for item in known if item["chunk"] == row["id"]), None)
            if ref is None:
                ref = {"n": len(known) + 1, "chunk": row["id"], "doc": row["doc"], "name": row["name"], "page": row["page"],
                       "pages": row["pages"], "heading": row["heading"] or "", "kind": row["kind"],
                       "source": row["source"] if row["kind"] == "url" else "",
                       "quote": " ".join(row["text"].split())[:QUOTE]}
                known.append(ref)
            found.append({"n": ref["n"], "document": row["name"], "page": row["page"], "heading": row["heading"] or "", "text": row["text"]})
        if answer is not None:
            self.bridge.mark(session)
        return {"query": query, "passages": found, "documents": len({row["doc"] for row in rows})}
