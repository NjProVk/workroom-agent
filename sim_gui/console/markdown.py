"""An answer's Markdown in the lines of a terminal, piece by piece as it comes.

What is printed over the message field stays there for good, so a piece is given out only when nothing that comes after it can change
it: a paragraph once a blank line stands under it, a list's item when the next one begins, a piece of code line by line, a table when it
is over. Till then it is the answer's open end, drawn again with each word (Answer.open).

Code is printed as it is, at the left edge and without a frame: what is copied from the terminal can be run.
"""
from __future__ import annotations

from html import unescape
import re

from .text import At, clean, cut_line, wide, wrap

FENCE = re.compile(r" {0,3}(`{3,}|~{3,})\s*([^`\s]*)[^`]*$")
HEADING = re.compile(r" {0,3}(#{1,6})(?:\s+(.*?))?(?:\s+#+)?\s*$")
RULE = re.compile(r" {0,3}([-*_])(?:\s*\1){2,}\s*$")
ITEM = re.compile(r"(\s*)([-*+•]|\d{1,9}[.)])(?:(\s+)(.*)|\s*)$")
QUOTE = re.compile(r" {0,3}> ?(.*)$")
TABLE = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
INLINE = re.compile(
    r"\\([!-/:-@\[-`{-~])"                                  # 1 an escaped sign
    r"|(`+)(?!`)(.+?)(?<!`)\2(?!`)"                         # 2, 3 code
    r"|!\[([^\]]*)\]\(\s*<?([^\s)>]*)>?[^)]*\)"             # 4, 5 a picture
    r"|\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*<?([^\s)>]*)>?(?:\s+[^)]*)?\)"  # 6, 7 a link
    r"|<((?:https?|mailto):[^>\s]+)>"                       # 8 an address
    r"|(\*\*\*|___)(?=\S)(.+?)(?<=\S)\9"                    # 9, 10 bold and slanted
    r"|(\*\*|__)(?=\S)(.+?)(?<=\S)\11(?!\*)"               # 11, 12 bold
    r"|(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?!\*)"      # 13 slanted
    r"|(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)"           # 14 slanted
    r"|~~(?=\S)(.+?)(?<=\S)~~"                              # 15 struck out
    r"|<br\s*/?>", re.S)                                    # a line's end


def inline(words: str, style: str = "") -> list:
    """The pieces of a paragraph: what is bold, code, a link with its address."""
    out, at = [], 0

    def put(text, kind=""):
        if text:
            out.append((text, style + kind))
    for found in INLINE.finditer(words):
        put(unescape(words[at:found.start()]))
        at = found.end()
        kind = found.lastindex
        if kind == 1:
            put(found[1])
        elif found[3] is not None:
            code = found[3].replace("\n", " ")
            put(code[1:-1] if len(code) > 2 and code[0] == code[-1] == " " and code.strip() else code, "b")
        elif found[5] is not None:
            put(f"[{found[4]}] " if found[4] else "")
            put(found[5], "u")
        elif found[7] is not None:
            named = found[6].strip()
            if named and named.strip("`*_") not in (found[7], found[7].split("://")[-1]):
                out.extend(inline(named, style))
                if found[7] and not found[7].startswith("#"):  # an address is always seen: a link's words may name another place
                    put(f" ({found[7]})", "d")
            else:
                put(found[7], "u")
        elif found[8]:
            put(found[8], "u")
        elif found[10] is not None:
            out.extend(inline(found[10], style + "bi"))
        elif found[12] is not None:
            out.extend(inline(found[12], style + "b"))
        elif found[13] is not None or found[14] is not None:
            out.extend(inline(found[13] or found[14], style + "i"))
        elif found[15] is not None:
            out.extend(inline(found[15], style + "s"))
        else:
            out.append(("\n", ""))
    put(unescape(words[at:]))
    return out


def prose(words: str, room: int, first=(), rest=(), style: str = "") -> list[list]:
    """A paragraph over its lines; a break the model asked for (two spaces at a line's end, a backslash, <br>) stays."""
    words = re.sub(r"(?: {2,}|\\)\n[ \t]*", "<br>", words.strip("\n"))
    lines, here, begin = [], [], first
    for piece in [*inline(re.sub(r"\s*\n\s*", " ", words), style), ("\n", "")]:
        if piece[0] != "\n":
            here.append(piece)
            continue
        lines += wrap(here, room, begin, rest)
        here, begin = [], rest
    return lines


def table(rows: list[list[str]], room: int, indent: int = 0) -> list[list]:
    """Even columns. One that is too wide gives room to the others and goes over to more lines; when even that does not help, each row is
    told as a list: the column's name, and what stands there."""
    count = max(map(len, rows))
    cells = [[inline(cell.strip()) for cell in row] + [[]] * (count - len(row)) for row in rows]
    want = [max(wide(row[column]) for row in cells) for column in range(count)]
    free = room - indent - 2 * (count - 1)
    give = list(want)
    while sum(give) > free and max(give) > 1:
        give[give.index(max(give))] -= 1
    if any(share < min(size, 10) for share, size in zip(give, want)):
        out = []
        for row in cells[1:]:
            out += [[]] if out else []
            for name, cell in zip(cells[0], row):
                if cell:
                    out += wrap([*[(text, style + "d") for text, style in name], *([(": ", "d")] if name else []), *cell], room, [(" " * indent, "")], [(" " * (indent + 2), "")])
        return out
    places = [indent + sum(give[:column]) + 2 * column for column in range(count)]
    out = []
    for number, row in enumerate(cells):
        shown = [wrap([(text, style + "b") for text, style in cell] if not number else cell, size) for cell, size in zip(row, give)]
        for line in range(max(map(len, shown))):
            here = []
            for place, cell in zip(places, shown):
                if line < len(cell) and cell[line]:
                    here += [At(place), *cell[line]]
            out.append(here)
    return out


def split_row(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [cell.replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


class Answer:
    """One text of an answer. feed(text) takes it as it is now, longer than before, and gives the lines that are finished; open() draws the
    rest of it. Between two blocks stands one empty line, never two."""
    KEPT = ("at", "fence", "gap", "began", "close", "listed")

    def __init__(self, room: int):
        self.room = room
        self.at = 0          # how much of the text has been given out
        self.fence = None    # (the sign that ends the code being written, its indent)
        self.gap = 0         # empty lines of the code, given out once a line of it follows
        self.began = False   # something was given out: an empty line goes before the next block
        self.close = False   # the next block may stand close to the last one: a list's items, the lines of code
        self.listed = ""     # the sort of the list the last block belongs to, and with it an indented one that follows

    def feed(self, text: str, whole: bool = False) -> list[list]:
        """whole: nothing more will come."""
        out = []
        while self.at < len(text) and (block := self.block(list(self.rows(text, self.at)), whole)):
            end, lines, together = block
            if lines and self.began and not (self.close and together):
                out.append([])
            out += lines
            self.began = self.began or bool(lines)
            self.close, self.at = together, end
        return out

    def state(self) -> dict:
        return {name: getattr(self, name) for name in self.KEPT}

    def open(self, text: str) -> list[list]:
        """The end of the text that may still change, as it would be printed now."""
        kept = self.state()
        try:
            return self.feed(text, whole=True)
        finally:
            self.__dict__.update(kept)

    @staticmethod
    def rows(text, at):
        """The lines from here on: (line, where the next one begins, whether it is over)."""
        while at < len(text):
            end = text.find("\n", at)
            yield (text[at:], len(text), False) if end < 0 else (text[at:end], end + 1, True)
            at = end + 1 if end >= 0 else len(text)

    def block(self, rows, whole):
        """The next block as (where it ends, its lines, whether the next one may stand close to it); None while it may go on."""
        line, after, over = rows[0]
        if not over and not whole:
            return None  # what this line is may turn out with its next letter
        if self.fence:
            return after, *self.code(line)
        if not line.strip():
            return self.pause(rows, whole)
        indented = self.listed and line[:2] == "  "
        if found := (FENCE.match(line.strip()) if indented else FENCE.match(line)):
            self.fence, self.gap = (found[1], len(line) - len(line.lstrip())), 0
            name = clean(found[2])
            return after, [[(name, "d")]] if name else [], bool(name)
        if ITEM.match(line) and not RULE.match(line):
            return self.item(rows, whole)
        if indented:
            return self.paragraph(rows, whole, line[:len(line) - len(line.lstrip())][:12])
        self.listed = ""
        if found := HEADING.match(line):
            return after, prose(clean(found[2]), self.room, style="b") if found[2] else [], False
        if RULE.match(line):
            return after, [], False
        if "|" in line and len(rows) > 1 and TABLE.match(rows[1][0]) and "-" in rows[1][0] and (rows[1][2] or whole):
            return self.table(rows, whole)
        if QUOTE.match(line):
            return self.quote(rows, whole)
        if line.startswith("    "):
            return after, [[(clean(line[4:]), "")]], True
        return self.paragraph(rows, whole)

    def code(self, line):
        mark, indent = self.fence
        if re.fullmatch(rf"\s*{re.escape(mark[0])}{{{len(mark)},}}\s*", line):
            self.fence = None
            return [], False
        if not line.strip():
            self.gap += 1
            return [], self.close
        gap, self.gap = self.gap if self.close else 0, 0
        lead = len(line) - len(line.lstrip(" "))
        return [*([] for _ in range(gap)), [(clean(line[min(lead, indent):]), "")]], True

    def pause(self, rows, whole):
        """An empty line. A list may go on under it."""
        if self.close and self.listed:
            following = next(((line, over) for line, _after, over in rows if line.strip()), None)
            if (following is None or not following[1]) and not whole:
                return None
            found = following and ITEM.match(following[0])
            if found and (found[1] or self.sort(found[2]) == self.listed):
                return rows[0][1], [], True
        return rows[0][1], [], False

    @staticmethod
    def sort(mark):
        return "1" if mark[0].isdigit() else mark

    def starts(self, line):
        """Whether the line begins a block of its own, and so ends the paragraph above it."""
        item = ITEM.match(line)
        return not line.strip() or FENCE.match(line.strip()) or HEADING.match(line) and line.strip("# ") or QUOTE.match(line) or RULE.match(line) \
            or item and item[4] and (self.listed or not item[2][0].isdigit() or item[2] in ("1.", "1)"))

    def paragraph(self, rows, whole, lead=""):
        words, end = [rows[0][0]], rows[0][1]

        def lines(style=""):
            return prose(clean("\n".join(words)), self.room, [(lead, "")] if lead else (), [(lead, "")] if lead else (), style)
        for number, (line, after, over) in enumerate(rows[1:], 1):
            if not over and not whole:
                return None
            if re.fullmatch(r" {0,3}(=+|-+)\s*", line) and len(line.strip()) > 1:
                return after, lines("b"), False
            if self.starts(line) or "|" in line and number + 1 < len(rows) and TABLE.match(rows[number + 1][0]):
                return end, lines(), False
            words.append(line)
            end = after
        return (end, lines(), False) if whole else None

    def item(self, rows, whole):
        line, end, _over = rows[0]
        found = ITEM.match(line)
        words, over_now = [found[4] or ""], whole
        for line, after, over in rows[1:]:
            if not over and not whole:
                break
            if ITEM.match(line) or self.starts(line):
                over_now = True
                break
            words.append(line.strip())
            end = after
        if not over_now:
            return None
        depth = min(len(found[1].expandtabs(4)) // 2, 6)
        mark = found[2] if found[2][0].isdigit() else "•"
        if box := re.match(r"\[([ xX])\]\s+", words[0]):
            words[0], mark = words[0][box.end():], "✓" if box[1] in "xX" else "·"
        if not found[1]:
            if self.listed and self.sort(found[2]) != self.listed:
                self.close = False  # another list
            self.listed = self.sort(found[2])
        lead = "  " * depth
        return end, prose(clean("\n".join(words)), self.room, [(lead, ""), (mark, "g" if mark == "✓" else ""), (" ", "")],
                          [(lead + " " * (len(mark) + 1), "")]), True

    def quote(self, rows, whole):
        words, end, over_now = [], rows[0][1], whole
        for line, after, over in rows:
            found = QUOTE.match(line)
            if not over and not whole or not found:
                over_now = over_now or not found and over
                break
            words.append(found[1])
            end = after
        if not over_now:
            return None
        out = []
        for part in re.split(r"\n\s*\n", clean("\n".join(words)).strip()):
            out += [[("│", "d")]] if out else []
            out += prose(part, self.room, [("│ ", "d")], [("│ ", "d")])
        return end, out, False

    def table(self, rows, whole):
        cells, end, over_now = [split_row(clean(rows[0][0]))], rows[1][1], whole
        for line, after, over in rows[2:]:
            if not over and not whole or "|" not in line:
                over_now = over_now or over and "|" not in line
                break
            cells.append(split_row(clean(line)))
            end = after
        if not over_now:
            return None
        return end, [cut_line(line, self.room) for line in table(cells, self.room)], False
