"""The tables of a program's page (scope_import.py): which side the columns put each address on.

"In scope | Yes" is read as a person reads it: by what stands over the column. A "no" under a heading that has nothing to
do with the scope (a bounty, a login) takes nothing out; one that may be about anything is taken for "not to be tested",
and said to be a guess."""
from __future__ import annotations

import csv
import re
from typing import Callable, NamedTuple

from .scope_words import ALSO_NO, ALSO_YES, ASIDE, EXCEPT, GONE, IN, NO, NOTHING_SAID, OUT, SCOPED, YES

RULE = re.compile(r"[\s|:+=-]*-{2,}[\s|:+=-]*")  # |---|:-:| under the head of a Markdown table
ASSETS = re.compile(r"(?:asset|target|host|hostname|domain|subdomain|url|uri|identifier|endpoint|address|website|name|scope)s?", re.I)  # the column of the addresses
HEAD = re.compile(r"(?!.*(?://|\w\.\w|\*\.))[^@\\<>\"{}=]{0,48}")  # what may stand over a column: a few words, no address


class Line(NamedTuple):
    """A line of the page: its side as the columns tell it ("in", "out", "doubt" for one that only may be out, "say" for a
    rule in words, "" where they do not), and a remark."""
    text: str
    side: str = ""
    note: str = ""


def cells_of(line: str, mark: str) -> list[str]:
    if mark in ",;":
        try:
            return [cell.strip() for cell in next(csv.reader([line], delimiter=mark))]
        except (csv.Error, StopIteration):
            return []
    if mark == "\t":
        return [cell.strip() for cell in line.split("\t")]
    cells, start, depth = [], 0, 0
    for at, letter in enumerate(line + "|"):  # not inside the brackets of a (a|b) group
        depth = max(0, depth + (letter == "(") - (letter == ")"))
        if letter == "|" and not depth:
            cells.append(line[start:at].strip())
            start = at + 1
    return cells[bool(line.lstrip().startswith("|")):len(cells) - bool(line.rstrip().endswith("|"))]


def role_of(head: str) -> str:
    """What a column says of its rows: "in" (yes: in scope), "out" (yes: out of it), "aside" (nothing of the scope), ""."""
    head = " ".join(head.replace("_", " ").strip(" :*?#()`").split())
    if ASIDE.search(head):
        return "aside"
    if OUT.search(head):
        return "out"
    return "in" if IN.fullmatch(head) or SCOPED.search(head) else ""


def word_of(cell: str) -> str:
    """What a cell answers: "yes", "no", "none" when it says nothing, "" for other words."""
    word = cell.replace("\ufe0f", "").replace("[ ]", "[]").strip(" *_`.!").casefold()
    if word in NOTHING_SAID:
        return "none"
    for part in (word, re.split(r"[\s,.;:(]", word, maxsplit=1)[0]):  # "yes, all of it"
        if part in YES or part in ALSO_YES:
            return "yes"
        if part in NO or part in ALSO_NO:
            return "no"
    return ""


def side_told(cell: str, role: str, plainly: bool) -> str:
    """What a cell of a column about the scope says of the row: "in", "out", "doubt", or "" for a remark. plainly: the
    column is headed "In scope" and nothing else, so a word that is not known here may as well mean "no"."""
    word, text = word_of(cell), cell.strip(" *_")
    if role == "out":
        return {"yes": "out", "no": "", "none": ""}.get(word, "doubt")
    if word == "no" or OUT.search(cell) or GONE.search(cell) and not IN.search(cell):
        return "out"
    if word == "yes" or IN.fullmatch(text):
        return "in"
    return "doubt" if word == "none" or plainly and len(text.split()) == 1 else ""


def read_row(cells: list[str], roles: list[str], heads: list[str], named: Callable[[str], bool]) -> list[Line]:
    """One row under a head that says something of the scope."""
    cells = [*cells, *[""] * (len(roles) - len(cells))]
    split = [named(cell) for cell in cells]
    both = {role for role, address in zip(roles, split) if address} >= {"in", "out"}
    kept, more, told, notes = [], [], set(), []
    for cell, role, head, address in zip(cells, roles, heads, split):
        word = "" if address else word_of(cell)
        if role == "out" and (address or cell and not word and re.search(r"[\s/,;]", cell)):  # what is taken out of the row's asset, by name or in words
            more += [Line(cell, "out")] if address else []
            if re.sub(r"[\w*.:/-]*\w\.\w[\w*.:/-]*|[\s,;]+", "", cell):
                notes.append(f"{head}: {cell}")
            continue
        if both and role == "in" and address:
            more.append(Line(cell, "in"))
            continue
        if role in {"in", "out"} and not address:
            side = side_told(cell, role, bool(IN.fullmatch(" ".join(head.replace("_", " ").strip(" :*?#()`").split()))))
            told.add(side)
            if not word and not side:
                notes.append(cell)
            continue
        if not role and word == "no" and cell.casefold() not in ALSO_NO:
            told.add("doubt")
        kept.append("" if role == "aside" and word else cell)
    side = next((side for side in ("out", "doubt", "in") if side in told), "")
    asset = next((cell for cell, address, role in zip(cells, split, roles) if address and role != "out"), "")
    lines = []
    if any(map(named, kept)):
        lines.append(Line("\t".join(kept) if len(kept) > 1 else kept[0], side, "; ".join(notes) if side in {"", "in"} else ""))
        lines += [Line(f"{asset}: {note}", "say") for note in notes if EXCEPT.search(note) or OUT.search(note)]
    return [*lines, *more]


def tabled(lines: list[str], named: Callable[[str], bool]) -> list[Line]:
    """The lines of a text (none of them empty) with its tables read. named: whether a text names an address."""
    told, at = [], 0
    while at < len(lines):
        head = lines[at]
        first = at + 1 + (at + 1 < len(lines) and bool(RULE.fullmatch(lines[at + 1])))
        below = lines[first] if first < len(lines) else ""
        mark = next((mark for mark in "|\t,;" if mark in head and mark in below), "") if len(head) < 2000 else ""
        if mark in {",", ";"} and re.search(r"[|\t]", head):
            mark = ""
        heads = cells_of(head, mark) if mark else []
        roles = [role_of(cell) for cell in heads]
        cells = cells_of(below, mark) if mark else []
        good = len(heads) > 1 and any(roles) and all(HEAD.fullmatch(cell) and len(cell.split()) < 7 for cell in heads) and any(map(named, cells)) and len(cells) <= len(heads)
        if good and mark in {",", ";"}:  # a line with commas is a table only where it surely is one
            good = (bool({"in", "out"} & set(roles)) or any(ASSETS.fullmatch(cell.strip(" *_`")) for cell in heads)) and len(cells) == len(heads)
        if not good:
            told.append(Line(head))
            at += 1
            continue
        if not {"in", "out"} & set(roles):
            told.append(Line(head))
        at = first
        while at < len(lines) and (mark in lines[at] or mark == "\t" and named(lines[at]) and not re.search(r"\s", lines[at].strip())):
            cells = cells_of(lines[at], mark)
            if len(cells) > len(heads) or not cells:
                told.append(Line(lines[at]))
            elif not RULE.fullmatch(lines[at]):
                told += read_row(cells, roles, heads, named) if any(map(named, cells)) else [Line(lines[at])]
            at += 1
    return told
