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
import binascii
import bisect
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote_to_bytes
import zlib

PIECE = 20          # squeezed characters of one print
RUN = 32            # squeezed characters in a row that make a copy: about 40 as written
SHORT = 8           # the shortest value looked for on its own
ENTRIES = 300_000   # prints held in memory before a larger share of them is left out
FILE_LIMIT, TOTAL_LIMIT = 16 * 1024 * 1024, 64 * 1024 * 1024
OPEN_FILE, OPEN_TOTAL = 1024 * 1024, 48 * 1024 * 1024
PAST_LIMIT = 8 * 1024 * 1024
DROP = {code: None for code in range(128) if not chr(code).isalnum()}
WORDLESS = re.compile(r"[\W_]+")
ESCAPE = re.compile(r"\\+(?:u([0-9a-fA-F]{4})|[nrt])")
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
HEX = re.compile(r"(?i)(?:(?:\\x|0x|%|\\u00)?[0-9a-f]{2}[\s:,;|-]{0,3}){16,}")
DUMP = re.compile(r"(?im)^[ \t]*(?:0x)?[0-9a-f]{4,16}[:h]?[ \t]+((?:[0-9a-f]{2,8}[ \t-]{1,3}){2,32})(?:[ \t|].*)?$")
CODES = re.compile(r"(?:\b(?:\d{2,3}|0x[0-9a-fA-F]{2})\b[\s,;|+]{1,3}){12,}\d{0,3}")
PERCENT = re.compile(r"(?:%[0-9a-fA-F]{2}|[\w.~+-]){12,}")


def squeeze(text: str) -> str:
    if "\\" in text:
        text = ESCAPE.sub(lambda match: chr(int(match.group(1), 16)) if match.group(1) else " ", text)
    return text.translate(DROP).casefold() if text.isascii() else WORDLESS.sub("", text).casefold()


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
    from sim_gui.engine.secret_mask import FORMATS, NAMED
    found = []
    for pattern, group in [*FORMATS, *NAMED]:
        found += [match.group(group) for match in pattern.finditer(text) if len(match.group(group)) >= SHORT]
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
    return list(dict.fromkeys(value for value in found if len(value) >= SHORT - 1))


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


# The prints ----------------------------------------------------------------------------------
class Prints:
    """The prints of the closed files' content. A file that changed keeps its earlier prints too: the
    chat may hold what it said before."""

    def __init__(self):
        self.version = 0
        self.names = []             # what each print belongs to: a path, or any mark of the caller's
        self.texts = []             # each source's squeezed text
        self.pieces = {}            # piece -> source << 32 | place
        self.step = 1               # only every step-th piece of a closed text is held
        self.values = {}            # a value as written -> source
        self.odd = []               # values with too few letters and digits to be looked for squeezed
        self.heads = {}             # the first SHORT characters of a squeezed value -> [(squeezed, source)]
        self.whole = {}             # digest of a whole file -> source, for pictures and other binaries
        self.common = set()         # pieces that also stand in open files
        self.done = {}              # (name, digest) -> True: what is in already
        self.left_out = []          # files too large to hold
        self.size = 0

    def __bool__(self):
        return bool(self.texts or self.whole)

    # Building -------------------------------------------------------------------------------
    def add(self, name, raw: bytes, path=None, past=False) -> bool:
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
        self.size += len(text)
        variants = [text]
        if len(text) <= 200_000:
            plain = squeeze(text)
            variants += [plain[::-1], "".join(squeeze(line)[::-1] for line in text.splitlines()), plain.translate(ROT13)]
        for number, variant in enumerate(variants):
            squeezed = squeeze(variant) if number == 0 else variant
            if len(squeezed) >= PIECE:
                self.texts.append((squeezed, source))
        suffix = path.suffix.lower() if not path.name.startswith(".env") else ".env"
        settings = suffix in SETTINGS or path.name.startswith(".")
        for value in values(text, settings) if settings or not past and len(text) <= 400_000 else ():
            if len(self.values) > 50_000:
                break
            if value in self.values:
                continue
            self.values[value] = source
            if len(squeeze(value)) < SHORT:
                self.odd.append(value)
            for one in forms(value):
                rows = self.heads.setdefault(one[:SHORT], [])
                if (one, source) not in rows:
                    rows.append((one, source))
        self.version += 1
        return True

    def build(self):
        """The pieces of everything added: called once after a round of add()."""
        total = sum(len(text) for text, _source in self.texts)
        self.step = step = max(1, math.ceil(total / ENTRIES))
        self.pieces = pieces = {}
        for number, (text, _source) in enumerate(self.texts):
            for at in range(0, len(text) - PIECE + 1, step):
                piece = text[at:at + PIECE]
                if piece not in pieces and piece not in self.common:
                    pieces[piece] = number << 32 | at
        # 00000000…, ababab…: they say nothing about where they come from.
        for piece in [piece for piece in pieces if len(set(piece)) < 5]:
            del pieces[piece]

    def subtract(self, text: str) -> set:
        """What of the closed files also stands in an open one: it stops counting. Returns it."""
        squeezed, found = squeeze(text), set()
        pieces = self.pieces
        for at in range(len(squeezed) - PIECE + 1):
            piece = squeezed[at:at + PIECE]
            if piece in pieces:
                found.add(piece)
        for value in [value for value in self.values if value in text]:
            found.add("=" + value)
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

    def short(self, text: str) -> list[tuple[int, int, int]]:
        """(from, to, source) of each closed value in a squeezed text."""
        found, heads = [], self.heads
        if not heads:
            return found
        if len(heads) < 60:  # a search in C for each, against a look at every place of the text
            places = []
            for head in heads:
                at = text.find(head)
                while at >= 0:
                    places.append(at)
                    at = text.find(head, at + 1)
        else:
            places = [at for at in range(len(text) - SHORT + 1) if text[at:at + SHORT] in heads]
        for at in places:
            for value, source in heads[text[at:at + SHORT]]:
                if text.startswith(value, at):
                    found.append((at, at + len(value), source))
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
        found += self.places(text)
        if len(text) >= 24:
            found += self.hidden(text)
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
        text = decoded(raw[:8_000_000])
        squeezed = squeeze(text)
        hits = self.runs(squeezed) + self.short(squeezed)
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
        for match in BASE64.finditer(text):
            run = re.sub(r"\\r|\\n|\s", "", match.group()).rstrip("=").replace("-", "+").replace("_", "/")
            if run.isalpha() and (run.islower() or run.isupper()) or len(run) < 24:
                continue
            for shift in range(4):  # a stretch cut out of the middle starts at any of four places
                part = run[shift:]
                try:
                    raw = base64.b64decode(part[:len(part) // 4 * 4] if shift else part + "=" * (-len(part) % 4))
                except (ValueError, binascii.Error):
                    try:
                        raw = base64.b64decode(part[:len(part) // 4 * 4])
                    except (ValueError, binascii.Error):
                        continue
                source = self.holds(raw, depth)
                if source is not None:
                    found.append((*match.span(), source))
                    break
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
        if text.count("%") >= 3:
            for match in PERCENT.finditer(text):
                if match.group().count("%") >= 3:
                    source = self.holds(unquote_to_bytes(match.group()), depth)
                    if source is not None:
                        found.append((*match.span(), source))
        return found

    def file_of(self, raw: bytes):
        """Whose content these very bytes are (a closed picture sent as it is), or None."""
        source = self.whole.get(hashlib.blake2b(raw, digest_size=16).digest())
        return None if source is None else self.names[source]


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
        if raw[:4] == b"PK\x03\x04":
            import zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                return b"\n".join(archive.open(name).read(2_000_000) for name in archive.namelist()[:50])
    except Exception:
        return None
    return None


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
                escape = ESCAPE.match(line, step) if line[step] == "\\" else None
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

    def __init__(self, locks):
        self.locks, self.prints = locks, Prints()
        self.stamps = {}
        self.shared_path = locks.folder / "shared.json"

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
            if self.prints.add(lock.name, raw, path) or first:
                changed.append(path)
        if changed:
            for name, raw in self.past(changed):
                self.prints.add(name, raw, name, past=True)
            self.prints.build()
            self.settle(closed)
        return self.prints.version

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
            self.prints.forget({one for one in [*self.prints.pieces, *("=" + value for value in self.prints.values)] if short_print(one) in shared})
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
