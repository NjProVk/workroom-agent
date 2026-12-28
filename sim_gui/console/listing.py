"""A list on the terminal's other screen: the chats, the settings, the files that were changed. What is typed is searched for in it, the arrows go
through it, and under it stands more of the chosen row. The last line says which keys work now.
"""
from __future__ import annotations

from .asking import hint, rule
from .field import Field
from .finder import Finder
from .keys import Key
from .story import WIDEST
from .text import At, cut_line, one_line, row, said, wide, width, wrap

SEARCHED = {"text", "paste", "backspace", "ctrl-backspace", "alt-backspace", "ctrl-w", "ctrl-u", "undo"}  # the keys of the search; all others are the list's


class Row:
    """key: what it is told by from the others; group: the heading it stands under; told: (its name, other words for it, the rest), for the search."""
    __slots__ = ("key", "group", "told", "data")

    def __init__(self, key, group: str, told: tuple, data=None):
        self.key, self.group, self.told, self.data = key, group, told, data


class Listing:
    title, nothing = "", "settingsSearchNothing"  # words of the locales
    searches = True   # what is typed is looked for
    loose = True      # ... with other endings too, when nothing has it as it is

    def __init__(self, talk, query: str = ""):
        self.talk, self.words = talk, talk.words
        self.find, self.at, self.top, self.height = Field(), None, 0, 10   # what is searched for; the chosen row's key; the first line that is seen; and how many are
        self.find.put(one_line(query))
        self.rows, self.shown, self.finder = [], [], None  # all there are, and those that answer the search
        self.typing = None    # (its label, the field, what is done with the words, whether they are secret): written here in place of the search
        self.told = None      # (style, words) over the keys, until the next one is pressed
        self.wakes = None     # when it has to be drawn though nothing comes
        self.room = 80

    # What each list says for itself --------------------------------------------------------------------------------------------
    def line(self, one: Row, room: int) -> list:
        """The row in so many cells; its mark is put before it."""
        return [(one.told[0], "")]

    def about(self, one: Row, room: int, most: int) -> list:
        """What stands under the list while the row is chosen."""
        return []

    def keys(self, one: Row | None) -> list[str]:
        """What may be pressed besides Esc, the most needed first."""
        return []

    def right(self) -> list:
        """At the right of its title."""
        return []

    def heading(self) -> str:
        return self.words(self.title)

    def asks(self) -> str:
        """What the choice is about, under the title."""
        return ""

    def leaving(self) -> str:
        """What Esc does, in words."""
        return self.words("askKeyEsc")

    def act(self, key: Key, one: Row | None) -> str | None:
        """A key that is not the search's; "close": back to the conversation."""

    def widths(self, room: int) -> None:
        """The columns of the rows that are shown, before they are drawn."""

    def news(self, event: dict) -> None:
        """Something has changed in the app."""

    def tick(self, now: float) -> None:
        """The time it wanted to be woken at has come."""

    # The rows --------------------------------------------------------------------------------------------------------------------
    def fill(self, rows: list[Row]) -> None:
        self.rows, self.finder = rows, None
        self.look()

    def look(self, anew: bool = False) -> None:
        """The rows for what is searched for, those of one heading together. anew: the best of them is chosen."""
        query, before = self.find.text, [one.key for one in self.shown]
        if query.strip():
            self.finder = self.finder or Finder(self.rows, lambda one: one.told, self.words.minor())
            found = self.finder.pick(query, loose=self.loose)
            order = {group: number for number, group in reversed(list(enumerate(dict.fromkeys(one.group for one in found))))}
            self.shown = sorted(found, key=lambda one: order[one.group])
        else:
            self.shown = list(self.rows)
        keys = [one.key for one in self.shown]
        if anew or self.at not in keys:  # one that is gone: the row that stands where it stood
            stood = 0 if anew or self.at not in before else min(before.index(self.at), len(keys) - 1)
            self.at = keys[stood] if keys else None

    def chosen(self) -> Row | None:
        return next((one for one in self.shown if one.key == self.at), None)

    def move(self, by: int) -> None:
        if self.shown:
            here = next((number for number, one in enumerate(self.shown) if one.key == self.at), 0)
            self.at = self.shown[max(0, min(len(self.shown) - 1, here + by))].key

    # The keys --------------------------------------------------------------------------------------------------------------------
    def press(self, key: Key) -> str | None:
        name, self.told = key.name, None
        if self.typing is not None:
            return self.write(key)
        one = self.chosen()
        if name == "esc" and self.find.text and not self.sought():
            self.find.put("")
            self.look()
            self.searched()
            return None
        if name in ("esc", "ctrl-c") or name == "ctrl-d" and not self.find.text:
            return "close"
        move = {"up": -1, "down": 1, "pgup": -max(1, self.height - 1), "pgdn": max(1, self.height - 1), "home": -10 ** 6, "end": 10 ** 6, "ctrl-p": -1}.get(name)
        if move:
            return self.move(move)
        if self.searches and name in SEARCHED and not (key.text == " " and not self.find.text):
            before = self.find.text
            self.find.press(Key("paste", one_line(key.text)) if name == "paste" else key, 1000)
            if self.find.text != before:
                self.look(anew=True)
                self.searched()
            return None
        return self.act(key, one)

    def sought(self) -> bool:
        """Whether the list was opened with these words, and closing it is what Esc means."""
        return False

    def searched(self) -> None:
        """Something else is searched for."""

    def writing(self) -> tuple[str, str]:
        """What Enter and Esc do while something is written."""
        return self.words("askKeySave"), self.words("askKeyNot")

    def ask_for(self, label: str, text: str, then, secret: bool = False) -> None:
        """then(words): with Enter. Esc takes nothing."""
        field = Field()
        field.put(text)
        self.typing = label, field, then, secret

    def write(self, key: Key) -> None:
        _label, field, then, _secret = self.typing
        if key.name in ("esc", "ctrl-c"):
            self.typing = None
        elif field.press(key, max(8, self.room - 5)) == "send":
            self.typing = None
            then(field.text.strip())

    # On the screen ---------------------------------------------------------------------------------------------------------------
    def lines(self, columns: int, rows: int) -> tuple[list, tuple | None]:
        t, self.room = self.words, min(columns, WIDEST)
        room, one, gap = self.room, self.chosen(), [[]] if rows > 13 else []
        head = [(self.heading(), "b"), ("   ", "")] + ([(t("consoleFind") + " ", "d"), (self.find.text, "")] if self.typing is None and self.searches else [])
        cursor = (0, min(wide(head), room - 1)) if self.searches else None
        right = self.right() or []
        right = right if wide(head) + 2 + wide(right) <= room else []  # it is whole, or it is not there: half a command helps nobody
        head = [row(head, right, room), *([*gap, *wrap([(self.asks(), "")], room)] if self.asks() else [])]
        about, place = self.under(one, room, max(3, (rows - 2) // 2))
        note = [cut_line([({"r": "✗ ", "g": "✓ ", "y": "! "}.get(self.told[0], "· "), self.told[0] or "d"), (self.told[1], "")], room)] if self.told else []
        if not note and self.talk.asking is not None and not self.minds(self.talk.chats.open):
            note = [cut_line([("! ", "y"), (t("consoleAsksBehind"), "")], room)]
        done, back = self.writing() if self.typing is not None else ("", self.leaving())
        foot = [*note, row(hint([done] if done else self.keys(one), room - width(back) - 3), [(back, "d")], room)]
        free = max(1, rows - len(head) - 2 * len(gap) - len(foot) - (len(about) + len(gap) if about else 0))
        body, above, below = self.window(room, free)
        if below and gap and about and free > 4:  # how many more there are stands on a line of its own then
            body, above, below = self.window(room, free - 1)
            body = [*body, [(f"  ↓ {t('stepMoreLines', lines=t.number(below))}", "d")]]
            below = 0
        out = [*head, *([[(f"  ↑ {t('stepMoreLines', lines=t.number(above))}", "d")]] if above and gap else gap), *body,
               *([[(f"  ↓ {t('stepMoreLines', lines=t.number(below))}", "d")]] if below and gap else gap if about else [])]
        if place is not None:
            cursor = (len(out) + place[0], place[1])
        out += about
        out += [[]] * max(0, rows - len(out) - len(foot))
        return [*out[:rows - len(foot)], *foot], cursor

    def minds(self, _chat: dict | None) -> bool:
        """Whether the list itself shows that the open chat asks."""
        return False

    def under(self, one: Row | None, room: int, most: int) -> tuple[list, tuple | None]:
        """What stands under the rows, and the cursor in it while something is written there."""
        if self.typing is not None:
            label, field, _then, secret = self.typing
            lines, place, above, below = field.draw(max(1, room - 5), max(1, most - 3))
            if secret:
                lines = [[("•" * wide(line), "")] for line in lines]
            out = [[("  ", ""), (label, "d")], [("  ", ""), *rule(room - 2, self.words, above)], *[[("  › " if not number else "    ", "g"), *line] for number, line in enumerate(lines)],
                   [("  ", ""), *rule(room - 2, self.words, below, True)]]
            return out, (2 + place[0], place[1] + 4)
        if one is None:
            return [[("  ", ""), *line] for line in wrap([(self.words(self.nothing), "d")], room - 2)], None
        return [[("  ", ""), *(At(piece.column + 2) if isinstance(piece, At) else piece for piece in line)] if line else [] for line in self.about(one, room - 2, most)[:most]], None

    def window(self, room: int, free: int) -> tuple[list, int, int]:
        """The rows that are seen, how many are over them, and under."""
        self.widths(room - 3)
        body, group = [], None  # the headings, and the numbers of the rows
        for number, one in enumerate(self.shown):
            if one.group != group and one.group:
                body.append(one.group)
            group = one.group
            body.append(number)
        here = next((number for number, one in enumerate(body) if isinstance(one, int) and self.shown[one].key == self.at), 0)
        first = here - 1 if here and isinstance(body[here - 1], str) and free > 1 else here  # with its heading
        self.top = max(0, min(self.top, first, len(body) - free))
        self.top = max(self.top, here - free + 1)
        seen, out = body[self.top:self.top + free], []
        self.height = max(1, sum(isinstance(one, int) for one in seen))
        for one in seen:
            if isinstance(one, str):
                out.append([("  " + one, "d")])
            else:
                chosen = self.shown[one].key == self.at
                line = cut_line(self.line(self.shown[one], room - 3), room - 3)
                line = [(" › " if chosen else "   ", ""), *(At(piece.column + 3) if isinstance(piece, At) else piece for piece in line)]
                out.append([piece if isinstance(piece, At) or not chosen else (piece[0], piece[1] + "R") for piece in line])
        rest = body[self.top + free:]
        return out, sum(isinstance(one, int) for one in body[:self.top]), sum(isinstance(one, int) for one in rest)

    def plain(self, most: int = 200) -> list[str]:
        """The rows as lines of words, for a terminal that cannot be drawn on and for a file."""
        self.widths(10 ** 6)
        return [said(self.line(one, 10 ** 6)).rstrip() for one in self.shown[:most]]
