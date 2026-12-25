"""The user's own notes: a piece of a chat kept with two presses, or words of their own.

They are not the agent's memory (memory_hub.py): no model is given one, nor told that there are any. A note goes to a model
only when the user puts it into a message. They are kept beside the chats (services/store.py) and outlive them.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import uuid

from .services.locks import project_key
from .services.store import now

LONGEST = 20_000  # characters of one note
PART = 100        # rows the window gets at a time
MOST = 5_000


class NotesHub:
    def __init__(self, bridge):
        self.bridge = bridge
        self.taken = {}  # the notes taken away since the start, for the user who wants one back

    def home(self, session) -> str:
        """The project a chat's notes belong to: of a chat on a branch, the project itself."""
        return self.bridge.lock_desk.home(session) if session else str(self.bridge.settings.values.get("default_project") or "")

    def find(self, identifier) -> dict:
        note = next((row for row in self.bridge.store.notes() if row["id"] == identifier), None)
        if note is None:
            raise ValueError("noteLost")
        return note

    def moment(self) -> str:
        """Now, and not the moment of another note: they stand in this order, also when one is had back."""
        made, others = now(), {row["made"] for row in [*self.bridge.store.notes(), *self.taken.values()]}
        while made in others:
            made = (datetime.fromisoformat(made) + timedelta(microseconds=1)).isoformat()
        return made

    @staticmethod
    def words(args) -> str:
        text = str(args.get("text") or "").strip()
        if not text:
            raise ValueError("noteEmpty")
        if len(text) > LONGEST:
            raise ValueError("noteLong")
        return text

    # The page's requests --------------------------------------------------------------------------------
    def do(self, args) -> dict:
        action, session = args.get("action"), self.bridge.sessions.get(str(args.get("chat") or ""))
        note = None
        if action == "add":
            message = str(args.get("message") or "")
            here = session if message or args.get("scope") == "chat" else None  # written among a chat's notes, it is that chat's
            note = {"id": uuid.uuid4().hex, "made": self.moment(), "text": self.words(args), "project": self.home(session), "everywhere": False,
                    "chat": here["id"] if here else "", "message": message if here else "", "title": here.get("title") or "" if here else ""}
        elif action == "back":
            note = self.taken.pop(args.get("note"), None)
            if note is None:
                raise ValueError("noteLost")
        elif action != "list":
            note = self.find(args.get("note"))
            if action == "edit":
                note["text"] = self.words(args)
            elif action == "everywhere":
                note["everywhere"] = bool(args.get("on"))
            elif action == "remove":
                self.bridge.store.drop_note(note["id"])
                self.taken[note["id"]] = note
        if note and action != "remove":
            self.bridge.store.keep_note(note)
        return {"note": self.shown(note) if note else None, **self.view(session, str(args.get("scope") or "all"), args.get("shown"))}

    def view(self, session, scope, shown=None) -> dict:
        home = self.home(session)
        key, chat = project_key(home) if home else "", session["id"] if session else ""
        here = {"chat": lambda row: bool(chat) and row["chat"] == chat,
                "project": lambda row: row["everywhere"] or bool(home) and bool(row["project"]) and project_key(row["project"]) == key}.get(scope, lambda row: True)
        rows = [row for row in self.bridge.store.notes() if here(row)]
        marked = [] if scope == "chat" and not chat else self.bridge.bookmarks(chat if scope == "chat" else "", home if scope == "project" else "")
        return {"notes": [self.shown(row) for row in rows[:max(PART, min(MOST, int(shown or 0)))]], "total": len(rows), "bookmarks": len(marked),
                "project": Path(home).name if home else ""}

    def shown(self, note) -> dict:
        """A note as the page shows it: its chat by the name of today, and by no address when it is gone."""
        chat, session = None, self.bridge.sessions.get(note["chat"])
        if note["chat"]:
            there = session is not None and any(row.get("id") == note["message"] for row in session["messages"])
            chat = {"id": note["chat"] if session else "", "message": note["message"] if there else "", "title": (session or note).get("title") or ""}
        return {"id": note["id"], "text": note["text"], "made": note["made"], "everywhere": note["everywhere"],
                "project": Path(note["project"]).name if note["project"] else "", "chat": chat}
