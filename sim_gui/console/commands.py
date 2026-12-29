"""The commands: "/" and a word. Each has a name in the reader's language and one in English, which works in every language; and the word that is
typed is looked for among the settings, the skills and the user's own commands as well, so nothing has to be remembered.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from sim_gui import i18n

from .finder import Finder
from .keys import Key
from .listing import Row
from .text import At, cut, cut_line, one_line, width


class Command(NamedTuple):
    name: str
    group: str         # the line under the field it stands in
    takes: bool = False  # whether words may follow it


GROUPS = {"chats": "consoleGroupChats", "work": "consoleGroupWork", "project": "consoleGroupProject", "self": "consoleGroupSelf", "other": "consoleGroupOther"}
COMMANDS = [Command(*one) for one in (
    ("chats", "chats", True), ("new", "chats", True), ("find", "chats", True), ("branch", "chats"), ("export", "chats", True),
    ("model", "work", True), ("mode", "work"), ("plan", "work"), ("rights", "work"), ("changes", "work"), ("revert", "work"), ("goal", "work", True), ("compact", "work", True),
    ("continue", "work"), ("again", "work"), ("file", "work", True), ("copy", "work"),
    ("memory", "project"), ("locks", "project", True), ("secrets", "project", True), ("rules", "project"), ("library", "project", True),
    ("schedule", "self"), ("queue", "self", True), ("watchers", "self"), ("notifications", "self"),
    ("mcp", "other"), ("skills", "other"), ("usage", "other"), ("settings", "other", True), ("help", "other"), ("exit", "other"))]
BY_NAME = {one.name: one for one in COMMANDS}
# As other programs of this kind call them.
ALIASES = {"quit": "exit", "q": "exit", "clear": "new", "resume": "chats", "sessions": "chats", "search": "find", "fork": "branch", "undo": "revert", "diff": "changes", "permissions": "rights", "cost": "usage",
           "stats": "usage", "config": "settings", "remember": "memory", "retry": "again", "attach": "file", "tasks": "queue", "models": "model", "instructions": "rules", "?": "help"}
# The engine's own, which go to it as a message does.
ENGINE = {"rewind", "vision", "recall-session", "subagents", "skill", "skills"}
USUAL = ("model", "chats", "rights", "changes", "settings", "help")  # what stands there before a letter is typed
TYPED = re.compile(r"/([^\s/]*)(?:\s+(.*))?", re.S)
MOST = 7  # rows that are found


def names(words) -> dict:
    """{command: its name in the reader's language}."""
    given = i18n.strings(words.language).get("consoleCommands") or {}
    return {one.name: str(given.get(one.name) or one.name) for one in COMMANDS}


def meant(words, typed: str) -> str:
    """The command that is called so, in the reader's language or in English; "": none."""
    typed = typed.lower()
    if typed in BY_NAME or typed in ALIASES:
        return ALIASES.get(typed, typed) if typed not in BY_NAME else typed
    return next((name for name, own in names(words).items() if own.lower() == typed), "")


def slash(words, name: str) -> str:
    return "/" + names(words)[name]


class Menu:
    """What stands under the message field while a command is typed in it."""
    def __init__(self, talk):
        self.talk, self.words, self.at, self.typed, self.finder, self.of = talk, talk.words, 0, "", None, None
        self.skills = None  # the installed ones, once they were asked for
        self.room = len(USUAL)

    def on(self) -> bool:
        text = self.talk.field.text
        return self.talk.known and text.startswith("/") and "\n" not in text and TYPED.fullmatch(text) is not None

    # What is found ---------------------------------------------------------------------------------------------------------------
    def rows(self) -> list[Row]:
        """The rows for what is typed, the first of them chosen when it has changed."""
        text = self.talk.field.text
        if text != self.typed:
            self.typed, self.at = text, 0
        word, rest = TYPED.fullmatch(text).groups()
        if self.skills is None:
            self.skills = []
            self.talk.ask("skills", self.told)
        if (rest is not None or re.search(r"\s$", text)) and (whole := self.whole(word)):  # its name is whole, and what follows is for it
            return whole
        if not word:
            return [self.command(name) for name in USUAL[:self.room]]
        found = self.look().pick(text[1:], named=True)  # else all of it are the words of what is looked for: "/чтоб не спрашивал"
        first = meant(self.words, word)
        found = [*(one for one in found if one.key == ("command", first)), *(one for one in found if one.key != ("command", first))] or ([self.command(first)] if first else [])
        kinds = [[one for one in found if one.key[0] == "command" or one.key[0] in ("own", "skill")], [one for one in found if one.key[0] == "setting"]]
        return kinds[0][:MOST if not kinds[1] else MOST - min(3, len(kinds[1]))] + kinds[1][:max(3, MOST - len(kinds[0]))]

    def whole(self, word: str) -> list[Row]:
        if name := meant(self.words, word):
            return [self.command(name)]
        return [one for one in self.look().rows if one.key in (("own", word.lower()), ("skill", word.lower()))][:1]

    def told(self, result, refused) -> None:
        self.skills, self.finder = result or [] if not refused else [], None

    def look(self) -> Finder:
        from .settings_page import Settings
        t, values = self.words, self.talk.settings
        of = t.language, id(values), len(self.skills or [])
        if self.finder is None or self.of != of:
            own = values.get("custom_commands") or []
            settings = Settings(self.talk)
            rows = [self.command(one.name) for one in COMMANDS]
            rows += [Row(("own", one["name"]), "", (one["name"], one_line(one.get("description") or one.get("text"), 120), ""), one) for one in own]
            rows += [Row(("skill", one["name"]), "", (one["name"], "", one_line(one.get("description"), 300)), one) for one in self.skills or [] if not one.get("overridden") and one["name"] not in {row["name"] for row in own}]
            rows += [Row(("setting", one.key), "", (f"{one.group}, {one.told[0]}", one.told[1], one.told[2]), (settings, one)) for one in settings.rows if not isinstance(one.key, tuple)]
            self.finder, self.of = Finder(rows, lambda one: one.told, t.minor()), of
        return self.finder

    def command(self, name: str) -> Row:
        t, own = self.words, names(self.words)[name]
        also = " ".join((i18n.strings(language).get("consoleAlso") or {}).get(name, "") for language in dict.fromkeys((t.language, "en")))
        return Row(("command", name), "", (f"{own} {name}", f"{also} {' '.join(alias for alias, meaning in ALIASES.items() if meaning == name)}", t("consoleCmd_" + name)))

    # On the screen ---------------------------------------------------------------------------------------------------------------
    def lines(self, room: int, most: int) -> list:
        t, word, groups = self.words, TYPED.fullmatch(self.talk.field.text)[1], self.groups(room)
        self.room = max(2, most - 1 - len(groups))  # with nothing typed all their names are worth more than what is used most
        rows = self.rows()
        self.at = min(self.at, max(0, len(rows) - 1))
        left = [self.left(one) for one in rows]
        column = min(max([10, *(width(words) for words, _style in left)]), max(10, room // 3)) + 3
        out = []
        for number, one in enumerate(rows[:most]):
            chosen, value = number == self.at, self.value(one)
            free = room - 3 - column - (width(value[0]) + 3 if value[0] else 0)
            line = [(" › " if chosen else "   ", ""), (cut(left[number][0], column - 2), left[number][1]), At(3 + column), (cut(self.about(one), max(8, free)), ""),
                    *([At(room - width(cut(value[0], room // 3))), (cut(value[0], room // 3), value[1])] if value[0] and free > 8 else [])]
            out.append(cut_line([piece if isinstance(piece, At) or not chosen else (piece[0], piece[1] + "R") for piece in line], room))
        if not rows:
            out.append(cut_line([("   ", ""), (t("consoleNoCommand"), "d")], room))
        whole = " " in self.talk.field.text and bool(self.whole(word))
        if whole and rows[0].key[0] == "command" and (example := t("consoleEg_" + rows[0].key[1]) if t.has("consoleEg_" + rows[0].key[1]) else ""):
            out += [[], cut_line([("  ", ""), (t("consoleEg", example=f"{slash(t, rows[0].key[1])} {example}"), "d")], room)]
        if not whole and len(out) + 1 + len(groups) <= most:
            out += [[], *groups]
            if t.language != "en" and not word and len(out) + 2 <= most:
                out += [[], cut_line([("  ", ""), (t("consoleEnglishToo"), "d")], room)]
        return out

    def groups(self, room: int) -> list:
        """All of them, by what they are about."""
        t, own, out = self.words, names(self.words), []
        lead = max(width(t(title)) for title in GROUPS.values()) + 5
        for group, title in GROUPS.items():
            line, at = [("  " + t(title), "d"), At(lead)], lead
            for one in COMMANDS:
                if one.group != group:
                    continue
                words = "/" + own[one.name]
                if at > lead and at + 2 + width(words) > room:
                    out.append(line)
                    line, at = [("", ""), At(lead)], lead
                line.append((("  " if at > lead else "") + words, ""))
                at += width(words) + 2 * (at > lead)
            out.append(line)
        return [cut_line(line, room) for line in out]

    def left(self, one: Row) -> tuple[str, str]:
        kind, name = one.key
        return (self.words("consoleSetting"), "d") if kind == "setting" else (slash(self.words, name) if kind == "command" else "/" + name, "")

    def about(self, one: Row) -> str:
        return one.told[0] if one.key[0] == "setting" else one.told[2] if one.key[0] == "command" else one.told[1] or one.told[2]

    def value(self, one: Row) -> tuple[str, str]:
        """What it is now, at the right."""
        t, talk, (kind, name) = self.words, self.talk, one.key
        if kind == "setting":
            page, row = one.data
            return page.said(row.data, page.value(row.data))[0], "d"
        if kind != "command":
            return t("commandOwnBadge" if kind == "own" else "commandSkillBadge"), "d"
        from .talk import RIGHTS_WORDS
        chat, waits = talk.chats.open or {}, len(talk.waiting())
        changes = (chat.get("changes") or {}).get("own") or chat.get("changes") or {}
        stats = chat.get("stats") or {}
        used, limit = int(stats.get("context_used") or 0), int(stats.get("ctx_limit") or 0)
        said = {"model": re.split(r"[\\/]", talk.model)[-1], "mode": t("modeName_" + str(talk.settings.get("mode") or "agent")).lower() if t.has("modeName_" + str(talk.settings.get("mode") or "agent")) else "",
                "rights": t(RIGHTS_WORDS.get(talk.rights, "rightsAsk")), "chats": t.count("consoleChats", waits) if waits else "", "changes": t.count("layerFiles", changes["count"]) if changes.get("count") else "",
                "compact": t("consoleContext", percent=max(1, round(100 * used / limit))) if used and limit else "", "goal": one_line((chat.get("goal") or {}).get("condition"), 40)}.get(name, "")
        return one_line(said), "y" if name == "chats" and waits else "d"

    # The keys --------------------------------------------------------------------------------------------------------------------
    def press(self, key: Key) -> bool:
        """Whether it was for the menu; all others are the field's."""
        rows, field = self.rows(), self.talk.field
        if key.name in ("up", "down") and rows:
            self.at = max(0, min(len(rows) - 1, self.at + (1 if key.name == "down" else -1)))
        elif key.name == "esc":
            field.put("")
        elif key.name == "tab" and rows and rows[self.at].key[0] != "setting":
            field.put(self.left(rows[self.at])[0] + " ")
        elif key.name == "enter" and rows:
            self.run(rows[self.at])
        elif key.name != "tab":
            return False
        return True

    def run(self, one: Row) -> None:
        """Enter: the chosen row is done, with what was written after its name."""
        field, (kind, name) = self.talk.field, one.key
        rest = (TYPED.fullmatch(field.text)[2] or "").strip()
        if kind == "skill" and not rest:  # it wants a task
            return field.put(f"/{name} ")
        field.keep(field.text if rest else self.left(one)[0] if kind != "setting" else field.text)
        field.put("")
        if kind == "setting":
            return self.talk.command("settings", at=name)
        if kind == "command":
            return self.talk.command(name, rest)
        return self.talk.own_command(name, f"/{name} {rest}".strip(), one.data if kind == "own" else None)
