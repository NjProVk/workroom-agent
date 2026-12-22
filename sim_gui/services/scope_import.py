"""What may be tested, taken from what a platform gives: text copied from its page, HackerOne's table (CSV), a Burp
Suite project file, or a program of the public lists of github.com/arkadiyt/bounty-targets-data.

What comes out are lines of a program (program_scope.read_rule), shown to the user before they are added. An address
let through by mistake is somebody else's server, and so is one that was asked to be left alone and got lost on the
way. So the two sides are read differently:

- a target is never wider than it was written. What is not surely an address, or cannot be said exactly, is left out
  and listed ("left");
- what is out of scope is read the wide way, every address of its line, and never dropped in silence: what cannot be
  said by a line goes to "watch", for the user to look at. A side that cannot be told is taken for out of scope.

Only listing() goes out, to GitHub and at the user's press; the name they look for stays on this computer.
"""
from __future__ import annotations

from bisect import bisect_left
import csv
from datetime import datetime, timezone
from functools import cache
import gzip
import html
import io
import ipaddress
import json
import locale
from pathlib import Path
import re
import time
from typing import NamedTuple

from .program_scope import PORTS, WEB, Scope, one_of, read as read_address, read_rule, rule_nets
from .scope_tables import role_of, tabled, word_of
from .scope_words import ALSO, ELSEWHERE, EXCEPT, GONE, IN, NO, OUT, PURE_OUT, READING, THINGS, YES

MOST, NOTE, EXPANDED, FRESH = 5000, 160, 200, 3600
MOST_TEXT, MOST_FREE, MOST_BYTES, MOST_WORDS = 30_000_000, 2_000_000, 80_000_000, 12_000
SOURCE = "https://raw.githubusercontent.com/arkadiyt/bounty-targets-data/main/data/"
# What a row of each public list calls the address, its kind and what is said of it.
FIELDS = {"hackerone": ("asset_identifier", "asset_type", "instruction"), "bugcrowd": ("target", "type", "name"),
          "intigriti": ("endpoint", "type", "description"), "yeswehack": ("target", "type", "")}
# Kinds of assets that are no address of a server: an app or a device, somebody's source code.
KINDS = {**dict.fromkeys("google_play_app_id apple_store_app_id other_apk other_ipa testflight windows_app_store_app_id downloadable_executables hardware "
                         "smart_contract ai_model android ios iot device mobile-application mobile-application-android mobile-application-ios".split(), "app"),
         "source_code": "code"}
# A page of these is an app or some code, whoever made it; the site itself (no page named) is a target like any other.
SHELVES = {**dict.fromkeys("play.google.com apps.apple.com itunes.apple.com testflight.apple.com appgallery.huawei.com chromewebstore.google.com chrome.google.com "
                           "addons.mozilla.org microsoftedge.microsoft.com apps.microsoft.com galaxystore.samsung.com store.steampowered.com "
                           "marketplace.atlassian.com marketplace.visualstudio.com plugins.jetbrains.com apps.shopify.com".split(), "app"),
           **dict.fromkeys("github.com gitlab.com bitbucket.org npmjs.com www.npmjs.com pypi.org hub.docker.com crates.io rubygems.org packagist.org "
                           "sourceforge.net etherscan.io bscscan.com polygonscan.com arbiscan.io basescan.org".split(), "code")}
# com.example.shop is an app's name: a domain read from its end. After the short ones only the oldest endings are a domain's.
REVERSED, MAYBE_REVERSED = frozenset("com org net edu gov".split()), frozenset("io co de fr uk app me tv ru cn jp br in eu us ch se nl it es pl ee id air ai dev".split())
OLDEST = frozenset("com org net info edu gov mil int biz test example".split())
FILES = frozenset("php js html htm txt json xml exe apk ipa pdf css csv yml yaml asp aspx jsp md sh py rb ps1 bat conf log har sql".split())
# Parameters that change nothing of what a page is. Any other may name the page itself (?id=12), which a line cannot say.
HARMLESS = re.compile(r"(?i)(?:lang|locale|hl|gl|l|ls|mt|pli|ref|source|src|tab|hosting|theme|utm_\w+)(?:=.*)?")

# Words of a platform's table that may stand before an address and say nothing of it.
LABEL = re.compile(r"(?:(?:critical|high|medium|low|none|url|(?:sub)?domains?|wildcard|cidr|ip(?: (?:address|range))?|web(?:site| ?app(?:lication)?)?s?|apis?|network|other|assets?|targets?|"
                   r"endpoints?|hosts?|tier ?\d|p[1-5]|scope|in[\s_-]+scope|eligible|ineligible|bounty|\$+)(?=$|[\s:|,])[\s:|,]*(?:[-–—]\s+)?)+", re.I)
BULLET = re.compile(r"(?:[\s•·‣◦▪●○■□►▶→>☐☑✓✔✅]+|[-–—]+\s+|\*+\s+|#{1,6}\s+|\d{1,3}[.)]\s+|\([a-z\d]{1,2}\)\s+)+", re.I)
CROSS = re.compile(r"[\s•·*-]*[✗✘❌✖🚫⛔]\s*")
CROSSED = re.compile(r"[✗✘❌✖🚫⛔]\ufe0f?\s*$")
STRUCK = re.compile(r"~~(.{1,500}?)~~|<(s|del|strike)\b[^<>]{0,100}>(.{1,500}?)</\2>", re.I)
JOINED = re.compile(r"(?:[\s,;/&+|·•-]|\b(?:and|or|as well as|и|или|та|або|und|oder|et|ou|y|o|e|i|lub|oraz|và|hoặc|plus)\b|[和或及与、]|및|또는|\bو\b|\bأو\b|और|या|ও|বা|اور|یا)*", re.I)

DECOR = " \t:,;.([{<*_~`'\"“„«»›|–—-"
LINK = re.compile(r"\[([^\[\]\n]{0,300})\]\(<?([^\s()<>]{1,500})>?[^()\n]{0,100}\)")
# A page saved as HTML: its tags begin it. PAIR: a line of YAML that says yes or no of the asset above it.
TAGS = re.compile(r"<(?:!doctype|html|body|table|tr|td|ul|ol|li|div|p|h[1-6])\b[^<>]*>", re.I)
PAIR = re.compile(r"[\"']?([\w -]{2,30}?)[\"']?\s*[:=]\s*[\"']?([\w./]{1,12})[\"']?,?")
PLUS = re.compile(r"\+\s+(?=\S)")
CHUNK = re.compile(r"[^\s,;|<>\"“”„«»]+")
POSSIBLE = re.compile(r"[\w*)\]}]\\?\.[\w*({\[]|\w[\[({](?:\.|dot)[\])}]\w|[0-9a-f]{0,4}:[0-9a-f]{0,4}:|█|://", re.I)
GROUP = re.compile(r"\((?:\?:)?([^()|\s]+(?:\|[^()|\s]+)+)\)")
V4 = r"(?:\d{1,3}\.){3}\d{1,3}"
SPAN = re.compile(rf"(?<![\w.])({V4})\s*(?:[-–—~→]|\.{{2,3}}|\b(?:to|through|thru|until|bis|по|до|à|a|al|do|đến|tới)\b|至|到|から|부터)\s*({V4})(?![\w.]*\w)", re.I)
SHORT_SPAN = re.compile(rf"(?<![\w.])({V4})\s*[-–—]\s*(\d{{1,3}})(?![\w.]*\w)")
MASK = re.compile(rf"(?<![\w.])({V4})\s*/\s*({V4})(?![\w.])")
CLASS_C = re.compile(r"(?<![\w.])((?:\d{1,3}\.){1,3})((?:\*|x{1,3})(?:\.(?:\*|x{1,3}))*)(?![\w.*])", re.I)
ANY_SCHEME = re.compile(r"(?:https?\?|http\(s\)|http\[s\]|\*)://", re.I)
SCHEMED = re.compile(r"([a-z][a-z0-9+.-]{0,40})://", re.I)
GLUED = re.compile(r"[^\W\d_][^\W_]{0,20}[:=]")
HOST = re.compile(r"(?:[\w*-]+\.)+(?:[^\W\d_]{2,63}|xn--[a-z0-9-]+)", re.I)


class Given(NamedTuple):
    """One thing a source names: whether it is out of scope, its text, the source's own word for its kind, a remark."""
    out: bool
    text: str
    kind: str = ""
    note: str = ""


class Spot(NamedTuple):
    """An address, or what looks like one, in a line of text: where it stands, and what each side makes of it, a list
    of (the line of a program, "") or ("", why it makes none)."""
    start: int
    end: int
    word: str
    strict: list
    wide: list


# One address -----------------------------------------------------------------------------------------------------------
# The brackets, commas and full stops of other scripts, which need no space round them.
SIGNS = str.maketrans({"（": " (", "）": ") ", "【": " [", "】": "] ", "，": ", ", "、": ", ", "；": "; ", "：": ": ", "｜": "|", "。": ".", "،": ", ", "؛": "; ", "।": "."})


def plain(text: str) -> str:
    """The text with the spaces, dashes and brackets nobody can tell apart made the usual ones, and what does not show gone."""
    text = re.sub("[\u00a0\u2000-\u200a\u202f\u205f\u3000]", " ", text)
    return re.sub("[\u2010\u2011\u2212]", "-", re.sub("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", text)).replace("\u2019", "'").translate(SIGNS)


def wrapped(token: str, opening: str, closing: str) -> bool:
    """Whether the first bracket of the token closes at its very end."""
    depth = 0
    for at, letter in enumerate(token):
        depth += (letter == opening) - (letter == closing)
        if depth == 0:
            return at == len(token) - 1
    return False


def undecorated(token: str) -> str:
    """A word without what the text around it left on it: quotes, brackets, Markdown, the full stop of a sentence."""
    if len(token) > 4000:
        return token  # no address, and it would be gone through once for each of its signs
    token = re.sub(r"[\[({](?:\.|dot)[\])}]", ".", token, flags=re.I)
    while True:
        before = token
        token = token.strip("`'\"“”„«»‹›‘’").rstrip(".,;:!…").removeprefix("**").removeprefix("~~").removesuffix("~~")
        if len(token) > 3 and token[0] == token[-1] and token[0] in "*_" and token[1].isalnum():
            token = token[1:-1]
        elif token.startswith("__") or re.match(r"[_*]+[a-z][a-z0-9+.-]*://", token, re.I):
            token = token.lstrip("_*")
        for opening, closing in ("()", "[]", "{}"):
            if token.startswith(opening) and (closing not in token or wrapped(token, opening, closing)):
                token = token[1:].removesuffix(closing)
            while token.endswith(closing) and token.count(opening) < token.count(closing):
                token = token[:-1]
        if token == before:
            return token


def expand(text: str) -> list[str]:
    """shop.(example|test) written out; nothing when that is more than anybody would write."""
    found = [text]
    while found and GROUP.search(found[0]):
        found = [text[:match.start()] + part + text[match.end():] for text in found if (match := GROUP.search(text)) for part in match.group(1).split("|")]
        if len(found) > EXPANDED:
            return []
    return found


def address_of(token: str, out: bool) -> tuple[str, str]:
    """(the line of a program an address makes, "") or ("", why it makes none: "words" for what is no address)."""
    text = undecorated(token)
    if "█" in text:
        return "", "hidden"
    if network_of(text):
        return text, ""
    text, scheme, before = re.sub(r"^hxxp", "http", text, flags=re.I), "", ""
    either, named = ANY_SCHEME.search(text), SCHEMED.search(text)
    if either and (not named or either.start() <= named.start()):
        before, text, scheme = text[:either.start()], text[either.end():], "any"
    elif named:
        before, text, scheme = text[:named.start()], text[named.end():], named.group(1).lower()
        if scheme not in WEB and scheme not in PORTS:
            return "", "words"  # itms-apps://…: what it leads to is not said
    if before and not GLUED.fullmatch(before) and before.strip("([{<*_~'\"`"):
        return "", "words"
    cut = re.search(r"[/?#\\]", text)
    host, rest = (text[:cut.start()], text[cut.start():]) if cut else (text, "")
    if rest.startswith("\\") or "@" in host:
        return "", "words"
    if scheme in PORTS and scheme not in WEB:  # sftp://files.example is that port of the host
        host, rest, scheme = host if re.search(r":\d+$", host) else f"{host}:{PORTS[scheme]}", "", ""
    path, more = re.match(r"([^?#]*)(.*)", rest, re.S).groups()
    if not out and path not in {"", "/", "/*"} and host.lower() in SHELVES:
        return "", SHELVES[host.lower()]
    # What stands after ? or # may name the page itself, and no line says that.
    if "#/" in more or "#!" in more or any(part and not HARMLESS.fullmatch(part) for part in more.partition("#")[0].lstrip("?").split("&")):
        if not out or path in {"", "/"}:
            return "", "pattern"
    host = host.lower().removesuffix(":*").rstrip(".")
    name, _, port = host.rpartition(":") if re.search(r":\d+$", host) and host.count(":") == 1 else (host, "", "")
    literal = bool(re.fullmatch(V4, name)) or "[" in host or host.count(":") > 1
    line = ("" if scheme in {"", "any"} else scheme + "://") + host + (path or ("/" if scheme == "any" else ""))
    if not literal:
        if not HOST.fullmatch(name):
            return "", "wide" if re.fullmatch(r"\*\.[\w-]+", name) else "pattern" if "*" in name and "." in name else "words"
        labels = name.split(".")
        if not out:
            if not scheme and not path and not port and "*" not in name:
                if labels[0] in REVERSED or (labels[0] in MAYBE_REVERSED and len(labels) > 2 and len(labels[-1]) > 2 and labels[-1] not in OLDEST):
                    return "", "app"
                if len(labels) == 2 and labels[-1] in FILES:
                    return "", "words"
    try:
        read_rule(line, wide=out)
    except ValueError as exc:
        return "", "wide" if str(exc) == "programRuleWide" else "pattern" if "*" in line else "words"
    return line, ""


def network_of(text: str) -> str:
    """The text when it is an address, a network or a range as a program writes one, else ""."""
    try:
        return text if rule_nets(text) else ""
    except ValueError:
        return ""


def networks_said(text: str, out: bool) -> str:
    """The text with its networks written the way a program does: 10.0.0.1 to 10.0.0.9, 10.0.0.0/255.255.255.0, 10.0.0.x."""
    def span(match):
        first, last = match.groups()
        return f"{first}-{last}" if network_of(f"{first}-{last}") else match.group(0)

    def mask(match):
        try:
            return str(ipaddress.ip_network(f"{match.group(1)}/{match.group(2)}", strict=False))
        except ValueError:
            return match.group(0)

    def star(match):
        parts = match.group(1).rstrip(".").split(".")
        if len(parts) + match.group(2).count(".") + 1 != 4 or any(int(part) > 255 for part in parts):
            return match.group(0)
        return ".".join([*parts, *["0"] * (4 - len(parts))]) + f"/{8 * len(parts)}"
    text = CLASS_C.sub(star, MASK.sub(mask, SPAN.sub(span, text)))
    # "10.0.0.5 - 20" may be a range or a remark: the wide way where the address is out of scope.
    return SHORT_SPAN.sub(lambda match: f"{match.group(1)}-{match.group(2)}" if (out or "".join(match.group(0).split()) == match.group(0))
                          and network_of(f"{match.group(1)}-{match.group(2)}") else match.group(0), text)


def told(text: str) -> str:
    """What is said of an address, as the remark of its line."""
    text = " ".join(LINK.sub(r"\1", plain(str(text or "")[:2000])).replace("`", "").split()).strip(" \t-–—:,;|#>*")
    if text.startswith("(") and wrapped(text, "(", ")"):
        text = text[1:-1].strip()
    if not re.sub(r"\b(?:is|are|url|domain|wildcard)\b", "", PURE_OUT.sub("", IN.sub("", text)), flags=re.I).strip(" .()|,"):
        return ""
    return text if len(text) <= NOTE else text[:NOTE - 1].rstrip() + "…"


# A line ------------------------------------------------------------------------------------------------------------------
def a_cell(word: str) -> bool:
    """A word that is a cell of a table: "Web", "no", "Critical" after a comma are no part of a page's name."""
    return word.casefold() in YES or word.casefold() in NO or bool(LABEL.fullmatch(word + " "))


def spots_of(text: str) -> list[Spot]:
    """Every address of the line, and what looks like one."""
    # The lines of a (a|b) group part no cells: hidden from the search, and put back.
    found, words = [], list(CHUNK.finditer(GROUP.sub(lambda match: match.group(0).replace("|", "\x01"), text)))
    at = 0
    while at < len(words):
        start, end = words[at].span()
        # A comma may belong to the page: https://shop.example/a,b is one address when "b" is none.
        while at + 1 < len(words) and "://" in text[start:end] and words[at + 1].start() == end + 1 and text[end] in ",;" and not POSSIBLE.search(words[at + 1].group(0)) \
                and not a_cell(words[at + 1].group(0)):
            at += 1
            end = words[at].end()
        at += 1
        word = text[start:end]
        if not POSSIBLE.search(word):
            continue
        # It stands where its first letter does: a bracket before it says what it is about.
        start += max(word.find(undecorated(word)), 0)
        names = expand(undecorated(word)) if GROUP.search(word) else [word]
        strict, wide = [address_of(name, False) for name in names] or [("", "pattern")], [address_of(name, True) for name in names] or [("", "pattern")]
        # host/other.host without spaces: a page to one reader, two hosts to another.
        second = re.fullmatch(r"([^/:]+)/([^/:]+)/?", undecorated(word)) if len(names) == 1 else None
        if second and HOST.fullmatch(second.group(2)) and second.group(2).rpartition(".")[2].lower() not in FILES and address_of(second.group(2), True)[0]:
            strict, wide = [("", "words")], [address_of(second.group(1), True), address_of(second.group(2), True)]
        if any(line or why != "words" for line, why in [*strict, *wide]):
            found.append(Spot(start, end, word, strict, wide))
    return found


class Reader:
    """Lines gathered into what is offered to the user (settled() makes the rest of it)."""

    def __init__(self):
        self.targets, self.exclusions, self.maybe = [], [], []  # (line, remark); maybe: an address of a sentence that is out of scope
        self.words, self.left, self.watch, self.said = [], [], [], 0
        self.seen, self.doubt = set(), False

    def leave(self, text, why):
        text = " ".join(str(text).split())[:200]
        if text and ("left", text, why) not in self.seen and len(self.left) < MOST:
            self.seen.add(("left", text, why))
            self.left.append({"text": text, "why": why})

    def look(self, text, why):
        """Something out of scope that no line of the program says: the user has to see it."""
        text = " ".join(str(text).split())[:300]
        if text and ("watch", text) not in self.seen and len(self.watch) < MOST:
            self.seen.add(("watch", text))
            self.watch.append({"text": text, "why": why})

    def say(self, text):
        """A rule in words, for the agent to read."""
        text = " ".join(str(text).split())
        if not text or ("words", text) in self.seen:
            return
        self.seen.add(("words", text))
        if self.said + len(text) > MOST_WORDS or len(text) > 2000:
            self.look(text, "long")
            return
        self.said += len(text)
        self.words.append(text)

    def closes(self, spot: Spot, remark="", sure=True):
        """An address that is out of scope, read the wide way; what cannot be said goes to be looked at."""
        for line, why in spot.wide:
            if line:
                (self.exclusions if sure else self.maybe).append((line, remark))
            elif why == "hidden":
                self.leave(spot.word, why)
            elif why != "words" or sure:
                self.look(spot.word, why)

    def opens(self, spot: Spot, remark="") -> list[str]:
        for line, why in spot.strict:
            if line:
                self.targets.append((line, remark))
            else:
                self.leave(undecorated(spot.word), why)
        return [line for line, _why in spot.strict if line]

    # What one line says ------------------------------------------------------------------------------------------
    def read(self, text: str, out: bool, listed=False, note=""):
        """A line of a list, of the side it stands on. listed: a heading said that addresses in scope follow."""
        text = plain(LINK.sub(lambda match: match.group(1) if address_of(match.group(1), True)[0] else match.group(2), text)).strip()
        crossed = CROSS.match(text)
        out = out or bool(crossed)
        text = networks_said(text, out)
        spots = spots_of(text)
        if not spots:
            if out:
                self.say(clean(text))
            else:
                self.leave(clean(text), "words")
            return
        before, after = text[:spots[0].start], text[spots[0].end:]
        if (out or OUT.search(before) or OUT.search(after)) and EXCEPT.search(OUT.sub(" ", before)):
            self.doubt = True  # "everything except a.example is out of scope" may well ask to test it
        out = out or side_of(text, spots, out) == "out"
        if not out and READING.search(f"{text} {note}"):
            self.look(clean(f"{text} {note}"), "reading")
            self.say(clean(f"{text} {note}"))
        if out:
            self.read_out(text, spots, note)
        else:
            self.read_in(text, spots, listed, note)

    def read_out(self, text, spots, note):
        before = text[:spots[0].start]
        begins = not LABEL.sub("", clean(before) + " ").strip(DECOR) or OUT.search(before) or EXCEPT.search(before) or is_row(text)
        for spot, following in zip(spots, [*(spot.start for spot in spots[1:]), len(text)]):
            self.closes(spot, told(note) or told(remark_of(text[spot.end:following])), bool(begins))
        if not begins:
            self.say(clean(text))  # a sentence: the agent reads it, and its addresses are closed where that harms no target

    def read_in(self, text, spots, listed, note):
        if is_row(text):
            self.read_row(text, spots, note)
            return
        before = clean(text[:spots[0].start])
        titled = listed and re.fullmatch(r"[^.!?]{1,60}(?::|\s[-–—])\s*", before) and not EXCEPT.search(before)
        if LABEL.sub("", before + " ").strip(DECOR) and not titled:
            self.leave(clean(text), "words")  # an address inside a sentence may mean anything
            return
        taken, mode, held = [], "in", brackets_of(text)
        excepting = [(start, end) for start, end in held if OUT.search(text, start, end) or EXCEPT.search(text, start, end)]
        for number, spot in enumerate(spots):
            following = spots[number + 1].start if number + 1 < len(spots) else len(text)
            between = text[spots[number - 1].end:spot.start] if number else ""
            if number:
                around = bracket(held, spot.start)
                if OUT.search(between) or EXCEPT.search(between) or bracket(excepting, spot.start):
                    mode = "out"
                elif mode == "in" and (around or not JOINED.fullmatch(re.sub(r"\([^()]*\)", " ", between))):
                    mode = "also" if ALSO.search(between) else "beside"
            if mode == "in" and gone(text[spot.end:following]):
                self.closes(spot, told(note) or told(remark_of(text[spot.end:following])))
            elif mode == "in":
                rest = text[spot.end:following]
                if not number and len(spots) == 1 and loose(spot) and re.match(r"\s+[^\W\d_]", rest):
                    self.leave(clean(text), "words")  # "ASP.NET applications": a word with a dot, and a sentence after it
                    return
                taken += self.opens(spot, told(note) or told(remark_of(rest)))
            elif mode == "out":
                self.closes(spot)
            elif mode == "beside" and taken and any(line and covers(taken, line) for line, _why in spot.wide):
                self.look(clean(text), "beside")  # it lies inside what was just taken, and nothing says why it stands there
        self.exceptions(note, taken)

    def read_row(self, text, spots, note):
        """A row of a table in scope: the cell that is an address. Of two for one host the narrower is meant."""
        cells, taken = [], []
        for start, end in cells_of(text):
            inside_cell = [spot for spot in spots if start <= spot.start < end]
            if len(inside_cell) == 1 and not text[start:end].replace(inside_cell[0].word, "").strip(DECOR + ")]}>"):
                cells.append(inside_cell[0])
        good = [spot for spot in cells if all(line for line, _why in spot.strict)]
        if not good:
            for spot in spots:
                self.leave(undecorated(spot.word), next((why for line, why in spot.strict if not line), "words"))
            return
        same = [spot for spot in good if read_rule(spot.strict[0][0]).host == read_rule(good[0].strict[0][0]).host]
        chosen = max(same, key=lambda spot: ("://" in spot.strict[0][0], len(spot.strict[0][0])))
        taken = self.opens(chosen, told(note))
        for spot in good:
            if spot not in same:
                self.leave(undecorated(spot.word), "words")
        self.exceptions(note, taken)

    def exceptions(self, note, taken):
        """What is said of an asset may take something out of it: "all but blog.shop.example"."""
        text = plain(str(note or ""))
        if not text or not (OUT.search(text) or EXCEPT.search(text)):
            return
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            first = min((match.start() for match in (OUT.search(sentence), EXCEPT.search(sentence)) if match), default=None)
            if first is None:
                continue
            for spot in spots_of(networks_said(sentence, True)):
                if any(line and covers(taken, line) for line, _why in spot.wide):
                    self.closes(spot) if spot.start > first else self.look(sentence, "beside")
        self.say(f"{', '.join(taken)}: {' '.join(text.split())}"[:1500])


def gone(text: str) -> bool:
    """Whether a remark says that an address is there no longer, or not now."""
    return bool(GONE.search(text)) and not IN.search(text)


def denied(text: str, spot: Spot) -> bool:
    """Whether a plain "no" stands beside the only address of a line: "old.shop.example: no", or a cell of its own."""
    rest = text[:spot.start] + "\t" + text[spot.end:]
    return any(part.strip(" \ufe0f*_`.!").casefold() in NO for part in re.split(r"[,;:|\t()\[\]]|\s[-–—=→]+\s", rest))


def clean(text: str) -> str:
    """A line without its bullet or number."""
    match = CROSS.match(text) or BULLET.match(text)
    return (text[match.end():] if match else text).strip()


def remark_of(text: str) -> str:
    """What stands after an address up to the next one, without the words that only join them."""
    return re.sub(r"(?:[\s,;/&+|·•]|\b(?:and|or|и|или|та|und|oder|et|ou|y|o|e|i|lub)\s*$)+$", "", text, flags=re.I)


def is_row(text: str) -> bool:
    """A row of a table: cells apart by tabs, or by lines (not those of a (a|b) group)."""
    return "\t" in text or re.sub(r"\([^()]*\)", "", text).count("|") >= 1


def cells_of(text: str) -> list[tuple[int, int]]:
    cells, start, depth = [], 0, 0
    for at, letter in enumerate(text + "\t"):
        depth = max(0, depth + (letter == "(") - (letter == ")"))
        if letter == "\t" or (letter == "|" and not depth):
            cells.append((start, at))
            start = at + 1
    return cells


def brackets_of(text: str) -> list[tuple[int, int]]:
    """The outer brackets of a line, one after another: (where it opens, where it closes, or the line ends)."""
    found, depth, opened = [], 0, 0
    for match in re.finditer(r"[()]", text):
        if match.group(0) == "(":
            opened, depth = opened if depth else match.start(), depth + 1
        elif depth:
            depth -= 1
            if not depth:
                found.append((opened, match.start()))
    return [*found, (opened, len(text))] if depth else found


def bracket(held: list[tuple[int, int]], at: int) -> tuple[int, int] | None:
    """The one of them that a place stands in."""
    number = bisect_left(held, (at,)) - 1
    return held[number] if number >= 0 and held[number][0] < at < held[number][1] else None


def loose(spot: Spot) -> bool:
    """A bare name of two parts (shop.example): it may as well be a word with a dot in it."""
    return re.fullmatch(r"[\w-]+\.[\w-]+", undecorated(spot.word)) is not None


def covers(lines: list[str], other: str) -> bool:
    """Whether an address of the other line is one of these targets."""
    try:
        return any(verdict.kind == "target" for verdict in [Scope(lines, [], []).decide(read_address(sample(other)))])
    except ValueError:
        return False


def side_of(text: str, spots: list[Spot], out: bool) -> str:
    """The side the line itself says it is on: "out", "in" or "". "Out of scope" with addresses after it in brackets, or
    after a comma, is about those alone; anywhere else it is about the whole line."""
    if is_row(text):
        rest = "".join(text[start:end] + "\t" for start, end in cells_of(text))
        return "out" if OUT.search(rest) or gone(rest) else "in" if any(IN.fullmatch(text[start:end].strip()) for start, end in cells_of(text)) else ""
    before, held = clean(text[:spots[0].start]), brackets_of(text)
    for match in OUT.finditer(text):
        after, lead, around = any(spot.start >= match.end() for spot in spots), text[max(0, match.start() - 9):match.start()].rstrip(), bracket(held, match.start())
        if match.end() <= spots[0].start:
            return "out"
        if any(spot.start < match.end() and match.start() < spot.end for spot in spots):
            continue  # a part of an address: excluded.shop.example
        if around and any(around[0] < spot.start < around[1] for spot in spots):
            continue  # (admin.shop.example is out of scope): about what the brackets hold
        if not after or lead[-1:] not in ",;:-–—":
            return "out"
    if EXCEPT.search(before):
        return "out"
    return "in" if IN.fullmatch(before.strip(" :-–—*_")) else ""


# The sources --------------------------------------------------------------------------------------------------------------
def unmarked(text: str) -> str:
    """A page that was saved or copied as HTML, as the text it shows: cells apart by tabs, what was struck through marked."""
    if text[:1] != "<" or not TAGS.search(text[:5000]):
        return text
    kept, at, low = [], 0, text.lower()
    for match in re.finditer(r"<(script|style|svg|head)\b[^<>]*>", text, re.I):
        end = low.find(f"</{match[1].lower()}", match.end()) if match.start() >= at else -1
        if end > 0:
            kept.append(text[at:match.start()])
            at = end
        if len(kept) > 2000:
            break
    text = re.sub(r"\s+", " ", "".join([*kept, text[at:]]))
    text = re.sub(r"<a\b[^<>]{0,1000}?\bhref\s*=\s*[\"']([^\"'<>]{1,500})[\"'][^<>]*>([^<>]{0,300})</a\s*>", r"[\2](\1)", text, flags=re.I)
    text = re.sub(r"</?(?:s|del|strike)(?:\s[^<>]*)?>", "~~", text, flags=re.I)
    text = re.sub(r"</t[dh]\s*>", "\t", text, flags=re.I)
    text = re.sub(r"</?(?:br|p|div|li|tr|h[1-6]|table|ul|ol|section|article|dl|dt|dd|pre|blockquote)(?:\s[^<>]*)?/?>", "\n", text, flags=re.I)
    return html.unescape(re.sub(r"</?[a-z][\w-]*(?:\s[^<>]*)?/?>", "", text, flags=re.I))


def of_json(data, reader: Reader):
    """A list of assets in JSON of anybody's making: the side by the names of its keys, "in_scope": [...], "eligible": false."""
    names = {"in": "in", "included": "in", "include": "in", "out": "out", "exclude": "out", "excluded": "out"}
    side_of_key = lambda key: names.get(key.casefold()) or {"in": "in", "out": "out"}.get(role_of(key), "")  # noqa: E731

    def walk(node, out, depth=0):
        if depth > 8 or len(reader.targets) + len(reader.exclusions) > MOST:
            return
        if isinstance(node, str):
            if spots_of(plain(node)):
                reader.read(node, out, True)
        elif isinstance(node, list):
            for one in node:
                walk(one, out, depth + 1)
        elif isinstance(node, dict):
            keys = {str(key): value for key, value in node.items()}
            for key, value in keys.items():
                word = word_of(str(value)) if isinstance(value, (bool, str, int)) else ""
                if side_of_key(key) and word in {"yes", "no"}:
                    out = (word == "no") == (side_of_key(key) == "in")
            asset = next((value for key, value in keys.items() if isinstance(value, str) and ADDRESSED.fullmatch(key) and spots_of(plain(value))), "")
            if asset:
                reader.read(asset, out, True, next((value for key, value in keys.items() if isinstance(value, str) and REMARKED.fullmatch(key)), ""))
            for key, value in keys.items():
                if isinstance(value, (list, dict)):
                    walk(value, {"in": False, "out": True}.get(side_of_key(key), out), depth + 1)
    walk(data, False)


ADDRESSED = re.compile(r"(?i)(?:asset|target|host|hostname|domain|url|uri|identifier|asset_?identifier|endpoint|address|website|value|name|scope|cidr|ip)")
REMARKED = re.compile(r"(?i)(?:notes?|instructions?|description|comments?|remarks?)")


def of_text(text: str, reader: Reader):
    """Text line by line. "Out of scope" on a line of its own is a heading over what follows, or, in a table copied cell
    by cell, the word on the address before it. Where both may be meant, an address is out when either says so."""
    rows = []  # ["mark", out, whether it says only that] | ["line", text, begins with an address, its own side, a remark] | ["else"]
    labels = False  # whether words of a table stand between the addresses
    named = cache(lambda text: bool(spots_of(plain(text))))
    lines = tabled(struck([line.strip(" ") for line in unmarked(text).splitlines() if line.strip()]), named)
    signed = any(PLUS.match(line.text) and not line.side and named(line.text) for line in lines)  # "+ this one", "- not that one"
    for line, column, note in lines:
        line = line.strip()
        if signed and not column and re.match(r"[+-]\s+\S", line) and named(line):
            line, column = line[1:].strip(), "in" if line[0] == "+" else "doubt"
        if column == "say":
            reader.say(line)
            continue
        shown = plain(LINK.sub(lambda match: match.group(1) if address_of(match.group(1), True)[0] else match.group(2), line))
        spots, body = spots_of(shown), clean(shown)
        words = body.strip(" :*_#.()0123456789")
        begins = bool(spots) and (is_row(shown) or not LABEL.sub("", clean(shown[:spots[0].start]) + " ").strip(DECOR))
        own = side_of(shown, spots, False) if spots else ""
        if spots and (CROSS.match(shown) or CROSSED.search(shown) or STRUCK.search(line)):
            line, own = STRUCK.sub(lambda match: match[1] or match[3], line), "out"
        elif spots and own != "out" and (column in {"out", "doubt"} or not column and not own and begins and len(spots) == 1 and denied(shown, spots[0])):
            reader.doubt, own = reader.doubt or column != "out", "out"
        own = own or column
        if spots and (begins or own):
            rows.append(["line", line, True, own, note])
            if own and not begins or (own and re.search(r":\s*$", clean(shown[:spots[0].start]))):
                rows.append(["side", own == "out"])  # "Out of scope: a.example": the next lines go on with it
        elif not spots and (pair := PAIR.fullmatch(body)) and role_of(pair[1]) in {"in", "out"} and word_of(pair[2]) in {"yes", "no"}:
            rows.append(["mark", (word_of(pair[2]) == "no") == (role_of(pair[1]) == "in"), True])  # "in_scope: false" under its asset
            labels = True
        elif not spots and GONE.search(words) and heading(GONE.sub("", body)):
            rows.append(["mark", True, True])  # "Retired assets"
        elif not spots and ELSEWHERE.fullmatch(words):
            rows.append(["else"])
        elif OUT.search(words) or (EXCEPT.search(words) and (body.rstrip(" *_").endswith(":") or len(words.split()) < 7)):
            rows.append(["mark", True, bool(PURE_OUT.fullmatch(words))])
            # "Everything is out of scope except:" may mean either: taken for out of scope, and said.
            reader.doubt = reader.doubt or bool(IN.search(words) or OUT.search(words)) and bool(EXCEPT.search(OUT.sub(" ", words)))
            if not heading(body):
                rows.append(["line", line, False, "out", note])  # a sentence that says it: its own words count too
        elif IN.fullmatch(words):
            rows.append(["mark", False, True])
        elif LABEL.fullmatch(words + " "):
            labels = True
        else:
            rows.append(["line", line, bool(spots) and begins, "", note])
    addresses = [at for at, row in enumerate(rows) if row[0] == "line" and row[2] and not row[3]]
    pure = [at for at, row in enumerate(rows) if row[0] == "mark" and row[2]]
    # Cell by cell: each address has its own word after it, before the next address.
    counts = [bisect_left(pure, end) - bisect_left(pure, start) for start, end in zip(addresses, [*addresses[1:], len(rows)])]
    cells = bool(addresses and pure) and pure[0] > addresses[0] and all(counts)
    certain = cells and (len(addresses) >= 3 and set(counts) == {1} or labels)
    # One address, and a heading over the words that follow, are no cells.
    in_cells = set(addresses) if cells and (len(addresses) > 1 or labels) else set()
    side, listed = False, False
    for at, row in enumerate(rows):
        if row[0] == "side":
            side, listed = row[1], not row[1]
        elif row[0] == "mark":
            side, listed = row[1], not row[1]
        elif row[0] == "else":  # links, contacts: what stands under it is neither to be tested nor closed
            side, listed = None, False
        elif side is None and not row[3]:
            reader.leave(clean(row[1]), "words")
        else:
            out = side
            if at in in_cells:
                after = rows[pure[bisect_left(pure, at)]][1]
                out = after if certain else side or after
                reader.doubt = reader.doubt or not certain
            reader.read(row[1], row[3] == "out" or (bool(out) and row[3] != "in"), listed, row[4])


def struck(lines: list[str]) -> list[str]:
    """The lines, with an address that was struck through among others on a line of its own."""
    apart = []
    for line in lines:
        found = list(STRUCK.finditer(line)) if "~~" in line or "<" in line else []
        rest = STRUCK.sub(" ", line)
        if found and spots_of(plain(rest)):
            apart += [rest, *(match[0] for match in found)]
        else:
            apart.append(line)
    return apart


def heading(line: str) -> bool:
    """Whether a line that says "out of scope" only tells what follows: it says nothing else, or ends in a colon."""
    return line.rstrip(" *_").endswith(":") or not re.sub(rf"\b{THINGS}\b", "", EXCEPT.sub("", OUT.sub("", line)), flags=re.I).strip(DECOR + "#()0123456789!")


def of_table(text: str) -> list[Given] | None:
    """HackerOne's table of a program's scope; None for text that is no such table."""
    head = text.split("\n", 1)[0].lower()
    mark = next((mark for mark in ",\t;" if {"identifier", "asset_type"} <= {cell.strip(' "\r') for cell in head.split(mark)}), None)
    if mark is None:
        return None
    given = []
    try:
        rows = csv.reader(io.StringIO(text), delimiter=mark, strict=True)
        names = [str(name).strip().lower() for name in next(rows)]
        for row in rows:
            cells = dict(zip(names, row))
            # Only a clear yes is one: an empty cell or a word of another spreadsheet's language is not.
            out = "eligible_for_submission" in names and cells.get("eligible_for_submission", "").strip().lower() not in YES
            given.append(Given(out, cells.get("identifier", "").strip(), cells.get("asset_type", ""), cells.get("instruction", "")))
    except csv.Error:
        raise ValueError("programImportBroken") from None  # a quote left open would swallow the rows after it
    return given


STARS = (r".*\.", r".+\.", r"[\S]*\.", r"\S*\.", r"\S+\.")
MAYBE = tuple(f"({part}{star})?" for part in ("", "?:") for star in (r".*\.", r".+\."))
ANY_FILE = frozenset(("", "^", "/", "^/", ".*", "^.*", "/.*", "^/.*", r"^[\S]*", r"^/[\S]*", ".*$", "^.*$", "/.*$", "^/.*$", r"^[\S]*$", r"^/[\S]*$"))


def burp_hosts(text: str) -> tuple[list[str], bool]:
    """(the names a pattern of Burp's stands for, whether they are all of it): a pattern with no ends matches anywhere
    in a name, and a star or a choice may be written so that no line says it."""
    if network_of(text):
        return [text], True
    found, whole = [], text.startswith("^") and text.endswith("$")
    for body in expand(text.removeprefix("^").removesuffix("$")):
        maybe, star = next((head for head in MAYBE if body.startswith(head)), ""), next((head for head in STARS if body.startswith(head)), "")
        name = body[len(maybe or star):].replace(r"\.", ".").replace(r"\-", "-")
        if not HOST.fullmatch(name) or "*" in name:
            return [], False
        found += [name, "*." + name] if maybe else ["*." + name if star else name]
    return found, whole or (text.endswith("$") and all(name.startswith("*.") for name in found))


def burp_page(text: str) -> tuple[str | None, bool]:
    """(the page a file pattern stands for: "" for any, None when no line says it; whether that is all of it)."""
    if text in ANY_FILE:
        return "", True
    exact, page = text.endswith("$") and not text.endswith(".*$"), re.sub(r"\.\*\$?$", "", text)
    page = page.removeprefix("^").removesuffix("$").replace(r"\.", ".").replace(r"\-", "-").replace(r"\/", "/")
    if not page.startswith("/") or re.search(r"[\\^$*+?{}\[\]|()]", page):
        return None, False
    return page if exact else page + "*", text.startswith("^")


def of_burp(scope: dict, reader: Reader):
    """The target scope of a Burp project file, of either kind: prefixes, or patterns for each part of an address. A
    target is taken as it is said or narrower; an exclusion as it is said or wider, over any protocol."""
    for where, out in (("include", False), ("exclude", True)):
        merged: dict = {}  # (host, page) -> how it is reached: HackerOne writes each host twice, for http and for https
        for row in scope.get(where) if isinstance(scope.get(where), list) else []:
            if not isinstance(row, dict) or row.get("enabled") is False:
                continue
            host, file, port = (str(row.get(key) or "").strip() for key in ("host", "file", "port"))
            if "prefix" in row:
                of_prefix(str(row["prefix"] or "").strip(), out, bool(row.get("include_subdomains")), reader)
                continue
            shown = " ".join(part for part in (host or ".*", port, file) if part)
            (hosts, all_hosts), (page, all_pages) = burp_hosts(host), burp_page(file)
            ports = re.fullmatch(r"\^?(?:\((?:\?:)?)?(\d+(?:\|\d+)*)\)?\$?", port)
            if out:
                if not hosts or page is None:
                    reader.look(shown, "pattern")
                    continue
                for name in hosts:
                    for number in ports.group(1).split("|") if ports else [""]:
                        port = "" if number in {"", "80", "443"} else f":{number}"
                        reader.exclusions.append((name + port + page, ""))
                if not all_hosts or not all_pages:
                    reader.look(shown, "pattern")  # it says more than the line that was made of it
                continue
            if not hosts or page is None or (port and not ports) or (file.endswith("$") and file not in ANY_FILE):
                reader.leave(shown, "pattern")
                continue
            protocol = str(row.get("protocol") or "any").lower()
            for name in hosts:
                merged.setdefault((name, page), set()).update({(protocol, int(number)) for number in ports.group(1).split("|")} if ports else {(protocol, 0)})
        for (name, page), ways in merged.items():
            if ("any", 0) in ways or {("http", 80), ("https", 443)} <= ways or {("http", 0), ("https", 0)} <= ways:
                lines = [name + page]
            else:
                lines = [(f"{protocol}://" if protocol in WEB else "") + name + ("" if port in {0, WEB.get(protocol)} else f":{port}") + (page or ("/" if protocol in WEB else ""))
                         for protocol, port in sorted(ways)]
            for line in lines:
                line, why = address_of(line, False)
                reader.targets.append((line, "")) if line else reader.leave(name + page, why)


def of_prefix(prefix: str, out: bool, under: bool, reader: Reader):
    """A line of Burp's simple scope: everything that begins with these letters."""
    found = SCHEMED.match(prefix)
    scheme, rest = (found.group(0), prefix[found.end():]) if found else ("", prefix)
    host, slash, page = rest.partition("/")
    for star in ("", "*.") if under else ("",):
        line, why = address_of(("" if out else scheme) + star + host + slash + (page + "*" if page else ""), out)
        if line:
            (reader.exclusions if out else reader.targets).append((line, ""))
        else:
            (reader.look if out else reader.leave)(prefix, why)


def rows_of(platform: str, row: dict) -> list[Given]:
    """What a program of a public list names."""
    text, kind, note = FIELDS[platform]
    given = []
    for where, out in (("in_scope", False), ("out_of_scope", True)):
        for one in (row.get("targets") or {}).get(where) or []:
            address, remark = str(one.get(text) or "").strip(), str(one.get(note) or "") if note else ""
            if platform == "bugcrowd" and not spots_of(plain(address)) and spots_of(plain(str(one.get("uri") or ""))):
                address, remark = str(one["uri"]), address
            given.append(Given(out, address, str(one.get(kind) or ""), "" if remark == address else re.sub(r"^[#>\s]+", "", remark)))
    return given


def of_rows(given: list[Given], reader: Reader):
    """Rows that say their side and their kind. An app that is out of scope is left out as well, unless it reads as an
    address: that is closed whatever the platform calls it."""
    for one in given:
        kind, text = KINDS.get(one.kind.strip().lower(), ""), one.text.replace("\n", " ").strip()
        if not text:
            continue
        if kind and (not one.out or not any(line for spot in spots_of(networks_said(plain(text), True)) for line, _why in spot.wide)):
            reader.leave(text, kind)
        else:
            reader.read(text, one.out, True, one.note)


# What becomes of it ---------------------------------------------------------------------------------------------------------
def sample(line: str) -> str:
    """One address of those a line of a program names."""
    text = one_of(line)
    return text if "://" in text or rule_nets(line) else "https://" + text


def ends(host: str) -> list[str]:
    """api.shop.example, shop.example, example"""
    labels = host.split(".")
    return [".".join(labels[at:]) for at in range(len(labels))]


def reaches_past(target, rule) -> bool:
    """Whether a target has, or may have, something in common with an exclusion and more than that, so that the
    exclusion is an exception to it. False: it lies all within what the exclusion closes, or has nothing to do with it."""
    name, top = rule.top, target.top
    if target.pattern and name != top and name.endswith("." + top):
        return True  # *.shop.example over dev.shop.example
    if rule.pattern or rule.path is None:  # all that is under a name
        if top != name and not top.endswith("." + name):
            return False
        if target.pattern and rule.pattern and not (rule.host.startswith("*.") and rule.host.count("*") == 1):
            return True  # dev*.shop.example beside *-api.shop.example: a name may be both
        same = target.host == rule.host
    else:  # one site, or a page of it: a star is not the name itself
        if target.pattern or target.name not in {name, "www." + name}:
            return False
        same = target.name == name
    if rule.port is not None and target.port != rule.port:
        return target.port is None  # it may be that port as well as any other
    whole = target.path in {None, "/"}
    if rule.path in {None, "/"}:
        return same and whole and target.port is None
    return whole or rule.path.rstrip("/") == target.path.rstrip("/") and (same or not target.pattern) or target.under(rule.path)


class Targets:
    """The targets of a program, read once: which of them an exclusion closes, and whether it does more than that."""

    def __init__(self, lines):
        self.scope = Scope(lines, [], [])
        self.nets = [rule for rule in self.scope.targets if rule.nets]
        self.under: dict[str, list] = {}  # a name -> (line, its rule, one address of it) of those at or below it
        for rule in self.scope.targets:
            address = None if rule.nets else read_address(sample(rule.text))
            for name in {end for host in address.hosts if isinstance(host, str) for end in ends(host)} if address else ():
                self.under.setdefault(name, []).append((rule.text, rule, address))

    def closed_by(self, line: str) -> list[str]:
        rule = read_rule(line, wide=True)
        if rule.nets:
            return [] if rule.path is not None else [mine.text for mine in self.nets if rule.port in {None, mine.port} and all(
                any(net.version == other.version and net.subnet_of(other) for other in rule.nets) for net in mine.nets)]
        return [text for text, _rule, address in self.under.get(rule.top, []) if any(rule.holds(host, address, out=True) for host in address.hosts)]

    def is_one(self, name: str) -> bool:
        """Whether the host of this name is a target, on whatever port or page: by its name, or by where it may lead."""
        return bool(self.nets) or any(rule.names(name) for end in ends(name) for _text, rule, _address in self.under.get(end, []))

    def idle(self, line: str) -> bool:
        """Whether nothing but the listed targets it closes would be open without the exclusion: they are all there is of
        it, "everything else of shop.example is out of scope". Never where a target is a network: any name may lead there."""
        rule = read_rule(line, wide=True)
        return not rule.nets and not self.nets and not any(reaches_past(target, rule) for target in self.scope.targets)


def settled(reader: Reader, targets=(), exclusions=()) -> dict:
    """The lines to add to a program that has these already: {"targets", "exclusions": [{"rule", "note"}], "words": the
    rules in words, "watch": what is out of scope and is said by no line, "left": what made no target [{"text", "why"}],
    "closed": [{"target", "by": the exclusion over it}], "doubt": whether it was unsure which side some were on}."""
    have = {"targets": {line.lower() for line in targets}, "exclusions": {line.lower() for line in exclusions}}
    found = {"targets": [], "exclusions": [], "closed": []}
    shut = {line.lower() for line, _note in reader.exclusions}
    for line, note in reader.targets:
        if line.lower() in shut:
            found["closed"].append({"target": line, "by": line})  # named on both sides: it is no target
        elif line.lower() not in have["targets"] and len(found["targets"]) < MOST:
            have["targets"].add(line.lower())
            found["targets"].append({"rule": line, "note": note})
    mine = Targets([*targets, *(row["rule"] for row in found["targets"])])
    kept = []
    for line, note, sure in [*((line, note, True) for line, note in reader.exclusions), *((line, note, False) for line, note in reader.maybe)]:
        rule = read_rule(line, wide=True)
        others = [target for target in mine.closed_by(line) if target.lower() != line.lower()]
        if others and not sure:
            reader.look(line, "sentence")  # a sentence names it, and it would close a target: the user decides
            continue
        if others and rule.name and rule.path is None and rule.port is None and not mine.is_one(rule.name) and not set(others) & set(mine.closed_by(f"https://{line}/")):
            line = f"https://{line}/"  # the name alone is meant: what is under it is listed as a target
        elif others and mine.idle(line):
            reader.leave(line, "closed")  # nothing but the listed targets is open there, with it or without
            continue
        if line.lower() not in have["exclusions"] and len(kept) < MOST:
            have["exclusions"].add(line.lower())
            kept.append({"rule": line, "note": note})
    found["exclusions"] = kept
    for line in [*exclusions, *(row["rule"] for row in kept)]:
        found["closed"] += [{"target": target, "by": line} for target in mine.closed_by(line)][:MOST - len(found["closed"])]
    return {**found, "words": reader.words, "watch": reader.watch, "left": reader.left, "doubt": reader.doubt}


def text_of(path) -> str:
    """The text of a file the user chose, in whatever a spreadsheet or a browser saved it."""
    if Path(path).stat().st_size > MOST_TEXT:
        raise ValueError("programImportLarge")
    data = Path(path).read_bytes()
    if data[:2] in {b"\xff\xfe", b"\xfe\xff"}:
        return data.decode("utf-16", errors="replace")
    for code in ("utf-8-sig", locale.getpreferredencoding(False), "cp1252"):
        try:
            return data.decode(code)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("latin-1")


def read(text, targets=(), exclusions=()) -> dict:
    """What a text or the content of a file gives (settled())."""
    text, reader, data = str(text or "").lstrip("\ufeff \t\r\n"), Reader(), None
    if text[:1] in {"{", "["}:
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            data = None  # text that begins with a bracket
    table = None if data is not None else of_table(text)
    if isinstance(data, dict):
        scope = data["target"].get("scope") if isinstance(data.get("target"), dict) else None
        if isinstance(scope, dict) and {"include", "exclude"} & set(scope):
            of_burp(scope, reader)
        else:
            of_json(data, reader)
    elif isinstance(data, list):
        of_json(data, reader)
    elif table is not None:
        of_rows(table, reader)
    elif data is None:
        if len(text) > MOST_FREE:
            raise ValueError("programImportLarge")
        of_text(text, reader)
    return settled(reader, targets, exclusions)


# The public lists ------------------------------------------------------------------------------------------------------------
def link_of(platform: str, row: dict) -> str:
    link = str(row.get("url") or "").split("?")[0]
    return f"https://yeswehack.com/programs/{row['id']}" if platform == "yeswehack" and not link and row.get("id") else link


def read_program(platform: str, row: dict, targets=(), exclusions=()) -> dict:
    """A program of a public list: settled(), and what else the list says of it."""
    reader = Reader()
    of_rows(rows_of(platform, row), reader)
    disclosure = {True: "coordinated", False: "forbidden"}.get(row.get("allows_disclosure"), "unknown")
    return {**settled(reader, targets, exclusions), "name": str(row.get("name") or "").strip()[:120], "platform": platform, "link": link_of(platform, row),
            "safe_harbor": row.get("safe_harbor") if row.get("safe_harbor") in {"full", "partial"} else "unknown", "disclosure": disclosure}


def find(platform: str, rows: list[dict], name: str) -> list[dict]:
    """The programs of a list by a part of the name, the short name or the address, the closest first: {"key" (its
    address, for the one the user picks), "name", "link", "targets", "exclusions" (how many)}."""
    asked = " ".join(str(name or "").split()).casefold().split("?")[0].rstrip("/")
    if not asked:
        return []
    found = []
    for row in rows:
        names = [str(row.get(key) or "").strip().casefold() for key in ("name", "handle", "company_handle", "id")] + [link_of(platform, row).casefold().removesuffix("/detail")]
        rank = 0 if asked in names else 1 if any(one.startswith(asked) for one in names[:-1]) else 2 if any(asked in one for one in names[:-1]) else 3
        if rank < 3:
            count = {where: len((row.get("targets") or {}).get(where) or []) for where in ("in_scope", "out_of_scope")}
            found.append((rank, names[0], {"key": link_of(platform, row), "name": str(row.get("name") or ""), "link": link_of(platform, row), "targets": count["in_scope"], "exclusions": count["out_of_scope"]}))
    return [row for _rank, _name, row in sorted(found, key=lambda one: one[:2])[:12]]


def listing(platform: str, folder, source=SOURCE) -> list[dict]:
    """A public list whole: downloaded when there is no copy of the last hour. Without the network an older copy will do."""
    name = {key: key for key in FIELDS}[platform]
    path = Path(folder) / f"{name}.json.gz"
    if path.is_file() and time.time() - path.stat().st_mtime < FRESH:
        return kept_copy(path)
    try:
        data = download(f"{source}{name}_data.json")
        rows = json.loads(data)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("programListAnswer")
    except ValueError as exc:
        if path.is_file():
            return kept_copy(path)
        raise ValueError(str(exc) if str(exc) == "programListAway" else "programListAnswer") from None
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.write_bytes(gzip.compress(data, 5))
    fresh.replace(path)
    return rows


def kept_copy(path: Path) -> list[dict]:
    return json.loads(gzip.decompress(path.read_bytes()))


def loaded_at(platform: str, folder) -> str:
    """When the copy that listing() gives was downloaded."""
    path = Path(folder) / f"{platform}.json.gz"
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds") if path.is_file() else ""


def download(address: str) -> bytes:
    import httpx
    data = bytearray()
    try:
        with httpx.stream("GET", address, timeout=60, follow_redirects=False, headers={"User-Agent": "workroom-agent"}) as response:
            if response.status_code != 200:
                raise ValueError("programListAnswer")
            for part in response.iter_bytes():
                data += part
                if len(data) > MOST_BYTES:
                    raise ValueError("programListAnswer")
    except httpx.HTTPError:
        raise ValueError("programListAway") from None
    return bytes(data)
