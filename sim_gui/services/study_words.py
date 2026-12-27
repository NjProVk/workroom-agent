"""Answers in words in the learning mode: when two of them are one and the same, when one is a letter away, and whether a
text gives the answer away before the learner has tried."""
from __future__ import annotations

import re
import unicodedata

# What a short form stands for. "'d" is both "had" and "would": forms() below.
SHORT = {"won't": "will not", "can't": "can not", "cannot": "can not", "shan't": "shall not", "n't": " not", "'ve": " have", "'re": " are", "'ll": " will", "'m": " am"}
OPENED = re.compile("|".join(map(re.escape, SHORT)))
EMPTY = {"", "-", "–", "—", "∅", "ø", "no article", "zero article", "без артикля", "nothing", "none"}
QUOTES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'", "ʼ": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"'})
SPACELESS = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]")  # written without spaces between words


def plain(text) -> str:
    """As it is compared: no case, no marks around it, short forms opened, "-" for nothing at all."""
    t = unicodedata.normalize("NFKC", str(text or "")).translate(QUOTES).casefold().replace("ё", "е")
    t = re.sub(r"\s+", " ", t).strip().strip(" .!?,;:\"()[]…।。！？、").strip()
    t = t[1:-1] if len(t) > 2 and t[0] == t[-1] == "'" else t
    for short, whole in SHORT.items():
        t = t.replace(short, whole)
    t = re.sub(r"\s+", " ", t).strip()
    return "-" if t in EMPTY else t


def forms(text) -> set[str]:
    """One answer as the few texts it can be. How its parts are kept apart is no part of it: "2, 3, 1", "2 3 1" and "231" are
    one, and so are "Hi! I'm Anna." and "Hi I'm Anna"; a decimal comma and the signs of a formula or a program stay."""
    t = str(text or "").translate(QUOTES)
    told = {plain(t.replace("'d", " had")), plain(t.replace("'d", " would"))} if "'d" in t.lower() else {plain(t)}
    for one in list(told):
        parts = re.sub(r"[;、،؛]|,(?!\d)|(?<!\d),|[.!?:。！？](?=\s|$)", " ", one).split()
        if len(parts) == 1 and one.count(",") > 1 and re.fullmatch(r"\d(?:,\d)+", one):
            parts = one.split(",")
        told.add(" ".join(parts) or one)
        if len(parts) > 2 and all(len(part) == 1 and part.isalnum() for part in parts):
            told.add("".join(parts))
    return told


def bare(text) -> str:
    """Without the marks over and under letters: é is e."""
    return "".join(letter for letter in unicodedata.normalize("NFD", text) if not unicodedata.combining(letter))


def apart(one: str, other: str) -> int:
    """How many letters to change, add, drop or swap; 3 stands for three and more."""
    if abs(len(one) - len(other)) > 2:
        return 3
    rows = [list(range(len(other) + 1))]
    for i, a in enumerate(one, 1):
        row = [i]
        for j, b in enumerate(other, 1):
            row.append(min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + (a != b)))
            if i > 1 and j > 1 and a == other[j - 2] and one[i - 2] == b:
                row[j] = min(row[j], rows[-2][j - 2] + 1)
        rows.append(row)
    return min(3, rows[-1][-1])


VOWELS = set("aeiouyаеиоуыэюяіїє")


def vowel_changed(one: str, other: str) -> bool:
    if len(one) != len(other):
        return False
    changed = [(a, b) for a, b in zip(one, other) if a != b]
    return len(changed) == 1 and set(changed[0]) <= VOWELS


def known(answer, also=()) -> set[str]:
    return set().union(*map(forms, [answer, *(also or [])]))


def as_code(text) -> str:
    """A piece of a program: every sign counts and so does the case; spaces and the kind of quotes do not."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", str(text or "")).translate(QUOTES).replace("'", '"'))


NUMBER = re.compile(r"(?<![\w.,])[-−+]?\d+(?:[.,]\d+)?(?!\w|[.,]\d)")


def same_number(text, answers) -> bool:
    """Whether a few words around a number say one of the answers that is a number: "it prints 8", "8 hryvnias"."""
    said = [one.replace(",", ".").replace("−", "-").lstrip("+") for one in NUMBER.findall(str(text or ""))]
    return len(said) == 1 and said[0] in {str(one).strip().replace(",", ".").replace("−", "-") for one in answers if NUMBER.fullmatch(str(one).strip())}


def compare(typed, answer, also=(), traps=(), exact=False) -> str:
    """"right", "almost" (a letter off, or a mark over one: worth another look, no mistake yet) or "wrong". exact: it is a
    piece of a program, where Print is not print."""
    if same_number(typed, [answer, *(also or [])]):
        return "right"
    if exact:
        if as_code(typed) in {as_code(one) for one in [answer, *(also or [])]}:
            return "right"
        return "almost" if forms(typed) & known(answer, also) else "wrong"
    right, given = known(answer, also), forms(typed)
    if given & right:
        return "right"
    if given & set().union(set(), *map(forms, traps)):
        return "wrong"
    for one in given:
        for other in right:
            if bare(one) == bare(other) and one != other:
                return "almost"
            # Another ending (arrive, arrived) or another vowel (began, begun) is another form of the word: a mistake.
            if len(other) >= 5 and apart(one, other) == 1 and one[-1:] == other[-1:] and not vowel_changed(one, other):
                return "almost"
    return "wrong"


def blind(answer, also, best, more, exact=False) -> tuple[bool, list[str]]:
    """(does the one who solved it without the key say the same, first of all or among what they would take as well, which
    other answers they hold right). exact: it is a piece of a program, compared as the learner's own answer will be."""
    form, others = as_code if exact else plain, []
    right = {as_code(one) for one in [answer, *(also or [])]} if exact else known(answer, also)
    same = lambda word: bool(({as_code(word)} if exact else forms(word)) & right) or same_number(word, [answer, *(also or [])])  # noqa: E731
    for word in [best, *(more or [])]:
        if word and not same(word) and form(word) not in map(form, others):
            others.append(str(word).strip())
    return any(same(word) for word in [best, *(more or [])]), others


def spelled(text) -> list[tuple[str, int, int]]:
    """The letters of a text as they are compared, each with the place in the text that it stands for: from and up to."""
    out, whole, last = [], [], 0
    for at, one in enumerate(unicodedata.normalize("NFC", str(text or ""))):
        for letter in unicodedata.normalize("NFKC", one).translate(QUOTES).casefold().replace("ё", "е"):
            if not letter.isspace() or not out or out[-1][0] != " ":
                out.append((" " if letter.isspace() else letter, at, at + 1))
    for short in OPENED.finditer("".join(letter for letter, *_place in out)):
        whole += out[last:short.start()]
        spread = [(letter, out[short.start()][1], out[short.end() - 1][2]) for letter in SHORT[short[0]]]
        whole += spread[1:] if whole and whole[-1][0] == spread[0][0] == " " else spread
        last = short.end()
    return whole + out[last:]


def places(answers, text) -> list[tuple[int, int]]:
    """Where a text names one of the answers, as a word of its own and whatever marks stand inside it."""
    letters, found = spelled(text), []
    line = "".join(letter for letter, *_place in letters)
    for answer in answers:
        word = plain(answer)
        if word == "-" or len(word) < 2:
            continue
        if SPACELESS.search(word):
            look = r"[\W_]*".join(map(re.escape, word.split()))
        else:  # an apostrophe between letters belongs to the word, around it it is a quotation mark
            look = r"(?<!\w)(?<!\w')(?<!\d[.,])" + r"[\W_]+".join(map(re.escape, word.split())) + r"(?!\w|'\w|[.,]\d)"
        for one in re.finditer(look, line):
            if unicodedata.category(line[one.end():one.end() + 1] or " ")[0] != "M":  # a vowel sign goes on with the word
                found.append((letters[one.start()][1], letters[one.end() - 1][2]))
    return found


def leaks(answers, text) -> bool:
    """Does the text name one of the answers?"""
    return bool(places(answers, text))


def cut(text, spots) -> str:
    """The text with a gap in each of these places."""
    text, out, last = unicodedata.normalize("NFC", str(text or "")), [], 0
    for start, end in sorted(spots):
        if start >= last:
            out += [text[last:start], "___"]
        last = max(last, end)
    return "".join([*out, text[last:]])


def plain_line(text) -> str:
    return "".join(letter for letter, *_place in spelled(text))
