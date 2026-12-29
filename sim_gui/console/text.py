"""Words in the cells of a terminal: how wide they are, cut and wrapped, and made harmless.

A line is a list of pieces (words, style). A style is made of letters: b bold, d grey (what matters less), g green (done, answers),
y yellow (waits for you), r red (deleted, did not work), i italic, u underlined, s struck out, R a row that is chosen, whole. At(column)
between two pieces says where the next one begins, so that columns stay even where a terminal counts some sign wider than we do.
"""
from __future__ import annotations

from functools import lru_cache
import os
import re
import unicodedata


class At:
    """The next piece of the line begins at this column."""
    __slots__ = ("column",)

    def __init__(self, column: int):
        self.column = column

    def __repr__(self):
        return f"At({self.column})"

    def __eq__(self, other):
        return isinstance(other, At) and other.column == self.column


@lru_cache(maxsize=4096)
def cell(sign: str) -> int:
    code = ord(sign)
    if code < 0x300:
        return 1 if code >= 32 and not 0x7F <= code < 0xA0 and code != 0xAD else 0
    if unicodedata.category(sign) in {"Mn", "Me", "Cf", "Cc", "Cs"} or 0x1160 <= code < 0x1200:  # marks over a letter, joiners, the vowels of Hangul
        return 0
    return 2 if unicodedata.east_asian_width(sign) in "WF" else 1


def width(words: str) -> int:
    return len(words) if words.isascii() and words.isprintable() else sum(map(cell, words))


def wide(line) -> int:
    at = 0
    for piece in line:
        at = max(at, piece.column) if isinstance(piece, At) else at + width(piece[0])
    return at


def said(line) -> str:
    """The line as plain words, its columns kept."""
    out = ""
    for piece in line:
        out += " " * (piece.column - width(out)) if isinstance(piece, At) else piece[0]
    return out


def cut(words: str, room: int, sign: str = "…") -> str:
    """The words in so many cells, with a sign that something was left out."""
    if width(words) <= room:
        return words
    if room <= 0:
        return ""
    at, out = width(sign), ""
    for one in words:
        at += cell(one)
        if at > room:
            break
        out += one
    return out.rstrip() + sign


def cut_begin(path: str, room: int) -> str:
    """A path in so many cells: its end says more than its beginning."""
    if width(path) <= room:
        return path
    while path and width(path) > room - 1:
        path = path[1:]
    rest = re.sub(r"^[^/\\]*(?=[/\\])", "", path)
    return "…" + (rest or path)


def at_home(path: str) -> str:
    """The user's own folder is ~, as a terminal has it."""
    home = os.path.expanduser("~")
    inside = os.path.normcase(path).startswith(os.path.normcase(home) + os.sep) or os.path.normcase(path) == os.path.normcase(home)
    return "~" + path[len(home):] if inside and len(home) > 3 else path


def cut_line(line, room: int) -> list:
    if wide(line) <= room:
        return list(line)
    out, at = [], 0
    for piece in line:
        if isinstance(piece, At):
            if piece.column >= room:
                break
            out.append(piece)
            at = max(at, piece.column)
            continue
        words, style = piece
        if at + width(words) > room - 1:
            out.append((cut(words, max(1, room - at)) if width(words) > room - at else words.rstrip() + "…", style))
            break
        out.append(piece)
        at += width(words)
    return out


def row(left, right, room: int, gap: int = 2) -> list:
    """One line with something at its right edge. When there is no room for both, the left part is cut; the right one stays whole
    unless it would take more than half and what the left leaves."""
    left, right = ([(one, "")] if isinstance(one, str) else list(one) for one in (left, right))
    if not said(right).strip():
        return cut_line(left, room)
    right = cut_line(right, max(room // 2, room - gap - wide(left), 1))
    column = room - wide(right)
    left = cut_line(left, column - gap)
    return [*left, At(column), *right]


WORD = re.compile(r"[ \t]+|[^ \t]+")  # a space that is no break ("1 240 ₴") is a part of its word


def wrap(line, room: int, first=(), rest=()) -> list[list]:
    """The line's words over as many lines as they need. first and rest: what begins the first of them and each of the others (a mark, an
    indent). A word longer than a line is broken; the space at the end of a line goes."""
    words = []  # (whether it is the space between two, its pieces): a word may have several styles ("**bold**,")
    for text, style in line:
        for part in WORD.findall(text):
            blank = part[0] in " \t"
            if words and words[-1][0] is blank:
                words[-1][1].append((part, style))
            else:
                words.append((blank, [(part, style)]))
    lines, here = [], list(first)
    at = begin = wide(first)
    space = []
    for blank, pieces in words:
        if blank:
            space = pieces
            continue
        if at + wide(space) + wide(pieces) > room and at > begin:
            lines.append(here)
            here, space = list(rest), []
            at = begin = wide(rest)
        if at > begin:
            here, at = here + space, at + wide(space)
        space = []
        for text, style in pieces:
            while text and at + width(text) > room:
                fits = 0
                while at + width(text[:fits + 1]) <= room:
                    fits += 1
                if not fits and at == begin:
                    fits = 1  # a line too narrow for a single sign
                if fits:
                    here.append((text[:fits], style))
                text = text[fits:]
                lines.append(here)
                here = list(rest)
                at = begin = wide(rest)
            if text:
                here.append((text, style))
                at += width(text)
    lines.append(here)
    return lines


# Words of others ---------------------------------------------------------------------------------------------------------
# A model, a command, a file's name or a web page may bring signs that are orders to a terminal: to move its cursor and draw over a
# question, to name its window, to write into the clipboard. And signs that turn the order of the letters round, or are not seen.
ORDERS = re.compile(
    "\x1b\\][^\x07\x1b]*(?:\x07|\x1b\\\\)?|\x9d[^\x07\x9c\x1b]*(?:\x07|\x9c)?"           # OSC: the title, the clipboard, links
    "|\x1b[PX^_][^\x1b]*(?:\x1b\\\\)?|[\x90\x98\x9e\x9f][^\x9c\x1b]*\x9c?"              # DCS and its kin
    "|(?:\x1b\\[|\x9b)[0-?]*[ -/]*[@-~]?|\x1b[ -/]*[0-~]?")                              # CSI: colours, the cursor; two-letter ones
TURNS = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
UNSEEN = "\u00ad\u034f\u115f\u1160\u17b4\u17b5\u180e\u200b\u200c\u200d\u2060\u2061\u2062\u2063\u2064\u3164\ufeff\uffa0"
DROPPED = {**dict.fromkeys(map(ord, TURNS)), **{code: None for code in [*range(32), *range(0x7F, 0xA0)] if code not in (9, 10)},
           **dict.fromkeys(range(0xD800, 0xE000), "\ufffd")}


def bare(words) -> str:
    """The words without what would give the terminal orders."""
    words = str(words or "")
    if words.isascii() and words.isprintable():
        return words
    return ORDERS.sub("", words.replace("\r\n", "\n")).replace("\r", "\n").translate(DROPPED)


def clean(words) -> str:
    """The same for reading: its tabs are spaces."""
    return bare(words).expandtabs(4)


def one_line(words, room: int | None = None) -> str:
    words = " ".join(clean(words).split())
    return words if room is None else cut(words, room)


def exact(words) -> str:
    """The words of what will be run: nothing is taken out, each sign that would not be seen stands as its number."""
    out = []
    for sign in str(words or "").replace("\r\n", "\n"):
        code = ord(sign)
        if sign == "\n" or sign == "\t" or 32 <= code < 0x7F:
            out.append(sign)
        elif sign in TURNS or sign in UNSEEN or code >= 0xE0000 or code < 32 or 0x7F <= code < 0xA0 or 0xD800 <= code < 0xE000 or 0xFE00 <= code < 0xFE10:
            out.append(f"<U+{code:04X}>")
        else:
            out.append(sign)
    return "".join(out)
