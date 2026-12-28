"""The settings, the window's own, in one list: found by any word people call them, with what each of them is now and a mark on those that were
changed. What takes more than a value (the look of the window, a list of servers) stands at the end, and is done on the page.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from sim_gui import i18n

from .commands import slash
from .keys import Key
from .listing import Listing, Row
from .settings_table import PAGES, ROWS
from .text import At, cut, one_line, width, wrap
from .words import VARIABLE, chosen_here

RIGHTS = {"default": "rightsAsk", "acceptEdits": "rightsEdits", "plan": "rightsPlan", "bypassPermissions": "rightsAll"}
RIGHTS_MEAN = {"default": "askDesc", "acceptEdits": "editsDesc", "plan": "lookOnlyDesc", "bypassPermissions": "bypassDesc"}
PAUSE = 0.7       # seconds after the last arrow before the value is kept: on the way to it others are passed by
WRITTEN = {"number", "sampling", "text", "long", "secret"}  # what is typed in
PUT = re.compile(r"@(\w+)((?:\|[^@|]*)*)")
HERE = {"mcp": "mcp", "skills": "skills", "schedules": "schedule", "locks": "locks", "servers": "model", "statistics": "usage"}  # pages that are lists of their own here: the command that opens each


class Setting(NamedTuple):
    """As settings_table.py has it."""
    key: str
    page: str
    section: str
    name: str
    help: str
    kind: str
    options: tuple
    needs: str
    limits: tuple


SETTINGS = {row[0]: Setting(*row) for row in ROWS}


def told(words, text: str) -> str:
    """The words of the table in the reader's language: "@askUserAfter|5", "0.5 @secondsShort"."""
    def put(found):
        values, english = found[2].split("|")[1:], i18n.strings("en").get(found[1])
        names = list(dict.fromkeys(re.findall(r"{(\w+)}", english))) if isinstance(english, str) else []
        return words(found[1], **{name: value for name, value in zip(names, values) if not value.startswith("{")})
    return re.sub(r"^\d+(?:\.\d+)?(?= )", lambda found: words.number(found[0], 1), PUT.sub(put, text))


class Settings(Listing):
    title = "settings"

    def __init__(self, talk, query: str = "", at: str = ""):
        """at: the setting it is opened at."""
        super().__init__(talk, query)
        self.pending = {}    # {setting: the value the arrows have come to}, kept when they rest
        self.sure = ""       # the secret whose removal was asked for once
        self.names = 20
        self.again()
        if at:
            self.at = at

    def again(self) -> None:
        t = self.words
        pages, also = {page: told(t, f"@{page}") for page, _help in PAGES}, i18n.strings(t.language).get("searchAlso") or {}
        own = i18n.strings(t.language).get("consoleAlso") or {}
        rows = [Row(one.key, pages[one.page], (told(t, one.name), f"{also.get(one.key, '')} {own.get(one.key, '')}",
                                               " ".join([told(t, one.help), told(t, one.section), pages[one.page], also.get(one.page, ""), one.key, *(told(t, words) for _value, words in one.options)])), one)
                for one in SETTINGS.values()]
        rows += [Row(("page", page), t("consoleOnPage"), (pages[page], f"{also.get(page, '')} {own.get(page, '')}", told(t, about)), about) for page, about in PAGES if page not in {one.page for one in SETTINGS.values()} or page in HERE]
        self.fill(rows)

    def news(self, event: dict) -> None:
        if event.get("type") == "settings":
            self.again()

    # What each of them is ---------------------------------------------------------------------------------------------------------
    def value(self, one: Setting):
        if one.key in self.pending:
            return self.pending[one.key]
        values = self.talk.settings
        if one.kind == "secret":
            return bool(values.get("has_" + one.key))
        return (values.get("sampling") or {}).get(one.key) if one.kind == "sampling" else values.get(one.key)

    def usual(self, one: Setting):
        """What it was before anybody changed it; None: that is not known, or there is no such thing."""
        return self.talk.defaults.get(one.key) if one.kind not in ("sampling", "secret") else None

    def changed(self, one: Setting) -> bool:
        value = self.value(one)
        if one.kind == "sampling":
            return value is not None
        usual = self.usual(one)
        return usual is not None and (str(value or "") if isinstance(usual, str) else value) != usual

    def said(self, one: Setting, value) -> tuple[str, str]:
        """(its words, their style)."""
        t = self.words
        if one.kind == "switch":
            return (t("settingOn"), "g") if value else (t("settingOff"), "d")
        if one.kind == "secret":
            return (t("consoleKept"), "") if value else (t("consoleNotKept"), "d")
        if one.kind == "rights":
            return t(RIGHTS.get(value, "rightsAsk")), "y" if value == "bypassPermissions" else ""
        if one.key == "theme" and value in ("light", "dark"):
            return t(value), ""
        if one.kind == "language":
            return str(i18n.strings(str(value)).get("languageName") or value), ""
        if one.kind == "sampling" and value is None:
            return t("consoleByServer"), "d"
        if one.kind == "choice":
            return next((told(t, words) for choice, words in one.options if choice == str(value)), str(value)), ""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return t.number(value, 3), ""
        return (one_line(value), "") if isinstance(value, str) and value.strip() else (t("settingEmpty"), "d") if isinstance(value, str) or value is None else (t("consoleThere"), "d")

    # A row and what is under it ---------------------------------------------------------------------------------------------------
    def widths(self, room: int) -> None:
        self.names = min(max((width(one.told[0]) for one in self.shown), default=20), max(16, room // 2))

    def line(self, row: Row, room: int) -> list:
        name = (cut(row.told[0], self.names), "")
        if isinstance(row.key, tuple):
            return [name, *([At(self.names + 3), (slash(self.words, HERE[row.key[1]]), "")] if row.key[1] in HERE else [])]
        one, mark = row.data, self.words("settingChanged")
        words, style = self.said(one, self.value(one))
        off = one.needs and not self.on(one.needs)
        free = room - self.names - 3 - (width(mark) + 3 if self.changed(one) else 0)
        turns = row.key == self.at and one.kind not in ("text", "long", "secret", "window", "sampling")
        words = cut(words, max(6, free - 4 if turns else free))
        return [name, At(self.names + 3), *([("‹ ", "")] if turns else []), (words, "d" if off else style), *([(" ›", "")] if turns else []),
                *([At(room - width(mark)), (mark, "y")] if self.changed(one) else [])]

    def on(self, key: str) -> bool:
        return self.talk.settings.get(key) not in (False, None, "", "off")

    def about(self, row: Row, room: int, most: int) -> list:
        t = self.words
        if isinstance(row.key, tuple):
            return [*wrap([(told(t, row.data), "")], room), *([] if row.key[1] in HERE else wrap([(t("consoleOnPageHow", command="workroom serve"), "y")], room))]
        one, out = row.data, []
        if width(row.told[0]) > self.names:
            out += wrap([(row.told[0], "b")], room)
        if one.kind == "rights":
            out += wrap([(t(RIGHTS_MEAN.get(self.value(one), "askDesc")), "y" if self.value(one) == "bypassPermissions" else "")], room)
        out += wrap([(told(t, one.help), "")], room) if one.help else []
        if len(one.options) > 2:
            now, words = str(self.value(one)), []
            for value, text in one.options:
                words += ([(", ", "d")] if words else []) + [(told(t, text), "b" if value == now else "d")]
            out += wrap([(t("consoleMayBe") + " ", "d"), *words], room)
        if one.needs and not self.on(one.needs):
            out += wrap([(t("consoleWorksWith", name=told(t, SETTINGS[one.needs].name) if one.needs in SETTINGS else t("locks")), "y")], room)
        if one.kind == "language" and t.language != self.value(one):
            out += wrap([(t("consoleLanguageHere", variable=VARIABLE) if chosen_here(t.environment) else t("consoleLanguageLeft", setting=f"{VARIABLE}={self.value(one)}"), "y")], room)
        if self.changed(one) and self.usual(one) is not None and one.kind != "window":
            out.append([(cut(t("settingDefaultIs", value=self.said(one, self.usual(one))[0]), room), "d")])
        if one.kind == "window":
            out += wrap([(t("consoleInWindow"), "y")], room)
        return out[:most]

    def right(self) -> list:
        settings = [one for one in SETTINGS.values()]
        return [(self.words("consoleChangedOf", changed=sum(map(self.changed, settings)), count=len(settings)), "d")]

    def keys(self, row: Row | None) -> list[str]:
        t = self.words
        if row is None:
            return []
        if isinstance(row.key, tuple):
            return [t("consoleKeyOpen")] if row.key[1] in HERE else []
        one = row.data
        back = [t("consoleKeyBack")] if self.changed(one) and one.kind != "window" else [t("consoleKeyForget")] if one.kind == "secret" and self.value(one) else []
        turns = [t("consoleKeyValue")] if one.kind not in ("text", "long", "secret", "window", "sampling") else []
        return [*turns, *([t("consoleKeyWrite")] if one.kind in WRITTEN else [t("consoleKeyTurn")] if one.kind == "switch" else []), *back]

    # The keys ---------------------------------------------------------------------------------------------------------------------
    def press(self, key: Key) -> str | None:
        sure, self.sure = self.sure, ""
        if key.name == "delete" and sure == self.at and self.typing is None:
            self.told = None
            return self.keep({"clear_" + sure: True})
        before = self.at
        did = super().press(key)
        if did == "close" or self.at != before:
            self.settle()
        return did

    def act(self, key: Key, row: Row | None) -> str | None:
        name = key.name
        if row is None:
            return None
        if isinstance(row.key, tuple):
            if name == "enter" and row.key[1] in HERE:
                self.talk.command(HERE[row.key[1]])
            return None
        one = row.data
        if name in ("left", "right"):
            return self.turn(one, 1 if name == "right" else -1)
        if name == "enter" or key.text == " ":
            if one.kind == "window":
                self.told = "y", self.words("consoleOnPageHow", command="workroom serve")
            elif one.kind in WRITTEN:
                self.write_in(one, row.told[0])
            else:
                self.turn(one, 1)
        elif name == "delete":
            self.back(one)
        return None

    def turn(self, one: Setting, way: int) -> None:
        """The next value, or the one before; it is kept once the arrows rest."""
        value = self.value(one)
        if one.kind == "switch":
            value = not value
        elif one.kind in ("choice", "rights", "language"):
            choices = [choice for choice, _words in one.options] or (list(RIGHTS) if one.kind == "rights" else list(i18n.names()))
            now = choices.index(str(value)) if str(value) in choices else 0
            value = choices[(now + way) % len(choices)]
            value = type(self.usual(one))(value) if isinstance(self.usual(one), int) else value
        elif one.kind == "number":
            value = int(value or 0)
            step = one.limits[2] if one.limits else 1 if value < 10 or value == 10 and way < 0 else 5 * 10 ** (len(str(value)) - 2)
            value = max(0, (value // step + way) * step if way > 0 or value % step == 0 else value // step * step)
            value = max(one.limits[0], min(one.limits[1], value)) if one.limits else value
        else:
            return
        self.pending[one.key], self.wakes = value, self.talk.clock() + PAUSE

    def tick(self, now: float) -> None:
        self.settle()

    def settle(self) -> None:
        self.wakes = None
        if self.pending:
            self.keep({key: value for key, value in self.pending.items() if value != self.talk.settings.get(key)})

    def keep(self, values: dict) -> None:
        def kept(result, refused):
            for key in values:
                self.pending.pop(key, None)
            if refused:
                self.told = "r", self.words.said(refused)
            elif isinstance(result, dict):
                self.talk.settings = result
            self.again()
        if values:
            self.talk.ask("save_settings", kept, **values)
        else:
            self.pending.clear()

    def write_in(self, one: Setting, name: str) -> None:
        value = self.value(one)
        text = "" if one.kind == "secret" or value is None else str(value)

        def then(words):
            if one.kind == "secret":
                return self.keep({one.key: words}) if words else None
            if one.kind == "sampling":
                return self.keep({"sampling": {**{key: kept for key, kept in (self.talk.settings.get("sampling") or {}).items() if key != one.key}, **({one.key: number} if (number := number_of(words)) is not None else {})}}) \
                    if not words or number_of(words) is not None else self.wrong()
            if one.kind == "number":
                return self.wrong() if number_of(words) is None else self.keep({one.key: int(number_of(words))})
            return self.keep({one.key: words})
        self.ask_for(name, text, then, secret=one.kind == "secret")

    def wrong(self) -> None:
        self.told = "r", self.words("consoleNeedsNumber")

    def back(self, one: Setting) -> None:
        if one.kind == "secret" and self.value(one):
            self.sure, self.told = one.key, ("y", self.words("consoleForgetSure"))
        elif one.kind == "sampling" and self.changed(one):
            self.keep({"sampling": {key: value for key, value in self.talk.settings["sampling"].items() if key != one.key}})
        elif one.kind != "window" and self.changed(one):
            self.pending.pop(one.key, None)
            self.keep({one.key: self.usual(one)})


def number_of(words: str) -> float | int | None:
    """As people write it: "0,7", "128 000"."""
    words = re.sub(r"[\s\u00a0]", "", words).replace(",", ".")
    try:
        number = float(words)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number
