"""The chats, the window's own: by their folders, with what each of them does now, and the last words of the chosen one. A question an agent waits
with is answered from here, when all of it is seen here.
"""
from __future__ import annotations

import re

from .asking import DIGITS, Asking
from .keys import Key
from .listing import Listing, Row
from .markdown import Answer
from .text import At, at_home, clean, cut, one_line, width, wrap

STATES = {"waiting": ("splitWaiting", "y"), "working": ("phoneState_working", "g"), "failed": ("phoneState_failed", "r"), "stopped": ("phoneState_stopped", "d"),
          "done": ("phoneState_done", "d"), "idle": ("phoneState_idle", "d")}
FIRST = {"waiting": 0, "working": 1}
PAUSE, FEWEST = 0.35, 3  # seconds without a key, and signs, before the words of all chats are searched through
PREVIEW = 8  # lines of a chat's last words
OF_A_STEP = re.compile(r"^\w+ (?:\{.*?\}(?= |$))?\s*(?:\d+\s)?")  # the name of a tool and what it was given, before what it brought


class ChatList(Listing):
    title = "consoleChatsTitle"

    def __init__(self, talk, query: str = "", alone: bool = False):
        """alone: the program was started for this list, and ends with it."""
        super().__init__(talk, query)
        self.alone, self.query = alone, self.find.text
        self.states, self.glances, self.trashed, self.hits = {}, {}, {}, []
        self.card = None    # (the chat, its question as a card, whether it can be answered here)
        self.picked = None  # the answer a digit has chosen: Enter gives it, and any other sign takes both into the search
        self.asked = set()  # whose last words are on their way
        self.columns = 20, 20
        talk.ask("chat_states", self.stated)
        self.again()
        self.searched()

    def sought(self) -> bool:
        return self.alone and self.find.text == self.query

    # The rows --------------------------------------------------------------------------------------------------------------------
    def again(self) -> None:
        self.fill(self.all())

    def all(self) -> list[Row]:
        from .talk import same_folder
        t, talk = self.words, self.talk
        rows = [*talk.chats.rows.values(), *(row for key, row in self.trashed.items() if key not in talk.chats.rows)]
        rows = [row for row in rows if self.find.text.strip() or not row.get("archived")]
        folders = {}
        for row in rows:
            folders.setdefault("" if row.get("temporary") else str(row.get("project") or ""), []).append(row)
        names = [name_of(folder) for folder in folders]

        def place(folder, chats):
            return not same_folder(folder, talk.folder), min(FIRST.get(self.state(row), 2) for row in chats) > 0, [-ord(sign) for sign in max(str(row.get("updated") or "") for row in chats)]
        out = []
        for folder, chats in sorted(folders.items(), key=lambda pair: place(*pair)):
            group = one_line(name_of(folder)) if folder else t("temporaryFolder")
            if folder and names.count(name_of(folder)) > 1:
                group += "  " + one_line(at_home(folder))
            chats.sort(key=lambda row: str(row.get("updated") or ""), reverse=True)
            for row in sorted(chats, key=lambda row: (bool(row.get("archived")), FIRST.get(self.state(row), 2), not row.get("pinned"))):
                out.append(Row(row["id"], group, (self.name(row), "", f"{row.get('description') or ''} {folder} {(row.get('worktree') or {}).get('branch') or ''}"), row))
        have = {row["id"] for row in rows}
        return [*out, *(Row(("said", hit["message_id"]), t("consoleInWords"), (one_line(hit.get("title")) or t("untitled"), "", self.find.text), hit) for hit in self.hits if hit["session_id"] in have)]

    def name(self, row: dict) -> str:
        return ("↳ " if row.get("parent_id") else "") + (one_line(row.get("title")) or self.words("untitled"))

    def state(self, row: dict) -> str:
        """As the app last said it (Bridge.chat_states), and what the row itself tells since."""
        if row.get("asks"):
            return "waiting"
        if row.get("status") in ("running", "starting", "waiting") or row.get("agents_running") or row.get("background_running"):
            return "working"
        known = self.states.get(row["id"], "done")
        return known if known not in FIRST else "done"

    def stated(self, result, refused) -> None:
        if not refused:
            self.states.update(result)
            self.again()

    def news(self, event: dict) -> None:
        payload = event.get("payload")
        chat = payload if event.get("type") == "session_gone" else payload.get("id") if event.get("type") in ("session", "session_delta", "session_summary") else None
        if chat is None:
            return
        self.glances.pop(chat, None)
        self.asked.discard(chat)
        if self.card and self.card[0] == chat:
            self.card = None
        row = self.talk.chats.rows.get(chat) or {}
        if row and self.state(row) not in FIRST and self.states.get(chat) in (None, *FIRST):  # it has just ended, and how is not in its row
            self.states.pop(chat, None)
            self.talk.ask("chat_states", self.stated, ids=[chat])
        elif row:
            self.states[chat] = self.state(row) if self.state(row) in FIRST else self.states[chat]
        self.again()

    # In the words of the chats ---------------------------------------------------------------------------------------------------
    def searched(self) -> None:
        self.hits, wants = [], len(self.find.text.strip()) >= FEWEST
        self.wakes = self.talk.clock() + PAUSE if wants else None
        self.again()

    def tick(self, now: float) -> None:
        query, self.wakes = self.find.text, None

        def came(result, refused):
            if refused or self.find.text != query:
                return
            shown, hits = {one.key for one in self.shown}, {}
            for hit in sorted(result.get("results") or [], key=lambda hit: hit.get("kind") == "tool"):  # what was said, before what a step brought
                if hit["session_id"] not in shown:
                    hits.setdefault(hit["session_id"], hit)
            self.hits = list(hits.values())
            self.again()
        self.talk.ask("search", came, query=query)

    # A row and what is under it --------------------------------------------------------------------------------------------------
    def widths(self, room: int) -> None:
        chats = [one for one in self.shown if not isinstance(one.key, tuple)]
        names, states = [width(one.told[0]) for one in chats], [sum(width(words) for words, _style in self.said(one.data)) for one in chats]
        name = min(max(names, default=20), max(16, (room - 12) * 11 // 20))
        self.columns = name, min(max(states, default=12), max(12, room - name - 14))

    def said(self, row: dict) -> list:
        """What the chat does now."""
        t = self.words
        if row["id"] in self.trashed:
            return [(t("consoleInTrash"), "r")]
        state = self.state(row)
        key, style = STATES[state]
        if state == "done" and row.get("unread"):
            return [(small(t("unreadAnswer")), "g")]
        words = small(t(key)) + (", " + t.count("rowAgents", row["agents_running"]) if state == "working" and row.get("agents_running") else "")
        return [(words, style), *([(", " + small(t("chatArchived")), "d")] if row.get("archived") else [])]

    def line(self, one: Row, room: int) -> list:
        row, (name, state) = one.data, self.columns
        when = self.words.since(row.get("updated") or "")
        time = [At(max(name + 4, room - width(when))), (when, "d")] if room >= name + 4 + width(when) + 2 else []
        if isinstance(one.key, tuple):
            free = room - name - 6 - width(when)
            return [(cut(one.told[0], name), ""), At(name + 3), (cut(self.found(row), max(8, free)), "d"), *time]
        return [(cut(one.told[0], name), "s" if one.key in self.trashed else ""), At(name + 3), *self.said(row), *time]

    @staticmethod
    def found(hit: dict) -> str:
        words = one_line(hit.get("snippet"))
        return OF_A_STEP.sub("", words) if hit.get("kind") == "tool" and words.startswith(str(hit.get("tool"))) else words

    def about(self, one: Row, room: int, most: int) -> list:
        t = self.words
        if isinstance(one.key, tuple):
            return [[(t("consoleSaidIn", title=cut(one.told[0], room - 20)), "d")], *wrap([(self.found(one.data), "")], room)]
        head = [[(cut(t("consoleLastIn", title=one.told[0]), room), "d")]]
        if one.key in self.trashed:
            return [[(t("consoleTrashedHow", days=t.count("memoryDays", int(self.talk.settings.get("trash_days") or 30))), "d")]]
        glance = self.glances.get(one.key)
        if glance is None:
            if one.key not in self.asked:
                self.asked.add(one.key)
                self.talk.ask("chat_glance", lambda result, refused, key=one.key: self.glances.update({key: result or {}}), id=one.key)
            return head
        if glance.get("question"):
            return self.question(one, glance, room, most, head)
        most, words = min(most, PREVIEW), clean(glance.get("answer")).strip()
        lines = Answer(room).feed(words, whole=True) if words else []
        if glance.get("error"):
            lines += wrap([("✗ ", "r"), (one_line(glance["error"], 300), "")], room, [], [("  ", "")])
        elif not lines and glance.get("asked"):
            lines = wrap([(one_line(glance["asked"], 600), "")], room, [("› ", "g")], [("  ", "")])
        lines = [line for line in lines if line] if len(lines) > most - 1 else lines
        return [*head, *(lines if len(lines) < most else [*lines[:most - 2], [("…", "d")]])] if lines else []

    def question(self, one: Row, glance: dict, room: int, most: int, head: list) -> list:
        """The card of the question, when all of it has room here; else its beginning, and that it is to be opened."""
        t, question = self.words, glance["question"]
        if not self.card or self.card[0] != one.key or self.card[1].question["id"] != question["id"]:
            self.card, self.picked = (one.key, Asking(t, question, glance.get("project") or self.talk.folder, self.talk.clock()), False), None  # what was chosen was an answer to another
        card = self.card[1]
        # The card has a margin of two cells, which the list has already: it is made that much wider, and moved over it.
        above, body, foot, _cursor = ([[At(piece.column - 2) if isinstance(piece, At) else piece for piece in (line[1:] if line and line[0] == ("  ", "") else line)] for line in part] if isinstance(part, list) else part
                                      for part in card.parts(room + 2, 1, 1000))
        about, foot, answers = [*(head if card.kind == "text" else above[:1]), *above[1:], *body], foot[:-2], len(card.choices)
        whole = bool(answers) and len(about) + len(foot) <= most and self.talk.draws
        self.card = one.key, card, whole
        if not whole:
            return [*about[:most - 1], [(t("consoleOpenToAnswer"), "y")]]
        card.seen_at(self.talk.clock())
        gap = [[]] if card.kind != "text" and len(about) + len(foot) < most else []
        return [*about, *foot[:-answers], *gap, *([("› " if number == self.picked else "  ", "g"), *(At(piece.column + 2) if isinstance(piece, At) else piece for piece in line)] for number, line in enumerate(foot[-answers:]))]

    @property
    def nothing(self) -> str:
        return "settingsSearchNothing" if self.find.text.strip() else "consoleNoChats"

    def minds(self, chat: dict | None) -> bool:
        return True

    def right(self) -> list:
        return [("workroom chats", "d")]

    # The keys --------------------------------------------------------------------------------------------------------------------
    def keys(self, one: Row | None) -> list[str]:
        t, chat = self.words, one is not None and not isinstance(one.key, tuple)
        digits = f"1-{len(self.card[1].choices)}" if chat and self.card and self.card[0] == one.key and self.card[2] else ""
        if one is not None and one.key in self.trashed:
            return [t("consoleKeyBackFromTrash")]
        if self.picked is not None:
            return [t("askKeyAnswer")]
        return [*([t("consoleKeyOpen")] if one else []), *([t("consoleKeyAnswerHere", digits=digits)] if digits and not self.find.text else []), t("consoleKeyNew"),
                *([t("consoleKeyRename"), t("consoleKeyTrash")] if chat else [])]

    def press(self, key: Key) -> str | None:
        one, now = self.chosen(), self.talk.struck
        card = self.card[1] if self.typing is None and not self.find.text and one is not None and self.card and self.card[0] == one.key and self.card[2] else None
        picked, self.picked = self.picked if card is not None else None, None
        if picked is not None:
            if key.name == "enter" and not card.before_it(now) and card.chosen is None:
                card.chosen = picked
                return self.answer(one, card, card.choices[picked][2])
            if key.name in ("esc", "backspace"):
                return None
            if key.name in ("text", "paste"):  # "2026": a year, and no answer
                self.find.put(str(picked + 1))
        elif card is not None and card.chosen is None and key.name == "text" and key.text in DIGITS[:len(card.choices)] and len(key.text) == 1:
            self.picked, self.told = DIGITS.index(key.text), None
            return None
        return super().press(key)

    def answer(self, one: Row, card: Asking, act: tuple) -> str | None:
        if act[0] in ("write", "pieces"):  # more than a digit is needed: there
            return self.open(one.key)
        self.talk.settle(one.key, card.question, act)
        if act == ("answer", "r"):
            self.talk.reason = True
            return self.open(one.key)
        self.told = "g", self.words("askSent")
        return None

    def act(self, key: Key, one: Row | None) -> str | None:
        name, talk = key.name, self.talk
        if name == "ctrl-n":
            self.leave()
            talk.new_chat()
            return "close"
        if one is None:
            return None
        if name == "enter" and one.key not in self.trashed:
            return self.open(one.data["session_id"], one.key[1]) if isinstance(one.key, tuple) else self.open(one.key)
        if isinstance(one.key, tuple):
            return None
        if name in ("ctrl-r", "f2") and one.key not in self.trashed:
            self.ask_for(self.words("consoleNewName"), one_line(one.data.get("title")), lambda words: words and talk.ask("session_action", self.done, id=one.key, action="rename", title=words))
        elif name == "delete":
            self.throw(one)
        return None

    def open(self, chat: str, message: str = "") -> str:
        self.leave()
        self.talk.go_to(chat, message)
        return "close"

    def leave(self) -> None:
        """The list was the beginning, and is not the end."""
        self.alone = False

    def done(self, _result, refused) -> None:
        if refused:
            self.told = "r", self.words.said(refused)

    def throw(self, one: Row) -> None:
        """To the trash, and with the same key back from there."""
        if one.key in self.trashed:
            def back(result, refused):
                if refused:
                    return self.done(None, refused)
                self.trashed.pop(one.key, None)
                self.talk.chats.rows[one.key] = result.get("session") or one.data
                return self.again()
            return self.talk.ask("trash_restore", back, id=one.key)
        self.trashed[one.key] = one.data

        def gone(_result, refused):
            if refused:
                self.trashed.pop(one.key, None)
                self.done(None, refused)
            self.again()
        return self.talk.ask("session_action", gone, id=one.key, action="delete")


    def table(self) -> list[str]:
        """All of it as lines of words, for a file and for other programs."""
        t, chats = self.words, [one for one in self.shown if not isinstance(one.key, tuple)]
        rows = [(one.told[0], "".join(words for words, _style in self.said(one.data)), t.since(one.data.get("updated") or ""), at_home(str(one.data.get("project") or ""))) for one in chats]
        widths = [max((width(row[column]) for row in rows), default=0) for column in range(3)]
        return ["  ".join([*(cell + " " * (wide - width(cell)) for cell, wide in zip(row, widths)), row[3]]).replace("\u00a0", " ").rstrip() for row in rows]


def name_of(folder: str) -> str:
    return re.split(r"[\\/]", folder.rstrip("\\/"))[-1] or folder


def small(words: str) -> str:
    """A word of a button, in the middle of a line."""
    return words[:1].lower() + words[1:]
