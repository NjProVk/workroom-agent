"""Finds the content of closed files in a text, whatever way it got there.

Texts are compared squeezed: letters and digits only, in one case, so line numbers, indents, quotes,
the "file:12:" of grep and the escapes of JSON do not hide a copy. A run of RUN such characters that
stands in a closed file is a copy (the approach of plagiarism search: prints of short pieces, not the
whole). Short values (KEY=value, the strings of JSON, YAML and TOML) are looked for whole. The same
is done with what a text holds in base64, hex, percent signs or character codes, and with a closed
file written backwards or in rot13.

What also stands in the project's open files (a licence, imports) does not count. Which pieces those
are is settled when a file is closed: a copy an agent makes later opens nothing.

Nothing of a closed file is written to disk here: the prints live in memory only.
"""
from __future__ import annotations

import base64
import bisect
import bz2
import collections
import gzip
import hashlib
import io
import json
import lzma
import math
from pathlib import Path
import re
import subprocess
import threading
import unicodedata
from urllib.parse import unquote_to_bytes
import zlib

PIECE = 20          # squeezed characters of one print
RUN = 32            # squeezed characters in a row that make a copy: about 40 as written
# Lines of a closed file met on their own (in another order, with a linter's words between them): this
# long, this many different ones, within this many characters of the text, of this length together.
# Measured on 900 files of other people's Python and JavaScript against 100 closed ones: 2 cut in error;
# without the window and with the lines of STOCK it was 1 in 15.
LINE, LINES, NEAR, TOGETHER = 12, 3, 400, 40
# Lines that stand in anybody's code (squeezed), which say nothing about whose it is.
STOCK = re.compile(r"(?:import|from\w+import|require|include|using|package|exportdefault|ifnamemain|parserargparse|headerscontenttype)|"
                   r"(?:return\w{0,12}|raise\w{0,24}|throw\w{0,24}|except\w*|catch\w{0,12}|try|else|finally|pass|break|continue|"
                   r"(?:async)?def(?:init|close|run|main|get|set|str|repr)self\w{0,20}|ifisinstance\w{1,16}|contenttypeapplicationjson\w{0,12})?$")
SHORT = 8           # the shortest value looked for on its own
MOVED_LIMIT = 500_000  # characters of one text looked through for a cipher that moves letters
NEXT = 80           # characters around a cut where the shorter values of the same file count too
ENTRIES = 300_000   # prints held in memory before a larger share of them is left out
FILE_LIMIT, TOTAL_LIMIT = 16 * 1024 * 1024, 64 * 1024 * 1024
OPEN_FILE, OPEN_TOTAL = 1024 * 1024, 48 * 1024 * 1024
PAST_LIMIT = 8 * 1024 * 1024
DROP = {code: None for code in range(128) if not chr(code).isalnum()}
LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz")
CAPITALS = {code: None for code in range(128) if not chr(code).isupper()}
WORDLESS = re.compile(r"[\W_]+")
# One character written with several: \n, \u0041, \x41, \101, &#65;, &lt;, and the colours of a console.
ESCAPE = re.compile(r"\\+(?:u\{?([0-9a-fA-F]{4,6})\}?|x([0-9a-fA-F]{2})|([0-3][0-7]{2})|[nrt])|"
                    r"&(?:amp;)?(?:#(\d{1,7});?|#[xX]([0-9a-fA-F]{1,6});?|(?:amp|lt|gt|quot|apos|nbsp);)|\x1b\[[0-9;?]*[A-Za-z]")
# Letters with a shape of their own (full-width, mathematical, circled), and those of another alphabet
# that look like Latin ones: read as the plain letter, on both sides.
SHAPED = re.compile("[\u00aa\u00b2\u00b3\u00b9\u00ba\u2070-\u209c\u2100-\u214f\u2460-\u24ff\ufb00-\ufb06\uff00-\uffef\U0001d400-\U0001d7ff]")
ALIKE = (("\u0430", "a"), ("\u0435", "e"), ("\u043e", "o"), ("\u0440", "p"), ("\u0441", "c"), ("\u0445", "x"), ("\u0443", "y"),
         ("\u0456", "i"), ("\u0458", "j"), ("\u0455", "s"), ("\u0501", "d"), ("\u03bf", "o"), ("\u03bd", "v"), ("\u03b1", "a"), ("\u0131", "i"))
ROT13 = str.maketrans("abcdefghijklmnopqrstuvwxyz", "nopqrstuvwxyzabcdefghijklm")
# What stands before each line of a numbered listing, a grep or a dump of characters.
NUMBERED = re.compile(r"[ \t]*(?:[^\s:]{1,260}[:-])?\d{1,7}(?:[ \t]*[:|→)\t-]|[ \t])")
SETTINGS = {".env", ".json", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".properties", ".tfvars", ".xml", ".npmrc",
            ".pypirc", ".netrc", ".config", ".envrc", ".txt", ".csv", ".tsv", ".key", ".pem", ".plist", ".reg", ".credentials", ""}
PAIR = re.compile(r"""^\s*(?:export\s+|set\s+|setx?\s+|-\s+)?["']?([\w .\-\[\]/]{1,80}?)["']?\s*[:=]\s*(\S.*?)\s*,?\s*$""")
QUOTED = re.compile(r'"((?:[^"\\\n]|\\.){8,400})"|\'((?:[^\'\\\n]|\\.){8,400})\'')
PLAIN_VALUES = {"true", "false", "yes", "no", "on", "off", "null", "none", "development", "production", "staging", "test", "testing",
                "debug", "info", "warning", "error", "localhost", "127.0.0.1", "0.0.0.0", "utf-8", "undefined", "default", "disabled",
                "enabled", "password", "username", "postgres", "changeme", "http://localhost", "https://localhost"}
SECRET_NAME = re.compile(r"(?i)pass|pwd|pin\b|secret|token|key|credential|auth|code|private|login|user")
BASE64 = re.compile(r"[A-Za-z0-9+/_-]{24,}(?:(?:\\r|\r)?(?:\\n|\n)[A-Za-z0-9+/_-]{4,})*={0,2}")
# The same text cut into short lines: some lines in a row that are one word each, numbered or not.
WRAPPED = re.compile(r"(?:(?:^|(?<=\n))[ \t]*(?:\d{1,7}[:|\t ][ \t]*)?\S{6,120}[ \t]*\r?(?:\n|$)){3,}")
WORD = re.compile(r"(?m)^[ \t]*(?:\d{1,7}[:|\t ][ \t]*)?(\S{4,120})[ \t]*\r?$")
BASE85 = re.compile(r"[!-~]{24,}")
HEX = re.compile(r"(?i)(?:(?:\\x|0x|%|\\u00)?[0-9a-f]{2}[\s:,;|-]{0,3}){16,}")
DUMP = re.compile(r"(?im)^[ \t]*(?:0x)?[0-9a-f]{4,16}[:h]?[ \t]+((?:[0-9a-f]{2,8}[ \t-]{1,3}){2,32})(?:[ \t|].*)?$")
CODES = re.compile(r"(?:\b(?:\d{2,3}|0x[0-9a-fA-F]{2})\b[\s,;|+]{1,3}){12,}\d{0,3}")
OCTAL = re.compile(r"(?:\\+[0-3][0-7]{2}){6,}")
BINARY = re.compile(r"(?:\b(?:0b)?[01]{7,8}[\s,;|]{0,3}){8,}|[01]{64,}")
PERCENT = re.compile(r"(?:%[0-9a-fA-F]{2}[\w.~+-]{0,80}){3,}")


B85 = {char: number for number, char in enumerate("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~")}
BASE64_ONLY, BASE32_ONLY = re.compile(r"[A-Za-z0-9+/_-]+"), re.compile(r"[A-Z2-7]+")


def unescaped(match) -> str:
    code = match.group(1) or match.group(2) or match.group(5)
    if code or match.group(3) or match.group(4):
        number = int(code, 16) if code else int(match.group(3), 8) if match.group(3) else int(match.group(4))
        return chr(number) if number < 0x110000 else " "
    return " "


def squeeze(text: str) -> str:
    if "\\" in text or "&" in text or "\x1b" in text:
        text = ESCAPE.sub(unescaped, text)
    if text.isascii():
        return text.translate(DROP).casefold()
    if SHAPED.search(text):
        text = SHAPED.sub(lambda match: unicodedata.normalize("NFKC", match.group()), text)
    text = WORDLESS.sub("", text).casefold()
    for letter, latin in ALIKE:
        text = text.replace(letter, latin)
    return text


def decoded(raw: bytes) -> str:
    """Bytes as text: UTF-16 by its mark or its zeros, else UTF-8, else the bytes one by one."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    if raw.count(0, 0, 4000) > len(raw[:4000]) // 3:
        return raw.replace(b"\0", b"").decode("utf-8", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1251")
        except UnicodeDecodeError:
            return raw.decode("latin-1")


def binary(raw: bytes) -> bool:
    return b"\0" in raw[:4000] and raw[:2] not in (b"\xff\xfe", b"\xfe\xff") and raw.count(0, 0, 4000) <= len(raw[:4000]) // 3


def document_text(path: Path, raw: bytes) -> str:
    """The words of a document a reading tool would take out of it; "" for what has none."""
    kind = path.suffix.lower()
    try:
        if kind == ".pdf":
            from pypdf import PdfReader
            return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(raw)).pages[:300])
        if kind in {".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"}:
            import zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                parts = [archive.read(name) for name in archive.namelist() if name.endswith(".xml")][:200]
            return "\n".join(re.sub(r"<[^>]+>", " ", re.sub(r"</w:p>|</a:p>|</si>", "\n", part.decode("utf-8", "replace"))) for part in parts)
    except Exception:
        return ""
    return ""


# Values of settings files --------------------------------------------------------------------
def telling(value: str, name="") -> bool:
    """A value worth looking for by itself: not a word any file may hold."""
    low = value.strip().casefold()
    if len(value) < SHORT or low in PLAIN_VALUES or value.startswith(("${", "$(", "{{")):
        return False
    if SECRET_NAME.search(name):
        return True
    if value.isdigit():
        return len(set(value)) > 3
    kinds = sum(bool(re.search(kind, value)) for kind in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9\s]"))
    return kinds >= 2 and not re.fullmatch(r"[A-Za-z][a-z]+[.,:;!]?", value) or len(value) >= 16


def values(text: str, settings: bool) -> list[str]:
    """What is looked for whole: settings' values, their lines, quoted strings, known kinds of keys."""
    from sim_gui.engine.secret_mask import FORMATS, NAMED, likely
    found = []
    for pattern, group in [*FORMATS, *NAMED]:
        found += [match.group(group) for match in pattern.finditer(text) if len(match.group(group)) >= SHORT
                  and ((pattern, group) in FORMATS or likely(match.group(group)))]
    if settings:
        for line in text.splitlines()[:50_000]:
            pair = PAIR.match(line[:4000])
            if pair is None:
                if len(line) < 400 and telling(line.strip().strip("-\"' ,")):
                    found.append(line.strip().strip("-\"' ,"))
                continue
            name, value = pair.groups()
            value = value.strip()
            if value[:1] in "\"'" and value[:1] in value[1:]:
                value = value[1:value.index(value[0], 1)]
            else:
                value = re.split(r"\s+#", value)[0].strip()
            if value in "{[|>" or value in ("{}", "[]", ""):
                continue
            if telling(value, name):
                found.append(value)
            # A value too short to look for by itself is looked for together with its name.
            elif value.casefold() not in PLAIN_VALUES and (SECRET_NAME.search(name) or not re.fullmatch(r"[\d.]{1,6}", value)):
                found.append(line.strip().rstrip(","))
        for match in QUOTED.finditer(text[:4_000_000]):
            value = match.group(1) or match.group(2)
            if telling(value):
                found.append(value)
    words = {squeeze(word) for word in PLAIN_VALUES}  # also when a quote or a colon came along
    return list(dict.fromkeys(value for value in found if len(value) >= SHORT - 1 and squeeze(value) not in words))


def short_values(text: str) -> list[str]:
    """Values too short to be told anywhere (a port, a user's name): they count right beside others of
    their file, as in "connecting to user:password@host:port"."""
    found = []
    for line in text.splitlines()[:5000]:
        pair = PAIR.match(line[:400])
        value = re.split(r"\s+#", pair.group(2))[0].strip().strip("\"'") if pair else ""
        if 3 <= len(value) < SHORT and value.casefold() not in PLAIN_VALUES and not re.search(r"\s", value):
            found.append(value)
    return list(dict.fromkeys(found))[:300]


def forms(value: str) -> set[str]:
    """A value as it may be met, squeezed: as it is, backwards, in rot13, in hex, and inside a longer
    text in base64, where it starts at any of three places."""
    plain, raw = squeeze(value), value.encode("utf-8", "surrogatepass")
    out = {plain, plain[::-1], plain.translate(ROT13), raw.hex()}
    for shift in range(3):
        text = base64.b64encode(b"\0" * shift + raw).decode()
        # Only the characters this value alone decides: the ones at its ends depend on its neighbours.
        out.add(squeeze(text[-(-shift * 8 // 6):(shift + len(raw)) * 8 // 6]))
    return {form for form in out if len(form) >= SHORT}


def steps(text: str, letters=False) -> str:
    """How each character differs from the one before it: the same for a text whose every character was
    moved by one number, whatever the number. letters: the place in the alphabet, which goes round."""
    codes = [ord(char) for char in text]
    if letters:
        return "".join([chr(0x100 + (after - before) % 26) for before, after in zip(codes, codes[1:])])
    return "".join([chr(0x8000 + max(-0x3000, min(0x3000, after - before))) for before, after in zip(codes, codes[1:])])


def only_letters(text: str) -> str:
    return re.sub(r"[^a-z]+", "", text.lower())


# The prints ----------------------------------------------------------------------------------
class Prints:
    """The prints of the closed files' content. A file that changed keeps its earlier prints too: the
    chat may hold what it said before."""

    def __init__(self):
        self.version = 0
        self.names = []             # what each print belongs to: a path, or any mark of the caller's
        self.texts = []             # each source's squeezed text
        self.stock = {}             # which of them -> the places in it of lines anybody's code has
        self.pieces = {}            # piece -> source << 32 | place
        self.step = 1               # only every step-th piece of a closed text is held
        self.values = {}            # a value as written -> source
        self.odd = []               # values with too few letters and digits to be looked for squeezed
        self.heads = {}             # the first SHORT characters of a squeezed value -> [(squeezed, source)]
        self.lines = {}             # the first SHORT characters of a squeezed line -> [(squeezed, source)]
        self.whole = {}             # digest of a whole file -> source, for pictures and other binaries
        self.known_lines = {}       # each of those lines -> source
        self.first = {}             # such steps -> the character they start from
        self.moved = {}             # the first steps of a value or a line -> [(all its steps, source)]
        self.round = {}             # the same of its letters alone, round the alphabet
        self.small = {}             # name -> the short values of a settings file
        self.beside = {}            # name -> its short and usual lines: they count only beside the others
        self.common = set()         # pieces that also stand in open files
        self.done = {}              # (name, digest) -> True: what is in already
        self.left_out = []          # files too large to hold
        self.size = 0

    def __bool__(self):
        return bool(self.texts or self.whole)

    # Building -------------------------------------------------------------------------------
    def add(self, name, raw: bytes, path=None, past=False, known=()) -> bool:
        """The content of a closed file; False when it is in already. past: an earlier version of it, of
        which only a settings file is looked through for values (reading each version of much code for
        them takes long, and the runs of its text are found anyway)."""
        digest = hashlib.blake2b(raw, digest_size=16).digest()
        if (name, digest) in self.done:
            return False
        self.done[(name, digest)] = True
        if not raw.strip():
            return False
        source = len(self.names)
        self.names.append(name)
        path = Path(path or str(name))
        self.whole.setdefault(digest, source)
        if len(raw) > FILE_LIMIT or self.size > TOTAL_LIMIT:
            self.left_out.append(name)
            raw = raw[:FILE_LIMIT] if self.size <= TOTAL_LIMIT else b""
        text = document_text(path, raw) if binary(raw) or path.suffix.lower() == ".pdf" else decoded(raw)
        if known:
            text = "\n".join(line for line in text.splitlines() if line.strip() not in known)
        self.size += len(text)
        variants = [text]
        if len(text) <= 200_000:
            plain = squeeze(text)
            variants += [plain[::-1], "".join(squeeze(line)[::-1] for line in text.splitlines()), plain.translate(ROT13)]
        for number, variant in enumerate(variants):
            squeezed = squeeze(variant) if number == 0 else variant
            if len(squeezed) >= PIECE:
                if number == 0:
                    self.stock[len(self.texts)] = stock_places(text)
                self.texts.append((squeezed, source))
        for line, raw_line in {squeeze(line): line.strip() for line in text.splitlines()}.items() if not past and len(text) <= 1_000_000 else ():
            if LINE > len(line) or len(set(line)) <= 4 or STOCK.match(line):
                if len(line) >= 5:
                    self.beside.setdefault(name, []).append(line)
            elif line not in self.known_lines:
                self.known_lines[line] = source
                self.move(raw_line, source)
                self.lines.setdefault(line[:SHORT], []).append((line, source))
        suffix = path.suffix.lower() if not path.name.startswith(".env") else ".env"
        settings = suffix in SETTINGS or path.name.startswith(".")
        if settings:
            self.small[name] = list(dict.fromkeys([*self.small.get(name, ()), *short_values(text)]))
        for value in values(text, settings) if settings or not past and len(text) <= 400_000 else ():
            if len(self.values) > 50_000:
                break
            if value in self.values:
                continue
            self.values[value] = source
            self.move(value, source)
            if len(squeeze(value)) < SHORT:
                self.odd.append(value)
            for one in forms(value):
                rows = self.heads.setdefault(one[:SHORT], [])
                if (one, source) not in rows:
                    rows.append((one, source))
        self.version += 1
        return True

    def move(self, value, source):
        """A value or a squeezed line, to be found with every character moved by the same number."""
        letters = only_letters(value)
        for steps_of, heads, least, first in ((steps(value), self.moved, SHORT, value[:1]), (steps(letters, True), self.round, 12, letters[:1])):
            if len(steps_of) >= least - 1 and len(set(steps_of)) >= 5:
                heads.setdefault(steps_of[:7], []).append((steps_of, source))
                self.first.setdefault(steps_of, first)

    def shifted(self, text: str) -> list[tuple[int, int, int]]:
        """(from, to, source) of closed values and lines in a cipher that moves each character alike. One
        that stands as it is written (moved by nothing) is for the other rules, which know what is usual."""
        if not self.moved and not self.round or len(text) > MOVED_LIMIT:
            return []
        found = []
        for start, end, source, what in self.met(steps(text), self.moved, 7):
            if text[start] != self.first[what]:
                found.append((start, end + 1, source))
        letters = only_letters(text)
        hits = [row for row in self.met(steps(letters, True), self.round, 7) if letters[row[0]] != self.first[row[3]]]
        if hits:
            places = [at for at, char in enumerate(text) if char.lower() in LETTERS]
            found += [(places[start], places[min(end, len(places) - 1)] + 1, source) for start, end, source, _ in hits]
        return found

    def build(self):
        """The pieces of everything added: called once after a round of add()."""
        total = sum(len(text) for text, _source in self.texts)
        self.step = step = max(1, math.ceil(total / ENTRIES))
        self.pieces = pieces = {}
        for number, (text, _source) in enumerate(self.texts):
            stock = self.stock.get(number, ())
            for at in range(0, len(text) - PIECE + 1, step):
                if stock and (row := bisect.bisect_left(stock, (at + PIECE,)) - 1) >= 0 and stock[row][1] > at:
                    continue  # a copy is told by the lines around: imports and the like prove nothing
                piece = text[at:at + PIECE]
                if piece not in pieces and piece not in self.common:
                    pieces[piece] = number << 32 | at
        # 00000000…, ababab…: they say nothing about where they come from.
        for piece in [piece for piece in pieces if len(set(piece)) < 5]:
            del pieces[piece]

    def subtract(self, text: str) -> set:
        """What of the closed files also stands in an open one: it stops counting. Returns it."""
        squeezed = squeeze(text)
        pieces = self.pieces
        found = {piece for at in range(len(squeezed) - PIECE + 1) if (piece := squeezed[at:at + PIECE]) in pieces}
        for value in [value for value in list(self.values) if value in text]:
            found.add("=" + value)
        if self.known_lines:
            found.update("~" + line for line in {squeeze(line) for line in text.splitlines()} & self.known_lines.keys())
        self.forget(found)
        return found

    def forget(self, found):
        for one in found:
            if one[:1] == "=":
                self.values.pop(one[1:], None)
                self.odd = [value for value in self.odd if value != one[1:]]
                for form in forms(one[1:]):
                    rows = [row for row in self.heads.get(form[:SHORT], ()) if row[0] != form]
                    if rows:
                        self.heads[form[:SHORT]] = rows
                    else:
                        self.heads.pop(form[:SHORT], None)
            elif one[:1] == "~":
                if self.known_lines.pop(one[1:], None) is not None:
                    head = one[1:1 + SHORT]
                    self.lines[head] = [row for row in self.lines[head] if row[0] != one[1:]]
                    if not self.lines[head]:
                        del self.lines[head]
            else:
                self.pieces.pop(one, None)
                self.common.add(one)

    # Looking ---------------------------------------------------------------------------------
    def stride(self, size: int) -> int:
        """How many characters of a looked-at text may be stepped over with no run of RUN missed. Both
        sides are thinned: every step-th piece of the closed file against every stride-th of the text
        meet within step * stride characters when the two have no common divisor."""
        if size < 100_000:
            return 1
        most = max(1, (RUN - PIECE + 1) // self.step)
        return next(number for number in range(most, 0, -1) if math.gcd(number, self.step) == 1)

    def runs(self, text: str) -> list[tuple[int, int, int]]:
        """(from, to, source) of each copy in a squeezed text."""
        pieces, found, stride, until = self.pieces, [], self.stride(len(text)), 0
        if pieces:
            hits = [at for at in range(0, len(text) - PIECE + 1, stride) if text[at:at + PIECE] in pieces]
            for at in hits:
                if at < until:
                    continue
                number, place = divmod(pieces[text[at:at + PIECE]], 1 << 32)
                held, source = self.texts[number]
                start, end, left, right = at, at + PIECE, place, place + PIECE
                while start > until and left > 0 and text[start - 1] == held[left - 1]:
                    start, left = start - 1, left - 1
                while end < len(text) and right < len(held) and text[end] == held[right]:
                    end, right = end + 1, right + 1
                if end - start < RUN:
                    # The piece stands in more than one place: the run may go on in another.
                    whole = next((text[one:one + RUN] for one in range(max(until, at - (RUN - PIECE)), at + 1)
                                  if len(text[one:one + RUN]) == RUN and text[one:one + RUN] in held), None)
                    if whole is None and not (len(held) < RUN and end - start >= len(held)):
                        continue
                    if whole is not None:
                        start = text.index(whole, max(until, at - (RUN - PIECE)))
                        end = start + RUN
                found.append((start, end, source))
                until = end
        return found

    @staticmethod
    def met(text: str, heads, size=SHORT) -> list[tuple[int, int, int, str]]:
        """(from, to, source, what) of each value or line of heads in a squeezed text."""
        if not heads:
            return []
        if len(heads) < 60:  # a search in C for each, against a look at every place of the text
            places = []
            for head in heads:
                at = text.find(head)
                while at >= 0:
                    places.append(at)
                    at = text.find(head, at + 1)
        else:
            places = [at for at in range(len(text) - size + 1) if text[at:at + size] in heads]
        return [(at, at + len(value), source, value) for at in places for value, source in heads[text[at:at + size]]
                if text.startswith(value, at)]

    def short(self, text: str) -> list[tuple[int, int, int]]:
        """(from, to, source) of each closed value in a squeezed text, and of the closed lines when
        there are several: lines in another order, or with other words between them, make no long run."""
        found = [(start, end, source) for start, end, source, _value in self.met(text, self.heads)]
        files = {}
        for row in sorted(self.met(text, self.lines)):
            files.setdefault(self.names[row[2]], []).append(row)
        for rows in files.values():
            first, together = 0, collections.Counter()
            taken, places = set(), []
            for last, (_start, end, _source, line) in enumerate(rows):
                together[line] += 1
                while end - rows[first][0] > NEAR:
                    together[rows[first][3]] -= 1
                    first += 1
                near = [line for line, count in together.items() if count > 0]
                if len(near) >= LINES and sum(map(len, near)) >= TOGETHER:
                    taken.update(range(first, last + 1))
                    places = [*places[:-1], (places[-1][0], end + 60)] if places and rows[first][0] - 60 <= places[-1][1] else [
                        *places, (max(0, rows[first][0] - 60), end + 60)]
            found += [rows[number][:3] for number in taken]
            for low, high in places:
                for line in self.beside.get(self.names[rows[0][2]], ()):
                    at = text.find(line, low, high)
                    while at >= 0:
                        found.append((at, at + len(line), rows[0][2]))
                        at = text.find(line, at + len(line), high)
        return found

    def columns(self, text: str) -> list[tuple[int, int, int]]:
        """Closed content laid out in a table, a word or a line per row: each column is read down."""
        found, rows, before = [], [], None
        for match in re.finditer(r"[^\n]*(?:\n|$)", text):
            line = match.group()
            kind = next(((sign, line.count(sign)) for sign in "|\t" if sign in line), None)
            if kind != before or kind is None:
                found += self.table(text, rows, before)
                rows, before = [], kind
            if kind is not None:
                rows.append((match.start(), line.rstrip("\r\n")))
        return found + self.table(text, rows, before)

    def table(self, text, rows, kind) -> list[tuple[int, int, int]]:
        found = []
        for column in range(kind[1] + 1) if len(rows) >= 4 else ():
            cells, places, total = [], [], 0
            for at, line in rows:
                parts = line.split(kind[0])
                start = at + sum(len(part) + 1 for part in parts[:column])
                word = squeeze(parts[column])
                if word:
                    places.append((total, total + len(word), start, start + len(parts[column])))
                    cells.append(word)
                    total += len(word)
            joined = "".join(cells)
            for start, end, source in self.runs(joined) + self.short(joined):
                found += [(place[2], place[3], source) for place in places if place[0] < end and start < place[1]]
        return found

    def spans(self, text: str) -> list[tuple[int, int, object]]:
        """(from, to, name) of what a text holds of the closed files, in its own characters."""
        if len(text) < 4 or not self:
            return []
        found = []
        for value in self.odd:
            at = text.find(value)
            while at >= 0:
                found.append((at, at + len(value), self.values[value]))
                at = text.find(value, at + len(value))
        found += self.places(text) + self.shifted(text)
        if len(text) >= 24:
            found += self.hidden(text)
        for start, end, source in list(found):
            for value in self.small.get(self.names[source], ()):
                low = max(0, start - NEXT)
                for match in re.finditer(r"(?<![A-Za-z0-9_])" + re.escape(value) + r"(?![A-Za-z0-9_])", text[low:end + NEXT]):
                    found.append((low + match.start(), low + match.end(), source))
        merged = []
        for start, end, source in sorted(found):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]), merged[-1][2])
            else:
                merged.append((start, end, source))
        return [(start, end, self.names[source]) for start, end, source in merged]

    def places(self, text: str) -> list[tuple[int, int, int]]:
        found = []
        squeezed = squeeze(text)
        hits = self.runs(squeezed) + self.short(squeezed)
        if hits:
            found += mapped(text, hits, False)
        if "\n" in text:
            lines = text.split("\n")
            sample = lines[:: max(1, len(lines) // 200)]
            if sum(NUMBERED.match(line) is not None for line in sample) * 3 >= len(sample):
                bare = squeeze("\n".join(NUMBERED.sub("", line, count=1) for line in lines))
                hits = self.runs(bare) + self.short(bare)
                if hits:
                    found += mapped(text, hits, True)
            if "|" in text or "\t" in text:
                found += self.columns(text)
        return found

    def holds(self, raw: bytes, depth=0) -> int | None:
        """The source whose content decoded bytes hold, or None."""
        if len(raw) < SHORT:
            return None
        digest = hashlib.blake2b(raw, digest_size=16).digest()
        if digest in self.whole:
            return self.whole[digest]
        opened = unpacked(raw)
        if opened is not None and depth < 3:
            return self.holds(opened, depth + 1)
        if not sensible(raw):
            return None
        text = decoded(raw[:8_000_000])
        squeezed = squeeze(text)
        hits = self.runs(squeezed) + self.short(squeezed) or self.shifted(text)
        if hits:
            return hits[0][2]
        if depth < 2 and len(raw) >= 24:
            inner = self.hidden(text, depth + 1)
            if inner:
                return inner[0][2]
        return None

    def hidden(self, text: str, depth=0) -> list[tuple[int, int, int]]:
        """Copies written in base64, hex, character codes or percent signs: the whole stretch counts."""
        found = []
        def read(run, spans):
            if any((source := self.holds(raw, depth)) is not None for raw in readings(run)):
                found.extend((*span, source) for span in spans)
                return True
            return False
        for match in WRAPPED.finditer(text):
            rows = [word.span(1) for word in WORD.finditer(text, *match.span())]
            read("".join(text[start:end] for start, end in rows), rows)
        for match in BASE64.finditer(text):
            read(re.sub(r"\\r|\\n|\s", "", match.group()), [match.span()])
        for match in BASE85.finditer(text):
            if not BASE64_ONLY.fullmatch(match.group()):
                read(match.group(), [match.span()])
        rows = [(match.span(), match.group(1)) for match in DUMP.finditer(text)]
        if rows:
            source = self.holds(unhex("".join(row for _span, row in rows)), depth)
            if source is None:  # od -x and Format-Hex put two bytes the other way round
                raw = unhex("".join(row for _span, row in rows))
                source = self.holds(bytes(byte for at in range(0, len(raw) - 1, 2) for byte in (raw[at + 1], raw[at])), depth)
            if source is not None:
                found += [(*span, source) for span, _row in rows]
        for match in HEX.finditer(text):
            source = self.holds(unhex(match.group()), depth)
            if source is not None:
                found.append((*match.span(), source))
        for match in CODES.finditer(text):
            numbers = [int(number, 16 if number[:2].lower() == "0x" else 10)
                       for number in re.findall(r"0x[0-9a-fA-F]{2}|\d+", match.group())]
            source = self.holds(bytes(number for number in numbers if number < 256), depth)
            if source is None:
                octal = [int(number, 8) for number in re.findall(r"\b[0-7]{3}\b", match.group())]
                source = self.holds(bytes(number for number in octal if number < 256), depth) if len(octal) >= SHORT else None
            if source is not None:
                found.append((*match.span(), source))
        for match in OCTAL.finditer(text):
            source = self.holds(bytes(int(number, 8) for number in re.findall(r"[0-3][0-7]{2}", match.group())), depth)
            if source is not None:
                found.append((*match.span(), source))
        for match in BINARY.finditer(text):
            words = re.findall(r"[01]{7,8}", re.sub(r"0b", "", match.group()))
            source = self.holds(bytes(int(word, 2) for word in words), depth)
            if source is not None:
                found.append((*match.span(), source))
        for match in PERCENT.finditer(text):
            start = match.start()
            while start and match.start() - start < 80 and (text[start - 1].isalnum() or text[start - 1] in "_.~+-"):
                start -= 1
            source = self.holds(unquote_to_bytes(text[start:match.end()]), depth)
            if source is not None:
                found.append((start, match.end(), source))
        return found

    def file_of(self, raw: bytes):
        """Whose content these very bytes are (a closed picture sent as it is), or None."""
        source = self.whole.get(hashlib.blake2b(raw, digest_size=16).digest())
        return None if source is None else self.names[source]


def stock_places(text: str) -> list[tuple[int, int]]:
    """Where the STOCK lines stand in the squeezed text."""
    out, at = [], 0
    for line in text.split("\n"):
        word = squeeze(line)
        if word and STOCK.match(word):
            out.append((at, at + len(word)))
        at += len(word)
    return out


def short_print(piece: str) -> str:
    return hashlib.blake2b(piece.encode("utf-8", "surrogatepass"), digest_size=8).hexdigest()


def unhex(text: str) -> bytes:
    digits = re.sub(r"(?i)\\x|0x|\\u00|[^0-9a-f]", "", text)
    return bytes.fromhex(digits[:len(digits) // 2 * 2])


def unpacked(raw: bytes) -> bytes | None:
    """What a small gzip, zlib or zip holds; None for anything else."""
    try:
        if raw[:2] == b"\x1f\x8b":
            return gzip.GzipFile(fileobj=io.BytesIO(raw)).read(4_000_000)
        if raw[:1] == b"\x78" and len(raw) > 2 and (raw[0] * 256 + raw[1]) % 31 == 0:
            return zlib.decompressobj().decompress(raw, 4_000_000)
        if raw[:3] == b"BZh":
            return bz2.BZ2Decompressor().decompress(raw, 4_000_000)
        if raw[:6] == b"\xfd7zXZ\0" or raw[:3] == b"]\0\0":
            return lzma.LZMADecompressor().decompress(raw, 4_000_000)
        if raw[:4] == b"PK\x03\x04":
            import zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                return b"\n".join(archive.open(name).read(2_000_000) for name in archive.namelist()[:50])
        if sum(byte > 126 for byte in raw[:64]) > 12:  # no mark at all: PowerShell's DeflateStream writes so
            return zlib.decompressobj(-15).decompress(raw, 4_000_000) or None
    except Exception:
        return None
    return None


PACKED = (b"\x1f\x8b", b"\x78", b"BZh", b"\xfd7zXZ", b"]\0\0", b"PK\x03\x04")
READABLE = bytes(byte for byte in range(256) if 32 <= byte < 127 or byte in b"\t\r\n")


def sensible(raw: bytes) -> bool:
    """Whether bytes may be text somewhere. Most stretches that look encoded are names and addresses,
    and what comes of reading them as base64 is noise, not worth looking through."""
    if raw.startswith(PACKED):
        return True
    middle = len(raw) // 2
    for part in {raw[:64], raw[8:72], raw[middle:middle + 64], raw[-64:]}:
        if part and (len(part.translate(None, READABLE)) * 5 <= len(part) * 2 or part.count(0) * 3 >= len(part)):
            return True
        for start in range(4):  # letters of two to four bytes, the first perhaps cut
            try:
                part[start:].decode("utf-8")
                return True
            except UnicodeDecodeError as exc:
                if len(part) - start - exc.start < 4 and exc.start > 12:
                    return True
    return False


def base85(run: str, first: int, shift: int) -> bytes:
    """Base85 read from one of five places; a group that says nothing is passed over, since what
    stands around the text may have run into it. first: the code of the digit 0 (ascii85), or 0."""
    out = bytearray()
    digits = [ord(char) - first for char in run[shift:]] if first else [B85.get(char, 99) for char in run[shift:]]
    digits += [84] * (-len(digits) % 5)
    for at in range(0, len(digits), 5):
        group = digits[at:at + 5]
        number = 0
        for digit in group:
            number = number * 85 + digit
        if number < 1 << 32 and 0 <= min(group) and max(group) < 85:
            out += number.to_bytes(4, "big")
    return bytes(out)


def readings(run: str):
    """What one stretch of text may say in base64, base32 or base85, read from each place it may start at."""
    plain = run.rstrip("=")
    if len(plain) >= 24 and BASE64_ONLY.fullmatch(plain):
        text = plain.replace("-", "+").replace("_", "/")
        if not (text.isalpha() and (text.islower() or text.isupper())):
            for shift in range(4):  # a stretch cut out of the middle starts at any of four places
                part = text[shift:]
                part = part[:-1] if len(part) % 4 == 1 else part
                yield base64.b64decode(part + "=" * (-len(part) % 4))
        upper = plain.upper()
        if plain in (upper, plain.lower()) and BASE32_ONLY.fullmatch(upper):
            for shift in range(8):
                part = upper[shift:]
                part = part[:len(part) - {1: 1, 3: 1, 6: 1}.get(len(part) % 8, 0)]
                yield base64.b32decode(part + "=" * (-len(part) % 8))
    signs = len(run) - len(run.translate(DROP))
    if signs * 12 >= len(run) and len(run.translate(CAPITALS)) * 12 >= len(run):
        for first, digits in ((0, run), (33, run.replace("z", "!!!!!").removeprefix("<~"))):
            for shift in range(5):
                # Read in Python, digit by digit: a glance at both ends first.
                if len(digits) < 200 or any(sensible(base85(part, first, shift)) for part in (digits[:100], digits[len(digits) // 5 * 5 - 100:])):
                    yield base85(digits, first, shift)


def mapped(text: str, hits, bare: bool) -> list[tuple[int, int, int]]:
    """Places in the squeezed text as places in the text itself. bare: its lines' numbers were left out."""
    starts, sizes, total, at = [], [], 0, 0
    lines = text.split("\n")
    for line in lines:
        skip = NUMBERED.match(line).end() if bare and NUMBERED.match(line) else 0
        starts.append(total)
        sizes.append((at, skip))
        total += len(squeeze(line[skip:]))
        at += len(line) + 1
    kept = {}

    def place(position, last):
        row = bisect.bisect_right(starts, position) - 1
        begin, skip = sizes[row]
        if row not in kept:
            places, line = [], lines[row][skip:]
            step = 0
            while step < len(line):
                escape = ESCAPE.match(line, step) if line[step] in "\\&\x1b" else None
                size = escape.end() - step if escape else 1
                for _ in squeeze(line[step:step + size]):
                    places.append((step, step + size))
                step += size
            kept[row] = places
        places = kept[row]
        inside = min(position - starts[row], len(places) - 1)
        return begin + skip + places[inside][1 if last else 0]
    return [(place(start, False), place(end - 1, True), source) for start, end, source in hits]


# The project's closed files, kept up to date ---------------------------------------------------
class ProjectPrints:
    """The prints of one project's closed files (a LockList), and which of them open files share."""

    def __init__(self, locks, shared="shared.json"):
        """shared: the file of what open files share, one of its own where the closed files go by other names."""
        self.locks, self.prints = locks, Prints()
        self.stamps = {}
        self.known = {}  # a file's name -> the lines of it that the model wrote itself (engine/lock_adds.py)
        self.blobs = {}  # git's own name of each version of a closed file -> the file
        self.settling, self.again = None, None  # the thread that looks for what open files share
        self.shared_path = locks.folder / shared

    def refresh(self, age=0.0) -> int:
        """Reads what changed; the version of the prints. A closed file that cannot be read now is
        tried again at the next look."""
        changed = []
        closed = self.locks.files(age)
        for path, lock in closed.items():
            try:
                stat = path.stat()
                stamp = (stat.st_mtime_ns, stat.st_size)
                if self.stamps.get(path) == stamp:
                    continue
                with open(path, "rb") as source:
                    raw = source.read(FILE_LIMIT + 1)
            except OSError:
                continue
            first = path not in self.stamps
            self.stamps[path] = stamp
            if self.prints.add(lock.name, raw, path, known=self.known.get(lock.name, ())) or first:
                changed.append(path)
        if changed:
            for name, raw in self.past(changed):
                self.prints.add(name, raw, name, past=True)
            self.prints.build()
            if self.settling is None:
                self.settle(closed)
                self.settling = threading.Thread()
            else:
                # A closed file changed while the user works: reading the whole project again takes
                # seconds, and nobody waits for it. Until it is done a little more is cut, never less.
                self.again = closed
                if not self.settling.is_alive():
                    self.settling = threading.Thread(target=self.settle_later, name="locks-settle", daemon=True)
                    self.settling.start()
        return self.prints.version

    def settle_later(self):
        while self.again is not None:
            closed, self.again = self.again, None
            try:
                self.settle(closed)
            except Exception:
                return  # what is shared with open files stays cut
            self.prints.version += 1

    def past(self, paths):
        """What the closed files said in earlier commits and stashes of the project: git still tells it."""
        names, left = {}, PAST_LIMIT
        for path in paths[:200]:
            for root in self.locks.roots:
                if path.is_relative_to(root):
                    names[path.relative_to(root).as_posix()] = root
                    break
        out = []
        for root in set(names.values()):
            if not (root / ".git").exists():
                continue
            wanted = [name for name, place in names.items() if place == root]
            try:
                listed = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(root), "rev-list", "--all", "--reflog", "--objects",
                                         "--max-count=5000", "--", *wanted], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
                blobs = [line.split(" ", 1) for line in listed.stdout.decode("utf-8", "replace").splitlines() if " " in line]
                blobs = [(blob, name) for blob, name in blobs if name in wanted][:2000]
                if not blobs:
                    continue
                answer = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(root), "cat-file", "--batch"],
                                        input="".join(blob + "\n" for blob, _name in blobs).encode(), capture_output=True, timeout=30).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            self.blobs.update(blobs)
            at = 0
            for _blob, name in blobs:
                end = answer.find(b"\n", at)
                head = answer[at:end].split()
                if end < 0 or len(head) != 3:
                    break
                size = int(head[2])
                if head[1] == b"blob" and size <= left:
                    out.append((name, answer[end + 1:end + 1 + size]))
                    left -= size
                at = end + 2 + size
        return out

    def settle(self, closed):
        """Which pieces of the closed files also stand in open ones. The open files count as they were
        when the user last changed the list: one written later may be a copy of a closed file, so it
        never opens anything. When the list changes, a new open file is taken in only if it holds
        nothing of what was closed before."""
        try:
            kept = json.loads(self.shared_path.read_text(encoding="utf-8"))
            files, before = dict(kept["files"]), set(kept["closed"])
        except (OSError, ValueError, KeyError, TypeError):
            kept, files, before = {}, {}, set()
        marks = hashlib.sha256(json.dumps(self.locks.rules, sort_keys=True).encode()).hexdigest()
        state = hashlib.sha256(repr(sorted((str(name), digest.hex()) for name, digest in self.prints.done)).encode()).hexdigest()
        if kept.get("rules") == marks and kept.get("state") == state:
            # Settled before for these very files: no need to read the project again.
            shared = set(kept.get("shared") or ())
            self.prints.forget({one for one in [*self.prints.pieces, *("=" + value for value in self.prints.values),
                                             *("~" + line for line in self.prints.known_lines)] if short_print(one) in shared})
            return
        changed, spent, later, shared = kept.get("rules") != marks, 0, [], set()
        for path in self.open_files(closed):
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            spent += len(raw)
            if spent > OPEN_TOTAL:
                break
            if binary(raw):
                continue
            digest = hashlib.blake2b(raw, digest_size=12).hexdigest()
            if files.get(str(path)) == digest:
                shared |= self.prints.subtract(decoded(raw))
            elif changed:
                later.append((str(path), digest, decoded(raw)))
        for name, digest, text in later:
            if before and any(held in before for _start, _end, held in self.prints.spans(text)):
                files.pop(name, None)
                continue
            files[name] = digest
            shared |= self.prints.subtract(text)
        from .settings import atomic_json
        try:
            self.locks.folder.mkdir(parents=True, exist_ok=True)
            # Only what open files hold as well, and that as short prints: nothing of a closed file's own.
            atomic_json(self.shared_path, {"rules": marks, "files": files, "closed": sorted({lock.name for lock in closed.values()}),
                                           "state": state, "shared": sorted(short_print(one) for one in shared)})
        except OSError:
            pass

    def open_files(self, closed):
        from .locks import UNWALKED
        import os
        count = 0
        for root in self.locks.roots:
            for folder, folders, names in os.walk(root):
                folders[:] = [name for name in folders if name not in UNWALKED]
                for name in names:
                    path = Path(folder) / name
                    count += 1
                    if count > 20_000:
                        return
                    try:
                        if path not in closed and path.stat().st_size <= OPEN_FILE and not path.is_symlink():
                            yield path
                    except OSError:
                        continue
