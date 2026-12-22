"""What may be tested, taken from what a platform gives: text copied from its page, HackerOne's table (CSV), a Burp
Suite project file, or a program of the public lists of github.com/arkadiyt/bounty-targets-data.

What comes out are lines of a program (program_scope.read_rule), shown to the user before they are added. An address
let through by mistake is somebody else's server, so nothing is made wider than it was written: what is not surely an
address is told and left out, and so is a pattern that cannot be said exactly. What is out of scope is read the wide
way, as the program reads it, unless that would close what the same program lets test.

Only listing() goes out, to GitHub and at the user's press; the name they look for stays on this computer.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import gzip
import io
import json
from pathlib import Path
import re
import time
from typing import NamedTuple

from .program_scope import PORTS, WEB, Scope, one_of, read as read_address, read_rule, rule_nets

MOST, NOTE, EXPANDED, WORDS, FRESH = 5000, 160, 200, 60, 3600
MOST_TEXT, MOST_BYTES, LINE = 30_000_000, 80_000_000, 2000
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
# com.example.shop is an app's name: a domain read from its end. The last part is then no domain's.
REVERSED = frozenset("com org net io co de fr uk app me tv ru cn jp br in eu us ch se nl it es pl ee id air".split())
ENDINGS = frozenset("com org net info biz app dev cloud online site shop store xyz tech live club pro edu gov mil int name mobi test example local internal".split())
FILES = frozenset("php js html htm txt json xml exe apk ipa pdf css csv yml yaml asp aspx jsp".split())

BULLET = re.compile(r"(?:[\s•·‣◦▪●○■□►▶→>✓✔✗✘☐☑]+|[-–—]\s+|\*\s+|#{1,6}\s+|\d{1,3}[.)]\s+)+")
LINK = re.compile(r"\[([^\[\]\n]{0,300})\]\(<?([^\s()<>]{1,500})>?[^()\n]{0,100}\)")
# Words of a platform's table that may stand before an address and say nothing of it.
LABEL = re.compile(r"(?:(?:critical|high|medium|low|none|url|(?:sub)?domains?|wildcard|cidr|ip(?: (?:address|range))?|web(?:site| ?app(?:lication)?)?|api|network|other|assets?|targets?|"
                   r"endpoint|host|tier ?\d|p[1-5]|in[ -]scope|out[ -]of[ -]scope|eligible|ineligible|bounty|\$+)(?=$|[\s:|,-])[\s:|,-]*)+", re.I)
SPAN = re.compile(r"((?:\d{1,3}\.){3}\d{1,3}(?:\s*[-–]\s*(?:\d{1,3}\.){3}\d{1,3}|[-–]\d{1,3}))(?=$|[\s,;(])")
GROUP = re.compile(r"\((?:\?:)?([^()|\s]+(?:\|[^()|\s]+)+)\)")
BETWEEN = re.compile(r"\s*[,;]\s*|\s+(?:and|и|та|und|et|y|e|i|&)\s+|\s+")
OUT = re.compile(r"out[ -]of[ -]scope|(?:not|never|n[’']t|no longer)\s+(?:\w+\s+){0,2}in[ -]scope|!exclude|\bexclu(?:ded?|sions?)\b|\bdo not test\b"
                 r"|вне (?:области|скоупа|рамок|программы)|исключен|не входит|поза (?:межами|областю|скоупом)|винят|не входить|außerhalb|ausgeschlossen|ausschl[uü]ss|ausnahmen"
                 r"|hors (?:du )?(?:périmètre|scope|champ)|exclus|fuera de(?:l)? alcance|excluid|exclusiones|fora d[oe] (?:escopo|âmbito)|exclusões|exclu[ií]d|poza zakresem|wykluczon|wykluczeni"
                 r"|ngoài phạm vi|loại trừ|范围外|不在.{0,6}范围|排除|범위 ?(?:외|밖)|제외|خارج النطاق|مستثن|दायरे से बाहर|আওতার বাইরে|পরিধির বাইরে|دائرہ کار سے باہر", re.I)
IN = re.compile(r"(?:the )?(?:in[ -]scope|scope|targets?|assets?|domains?)(?: (?:targets?|assets?|domains?|items?))?(?: in scope)?"
                r"|в (?:области|скоупе|рамках)|цели|цілі|в межах|im (?:scope|umfang)|ziele|(?:dans le )?périmètre|cibles|(?:dentro del? )?alcance|objetivos|(?:dentro do )?escopo|alvos"
                r"|(?:w )?zakres(?:ie)?|cele|(?:trong )?phạm vi|mục tiêu|(?:测试)?范围内?|目标|범위 ?내?|대상|ضمن النطاق|النطاق|الأهداف", re.I)


class Given(NamedTuple):
    """One thing a source names: whether it is out of scope, its text, the source's own word for its kind, a remark."""
    out: bool
    text: str
    kind: str = ""
    note: str = ""


# One address -----------------------------------------------------------------------------------------------------------
def expand(text: str) -> list[str]:
    """shop.(example|test) written out; nothing when that is more than anybody would write."""
    found = [text]
    while found and GROUP.search(found[0]):
        found = [text[:match.start()] + part + text[match.end():] for text in found if (match := GROUP.search(text)) for part in match.group(1).split("|")]
        if len(found) > EXPANDED:
            return []
    return found


def bare(token: str) -> str:
    """A word without what the text around it left on it, and written plainly (example[.]com, hxxps://)."""
    token = re.sub(r"[\[(]\.[\])]", ".", token).strip("`'\"“”„«»<>").rstrip(".,;:!`'\"“”»>")
    for opening, closing in ("()", "[]"):
        while token.endswith(closing) and token.count(opening) < token.count(closing):
            token = token[:-1]
    return re.sub(r"^hxxp", "http", token, flags=re.I)


def rule_of(token: str, out: bool) -> tuple[str, str]:
    """(the line of a program an address makes, "") or ("", why it makes none)."""
    text = bare(token)
    if text and not re.sub(r"[█▇▆▅▄■*xX.\s-]", "", text) and "█" in text:
        return "", "hidden"
    scheme, slashes, rest = text.partition("://")
    if slashes and scheme.lower() not in WEB:  # sftp://files.example:2022 is a port of that host
        host = rest.split("/", 1)[0].rpartition("@")[2]
        known = PORTS.get(scheme.lower())
        text, slashes = host if re.search(r":\d+$", host) or not known else f"{host}:{known}", ""
    text = re.split(r"[?#]", text, maxsplit=1)[0]
    head, slash, page = (rest if slashes else text).partition("/")
    head, page = head.lower(), re.split(r"[?#]", page, maxsplit=1)[0]
    text = (scheme.lower() + "://" if slashes else "") + head + slash + page
    if page and head in SHELVES:
        return "", SHELVES[head]
    labels = head.split(":")[0].split(".")
    if not slashes and not slash:
        if labels[0] in REVERSED and len(labels) > 1 and len(labels[-1]) > 2 and labels[-1] not in ENDINGS:
            return "", "app"
        if len(labels) == 2 and labels[-1] in FILES:
            return "", "words"
    try:
        rule = read_rule(text, wide=out)
    except ValueError as exc:
        return "", "wide" if str(exc) == "programRuleWide" else "pattern" if "*" in text and "." in text else "words"
    if not rule.nets and len(labels[-1].strip("[]")) < 2:
        return "", "words"
    return text, ""


def told(text: str) -> str:
    """What is said of an address, as the remark of its line."""
    text = " ".join(LINK.sub(r"\1", str(text or "")).replace("`", "").split()).strip(" \t-–—:,;|#>*")
    if text.startswith("(") and text.endswith(")") and text.count("(") == 1:
        text = text[1:-1].strip()
    if OUT.sub("", text).strip(" .()").lower() in {"", "is", "are"}:
        return ""
    return text if len(text) <= NOTE else text[:NOTE - 1].rstrip() + "…"


def pieces(text: str, out: bool) -> list[tuple[str, str, str]]:
    """The addresses a line begins with, each (line of a program, remark, "") or ("", the address as it stood, why it
    makes no line). Nothing for a line that begins with words: an address inside a sentence may mean anything."""
    text = LINK.sub(lambda match: match.group(1) if rule_of(match.group(1), True)[0] else match.group(2), text[:LINE]).strip()
    if "\t" in text or text.count("|") > text.count("("):  # a row of a table: the first cell with an address
        for cell in re.split(r"[\t|]", text):
            if rule_of(cell.strip(), out)[0]:
                return [(rule_of(cell.strip(), out)[0], "", "")]
    text = LABEL.sub("", BULLET.sub("", text, count=1) if BULLET.match(text) else text, count=1) if LABEL.match(BULLET.sub("", text, count=1) if BULLET.match(text) else text) \
        else BULLET.sub("", text, count=1) if BULLET.match(text) else text
    span = SPAN.match(text)
    if span and rule_of(span.group(1), out)[0]:
        return [(span.group(1), told(text[span.end():]), "")]
    several = [part for part in BETWEEN.split(text) if part]
    if len(several) > 1 and all(rule_of(part, out)[0] for part in several):
        return [(rule_of(part, out)[0], "", "") for part in several]
    word = re.match(r"\S+", text)
    if not word:
        return []
    names, remark = expand(word.group(0)), told(text[word.end():])
    if not names:
        return [("", word.group(0)[:200], "pattern")]
    made = [(name, *rule_of(name, out)) for name in names]
    if all(why == "words" for _name, _line, why in made):
        return []
    return [(line, remark, "") if line else ("", bare(name)[:200], why) for name, line, why in made]


# The sources --------------------------------------------------------------------------------------------------------------
def of_text(text: str) -> list[Given]:
    """Text line by line. "Out of scope" on a line of its own is a heading over what follows, or, in a table copied
    cell by cell, the last word on the address before it."""
    rows = []  # ("mark", out) | ("line", text, out as the line itself says or None)
    for line in text.splitlines():
        line = line.strip()[:LINE]
        if not line:
            continue
        clean = BULLET.sub("", line, count=1) if BULLET.match(line) else line
        has = bool(pieces(line, True))
        if not has and len(clean) <= 80 and OUT.search(clean) and not re.search(r"\w\.\w", clean):
            rows.append(("mark", True))
        elif not has and IN.fullmatch(clean.strip(" :*_()0123456789")):
            rows.append(("mark", False))
        elif has or not LABEL.fullmatch(clean + " "):
            rows.append(("line", line, True if has and OUT.search(line) else None))
    lines, marks = [at for at, row in enumerate(rows) if row[0] == "line"], [at for at, row in enumerate(rows) if row[0] == "mark"]
    after = bool(lines and marks) and marks[0] > lines[0] and marks[-1] > lines[-1]
    given, out, waiting = [], False, []
    for row in rows:
        if row[0] == "mark":
            out = row[1]
            if after:
                given, waiting = given + [Given(out if one.out is None else one.out, one.text) for one in waiting], []
        elif after:
            waiting.append(Given(row[2], row[1]))
        else:
            given.append(Given(out if row[2] is None else row[2], row[1]))
    return given


def of_table(text: str) -> list[Given] | None:
    """HackerOne's table of a program's scope; None for text that is no such table."""
    head = text.split("\n", 1)[0].lower()
    mark = next((mark for mark in ",\t;" if {"identifier", "asset_type"} <= {cell.strip(' "\r') for cell in head.split(mark)}), None)
    if mark is None:
        return None
    given = []
    try:
        for row in csv.DictReader(io.StringIO(text), delimiter=mark):
            row = {str(key or "").strip().lower(): str(value or "") for key, value in row.items() if not isinstance(value, list)}
            given.append(Given(row.get("eligible_for_submission", "").strip().lower() in {"false", "no", "0"}, row.get("identifier", "").strip(), row.get("asset_type", ""), row.get("instruction", "")))
    except csv.Error:
        pass  # what could be read of a damaged table is shown
    return given


ANY_FILE = {"", "^", "/", "^/", ".*", "^.*", "/.*", "^/.*", r"^[\S]*", r"^/[\S]*"}
STARS = (r".*\.", r".+\.", r"[\S]*\.", r"\S*\.", r"\S+\.")
MAYBE = tuple(f"({part}{star})?" for part in ("", "?:") for star in (r".*\.", r".+\."))


def burp_hosts(text: str) -> list[str]:
    """The names a pattern of Burp's stands for, exactly or fewer; nothing for one that cannot be said by names."""
    try:
        if rule_nets(text):
            return [text]
    except ValueError:
        return []
    found = []
    for body in expand(text.removeprefix("^").removesuffix("$")):
        maybe, star = next((head for head in MAYBE if body.startswith(head)), ""), next((head for head in STARS if body.startswith(head)), "")
        name = body[len(maybe or star):].replace(r"\.", ".").replace(r"\-", "-")
        if not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+", name):
            return []
        found += [name, "*." + name] if maybe else ["*." + name if star else name]
    return found


def burp_page(text: str, out: bool) -> str | None:
    """The page a file pattern stands for: "" for any, None when it cannot be said."""
    if text.removesuffix("$") in ANY_FILE:
        return ""
    exact, open_end = text.endswith("$") and not text.endswith(".*$"), re.sub(r"\.\*\$?$", "", text)
    page = open_end.removeprefix("^").removesuffix("$").replace(r"\.", ".").replace(r"\-", "-").replace(r"\/", "/")
    if not page.startswith("/") or re.search(r"[\\^$*+?{}\[\]|()]", page) or (exact and not out):
        return None
    return page if exact else page + "*"


def of_burp(scope: dict) -> list[Given]:
    """The target scope of a Burp project file, of either kind: prefixes, or patterns for each part of an address."""
    given = []
    for where, out in (("include", False), ("exclude", True)):
        merged: dict = {}  # (host, page) -> how it is reached: HackerOne writes each host twice, for http and for https
        for row in scope.get(where) if isinstance(scope.get(where), list) else []:
            if not isinstance(row, dict) or row.get("enabled") is False:
                continue
            if "prefix" in row:
                prefix = str(row["prefix"] or "").strip()
                scheme, slashes, rest = prefix.rpartition("://")
                host, slash, page = rest.partition("/")
                line = scheme + slashes + "{}" + host + (slash + page + ("*" if page else "") if slash else "")
                given += [Given(out, line.format(star)) for star in ("", "*.")[:2 if row.get("include_subdomains") else 1]]
                continue
            host, page = str(row.get("host") or "").strip(), burp_page(str(row.get("file") or "").strip(), out)
            ports = re.fullmatch(r"\^?(?:\((?:\?:)?)?(\d+(?:\|\d+)*)\)?\$?", str(row.get("port") or "").strip())
            hosts = burp_hosts(host)
            if not hosts or page is None or (row.get("port") and not ports):
                given.append(Given(out, " ".join(part for part in (host or ".*", str(row.get("port") or ""), str(row.get("file") or "")) if part), "burp"))
                continue
            protocol = str(row.get("protocol") or "any").lower()
            for name in hosts:
                merged.setdefault((name, page), set()).update((protocol, int(port)) for port in ports.group(1).split("|")) if ports else merged.setdefault((name, page), set()).add((protocol, 0))
        for (name, page), ways in merged.items():
            if ("any", 0) in ways or {("http", 80), ("https", 443)} <= ways or {("http", 0), ("https", 0)} <= ways:
                given.append(Given(out, name + page))
                continue
            for protocol, port in sorted(ways):
                usual = port in {0, WEB.get(protocol)}
                given.append(Given(out, (f"{protocol}://" if protocol in WEB else "") + name + ("" if usual else f":{port}") + (page or ("/" if protocol in WEB else ""))))
    return given


def rows_of(platform: str, row: dict) -> list[Given]:
    """What a program of a public list names."""
    text, kind, note = FIELDS[platform]
    given = []
    for where, out in (("in_scope", False), ("out_of_scope", True)):
        for one in (row.get("targets") or {}).get(where) or []:
            address, remark = str(one.get(text) or "").strip(), str(one.get(note) or "") if note else ""
            if platform == "bugcrowd" and not pieces(address, out) and pieces(str(one.get("uri") or ""), out):
                address, remark = str(one["uri"]), address
            given.append(Given(out, address, str(one.get(kind) or ""), "" if remark == address else re.sub(r"^[#>\s]+", "", remark)))
    return given


# What becomes of it ---------------------------------------------------------------------------------------------------------
def sample(line: str) -> str:
    """One address of those a line of a program names."""
    text = one_of(line)
    return text if "://" in text or rule_nets(line) else "https://" + text


def ends(host: str) -> list[str]:
    """api.shop.example, shop.example, example"""
    labels = host.split(".")
    return [".".join(labels[at:]) for at in range(len(labels))]


def root(line: str) -> str:
    """The name at or below which everything lies that a line about names may cover."""
    host = line.split("://")[-1].split("/")[0].split(":")[0]
    return str(read_address("https://" + (host.rpartition("*")[2].partition(".")[2] if "*" in host else host)).hosts[0])


class Targets:
    """The targets of a program, read once: which of them an exclusion closes, and whether it is about any of them."""

    def __init__(self, lines):
        self.scope = Scope(lines, [], [])
        self.nets = [rule for rule in self.scope.targets if rule.nets]
        self.under: dict[str, list] = {}  # a name -> (line, one address of it) of those at or below it
        for rule in self.scope.targets:
            address = None if rule.nets else read_address(sample(rule.text))
            for name in {end for host in address.hosts if isinstance(host, str) for end in ends(host)} if address else ():
                self.under.setdefault(name, []).append((rule.text, address))

    def closed_by(self, line: str) -> list[str]:
        rule = read_rule(line, wide=True)
        if rule.nets:
            return [] if rule.path is not None else [mine.text for mine in self.nets if rule.port in {None, mine.port} and all(
                any(net.version == other.version and net.subnet_of(other) for other in rule.nets) for net in mine.nets)]
        return [text for text, address in self.under.get(root(line), []) if any(rule.holds(host, address, out=True) for host in address.hosts)]

    def has(self, line: str) -> bool:
        """Whether something else that the line names is a target too: leaving it out would open that."""
        nets = read_rule(line, wide=True).nets
        if nets:
            return any(net.version == other.version and net.overlaps(other) and not other.subnet_of(net) for mine in self.nets for other in mine.nets for net in nets)
        return self.scope.decide(read_address(sample(line))).kind == "target"


def settled(given: list[Given], targets=(), exclusions=()) -> dict:
    """The lines to add to a program that has these already: {"targets", "exclusions": [{"rule", "note"}], "words": what
    is out of scope and is no address, "left": [{"text", "why"}], "closed": [{"target", "by": the exclusion over it}]}."""
    found = {"targets": [], "exclusions": [], "words": [], "left": [], "closed": []}
    seen = {"targets": {line.lower() for line in targets}, "exclusions": {line.lower() for line in exclusions}}

    def leave(text, why):
        row = {"text": " ".join(str(text).split())[:200], "why": why}
        if row["text"] and row not in found["left"] and len(found["left"]) < MOST:
            found["left"].append(row)
    for one in given:
        why = "pattern" if one.kind == "burp" else KINDS.get(one.kind.strip().lower(), "")
        if why or not one.text.strip():
            leave(one.text, why)
            continue
        made = pieces(one.text, one.out)
        if not made:
            words = " ".join(BULLET.sub("", one.text, count=1).split() if BULLET.match(one.text) else one.text.split())[:300]
            if one.out and words not in found["words"] and len(found["words"]) < WORDS:
                found["words"].append(words)
            elif not one.out:
                leave(words, "words")
        where = "exclusions" if one.out else "targets"
        for line, remark, why in made:
            if why:
                leave(remark, why)
            elif line.lower() not in seen[where] and len(found[where]) < MOST:
                seen[where].add(line.lower())
                found[where].append({"rule": line, "note": told(one.note) or remark})
    mine = Targets([*targets, *(row["rule"] for row in found["targets"])])
    kept = []
    for row in found["exclusions"]:
        line, rule = row["rule"], read_rule(row["rule"], wide=True)
        closes = mine.closed_by(line)
        if closes and line.lower() not in map(str.lower, closes):  # it is no target itself
            site = f"https://{line}/"
            if rule.name and rule.path is None and rule.port is None and not mine.closed_by(site):
                line = site  # the name alone is meant: what is under it is listed as a target
            elif not mine.has(line):
                leave(line, "closed")  # nothing but the listed targets is open there, with it or without
                continue
        if line == row["rule"] or line.lower() not in seen["exclusions"]:
            kept.append({"rule": line, "note": row["note"]})
    found["exclusions"] = kept
    for line in [*exclusions, *(row["rule"] for row in kept)]:
        found["closed"] += [{"target": target, "by": line} for target in mine.closed_by(line)][:MOST - len(found["closed"])]
    return found


def text_of(path) -> str:
    """The text of a file the user chose, in whatever a spreadsheet or a browser saved it."""
    if Path(path).stat().st_size > MOST_TEXT:
        raise ValueError("programImportLarge")
    data = Path(path).read_bytes()
    return data.decode("utf-16" if data[:2] in {b"\xff\xfe", b"\xfe\xff"} else "utf-8-sig", errors="replace")


def read(text, targets=(), exclusions=()) -> dict:
    """What a text or the content of a file gives (settled())."""
    text = str(text or "")[:MOST_TEXT].lstrip("\ufeff \t\r\n")
    data = None
    if text[:1] in {"{", "["}:
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            data = None  # text that begins with a bracket
    if isinstance(data, dict):
        scope = data["target"].get("scope") if isinstance(data.get("target"), dict) else None
        return settled(of_burp(scope) if isinstance(scope, dict) else [], targets, exclusions)
    if isinstance(data, list):
        return settled([], targets, exclusions)
    table = of_table(text)
    return settled(of_text(text) if table is None else table, targets, exclusions)


# The public lists ------------------------------------------------------------------------------------------------------------
def link_of(platform: str, row: dict) -> str:
    link = str(row.get("url") or "").split("?")[0]
    return f"https://yeswehack.com/programs/{row['id']}" if platform == "yeswehack" and not link and row.get("id") else link


def read_program(platform: str, row: dict, targets=(), exclusions=()) -> dict:
    """A program of a public list: settled(), and what else the list says of it."""
    disclosure = {True: "coordinated", False: "forbidden"}.get(row.get("allows_disclosure"), "unknown")
    return {**settled(rows_of(platform, row), targets, exclusions), "name": str(row.get("name") or "").strip()[:120], "platform": platform, "link": link_of(platform, row),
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
        return kept(path)
    try:
        data = download(f"{source}{name}_data.json")
        rows = json.loads(data)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("programListAnswer")
    except ValueError as exc:
        if path.is_file():
            return kept(path)
        raise ValueError(str(exc) if str(exc) == "programListAway" else "programListAnswer") from None
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.write_bytes(gzip.compress(data, 5))
    fresh.replace(path)
    return rows


def kept(path: Path) -> list[dict]:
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
