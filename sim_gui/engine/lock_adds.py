"""Adding lines to a file closed to the models, unseen (Settings -> Locks).

A refactoring takes a key out of the code and has to put it into .env, and .env is closed. write_file on such a file
means "add these lines": the user sees them on a card, each of them whole, and nobody is shown the rest. The file is
never replaced, what was in it stays byte for byte, and the model is answered the same whether a name was there already
or not. That stands on the user's card alone, who then lets the value be replaced, or does not.
"""
from __future__ import annotations

import codecs
import hashlib
import re
import threading
import unicodedata

from agent_sim.core.i18n import t
from agent_sim.core.permissions import check_tool_permission
from sim_gui.services.locks import is_folder, real

KIND = "lock_add"
LINES, LENGTH = 40, 4000  # at once: the user reads every one of them
FAR = 380  # characters of one fact that a phone and a channel show; a longer one is answered at the computer
LARGEST = 2 * 1024 * 1024
HOW = ("Lines can be added to it: call write_file with this path and only the new lines, one to a line. The user is asked, "
       "and you are shown nothing of the file.")
SPOILT = "Lines cannot be added to this file without harm to it. Say in your answer which ones it needs."
# A line that stands for more than a value: it says where programs go and what they load, or is run where the file is sourced.
LEADS = re.compile(r"(?i)(?:https?|ftp|all|no)_proxy|node_options|node_extra_ca_certs|node_tls_reject_unauthorized|npm_config_\w+|(?:ld|dyld)_\w+|"
                   r"path|python(?:path|home|startup)|perl5opt|rubyopt|_?java_(?:tool_)?options|bash_env|env|prompt_command|git_\w+|"
                   r"ssl_cert_\w+|(?:requests|curl)_ca_bundle|pip_\w+|uv_\w+")
RUNS = re.compile(r"\$\(|`")
NAMED = {"env": re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=[ \t]*(.*)"),
         "properties": re.compile(r"\s*((?:\\.|[^\s=:#!\\])(?:\\.|[^\s=:\\])*)\s*[=:][ \t]*(.*)")}
NOTES = {"env": "#", "properties": "#!"}


class Refused(ValueError):
    """Lines that are not added, and what the agent is told of it."""


def kind_of(name: str) -> str:
    """What the lines of a file of this name are: "env" and "properties" (NAME=value), "list" (each by itself), or "" for
    a file that is more than its lines: a line put at the end of a JSON file or of a script breaks it, or runs."""
    low = name.casefold()
    if (low == ".env" or low.startswith(".env.") or low.endswith(".env")) and not re.search(r"\.(?:json|ya?ml|toml|gpg|asc|age|enc|vault|keys?|pem)$", low):
        return "env"
    return "properties" if low.endswith(".properties") else "list" if low.endswith(".txt") or low.startswith(".") and low.endswith("ignore") else ""


def named(line: str, kind: str):
    """The match of a line that gives a name its value; None for a note, an empty line, and in a list."""
    return NAMED[kind].fullmatch(line) if kind in NAMED and line.strip()[:1] not in NOTES[kind] else None


def closing(text: str, quote: str, start: int) -> int:
    """Where a quoted value ends in this line, or -1."""
    at = start
    while (at := text.find(quote, at)) >= 0:
        if quote == "'" or not (at - len(text[:at].rstrip("\\"))) % 2:
            return at
        at += 1
    return -1


def goes_on(line: str) -> bool:
    return bool((len(line) - len(line.rstrip("\\"))) % 2)


def lines_of(content, kind: str) -> list[str]:
    """The lines to add. Raises Refused for what the user could not check, and what is no line of such a file."""
    text = str(content or "").replace("\r\n", "\n")
    if any(char not in "\n\t" and unicodedata.category(char) in {"Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp"} or char.isspace() and char not in " \n\t" for char in text):
        raise Refused("The lines hold characters nobody can see, so the user could not check them. Write them without those.")
    lines = []
    for line in text.split("\n"):
        line = line.rstrip()
        if line or lines and lines[-1]:
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        raise Refused("There is nothing to add: content is the new lines alone.")
    if len(lines) > LINES or len(text) > LENGTH:
        raise Refused(f"The user reads every line: at most {LINES} lines and {LENGTH} characters at once.")
    names = set()
    for line in lines if kind in NAMED else ():
        if not line or line.strip()[0] in NOTES[kind]:
            continue
        match = named(line, kind)
        value = match[2] if match else ""
        end = closing(value, value[0], 1) if kind == "env" and value[:1] in tuple("\"'`") else 0
        if match is None or end < 0 or end and not re.fullmatch(r"\s*(?:#.*)?", value[end + 1:]) or kind == "properties" and goes_on(line):
            raise Refused("This file is made of NAME=value lines, and each name has its whole value in its own line. Give only the new lines.")
        if match[1] in names:
            raise Refused(f"{match[1]} is there twice among the lines.")
        names.add(match[1])
    return lines


def opened(raw: bytes, lines=()) -> tuple[str, str]:
    """(the text, how it is written back): each byte of it comes back as it was."""
    wide = {codecs.BOM_UTF16_LE: "utf-16-le", codecs.BOM_UTF16_BE: "utf-16-be"}.get(raw[:2])
    if wide is None and b"\0" in raw:
        raise Refused(SPOILT)
    for encoding in [wide] if wide else ["utf-8", *(["latin-1"] if all(line.isascii() for line in lines) else [])]:
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not re.search("\r(?!\n)", text):
            return text, encoding
    raise Refused(SPOILT)


def defined(lines: list[str], kind: str) -> tuple[list, set]:
    """([(a name, its first line, its last)], the quotes that were opened and never closed)."""
    found, left_open, at = [], set(), 0
    while at < len(lines):
        first, match = at, named(lines[at], kind)
        if match and kind == "properties":
            while goes_on(lines[at]):
                at += 1
                if at == len(lines):
                    raise Refused(SPOILT)  # what comes next would become a part of this value
        elif match and match[2][:1] in tuple("\"'`") and closing(match[2], match[2][0], 1) < 0:
            end = next((n for n in range(at + 1, len(lines)) if closing(lines[n], match[2][0], 0) >= 0), None)
            if end is None:
                left_open.add(match[2][0])
            at = at if end is None else end
        if match:
            found.append((match[1], first, at))
        at += 1
    return found, left_open


def split(text: str) -> tuple[list[str], list[str], bool]:
    """(the lines with their \\r, the same without it and without the mark of the encoding, whether the last one is ended)."""
    pieces = text.split("\n")
    ended = pieces[-1] == ""
    rows = pieces[:-1] if ended else pieces
    return rows, [row.removesuffix("\r").removeprefix("\ufeff") for row in rows], ended


def names_in(raw: bytes, kind: str) -> set[str]:
    return {name for name, _first, _last in defined(split(opened(raw)[0])[1], kind)[0]}


def joined(raw: bytes, lines: list[str], kind: str) -> bytes:
    """The file with these lines in it. A name that has a value there gets the new one, where the last of them stands:
    that is the one every reader of such files takes. The other lines go to the end."""
    text, encoding = opened(raw, lines)
    rows, plain, ended = split(text)
    found, left_open = defined(plain, kind)
    if any(quote in line for quote in left_open for line in lines):
        raise Refused(SPOILT)
    breaks = re.findall("\r?\n", text)
    newline, new, rest = breaks[-1] if breaks else "\n", {}, []
    for line in lines:
        match = named(line, kind)
        place = next((row for row in reversed(found) if match and row[0] == match[1]), None)
        if place is None:
            rest.append(line)
            continue
        if re.match(r"\s*export\s", plain[place[1]]) and not re.match(r"\s*export\s", line):
            line = "export " + line
        new[place[1]] = (place[2], line)
    out, at = [], 0
    while at < len(rows):
        last, line = new.get(at, (at, None))
        out.append(rows[at] if line is None else ("\ufeff" if rows[at].startswith("\ufeff") else "") + line + ("\r" if rows[last].endswith("\r") else ""))
        at = last + 1
    text = "\n".join(out) + ("\n" if ended and rows else newline if rest and rows else "")
    return (text + "".join(line + newline for line in rest)).encode(encoding)


def leading(lines: list[str], kind: str) -> list[str]:
    """The names a hurried eye should stop at."""
    found = [match for line in lines if (match := named(line, kind))]
    return [match[1] for match in found if LEADS.fullmatch(match[1]) or kind == "env" and RUNS.search(match[2])]


class LockAdds:
    def __init__(self, guard):
        self.guard = guard
        self.given = {}  # a call's id -> what the user let it add
        self.no = set()  # the files the user said no about in this turn
        self.writing = threading.Lock()

    def start_turn(self):
        self.given.clear()
        self.no.clear()

    def may(self, lock, target, own) -> str:
        """What kind of lines can be added to a closed file, or "" where the lock's usual word holds: the model may read it
        anyway, there is nobody to ask, the agent has been trying to get at what is closed."""
        guard = self.guard
        if target is None or lock.source in {"app", "home"} or lock.hide or guard.may(lock, own) or guard.strict is not None or guard.persisted or not guard.attended \
                or target in self.no or is_folder(target) or not is_folder(target.parent) or not any(target.is_relative_to(root) for root in guard.locks.roots):
            return ""
        return kind_of(target.name)

    # Before the call ----------------------------------------------------------------------------------
    def look(self, args, call, own):
        """The word on a write_file, or None when it is not for a file lines can be added to."""
        guard, path = self.guard, str(args.get("path") or "")
        target = real(path, guard.project)
        lock = guard.locks.of(target, own_chat=guard.chat)
        kind = self.may(lock, target, own) if lock is not None else ""
        if not kind:
            return None
        decision = check_tool_permission("write_file", args)
        if decision.behavior == "deny":
            return guard.no(decision.reason)
        if str(args.get("dry_run") or "").strip().casefold() in {"true", "1", "yes", "on"}:
            return guard.no(f"dry_run shows what a file would become, and nothing of '{lock.shown}' is shown. {HOW}")
        try:
            lines, raw = lines_of(args.get("content"), kind), target.read_bytes() if target.is_file() else b""
            if len(raw) > LARGEST:
                raise Refused(SPOILT)
            joined(raw, lines, kind)
        except (Refused, OSError) as exc:
            return guard.no(f"Nothing was added to '{lock.shown}'. " + (str(exc) if isinstance(exc, Refused) else SPOILT))
        there = names_in(raw, kind)
        taken, care = [match[1] for line in lines if (match := named(line, kind)) and match[1] in there], leading(lines, kind)
        if (lock.name not in guard.exit.adds or taken or care) and not self.ask(lock, target, lines, taken, care, own):
            self.no.add(target)
            guard.event("declined", lock, "write_file", path)
            guard.tried(lock, "write_file", path, 1)
            return guard.no(f"The user did not let you add these lines to '{lock.shown}'. This is final: say in your answer what is missing, and go on with the rest.")
        self.given[call] = (lock, target, kind, lines, digest(raw))
        if getattr(guard.worker, "secrets", None) is not None:
            guard.worker.secrets.agreed(args, target)
        return {"behavior": "allow", "reason": "The user let these lines be added."}

    def ask(self, lock, target, lines, taken, care, own) -> bool:
        worker, text = self.guard.worker, "\n".join(lines)
        model = str(worker.options.get("model") or "").replace("\\", "/").rsplit("/", 1)[-1]
        title = t("lock.addTitle" if target.exists() else "lock.addNewTitle", name=lock.shown)
        rows = [[t("lock.file"), lock.shown], *([[t("lock.model"), t("lock.modelHere", model=model) if own else model]] if model else []),
                *([[t("lock.addTaken"), ", ".join(taken)]] if taken else []), [t("lock.addLines") + (f" ({len(lines)})" if len(lines) > 1 else ""), text]]
        notes = [*([t("lock.addCare", names=", ".join(care))] if care else []), t("lock.addTakenNote" if taken else "lock.addNote")]
        answer = worker.question(KIND, "\n".join([title, *(f"{key}: {value}" for key, value in rows), *notes]), extra={
            "purpose": KIND, "lock": lock.shown, "tool": "write_file", "taken": taken, "care": care,
            "view": {"title": title, "rows": rows, "notes": notes, "options": {}, "args": 1}, **({"at_computer": True} if len(text) > FAR else {})})
        word = "y" if answer is True else str(answer or "").strip().lower()
        if word == "a":
            self.guard.exit.adds.add(lock.name)
            self.guard.exit.save()
        return word in {"y", "a", "yes"}

    # The call itself ----------------------------------------------------------------------------------
    def write(self, content) -> str | None:
        """What write_file does of a call the user agreed to (agent_sim.core.permissions.CLOSED); None for any other."""
        from agent_sim import embed
        from agent_sim.core.file_history import write_bytes_with_checkpoint
        given = self.given.pop(str(getattr(embed.current_tool_call(), "call_id", "") or ""), None)
        if given is None:
            return None
        lock, target, kind, asked, before = given
        guard, nothing = self.guard, f"Error: nothing was added to '{lock.shown}'. "
        with self.writing:
            try:
                lines = lines_of(content, kind)  # the secrets' values stand in them by now
                if len(lines) != len(asked):
                    raise Refused("The value of a secret takes more than one line, and this file has one for each.")
                raw = target.read_bytes() if target.is_file() else b""
                if digest(raw) != before:
                    raise Refused("Someone else changed it meanwhile. Call write_file again if the lines are still needed.")
                data = joined(raw, lines, kind)
                guard.locks.close_chat(guard.chat)  # the copy for "undo" lies in the chat's folder
                known = guard.exit.added.setdefault(lock.name, [])
                known += [line.strip() for line in asked if line.strip() and line.strip() not in known]  # a secret stays a name here
                guard.exit.save()
                write_bytes_with_checkpoint(target, data, expected=raw if target.is_file() else None)
            except Refused as exc:
                return nothing + str(exc)
            except (OSError, RuntimeError) as exc:
                return nothing + f"The system refused to write it ({type(exc).__name__})."
        guard.event("added", lock, "write_file", lock.shown)
        count = sum(bool(line) for line in lines)
        return (f"Added {count} line{'' if count == 1 else 's'} to '{lock.shown}'. The file is closed: nothing else of it is shown, and whether a name "
                "was in it already is told to the user alone.")


def digest(raw: bytes) -> bytes:
    return hashlib.sha256(raw).digest()
