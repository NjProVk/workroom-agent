"""The conversation line by line, with nothing drawn over: for a terminal that cannot (TERM=dumb: a shell inside of an editor) and for a screen
reader (workroom --plain). What is finished is printed; a question is answered by its digit and Enter; a message is a line."""
from __future__ import annotations

import os
import sys
import threading

from .asking import Pick
from .keys import Key
from .paper import WIDE, Paper
from .story import Story
from .talk import Talk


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


class Typed(Story):
    """The message that was typed just now stands there already, as the terminal has shown its letters."""
    typed = ""

    def said(self, message: dict) -> list:
        if message.get("text") == self.typed and self.typed:
            self.typed, self.last = "", "user"
            return []
        return super().said(message)


class Plain(Talk):
    def __init__(self, terminal, words, folder: str, data, **about):
        super().__init__(terminal, words, folder, data, **about)
        self.screen = Paper(terminal.write, max(40, terminal.size()[0]))
        self.state = ""   # what the user was last asked for: a question, or a message
        self.card = ""    # the question that was printed whole
        self.said = None  # the word of the app's that was printed last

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
        if question is not None and self.asking is not None and self.asking.field is not None and question is self.asking:
            question.field.put(words)
            self.answer(question.press(Key("enter" if words else "tab"), self.clock() + 1))
        elif question is not None and words.isdecimal():
            question.hand.last, self.struck = 0.0, self.clock()
            self.act(Key("text", words), self.struck)
        elif question is not None and words:  # a message; it waits for the question to be gone
            self.first = "\n".join(filter(None, [self.first, words]))
            self.say(self.words("plainAnswerFirst"))
        elif words:
            self.story.typed = words
            self.field.put(words)
            self.enter()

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
            self.screen.print(lambda room: [[({"r": "✗ ", "g": "✓ ", "y": "! "}.get(self.told[0], "· "), ""), (self.told[1], "")]])
            self.said = self.told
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
