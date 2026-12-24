"""A chat's memory: what its notes are saved with, what the agent is told of them, and which
of them an answer drew on.

The agent sees a note's term, its date and the name of the project it comes from. Neither a path nor another chat is
named to it: it would go and look what was done there.
"""
from __future__ import annotations

import json
import math
import re

from sim_gui.services.notebook import TASK, alike, terms

TEMPORARY = "*"  # in place of a project's name: a chat in a throwaway folder
SIMILAR = 3
PLAIN = re.compile(r"\d{1,2}|(?:19|20)\d\d(?:-\d\d){0,2}")  # a small number, a year, a day: they are everywhere
UNTIL_DOC = (' until: empty for what stays true (a note that is there keeps its term); a day like 2027-01-10 for what holds up to that day; '
             '"task" for what matters only to this chat\'s task; "always" to lift a term.')
# Words that most notes and most answers have, whatever they are about.
GENERIC = set(terms("user users project projects note notes file files пользователь проект заметка файл файлы работа работать "
                    "use uses using used make makes new also should will всегда только этот этого этом через после", 60))


class Memory:
    def __init__(self, books, chat, project):
        """books: the agent's notebooks by scope. project: the name its notes are signed with."""
        self.books = books
        self.origin = {"project": project, "chat": chat, "author": "agent"}
        self.begin()

    def begin(self, text=""):
        self.text = text  # the user's message
        self.attached, self.read, self.changed = [], {}, set()

    # What a note is saved with, and what is told of it ----------------------------------------------------
    def extras(self, until):
        return {"until": until.strip() or None, "origin": self.origin, "keep": True}

    def about(self, note):
        """What the agent is told of a note beside its title and text."""
        project = "a temporary chat" if note["project"] == TEMPORARY else note["project"]
        until = "the end of this chat's task" if note["until"] == TASK else note["until"]
        return {key: value for key, value in (("until", until), ("from_project", project), ("from", "a file the user loaded" if note["author"] == "file" else "")) if value}

    def line(self, note):
        return "".join(f", {key.replace('_', ' ')} {value}" for key, value in self.about(note).items())

    def saved(self, scope, title, body):
        """Of a new note: the older ones that seem to be about the same thing, for the agent to settle at once.
        What it leaves is asked of the user, on the memory's page."""
        title = title.strip()
        notes = [{**note, "scope": name} for name, book in self.books.items() for note in book.all() if (name, note["title"]) != (scope, title)]
        found = alike(notes, title, body)[:SIMILAR]
        if not found:
            return ""
        self.books[scope].set(title, rival=json.dumps({"scope": found[0]["scope"], "title": found[0]["title"]}, ensure_ascii=False))
        rows = "\n".join(f"- {note['title']!r} ({note['scope']}, written {note['updated'][:10]}{self.line(note)}): "
                         + " ".join(note["body"].split())[:300] for note in found)
        return ("\nYou have notes that seem to be about the same thing:\n" + rows + "\nIf one of them is no longer true, remove it with notebook_delete "
                "(the user can bring it back). If you cannot tell which is right, ask the user. If all of them hold, leave them.")

    # What the answer drew on ------------------------------------------------------------------------------
    def was_read(self, scope, note, start, end):
        key = (scope, note["title"])
        if start <= self.read.get(key, 0):
            self.read[key] = max(end, self.read.get(key, 0))

    def used(self, answer, calls):
        """The notes this turn's answer drew on, counted, as the page shows them under it: those the agent read whole,
        and those attached to the message whose words went into the answer or a call. A note it read to change it
        is there only for its words."""
        made = answer + "\n" + "\n".join(json.dumps(call.get("args") or {}, ensure_ascii=False, default=str)
                                         for call in calls if not str(call.get("name")).startswith("notebook_"))
        found = []
        for key in dict.fromkeys([*self.read, *self.attached]):
            scope, title = key
            note = self.books[scope].get(title)
            if note is None:
                continue
            whole = self.read.get(key, 0) >= len(note["body"]) and key not in self.changed
            if whole or drawn_on(note, self.text + " " + self.origin["project"], made):
                self.books[scope].count_use(note["title"])
                found.append({"scope": scope, **{name: note[name] for name in ("title", "project", "chat", "author", "updated") if note[name]}})
        return found


def marks(text):
    """What says by itself where it came from: a file's name, an address, a version, a number of three figures or more;
    of a path or an address, its parts as well."""
    found = set()
    for word in re.findall(r"\w[\w./\\:@+-]*\w", text.casefold()):
        for part in {word, *re.split(r"[/\\:@]+", word)}:
            if re.search(r"\w[._/\\@:]\w", part) or re.search(r"\d", part) and not PLAIN.fullmatch(part):
                found.add(part)
    return found


def names(text):
    """Words with a capital inside a sentence: a town, a person, a product."""
    return set(terms(" ".join(word for word in re.findall(r"(?<=[\w,] )[^\W\d_]{3,}", text) if word[0].isupper()), 200))


def drawn_on(note, said, made):
    """Whether what the agent made (its answer, its calls) has words of the note that the user's message has not:
    one that speaks for itself, or enough of the common ones."""
    text = f"{note['title']}\n{note['body']}"
    known, written = set(terms(said, 2000)), set(terms(made, 20000))
    if (marks(text) - marks(said)) & marks(made) or (names(note["body"]) - known - GENERIC) & written:
        return True
    fresh = set(terms(text, 400)) - known - GENERIC
    return len(fresh & written) >= max(2, min(6, math.ceil(len(fresh) / 4)))
