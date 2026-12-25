"""The app's side of the user's own secrets (Settings -> Locks -> Secrets): the list, where the values are
kept, and a file as a model would see it. Where a value is hidden is decided in services/named_secrets.py,
where it may go back in engine/secret_keeper.py.

A value lies where the app's keys do (Windows data protection, the system's keyring), or is taken each time
from a variable of the environment or from a command of the user's own, such as a password manager's. The
settings file holds only what the list shows; the page gets a value only when the user presses "Show"."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid

from sim_gui.engine.secret_keeper import Places
from sim_gui.engine.secret_mask import NOT_A_SECRET, Mask, chat_salt
from sim_gui.secret_cover import SecretCover
from sim_gui.services import named_secrets
from sim_gui.services.locks import UNWALKED, real
from sim_gui.services.named_secrets import KINDS, LOGIN_WORDS, NamedSecrets, Secret, SETTINGS_FILE, line_mark, segments
from sim_gui.services.secrets import forget_key, protect, unprotect

SOURCES = ("kept", "env", "command")
MOST, LONGEST = 300, 4000
COMMAND_TIME = 10   # seconds for a command that gives a value
TRY_AGAIN = 60.0    # seconds before one that gave nothing is asked again: a message does not wait for it each time
READ_LIMIT = 400_000
WHOLE, AROUND = 300, 2  # lines shown of a file: all of a short one, else those near a place
LINE = 240
GIVEN = re.compile(r"""(?m)^[ \t]*(?:export[ \t]+|set[ \t]+|-[ \t]+)?["']?([A-Za-z_][\w.-]{0,80})["']?[ \t]*[:=][ \t]*(?:"([^"\n]*)"|'([^'\n]*)'|([^\s"'#,;]+))""")
WALKED, FOUND = 20_000, 100


def slug(label: str) -> str:
    """The name as it stands in a placeholder: "shop password" is [[SECRET:shop_password]]."""
    return re.sub(r"[^\w.-]+", "_", label).strip("_.-")[:60]


def kind_of(name: str) -> str:
    found = segments(name)
    if found & {"token", "tok", "key", "apikey", "bearer"}:
        return "token"
    return "login" if found & LOGIN_WORDS and not found & named_secrets.PASSWORD_WORDS else "password"


def names_a_secret(name: str) -> bool:
    found = segments(name)
    return bool(found & (LOGIN_WORDS | named_secrets.PASSWORD_WORDS)) or "key" in found and len(found) > 2


# Fields of a chat that are never anybody's text: with one of them changed, the chat could not be opened again.
FIXED = {"id", "message_id", "call_id", "tool_call_id", "type", "role", "state", "status", "output", "media", "created", "updated", "at"}


def without_secrets(value, mask, path=""):
    """A chat, or the engine's memory of it, with marks in place of the secrets. path: the file a text comes from."""
    if isinstance(value, str):
        return mask.text(value, path)
    if isinstance(value, list):
        return [without_secrets(item, mask, path) for item in value]
    if isinstance(value, dict):
        args = value.get("args")
        path = str(args.get("path") or args.get("file_path") or "") if isinstance(args, dict) else path
        return {key: item if key in FIXED else without_secrets(item, mask, path) for key, item in value.items()}
    return value


class SecretDesk:
    def __init__(self, bridge):
        self.bridge = bridge
        self.places = Places(Path(bridge.settings.directory) / "secrets" / "places.json")
        self.told = {}   # a command -> what it gave: asked once, and again when the user saves it
        self.failed = {}  # a command -> when it gave nothing
        self.lock = threading.RLock()
        self.mask = Mask()  # for what the app itself sends to a model
        self.cover = SecretCover(self)

    # The list -----------------------------------------------------------------------------------------
    @property
    def rows(self) -> list[dict]:
        return self.own("own_secrets", [])

    @property
    def kept(self) -> dict:
        return self.own("protected_own_secrets", {})

    def own(self, key, empty):
        """The settings' own list, made when there is none (never the shared default)."""
        values = self.bridge.settings.values
        if not values.get(key):
            values[key] = empty
        return values[key]

    def value(self, row) -> str:
        """The value now; "" when it cannot be had."""
        try:
            if row["source"] == "env":
                return clean(os.environ.get(row["from"], ""))
            if row["source"] == "command":
                return self.command(row["from"])
            return unprotect(self.kept.get(row["id"], ""))
        except (OSError, ValueError, RuntimeError):
            return ""

    def command(self, text) -> str:
        with self.lock:
            if text not in self.told:
                if time.monotonic() - self.failed.get(text, -TRY_AGAIN) < TRY_AGAIN:
                    return ""
                try:
                    done = subprocess.run(text, shell=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=COMMAND_TIME,
                                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                    lines = done.stdout.decode("utf-8", "replace").strip().splitlines() if done.returncode == 0 else []
                except (OSError, subprocess.SubprocessError):
                    lines = []
                if not lines:
                    self.failed[text] = time.monotonic()  # a password manager may have been locked
                    return ""
                self.told[text] = clean(lines[0])
            return self.told[text]

    def warm(self):
        """Commands that give values, asked ahead of the first message."""
        for row in list(self.rows):
            if row["source"] == "command":
                self.value(row)

    def secrets(self) -> list[dict]:
        """What a chat's engine is told of them."""
        return [{"name": slug(row["name"]), "label": row["name"], "value": value, "kind": row["kind"], "everywhere": bool(row.get("everywhere")),
                 "not_here": list(row.get("not_here") or [])}
                for row in list(self.rows) if len(value := self.value(row)) >= named_secrets.SHORTEST]

    def request_mask(self) -> dict:
        """What goes with each message: the found secrets' settings and the user's own."""
        values, secrets = self.bridge.settings.values, self.secrets()
        had = {row["label"] for row in secrets}
        return {"mode": values.get("secret_mask", "off"), "words": str(values.get("secret_mask_words") or ""),
                "secrets": secrets, "names_mode": values.get("secrets_mode", "all"),
                # The values that cannot be had now, so nothing hides them: the chat says so.
                "missing": [row["name"] for row in list(self.rows) if row["name"] not in had]}

    def for_a_file(self, runtime, known=()) -> Mask:
        """What hides secrets in a chat that is saved to a file: all of the user's own and what looks like a key to anyone,
        whatever a model of theirs may see. The marks are those of the chat."""
        mask = Mask()
        mask.configure("all", self.bridge.settings.values.get("secret_mask_words") or "", known, chat_salt(runtime), self.secrets(), "all")
        return mask

    def request(self, httpx, request):
        """What the app itself sends to a model (a title, a judge, embeddings): the same names in it."""
        if not self.rows:
            return request
        self.mask.configure("off", "", (), b"app", self.secrets(), self.bridge.settings.values.get("secrets_mode", "all"))
        return self.mask.request(httpx, request)

    # What the page asks ------------------------------------------------------------------------------------
    def call(self, method, args, project=""):
        """The page's requests, in a thread of their own: a command or a large project takes a while."""
        if method == "secrets_reveal":
            return self.value(self.row(args))
        if method == "secrets_peek":
            return self.cover.value(self.bridge.session(args["id"]), str(args.get("mark") or ""))
        if method == "secrets_advice":
            return named_secrets.advice(clean(args.get("value")), str(args.get("kind") or ""))
        if method == "secrets_find":
            return self.find(project)
        if method == "secrets_files":
            return self.files(project)
        if method == "secrets_look":
            return self.look(project, str(args.get("path") or ""))
        change = {"secrets_save": self.save, "secrets_remove": self.remove, "secrets_choose": self.choose, "secrets_excuse": self.excuse,
                  "secrets_unexcuse": self.unexcuse, "secrets_include": self.include, "secrets_forget": self.forget, "secrets_mode": self.set_mode, "secrets_cover": self.set_cover, "secrets_take": self.take,
                  "secrets_move": self.move, "secrets_view": None}
        if method not in change:
            raise ValueError("Unknown request")
        with self.lock:
            if change[method] is not None:
                change[method](args, project)
        return self.view(project)

    def row(self, args) -> dict:
        found = next((row for row in self.rows if row["id"] == str(args.get("secret") or "")), None)
        if found is None:
            raise ValueError("secretGone")
        return found

    def view(self, project="") -> dict:
        allowed, rows = self.places.rows(), []
        for row in list(self.rows):
            value = self.value(row)
            secret = Secret("x", value, row["kind"], bool(row.get("everywhere")))
            rows.append({**{key: row.get(key) for key in ("id", "name", "kind", "source", "from")}, "everywhere": bool(row.get("everywhere")),
                         "missing": len(value) < named_secrets.SHORTEST, "start": value[:2] if len(value) >= 8 else "",
                         "way": named_secrets.way(secret), "not_here": [place.get("path") or place["line"].replace("\0", "…") for place in row.get("not_here") or []],
                         "places": allowed.get(slug(row["name"]), [])})
        values = self.bridge.settings.values
        words = [line for line in str(values.get("secret_mask_words") or "").splitlines() if is_word(line)]
        return {"rows": rows, "mode": values.get("secrets_mode", "all"), "covered": bool(values.get("secrets_covered", True)), "words": len(words), "project": Path(project).name if project else ""}

    def keep(self):
        self.bridge.settings.keep()
        self.cover.forget()

    def save(self, args, project=""):
        """A new secret, or another name, kind or value for one that is there."""
        old = self.row(args) if args.get("secret") else None
        name = " ".join(str(args.get("name") or "").split())[:60]
        if not named_secrets.NAME.fullmatch(slug(name)):
            raise ValueError("secretNameEmpty")
        if any(row is not old and slug(row["name"]).casefold() == slug(name).casefold() for row in self.rows):
            raise ValueError("secretNameTaken")
        source = args.get("source") if args.get("source") in SOURCES else "kept"
        given = str(args.get("value") or "")
        where = given.strip()[:1000] if source != "kept" else ""
        if source == "kept":
            if given or old is None or old["source"] != "kept":
                if "\n" in given.strip() or len(given) > LONGEST:
                    raise ValueError("secretLong")
                if len(clean(given)) < named_secrets.SHORTEST:
                    raise ValueError("secretShort")
        elif not where and (old is None or old["source"] != source):
            raise ValueError("secretFromEmpty")
        if old is None and len(self.rows) >= MOST:
            raise ValueError("secretTooMany")
        row = old if old is not None else {"id": uuid.uuid4().hex[:12], "everywhere": False, "not_here": []}
        if old is not None and slug(old["name"]) != slug(name):
            self.places.rename(slug(old["name"]), slug(name))
        row.update(name=name, kind=args.get("kind") if args.get("kind") in KINDS else "password", source=source,
                   **{"from": where or (row.get("from") or "" if source != "kept" else "")})
        if source == "kept" and given:
            fresh = protect(clean(given))
            forget_key(self.kept.pop(row["id"], ""))
            self.kept[row["id"]] = fresh
        elif source != "kept":
            forget_key(self.kept.pop(row["id"], ""))
            self.told.pop(row["from"], None)
            self.failed.pop(row["from"], None)
        if old is None:
            self.rows.append(row)
        self.keep()

    def remove(self, args, project=""):
        row = self.row(args)
        forget_key(self.kept.pop(row["id"], ""))
        self.places.forget(slug(row["name"]))
        self.rows.remove(row)
        self.keep()

    def choose(self, args, project=""):
        self.row(args)["everywhere"] = bool(args.get("everywhere"))
        self.keep()

    def excuse(self, args, project=""):
        """The user's word that a place is not the secret: a line of it, or a whole file."""
        row = self.row(args)
        place = {"path": str(args["path"])[:1000]} if args.get("path") else {"line": str(args.get("line") or "")[:400]}
        value = self.value(row)
        if not any(place.values()) or value and value in "".join(place.values()):
            raise ValueError("secretGone")
        if place not in row.setdefault("not_here", []):
            row["not_here"] = [*row["not_here"], place][-500:]
            self.keep()

    def unexcuse(self, args, project=""):
        rows, at = self.row(args).get("not_here") or [], int(args.get("index", -1))
        if 0 <= at < len(rows):
            rows.pop(at)
            self.keep()

    def include(self, args, project=""):
        """A place excused before is the secret again: its line, or its whole file."""
        row = self.row(args)
        row["not_here"] = [place for place in row.get("not_here") or [] if place.get("line") != (args.get("line") or 0) and place.get("path") != (args.get("path") or 0)]
        self.keep()

    def forget(self, args, project=""):
        """An address allowed for good asks again."""
        self.places.forget(slug(self.row(args)["name"]), str(args.get("place") or ""))

    def set_mode(self, args, project=""):
        if args.get("mode") in {"all", "cloud", "off"}:
            self.bridge.settings.values["secrets_mode"] = args["mode"]
            self.keep()

    def set_cover(self, args, project=""):
        self.bridge.settings.values["secrets_covered"] = bool(args.get("on"))
        self.keep()

    # From the project, from the old list ------------------------------------------------------------------------
    def settings_files(self, project):
        """(path from the project, text) of its settings files."""
        root, count = Path(project), 0
        for folder, folders, names in os.walk(root):
            folders[:] = [name for name in folders if name not in UNWALKED]
            for name in sorted(names):
                count += 1
                path = Path(folder) / name
                if not SETTINGS_FILE.match(name):
                    continue
                try:
                    if path.is_symlink() or path.stat().st_size > READ_LIMIT:
                        continue
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                yield path.relative_to(root).as_posix(), text
            if count > WALKED:
                return

    def settings_in(self, project):
        """(file, name, value) of the logins, passwords and tokens in a project's settings files."""
        for file, text in self.settings_files(project):
            for match in GIVEN.finditer(text):
                value = next((part for part in match.groups()[1:] if part), "").strip()
                if names_a_secret(match[1]) and named_secrets.SHORTEST <= len(value) <= 500 and not NOT_A_SECRET.search(value) \
                        and value.casefold() not in {"true", "false", "null", "none", "undefined"} and "[[SECRET" not in value \
                        and not value.startswith(("$", "{", "%", "!", "process.", "os.", "env(")):
                    yield file, match[1], value

    def files(self, project) -> list[str]:
        """The files worth a look first: .env and its kin, then the other settings files nearest to the project's folder."""
        names = [file for file, _text in self.settings_files(project)] if project else []
        return sorted(names, key=lambda file: (not Path(file).name.startswith(".env"), file.count("/"), file))[:8]

    def find(self, project) -> list[dict]:
        known, found = {row["value"] for row in self.secrets()}, []
        for file, name, value in self.settings_in(project) if project else ():
            if value not in known:
                known.add(value)
                found.append({"file": file, "name": name, "kind": kind_of(name)})
                if len(found) >= FOUND:
                    break
        return found

    def take(self, args, project=""):
        """The chosen ones of what find() showed: the values are read from the files again."""
        chosen = {(str(row.get("file")), str(row.get("name"))) for row in args.get("picks") or [] if isinstance(row, dict)}
        for file, name, value in list(self.settings_in(project)) if project else ():
            if (file, name) in chosen:
                chosen.discard((file, name))
                self.add_free(name, kind_of(name), value)

    def add_free(self, name, kind, value):
        """A secret under the first free name like this one."""
        taken = {slug(row["name"]).casefold() for row in self.rows}
        free = next(text for number in range(1, 10_000) if slug(text := name if number == 1 else f"{name} {number}").casefold() not in taken)
        self.save({"name": free, "kind": kind, "source": "kept", "value": value})

    def move(self, args, project=""):
        """The words of the old list become secrets; its /patterns/ stay where they are."""
        values = self.bridge.settings.values
        lines, left = str(values.get("secret_mask_words") or "").splitlines(), []
        name = slug(str(args.get("name") or "")) and str(args["name"])[:40] or "Secret"
        known = {row["value"] for row in self.secrets()}
        for line in lines:
            word = line.strip()
            if not is_word(word):
                left.append(line)
            elif word not in known and len(self.rows) < MOST:
                known.add(word)
                self.add_free(f"{name} 1", "other", word)
        values["secret_mask_words"] = "\n".join(left)
        self.keep()

    # As a model would see it ---------------------------------------------------------------------------------------
    def look(self, project, path) -> dict:
        """A file's lines in pieces: {"t": text}, and for a place {"t", "secret": id, "name", "hidden", "doubt", "why", "mark"}."""
        place = real(path, project)
        root = Path(os.path.realpath(project)) if project else None
        if root is None:
            raise ValueError("secretNoProject")
        if not place.is_relative_to(root):
            raise ValueError("secretLookOutside")
        if not place.exists():
            raise ValueError("secretLookGone")
        try:
            raw = place.read_bytes()[:READ_LIMIT] if place.is_file() else None
        except OSError:
            raw = None
        if raw is None or b"\0" in raw[:4000]:
            raise ValueError("secretLookFile")
        text, relative = raw.decode("utf-8", "replace").replace("\r\n", "\n"), place.relative_to(root).as_posix()
        ids, labels = {slug(row["name"]): row["id"] for row in self.rows}, {slug(row["name"]): row["name"] for row in self.rows}
        book = NamedSecrets([Secret(row["name"], row["value"], row["kind"], row["everywhere"], tuple(row["not_here"])) for row in self.secrets()])
        hits, at, lines = book.look(text, relative), 0, []
        near = {number for hit in hits for number in range(text.count("\n", 0, hit.start) - AROUND, text.count("\n", 0, hit.start) + AROUND + 1)}
        rows = text.split("\n")
        for number, line in enumerate(rows):
            start, end = at, at + len(line)
            at = end + 1
            if len(rows) > WHOLE and number not in near:
                continue
            pieces, spot = [], start
            for hit in hits:
                if start <= hit.start < end:
                    pieces += [{"t": text[spot:hit.start]}, {
                        "t": labels[hit.secret.name] if hit.hidden else text[hit.start:hit.end], "secret": ids[hit.secret.name], "name": labels[hit.secret.name],
                        "hidden": hit.hidden, "doubt": hit.doubt, "why": hit.why, "mark": line_mark(text, hit.start, hit.end)}]
                    spot = hit.end
            pieces.append({"t": text[spot:end]})
            lines.append({"n": number + 1, "pieces": [short(piece, last=index == len(pieces) - 1) for index, piece in enumerate(pieces) if piece["t"]]})
            if len(lines) >= 1000:
                break
        return {"path": relative, "lines": lines, "hidden": sum(hit.hidden for hit in hits), "left": sum(not hit.hidden for hit in hits)}


def short(piece, last) -> dict:
    """A long line without its far parts: what stands next to a place stays."""
    text = piece["t"]
    if "secret" in piece or len(text) <= LINE:
        return piece
    return {"t": text[:LINE // 2] + " … " + ("" if last else text[-LINE // 2:])}


def clean(value: str) -> str:
    return str(value or "").strip().replace("\0", "")


def is_word(line: str) -> bool:
    line = line.strip()
    return len(line) >= 4 and not (len(line) > 2 and line.startswith("/") and line.endswith("/"))
