"""What the chats of the app agreed between themselves (sim_gui/chat_talk.py): which two write to each other without a new
question, who waits for whose word, and how many messages they wrote since a user's own. Kept in talks.json beside the
settings: a request to wait is there after a restart of the computer too, which may be the very thing it is about."""
from __future__ import annotations

from pathlib import Path
import threading
import time
import uuid

from . import kept_file
from .settings import atomic_json

OPEN = 3600  # seconds after its last message in which a talk goes on without a new question
KEPT = 500  # talks that are remembered


def pair(one: str, other: str) -> str:
    return " ".join(sorted((one, other)))


def whole(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def number(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


class Talks:
    def __init__(self, path):
        self.path, self.lock = Path(path), threading.RLock()
        self.rows, self.asked, self.held = {}, [], False  # held: another program does not let the file be read
        self.came = self.load()

    def load(self, wait=kept_file.WAIT) -> str:
        """How it went: kept_file.read, or "held"."""
        try:
            told, how = kept_file.read(self.path, lambda told: {"talks": dict(told["talks"]), "holds": list(told["holds"])}, wait)
        except kept_file.Held as exc:
            self.held = True
            print(f"Chats' talks: {exc}")
            return "held"
        self.held, rows, asked = False, self.rows, self.asked
        self.take(told or {})
        self.rows.update(rows)
        self.asked += [row for row in asked if row["id"] not in {one["id"] for one in self.asked}]
        return how

    def take(self, told):
        self.rows = {key: {"always": row.get("always") is True, "agreed": row.get("agreed") is True, "count": whole(row.get("count")), "last": number(row.get("last"))}
                     for key, row in (told.get("talks") or {}).items() if isinstance(row, dict)}
        self.asked = [{**{key: row[key] for key in ("id", "by", "to", "what", "since")}, "text": str(row.get("text") or ""), "told": row.get("told") is True} for row in told.get("holds") or []
                      if isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key] for key in ("id", "by", "to", "what")) and number(row.get("since"))]

    def keep(self):
        if len(self.rows) > KEPT:
            rows = sorted(self.rows.items(), key=lambda row: (row[1]["always"], row[1]["last"]))
            self.rows = dict(rows[-KEPT:])
        if self.held:
            self.load(0)
        if not self.held:
            atomic_json(self.path, {"talks": self.rows, "holds": self.asked}, keep_previous=True)

    def row(self, one, other) -> dict:
        return self.rows.get(pair(one, other)) or {"always": False, "agreed": False, "count": 0, "last": 0.0}

    # Who may write without a question -------------------------------------------------------------------------------------
    def agreed(self, one, other, now=None) -> bool:
        """Whether these two may write to each other as they are: allowed for good, or in the middle of a talk that the
        user let begin. It is not over while one of them waits for the other."""
        row = self.row(one, other)
        return row["always"] or row["agreed"] and ((time.time() if now is None else now) - row["last"] < OPEN or any({hold["by"], hold["to"]} == {one, other} for hold in self.asked))

    def agree(self, one, other, always=False):
        with self.lock:
            row = self.row(one, other)
            self.rows[pair(one, other)] = {**row, "agreed": True, "always": row["always"] or always, "last": row["last"] or time.time()}
            self.keep()

    # How much was said without the user -----------------------------------------------------------------------------------
    def said(self, one, other, now=None) -> int:
        with self.lock:
            row = self.row(one, other)
            row = {**row, "count": row["count"] + 1, "last": time.time() if now is None else now}
            self.rows[pair(one, other)] = row
            self.keep()
            return row["count"]

    def count(self, one, other) -> int:
        return self.row(one, other)["count"]

    def from_now(self, one, other):
        """The user let the two go on: they are counted from here."""
        with self.lock:
            self.rows[pair(one, other)] = {**self.row(one, other), "count": 0}
            self.keep()

    def lasting(self) -> list[list[str]]:
        """The pairs that never ask again."""
        return [key.split(" ") for key, row in self.rows.items() if row["always"]]

    def forget(self, one, other):
        with self.lock:
            if self.rows.pop(pair(one, other), None) is not None:
                self.keep()

    def user_wrote(self, chat):
        with self.lock:
            told = [key for key, row in self.rows.items() if row["count"] and chat in key.split(" ")]
            for key in told:
                self.rows[key] = {**self.rows[key], "count": 0}
            if told:
                self.keep()

    # Who waits for whose word ----------------------------------------------------------------------------------------------
    def hold(self, by, to, what, now=None, text="", told=True) -> dict:
        """"to" is asked to wait. One chat asks another for one thing at a time: a new request takes the place of the old.
        told: whether its agent has read it; if not, text is what it is to read when it has something to do."""
        with self.lock:
            old = next((row for row in self.asked if (row["by"], row["to"]) == (by, to)), None)
            row = {"id": old["id"] if old else uuid.uuid4().hex[:12], "by": by, "to": to, "what": what, "since": old["since"] if old else time.time() if now is None else now,
                   "text": text, "told": told}
            self.asked = [row if one is old else one for one in self.asked] if old else [*self.asked, row]
            self.keep()
            return row

    def read(self, identifier):
        """Its agent has read it now."""
        with self.lock:
            self.asked = [{**row, "told": True, "text": ""} if row["id"] == identifier else row for row in self.asked]
            self.keep()

    def release(self, identifier) -> dict | None:
        with self.lock:
            row = next((row for row in self.asked if row["id"] == identifier), None)
            if row is not None:
                self.asked.remove(row)
                self.keep()
            return row

    def holds(self, chat=None) -> list[dict]:
        """Those that are in force: all, or those a chat asked for or keeps to."""
        return [dict(row) for row in self.asked if chat is None or chat in (row["by"], row["to"])]

    def gone(self, chat) -> list[dict]:
        """A chat was deleted: nobody waits for it, and it for nobody. Those that were in force."""
        with self.lock:
            over = self.holds(chat)
            rows = {key: row for key, row in self.rows.items() if chat not in key.split(" ")}
            if over or len(rows) < len(self.rows):
                self.asked, self.rows = [row for row in self.asked if row not in over], rows
                self.keep()
            return over
