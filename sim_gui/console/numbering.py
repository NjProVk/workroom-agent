"""A list in the message goes on by itself: a new line after "1. milk" begins with "2. ", after "- milk" with "- ". The window does
the same (frontend/numbering.js), and one table checks both (tests/test_numbering.py)."""
from __future__ import annotations

import re
import unicodedata

# The indent, the number and what stands after it, or a dash and a box to tick. "1.milk" is an item too, "1.5 kg" and "2026. A year" are not.
ITEM = re.compile(r"""([ \t]*)(?:(\d{1,3})([.)](?:[ \t]+|(?=[^\W\d_]|["'«“„(\[*_`]|$))|、[ \t]*)|([-*•][ \t]+)(\[[ xX]\][ \t]+)?)""")
FENCE = re.compile(r"^[ \t]*(?:```|~~~)", re.M)


def line_of(text: str, at: int) -> str:
    end = text.find("\n", at)
    return text[at:] if end < 0 else text[at:end]


def moved(number: str, by: int) -> str:
    """The number that comes after this one, in the digits it is written in."""
    zero = ord(number[0]) - unicodedata.digit(number[0])
    return "".join(chr(zero + int(sign)) for sign in str(int(number) + by))


def below(text: str, place: int, item: re.Match, by: int) -> str:
    """What stands under this place: the numbers that went on from this item are one more, or one less, as far as they went on."""
    indent, number, sign = item.group(1, 2, 3)
    out, end, at, due = "", place, place, int(number or 0) + 1
    while number and (at := text.find("\n", at) + 1):
        line = line_of(text, at)
        found = ITEM.match(line)
        if line.strip() and len(line) - len(line.lstrip(" \t")) < len(indent):
            break
        if not found or not found[2] or found[1] != indent or found[3][0] != sign[0]:
            continue
        if int(found[2]) != due:
            break
        out, end, due = out + text[end:at + len(indent)] + moved(found[2], by), at + len(indent) + len(found[2]), due + 1
    return out + text[end:]


def new_line(text: str, at: int) -> tuple[str, int, bool]:
    """The text after a new line at this place, where the cursor stands then, and whether the line got a mark."""
    begin = text.rfind("\n", 0, at) + 1
    item = None if len(FENCE.findall(text[:begin])) % 2 else ITEM.match(text[begin:at])
    if not item:
        return text[:at] + "\n" + text[at:], at + 1, False
    if not line_of(text, begin)[item.end():].strip() and begin and ITEM.match(line_of(text, text.rfind("\n", 0, begin - 1) + 1)):
        return *without(text, at), False  # an item with nothing in it: the list is over
    indent, number, sign, dash, box = item.groups()
    mark = indent + (moved(number, 1) + sign if number else dash + ("[ ]" + box[3:] if box else ""))
    return text[:at] + "\n" + mark + below(text, at, item, 1), at + 1 + len(mark), True


def without(text: str, at: int) -> tuple[str, int]:
    """The line of this place with no mark, and the numbers below it as if it had never been there."""
    begin = text.rfind("\n", 0, at) + 1
    item = ITEM.match(line_of(text, begin))
    return text[:begin] + below(text, begin + item.end(), item, -1), begin
