"""The user's own secrets: values a model sees only by name (Settings -> Locks -> Secrets).

The user writes a login, a password or a token down once, under a name. In what a model reads the
value is replaced by [[SECRET:name]]. Not wherever the same letters turn up: a password such as
cupcake_now is also a piece of i_want_cupcake_now_pleas, and a login such as anna is a common word.
How unusual the value is decides where it is hidden:

    random   a long token: everywhere, inside a longer string too, since it cannot turn up by chance
    whole    like words: only on its own, and not where it is a name in code (def cupcake_now():)
    value    a login, a single word, a few digits: only where a value stands, after user=, "login":,
             -u, in anna:...@host, or next to the password it belongs to

A place in doubt is hidden for a password and left alone for a login. What was hidden goes back byte
for byte: a value written otherwise (%5F, \\u005f, base64) has its own mark in the placeholder.
"""
from __future__ import annotations

import base64
import binascii
from bisect import bisect_right
from dataclasses import dataclass
import hashlib
import hmac
from pathlib import PurePath
import re

KINDS = ("login", "password", "token", "other")
HEAD = "[[SECRET:"
NAME = re.compile(r"[^\W_][\w.-]{0,59}")
PLACEHOLDER = re.compile(r"\[\[SECRET:([^\W_][\w.-]{0,59})(?::([0-9a-f]{6}))?\]\]")
STANDING = re.compile(r"\[\[(?:SECRET|LOCKED)[:_][^\[\]\n]{1,300}\]\]")
SHORTEST = 3
NEAR = 2000  # characters of a call or an object within which a login and a password belong together

CODE = {"py", "pyi", "js", "mjs", "cjs", "jsx", "ts", "tsx", "java", "cs", "go", "php", "rb", "rs", "c", "h", "cc", "cpp", "hpp",
        "kt", "kts", "swift", "scala", "dart", "lua", "vue", "svelte", "ex", "exs", "groovy", "gradle"}
HASH_COMMENTS = {"py", "pyi", "rb", "php", "ex", "exs"}
SIGNS = re.compile(r"^\s*(?:\d+\t)?\s*(?:(?:async\s+)?def \w+\(|class \w+|import [\w{*\"']|from [\w.]+ import |(?:export |async |public |private |static )*"
                   r"function\b|(?:export )?(?:const|let|var) \w+|(?:public|private|protected) |package \w|func \w*\(?|(?:pub )?fn \w+|using [\w.]+;"
                   r"|namespace |return\b|elif |else:|if .*[:{]\s*$|for .*[:{]\s*$|\}|.*[;{]\s*$)")

LOGIN_WORDS = {"login", "logon", "user", "username", "userid", "usr", "uname", "uid", "lg", "account", "email", "mail", "nick", "nickname",
               "\u043b\u043e\u0433\u0438\u043d", "\u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044c", "\u043f\u043e\u0447\u0442\u0430",
               "usuario", "benutzer", "utilisateur"}
PASSWORD_WORDS = {"password", "passwd", "passphrase", "passcode", "pass", "pwd", "psw", "pw", "pin", "secret", "token", "tok", "apikey", "auth",
                  "credential", "credentials", "cred", "creds", "bearer", "securestring", "\u043f\u0430\u0440\u043e\u043b\u044c",
                  "\u0442\u043e\u043a\u0435\u043d", "\u0441\u0435\u043a\u0440\u0435\u0442", "contrase\u00f1a", "passwort", "kennwort", "senha"}
BOTH_WORDS = {"auth", "credential", "credentials", "cred", "creds"}
CALLS = {"login", "logon", "signin", "auth", "authenticate", "authorize", "credential", "credentials", "connect", "connection", "password", "session"}
PLAIN = {"admin", "administrator", "root", "user", "test", "guest", "password", "passwd", "secret", "qwerty", "default", "postgres", "mysql", "letmein",
         "welcome", "master", "demo", "changeme"}

# Files that settings, and so logins and passwords, are kept in.
SETTINGS_FILE = re.compile(r"(?i)^(?:\.env(?:\..+)?|.+\.env|(?:config|settings|appsettings|credentials|secrets|application|docker-compose|compose|database|local_settings)"
                           r"[\w.-]*\.(?:ya?ml|json|toml|ini|cfg|conf|properties|py|js|ts|php|xml))$")

QUOTE = "\"'`"
STRINGS = r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
LEXERS = {
    "hash": re.compile(r"(?P<s>\"\"\".*?\"\"\"|'''.*?'''|" + STRINGS + r")|(?P<c>#[^\n]*)", re.S),
    "slash": re.compile(r"(?P<s>`(?:\\.|[^`\\])*`|@\"(?:[^\"]|\"\")*\"|" + STRINGS + r")|(?P<c>//[^\n]*|/\*.*?\*/|<!--.*?-->)", re.S),
    "text": re.compile(r"(?P<s>" + STRINGS + r")|(?P<c>(?!))"),
}
IDENT = r"[$@:]?[\w.$-]*\w"
# What stands right before a value and names it. Each gives the name in the group "n".
OPENING = r"\s*(?:[a-zA-Z$@]{0,2})\\*[\"'`]?$"
NAMED = [
    # name = value, "name": value, 'name' => value, name := value, map["name"] = value, name == value; ?name=value
    re.compile(r"(?P<n>" + IDENT + r")\\*[\"'`]?[\])]*\s*(?:=>|:=|[=!]==?|[=:]|\+=)" + OPENING),
    # name: type = value, name string = value (Go)
    re.compile(r"(?P<n>" + IDENT + r")\s*(?::\s*|\s)(?:&(?:'\w+\s+)?)?[\w.<>\[\]|?]+\s*=" + OPENING),
    # put("name", value), getenv("name", value)
    re.compile(r"(?P<n>" + IDENT + r")\\*[\"'`]\s*,\s*(?:[\w.:]+\()?" + OPENING),
    # type('input[name=lg]', value), fill('#login', value): a page's field by its selector
    re.compile(r"(?:#|\bname\s*[~|^$*]?=\s*\\*[\"']?)(?P<n>" + IDENT + r")\\*[\"']?\]?\\*[\"'`]\s*,\s*" + OPENING),
    # locator('#login').fill(value), find_element(By.NAME, "user").send_keys(value)
    re.compile(r"[\"'`#=](?P<n>[\w $.-]*\w)\\*[\"']?\]?\\*[\"'`][^()\"'`\n]{0,40}\)\s*\.(?:fill|type|send_keys|sendKeys|setValue|set_value|val|setText|"
               r"press_sequentially|pressSequentially)\(" + OPENING),
    # setName(value), login(value)
    re.compile(r"(?P<n>" + IDENT + r")!?\(" + OPENING),
    # --name value, -Name value
    re.compile(r"(?:^|[\s\"'\[(,])(?P<n>--?[A-Za-z][\w-]*)\\*[\"']?(?:\s+|\s*,\s*)\\*[\"']?$"),
    # <name>value</name>, <name attribute="...">value
    re.compile(r"<(?P<n>[\w:.-]+)(?:\s[^<>\n]*)?>\s*(?:<!\[CDATA\[)?$"),
    # key="name" value="value"; {"key": "name", "value": "value"}; - name: NAME / value: value
    re.compile(r"\b(?:key|name|id)\\*[\"']?\s*[=:]\s*\\*[\"']?(?P<n>[\w.-]+)\\*[\"']?[^<>\n]{0,40}?[\s,]*(?:\d+\t)?\s*\\*[\"']?\b"
               r"(?:value|content|default)\\*[\"']?\s*[=:]" + OPENING),
    # | name | value |
    re.compile(r"\|\s*[`*]*(?P<n>[\w ]+?)[`*]*\s*\|\s*[`*]*$"),
    re.compile(r"(?i)\b(?P<n>user)\s+id\s*=\s*$"),
    # let name = String::from(value), name = new Password(value)
    re.compile(r"(?P<n>" + IDENT + r")\s*:?=\s*(?:new\s+)?[\w.:]+\(" + OPENING),
]
ATTACHED = re.compile(r"(?:^|[\s\"'\[(,])-(?P<n>[puaP]|pw)$")  # mysql -pvalue, curl -uvalue
APART = re.compile(r"(?:^|\s)-(?P<n>[puP]|pw)\s+\\*[\"']?$")
SQL = re.compile(r"\b(?P<n>IDENTIFIED\s+(?:WITH\s+\w+\s+(?:AS|BY)|BY)|PASSWORD|USER|LOGIN|ROLE|GRANT\b[^;\n]*\bTO)\s+(?:IF NOT EXISTS\s+)?\\*[\"'`]?$")
SAID = re.compile(r"(?i)\b(?P<n>password|passwd|pwd|passphrase|\u043f\u0430\u0440\u043e\u043b\u044c)(?:\s+is)?\s+\\*[\"'`]?$")
ADDRESS = re.compile(r"://$")
REMOTE = re.compile(r"\b(?:ssh|scp|sftp|rsync|ssh-copy-id)\b(?:[^\n;|&]*\s)?[\"']?$")
ONE_LETTER = re.compile(r"(?:^|[\s?&;,({\"'])\\*[\"']?(?P<n>[upUP])\\*[\"']?\s*[=:]\s*\\*[\"']?$")
VARIABLE = re.compile(r"(?:\$(?:env:|\{(?:env:)?|\()?|\$\w+:|\{\{\s*|%\(|\bENV\[[\"']|<%=\s*)$", re.I)
MAKING = re.compile(r"\b(?:def|class|function|func|fn|struct|enum|interface|trait|module)\s+$")
CLOSER = re.compile(r"[\[\](){}]")
ANSI = re.compile(r"\x1b\[[0-9;]*m$")
BASE64 = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{8,}={0,2}")


@dataclass(frozen=True)
class Secret:
    name: str
    value: str
    kind: str = "password"
    everywhere: bool = False   # the user's word: wherever it turns up
    # Places that are not the secret: {"path": "docs/x.md"} a whole file, {"line": "..."} a line as line_mark() has it.
    not_here: tuple = ()


@dataclass
class Hit:
    start: int
    end: int
    secret: Secret
    hidden: bool
    why: str      # everywhere, named, pair, near, whole, coded; not hidden: part, name, word, user
    doubt: bool = False


def shape(value: str) -> str:
    """How unusual a value is: "random", "whole" or "value" (see the top of the file)."""
    if value.casefold() in PLAIN or value.isdigit() or len(value) < 6 and value.isalnum() or value.isalpha() and len(value) < 16 and not mixed(value):
        return "value"
    pieces = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+|[^\W\d_a-zA-Z]+", value)
    words = sum(len(piece) for piece in pieces if len(piece) >= 3 and piece.isalpha() and vowels(piece))
    letters = sum(len(piece) for piece in pieces) or 1
    return "random" if len(value) >= 16 and (words / letters < 0.55 or re.fullmatch(r"[0-9a-fA-F-]{16,}", value)) else "whole"


def mixed(value: str) -> bool:
    """Letters in no order a word or a name has: xQzPwT."""
    return len(re.findall(r"[a-z][A-Z]", value)) >= 2


def vowels(piece: str) -> bool:
    return bool(re.search(r"[aeiouyAEIOUY]", piece)) or not piece.isascii()


def way(secret: Secret) -> str:
    """Where this secret is hidden: "random" (everywhere), "whole" or "value"."""
    if secret.everywhere:
        return "random"
    if secret.kind == "login":
        return "whole" if "@" in secret.value else "value"
    return shape(secret.value)


def advice(value: str, kind: str = "password") -> str:
    """What to tell the user of a value being written down: "short" cannot be kept, "value" is hidden
    only next to a name such as password=, "" needs no word."""
    if len(value) < SHORTEST:
        return "short"
    return "value" if kind != "login" and shape(value) == "value" else ""


def segments(name: str) -> set[str]:
    parts = re.findall(r"[A-Z]?[^\W\d_A-Z]+|[A-Z]+(?![^\W\d_A-Z])", name)
    return {part.casefold() for part in parts} | {name.casefold().strip("$@:-_").replace("_", "").replace("-", "")}


def names_it(name: str, secret: Secret) -> bool:
    found = segments(name)
    if secret.kind == "login":
        return bool(found & (LOGIN_WORDS | BOTH_WORDS))
    return bool(found & PASSWORD_WORDS) or "key" in found and len(found) > 2


def either_case(digits: str) -> str:
    return "".join(f"[{c}{c.upper()}]" if c.isalpha() else c for c in digits)


def writings(value: str) -> re.Pattern:
    """The value in any mix of the ways a character is written: itself, %5F, \\u005f, \\", &quot;."""
    entity = {"&": "amp|#38", "<": "lt|#60", ">": "gt|#62", '"': "quot|#34", "'": "apos|#0?39"}
    rows = []
    for char in value:
        ways = [re.escape(char), "".join("%" + either_case(f"{byte:02x}") for byte in char.encode("utf-8", "surrogatepass"))]
        if ord(char) < 0x10000:
            ways.append(r"\\+u" + either_case(f"{ord(char):04x}"))
        if char in "\"'\\/`$":
            ways.append(r"\\+" + re.escape(char))
        if char in entity:
            ways.append(f"&(?:{entity[char]});")
        rows.append("(?:" + "|".join(sorted(ways, key=len, reverse=True)) + ")")
    return re.compile("".join(rows))


def cores(value: str) -> list[str]:
    """What stays the same of a value in base64, wherever in the text it stood: one for each of three shifts."""
    raw, found = value.encode("utf-8", "surrogatepass"), []
    for shift in range(3):
        coded = base64.b64encode(b"\0" * shift + raw).decode().rstrip("=")
        core = coded[(0, 2, 3)[shift]:len(coded) - (1 if (shift + len(raw)) % 3 else 0)]
        if len(core) >= 4:
            found.append(core)
    return found


def before(text: str, at: int) -> str:
    """The character a reader sees before a place: "" at the start of a line."""
    if at <= 0:
        return ""
    near = text[max(0, at - 12):at]
    if ANSI.search(near):
        return ""
    if match := re.search(r"%([0-9a-fA-F]{2})$|\\u([0-9a-fA-F]{4})$", near):
        return chr(int(match[1] or match[2], 16))
    if (match := re.search(r"(\\+)[nrtbf]$", near)) and len(match[1]) % 2:
        return "\n"
    if near[-1] == "-" and (len(near) == 1 or near[-2] in "\n\t "):
        return ""  # a line a diff took out
    return near[-1]


def after(text: str, at: int) -> str:
    if match := re.match(r"%([0-9a-fA-F]{2})|\\u([0-9a-fA-F]{4})", text[at:at + 6]):
        return chr(int(match[1] or match[2], 16))
    return text[at:at + 1]


def wordy(char: str) -> bool:
    return bool(char) and (char.isalnum() or char in "_-")


def line_mark(text: str, start: int, end: int) -> str:
    """The line around a place without the value: how a place the user excused is known again."""
    left, right = text.rfind("\n", 0, start) + 1, text.find("\n", end)
    line = text[left:start] + "\0" + text[end:right if right >= 0 else len(text)]
    return re.sub(r"\s+", " ", re.sub(r"^\s*\d+\t", "", line)).strip()[:400]


def extension(path: str) -> str:
    return PurePath(path).suffix.lstrip(".").casefold() if path else ""


def language(path: str, text: str) -> str:
    """"code" or "text" (settings, a shell script, prose, what a command printed)."""
    if extension(path):
        return "code" if extension(path) in CODE else "text"
    rows = [line for line in text[:20000].splitlines() if line.strip()]
    return "code" if len(rows) > 1 and sum(bool(SIGNS.match(line)) for line in rows) / len(rows) > 0.3 else "text"


class Page:
    """One text looked at once: its strings, comments and brackets, found only when a value is there."""

    def __init__(self, text: str, path: str = ""):
        self.text, self.path = text, str(path or "").replace("\\", "/")
        self.kind = language(self.path, text)
        self._tokens = self._starts = self._groups = None

    @property
    def tokens(self):
        if self._tokens is None:
            end = extension(self.path)
            if self.kind != "code":
                lexer = "text"
            elif end:
                lexer = "hash" if end in HASH_COMMENTS else "slash"
            else:
                lexer = "slash" if re.search(r"(?m)[;{]\s*$|//", self.text) else "hash"
            self._tokens = [(m.start(), m.end(), "string" if m.group("s") else "comment") for m in LEXERS[lexer].finditer(self.text)]
            self._starts = [row[0] for row in self._tokens]
        return self._tokens

    def inside(self, at: int):
        """(start, end, "string" or "comment") around a place, or None."""
        rows = self.tokens
        index = bisect_right(self._starts, at) - 1
        return rows[index] if index >= 0 and at < rows[index][1] else None

    def group(self, at: int):
        """(start, end) of the innermost brackets around a place, strings aside; or None."""
        if self._groups is None:
            self._groups, stack = [], []
            for match in CLOSER.finditer(self.text):
                if self.inside(match.start()) is not None:
                    continue
                if match[0] in "([{":
                    stack.append(match.start())
                elif stack:
                    self._groups.append((stack.pop(), match.start()))
            self._groups += [(start, len(self.text)) for start in stack]
        return max((row for row in self._groups if row[0] < at < row[1]), default=None)

    def line(self, at: int):
        end = self.text.find("\n", at)
        return self.text.rfind("\n", 0, at) + 1, end if end >= 0 else len(self.text)

    def literal(self, start: int, end: int) -> bool:
        """The value is all there is between two quotes (escaped ones, as in JSON, too)."""
        left, right = self.text[max(0, start - 4):start].rstrip("\\"), self.text[end:end + 4].lstrip("\\")
        return bool(left and right) and left[-1] == right[0] and left[-1] in QUOTE

    def name_before(self, start: int, secret: Secret) -> bool:
        """A name such as password= stands right before a value."""
        rows = self.text[max(0, start - 240):start].rsplit("\n", 2)
        for piece in dict.fromkeys((rows[-1], "\n".join(rows[-2:]))):  # the line, then with the one above it
            if any(names_it(match["n"], secret) for pattern in NAMED if (match := pattern.search(piece))):
                return True
        left, login = rows[-1], secret.kind == "login"
        if match := ATTACHED.search(left) or APART.search(left):
            return (match["n"] == "u") == login
        if match := SQL.search(left.upper() if self.path.casefold().endswith(".sql") else left):
            return match["n"].upper().startswith(("IDENTIFIED", "PASSWORD")) != login
        if match := ONE_LETTER.search(left):
            line_start, line_end = self.line(start)
            other = "p" if login else "u"
            return (match["n"].lower() == "u") == login and re.search(
                rf"(?i)(?:^|[\s?&;,({{\"'])\\*[\"']?{other}\\*[\"']?\s*[=:]", self.text[line_start:line_end]) is not None
        return not login and SAID.search(left) is not None

    def address(self, start: int, end: int) -> bool:
        """anna in https://anna:...@host, https://anna@host and ssh anna@host."""
        left, follows = self.text[max(0, start - 200):start], self.text[end:end + 1]
        return bool(ADDRESS.search(left) and follows in (":", "@") and re.match(r"[^\s/\"']*@", self.text[end:end + 300])
                    or follows == "@" and REMOTE.search(left.rsplit("\n", 1)[-1]))

    def call(self, start: int) -> bool:
        """An argument of login(...), connect(...), Credentials(...), or of auth=(...)."""
        group = self.group(start)
        if group is None or self.text[group[0]] == "{" or start - group[0] > NEAR:
            return False
        match = re.search(r"([\w.$:!]+)\s*=?\s*$", self.text[max(0, group[0] - 80):group[0]])
        return bool(match) and bool(segments(match[1].rsplit(".", 1)[-1]) & (CALLS | BOTH_WORDS))

    def identifier(self, start: int, end: int, value: str) -> bool:
        """The same letters as a name of something: a function, a variable, a key."""
        text, left = self.text, self.text[max(0, start - 80):start]
        if VARIABLE.search(left) or text[end:end + 1] == "(" or MAKING.search(left) or left[-1:] == "%" == text[end:end + 1]:
            return True
        if self.inside(start) is not None:
            return False
        if self.kind == "code":
            return value.replace("$", "_").isidentifier()
        # The left side of a setting: my_password=..., my_password: ...
        head = re.sub(r"^\s*(?:\d+\t)?\s*(?:export\s+|set\s+|-\s+)?", "", text[self.line(start)[0]:start])
        return not head and re.fullmatch(r"[\w.-]+", value) is not None and re.match(r"\s*(?:=|:(?=\s|$))", text[end:end + 20]) is not None


class NamedSecrets:
    """The list of the user's secrets, and what a text looks like without them."""

    def __init__(self, secrets=(), salt: bytes = b"workroom"):
        self.salt = bytes(salt or b"workroom")
        self.secrets = [row for row in secrets if len(row.value) >= SHORTEST and NAME.fullmatch(row.name)]
        self.by_name = {row.name: row for row in self.secrets}
        self.patterns = {row.name: (re.compile(re.escape(row.value)), writings(row.value)) for row in self.secrets}
        self.cores = [core for row in self.secrets if way(row) != "value" for core in cores(row.value)]
        logins, others = [row for row in self.secrets if row.kind == "login"], [row for row in self.secrets if row.kind != "login"]
        # "anna", "1234"; anna:1234; anna/1234: two words that each may be anything, but not side by side.
        self.pairs = [re.compile(f"({writings(login.value).pattern})\\\\*[\"'`]?\\s*[,:/|;]\\s*\\\\*[\"'`]?({writings(other.value).pattern})")
                      for login in logins for other in others][:400]
        self.written = {}  # (name, mark) -> a value as it was written, where that is not the value itself

    def __bool__(self):
        return bool(self.secrets)

    # What is where ----------------------------------------------------------------------------------
    def look(self, text: str, path: str = "") -> list[Hit]:
        """Every place where a secret's letters stand, hidden or not, in order and without overlaps."""
        if not self.secrets or len(text) < SHORTEST:
            return []
        otherwise = any(mark in text for mark in "%\\&")
        met = [(match.start(), match.end(), row) for row in self.secrets for match in self.patterns[row.name][otherwise].finditer(text)]
        hits = self.in_base64(text)
        if not met and not hits:
            return []
        page = Page(text, path)
        if met:
            standing = [match.span() for match in STANDING.finditer(text)] if "[[" in text else []
            met = [row for row in met if not any(start < row[1] and row[0] < end for start, end in standing)]
            paired = self.paired(text)
            plain = [self.judge(page, start, end, row, paired) for start, end, row in met]
            passwords = [hit for hit in plain if hit.hidden and hit.secret.kind != "login"]
            for hit in plain:
                if hit.why == "word" and hit.secret.kind == "login" and self.near(page, hit, passwords):
                    hit.hidden, hit.why = True, "near"
            hits += plain
        for hit in hits:
            if self.excused(page, hit):
                hit.hidden, hit.why, hit.doubt = False, "user", False
        kept = []
        for hit in sorted(hits, key=lambda row: (not row.hidden, row.start - row.end, row.start)):
            if not any(hit.start < other.end and other.start < hit.end for other in kept):
                kept.append(hit)
        return sorted(kept, key=lambda row: row.start)

    def paired(self, text) -> set:
        found = set()
        for pattern in self.pairs:
            for match in pattern.finditer(text):
                if not wordy(before(text, match.start())) and not wordy(after(text, match.end())):
                    found |= {match.span(1), match.span(2)}
        return found

    @staticmethod
    def judge(page, start, end, secret, paired) -> Hit:
        text, how = page.text, way(secret)
        if how == "random":
            return Hit(start, end, secret, True, "everywhere")
        named = page.name_before(start, secret)
        attached = named and ATTACHED.search(text[max(0, start - 8):start]) is not None
        if wordy(before(text, start)) and not attached or wordy(after(text, end)):
            return Hit(start, end, secret, False, "part")
        if (start, end) in paired:
            return Hit(start, end, secret, True, "pair")
        literal = page.literal(start, end)
        if not literal and page.identifier(start, end, secret.value):
            return Hit(start, end, secret, False, "name")
        if named or secret.kind == "login" and page.address(start, end) or literal and page.call(start):
            return Hit(start, end, secret, True, "named")
        if how == "whole":
            return Hit(start, end, secret, True, "whole", doubt=not literal)
        return Hit(start, end, secret, False, "word")

    @staticmethod
    def near(page, hit, passwords) -> bool:
        """A login next to a password: in the same call, object or line."""
        literal = page.literal(hit.start, hit.end)
        if page.kind == "code" and not literal:
            return False
        group, (line_start, line_end) = page.group(hit.start), page.line(hit.start)
        for other in passwords:
            same = page.group(other.start) == group
            if line_start <= other.start < line_end and (same or page.kind == "text"):
                return True
            if same and literal and group is not None and group[1] - group[0] <= NEAR:
                return True
        return False

    @staticmethod
    def excused(page, hit) -> bool:
        for place in hit.secret.not_here:
            if place.get("path") and page.path and (page.path == place["path"] or page.path.endswith("/" + place["path"])):
                return True
            if place.get("line") and place["line"] == line_mark(page.text, hit.start, hit.end):
                return True
        return False

    def in_base64(self, text) -> list[Hit]:
        """Runs of base64 that hold a secret; "Basic" ones, with a login and a password, among them."""
        basic = "asic " in text and bool(self.pairs)
        if not basic and not any(core in text for core in self.cores):
            return []
        found = []
        for match in BASE64.finditer(text):
            run = match[0].rstrip("=")
            if not (basic and text[max(0, match.start() - 6):match.start()].lower().endswith("basic ")) and not any(core in run for core in self.cores):
                continue
            try:
                raw = base64.b64decode(run.replace("-", "+").replace("_", "/") + "=" * (-len(run) % 4)).decode("utf-8")
            except (ValueError, binascii.Error):
                continue
            inner = [hit for hit in self.look(raw) if hit.hidden]
            if inner:
                named = next((hit for hit in inner if hit.secret.kind != "login"), inner[0])
                found.append(Hit(match.start(), match.end(), named.secret, True, "coded"))
        return found

    # There and back -----------------------------------------------------------------------------------
    def placeholder(self, secret: Secret, raw: str) -> str:
        if raw == secret.value:
            return f"{HEAD}{secret.name}]]"
        mark = hmac.new(self.salt, raw.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:6]
        self.written[(secret.name, mark)] = raw
        return f"{HEAD}{secret.name}:{mark}]]"

    def hide(self, text: str, path: str = "") -> tuple[str, dict]:
        """(text without the secrets, {name: places})."""
        parts, counts, at = [], {}, 0
        for hit in self.look(text, path):
            if hit.hidden:
                parts += [text[at:hit.start], self.placeholder(hit.secret, text[hit.start:hit.end])]
                counts[hit.secret.name] = counts.get(hit.secret.name, 0) + 1
                at = hit.end
        return ("".join([*parts, text[at:]]) if parts else text), counts

    def value(self, name: str, mark: str | None = None) -> str | None:
        """What a placeholder stands for; None for one nobody made."""
        if mark:
            return self.written.get((name, mark))
        return self.by_name[name].value if name in self.by_name else None

    def back(self, text: str, fit=None) -> str:
        """text with the values in place. fit(value, text, start, end) may write a value the way its place needs."""
        def put(match):
            value = self.value(match[1], match[2])
            if value is None:
                return match[0]
            return fit(value, text, match.start(), match.end()) if fit else value
        return PLACEHOLDER.sub(put, text) if HEAD in text else text


def named(text: str) -> list[str]:
    """The names of the placeholders in a text, each once."""
    return list(dict.fromkeys(match[1] for match in PLACEHOLDER.finditer(text))) if HEAD in text else []
