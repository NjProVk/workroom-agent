"""A terminal for the checks: it draws what a program prints, keeps what has scrolled off, and wraps its lines anew when its window
gets narrower, as real ones do. What it does not know is an error: the console may ask a terminal for nothing unusual."""
from __future__ import annotations

import re

from sim_gui.console.text import cell

ORDER = re.compile(r"\x1b\[([?>=<]?)([0-9;:]*)([ -/]*)([@-~])|\x1b\]([^\x07\x1b]*)(?:\x07|\x1b\\)|\x1b([78=>cM])")
BLANK = (" ", "")


class Row:
    def __init__(self, cells=()):
        self.cells, self.goes_on = list(cells), False  # goes_on: the terminal itself has broken the line here

    def text(self):
        return "".join(sign for sign, _style in self.cells).rstrip()


class Terminal:
    def __init__(self, columns=80, rows=24, reflows=True, keeps=False):
        """keeps: tmux. What is erased from the window's first sign on goes to what has scrolled off, and in a window of another size the empty
        lines under the last words keep their place: others scroll off for them."""
        self.columns, self.rows, self.reflows, self.keeps, self.marked = columns, rows, reflows, keeps, (0, 0)
        self.above, self.lines, self.x, self.y = [], [Row() for _ in range(rows)], 0, 0
        self.waits = False  # the cursor stands behind the last column: the next sign begins a line
        self.copies = False  # whether what is written into the clipboard is the user's wish
        self.style, self.other, self.modes, self.titles, self.shown = "", None, {"?25": True}, [], 0

    # What the program prints ------------------------------------------------------------------------------------------
    def write(self, text):
        at = 0
        while at < len(text):
            sign = text[at]
            if sign == "\x1b":
                found = ORDER.match(text, at)
                assert found, f"not an order this terminal knows: {text[at:at + 20]!r}"
                self.order(*found.groups())
                at = found.end()
                continue
            at += 1
            if sign == "\r":
                self.x, self.waits = 0, False
            elif sign == "\n":
                self.down()
            elif sign == "\x07":
                pass
            else:
                assert ord(sign) >= 32 and not 0x7F <= ord(sign) < 0xA0, f"{sign!r} reached the terminal"
                self.put(sign)
        self.shown += 1

    def down(self):
        self.waits = False
        if self.y < self.rows - 1:
            self.y += 1
            return
        row = self.lines.pop(0)
        if self.other is None:
            self.above.append(row)
        self.lines.append(Row())

    def put(self, sign):
        size = cell(sign)
        row = self.lines[self.y]
        if not size:
            if self.x and self.x <= len(row.cells):
                row.cells[self.x - 1] = (row.cells[self.x - 1][0] + sign, row.cells[self.x - 1][1])
            return
        if self.waits or self.x + size > self.columns:
            row.goes_on = True
            self.x = 0
            self.down()
            row = self.lines[self.y]
        row.cells += [BLANK] * (self.x + size - len(row.cells))
        row.cells[self.x] = (sign, self.style)
        if size == 2:
            row.cells[self.x + 1] = ("", self.style)
        self.x += size
        if self.x >= self.columns:
            self.x, self.waits = self.columns - 1, True

    def order(self, private, numbers, between, kind, system, short):
        if system is not None:
            assert system[:2] == "2;" or system[:3] in ("11;", "10;") or system[:5] == "52;c;" and self.copies, f"the terminal is told {system!r}"
            self.titles += [system[2:]] if system[:2] == "2;" else []
            return
        if short:
            assert short in "78", short
            if short == "7":
                self.marked = self.x, self.y
            else:
                (self.x, self.y), self.waits = self.marked, False
            return
        values = [int(one) for one in re.split("[;:]", numbers) if one] if numbers else []
        first = values[0] if values else 0
        if private or between:
            if kind in "hl":
                for value in values:
                    self.modes[private + str(value)] = kind == "h"
                    if value == 1049:
                        self.turn(kind == "h")
            else:
                assert private + kind in (">u", "<u", ">m", "?u", ">q", "?p") or between == "$", (private, numbers, between, kind)
            return
        self.waits = self.waits and kind == "m"
        row = self.lines[self.y]
        if kind == "m":
            self.style = "" if not values or values == [0] else ";".join(filter(None, [self.style, numbers]))
        elif kind == "A":
            self.y = max(0, self.y - max(1, first))
        elif kind == "B":
            self.y = min(self.rows - 1, self.y + max(1, first))
        elif kind == "C":
            self.x = min(self.columns - 1, self.x + max(1, first))
        elif kind == "D":
            self.x = max(0, self.x - max(1, first))
        elif kind == "G":
            self.x = min(self.columns, max(1, first)) - 1
        elif kind == "H":
            self.y, self.x = min(self.rows, max(1, first)) - 1, min(self.columns, max(1, values[1] if len(values) > 1 else 1)) - 1
        elif kind == "K":
            if first == 2:
                row.cells.clear()
            else:
                assert first == 0
                del row.cells[self.x:]
            row.goes_on = False
        elif kind == "J":
            if self.keeps and self.other is None and (first == 2 or not first and not self.x and not self.y):
                self.above += self.lines[:max([number + 1 for number, line in enumerate(self.lines) if line.text()], default=0)]
                self.lines = [Row() for _ in range(self.rows)]
            elif first == 0:
                del row.cells[self.x:]
                row.goes_on = False
                for other in self.lines[self.y + 1:]:
                    other.cells.clear()
                    other.goes_on = False
            else:
                assert first == 2
                self.lines = [Row() for _ in range(self.rows)]
        elif kind in "cnpt":
            pass  # a question: what the terminal is
        else:
            raise AssertionError(f"CSI {numbers} {kind}")

    def turn(self, other):
        """The other screen, where nothing scrolls off, and back to what stood here."""
        if other and self.other is None:
            self.other = (self.lines, self.x, self.y)
            self.lines = [Row() for _ in range(self.rows)]
        elif not other and self.other is not None:
            self.lines, self.x, self.y = self.other
            self.other = None
        self.waits = False

    # What its owner does ----------------------------------------------------------------------------------------------
    def resize(self, columns, rows):
        if self.keeps:
            self.of_another_height(rows)
        if self.other is None:
            self.lines, self.x, self.y = self.wrapped(self.lines, self.x, self.y, columns, rows)
        else:
            self.other = self.wrapped(*self.other, columns, rows)
            self.lines = ([Row(row.cells[:columns]) for row in self.lines] + [Row() for _ in range(rows)])[:rows]
            self.x, self.y = min(self.x, columns - 1), min(self.y, rows - 1)
        self.lines += [Row() for _ in range(rows - len(self.lines))]
        self.x, self.y = min(self.x, columns - 1), max(0, min(self.y, rows - 1))
        self.columns, self.rows, self.waits = columns, rows, False

    def of_another_height(self, rows):
        """tmux: a lower window gives up the empty lines at its end first, a higher one takes back what has scrolled off."""
        lines, y = (self.lines, self.y) if self.other is None else (self.other[0], self.other[2])
        while len(lines) > rows and len(lines) - 1 > y and not lines[-1].text():
            lines.pop()
        while len(lines) > rows:
            self.above.append(lines.pop(0))
            y = max(0, y - 1)
        while len(lines) < rows and self.above:
            lines.insert(0, self.above.pop())
            y += 1
        lines += [Row() for _ in range(rows - len(lines))]
        if self.other is None:
            self.y = y
        else:
            self.other = (lines, self.other[1], y)

    def wrapped(self, lines, x, y, columns, rows):
        """The usual screen in a window of another size: every line is wrapped anew, and the cursor stays at its sign."""
        every, cursor = [*self.above, *lines], len(self.above) + y
        if self.reflows:
            joined, out, place = [], [], None  # the lines as the program wrote them
            for number, row in enumerate(every):
                if not number or not every[number - 1].goes_on:
                    joined.append([])
                if number == cursor:
                    place = (len(joined) - 1, len(joined[-1]) + x)
                cells = row.cells + [BLANK] * (self.columns - len(row.cells)) if row.goes_on else list(row.cells)
                while cells and not row.goes_on and cells[-1] == BLANK:
                    cells.pop()
                joined[-1] += cells
            for number, cells in enumerate(joined):
                begin = len(out)
                while True:
                    size = columns - (len(cells) > columns and cells[columns][0] == "")  # a wide sign is not cut in two
                    out.append(Row(cells[:size]))
                    cells = cells[size:]
                    if not cells:
                        break
                    out[-1].goes_on = True
                if number == place[0]:
                    cursor, x = begin + place[1] // columns, place[1] % columns
                    while len(out) <= cursor:
                        out[-1].goes_on = True
                        out.append(Row())
        else:
            out, x = [Row(row.cells[:columns]) for row in every], min(x, columns - 1)
        last = len(out) - 1 if self.keeps else max([number for number, row in enumerate(out) if row.text()] + [cursor])
        top = max(0, last + 1 - rows)
        self.above = out[:top]
        return (out[top:last + 1] + [Row() for _ in range(rows)])[:rows], x, cursor - top

    # What is seen -----------------------------------------------------------------------------------------------------
    def seen(self):
        """The window's lines, without the empty ones at its end."""
        lines = [row.text() for row in self.lines]
        while lines and not lines[-1]:
            lines.pop()
        return lines

    def everything(self):
        """What has scrolled off, and the window."""
        lines = [*self.above, *self.lines]
        return "\n".join(row.text() for row in lines).rstrip("\n")

    def styled(self, words):
        """The styles of the first place where these words stand."""
        for row in [*self.above, *self.lines]:
            text = "".join(sign for sign, _style in row.cells)
            if words in text:
                at = 0
                for number, (sign, _style) in enumerate(row.cells):
                    if at == text.index(words):
                        return [style for _sign, style in row.cells[number:number + len(words)]]
                    at += len(sign)
        raise AssertionError(f"{words!r} is not there:\n{self.everything()}")
