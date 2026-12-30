"""A text file's encoding, one guess for every reader of the app, and its text written back the way the file was.

A file that is not UTF-8 is most often in the code page of the user's own country. The guess of a library built for long texts
fails on the short ones agents edit (a .bat of four lines, a price list): Cyrillic is told here by its own letters, their case
and how often they come, and the code page of the system decides where two are as likely."""
from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
import functools
import locale
import os
import re

SAMPLE = 65536
# Letters of Russian by how often they come, then those only Ukrainian and Belarusian have.
CYRILLIC = {letter: 1 - place / 60 for place, letter in enumerate("оеаинтсрвлкмдпуяыьгзбчйхжшюцщэфъё")} | dict.fromkeys("іїєґў", 0.6)
VOWELS = set("аеёиоуыэюяіїє")
CYRILLIC_PAGES = ("cp1251", "cp866", "koi8-u")
BY_LANGUAGE = {"ru": ("cp1251", "cp866"), "uk": ("cp1251", "cp866"), "pl": ("cp1250",), "ar": ("cp1256",), "ur": ("cp1256",), "zh": ("gb18030",),
               "ko": ("cp949",), "vi": ("cp1258",), "de": ("cp1252",), "fr": ("cp1252",), "es": ("cp1252",), "pt": ("cp1252",)}
# The other pages a guess may come to, and between which letters their own ones lie; "": Latin, "wide": Chinese, Japanese, Korean.
KNOWN = {"cp1254": "", "cp1257": "", "cp1258": "", "cp1253": "\u0370\u03ff", "cp1255": "\u05d0\u05ea", "cp1256": "\u0600\u06ff",
         "gb18030": "wide", "big5": "wide", "cp949": "wide", "cp932": "wide", "euc_jp": "wide", "cp1252": "", "cp1250": ""}
COMMON = set("«»„“”‘’‚‹›–—…№°·•©®™§±×÷€£¥¢¡¿ªº¹²³½¼¾\u00a0\u00ad´¨¸")


class NoSuchCharacter(ValueError):
    """The new text has characters the file's encoding does not know."""

    def __init__(self, encoding: str, characters: str):
        shown = ", ".join(f"'{one}'" for one in characters[:12]) + (" and others" if len(characters) > 12 else "")
        super().__init__(f"the file is in {encoding}, which has no {shown}")
        self.encoding, self.characters = encoding, characters


def encoding_of(raw: bytes) -> str:
    """The name of the encoding, as Python knows it."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return "utf-32"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    wide = _utf16(raw)
    if wide:
        return wide
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    # A log cut off in the middle of a letter is UTF-8 all the same: one letter is lost, not the file.
    text = raw.decode("utf-8", errors="replace")
    broken = text.count("\ufffd") - raw.count(b"\xef\xbf\xbd")
    if sum(letter > "\x7f" for letter in text) - text.count("\ufffd") >= 4 * broken:
        return "utf-8"
    return _legacy(raw)


def is_binary(raw: bytes) -> bool:
    """Whether these are no words. A text in UTF-16, as PowerShell writes its logs, is full of zeros and is text all the same,
    when it says so with its first two bytes."""
    head = raw[:8192]
    if b"\0" not in head:
        return False
    text = head.decode("utf-16", errors="replace") if head.startswith((b"\xff\xfe", b"\xfe\xff")) else "\0"
    return "\0" in text or text.count("\ufffd") > 1  # one: a letter the head was cut in the middle of


def decode(raw: bytes, encoding: str = "") -> str:
    return raw.decode(encoding or encoding_of(raw), errors="replace")


def _utf16(raw: bytes) -> str:
    """UTF-16 that does not say so: every other byte of plain text is a zero, and such text is valid UTF-8 too."""
    head = raw[:4096]
    if len(head) < 4 or len(raw) % 2:
        return ""
    even, odd, half = head[0::2].count(0), head[1::2].count(0), len(head) // 2
    for zeros, others, name in ((odd, even, "utf-16-le"), (even, odd, "utf-16-be")):
        if zeros >= half * 0.3 and others == 0:
            try:
                raw.decode(name)
                return name
            except UnicodeDecodeError:
                pass
    return ""


@functools.lru_cache(maxsize=1)
def system_pages() -> tuple[str, ...]:
    """The code pages of this computer, the one of its windows first and that of its console second."""
    found = []
    if os.name == "nt":
        import ctypes
        for ask in (ctypes.windll.kernel32.GetACP, ctypes.windll.kernel32.GetOEMCP):
            found.append({936: "gb18030", 65001: ""}.get(ask(), f"cp{ask()}"))
    found += BY_LANGUAGE.get((locale.getlocale()[0] or "").replace("_", " ").replace("-", " ").split(" ")[0].lower(), ())
    return tuple(dict.fromkeys(filter(None, found)))


def _own_pages() -> tuple[str, ...]:
    from agent_sim.core.i18n import language
    return tuple(dict.fromkeys((*system_pages(), *BY_LANGUAGE.get(language(), ()))))


def _legacy(raw: bytes) -> str:
    sample, own = raw[:SAMPLE], _own_pages()
    scores = {name: _cyrillic(sample, name) for name in CYRILLIC_PAGES}
    cyrillic = max(CYRILLIC_PAGES, key=lambda name: scores[name] + (0.04 if name in own else 0) - (0.08 if name == "koi8-u" else 0))
    theirs = next((name for name in own if name not in CYRILLIC_PAGES and _plausible(raw, name)), "")
    if theirs and CYRILLIC_PAGES[0] not in own:
        return theirs
    likely = _library(sample)
    if CYRILLIC_PAGES[0] not in own and len(KNOWN.get(likely, "")) == 2 and _plausible(raw, likely):
        return likely  # Greek, Hebrew, Arabic: small letters only, so not unlike Cyrillic
    if scores[cyrillic] >= 0.65:
        return cyrillic
    if theirs:
        return theirs
    for name in dict.fromkeys((likely, "cp1252", "cp1250", "gb18030", "cp949", "big5", "cp932", "euc_jp")):
        if name in KNOWN and _plausible(raw, name):
            # Most accented letters stand at the same place in all the Latin pages; the most common page is the best guess.
            return "cp1252" if KNOWN[name] == "" and _plausible(raw, "cp1252") else name
    return cyrillic if scores[cyrillic] > 0.3 else "latin-1"


def _library(sample: bytes) -> str:
    """What charset_normalizer makes of it: good with long texts, and with the languages nothing is known of here."""
    try:
        from charset_normalizer import from_bytes
        best = from_bytes(sample).best()
        return (best.encoding or "") if best is not None else ""
    except Exception:  # it is not in every build
        return ""


def _cyrillic(sample: bytes, name: str) -> float:
    """How much of what is not ASCII reads as Cyrillic words in this code page: 1 all of it, below 0 it is something else."""
    text = sample.decode(name, errors="replace")
    points = letters = 0.0
    longest = 0
    for word in re.findall(r"[^\W\d_]+", text):
        high = sum(letter > "\x7f" for letter in word)
        if not high:
            continue
        low, longest = word.lower(), max(longest, high)
        if high < len(word) or any(letter not in CYRILLIC for letter in low):
            points -= high
        elif not (word == low or word == word.upper() or word[1:] == low[1:]):
            points -= high / 2
        elif len(word) > 3 and VOWELS.isdisjoint(low):
            points -= high / 2
        else:
            points += sum(CYRILLIC[letter] for letter in low) * (0.8 if len(word) > 1 and word != low and word[1:] != low[1:] else 1)
        letters += high
    if longest < 2:  # "10 à 20 €" would read as letters too
        return 0.0
    signs = Counter(letter for letter in text if letter > "\x7f" and not letter.isalpha())
    drawn = len(re.findall("[\u2500-\u259f](?=[^\\W\\d_])|(?<=[^\\W\\d_])[\u2500-\u259f]", text))
    odd = sum(count for letter, count in signs.items() if letter not in COMMON and not "\u2500" <= letter <= "\u259f")
    return (points - odd - drawn) / (letters + odd + drawn)


def _plausible(raw: bytes, name: str) -> bool:
    """Whether the whole file can be read so, and reads as words."""
    try:
        text = raw.decode(name)[:SAMPLE]
    except (UnicodeDecodeError, LookupError):
        return False
    high = [letter for letter in text if letter > "\x7f"]
    script = KNOWN.get(name, "")
    if script not in ("", "wide"):
        own = sum(script[0] <= letter <= script[1] for letter in high)
        return own >= 0.7 * len(high) and own + sum(letter in COMMON for letter in high) >= 0.95 * len(high)
    if script == "wide":
        own = sum("\u3000" <= letter <= "\u30ff" or "\u4e00" <= letter <= "\u9fff" or "\uac00" <= letter <= "\ud7a3" or "\uff01" <= letter <= "\uff60" for letter in high)
        return own >= 0.95 * len(high) and len(re.findall("[A-Za-z][\u4e00-\u9fff\uac00-\ud7a3](?![\u3000-\ud7a3])", text)) <= 0.3 * len(high)
    # Accented letters stand among plain ones; a sign inside a word, or a capital after a small letter, is another page's letter.
    words = [word for word in re.findall(r"[^\W\d_]+", text) if len(word) > 2 and any(letter > "\x7f" for letter in word)]
    pure = sum(all(letter > "\x7f" for letter in word) for word in words)
    signs = len(re.findall(r"(?<=[^\W\d_])[\u00a1-\u00b9\u00bb-\u00bf\u00d7\u00f7\u2020\u2021\u2022\u2030\u20ac](?=[^\W\d_])|(?<=[^\W\d_mM])[\u00b2\u00b3\u00b9]", text))
    capitals = sum(bool(re.search(r"[a-z]", word)) and any(later.isupper() for later in word[1:]) for word in words)
    good = sum(letter in COMMON or letter.isalpha() for letter in high)
    return good >= 0.85 * len(high) and pure <= 0.3 * len(words) and signs + capitals <= 0.05 * len(high)


def written(raw: bytes, text: str, encoding: str) -> bytes:
    """text (its lines end with a plain line feed) as the bytes of the file that was raw: in its encoding, with its line ends, and
    every line that stays the same byte for byte, even one with a broken letter in it. NoSuchCharacter when it does not fit."""
    mark, codec = _codec(raw, encoding)
    body = raw[len(mark):]
    try:
        was = body.decode(codec)
        whole = was.encode(codec) == body
    except UnicodeError:
        was, whole = body.decode(codec, errors="replace"), False
    windows = was.count("\r\n")
    ends = {"\r\n": windows, "\n": was.count("\n") - windows, "\r": was.count("\r") - windows}
    usual = max(ends, key=ends.get) if any(ends.values()) else "\n"
    if whole and sum(count > 0 for count in ends.values()) < 2:
        return mark + _encoded(text.replace("\n", usual), codec, encoding)
    return mark + _by_lines(body, text, codec, encoding, _encoded(usual, codec, encoding))


def _codec(raw: bytes, encoding: str) -> tuple[bytes, str]:
    """What stands before the text to tell its encoding, and the encoding of the text itself."""
    for mark, name, codec in ((b"\xef\xbb\xbf", "utf-8-sig", "utf-8"), (b"\xff\xfe\x00\x00", "utf-32", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32", "utf-32-be"),
                              (b"\xff\xfe", "utf-16", "utf-16-le"), (b"\xfe\xff", "utf-16", "utf-16-be")):
        if encoding == name and raw.startswith(mark):
            return mark, codec
    return b"", encoding


def _encoded(text: str, codec: str, encoding: str) -> bytes:
    try:
        return text.encode(codec)
    except UnicodeEncodeError:
        def missing(letter):
            try:
                letter.encode(codec)
            except UnicodeEncodeError:
                return True
            return False
        raise NoSuchCharacter(encoding, "".join(letter for letter in dict.fromkeys(text) if missing(letter))) from None


def _by_lines(body: bytes, text: str, codec: str, encoding: str, usual: bytes) -> bytes:
    if codec.startswith(("utf-16", "utf-32")):
        parts = [part.encode(codec) for part in re.split("(\r\n|\n|\r)", body.decode(codec, errors="replace"))]
    else:
        parts = re.split(rb"(\r\n|\n|\r)", body)
    old = list(zip(parts[0::2], [*parts[1::2], b""]))
    if old[-1] == (b"", b""):
        old.pop()
    shown = [line.decode(codec, errors="replace") for line, _end in old]
    new = text.split("\n")
    closed = new[-1] == ""  # the last line ends as the others do
    if closed:
        new.pop()
    head = next((at for at, (left, right) in enumerate(zip(shown, new)) if left != right), min(len(shown), len(new)))
    tail = next((at for at, (left, right) in enumerate(zip(reversed(shown[head:]), reversed(new[head:]))) if left != right), min(len(shown), len(new)) - head)
    left, right = shown[head:len(shown) - tail], new[head:len(new) - tail]
    blocks = [("replace", 0, len(left), 0, len(right))] if len(left) * len(right) > 4_000_000 else SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
    kept = {at: at for at in range(head)} | {len(new) - at: len(old) - at for at in range(1, tail + 1)}  # {line now: the line it was}
    instead = {}
    for kind, from_old, to_old, from_new, to_new in blocks:
        for at in range(from_new, to_new):
            was = from_old + at - from_new
            if kind == "equal":
                kept[head + at] = head + was
            elif was < to_old:
                instead[head + at] = head + was
    out, end = [], (old[0][1] if old else b"") or usual
    for at, line in enumerate(new):
        was = kept.get(at, instead.get(at))
        end = (old[was][1] if was is not None else b"") or end
        out.append(old[kept[at]][0] if at in kept else _encoded(line, codec, encoding))
        out.append(end if closed or at < len(new) - 1 else b"")
    return b"".join(out)
