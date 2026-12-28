"""Where a terminal draws nothing over (TERM=dumb), or there is none: in a file, a pipe, the journal of a service. The same conversation line
by line, in the order it goes on, without a sign that would order a terminal about."""
from __future__ import annotations

import sys

from .screen import Look
from .text import At

WIDE = 100  # cells of a line in a file


def flat(line) -> list:
    """The line without its columns: what stands at the right edge follows after two spaces."""
    return [("  ", "") if isinstance(piece, At) else piece for piece in line]


class Paper:
    """In place of screen.Screen."""
    paged, unsettled = None, False

    def __init__(self, write, columns: int = WIDE, look: Look | None = None):
        self.write, self.columns, self.rows, self.look, self.kept = write, columns, 24, look or Look(0), []

    def print(self, *pieces) -> None:
        for piece in pieces:
            for line in piece(self.columns):
                self.kept = [line]
                self.write(self.painted(flat(line)) + "\n")

    def painted(self, line) -> str:
        """Whole, however long it is: a command that is named can be copied from here."""
        return self.look.paint(line, self.columns) if self.look.depth else "".join(words for words, _style in line)

    def draw(self, lines, cursor=None) -> None:
        pass

    def resized(self) -> bool:
        return False

    leave = clear = repaint = rest = close = lambda self: None


class Nobody:
    """In place of tty.Terminal, when nobody sits before the program: it has no keys and no window."""
    erase, whole_keys, simple = "\x7f", False, True

    def __init__(self, inbox, out=None):
        self.inbox, self.out = inbox, out or sys.stderr

    def write(self, text: str) -> None:
        try:
            self.out.write(text)
            self.out.flush()
        except (OSError, ValueError):
            pass  # whoever read it has gone; the work goes on

    def size(self) -> tuple[int, int]:
        return WIDE, 24

    def enter(self) -> None:
        pass

    leave = enter
