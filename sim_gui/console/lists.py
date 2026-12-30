"""The app's own things as lists: the files an agent has changed, what it remembers, what is closed to it, what starts by itself, what it can use.
Each is asked for by the same request as the window's page, and what is done here is done there. What takes a form stays on the page.
"""
from __future__ import annotations

from datetime import datetime
import os
import re
import subprocess
from urllib.parse import urlsplit

from .asking import changed, hint, rule
from .chat_list import small
from .commands import COMMANDS, GROUPS, names
from .keys import Key, latin
from .listing import Listing, Row
from .markdown import Answer
from .story import WIDEST
from .text import At, at_home, clean, cut, cut_line, one_line, row, width, wrap


class Sheet:
    """Something to read whole: it is scrolled, and left with Esc."""
    wakes = None

    def __init__(self, talk, title: str, body, right: str = "", keys: tuple = (), acts: dict | None = None):
        """body(room): all its lines. keys: what else may be pressed, in words; acts: {the key: what it does}."""
        self.talk, self.words, self.title, self.body, self.right, self.keys, self.acts, self.at, self.end, self.page = talk, talk.words, title, body, right, keys, acts or {}, 0, 0, 10
        self.back = None  # the list it was opened from

    def news(self, event: dict) -> None:
        pass

    def press(self, key: Key) -> str | None:
        if key.name in ("esc", "left", "ctrl-c") or key.name == "text" and latin(key.text) == "q":
            if self.back is None or key.name == "ctrl-c":
                return "close"
            self.talk.page = self.back
            return None
        if act := self.acts.get(key.name):
            return act()
        move = {"up": -1, "down": 1, "pgup": -self.page, "pgdn": self.page, "home": -10 ** 9, "end": 10 ** 9}.get(key.name, self.page if key.text == " " else 0)
        self.at = max(0, min(self.end, self.at + move))
        return None

    def lines(self, columns: int, rows: int) -> tuple[list, None]:
        t, room, free = self.words, min(columns, WIDEST), max(1, rows - 4)
        lines = self.body(room)
        self.end, self.page = max(0, len(lines) - free), max(1, free - 1)
        self.at = min(self.at, self.end)
        shown = lines[self.at:self.at + free]
        below = [(t("readerBelow", lines=t.count("layerLines", self.end - self.at)), "d")] if self.end > self.at else []
        return [row([(self.title, "b")], [(self.right, "d")], room), rule(room), *(cut_line(line, columns) for line in shown), *([[]] * (free - len(shown))), rule(room),
                row(hint([*self.keys, *([t("readerKeys")] if self.end else []), t("askKeyEsc")], room), below, room)], None


class Things(Listing):
    """A list the app is asked for."""
    method, empty = "", ""

    def __init__(self, talk, rest: str = "", query: str = ""):
        """rest: what was written after the command."""
        super().__init__(talk, query)
        self.data, self.first, self.sure = None, rest.strip(), None  # what the app has answered; what the command brought; what is removed with one more Delete
        self.load()

    @property
    def nothing(self) -> str:
        return "loading" if self.data is None else "settingsSearchNothing" if self.find.text.strip() else self.empty

    def about_chat(self) -> dict:
        return {"id": self.talk.chats.open["id"]} if self.talk.chats.open else {}

    def load(self) -> None:
        self.ask(self.method, **self.wanted())

    def wanted(self) -> dict:
        return self.about_chat()

    def ask(self, method: str, paths=None, **args) -> None:
        """A request whose answer is the list anew."""
        self.talk.ask(method, self.came, paths=paths, **args)

    def came(self, result, refused) -> None:
        if refused:
            self.told, self.data = ("r", self.words.said(refused)), self.data or {}
            return
        self.data = result
        self.fill(self.all())

    def all(self) -> list[Row]:
        return []

    def press(self, key: Key) -> str | None:
        sure, self.sure = self.sure, None
        if key.name == "delete" and self.typing is None and sure is not None and sure == self.at:
            self.told = None
            self.remove(self.chosen())
            return None
        return super().press(key)

    def remove(self, one: Row) -> None:
        """Delete was pressed twice: it is gone for good."""

    def surely(self, one: Row, words: str) -> None:
        self.sure, self.told = one.key, ("y", words)

    def pair(self, one: Row, room: int, words: str, style: str = "d", right: str = "") -> list:
        """The name, what it is now, and something at the edge."""
        names = min(max((width(each.told[0]) for each in self.shown), default=16), max(14, room // 2))
        return [(cut(one.told[0], names), ""), At(names + 3), (cut(words, max(6, room - names - 5 - width(right))), style), *([At(room - width(right)), (right, "d")] if right and room - width(right) > names + 8 else [])]

    @staticmethod
    def text(words: str, room: int) -> list:
        return [line for part in clean(words).strip().split("\n") for line in wrap([(part, "")], room)]


# What was changed ------------------------------------------------------------------------------------------------------------------
class Changes(Things):
    title, method, empty = "changes", "session_changes", "noSessionChanges"

    def __init__(self, talk, rest: str = ""):
        self.diffs, self.seen = {}, (talk.chats.open or {}).get("changes")
        super().__init__(talk, rest)

    def news(self, event: dict) -> None:
        if (now := (self.talk.chats.open or {}).get("changes")) is not self.seen:
            self.seen, self.diffs = now, {}
            self.load()

    def all(self) -> list[Row]:
        return [Row(one["path"], "", (one_line(one["path"]), "", ""), one) for one in self.data.get("files") or []]

    def counted(self, one: dict) -> list:
        if one.get("binary"):  # a picture, a large file: it has no lines to count
            return [(self.words.size(one.get("new_bytes") or one.get("old_bytes")), "d")]
        added, removed = int(one.get("added") or 0), int(one.get("removed") or 0)
        return ([(f"+{added}", "g")] if added else []) + ([(" ", "")] if added and removed else []) + ([(f"−{removed}", "r")] if removed else [])

    def right(self) -> list:
        return self.counted((self.data or {}).get("own") or self.data or {})

    def line(self, one: Row, room: int) -> list:
        counts, file = self.counted(one.data), one.data
        state = {"A": ("consoleFileNew", "g"), "?": ("consoleFileNew", "g"), "D": ("consoleFileGone", "r")}.get(str(file.get("status"))[:1])
        # Whose it is, where that can be told (sim_gui/services/whose.py): nothing is said of this chat's own.
        other = self.words("whoseChat", title=one_line(file["by"].get("title") or self.words("untitled"), 40)) if file.get("whose") == "chat" else self.words("whoseOther") if file.get("whose") == "other" else ""
        return row([(one.told[0], ""), *([("  " + self.words(state[0]), state[1])] if state else []), *([("  " + other, "d")] if other else [])], counts, room)

    def diff(self, one: Row) -> list[str] | None:
        """The lines of its change, once they are here."""
        if one.key not in self.diffs:
            self.diffs[one.key] = None
            self.talk.ask("session_diff", lambda result, refused: self.diffs.update({one.key: [self.words.said(refused)] if refused else
                          [line for line in clean(result.get("content")).split("\n") if not line.startswith(("--- ", "+++ "))]}), path=one.key, **self.about_chat())
        return self.diffs[one.key]

    def drawn(self, one: Row, room: int) -> list:
        if one.data.get("binary"):
            return [[(self.words("consoleBinary"), "d")]]
        return changed([line for line in self.diff(one) or [] if line], room)

    def about(self, one: Row, room: int, most: int) -> list:
        lines = self.drawn(one, room)
        return lines if len(lines) <= most else [*lines[:most - 1], [("  " + self.words("stepMoreLines", lines=self.words.count("layerLines", len(lines) - most + 1)), "d")]]

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyWhole")] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is not None and key.name == "enter":
            sheet = Sheet(self.talk, one.told[0], lambda room: self.drawn(one, room))
            sheet.back, self.talk.page = self, sheet
        return None


# What the agent knows and what it may not see ----------------------------------------------------------------------------------------
class Memory(Things):
    title, method, empty = "memoryPage", "memory", "consoleNoNotes"

    def __init__(self, talk, rest: str = ""):
        self.past = {}  # the notes put away just now: they stand here until the list is closed
        super().__init__(talk, "", rest)

    def wanted(self) -> dict:
        return {"action": "view", **self.about_chat()}

    def all(self) -> list[Row]:
        t = self.words
        notes = {(one["scope"], one["title"]): one for one in self.data.get("notes") or []}
        others = {one["scope"]: one["name"] for one in self.data.get("others") or []}
        self.past = {key: one for key, one in self.past.items() if key not in notes}
        rows = sorted([*notes.values(), *self.past.values()], key=lambda one: ({"project": 0, "global": 1}.get(one["scope"], 2), one["scope"]))
        return [Row((one["scope"], one["title"]), t("memoryProject", name=self.data.get("project") or "") if one["scope"] == "project" else t("memoryShared") if one["scope"] == "global" else one_line(others.get(one["scope"])),
                    (one_line(one["title"]), "", one_line(one["body"], 2000)), one) for one in rows]

    def line(self, one: Row, room: int) -> list:
        gone = one.key in self.past
        return self.pair(one, room, self.words("memoryInPast") if gone else one_line(one.data["body"]), "r" if gone else "d", self.words.since(one.data.get("updated") or ""))

    def about(self, one: Row, room: int, most: int) -> list:
        return self.text(one.data["body"], room)

    def keys(self, one: Row | None) -> list[str]:
        t = self.words
        return [*([t("consoleKeyBackFromTrash")] if one and one.key in self.past else [t("consoleKeyChange")] if one else []), t("consoleKeyAdd"), *([t("consoleKeyAway")] if one and one.key not in self.past else [])]

    def act(self, key: Key, one: Row | None) -> str | None:
        t = self.words
        if key.name == "ctrl-n":
            def body(title):
                if title:
                    self.ask_for(title, "", lambda words: self.ask("memory", action="save", scope="project" if self.data.get("project") else "global", title=title, body=words, **self.about_chat()))
            self.ask_for(t("consoleNoteTitle"), "", body)
        elif one is None:
            return None
        elif key.name == "enter" and one.key not in self.past:
            self.ask_for(one.told[0], one.data["body"], lambda words: words and self.ask("memory", action="save", scope=one.key[0], title=one.key[1], previous=one.key[1], body=words, **self.about_chat()))
        elif key.name == "delete" and one.key in self.past:
            left = next((row for row in self.data.get("past") or [] if (row["scope"], row["title"]) == one.key), None)
            if left:
                self.ask("memory", action="restore", scope=one.key[0], past=left["id"], **self.about_chat())
        elif key.name == "delete":
            self.past[one.key] = one.data
            self.ask("memory", action="retire", scope=one.key[0], title=one.key[1], **self.about_chat())
        return None


WHO = ("own", "ask", "nobody")


class Locks(Things):
    title, method, empty = "locks", "locks_view", "consoleNoLocks"

    def came(self, result, refused) -> None:
        super().came(result, refused)
        if self.first and not refused:  # "/locks .env"
            line, self.first = self.first, ""
            if not result.get("enabled"):
                self.ask("locks_switch", on=True, **self.about_chat())
            self.ask("locks_add", rule=line, **self.about_chat())

    def all(self) -> list[Row]:
        t = self.words
        rows = [Row(("switch",), "", (t("locks"), "", t("lockOffHelp")))]
        if self.data.get("enabled"):
            rows += [Row(("rule", one.get("id") or one["rule"]), t("consoleClosed"), (one_line(one["rule"]), "", ""), one) for one in self.data.get("rules") or []]
            rows += [Row(("maybe", one), t("consoleLooksSecret"), (one_line(one), "", "")) for one in self.data.get("suggestions") or []]
        return rows

    def line(self, one: Row, room: int) -> list:
        t, kind = self.words, one.key[0]
        if kind == "switch":
            return self.pair(one, room, t("settingOn") if self.data.get("enabled") else t("settingOff"), "g" if self.data.get("enabled") else "d")
        if kind == "maybe":
            return self.pair(one, room, t("consoleOpenYet"), "y")
        who = t("lockWho_" + str(one.data.get("who") or "ask"))
        return self.pair(one, room, f"‹ {who} ›" if one.key == self.at else who, "", t.count("layerFiles", int(one.data.get("met") or 0)))

    def about(self, one: Row, room: int, most: int) -> list:
        t = self.words
        if one.key[0] == "switch":
            return wrap([(t("lockOffHelp") if not self.data.get("enabled") else t("locksDescription"), "")], room)
        if one.key[0] == "maybe":
            return wrap([(t("consoleCloseHow"), "")], room)
        return [*wrap([(t("lockWho") + ": ", "d"), (t("lockWho_" + str(one.data.get("who") or "ask")), "")], room), *([] if one.data.get("source") == "user" else wrap([(t("consoleFromFile", file=one.data.get("source")), "d")], room))]

    def keys(self, one: Row | None) -> list[str]:
        t, kind = self.words, one.key[0] if one else ""
        return [*([t("consoleKeyTurn")] if kind == "switch" else [t("consoleKeyClose")] if kind == "maybe" else [t("consoleKeyWho")] if kind == "rule" else []),
                *([t("consoleKeyAdd")] if (self.data or {}).get("enabled") else []), *([t("consoleKeyOpenLock")] if kind == "rule" and one.data.get("source") == "user" else [])]

    def act(self, key: Key, one: Row | None) -> str | None:
        t, name = self.words, key.name
        if name == "ctrl-n" and self.data.get("enabled"):
            self.ask_for(t("lockRule"), "", lambda words: words and self.ask("locks_add", rule=words, **self.about_chat()))
        elif one is None:
            return None
        elif one.key[0] == "switch" and (name in ("enter", "left", "right") or key.text == " "):
            self.ask("locks_switch", on=not self.data.get("enabled"), **self.about_chat())
        elif one.key[0] == "maybe" and name == "enter":
            self.ask("locks_add", rule=one.key[1], **self.about_chat())
        elif one.key[0] == "rule" and name in ("left", "right", "enter"):
            now = WHO.index(one.data["who"]) if one.data.get("who") in WHO else 1
            who = {key: one.data[key] for key in ("programs", "hide") if key in one.data}
            self.ask("locks_rule", **({"lock": one.data["id"]} if one.data.get("id") else {"rule": one.data["rule"]}), **{**who, "who": WHO[(now + (-1 if name == "left" else 1)) % len(WHO)]}, **self.about_chat())
        elif one.key[0] == "rule" and name == "delete":
            if one.data.get("source") != "user":
                self.told = "y", t("consoleFromFile", file=one.data.get("source"))
            else:
                self.surely(one, t("consoleOpenLockSure"))
        return None

    def remove(self, one: Row) -> None:
        self.ask("locks_remove", lock=one.data["id"], **self.about_chat())


class Secrets(Things):
    title, method, empty = "consoleSecrets", "secrets_view", "consoleNoSecrets"

    def came(self, result, refused) -> None:
        super().came(result, refused)
        if self.first and not refused:
            name, self.first = self.first, ""
            self.value_of(name)

    def value_of(self, name: str) -> None:
        self.ask_for(self.words("consoleSecretValue", name=name), "", lambda words: words and self.ask("secrets_save", name=name, value=words, **self.about_chat()), secret=True)

    def all(self) -> list[Row]:
        return [Row(one["id"], "", (one_line(one["name"]), "", ""), one) for one in self.data.get("rows") or []]

    def line(self, one: Row, room: int) -> list:
        t, kind = self.words, "secretKind_" + str(one.data.get("kind"))
        return self.pair(one, room, t("secretMissing") if one.data.get("missing") else small(t(kind)) if t.has(kind) else "", "r" if one.data.get("missing") else "d")

    def about(self, one: Row, room: int, most: int) -> list:
        t, source = self.words, {"env": "secretFromEnv", "command": "secretFromCommand"}.get(str(one.data.get("source")))
        return [*(wrap([(t(source, name=one_line(one.data.get("from"))), "")], room) if source else []), *wrap([(t("consoleSecretHow"), "d")], room)]

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyAdd"), *([self.words("consoleKeyDelete")] if one else [])]

    def act(self, key: Key, one: Row | None) -> str | None:
        if key.name == "ctrl-n":
            self.ask_for(self.words("consoleSecretName"), "", lambda words: words and self.value_of(words))
        elif key.name == "delete" and one is not None:
            self.surely(one, self.words("consoleDeleteSure"))
        return None

    def remove(self, one: Row) -> None:
        self.ask("secrets_remove", secret=one.key, **self.about_chat())


class Library(Things):
    title, method, empty = "consoleLibrary", "library", "consoleNoDocs"

    def wanted(self) -> dict:
        return {"action": "state", **self.about_chat()}

    def came(self, result, refused) -> None:
        super().came(result, refused)
        if not refused and result.get("skipped"):
            self.told = "y", "; ".join(map(one_line, result["skipped"]))
        if self.first and not refused:
            words, self.first = self.first, ""
            self.add(words)
        elif not refused and any(one.get("status") not in ("ready", "failed", "error") for one in result.get("docs") or []):
            self.wakes = self.talk.clock() + 1

    def news(self, event: dict) -> None:
        if event.get("type") == "library" and (event.get("payload") or {}).get("folder") == (self.data or {}).get("folder"):
            self.came(event["payload"], None)

    def tick(self, now: float) -> None:
        self.wakes = None
        self.load()

    def add(self, words: str) -> None:
        from .acts import place_of
        if re.match(r"https?://", words):
            return self.ask("library", action="add_url", url=words, **self.about_chat())
        path = place_of(self.talk, words)
        if not path.exists():
            self.told = "r", self.words("consoleNoFile", path=at_home(str(path)))
            return None
        return self.ask("library", paths=[path], action="choose_folder" if path.is_dir() else "choose_files", **self.about_chat())

    def all(self) -> list[Row]:
        return [Row(one["id"], "", (one_line(one["name"]), "", ""), one) for one in self.data.get("docs") or []]

    def line(self, one: Row, room: int) -> list:
        t, doc = self.words, one.data
        state = {"ready": ("libraryReady", "d"), "failed": ("libraryFailed", "r"), "error": ("libraryFailed", "r"), "waiting": ("libraryQueued", "y")}.get(str(doc.get("status")), ("libraryReading", "y"))
        return self.pair(one, room, t(state[0]) if t.has(state[0]) else str(doc.get("status")), state[1], t("libraryPages", n=doc["pages"]) if doc.get("pages") else "")

    def about(self, one: Row, room: int, most: int) -> list:
        return wrap([(one_line(one.data.get("error") or at_home(str(one.data.get("source") or ""))), "d")], room)

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyAdd"), *([self.words("consoleKeyOut")] if one else [])]

    def act(self, key: Key, one: Row | None) -> str | None:
        if key.name == "ctrl-n":
            self.ask_for(self.words("consoleDocPath"), "", lambda words: words and self.add(words))
        elif key.name == "delete" and one is not None:
            self.ask("library", action="remove", doc=one.key, **self.about_chat())
        return None


# What goes by itself ----------------------------------------------------------------------------------------------------------------
class Schedule(Things):
    title, method, empty = "schedules", "schedules_state", "consoleNoSchedule"

    def news(self, event: dict) -> None:
        if event.get("type") == "settings":
            self.load()

    def wanted(self) -> dict:
        return {}

    def all(self) -> list[Row]:
        return [Row(one["id"], "", (one_line(one["name"]), "", one_line(one["prompt"], 500)), one) for one in self.talk.settings.get("schedules") or []]

    def when(self, moment: str) -> str:
        """Today at 9:00, 3 Jan at 9:00."""
        try:
            then = datetime.fromisoformat(moment)
        except (TypeError, ValueError):
            return ""
        t, days = self.words, (then.date() - datetime.now().date()).days
        day = t("today").lower() if not days else t("consoleTomorrow") if days == 1 else t("consoleDay", day=then.day, month=t("consoleMonths").split()[then.month - 1])
        return f"{day} {then:%H:%M}"

    def line(self, one: Row, room: int) -> list:
        t, state = self.words, (self.data.get("tasks") or {}).get(one.key) or {}
        if not one.data.get("enabled", True) or not self.data.get("enabled", True):
            return self.pair(one, room, t("scheduleOff"))
        return self.pair(one, room, self.when(state.get("next")) or t("consoleNever"), "g" if state.get("next") else "d", small(t("scheduleRepeat_" + one.data["repeat"])))

    def about(self, one: Row, room: int, most: int) -> list:
        t, state = self.words, (self.data.get("tasks") or {}).get(one.key) or {}
        out = self.text(one.data["prompt"], room)[:max(1, most - 2)]
        if state.get("error"):
            out += wrap([("✗ ", "r"), (one_line(state["error"], 200), "")], room, [], [("  ", "")])
        elif state.get("last"):
            out += wrap([(f"{t('scheduleLast')}: {self.when(state['last'])}", "d")], room)
        return out

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyTurn"), self.words("consoleKeyRun")] if one else []

    def right(self) -> list:
        return [(self.words("consoleMoreOnPage", command="workroom serve"), "d")]

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is None:
            return None
        if key.name == "enter" or key.text == " ":
            rows = [{**row, "enabled": not row.get("enabled", True)} if row["id"] == one.key else row for row in self.talk.settings.get("schedules") or []]

            def kept(result, refused):
                if not refused:
                    self.talk.settings = result
                    return self.load()
                self.told = "r", self.words.said(refused)
                return None
            self.talk.ask("save_settings", kept, schedules=rows)
        elif key.name == "ctrl-r":
            self.ask("schedule_run", id=one.key)
            self.told = "g", self.words("consoleBegun")
        return None


class Queue(Things):
    title, method, empty = "queueTitle", "queue", "consoleNoTasks"
    STATES = {"waiting": ("queueWaiting", "d"), "running": ("queueRunning", "g"), "asking": ("queueAsking", "y"), "done": ("phoneState_done", "d"), "failed": ("queueFailed", "r"), "stopped": ("queueStopped", "d")}

    def wanted(self) -> dict:
        return {"action": "state"}

    def came(self, result, refused) -> None:
        super().came(result, refused)
        if self.first and not refused:
            words, self.first = self.first, ""
            self.add(words)

    def add(self, words: str) -> None:
        self.ask("queue", action="add", text=words, folder=self.talk.folder)

    def news(self, event: dict) -> None:
        if event.get("type") == "queue" and isinstance(event.get("payload"), dict):
            self.came(event["payload"], None)

    def all(self) -> list[Row]:
        return [Row(one["id"], "", (one_line(one["title"]), "", one_line(one["text"], 1000)), one) for one in self.data.get("tasks") or []]

    def line(self, one: Row, room: int) -> list:
        key, style = self.STATES.get(one.data["status"], ("queueWaiting", "d"))
        return self.pair(one, room, self.words(key), style, one_line(one.data.get("project")))

    def about(self, one: Row, room: int, most: int) -> list:
        return self.text(one.data["text"], room)

    def goes(self) -> bool:
        return (self.data or {}).get("run", {}).get("state") == "running"

    def right(self) -> list:
        return [(self.words("consoleQueueGoes"), "g")] if self.goes() else [(self.words("consoleQueueStands"), "d")]

    def keys(self, one: Row | None) -> list[str]:
        t = self.words
        return [*([t("consoleKeyOpen")] if one and one.data.get("chat_there") else []), t("consoleKeyAdd"), *([t("consoleKeyStopQueue") if self.goes() else t("consoleKeyRunQueue")] if self.rows else []), *([t("consoleKeyOut")] if one else [])]

    def act(self, key: Key, one: Row | None) -> str | None:
        if key.name == "ctrl-n":
            self.ask_for(self.words("queueText"), "", lambda words: words and self.add(words))
        elif key.name == "ctrl-r":
            self.ask("queue", action="stop" if self.goes() else "start")
        elif one is None:
            return None
        elif key.name == "enter" and one.data.get("chat_there"):
            self.talk.go_to(one.data["chat"])
            return "close"
        elif key.name == "delete":
            self.ask("queue", action="remove", id=one.key)
        return None


class Watchers(Things):
    title, method, empty = "watchersTitle", "watchers", "consoleNoWatchers"

    def wanted(self) -> dict:
        return {"action": "state"}

    def news(self, event: dict) -> None:
        if event.get("type") == "watchers" and isinstance(event.get("payload"), dict):
            self.came(event["payload"], None)

    def all(self) -> list[Row]:
        return [Row(one["id"], "", (one_line(one["name"]), "", one_line(" ".join(one["said"][part] for part in ("kind", "source", "waits", "do", "every")), 600)), one) for one in self.data.get("watchers") or []]

    def line(self, one: Row, room: int) -> list:
        state = one.data.get("state") or {}
        key, style = ("watchState_paused", "d") if one.data.get("paused") else ("watchState_trouble", "y") if state.get("trouble") else ("watchState_looking", "g") if state.get("looking") else ("watchState_on", "g")
        return self.pair(one, room, self.words(key), style, one_line(f"{one.data['said']['kind']}, {one.data['said']['every']}"))

    def about(self, one: Row, room: int, most: int) -> list:
        t, said, state = self.words, one.data["said"], one.data.get("state") or {}
        waits = one_line(said["waits"], 300)
        now = f". {t('watchNowIs', value=one_line(state['last'], 200))}" if state.get("started") and state.get("last") and not state.get("why") else ""
        out = [line for words, style in ((said["source"], "d"), (waits[:1].upper() + waits[1:] + now, ""), (f"{t('watchCardDo')}: {one_line(said['do'], 300)}", ""))
               for line in wrap([(one_line(words, 700), style)], room)]
        return [*out, *(wrap([("! ", "y"), (one_line(state["why"], 300), "")], room, [], [("  ", "")]) if state.get("why") else [])]

    def right(self) -> list:
        return [(self.words("consoleMoreOnPage", command="workroom serve"), "d")]

    def keys(self, one: Row | None) -> list[str]:
        t = self.words
        return [t("consoleKeyWatch") if one.data.get("paused") else t("consoleKeyPause"), t("consoleKeyLook"), t("consoleKeyDelete")] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is None:
            return None
        if key.name == "enter" or key.text == " ":
            self.ask("watchers", action="resume" if one.data.get("paused") else "pause", id=one.key)
        elif key.name == "ctrl-r":
            self.ask("watchers", action="look", id=one.key)
        elif key.name == "delete":
            self.surely(one, self.words("consoleDeleteSure"))
        return None

    def remove(self, one: Row) -> None:
        self.ask("watchers", action="remove", id=one.key)


# What the agent can use --------------------------------------------------------------------------------------------------------------
class Servers(Things):
    title, method, empty = "mcp", "catalog", "consoleNoServers"

    def wanted(self) -> dict:
        return {}

    def news(self, event: dict) -> None:
        if event.get("type") == "settings" and self.data is not None:
            self.fill(self.all())
        elif event.get("type") == "own_servers":
            self.load()

    def all(self) -> list[Row]:
        return [Row(one["name"], "", (one_line(one["name"]), "", ""), one) for one in self.data.get("mcp") or []]

    def on(self, one: Row) -> bool:
        return bool(self.talk.settings.get("use_mcp")) and one.key in (self.talk.settings.get("mcp_enabled") or [])

    def line(self, one: Row, room: int) -> list:
        if one.data.get("coming"):
            missing = bool((self.data.get("own_servers") or {}).get("trouble"))
            return self.pair(one, room, self.words("mcpStatus_missing" if missing else "mcpStatus_installing"), "r" if missing else "y")
        known = ((self.data.get("tools") or {}).get("mcp") or {}).get(one.key) or {}
        return self.pair(one, room, self.words("settingOn") if self.on(one) else self.words("settingOff"), "g" if self.on(one) else "d", self.words.count("toolsAvailable", len(known["tools"])) if known.get("tools") else "")

    def about(self, one: Row, room: int, most: int) -> list:
        known = ((self.data.get("tools") or {}).get("mcp") or {}).get(one.key) or {}
        if one.data.get("coming") and (trouble := (self.data.get("own_servers") or {}).get("trouble")):
            known = {"error": self.words("mcpNotInstalled") + " " + trouble}
        tools = ", ".join(one_line(tool.get("name") if isinstance(tool, dict) else tool) for tool in known.get("tools") or [])
        return [*(wrap([("✗ ", "r"), (one_line(known["error"], 300), "")], room, [], [("  ", "")]) if known.get("error") else []), *(wrap([(tools, "d")], room) if tools else wrap([(self.words("mcpAbout"), "d")], room))]

    def right(self) -> list:
        return [(self.words("consoleMoreOnPage", command="workroom serve"), "d")]

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyTurn")] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is not None and (key.name in ("enter", "left", "right") or key.text == " "):
            on, enabled = self.on(one), [name for name in self.talk.settings.get("mcp_enabled") or [] if name != one.key]

            def kept(result, refused):
                if refused:
                    self.told = "r", self.words.said(refused)
                    return
                self.talk.settings = result
                self.fill(self.all())
            self.talk.ask("save_settings", kept, mcp_enabled=enabled if on else [*enabled, one.key], **({} if on else {"use_mcp": True}))
        return None


class Skills(Things):
    title, method, empty = "skills", "skills", "consoleNoSkills"

    def came(self, result, refused) -> None:
        super().came({"rows": result} if isinstance(result, list) else result, refused)

    def all(self) -> list[Row]:
        return [Row(one["name"], "", (one["name"], "", one_line(one.get("description"), 600)), one) for one in self.data.get("rows") or [] if not one.get("overridden")]

    def line(self, one: Row, room: int) -> list:
        return self.pair(one, room, one.told[2])

    def about(self, one: Row, room: int, most: int) -> list:
        return wrap([(one.told[2], "")], room)

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyUse")] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is not None and key.name == "enter":
            self.talk.field.put(f"/{one.key} ")
            return "close"
        return None


class Models(Listing):
    """The models of the saved connections: those of the one in use as its server names them, of another the one it was left with, until all are
    asked for."""
    title, loose = "model", False

    def __init__(self, talk, query: str = ""):
        super().__init__(talk, query)
        self.lists, self.busy = {}, set()  # {connection: its models, None when its server does not answer}
        self.load(self.now())
        self.fill(self.all())
        used = ("model", self.now(), talk.model)
        self.at = used if any(one.key == used for one in self.shown) and not query else self.at

    @property
    def nothing(self) -> str:
        return "settingsSearchNothing" if self.find.text.strip() else "noModels"

    def connections(self) -> list[dict]:
        return self.talk.settings.get("connections") or []

    def now(self) -> str:
        """The connection the open chat works with."""
        chat = self.talk.chats.open or {}
        return (chat.get("picked") or {}).get("connection") or self.talk.connection or (chat.get("options") or {}).get("connection") or self.talk.settings.get("connection") or ""

    def news(self, event: dict) -> None:
        if event.get("type") == "settings":
            self.fill(self.all())

    def load(self, connection: str) -> None:
        self.busy.add(connection)

        def came(result, refused):
            self.busy.discard(connection)
            self.lists[connection] = (result.get("models") or []) if not refused and result.get("connected") else None
            self.fill(self.all())
        self.talk.ask("models", came, **({"connection": connection} if connection else {}))

    def all(self) -> list[Row]:
        t, now, out = self.words, self.now(), []
        rows = self.connections() or [{"id": "", "name": "", "host": self.talk.settings.get("ollama_host") or "", "model": self.talk.settings.get("model") or ""}]
        for one in sorted(rows, key=lambda one: one["id"] != now):
            host = urlsplit(one["host"]).netloc or one["host"]
            group = ", ".join(filter(None, [one_line(one["name"]), one_line(host) if one_line(host) != one_line(one["name"]) else ""]))
            models = list(dict.fromkeys(filter(None, [self.talk.model if one["id"] == now else "", one["model"], *(self.lists.get(one["id"]) or [])])))
            out += [Row(("model", one["id"], name), group, (one_line(name), "", group), one) for name in models]
            if one["id"] not in self.lists and one["id"] != now:
                out.append(Row(("more", one["id"]), group, (t("connectionShowAll"), "", ""), one))
            if one["id"] == (self.talk.settings.get("connection") or ""):
                out.append(Row(("key", one["id"]), group, (t("consoleApiKey"), "api key", t("apiKey")), one))
        return [*out, Row(("server", ""), t("firstTitle"), (t("firstAdd"), "openrouter claude openai deepseek ollama lm studio", ""))]

    def look(self, anew: bool = False) -> None:
        super().look(anew)
        query = self.find.text.strip()
        if query and not any(one.key[0] == "model" and one.key[2] == query for one in self.shown):  # a name its server does not list
            self.shown.append(Row(("typed", self.now(), query), "", (self.words("consoleTakeModel", name=query), "", ""), None))
            self.at = self.shown[0].key if anew or self.chosen() is None else self.at

    def line(self, one: Row, room: int) -> list:
        t, kind = self.words, one.key[0]
        if kind == "model":
            here = one.key[1] == self.now() and one.key[2] == self.talk.model
            return row([(one.told[0], "")], [(t("connectionNow"), "g")] if here else [], room)
        if kind == "server":
            return [(one.told[0], "")]
        if kind == "key":
            return row([(one.told[0], "d")], [(t("consoleKept") if self.talk.settings.get("has_api_key") else t("consoleNotKept"), "d")], room)
        return [(t("modelsAsking") if one.key[1] in self.busy else one.told[0], "d")]

    def about(self, one: Row, room: int, most: int) -> list:
        t, kind, chat = self.words, one.key[0], self.talk.chats.open or {}
        used = int((chat.get("stats") or {}).get("context_used") or 0)
        if self.lists.get(one.key[1], ()) is None:
            return wrap([("! ", "y"), (t("consoleServerSilent"), "")], room, [], [("  ", "")])
        if kind == "model" and used and one.data and one.data.get("window") and used > one.data["window"]:
            return wrap([("! ", "y"), (t("connectionLonger", window=t.number(one.data["window"])), "")], room, [], [("  ", "")])
        if kind == "model" and self.talk.working():
            return wrap([(t("connectionNext", model=self.talk.model), "d")], room)
        return wrap([(t("consoleKeyHow"), "d")], room) if kind == "key" else []

    def keys(self, one: Row | None) -> list[str]:
        return [self.words({"model": "consoleKeyChoose", "typed": "consoleKeyChoose", "more": "consoleKeyShow", "key": "consoleKeyWrite", "server": "consoleKeyChoose"}[one.key[0]])] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if one is None or key.name != "enter":
            return None
        kind, connection = one.key[0], one.key[1]
        if kind == "server":
            from .first import First
            self.talk.page = First(self.talk, fresh=False)
            return None
        if kind in ("model", "typed"):
            self.talk.pick_model(connection, one.key[2])
            return "close"
        if kind == "more":
            self.load(connection)
            return None

        def kept(result, refused):
            if refused:
                self.told = "r", self.words.said(refused)
                return
            self.talk.settings, self.told = result, ("g", self.words("consoleKeyKept"))
            self.load(connection)
        self.ask_for(self.words("apiKey"), "", lambda words: words and self.talk.ask("save_settings", kept, api_key=words), secret=True)
        return None


# To read -----------------------------------------------------------------------------------------------------------------------------
class Rules(Sheet):
    """The project's instructions for its agents, and an editor for them."""
    def __init__(self, talk):
        t = talk.words
        super().__init__(talk, "AGENTS.md", self.drawn, keys=(t("consoleKeyEdit"),), acts={"enter": self.edit})
        self.text, self.path = None, os.path.join((talk.chats.open or {}).get("project") or talk.folder, "AGENTS.md")
        self.load()

    def load(self) -> None:
        def came(result, refused):
            self.text = self.words.said(refused) if refused else str(result.get("content") or "")
        self.talk.ask("instructions", came, **({"id": self.talk.chats.open["id"]} if self.talk.chats.open else {}))

    def drawn(self, room: int) -> list:
        if self.text is None:
            return [[(self.words("loading"), "d")]]
        return Answer(room).feed(self.text, whole=True) if self.text.strip() else wrap([(self.words("consoleNoRules"), "d")], room)

    def edit(self) -> None:
        """In the editor of this terminal, over it."""
        def write():
            try:
                subprocess.call([*editor(), self.path])
            except OSError:
                self.talk.say(self.words("consoleNoEditor", path=at_home(self.path)), "r")
                self.talk.page = None
        self.talk.lend(write)
        self.load()


def editor() -> list[str]:
    """What the user has chosen for their terminal, or else what is there."""
    import shlex
    import shutil
    if chosen := os.environ.get("VISUAL") or os.environ.get("EDITOR"):
        return shlex.split(chosen, posix=os.name != "nt")
    return [next((name for name in (("notepad",) if os.name == "nt" else ("nano", "micro", "vim", "vi")) if shutil.which(name)), "vi")]


class Usage(Sheet):
    """Tokens and money: of this chat, of today, of the month."""
    def __init__(self, talk):
        super().__init__(talk, talk.words("consoleUsage"), self.drawn)
        self.days = None
        talk.ask("chat_stats", lambda result, refused: setattr(self, "days", {} if refused else result), days=30)

    def drawn(self, room: int) -> list:
        t, answers = self.words, [one for one in (self.talk.chats.open or {}).get("messages") or [] if one["role"] == "assistant" and one.get("usage")]
        mine = {key: sum(float(one["usage"].get(key) or 0) for one in answers) for key in ("read", "written", "cost")}
        rows = [(t("consoleThisChat"), {**mine, "turns": len(answers), "seconds": sum(float(one.get("elapsed") or 0) for one in answers)})] if self.talk.chats.open else []
        if self.days is None:
            return [[(t("loading"), "d")]]
        if self.days:
            rows += [(t("today"), self.days["by_day"][-1]), (t("consoleMonth"), self.days["total"])]
        lead, out = max((width(name) for name, _sums in rows), default=0) + 3, []
        for name, sums in rows:
            cost = float(sums.get("cost") or 0)
            said = [t.count("turns", int(sums.get("turns") or 0)), t("consoleRead", tokens=t.short(int(sums.get("read") or 0))), t("consoleWritten", tokens=t.tokens(int(sums.get("written") or 0))), t.took(sums.get("seconds") or 0),
                    *([f"${t.number(cost, 2 if cost >= 1 else 4)}"] if cost else [])]
            out += wrap([(", ".join(said), "")], room, [(name, "d"), At(lead)], [At(lead)])
        out += [[], *wrap([(t("consoleUsageMore", command="workroom serve"), "d")], room)]
        return out


class Help(Sheet):
    """The keys of a conversation, and all the commands with what each does."""
    def __init__(self, talk):
        super().__init__(talk, talk.words("consoleHelp"), self.drawn)

    def drawn(self, room: int) -> list:
        t, own, out = self.words, names(self.words), []
        keys = [one.split("=", 1) for one in t("consoleHelpKeys").split("|")]
        lead = max(width(key) for key, _about in keys) + 5
        out += [[(t("consoleHelpInTalk"), "b")], *(line for key, about in keys for line in wrap([(about, "")], room, [("  " + key, ""), At(lead)], [At(lead)]))]
        left = max(width(name) for name in own.values()) + 3
        both = left + (0 if t.language == "en" else max(len(one.name) for one in COMMANDS) + 4)
        for group, title in GROUPS.items():
            out += [[], [(t(title), "b")]]
            for one in COMMANDS:
                if one.group == group:
                    out += wrap([(t("consoleCmd_" + one.name), "")], room, [("  /" + own[one.name], ""), At(left + 2), *([("/" + one.name, "d"), At(both + 2)] if t.language != "en" else [])], [At(both + 2)])
        return out

