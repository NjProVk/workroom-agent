"""Files, folders and patterns closed to the models (Settings -> Locks): the list and what it covers.

A lock is a line written as in .gitignore with who may read what it covers: "ask" (a model of the
user's own, once the user says yes), "own" (such a model without asking) or "nobody". A model on
someone else's server never may. "programs": commands may use the file as they always did (a build
reads its .env), only its content is kept from the model.

The list is kept with the app's data, a file per project, where the agent's tools and commands do not
reach (BUILT_IN). The project may add to it with .aiignore, and the ignore files other tools read count
as well. Such a file only ever adds: every text of it that has been seen holds until the user agrees
to the new one, so an agent that takes a line out, or puts an exception in, opens nothing.

What cannot be read closes instead of opening: with a broken list everything in the project is closed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import functools
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import socket
import threading
import time
import unicodedata
from urllib.parse import unquote

from agent_sim.core import agent_trash
from .settings import atomic_json

OWN_FILE = ".aiignore"
OTHERS = (".cursorignore", ".cursorindexingignore", ".aiexclude", ".geminiignore", ".clineignore", ".rooignore", ".codeiumignore",
          ".aiderignore", ".augmentignore")
WHO = ("own", "ask", "nobody")  # from the widest to the strictest
RULES, TEXTS, WALKED = 2000, 50, 200_000
# Folders whose files are other people's and too many to look through; a lock that names one still holds.
UNWALKED = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache", ".gradle", ".hg", ".svn"}
SUGGESTED = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "*.jks", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*",
             "secrets.*", "secret.*", "credentials.json", "credentials", ".npmrc", ".pypirc", ".netrc", ".git-credentials", "*.kdbx",
             "service-account*.json", "terraform.tfstate*", "*.tfvars")
NOT_SUGGESTED = re.compile(r"(?i)(?:example|sample|template|dist|defaults?)(?:\.[\w-]+)?$|\.pub$")
NT = os.name == "nt"


# A line of the list --------------------------------------------------------------------------
def fold(text: str) -> str:
    """Names are compared whatever their case, on every system: a disk that tells .ENV from .env is
    no reason to leave one of them open."""
    return unicodedata.normalize("NFC", text).casefold()


@functools.lru_cache(maxsize=8192)
def compiled(line: str):
    """(pattern, negated, whether only folders match) of a .gitignore line; None: it says nothing."""
    text = line.rstrip("\r\n")
    while text.endswith(" ") and not text.endswith("\\ "):
        text = text[:-1]
    if not text or text.startswith("#"):
        return None
    negated = text.startswith("!")
    text = text[1:] if negated else text
    text = text[1:] if text.startswith(("\\#", "\\!")) else text
    folder = text.endswith("/")
    text = fold(text.rstrip("/"))
    if not text:
        return None
    anchored = "/" in text
    text = text.lstrip("/")
    out, at = "", 0
    while at < len(text):
        char = text[at]
        if text.startswith("**/", at) and (at == 0 or text[at - 1] == "/"):
            out, at = out + "(?:[^/]+/)*", at + 3
            continue
        if text[at:] == "**" and at and text[at - 1] == "/":
            out, at = out + ".+", at + 2
            continue
        if char == "*":
            out += "[^/]*"
            while text[at + 1:at + 2] == "*":
                at += 1
        elif char == "?":
            out += "[^/]"
        elif char == "[":
            end = text.find("]", at + (3 if text[at + 1:at + 2] in "!^" else 2))
            if end < 0:
                out += "\\["
            else:
                inner = text[at + 1:end].replace("\\", "\\\\")
                out += "[" + ("^" + inner[1:] if inner[:1] in "!^" else inner) + "]"
                at = end
        elif char == "\\" and at + 1 < len(text):
            at += 1
            out += re.escape(text[at])
        else:
            out += re.escape(char)
        at += 1
    try:
        return re.compile(("" if anchored else "(?:.*/)?") + out), negated, folder
    except re.error:
        return re.compile(re.escape(text)), negated, folder


def covered(lines, path: str, is_dir=False) -> str:
    """The line that covers path (relative, with /), or "". A folder's line covers all inside it."""
    parts = fold(path).split("/")
    for depth in range(1, len(parts) + 1):
        name, last = "/".join(parts[:depth]), depth == len(parts)
        found = ""
        for line in lines:
            rule = compiled(line)
            if rule and (is_dir or not last or not rule[2]) and rule[0].fullmatch(name):
                found = "" if rule[1] else line
        if found:
            return found
    return ""


# Where a path really leads -------------------------------------------------------------------
def machine_names():
    return {"localhost", "127.0.0.1", "::1", "0--1.ipv6-literal.net", ".", fold(socket.gethostname())}


def plain(path) -> str:
    """The path without the ways of writing it that hide which file it is: \\\\?\\, the disk's own share
    on this computer, /mnt/c, a stream of the file (name::$DATA), dots and spaces Windows drops."""
    text = str(path).strip().strip("\"'").replace("\x00", "")
    if re.match(r"(?i)file:", text):
        text = unquote(re.sub(r"(?i)^file:/*(?:localhost(?=/))?/*", "/", text)).split("?")[0].split("#")[0]
        text = re.sub(r"^/([A-Za-z])[:|]", r"\1:", text)
    if not NT:
        return text
    text = text.replace("/", "\\")
    text = re.sub(r"(?i)^\\\\[?.]\\(?:UNC\\)?(?=[^\\]+\\)", lambda match: "\\\\" if "unc" in match.group().lower() else "", text)
    text = re.sub(r"(?i)^\\\\wsl(?:\$|\.localhost)\\[^\\]+(?=\\mnt\\)", "", text)
    share = re.match(r"^\\\\([^\\]+)\\([A-Za-z])\$(?=\\|$)", text)
    if share and fold(share.group(1)) in machine_names():
        text = share.group(2) + ":" + text[share.end():]
    text = re.sub(r"(?i)^\\(?:mnt\\|cygdrive\\|proc\\cygdrive\\)?([a-z])(?=\\|$)", r"\1:", text) if text[:2] != "\\\\" else text
    if re.fullmatch(r"[A-Za-z]:", text):
        text += "\\"
    drive, rest = os.path.splitdrive(text)
    rest = "\\".join(part if part in (".", "..") else part.split(":")[0].rstrip(". ") for part in rest.split("\\"))
    return drive + rest


WILD = re.compile(r"[*?\[]")


def absolute(rule: str) -> str:
    """The whole path a lock names, for a file outside the project: ~/x, C:\\x, and //x where a path starts
    with a slash (a single one means the project's top, as in .gitignore). "" for any other line."""
    if rule.startswith(("~/", "~\\")):
        return plain(os.path.expanduser(rule))
    if NT:
        return plain(rule) if re.match(r"[A-Za-z]:[\\/]|\\\\", rule) else ""
    return rule[1:] if rule.startswith("//") else ""


SHARES = set()  # the shared folders of other computers (a network disk, Z:) with a project of the user's, or a file they closed


def elsewhere(path) -> bool:
    """A path on another computer: only asking Windows about it would offer that computer the user's login."""
    return NT and PureWindowsPath(path).drive.startswith(("\\\\", "//"))


def foreign(path) -> bool:
    """A path on another computer where nothing of the user's is known to lie: what a tool was given, or the rest of an address
    (https://site/page). It is not looked at, or that computer is offered the login, and one that says nothing holds
    the call for up to 21 seconds a look. Only its name counts."""
    return elsewhere(path) and fold(PureWindowsPath(path).drive).replace("/", "\\") not in SHARES


def there(path) -> bool:
    """Whether a file is there; one that is not looked at is taken for there."""
    return foreign(path) or os.path.exists(path)


def is_folder(path) -> bool:
    return not foreign(path) and os.path.isdir(path)


def real(path, base) -> Path:
    """The file a path leads to, links and short names (SECRET~1) followed."""
    text = os.path.expandvars(os.path.expanduser(plain(path)))
    target = Path(text)
    if not target.is_absolute():
        target = Path(base) / text
    if elsewhere(str(target)):
        return target
    try:
        return Path(plain(os.path.realpath(target)))
    except (OSError, ValueError):
        return Path(os.path.normpath(target))


def identity(path):
    """What two names of one file (a hard link) have in common."""
    if foreign(path):
        return None
    try:
        stat = os.stat(path)
    except (OSError, ValueError):
        return None
    return (stat.st_dev, stat.st_ino) if stat.st_ino else None


# The list ------------------------------------------------------------------------------------
OWN_CODE = tuple(Path(os.path.realpath(Path(__file__).resolve().parents[2] / name)) for name in ("sim_gui", "agent_sim"))


@dataclass(frozen=True)
class Lock:
    """What closes one file."""
    name: str               # the file as the model may be told of it: its path in the project
    rule: str
    who: str = "ask"
    programs: bool = True
    hide: bool = False
    source: str = "user"    # "user", the ignore file that says so, or "app"
    path: Path = field(default=None, compare=False)

    @property
    def shown(self) -> str:
        return "" if self.hide else self.name


def strictest(found) -> Lock | None:
    found = [lock for lock in found if lock is not None]
    if not found:
        return None
    first = max(found, key=lambda lock: WHO.index(lock.who))
    return Lock(first.name, first.rule, first.who, all(lock.programs for lock in found), any(lock.hide for lock in found),
                first.source, first.path)


def project_key(project) -> str:
    return hashlib.sha1(os.path.normcase(os.path.abspath(str(project))).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def clean_choice(row) -> dict:
    row = row if isinstance(row, dict) else {}
    return {"who": row.get("who") if row.get("who") in WHO else "ask", "programs": row.get("programs") is not False, "hide": bool(row.get("hide"))}


def line_for(relative: str, folder=False) -> str:
    """The line that closes one file or folder and nothing else of its name."""
    text = re.sub(r"([\\*?\[])", r"\\\1", relative.replace("\\", "/").strip("/"))
    if text.endswith(" "):
        text = text[:-1] + "\\ "
    return "/" + text + ("/" if folder else "")


def clean_rule(row) -> dict:
    row = row if isinstance(row, dict) else {"rule": row}
    text = str(row.get("rule") or "").strip()
    if not text or len(text) > 1000 or "\n" in text or text.startswith(("#", "!")):
        raise ValueError("lockRuleInvalid")
    return {"id": str(row.get("id") or secrets.token_hex(6))[:40], "rule": text,
            **clean_choice(row)}


class LockList:
    """The locks of one project. home: the project; roots: the folders its chats work in (a branch's own
    folder, the workspace's others): a line about "config/keys" covers that path in each of them."""

    def __init__(self, data, home, roots=(), others=True):
        self.data, self.home = Path(data), Path(os.path.realpath(home))
        self.roots = list(dict.fromkeys([self.home, *(Path(os.path.realpath(root)) for root in roots)]))
        self.folder = self.data / "locks" / project_key(self.home)
        self.path = self.folder / "locks.json"
        self.others, self.broken = others, False
        self.rules, self.seen = [], {}
        self.file_rules = {}         # a line of an ignore file -> what the user chose for it: who, programs, hide
        self.home_lock = {"on": False, "hosts": []}  # nothing leaves the project but for these addresses
        self.left = []               # suggestions the user does not want
        self.closed_chats = []       # folders of chats that read closed files: their history tells of them
        self.lock = threading.RLock()
        self.stamp, self.ids, self.walked_at, self.known = None, {}, 0.0, {}
        self.load()

    # Kept -----------------------------------------------------------------------------------
    def load(self):
        with self.lock:
            try:
                kept = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
                self.rules = [clean_rule(row) for row in kept.get("rules") or []]
                self.seen = {str(name): [str(text) for text in texts] for name, texts in (kept.get("seen") or {}).items()}
                self.others = bool(kept.get("others", self.others))
                self.closed_chats = [str(name) for name in kept.get("closed_chats") or []]
                self.file_rules = {str(line): clean_choice(row) for line, row in (kept.get("file_rules") or {}).items()}
                home = kept.get("home_lock") or {}
                self.home_lock = {"on": bool(home.get("on")), "hosts": [str(host) for host in home.get("hosts") or []]}
                self.left = [str(name) for name in kept.get("left") or []]
                self.broken = False
            except (OSError, ValueError, AttributeError, TypeError):
                self.broken = True
            self.stamp = self.stamp_now()
            self.known_shares()

    def known_shares(self):
        places = [*map(str, self.roots), *(os.path.realpath(whole) for row in self.rules if (whole := absolute(row["rule"])))] if NT else []
        SHARES.update(fold(PureWindowsPath(place).drive).replace("/", "\\") for place in places if elsewhere(place))

    def stamp_now(self):
        try:
            stat = self.path.stat()
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        atomic_json(self.path, {"version": 1, "project": str(self.home), "rules": self.rules, "seen": self.seen,
                                "others": self.others, "closed_chats": self.closed_chats, "file_rules": self.file_rules,
                                "home_lock": self.own_home_lock(), "left": self.left})
        self.stamp = self.stamp_now()

    def own_home_lock(self) -> dict:
        return self.home_lock

    def fresh(self):
        """The app changed the list while a chat's engine holds it."""
        if self.stamp_now() != self.stamp:
            self.load()
            self.known.clear()
            self.walked_at = 0.0

    def set_rules(self, rows):
        """The user's word, from the settings page or a file's menu."""
        if len(rows) > RULES:
            raise ValueError("lockTooMany")
        with self.lock:
            self.rules = [clean_rule(row) for row in rows]
            self.save()
            self.known_shares()
            self.known.clear()
            self.walked_at = 0.0

    # Ignore files ----------------------------------------------------------------------------
    def ignore_files(self):
        """[(name in the project, its folder, the texts that hold)] of each ignore file, .aiignore in any
        folder and the others at the top. A new text is remembered; one that no longer says all the last
        one did holds together with it."""
        changed, found = False, {}
        names = [OWN_FILE, *(OTHERS if self.others else ())]
        nested = [name for name in self.known.get("nested", ()) if name not in names]
        for name in [*names, *nested]:
            for root in self.roots:
                file = root / name
                try:
                    if not file.is_file():
                        continue
                    text = file.read_bytes()[:200_000].decode("utf-8-sig", "replace")
                except OSError:
                    text = "*"  # there and cannot be read: what it closes is not known
                found.setdefault(name, []).append(text)
        for name, texts in found.items():
            held = self.seen.get(name, [])
            for text in texts:
                if text in held:
                    continue
                held = [text if adds(old, text) else old for old in held]
                held = list(dict.fromkeys(held if text in held else [*held, text]))[-TEXTS:]
                changed = True
            self.seen[name] = held
        if changed:
            try:
                self.save()
            except OSError:
                pass  # held in memory for as long as this process lives
        out = []
        for name, texts in self.seen.items():
            if Path(name).name != OWN_FILE and not self.others:
                continue
            out.append((name, name.rpartition("/")[0], texts))
        return out

    def waiting(self) -> list[dict]:
        """Ignore files that say less than they did: what they no longer close stays closed until the
        user agrees (accept)."""
        rows = []
        for name, _folder, texts in self.ignore_files():
            now = self.read_now(name)
            gone = [line for text in texts for line in text.splitlines()
                    if compiled(line) and not compiled(line)[1] and line.strip() not in {row.strip() for row in now.splitlines()}]
            excepted = [line for line in now.splitlines() if compiled(line) and compiled(line)[1]
                        and any(line not in text.splitlines() for text in texts)]
            if gone or excepted:
                rows.append({"file": name, "gone": list(dict.fromkeys(gone)), "excepted": excepted})
        return rows

    def read_now(self, name) -> str:
        for root in self.roots:
            try:
                return (root / name).read_bytes()[:200_000].decode("utf-8-sig", "replace")
            except OSError:
                continue
        return ""

    def accept(self, name, keep=False):
        """The user agrees with what the ignore file says now. keep: what it no longer closes becomes
        their own lock, and the file's change is settled all the same."""
        if keep:
            gone = [line for row in self.waiting() if row["file"] == name for line in (*row["gone"], *(one[1:] for one in row["excepted"]))]
            folder = name.rpartition("/")[0]
            own = {row["rule"] for row in self.rules}
            lines = [line if not folder else line_for(folder)[1:] + "/" + ("" if "/" in line.strip().rstrip("/") else "**/") + line.lstrip("/")
                     for line in dict.fromkeys(gone)]
            self.set_rules([*self.rules, *({"rule": line.strip(), **(self.file_rules.get(line.strip()) or {})} for line in lines if line.strip() not in own)])
        with self.lock:
            text = self.read_now(name)
            if text:
                self.seen[name] = [text]
            else:
                self.seen.pop(name, None)
            self.save()
            self.known.clear()

    # Asking ----------------------------------------------------------------------------------
    def built_in(self, target: Path) -> Lock | None:
        """The list itself and the settings that switch it off, the answers about secrets, the chats' own
        database, the chats that read closed files, and the app's own code: an agent that may not open a
        file could otherwise change what keeps it from the file. Whoever works on the app itself, with its
        folder as the project, has the code open."""
        for folder in OWN_CODE:
            if target.is_relative_to(folder) and not any(folder.is_relative_to(root) for root in self.roots):
                return Lock(target.name, "", "nobody", False, False, "app", target)
        try:
            inside = target.relative_to(os.path.realpath(self.data)).as_posix().casefold()
        except ValueError:
            return None
        if inside in {"locks", "secrets", "engine-code"} or inside.startswith(("locks/", "secrets/", "engine-code/", "settings.json", "sessions.sqlite3")):
            return Lock(target.name, "", "nobody", False, False, "app", target)
        for chat in self.chats_that_read():
            if inside == "runtime/" + chat.casefold() or inside.startswith("runtime/" + chat.casefold() + "/"):
                return Lock(target.name, "", "nobody", False, False, "app", target)
        return None

    def chats_that_read(self):
        return self.closed_chats

    def of(self, path, base=None, own_chat="") -> Lock | None:
        """The lock on a file or a folder, whatever way it is named; None when it is open."""
        with self.lock:
            self.fresh()
            target = real(path, base or self.home)
            found = self.of_real(target, own_chat)
            if found is None and self.ids:
                same = self.ids.get(identity(target))
                if same is not None and same != target:
                    found = self.of_real(same, own_chat)  # another name of a closed file: a hard link
            return found

    def of_real(self, target: Path, own_chat="") -> Lock | None:
        own = self.built_in(target)
        if own is None:
            return self.by_list(target)
        # A copy kept for "undo" may be of a closed file (engine/lock_adds.py): no chat needs one, its own neither.
        if own_chat and target.suffix != ".bak" and target.is_relative_to(Path(os.path.realpath(self.data)) / "runtime" / own_chat):
            return self.by_list(target) if agent_trash.was(target) is not None else None
        return own

    def told(self, relative: str, target: Path) -> str:
        """The name a lock goes by: the path in the project."""
        return relative

    def by_list(self, target: Path) -> Lock | None:
        """The lock this list puts on a file or a folder."""
        relative, inside = self.relative(target)
        name = self.told(relative, target)
        if self.broken and inside:
            return Lock(name, "", "nobody", False, False, "app", target)
        is_dir = is_folder(target)
        found = []
        for row in self.rules:
            rule = row["rule"]
            whole = absolute(rule)
            if whole:
                place = whole if WILD.search(whole) or foreign(whole) else os.path.realpath(whole)
                hit = bool(covered(["/" + Path(place).as_posix().lstrip("/")], target.as_posix().lstrip("/"), is_dir))
            else:
                hit = bool(covered([rule], relative, is_dir))
            if hit:
                found.append(Lock(name, rule, row["who"], row["programs"], row["hide"], "user", target))
        if inside:
            for file, folder, texts in self.known_files():
                if folder and not fold(relative).startswith(fold(folder) + "/"):
                    continue
                below = relative[len(folder) + 1:] if folder else relative
                for text in texts:
                    line = covered(tuple(text.splitlines()), below, is_dir)
                    if line:
                        chosen = self.file_rules.get(line.strip()) or {}
                        found.append(Lock(name, line, chosen.get("who", "ask"), chosen.get("programs", True), chosen.get("hide", False),
                                          file, target))
                        break
        was = agent_trash.was(target)
        if was is not None and not found:  # an agent deleted it: closed as at its own place
            return next(filter(None, (self.by_list(root / was) for root in self.roots)), None)
        return strictest(found)

    def known_files(self):
        now = time.monotonic()
        if self.known.get("until", 0) < now:
            self.known["files"] = self.ignore_files()
            self.known["until"] = now + 1.0
        return self.known["files"]

    def relative(self, target: Path) -> tuple[str, bool]:
        best = None
        for root in self.roots:
            try:
                inside = target.relative_to(root).as_posix()
            except ValueError:
                continue
            if best is None or len(inside) < len(best):
                best = inside
        if best is not None:
            return best, True
        return target.as_posix().lstrip("/"), False

    def active(self) -> bool:
        """Whether anything is closed at all: with nothing closed no request is looked at."""
        with self.lock:
            self.fresh()
            return self.broken or self.home_lock["on"] or bool(self.rules) or any(texts for _name, _folder, texts in self.known_files())

    # The closed files there are ----------------------------------------------------------------
    def quick(self):
        """One pattern for everything that may close something: a project has far more files than locks,
        and only those it takes are looked at line by line."""
        parts = []
        for prefix, lines in [("", [row["rule"] for row in self.rules if not absolute(row["rule"])]),
                              *((folder, text.splitlines()) for _name, folder, texts in self.known_files() for text in texts)]:
            for line in lines:
                rule = compiled(line)
                if rule and not rule[1]:
                    parts.append((re.escape(fold(prefix) + "/") if prefix else "") + "(?:" + rule[0].pattern + ")")
        if self.broken or any(WILD.search(absolute(row["rule"])) for row in self.rules):
            return None
        return re.compile("|".join(dict.fromkeys(parts))) if parts else re.compile(r"(?!)")

    def files(self, age=0.0) -> dict[Path, Lock]:
        """The closed files in the project's folders. age: how old the last look may be, in seconds."""
        with self.lock:
            self.fresh()
            if self.walked_at and time.monotonic() - self.walked_at <= age:
                return dict(self.known.get("closed") or {})
            closed, nested, count = {}, set(), 0
            quick = self.quick()
            for root in self.roots:
                skip = len(str(root)) + (0 if str(root).endswith(os.sep) else 1)
                waiting = [(root, False)]
                while waiting and count < WALKED:
                    folder, inside_lock = waiting.pop()
                    try:
                        entries = list(os.scandir(folder))
                    except OSError:
                        continue
                    for entry in entries:
                        count += 1
                        may = inside_lock or quick is None or quick.fullmatch(fold(entry.path[skip:].replace(os.sep, "/")))
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                lock = self.of_real(Path(entry.path)) if may else None
                                if entry.name not in UNWALKED or lock is not None:
                                    waiting.append((Path(entry.path), inside_lock or lock is not None))
                                continue
                            if not may and entry.name != OWN_FILE:
                                continue
                            if not entry.is_file(follow_symlinks=False):
                                continue
                        except OSError:
                            continue
                        path = Path(entry.path)
                        if entry.name == OWN_FILE and folder != root:
                            nested.add(path.relative_to(root).as_posix())
                        lock = self.of_real(path)
                        if lock is not None:
                            closed[path] = lock
            if nested - set(self.known.get("nested", ())):
                # An .aiignore further down was found on the way: what it closes may lie behind us.
                self.known["nested"], self.known["until"] = nested, 0
                return self.files()
            for row in self.rules:  # a file named by its whole path, outside the project
                place = Path(absolute(row["rule"]) or ".")
                if place.is_absolute() and not WILD.search(row["rule"]):
                    for path in ([place] if place.is_file() else list(place.rglob("*"))[:5000] if place.is_dir() else []):
                        if path.is_file():
                            closed[Path(os.path.realpath(path))] = self.of_real(Path(os.path.realpath(path)))
            closed = {path: lock for path, lock in closed.items() if lock is not None}
            self.ids = {one: path for path in closed if (one := identity(path)) is not None}
            self.known["closed"], self.walked_at = closed, time.monotonic()
            return dict(closed)

    def under(self, folder: Path, age=2.0) -> list[Lock]:
        """The locks on files inside a folder."""
        return [lock for path, lock in self.files(age).items() if path.is_relative_to(folder)]

    def suggestions(self) -> list[str]:
        """Files that usually hold secrets and are not closed yet, for the page to offer."""
        found = []
        for root in self.roots[:1]:
            count = 0
            for folder, folders, names in os.walk(root):
                folders[:] = [name for name in folders if name not in UNWALKED]
                for name in names:
                    count += 1
                    path = Path(folder) / name
                    relative = path.relative_to(root).as_posix()
                    if relative not in self.left and not NOT_SUGGESTED.search(name) and covered(SUGGESTED, name) and self.of_real(path) is None:
                        found.append(relative)
                if count > WALKED or len(found) >= 200:
                    break
        return found

    # The whole project ---------------------------------------------------------------------------
    def set_home(self, on=None, add="", remove=""):
        """Nothing leaves the project but for the addresses of the list."""
        from .program_scope import read_rule
        with self.lock:
            hosts = [host for host in self.home_lock["hosts"] if host != remove]
            if str(add).strip():
                text = re.sub(r"(?i)^(?:https?|ssh|git)://", "", str(add).strip()).rstrip("/").rpartition("@")[2]
                try:
                    read_rule(text, wide=True)
                except ValueError:
                    raise ValueError("lockHostInvalid") from None
                hosts = list(dict.fromkeys([*hosts, text]))[:200]
            self.home_lock = {"on": self.home_lock["on"] if on is None else bool(on), "hosts": hosts}
            self.save()

    def lets_out(self, address) -> bool:
        """Whether an address (a host, host:port or a URL) is one a closed project may reach."""
        from .program_scope import Scope, Unreadable, own, read
        self.fresh()
        if not self.home_lock["on"]:
            return True
        try:
            place = read(str(address))
            if place is None:
                return False
            if all(own(host) for host in place.hosts):
                return True
            # An address with no port, as a command names it, is the same place as the one with.
            return Scope([], [], self.home_lock["hosts"]).decide(place, (), True).kind in {"helper", "inner", "unclear"}
        except (Unreadable, ValueError):
            return False

    def close_chat(self, chat: str):
        """A chat read a closed file: its own folder (its history, its long outputs) is closed to others."""
        with self.lock:
            self.fresh()
            if chat not in self.closed_chats:
                self.closed_chats.append(chat)
                self.save()


class Beside(LockList):
    """The list of another project, as a chat meets it: its files go by their whole path there, since both projects may
    have a .env. saved: False for a folder that has an ignore file and never was a project here."""

    def __init__(self, data, home, saved=True):
        self.saved = saved
        super().__init__(data, home)

    def told(self, relative, target):
        return target.as_posix()

    def save(self):
        if self.saved:
            super().save()
        else:
            self.stamp = self.stamp_now()


class ChatLocks(LockList):
    """What is closed to one chat. A file the user closed is closed from wherever a chat reaches it: one in a folder of
    the project, a chat of another project, the second folder of a workspace. So each file is asked about by itself: by
    the list of the chat's project, by that of every known project the file lies in (a branch's folder counts as its
    project), and by the ignore files in the folders above it."""

    def __init__(self, data, home, roots=()):
        self._home_lock = {"on": False, "hosts": []}
        self.lists, self.listed_at, self.above, self.trees, self.says, self.met = {}, 0.0, {}, {}, {}, set()
        super().__init__(data, home, roots)

    # The other lists -------------------------------------------------------------------------
    def beside(self) -> list[LockList]:
        """The lists of the other projects, those with something closed first."""
        now = time.monotonic()
        if now - self.listed_at > 1.0 or not self.listed_at:
            self.listed_at, seen = now, set()
            for path in (self.data / "locks").glob("*/locks.json"):
                key = path.parent.name
                seen.add(key)
                if key == self.folder.name or key in self.lists:
                    continue
                try:
                    project = json.loads(path.read_text(encoding="utf-8")).get("project") or ""
                except (OSError, ValueError, AttributeError):
                    project = ""  # what it closes cannot be read, nor whose it is: the app says so on its page
                if project and Path(project).is_dir():
                    one = self.lists[key] = Beside(self.data, project)
                    self.says.clear()
                    if any(root.is_relative_to(one.home) or one.home.is_relative_to(root) for root in self.roots):
                        self.met.add(key)
            for key in set(self.lists) - seen:
                del self.lists[key]
                self.says.clear()
        return list(self.lists.values())

    def about(self, target: Path) -> list[tuple[LockList, Path]]:
        """(a list that has a say about a file, the file as that list knows it)."""
        lists, folder, now = self.beside(), target.parent, time.monotonic()
        if foreign(target):  # no project and no ignore file of the user's lies there: only a lock by a whole path has a say
            return [(one, target) for one in lists if any(absolute(row["rule"]) for row in one.rules)]
        held = self.says.get(folder)
        if held is None or held[0] < now:  # a search asks about every file of a folder
            if len(self.says) > 20_000:
                self.says.clear()
            held = self.says[folder] = now + 1.0, self.about_folder(folder, lists)
        # A lock by a whole path may be on a file outside its project.
        return [(one, place / target.name) for one, place in held[1]] + [
            (one, target) for one in lists if any(absolute(row["rule"]) for row in one.rules) and all(one is not other for other, _place in held[1])]

    def about_folder(self, folder: Path, lists) -> list[tuple[LockList, Path]]:
        """(a list that has a say about the files in a folder, the folder as that list knows it)."""
        found, places = [], [folder, *(place.parent for place in self.in_the_project(folder / "x"))]
        for one in lists:
            place = next((place for place in places if place.is_relative_to(one.home)), None)
            if place is not None:
                self.met.add(one.folder.name)
                found.append((one, place))
        inside = next((root for root in self.roots if folder.is_relative_to(root)), None)
        known = [one.home for one, _place in found]
        for above in inside.parents if inside else (folder, *folder.parents):
            if above not in known and above not in self.roots:
                one = self.by_folder(above)
                if one is not None:
                    found.append((one, folder))
        return found

    def by_folder(self, folder: Path) -> LockList | None:
        """The ignore files in a folder that is no project known here."""
        now, held = time.monotonic(), self.above.get(folder)
        if held is None or held[0] < now:
            there = held[1] if held else None
            if not any((folder / name).is_file() for name in (OWN_FILE, *OTHERS)):
                there = None
            elif there is None:
                there = Beside(self.data, folder, saved=False)
            if len(self.above) > 5000:
                self.above.clear()
            held = self.above[folder] = now + 2.0, there
        return held[1]

    def in_the_project(self, target: Path) -> list[Path]:
        """The same file in the project itself, when it lies in the folder of one of its branches (a git worktree)."""
        now, held = time.monotonic(), self.trees.get(target.parent)
        if held is None or held[0] < now:
            if len(self.trees) > 20_000:
                self.trees.clear()
            held = self.trees[target.parent] = (now + 5.0, *self.tree_of(target.parent))
        return [held[2] / target.relative_to(held[1])] if held[2] is not None else []

    @staticmethod
    def tree_of(folder: Path):
        """(the top folder of a branch's own copy, the project it is of), or two times None."""
        for top in (folder, *folder.parents):
            mark = top / ".git"
            try:
                if not mark.exists():
                    continue
                place = None if mark.is_dir() else re.match(r"gitdir:\s*(.+?)[\\/]\.git[\\/]worktrees[\\/][^\\/]+\s*$",
                                                            mark.read_text(encoding="utf-8", errors="replace")[:4000])
                return (top, Path(os.path.realpath(place.group(1)))) if place else (None, None)
            except (OSError, ValueError):
                break
        return None, None

    # Asking ----------------------------------------------------------------------------------
    def chats_that_read(self):
        return [*self.closed_chats, *(chat for one in self.beside() for chat in one.closed_chats)]

    def of_real(self, target, own_chat=""):
        own = super().of_real(target, own_chat)
        if own is not None and own.source == "app":
            return own
        return self.joined(own, target)

    def of(self, path, base=None, own_chat=""):
        found = super().of(path, base, own_chat)
        if found is None:
            target = real(path, base or self.home)
            for one in self.near():
                same = one.ids.get(identity(target)) if one.ids else None
                if same is not None and same != target:
                    return one.by_list(same)
        return found

    def joined(self, own, target):
        found = [own]
        for one, place in self.about(target):
            one.fresh()
            lock = one.by_list(place)
            if lock is None and one.home_lock["on"] and not foreign(target) and target.is_file():
                # All of that project is closed: only models of the user's own work there.
                lock = Lock(target.as_posix(), "", "own", True, False, "home", target)
            found.append(lock)
        lock = strictest(found)
        if lock is None:
            return None
        return Lock(own.name if own is not None else target.as_posix(), lock.rule, lock.who, lock.programs, lock.hide, lock.source, target)

    def near(self) -> list[LockList]:
        """The other projects this chat works in or has come to: only these are walked through."""
        return [one for one in self.beside() if one.folder.name in self.met]

    def active(self) -> bool:
        return super().active() or any(one.active() for one in self.beside()) or \
            any(self.by_folder(folder) is not None for root in self.roots for folder in root.parents)

    def files(self, age=0.0):
        found = super().files(age)
        for one in self.near():
            for path, lock in one.files(max(age, 30.0)).items():
                if path not in found:
                    found[path] = self.of_real(path) or lock
        return found

    def under(self, folder, age=2.0):
        for one in self.beside():
            if one.home.is_relative_to(folder) or folder.is_relative_to(one.home):
                self.met.add(one.folder.name)
        found = super().under(folder, age)
        return found + [Lock(one.home.as_posix(), "", "own", True, False, "home", one.home) for one in self.near()
                        if one.home_lock["on"] and (one.home.is_relative_to(folder) or folder.is_relative_to(one.home))]

    # The whole project closed ------------------------------------------------------------------
    @property
    def home_lock(self):
        """Also when the chat's folder is one inside a closed project."""
        if not self._home_lock["on"]:
            for one in self.beside():
                if self.home.is_relative_to(one.home):
                    one.fresh()
                    if one.home_lock["on"]:
                        return one.home_lock
        return self._home_lock

    @home_lock.setter
    def home_lock(self, value):
        self._home_lock = value

    def own_home_lock(self):
        return self._home_lock


def adds(old: str, new: str) -> bool:
    """Whether new closes all that old did: every line of old in its order, no new exception."""
    before = [line.rstrip() for line in old.splitlines() if compiled(line)]
    after = [line.rstrip() for line in new.splitlines() if compiled(line)]
    at = iter(after)
    if not all(line in at for line in before):
        return False
    rest = list(after)
    for line in before:
        rest.remove(line)
    return not any(compiled(line)[1] for line in rest)
