"""What stands in the terminal: the conversation, printed once and left to it, and under it the few lines that change.

The conversation scrolls, is copied and stays after the end as any other output does. Only the lines under it are drawn again
(draw), and only those of them that changed. A list or the settings stand on the terminal's other screen (page): when it is left, the
conversation is there as it was. Each change goes out in one piece, between two marks that a terminal takes for "draw all of this at
once", so nothing flickers.
"""
from __future__ import annotations

from collections import deque
import os

from .text import At, cut_line, wide

START, END = "\x1b[?2026h\x1b[?25l", "\x1b[?2026l"
# The lines that change never go over to the next one, however wide the terminal takes some sign of theirs to be: it would not be known then
# where they stand.
HELD, FREE = "\x1b[?7l", "\x1b[?7h"
# Everything from the cursor's line down is erased, the line first and then the rest: a window erased at once from its first sign goes, as it
# was, to what has scrolled off (tmux), and the conversation would be there twice.
WIPE = "\x1b7\x1b[K\x1b[B\x1b[J\x1b8"
KEPT = 400  # lines of the conversation that can be printed again when the window changes


class Look:
    """How this terminal draws the styles of text.py. depth: how many colours it has (0: none, by NO_COLOR or its kind); light: whether its
    ground is light, None when it has not said."""
    def __init__(self, depth: int = 256, light: bool | None = None):
        self.depth, self.light = depth, light

    # By the ground they stand on: each is read well there. Until that is known, the terminal's own green, yellow and red.
    ON_DARK = {"d": "38;5;246", "g": "38;5;79", "y": "38;5;221", "r": "38;5;210", "R": "48;5;236;38;5;255"}
    ON_LIGHT = {"d": "38;5;242", "g": "38;5;29", "y": "38;5;130", "r": "38;5;160", "R": "48;5;253;38;5;16"}
    PLAIN = {"d": "38;5;244", "g": "32", "y": "33", "r": "31", "R": "7"}
    FEW = {"d": "90", "g": "32", "y": "33", "r": "31", "R": "7"}
    NONE = {"d": "2", "g": "", "y": "", "r": "", "R": "7"}
    SHAPES = {"b": "1", "i": "3", "u": "4", "s": "9"}

    def codes(self) -> dict:
        if not self.depth:
            return self.NONE
        if self.depth < 256:
            return self.FEW
        return self.PLAIN if self.light is None else self.ON_LIGHT if self.light else self.ON_DARK

    def paint(self, line, room: int) -> str:
        """The line with the terminal's orders for its colours. Nothing of it stands beyond the room there is."""
        codes, out, at = self.codes(), [], 0
        chosen = any(not isinstance(piece, At) and "R" in piece[1] for piece in line)
        ground = codes["R"] if chosen else ""
        if chosen:  # the whole row is of one ground, and what stands in it is written over that
            out.append(f"\x1b[{ground}m{' ' * room}\r")
        now = ground
        for piece in line:
            if isinstance(piece, At):
                if piece.column > at:
                    out.append(f"\x1b[{piece.column + 1}G")
                    at = piece.column
                continue
            words, style = piece
            if chosen and codes["R"] == "7":
                style = style.translate({ord(one): None for one in "dgyr"})  # turned round, these would be a ground
            want = ";".join(filter(None, [ground, *(codes.get(one) or self.SHAPES.get(one, "") for one in style if one != "R")]))
            if want != now:
                out.append(f"\x1b[0;{want}m" if want else "\x1b[0m")
                now = want
            out.append(words)
            at += wide([piece])
        if now:
            out.append("\x1b[0m")
        return "".join(out)


class Screen:
    def __init__(self, write, size, look: Look | None = None, reflows: bool = True):
        """write(text): to the terminal. size(): (columns, rows) as they are now. reflows: whether the terminal wraps its lines anew when its
        window gets narrower, as all but a few do."""
        self.write, self.size, self.look, self.reflows = write, size, look or Look(), reflows
        self.columns, self.rows = size()
        self.under, self.cursor = [], (0, 0)  # the lines that change, as (painted, width), and where the cursor stands among them
        self.paged = None    # the lines of the other screen, while it is shown
        self.waiting = None  # what is to be drawn once it is left
        self.held = []       # the pieces that came meanwhile
        self.was = None      # the size the conversation stands there for, while the window has another one: nothing is drawn until settle()
        self.kept = deque()  # the pieces printed last: (what gives the lines, their widths)

    # The conversation -------------------------------------------------------------------------------------------------
    def print(self, *pieces) -> None:
        """Each piece is what gives its lines for a width: they are printed over the ones that change, and stay."""
        if self.paged is not None or self.was is not None:
            self.held += pieces
            return
        lines = [line for piece in pieces for line in self.lines_of(piece)]
        if lines:
            self.write("".join([START, self.up(self.cursor[0]), WIPE, self.printed(lines), HELD, "\r\n".join(line for line, _wide in self.under),
                                self.to_cursor(), FREE, END]))

    def lines_of(self, piece) -> list:
        lines = piece(self.columns)
        self.kept.append((piece, [wide(line) for line in lines]))
        while len(self.kept) > 1 and sum(len(widths) for _piece, widths in self.kept) - len(self.kept[0][1]) > KEPT:
            self.kept.popleft()
        return lines

    def printed(self, lines) -> str:
        return "".join(self.look.paint(line, self.columns) + "\r\n" for line in lines)

    # The lines under it -----------------------------------------------------------------------------------------------
    def draw(self, lines, cursor=None) -> None:
        """lines: all of them, as they are to stand now. cursor: (row, column) among them, None to hide it."""
        if self.paged is not None or self.was is not None:
            self.waiting = (lines, cursor)
            return
        over = max(0, len(lines) - (self.rows - 1))  # the last ones are what is written and what may be pressed: those stay in sight
        lines = [cut_line(line, self.columns) for line in lines[over:]] or [[]]
        new, had = [(self.look.paint(line, self.columns), wide(line)) for line in lines], self.under
        place = (max(0, cursor[0] - over), cursor[1], True) if cursor else (len(new) - 1, 0, False)
        if new == had and place == self.cursor:
            return
        out = [START, self.up(self.cursor[0]), HELD]
        for number, line in enumerate(new):
            out.append("\r\n" if number else "")
            if number >= len(had) or had[number] != line:
                out.append("\x1b[2K" + line[0])
        if len(had) > len(new):
            out.append("\r\n\x1b[J\x1b[A")
        self.under, self.cursor = new, place
        self.write("".join([*out, self.to_cursor(), FREE, END]))

    @staticmethod
    def up(rows: int) -> str:
        return "\r" + (f"\x1b[{rows}A" if rows else "")

    def to_cursor(self) -> str:
        """From the last of the lines that change to where the cursor is to stand."""
        row, column, seen = (*self.cursor, False)[:3]
        return self.up(max(0, len(self.under) - 1 - row)) + (f"\x1b[{column + 1}G" if column else "") + ("\x1b[?25h" if seen else "")

    # The other screen -------------------------------------------------------------------------------------------------
    def page(self, lines, cursor=None) -> None:
        """A list, the settings: the whole window, until leave()."""
        lines = [self.look.paint(cut_line(line, self.columns), self.columns) for line in lines[:self.rows]]
        lines += [""] * (self.rows - len(lines))
        out = [START]
        if self.paged is None:
            out.append("\x1b[?1049h\x1b[2J")
            self.paged = [""] * self.rows
        out.append(HELD)
        for number, line in enumerate(lines):
            if self.paged[number] != line:
                out.append(f"\x1b[{number + 1};1H\x1b[2K{line}")
        self.paged = lines
        self.write("".join([*out, FREE, f"\x1b[{cursor[0] + 1};{cursor[1] + 1}H\x1b[?25h" if cursor else "", END]))

    def leave(self) -> None:
        """Back to the conversation, as it was, and what was said meanwhile."""
        if self.paged is None:
            return
        self.paged = None
        self.write(START + "\x1b[?1049l" + END)
        if self.was is None:
            self.meanwhile()

    def meanwhile(self) -> None:
        """What was said while nothing could be drawn."""
        pieces, self.held = self.held, []
        self.print(*pieces)
        waiting, self.waiting = self.waiting, None
        if waiting:
            self.draw(*waiting)

    # The window's size ------------------------------------------------------------------------------------------------
    def resized(self) -> bool:
        """Whether the window has another size now. Its lines were wrapped anew then, each terminal in a way of its own, and those that change
        stand where they did not. Nothing more is drawn until it is known where: settle()."""
        now = self.size()
        if now == (self.columns, self.rows):
            return False
        self.was = self.was or (self.columns, self.rows)
        self.columns, self.rows = now
        if self.paged is not None:
            self.write("\x1b[2J")
            self.paged = [""] * self.rows
        return True

    @property
    def unsettled(self) -> bool:
        return self.was is not None and self.paged is None

    def settle(self, at: int | None = None) -> None:
        """What can be seen of the conversation is printed once more, for this width. The caller draws the rest. at: the line of the window the
        cursor stands in, when the terminal has told it."""
        if self.unsettled:
            self.was = None
            self.again(at)
            self.meanwhile()

    def again(self, at: int | None = None) -> None:
        """The pieces that are whole in the window are printed for its width, in their place. One that has scrolled off, be it in part, is left
        as the terminal has it: it would stand there twice."""
        def rows(width):
            return max(1, -(-width // self.columns)) if self.reflows else 1
        row, column = self.cursor[:2]
        above = sum(rows(width) for _line, width in self.under[:row]) + (column // self.columns if self.reflows else 0)
        pieces, up = [], above
        room = self.rows - sum(rows(width) for _line, width in self.under) if at is None else at - above
        while self.kept and (size := sum(map(rows, self.kept[-1][1]))) <= room:
            pieces.insert(0, self.kept.pop()[0])
            room, up = room - size, up + size
        self.under, self.cursor = [], (0, 0)
        self.write("".join([START, self.up(up), WIPE, self.printed([line for piece in pieces for line in self.lines_of(piece)]), END]))

    def clear(self) -> None:
        """The window drawn anew from its top, whatever another program has left there: as much of the conversation as it holds, of the piece at
        its edge only the end. The caller draws the rest."""
        lines, room = [], max(0, self.rows - len(self.under))
        for piece, _widths in reversed(self.kept):
            if len(lines) >= room:
                break
            lines = piece(self.columns) + lines
        self.under, self.cursor = [], (0, 0)
        self.write("".join([START, "\x1b[H", WIPE, self.printed(lines[-room:] if room else []), END]))

    def repaint(self) -> None:
        """The same in other colours, or in another language, in its place."""
        if self.paged is None:
            self.again()
        else:
            self.was, self.paged = self.was or (self.columns, self.rows), [None] * self.rows

    def rest(self) -> None:
        """The terminal is the shell's for a while; the next draw() begins under what is there then."""
        self.write(self.up(self.cursor[0]) + WIPE + "\x1b[?25h")
        self.under, self.cursor = [], (0, 0)

    def close(self) -> None:
        """The program ends: what it showed under the conversation goes, the conversation stays."""
        self.waiting = None
        self.leave()
        self.settle()
        self.write(self.up(self.cursor[0]) + WIPE + "\x1b[?25h")
        self.under, self.cursor = [], (0, 0)


def colours(environment=os.environ) -> int:
    """How many colours the terminal has, by what it says of itself."""
    kind = environment.get("TERM", "")
    if environment.get("NO_COLOR") or kind in ("dumb", "vt100", "vt102", "vt220"):
        return 0
    if os.name == "nt" or "256" in kind or environment.get("COLORTERM") in ("truecolor", "24bit") or kind.startswith(("xterm", "tmux", "screen", "alacritty", "foot")):
        return 256
    return 16
