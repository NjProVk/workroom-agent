"""The field a message is written in: its words, its cursor and the keys that change them, as a shell and an editor have them."""
from __future__ import annotations

import re

from . import numbering
from .keys import Key
from .text import bare, cell

WORD = re.compile(r"\w+|[^\w\s]+")
STEPS = 200  # that can be undone


class Field:
    def __init__(self):
        self.text, self.at = "", 0
        self.column = None   # where up and down want to stand, over lines that are shorter
        self.taken = ""      # what Ctrl+K, Ctrl+U and Ctrl+W took: Ctrl+Y puts it in
        self.undone, self.redone, self.doing = [], [], ""
        self.marked = None   # the words and the cursor as a new item of a list left them: Backspace takes its mark whole
        self.past, self.place, self.draft = [], None, ""  # the messages sent before, the oldest first; where among them; what was being written

    def put(self, text: str = "", at: int | None = None) -> None:
        """Other words in place of these."""
        if text != self.text:
            self.remember("put")
        self.text, self.at, self.column, self.place = text, len(text) if at is None else at, None, None

    def sent(self) -> None:
        """They are on their way: the field is empty, and Up brings them back."""
        self.keep(self.text)
        self.text, self.at, self.undone, self.redone, self.doing, self.place = "", 0, [], [], "", None

    def keep(self, text: str) -> None:
        text = text.strip("\n")
        if text.strip() and self.past[-1:] != [text]:
            self.past.append(text)

    # The keys ------------------------------------------------------------------------------------------------------------
    def press(self, key: Key, room: int) -> str | None:
        """"typed": the field has taken it; "send": its words are to be sent; None: it means nothing here."""
        name = key.name
        if name in ("text", "paste"):
            self.insert(bare(key.text), name == "paste")
        elif name == "enter" and self.text[:self.at].endswith("\\"):  # where a terminal does not tell Shift+Enter from Enter
            self.new_line(1)
        elif name in ("enter", "ctrl-enter"):
            return "send"
        elif name in ("alt-enter", "shift-enter"):
            self.new_line()
        elif name == "backspace" and self.marked == (self.text, self.at):
            self.remember("paste")
            (self.text, self.at), self.place = numbering.without(self.text, self.at), None
        elif action := ACTIONS.get(name):
            action(self)
        elif name in ("up", "down"):
            self.over_lines(-1 if name == "up" else 1, room)
        else:
            return None
        if name not in ("up", "down"):
            self.column = None
        return "typed"

    def insert(self, words: str, whole: bool = False) -> None:
        if not words:
            return
        self.remember("paste" if whole else "insert")
        self.doing = "space" if words[-1].isspace() else self.doing  # the next word is one more step
        self.text, self.at, self.place = self.text[:self.at] + words + self.text[self.at:], self.at + len(words), None

    def new_line(self, instead: int = 0) -> None:
        """instead: how many signs before the cursor asked for it and go."""
        self.remember("paste")
        self.text, self.at, marked = numbering.new_line(self.text[:self.at - instead] + self.text[self.at:], self.at - instead)
        self.place, self.marked = None, (self.text, self.at) if marked else None

    def remember(self, doing: str) -> None:
        """What is typed one after another is undone at once, up to a space; a paste and a word taken away by themselves."""
        if doing != self.doing or doing not in ("insert", "delete"):
            self.undone.append((self.text, self.at))
            del self.undone[:-STEPS]
        self.redone, self.doing = [], doing

    def undo(self, back=True) -> None:
        source, target = (self.undone, self.redone) if back else (self.redone, self.undone)
        while source:
            text, at = source.pop()
            if text != self.text:
                target.append((self.text, self.at))
                self.text, self.at = text, at
                break
        self.doing = ""

    def cut(self, begin: int, end: int, doing: str = "delete") -> None:
        if begin == end:
            return
        self.remember(doing)
        if doing == "take":
            self.taken = self.text[begin:end]
        self.text, self.at, self.place = self.text[:begin] + self.text[end:], begin, None

    # Where things are ------------------------------------------------------------------------------------------------------
    def before(self, at: int) -> int:
        """The sign before this place, with the marks that stand over it and those joined to it."""
        at = max(0, at - 1)
        while at and (cell(self.text[at]) == 0 and self.text[at] not in "\n\t" or self.text[at - 1] == "\u200d"):
            at -= 1
        return at

    def after(self, at: int) -> int:
        at = min(len(self.text), at + 1)
        while at < len(self.text) and (cell(self.text[at]) == 0 and self.text[at] not in "\n\t" or self.text[at - 1] == "\u200d"):
            at += 1
        return at

    def word_before(self) -> int:
        return max((found.start() for found in WORD.finditer(self.text) if found.start() < self.at), default=0)

    def word_after(self) -> int:
        return next((found.end() for found in WORD.finditer(self.text) if found.end() > self.at), len(self.text))

    def line_begin(self) -> int:
        return self.text.rfind("\n", 0, self.at) + 1

    def line_end(self) -> int:
        end = self.text.find("\n", self.at)
        return len(self.text) if end < 0 else end

    def rows(self, room: int) -> list[tuple[int, int]]:
        """The lines on the screen, as places in the text. A word goes over whole; the space after the last one that fits stays with it."""
        out, begin = [], 0
        for line in self.text.split("\n"):
            start, at, space, wide = begin, begin, None, 0
            while at < begin + len(line):
                size = cells(self.text[at])
                if wide + size > room and not self.text[at].isspace():
                    cut = space if space and space > start else at
                    if cut == start:
                        break  # not even one sign fits
                    out.append((start, cut))
                    start, space = cut, None
                    wide = sum(map(cells, self.text[start:at]))
                    continue
                wide += size
                at += 1
                if self.text[at - 1].isspace():
                    space = at
            out.append((start, begin + len(line)))
            begin += len(line) + 1
        return out

    def over_lines(self, way: int, room: int) -> None:
        rows = self.rows(room)
        row = self.row(rows)
        if not 0 <= row + way < len(rows):
            return self.through_past(way)
        if self.column is None:
            self.column = sum(map(cells, self.text[rows[row][0]:self.at]))
        begin, end = rows[row + way]
        at, wide = begin, 0
        last = row + way == len(rows) - 1 or rows[row + way + 1][0] > end  # else the place after its last sign is the next line's first
        while at < (end if last else end - 1) and wide + cells(self.text[at]) <= self.column:
            wide += cells(self.text[at])
            at += 1
        self.at = at

    def row(self, rows) -> int:
        return next(number for number in reversed(range(len(rows))) if rows[number][0] <= self.at)

    def through_past(self, way: int) -> None:
        place = len(self.past) if self.place is None else self.place
        if not 0 <= place + way <= len(self.past) or way > 0 and self.place is None:
            return
        if self.place is None:
            self.draft = self.text
        place += way
        self.text = self.draft if place == len(self.past) else self.past[place]
        self.at, self.doing, self.undone, self.redone = len(self.text), "", [], []
        self.place = None if place == len(self.past) else place

    # On the screen ----------------------------------------------------------------------------------------------------------
    def draw(self, room: int, most: int) -> tuple[list, tuple, int, int]:
        """(its lines, (row, column) of the cursor, how many lines are out of sight above, and below)."""
        rows = self.rows(room)
        row = self.row(rows)
        top = min(max(0, row - most + 1), max(0, len(rows) - most)) if len(rows) > most else 0
        begin = rows[row][0]
        column = min(room, sum(map(cells, self.text[begin:self.at])))
        shown = rows[top:top + most]
        return [[(self.text[one:end].replace("\t", " " * TAB), "")] for one, end in shown], (row - top, column), top, len(rows) - top - len(shown)


TAB = 4


def cells(sign: str) -> int:
    return TAB if sign == "\t" else cell(sign)


ACTIONS = {
    "left": lambda f: setattr(f, "at", f.before(f.at)), "right": lambda f: setattr(f, "at", f.after(f.at)),
    "ctrl-b": lambda f: setattr(f, "at", f.before(f.at)), "ctrl-f": lambda f: setattr(f, "at", f.after(f.at)),
    **dict.fromkeys(("ctrl-left", "alt-left", "alt-b"), lambda f: setattr(f, "at", f.word_before())),
    **dict.fromkeys(("ctrl-right", "alt-right", "alt-f"), lambda f: setattr(f, "at", f.word_after())),
    **dict.fromkeys(("home", "ctrl-a"), lambda f: setattr(f, "at", f.line_begin())),
    **dict.fromkeys(("end", "ctrl-e"), lambda f: setattr(f, "at", f.line_end())),
    "ctrl-home": lambda f: setattr(f, "at", 0), "ctrl-end": lambda f: setattr(f, "at", len(f.text)),
    "backspace": lambda f: f.cut(f.before(f.at), f.at), "shift-backspace": lambda f: f.cut(f.before(f.at), f.at),
    **dict.fromkeys(("delete", "ctrl-d"), lambda f: f.cut(f.at, f.after(f.at))),
    **dict.fromkeys(("ctrl-w", "ctrl-backspace", "alt-backspace"), lambda f: f.cut(f.word_before(), f.at, "take")),
    **dict.fromkeys(("alt-d", "ctrl-delete", "alt-delete"), lambda f: f.cut(f.at, f.word_after(), "take")),
    "ctrl-u": lambda f: f.cut(f.line_begin() if f.at > f.line_begin() else max(0, f.at - 1), f.at, "take"),
    "ctrl-k": lambda f: f.cut(f.at, f.line_end() if f.at < f.line_end() else min(len(f.text), f.at + 1), "take"),
    "ctrl-y": lambda f: f.insert(f.taken, True),
    **dict.fromkeys(("undo", "ctrl-_", "alt-z"), lambda f: f.undo()), **dict.fromkeys(("redo", "alt-shift-z"), lambda f: f.undo(False)),
}
