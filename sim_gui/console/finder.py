"""What is typed finds a thing by its name, by the other words people call it, and by what is said of it: the search of the window
(frontend/finder.js), sign for sign, so that a word finds the same in both. When nothing answers, the small words of a sentence are left out
("чтоб не спрашивал").
"""
from __future__ import annotations

import unicodedata

BARE = str.maketrans({"đ": "d", "ł": "l", "ß": "ss"})  # whose mark is a part of the letter


def small(text) -> str:
    return unicodedata.normalize("NFC", str(text or "").lower())


def plain(text) -> str:
    """Without the marks over the letters, which many leave out: "темная" is "тёмная"."""
    return "".join(sign for sign in unicodedata.normalize("NFD", small(text)) if not "\u0300" <= sign <= "\u036f").translate(BARE)


def words(text: str) -> str:
    return " " + "".join(sign if unicodedata.category(sign)[0] in "LMN" else " " for sign in text) + " "


def bounded(text: str) -> str:
    """The words with one space around each of them."""
    return " " + " ".join(words(text).split()) + " "


class Finder:
    def __init__(self, rows, parts, minor: str = ""):
        """parts(row): its name, the other words for it, and the rest that is said of it. minor: the small words, that by themselves say nothing."""
        self.rows, self.minor = list(rows), {letters(word) for word in minor.split() for letters in (plain, small)}
        said = [[str(one or "") for one in parts(row)] for row in self.rows]
        self.read = {letters: [(bounded(letters(name)), bounded(letters(also)), " ".join(map(letters, (name, also, more)))) for name, also, more in said] for letters in (plain, small)}

    def pick(self, query: str, named: bool = False, loose: bool = True) -> list:
        """The rows with every word of it, the best first. named: where some have it in their names, not those of whose help it is a piece. loose:
        when there are none, other endings do too, and the small words go."""
        if not query.strip():
            return list(self.rows)
        found = self.found(query, loose)
        if loose and max(found.values(), default=0) < 2 and (rest := [word for word in query.split() if bounded(plain(word)).strip() not in self.minor]) and len(rest) < len(query.split()):
            better = self.found(" ".join(rest))  # nothing is called so, but without its small words something may be: "do not ask"
            found = better if max(better.values(), default=0) > max(found.values(), default=0) else found
        least = 2 if named and max(found.values(), default=0) > 1 else 1
        return [self.rows[number] for number in sorted(found, key=lambda number: (-found[number], number)) if found[number] >= least]

    def found(self, query: str, loose: bool = True) -> dict:
        found = self.rated(query, plain)
        if small(query) != plain(query):  # typed with its marks, a word is that word before one that differs in them
            found.update({number: good + 6 for number, good in self.rated(query, small).items()})
        return found or (self.rated(query, plain, endings=True) if loose else {})

    def rated(self, query: str, letters, endings: bool = False) -> dict:
        """{number of the row: how well it answers}. endings: the same words with others ("обновлений" for "обновления")."""
        asked = letters(query).split()
        if endings:
            asked = [word[:max(4, len(word) - 2)] if len(word) > 4 else word for word in asked]
        phrase, out = " " + " ".join(asked), {}
        for number, one in enumerate(self.read[letters]):
            good = 6 if len(asked) > 1 and (phrase in one[0] or phrase in one[1]) else min(fits(one, word) for word in asked)
            if good:
                out[number] = good
        return out


def fits(one, word: str) -> int:
    """As a word of the name, as another word for the thing, as the beginning of either, and last as a piece of anything said of it."""
    name, also, everything = one
    if f" {word} " in name:
        return 5
    if f" {word} " in also:
        return 4
    if " " + word in name:
        return 3
    if " " + word in also:
        return 2
    return int(word in everything)
