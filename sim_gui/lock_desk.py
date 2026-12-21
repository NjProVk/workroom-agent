"""The app's side of the locks (Settings -> Locks): the lists, the journal, the chats that read closed
files, and what the app itself sends out. The chat's engine has the rest (engine/lock_guard.py)."""
from __future__ import annotations

from pathlib import Path
import threading
import time

from sim_gui.engine import secret_mask
from sim_gui.engine.lock_exit import LockExit, install
from sim_gui.engine.model_gate import host_key
from sim_gui.services.lock_prints import ProjectPrints
from sim_gui.services.locks import LockList, project_key
from sim_gui.services.program_log import Journal

EVENTS = {"lock_event", "lock_read", "lock_cut", "lock_unsure"}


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


class LockDesk:
    def __init__(self, bridge):
        self.bridge, self.lists, self.journals = bridge, {}, {}
        self.lock = threading.RLock()
        self.exit = AppExit(self)

    def values(self):
        return self.bridge.settings.values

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
                self.lists[key] = LockList(self.bridge.settings.directory, project, others=bool(self.values().get("locks_others", True)))
            return self.lists[key]

    def known(self) -> dict:
        """The lists of the projects of the chats at hand and of those with a list of their own."""
        import json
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
        locks = self.list(self.home(session) or project)
        names = [lock.name for lock in (locks.of(Path(project) / str(name)) for name in attached or ()) if lock is not None]
        if names and not agreed and not self.own(options):
            raise LockedFiles(names)
        return names

    def event(self, session, event):
        payload = event.get("payload") or {}
        if event["type"] == "lock_read":
            session["locks_read"] = [str(name) for name in payload.get("names") or []][:200]
            self.bridge.mark(session, True)
            return
        if event["type"] == "lock_unsure":
            session["locks_unsure"] = {"host": str(payload.get("host"))[:200], "model": str(payload.get("model"))[:200]}
            self.bridge.mark(session)
            return
        if event["type"] == "lock_cut":
            names = [str(name) for name in payload.get("names") or [] if name]
            rows = session.setdefault("locks_cut", [])
            rows.append({"at": time.time(), "names": names[:20], "host": str(payload.get("host") or "")[:200]})
            del rows[:-50]
            self.bridge.mark(session)
            row = {"result": "cut", "lock": ", ".join(names), "tool": "request", "target": payload.get("host"), "own": payload.get("own")}
        else:
            row = payload
        self.journal(self.home(session)).add(
            chat=session["id"], title=session.get("title") or "", who="own model" if row.get("own") else "cloud model",
            tool=row.get("tool"), target=row.get("target"), kind=row.get("lock"), result=row.get("result"), rule=row.get("rule"),
            note=row.get("agent") or "")
