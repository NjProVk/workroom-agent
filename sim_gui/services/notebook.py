"""The agent's notes: a notebook shared by all projects and one of each project's own, written by several processes at once.

A note holds for good, up to a day, or for one chat's task (until: "", "2027-01-10" or TASK). What is over is not
thrown away: it waits in the past, with the reason, and is forgotten after the trash's days. A notebook opened for a
chat (chat, place) shows only what is for that chat; opened without one, as the user's own window does, it shows all.
"""
from contextlib import closing
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

TITLE_LIMIT = 160
BODY_LIMIT = 20000
TASK = "task"
# What a note has beside its title, text and time. The version before these reads and writes the same table without them.
MORE = {
    "until": "TEXT NOT NULL DEFAULT ''",
    "author": "TEXT NOT NULL DEFAULT ''",  # "agent", "user" or "file" (loaded from one); "" for a note from before
    "project": "TEXT NOT NULL DEFAULT ''",  # the name of the project it was written in, never its path
    "chat": "TEXT NOT NULL DEFAULT ''",
    "created": "TEXT NOT NULL DEFAULT ''",
    "checked": "TEXT NOT NULL DEFAULT ''",  # when the user last said that it holds
    "used": "INTEGER NOT NULL DEFAULT 0",
    "used_at": "TEXT NOT NULL DEFAULT ''",
    "not_here": "TEXT NOT NULL DEFAULT ''",  # {project_mark: name} of the projects it is not offered in
    "rival": "TEXT NOT NULL DEFAULT ''",  # {"scope", "title"} of an older note that may say otherwise
    "private": "INTEGER NOT NULL DEFAULT 0",  # written by a chat that read closed files (engine/lock_guard.py)
}
FIELDS = ("title", "body", "updated", *MORE)
ALL = ", ".join(FIELDS)
# Words that match almost any note and would drown out the real topic.
COMMON = {"что", "как", "это", "для", "все", "или", "так", "его", "она", "они", "мне", "меня", "тебя", "есть",
          "был", "была", "чтобы", "если", "надо", "нужно", "можно", "очень", "там", "тут", "где", "когда",
          "the", "and", "for", "you", "with", "that", "this", "are", "not", "can", "from", "have", "what"}


def terms(text, limit=40):
    """Word stems for matching: the first six letters survive most Russian and English endings."""
    seen = []
    for word in re.findall(r"\w{3,}", str(text).casefold()):
        stem = word[:6]
        if word not in COMMON and stem not in seen:
            seen.append(stem)
            if len(seen) >= limit:
                break
    return seen


def alike(notes, title, body):
    """The notes that seem to be about the same thing as this one, the nearest first: most of the words of the shorter
    of the two are in the other as well."""
    def words(title, body):
        return set(terms(f"{title} {body[:600]}", 60))
    mine, found = words(title, body), []
    for note in notes:
        theirs = words(note["title"], note["body"])
        shared = mine & theirs
        share = len(shared) / max(1, min(len(mine), len(theirs)))
        if len(shared) >= 2 and share >= 0.5:
            found.append((share, note))
    return [note for _, note in sorted(found, key=lambda pair: -pair[0])]


def checked_term(until):
    """A note's term as it is kept: "" for good, a day, or TASK."""
    until = str(until or "").strip().lower()
    if until in {"", "always"}:
        return ""
    if until != TASK:
        try:
            until = date.fromisoformat(until).isoformat()
        except ValueError:
            raise ValueError(f'until is a day like {date.today().isoformat()}, "{TASK}" or empty, not {until!r}') from None
    return until


def project_mark(project):
    path = os.path.normcase(os.path.abspath(str(project)))
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:16]


def project_notebook(data, project, chat=None):
    """A project's own notebook: kept with the app's data, in a folder named after the project's
    path, so nothing is added to the project and a chat on a branch of it shares the same notes."""
    folder = Path(data) / "projects" / project_mark(project)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "project.txt").exists():
            (folder / "project.txt").write_text(str(project), encoding="utf-8")
    except OSError:
        pass
    return Notebook(folder, chat, folder.name)


def projects(data, gone=False):
    """The projects that have a notebook: [(name, notebook)]. gone: only those whose folder is no longer where it was,
    renamed or deleted. A folder on a network is not asked about: that may take long."""
    found = []
    for path in sorted((Path(data) / "projects").glob("*/notebook.sqlite3")):
        try:
            project = Path((path.parent / "project.txt").read_text(encoding="utf-8").strip())
        except OSError:
            continue
        if not gone or not str(project).startswith("\\\\") and not project.is_dir():
            found.append((project.name, Notebook(path.parent)))
    return found


def keep_private(data, books):
    """A note that retells closed files is known by its title (locks/private-notes.json), which another title would
    lose. Such a note carries the mark itself, and the list gets the title it has now."""
    from .settings import atomic_json
    path = Path(data) / "locks" / "private-notes.json"
    try:
        listed = [str(title) for title in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else []
    except (OSError, ValueError, TypeError):
        listed = []
    known = list(listed)
    for note, book in ((note, book) for book in books for note in book.all()):
        if note["title"] in known and not note["private"]:
            book.set(note["title"], private=1)
        elif note["private"] and note["title"] not in known:
            known.append(note["title"])
    if known != listed:
        atomic_json(path, known)
    return known


class Notebook:
    def __init__(self, directory, chat=None, place=""):
        self.path = Path(directory) / "notebook.sqlite3"
        self.chat, self.place = chat, place

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.create_function("casefold", 1, str.casefold, deterministic=True)
            db.execute("CREATE TABLE IF NOT EXISTS notes (title TEXT PRIMARY KEY, body TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP)")
            if self.missing(db):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("CREATE TABLE IF NOT EXISTS past (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL, "
                               "updated TEXT, reason TEXT NOT NULL, gone TEXT DEFAULT CURRENT_TIMESTAMP)")
                    for table, column in self.missing(db):  # asked again: another process may have been first
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {MORE[column]}")
        except sqlite3.Error:
            db.close()  # a damaged file that is held open could not be put aside
            raise
        return db

    @staticmethod
    def missing(db):
        have = {table: {row[1] for row in db.execute(f"PRAGMA table_info({table})")} for table in ("notes", "past")}
        return [(table, column) for table in have for column in MORE if column not in have[table]]

    def sees(self, note):
        if self.chat is None:
            return True
        until = note["until"]
        if until and (note["chat"] != self.chat if until == TASK else until < date.today().isoformat()):
            return False
        return not (note["not_here"] and self.place in json.loads(note["not_here"]))

    def all(self):
        with closing(self.connect()) as db:
            rows = [dict(zip(FIELDS, row)) for row in db.execute(f"SELECT {ALL} FROM notes ORDER BY updated DESC, title")]
        return [note for note in rows if self.sees(note)]

    def get(self, title):
        title = str(title).strip()
        with closing(self.connect()) as db:
            row = (db.execute(f"SELECT {ALL} FROM notes WHERE title=?", (title,)).fetchone()
                   or db.execute(f"SELECT {ALL} FROM notes WHERE casefold(title)=?", (title.casefold(),)).fetchone())
        note = dict(zip(FIELDS, row)) if row else None
        return note if note and self.sees(note) else None

    def search(self, query=""):
        """Whole-phrase matches first, then notes sharing the most words; ties stay newest first."""
        notes = self.all()
        phrase = str(query).casefold().strip()[:300]
        if not phrase:
            return notes
        words = terms(phrase)
        ranked = []
        for note in notes:
            title = note["title"].casefold()
            text = title + " " + note["body"].casefold()
            score = 100 if phrase in text else sum(3 if word in title else 1 for word in words if word in text)
            if score:
                ranked.append((score, note))
        ranked.sort(key=lambda pair: -pair[0])
        return [note for _, note in ranked]

    def related(self, text, minimum=2):
        """Notes that share enough words with a user message to be worth showing unasked."""
        words = terms(text)
        if not words:
            return []
        ranked = []
        for note in self.all():
            title = note["title"].casefold()
            body = note["body"].casefold()
            score = sum(3 if word in title else 1 for word in words if word in title or word in body)
            if score >= minimum:
                ranked.append((score, note))
        ranked.sort(key=lambda pair: -pair[0])
        return [note for _, note in ranked]

    def titles(self, limit=60):
        """Sorted, so a new note does not reorder the prompt and invalidate its cached prefix."""
        return sorted((note["title"] for note in self.all()), key=str.casefold)[:limit]

    def save(self, title, body, previous="", until=None, origin=None, keep=False):
        """until: the note's term, None to leave it as it is. origin: the project, chat and author of a new one.
        keep: the text a whole new one takes the place of goes to the past, the last such text of each note."""
        title, body = str(title).strip(), str(body).strip()
        if not title or len(title) > TITLE_LIMIT or not body or len(body) > BODY_LIMIT:
            raise ValueError(f"A note needs a title (up to {TITLE_LIMIT} chars) and text (up to {BODY_LIMIT} chars)")
        term = {} if until is None else {"until": checked_term(until)}
        if term.get("until") == TASK:
            term["chat"] = self.chat or (origin or {}).get("chat", "")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if previous and previous != title:
                if db.execute("SELECT 1 FROM notes WHERE title=?", (title,)).fetchone():
                    raise ValueError(f"Another note is already titled {title!r}")
                db.execute("UPDATE notes SET title=? WHERE title=?", (title, previous))
            row = db.execute(f"SELECT {ALL} FROM notes WHERE title=?", (title,)).fetchone()
            held = dict(zip(FIELDS, row)) if row else None
            if held and not self.sees(held):
                if held["until"] in {"", TASK} or held["until"] >= date.today().isoformat():
                    raise ValueError(f"A note titled {title!r} is kept for other chats: choose another title")
                self.leave(db, title, "date")
                held = None
            if held and keep and held["body"] != body:
                db.execute("DELETE FROM past WHERE title=? AND reason='agent'", (title,))
                self.copy_to_past(db, title, "agent")
            if held:
                fields = {"rival": "", **term}  # changed since: what was asked about it is settled
            else:
                db.execute("INSERT INTO notes (title, body, created) VALUES (?, ?, CURRENT_TIMESTAMP)", (title, body))
                fields = {**(origin or {}), **term}
            self.write(db, title, {**fields, "body": body})
            db.execute("UPDATE notes SET updated=CURRENT_TIMESTAMP WHERE title=?", (title,))

    @staticmethod
    def write(db, title, fields):
        if not fields.keys() <= set(FIELDS):
            raise ValueError("Unknown field of a note")
        names = ", ".join(f"{name}=?" for name in fields)
        return db.execute(f"UPDATE notes SET {names} WHERE title=?", (*fields.values(), title)).rowcount

    def set(self, title, **fields):
        """What is known of a note beside its text, which stays as old as it was."""
        with closing(self.connect()) as db, db:
            return self.write(db, title, fields)

    def count_use(self, title):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE notes SET used=used+1, used_at=CURRENT_TIMESTAMP WHERE title=?", (title,))

    # The past -----------------------------------------------------------------------------------------
    @staticmethod
    def copy_to_past(db, title, reason):
        return db.execute(f"INSERT INTO past ({ALL}, reason) SELECT {ALL}, ? FROM notes WHERE title=?", (reason, title)).rowcount

    def leave(self, db, title, reason):
        found = self.copy_to_past(db, title, reason)
        db.execute("DELETE FROM notes WHERE title=?", (title,))
        return found

    def retire(self, title, reason):
        """Out of use, not gone. reason: "date", "task" (its chat ended), "user" or "agent"."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.leave(db, title, reason)

    def past(self):
        with closing(self.connect()) as db:
            return [dict(zip(("id", "reason", "gone", *FIELDS), row)) for row in db.execute(f"SELECT id, reason, gone, {ALL} FROM past ORDER BY gone DESC, id DESC")]

    def restore(self, identifier):
        """A note of the past in use again; one whose term was over holds for good now. Returns its title, which has a
        number when the name was taken meanwhile."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(f"SELECT reason, {ALL} FROM past WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("This note is no longer there")
            note = dict(zip(FIELDS, row[1:]))
            if row[0] in {"date", TASK} or note["until"] not in {"", TASK} and note["until"] < date.today().isoformat():
                note["until"] = ""
            name, number = note["title"], 1
            while db.execute("SELECT 1 FROM notes WHERE title=?", (note["title"],)).fetchone():
                number += 1
                note["title"] = f"{name} ({number})"
            self.insert(db, {**note, "rival": ""})
            db.execute("UPDATE notes SET checked=CURRENT_TIMESTAMP WHERE title=?", (note["title"],))
            db.execute("DELETE FROM past WHERE id=?", (identifier,))
        return note["title"]

    def forget(self, identifier):
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM past WHERE id=?", (identifier,)).rowcount

    def settle(self, alive, days):
        """What is over goes to the past, and what was there for so many days is gone. alive: the ids of the chats
        whose tasks go on."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for title, until, chat in db.execute("SELECT title, until, chat FROM notes WHERE until!=''").fetchall():
                if chat not in alive if until == TASK else until < date.today().isoformat():
                    self.leave(db, title, TASK if until == TASK else "date")
            db.execute("DELETE FROM past WHERE gone < datetime('now', ?)", (f"-{int(days)} days",))

    @staticmethod
    def insert(db, note):
        db.execute(f"INSERT INTO notes ({ALL}) VALUES ({', '.join('?' * len(FIELDS))})", tuple(note[name] for name in FIELDS))

    def add(self, note):
        """A note with all that is known of it, as another notebook or a file has it."""
        try:
            with closing(self.connect()) as db, db:
                self.insert(db, {**{name: 0 if name in {"used", "private"} else "" for name in FIELDS}, **note, "rival": ""})
        except sqlite3.IntegrityError:
            raise ValueError(f"Another note is already titled {note['title']!r}") from None

    def move(self, title, other):
        note = self.get(title)
        if note is None:
            raise ValueError(f"No note is titled {title!r}")
        other.add(note)
        self.delete(note["title"])

    def adopt(self, other, name=""):
        """All that another notebook of the same project has, its past too. Returns how many notes stay there, for their
        titles are taken here. name: such a note comes too, with this put to its title."""
        left = 0
        for note in other.all():
            mine = self.get(note["title"])
            if mine is None:
                other.move(note["title"], self)
            elif not name:
                left += 1
            else:
                if mine["body"].strip() != note["body"].strip():
                    titles = (f"{note['title']} ({name}{f', {number}' if number > 1 else ''})" for number in range(1, 1000))
                    self.add({**note, "title": next(title for title in titles if self.get(title) is None)})
                other.delete(note["title"])
        for row in other.past():
            with closing(self.connect()) as db, db:
                db.execute(f"INSERT INTO past ({ALL}, reason, gone) VALUES ({', '.join('?' * (len(FIELDS) + 2))})",
                           tuple(row[name] for name in (*FIELDS, "reason", "gone")))
            other.forget(row["id"])
        return left

    def since(self):
        """The day the uses of these notes began to be counted (the first time this is asked): of the days before
        nobody knows what was of use."""
        with closing(self.connect()) as db, db:
            day = db.execute("PRAGMA user_version").fetchone()[0]
            if not day:
                day = date.today().toordinal()
                db.execute(f"PRAGMA user_version={day}")
        return date.fromordinal(day)

    def edit(self, title, old="", new="", new_title=""):
        """Change part of a note without rewriting it: replace or delete one exact fragment, append, rename."""
        note = self.get(title)
        if note is None:
            raise ValueError(f"No note is titled {title!r}")
        body, old, new = note["body"], str(old), str(new)
        if old:
            count = body.count(old)
            if count != 1:
                raise ValueError("old_text was not found in the note" if not count else
                                 f"old_text occurs {count} times; include more surrounding text so it is unique")
            body = body.replace(old, new, 1)
        elif new.strip():
            body = body.rstrip() + "\n" + new.strip()
        elif not new_title:
            raise ValueError("Give old_text to replace or delete, new_text to append, or new_title to rename")
        if not body.strip():
            raise ValueError("That would leave the note empty; delete the note instead")
        self.save(str(new_title).strip() or note["title"], body, previous=note["title"])
        return self.get(str(new_title).strip() or note["title"])

    def delete(self, title):
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM notes WHERE title=?", (title,)).rowcount
