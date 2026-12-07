"""User-wide agent notes shared safely by independent session processes."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import sqlite3

TITLE_LIMIT = 160
BODY_LIMIT = 20000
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


def project_notebook(data, project):
    """A project's own notebook: kept with the app's data, in a folder named after the project's
    path, so nothing is added to the project and a chat on a branch of it shares the same notes."""
    path = os.path.normcase(os.path.abspath(str(project)))
    folder = Path(data) / "projects" / hashlib.sha1(path.encode("utf-8")).hexdigest()[:16]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "project.txt").exists():
            (folder / "project.txt").write_text(str(project), encoding="utf-8")
    except OSError:
        pass
    return Notebook(folder)


class Notebook:
    def __init__(self, directory):
        self.path = directory / "notebook.sqlite3"

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        db.create_function("casefold", 1, str.casefold, deterministic=True)
        db.execute("CREATE TABLE IF NOT EXISTS notes (title TEXT PRIMARY KEY, body TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP)")
        return db

    def all(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT title, body, updated FROM notes ORDER BY updated DESC, title")
            return [{"title": title, "body": body, "updated": updated} for title, body, updated in rows]

    def get(self, title):
        title = str(title).strip()
        with closing(self.connect()) as db:
            row = (db.execute("SELECT title, body, updated FROM notes WHERE title=?", (title,)).fetchone()
                   or db.execute("SELECT title, body, updated FROM notes WHERE casefold(title)=?", (title.casefold(),)).fetchone())
        return {"title": row[0], "body": row[1], "updated": row[2]} if row else None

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
        with closing(self.connect()) as db:
            return [row[0] for row in db.execute("SELECT title FROM notes ORDER BY casefold(title) LIMIT ?", (limit,))]

    def save(self, title, body, previous=""):
        title, body = str(title).strip(), str(body).strip()
        if not title or len(title) > TITLE_LIMIT or not body or len(body) > BODY_LIMIT:
            raise ValueError(f"A note needs a title (up to {TITLE_LIMIT} chars) and text (up to {BODY_LIMIT} chars)")
        with closing(self.connect()) as db, db:
            if previous and previous != title:
                if db.execute("SELECT 1 FROM notes WHERE title=?", (title,)).fetchone():
                    raise ValueError(f"Another note is already titled {title!r}")
                db.execute("DELETE FROM notes WHERE title=?", (previous,))
            db.execute("INSERT INTO notes (title,body) VALUES (?,?) ON CONFLICT(title) DO UPDATE "
                       "SET body=excluded.body, updated=CURRENT_TIMESTAMP", (title, body))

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
