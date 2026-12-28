"""The conversation line by line, with nothing drawn over: for a terminal that cannot (TERM=dumb: a shell inside of an editor) and for a screen
reader (workroom --plain). What is finished is printed; a question is answered by its digit and Enter; a message is a line."""
from __future__ import annotations

import os
import sys
import threading

from .asking import Pick
from .commands import TYPED, meant, slash
from .keys import Key
from .listing import Listing
from .paper import WIDE, Paper
from .story import Story
from .talk import Talk
from .text import wrap


class Terminal:
    """Its lines go into the inbox as ("line", words), and its end as ("end", "eof"). The system edits a line until Enter."""
    erase, whole_keys, simple = "\x7f", False, True

    def __init__(self, inbox):
        self.inbox = inbox

    def enter(self) -> None:
        threading.Thread(target=self.listen, name="workroom-lines", daemon=True).start()

    def leave(self) -> None:
        pass

    def listen(self) -> None:
        for line in iter(sys.stdin.readline, ""):
            self.inbox.put(("line", line.rstrip("\r\n")))
        self.inbox.put(("end", "eof"))

    def write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def size(self) -> tuple[int, int]:
        try:
            return os.get_terminal_size(sys.stdout.fileno())[0] or WIDE, 24
        except (OSError, ValueError):
            return WIDE, 24


# The keys of a list as they are written there, for a terminal that takes whole lines.
PRESSED = {"enter": "enter", "del": "delete", "delete": "delete", "esc": "esc", "<": "left", ">": "right", "←": "left", "→": "right", **{f"ctrl+{letter}": f"ctrl-{letter}" for letter in "nr"}}
ROWS = 40  # of a list, printed at once


class Typed(Story):
    """The message that was typed just now stands there already, as the terminal has shown its letters."""
    typed = ""

    def said(self, message: dict) -> list:
        if message.get("text") == self.typed and self.typed:
            self.typed, self.last = "", "user"
            return []
        return super().said(message)


class Plain(Talk):
    draws = False

    def __init__(self, terminal, words, folder: str, data, **about):
        super().__init__(terminal, words, folder, data, **about)
        self.screen = Paper(terminal.write, max(40, terminal.size()[0]))
        self.state = ""   # what the user was last asked for: a question, or a message
        self.card = ""    # the question that was printed whole
        self.said = None  # the word of the app's that was printed last
        self.asked, self.unread = 0, False  # requests of a list that are not answered yet; whether it is to be printed when they are

    def heard(self, kind: str, value) -> None:
        if kind == "line":
            return self.line(value)
        if kind == "end" and value == "eof":
            return self.leave()
        return super().heard(kind, value)

    def line(self, text: str) -> None:
        """A line of the user's: an answer, or a message."""
        words, question = text.strip(), self.pick or self.asking
        self.state = ""  # it is asked for anew, when something is
        if self.page is not None:
            return self.on_page(words)
        if question is not None and self.asking is not None and self.asking.field is not None and question is self.asking:
            question.field.put(words)
            self.answer(question.press(Key("enter" if words else "tab"), self.clock() + 1))
        elif question is not None and words.isdecimal():
            question.hand.last, self.struck = 0.0, self.clock()
            self.act(Key("text", words), self.struck)
        elif question is not None and words:  # a message; it waits for the question to be gone
            self.first = "\n".join(filter(None, [self.first, words]))
            self.say(self.words("plainAnswerFirst"))
        elif self.known and (command := TYPED.fullmatch(words)) and (name := meant(self.words, command[1])):
            self.command(name, (command[2] or "").strip())
            self.unread = True
        elif self.known and command and not self.menu.whole(command[1]):  # what was probably meant
            self.field.put(words)
            near = [slash(self.words, one.key[1]) for one in self.menu.rows() if one.key[0] == "command"][:4]
            self.field.put("")
            self.say(self.words("plainNoCommand", name=words, near=", ".join(near or [slash(self.words, "help")])))
        elif words:
            self.story.typed = words
            self.field.put(words)
            self.enter()

    # A list ------------------------------------------------------------------------------------------------------------------------
    def ask(self, method: str, then=None, paths=None, **args) -> None:
        if self.page is None:
            return super().ask(method, then, paths, **args)
        self.asked += 1

        def answered(result, refused):
            self.asked -= 1
            if then is not None:
                return then(result, refused)
            return self.refuse(refused) if refused else None
        return super().ask(method, answered, paths, **args)

    def on_page(self, words: str) -> None:
        """What was typed under a list: the number of a row, the name of a key, a word to look for; nothing: the list is closed."""
        page, self.unread = self.page, True
        if getattr(page, "typing", None):
            page.typing[1].put(words)
            page.press(Key("enter" if words else "esc"))
        elif not words or not isinstance(page, Listing):
            page.press(Key("ctrl-c"))
            self.over = getattr(page, "alone", False)
            self.page = None
        elif words.isdecimal() and 0 < int(words) <= len(page.shown):
            page.at = page.shown[int(words) - 1].key
        elif key := PRESSED.get(words.lower().replace(" ", "")):
            if page.press(Key(key)) == "close" and self.page is page:
                self.page, self.over = None, getattr(page, "alone", False)
        else:
            page.find.put(words)
            page.look(anew=True)
            page.searched()

    def print_page(self) -> None:
        """The rows with their numbers, more of the one that is chosen, and what may be typed."""
        page, t, room = self.page, self.words, self.screen.columns
        if not isinstance(page, Listing):  # something to read: it is printed, and that is all
            lines, self.page = page.body(room), None
            self.screen.print(lambda _room: [[], [(page.title, "")], *lines])
            return
        out = [[], [(t(page.title) + (f", {t('consoleFind')} {page.find.text}" if page.find.text else ""), "")]]
        if page.typing is not None:
            out.append([(page.typing[0] + (": " + page.typing[1].text if page.typing[1].text and not page.typing[3] else ""), "")])
            self.screen.print(lambda _room: out)
            self.terminal.write("  " + t("plainWrite") + "\n› ")
            return
        page.widths(room - 5)
        group, one = None, page.chosen()
        for number, row in enumerate(page.shown[:ROWS]):
            if row.group and row.group != group:
                out.append([("  " + row.group, "")])
            group = row.group
            out.append([(f"{'›' if row is one else ' '}{number + 1:>3}  ", ""), *page.line(row, room - 5)])
        if len(page.shown) > ROWS:
            out.append([("     " + t("stepMoreLines", lines=t.number(len(page.shown) - ROWS)), "")])
        about = page.about(one, room - 2, 30) if one else [[(t(page.nothing), "")]]
        out += [[], *([("  ", ""), *line] for line in about)]
        out += [[("  " + "   ".join([key for key in page.keys(one) if not key[:1].isdigit()]), "")]]
        if page.told:
            out.append([({"r": "✗ ", "g": "✓ ", "y": "! "}.get(page.told[0], "· ") + page.told[1], "")])
        out += wrap([(t("plainList"), "")], room, [("  ", "")], [("  ", "")])
        self.screen.print(lambda _room: out)
        self.terminal.write("› ")

    def began(self, result, refused) -> None:
        super().began(result, refused)
        self.unread = self.page is not None

    def new_story(self, folder: str) -> Story:
        return Typed(self.words, folder)

    def farewell(self) -> None:
        self.screen.print(lambda room: self.last_words)

    def changed(self) -> None:
        super().changed()
        if self.asking is None:
            self.send_first()

    def draw(self) -> None:
        """What is new since the last time: a word of the app's, a question, or that a message is waited for."""
        now = self.clock()
        self.leaving = 0.0 if self.leaving and now - self.leaving >= 3 else self.leaving
        if self.told and self.told is not self.said:
            if self.state == "message":  # the line for the next one stands there already: it is begun anew under the news
                self.terminal.write("\n")
                self.state = ""
            self.screen.print(lambda room: [[({"r": "✗ ", "g": "✓ ", "y": "! "}.get(self.told[0], "· "), ""), (self.told[1], "")]])
            self.said = self.told
        if (wakes := getattr(self.page, "wakes", None)) and now >= wakes:
            self.page.tick(now)
        if self.page is not None:
            if self.unread and not self.asked and isinstance(self.page, Listing) and (one := self.page.chosen()):
                self.page.about(one, self.screen.columns - 2, 30)  # what it has to ask for is asked first
            if self.unread and not self.asked:
                self.unread = False
                self.print_page()
                self.state = "" if self.page is None else "page"
            if self.page is not None:
                return
        question = self.pick or self.asking
        if question is not None and question.chosen is not None:
            return  # it is answered, and about to go
        if question is not None:
            state = f"question {id(question)} {getattr(question, 'piece', '')} {getattr(question, 'field', None) is not None}"
        elif self.lost or self.known and not self.busy and not self.working() and not (self.chats.open or {}).get("retry"):
            state = "message"
        else:
            state = "work" if self.known and self.chats.open else ""
        if state == self.state or not state:
            return
        self.state = state
        if question is not None:
            self.ask_line(question, whole=self.card != state)
            self.card = state
        elif state == "work":
            self.screen.print(lambda room: [[("· " + self.words("plainWorks"), "")]])
        else:
            if self.lost:
                self.screen.print(lambda room: [[("! " + self.words("consoleLost"), "")]])
            self.terminal.write("\n› ")

    def ask_line(self, question, whole: bool = True) -> None:
        """The card, however long: here nothing is scrolled."""
        question.seen_at(self.clock())
        own = getattr(question, "field", None) is not None
        if whole:
            lines = question.lines(self.screen.columns, 100_000) if isinstance(question, Pick) else question.lines(self.screen.columns, 100_000, self.clock())
            shown = [line for line in lines[0] if not (line and len(line[0][0]) > 10 and set(line[0][0]) == {"─"})]
            shown = shown[:-2] if own else shown[:-1]  # its last line names keys that are none here
            while shown and not shown[-1]:
                shown.pop()
            self.screen.print(lambda room: [[], *shown])
        self.terminal.write("  " + (self.words("plainWrite") if own else self.words("plainPress", digits=question.digits())) + "\n› ")

    def name_window(self) -> None:
        pass
