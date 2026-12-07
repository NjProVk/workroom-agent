"""Foreign scripts in a model's answer (Settings -> Experimental).

A local model writing Ukrainian or English now and then drops in a Chinese word, a Cyrillic one
or a fullwidth comma. Which scripts are the reader's own is taken from what they wrote in the chat
(a Chinese reader's own script is Han), never from the interface's language. A slip is a run of
another script that stands in running text and appeared nowhere in the conversation: a quote, a
translation after a colon, a code block and a line of its own are left alone.

Also here: letters of another alphabet that look like the ones around them, in a file name or a
command, where "соnfig.py" with a Cyrillic "о" names a different file."""
from __future__ import annotations

import bisect
from collections import Counter
from functools import lru_cache
import re
import unicodedata

LATIN, WIDE = "latin", "wide"
# first code point, last one, script. "wide" is the punctuation of Chinese and Japanese text.
BLOCKS = sorted([
    (0x00C0, 0x024F, LATIN), (0x1E00, 0x1EFF, LATIN),
    (0x0370, 0x03FF, "greek"), (0x1F00, 0x1FFF, "greek"),
    (0x0400, 0x052F, "cyrillic"), (0x1C80, 0x1C8F, "cyrillic"), (0x2DE0, 0x2DFF, "cyrillic"), (0xA640, 0xA69F, "cyrillic"),
    (0x0530, 0x058F, "armenian"), (0x0590, 0x05FF, "hebrew"),
    (0x0600, 0x06FF, "arabic"), (0x0750, 0x077F, "arabic"), (0x08A0, 0x08FF, "arabic"), (0xFB50, 0xFDFF, "arabic"),
    (0xFE70, 0xFEFF, "arabic"),
    (0x0900, 0x097F, "devanagari"), (0x0980, 0x09FF, "bengali"), (0x0A00, 0x0DFF, "indic"),
    (0x0E00, 0x0E7F, "thai"), (0x0E80, 0x109F, "asian"), (0x10A0, 0x10FF, "georgian"), (0x1100, 0x11FF, "hangul"),
    (0x1200, 0x139F, "ethiopic"), (0x1780, 0x17FF, "asian"),
    (0x2E80, 0x2FDF, "han"), (0x3000, 0x3004, WIDE), (0x3005, 0x3007, "han"), (0x3008, 0x303F, WIDE),
    (0x3040, 0x30FF, "kana"), (0x3100, 0x312F, "han"), (0x3130, 0x318F, "hangul"), (0x31F0, 0x31FF, "kana"),
    (0x3400, 0x4DBF, "han"), (0x4E00, 0x9FFF, "han"), (0xAC00, 0xD7AF, "hangul"), (0xF900, 0xFAFF, "han"),
    (0xFF01, 0xFF65, WIDE), (0xFF66, 0xFF9F, "kana"), (0xFFE0, 0xFFE6, WIDE), (0x20000, 0x2FA1F, "han"),
])
STARTS = [row[0] for row in BLOCKS]
# The scripts a user may name as their own in the settings; each is shown by a sample of itself.
CHOICES = ("cyrillic", "han", "kana", "hangul", "arabic", "hebrew", "devanagari", "bengali", "thai", "armenian", "georgian")
# Never a slip: Latin is in every chat (code, names, terms), Greek letters are the signs of formulas.
EVERYONES = frozenset({LATIN, "greek"})
# Scripts whose texts use the wide punctuation.
WIDE_USERS = frozenset({"han", "kana", "hangul"})


@lru_cache(maxsize=8192)
def script_of(char):
    """The script a letter belongs to, "wide" for a fullwidth sign, "" for anything else."""
    code = ord(char)
    if code < 0x80:
        return LATIN if char.isalpha() else ""
    index = bisect.bisect_right(STARTS, code) - 1
    if index < 0 or code > BLOCKS[index][1]:
        return ""
    name = BLOCKS[index][2]
    return name if name == WIDE or unicodedata.category(char)[0] in "LM" else ""


def foreign(name, own):
    if not name or name in own:
        return False
    return not (own & WIDE_USERS) if name == WIDE else True


def own_scripts(texts, always=()):
    """The reader's own scripts: Latin, the ones named in the settings, and each script that makes up
    a real share of what they wrote. A word of another script pasted into a message is not a share."""
    counts = Counter()
    for text in texts:
        for char in str(text or "")[-20000:]:
            if ord(char) >= 0x80:
                name = script_of(char)
                if name and name not in (LATIN, WIDE):
                    counts[name] += 1
    total = sum(counts.values())
    own = set(EVERYONES) | {name for name in always if name in CHOICES}
    own |= {name for name, count in counts.items() if count >= 3 and count * 5 >= total}
    # Japanese is written in both: its reader reads the characters too.
    return own | ({"han"} if "kana" in own else set())


# Fullwidth signs and their plain ones; the rest of the FF01-FF5E block is folded by NFKC.
WIDE_SIGNS = {"　": " ", "、": ",", "。": ".", "「": '"', "」": '"', "『": '"', "』": '"', "《": "«", "》": "»",
              "〈": "<", "〉": ">", "【": "[", "】": "]", "〔": "(", "〕": ")", "〜": "~", "〝": '"', "〞": '"'}
# What stands before a foreign run that is meant: a quote, a bracket, a colon, a dash, a cell's edge.
OPENERS = frozenset("«\"'“„‘‹([{<:=—–-/|`→「『《〈（【：")
ENDERS = frozenset(".!?…;)]»\"'”")
EMPHASIS = frozenset("*_~")


class Watch:
    """One answer as it streams. feed() gives back what may be shown, with the wide signs made plain,
    and stops at a run of a foreign script that stands in running text and was seen nowhere in the
    conversation. cutting(run) decides: True cuts the answer there, False lets the run through."""

    LIMIT = 24  # a run is judged at this length at the latest: the stream is not held for a passage

    def __init__(self, own, seen=None, cutting=None, repair=True):
        self.own = set(own) | EVERYONES
        self.seen = seen or (lambda run: False)
        self.cutting = cutting or (lambda run: True)
        self.repair = repair
        self.text = ""  # everything let through
        self.run = ""  # a foreign run held back until it ends
        self.ticks, self.fence, self.inline, self.owed = 0, False, False, False

    # What was let through --------------------------------------------------------------------
    def show(self, text):
        self.text += text
        return text

    def marks(self, char):
        """Follows ``` blocks and `inline code`, where nothing is judged or changed."""
        if char == "`":
            self.ticks += 1
            return
        if self.ticks >= 3:
            self.fence, self.inline = not self.fence, False
        elif self.ticks and not self.fence:
            self.inline = not self.inline
        self.ticks = 0
        if char == "\n":
            self.inline = False

    def embedded(self):
        """Whether the held run stands in running text: right after a word or a comma of the answer,
        or at the start of a sentence in a line that is already in the reader's own script."""
        line = self.text.rsplit("\n", 1)[-1]
        before = line.rstrip(" \t")
        while before and before[-1] in EMPHASIS:
            before = before[:-1].rstrip(" \t")
        if not before or before[-1] in OPENERS:
            return False  # a line or a list item of its own, a quote, a translation after a colon
        last = before[-1]
        if foreign(script_of(last), self.own):
            return False  # goes on a passage that was let through
        if last.isalnum() or last in ",،":
            return True
        if last in ENDERS:
            return sum(1 for char in line if char.isalpha() and not foreign(script_of(char), self.own)) >= 8
        return False

    def close(self):
        """The held run ended: (what to show of it, the run if the answer is cut before it)."""
        run, self.run = self.run, ""
        if self.embedded() and not self.seen(run) and self.cutting(run):
            return "", run
        return self.show(run), None

    def plain(self, char):
        """A wide sign as its plain one, with the space a Latin or Cyrillic text puts after it."""
        sign = WIDE_SIGNS.get(char) or unicodedata.normalize("NFKC", char)
        if not sign.isascii() and sign not in "«»":
            return char
        if sign in ",.:;!?":
            self.owed = True
        elif sign == "(" and self.text[-1:].isalnum():
            sign = " ("
        return sign

    def feed(self, piece):
        """A piece of the answer: (what to show of it, a slip the answer is cut before or None)."""
        shown = []
        for char in str(piece or ""):
            self.marks(char)
            name = script_of(char) if ord(char) >= 0x80 else ""
            code = self.fence or self.inline
            if name and name != WIDE and not code and foreign(name, self.own):
                self.run += char
                self.owed = False
                if len(self.run) >= self.LIMIT:
                    text, slip = self.close()
                    shown.append(text)
                    if slip:
                        return "".join(shown), slip
                continue
            if self.run:
                text, slip = self.close()
                shown.append(text)
                if slip:
                    return "".join(shown), slip
            owed, self.owed = self.owed, False
            # Inside a passage of that script the signs stay as they are.
            if (name == WIDE and self.repair and not code and foreign(WIDE, self.own)
                    and not foreign(script_of(self.text[-1:] or " "), self.own)):
                char = self.plain(char)
            elif owed and char.isalnum():
                char = " " + char
            shown.append(self.show(char))
        return "".join(shown), None

    def end(self):
        """The answer ended (or went on to a tool call): the run still held."""
        return self.close() if self.run else ("", None)


# Look-alike letters ----------------------------------------------------------------------------
# Cyrillic letters and the Latin ones they cannot be told from in most fonts.
LOOKALIKE = {"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "һ": "h",
             "ԁ": "d", "ԛ": "q", "ԝ": "w", "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P",
             "С": "C", "Т": "T", "Х": "X", "У": "Y", "І": "I", "Ј": "J", "Ѕ": "S"}
REVERSE = {latin: cyrillic for cyrillic, latin in LOOKALIKE.items() if cyrillic not in "ԁԛԝһјѕЈЅ"}
WORD = re.compile(r"[^\W\d_]+")


def mixed_words(text, both=True):
    """Words of two alphabets where the fewer letters all look like letters of the other one:
    [(the word, the same word in one alphabet, the letters that were of the other one)].
    both=False looks only for Cyrillic letters among Latin ones: in a command a word such as
    "APIшка" is somebody's own, and a wrong guess there would only be in the way."""
    found = []
    for match in WORD.finditer(str(text or "")):
        word = match.group()
        if word.isascii():
            continue
        kinds = [script_of(char) for char in word]
        latin, cyrillic = kinds.count(LATIN), kinds.count("cyrillic")
        if not latin or not cyrillic or latin + cyrillic != len(word):
            continue
        # Names of files and commands are Latin far more often, so a tie is read as Latin.
        if cyrillic > latin and not both:
            continue
        table, odd = (LOOKALIKE, "cyrillic") if cyrillic <= latin else (REVERSE, LATIN)
        letters = [char for char, kind in zip(word, kinds) if kind == odd]
        if all(char in table for char in letters):
            found.append((word, "".join(table.get(char, char) if kind == odd else char for char, kind in zip(word, kinds)),
                          "".join(dict.fromkeys(letters))))
    return found


def straighten(text, both=True):
    """The text with every such word in one alphabet."""
    for word, fixed, _letters in mixed_words(text, both):
        text = text.replace(word, fixed)
    return text
